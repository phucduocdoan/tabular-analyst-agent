from __future__ import annotations

from functools import lru_cache

from langchain_core.language_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

from config import settings


def _build(
    *,
    temperature: float | None = None,
    vllm_model_override: str = "",
) -> BaseChatModel:
    if settings.llm_backend == "vllm":
        kwargs: dict = {
            "base_url": settings.vllm_base_url,
            "api_key": "dummy",
            "model": vllm_model_override or settings.vllm_model,
        }
        if temperature is not None:
            kwargs["temperature"] = temperature
        return ChatOpenAI(**kwargs)

    kwargs = {"model": settings.gemini_model}
    if temperature is not None:
        kwargs["temperature"] = temperature
    return ChatGoogleGenerativeAI(**kwargs)


@lru_cache(maxsize=1)
def get_chat_model() -> BaseChatModel:
    return _build()


@lru_cache(maxsize=1)
def get_catalog_llm() -> BaseChatModel:
    """Low-temperature model for catalog description generation."""
    return _build(temperature=0)


@lru_cache(maxsize=1)
def get_codegen_llm() -> BaseChatModel:
    """Low-temperature model for pandas code generation."""
    return _build(temperature=0, vllm_model_override=settings.vllm_codegen_model)


@lru_cache(maxsize=1)
def get_local_chat_model() -> ChatOpenAI:
    """Direct local vLLM / Ollama endpoint, regardless of llm_backend."""
    return ChatOpenAI(
        base_url=settings.vllm_base_url,
        api_key="dummy",
        model=settings.vllm_model,
    )
