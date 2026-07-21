from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool


class BaseAgent(ABC):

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
    async def run(self, message: str, **kwargs) -> Any:
        """Single-shot execution — pipeline use."""
        ...

    @abstractmethod
    def stream(self, message: str, **kwargs) -> AsyncGenerator[dict[str, Any], None]:
        """Token streaming — API/chat use."""
        ...

    async def ainvoke(self, inputs: dict, config: dict | None = None) -> dict:
        """Raw graph invocation, bypasses run() wrapper."""
        return await self._graph.ainvoke(inputs, config or {})

    async def astream_events(self, inputs: dict, config: dict | None = None):
        """Raw LangGraph event stream — used internally by stream()."""
        async for event in self._graph.astream_events(inputs, config or {}, version="v2"):
            yield event
