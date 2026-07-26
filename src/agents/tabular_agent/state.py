from __future__ import annotations

from typing import Annotated, Any

from agents.base.state import AgentState
from schemas.retrieval import RetrievedTable


def _merge_debug(left: dict, right: dict) -> dict:
    return {**(left or {}), **(right or {})}


class TabularState(AgentState, total=False):
    session_id:          str

    # per-turn: orchestration
    intent:              str          # "analysis" | "chitchat"
    resolved_question:   str          # self-contained question from plan_node
    direct_answer:       str          # answer from orchestration when no data path is needed

    # per-turn: query enrichment
    rewritten_query:     str
    hypothetical_answer: str          # HyDE: embed answer instead of question
    multi_queries:       list[str]    # 3-4 biến thể query cho multi-query retrieval
    retrieval_decision:  str          # "retrieve_new" | "reuse_previous" | "no_data_needed"

    # per-turn: retrieval
    reuse_files:         bool         # plan_node hint: skip retrieval if True
    retrieved_files:     list[RetrievedTable]

    # per-turn: execution tracking
    last_code:           str | None
    last_result:         Any          # any JSON-serializable (numeric, str, list, dict)
    last_error:          str | None
    last_evidence:       str
    last_source_files:   list[str]
    last_repl_steps:     int          # number of run_code calls in the REPL loop

    # observability — merged across nodes (not replaced)
    debug:               Annotated[dict[str, Any], _merge_debug]
