from __future__ import annotations

from agents.base.state import AgentState


class TabularState(AgentState):
    """Extended state for tabular analysis agent."""
    attempt: int
    last_result: float | None
    last_code: str | None
