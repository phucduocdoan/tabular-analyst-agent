"""A turn's agent steps are saved on its answer message and returned by the thread history route."""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.callbacks.manager import adispatch_custom_event
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agents.tabular_agent.agent import TabularAgent
from agents.tabular_agent.state import TabularState
from api.routers import chat as chat_mod
from config import settings


def _agent(checkpointer, answer_node):
    async def solve(state):
        sid = {"id": "step-1", "title": "Step 1: pandas code"}
        await adispatch_custom_event("step_start", {**sid, "content": "df = pd.read_csv('/home/x/proj/workspaces/abc/data/s.csv')", "status": "ok"})
        await adispatch_custom_event("step_result", {**sid, "content": "result = 6440", "status": "ok"})
        return {}

    graph = StateGraph(TabularState)
    graph.add_node("solve", solve)
    graph.add_node("answer", answer_node)
    graph.add_edge(START, "solve")
    graph.add_edge("solve", "answer")
    graph.add_edge("answer", END)
    with patch("agents.tabular_agent.agent.get_chat_model", return_value=MagicMock()):
        agent = TabularAgent(session_id="sess1", checkpointer=checkpointer)
    agent._graph = graph.compile(checkpointer=checkpointer)
    return agent


async def _answer(_state):
    return {"messages": [AIMessage(content="Gizmo: 6,440")]}


def test_steps_are_saved_with_the_answer_and_returned_scrubbed(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    (tmp_path / "sess1").mkdir()
    agent = _agent(MemorySaver(), _answer)

    async def ask():
        return [e async for e in agent.stream("Total?", thread_id="sess1")]

    out = asyncio.run(ask())
    assert out[-1] == {"event": "done"}

    app = FastAPI()
    app.include_router(chat_mod.router)
    app.state.agents = {"sess1": agent}
    history = TestClient(app).get("/api/session/sess1/messages").json()
    assert len(history) == 2
    assert history[0] == {"role": "user", "text": "Total?"}
    assert history[1]["text"] == "Gizmo: 6,440"
    [step] = history[1]["steps"]
    assert (step["id"], step["name"], step["status"], step["content"]) == ("step-1", "Step 1: pandas code", "ok", "result = 6440")
    assert "/home/x" not in step["input"] and "<workspace>/data/s.csv" in step["input"]


def test_turn_without_steps_saves_nothing_extra(tmp_path, monkeypatch):
    agent = _agent(MemorySaver(), _answer)
    graph = StateGraph(TabularState)
    graph.add_node("answer", _answer)
    graph.add_edge(START, "answer")
    graph.add_edge("answer", END)
    agent._graph = graph.compile(checkpointer=MemorySaver())

    async def ask():
        [_ async for _ in agent.stream("hi", thread_id="t")]
        return await agent.get_messages("t")

    messages = asyncio.run(ask())
    assert messages[-1].additional_kwargs == {}


def test_live_step_frames_are_scrubbed_like_saved_ones():
    live = chat_mod._ui_event({"event": "step_start", "id": "1", "title": "Step 1: pandas code",
                               "content": "pd.read_csv('/home/x/proj/workspaces/abc/data/s.csv')"})
    assert "/home/x" not in live["input"] and "<workspace>/data/s.csv" in live["input"]
    result = chat_mod._ui_event({"event": "step_result", "id": "1", "title": "t", "content": "/home/x/proj/workspaces/abc/data/s.csv", "status": "ok"})
    assert "/home/x" not in result["content"]


def test_failed_step_saving_does_not_turn_the_answer_into_an_error(tmp_path, monkeypatch):
    agent = _agent(MemorySaver(), _answer)

    async def boom(*_a):
        raise RuntimeError("checkpoint write failed")

    monkeypatch.setattr(agent, "_save_steps", boom)

    async def ask():
        return [e async for e in agent.stream("Total?", thread_id="t2")]

    out = asyncio.run(ask())
    assert out[-1] == {"event": "done"} and not any(e["event"] == "error" for e in out)
