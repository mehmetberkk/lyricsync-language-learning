"""Spotify playlist sync & playlist-linked vocabulary synchronization."""

from __future__ import annotations

import sqlite3
import time
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

from src import db, spotify_client
from src.dictation_engine import normalize

LIKED_SONGS_ID = "liked_songs"
LIKED_SONGS_NAME = "Beğenilen Şarkılar"


def track_norm_key(artist: str, title: str) -> str:
    return f"{normalize(artist)}::{normalize(title)}"


def _playlist_deck_name(playlist_name: str) -> str:
    cleaned = (playlist_name or "").strip() or "Spotify Listesi"
    return f"Spotify · {cleaned}"


def ensure_playlist_deck(playlist_id: str, playlist_name: str) -> dict[str, Any]:
    """Get or create the vocabulary deck linked to a Spotify playlist."""
    existing = db.get_deck_by_spotify_playlist_id(playlist_id)
    desired_name = _playlist_deck_name(playlist_name)
    if existing is not None:
        if existing["name"] != desired_name:
            try:
                updated = db.rename_deck(int(existing["id"]), desired_name)
                if updated:
                    return updated
            except sqlite3.IntegrityError:
                pass
        return existing

    # Avoid name collision with any existing manual/song deck
    candidate = desired_name
    suffix = 2
    while db.get_deck_by_name(candidate) is not None:
        candidate = f"{desired_name} ({suffix})"
        suffix += 1
    return db.create_deck(candidate, kind="playlist", spotify_playlist_id=playlist_id)


def _extract_artist_title_from_card(card: dict[str, Any]) -> tuple[str, str]:
    sa = (card.get("source_artist") or "").strip()
    st = (card.get("source_title") or "").strip()
    if sa and st:
        return sa, st
    # Fallback: parse automatic song deck name "Artist - Song Title"
    if card.get("deck_kind") == "song" and " - " in str(card.get("deck_name") or ""):
        left, right = str(card["deck_name"]).split(" - ", 1)
        return left.strip(), right.strip()
    return sa, st


def sync_existing_cards_to_playlists() -> int:
    """Retroactively match all saved cards to any Spotify playlist containing their track."""
    all_cards = db.list_all_cards()
    added = 0
    for card in all_cards:
        if card.get("deck_kind") == "playlist":
            continue
        artist, title = _extract_artist_title_from_card(card)
        tid = (card.get("spotify_track_id") or "").strip()
        tkey = track_norm_key(artist, title) if (artist and title) else ""
        if not tid and not tkey:
            continue

        matches = db.find_playlists_containing_track(tid, tkey)
        for pl in matches:
            deck = ensure_playlist_deck(pl["id"], pl["name"])
            try:
                db.create_card(
                    deck_id=int(deck["id"]),
                    word=card["word"],
                    word_norm=card["word_norm"],
                    sentence=card.get("sentence", ""),
                    meaning=card.get("meaning", ""),
                    details=card.get("details", ""),
                    examples=card.get("examples") or [],
                    image_url=card.get("image_url", ""),
                    source_artist=artist,
                    source_title=title,
                    spotify_track_id=tid or pl.get("matched_track_id", ""),
                    spotify_playlist_id=pl["id"],
                    created_at=card.get("created_at"),
                )
                added += 1
            except sqlite3.IntegrityError:
                pass
    return added


def sync_card_to_matching_playlists(
    *,
    word: str,
    sentence: str = "",
    meaning: str = "",
    details: str = "",
    examples: list[dict[str, str]] | None = None,
    image_url: str = "",
    artist: str = "",
    title: str = "",
    spotify_track_id: str = "",
    explicit_playlist_id: str | None = None,
) -> list[dict[str, Any]]:
    """Sync a newly captured word to every Spotify playlist that contains its song."""
    cleaned_word = (word or "").strip().strip(".,!?;:\"'()[]{}<>…—–-♪♫")
    word_norm = normalize(cleaned_word)
    if not cleaned_word or not word_norm:
        return []

    tkey = track_norm_key(artist, title) if (artist and title) else ""
    matches = db.find_playlists_containing_track(spotify_track_id, tkey)

    target_playlists: dict[str, dict[str, Any]] = {m["id"]: m for m in matches}
    if explicit_playlist_id and explicit_playlist_id not in target_playlists:
        pl = db.get_spotify_playlist(explicit_playlist_id)
        if pl:
            target_playlists[pl["id"]] = {**pl, "matched_track_id": spotify_track_id}

    synced: list[dict[str, Any]] = []
    for pl_id, pl in target_playlists.items():
        deck = ensure_playlist_deck(pl_id, pl["name"])
        try:
            db.create_card(
                deck_id=int(deck["id"]),
                word=cleaned_word,
                word_norm=word_norm,
                sentence=sentence,
                meaning=meaning,
                details=details,
                examples=examples,
                image_url=image_url,
                source_artist=artist,
                source_title=title,
                spotify_track_id=spotify_track_id or pl.get("matched_track_id", ""),
                spotify_playlist_id=pl_id,
            )
            synced.append({"playlist_id": pl_id, "playlist_name": pl["name"], "deck_id": deck["id"], "added": True})
        except sqlite3.IntegrityError:
            synced.append({"playlist_id": pl_id, "playlist_name": pl["name"], "deck_id": deck["id"], "added": False})
    return synced


def sync_all_playlists(
    *,
    force: bool = False,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Fetch user's Spotify playlists + Liked Songs, store tracks in SQLite, and sync words."""
    pl_res = spotify_client.get_user_playlists(client=client, now_fn=now_fn)
    if pl_res.get("status") != "ok":
        return pl_res

    raw_playlists: list[dict[str, Any]] = list(pl_res.get("playlists") or [])
    existing_map = {p["id"]: p for p in db.list_spotify_playlists()}
    now_iso = db.utc_now_iso(datetime.fromtimestamp(now_fn(), tz=timezone.utc))

    active_ids: list[str] = []
    total_tracks = 0

    # 1. Also include Liked Songs ("Beğenilen Şarkılar") if scope allows
    saved_res = spotify_client.get_saved_tracks(client=client, now_fn=now_fn)
    if saved_res.get("status") == "ok" and saved_res.get("tracks"):
        liked_tracks = saved_res["tracks"]
        active_ids.append(LIKED_SONGS_ID)
        first_art = liked_tracks[0].get("album_art", "") if liked_tracks else ""
        db.upsert_spotify_playlist(
            playlist_id=LIKED_SONGS_ID,
            name=LIKED_SONGS_NAME,
            description="Spotify'da beğendiğin şarkılar",
            owner_name="Sen",
            image_url=first_art,
            snapshot_id=f"liked-{len(liked_tracks)}",
            track_count=len(liked_tracks),
            spotify_url="https://open.spotify.com/collection/tracks",
            synced_at=now_iso,
        )
        enriched_liked = [
            {**t, "track_norm_key": track_norm_key(t["artist"], t["title"])}
            for t in liked_tracks
        ]
        db.replace_playlist_tracks(LIKED_SONGS_ID, enriched_liked)
        ensure_playlist_deck(LIKED_SONGS_ID, LIKED_SONGS_NAME)
        total_tracks += len(enriched_liked)

    # 2. Sync each user playlist & its tracks
    for pl in raw_playlists:
        pid = str(pl["id"])
        active_ids.append(pid)
        prev = existing_map.get(pid)
        snapshot_unchanged = (
            not force
            and prev is not None
            and prev.get("snapshot_id")
            and prev["snapshot_id"] == pl.get("snapshot_id")
            and len(db.list_playlist_tracks(pid)) > 0
        )

        db.upsert_spotify_playlist(
            playlist_id=pid,
            name=pl["name"],
            description=pl.get("description", ""),
            owner_name=pl.get("owner_name", ""),
            image_url=pl.get("image_url", ""),
            snapshot_id=pl.get("snapshot_id", ""),
            track_count=int(pl.get("track_count") or 0),
            spotify_url=pl.get("spotify_url", ""),
            synced_at=now_iso,
        )
        ensure_playlist_deck(pid, pl["name"])

        if snapshot_unchanged:
            total_tracks += len(db.list_playlist_tracks(pid))
            continue

        tr_res = spotify_client.get_playlist_tracks(pid, client=client, now_fn=now_fn)
        if tr_res.get("status") == "ok":
            tracks = [
                {**t, "track_norm_key": track_norm_key(t["artist"], t["title"])}
                for t in (tr_res.get("tracks") or [])
            ]
            db.replace_playlist_tracks(pid, tracks)
            total_tracks += len(tracks)

    db.delete_stale_spotify_playlists(active_ids)
    synced_cards = sync_existing_cards_to_playlists()

    return {
        "status": "ok",
        "playlist_count": len(active_ids),
        "track_count": total_tracks,
        "synced_cards": synced_cards,
        "playlists": get_playlists_overview(),
    }


def get_playlists_overview() -> list[dict[str, Any]]:
    playlists = db.list_spotify_playlists()
    now_iso = db.utc_now_iso()
    out: list[dict[str, Any]] = []
    for pl in playlists:
        deck = db.get_deck_by_spotify_playlist_id(pl["id"])
        word_count = 0
        due_count = 0
        deck_id = None
        last_card_at = ""
        last_card_id = 0
        if deck:
            deck_id = int(deck["id"])
            cards = db.list_cards(deck_id)
            word_count = len(cards)
            due_count = sum(1 for c in cards if str(c["due_at"]) <= now_iso)
            if cards:
                # db.list_cards returns newest first (created_at DESC, id DESC)
                last_card_at = str(cards[0].get("created_at") or "")
                last_card_id = int(cards[0].get("id") or 0)
        out.append(
            {
                **pl,
                "deck_id": deck_id,
                "word_count": word_count,
                "due_count": due_count,
                "last_card_at": last_card_at or None,
                "_last_card_id": last_card_id,
            }
        )

    # Playlists with recently added words float to the top; then Liked Songs; then alphabetical
    with_words = [p for p in out if p["word_count"] > 0]
    without_words = [p for p in out if p["word_count"] == 0]
    with_words.sort(
        key=lambda p: (
            p["last_card_at"] or "",
            p["_last_card_id"],
            1 if p["id"] == LIKED_SONGS_ID else 0,
        ),
        reverse=True,
    )
    without_words.sort(
        key=lambda p: (0 if p["id"] == LIKED_SONGS_ID else 1, (p.get("name") or "").lower())
    )
    ordered = with_words + without_words
    for p in ordered:
        p.pop("_last_card_id", None)
    return ordered


def get_playlist_detail(playlist_id: str) -> dict[str, Any] | None:
    pl = db.get_spotify_playlist(playlist_id)
    if not pl:
        return None
    deck = ensure_playlist_deck(pl["id"], pl["name"])
    deck_id = int(deck["id"])
    tracks = db.list_playlist_tracks(playlist_id)
    if not tracks and int(pl.get("track_count") or 0) > 0 and playlist_id != LIKED_SONGS_ID and spotify_client.is_connected():
        tr_res = spotify_client.get_playlist_tracks(playlist_id)
        if tr_res.get("status") == "ok" and tr_res.get("tracks"):
            enriched = [
                {**t, "track_norm_key": track_norm_key(t["artist"], t["title"])}
                for t in tr_res["tracks"]
            ]
            db.replace_playlist_tracks(playlist_id, enriched)
            sync_existing_cards_to_playlists()
            tracks = db.list_playlist_tracks(playlist_id)
    cards = db.list_cards(deck_id)
    now_iso = db.utc_now_iso()

    # Count words per track (by spotify_track_id or artist/title norm key)
    by_track_id: dict[str, list[dict[str, Any]]] = {}
    by_norm_key: dict[str, list[dict[str, Any]]] = {}
    for c in cards:
        if c.get("spotify_track_id"):
            by_track_id.setdefault(c["spotify_track_id"], []).append(c)
        if c.get("source_artist") and c.get("source_title"):
            k = track_norm_key(c["source_artist"], c["source_title"])
            by_norm_key.setdefault(k, []).append(c)

    enriched_tracks: list[dict[str, Any]] = []
    for t in tracks:
        matched = by_track_id.get(t["track_id"]) or by_norm_key.get(t["track_norm_key"]) or []
        enriched_tracks.append({**t, "word_count": len(matched)})

    return {
        "playlist": {
            **pl,
            "deck_id": deck_id,
            "word_count": len(cards),
            "due_count": sum(1 for c in cards if str(c["due_at"]) <= now_iso),
        },
        "tracks": enriched_tracks,
        "cards": cards,
    }


def save_word_to_playlist(
    playlist_id: str,
    *,
    word: str,
    meaning: str = "",
    sentence: str = "",
    track_id: str = "",
    artist: str = "",
    title: str = "",
) -> dict[str, Any]:
    pl = db.get_spotify_playlist(playlist_id)
    if not pl:
        raise KeyError("Spotify çalma listesi bulunamadı.")
    cleaned = (word or "").strip().strip(".,!?;:\"'()[]{}<>…—–-♪♫")
    word_norm = normalize(cleaned)
    if not cleaned or not word_norm:
        raise ValueError("Geçerli bir kelime girin.")

    deck = ensure_playlist_deck(pl["id"], pl["name"])
    try:
        card = db.create_card(
            deck_id=int(deck["id"]),
            word=cleaned,
            word_norm=word_norm,
            sentence=sentence,
            meaning=meaning,
            source_artist=artist,
            source_title=title,
            spotify_track_id=track_id,
            spotify_playlist_id=playlist_id,
        )
    except sqlite3.IntegrityError as exc:
        raise ValueError("Bu kelime zaten bu çalma listesinin destesinde kayıtlı.") from exc

    # Also mirror to any other synced playlists containing the same track
    other_synced = sync_card_to_matching_playlists(
        word=cleaned,
        sentence=sentence,
        meaning=meaning,
        artist=artist,
        title=title,
        spotify_track_id=track_id,
        explicit_playlist_id=None,
    )
    return {
        "card": card,
        "deck": deck,
        "synced_playlists": [s for s in other_synced if s["playlist_id"] != playlist_id and s["added"]],
    }
