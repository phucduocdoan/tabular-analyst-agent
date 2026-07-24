"""Shared FastAPI dependencies and helpers used across routers."""

from __future__ import annotations

import re

from fastapi import Request

from agents.tabular_agent.agent import TabularAgent
from rag.retriever.factory import make_retrieve_fn

CHECKPOINTS_DB = "checkpoints.db"
ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls"}
SAFE_FILENAME = re.compile(r"[^a-zA-Z0-9._ -]+")
SAFE_SESSION_ID = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def get_or_create_agent(req: Request, session_id: str) -> TabularAgent:
    agent = req.app.state.agents.get(session_id)
    if agent is None:
        agent = TabularAgent(
            session_id=session_id,
            checkpointer=req.app.state.checkpointer,
            retrieve_fn=make_retrieve_fn(session_id),
        )
        req.app.state.agents[session_id] = agent
    return agent
