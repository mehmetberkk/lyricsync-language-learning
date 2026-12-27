"""Shared pytest fixtures for LyricSync Studio backend tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from src import db, pronunciation_service, spotify_client


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate SQLite DB, TTS cache, runtime OAuth/rate-limit state, and env vars per test."""
    test_db = tmp_path / "test.db"
    monkeypatch.setattr(db, "DB_PATH", test_db)
    monkeypatch.setattr(pronunciation_service, "TTS_CACHE_DIR", tmp_path / "tts_cache")
    monkeypatch.delenv("SPOTIFY_CLIENT_ID", raising=False)
    for env_key in (
        "AI_API_KEY",
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "OPENROUTER_API_KEY",
        "GROQ_API_KEY",
        "DEEPSEEK_API_KEY",
        "XAI_API_KEY",
        "MISTRAL_API_KEY",
    ):
        monkeypatch.delenv(env_key, raising=False)

    db.reset_connection()
    db.init()
    spotify_client.reset_runtime_state()

    yield test_db

    spotify_client.reset_runtime_state()
    db.reset_connection()
