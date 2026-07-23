"""RRF fusion unit tests."""
from __future__ import annotations

from rag.retriever.rrf import rrf_merge_by_key


def test_rrf_merge_by_key_ranks_common_items_higher():
    list_a = [
        {"csv_path": "a.csv", "description": "A"},
        {"csv_path": "b.csv", "description": "B"},
        {"csv_path": "c.csv", "description": "C"},
    ]
    list_b = [
        {"csv_path": "b.csv", "description": "B"},
        {"csv_path": "d.csv", "description": "D"},
        {"csv_path": "a.csv", "description": "A"},
    ]

    fused = rrf_merge_by_key([list_a, list_b], key="csv_path", top_k=3)
    paths = [r["csv_path"] for r in fused]

    assert paths[0] in ("a.csv", "b.csv")
    assert set(paths[:2]) == {"a.csv", "b.csv"}
    assert all("score" in r for r in fused)


def test_rrf_merge_by_key_dedupes_across_lists():
    """Same key across two lists should collapse to one row with summed score."""
    lists = [
        [{"csv_path": "x.csv"}, {"csv_path": "y.csv"}],
        [{"csv_path": "x.csv"}, {"csv_path": "z.csv"}],
    ]
    fused = rrf_merge_by_key(lists, key="csv_path", top_k=5)
    paths = [r["csv_path"] for r in fused]
    assert paths.count("x.csv") == 1
    assert set(paths) == {"x.csv", "y.csv", "z.csv"}


def test_rrf_merge_by_key_empty_input_returns_empty():
    assert rrf_merge_by_key([], key="csv_path", top_k=3) == []
    assert rrf_merge_by_key([[]], key="csv_path", top_k=3) == []


def test_rrf_merge_by_key_top_k_truncates():
    lst = [{"csv_path": f"f{i}.csv"} for i in range(10)]
    fused = rrf_merge_by_key([lst], key="csv_path", top_k=3)
    assert len(fused) == 3
