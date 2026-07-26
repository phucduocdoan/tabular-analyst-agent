"""Prompt schema mode + memory compaction."""
from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage

from agents.tabular_agent.utils import compact_messages
from agents.tabular_agent.prompt import (
    COMPETITION_QUERY_PLAN_PROMPT,
    ORCHESTRATE_PROMPT,
    _QUERY_PLAN_FIELDS,
    get_data_rules,
    get_parser_prompt,
    get_repl_system,
)


def test_repl_system_injects_domain_rules_only_for_bctc():
    general = get_repl_system("general", "")
    bctc = get_repl_system("bctc", "")

    assert "BCTC" not in general
    assert "BCTC" in bctc
    assert "nam_truoc" not in get_data_rules("bctc")
    assert "nam_truoc" not in get_parser_prompt("bctc")


def test_chat_and_competition_share_query_planning_prompt_block():
    assert _QUERY_PLAN_FIELDS in ORCHESTRATE_PROMPT
    assert _QUERY_PLAN_FIELDS in COMPETITION_QUERY_PLAN_PROMPT
    assert "có ai tên Sơn không" in _QUERY_PLAN_FIELDS
    assert "danh sách khách hàng họ tên" in _QUERY_PLAN_FIELDS


def test_compact_messages_short_history_unchanged():
    messages = [HumanMessage(content="xin chào"), AIMessage(content="chào bạn")]
    compacted = compact_messages(messages, max_turns=6)
    assert [m.content for m in compacted] == ["xin chào", "chào bạn"]


def test_compact_messages_keeps_latest_turns():
    messages = []
    for i in range(5):
        messages.extend([HumanMessage(content=f"q{i}"), AIMessage(content=f"a{i}")])

    compacted = compact_messages(messages, max_turns=2)
    assert [m.content for m in compacted] == ["q3", "a3", "q4", "a4"]
