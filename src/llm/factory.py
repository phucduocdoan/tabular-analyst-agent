from __future__ import annotations

from functools import lru_cache

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

from config import settings


@lru_cache(maxsize=1)
def get_chat_model() -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
    )


@lru_cache(maxsize=1)
def get_catalog_llm() -> ChatGoogleGenerativeAI:
    """Low-temperature model for catalog description generation."""
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        temperature=0,
    )


@lru_cache(maxsize=1)
def get_codegen_llm() -> ChatGoogleGenerativeAI:
    """Low-temperature model for pandas code generation."""
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        temperature=0,
    )


@lru_cache(maxsize=1)
def get_local_chat_model() -> ChatOpenAI:
    """Local vLLM / Ollama endpoint (OpenAI-compatible)."""
    return ChatOpenAI(
        base_url=settings.vllm_base_url,
        api_key="dummy",
        model=settings.vllm_model,
    )
