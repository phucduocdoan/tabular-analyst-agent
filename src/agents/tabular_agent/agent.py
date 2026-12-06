from __future__ import annotations

import asyncio
import shutil
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import anyio
from langchain_core.messages import AIMessage
from loguru import logger

from agents.base.agent import BaseAgent
from agents.tabular_agent.graph import build_graph
from agents.tabular_agent.node import make_retrieval_node
from agents.tabular_agent.state import TabularState
from config import settings
from llm.factory import get_chat_model
from schemas.retrieval import RetrievedTable
from tools.sandbox import session_dir, stage_profiler, stage_workspace_file


async def _noop_retrieve(_queries, _hyde_text, _top_k):
    return []


STOPPED_NOTE = "(The user stopped this question before an answer was written. Do not answer it.)"
ERROR_NOTE = "(This question ended with an error before an answer was written. Do not answer it.)"


def _fresh_turn_state() -> dict[str, Any]:
    return {
        "last_result": None,
        "last_code": None,
        "last_error": None,
        "last_evidence": "",
        "last_source_files": [],
        "resolved_question": "",
        "direct_answer": "",
        "rewritten_query": "",
        "hypothetical_answer": "",
        "multi_queries": [],
        "retrieval_decision": "retrieve_new",
        "reuse_files": False,
        "last_repl_steps": 0,
        # retrieved_files intentionally omitted: LangGraph persists previous turn's
        # value via checkpointer so reuse_files=True (follow-up) can skip retrieval.
    }


class TabularAgent(BaseAgent):

    def __init__(
        self,
        session_id: str,
        schema_mode: str | None = None,
        checkpointer=None,
        retrieve_fn=None,
        list_files_fn=None,
        workflow_mode: str | None = None,
    ) -> None:
        self._session_id = session_id
        self._schema_mode = schema_mode or settings.schema_mode
        self._workflow_mode = workflow_mode or settings.agent_workflow_mode
        if self._workflow_mode not in {"chat", "competition"}:
            raise ValueError(f"Unsupported workflow_mode: {self._workflow_mode}")
        self._retrieve_fn = retrieve_fn
        self._list_files_fn = list_files_fn or self._default_list_workspace_files
        self._profile_cache: dict[str, str] = {}

        model = get_chat_model()
        super().__init__(model=model, tools=[], checkpointer=checkpointer)

    def _default_list_workspace_files(self) -> list[dict[str, Any]]:
        data_dir = session_dir(self._session_id) / "data"
        if not data_dir.exists():
            return []
        files = [
            p for p in sorted(data_dir.iterdir())
            if p.is_file() and p.suffix.lower() in {".csv", ".xlsx", ".xls"}
        ]
        if len(files) > settings.retrieval_fallback_max_files:
            return []
        return [
            RetrievedTable(doc_id=p.stem, csv_path=f"data/{p.name}", score=1.0, report_type="")
            for p in files
        ]

    def _build_graph(self):
        retrieve_fn = self._retrieve_fn or _noop_retrieve
        retrieval_node = make_retrieval_node(retrieve_fn, list_files_fn=self._list_files_fn)
        return build_graph(
            model=self._model,
            profile_cache=self._profile_cache,
            retrieval_node=retrieval_node,
            schema_mode=self._schema_mode,
            workflow_mode=self._workflow_mode,
            checkpointer=self._checkpointer,
        )

    async def run(
        self,
        question: str,
        tables: list[RetrievedTable],
        data_dir: str = "mock_data",
        **kwargs,
    ) -> tuple[float | None, str | None, list[RetrievedTable]]:
        workspace = session_dir(self._session_id)
        data_subdir = workspace / "data"
        data_subdir.mkdir(exist_ok=True)
        for t in tables:
            src = Path(data_dir) / t.csv_path
            dst = workspace / t.csv_path
            if src.exists():
                stage_workspace_file(src, dst)
        stage_profiler(workspace)

        file_list = "\n".join(f"- {t.csv_path}" for t in tables)
        inputs: TabularState = {
            "messages": [{
                "role": "user",
                "content": f"Files CSV:\n{file_list}\n\nCâu hỏi: {question}",
            }],
            **_fresh_turn_state(),
            "session_id": self._session_id,
            "retrieved_files": tables,
            "reuse_files": bool(tables),  # skip retrieval when files pre-staged
        }
        config = {
            "configurable": {"thread_id": self._session_id},
            "recursion_limit": settings.graph_recursion_limit,
        }

        try:
            final_state = await asyncio.wait_for(
                self._graph.ainvoke(inputs, config),
                timeout=settings.agent_run_timeout_seconds,
            )
            if final_state.get("last_error"):
                logger.warning(
                    "graph_error question={!r} error={!r}",
                    question, final_state.get("last_error"),
                )
            return (
                final_state.get("last_result"),
                final_state.get("last_code"),
                final_state.get("retrieved_files") or [],
            )
        except asyncio.TimeoutError:
            logger.warning("timeout question={!r}", question)
            return None, None, []
        finally:
            shutil.rmtree(workspace, ignore_errors=True)

    async def get_messages(self, thread_id: str | None = None) -> list:
        """Messages stored in the checkpoint of a thread (empty if none)."""
        config = {"configurable": {"thread_id": thread_id or self._session_id}}
        snapshot = await self._graph.aget_state(config)
        return list((snapshot.values or {}).get("messages") or [])

    async def stream(
        self,
        message: str,
        thread_id: str | None = None,
        **kwargs,
    ) -> AsyncGenerator[dict[str, Any], None]:
        debug_enabled = bool(kwargs.get("debug"))
        workspace = session_dir(self._session_id)
        if not (workspace / "_profiler.py").exists():
            stage_profiler(workspace)

        config = {
            "configurable": {"thread_id": thread_id or self._session_id},
            "recursion_limit": settings.graph_recursion_limit,
        }
        inputs: TabularState = {
            "messages": [{"role": "user", "content": message}],
            **_fresh_turn_state(),
            "session_id": self._session_id,
        }

        timeout = settings.agent_stream_timeout_seconds
        loop = asyncio.get_event_loop()
        deadline = loop.time() + timeout
        events = self._graph.astream_events(inputs, config, version="v2")
        steps: dict[str, dict[str, str]] = {}  # this turn's trace, saved with the answer message
        streamed: set[str] = set()  # nodes whose answer already went out token by token
        answer_text: list[str] = []  # what format_answer streamed, to catch a fallback that replaced it
        failed = False  # a timeout or an exception: the question gets an error note instead of staying unanswered
        try:
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    failed = True
                    yield {"event": "error", "reason": "timeout",
                           "detail": f"stream exceeded {timeout}s"}
                    return
                try:
                    event = await asyncio.wait_for(events.__anext__(), timeout=remaining)
                except StopAsyncIteration:
                    break
                except asyncio.TimeoutError:
                    failed = True
                    yield {"event": "error", "reason": "timeout",
                           "detail": f"stream exceeded {timeout}s"}
                    return

                kind = event["event"]
                source = (event.get("metadata") or {}).get("langgraph_node")
                if kind == "on_chain_start":
                    # only the node's own run: its inner runnables and route functions carry the same langgraph_node
                    if event.get("name") == source and source in {"orchestrate", "plan_query", "retrieval", "verify_coverage",
                                                                  "solve", "format_answer", "direct_answer", "no_files"}:
                        yield {"event": "node_start", "node": source}
                elif kind == "on_chain_end":
                    output = event["data"].get("output")
                    # format_answer streams its own tokens; only a fallback answer (model failed) arrives here
                    if source in {"direct_answer", "no_files", "solve"} or (
                        source == "format_answer" and source not in streamed
                    ):
                        text = _output_message_text(output)
                        if text:
                            yield {"event": "token", "text": text, "source": source}
                    elif source == "format_answer":
                        # the model streamed, then failed or sent only blanks: the saved answer is the fallback,
                        # so tell the UI to swap what it already showed for it
                        final = _output_message_text(output).strip()
                        if final and final != "".join(answer_text).strip():
                            yield {"event": "replace", "text": final, "source": source}
                    if debug_enabled and source in {"orchestrate", "plan_query", "retrieval", "verify_coverage", "solve"}:
                        if isinstance(output, dict) and output.get("debug"):
                            yield {"event": "debug", "node": source, "debug": output["debug"]}
                elif kind == "on_chat_model_stream":
                    if source in {"orchestrate", "plan_query", "verify_coverage", "solve"}:
                        continue  # solve's text beside its tool calls is not the answer
                    chunk = event["data"]["chunk"]
                    content = chunk.content
                    if isinstance(content, str) and content:
                        streamed.add(source)
                        answer_text.append(content)
                        yield {"event": "token", "text": content, "source": source}
                    elif isinstance(content, list):
                        for block in content:
                            if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
                                streamed.add(source)
                                answer_text.append(block["text"])
                                yield {"event": "token", "text": block["text"], "source": source}
                elif kind == "on_custom_event" and event.get("name") in {"step_start", "step_result"}:
                    data = event["data"]
                    step = steps.setdefault(
                        data["id"], {"id": data["id"], "name": data["title"], "input": "", "content": "", "status": "running"}
                    )
                    if event["name"] == "step_start":
                        step["input"] = data["content"]
                    else:
                        step.update(content=data["content"], status=data["status"])
                    yield {"event": event["name"], **data}
                elif kind == "on_tool_start":
                    yield {
                        "event": "tool_start",
                        "name": event.get("name"),
                        "id": event.get("run_id"),
                        "source": source,
                        "input": event["data"].get("input"),
                    }
                elif kind == "on_tool_end":
                    output = event["data"].get("output")
                    content = output.content if hasattr(output, "content") else str(output)
                    yield {
                        "event": "tool_result",
                        "name": event.get("name"),
                        "id": event.get("run_id"),
                        "source": source,
                        "content": content if output is not None else "",
                        "raw": str(output) if output is not None else "",
                    }
        except Exception:
            failed = True
            raise
        finally:
            await events.aclose()
            if failed:
                try:
                    # shielded: a client that leaves right after the timeout frame cancels this task, and the
                    # note must still say "error", not the "stopped" a disconnect would write
                    with anyio.CancelScope(shield=True):
                        await self.mark_stopped(thread_id, error=True)
                except Exception:
                    logger.exception("could not close the failed turn")

        try:
            await self._save_steps(config, list(steps.values()))
        except Exception:  # the answer is already out; a lost trace must not turn it into an error
            logger.exception("could not save the steps of this turn")
        yield {"event": "done"}

    async def mark_stopped(self, thread_id: str | None = None, error: bool = False) -> None:
        """A turn ended without an answer (client stopped it, or it timed out / failed): close it with a short note.

        Otherwise the unanswered question stays last in the thread and the next answer would address both.
        """
        if self._checkpointer is None:
            return
        config = {"configurable": {"thread_id": thread_id or self._session_id}}
        messages = await self.get_messages(thread_id)
        if not messages or messages[-1].type != "human":
            return
        kwargs = {"stopped": True, **({"error": True} if error else {})}
        note = AIMessage(content=ERROR_NOTE if error else STOPPED_NOTE, additional_kwargs=kwargs)
        # saved as the last node of a run, so no step of the stopped run stays queued
        await self._graph.aupdate_state(config, {"messages": [note]}, as_node="format_answer")

    async def _save_steps(self, config: dict, steps: list[dict[str, str]]) -> None:
        """Attach the turn's trace to its answer message, so a reopened thread can show it again."""
        if not steps or self._checkpointer is None:
            return
        snapshot = await self._graph.aget_state(config)
        messages = (snapshot.values or {}).get("messages") or []
        if not messages or messages[-1].type != "ai":
            return
        last = messages[-1]
        extra = {**last.additional_kwargs, "steps": steps}
        await self._graph.aupdate_state(config, {"messages": [last.model_copy(update={"additional_kwargs": extra})]})


def _output_message_text(output: Any) -> str:
    if not isinstance(output, dict):
        return ""
    messages = output.get("messages") or []
    if not messages:
        return ""
    content = getattr(messages[-1], "content", "")
    if isinstance(content, str):
        return content
    return str(content or "")
