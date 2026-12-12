"""Shared fixtures for the backend test-suite."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from chessvision.config import AppConfig  # noqa: E402
from chessvision.engine.manager import candidate_binaries  # noqa: E402

RESOURCES = ROOT / "resources"
SAMPLES = RESOURCES / "samples"
FIXTURES = ROOT / "tests" / "fixtures"


def stockfish_available() -> bool:
    return bool(candidate_binaries(RESOURCES, None))


requires_engine = pytest.mark.skipif(not stockfish_available(), reason="Stockfish binary not found (run scripts/fetch_stockfish.py)")


@pytest.fixture
def config(tmp_path) -> AppConfig:
    cfg = AppConfig(data_dir=tmp_path / "data", resources_dir=RESOURCES, api_token="test-token", admin_token="admin-token")
    cfg.ensure_dirs()
    return cfg


@pytest.fixture
def repos(tmp_path):
    from chessvision.database import Database, Repositories

    db = Database(tmp_path / "t.sqlite3")
    yield Repositories(db)
    db.close()


@pytest.fixture
def sample_positions() -> list[dict]:
    return json.loads((SAMPLES / "positions.json").read_text())


def sample_pgn(name: str) -> str:
    p = SAMPLES / f"{name}.pgn"
    if not p.exists():
        p = FIXTURES / "pgn" / f"{name}.pgn"
    return p.read_text()
