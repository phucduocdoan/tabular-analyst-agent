from __future__ import annotations

import asyncio
import json
import uuid
from contextlib import aclosing
from datetime import datetime, timezone

import anyio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from loguru import logger
from pydantic import BaseModel, Field

from agents.tabular_agent.agent import TabularAgent
from agents.tabular_agent.lang import pick
from agents.tabular_agent.utils import message_text, scrub_paths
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


def _ui_event(event: dict) -> dict:
    """Map agent step_* events to the tool_start/tool_result frames the web UI renders.

    Done here (not in the agent) so the OpenAI adapter never sees them as tool calls.
    """
    kind = event.get("event")
    if kind == "step_start":
        return {"event": "tool_start", "id": event["id"], "name": event["title"], "input": scrub_paths(event["content"])}
    if kind == "step_result":
        return {
            "event": "tool_result", "id": event["id"], "name": event["title"],
            "content": scrub_paths(event["content"]), "status": event["status"],
        }
    return event


@router.get("/api/session/{session_id}/messages")
async def session_messages(session_id: str, req: Request) -> list[dict]:
    """Stored user/assistant messages of a thread, oldest first (for reloading a thread in the UI)."""
    if not SAFE_SESSION_ID.fullmatch(session_id):
        raise HTTPException(400, "Invalid session ID")
    if not (settings.workspace_root / session_id).exists():
        raise HTTPException(404, "Session not found")
    agent = get_or_create_agent(req, session_id)
    state = await agent.get_messages(session_id)
    return [
        {"role": "user" if m.type == "human" else "assistant", "text": text, **_steps_field(m), **_stopped_field(m)}
        for m in state
        if m.type in {"human", "ai"} and (text := _display_text(m))
    ]


def _stopped_field(message) -> dict:
    """A note that closes a turn without an answer (the UI shows it as a notice, not as an answer)."""
    if message.type != "ai" or not message.additional_kwargs.get("stopped"):
        return {}
    return {"stopped": True, **({"failed": True} if message.additional_kwargs.get("error") else {})}


def _display_text(message) -> str:
    """What a client may show for a message: the model-only note of a closed turn becomes a user-facing line."""
    if message.type == "ai" and message.additional_kwargs.get("stopped"):
        return "Ended with an error before an answer." if message.additional_kwargs.get("error") else "Stopped before an answer."
    return message_text(message.content).strip()


def _steps_field(message) -> dict:
    """The saved agent steps of an answer message, paths scrubbed like the live frames."""
    steps = message.additional_kwargs.get("steps") if message.type == "ai" else None
    if not steps:
        return {}
    return {"steps": [
        {**s, **{k: scrub_paths(str(s.get(k) or "")) for k in ("input", "content")}} for s in steps
    ]}


async def _close_stopped(agent: TabularAgent, session_id: str) -> None:
    """The client left mid-turn: close the unanswered question, even though this task is being cancelled."""
    with anyio.CancelScope(shield=True):
        try:
            await agent.mark_stopped(session_id)
        except Exception:
            logger.exception("could not mark the stopped turn")


@router.post("/api/chat/stream")
async def chat_stream(request: ChatRequest, req: Request) -> StreamingResponse:
    agent = req.app.state.agents.get(request.session_id)
    if agent is None:
        if not (settings.workspace_root / request.session_id).exists():
            raise HTTPException(404, pick(request.message, "Session không tồn tại", "Session not found"))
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
            # aclosing: the graph task is cancelled before the stopped note is written
            async with aclosing(agent.stream(request.message, thread_id=request.session_id)) as events:
                async for event in events:
                    yield f"data: {json.dumps(_ui_event(event), ensure_ascii=False)}\n\n"
        except (asyncio.CancelledError, GeneratorExit):  # the client pressed Stop or went away
            await _close_stopped(agent, request.session_id)
            raise
        except Exception as exc:
            error = {"event": "error", "message": scrub_paths(str(exc))}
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
        raise HTTPException(400, "Invalid session ID")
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
            try:
                async with aclosing(agent.stream(last_user, thread_id=session_id)) as events:
                    async for frame in openai_stream(events, request.model, req_id):
                        yield frame
            except (asyncio.CancelledError, GeneratorExit):  # the client went away
                await _close_stopped(agent, session_id)
                raise
            except Exception as exc:
                error_chunk = {
                    "id": req_id,
                    "object": "chat.completion.chunk",
                    "model": request.model,
                    "choices": [{"index": 0, "delta": {"content": f"[error] {scrub_paths(str(exc))}"}, "finish_reason": "stop"}],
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
