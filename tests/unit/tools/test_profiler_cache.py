"""Cross-session profile-file cache keyed by file hash."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, patch


def test_profile_file_uses_cross_session_file_hash_cache(tmp_path, monkeypatch):
    from config import settings
    from agents.tabular_agent.tools import make_tools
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
        with patch(
            "agents.tabular_agent.tools.profile.execute_python_code",
            new_callable=AsyncMock,
        ) as execute:
            execute.return_value = payload

            profile1 = next(t for t in make_tools("sess1", {}, schema_mode="general") if t.name == "profile_file")
            profile2 = next(t for t in make_tools("sess2", {}, schema_mode="general") if t.name == "profile_file")

            first = await profile1.coroutine("data/a.csv")
            second = await profile2.coroutine("data/b.csv")

            assert first == payload
            assert json.loads(json.loads(second)["stdout"])["filename"] == "b.csv"
            assert execute.await_count == 1

    asyncio.run(run_cache_check())
