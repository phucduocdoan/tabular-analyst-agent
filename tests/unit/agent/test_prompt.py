"""Prompt schema mode + memory compaction."""
from __future__ import annotations

import json

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agents.tabular_agent.helpers import compact_messages
from agents.tabular_agent.prompt import (
    get_agent_prompt,
    get_codegen_rules,
    get_parser_prompt,
)


def test_agent_prompt_injects_domain_rules_only_for_bctc():
    general_agent = get_agent_prompt("general")
    bctc_agent = get_agent_prompt("bctc")

    assert "nam_truoc" not in general_agent
    assert "BCTC" not in general_agent
    assert "BCTC" in bctc_agent
    assert "nam_truoc" not in bctc_agent
    assert "ma_so'] == 300.0" not in bctc_agent
    assert "nam_truoc" not in get_codegen_rules("bctc")
    assert "nam_truoc" not in get_parser_prompt("bctc")


def test_compact_messages_short_history_unchanged():
    messages = [HumanMessage(content="xin chào"), AIMessage(content="chào bạn")]
    compacted = compact_messages(messages, max_turns=6, max_tool_chars=2000, max_stdout_chars=4000)
    assert [m.content for m in compacted] == ["xin chào", "chào bạn"]


def test_compact_messages_keeps_latest_turns():
    messages = []
    for i in range(5):
        messages.extend([HumanMessage(content=f"q{i}"), AIMessage(content=f"a{i}")])

    compacted = compact_messages(messages, max_turns=2, max_tool_chars=2000, max_stdout_chars=4000)
    assert [m.content for m in compacted] == ["q3", "a3", "q4", "a4"]


def test_compact_messages_keeps_current_tool_call_pair():
    messages = [
        HumanMessage(content="old"),
        AIMessage(content="old answer"),
        HumanMessage(content="current"),
        AIMessage(
            content="",
            tool_calls=[{
                "name": "execute_python",
                "args": {"code": "print(1)"},
                "id": "call_1",
                "type": "tool_call",
            }],
        ),
        ToolMessage(
            content=json.dumps({"stdout": "1\n", "stderr": "", "exit_code": 0}),
            name="execute_python",
            tool_call_id="call_1",
        ),
    ]

    compacted = compact_messages(messages, max_turns=1, max_tool_chars=2000, max_stdout_chars=4000)

    assert len(compacted) == 3
    assert compacted[0].content == "current"
    assert compacted[1].tool_calls[0]["id"] == "call_1"
    assert compacted[2].tool_call_id == "call_1"


def test_compact_messages_truncates_execute_python_stdout():
    original_stdout = "x" * 100
    messages = [
        HumanMessage(content="run code"),
        ToolMessage(
            content=json.dumps({"stdout": original_stdout, "stderr": "", "exit_code": 0}),
            name="execute_python",
            tool_call_id="call_1",
        ),
    ]

    compacted = compact_messages(messages, max_turns=1, max_tool_chars=2000, max_stdout_chars=10)
    payload = json.loads(compacted[-1].content)

    assert payload["exit_code"] == 0
    assert payload["stdout"].startswith("x" * 10)
    assert "truncated stdout" in payload["stdout"]
    assert messages[-1].content == json.dumps({"stdout": original_stdout, "stderr": "", "exit_code": 0})


def test_compact_messages_truncates_long_profile_result():
    messages = [
        HumanMessage(content="profile file"),
        ToolMessage(
            content="profile:" + ("x" * 100),
            name="profile_file",
            tool_call_id="call_1",
        ),
    ]

    compacted = compact_messages(messages, max_turns=1, max_tool_chars=20, max_stdout_chars=4000)

    assert compacted[-1].content.startswith("profile:")
    assert "truncated tool result" in compacted[-1].content
    assert len(compacted[-1].content) < len(messages[-1].content)
