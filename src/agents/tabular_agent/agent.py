from __future__ import annotations

import json
import shutil
import uuid
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

from langchain_core.messages import SystemMessage
from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode

from agents.base.agent import BaseAgent
from agents.tabular_agent.prompt import get_prompt
from agents.tabular_agent.state import TabularState
from agents.tabular_agent.tools import make_tools
from llm.factory import get_chat_model
from schemas.retrieval import RetrievedTable
from tools.sandbox import session_dir

_PROFILER_SRC = Path(__file__).parent.parent.parent / "tools" / "profiler.py"


class TabularAgent(BaseAgent):

    def __init__(
        self,
        session_id: str,
        schema_mode: str = "bctc",
        checkpointer=None,
    ) -> None:
        self._session_id = session_id
        self._schema_mode = schema_mode
        self._system_prompt = get_prompt(schema_mode)
        self._profile_cache: dict[str, str] = {}

        model = get_chat_model()
        tools = make_tools(session_id, self._profile_cache)
        super().__init__(model=model, tools=tools, checkpointer=checkpointer)

    def _build_graph(self):
        model_with_tools = self._model.bind_tools(self._tools)
        tool_node = ToolNode(self._tools)

        def call_model(state: TabularState) -> dict:
            messages = [SystemMessage(content=self._system_prompt)] + state["messages"]
            response = model_with_tools.invoke(messages)
            return {"messages": [response]}

        def should_continue(state: TabularState) -> str:
            return "tools" if state["messages"][-1].tool_calls else END

        g = StateGraph(TabularState)
        g.add_node("agent", call_model)
        g.add_node("tools", tool_node)
        g.set_entry_point("agent")
        g.add_conditional_edges("agent", should_continue)
        g.add_edge("tools", "agent")
        return g.compile(checkpointer=self._checkpointer)

    async def run(
        self,
        question: str,
        tables: list[RetrievedTable],
        data_dir: str = "mock_data",
        **kwargs,
    ) -> tuple[float | None, str | None]:
        """Pipeline use: run on one question, return (result_float, last_code)."""
        workspace = session_dir(self._session_id)
        data_subdir = workspace / "data"
        data_subdir.mkdir(exist_ok=True)
        for t in tables:
            src = Path(data_dir) / t.csv_path
            dst = workspace / t.csv_path
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.exists():
                shutil.copy(src, dst)
        shutil.copy(_PROFILER_SRC, workspace / "_profiler.py")

        file_list = "\n".join(f"- {t.csv_path}" for t in tables)
        inputs: TabularState = {
            "messages": [{"role": "user", "content": f"Files CSV:\n{file_list}\n\nCâu hỏi: {question}"}],
            "attempt": 0,
            "last_result": None,
            "last_code": None,
        }
        config = {"recursion_limit": 50}

        last_result: float | None = None
        last_code: str | None = None
        pending_code: str | None = None

        try:
            async for event in self._graph.astream_events(inputs, config, version="v2"):
                if event["event"] == "on_tool_start" and event.get("name") == "execute_python":
                    inp = event["data"].get("input") or {}
                    pending_code = inp.get("code") if isinstance(inp, dict) else None
                elif event["event"] == "on_tool_end" and event.get("name") == "execute_python":
                    raw = event["data"].get("output") or ""
                    output = raw.content if hasattr(raw, "content") else str(raw)
                    try:
                        payload = json.loads(output)
                        stdout = payload.get("stdout", "").strip()
                        last_result = float(stdout)
                        last_code = pending_code
                    except (ValueError, KeyError, json.JSONDecodeError):
                        pass
        finally:
            shutil.rmtree(workspace, ignore_errors=True)

        return last_result, last_code

    async def stream(
        self,
        message: str,
        thread_id: str | None = None,
        **kwargs,
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Chat use: stream token events for a user message."""
        config = {
            "configurable": {"thread_id": thread_id or self._session_id},
            "recursion_limit": 50,
        }
        inputs: TabularState = {
            "messages": [{"role": "user", "content": message}],
            "attempt": 0,
            "last_result": None,
            "last_code": None,
        }
        async for event in self._graph.astream_events(inputs, config, version="v2"):
            kind = event["event"]
            if kind == "on_chat_model_stream":
                chunk = event["data"]["chunk"]
                content = chunk.content
                if isinstance(content, str) and content:
                    yield {"event": "token", "text": content}
                elif isinstance(content, list):
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
                            yield {"event": "token", "text": block["text"]}
            elif kind == "on_tool_start":
                yield {
                    "event": "tool_start",
                    "name": event.get("name"),
                    "id": event.get("run_id"),
                    "input": event["data"].get("input"),
                }
            elif kind == "on_tool_end":
                output = event["data"].get("output")
                yield {
                    "event": "tool_result",
                    "name": event.get("name"),
                    "id": event.get("run_id"),
                    "content": str(output) if output is not None else "",
                }
        yield {"event": "done"}
