"""static/format.js: thousands separators in answer tables (runs the real file with node)."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

FORMAT_JS = Path(__file__).resolve().parents[2] / "static" / "format.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def _run(expr: str):
    out = subprocess.run(
        ["node", "-e", f"const {{fmtCell, fmtColumn}} = require({json.dumps(str(FORMAT_JS))}); console.log(JSON.stringify({expr}))"],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout)


@pytest.mark.parametrize("raw,shown", [
    ("6440", "6,440"), ("1234567", "1,234,567"), ("-12500", "-12,500"), ("53.96", "53.96"),
    ("12345.67", "12,345.67"), ("38.1%", "38.1%"), ("1500%", "1,500%"), ("999", "999"),
    ("3,195", "3,195"), ("2025-06", "2025-06"), ("007123", "007123"), ("Gizmo", "Gizmo"), ("", ""),
])
def test_cell_format(raw, shown):
    assert _run(f"fmtCell({json.dumps(raw)})") == shown


def test_year_columns_and_id_headers_are_left_alone():
    assert _run('fmtColumn("Year", ["2023", "2024"])') == ["2023", "2024"]
    assert _run('fmtColumn("when", ["2023", "2024"])') == ["2023", "2024"]  # all years, whatever the title
    assert _run('fmtColumn("order_id", ["10234", "10235"])') == ["10234", "10235"]
    assert _run('fmtColumn("Customer ID", ["10234"])') == ["10234"]
    assert _run('fmtColumn("Revenue", ["6440", "2024", "53.96"])') == ["6,440", "2,024", "53.96"]


@pytest.mark.parametrize("header,cell", [
    ("OrderID", "10234"), ("CustomerID", "10234"), ("zip_code", "10001"), ("product_code", "123456"), ("SKU", "100234"),
    ("Invoice No", "20240615"), ("phone_number", "84901234567"), ("Mã đơn hàng", "123456"), ("order-id", "10234"),
    ("Postal Code", "10001"), ("account_no", "12345678"), ("Năm", "2023"), ("Tháng", "1234"), ("SĐT", "84901234567"),
])
def test_identifier_headers_are_left_alone(header, cell):
    assert _run(f"fmtColumn({json.dumps(header)}, [{json.dumps(cell)}])") == [cell]


def test_year_column_survives_a_total_row_and_empty_cells():
    assert _run('fmtColumn("Năm", ["2023", "2024", "Tổng"])') == ["2023", "2024", "Tổng"]
    assert _run('fmtColumn("when", ["2023", "", "2024", "Total"])') == ["2023", "", "2024", "Total"]
    assert _run('fmtColumn("Revenue", ["6440", "Total"])') == ["6,440", "Total"]


def test_plus_prefixed_and_leading_zero_values_are_not_formatted():
    assert _run('fmtCell("+84901234567")') == "+84901234567"
    assert _run('fmtCell("0901234567")') == "0901234567"
    assert _run('fmtCell("-12500")') == "-12,500"


@pytest.mark.parametrize("header,cell,shown", [
    ("Number of orders", "12345", "12,345"), ("Account balance", "1234567", "1,234,567"),
    ("Invoice total", "1234567", "1,234,567"), ("Số lượng", "12345", "12,345"),
    ("Order number", "1234567", "1234567"), ("Số hóa đơn", "1234567", "1234567"), ("Số điện thoại", "84901234567", "84901234567"),
    ("Mã khách", "12345", "12345"), ("Account Number", "12345678", "12345678"),
])
def test_only_id_like_headers_skip_separators(header, cell, shown):
    assert _run(f"fmtColumn({json.dumps(header)}, [{json.dumps(cell)}])") == [shown]


def test_a_column_with_decimals_or_out_of_range_values_is_not_a_year_column():
    assert _run('fmtColumn("Revenue", ["1999", "2050.75", "2010"])') == ["1,999", "2,050.75", "2,010"]
    assert _run('fmtColumn("Revenue", ["1999", "2010", "2500"])') == ["1,999", "2,010", "2,500"]
    assert _run('fmtColumn("when", ["1999", "2010"])') == ["1999", "2010"]


@pytest.mark.parametrize("header,cell,shown", [
    ("Số đơn hàng", "12345", "12,345"), ("Số hoá đơn", "1234567", "1234567"), ("Số hóa đơn", "1234567", "1234567"),
    ("Invoice No.", "20240615", "20240615"), ("Order No.", "123456", "123456"),
    ("Total number", "12345", "12,345"), ("Average number", "12345", "12,345"),
])
def test_review_header_cases(header, cell, shown):
    assert _run(f"fmtColumn({json.dumps(header)}, [{json.dumps(cell)}])") == [shown]


def test_year_check_counts_only_plain_numbers():
    assert _run('fmtColumn("Release", ["2023", "2024 (est.)"])') == ["2023", "2024 (est.)"]
    assert _run('fmtColumn("Release", ["2023", "2024 (est.)"])') != ["2,023", "2024 (est.)"]
    assert _run('fmtColumn("Revenue", ["2023", "5000"])') == ["2,023", "5,000"]
