"""Profile routing fix #3: all profiles fail → graph ends with all_profiles_failed error."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch


_BAD_PROFILE_RAW = json.dumps({
    "exit_code": 1,
    "stdout": "",
    "stderr": "profiler crashed",
})


def test_all_profiles_fail_skips_codegen():
    from agents.tabular_agent.pandas_solver.graph import build_solve_graph

    model = MagicMock()
    model.ainvoke = AsyncMock()  # should never be called

    graph = build_solve_graph(model, profile_cache={}, max_retries=2)

    state = {
        "session_id": "sess-fail",
        "question": "Câu hỏi bất kỳ",
        "schema_mode": "general",
        "tables": [{"csv_path": "data/missing.csv"}],
    }

    async def run():
        with patch(
            "agents.tabular_agent.pandas_solver.node.profile_file_core",
            new_callable=AsyncMock,
            return_value=_BAD_PROFILE_RAW,
        ):
            return await graph.ainvoke(state)

    result_state = asyncio.run(run())

    assert result_state.get("has_any_profile") is False
    assert result_state.get("error", "").startswith("all_profiles_failed:")
    model.ainvoke.assert_not_awaited()
