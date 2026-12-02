"""format_answer streams its answer token by token, once, through the real graph events."""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.graph import END, START, StateGraph

from agents.tabular_agent.agent import TabularAgent
from agents.tabular_agent.node import make_format_answer_node
from agents.tabular_agent.state import TabularState

ANSWER = "Gizmo leads with 6,440 in revenue, then Gadget with 3,825 and Widget with 1,670."
STATE = {"last_result": 6440, "last_evidence": "", "last_source_files": [], "last_error": None}


class _FailingModel:
    async def ainvoke(self, *_a, **_k):
        raise RuntimeError("model down")


def _stream(model):
    async def run():
        graph = StateGraph(TabularState)
        graph.add_node("format_answer", make_format_answer_node(model, "general"))
        graph.add_edge(START, "format_answer")
        graph.add_edge("format_answer", END)
        app = graph.compile()
        with patch("agents.tabular_agent.agent.get_chat_model", return_value=MagicMock()):
            agent = TabularAgent(session_id="test_answer_streaming")
        agent._graph = MagicMock()
        orig = app.astream_events
        agent._graph.astream_events = lambda inputs, config, **kw: orig(
            {**inputs, **STATE}, {**config, "configurable": {}}, **kw
        )
        return [e async for e in agent.stream("Total revenue by product?", thread_id="t")]

    return asyncio.run(run())


def test_answer_arrives_as_many_token_frames_without_duplicates():
    out = _stream(GenericFakeChatModel(messages=iter([AIMessage(content=ANSWER)])))
    tokens = [e["text"] for e in out if e["event"] == "token"]
    assert len(tokens) > 5  # progressive, not one block
    assert "".join(tokens) == ANSWER  # chain_end did not repeat it


def test_fallback_answer_is_sent_once_when_the_model_fails():
    out = _stream(_FailingModel())
    tokens = [e["text"] for e in out if e["event"] == "token"]
    assert tokens == ["6440"]
