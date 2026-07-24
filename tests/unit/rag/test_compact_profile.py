"""Unit tests for _compact_profile + _llm_describe helpers."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

from rag.catalog.general import (
    _compact_profile,
    _key_items_from_profile,
    _llm_describe,
    build_catalog_entry,
    build_index_text,
)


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


def test_build_catalog_entry_appends_column_names_to_keywords():
    profile = _make_profile([
        {"name": "họ_tên", "dtype": "string", "examples": ["Sơn", "Hà"]},
        {"name": "ngày_sinh", "dtype": "date", "examples": ["1990-01-01"]},
    ])
    model = MagicMock()
    model.invoke.return_value = MagicMock(content=json.dumps({
        "description": "Danh sách nhân viên",
        "keywords": ["nhân viên"],
    }))
    entry = build_catalog_entry(profile, model)
    assert entry["description"] == "Danh sách nhân viên"
    assert "họ_tên" in entry["keywords"]
    assert "ngày_sinh" in entry["keywords"]
    assert "nhân viên" in entry["keywords"]
    assert "Sơn" in entry["key_items"]


def test_build_index_text_includes_all_signals():
    entry = {
        "description": "Danh sách nhân viên",
        "keywords": ["họ_tên", "ngày_sinh"],
        "key_items": ["Sơn", "Hà"],
    }
    text = build_index_text(entry)
    assert "Danh sách nhân viên" in text
    assert "họ_tên" in text
    assert "Sơn" in text


def test_build_index_text_skips_empty_parts():
    entry = {"description": "only desc", "keywords": [], "key_items": []}
    assert build_index_text(entry) == "only desc"
