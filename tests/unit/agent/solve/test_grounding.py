"""Grounding round-trip: parse_profile_payload, build_solve_context, summarize_solve_context."""
from __future__ import annotations

import json

from agents.tabular_agent.solve.grounding import (
    build_solve_context,
    parse_profile_payload,
    summarize_solve_context,
)


_PROFILE = {
    "filename": "orders.csv",
    "file_type": "csv",
    "sheets": [{
        "sheet_name": "csv",
        "format": "normal",
        "header_row": 0,
        "data_rows": 2,
        "subtotal_rows": [],
        "raw_sample": [["status", "amount"], ["paid", "100"]],
        "columns": [
            {"name": "status", "dtype": "string", "examples": ["paid", "cancelled"]},
            {"name": "amount", "dtype": "integer", "min": 100, "max": 200},
        ],
        "warnings": [],
    }],
}


def _make_raw(profile: dict) -> str:
    return json.dumps({
        "exit_code": 0,
        "stdout": json.dumps(profile, ensure_ascii=False),
        "stderr": "",
    })


def test_parse_profile_payload_returns_dict():
    raw = _make_raw(_PROFILE)
    parsed = parse_profile_payload(raw)
    assert isinstance(parsed, dict)
    assert parsed["filename"] == "orders.csv"


def test_parse_profile_payload_returns_none_on_bad_exit():
    raw = json.dumps({"exit_code": 1, "stdout": "", "stderr": "boom"})
    assert parse_profile_payload(raw) is None


def test_parse_profile_payload_returns_none_on_garbage():
    assert parse_profile_payload("not json") is None


def test_build_solve_context_allowed_paths():
    question = "Tổng amount của đơn paid là bao nhiêu?"
    raw = _make_raw(_PROFILE)
    parsed = parse_profile_payload(raw)
    context = build_solve_context(
        question,
        [("data/orders.csv", parsed)],
        schema_mode="general",
    )
    assert context["question"] == question
    assert context["allowed_csv_paths"] == ["data/orders.csv"]


def test_summarize_solve_context_candidate_columns():
    raw = _make_raw(_PROFILE)
    parsed = parse_profile_payload(raw)
    context = build_solve_context(
        "Tổng amount của đơn paid là bao nhiêu?",
        [("data/orders.csv", parsed)],
        schema_mode="general",
    )
    summary = summarize_solve_context(context)
    assert summary["files"][0]["csv_path"] == "data/orders.csv"
    candidates = summary["files"][0]["sheets"][0]["candidate_columns"]
    assert any(c["name"] == "amount" for c in candidates)


def test_build_solve_context_with_failed_profile():
    context = build_solve_context(
        "Câu hỏi bất kỳ",
        [("data/missing.csv", None)],
        schema_mode="general",
    )
    assert context["allowed_csv_paths"] == ["data/missing.csv"]
    assert context["files"][0].get("profile_error") == "unparseable_profile"
