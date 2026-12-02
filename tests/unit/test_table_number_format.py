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
