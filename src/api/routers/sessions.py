from __future__ import annotations

import asyncio
import json
import os
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Request, UploadFile
from loguru import logger
from pydantic import BaseModel, Field

from agents.tabular_agent.agent import TabularAgent
from agents.tabular_agent.utils import scrub_paths
from api.deps import (
    ALLOWED_EXTENSIONS,
    SAFE_FILENAME,
    SAFE_SESSION_ID,
)
from rag.retriever.factory import make_retrieve_fn
from config import settings
from db import catalog_store, index_status_store
from llm.factory import get_catalog_llm
from rag.catalog.general import build_catalog_entry, build_index_text
from rag.retriever.semantic import get_embeddings
from tools.file_summary import summarize
from tools.profiler import WorkbookProfiler
from tools.sandbox import session_dir

router = APIRouter(prefix="/api", tags=["sessions"])


@router.get("/sessions")
async def list_sessions() -> list[dict]:
    root = settings.workspace_root.resolve()
    if not root.exists():
        return []
    sessions = []
    for d in root.iterdir():
        if not d.is_dir():
            continue
        meta_file = d / "meta.json"
        if not meta_file.exists():
            continue
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            sessions.append({"session_id": d.name, **meta})
        except Exception:
            pass
    sessions.sort(key=lambda s: s.get("created_at", ""), reverse=True)
    return sessions


@router.post("/session")
async def create_session(req: Request) -> dict[str, str]:
    session_id = uuid.uuid4().hex
    session_dir(session_id)
    req.app.state.agents[session_id] = TabularAgent(
        session_id=session_id,
        checkpointer=req.app.state.checkpointer,
        retrieve_fn=make_retrieve_fn(session_id),
    )
    return {"session_id": session_id}


@router.delete("/session/{session_id}")
async def delete_session(session_id: str, req: Request) -> dict:
    if not SAFE_SESSION_ID.fullmatch(session_id):
        raise HTTPException(400, "Invalid session ID")
    workspace = (settings.workspace_root / session_id).resolve()
    if settings.workspace_root.resolve() not in workspace.parents:
        raise HTTPException(400, "Invalid session ID")
    if not workspace.exists():
        raise HTTPException(404, "Session not found")
    req.app.state.agents.pop(session_id, None)
    # first, so a failed delete leaves the workspace in place and the request can be retried
    await req.app.state.checkpointer.adelete_thread(session_id)
    shutil.rmtree(workspace, ignore_errors=True)
    await catalog_store.delete_session(session_id)
    await index_status_store.delete_session(session_id)
    return {"ok": True}


@router.get("/session/{session_id}/files")
async def list_session_files(session_id: str) -> list[dict]:
    if not SAFE_SESSION_ID.fullmatch(session_id):
        raise HTTPException(400, "Invalid session ID")
    return await index_status_store.list_for_session(session_id)


@router.get("/session/{session_id}/files/{filename}/summary")
async def file_summary(session_id: str, filename: str, sheet: str | None = None) -> dict:
    """Preview rows, column stats, data health and suggested questions of one uploaded file."""
    if not SAFE_SESSION_ID.fullmatch(session_id):
        raise HTTPException(400, "Invalid session ID")
    data_dir = (settings.workspace_root / session_id / "data").resolve()
    path = (data_dir / filename).resolve()
    if path.parent != data_dir or not path.is_file():
        raise HTTPException(404, "File not found")
    try:
        return await asyncio.to_thread(summarize, path, sheet)
    except KeyError:
        raise HTTPException(404, "Sheet not found")
    except Exception as exc:
        logger.opt(exception=exc).warning("file summary failed session_id={} file={}", session_id, filename)
        raise HTTPException(422, f"Could not read this file: {scrub_paths(str(exc))}")


class RenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=80)


@router.patch("/session/{session_id}")
async def rename_session(session_id: str, body: RenameRequest) -> dict:
    if not SAFE_SESSION_ID.fullmatch(session_id):
        raise HTTPException(400, "Invalid session ID")
    meta_file = settings.workspace_root / session_id / "meta.json"
    title = " ".join(body.title.split())
    if not title:
        raise HTTPException(422, "Title must not be empty")
    if not meta_file.exists():
        raise HTTPException(404, "Session not found")
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    meta["title"] = title
    tmp = meta_file.with_name(meta_file.name + ".tmp")  # replace atomically: a crash mid-write must not leave a broken meta.json
    tmp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, meta_file)
    return {"title": title}


async def _index_file(session_id: str, file_path: Path) -> None:
    """Background: profile file, embed description, upsert to pgvector catalog."""
    filename = file_path.name
    try:
        await index_status_store.upsert_status(session_id, filename, "pending")
    except Exception as exc:
        logger.opt(exception=exc).warning(
            "index status pending failed session_id={} file={}",
            session_id, filename,
        )

    try:
        profile_json = WorkbookProfiler().profile(str(file_path))
        llm = get_catalog_llm()
        entry = await asyncio.get_event_loop().run_in_executor(
            None, build_catalog_entry, profile_json, llm
        )
        doc_text = build_index_text(entry)
        embedding = get_embeddings().embed_query(doc_text)
        csv_path = f"data/{filename}"
        await catalog_store.upsert(
            session_id, filename, csv_path,
            entry["description"], entry["keywords"], entry["key_items"],
            doc_text, embedding,
        )
        await index_status_store.upsert_status(session_id, filename, "ready")
    except Exception as exc:
        logger.opt(exception=exc).warning(
            "catalog indexing failed session_id={} file={}",
            session_id, filename,
        )
        try:
            await index_status_store.upsert_status(session_id, filename, "failed", scrub_paths(str(exc)))
        except Exception:
            logger.exception("failed to mark index status as failed")


@router.post("/upload/{session_id}")
async def upload_file(
    session_id: str,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
) -> dict:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Only CSV/XLS/XLSX files are supported")

    raw = await file.read()
    if len(raw) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File exceeds {settings.max_upload_mb} MB")

    safe_name = SAFE_FILENAME.sub("_", Path(file.filename or f"data{suffix}").name)
    data_dir = session_dir(session_id) / "data"
    data_dir.mkdir(exist_ok=True)
    dest = data_dir / safe_name
    dest.write_bytes(raw)
    background_tasks.add_task(_index_file, session_id, dest)
    return {"filename": safe_name, "size": len(raw)}
