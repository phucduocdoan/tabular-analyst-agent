"""Chat router: UI step frames, OpenAI adapter isolation, thread history endpoint."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from api.openai_adapter import build_openai_response
from api.routers import chat as chat_mod
from api.routers import sessions as sessions_mod
from config import settings


def _client(agent) -> TestClient:
    app = FastAPI()
    app.include_router(chat_mod.router)
    app.state.agents = {"sess1": agent}
    app.state.checkpointer = None
    return TestClient(app)


STEP_EVENTS = [
    {"event": "step_start", "id": "step-1", "title": "Step 1: pandas code", "content": "result = 1", "status": "ok"},
    {"event": "step_result", "id": "step-1", "title": "Step 1: pandas code", "content": "result = 1", "status": "ok"},
    {"event": "token", "text": "Done"},
    {"event": "done"},
]


def _stream_agent(events):
    agent = MagicMock()

    async def stream(message, thread_id=None, **_):
        for e in events:
            yield e

    agent.stream = stream
    return agent


def test_stream_route_maps_steps_to_tool_frames_the_ui_renders(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    (tmp_path / "sess1").mkdir()
    r = _client(_stream_agent(STEP_EVENTS)).post("/api/chat/stream", json={"session_id": "sess1", "message": "hi"})
    frames = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert frames[0] == {"event": "tool_start", "id": "step-1", "name": "Step 1: pandas code", "input": "result = 1"}
    assert frames[1]["event"] == "tool_result" and frames[1]["status"] == "ok"
    assert frames[2] == {"event": "token", "text": "Done"}


def test_stream_error_frame_hides_absolute_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    (tmp_path / "sess1").mkdir()
    agent = MagicMock()

    async def stream(message, thread_id=None, **_):
        raise FileNotFoundError("'/home/x/proj/workspaces/abc/data/a.csv' missing")
        yield  # pragma: no cover

    agent.stream = stream
    r = _client(agent).post("/api/chat/stream", json={"session_id": "sess1", "message": "hi"})
    frames = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert frames[-1]["event"] == "error"
    assert "/home/x" not in frames[-1]["message"] and "<workspace>/data/a.csv" in frames[-1]["message"]


def test_openai_adapter_output_unchanged_by_step_events():
    async def events(items):
        for e in items:
            yield e

    with_steps = asyncio.run(build_openai_response(events(STEP_EVENTS), "m", "id"))
    without = asyncio.run(build_openai_response(events(STEP_EVENTS[2:]), "m", "id"))
    assert with_steps["choices"] == without["choices"]
    assert "tool_calls" not in with_steps["choices"][0]["message"]


def test_stream_404_message_follows_question_language(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    client = _client(None)
    client.app.state.agents = {}
    en = client.post("/api/chat/stream", json={"session_id": "nope", "message": "hello"})
    vi = client.post("/api/chat/stream", json={"session_id": "nope", "message": "xin chào"})
    assert en.json()["detail"] == "Session not found"
    assert vi.json()["detail"] == "Session không tồn tại"


def test_thread_history_returns_user_and_assistant_messages(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    (tmp_path / "sess1").mkdir()
    agent = MagicMock()
    agent.get_messages = AsyncMock(return_value=[
        HumanMessage(content="Which region?"),
        SystemMessage(content="ignored"),
        AIMessage(content=""),
        AIMessage(content=[{"type": "text", "text": "East, 3,195."}]),
    ])
    r = _client(agent).get("/api/session/sess1/messages")
    assert r.status_code == 200
    assert r.json() == [
        {"role": "user", "text": "Which region?"},
        {"role": "assistant", "text": "East, 3,195."},
    ]


def test_thread_history_rejects_bad_and_unknown_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    client = _client(MagicMock())
    assert client.get("/api/session/bad*id/messages").status_code == 400
    assert client.get("/api/session/ghost/messages").status_code == 404


def test_upload_rejections_are_english(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    app = FastAPI()
    app.include_router(sessions_mod.router)
    client = TestClient(app)
    sid = "0" * 32
    bad = client.post(f"/api/upload/{sid}", files={"file": ("notes.txt", b"hi")})
    assert (bad.status_code, bad.json()["detail"]) == (400, "Only CSV/XLS/XLSX files are supported")
    monkeypatch.setattr(settings, "max_upload_mb", 0)
    big = client.post(f"/api/upload/{sid}", files={"file": ("a.csv", b"a,b\n1,2\n")})
    assert (big.status_code, big.json()["detail"]) == (413, "File exceeds 0 MB")


def test_openai_stream_signals_a_timeout_before_done():
    from api.openai_adapter import openai_stream

    async def events():
        yield {"event": "token", "text": "partial"}
        yield {"event": "error", "reason": "timeout", "detail": "stream exceeded 180s"}

    async def run():
        return [f async for f in openai_stream(events(), "m", "id")]

    frames = asyncio.run(run())
    assert frames[-1] == "data: [DONE]\n\n"
    last = json.loads(frames[-2][6:])
    assert last["choices"][0]["finish_reason"] == "stop"
    assert last["choices"][0]["delta"]["content"] == "[error] stream exceeded 180s"


def test_delete_session_removes_its_checkpoints(tmp_path, monkeypatch):
    from langgraph.checkpoint.memory import MemorySaver
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    sid = "a" * 32
    (tmp_path / sid).mkdir()
    saver = MemorySaver()
    other = {"configurable": {"thread_id": "other", "checkpoint_ns": ""}}
    mine = {"configurable": {"thread_id": sid, "checkpoint_ns": ""}}
    from langgraph.checkpoint.base import empty_checkpoint
    for cfg in (mine, other):
        asyncio.run(saver.aput(cfg, empty_checkpoint(), {}, {}))
    monkeypatch.setattr(sessions_mod.catalog_store, "delete_session", AsyncMock())
    monkeypatch.setattr(sessions_mod.index_status_store, "delete_session", AsyncMock())
    app = FastAPI()
    app.include_router(sessions_mod.router)
    app.state.agents = {}
    app.state.checkpointer = saver
    assert TestClient(app).delete(f"/api/session/{sid}").status_code == 200
    assert asyncio.run(saver.aget_tuple(mine)) is None
    assert asyncio.run(saver.aget_tuple(other)) is not None


def test_failed_checkpoint_delete_keeps_the_workspace_so_the_request_can_be_retried(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    sid = "b" * 32
    (tmp_path / sid).mkdir()
    saver = MagicMock()
    saver.adelete_thread = AsyncMock(side_effect=RuntimeError("database is locked"))
    app = FastAPI()
    app.include_router(sessions_mod.router)
    app.state.agents = {}
    app.state.checkpointer = saver
    try:
        TestClient(app).delete(f"/api/session/{sid}")
    except RuntimeError:
        pass
    assert (tmp_path / sid).exists()


def test_non_streaming_openai_response_reports_a_timeout(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    monkeypatch.setattr(settings, "agent_stream_timeout_seconds", 0.3)
    (tmp_path / "s").mkdir()
    from tests.unit.agent.test_stopped_turn import _agent  # slow node, real TabularAgent.stream
    from langgraph.checkpoint.memory import MemorySaver
    agent = _agent(MemorySaver(), slow=True)
    app = FastAPI()
    app.include_router(chat_mod.router)
    app.state.agents = {"s": agent}
    body = chat_mod.ChatCompletionRequest(
        messages=[chat_mod.OpenAIMessage(role="user", content="Q?")], stream=False, session_id="s")
    response = asyncio.run(chat_mod.openai_chat_completions(body, SimpleNamespace(app=app)))
    choice = response["choices"][0]
    assert choice["message"]["content"] == "[error] stream exceeded 0.3s" and choice["finish_reason"] == "stop"
