"""TabularAgent.stream outer timeout guard."""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch


def test_stream_yields_timeout_error_when_graph_hangs():
    from agents.tabular_agent.agent import TabularAgent

    async def hanging_events(*_args, **_kwargs):
        await asyncio.sleep(10)
        yield {"event": "on_chat_model_stream", "data": {}, "metadata": {}}

    mock_model = MagicMock()
    mock_model.bind_tools.return_value = mock_model

    with patch("agents.tabular_agent.agent.get_chat_model", return_value=mock_model), \
         patch("agents.tabular_agent.pandas_solver.agent.get_codegen_llm", return_value=mock_model), \
         patch("agents.tabular_agent.agent.settings.agent_stream_timeout_seconds", 0.1):
        agent = TabularAgent(session_id="test_stream_timeout")
        agent._graph = MagicMock()
        agent._graph.astream_events = hanging_events

        async def collect():
            return [ev async for ev in agent.stream("hello", thread_id="t1")]

        events = asyncio.run(collect())

    assert len(events) == 1
    assert events[0]["event"] == "error"
    assert events[0]["reason"] == "timeout"
