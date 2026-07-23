from __future__ import annotations

from typing import Annotated, Any

from agents.base.state import AgentState


def _merge_debug(left: dict, right: dict) -> dict:
    return {**(left or {}), **(right or {})}


class TabularState(AgentState, total=False):
    # per-turn: intent classification
    intent:              str          # "analysis" | "chitchat" | "clarification"

    # per-turn: query enrichment
    rewritten_query:     str
    hypothetical_answer: str          # HyDE: embed answer instead of question
    multi_queries:       list[str]    # 3-4 biến thể query cho multi-query retrieval

    # per-turn: retrieval
    retrieved_files:     list[dict]   # [{csv_path, description, score}]

    # per-turn: execution tracking
    attempt:             int
    last_code:           str | None
    last_result:         Any          # any JSON-serializable (numeric, str, list, dict)
    last_error:          str | None   # fed into self_correct_node
    tool_guard_count:    int          # number of no-tool END guards used

    # observability — merged across nodes (not replaced)
    debug:               Annotated[dict[str, Any], _merge_debug]
