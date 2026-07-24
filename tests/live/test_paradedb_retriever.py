"""Live test for ParadeDB hybrid retriever. Skipped when Postgres is unreachable."""
from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.live


def _can_reach_db() -> bool:
    try:
        import asyncpg
        from config import settings

        async def _ping():
            # asyncpg uses plain postgres:// URL, not asyncpg+postgresql://
            url = settings.database_url.replace("postgresql+asyncpg://", "postgresql://")
            conn = await asyncpg.connect(url, timeout=3)
            await conn.close()

        asyncio.get_event_loop().run_until_complete(_ping())
        return True
    except Exception:
        return False


skip_no_db = pytest.mark.skipif(not _can_reach_db(), reason="Postgres unreachable")


@skip_no_db
def test_paradedb_bm25_ranks_exact_match_first():
    from db.engine import AsyncSessionLocal
    from rag.retriever.paradedb import make_paradedb_retrieve_fn

    SID = "live_test_paradedb_abc123"

    async def run():
        # Insert two rows via raw SQL to avoid ORM migration dependency
        insert_sql = """
            INSERT INTO csv_catalog (session_id, doc_id, csv_path, description, keywords, key_items, doc_text, embedding)
            VALUES (:sid, :doc_id, :csv_path, :description, :keywords, :key_items, :doc_text, CAST(:emb AS vector))
            ON CONFLICT (session_id, doc_id) DO UPDATE
              SET description = EXCLUDED.description,
                  doc_text = EXCLUDED.doc_text
        """
        dummy_emb = str([0.0] * 768)
        rows = [
            {
                "sid": SID, "doc_id": "doc_a", "csv_path": "data/a.csv",
                "description": "khách hàng", "keywords": ["họ_tên"], "key_items": [],
                "doc_text": "khách hàng họ_tên", "emb": dummy_emb,
            },
            {
                "sid": SID, "doc_id": "doc_b", "csv_path": "data/b.csv",
                "description": "danh sách nhân viên", "keywords": ["mã_nv"], "key_items": [],
                "doc_text": "danh sách nhân viên mã_nv", "emb": dummy_emb,
            },
        ]
        from sqlalchemy import text
        async with AsyncSessionLocal() as session:
            for row in rows:
                await session.execute(text(insert_sql), row)
            await session.commit()

        try:
            retrieve_fn = make_paradedb_retrieve_fn(SID)
            results = await retrieve_fn(["họ_tên"], None, top_k=2)
            assert results, "Expected at least one result"
            assert results[0]["csv_path"] == "data/a.csv", (
                f"Expected doc_a (họ_tên) to rank first, got: {results}"
            )
        finally:
            from sqlalchemy import text
            async with AsyncSessionLocal() as session:
                await session.execute(
                    text("DELETE FROM csv_catalog WHERE session_id = :sid"),
                    {"sid": SID},
                )
                await session.commit()

    asyncio.run(run())
