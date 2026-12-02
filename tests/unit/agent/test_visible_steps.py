"""Reply language rule, fixed strings, table allowance, and the step events emitted by solve_node."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph

from agents.tabular_agent.lang import is_vietnamese, pick
from agents.tabular_agent.node import (
    make_direct_answer_node,
    make_format_answer_node,
    make_no_files_node,
    make_solve_node,
)
from agents.tabular_agent.prompt import NO_FILES_ANSWER, NO_FILES_ANSWER_EN, get_format_answer_system
from agents.tabular_agent.state import TabularState
from schemas.retrieval import RetrievedTable


def test_language_rule_is_diacritics_based():
    assert is_vietnamese("Doanh thu cao nhất là bao nhiêu?")
    assert is_vietnamese("đơn hàng")
    assert not is_vietnamese("Which region had the highest total revenue?")
    assert not is_vietnamese("")
    assert pick("Có ai tên Sơn không?", "vi", "en") == "vi"
    assert pick("Is there anyone named Son?", "vi", "en") == "en"


def test_no_files_answer_follows_question_language():
    node = make_no_files_node()
    vi = node({"messages": [HumanMessage(content="Doanh thu là bao nhiêu?")]})
    en = node({"messages": [HumanMessage(content="What is the revenue?")]})
    assert vi["messages"][0].content == NO_FILES_ANSWER
    assert en["messages"][0].content == NO_FILES_ANSWER_EN


def test_direct_answer_fallback_follows_question_language():
    node = make_direct_answer_node()
    assert "Mình" in node({"messages": [HumanMessage(content="xin chào bạn ơi")]})["messages"][0].content
    assert "I can help" in node({"messages": [HumanMessage(content="hello")]})["messages"][0].content


def test_format_answer_prompt_is_language_neutral_and_allows_pipe_tables():
    system = get_format_answer_system("general")
    assert "tiếng Anh → trả lời tiếng Anh" in system
    assert "bảng markdown dạng pipe" in system
    assert "không in đậm" in system


@pytest.mark.parametrize("question,expected", [("Which product sold most?", "English"), ("Sản phẩm nào bán chạy?", "tiếng Việt")])
def test_format_answer_node_tells_model_the_reply_language(question, expected):
    model = MagicMock()
    model.ainvoke = AsyncMock(return_value=AIMessage(content="ok"))
    node = make_format_answer_node(model, "general")
    asyncio.run(node({
        "messages": [HumanMessage(content=question)],
        "last_result": 1, "last_evidence": "", "last_source_files": [], "last_error": None,
    }))
    assert f"Ngôn ngữ trả lời: {expected}" in model.ainvoke.await_args.args[0][1].content


def _ai_call(code: str, call_id: str) -> AIMessage:
    msg = AIMessage(content="")
    msg.tool_calls = [{"name": "run_code", "args": {"code": code}, "id": call_id, "type": "tool_call"}]
    return msg


def _payload(**kw) -> str:
    base = {"exit_code": 0, "stdout": "", "stderr": "", "has_result": False, "result": None}
    return json.dumps({**base, **kw})


async def _collect_step_events(execute_side_effect, question="Total revenue?", tables=None):
    bound = MagicMock()
    bound.ainvoke = AsyncMock(side_effect=[_ai_call("result = x", "c1"), _ai_call("result = 10", "c2")])
    model = MagicMock()
    model.bind_tools = MagicMock(return_value=bound)
    profile = json.dumps({"exit_code": 0, "stdout": json.dumps({"sheets": [{"format": "csv", "columns": []}]}), "stderr": ""})
    tables = tables or [RetrievedTable(doc_id="sales", csv_path="data/sales.csv", score=1.0, report_type="")]

    with patch("agents.tabular_agent.node.profile_file_core", new=AsyncMock(return_value=profile)), \
         patch("agents.tabular_agent.node.execute_python_code", new=AsyncMock(side_effect=execute_side_effect)):
        graph = StateGraph(TabularState)
        graph.add_node("solve", make_solve_node(model, {}, "general"))
        graph.add_edge(START, "solve")
        graph.add_edge("solve", END)
        app = graph.compile()
        inputs = {"messages": [HumanMessage(content=question)], "session_id": "s1", "retrieved_files": tables}
        return [
            (e["name"], e["data"])
            async for e in app.astream_events(inputs, version="v2")
            if e["event"] == "on_custom_event"
        ]


def test_solve_emits_file_and_failing_then_fixed_steps():
    events = asyncio.run(_collect_step_events([
        _payload(exit_code=1, stderr="NameError: name 'x' is not defined"),
        _payload(stdout="10\n", has_result=True, result=10),
    ]))
    names = [n for n, _ in events]
    assert names == ["step_start", "step_result"] * 3

    file_start, file_result, s1_start, s1_result, s2_start, s2_result = (d for _, d in events)
    assert file_start["title"] == "Selected file: sales.csv"
    assert file_result["content"] == "data/sales.csv"

    assert s1_start["title"] == "Step 1: pandas code"
    assert s1_start["content"] == "result = x"
    assert s1_result["id"] == s1_start["id"]
    assert s1_result["status"] == "error"
    assert "NameError" in s1_result["content"]

    assert s2_start["title"] == "Step 2: pandas code (fix after error)"
    assert s2_start["content"] == "result = 10"
    assert s2_result["status"] == "ok"
    assert "result = 10" in s2_result["content"]


def test_solve_truncates_long_code_and_output():
    long = "x" * 20_000
    events = asyncio.run(_collect_step_events([
        _payload(stdout=long, has_result=True, result=1),
    ]))
    start = next(d for n, d in events if n == "step_start" and d["id"] == "step-1")
    result = next(d for n, d in events if n == "step_result" and d["id"] == "step-1")
    assert len(result["content"]) < 3200
    assert "truncated" in result["content"]
