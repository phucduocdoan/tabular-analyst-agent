"""Schemas + per-turn state reset."""
from __future__ import annotations

from schemas.retrieval import ParsedQuery, RetrievedTable


def test_parsed_query_fields():
    q = ParsedQuery(
        companies=["VNM"],
        years=[2024],
        report_types=["kqkd"],
        metric_keywords=["doanh thu thuần"],
        is_comparison=False,
        is_derived=False,
    )
    assert q.companies == ["VNM"]
    assert q.years == [2024]
    assert q.is_derived is False


def test_retrieved_table_fields():
    t = RetrievedTable(
        doc_id="VNM_kqkd_2024",
        csv_path="data/VNM_2024_bctc.csv",
        score=0.85,
        report_type="income_statement",
    )
    assert t.doc_id == "VNM_kqkd_2024"
    assert t.score == 0.85


def test_fresh_turn_state_resets_per_query_scratch_fields():
    from agents.tabular_agent.agent import _fresh_turn_state

    state = _fresh_turn_state()

    assert state["last_result"] is None
    assert state["last_code"] is None
    assert state["last_error"] is None
    assert state["resolved_question"] == ""
    assert state["direct_answer"] == ""
    assert state["rewritten_query"] == ""
    assert state["hypothetical_answer"] == ""
    assert state["multi_queries"] == []
    assert state["retrieval_decision"] == "retrieve_new"
    assert "retrieved_files" not in state
