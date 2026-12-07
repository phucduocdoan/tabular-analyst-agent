"""format_answer clips the result repr it sends to the model to the stdout cap."""
from __future__ import annotations

import asyncio

from langchain_core.messages import AIMessage, HumanMessage

from agents.tabular_agent.node import make_format_answer_node
from config import settings


class _CapturingModel:
    def __init__(self):
        self.prompt = ""

    async def ainvoke(self, messages, *_a, **_k):
        self.prompt = messages[-1].content
        return AIMessage(content="ok")


def _run(result):
    model = _CapturingModel()
    node = make_format_answer_node(model, "general")
    state = {
        "messages": [HumanMessage(content="q")],
        "last_result": result,
        "last_evidence": "",
        "last_source_files": [],
        "last_error": None,
    }
    asyncio.run(node(state))
    return model.prompt


def test_large_result_repr_is_clipped_with_marker():
    limit = settings.max_execute_python_stdout_chars
    result = list(range(limit))  # repr is far longer than the cap
    full = len(repr(result))
    prompt = _run(result)
    line = prompt.split("Kết quả đã tính: ", 1)[1].split("\n\nBằng chứng", 1)[0]
    assert line.startswith(repr(result)[:limit])
    assert line.endswith(f"[... truncated {full - limit} chars]")
    assert repr(result)[limit : limit + 20] not in line


def test_small_result_is_sent_unchanged():
    assert "Kết quả đã tính: 6440\n" in _run(6440)


class _FailingModel:
    async def ainvoke(self, *_a, **_k):
        raise RuntimeError("model down")


def test_fallback_answer_is_clipped_when_the_model_fails():
    limit = settings.max_execute_python_stdout_chars
    result = list(range(limit))
    node = make_format_answer_node(_FailingModel(), "general")
    state = {
        "messages": [HumanMessage(content="q")],
        "last_result": result,
        "last_evidence": "",
        "last_source_files": [],
        "last_error": None,
    }
    text = asyncio.run(node(state))["messages"][0].content
    full = len(str(result))
    assert text.startswith(str(result)[:limit])
    assert text.endswith(f"[... truncated {full - limit} chars]")


PATH_RESULT = "/home/someone/proj/workspaces/abc123/out.csv"


def test_path_valued_result_is_scrubbed_in_prompt_and_fallback():
    prompt = _run(PATH_RESULT)
    assert "/home/someone" not in prompt
    assert "<workspace>/out.csv" in prompt
    node = make_format_answer_node(_FailingModel(), "general")
    state = {
        "messages": [HumanMessage(content="q")],
        "last_result": PATH_RESULT,
        "last_evidence": "",
        "last_source_files": [],
        "last_error": None,
    }
    text = asyncio.run(node(state))["messages"][0].content
    assert text == "<workspace>/out.csv"
