from __future__ import annotations

from langgraph.graph import END, StateGraph

from agents.tabular_agent.node import (
    make_chitchat_node,
    make_format_answer_node,
    make_intent_node,
    make_no_files_node,
    make_rewrite_node,
    make_solve_node,
    route_after_verify_coverage,
    verify_coverage_node,
)
from agents.tabular_agent.state import TabularState


def route_after_intent(state: TabularState) -> str:
    return "rewrite" if state.get("intent") in ("analysis", "clarification") else "chitchat"


def build_graph(
    model,
    solver,
    retrieval_node,
    *,
    schema_mode: str,
    checkpointer=None,
):
    g = StateGraph(TabularState)

    g.add_node("intent",           make_intent_node(model))
    g.add_node("chitchat",         make_chitchat_node(model))
    g.add_node("rewrite",          make_rewrite_node(model))
    g.add_node("retrieval",        retrieval_node)
    g.add_node("verify_coverage",  verify_coverage_node)
    g.add_node("no_files",         make_no_files_node())
    g.add_node("solve",            make_solve_node(solver, schema_mode))
    g.add_node("format_answer",    make_format_answer_node(model))

    g.set_entry_point("intent")
    g.add_conditional_edges("intent", route_after_intent, {
        "rewrite":  "rewrite",
        "chitchat": "chitchat",
    })
    g.add_edge("chitchat",        END)
    g.add_edge("rewrite",         "retrieval")
    g.add_edge("retrieval",       "verify_coverage")
    g.add_conditional_edges("verify_coverage", route_after_verify_coverage, {
        "solve":    "solve",
        "no_files": "no_files",
    })
    g.add_edge("no_files",        END)
    g.add_edge("solve",           "format_answer")
    g.add_edge("format_answer",   END)

    return g.compile(checkpointer=checkpointer)
