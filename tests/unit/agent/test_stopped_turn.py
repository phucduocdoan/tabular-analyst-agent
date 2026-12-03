"""Stop: the unanswered question is closed with a note so the next turn does not answer both."""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agents.tabular_agent.agent import ERROR_NOTE, STOPPED_NOTE, TabularAgent
from agents.tabular_agent.state import TabularState
from api.routers import chat as chat_mod
from config import settings


def _agent(checkpointer, slow=False, fail=False):
    async def first(state):
        return {}

    async def answer(state):
        if fail:
            raise RuntimeError("boom")
        if slow:
            await asyncio.sleep(30)
        return {"messages": [AIMessage(content="Gizmo: 6,440")]}

    graph = StateGraph(TabularState)
    graph.add_node("first", first)
    graph.add_node("format_answer", answer)
    graph.add_edge(START, "first")
    graph.add_edge("first", "format_answer")
    graph.add_edge("format_answer", END)
    with patch("agents.tabular_agent.agent.get_chat_model", return_value=MagicMock()):
        agent = TabularAgent(session_id="s", checkpointer=checkpointer)
    agent._graph = graph.compile(checkpointer=checkpointer)
    return agent


def await_state(agent):
    return asyncio.run(agent._graph.aget_state({"configurable": {"thread_id": "s"}}))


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
    assert not (await_state(agent)).next  # no step of the stopped run stays queued

    app = FastAPI()
    app.include_router(chat_mod.router)
    app.state.agents = {"s": agent}
    history = TestClient(app).get("/api/session/s/messages").json()
    assert history[-1]["stopped"] is True and history[0] == {"role": "user", "text": "First question?"}
    assert history[-1]["text"] == "Stopped before an answer."  # never the model-only note


def test_finished_turn_is_not_touched():
    agent = _agent(MemorySaver())

    async def run():
        [_ async for _ in agent.stream("Q?", thread_id="s")]
        await agent.mark_stopped("s")
        return await agent.get_messages("s")

    messages = asyncio.run(run())
    assert messages[-1].content == "Gizmo: 6,440" and len(messages) == 2


def test_timed_out_turn_is_closed_with_an_error_note(monkeypatch):
    monkeypatch.setattr(settings, "agent_stream_timeout_seconds", 0.3)
    agent = _agent(MemorySaver(), slow=True)

    async def run():
        events = [e async for e in agent.stream("Slow question?", thread_id="s")]
        return events, await agent.get_messages("s")

    events, messages = asyncio.run(run())
    assert events[-1]["reason"] == "timeout"
    assert [m.type for m in messages] == ["human", "ai"]
    assert messages[-1].content == ERROR_NOTE and messages[-1].additional_kwargs == {"stopped": True, "error": True}
    assert not await_state(agent).next


def test_failed_turn_is_closed_and_the_next_question_stands_alone():
    agent = _agent(MemorySaver(), fail=True)

    async def run():
        try:
            [_ async for _ in agent.stream("Broken question?", thread_id="s")]
        except RuntimeError:
            pass
        return [m.type for m in await agent.get_messages("s")]

    assert asyncio.run(run()) == ["human", "ai"]


def test_error_note_is_shown_to_clients_as_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    (tmp_path / "s").mkdir()
    agent = _agent(MemorySaver(), fail=True)

    async def run():
        try:
            [_ async for _ in agent.stream("Broken question?", thread_id="s")]
        except RuntimeError:
            pass

    asyncio.run(run())
    app = FastAPI()
    app.include_router(chat_mod.router)
    app.state.agents = {"s": agent}
    last = TestClient(app).get("/api/session/s/messages").json()[-1]
    assert last["stopped"] is True and last["failed"] is True and "Do not answer" not in last["text"]


def test_openai_stream_disconnect_closes_the_turn(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    (tmp_path / "s").mkdir()
    agent = _agent(MemorySaver(), slow=True)
    app = FastAPI()
    app.include_router(chat_mod.router)
    app.state.agents = {"s": agent}

    async def run():
        class Req:
            pass

        req = Req()
        req.app = app
        body = chat_mod.ChatCompletionRequest(
            messages=[chat_mod.OpenAIMessage(role="user", content="Q?")], stream=True, session_id="s")
        response = await chat_mod.openai_chat_completions(body, req)
        frames = response.body_iterator
        await frames.__anext__()  # the role chunk; the slow node is now running
        task = asyncio.create_task(frames.__anext__())
        await asyncio.sleep(0.5)
        task.cancel()  # what the server does when the client goes away
        try:
            await task
        except asyncio.CancelledError:
            pass
        return [m.type for m in await agent.get_messages("s")]

    assert asyncio.run(run()) == ["human", "ai"]
