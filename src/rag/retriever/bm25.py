from __future__ import annotations

import re

from rank_bm25 import BM25Okapi

from schemas.retrieval import ParsedQuery, RetrievedTable

_QUERY_RT_TO_CATALOG: dict[str, str] = {
    "bcdk": "balance_sheet",
    "kqkd": "income_statement",
    "lctt": "cash_flow",
    "tm":   "notes",
}
_ALL_QUERY_RT = frozenset(_QUERY_RT_TO_CATALOG)


def _tokenize(text: str) -> list[str]:
    tokens = re.split(r"[\s,./\-|]+", text.lower())
    return [t for t in tokens if t]


def _catalog_text(entry: dict) -> str:
    parts = [
        entry.get("company", ""),
        str(entry.get("year", "")),
        entry.get("report_type_vi", ""),
        entry.get("report_type", ""),
        entry.get("description", ""),
        " ".join(entry.get("keywords", [])),
        " ".join(entry.get("key_items", [])),
    ]
    return " ".join(p for p in parts if p)


def _allowed_report_types(query: ParsedQuery) -> set[str]:
    qt = set(query.report_types)
    if not qt or qt >= _ALL_QUERY_RT:
        return set()
    return {_QUERY_RT_TO_CATALOG[rt] for rt in qt if rt in _QUERY_RT_TO_CATALOG}


def _mentions_previous_period(query: ParsedQuery) -> bool:
    text = " ".join(query.metric_keywords + query.report_types).lower()
    return any(token in text for token in ("nam_truoc", "năm trước", "kỳ trước", "ky truoc"))


def metadata_boost(entry: dict, query: ParsedQuery) -> float:
    boost = 0.0

    allowed = _allowed_report_types(query)
    if allowed and entry.get("report_type", "") in allowed:
        boost += 0.03

    year = entry.get("year")
    if query.years and isinstance(year, int):
        if year in query.years:
            boost += 0.04
        if _mentions_previous_period(query) and (year - 1) in query.years:
            boost += 0.035

    return boost


class BM25Retriever:
    def __init__(self, catalog: list[dict]) -> None:
        self._catalog = catalog
        corpus = [_tokenize(_catalog_text(e)) for e in catalog]
        self._bm25_full = BM25Okapi(corpus) if corpus else None

    def retrieve(self, query: ParsedQuery, top_k: int = 5) -> list[RetrievedTable]:
        filtered = self._hard_filter(query)
        use_full = len(filtered) == 0

        if use_full:
            candidates = list(range(len(self._catalog)))
            bm25 = self._bm25_full
        else:
            candidates = filtered
            corpus = [_tokenize(_catalog_text(self._catalog[i])) for i in candidates]
            bm25 = BM25Okapi(corpus) if corpus else None

        if not bm25 or not candidates:
            return []

        query_tokens = _tokenize(" ".join(query.metric_keywords or query.report_types))
        raw_scores = bm25.get_scores(query_tokens)
        scored: list[tuple[int, float]] = []
        for i in range(len(candidates)):
            idx = candidates[i]
            score = float(raw_scores[i]) + metadata_boost(self._catalog[idx], query)
            scored.append((idx, score))
        scored.sort(key=lambda x: x[1], reverse=True)

        if query.is_derived and not use_full:
            scored = self._force_derived_types(scored, query)

        return [
            RetrievedTable(
                doc_id=self._catalog[idx]["doc_id"],
                csv_path=self._catalog[idx]["csv_path"],
                score=score,
                report_type=self._catalog[idx].get("report_type", ""),
            )
            for idx, score in scored[:top_k]
        ]

    def _hard_filter(self, query: ParsedQuery) -> list[int]:
        if not query.companies:
            return []
        result = []
        for i, entry in enumerate(self._catalog):
            company_ok = (
                not query.companies
                or entry.get("company", "").upper() in [c.upper() for c in query.companies]
            )
            if company_ok:
                result.append(i)
        return result

    def _rt_filter(self, indices: list[int], query: ParsedQuery) -> list[int]:
        return indices

    def _force_derived_types(
        self, scored: list[tuple[int, float]], query: ParsedQuery
    ) -> list[tuple[int, float]]:
        present = {idx for idx, _ in scored}
        extra: list[tuple[int, float]] = []
        for company in query.companies:
            for year in query.years:
                for i, entry in enumerate(self._catalog):
                    if (
                        entry.get("company", "").upper() == company.upper()
                        and entry.get("year") == year
                        and entry.get("report_type", "") in {"balance_sheet", "income_statement"}
                        and i not in present
                    ):
                        extra.append((i, 0.1))
                        present.add(i)
        return scored + extra
