"""Preview, column stats, data health and suggested questions (pandas on the whole file)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from tools.file_summary import PREVIEW_ROWS, suggest_questions, summarize

TRICKY = Path(__file__).resolve().parents[3] / "test_data" / "tricky"


@pytest.fixture
def sales_csv(tmp_path):
    df = pd.DataFrame({
        "order_id": [f"O{i}" for i in range(6)],
        "region": ["N", "S", "E", "N", "S", "E"],
        "units": [3, 10, 6, 3, 10, None],
        "unit_price": [10.5, 25.0, 40.0, 10.5, 25.0, 40.0],
        "order_date": ["2025-01-10"] * 6,
    })
    df.loc[len(df)] = df.loc[0]  # one exact duplicate row
    path = tmp_path / "sales.csv"
    df.to_csv(path, index=False)
    return path


def test_summary_counts_stats_and_health_use_the_whole_file(sales_csv):
    s = summarize(sales_csv)
    assert (s["rows"], len(s["columns"])) == (7, 5)
    assert s["sheets"] == [] and s["kind"] == "csv"
    assert s["health"] == {"missing_cells": 1, "duplicate_rows": 1}
    units = next(c for c in s["columns"] if c["name"] == "units")
    assert units["type"] == "decimal"  # the missing value makes pandas read it as float
    assert (units["missing"], units["unique"], units["min"], units["max"]) == (1, 3, 3.0, 10.0)
    assert units["mean"] == pytest.approx(35 / 6, abs=1e-4)
    assert next(c for c in s["columns"] if c["name"] == "region")["type"] == "text"


def test_preview_is_capped_and_cells_are_plain_strings(tmp_path):
    path = tmp_path / "big.csv"
    pd.DataFrame({"a": range(250), "b": [1.0] * 250, "c": [None] * 250}).to_csv(path, index=False)
    s = summarize(path)
    assert s["rows"] == 250 and len(s["preview"]) == PREVIEW_ROWS
    assert s["preview"][3] == ["3", "1", ""]  # whole floats lose ".0", missing is empty


def test_xlsx_lists_sheets_and_reads_the_requested_one():
    path = TRICKY / "19_multi_sheet.xlsx"
    first = summarize(path)
    assert len(first["sheets"]) >= 2 and first["sheet"] == first["sheets"][0]
    other = summarize(path, first["sheets"][1])
    assert other["sheet"] == first["sheets"][1]
    with pytest.raises(KeyError):
        summarize(path, "no such sheet")


def test_suggestions_use_the_file_columns():
    cols = [
        {"name": "order_id", "type": "text", "unique": 60},
        {"name": "region", "type": "text", "unique": 4},
        {"name": "product", "type": "text", "unique": 3},
        {"name": "units", "type": "integer", "unique": 11},
        {"name": "order_date", "type": "text", "unique": 20},
    ]
    qs = suggest_questions(cols, 60)
    assert qs == [
        "Which region has the highest total units?",
        "How many rows are there per region?",
        "What is the average units by product?",
    ]
    assert suggest_questions([{"name": "n", "type": "integer", "unique": 5}], 5) == [
        "What are the minimum, maximum and average of n?"
    ]


def test_suggestions_do_not_group_by_date_text_columns():
    cols = [
        {"name": "order_date", "type": "text", "unique": 20},
        {"name": "region", "type": "text", "unique": 4},
        {"name": "units", "type": "integer", "unique": 50},
    ]
    qs = suggest_questions(cols, 100)
    assert qs and not any("per order_date" in q or "by order_date" in q for q in qs)


def test_iso_date_strings_are_typed_as_date_with_min_and_max(tmp_path):
    f = tmp_path / "d.csv"
    f.write_text("order_date,region\n2025-01-10,N\n2025-03-02,S\n,N\n")
    cols = {c["name"]: c for c in summarize(f)["columns"]}
    assert cols["order_date"]["type"] == "date"
    assert (cols["order_date"]["min"], cols["order_date"]["max"]) == ("2025-01-10", "2025-03-02")
    assert cols["region"]["type"] == "text"


def test_mixed_date_like_and_other_text_stays_text(tmp_path):
    f = tmp_path / "d.csv"
    f.write_text("when\n2025-01-10\nsoon\n")
    assert summarize(f)["columns"][0]["type"] == "text"


def test_infinite_values_are_counted_and_left_out_of_min_max_mean(tmp_path):
    f = tmp_path / "i.csv"
    f.write_text("v\n1\n3\ninf\n")
    col = summarize(f)["columns"][0]
    assert col["nonfinite"] == 1 and (col["min"], col["max"], col["mean"]) == (1.0, 3.0, 2.0)


def test_impossible_dates_are_not_typed_as_date(tmp_path):
    f = tmp_path / "t.csv"
    f.write_text("d,region\n2024-13-45,N\n2025-02-30,S\n")
    cols = {c["name"]: c for c in summarize(f)["columns"]}
    assert cols["d"]["type"] == "text"
    g = tmp_path / "u.csv"
    g.write_text("d,region\n2024-02-29,N\n2025-01-10 08:30:00,S\n")
    assert {c["name"]: c for c in summarize(g)["columns"]}["d"]["type"] == "date"
