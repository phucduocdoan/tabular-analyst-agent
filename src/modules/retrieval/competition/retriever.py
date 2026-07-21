"""BM25 Retriever for competition domain (BCTC).

Two-stage retrieval:
  1. Hard filter  — exact match on company + year from ParsedQuery
  2. BM25 ranking — score filtered subset on metric_keywords
  3. Derived fix   — if is_derived, force both bcdk + kqkd to be included
  4. Fallback      — if hard filter returns 0 results, skip filter and score all
"""

from __future__ import annotations

import json
from pathlib import Path

from rank_bm25 import BM25Okapi

from modules.retrieval.competition.parser import ParsedQuery
from modules.types import RetrievedTable, _ALL_QUERY_RT, _QUERY_RT_TO_CATALOG


def _tokenize(text: str) -> list[str]:
    import re
    tokens = re.split(r"[\s,./\-|]+", text.lower())
    return [t for t in tokens if t]


def _catalog_text(entry: dict) -> str:
    parts = [
        entry.get("company", ""),
        str(entry.get("year", "")),
        entry.get("report_type_vi", ""),
        entry.get("report_type", ""),
        " ".join(entry.get("keywords", [])),
        " ".join(entry.get("key_items", [])),
    ]
    return " ".join(p for p in parts if p)


class BM25Retriever:
    def __init__(self, catalog: list[dict]) -> None:
        self._catalog = catalog
        corpus = [_tokenize(_catalog_text(e)) for e in catalog]
        self._bm25_full = BM25Okapi(corpus) if corpus else None

    def retrieve(self, query: ParsedQuery, top_k: int = 5) -> list[RetrievedTable]:
        filtered = self._hard_filter(query)
        use_full = len(filtered) == 0

        if use_full:
            filtered = list(range(len(self._catalog)))
            bm25 = self._bm25_full
        else:
            filtered = self._rt_filter(filtered, query)
            corpus = [_tokenize(_catalog_text(self._catalog[i])) for i in filtered]
            bm25 = BM25Okapi(corpus) if corpus else None

        if not bm25 or not filtered:
            return []

        query_tokens = _tokenize(" ".join(query.metric_keywords or query.report_types))
        raw_scores = bm25.get_scores(query_tokens)

        scored: list[tuple[int, float]] = [
            (filtered[i], float(raw_scores[i])) for i in range(len(filtered))
        ]
        scored.sort(key=lambda x: x[1], reverse=True)

        if query.is_derived and not use_full:
            scored = self._force_derived_types(scored, query)

        top = scored[:top_k]

        return [
            RetrievedTable(
                doc_id=self._catalog[idx]["doc_id"],
                csv_path=self._catalog[idx]["csv_path"],
                score=score,
                report_type=self._catalog[idx].get("report_type", ""),
            )
            for idx, score in top
        ]

    def _rt_filter(self, indices: list[int], query: ParsedQuery) -> list[int]:
        qt = set(query.report_types)
        if not qt or qt >= _ALL_QUERY_RT:
            return indices
        allowed = {_QUERY_RT_TO_CATALOG[rt] for rt in qt if rt in _QUERY_RT_TO_CATALOG}
        filtered = [i for i in indices if self._catalog[i].get("report_type", "") in allowed]
        return filtered if filtered else indices

    def _hard_filter(self, query: ParsedQuery) -> list[int]:
        if not query.companies and not query.years:
            return []

        indices: list[int] = []
        for i, entry in enumerate(self._catalog):
            company_match = (
                not query.companies
                or entry.get("company", "").upper() in [c.upper() for c in query.companies]
            )
            year_match = (
                not query.years
                or entry.get("year") in query.years
            )
            if company_match and year_match:
                indices.append(i)
        return indices

    def _force_derived_types(
        self, scored: list[tuple[int, float]], query: ParsedQuery
    ) -> list[tuple[int, float]]:
        present_scored_ids = {idx for idx, _ in scored}
        extra: list[tuple[int, float]] = []
        for company in query.companies:
            for year in query.years:
                for entry in self._catalog:
                    if (
                        entry.get("company", "").upper() == company.upper()
                        and entry.get("year") == year
                        and entry.get("report_type", "") in {"balance_sheet", "income_statement"}
                    ):
                        idx = self._catalog.index(entry)
                        if idx not in present_scored_ids:
                            extra.append((idx, 0.1))
                            present_scored_ids.add(idx)
        return scored + extra


def _rrf_scores(scores_list: list, k: int = 60):
    import numpy as np
    n = len(scores_list[0])
    rrf = np.zeros(n, dtype=np.float64)
    for scores in scores_list:
        scores = np.asarray(scores, dtype=np.float64)
        order = np.argsort(-scores)
        ranks = np.empty(n, dtype=np.int64)
        ranks[order] = np.arange(n)
        rrf += 1.0 / (k + ranks)
    return rrf


class HybridRetriever:
    """BM25 + semantic embedding retrieval fused via Reciprocal Rank Fusion."""

    def __init__(self, catalog: list[dict], google_api_key: str) -> None:
        import numpy as np
        from langchain_google_genai import GoogleGenerativeAIEmbeddings

        self._catalog = catalog
        self._bm25_retriever = BM25Retriever(catalog)

        emb = GoogleGenerativeAIEmbeddings(
            model="models/gemini-embedding-001",
            google_api_key=google_api_key,
        )
        texts = [_catalog_text(e) for e in catalog]
        vecs = emb.embed_documents(texts)
        mat = np.array(vecs, dtype=np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        self._catalog_mat = mat / np.where(norms == 0, 1, norms)
        self._emb = emb

    def retrieve(self, query: ParsedQuery, top_k: int = 5) -> list[RetrievedTable]:
        import numpy as np
        from rank_bm25 import BM25Okapi

        filtered = self._bm25_retriever._hard_filter(query)
        use_full = len(filtered) == 0
        if use_full:
            candidates = list(range(len(self._catalog)))
        else:
            candidates = self._bm25_retriever._rt_filter(filtered, query)

        if not candidates:
            return []

        if use_full:
            bm25 = self._bm25_retriever._bm25_full
        else:
            corpus = [_tokenize(_catalog_text(self._catalog[i])) for i in candidates]
            bm25 = BM25Okapi(corpus)
        query_tokens = _tokenize(" ".join(query.metric_keywords or query.report_types))
        bm25_scores = np.array(bm25.get_scores(query_tokens), dtype=np.float64)

        q_text = " ".join(
            query.companies
            + [str(y) for y in query.years]
            + (query.metric_keywords or query.report_types)
        )
        q_vec = np.array(self._emb.embed_query(q_text), dtype=np.float32)
        q_norm = float(np.linalg.norm(q_vec))
        q_vec /= q_norm if q_norm else 1
        sem_scores = (self._catalog_mat[candidates] @ q_vec).astype(np.float64)

        rrf = _rrf_scores([bm25_scores, sem_scores])
        top_local = list(np.argsort(-rrf)[:top_k])

        return [
            RetrievedTable(
                doc_id=self._catalog[candidates[i]]["doc_id"],
                csv_path=self._catalog[candidates[i]]["csv_path"],
                score=float(rrf[i]),
                report_type=self._catalog[candidates[i]].get("report_type", ""),
            )
            for i in top_local
        ]


def load_retriever(catalog_path: str | Path) -> BM25Retriever:
    catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    return BM25Retriever(catalog)


def load_hybrid_retriever(catalog_path: str | Path) -> HybridRetriever:
    from config import settings
    catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    return HybridRetriever(catalog, google_api_key=settings.google_api_key)
