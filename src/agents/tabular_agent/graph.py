from __future__ import annotations

from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode

from agents.tabular_agent.node import (
    make_agent_node,
    make_force_tool_node,
    make_intent_node,
    make_rewrite_node,
    make_self_correct_node,
    make_tools_node,
)
from agents.tabular_agent.state import TabularState
from config import settings


# ── Routing functions ─────────────────────────────────────────────────────────

def route_after_intent(state: TabularState) -> str:
    """analysis → rewrite → agent; chitchat/clarification → agent directly."""
    return "rewrite" if state.get("intent") == "analysis" else "agent"


def route_after_agent(state: TabularState) -> str:
    last = state["messages"][-1]
    if getattr(last, "tool_calls", None):
        return "tools"
    if (
        state.get("intent") == "analysis"
        and state.get("last_result") is None
        and state.get("attempt", 0) == 0
        and state.get("tool_guard_count", 0) < 1
    ):
        return "force_tool"
    return END


def make_route_after_tools(max_attempts: int):
    def route_after_tools(state: TabularState) -> str:
        if state.get("last_error"):
            return "self_correct" if state.get("attempt", 0) < max_attempts else END
        if state.get("attempt", 0) >= max_attempts:
            return END
        return "agent"
    return route_after_tools


# ── Graph builder ─────────────────────────────────────────────────────────────

def build_graph(
    model,
    model_with_tools,
    tool_node: ToolNode,
    system_prompt: str,
    retrieval_node,
    checkpointer=None,
    max_attempts: int | None = None,
    profile_cache: dict[str, str] | None = None,
):
    """
    Flow:
      intent → rewrite → retrieval → agent ⇄ tools
                                            ↓ error
                                      self_correct → agent
    """
    g = StateGraph(TabularState)

    g.add_node("intent",       make_intent_node(model))
    g.add_node("rewrite",      make_rewrite_node(model))
    g.add_node("retrieval",    retrieval_node)
    g.add_node("agent",        make_agent_node(model, model_with_tools, system_prompt, profile_cache))
    g.add_node("tools",        make_tools_node(tool_node))
    g.add_node("self_correct", make_self_correct_node(model))
    g.add_node("force_tool",   make_force_tool_node())

    g.set_entry_point("intent")
    g.add_conditional_edges("intent",       route_after_intent)
    g.add_edge("rewrite",      "retrieval")
    g.add_edge("retrieval",    "agent")
    g.add_conditional_edges("agent",        route_after_agent)
    g.add_conditional_edges("tools",        make_route_after_tools(max_attempts or settings.max_attempts))
    g.add_edge("self_correct", "agent")
    g.add_edge("force_tool",   "agent")

    return g.compile(checkpointer=checkpointer)
