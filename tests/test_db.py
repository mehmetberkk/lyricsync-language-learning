"""Tests for src/db.py SQLite persistence, constraints, and CRUD helpers."""

from __future__ import annotations

import sqlite3

import pytest

from src import db


EXPECTED_TABLES = {
    "oauth_tokens",
    "settings",
    "lyrics_cache",
    "decks",
    "cards",
    "exercises",
    "game_sessions",
    "dictionary_cache",
}


def test_init_is_idempotent_and_creates_all_tables():
    db.init()
    db.init()

    rows = db.connect().execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()
    table_names = {row["name"] for row in rows}
    assert EXPECTED_TABLES.issubset(table_names)


def test_oauth_tokens_check_constraint_and_upsert():
    # CHECK (id = 1) rejects any row with id != 1
    with pytest.raises(sqlite3.IntegrityError):
        db.connect().execute(
            "INSERT INTO oauth_tokens (id, access_token, refresh_token, expires_at, scope) "
            "VALUES (2, 'a', 'r', 1000, '')"
        )

    assert db.get_tokens() is None

    db.save_tokens("access-1", "refresh-1", 1700000000, "scope-a")
    tok = db.get_tokens()
    assert tok == {
        "access_token": "access-1",
        "refresh_token": "refresh-1",
        "expires_at": 1700000000,
        "scope": "scope-a",
    }

    # Upsert replaces the single row
    db.save_tokens("access-2", "refresh-2", 1700003600, "scope-b")
    tok2 = db.get_tokens()
    assert tok2 == {
        "access_token": "access-2",
        "refresh_token": "refresh-2",
        "expires_at": 1700003600,
        "scope": "scope-b",
    }
    count = db.connect().execute("SELECT COUNT(*) FROM oauth_tokens").fetchone()[0]
    assert count == 1

    db.clear_tokens()
    assert db.get_tokens() is None


def test_decks_unique_case_insensitive_and_kind_check():
    deck = db.create_deck("My Vocabulary", kind="manual")
    assert deck["name"] == "My Vocabulary"
    assert deck["kind"] == "manual"

    # Case-insensitive UNIQUE constraint on decks.name
    with pytest.raises(sqlite3.IntegrityError):
        db.create_deck("my vocabulary", kind="manual")

    # CHECK constraint on decks.kind
    with pytest.raises(sqlite3.IntegrityError):
        db.create_deck("Invalid Kind Deck", kind="invalid")


def test_cards_unique_word_norm_box_check_and_delete_cascade():
    deck = db.create_deck("Queen - Bohemian Rhapsody", kind="song")
    deck_id = deck["id"]

    card = db.create_card(
        deck_id=deck_id,
        word="Don't",
        word_norm="dont",
        sentence="Don't stop me now",
        meaning="yapma",
    )
    assert card["box"] == 0
    assert card["word_norm"] == "dont"

    # UNIQUE (deck_id, word_norm)
    with pytest.raises(sqlite3.IntegrityError):
        db.create_card(deck_id=deck_id, word="DONT", word_norm="dont")

    # CHECK (box >= 0 AND box <= 4)
    with pytest.raises(sqlite3.IntegrityError):
        db.create_card(deck_id=deck_id, word="alpha", word_norm="alpha", box=5)
    with pytest.raises(sqlite3.IntegrityError):
        db.create_card(deck_id=deck_id, word="beta", word_norm="beta", box=-1)

    # Same word_norm allowed in a different deck
    other_deck = db.create_deck("Other Deck", kind="manual")
    other_card = db.create_card(deck_id=other_deck["id"], word="Don't", word_norm="dont")
    assert other_card["deck_id"] == other_deck["id"]

    # ON DELETE CASCADE removes cards belonging to deleted deck only
    assert db.delete_deck(deck_id) is True
    assert db.get_card(card["id"]) is None
    assert db.list_cards(deck_id) == []
    assert db.get_card(other_card["id"]) is not None


def test_settings_defaults_and_updates():
    all_defaults = db.get_all_settings()
    assert all_defaults == db.DEFAULT_SETTINGS
    assert db.get_setting("mode") == "write"
    assert db.get_setting("difficulty") == "beginner"
    assert db.get_setting("nonexistent_key", "fallback") == "fallback"
    assert db.get_setting("nonexistent_key") is None

    db.set_setting("mode", "choice")
    db.set_setting("difficulty", "advanced")
    db.set_setting("custom_key", "42")

    assert db.get_setting("mode") == "choice"
    assert db.get_setting("difficulty") == "advanced"
    assert db.get_setting("custom_key") == "42"

    updated = db.get_all_settings()
    assert updated["mode"] == "choice"
    assert updated["difficulty"] == "advanced"
    assert updated["custom_key"] == "42"


def test_lyrics_cache_round_trip_and_upsert():
    assert db.get_lyrics("Queen", "Bohemian Rhapsody", 355) is None

    db.put_lyrics(
        "  Queen  ",
        "Bohemian   Rhapsody",
        355,
        found=True,
        synced_lrc="[00:01.00]Is this the real life?",
        plain_lyrics="Is this the real life?",
        fetched_at="2026-01-01T00:00:00Z",
    )

    cached = db.get_lyrics("queen", "bohemian rhapsody", 355)
    assert cached is not None
    assert cached["found"] == 1
    assert cached["synced_lrc"] == "[00:01.00]Is this the real life?"
    assert cached["plain_lyrics"] == "Is this the real life?"
    assert cached["fetched_at"] == "2026-01-01T00:00:00Z"

    # Upsert updates existing entry
    db.put_lyrics(
        "Queen",
        "Bohemian Rhapsody",
        355,
        found=False,
        synced_lrc=None,
        plain_lyrics=None,
        fetched_at="2026-01-02T00:00:00Z",
    )
    updated = db.get_lyrics("Queen", "Bohemian Rhapsody", 355)
    assert updated is not None
    assert updated["found"] == 0
    assert updated["synced_lrc"] is None
    assert updated["fetched_at"] == "2026-01-02T00:00:00Z"


def test_exercises_and_game_sessions_crud():
    ex = db.create_exercise(
        source="youtube",
        youtube_id="dQw4w9WgXcQ",
        title="Never Gonna Give You Up",
        artist="Rick Astley",
        language="en",
        genre="Pop",
        duration_ms=213000,
        synced_lrc="[00:18.00]We're no strangers to love",
        is_curated=False,
    )
    assert ex["id"] > 0
    assert ex["play_count"] == 0
    assert ex["is_favorite"] == 0

    fetched = db.get_exercise_by_youtube_id("dQw4w9WgXcQ")
    assert fetched is not None and fetched["id"] == ex["id"]

    updated = db.update_exercise(ex["id"], is_favorite=True, genre="Synthpop")
    assert updated is not None
    assert updated["is_favorite"] == 1
    assert updated["genre"] == "Synthpop"

    db.increment_exercise_play(ex["id"])
    assert db.get_exercise(ex["id"])["play_count"] == 1

    # Filtering in list_exercises
    assert len(db.list_exercises(language="en", only_favorites=True)) == 1
    assert len(db.list_exercises(query="astley")) == 1
    assert len(db.list_exercises(language="es")) == 0

    # Game sessions CRUD & aggregation
    s1 = db.record_game_session(
        exercise_id=ex["id"],
        source="youtube",
        track_key="yt:dQw4w9WgXcQ",
        title=ex["title"],
        artist=ex["artist"],
        language="en",
        mode="write",
        difficulty="beginner",
        game_style="relaxed",
        score=1200,
        max_combo=5,
        hits=10,
        mistakes=1,
        skips=0,
        total_gaps=10,
        accuracy=90.9,
        grade="A",
        played_at="2026-05-01T12:00:00Z",
    )
    s2 = db.record_game_session(
        exercise_id=ex["id"],
        source="youtube",
        track_key="yt:dQw4w9WgXcQ",
        title=ex["title"],
        artist=ex["artist"],
        language="en",
        mode="write",
        difficulty="beginner",
        game_style="arcade",
        score=2000,
        max_combo=10,
        hits=10,
        mistakes=0,
        skips=0,
        total_gaps=10,
        accuracy=100.0,
        grade="S",
        played_at="2026-05-02T12:00:00Z",
    )

    best = db.get_personal_best("yt:dQw4w9WgXcQ", "write", "beginner")
    assert best is not None and best["id"] == s2["id"]

    by_track = db.list_game_sessions(track_key="yt:dQw4w9WgXcQ")
    assert [s["id"] for s in by_track] == [s2["id"], s1["id"]]

    dates = db.get_all_session_dates()
    assert dates == ["2026-05-02", "2026-05-01"]

    agg = db.get_aggregate_stats()
    assert agg["total_sessions"] == 2
    assert agg["total_score"] == 3200
    assert agg["total_hits"] == 20
    assert agg["best_combo"] == 10

    # Deleting exercise sets game_sessions.exercise_id to NULL (ON DELETE SET NULL)
    assert db.delete_exercise(ex["id"]) is True
    assert db.get_exercise(ex["id"]) is None
    remaining_sessions = db.list_game_sessions()
    assert len(remaining_sessions) == 2
    assert all(s["exercise_id"] is None for s in remaining_sessions)
