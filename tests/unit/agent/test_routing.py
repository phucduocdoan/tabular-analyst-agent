"""Graph routing + search-result normalization."""
from __future__ import annotations

import json

from agents.tabular_agent.graph import make_route_after_tools
from agents.tabular_agent.node import _parse_search_results


def test_route_after_tools_prefers_self_correct_before_cap():
    route = make_route_after_tools(max_attempts=3)

    assert route({"attempt": 2, "last_error": "KeyError"}) == "self_correct"
    assert route({"attempt": 3, "last_error": "KeyError"}) == "__end__"
    assert route({"attempt": 3, "last_error": None}) == "__end__"
    assert route({"attempt": 1, "last_error": None}) == "agent"


def test_parse_search_results_normalizes_retrieved_files():
    payload = json.dumps([
        {"csv_path": "data/orders.csv", "score": 0.7},
        {"doc_id": "customers", "csv_path": "data/customers.csv", "score": 0.5, "report_type": "table"},
        {"no_csv_path": "ignored"},
    ])

    results = _parse_search_results(payload)

    assert results == [
        {"doc_id": "orders", "csv_path": "data/orders.csv", "score": 0.7, "report_type": ""},
        {"doc_id": "customers", "csv_path": "data/customers.csv", "score": 0.5, "report_type": "table"},
    ]
