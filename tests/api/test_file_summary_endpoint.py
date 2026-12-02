"""GET /api/session/{sid}/files/{name}/summary and PATCH /api/session/{sid} (rename), on a temp workspace."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers import sessions as sessions_mod
from config import settings

TRICKY = Path(__file__).resolve().parents[2] / "test_data" / "tricky"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "workspace_root", tmp_path)
    data = tmp_path / "abc" / "data"
    data.mkdir(parents=True)
    pd.DataFrame({"region": ["N", "S", "N"], "units": [1, 2, 3]}).to_csv(data / "sales.csv", index=False)
    (data / "19_multi_sheet.xlsx").write_bytes((TRICKY / "19_multi_sheet.xlsx").read_bytes())
    (data / "broken.csv").write_bytes(b"")
    (tmp_path / "abc" / "meta.json").write_text(json.dumps({"title": "old", "created_at": "2025-01-01T00:00:00"}))
    app = FastAPI()
    app.include_router(sessions_mod.router)
    return TestClient(app)


def test_summary_returns_preview_stats_health_and_suggestions(client):
    r = client.get("/api/session/abc/files/sales.csv/summary")
    assert r.status_code == 200
    j = r.json()
    assert (j["rows"], j["filename"], j["health"]["duplicate_rows"]) == (3, "sales.csv", 0)
    assert j["preview"] == [["N", "1"], ["S", "2"], ["N", "3"]]
    assert j["columns"][1]["max"] == 3 and j["suggestions"]


def test_summary_sheet_selection(client):
    j = client.get("/api/session/abc/files/19_multi_sheet.xlsx/summary").json()
    second = j["sheets"][1]
    r = client.get("/api/session/abc/files/19_multi_sheet.xlsx/summary", params={"sheet": second})
    assert r.status_code == 200 and r.json()["sheet"] == second
    assert client.get("/api/session/abc/files/19_multi_sheet.xlsx/summary", params={"sheet": "nope"}).status_code == 404


def test_summary_rejects_bad_ids_and_missing_or_escaping_files(client):
    assert client.get("/api/session/bad*id/files/sales.csv/summary").status_code == 400
    assert client.get("/api/session/abc/files/missing.csv/summary").status_code == 404
    assert client.get("/api/session/abc/files/..%2Fmeta.json/summary").status_code == 404
    assert client.get("/api/session/nobody/files/sales.csv/summary").status_code == 404


def test_summary_unreadable_file_is_a_clean_422_without_paths(client, tmp_path, monkeypatch):
    def boom(path, sheet=None):
        raise OSError(f"cannot read {tmp_path}/abc/data/broken.csv")

    monkeypatch.setattr(sessions_mod, "summarize", boom)
    r = client.get("/api/session/abc/files/broken.csv/summary")
    assert r.status_code == 422
    assert str(tmp_path) not in r.text and "cannot read" in r.text


def test_rename_persists_in_meta(client, tmp_path):
    r = client.patch("/api/session/abc", json={"title": "  Revenue   by region "})
    assert r.status_code == 200 and r.json() == {"title": "Revenue by region"}
    meta = json.loads((tmp_path / "abc" / "meta.json").read_text())
    assert meta["title"] == "Revenue by region" and meta["created_at"] == "2025-01-01T00:00:00"


def test_rename_validation(client):
    assert client.patch("/api/session/abc", json={"title": "   "}).status_code == 422
    assert client.patch("/api/session/abc", json={"title": "x" * 81}).status_code == 422
    assert client.patch("/api/session/nobody", json={"title": "x"}).status_code == 404
    assert client.patch("/api/session/bad*id", json={"title": "x"}).status_code == 400
