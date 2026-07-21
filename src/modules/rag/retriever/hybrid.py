"""Hybrid retrievers: BM25 + bkai Vietnamese semantic embeddings fused via RRF."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from llm.factory import get_embeddings
from modules.rag.retriever.bm25 import BM25Retriever, _catalog_text, _tokenize
from modules.rag.retriever.rrf import rrf_fuse
from schemas.retrieval import ParsedQuery, RetrievedTable


class HybridRetriever:
    """BM25 + bkai Vietnamese embeddings fused via RRF. Takes ParsedQuery."""

    def __init__(self, catalog: list[dict]) -> None:
        self._catalog = catalog
        self._bm25 = BM25Retriever(catalog)
        emb = get_embeddings()
        texts = [_catalog_text(e) for e in catalog]
        vecs = emb.embed_documents(texts)
        mat = np.array(vecs, dtype=np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        self._catalog_mat = mat / np.where(norms == 0, 1, norms)
        self._emb = emb

    def retrieve(self, query: ParsedQuery, top_k: int = 5) -> list[RetrievedTable]:
        filtered = self._bm25._hard_filter(query)
        use_full = len(filtered) == 0
        if use_full:
            candidates = list(range(len(self._catalog)))
            bm25_obj = self._bm25._bm25_full
        else:
            candidates = self._bm25._rt_filter(filtered, query)
            corpus = [_tokenize(_catalog_text(self._catalog[i])) for i in candidates]
            bm25_obj = BM25Okapi(corpus)

        if not candidates or not bm25_obj:
            return []

        query_tokens = _tokenize(" ".join(query.metric_keywords or query.report_types))
        bm25_scores = np.array(bm25_obj.get_scores(query_tokens), dtype=np.float64)

        q_text = " ".join(
            query.companies + [str(y) for y in query.years] + (query.metric_keywords or query.report_types)
        )
        q_vec = np.array(self._emb.embed_query(q_text), dtype=np.float32)
        q_norm = float(np.linalg.norm(q_vec))
        q_vec /= q_norm if q_norm else 1
        sem_scores = (self._catalog_mat[candidates] @ q_vec).astype(np.float64)

        fused = rrf_fuse([bm25_scores, sem_scores])
        top_local = list(np.argsort(-fused)[:top_k])

        return [
            RetrievedTable(
                doc_id=self._catalog[candidates[i]]["doc_id"],
                csv_path=self._catalog[candidates[i]]["csv_path"],
                score=float(fused[i]),
                report_type=self._catalog[candidates[i]].get("report_type", ""),
            )
            for i in top_local
        ]


def _general_catalog_text(entry: dict) -> str:
    parts = [
        entry.get("description", ""),
        " ".join(entry.get("keywords", [])),
        " ".join(entry.get("key_items", [])),
    ]
    return " ".join(p for p in parts if p)


class GeneralRetriever:
    """BM25 + bkai embeddings for arbitrary CSV catalogs. Takes question: str."""

    def __init__(self, catalog: list[dict]) -> None:
        self._catalog = catalog
        corpus = [_tokenize(_general_catalog_text(e)) for e in catalog]
        self._bm25 = BM25Okapi(corpus) if corpus else None
        emb = get_embeddings()
        texts = [_general_catalog_text(e) for e in catalog]
        vecs = emb.embed_documents(texts)
        mat = np.array(vecs, dtype=np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        self._mat = mat / np.where(norms == 0, 1, norms)
        self._emb = emb

    def retrieve(self, question: str, top_k: int = 5) -> list[RetrievedTable]:
        if not self._bm25 or not self._catalog:
            return []

        bm25_scores = np.array(self._bm25.get_scores(_tokenize(question)), dtype=np.float64)
        q_vec = np.array(self._emb.embed_query(question), dtype=np.float32)
        q_norm = float(np.linalg.norm(q_vec))
        q_vec /= q_norm if q_norm else 1
        sem_scores = (self._mat @ q_vec).astype(np.float64)

        fused = rrf_fuse([bm25_scores, sem_scores])
        top_idx = list(np.argsort(-fused)[:top_k])

        return [
            RetrievedTable(
                doc_id=self._catalog[i]["doc_id"],
                csv_path=self._catalog[i]["csv_path"],
                score=float(fused[i]),
                report_type=self._catalog[i].get("report_type", ""),
            )
            for i in top_idx
        ]


def load_bm25_retriever(catalog_path: str | Path) -> BM25Retriever:
    catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    return BM25Retriever(catalog)


def load_hybrid_retriever(catalog_path: str | Path) -> HybridRetriever:
    catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    return HybridRetriever(catalog)


def load_general_retriever(catalog_path: str | Path) -> GeneralRetriever:
    catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    return GeneralRetriever(catalog)
