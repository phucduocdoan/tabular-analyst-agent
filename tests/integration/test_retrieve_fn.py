"""Chat retrieve_fn — multi-query + HyDE + RRF fusion, plus edge cases."""
from __future__ import annotations

import asyncio
from unittest.mock import patch


def test_pgvector_retrieve_fn_fuses_multi_queries():
    from api.deps import make_pgvector_retrieve_fn

    embed_calls = []

    class FakeEmbeddings:
        def embed_documents(self, texts):
            embed_calls.append(list(texts))
            return [[float(i)] * 4 for i, _ in enumerate(texts)]

    search_calls = []

    async def fake_search(session_id, embedding, top_k=5):
        search_calls.append((session_id, tuple(embedding), top_k))
        idx = int(embedding[0])
        pools = [
            [{"csv_path": "shared.csv", "description": "S"},
             {"csv_path": "only_a.csv", "description": "A"}],
            [{"csv_path": "only_b.csv", "description": "B"},
             {"csv_path": "shared.csv", "description": "S"}],
            [{"csv_path": "only_c.csv", "description": "C"},
             {"csv_path": "shared.csv", "description": "S"}],
        ]
        return pools[idx % len(pools)]

    with patch("api.deps.get_embeddings", return_value=FakeEmbeddings()), \
         patch("api.deps.catalog_store.search", side_effect=fake_search):
        fn = make_pgvector_retrieve_fn("sess-1")
        result = asyncio.run(fn(
            queries=["rewritten q", "variant 1", "variant 1"],
            hyde_text="hyde answer",
            top_k=3,
        ))

    # embed_documents called once with the deduped list of texts.
    assert len(embed_calls) == 1
    assert embed_calls[0] == ["rewritten q", "variant 1", "hyde answer"]
    # One search per unique embedding.
    assert len(search_calls) == 3
    assert all(sid == "sess-1" for sid, _, _ in search_calls)
    assert all(tk == 6 for _, _, tk in search_calls)

    paths = [r["csv_path"] for r in result]
    assert paths[0] == "shared.csv"


def test_pgvector_retrieve_fn_returns_empty_when_no_queries():
    from api.deps import make_pgvector_retrieve_fn

    with patch("api.deps.get_embeddings") as mock_emb, \
         patch("api.deps.catalog_store.search") as mock_search:
        fn = make_pgvector_retrieve_fn("sess-x")
        result = asyncio.run(fn(queries=[], hyde_text=None, top_k=5))

    assert result == []
    mock_emb.assert_not_called()
    mock_search.assert_not_called()


def test_pgvector_retrieve_fn_ignores_empty_hyde_and_whitespace():
    from api.deps import make_pgvector_retrieve_fn

    embed_calls = []

    class FakeEmbeddings:
        def embed_documents(self, texts):
            embed_calls.append(list(texts))
            return [[0.1] * 4 for _ in texts]

    async def fake_search(session_id, embedding, top_k=5):
        return [{"csv_path": "a.csv", "description": "A"}]

    with patch("api.deps.get_embeddings", return_value=FakeEmbeddings()), \
         patch("api.deps.catalog_store.search", side_effect=fake_search):
        fn = make_pgvector_retrieve_fn("sess-2")
        asyncio.run(fn(queries=["query", "   ", ""], hyde_text="", top_k=3))

    assert embed_calls == [["query"]]


def test_pgvector_retrieve_fn_dedupes_repeated_hyde_matching_query():
    from api.deps import make_pgvector_retrieve_fn

    embed_calls = []

    class FakeEmbeddings:
        def embed_documents(self, texts):
            embed_calls.append(list(texts))
            return [[0.1] * 4 for _ in texts]

    async def fake_search(session_id, embedding, top_k=5):
        return [{"csv_path": "a.csv", "description": "A"}]

    with patch("api.deps.get_embeddings", return_value=FakeEmbeddings()), \
         patch("api.deps.catalog_store.search", side_effect=fake_search):
        fn = make_pgvector_retrieve_fn("sess-3")
        asyncio.run(fn(queries=["same"], hyde_text="same", top_k=3))

    assert embed_calls == [["same"]]
