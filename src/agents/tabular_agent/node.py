from __future__ import annotations

import asyncio
import json
from collections.abc import Callable

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from agents.tabular_agent.helpers import get_last_human_content
from agents.tabular_agent.prompt import (
    CHITCHAT_SYSTEM_PROMPT,
    FORMAT_ANSWER_PROMPT,
    HYDE_PROMPT,
    INTENT_PROMPT,
    MULTI_QUERY_PROMPT,
    NO_FILES_ANSWER,
    REWRITE_PROMPT,
    SOLVE_FAILED_ANSWER,
)
from agents.tabular_agent.state import TabularState
from config import settings


def make_intent_node(model) -> Callable:
    def intent_node(state: TabularState) -> dict:
        question = get_last_human_content(state["messages"])
        response = model.invoke([
            SystemMessage(content=INTENT_PROMPT),
            HumanMessage(content=question),
        ])
        intent = response.content.strip().lower()
        if intent not in ("analysis", "chitchat", "clarification"):
            intent = "analysis"
        return {"intent": intent, "debug": {"intent": intent}}
    return intent_node


def make_chitchat_node(model) -> Callable:
    def chitchat_node(state: TabularState) -> dict:
        response = model.invoke(
            [SystemMessage(content=CHITCHAT_SYSTEM_PROMPT)] + list(state["messages"])
        )
        return {"messages": [response]}
    return chitchat_node


def make_rewrite_node(model) -> Callable:
    async def rewrite_node(state: TabularState) -> dict:
        question = get_last_human_content(state["messages"])
        rewrite_resp, hyde_resp, multi_resp = await asyncio.gather(
            model.ainvoke([HumanMessage(content=REWRITE_PROMPT.format(question=question))]),
            model.ainvoke([HumanMessage(content=HYDE_PROMPT.format(question=question))]),
            model.ainvoke([HumanMessage(content=MULTI_QUERY_PROMPT.format(question=question))]),
        )
        rewritten = rewrite_resp.content.strip()
        hypothetical = hyde_resp.content.strip()
        try:
            variants = json.loads(multi_resp.content.strip())
            variants = variants if isinstance(variants, list) else []
        except (json.JSONDecodeError, ValueError):
            variants = []
        return {
            "rewritten_query": rewritten,
            "hypothetical_answer": hypothetical,
            "multi_queries": variants,
            "debug": {
                "rewritten_query": rewritten,
                "multi_queries": variants,
                "hyde": hypothetical[:80],
            },
        }
    return rewrite_node


def make_retrieval_node(retrieve_fn, list_files_fn=None) -> Callable:
    async def retrieval_node(state: TabularState) -> dict:
        if state.get("retrieved_files"):
            return {}
        queries: list[str] = []
        if q := state.get("rewritten_query"):
            queries.append(q)
        queries.extend(state.get("multi_queries") or [])
        hyde_text = state.get("hypothetical_answer")
        results = await retrieve_fn(queries, hyde_text, settings.retrieval_top_k) if queries else []
        fallback_used = False
        if not results and list_files_fn is not None:
            results = list_files_fn() or []
            fallback_used = bool(results)
        return {
            "retrieved_files": results,
            "debug": {"retrieval_fallback": fallback_used} if fallback_used else {},
        }
    return retrieval_node


def verify_coverage_node(state: TabularState) -> dict:
    """Mark 'no_files' when retrieval came back empty; otherwise pass-through."""
    retrieved = state.get("retrieved_files") or []
    debug = {"retrieval_count": len(retrieved)}
    return {"debug": debug}


def route_after_verify_coverage(state: TabularState) -> str:
    return "solve" if (state.get("retrieved_files") or []) else "no_files"


def make_no_files_node() -> Callable:
    def no_files_node(_state: TabularState) -> dict:
        return {"messages": [AIMessage(content=NO_FILES_ANSWER)]}
    return no_files_node


def make_solve_node(solver, schema_mode: str) -> Callable:
    """Invoke the PandasSolver sub-graph and lift result/code/error into TabularState."""
    async def solve_node(state: TabularState) -> dict:
        question = get_last_human_content(state["messages"])
        tables = state.get("retrieved_files") or []
        session_id = _session_id_from_state(state)
        sub_state = {
            "session_id": session_id,
            "question": question,
            "schema_mode": schema_mode,
            "tables": tables,
        }
        result_state = await solver.ainvoke(sub_state)
        return {
            "last_result":       result_state.get("result"),
            "last_code":         result_state.get("code"),
            "last_error":        result_state.get("error"),
            "last_evidence":     result_state.get("evidence") or "",
            "last_source_files": result_state.get("source_files") or [],
            "debug": {
                "solve": result_state.get("debug", {}),
                "profile_errors": result_state.get("profile_errors", []),
            },
        }
    return solve_node


def _session_id_from_state(state: TabularState) -> str:
    """Session id is injected into state by the agent wrapper."""
    return state.get("session_id") or ""  # type: ignore[return-value]


def make_format_answer_node(model) -> Callable:
    async def format_answer_node(state: TabularState) -> dict:
        result = state.get("last_result")
        error = state.get("last_error")
        if result is None:
            content = SOLVE_FAILED_ANSWER.format(error=(error or "unknown"))
            return {"messages": [AIMessage(content=content)]}
        question = get_last_human_content(state["messages"])
        evidence = state.get("last_evidence") or ""
        source_files = state.get("last_source_files") or []
        prompt = FORMAT_ANSWER_PROMPT.format(
            question=question,
            result=result,
            evidence=evidence,
            source_files=", ".join(source_files) if source_files else "",
        )
        response = await model.ainvoke([HumanMessage(content=prompt)])
        return {"messages": [response]}
    return format_answer_node
