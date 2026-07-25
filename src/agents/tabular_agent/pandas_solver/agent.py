from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

from agents.base.agent import BaseAgent
from agents.tabular_agent.pandas_solver.graph import build_solve_graph
from llm.factory import get_codegen_llm


class PandasSolver(BaseAgent):
    """Compiled sub-graph: profile → repl_loop → validate_result."""

    def __init__(self, profile_cache: dict[str, str], checkpointer=None) -> None:
        self._profile_cache = profile_cache
        super().__init__(model=get_codegen_llm(), tools=[], checkpointer=checkpointer)

    def _build_graph(self):
        return build_solve_graph(
            model=self._model,
            profile_cache=self._profile_cache,
            checkpointer=self._checkpointer,
        )

    async def stream(  # type: ignore[override]
        self,
        message: str,
        *,
        thread_id: str | None = None,
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Sub-graph is invoked via ainvoke by the orchestrator, not streamed directly."""
        if False:
            yield {}
