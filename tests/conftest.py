"""Shared pytest fixtures for LyricSync Studio backend tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from src import db, spotify_client


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate SQLite DB, runtime OAuth/rate-limit state, and Spotify env vars per test."""
    test_db = tmp_path / "test.db"
    monkeypatch.setattr(db, "DB_PATH", test_db)
    monkeypatch.delenv("SPOTIFY_CLIENT_ID", raising=False)

    db.reset_connection()
    db.init()
    spotify_client.reset_runtime_state()

    yield test_db

    spotify_client.reset_runtime_state()
    db.reset_connection()
