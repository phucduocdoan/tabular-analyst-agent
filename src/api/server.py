from __future__ import annotations

import json
import re
import shutil
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from pydantic import BaseModel, Field

from agents.chat_agent import build_agent, stream_agent
from config import settings
from tools.sandbox import session_dir

_CHECKPOINTS_DB = "checkpoints.db"

_ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls"}
_SAFE_FILENAME = re.compile(r"[^a-zA-Z0-9._ -]+")
_SAFE_SESSION_ID = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncSqliteSaver.from_conn_string(_CHECKPOINTS_DB) as checkpointer:
        app.state.checkpointer = checkpointer
        app.state.agents = {}  # session_id -> compiled agent
        yield


app = FastAPI(title="DeepAgents Data Chat", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=20_000)


@app.get("/")
async def index() -> FileResponse:
    return FileResponse("static/index.html")


@app.get("/api/sessions")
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


@app.post("/api/session")
async def create_session(req: Request) -> dict[str, str]:
    session_id = uuid.uuid4().hex
    session_dir(session_id)
    req.app.state.agents[session_id] = build_agent(session_id, req.app.state.checkpointer)
    return {"session_id": session_id}


@app.delete("/api/session/{session_id}")
async def delete_session(session_id: str, req: Request) -> dict:
    if not _SAFE_SESSION_ID.fullmatch(session_id):
        raise HTTPException(400, "Session ID không hợp lệ")
    workspace = (settings.workspace_root / session_id).resolve()
    if settings.workspace_root.resolve() not in workspace.parents:
        raise HTTPException(400, "Session ID không hợp lệ")
    if not workspace.exists():
        raise HTTPException(404, "Session không tồn tại")
    req.app.state.agents.pop(session_id, None)
    shutil.rmtree(workspace, ignore_errors=True)
    return {"ok": True}


@app.post("/api/upload/{session_id}")
async def upload_file(session_id: str, file: UploadFile = File(...)) -> dict:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in _ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Chỉ hỗ trợ CSV/XLS/XLSX")

    raw = await file.read()
    if len(raw) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File vượt quá {settings.max_upload_mb} MB")

    safe_name = _SAFE_FILENAME.sub("_", Path(file.filename or f"data{suffix}").name)
    target = session_dir(session_id) / safe_name
    target.write_bytes(raw)
    return {"filename": safe_name, "size": len(raw)}


@app.post("/api/chat/stream")
async def chat_stream(request: ChatRequest, req: Request) -> StreamingResponse:
    agent = req.app.state.agents.get(request.session_id)
    if agent is None:
        # Server may have restarted; rebuild agent if workspace still on disk
        if not (settings.workspace_root / request.session_id).exists():
            raise HTTPException(404, "Session không tồn tại")
        agent = build_agent(request.session_id, req.app.state.checkpointer)
        req.app.state.agents[request.session_id] = agent

    # Persist title on first message so the sidebar can show it
    try:
        workspace = session_dir(request.session_id)
        meta_file = workspace / "meta.json"
        if not meta_file.exists():
            meta = {
                "title": request.message[:80],
                "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
            }
            meta_file.write_text(json.dumps(meta, ensure_ascii=False))
    except Exception:
        pass

    async def event_source():
        try:
            async for event in stream_agent(agent, request.session_id, request.message):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as exc:
            error = {"event": "error", "message": str(exc)}
            yield f"data: {json.dumps(error, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
