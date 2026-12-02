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


def _fake_stream_then_fail(pieces):
    """A chat model whose stream yields pieces and then raises (used through ainvoke -> astream)."""
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import AIMessageChunk
    from langchain_core.outputs import ChatGenerationChunk, ChatResult

    class M(BaseChatModel):
        @property
        def _llm_type(self):
            return "fake"

        def _generate(self, *a, **k):
            raise RuntimeError("no sync")

        async def _astream(self, *a, **k):
            for p in pieces:
                yield ChatGenerationChunk(message=AIMessageChunk(content=p))
            raise RuntimeError("model died")

        async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
            raise RuntimeError("use stream")

    return M()


def test_replace_frame_when_the_model_streams_then_raises():
    out = _stream(_fake_stream_then_fail(["Gizmo leads ", "with"]))
    tokens = "".join(e["text"] for e in out if e["event"] == "token")
    replaces = [e["text"] for e in out if e["event"] == "replace"]
    assert tokens.startswith("Gizmo leads")  # the live text was cut
    assert replaces == ["6440"]  # and the UI is told what was saved


def test_replace_frame_when_the_model_streams_only_whitespace():
    out = _stream(_fake_stream_then_fail(["  ", "\n"]))
    assert [e["text"] for e in out if e["event"] == "replace"] == ["6440"]


def test_no_replace_frame_when_streamed_text_is_the_saved_answer():
    out = _stream(GenericFakeChatModel(messages=iter([AIMessage(content=ANSWER)])))
    assert not [e for e in out if e["event"] == "replace"]
