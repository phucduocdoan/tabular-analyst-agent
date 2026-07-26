from __future__ import annotations

from langgraph.graph import END, StateGraph

from agents.tabular_agent.node import (
    make_direct_answer_node,
    make_format_answer_node,
    make_no_files_node,
    make_orchestrate_node,
    make_query_plan_node,
    make_solve_node,
    make_verify_coverage_node,
    route_after_verify_coverage,
)
from agents.tabular_agent.state import TabularState


def route_after_orchestrate(state: TabularState) -> str:
    if state.get("intent") == "chitchat":
        return "direct_answer"
    decision = state.get("retrieval_decision") or "retrieve_new"
    if decision == "no_data_needed":
        return "direct_answer"
    if decision == "reuse_previous" and state.get("retrieved_files"):
        return "solve"
    return "retrieval"


def route_after_solve(state: TabularState) -> str:
    if state.get("last_error") or state.get("last_result") is None:
        return "end"
    return "format_answer"


def build_graph(
    model,
    profile_cache,
    retrieval_node,
    *,
    schema_mode: str,
    workflow_mode: str = "chat",
    checkpointer=None,
):
    g = StateGraph(TabularState)

    g.add_node("retrieval",       retrieval_node)
    g.add_node("verify_coverage", make_verify_coverage_node(model))
    g.add_node("no_files",        make_no_files_node())
    g.add_node("solve",           make_solve_node(model, profile_cache, schema_mode))
    g.add_node("format_answer",   make_format_answer_node(model, schema_mode))

    if workflow_mode == "competition":
        g.add_node("plan_query", make_query_plan_node(model))
        g.set_entry_point("plan_query")
        g.add_edge("plan_query", "retrieval")
    else:
        g.add_node("orchestrate", make_orchestrate_node(model))
        g.add_node("direct_answer", make_direct_answer_node())
        g.set_entry_point("orchestrate")
        g.add_conditional_edges("orchestrate", route_after_orchestrate, {
            "direct_answer": "direct_answer",
            "solve":         "solve",
            "retrieval":     "retrieval",
        })
        g.add_edge("direct_answer", END)
    g.add_edge("retrieval",       "verify_coverage")
    g.add_conditional_edges("verify_coverage", route_after_verify_coverage, {
        "solve":    "solve",
        "no_files": "no_files",
    })
    g.add_edge("no_files",        END)
    g.add_conditional_edges("solve", route_after_solve, {
        "format_answer": "format_answer",
        "end":           END,
    })
    g.add_edge("format_answer",   END)

    return g.compile(checkpointer=checkpointer)
