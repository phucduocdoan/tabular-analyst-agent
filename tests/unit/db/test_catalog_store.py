"""catalog_store upsert/delete — mocks AsyncSessionLocal."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch


class _FakeAsyncSession:
    def __init__(self):
        self.execute = AsyncMock()
        self.commit = AsyncMock()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


def test_upsert_uses_on_conflict_do_update():
    from db import catalog_store

    fake = _FakeAsyncSession()
    with patch.object(catalog_store, "AsyncSessionLocal", return_value=fake):
        asyncio.run(catalog_store.upsert(
            session_id="sid",
            doc_id="orders",
            csv_path="data/orders.csv",
            description="desc",
            keywords=["k1", "k2"],
            key_items=["v1"],
            doc_text="desc k1 k2",
            embedding=[0.1] * 768,
        ))

    fake.execute.assert_awaited_once()
    fake.commit.assert_awaited_once()
    stmt = fake.execute.await_args.args[0]
    compiled = str(stmt.compile(compile_kwargs={"literal_binds": True})).upper()
    assert "ON CONFLICT" in compiled
    assert "CSV_CATALOG" in compiled


def test_delete_session_targets_csv_catalog():
    from db import catalog_store

    fake = _FakeAsyncSession()
    with patch.object(catalog_store, "AsyncSessionLocal", return_value=fake):
        asyncio.run(catalog_store.delete_session("sid"))

    stmt = fake.execute.await_args.args[0]
    compiled = str(stmt.compile(compile_kwargs={"literal_binds": True})).upper()
    assert "DELETE" in compiled
    assert "CSV_CATALOG" in compiled
