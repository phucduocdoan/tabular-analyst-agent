"""In-memory hybrid retriever (BM25 + bkai embeddings via RRF). Used by pipeline.runner and as the `local` backend."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from config import settings
from rag.catalog.general import build_index_text
from rag.retriever.bm25 import BM25Retriever, _catalog_text, _tokenize, metadata_boost
from rag.retriever.rrf import rrf_fuse
from rag.retriever.semantic import SemanticIndex
from schemas.retrieval import RetrievedTable


class InMemoryHybridRetriever:
    """BM25 + bkai embeddings fused via RRF. schema_mode controls hard filtering."""

    def __init__(self, catalog: list[dict], schema_mode: str | None = None) -> None:
        self._catalog = catalog
        self._mode = schema_mode or settings.schema_mode

        if self._mode == "bctc":
            self._bm25_retriever = BM25Retriever(catalog)
            texts = [_catalog_text(e) for e in catalog]
        else:
            corpus = [_tokenize(build_index_text(e)) for e in catalog]
            self._bm25 = BM25Okapi(corpus) if corpus else None
            texts = [build_index_text(e) for e in catalog]

        self._sem = SemanticIndex(texts)

    def retrieve(self, question: str, top_k: int = 5) -> list[RetrievedTable]:
        if self._mode == "bctc":
            return self._retrieve_bctc(question, top_k)
        return self._retrieve_general(question, top_k)

    def _retrieve_bctc(self, question: str, top_k: int) -> list[RetrievedTable]:
        from rag.parser.llm_parser import parse_query
        query = parse_query(question, schema_mode=self._mode)

        filtered = self._bm25_retriever._hard_filter(query)
        if filtered:
            candidates = filtered
            corpus = [_tokenize(_catalog_text(self._catalog[i])) for i in candidates]
            bm25_obj = BM25Okapi(corpus)
        else:
            candidates = list(range(len(self._catalog)))
            bm25_obj = self._bm25_retriever._bm25_full

        if not candidates or not bm25_obj:
            return []

        query_tokens = _tokenize(" ".join(query.metric_keywords or query.report_types))
        bm25_scores = np.array(bm25_obj.get_scores(query_tokens), dtype=np.float64)

        q_text = " ".join(
            query.companies + [str(y) for y in query.years] + (query.metric_keywords or query.report_types)
        )
        sem_scores = self._sem.score(q_text, candidates)
        fused = rrf_fuse([bm25_scores, sem_scores])
        boosts = np.array(
            [metadata_boost(self._catalog[idx], query) for idx in candidates],
            dtype=np.float64,
        )
        fused = fused + boosts

        return [
            RetrievedTable(
                doc_id=self._catalog[candidates[i]]["doc_id"],
                csv_path=self._catalog[candidates[i]]["csv_path"],
                score=float(fused[i]),
                report_type=self._catalog[candidates[i]].get("report_type", ""),
                description=self._catalog[candidates[i]].get("description") or "",
                keywords=self._catalog[candidates[i]].get("keywords") or [],
            )
            for i in np.argsort(-fused)[:top_k]
        ]

    def _retrieve_general(self, question: str, top_k: int) -> list[RetrievedTable]:
        if not self._bm25 or not self._catalog:
            return []

        bm25_scores = np.array(self._bm25.get_scores(_tokenize(question)), dtype=np.float64)
        sem_scores = self._sem.score(question)
        fused = rrf_fuse([bm25_scores, sem_scores])

        return [
            RetrievedTable(
                doc_id=self._catalog[i]["doc_id"],
                csv_path=self._catalog[i]["csv_path"],
                score=float(fused[i]),
                report_type=self._catalog[i].get("report_type", ""),
                description=self._catalog[i].get("description") or "",
                keywords=self._catalog[i].get("keywords") or [],
            )
            for i in np.argsort(-fused)[:top_k]
        ]

    def retrieve_multi(
        self,
        queries: list[str],
        hyde_text: str | None = None,
        top_k: int = 5,
    ) -> list[RetrievedTable]:
        """Multi-query BM25 per variant + semantic HyDE, fused via RRF. General mode only."""
        if not self._catalog or not self._bm25:
            return []

        score_arrays = []
        for q in queries:
            score_arrays.append(np.array(self._bm25.get_scores(_tokenize(q)), dtype=np.float64))

        score_arrays.append(self._sem.score(hyde_text or queries[0]))

        fused = rrf_fuse(score_arrays)
        return [
            RetrievedTable(
                doc_id=self._catalog[i]["doc_id"],
                csv_path=self._catalog[i]["csv_path"],
                score=float(fused[i]),
                report_type=self._catalog[i].get("report_type", ""),
                description=self._catalog[i].get("description") or "",
                keywords=self._catalog[i].get("keywords") or [],
            )
            for i in np.argsort(-fused)[:top_k]
        ]


def make_inmemory_retrieve_fn(session_id: str):
    """Session-scoped chat retrieval is not supported by the local backend; use RETRIEVER_BACKEND=paradedb."""
    async def retrieve_fn(queries: list[str], hyde_text: str | None, top_k: int) -> list[RetrievedTable]:
        raise NotImplementedError(
            "Local backend not supported for chat sessions; use RETRIEVER_BACKEND=paradedb"
        )
    return retrieve_fn


def load_bm25_retriever(catalog_path: str | Path) -> BM25Retriever:
    catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    return BM25Retriever(catalog)


def load_inmemory_retriever(catalog_path: str | Path, schema_mode: str | None = None) -> InMemoryHybridRetriever:
    catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    return InMemoryHybridRetriever(catalog, schema_mode)
