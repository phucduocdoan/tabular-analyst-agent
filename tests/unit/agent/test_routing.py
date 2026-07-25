"""Deterministic-flow routing decisions."""
from __future__ import annotations

from agents.tabular_agent.graph import route_after_intent
from agents.tabular_agent.node import route_after_verify_coverage


def test_route_after_intent_splits_analysis_and_chitchat():
    assert route_after_intent({"intent": "analysis"}) == "rewrite"
    assert route_after_intent({"intent": "chitchat"}) == "chitchat"
    assert route_after_intent({"intent": "clarification"}) == "chitchat"
    assert route_after_intent({}) == "chitchat"


def test_route_after_verify_coverage_short_circuits_when_empty():
    assert route_after_verify_coverage({"retrieved_files": [{"csv_path": "a.csv"}]}) == "solve"
    assert route_after_verify_coverage({"retrieved_files": []}) == "no_files"
    assert route_after_verify_coverage({}) == "no_files"
