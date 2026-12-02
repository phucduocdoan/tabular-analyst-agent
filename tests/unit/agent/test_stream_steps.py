"""TabularAgent.stream forwards solve-node step events."""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch


def test_stream_forwards_custom_step_events_only():
    from agents.tabular_agent.agent import TabularAgent

    async def events(*_a, **_k):
        yield {"event": "on_custom_event", "name": "step_start", "metadata": {},
               "data": {"id": "step-1", "title": "T", "content": "c", "status": "ok"}}
        yield {"event": "on_custom_event", "name": "something_else", "metadata": {}, "data": {"x": 1}}

    with patch("agents.tabular_agent.agent.get_chat_model", return_value=MagicMock()):
        agent = TabularAgent(session_id="test_stream_steps")
        agent._graph = MagicMock()
        agent._graph.astream_events = events

        out = asyncio.run(_collect(agent))

    assert out == [
        {"event": "step_start", "id": "step-1", "title": "T", "content": "c", "status": "ok"},
        {"event": "done"},
    ]


def _stream_with(events):
    from agents.tabular_agent.agent import TabularAgent

    with patch("agents.tabular_agent.agent.get_chat_model", return_value=MagicMock()):
        agent = TabularAgent(session_id="test_stream_steps")
        agent._graph = MagicMock()
        agent._graph.astream_events = lambda *_a, **_k: events()
        return asyncio.run(_collect(agent))


def test_stream_emits_solve_error_answer_but_not_its_chat_text():
    from langchain_core.messages import AIMessage, AIMessageChunk

    async def events():
        yield {"event": "on_chat_model_stream", "metadata": {"langgraph_node": "solve"},
               "data": {"chunk": AIMessageChunk(content="let me run code")}}
        yield {"event": "on_chain_end", "metadata": {"langgraph_node": "solve"},
               "data": {"output": {"messages": [AIMessage(content="I tried and failed")]}}}

    out = _stream_with(events)
    assert out == [{"event": "token", "text": "I tried and failed", "source": "solve"}, {"event": "done"}]


def test_stream_solve_success_emits_no_text():
    async def events():
        yield {"event": "on_chain_end", "metadata": {"langgraph_node": "solve"},
               "data": {"output": {"last_result": 1}}}

    assert _stream_with(events) == [{"event": "done"}]


async def _collect(agent):
    return [e async for e in agent.stream("hi", thread_id="t")]
