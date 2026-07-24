from __future__ import annotations

from langgraph.graph import END, StateGraph

from agents.tabular_agent.pandas_solver.node import (
    make_codegen_node,
    make_execute_code_node,
    make_profile_and_ground_node,
    make_route_after_validate_result,
    route_after_profile,
    validate_code_node,
    validate_result_node,
)
from agents.tabular_agent.pandas_solver.state import SolveState


def build_solve_graph(model, profile_cache: dict[str, str], max_retries: int = 2, checkpointer=None):
    g = StateGraph(SolveState)

    g.add_node("profile_and_ground", make_profile_and_ground_node(profile_cache))
    g.add_node("codegen",            make_codegen_node(model))
    g.add_node("validate_code",      validate_code_node)
    g.add_node("execute_code",       make_execute_code_node())
    g.add_node("validate_result",    validate_result_node)

    g.set_entry_point("profile_and_ground")
    g.add_conditional_edges(
        "profile_and_ground",
        route_after_profile,
        {"codegen": "codegen", "end": END},
    )
    g.add_edge("codegen",            "validate_code")
    g.add_edge("validate_code",      "execute_code")
    g.add_edge("execute_code",       "validate_result")
    g.add_conditional_edges(
        "validate_result",
        make_route_after_validate_result(max_retries),
        {"codegen": "codegen", "end": END},
    )

    return g.compile(checkpointer=checkpointer)
