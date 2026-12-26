"""Tests for src/flashcard_service.py decks, song capture, and 5-box SRS review."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from src import db, flashcard_service as fs


def test_song_deck_name_formatting():
    assert fs.song_deck_name("Queen", "Bohemian Rhapsody") == "Queen - Bohemian Rhapsody"
    assert fs.song_deck_name("  Adele ", " Hello  ") == "Adele - Hello"
    assert fs.song_deck_name("", "Imagine") == "Imagine"
    assert fs.song_deck_name("Tarkan", "") == "Tarkan"
    assert fs.song_deck_name("", "") == "Bilinmeyen Şarkı"


def test_capture_auto_creates_song_deck_reuses_it_and_rejects_duplicates():
    t0 = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)

    first = fs.capture(
        artist="Queen",
        title="Don't Stop Me Now",
        word="don't,",
        sentence="Don't stop me now",
        meaning="yapma",
        now=t0,
    )
    assert first["created_deck"] is True
    assert first["deck"]["kind"] == "song"
    assert first["deck"]["name"] == "Queen - Don't Stop Me Now"
    assert first["card"]["word"] == "don't"
    assert first["card"]["word_norm"] == "dont"

    # Second capture for the same song reuses the existing deck
    second = fs.capture(
        artist="queen",
        title="DON'T STOP ME NOW",
        word="having",
        sentence="I'm having such a good time",
        now=t0,
    )
    assert second["created_deck"] is False
    assert second["deck"]["id"] == first["deck"]["id"]

    # Duplicate normalized word ("Dont" vs "don't") raises DuplicateCard
    with pytest.raises(fs.DuplicateCard):
        fs.capture(
            artist="Queen",
            title="Don't Stop Me Now",
            word="Dont",
            now=t0,
        )


def test_manual_decks_unique_case_insensitive_rename_conflict_and_delete_cascade():
    d1 = fs.create_deck("Travel Words")
    d2 = fs.create_deck("Music Idioms")

    with pytest.raises(fs.DuplicateDeck):
        fs.create_deck("travel words")

    with pytest.raises(ValueError):
        fs.create_deck("   ")

    # Rename conflict (case-insensitive)
    with pytest.raises(fs.DuplicateDeck):
        fs.rename_deck(d2["id"], "TRAVEL WORDS")

    # Valid rename
    renamed = fs.rename_deck(d2["id"], "Lyrics Idioms")
    assert renamed["name"] == "Lyrics Idioms"

    # Delete deck cascades to its cards
    card = fs.add_card(d1["id"], "wanderlust", sentence="Feel the wanderlust")
    assert len(fs.list_cards(d1["id"])) == 1
    fs.delete_deck(d1["id"])

    assert db.get_card(card["id"]) is None
    with pytest.raises(fs.NotFoundError):
        fs.list_cards(d1["id"])
    with pytest.raises(fs.NotFoundError):
        fs.delete_deck(d1["id"])


def test_five_box_srs_rate_intervals_cap_due_ordering_and_validation():
    t0 = datetime(2026, 6, 1, 9, 0, 0, tzinfo=timezone.utc)
    deck = fs.create_deck("SRS Deck", now=t0)

    c_again = fs.add_card(deck["id"], "alpha", now=t0)
    c_hard = fs.add_card(deck["id"], "bravo", now=t0)
    c_good = fs.add_card(deck["id"], "charlie", now=t0)

    # All 3 cards are initially due
    initial_q = fs.get_review_queue(deck["id"], now=t0)
    assert [c["id"] for c in initial_q] == [c_again["id"], c_hard["id"], c_good["id"]]

    r_again = fs.rate(c_again["id"], "again", now=t0)
    r_hard = fs.rate(c_hard["id"], "hard", now=t0)
    r_good = fs.rate(c_good["id"], "good", now=t0)

    # Box transitions
    assert r_again["box"] == 0
    assert r_hard["box"] == 0
    assert r_good["box"] == 1

    # Due ordering: again (+10 min) < hard (+1 day) < good (+3 days)
    assert r_again["due_at"] < r_hard["due_at"] < r_good["due_at"]
    assert r_again["due_at"] == db.utc_now_iso(t0 + timedelta(minutes=10))
    assert r_hard["due_at"] == db.utc_now_iso(t0 + timedelta(days=1))
    assert r_good["due_at"] == db.utc_now_iso(t0 + timedelta(days=3))

    # Right now nothing is due -> empty queue
    assert fs.get_review_queue(deck["id"], now=t0 + timedelta(minutes=5)) == []

    # After 10 min only c_again is due
    q_10m = fs.get_review_queue(deck["id"], now=t0 + timedelta(minutes=10))
    assert [c["id"] for c in q_10m] == [c_again["id"]]

    # After 1 day c_again and c_hard are due in due_at ASC order
    q_1d = fs.get_review_queue(deck["id"], now=t0 + timedelta(days=1))
    assert [c["id"] for c in q_1d] == [c_again["id"], c_hard["id"]]

    # Repeated 'good' advances box up to cap of 4 (never exceeds 4)
    t_cur = t0 + timedelta(days=3)
    for expected_box, expected_days in [(2, 7), (3, 14), (4, 30), (4, 30)]:
        r = fs.rate(c_good["id"], "good", now=t_cur)
        assert r["box"] == expected_box
        assert r["due_at"] == db.utc_now_iso(t_cur + timedelta(days=expected_days))
        t_cur = t_cur + timedelta(days=expected_days)

    # 'again' resets box back to 0 even from box 4
    reset = fs.rate(c_good["id"], "again", now=t_cur)
    assert reset["box"] == 0

    # Invalid rating raises ValueError; missing card raises NotFoundError
    with pytest.raises(ValueError):
        fs.rate(c_good["id"], "easy", now=t_cur)
    with pytest.raises(fs.NotFoundError):
        fs.rate(999999, "good", now=t_cur)


def test_decks_and_cards_ordered_with_most_recently_added_first():
    t0 = datetime(2026, 12, 26, 20, 0, 0, tzinfo=timezone.utc)
    t1 = datetime(2026, 12, 26, 20, 15, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 26, 20, 30, 0, tzinfo=timezone.utc)

    # Simulate empty synced Spotify playlists created earlier
    pl_empty = db.create_deck("Spotify · Empty List", kind="playlist", spotify_playlist_id="pl-empty", created_at=db.utc_now_iso(t0))
    pl_later = db.create_deck("Spotify · Active List", kind="playlist", spotify_playlist_id="pl-active", created_at=db.utc_now_iso(t0))

    # Capture a word for a song -> song deck must appear at the very top, above empty playlists
    cap = fs.capture(
        artist="Eminem",
        title="Beautiful",
        word="slump",
        sentence="Lately I've been hard to reach",
        meaning="çöküş",
        now=t1,
    )
    decks = fs.list_decks(now=t1)
    assert decks[0]["id"] == cap["deck"]["id"]
    assert decks[-1]["id"] in (pl_empty["id"], pl_later["id"])

    # Add a newer word to the playlist deck -> that playlist deck rises to #1
    fs.add_card(pl_later["id"], "resilient", meaning="dayanıklı", now=t2)
    decks_after = fs.list_decks(now=t2)
    assert decks_after[0]["id"] == pl_later["id"]
    assert decks_after[1]["id"] == cap["deck"]["id"]
    assert decks_after[-1]["id"] == pl_empty["id"]

    # Inside a deck, newest added word appears first
    fs.add_card(cap["deck"]["id"], "hump", meaning="tümsek", now=t2)
    cards = fs.list_cards(cap["deck"]["id"])
    assert [c["word"] for c in cards] == ["hump", "slump"]
