"""quick_solve pipeline: static validation, guards, grounding, repair loop."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, patch


def test_quick_solve_execution_error_has_message():
    from agents.tabular_agent.tools.quick_solve.quick_solve import _execution_error

    assert _execution_error(None) == "Unparseable execute_python payload"
    assert _execution_error({"stderr": "", "stdout": ""}) == "No result produced"
    assert "stdout: only text" in _execution_error({"stderr": "", "stdout": "only text"})


def test_quick_solve_static_validation_allows_scoped_pandas_code():
    from agents.tabular_agent.tools.quick_solve.validation import validate_generated_code

    code = (
        "import pandas as pd\n"
        "df = pd.read_csv('data/orders.csv')\n"
        "result = df['amount'].sum()\n"
        "print(result)\n"
    )

    validation = validate_generated_code(code, ["data/orders.csv"])

    assert validation.ok is True


def test_quick_solve_static_validation_rejects_unsafe_code():
    from agents.tabular_agent.tools.quick_solve.validation import validate_generated_code

    outside_path = validate_generated_code(
        "import pandas as pd\n"
        "df = pd.read_csv('data/other.csv')\n"
        "result = 1\n",
        ["data/orders.csv"],
    )
    unsafe_import = validate_generated_code(
        "import os\n"
        "result = 1\n",
        ["data/orders.csv"],
    )
    missing_result = validate_generated_code(
        "import pandas as pd\n"
        "df = pd.read_csv('data/orders.csv')\n"
        "print(df.shape)\n",
        ["data/orders.csv"],
    )

    assert outside_path.ok is False
    assert "path_not_allowed" in outside_path.error
    assert unsafe_import.ok is False
    assert "disallowed_import" in unsafe_import.error
    assert missing_result.ok is False
    assert "missing_result_assignment" in missing_result.error


def test_quick_solve_result_guard_accepts_numeric_and_non_numeric():
    from agents.tabular_agent.tools.quick_solve.guards import guard_result

    numeric = guard_result({
        "exit_code": 0, "stdout": "debug 999\n", "stderr": "",
        "has_result": True, "result": "123.5",
    })
    text = guard_result({
        "exit_code": 0, "stdout": "", "stderr": "",
        "has_result": True, "result": "Alice",
    })
    listy = guard_result({
        "exit_code": 0, "stdout": "", "stderr": "",
        "has_result": True, "result": ["Alice", "Bob"],
    })
    missing = guard_result({
        "exit_code": 0, "stdout": "999\n", "stderr": "",
        "has_result": False, "result": None,
    })
    none_result = guard_result({
        "exit_code": 0, "stdout": "", "stderr": "",
        "has_result": True, "result": None,
    })
    nan = guard_result({
        "exit_code": 0, "stdout": "", "stderr": "",
        "has_result": True, "result": "nan",
    })

    assert numeric.ok is True
    assert numeric.result == 123.5
    assert text.ok is True
    assert text.result == "Alice"
    assert listy.ok is True
    assert listy.result == ["Alice", "Bob"]
    assert missing.ok is False
    assert "missing_result" in missing.error
    assert none_result.ok is False
    assert "unsupported_result_type" in none_result.error
    assert nan.ok is False
    assert "nan_or_inf" in nan.error


def test_quick_solve_grounding_builds_compact_candidates():
    from agents.tabular_agent.tools.quick_solve.grounding import (
        build_solve_context,
        parse_profile_payload,
        summarize_solve_context,
    )

    profile = {
        "filename": "orders.csv",
        "file_type": "csv",
        "sheets": [{
            "sheet_name": "csv",
            "format": "normal",
            "header_row": 0,
            "data_rows": 2,
            "subtotal_rows": [],
            "raw_sample": [["status", "amount"], ["paid", "100"]],
            "columns": [
                {"name": "status", "dtype": "string", "examples": ["paid", "cancelled"]},
                {"name": "amount", "dtype": "integer", "min": 100, "max": 200},
            ],
            "warnings": [],
        }],
    }
    raw = json.dumps({
        "exit_code": 0,
        "stdout": json.dumps(profile, ensure_ascii=False),
        "stderr": "",
    })

    parsed = parse_profile_payload(raw)
    context = build_solve_context(
        "Tổng amount của đơn paid là bao nhiêu?",
        [("data/orders.csv", parsed)],
        schema_mode="general",
    )
    summary = summarize_solve_context(context)

    assert context["allowed_csv_paths"] == ["data/orders.csv"]
    assert summary["files"][0]["csv_path"] == "data/orders.csv"
    candidates = summary["files"][0]["sheets"][0]["candidate_columns"]
    assert any(c["name"] == "amount" for c in candidates)


def test_quick_solve_repairs_static_validation_failure():
    from agents.tabular_agent.tools.quick_solve import quick_solve_question
    from schemas.retrieval import RetrievedTable

    profile = {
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
    profile_payload = json.dumps({
        "exit_code": 0,
        "stdout": json.dumps(profile, ensure_ascii=False),
        "stderr": "",
    })
    execute_payload = json.dumps({
        "exit_code": 0,
        "stdout": "10\n",
        "stderr": "",
        "has_result": True,
        "result": 10,
        "result_type": "int",
    })

    tables = [RetrievedTable(doc_id="orders", csv_path="data/orders.csv", score=1.0, report_type="")]

    async def run_check():
        with patch(
            "agents.tabular_agent.tools.quick_solve.quick_solve.profile_file_core",
            new_callable=AsyncMock,
        ) as profile_file, patch(
            "agents.tabular_agent.tools.quick_solve.quick_solve.execute_python_code",
            new_callable=AsyncMock,
        ) as execute, patch(
            "agents.tabular_agent.tools.quick_solve.quick_solve._generate_code",
            new_callable=AsyncMock,
        ) as generate:
            profile_file.return_value = profile_payload
            execute.return_value = execute_payload
            generate.side_effect = [
                "import pandas as pd\n"
                "df = pd.read_csv('data/outside.csv')\n"
                "result = 1\n",
                "import pandas as pd\n"
                "df = pd.read_csv('data/orders.csv')\n"
                "result = df['amount'].sum()\n"
                "print(result)\n",
            ]

            solved = await quick_solve_question(
                "sess",
                "Tổng amount?",
                tables,
                {},
                schema_mode="general",
                max_retries=1,
            )

            assert solved["result"] == 10
            assert solved["error"] is None
            assert execute.await_count == 1
            assert generate.await_count == 2
            _, retry_kwargs = generate.await_args_list[1]
            assert "path_not_allowed" in retry_kwargs["previous_error"]

    asyncio.run(run_check())
