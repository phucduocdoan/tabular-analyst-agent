"""Evidence pipeline fix #1: stdout propagates from sandbox → SolveState → TabularState."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch


_PROFILE = {
    "filename": "nhanvien.csv",
    "file_type": "csv",
    "sheets": [{
        "sheet_name": "csv",
        "format": "normal",
        "header_row": 0,
        "data_rows": 3,
        "subtotal_rows": [],
        "raw_sample": [["ten"], ["Doãn Văn Sơn"]],
        "columns": [{"name": "ten", "dtype": "string", "examples": ["Doãn Văn Sơn", "Nguyễn Sơn"]}],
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
    "stdout": "Doãn Văn Sơn\nNguyễn Sơn\n2",
    "stderr": "",
    "has_result": True,
    "result": 2,
    "result_type": "int",
})

_CODE = (
    "import pandas as pd\n"
    "df = pd.read_csv('data/nhanvien.csv')\n"
    "matched = df[df['ten'].str.contains('Sơn')]\n"
    "for name in matched['ten']: print(name)\n"
    "result = len(matched)\n"
    "print(result)\n"
)


def test_evidence_propagates_through_solve_state():
    from agents.tabular_agent.pandas_solver.graph import build_solve_graph
    from langchain_core.messages import AIMessage

    bound_mock = MagicMock()
    # First call returns code → result is found → loop breaks (no second call needed)
    bound_mock.ainvoke = AsyncMock(side_effect=[
        AIMessage(content="", tool_calls=[{"name": "run_code", "args": {"code": _CODE}, "id": "tc1"}]),
    ])
    model = MagicMock()
    model.bind_tools = MagicMock(return_value=bound_mock)

    graph = build_solve_graph(model, profile_cache={})

    state = {
        "session_id": "sess-evidence",
        "question": "Có ai tên Sơn không?",
        "schema_mode": "general",
        "tables": [{"csv_path": "data/nhanvien.csv"}],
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

    assert result_state["result"] == 2
    assert "Doãn Văn Sơn" in result_state["evidence"]
    assert "Nguyễn Sơn" in result_state["evidence"]
    assert result_state["source_files"] == ["data/nhanvien.csv"]


def test_evidence_lifted_into_tabular_state():
    from agents.tabular_agent.node import make_solve_node

    # Mock the sub-graph ainvoke to return SolveState-like dict
    solver = MagicMock()
    solver.ainvoke = AsyncMock(return_value={
        "result": 2,
        "code": _CODE,
        "error": None,
        "evidence": "Doãn Văn Sơn\nNguyễn Sơn\n2",
        "source_files": ["data/nhanvien.csv"],
        "warnings": [],
        "debug": {},
        "profile_errors": [],
    })

    solve_node = make_solve_node(solver, schema_mode="general")

    tabular_state = {
        "messages": [MagicMock(content="Có ai tên Sơn không?", __class__=type("HumanMessage", (), {}))],
        "session_id": "sess-tabular",
        "retrieved_files": [{"csv_path": "data/nhanvien.csv"}],
    }

    # Patch get_last_human_content to avoid HumanMessage import complexity
    with patch(
        "agents.tabular_agent.node.get_last_human_content",
        return_value="Có ai tên Sơn không?",
    ):
        result = asyncio.run(solve_node(tabular_state))

    assert result["last_evidence"] == "Doãn Văn Sơn\nNguyễn Sơn\n2"
    assert result["last_source_files"] == ["data/nhanvien.csv"]
