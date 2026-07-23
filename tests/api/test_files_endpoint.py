"""Unit test for GET /api/session/{sid}/files with the store mocked out.

Does not require the full FastAPI lifespan (checkpointer, DB engine).
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers import sessions as sessions_mod


def _make_client() -> TestClient:
    app = FastAPI()
    app.include_router(sessions_mod.router)
    return TestClient(app)


def test_list_session_files_returns_status_rows():
    rows = [
        {"filename": "a.csv", "status": "ready", "error_msg": None, "updated_at": "2024-01-01T00:00:00"},
        {"filename": "b.csv", "status": "failed", "error_msg": "boom", "updated_at": "2024-01-02T00:00:00"},
    ]
    with patch.object(
        sessions_mod.index_status_store,
        "list_for_session",
        new=AsyncMock(return_value=rows),
    ):
        client = _make_client()
        r = client.get("/api/session/abc-123/files")

    assert r.status_code == 200
    assert r.json() == rows


def test_list_session_files_rejects_session_id_with_special_chars():
    with patch.object(
        sessions_mod.index_status_store,
        "list_for_session",
        new=AsyncMock(return_value=[]),
    ) as mock_list:
        client = _make_client()
        r = client.get("/api/session/bad*id/files")

    assert r.status_code == 400
    mock_list.assert_not_awaited()
