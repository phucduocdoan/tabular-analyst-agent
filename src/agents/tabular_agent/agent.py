from __future__ import annotations

import asyncio
import logging
import shutil
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

from langgraph.prebuilt import ToolNode

from agents.base.agent import BaseAgent
from agents.tabular_agent.graph import build_graph
from agents.tabular_agent.node import make_retrieval_node
from agents.tabular_agent.prompt import get_prompt
from agents.tabular_agent.state import TabularState
from agents.tabular_agent.tools import make_tools
from config import settings
from llm.factory import get_chat_model
from schemas.retrieval import RetrievedTable
from tools.sandbox import session_dir, stage_workspace_file

_PROFILER_SRC = Path(__file__).parent.parent.parent / "tools" / "profiler.py"


async def _noop_retrieve(_queries, _hyde_text, _top_k):
    return []


def _fresh_turn_state() -> dict[str, Any]:
    return {
        "attempt": 0,
        "last_result": None,
        "last_code": None,
        "last_error": None,
        "tool_guard_count": 0,
        "rewritten_query": "",
        "hypothetical_answer": "",
        "multi_queries": [],
        "retrieved_files": [],
    }


class TabularAgent(BaseAgent):

    def __init__(
        self,
        session_id: str,
        schema_mode: str | None = None,
        checkpointer=None,
        retrieve_fn=None,
    ) -> None:
        self._session_id = session_id
        self._schema_mode = schema_mode or settings.schema_mode
        self._retrieve_fn = retrieve_fn
        self._system_prompt = get_prompt(self._schema_mode)
        self._profile_cache: dict[str, str] = {}

        model = get_chat_model()
        tools = make_tools(
            session_id,
            self._profile_cache,
            retrieve_fn=retrieve_fn,
            schema_mode=self._schema_mode,
        )
        super().__init__(model=model, tools=tools, checkpointer=checkpointer)

    def _build_graph(self):
        retrieve_fn = self._retrieve_fn or _noop_retrieve
        model_with_tools = self._model.bind_tools(self._tools)
        tool_node = ToolNode(self._tools)
        retrieval_node = make_retrieval_node(retrieve_fn)
        return build_graph(
            model=self._model,
            model_with_tools=model_with_tools,
            tool_node=tool_node,
            system_prompt=self._system_prompt,
            retrieval_node=retrieval_node,
            checkpointer=self._checkpointer,
            profile_cache=self._profile_cache,
        )

    async def run(
        self,
        question: str,
        tables: list[RetrievedTable],
        data_dir: str = "mock_data",
        **kwargs,
    ) -> tuple[float | None, str | None]:
        """Pipeline use: run on one question, return (result_float, last_code)."""
        debug = bool(kwargs.get("debug", False))
        workspace = session_dir(self._session_id)
        data_subdir = workspace / "data"
        data_subdir.mkdir(exist_ok=True)
        for t in tables:
            src = Path(data_dir) / t.csv_path
            dst = workspace / t.csv_path
            if src.exists():
                stage_workspace_file(src, dst)
        stage_workspace_file(_PROFILER_SRC, workspace / "_profiler.py")

        file_list = "\n".join(f"- {t.csv_path}" for t in tables)
        inputs: TabularState = {
            "messages": [{
                "role": "user",
                "content": f"Files CSV:\n{file_list}\n\nCâu hỏi: {question}",
            }],
            **_fresh_turn_state(),
            "retrieved_files": [t.model_dump() for t in tables],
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
                    "graph_error question=%r error=%r",
                    question, final_state.get("last_error"),
                )
            return final_state.get("last_result"), final_state.get("last_code")
        except asyncio.TimeoutError:
            logger.warning("timeout question=%r", question)
            return None, None
        finally:
            shutil.rmtree(workspace, ignore_errors=True)

    async def stream(
        self,
        message: str,
        thread_id: str | None = None,
        **kwargs,
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Chat use: stream token events for a user message."""
        workspace = session_dir(self._session_id)
        profiler_dst = workspace / "_profiler.py"
        if not profiler_dst.exists() and _PROFILER_SRC.exists():
            stage_workspace_file(_PROFILER_SRC, profiler_dst)

        config = {
            "configurable": {"thread_id": thread_id or self._session_id},
            "recursion_limit": settings.graph_recursion_limit,
        }
        inputs: TabularState = {
            "messages": [{"role": "user", "content": message}],
            **_fresh_turn_state(),
        }

        timeout = settings.agent_stream_timeout_seconds
        loop = asyncio.get_event_loop()
        deadline = loop.time() + timeout
        events = self._graph.astream_events(inputs, config, version="v2")
        try:
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    yield {"event": "error", "reason": "timeout",
                           "detail": f"stream exceeded {timeout}s"}
                    return
                try:
                    event = await asyncio.wait_for(events.__anext__(), timeout=remaining)
                except StopAsyncIteration:
                    break
                except asyncio.TimeoutError:
                    yield {"event": "error", "reason": "timeout",
                           "detail": f"stream exceeded {timeout}s"}
                    return

                kind = event["event"]
                source = (event.get("metadata") or {}).get("langgraph_node")
                if kind == "on_chain_start":
                    if source in {"intent", "rewrite", "retrieval", "self_correct"}:
                        yield {"event": "node_start", "node": source}
                elif kind == "on_chat_model_stream":
                    chunk = event["data"]["chunk"]
                    content = chunk.content
                    if isinstance(content, str) and content:
                        yield {"event": "token", "text": content, "source": source}
                    elif isinstance(content, list):
                        for block in content:
                            if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
                                yield {"event": "token", "text": block["text"], "source": source}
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
        finally:
            await events.aclose()

        yield {"event": "done"}
