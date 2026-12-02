from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from agents.tabular_agent.utils import scrub_paths
from config import settings

router = APIRouter()


@router.get("/")
async def index() -> FileResponse:
    return FileResponse("static/index.html")


@router.get("/api/info")
async def info() -> dict[str, str]:
    """The backend this server is configured with, for the UI subtitle."""
    model = settings.vllm_model if settings.llm_backend == "vllm" else settings.gemini_model
    return {"model": scrub_paths(model), "execution": settings.execution_backend}
