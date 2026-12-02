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


async def _collect(agent):
    return [e async for e in agent.stream("hi", thread_id="t")]
