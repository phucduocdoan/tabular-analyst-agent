"""Graph retry: static validation failure on first attempt triggers repair loop."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch


_PROFILE = {
    "filename": "orders.csv",
    "file_type": "csv",
    "sheets": [{
        "sheet_name": "csv",
        "format": "normal",
        "header_row": 0,
        "data_rows": 1,
        "subtotal_rows": [],
        "raw_sample": [["amount"], ["10"]],
        "columns": [{"name": "amount", "dtype": "integer", "min": 10, "max": 10}],
        "warnings": [],
    }],
}

_PROFILE_RAW = json.dumps({
    "exit_code": 0,
    "stdout": json.dumps(_PROFILE, ensure_ascii=False),
    "stderr": "",
})

_EXECUTE_RAW = json.dumps({
    "exit_code": 0,
    "stdout": "10\n",
    "stderr": "",
    "has_result": True,
    "result": 10,
    "result_type": "int",
})

_BAD_CODE = (
    "import pandas as pd\n"
    "df = pd.read_csv('data/outside.csv')\n"
    "result = 1\n"
)
_GOOD_CODE = (
    "import pandas as pd\n"
    "df = pd.read_csv('data/orders.csv')\n"
    "result = df['amount'].sum()\n"
    "print(result)\n"
)


def test_retry_on_static_validation_failure():
    from agents.tabular_agent.pandas_solver.graph import build_solve_graph

    model = MagicMock()
    model.ainvoke = AsyncMock(side_effect=[
        MagicMock(content=_BAD_CODE),
        MagicMock(content=_GOOD_CODE),
    ])

    graph = build_solve_graph(model, profile_cache={}, max_retries=2)

    state = {
        "session_id": "sess-retry",
        "question": "Tổng amount?",
        "schema_mode": "general",
        "tables": [{"csv_path": "data/orders.csv"}],
    }

    async def run():
        with patch(
            "agents.tabular_agent.pandas_solver.node.profile_file_core",
            new_callable=AsyncMock,
            return_value=_PROFILE_RAW,
        ), patch(
            "agents.tabular_agent.pandas_solver.node.execute_python_code",
            new_callable=AsyncMock,
            return_value=_EXECUTE_RAW,
        ):
            return await graph.ainvoke(state)

    result_state = asyncio.run(run())

    assert result_state["result"] == 10
    assert result_state["error"] is None
    assert result_state["attempt"] == 2
    # second call should carry the prior error in the user message
    second_call_args = model.ainvoke.await_args_list[1][0][0]
    human_content = second_call_args[1].content
    assert "path_not_allowed" in human_content
