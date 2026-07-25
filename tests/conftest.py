"""Shared fixtures + sys.path bootstrap for pytest."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

CATALOG_PATH = REPO_ROOT / "mock_data" / "catalogs" / "bctc.json"
MOCK_DATA_DIR = REPO_ROOT / "mock_data"


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def catalog_path() -> Path:
    return CATALOG_PATH


@pytest.fixture(scope="session")
def mock_data_dir() -> Path:
    return MOCK_DATA_DIR


@pytest.fixture(scope="module")
def catalog() -> list[dict]:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
