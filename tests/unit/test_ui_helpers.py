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
    assert _run('L.numberOf("6,440")') == {"value": 6440, "decimals": 0, "pct": False}
    assert _run('L.numberOf("53.96%")') == {"value": 53.96, "decimals": 2, "pct": True}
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


def _hits(output: str, value: float, decimals: int = 0, pct: bool = False) -> int:
    return _run(f"L.outputMatches({json.dumps(output)}, {{value:{value},decimals:{decimals},pct:{str(pct).lower()}}}).length")


@pytest.mark.parametrize("output,value", [
    ("2024-01-15", -15), ("2024-01-15", 15), ("Q4 results", 4), ("revenue_2024", 2024),
    ("(2019,3)", 20193), ("1,2,3", 123),
])
def test_output_numbers_are_not_matched_inside_other_tokens(output, value):
    assert _hits(output, value) == 0


def test_output_numbers_still_match_plain_and_grouped_values():
    assert _hits("East 1,234.5 units", 1234.5, 1) == 1
    assert _hits("0  North  6440", 6440) == 1
    assert _hits("delta -15", -15) == 1


def test_answer_numbers_skip_comma_lists_and_read_grouped_values():
    assert [n["raw"] for n in _run('L.answerNumbers("values 1,2,3 and 6,440")')] == ["6,440"]


def test_percent_matches_the_fraction_in_the_output():
    assert _hits("share 0.5396", 53.96, 2, pct=True) == 1
    assert _hits("share 0.5396", 53.96, 2, pct=False) == 0
    assert _run('L.numberOf("53.96%")')["pct"] is True


def test_number_cells_are_strict():
    assert _run('L.numberOf("1.2.3")') is None
    assert _run('L.numberOf("1,2,3")') is None
    assert _run('L.numberOf("1,234.50")')["value"] == 1234.5
    assert _run('L.numberOf(".5")')["value"] == 0.5


def test_chart_small_values_do_not_all_show_zero():
    svg = _run('L.chartSvg({labelHeader:"a",valueHeader:"b",total:2,labels:["x","y"],values:[0.001,0.003]})')
    assert ">0.003<" in svg and ">0.001<" in svg


def test_csv_export_guards_formulas_and_quotes_carriage_returns():
    out = _run('L.tableToCsv(["a","b"], [["=SUM(A1)","-5"],["+1+1","x\\ry"],["@cmd","ok"]])')
    assert out.split("\n")[1] == "'=SUM(A1),-5"
    assert "'+1+1" in out and '"x\ry"' in out and "'@cmd" in out


@pytest.mark.parametrize("ms,text", [(59960, "1 m 0 s"), (119700, "2 m 0 s"), (59900, "59.9 s"), (61000, "1 m 1 s"), (50, "<0.1 s")])
def test_duration_rounding_carries(ms, text):
    assert _run(f"L.fmtDuration({ms})") == text


def test_markdown_fence_is_longer_than_backticks_in_the_content():
    md = _run('L.threadToMarkdown("t", [{role:"assistant",text:"a",steps:[{name:"Step 1: pandas code",input:"print(1)",content:"x ```` y",status:"ok"}]}])')
    assert "`````text" in md


def _check(answer, output):
    return _run(f'L.answerCheck({json.dumps(answer)}, [{{name:"Step 1: pandas code",status:"ok",content:{json.dumps(output)}}}])')


def test_answer_numbers_do_not_match_parts_of_dates_or_ranges():
    assert _check("Total 2024 units", "last_order 2024-03-15") == {"matched": 0, "total": 1}
    assert _check("Total 3 units", "range 3-5") == {"matched": 0, "total": 1}
    assert _check("Total 15 units", "date 15/03/2024") == {"matched": 0, "total": 1}
    assert _check("Total 2024 units", "year 2024") == {"matched": 1, "total": 1}
    assert _check("Net -5 units", "delta -5") == {"matched": 1, "total": 1}


def test_whole_number_and_spaced_percentages_match_the_fraction():
    out = "share 0.5396"
    assert _check("Share is 54%.", out) == {"matched": 1, "total": 1}
    assert _check("Share is 53.96 %.", out) == {"matched": 1, "total": 1}
    assert _check("Share is 53.96%.", out) == {"matched": 1, "total": 1}
    assert _check("Share is 60%.", out) == {"matched": 0, "total": 1}
    assert _check("Count is 54 items.", out) == {"matched": 0, "total": 1}  # not a percentage: no rounding of whole numbers


def test_csv_leaves_placeholders_and_negative_numbers_but_quotes_formulas():
    assert _run('L.tableToCsv(["a","b","c","d"], [["-", "-12.5", "=SUM(A1)", "-cmd"]])') == "a,b,c,d\n-,-12.5,'=SUM(A1),'-cmd"


def test_export_shows_the_user_facing_stopped_line_never_the_model_note():
    out = _run('L.threadToMarkdown("T", [{role:"user",text:"q"},{role:"assistant",text:"Stopped before an answer.",stopped:true},'
               '{role:"user",text:"q2"},{role:"assistant",text:"Ended with an error before an answer.",stopped:true,failed:true}])')
    assert "Stopped before an answer." in out and "Ended with an error before an answer." in out
    assert "Do not answer" not in out


def test_answer_check_boundaries_codes_times_and_exponents():
    assert _check("Qty 1234", "item SKU-1234") == {"matched": 0, "total": 1}
    assert _check("Value 5", "x 1.5e-05") == {"matched": 0, "total": 1}
    assert _check("Hour 10", "at 10:30:00") == {"matched": 0, "total": 1}
    assert _check("Hour 10", "count 10") == {"matched": 1, "total": 1}


def test_whole_percent_rounds_only_the_fraction():
    assert _check("Share is 54%", "share 53.6") == {"matched": 0, "total": 1}
    assert _check("Share is 54%", "share 0.5396") == {"matched": 1, "total": 1}
    assert _check("Share is 54\u00a0%", "share 0.5396") == {"matched": 1, "total": 1}
    assert _check("Share is 54   %", "share 0.5396") == {"matched": 1, "total": 1}
    assert _check("Share is 53.6%", "share 53.6") == {"matched": 1, "total": 1}


def test_answer_check_colon_only_blocks_times():
    assert _check("Total 6440", '{"Gizmo":6440}') == {"matched": 1, "total": 1}
    assert _check("Total:6440", "Total 6440") == {"matched": 1, "total": 1}
    assert _check("Total 6440", "Total:6440") == {"matched": 1, "total": 1}
    assert _check("Opens 10:30", "10:30 6440") is None  # a time is not a number


def test_answer_check_colon_blocks_only_standalone_short_numbers():
    for text in ("Q1:6440", "Region1:6440", "2023:6440", "{2023:6440}"):
        assert _check("Total 6440", text) == {"matched": 1, "total": 1}, text
        assert _check(text, "6440") == {"matched": 1, "total": 1}, text
    assert _check("Opens 10:30", "10:30:00 6440") is None
    assert _check("Hour 30", "at 10:30") == {"matched": 0, "total": 1}
    assert _check("Ratio 3:1", "Ratio 3:1") is None
