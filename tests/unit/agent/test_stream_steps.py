"""TabularAgent.stream forwards solve-node step events."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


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


def test_node_start_only_for_the_node_itself():
    """Inner runnables and route functions share the node's langgraph_node: one node_start per node."""
    meta = {"langgraph_node": "orchestrate"}

    async def events():
        yield {"event": "on_chain_start", "name": "orchestrate", "metadata": meta, "data": {}}
        yield {"event": "on_chain_start", "name": "RunnableSequence", "metadata": meta, "data": {}}
        yield {"event": "on_chain_start", "name": "route_after_orchestrate", "metadata": meta, "data": {}}

    assert _stream_with(events) == [{"event": "node_start", "node": "orchestrate"}, {"event": "done"}]


async def _collect(agent):
    return [e async for e in agent.stream("hi", thread_id="t")]


def _ai_call(code: str, i: int):
    from langchain_core.messages import AIMessage

    msg = AIMessage(content="")
    msg.tool_calls = [{"name": "run_code", "args": {"code": code}, "id": f"c{i}", "type": "tool_call"}]
    return msg


@pytest.mark.parametrize("success,tokens", [(False, 1), (True, 0)])
def test_real_graph_stream_has_no_duplicate_solve_tokens(success, tokens):
    """Compiled solve graph (sandbox + profiler mocked): inner chains must not repeat the answer."""
    from langgraph.graph import END, START, StateGraph

    from agents.tabular_agent.agent import TabularAgent
    from agents.tabular_agent.node import make_solve_node
    from agents.tabular_agent.state import TabularState
    from schemas.retrieval import RetrievedTable

    bound = MagicMock()
    bound.ainvoke = AsyncMock(side_effect=[_ai_call("result = 1", i) for i in range(20)])
    model = MagicMock()
    model.bind_tools = MagicMock(return_value=bound)
    profile = json.dumps({"exit_code": 0, "stdout": json.dumps({"sheets": [{"format": "csv", "columns": []}]}), "stderr": ""})
    payload = (
        {"exit_code": 0, "stdout": "1", "stderr": "", "has_result": True, "result": 1} if success
        else {"exit_code": 1, "stdout": "", "stderr": "boom", "has_result": False, "result": None}
    )

    async def run():
        with patch("agents.tabular_agent.node.profile_file_core", new=AsyncMock(return_value=profile)), \
             patch("agents.tabular_agent.node.execute_python_code", new=AsyncMock(return_value=json.dumps(payload))), \
             patch("agents.tabular_agent.agent.get_chat_model", return_value=MagicMock()):
            graph = StateGraph(TabularState)
            graph.add_node("solve", make_solve_node(model, {}, "general"))
            graph.add_edge(START, "solve")
            graph.add_edge("solve", END)
            app = graph.compile()
            agent = TabularAgent(session_id="test_real_graph_stream")
            orig = app.astream_events
            tables = [RetrievedTable(doc_id="s", csv_path="data/s.csv", score=1.0, report_type="")]
            agent._graph = MagicMock()
            agent._graph.astream_events = lambda inputs, config, **kw: orig(
                {**inputs, "retrieved_files": tables}, {**config, "configurable": {}}, **kw
            )
            return [e async for e in agent.stream("Total revenue?", thread_id="t")]

    out = asyncio.run(run())
    assert len([e for e in out if e["event"] == "token"]) == tokens
