"""Retriever factory — dispatch to paradedb or inmemory backend based on config."""
from __future__ import annotations

from config import settings


def make_retrieve_fn(session_id: str):
    if settings.retriever_backend == "paradedb":
        from rag.retriever.paradedb import make_paradedb_retrieve_fn
        return make_paradedb_retrieve_fn(session_id)
    from rag.retriever.inmemory import make_inmemory_retrieve_fn
    return make_inmemory_retrieve_fn(session_id)
