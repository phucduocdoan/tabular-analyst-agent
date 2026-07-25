from __future__ import annotations

from langgraph.graph import END, StateGraph

from agents.tabular_agent.pandas_solver.node import (
    make_profile_and_ground_node,
    make_repl_loop_node,
    route_after_profile,
    validate_result_node,
)
from agents.tabular_agent.pandas_solver.state import SolveState
from config import settings


def build_solve_graph(model, profile_cache: dict[str, str], checkpointer=None):
    g = StateGraph(SolveState)

    g.add_node("profile_and_ground", make_profile_and_ground_node(profile_cache))
    g.add_node("repl_loop",          make_repl_loop_node(model, settings.repl_max_steps))
    g.add_node("validate_result",    validate_result_node)

    g.set_entry_point("profile_and_ground")
    g.add_conditional_edges(
        "profile_and_ground",
        route_after_profile,
        {"repl_loop": "repl_loop", "end": END},
    )
    g.add_edge("repl_loop",      "validate_result")
    g.add_edge("validate_result", END)

    return g.compile(checkpointer=checkpointer)
