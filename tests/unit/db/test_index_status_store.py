"""index_status_store SQL construction — mocks AsyncSessionLocal."""
from __future__ import annotations

import asyncio
import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch


class _FakeAsyncSession:
    """Minimal async context manager captured for assertions."""

    def __init__(self, rows=None):
        self.execute = AsyncMock()
        self.commit = AsyncMock()
        if rows is not None:
            # execute() returns an iterable of Row-like objects
            self.execute.return_value = iter(rows)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


def test_upsert_status_commits_and_executes():
    from db import index_status_store

    fake = _FakeAsyncSession()
    with patch.object(index_status_store, "AsyncSessionLocal", return_value=fake):
        asyncio.run(index_status_store.upsert_status("sid", "orders.csv", "pending"))

    fake.execute.assert_awaited_once()
    fake.commit.assert_awaited_once()
    stmt = fake.execute.await_args.args[0]
    # Insert statement — must be an on-conflict-do-update construct
    assert "ON CONFLICT" in str(stmt.compile(compile_kwargs={"literal_binds": True})).upper()


def test_upsert_status_carries_error_msg():
    from db import index_status_store

    fake = _FakeAsyncSession()
    with patch.object(index_status_store, "AsyncSessionLocal", return_value=fake):
        asyncio.run(index_status_store.upsert_status("sid", "orders.csv", "failed", "boom"))

    stmt = fake.execute.await_args.args[0]
    compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
    assert "boom" in compiled


def test_list_for_session_returns_dicts():
    from db import index_status_store

    now = datetime.datetime(2024, 1, 1, 12, 0, 0)
    rows = [
        SimpleNamespace(filename="a.csv", status="ready", error_msg=None, updated_at=now),
        SimpleNamespace(filename="b.csv", status="failed", error_msg="boom", updated_at=now),
    ]
    fake = _FakeAsyncSession(rows=rows)
    with patch.object(index_status_store, "AsyncSessionLocal", return_value=fake):
        out = asyncio.run(index_status_store.list_for_session("sid"))

    assert out == [
        {"filename": "a.csv", "status": "ready", "error_msg": None, "updated_at": now.isoformat()},
        {"filename": "b.csv", "status": "failed", "error_msg": "boom", "updated_at": now.isoformat()},
    ]


def test_list_for_session_handles_none_updated_at():
    from db import index_status_store

    rows = [SimpleNamespace(filename="a.csv", status="ready", error_msg=None, updated_at=None)]
    fake = _FakeAsyncSession(rows=rows)
    with patch.object(index_status_store, "AsyncSessionLocal", return_value=fake):
        out = asyncio.run(index_status_store.list_for_session("sid"))

    assert out[0]["updated_at"] is None


def test_delete_session_commits():
    from db import index_status_store

    fake = _FakeAsyncSession()
    with patch.object(index_status_store, "AsyncSessionLocal", return_value=fake):
        asyncio.run(index_status_store.delete_session("sid"))

    fake.execute.assert_awaited_once()
    fake.commit.assert_awaited_once()
    stmt = fake.execute.await_args.args[0]
    compiled = str(stmt.compile(compile_kwargs={"literal_binds": True})).upper()
    assert "DELETE" in compiled
    assert "FILE_INDEX_STATUS" in compiled
