"""Unit tests for the inline REPL solve_node."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from agents.tabular_agent.node import (
    make_direct_answer_node,
    make_format_answer_node,
    make_orchestrate_node,
    make_query_plan_node,
    make_solve_node,
    make_verify_coverage_node,
)
from agents.tabular_agent.schemas import OrchestrationOutput, QueryPlanOutput, VerifyCoverageOutput
from schemas.retrieval import RetrievedTable


def _ai_with_tool_call(code: str, call_id: str = "c1") -> AIMessage:
    msg = AIMessage(content="")
    msg.tool_calls = [{"name": "run_code", "args": {"code": code}, "id": call_id, "type": "tool_call"}]
    return msg


def _ok_payload(result=10, stdout="10\n") -> str:
    return json.dumps({"exit_code": 0, "stdout": stdout, "stderr": "", "has_result": True, "result": result})


def _err_payload(stderr="NameError: x") -> str:
    return json.dumps({"exit_code": 1, "stdout": "", "stderr": stderr, "has_result": False, "result": None})


@pytest.fixture()
def base_state():
    return {
        "messages": [HumanMessage(content="doanh thu là bao nhiêu?")],
        "session_id": "s1",
        "retrieved_files": [RetrievedTable(doc_id="test", csv_path="data/test.csv", score=1.0, report_type="")],
    }


def test_repl_self_correction_produces_result(base_state):
    """LLM first returns bad code (exit_code=1), then good code → result=10."""
    profile_cache = {}

    good_ai = _ai_with_tool_call("result = 10\nprint(result)", "c2")
    good_ai.tool_calls = [{"name": "run_code", "args": {"code": "result = 10\nprint(result)"}, "id": "c2", "type": "tool_call"}]

    bad_ai = _ai_with_tool_call("result = x", "c1")
    finish_ai = AIMessage(content="done")
    finish_ai.tool_calls = []

    bound_mock = MagicMock()
    bound_mock.ainvoke = AsyncMock(side_effect=[bad_ai, good_ai, finish_ai])
    model_mock = MagicMock()
    model_mock.bind_tools = MagicMock(return_value=bound_mock)

    fake_profile = json.dumps({"exit_code": 0, "stdout": json.dumps({"sheets": [{"format": "csv", "columns": []}]}), "stderr": ""})

    with patch("agents.tabular_agent.node.profile_file_core", new=AsyncMock(return_value=fake_profile)), \
         patch("agents.tabular_agent.node.execute_python_code",
               new=AsyncMock(side_effect=[_err_payload(), _ok_payload(10)])):
        node = make_solve_node(model_mock, profile_cache, "general")
        result = asyncio.run(node(base_state))

    assert result["last_result"] == 10
    assert result["last_error"] is None
    assert "messages" not in result
    assert bound_mock.ainvoke.await_count == 2


def test_all_profiles_failed_returns_error_without_llm_call(base_state):
    """When profile_file_core returns exit_code=1, solve_node returns error without calling LLM."""
    profile_cache = {}
    failed_profile = json.dumps({"exit_code": 1, "stdout": "", "stderr": "file not found"})
    model_mock = MagicMock()

    with patch("agents.tabular_agent.node.profile_file_core", new=AsyncMock(return_value=failed_profile)):
        node = make_solve_node(model_mock, profile_cache, "general")
        result = asyncio.run(node(base_state))

    assert result["last_result"] is None
    assert (result.get("last_error") or "").startswith("all_profiles_failed")
    model_mock.bind_tools.assert_not_called()


def test_format_answer_node_uses_result_evidence_and_sources():
    model_mock = MagicMock()
    model_mock.ainvoke = AsyncMock(return_value=AIMessage(content="Doanh thu là 10, dựa trên data/test.csv."))
    node = make_format_answer_node(model_mock, "general")

    result = asyncio.run(node({
        "messages": [HumanMessage(content="doanh thu là bao nhiêu?")],
        "resolved_question": "Doanh thu là bao nhiêu?",
        "last_result": 10,
        "last_evidence": "amount\n10",
        "last_source_files": ["data/test.csv"],
        "last_error": None,
    }))

    assert result["messages"][0].content == "Doanh thu là 10, dựa trên data/test.csv."
    call_messages = model_mock.ainvoke.await_args.args[0]
    assert "Doanh thu là bao nhiêu?" in call_messages[1].content
    assert "amount\n10" in call_messages[1].content
    assert "data/test.csv" in call_messages[1].content


def test_orchestrate_node_can_choose_reuse_previous_files():
    structured = MagicMock()
    structured.ainvoke = AsyncMock(return_value=OrchestrationOutput(
        action="reuse_previous",
        resolved_question="Cho biết họ tên đầy đủ của những người có tên Sơn.",
        rewritten_query="danh sách họ tên",
        multi_queries=["danh sách họ tên"],
        hyde="File chứa cột họ tên.",
        reason="Câu hỏi mới là follow-up của câu hỏi trước.",
    ))
    model_mock = MagicMock()
    model_mock.with_structured_output.return_value = structured
    node = make_orchestrate_node(model_mock)

    result = asyncio.run(node({
        "messages": [
            HumanMessage(content="có ai tên Sơn không?"),
            AIMessage(content="Có, trong file có tên Sơn."),
            HumanMessage(content="họ tên đầy đủ"),
        ],
        "retrieved_files": [RetrievedTable(doc_id="test", csv_path="data/test.csv", score=1.0, report_type="")],
    }))

    assert result["resolved_question"] == "Cho biết họ tên đầy đủ của những người có tên Sơn."
    assert result["retrieval_decision"] == "reuse_previous"
    assert result["reuse_files"] is True
    assert result["debug"]["orchestration_action"] == "reuse_previous"
    assert result["debug"]["retrieval_decision"] == "reuse_previous"


def test_orchestrate_node_can_return_direct_answer_without_retrieval_fields():
    structured = MagicMock()
    structured.ainvoke = AsyncMock(return_value=OrchestrationOutput(
        action="chitchat",
        direct_answer="Chào bạn.",
        reason="Greeting.",
    ))
    model_mock = MagicMock()
    model_mock.with_structured_output.return_value = structured
    node = make_orchestrate_node(model_mock)

    result = asyncio.run(node({"messages": [HumanMessage(content="xin chào")]}))

    assert result["intent"] == "chitchat"
    assert result["direct_answer"] == "Chào bạn."
    assert result["retrieval_decision"] == "no_data_needed"
    assert result["rewritten_query"] == ""
    assert result["hypothetical_answer"] == ""
    assert result["multi_queries"] == []


def test_query_plan_node_generates_competition_retrieval_inputs():
    structured = MagicMock()
    structured.ainvoke = AsyncMock(return_value=QueryPlanOutput(
        resolved_question="Doanh thu VNM năm 2023 là bao nhiêu?",
        rewritten_query="VNM 2023 doanh thu kết quả kinh doanh",
        multi_queries=["VNM 2023 doanh thu", "KQKD VNM 2023", "revenue VNM 2023"],
        hyde="File báo cáo kết quả kinh doanh VNM năm 2023 có cột doanh thu.",
        reason="Benchmark question needs file retrieval.",
    ))
    model_mock = MagicMock()
    model_mock.with_structured_output.return_value = structured
    node = make_query_plan_node(model_mock)

    result = asyncio.run(node({"messages": [HumanMessage(content="Doanh thu VNM 2023?")]}))

    assert result["intent"] == "analysis"
    assert result["resolved_question"] == "Doanh thu VNM năm 2023 là bao nhiêu?"
    assert result["retrieval_decision"] == "retrieve_new"
    assert result["rewritten_query"] == "VNM 2023 doanh thu kết quả kinh doanh"
    assert result["multi_queries"] == ["VNM 2023 doanh thu", "KQKD VNM 2023", "revenue VNM 2023"]
    assert result["hypothetical_answer"].startswith("File báo cáo")


def test_direct_answer_node_appends_ai_message():
    node = make_direct_answer_node()
    result = node({"direct_answer": "Chào bạn."})

    assert result["messages"][0].content == "Chào bạn."


def test_verify_coverage_empty_relevant_keeps_retrieved_files():
    structured = MagicMock()
    structured.ainvoke = AsyncMock(return_value=VerifyCoverageOutput(relevant=[]))
    model_mock = MagicMock()
    model_mock.with_structured_output.return_value = structured
    node = make_verify_coverage_node(model_mock)

    table = RetrievedTable(doc_id="test", csv_path="data/test.csv", score=1.0, report_type="")
    result = asyncio.run(node({
        "messages": [HumanMessage(content="có ai tên Sơn không?")],
        "resolved_question": "Có ai tên Sơn không?",
        "retrieved_files": [table],
        "reuse_files": False,
    }))

    assert result["retrieved_files"] == [table]
    assert result["debug"]["verify_kept"] == 1
    assert result["debug"]["verify_dropped"] == 0
    assert result["debug"]["verify_fallback_keep_all"] is True
    assert result["debug"]["verify_model_relevant"] == []
    assert "data/test.csv" in result["debug"]["verify_prompt_files"][0]
    assert result["debug"]["verify_question"] == "Có ai tên Sơn không?"
