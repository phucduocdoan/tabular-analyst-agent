from __future__ import annotations

from contextlib import asynccontextmanager

from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv(), override=True)

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from agents.tabular_agent.agent import TabularAgent
from api.deps import CHECKPOINTS_DB
from api.routers import chat, sessions, ui
from db.engine import engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncSqliteSaver.from_conn_string(CHECKPOINTS_DB) as checkpointer:
        app.state.checkpointer = checkpointer
        app.state.agents: dict[str, TabularAgent] = {}
        yield
    await engine.dispose()


app = FastAPI(title="CSV Chat", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")

app.include_router(ui.router)
app.include_router(sessions.router)
app.include_router(chat.router)
