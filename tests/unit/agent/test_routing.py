"""Deterministic-flow routing decisions."""
from __future__ import annotations

from agents.tabular_agent.graph import route_after_orchestrate, route_after_solve
from agents.tabular_agent.node import route_after_verify_coverage


def test_route_after_orchestrate_uses_orchestration_decision():
    assert route_after_orchestrate({"intent": "chitchat"}) == "direct_answer"
    assert route_after_orchestrate({"retrieval_decision": "reuse_previous", "retrieved_files": [{"csv_path": "a.csv"}]}) == "solve"
    assert route_after_orchestrate({"retrieval_decision": "reuse_previous", "retrieved_files": []}) == "retrieval"
    assert route_after_orchestrate({"retrieval_decision": "retrieve_new", "retrieved_files": [{"csv_path": "a.csv"}]}) == "retrieval"
    assert route_after_orchestrate({"retrieval_decision": "no_data_needed"}) == "direct_answer"
    assert route_after_orchestrate({}) == "retrieval"


def test_route_after_verify_coverage_short_circuits_when_empty():
    assert route_after_verify_coverage({"retrieved_files": [{"csv_path": "a.csv"}]}) == "solve"
    assert route_after_verify_coverage({"retrieved_files": []}) == "no_files"
    assert route_after_verify_coverage({}) == "no_files"


def test_route_after_solve_formats_only_valid_results():
    assert route_after_solve({"last_result": 0, "last_error": None}) == "format_answer"
    assert route_after_solve({"last_result": False, "last_error": None}) == "format_answer"
    assert route_after_solve({"last_result": None, "last_error": None}) == "end"
    assert route_after_solve({"last_result": 10, "last_error": "boom"}) == "end"
