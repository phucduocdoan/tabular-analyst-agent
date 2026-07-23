from __future__ import annotations

from functools import lru_cache
from typing import Protocol

import numpy as np

from config import settings


class Embeddings(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        ...

    def embed_query(self, text: str) -> list[float]:
        ...


class _STEmbeddings:
    def __init__(self, model_name: str, device: str, normalize: bool = True) -> None:
        from sentence_transformers import SentenceTransformer
        self._model = SentenceTransformer(model_name, device=device)
        self._normalize = normalize

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vecs = self._model.encode(texts, normalize_embeddings=self._normalize, convert_to_numpy=True)
        return vecs.tolist()

    def embed_query(self, text: str) -> list[float]:
        vec = self._model.encode(text, normalize_embeddings=self._normalize, convert_to_numpy=True)
        return vec.tolist()


class _GeminiEmbeddings:
    def __init__(self, model_name: str, google_api_key: str) -> None:
        from langchain_google_genai import GoogleGenerativeAIEmbeddings
        self._model = GoogleGenerativeAIEmbeddings(
            model=model_name,
            google_api_key=google_api_key,
        )

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._model.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._model.embed_query(text)


def _use_gemini_embeddings(model_name: str) -> bool:
    return model_name.startswith("models/gemini") or model_name.startswith("gemini-")


@lru_cache(maxsize=1)
def get_embeddings() -> Embeddings:
    if _use_gemini_embeddings(settings.embedding_model):
        return _GeminiEmbeddings(
            model_name=settings.embedding_model,
            google_api_key=settings.google_api_key,
        )
    return _STEmbeddings(
        model_name=settings.embedding_model,
        device=settings.embedding_device,
        normalize=True,
    )


class SemanticIndex:
    """Pre-computed normalized embedding matrix for a fixed set of texts."""

    def __init__(self, texts: list[str]) -> None:
        emb = get_embeddings()
        self._emb = emb
        mat = np.array(emb.embed_documents(texts), dtype=np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        self._mat = mat / np.where(norms == 0, 1, norms)

    def score(self, query: str, indices: list[int] | None = None) -> np.ndarray:
        """Cosine similarity scores for all (or a subset of) indexed texts."""
        q_vec = np.array(self._emb.embed_query(query), dtype=np.float32)
        q_norm = float(np.linalg.norm(q_vec))
        q_vec /= q_norm if q_norm else 1
        mat = self._mat[indices] if indices is not None else self._mat
        return (mat @ q_vec).astype(np.float64)
