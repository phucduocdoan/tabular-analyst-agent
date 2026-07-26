"""Live end-to-end test of the upload → index → search flow.

Requires:
  - Postgres running (docker-compose up postgres)
  - alembic upgrade head applied
  - Local embedding model available (bkai-foundation-models/vietnamese-bi-encoder)
  - GOOGLE_API_KEY in .env (for _llm_describe)

Run:
  RUN_LIVE_TESTS=1 EMBEDDING_DEVICE=cpu pytest tests/live -q
"""
from __future__ import annotations

import asyncio
import os
import shutil
import time
import uuid
from pathlib import Path

import pytest


pytestmark = pytest.mark.skipif(
    not os.getenv("RUN_LIVE_TESTS"),
    reason="Live e2e — set RUN_LIVE_TESTS=1 to enable",
)


def test_live_index_and_retrieve(repo_root):
    from api.routers import sessions as sessions_mod
    from db import catalog_store, index_status_store
    from rag.retriever.factory import make_retrieve_fn
    from rag.retriever.semantic import get_embeddings
    from tools.sandbox import session_dir

    async def _run() -> None:
        session_id = f"livetest-{uuid.uuid4().hex[:8]}"
        print(f"[live] session_id={session_id}")

        t0 = time.perf_counter()
        emb = get_embeddings()
        _ = emb.embed_query("warmup")
        print(f"[live] embedding warmup in {time.perf_counter() - t0:.2f}s")

        workspace = session_dir(session_id)
        data_dir = workspace / "data"
        data_dir.mkdir(exist_ok=True)

        src_dir = repo_root / "test_data"
        files = ["customers.csv", "orders_2024.csv", "products.csv"]
        try:
            for name in files:
                dst = data_dir / name
                shutil.copy(src_dir / name, dst)

            for name in files:
                t0 = time.perf_counter()
                await sessions_mod._index_file(session_id, data_dir / name)
                print(f"[live]   {name} indexed in {time.perf_counter() - t0:.2f}s")

            statuses = await index_status_store.list_for_session(session_id)
            by_name = {row["filename"]: row["status"] for row in statuses}
            for name in files:
                assert by_name.get(name) == "ready", f"{name} not ready: {by_name}"

            retrieve = make_retrieve_fn(session_id)
            ranked = await retrieve(
                queries=["danh sách khách hàng theo khu vực", "khách hàng ở đâu"],
                hyde_text="Bảng có các cột customer_id, name, region, segment mô tả khách hàng.",
                top_k=5,
            )
            assert ranked
            assert any("customer" in r.csv_path.lower() for r in ranked), \
                f"Expected customers.csv in top results, got {[r.csv_path for r in ranked]}"

            orders = await retrieve(
                queries=["đơn hàng năm 2024"],
                hyde_text=None,
                top_k=3,
            )
            assert any("order" in r.csv_path.lower() for r in orders), \
                f"Expected orders_2024.csv in top results, got {[r.csv_path for r in orders]}"
        finally:
            await catalog_store.delete_session(session_id)
            await index_status_store.delete_session(session_id)
            shutil.rmtree(workspace, ignore_errors=True)

    asyncio.run(_run())
