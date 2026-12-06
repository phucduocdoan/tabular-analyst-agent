"""OpenAI Chat Completions protocol adapter for TabularAgent.

Maps our agent's normalized stream events (token / tool_start / tool_result / done)
to OpenAI-compatible chunks so any OpenAI SDK client (or vLLM-fronted client) can
call the agent through /v1/chat/completions.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncGenerator, AsyncIterator
from typing import Any


def _now() -> int:
    return int(time.time())


def _chunk(model: str, req_id: str, delta: dict, finish_reason: str | None = None) -> dict:
    return {
        "id": req_id,
        "object": "chat.completion.chunk",
        "created": _now(),
        "model": model,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
    }


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _tool_call_delta(index: int, call_id: str, name: str, args: Any) -> dict:
    return {
        "tool_calls": [{
            "index": index,
            "id": call_id,
            "type": "function",
            "function": {
                "name": name,
                "arguments": json.dumps(args or {}, ensure_ascii=False),
            },
        }],
    }


async def openai_stream(
    events: AsyncIterator[dict[str, Any]],
    model: str,
    req_id: str,
) -> AsyncGenerator[str, None]:
    """Yield OpenAI SSE frames from agent stream events, ending with `data: [DONE]`."""
    yield _sse(_chunk(model, req_id, {"role": "assistant"}))

    tool_call_index: dict[str, int] = {}

    async for ev in events:
        kind = ev.get("event")
        if kind == "token":
            text = ev.get("text") or ""
            if text:
                yield _sse(_chunk(model, req_id, {"content": text}))
        elif kind == "replace":
            # the streamed answer was cut short and the saved one differs: a stream cannot take text back
            yield _sse(_chunk(model, req_id, {"content": "\n\n[Corrected answer] " + (ev.get("text") or "")}))
        elif kind == "tool_start":
            call_id = ev.get("id") or f"call_{uuid.uuid4().hex[:8]}"
            if call_id not in tool_call_index:
                tool_call_index[call_id] = len(tool_call_index)
            yield _sse(_chunk(
                model, req_id,
                _tool_call_delta(tool_call_index[call_id], call_id, ev.get("name") or "", ev.get("input")),
            ))
        elif kind == "error":
            # a timeout ends the stream without "done": say so, as the exception path of the route does
            detail = ev.get("detail") or ev.get("reason") or "error"
            yield _sse(_chunk(model, req_id, {"content": f"[error] {detail}"}, finish_reason="stop"))
        elif kind == "done":
            yield _sse(_chunk(model, req_id, {}, finish_reason="stop"))

    yield "data: [DONE]\n\n"


async def build_openai_response(
    events: AsyncIterator[dict[str, Any]],
    model: str,
    req_id: str,
) -> dict:
    """Aggregate agent stream events into a single non-streaming OpenAI response."""
    parts: list[str] = []
    tool_calls: list[dict] = []
    seen_ids: set[str] = set()

    async for ev in events:
        kind = ev.get("event")
        if kind == "token":
            text = ev.get("text") or ""
            if text:
                parts.append(text)
        elif kind == "replace" and ev.get("text"):
            parts[:] = [ev["text"]]
        elif kind == "error":
            # same wording as the stream route; the turn ended without "done"
            parts.append(f"[error] {ev.get('detail') or ev.get('reason') or 'error'}")
        elif kind == "tool_start":
            call_id = ev.get("id") or f"call_{uuid.uuid4().hex[:8]}"
            if call_id in seen_ids:
                continue
            seen_ids.add(call_id)
            tool_calls.append({
                "id": call_id,
                "type": "function",
                "function": {
                    "name": ev.get("name") or "",
                    "arguments": json.dumps(ev.get("input") or {}, ensure_ascii=False),
                },
            })

    message: dict[str, Any] = {"role": "assistant", "content": "".join(parts) or None}
    if tool_calls:
        message["tool_calls"] = tool_calls

    return {
        "id": req_id,
        "object": "chat.completion",
        "created": _now(),
        "model": model,
        "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }
