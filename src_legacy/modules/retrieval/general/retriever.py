"""GeneralRetriever.

BM25 + semantic embedding retrieval for arbitrary CSV catalogs.
No hard filter (company/year) or report-type filter — full catalog search.
Takes question: str directly (no ParsedQuery needed).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from rank_bm25 import BM25Okapi

from config import settings
from modules.types import RetrievedTable


def _tokenize(text: str) -> list[str]:
    tokens = re.split(r"[\s,./\-|]+", text.lower())
    return [t for t in tokens if t]


def _catalog_text(entry: dict) -> str:
    parts = [
        entry.get("description", ""),
        " ".join(entry.get("keywords", [])),
        " ".join(entry.get("key_items", [])),
    ]
    return " ".join(p for p in parts if p)


def _rrf(scores_list: list[np.ndarray], k: int = 60) -> np.ndarray:
    n = len(scores_list[0])
    rrf = np.zeros(n, dtype=np.float64)
    for scores in scores_list:
        order = np.argsort(-scores)
        ranks = np.empty(n, dtype=np.int64)
        ranks[order] = np.arange(n)
        rrf += 1.0 / (k + ranks)
    return rrf


class GeneralRetriever:
    def __init__(self, catalog: list[dict], google_api_key: str) -> None:
        self._catalog = catalog
        corpus = [_tokenize(_catalog_text(e)) for e in catalog]
        self._bm25 = BM25Okapi(corpus) if corpus else None

        emb = GoogleGenerativeAIEmbeddings(
            model="models/gemini-embedding-001",
            google_api_key=google_api_key,
        )
        texts = [_catalog_text(e) for e in catalog]
        vecs = emb.embed_documents(texts)
        mat = np.array(vecs, dtype=np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        self._mat = mat / np.where(norms == 0, 1, norms)
        self._emb = emb

    def retrieve(self, question: str, top_k: int = 5) -> list[RetrievedTable]:
        if not self._bm25 or not self._catalog:
            return []

        bm25_scores = np.array(
            self._bm25.get_scores(_tokenize(question)), dtype=np.float64
        )

        q_vec = np.array(self._emb.embed_query(question), dtype=np.float32)
        q_norm = float(np.linalg.norm(q_vec))
        q_vec /= q_norm if q_norm else 1
        sem_scores = (self._mat @ q_vec).astype(np.float64)

        fused = _rrf([bm25_scores, sem_scores])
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


def load_general_retriever(catalog_path: str | Path) -> GeneralRetriever:
    catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    return GeneralRetriever(catalog, google_api_key=settings.google_api_key)
