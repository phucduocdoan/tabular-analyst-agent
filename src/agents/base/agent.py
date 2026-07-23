from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool


class BaseAgent(ABC):
    """Base for LangGraph-backed chat agents.

    Concrete agents must implement _build_graph() and stream(). run() is not part
    of the base contract because batch/pipeline execution is agent-specific
    (e.g. TabularAgent.run signs on (question, tables, data_dir)).
    """

    def __init__(
        self,
        model: BaseChatModel,
        tools: list[BaseTool],
        checkpointer=None,
    ) -> None:
        self._model = model
        self._tools = tools
        self._checkpointer = checkpointer
        self._graph = self._build_graph()

    @abstractmethod
    def _build_graph(self):
        """Compile the LangGraph StateGraph. Called once at __init__."""
        ...

    @property
    def graph(self):
        """Expose compiled graph for visualization / debugging."""
        return self._graph

    @abstractmethod
    def stream(
        self,
        message: str,
        *,
        thread_id: str | None = None,
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Token streaming — API/chat use.

        Yields normalized events: {event: token|tool_start|tool_result|done, ...}.
        `thread_id` pins the run to a checkpoint thread when a checkpointer is used.
        """
        ...

    async def ainvoke(self, inputs: dict, config: dict | None = None) -> dict:
        """Raw graph invocation, bypasses stream() wrapper."""
        return await self._graph.ainvoke(inputs, config or {})

    async def astream_events(self, inputs: dict, config: dict | None = None):
        """Raw LangGraph event stream — used internally by stream()."""
        async for event in self._graph.astream_events(inputs, config or {}, version="v2"):
            yield event
