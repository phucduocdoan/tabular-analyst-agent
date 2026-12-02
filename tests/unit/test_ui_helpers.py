"""static/lib.js pure helpers (runs the real file with node): answer check, CSV, chart, code highlight, sidebar."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

LIB_JS = Path(__file__).resolve().parents[2] / "static" / "lib.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def _run(expr: str):
    out = subprocess.run(
        ["node", "-e", f"const L = require({json.dumps(str(LIB_JS))}); console.log(JSON.stringify({expr}))"],
        capture_output=True, text=True, check=True, env={**os.environ, "TZ": "UTC"},
    )
    return json.loads(out.stdout)


STEPS = '[{name:"Step 1: pandas code",status:"ok",content:"region units\\nEast 1234\\nshare 53.96"}]'


def test_answer_check_counts_numbers_found_in_pandas_output():
    assert _run(f'L.answerCheck("East has **1,234** units (53.96%).", {STEPS})') == {"matched": 2, "total": 2}


def test_answer_check_flags_numbers_missing_from_output():
    assert _run(f'L.answerCheck("East has 9999 units.", {STEPS})') == {"matched": 0, "total": 1}


def test_answer_check_hidden_without_numbers_or_steps():
    assert _run(f'L.answerCheck("No numbers here", {STEPS})') is None
    assert _run('L.answerCheck("1,234", [])') is None


def test_answer_numbers_ignore_list_numbering():
    raws = [n["raw"] for n in _run('L.answerNumbers("1. first\\n2. second has 42")')]
    assert raws == ["42"]


def test_table_to_csv_quotes_commas_and_quotes():
    assert _run('L.tableToCsv(["a","b"], [["x,y","say \\"hi\\""],["1","2"]])') == 'a,b\n"x,y","say ""hi"""\n1,2'


def test_parse_blocks_splits_text_and_tables():
    blocks = _run('L.parseBlocks("Hi\\n\\n| a | b |\\n|---|---|\\n| 1 | 2 |\\n\\n- one")')
    assert [b["type"] for b in blocks] == ["text", "table", "text"]
    assert blocks[1]["head"] == ["a", "b"] and blocks[1]["rows"] == [["1", "2"]]


def test_inline_parts_bold():
    assert _run('L.inlineParts("a **b** c")') == [
        {"text": "a ", "bold": False}, {"text": "b", "bold": True}, {"text": " c", "bold": False}]


def test_chart_data_parses_thousands_and_rejects_text_columns():
    d = _run('L.chartData(["p","u"], [["A","1,200"],["B","300"]])')
    assert d["labels"] == ["A", "B"] and d["values"] == [1200, 300]
    assert _run('L.chartData(["p","u"], [["A","x"]])') is None


def test_chart_data_limits_bars():
    rows = json.dumps([[f"r{i}", str(i + 1)] for i in range(30)])
    d = _run(f'L.chartData(["p","u"], {rows})')
    assert len(d["labels"]) == 12 and d["total"] == 30


def test_chart_svg_escapes_labels():
    svg = _run('L.chartSvg(L.chartData(["p","u"], [["<b>","5"],["B","10"]]))')
    assert "<b>" not in svg and "&lt;b&gt;" in svg


def test_highlight_python_tokens_are_raw_text():
    toks = _run('L.highlightPython("x = 1 # c\\nprint(\\"a<b\\")")')
    assert ["n", "1"] in toks and ["c", "# c"] in toks and ["k", "print"] in toks
    assert ["s", '"a<b"'] in toks  # escaped when rendered, not here


def test_duration_and_bytes():
    assert _run("[L.fmtDuration(50), L.fmtDuration(12000), L.fmtDuration(125000)]") == ["<0.1 s", "12.0 s", "2 m 5 s"]
    assert _run("[L.fmtBytes(500), L.fmtBytes(2048), L.fmtBytes(3*1048576)]") == ["500 B", "2.0 KB", "3.0 MB"]


def test_split_match_is_case_insensitive():
    assert _run('L.splitMatch("Revenue by region", "rev")') == [
        {"text": "Rev", "hit": True}, {"text": "enue by region", "hit": False}]
    assert _run('L.splitMatch("abc", "")') == [{"text": "abc", "hit": False}]


def test_group_threads_by_day():
    threads = '[{id:1,created_at:"2026-06-10 08:00:00"},{id:2,created_at:"2026-06-09 08:00:00"},{id:3,created_at:"2026-06-05 08:00:00"},{id:4,created_at:"2026-01-01 08:00:00"}]'
    groups = _run(f"L.groupThreads({threads}, Date.UTC(2026,5,10,12))")
    assert [(g["label"], [t["id"] for t in g["items"]]) for g in groups] == [
        ("Today", [1]), ("Yesterday", [2]), ("Previous 7 days", [3]), ("Older", [4])]


def test_thread_markdown_has_steps_and_output():
    md = _run('L.threadToMarkdown("T", [{role:"user",text:"q"},{role:"assistant",text:"a",steps:[{name:"Step 1: pandas code",input:"df.sum()",content:"3",status:"ok"}]}])')
    assert md.startswith("# T") and "## You" in md and "```python\ndf.sum()\n```" in md and md.rstrip().endswith("a")


def test_followups_skip_date_columns_as_categories():
    ctx = '{columns:[{name:"order_date",type:"text",unique:20},{name:"region",type:"text",unique:4},{name:"units",type:"integer",unique:50}],rows:100}'
    qs = _run(f"L.followups({ctx})")
    assert qs and not any("per order_date" in q or "by order_date" in q for q in qs)


def test_output_matches_finds_exact_and_rounded_values():
    out = "share 53.9573\nunits 1,234\nunits 12340"
    assert _run(f'L.outputMatches({json.dumps(out)}, {{value: 1234, decimals: 0}})') == [{"start": 20, "end": 25}]
    assert _run(f'L.outputMatches({json.dumps(out)}, {{value: 53.96, decimals: 2}})') == [{"start": 6, "end": 13}]
    assert _run(f'L.outputMatches({json.dumps(out)}, {{value: 99, decimals: 0}})') == []


def test_number_of_parses_shown_numbers_only():
    assert _run('L.numberOf("6,440")') == {"value": 6440, "decimals": 0}
    assert _run('L.numberOf("53.96%")') == {"value": 53.96, "decimals": 2}
    assert _run('L.numberOf("Gizmo")') is None


def test_split_ranges():
    assert _run('L.splitRanges("ab12cd", [{start: 2, end: 4}])') == [
        {"text": "ab", "hit": False}, {"text": "12", "hit": True}, {"text": "cd", "hit": False}]


def test_sort_rows_numeric_aware_with_empties_last():
    rows = '[["a","10"],["b","9"],["c",""],["d","1,200"]]'
    assert [r[0] for r in _run(f'L.sortRows({rows}, 1, "asc", true)')] == ["b", "a", "d", "c"]
    assert [r[0] for r in _run(f'L.sortRows({rows}, 1, "desc", true)')] == ["d", "a", "b", "c"]
    # as text the same column sorts "10" before "9"
    assert [r[0] for r in _run(f'L.sortRows({rows}, 1, "asc", false)')][:3] == ["d", "a", "b"]
