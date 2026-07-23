"""BM25Retriever unit tests."""
from __future__ import annotations

import pytest

from rag.retriever.bm25 import BM25Retriever
from schemas.retrieval import ParsedQuery


def test_bm25_retrieve_returns_results(catalog):
    retriever = BM25Retriever(catalog)
    q = ParsedQuery(
        companies=["VNM"], years=[2024], report_types=["kqkd"],
        metric_keywords=["doanh thu"], is_comparison=False, is_derived=False,
    )
    results = retriever.retrieve(q, top_k=3)
    assert len(results) > 0
    assert all(hasattr(r, "doc_id") for r in results)


def test_bm25_hard_filter_by_company(catalog):
    """VNM query must not return HPG docs in top results."""
    retriever = BM25Retriever(catalog)
    q = ParsedQuery(
        companies=["VNM"], years=[2024], report_types=["kqkd"],
        metric_keywords=["doanh thu"], is_comparison=False, is_derived=False,
    )
    results = retriever.retrieve(q, top_k=5)
    companies = {r.doc_id.split("_")[0] for r in results}
    assert "VNM" in companies
    assert "HPG" not in companies


def test_bm25_no_filter_returns_something(catalog):
    """Empty companies/years falls back to full corpus BM25."""
    retriever = BM25Retriever(catalog)
    q = ParsedQuery(
        companies=[], years=[], report_types=[],
        metric_keywords=["lợi nhuận"], is_comparison=False, is_derived=False,
    )
    results = retriever.retrieve(q, top_k=3)
    assert len(results) > 0


def test_bm25_report_type_filter(catalog):
    """kqkd query should prefer income_statement docs."""
    retriever = BM25Retriever(catalog)
    q = ParsedQuery(
        companies=["VNM"], years=[2024], report_types=["kqkd"],
        metric_keywords=["lợi nhuận sau thuế"], is_comparison=False, is_derived=False,
    )
    results = retriever.retrieve(q, top_k=3)
    types = [r.report_type for r in results]
    assert "income_statement" in types
