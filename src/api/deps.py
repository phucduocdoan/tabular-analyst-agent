"""Shared FastAPI dependencies and helpers used across routers."""

from __future__ import annotations

import asyncio
import re

from fastapi import Request

from agents.tabular_agent.agent import TabularAgent
from db import catalog_store
from rag.retriever.rrf import rrf_merge_by_key
from rag.retriever.semantic import get_embeddings

CHECKPOINTS_DB = "checkpoints.db"
ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls"}
SAFE_FILENAME = re.compile(r"[^a-zA-Z0-9._ -]+")
SAFE_SESSION_ID = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def make_pgvector_retrieve_fn(session_id: str):
    async def retrieve_fn(queries: list[str], hyde_text: str | None, top_k: int) -> list[dict]:
        candidates = [t for t in (list(queries) + [hyde_text or ""]) if t and t.strip()]
        seen: set[str] = set()
        texts = [t for t in candidates if not (t in seen or seen.add(t))]
        if not texts:
            return []

        embeddings = get_embeddings().embed_documents(texts)
        fetch_k = max(top_k * 2, top_k)
        ranked_lists = await asyncio.gather(*[
            catalog_store.search(session_id, emb, top_k=fetch_k)
            for emb in embeddings
        ])
        return rrf_merge_by_key(ranked_lists, key="csv_path", top_k=top_k)
    return retrieve_fn


def get_or_create_agent(req: Request, session_id: str) -> TabularAgent:
    agent = req.app.state.agents.get(session_id)
    if agent is None:
        agent = TabularAgent(
            session_id=session_id,
            checkpointer=req.app.state.checkpointer,
            retrieve_fn=make_pgvector_retrieve_fn(session_id),
        )
        req.app.state.agents[session_id] = agent
    return agent
