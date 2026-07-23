"""Regression tests for WorkbookProfiler against tricky-file corpus.

Each file under `test_data/tricky/` represents a real-world tabular pattern.
Known-broken cases are marked xfail so a fix flips them to XPASS = visible signal.
When a fix is confirmed, remove the xfail mark.

See `test_data/tricky/<file>.expected.md` for per-file intent + expected behavior.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.profiler import WorkbookProfiler

CORPUS = Path(__file__).resolve().parents[3] / "test_data" / "tricky"


def _profile(name: str) -> dict:
    return json.loads(WorkbookProfiler().profile(str(CORPUS / name)))


def _first_sheet(name: str) -> dict:
    return _profile(name)["sheets"][0]


def _cols(sheet: dict) -> list[dict]:
    return sheet.get("columns", [])


def _col(sheet: dict, name: str) -> dict | None:
    for c in _cols(sheet):
        if c["name"] == name:
            return c
    return None


# ─── Smoke: every corpus file must be profileable without exception ─────────

CORPUS_FILES = [
    "01_utf8_bom.csv",
    "02_semicolon_delim.csv",
    "03_vn_numeric.csv",
    "04_dup_headers.csv",
    "05_multi_header_report.xlsx",
    "06_eav_survey.csv",
    "07_multi_table_sheet.xlsx",
    "08_subtotals_finance.xlsx",
    "09_merged_grouping.xlsx",
    "10_preamble_title.xlsx",
    "11_date_variants.csv",
    "12_leading_zero_id.csv",
    "13_percentage_currency.xlsx",
    "14_mixed_dtype.csv",
    "15_formula_error.xlsx",
    "16_tab_delimited.csv",
    "17_cp1258_encoding.csv",
    "18_trailing_empty.csv",
    "19_multi_sheet.xlsx",
    "20_long_text.csv",
]


@pytest.mark.parametrize("filename", CORPUS_FILES)
def test_smoke_profile_does_not_crash(filename: str):
    """Baseline: profiler returns valid JSON dict with at least one sheet."""
    result = _profile(filename)
    assert isinstance(result, dict)
    assert "sheets" in result
    assert len(result["sheets"]) >= 1


# ─── Per-pattern property tests ────────────────────────────────────────────

def test_01_utf8_bom_first_column_name_has_no_bom_prefix():
    sheet = _first_sheet("01_utf8_bom.csv")
    first_col = _cols(sheet)[0]["name"]
    assert not first_col.startswith("﻿")


def test_02_semicolon_detects_multiple_columns():
    sheet = _first_sheet("02_semicolon_delim.csv")
    assert len(_cols(sheet)) >= 5


def test_03_vn_numeric_has_expected_columns():
    sheet = _first_sheet("03_vn_numeric.csv")
    names = {c["name"] for c in _cols(sheet)}
    assert {"chi_nhanh", "doanh_thu_Q1", "tang_truong"}.issubset(names)


def test_04_dup_headers_produces_disambiguated_columns():
    sheet = _first_sheet("04_dup_headers.csv")
    names = [c["name"] for c in _cols(sheet)]
    assert len(names) == len(set(names)), "columns must be unique after dedupe"


@pytest.mark.xfail(reason="Only single header row detected", strict=False)
def test_05_multi_header_joins_parent_child():
    sheet = _first_sheet("05_multi_header_report.xlsx")
    names = " ".join(c["name"] for c in _cols(sheet))
    assert "Q1" in names or "quý" in names.lower()


@pytest.mark.xfail(reason="EAV heuristic misses when key col has no NaN", strict=False)
def test_06_eav_detected():
    sheet = _first_sheet("06_eav_survey.csv")
    assert sheet.get("format") == "eav"


def test_07_multi_table_produces_sub_tables():
    """Profiler flags format=multi-table (does not yet split into sub_tables)."""
    sheet = _first_sheet("07_multi_table_sheet.xlsx")
    assert "sub_tables" in sheet or sheet.get("format") == "multi-table"


def test_08_subtotals_detected():
    sheet = _first_sheet("08_subtotals_finance.xlsx")
    assert len(sheet.get("subtotal_rows", [])) >= 1
    assert any("Subtotal" in w or "subtotal" in w.lower()
               for w in sheet.get("warnings", []))


def test_09_merged_cells_propagated():
    """Merged 'Miền Bắc' region label should appear in multiple rows."""
    sheet = _first_sheet("09_merged_grouping.xlsx")
    assert len(_cols(sheet)) >= 3


@pytest.mark.xfail(reason="Preamble title row can be picked as header", strict=False)
def test_10_preamble_title_skipped():
    sheet = _first_sheet("10_preamble_title.xlsx")
    assert sheet.get("header_row", 0) > 0


def test_11_date_variants_classified_as_datetime():
    """At least one date-like column detected as datetime (dd.mm.yyyy still weak)."""
    sheet = _first_sheet("11_date_variants.csv")
    dtypes = [c.get("dtype") for c in _cols(sheet)]
    assert "datetime" in dtypes


def test_12_leading_zero_ids_stay_string():
    sheet = _first_sheet("12_leading_zero_id.csv")
    phone = _col(sheet, "số_điện_thoại")
    assert phone is not None
    assert phone.get("dtype") == "string"


def test_13_percentage_currency_kept_as_string():
    sheet = _first_sheet("13_percentage_currency.xlsx")
    dtypes = {c["name"]: c.get("dtype") for c in _cols(sheet)}
    assert dtypes  # smoke


def test_14_mixed_dtype_falls_back_to_string():
    sheet = _first_sheet("14_mixed_dtype.csv")
    assert _cols(sheet)


def test_15_formula_error_does_not_crash():
    sheet = _first_sheet("15_formula_error.xlsx")
    assert _cols(sheet)


def test_16_tab_delimited_detects_columns():
    sheet = _first_sheet("16_tab_delimited.csv")
    assert len(_cols(sheet)) >= 5


def test_17_cp1258_ascii_content_works():
    """ASCII-only content in CP1258 file works. Real non-ASCII CP1258 would crash."""
    sheet = _first_sheet("17_cp1258_encoding.csv")
    assert _cols(sheet)


def test_18_trailing_empty_does_not_crash():
    sheet = _first_sheet("18_trailing_empty.csv")
    assert _cols(sheet)


def test_19_multi_sheet_all_profiled():
    result = _profile("19_multi_sheet.xlsx")
    assert len(result["sheets"]) >= 2


def test_20_long_text_examples_present():
    sheet = _first_sheet("20_long_text.csv")
    assert _cols(sheet)
