"""Embedding provider routing (Gemini vs local bi-encoder)."""
from __future__ import annotations


def test_embedding_model_routes_to_gemini_provider():
    from rag.retriever.semantic import _use_gemini_embeddings

    assert _use_gemini_embeddings("models/gemini-embedding-001")
    assert _use_gemini_embeddings("gemini-embedding-001")
    assert not _use_gemini_embeddings("bkai-foundation-models/vietnamese-bi-encoder")
