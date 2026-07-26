"""Chat retrieve_fn — multi-query + HyDE + RRF fusion, plus edge cases (paradedb backend)."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import rag.retriever.paradedb as paradedb


def test_paradedb_retrieve_fn_fuses_multi_queries():
    from rag.retriever.paradedb import make_paradedb_retrieve_fn

    embed_calls = []

    class FakeEmbeddings:
        def embed_documents(self, texts):
            embed_calls.append(list(texts))
            return [[float(i)] * 4 for i, _ in enumerate(texts)]

    query_calls = []
    pools = [
        [{"doc_id": "shared", "csv_path": "shared.csv", "description": "S", "keywords": ["kw1"], "score": 0.9},
         {"doc_id": "only_a", "csv_path": "only_a.csv", "description": "A", "keywords": [], "score": 0.5}],
        [{"doc_id": "only_b", "csv_path": "only_b.csv", "description": "B", "keywords": [], "score": 0.8},
         {"doc_id": "shared", "csv_path": "shared.csv", "description": "S", "keywords": ["kw1"], "score": 0.6}],
        [{"doc_id": "only_c", "csv_path": "only_c.csv", "description": "C", "keywords": [], "score": 0.7},
         {"doc_id": "shared", "csv_path": "shared.csv", "description": "S", "keywords": ["kw1"], "score": 0.4}],
    ]

    async def fake_query_one(self, q, emb, fetch, top_k):
        idx = len(query_calls)
        query_calls.append((self._session_id, q))
        return pools[idx % len(pools)]

    with patch("rag.retriever.paradedb.get_embeddings", return_value=FakeEmbeddings()), \
         patch.object(paradedb.ParadeDBHybridRetriever, "_query_one", fake_query_one):
        fn = make_paradedb_retrieve_fn("sess-1")
        result = asyncio.run(fn(
            queries=["rewritten q", "variant 1", "variant 1"],
            hyde_text="hyde answer",
            top_k=3,
        ))

    # embed_documents called once with deduped texts (variant 1 deduped)
    assert len(embed_calls) == 1
    assert embed_calls[0] == ["rewritten q", "variant 1", "hyde answer"]
    # One SQL call per unique text
    assert len(query_calls) == 3
    assert all(sid == "sess-1" for sid, _ in query_calls)

    paths = [r.csv_path for r in result]
    assert paths[0] == "shared.csv"
    assert result[0].keywords == ["kw1"]


def test_paradedb_retrieve_fn_returns_empty_when_no_queries():
    from rag.retriever.paradedb import make_paradedb_retrieve_fn

    with patch("rag.retriever.paradedb.get_embeddings") as mock_emb, \
         patch.object(paradedb.ParadeDBHybridRetriever, "_query_one") as mock_query:
        fn = make_paradedb_retrieve_fn("sess-x")
        result = asyncio.run(fn(queries=[], hyde_text=None, top_k=5))

    assert result == []
    mock_emb.assert_not_called()
    mock_query.assert_not_called()


def test_paradedb_retrieve_fn_ignores_empty_hyde_and_whitespace():
    from rag.retriever.paradedb import make_paradedb_retrieve_fn

    embed_calls = []

    class FakeEmbeddings:
        def embed_documents(self, texts):
            embed_calls.append(list(texts))
            return [[0.1] * 4 for _ in texts]

    async def fake_query_one(self, q, emb, fetch, top_k):
        return [{"doc_id": "a", "csv_path": "a.csv", "description": "A", "score": 0.9}]

    with patch("rag.retriever.paradedb.get_embeddings", return_value=FakeEmbeddings()), \
         patch.object(paradedb.ParadeDBHybridRetriever, "_query_one", fake_query_one):
        fn = make_paradedb_retrieve_fn("sess-2")
        asyncio.run(fn(queries=["query", "   ", ""], hyde_text="", top_k=3))

    assert embed_calls == [["query"]]


def test_paradedb_retrieve_fn_dedupes_repeated_hyde_matching_query():
    from rag.retriever.paradedb import make_paradedb_retrieve_fn

    embed_calls = []

    class FakeEmbeddings:
        def embed_documents(self, texts):
            embed_calls.append(list(texts))
            return [[0.1] * 4 for _ in texts]

    async def fake_query_one(self, q, emb, fetch, top_k):
        return [{"doc_id": "a", "csv_path": "a.csv", "description": "A", "score": 0.9}]

    with patch("rag.retriever.paradedb.get_embeddings", return_value=FakeEmbeddings()), \
         patch.object(paradedb.ParadeDBHybridRetriever, "_query_one", fake_query_one):
        fn = make_paradedb_retrieve_fn("sess-3")
        asyncio.run(fn(queries=["same"], hyde_text="same", top_k=3))

    # "same" appears in both queries and hyde_text — should dedupe to one text
    assert embed_calls == [["same"]]
