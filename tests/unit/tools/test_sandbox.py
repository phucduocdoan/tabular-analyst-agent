"""Sandbox workspace + execute_python."""
from __future__ import annotations

import asyncio
import json


def test_stage_workspace_file_links_or_copies(tmp_path, monkeypatch):
    from config import settings
    from tools.sandbox import stage_workspace_file

    monkeypatch.setattr(settings, "execution_backend", "local")
    src = tmp_path / "source.csv"
    dst = tmp_path / "workspace" / "data" / "source.csv"
    src.write_text("a,b\n1,2\n", encoding="utf-8")

    stage_workspace_file(src, dst)

    assert dst.read_text(encoding="utf-8") == "a,b\n1,2\n"
    assert dst.samefile(src)


def test_execute_python_structured_result_preserves_stdout(tmp_path, monkeypatch):
    from config import settings
    from tools.sandbox import execute_python_code

    monkeypatch.setattr(settings, "workspace_root", tmp_path / "workspaces")
    monkeypatch.setattr(settings, "execution_backend", "local")

    async def run_code():
        raw = await execute_python_code("sess", "result = 1 + 2\nprint('abc')")
        return json.loads(raw)

    payload = asyncio.run(run_code())

    assert payload["exit_code"] == 0
    assert payload["stdout"] == "abc\n"
    assert "__AGENT_RESULT_JSON__" not in payload["stdout"]
    assert payload["has_result"] is True
    assert payload["result"] == 3
    assert payload["result_type"] == "int"


def test_execute_python_sends_str_and_repr_of_the_original_result(tmp_path, monkeypatch):
    from config import settings
    from tools.sandbox import execute_python_code

    monkeypatch.setattr(settings, "workspace_root", tmp_path / "workspaces")
    monkeypatch.setattr(settings, "execution_backend", "local")

    payload = json.loads(asyncio.run(execute_python_code("sess", "result = ('VNM', 123)")))

    assert payload["result"] == ["VNM", 123]
    assert payload["result_str"] == "('VNM', 123)"
    assert payload["result_repr"] == "('VNM', 123)"


def test_execute_python_survives_a_result_whose_repr_raises(tmp_path, monkeypatch):
    from config import settings
    from tools.sandbox import execute_python_code

    monkeypatch.setattr(settings, "workspace_root", tmp_path / "workspaces")
    monkeypatch.setattr(settings, "execution_backend", "local")
    code = "class O:\n    def __str__(self): return 'ok'\n    def __repr__(self): raise ValueError('no')\nresult = [O()]"

    payload = json.loads(asyncio.run(execute_python_code("sess", code)))

    assert payload["exit_code"] == 0
    assert payload["has_result"] is True
    assert payload["result_repr"] is None


def test_execute_python_drops_str_and_repr_over_the_stdout_cap(tmp_path, monkeypatch):
    from config import settings
    from tools.sandbox import execute_python_code

    monkeypatch.setattr(settings, "workspace_root", tmp_path / "workspaces")
    monkeypatch.setattr(settings, "execution_backend", "local")
    monkeypatch.setattr(settings, "max_execute_python_stdout_chars", 100)

    payload = json.loads(asyncio.run(execute_python_code("sess", "result = list(range(1000))")))

    assert payload["has_result"] is True
    assert payload["result_str"] is None and payload["result_repr"] is None
    small = json.loads(asyncio.run(execute_python_code("sess", "result = [1, 2]")))
    assert small["result_str"] == "[1, 2]"


def test_execute_python_without_result_keeps_stdout(tmp_path, monkeypatch):
    from config import settings
    from tools.sandbox import execute_python_code

    monkeypatch.setattr(settings, "workspace_root", tmp_path / "workspaces")
    monkeypatch.setattr(settings, "execution_backend", "local")

    async def run_code():
        raw = await execute_python_code("sess", "print('only text')")
        return json.loads(raw)

    payload = asyncio.run(run_code())

    assert payload["exit_code"] == 0
    assert payload["stdout"] == "only text\n"
    assert payload["has_result"] is False
    assert payload["result"] is None
    assert payload["result_type"] is None


def test_execute_python_timeout_returns_structured_error(tmp_path, monkeypatch):
    from config import settings
    from tools.sandbox import execute_python_code

    monkeypatch.setattr(settings, "workspace_root", tmp_path / "workspaces")
    monkeypatch.setattr(settings, "execution_backend", "local")
    monkeypatch.setattr(settings, "execution_timeout_seconds", 1)

    async def run_code():
        raw = await execute_python_code("sess", "import time\ntime.sleep(3)\nresult = 1\nprint(result)")
        return json.loads(raw)

    payload = asyncio.run(run_code())

    assert payload["exit_code"] == 1
    assert "Execution exceeded" in payload["stderr"]
    assert payload["has_result"] is False
    assert payload["result"] is None
