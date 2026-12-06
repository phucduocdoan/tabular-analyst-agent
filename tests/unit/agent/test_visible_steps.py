"""Reply language rule, fixed strings, table allowance, and the step events emitted by solve_node."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph

from agents.tabular_agent.lang import is_vietnamese, pick
from agents.tabular_agent.node import (
    make_direct_answer_node,
    make_format_answer_node,
    make_no_files_node,
    make_solve_node,
)
from agents.tabular_agent.prompt import (
    NO_FILES_ANSWER,
    NO_FILES_ANSWER_EN,
    get_format_answer_system,
)
from agents.tabular_agent.state import TabularState
from agents.tabular_agent.utils import message_text, scrub_paths
from schemas.retrieval import RetrievedTable


@pytest.mark.parametrize("question,vi", [
    ("What is revenue of the Hà Nội branch?", False),
    ("Show rows where city = Đà Nẵng", False),
    ("Average price of café items?", False),
    ("doanh thu thang 3 bao nhieu", True),
    ("What is the total number of units sold?", False),
    ("Tổng doanh thu của khu vực East là bao nhiêu?", True),
    ("So ban hay bang", False),
    ("tong doanh thu theo san pham", True),
    ("", False),
])
def test_fixed_string_language_detector(question, vi):
    assert is_vietnamese(question) is vi
    assert pick(question, "vi", "en") == ("vi" if vi else "en")


def test_no_files_answer_follows_question_language():
    node = make_no_files_node()
    vi = node({"messages": [HumanMessage(content="Doanh thu là bao nhiêu?")]})
    en = node({"messages": [HumanMessage(content="What is the revenue?")]})
    assert vi["messages"][0].content == NO_FILES_ANSWER
    assert en["messages"][0].content == NO_FILES_ANSWER_EN


def test_direct_answer_fallback_follows_question_language():
    node = make_direct_answer_node()
    assert "Mình" in node({"messages": [HumanMessage(content="xin chào bạn ơi")]})["messages"][0].content
    assert "I can help" in node({"messages": [HumanMessage(content="hello")]})["messages"][0].content


def test_format_answer_prompt_is_language_neutral_and_allows_pipe_tables():
    system = get_format_answer_system("general")
    assert "tiếng Anh → trả lời tiếng Anh" in system
    assert "bảng markdown dạng pipe" in system
    assert "không in đậm" in system


def test_format_answer_node_does_not_force_a_reply_language():
    model = MagicMock()
    model.ainvoke = AsyncMock(return_value=AIMessage(content="ok"))
    node = make_format_answer_node(model, "general")
    asyncio.run(node({
        "messages": [HumanMessage(content="Sản phẩm nào bán chạy?")],
        "last_result": 1, "last_evidence": "", "last_source_files": [], "last_error": None,
    }))
    assert "Ngôn ngữ trả lời" not in model.ainvoke.await_args.args[0][1].content


def _ai_call(code: str, call_id: str) -> AIMessage:
    msg = AIMessage(content="")
    msg.tool_calls = [{"name": "run_code", "args": {"code": code}, "id": call_id, "type": "tool_call"}]
    return msg


def _payload(**kw) -> str:
    base = {"exit_code": 0, "stdout": "", "stderr": "", "has_result": False, "result": None}
    return json.dumps({**base, **kw})


async def _run_solve(execute_side_effect, model_calls=None, question="Total revenue?", tables=None):
    """Run solve_node alone; returns (custom events as (name, data), graph output, raised exception)."""
    bound = MagicMock()
    bound.ainvoke = AsyncMock(side_effect=model_calls or [_ai_call("result = x", "c1"), _ai_call("result = 10", "c2")])
    model = MagicMock()
    model.bind_tools = MagicMock(return_value=bound)
    profile = json.dumps({"exit_code": 0, "stdout": json.dumps({"sheets": [{"format": "csv", "columns": []}]}), "stderr": ""})
    if tables is None:
        tables = [RetrievedTable(doc_id="sales", csv_path="data/sales.csv", score=1.0, report_type="")]

    events, output, error = [], None, None
    with patch("agents.tabular_agent.node.profile_file_core", new=AsyncMock(return_value=profile)), \
         patch("agents.tabular_agent.node.execute_python_code", new=AsyncMock(side_effect=execute_side_effect)):
        graph = StateGraph(TabularState)
        graph.add_node("solve", make_solve_node(model, {}, "general"))
        graph.add_edge(START, "solve")
        graph.add_edge("solve", END)
        app = graph.compile()
        inputs = {"messages": [HumanMessage(content=question)], "session_id": "s1", "retrieved_files": tables}
        try:
            async for e in app.astream_events(inputs, version="v2"):
                if e["event"] == "on_custom_event":
                    events.append((e["name"], e["data"]))
                elif e["event"] == "on_chain_end" and (e.get("metadata") or {}).get("langgraph_node") == "solve":
                    output = e["data"].get("output")
        except Exception as exc:  # noqa: BLE001
            error = exc
    return events, output, error


async def _collect_step_events(execute_side_effect, model_calls=None):
    return (await _run_solve(execute_side_effect, model_calls))[0]


def test_solve_emits_file_and_failing_then_fixed_steps():
    events = asyncio.run(_collect_step_events([
        _payload(exit_code=1, stderr="NameError: name 'x' is not defined"),
        _payload(stdout="10\n", has_result=True, result=10),
    ]))
    names = [n for n, _ in events]
    assert names == ["step_start", "step_result"] * 3

    file_start, file_result, s1_start, s1_result, s2_start, s2_result = (d for _, d in events)
    assert file_start["title"] == "Selected file: sales.csv"
    assert file_result["content"] == "data/sales.csv"

    assert s1_start["title"] == "Step 1: pandas code"
    assert s1_start["content"] == "result = x"
    assert s1_result["id"] == s1_start["id"]
    assert s1_result["status"] == "error"
    assert "NameError" in s1_result["content"]

    assert s2_start["title"] == "Step 2: pandas code (fix after error)"
    assert s2_start["content"] == "result = 10"
    assert s2_result["status"] == "ok"
    assert s2_result["content"] == "10"  # the code printed its result bare, so no server line is added


def test_solve_truncates_long_code_and_output():
    long = "x" * 20_000
    events = asyncio.run(_collect_step_events([
        _payload(stdout=long, has_result=True, result=1),
    ]))
    start = next(d for n, d in events if n == "step_start" and d["id"] == "step-1")
    result = next(d for n, d in events if n == "step_result" and d["id"] == "step-1")
    assert len(result["content"]) < 3200
    assert "truncated" in result["content"]


def test_solve_truncates_long_code():
    code = "# " + "y" * 20_000 + "\nresult = 1"
    events = asyncio.run(_collect_step_events([_payload(has_result=True, result=1)], [_ai_call(code, "c1")]))
    start = next(d for n, d in events if n == "step_start" and d["id"] == "step-1")
    assert len(start["content"]) < 4200
    assert "truncated" in start["content"]


def test_warning_only_stderr_is_not_an_error_step():
    events = asyncio.run(_collect_step_events(
        [_payload(stderr="FutureWarning: something", stdout="10\n", has_result=True, result=10)],
        [_ai_call("result = 10", "c1")],
    ))
    result = next(d for n, d in events if n == "step_result" and d["id"] == "step-1")
    assert result["status"] == "ok"
    assert "FutureWarning" in result["content"]


def test_raising_step_code_still_emits_an_error_result():
    events, _, error = asyncio.run(_run_solve([RuntimeError("sandbox died")], [_ai_call("result = 1", "c1")]))
    assert isinstance(error, RuntimeError)
    result = next(d for n, d in events if n == "step_result" and d["id"] == "step-1")
    assert result["status"] == "error"
    assert "sandbox died" in result["content"]


def test_solve_error_answer_is_in_node_output_for_streaming():
    _, output, _ = asyncio.run(_run_solve(
        [_payload(exit_code=1, stderr="boom")] * 10,
        [_ai_call("result = x", f"c{i}") for i in range(10)],
        question="Total revenue?",
    ))
    assert output["messages"][0].content.startswith("I tried to analyze")


def test_message_text_handles_string_and_block_content():
    assert message_text("hi") == "hi"
    assert message_text([{"type": "text", "text": "a"}, {"type": "tool_use", "id": "x"}, {"type": "text", "text": "b"}]) == "ab"
    assert message_text(None) == ""


def test_no_file_step_without_tables():
    events, _, _ = asyncio.run(_run_solve([], [], tables=[]))
    assert not any(d.get("id") == "file" for _, d in events)


_TB = (
    "Traceback (most recent call last):\n"
    '  File "/home/x/proj/workspaces/abc123/_agent_code.py", line 1, in <module>\n'
    "    net = kqkd['value'].values[0]\n"
    "NameError: name 'kqkd' is not defined"
)


def test_error_step_hides_absolute_paths_from_traceback():
    events = asyncio.run(_collect_step_events([
        _payload(exit_code=1, stderr=_TB),
        _payload(stdout="10\n", has_result=True, result=10),
    ]))
    err = next(d for n, d in events if n == "step_result" and d["id"] == "step-1")
    assert err["status"] == "error"
    assert "/home/x" not in err["content"]
    assert '<workspace>/_agent_code.py", line 1' in err["content"]
    assert "net = kqkd['value'].values[0]" in err["content"]
    assert "NameError: name 'kqkd' is not defined" in err["content"]


def test_exception_message_hides_absolute_paths():
    events = asyncio.run(_collect_step_events([FileNotFoundError("missing /home/x/data/a.csv here")]))
    err = next(d for n, d in events if n == "step_result" and d["id"] == "step-1")
    assert "/home/x" not in err["content"]
    assert "FileNotFoundError" in err["content"]


@pytest.mark.parametrize("text", [
    "data/sales.csv a/b/c 10/2/5 x = (a / b)",
    "x = 10 /2/3",
    "'Revenue /Cost/Ratio'",
    "see https://example.com/home/docs/a.html",
    "s3://bucket/home/x/data.csv",
])
def test_scrub_paths_keeps_non_paths(text):
    assert scrub_paths(text) == text


def test_scrub_paths_hides_paths():
    assert scrub_paths("open /home/x/proj/a.csv now") == "open <path>/a.csv now"
    assert scrub_paths('File "/home/my user/proj/x.py", line 1') == 'File "<path>/x.py", line 1'
    assert scrub_paths('File "/srv/app/workspaces/abc/_agent_code.py"') == 'File "<workspace>/_agent_code.py"'
    assert scrub_paths("C:\\Users\\x\\f.py") == "<path>/f.py"
    assert scrub_paths("/workspaces/abc/out/r.csv") == "<workspace>/out/r.csv"


def test_scrub_paths_after_colon_and_equals_and_extra_roots():
    assert scrub_paths("path:/home/ding/p/a.py") == "path:<path>/a.py"
    assert scrub_paths("PYTHONPATH=/opt/x/lib:/home/ding/p/a") == "PYTHONPATH=<path>/lib:<path>/a"
    for root in ("workspace", "Volumes", "media", "run", "nix"):
        assert scrub_paths(f"x /{root}/u/f.csv") == "x <path>/f.csv"


def test_scrub_paths_bare_home_dir_hides_username():
    assert scrub_paths("cwd /home/ding") == "cwd <path>"
    assert scrub_paths("cwd /Users/ding/") == "cwd <path>"
    assert scrub_paths("cwd /root") == "cwd <path>"
    assert "ding" not in scrub_paths("cd /home/ding && ls")


def test_index_failure_status_is_scrubbed():
    from api.routers import sessions as sessions_mod
    assert sessions_mod.scrub_paths("boom /home/x/p/a.csv") == "boom <path>/a.csv"


def test_stdout_is_scrubbed_in_step_result():
    events = asyncio.run(_collect_step_events([_payload(stdout="saved /home/x/p/out.csv\n", has_result=True, result=1)], [_ai_call("result = 1", "c1")]))
    res = next(d for n, d in events if n == "step_result" and d["id"] == "step-1")
    assert "/home/x" not in res["content"] and "<path>/out.csv" in res["content"]


def test_guard_execution_failed_hides_paths():
    from agents.tabular_agent.solve.guards import guard_result
    g = guard_result({"exit_code": 1, "stderr": _TB})
    assert "/home/x" not in g.error and "<workspace>/_agent_code.py" in g.error


def _step_content(payload):
    async def go():
        events, _, _ = await _run_solve([payload], model_calls=[_ai_call("result = 10", "c1")])
        return next(d["content"] for n, d in events if n == "step_result" and d.get("id") == "step-1")
    return asyncio.run(go())


def test_step_output_does_not_repeat_a_result_line_the_code_printed():
    assert _step_content(_payload(stdout="result = 10\n", has_result=True, result=10)) == "result = 10"
    assert _step_content(_payload(stdout="region units\n", has_result=True, result=10)) == "region units\n\nresult = 10"


@pytest.mark.parametrize("printed, result, result_str, result_repr", [
    ("result = Gizmo", "Gizmo", "Gizmo", "'Gizmo'"),
    ("result = ('VNM', 123)", ["VNM", 123], "('VNM', 123)", "('VNM', 123)"),
    ("result = {2023: 6440}", {"2023": 6440}, "{2023: 6440}", "{2023: 6440}"),
    ("  result = 6440  ", 6440, "6440", "np.int64(6440)"),
    ("result = np.int64(6440)", 6440, "6440", "np.int64(6440)"),
    ("result = a b\n0  1  2\n1  3  4", "a b\n0  1  2\n1  3  4", "a b\n0  1  2\n1  3  4", "DataFrame"),
])
def test_step_output_dedups_result_line_by_str_or_repr_of_the_original(printed, result, result_str, result_repr):
    payload = _payload(stdout=printed + "\n", has_result=True, result=result, result_str=result_str, result_repr=result_repr)
    assert _step_content(payload) == printed.strip()


def test_step_output_appends_result_line_when_nothing_printed_matches():
    payload = _payload(stdout="result = Widget\n", has_result=True, result="Gizmo", result_str="Gizmo", result_repr="'Gizmo'")
    assert _step_content(payload) == "result = Widget\n\nresult = 'Gizmo'"


def test_tool_message_result_line_is_scrubbed_of_paths():
    seen = []

    async def model(messages):
        seen.append(messages)
        return _ai_call("result = p", "c1")

    asyncio.run(_run_solve([_payload(has_result=True, result="/home/x/p/out.csv")], model_calls=model))
    tool_text = seen[0][-1].content
    assert "/home/x" not in tool_text and "<path>/out.csv" in tool_text


@pytest.mark.parametrize("printed", [
    "RESULT: [{'region': 'East', 'units': 126}]",
    "Result = [{'region': 'East', 'units': 126}]",
    "result: [{'region': 'East', 'units': 126}]",
    "Final result - [{'region': 'East', 'units': 126}]",
    "[{'region': 'East', 'units': 126}]",
])
def test_step_output_dedups_labelled_or_bare_printed_result(printed):
    res = [{"region": "East", "units": 126}]
    payload = _payload(stdout=f"evidence\n{printed}\n", has_result=True, result=res, result_str=str(res), result_repr=repr(res))
    assert _step_content(payload) == f"evidence\n{printed}"


def test_step_output_dedups_labelled_multiline_result():
    table = "a b\n0  1  2\n1  3  4"
    payload = _payload(stdout="RESULT: a b\n0  1  2\n1  3  4\n", has_result=True, result=table, result_str=table, result_repr="DataFrame")
    assert _step_content(payload) == "RESULT: a b\n0  1  2\n1  3  4"


def test_step_output_keeps_server_line_when_a_table_row_merely_ends_with_the_result():
    payload = _payload(stdout="0  North  50\n2  South  120\n", has_result=True, result=120, result_str="120", result_repr="120")
    assert _step_content(payload).endswith("result = 120")
    assert _step_content(payload).count("120") == 2


@pytest.mark.parametrize("printed, result", [
    ("result = 1120", 120), ("result = -5", 5), ("result = 0.5", 5), ("result = 2.5", 5), ("result = 1e5", 5),
    ("Results: 15", 5), ("result_2023", 23), ("results10", 10), ("The result is 1126", 126), ("Result is: 7", 126), ("Top result was 7 of 120", 120), ("result = East", "st"), ("Result rows: 120", 20),
])
def test_step_output_does_not_match_a_value_that_merely_ends_with_the_result(printed, result):
    payload = _payload(stdout=printed + "\n", has_result=True, result=result, result_str=str(result), result_repr=repr(result))
    assert _step_content(payload).endswith(f"result = {result!r}")


def test_bare_printed_result_counts_only_as_the_last_lines():
    kept = _payload(stdout="5\n10\n", has_result=True, result=5, result_str="5", result_repr="5")
    assert _step_content(kept) == "5\n10\n\nresult = 5"
    deduped = _payload(stdout="5\n10\n\n", has_result=True, result=10, result_str="10", result_repr="10")
    assert _step_content(deduped) == "5\n10"


@pytest.mark.parametrize("label", ["Kết quả:", "KẾT QUẢ =", "ket qua:", "Kết quả -"])
def test_step_output_dedups_vietnamese_result_label(label):
    payload = _payload(stdout=f"{label} 42\n", has_result=True, result=42, result_str="42", result_repr="42")
    assert _step_content(payload) == f"{label} 42"


@pytest.mark.parametrize("printed", ["The result is 126", "Result is: 126", "Kết quả là: 126", "ket qua la 126"])
def test_step_output_dedups_label_with_is_or_la(printed):
    payload = _payload(stdout=printed + "\n", has_result=True, result=126, result_str="126", result_repr="126")
    assert _step_content(payload) == printed


def test_long_path_result_printed_by_the_code_is_still_deduped():
    path = "/home/" + "u" * 60 + "/data/x.csv"
    payload = _payload(stdout=f"result = {path}\n", has_result=True, result=path, result_str=path, result_repr=repr(path))
    assert _step_content(payload) == "result = <path>/x.csv"


def test_result_line_is_scrubbed_of_paths():
    content = _step_content(_payload(has_result=True, result="/home/x/p/out.csv"))
    assert "/home/x" not in content and "<path>/out.csv" in content


def test_stored_tool_message_result_line_is_clipped_to_the_stdout_cap_before_scrubbing(monkeypatch):
    monkeypatch.setattr("agents.tabular_agent.node.settings.max_execute_python_stdout_chars", 100)
    seen, scrubbed = [], []  # seen: the message list the solve loop keeps (the model never reads this result line)
    import agents.tabular_agent.node as node_mod
    real = node_mod.scrub_paths

    def spy(text):
        scrubbed.append(len(text))
        return real(text)

    monkeypatch.setattr(node_mod, "scrub_paths", spy)

    async def model(messages):
        seen.append(messages)
        return _ai_call("result = big", "c1")

    asyncio.run(_run_solve([_payload(has_result=True, result=list(range(5000)))], model_calls=model))
    tool_message = seen[0][-1]
    assert tool_message.type == "tool"
    tool_text = tool_message.content
    assert len(tool_text) < 300 and "truncated" in tool_text
    assert max(scrubbed) < 300  # scrub_paths never sees the full result line
