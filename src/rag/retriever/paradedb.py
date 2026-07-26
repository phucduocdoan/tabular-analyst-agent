"""ParadeDB hybrid retriever — native BM25 (pg_search) + vector (pgvector), fused via RRF."""
from __future__ import annotations

import asyncio
from pathlib import Path

from sqlalchemy import text

from db.engine import AsyncSessionLocal
from rag.retriever.rrf import rrf_merge_by_key
from rag.retriever.semantic import get_embeddings
from schemas.retrieval import RetrievedTable

_HYBRID_SEARCH_SQL = text((Path(__file__).parent / "sql" / "hybrid_search.sql").read_text(encoding="utf-8"))


class ParadeDBHybridRetriever:
    """Session-scoped hybrid retriever backed by ParadeDB (pg_search + pgvector)."""

    def __init__(self, session_id: str) -> None:
        self._session_id = session_id

    async def retrieve(
        self,
        queries: list[str],
        hyde_text: str | None = None,
        top_k: int = 5,
    ) -> list[RetrievedTable]:
        texts = self._dedupe(queries, hyde_text)
        if not texts:
            return []

        embeddings = get_embeddings().embed_documents(texts)
        fetch_k = max(top_k * 2, top_k)

        ranked_lists = await asyncio.gather(*[
            self._query_one(q, emb, fetch_k, top_k)
            for q, emb in zip(texts, embeddings)
        ])
        merged = rrf_merge_by_key(list(ranked_lists), key="csv_path", top_k=top_k)
        return [
            RetrievedTable(
                doc_id=d["doc_id"],
                csv_path=d["csv_path"],
                score=d["score"],
                report_type="",
                description=d.get("description") or "",
                keywords=d.get("keywords") or [],
            )
            for d in merged
        ]

    async def _query_one(self, q: str, emb: list[float], fetch: int, top_k: int) -> list[dict]:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                _HYBRID_SEARCH_SQL,
                {"sid": self._session_id, "q": q, "emb": str(emb), "fetch": fetch, "top_k": top_k},
            )
            return [
                {
                    "doc_id": row.doc_id,
                    "csv_path": row.csv_path,
                    "description": row.description or "",
                    "keywords": list(row.keywords or []),
                    "score": round(row.score, 3),
                }
                for row in result
            ]

    @staticmethod
    def _dedupe(queries: list[str], hyde_text: str | None) -> list[str]:
        candidates = list(queries) + ([hyde_text] if hyde_text and hyde_text.strip() else [])
        seen: set[str] = set()
        return [t for t in candidates if t and t.strip() and not (t in seen or seen.add(t))]


def make_paradedb_retrieve_fn(session_id: str):
    retriever = ParadeDBHybridRetriever(session_id)

    async def retrieve_fn(queries: list[str], hyde_text: str | None, top_k: int) -> list[RetrievedTable]:
        return await retriever.retrieve(queries, hyde_text, top_k)

    return retrieve_fn
