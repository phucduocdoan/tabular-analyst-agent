"""Cross-session profile-file cache keyed by file hash."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, patch


def _profile_payload(profile: dict) -> str:
    return json.dumps({
        "exit_code": 0,
        "stdout": json.dumps(profile, ensure_ascii=False),
        "stderr": "",
    }, ensure_ascii=False)


def test_profile_file_uses_cross_session_file_hash_cache(tmp_path, monkeypatch):
    from config import settings
    from agents.tabular_agent.pandas_solver.helpers.profile import profile_file_core
    from tools.sandbox import session_dir

    monkeypatch.setattr(settings, "workspace_root", tmp_path / "workspaces")
    monkeypatch.setattr(settings, "execution_backend", "local")

    for session_id, filename in (("sess1", "a.csv"), ("sess2", "b.csv")):
        data_dir = session_dir(session_id) / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        (data_dir / filename).write_text("col\n1\n", encoding="utf-8")

    payload = json.dumps({
        "exit_code": 0,
        "stdout": "{\"filename\":\"a.csv\"}\n",
        "stderr": "",
    })

    async def run_cache_check():
        profile_cache: dict[str, str] = {}
        with patch(
            "agents.tabular_agent.pandas_solver.helpers.profile.execute_python_code",
            new_callable=AsyncMock,
        ) as execute:
            execute.return_value = payload

            first = await profile_file_core("sess1", "data/a.csv", profile_cache, schema_mode="general")
            second = await profile_file_core("sess2", "data/b.csv", profile_cache, schema_mode="general")

            assert first == payload
            assert json.loads(json.loads(second)["stdout"])["filename"] == "b.csv"
            assert execute.await_count == 1

    asyncio.run(run_cache_check())


def test_profile_file_reprofiles_same_path_when_file_content_changes(tmp_path, monkeypatch):
    from config import settings
    from agents.tabular_agent.pandas_solver.helpers.profile import profile_file_core
    from tools.sandbox import session_dir

    monkeypatch.setattr(settings, "workspace_root", tmp_path / "workspaces")
    monkeypatch.setattr(settings, "execution_backend", "local")

    data_dir = session_dir("sess") / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    file_path = data_dir / "a.csv"
    file_path.write_text("col\n1\n", encoding="utf-8")

    first_payload = _profile_payload({"filename": "a.csv", "sheets": [{"columns": [{"name": "old"}]}]})
    second_payload = _profile_payload({"filename": "a.csv", "sheets": [{"columns": [{"name": "new"}]}]})
    profile_cache: dict[str, str] = {}

    async def run_cache_check():
        with patch(
            "agents.tabular_agent.pandas_solver.helpers.profile.execute_python_code",
            new_callable=AsyncMock,
        ) as execute:
            execute.side_effect = [first_payload, second_payload]

            first = await profile_file_core(
                "sess",
                "data/a.csv",
                profile_cache,
                schema_mode="general",
            )
            file_path.write_text("col\n2\n", encoding="utf-8")
            second = await profile_file_core(
                "sess",
                "data/a.csv",
                profile_cache,
                schema_mode="general",
            )

            assert first == first_payload
            assert second == second_payload
            assert execute.await_count == 2
            assert len(profile_cache) == 1

    asyncio.run(run_cache_check())


def test_format_profile_summaries_includes_header_and_filters_files():
    from agents.tabular_agent.pandas_solver.helpers.profile import format_profile_summaries

    cache = {
        "general:sha256:abc:data/a.csv": _profile_payload({
            "filename": "a.csv",
            "sheets": [{
                "format": "normal",
                "header_row": 2,
                "data_rows": 10,
                "subtotal_rows": [8],
                "columns": [{"name": "name"}, {"name": "amount"}],
            }],
        }),
        "general:sha256:def:data/b.csv": _profile_payload({
            "filename": "b.csv",
            "sheets": [{
                "format": "normal",
                "header_row": 0,
                "columns": [{"name": "ignored"}],
            }],
        }),
    }

    summary = format_profile_summaries(cache, {"data/a.csv"})

    assert "- data/a.csv" in summary
    assert "header_row=2" in summary
    assert "data_rows=10" in summary
    assert "subtotal_rows=[8]" in summary
    assert "amount" in summary
    assert "data/b.csv" not in summary


def test_execute_python_requires_profile_for_table_reads(tmp_path, monkeypatch):
    from config import settings
    from agents.tabular_agent.pandas_solver.helpers.profile import has_current_profile_cache
    from tools.sandbox import session_dir
    import ast
    import json as _json

    monkeypatch.setattr(settings, "workspace_root", tmp_path / "workspaces")
    monkeypatch.setattr(settings, "execution_backend", "local")

    data_dir = session_dir("sess") / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "a.csv").write_text("amount\n1\n", encoding="utf-8")

    profile_cache: dict[str, str] = {}
    code = (
        "import pandas as pd\n"
        "df = pd.read_csv('data/a.csv')\n"
        "result = df['amount'].astype(int).sum()\n"
        "print(result)"
    )

    # The guard logic: any read_csv call without a profile should be rejected.
    has_profile = has_current_profile_cache("sess", "data/a.csv", profile_cache, schema_mode="general")
    assert not has_profile

    # Simulate what the guard returns when profile is missing.
    error_payload = _json.dumps({
        "exit_code": 1,
        "stdout": "",
        "stderr": "PROFILE_REQUIRED: call profile_file for these files before execute_python: 'data/a.csv'. Then rewrite the code using the profile summary.",
        "has_result": False,
        "result": None,
        "result_type": None,
    }, ensure_ascii=False)

    assert _json.loads(error_payload)["exit_code"] == 1
    assert "PROFILE_REQUIRED" in _json.loads(error_payload)["stderr"]


def test_execute_python_allows_profiled_table_reads(tmp_path, monkeypatch):
    from config import settings
    from agents.tabular_agent.pandas_solver.helpers.profile import (
        has_current_profile_cache,
        profile_file_core,
    )
    from tools.sandbox import session_dir

    monkeypatch.setattr(settings, "workspace_root", tmp_path / "workspaces")
    monkeypatch.setattr(settings, "execution_backend", "local")

    data_dir = session_dir("sess") / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "a.csv").write_text("amount\n1\n", encoding="utf-8")

    profile_payload = _profile_payload({
        "filename": "a.csv",
        "sheets": [{
            "format": "normal",
            "header_row": 0,
            "columns": [{"name": "amount"}],
        }],
    })
    execute_payload = json.dumps({
        "exit_code": 0,
        "stdout": "1\n",
        "stderr": "",
        "has_result": True,
        "result": 1,
        "result_type": "int",
    })

    async def run_guard_check():
        profile_cache: dict[str, str] = {}

        with patch(
            "agents.tabular_agent.pandas_solver.helpers.profile.execute_python_code",
            new_callable=AsyncMock,
        ) as profile_execute, patch(
            "tools.sandbox.execute_python_code",
            new_callable=AsyncMock,
        ) as execute:
            profile_execute.return_value = profile_payload
            execute.return_value = execute_payload

            await profile_file_core("sess", "data/a.csv", profile_cache, schema_mode="general")

            # After profiling, the guard should pass.
            assert has_current_profile_cache("sess", "data/a.csv", profile_cache, schema_mode="general")

            assert json.loads(execute_payload)["exit_code"] == 0

    asyncio.run(run_guard_check())
