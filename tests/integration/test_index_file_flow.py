"""Integration: sessions._index_file wires profiler + LLM + embed + upsert + status.

These are integration tests (mocking external deps only) rather than pure unit tests
because they exercise the full glue in sessions.py.
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch


def test_index_file_marks_ready_on_success(tmp_path):
    from api.routers import sessions as sessions_mod

    csv_file = tmp_path / "orders.csv"
    csv_file.write_text("a,b\n1,2\n", encoding="utf-8")

    class FakeEmbeddings:
        def embed_query(self, text):
            return [0.1] * 4

    status_calls = []
    upsert_calls = []

    async def fake_status(sid, name, status, error_msg=None):
        status_calls.append((sid, name, status, error_msg))

    async def fake_upsert(*args, **kwargs):
        upsert_calls.append((args, kwargs))
        return None

    fake_entry = {"description": "desc", "keywords": ["k1", "col_a"], "key_items": ["v1"]}
    with patch.object(sessions_mod, "WorkbookProfiler") as mock_prof, \
         patch.object(sessions_mod, "build_catalog_entry", return_value=fake_entry), \
         patch.object(sessions_mod, "get_catalog_llm", return_value=MagicMock()), \
         patch.object(sessions_mod, "get_embeddings", return_value=FakeEmbeddings()), \
         patch.object(sessions_mod.catalog_store, "upsert", side_effect=fake_upsert), \
         patch.object(sessions_mod.index_status_store, "upsert_status", side_effect=fake_status):
        mock_prof.return_value.profile.return_value = {"sheets": []}
        asyncio.run(sessions_mod._index_file("sess-a", csv_file))

    assert [c[2] for c in status_calls] == ["pending", "ready"]
    assert all(c[0] == "sess-a" and c[1] == "orders.csv" for c in status_calls)
    assert len(upsert_calls) == 1
    args, kwargs = upsert_calls[0]
    assert not kwargs
    assert args[0] == "sess-a"
    assert args[1] == "orders.csv"
    assert args[2] == "data/orders.csv"


def test_index_file_marks_failed_on_exception(tmp_path):
    from api.routers import sessions as sessions_mod

    csv_file = tmp_path / "broken.csv"
    csv_file.write_text("bad", encoding="utf-8")

    status_calls = []

    async def fake_status(sid, name, status, error_msg=None):
        status_calls.append((sid, name, status, error_msg))

    with patch.object(sessions_mod, "WorkbookProfiler") as mock_prof, \
         patch.object(sessions_mod.index_status_store, "upsert_status", side_effect=fake_status):
        mock_prof.return_value.profile.side_effect = RuntimeError("profile boom")
        asyncio.run(sessions_mod._index_file("sess-b", csv_file))

    assert [c[2] for c in status_calls] == ["pending", "failed"]
    failed = status_calls[-1]
    assert failed[1] == "broken.csv"
    assert "profile boom" in (failed[3] or "")
