"""The UI subtitle shows the configured model and execution backend, not a hard-coded name."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers import ui
from config import settings


def _info() -> dict:
    app = FastAPI()
    app.include_router(ui.router)
    return TestClient(app).get("/api/info").json()


def test_info_reports_gemini_model_and_execution(monkeypatch):
    monkeypatch.setattr(settings, "llm_backend", "gemini")
    monkeypatch.setattr(settings, "gemini_model", "gemini-x")
    monkeypatch.setattr(settings, "execution_backend", "docker")
    assert _info() == {"model": "gemini-x", "execution": "docker"}


def test_info_does_not_leak_a_local_model_path(monkeypatch):
    monkeypatch.setattr(settings, "llm_backend", "vllm")
    monkeypatch.setattr(settings, "vllm_model", "/home/someone/models/qwen")
    assert "/home/someone" not in _info()["model"]


def test_info_reports_vllm_model(monkeypatch):
    monkeypatch.setattr(settings, "llm_backend", "vllm")
    monkeypatch.setattr(settings, "vllm_model", "Qwen/Test")
    assert _info()["model"] == "Qwen/Test"
