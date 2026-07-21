from __future__ import annotations

from functools import lru_cache
from typing import Any

from langchain_openai import ChatOpenAI

from config import settings


def get_chat_model(**kwargs) -> ChatOpenAI:
    return ChatOpenAI(
        base_url=settings.vllm_base_url,
        api_key="dummy",
        model=settings.vllm_model,
        **kwargs,
    )


class _STEmbeddings:
    """Thin LangChain-compatible wrapper around sentence-transformers."""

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


@lru_cache(maxsize=1)
def get_embeddings() -> _STEmbeddings:
    return _STEmbeddings(
        model_name=settings.embedding_model,
        device=settings.embedding_device,
        normalize=True,
    )
