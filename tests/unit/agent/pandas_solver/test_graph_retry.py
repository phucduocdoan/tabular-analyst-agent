"""REPL loop: sandbox error on first step triggers self-correction on next step."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.messages import AIMessage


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

_ERROR_RAW = json.dumps({
    "exit_code": 1,
    "stdout": "",
    "stderr": "NameError: name 'bad_func' is not defined",
    "has_result": False,
    "result": None,
    "result_type": None,
})

_EXECUTE_RAW = json.dumps({
    "exit_code": 0,
    "stdout": "10\n",
    "stderr": "",
    "has_result": True,
    "result": 10,
    "result_type": "int",
})

_BAD_CODE = "result = bad_func()"
_GOOD_CODE = (
    "import pandas as pd\n"
    "df = pd.read_csv('data/orders.csv')\n"
    "result = int(df['amount'].sum())\n"
    "print(result)\n"
)


def test_repl_loop_self_corrects_on_error():
    from agents.tabular_agent.pandas_solver.graph import build_solve_graph

    # Step 1: LLM runs bad code → gets error back
    # Step 2: LLM runs good code → gets result → loop breaks (no 3rd call needed)
    bound_mock = MagicMock()
    bound_mock.ainvoke = AsyncMock(side_effect=[
        AIMessage(content="", tool_calls=[{"name": "run_code", "args": {"code": _BAD_CODE}, "id": "tc1"}]),
        AIMessage(content="", tool_calls=[{"name": "run_code", "args": {"code": _GOOD_CODE}, "id": "tc2"}]),
    ])

    model = MagicMock()
    model.bind_tools = MagicMock(return_value=bound_mock)

    graph = build_solve_graph(model, profile_cache={})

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
            side_effect=[_ERROR_RAW, _EXECUTE_RAW],
        ):
            return await graph.ainvoke(state)

    result_state = asyncio.run(run())

    assert result_state["result"] == 10
    assert result_state["error"] is None
    # LLM called 2 times: bad code (error) → good code (result) → early break
    assert bound_mock.ainvoke.await_count == 2
