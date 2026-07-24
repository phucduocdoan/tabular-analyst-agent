from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from agents.tabular_agent.agent import TabularAgent
from api.deps import SAFE_SESSION_ID, get_or_create_agent
from rag.retriever.factory import make_retrieve_fn
from api.openai_adapter import build_openai_response, openai_stream
from config import settings
from tools.sandbox import session_dir

router = APIRouter(tags=["chat"])


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=20_000)


class OpenAIMessage(BaseModel):
    role: str
    content: str | None = None


class ChatCompletionRequest(BaseModel):
    model: str = "tabular-agent"
    messages: list[OpenAIMessage]
    stream: bool = False
    session_id: str | None = None  # extension: pins request to a workspace


@router.post("/api/chat/stream")
async def chat_stream(request: ChatRequest, req: Request) -> StreamingResponse:
    agent = req.app.state.agents.get(request.session_id)
    if agent is None:
        if not (settings.workspace_root / request.session_id).exists():
            raise HTTPException(404, "Session không tồn tại")
        agent = TabularAgent(
            session_id=request.session_id,
            checkpointer=req.app.state.checkpointer,
            retrieve_fn=make_retrieve_fn(request.session_id),
        )
        req.app.state.agents[request.session_id] = agent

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
            async for event in agent.stream(request.message, thread_id=request.session_id):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as exc:
            error = {"event": "error", "message": str(exc)}
            yield f"data: {json.dumps(error, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/v1/chat/completions")
async def openai_chat_completions(request: ChatCompletionRequest, req: Request):
    """OpenAI-compatible Chat Completions endpoint.

    Session model: OpenAI protocol is stateless (full messages[] per request), but this
    agent has per-session workspace + checkpoint. Client pins a session via
    `body.session_id` extension. If missing, a fresh ephemeral session is created.
    """
    session_id = request.session_id or uuid.uuid4().hex
    if not SAFE_SESSION_ID.fullmatch(session_id):
        raise HTTPException(400, "Session ID không hợp lệ")
    session_dir(session_id)
    agent = get_or_create_agent(req, session_id)

    last_user = next(
        (m.content for m in reversed(request.messages) if m.role == "user" and m.content),
        None,
    )
    if not last_user:
        raise HTTPException(400, "messages must contain at least one user message with content")

    req_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"

    if request.stream:
        async def sse():
            events = agent.stream(last_user, thread_id=session_id)
            try:
                async for frame in openai_stream(events, request.model, req_id):
                    yield frame
            except Exception as exc:
                error_chunk = {
                    "id": req_id,
                    "object": "chat.completion.chunk",
                    "model": request.model,
                    "choices": [{"index": 0, "delta": {"content": f"[error] {exc}"}, "finish_reason": "stop"}],
                }
                yield f"data: {json.dumps(error_chunk, ensure_ascii=False)}\n\n"
                yield "data: [DONE]\n\n"

        return StreamingResponse(
            sse(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    events = agent.stream(last_user, thread_id=session_id)
    return await build_openai_response(events, request.model, req_id)
