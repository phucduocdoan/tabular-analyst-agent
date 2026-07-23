"""Unit tests for _compact_profile + _llm_describe helpers."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

from rag.catalog.general import _compact_profile, _key_items_from_profile, _llm_describe


def _make_profile(columns: list[dict], filename: str = "orders.csv") -> str:
    return json.dumps({
        "filename": filename,
        "sheets": [{"format": "normal", "columns": columns}],
    })


def test_compact_profile_extracts_columns():
    profile = _make_profile([
        {"name": "id", "dtype": "integer", "examples": [1, 2, 3, 4]},
        {"name": "region", "dtype": "string", "examples": ["HN", "HCM"]},
    ])
    compact = _compact_profile(profile)
    obj = json.loads(compact)
    assert obj["filename"] == "orders.csv"
    assert obj["format"] == "normal"
    assert [c["name"] for c in obj["columns"]] == ["id", "region"]
    # examples capped at 3
    assert len(obj["columns"][0]["examples"]) == 3


def test_compact_profile_handles_missing_examples():
    profile = _make_profile([{"name": "id", "dtype": "integer"}])
    compact = _compact_profile(profile)
    col = json.loads(compact)["columns"][0]
    assert "examples" not in col


def test_compact_profile_falls_back_to_truncation_on_bad_json():
    bad = "not-a-json" * 200
    compact = _compact_profile(bad)
    assert len(compact) <= 500
    assert compact.startswith("not-a-json")


def test_key_items_from_profile_deduplicates_and_caps_at_20():
    columns = [
        {"name": "region", "examples": ["HN", "HCM", "HN"]},
        {"name": "city", "examples": list(range(30))},
    ]
    profile = _make_profile(columns)
    items = _key_items_from_profile(profile)
    assert len(items) <= 20
    assert items.count("HN") == 1


def test_llm_describe_parses_json_response():
    model = MagicMock()
    model.invoke.return_value = MagicMock(content=json.dumps({
        "description": "Bảng khách hàng theo khu vực",
        "keywords": ["customer", "region"],
    }))
    desc, keywords = _llm_describe('{"filename": "x.csv"}', model)
    assert desc == "Bảng khách hàng theo khu vực"
    assert keywords == ["customer", "region"]


def test_llm_describe_strips_markdown_fence():
    model = MagicMock()
    model.invoke.return_value = MagicMock(content=(
        "```json\n"
        '{"description": "desc", "keywords": ["k"]}\n'
        "```"
    ))
    desc, keywords = _llm_describe("compact", model)
    assert desc == "desc"
    assert keywords == ["k"]


def test_llm_describe_falls_back_on_bad_json():
    model = MagicMock()
    model.invoke.return_value = MagicMock(content="not json at all")
    desc, keywords = _llm_describe("compact", model)
    assert desc == "not json at all"
    assert keywords == []
