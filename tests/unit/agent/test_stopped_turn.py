"""Stop: the unanswered question is closed with a note so the next turn does not answer both."""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agents.tabular_agent.agent import STOPPED_NOTE, TabularAgent
from agents.tabular_agent.state import TabularState
from api.routers import chat as chat_mod
from config import settings


def _agent(checkpointer, slow=False):
    async def first(state):
        return {}

    async def answer(state):
        if slow:
            await asyncio.sleep(30)
        return {"messages": [AIMessage(content="Gizmo: 6,440")]}

    graph = StateGraph(TabularState)
    graph.add_node("first", first)
    graph.add_node("answer", answer)
    graph.add_edge(START, "first")
    graph.add_edge("first", "answer")
    graph.add_edge("answer", END)
    with patch("agents.tabular_agent.agent.get_chat_model", return_value=MagicMock()):
        agent = TabularAgent(session_id="s", checkpointer=checkpointer)
    agent._graph = graph.compile(checkpointer=checkpointer)
    return agent


def test_stopped_turn_is_closed_and_shown_on_reload(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    (tmp_path / "s").mkdir()
    agent = _agent(MemorySaver(), slow=True)

    async def run():
        async def consume():
            async for _ in agent.stream("First question?", thread_id="s"):
                pass

        task = asyncio.create_task(consume())
        await asyncio.sleep(0.5)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        before = [m.type for m in await agent.get_messages("s")]
        await agent.mark_stopped("s")
        await agent.mark_stopped("s")  # twice changes nothing
        return before, await agent.get_messages("s")

    before, after = asyncio.run(run())
    assert before == ["human"]
    assert [m.type for m in after] == ["human", "ai"] and after[-1].content == STOPPED_NOTE

    app = FastAPI()
    app.include_router(chat_mod.router)
    app.state.agents = {"s": agent}
    history = TestClient(app).get("/api/session/s/messages").json()
    assert history[-1]["stopped"] is True and history[0] == {"role": "user", "text": "First question?"}


def test_finished_turn_is_not_touched():
    agent = _agent(MemorySaver())

    async def run():
        [_ async for _ in agent.stream("Q?", thread_id="s")]
        await agent.mark_stopped("s")
        return await agent.get_messages("s")

    messages = asyncio.run(run())
    assert messages[-1].content == "Gizmo: 6,440" and len(messages) == 2
