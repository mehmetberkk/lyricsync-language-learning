"""Flashcard deck management, song capture, and 5-box spaced repetition review."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from src import db, playlist_sync_service
from src.dictation_engine import normalize

INTERVALS_DAYS: list[int] = [1, 3, 7, 14, 30]


class DuplicateDeck(Exception):
    """Raised when a deck with the same name (case-insensitive) already exists."""


class DuplicateCard(Exception):
    """Raised when a card with the same normalized word already exists in the deck."""


class NotFoundError(Exception):
    """Raised when a requested deck or card does not exist."""


def _utc_now(now: datetime | None = None) -> datetime:
    dt = now or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def song_deck_name(artist: str, title: str) -> str:
    a = (artist or "").strip()
    t = (title or "").strip()
    if a and t:
        return f"{a} - {t}"
    return t or a or "Bilinmeyen Şarkı"


def create_deck(name: str, kind: str = "manual", now: datetime | None = None) -> dict[str, Any]:
    cleaned = (name or "").strip()
    if not cleaned:
        raise ValueError("Deste adı boş olamaz.")
    try:
        return db.create_deck(cleaned, kind=kind, created_at=db.utc_now_iso(_utc_now(now)))
    except sqlite3.IntegrityError as exc:
        raise DuplicateDeck("Bu isimde bir deste zaten var.") from exc


def list_decks(now: datetime | None = None) -> list[dict[str, Any]]:
    return db.list_decks(now_iso=db.utc_now_iso(_utc_now(now)))


def rename_deck(deck_id: int, new_name: str) -> dict[str, Any]:
    cleaned = (new_name or "").strip()
    if not cleaned:
        raise ValueError("Deste adı boş olamaz.")
    try:
        updated = db.rename_deck(deck_id, cleaned)
    except sqlite3.IntegrityError as exc:
        raise DuplicateDeck("Bu isimde bir deste zaten var.") from exc
    if updated is None:
        raise NotFoundError("Deste bulunamadı.")
    return updated


def _card_song_identity(card: dict[str, Any], deck: dict[str, Any] | None) -> tuple[str, str, str]:
    tid = str(card.get("spotify_track_id") or "").strip()
    artist = str(card.get("source_artist") or "").strip()
    title = str(card.get("source_title") or "").strip()
    if (not artist or not title) and deck and deck.get("kind") == "song":
        dname = str(deck.get("name") or "")
        if " - " in dname:
            left, right = dname.split(" - ", 1)
            artist = artist or left.strip()
            title = title or right.strip()
        elif not title:
            title = dname.strip()
    return tid, artist, title


def delete_deck(deck_id: int) -> None:
    deck = db.get_deck(deck_id)
    if deck is None:
        raise NotFoundError("Deste bulunamadı.")
    cards = db.list_cards(deck_id) if deck.get("kind") == "song" else []
    if not db.delete_deck(deck_id):
        raise NotFoundError("Deste bulunamadı.")
    if deck.get("kind") == "song":
        for card in cards:
            tid, artist, title = _card_song_identity(card, deck)
            db.delete_mirrored_cards(
                str(card.get("word_norm") or ""),
                deck_kinds=("playlist",),
                spotify_track_id=tid,
                source_artist=artist,
                source_title=title,
            )


def list_cards(deck_id: int) -> list[dict[str, Any]]:
    if db.get_deck(deck_id) is None:
        raise NotFoundError("Deste bulunamadı.")
    return db.list_cards(deck_id)


def add_card(
    deck_id: int,
    word: str,
    sentence: str = "",
    meaning: str = "",
    now: datetime | None = None,
    details: str = "",
    examples: list[dict[str, str]] | None = None,
    image_url: str = "",
    source_artist: str = "",
    source_title: str = "",
    spotify_track_id: str = "",
    spotify_playlist_id: str = "",
) -> dict[str, Any]:
    if db.get_deck(deck_id) is None:
        raise NotFoundError("Deste bulunamadı.")
    cleaned = (word or "").strip()
    word_norm = normalize(cleaned)
    if not cleaned or not word_norm:
        raise ValueError("Kelime boş olamaz.")
    ts = db.utc_now_iso(_utc_now(now))
    try:
        return db.create_card(
            deck_id=deck_id,
            word=cleaned,
            word_norm=word_norm,
            sentence=sentence,
            meaning=meaning,
            details=details,
            examples=examples,
            image_url=image_url,
            created_at=ts,
            box=0,
            due_at=ts,
            source_artist=source_artist,
            source_title=source_title,
            spotify_track_id=spotify_track_id,
            spotify_playlist_id=spotify_playlist_id,
        )
    except sqlite3.IntegrityError as exc:
        raise DuplicateCard("Bu kelime zaten destede") from exc


def update_card(
    card_id: int,
    *,
    word: str | None = None,
    sentence: str | None = None,
    meaning: str | None = None,
    details: str | None = None,
    examples: list[dict[str, str]] | None = None,
    image_url: str | None = None,
) -> dict[str, Any]:
    word_norm: str | None = None
    if word is not None:
        cleaned = word.strip()
        word_norm = normalize(cleaned)
        if not cleaned or not word_norm:
            raise ValueError("Kelime boş olamaz.")
        word = cleaned
    try:
        updated = db.update_card(
            card_id,
            word=word,
            word_norm=word_norm,
            sentence=sentence,
            meaning=meaning,
            details=details,
            examples=examples,
            image_url=image_url,
        )
    except sqlite3.IntegrityError as exc:
        raise DuplicateCard("Bu kelime zaten destede") from exc
    if updated is None:
        raise NotFoundError("Kart bulunamadı.")
    return updated


def delete_card(card_id: int) -> None:
    card = db.get_card(card_id)
    if card is None:
        raise NotFoundError("Kart bulunamadı.")
    deck = db.get_deck(int(card["deck_id"]))
    if not db.delete_card(card_id):
        raise NotFoundError("Kart bulunamadı.")

    deck_kind = str((deck or {}).get("kind") or "")
    if deck_kind in ("song", "playlist"):
        tid, artist, title = _card_song_identity(card, deck)
        target_kinds = ("playlist",) if deck_kind == "song" else ("song", "playlist")
        db.delete_mirrored_cards(
            str(card.get("word_norm") or ""),
            deck_kinds=target_kinds,
            spotify_track_id=tid,
            source_artist=artist,
            source_title=title,
            exclude_card_id=card_id,
        )


def capture(
    artist: str,
    title: str,
    word: str,
    sentence: str = "",
    meaning: str = "",
    now: datetime | None = None,
    details: str = "",
    examples: list[dict[str, str]] | None = None,
    image_url: str = "",
    spotify_track_id: str = "",
    spotify_playlist_id: str | None = None,
    update_if_exists: bool = False,
) -> dict[str, Any]:
    cleaned_word = (word or "").strip().strip(".,!?;:\"'()[]{}<>…—–-♪♫")
    word_norm = normalize(cleaned_word)
    if not cleaned_word or not word_norm:
        raise ValueError("Geçerli bir kelime seçin.")

    deck_name = song_deck_name(artist, title)
    deck = db.get_deck_by_name(deck_name)
    created_deck = False
    updated_existing = False
    current_dt = _utc_now(now)
    if deck is None:
        deck = db.create_deck(deck_name, kind="song", created_at=db.utc_now_iso(current_dt))
        created_deck = True

    try:
        card = add_card(
            deck_id=int(deck["id"]),
            word=cleaned_word,
            sentence=sentence,
            meaning=meaning,
            details=details,
            examples=examples,
            image_url=image_url,
            now=current_dt,
            source_artist=artist,
            source_title=title,
            spotify_track_id=spotify_track_id,
            spotify_playlist_id=spotify_playlist_id or "",
        )
    except DuplicateCard:
        if not update_if_exists:
            raise
        existing = next(
            (c for c in db.list_cards(int(deck["id"])) if c.get("word_norm") == word_norm),
            None,
        )
        if existing is None:
            raise
        card = (
            db.update_card(
                int(existing["id"]),
                sentence=sentence if sentence.strip() else None,
                meaning=meaning if meaning.strip() else None,
                details=details if details.strip() else None,
                examples=examples if examples else None,
                image_url=image_url if image_url.strip() else None,
            )
            or existing
        )
        db.update_cards_by_word_norm(
            word_norm,
            meaning=meaning if meaning.strip() else None,
            overwrite_meaning=bool(meaning.strip()),
            details=details if details.strip() else None,
            examples=examples if examples else None,
            image_url=image_url if image_url.strip() else None,
        )
        updated_existing = True

    synced_playlists = playlist_sync_service.sync_card_to_matching_playlists(
        word=cleaned_word,
        sentence=sentence,
        meaning=meaning,
        details=details,
        examples=examples,
        image_url=image_url,
        artist=artist,
        title=title,
        spotify_track_id=spotify_track_id,
        explicit_playlist_id=spotify_playlist_id,
    )
    return {
        "deck": deck,
        "card": card,
        "created_deck": created_deck,
        "updated_existing": updated_existing,
        "synced_playlists": synced_playlists,
    }


def get_review_queue(deck_id: int, now: datetime | None = None) -> list[dict[str, Any]]:
    if db.get_deck(deck_id) is None:
        raise NotFoundError("Deste bulunamadı.")
    return db.get_due_cards(deck_id, now_iso=db.utc_now_iso(_utc_now(now)))


def rate(card_id: int, rating: str, now: datetime | None = None) -> dict[str, Any]:
    r = (rating or "").lower().strip()
    if r not in ("again", "hard", "good"):
        raise ValueError("Geçersiz değerlendirme. 'again', 'hard' veya 'good' olmalı.")
    card = db.get_card(card_id)
    if card is None:
        raise NotFoundError("Kart bulunamadı.")

    current_dt = _utc_now(now)
    box = int(card["box"])

    if r == "again":
        new_box = 0
        next_due = current_dt + timedelta(minutes=10)
    elif r == "hard":
        new_box = box
        next_due = current_dt + timedelta(days=1)
    else:  # good
        new_box = min(box + 1, 4)
        days = max(3, INTERVALS_DAYS[new_box])
        next_due = current_dt + timedelta(days=days)

    updated = db.update_card(card_id, box=new_box, due_at=db.utc_now_iso(next_due))
    assert updated is not None
    return updated
