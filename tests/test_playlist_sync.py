"""Tests for Spotify playlist syncing, track-to-playlist word sync, and API endpoints."""

from __future__ import annotations

import sqlite3

import httpx
from fastapi.testclient import TestClient

from src import db, flashcard_service, playlist_sync_service, spotify_client
from src.api import app


def _seed_connected_spotify():
    db.set_setting("spotify_client_id", "client-123")
    db.save_tokens("tok-abc", "ref-xyz", expires_at=9_999_999_999, scope=spotify_client.SCOPES)


def test_spotify_playlist_sync_creates_decks_and_retroactively_syncs_words():
    _seed_connected_spotify()

    # Pre-capture a word from "Coldplay - Viva La Vida" BEFORE syncing playlists
    cap_before = flashcard_service.capture(
        artist="Coldplay",
        title="Viva La Vida",
        word="kingdom",
        sentence="I used to rule the world",
        meaning="krallık",
    )
    assert cap_before["created_deck"] is True

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/me/playlists" in url:
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "pl-gym",
                            "name": "English Workout",
                            "description": "Practice list",
                            "owner": {"display_name": "Berk"},
                            "images": [{"url": "https://img/pl.jpg"}],
                            "snapshot_id": "snap-1",
                            "tracks": {"total": 2},
                            "external_urls": {"spotify": "https://open.spotify.com/playlist/pl-gym"},
                        }
                    ],
                    "next": None,
                },
            )
        if "/me/tracks" in url:
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "added_at": "2026-12-01T10:00:00Z",
                            "track": {
                                "id": "sp-viva",
                                "name": "Viva La Vida",
                                "artists": [{"name": "Coldplay"}],
                                "album": {"name": "Viva", "images": [{"url": "https://img/viva.jpg"}]},
                                "duration_ms": 242000,
                                "uri": "spotify:track:sp-viva",
                            },
                        }
                    ],
                    "next": None,
                },
            )
        if "/playlists/pl-gym/tracks" in url:
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "added_at": "2026-12-01T10:00:00Z",
                            "track": {
                                "id": "sp-viva",
                                "name": "Viva La Vida",
                                "artists": [{"name": "Coldplay"}],
                                "album": {"name": "Viva", "images": [{"url": "https://img/viva.jpg"}]},
                                "duration_ms": 242000,
                                "uri": "spotify:track:sp-viva",
                            },
                        },
                        {
                            "added_at": "2026-12-02T10:00:00Z",
                            "track": {
                                "id": "sp-yellow",
                                "name": "Yellow",
                                "artists": [{"name": "Coldplay"}],
                                "album": {"name": "Parachutes", "images": []},
                                "duration_ms": 266000,
                                "uri": "spotify:track:sp-yellow",
                            },
                        },
                    ],
                    "next": None,
                },
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = playlist_sync_service.sync_all_playlists(client=client)
    client.close()

    assert res["status"] == "ok"
    assert res["playlist_count"] == 2  # Liked Songs + English Workout
    assert res["track_count"] == 3
    assert res["synced_cards"] == 2  # "kingdom" synced into both playlists retroactively!

    detail = playlist_sync_service.get_playlist_detail("pl-gym")
    assert detail is not None
    assert detail["playlist"]["word_count"] == 1
    assert detail["cards"][0]["word"] == "kingdom"
    viva_track = next(t for t in detail["tracks"] if t["track_id"] == "sp-viva")
    assert viva_track["word_count"] == 1

    # Capturing a NEW word while playing Viva La Vida auto-syncs into BOTH playlists
    cap2 = flashcard_service.capture(
        artist="Coldplay",
        title="Viva La Vida",
        word="shattered",
        sentence="Shattered windows and the sound of drums",
        meaning="paramparça",
        spotify_track_id="sp-viva",
    )
    synced_ids = {s["playlist_id"] for s in cap2["synced_playlists"] if s["added"]}
    assert synced_ids == {"liked_songs", "pl-gym"}

    detail_after = playlist_sync_service.get_playlist_detail("pl-gym")
    assert detail_after["playlist"]["word_count"] == 2


def test_playlist_api_endpoints_and_direct_word_save(monkeypatch):
    _seed_connected_spotify()
    db.upsert_spotify_playlist(
        playlist_id="pl-1",
        name="Morning English",
        owner_name="Berk",
        track_count=1,
    )
    db.replace_playlist_tracks(
        "pl-1",
        [
            {
                "track_id": "t-1",
                "position": 0,
                "title": "Imagine",
                "artist": "John Lennon",
                "album": "Imagine",
                "album_art": "",
                "duration_ms": 183000,
                "spotify_uri": "spotify:track:t-1",
                "track_norm_key": playlist_sync_service.track_norm_key("John Lennon", "Imagine"),
            }
        ],
    )
    playlist_sync_service.ensure_playlist_deck("pl-1", "Morning English")

    monkeypatch.setattr(
        spotify_client,
        "get_current_user",
        lambda **kwargs: {"status": "ok", "id": "u1", "display_name": "Berk", "avatar_url": "", "product": "premium"},
    )

    with TestClient(app) as client:
        me = client.get("/api/spotify/me")
        assert me.status_code == 200 and me.json()["display_name"] == "Berk"

        pls = client.get("/api/spotify/playlists")
        assert pls.status_code == 200
        assert pls.json()["connected"] is True
        assert len(pls.json()["playlists"]) == 1

        save = client.post(
            "/api/spotify/playlists/pl-1/words",
            json={
                "word": "dreamer",
                "meaning": "hayalperest",
                "sentence": "You may say I'm a dreamer",
                "track_id": "t-1",
                "artist": "John Lennon",
                "title": "Imagine",
            },
        )
        assert save.status_code == 201
        assert save.json()["card"]["word"] == "dreamer"

        # Duplicate in same playlist returns 409
        dup = client.post(
            "/api/spotify/playlists/pl-1/words",
            json={"word": "DREAMER", "meaning": "dup"},
        )
        assert dup.status_code == 409

        det = client.get("/api/spotify/playlists/pl-1")
        assert det.status_code == 200
        body = det.json()
        assert body["playlist"]["word_count"] == 1
        assert body["tracks"][0]["word_count"] == 1

        # Linked playlist deck is reviewable via standard SRS review endpoint
        deck_id = body["playlist"]["deck_id"]
        review = client.get(f"/api/decks/{deck_id}/review")
        assert review.status_code == 200
        assert len(review.json()) == 1
        assert review.json()[0]["word"] == "dreamer"


def test_db_migration_upgrades_legacy_decks_and_cards(tmp_path):
    legacy_db = tmp_path / "legacy.db"
    conn = sqlite3.connect(legacy_db)
    conn.executescript(
        """
        CREATE TABLE decks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            kind TEXT NOT NULL CHECK (kind IN ('song', 'manual')),
            created_at TEXT NOT NULL
        );
        CREATE TABLE cards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            deck_id INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
            word TEXT NOT NULL,
            word_norm TEXT NOT NULL,
            sentence TEXT NOT NULL DEFAULT '',
            meaning TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            box INTEGER NOT NULL DEFAULT 0,
            due_at TEXT NOT NULL,
            UNIQUE (deck_id, word_norm)
        );
        INSERT INTO decks (name, kind, created_at) VALUES ('Legacy Deck', 'manual', '2026-12-01T00:00:00Z');
        INSERT INTO cards (deck_id, word, word_norm, created_at, due_at) VALUES (1, 'hello', 'hello', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
        """
    )
    conn.commit()
    conn.close()

    db.reset_connection()
    db.DB_PATH = legacy_db
    db.init(legacy_db)

    # Old data preserved + new 'playlist' kind works!
    decks = db.list_decks()
    assert any(d["name"] == "Legacy Deck" for d in decks)
    pl_deck = db.create_deck("Spotify · Hits", kind="playlist", spotify_playlist_id="pl-hits")
    assert pl_deck["kind"] == "playlist"
    assert pl_deck["spotify_playlist_id"] == "pl-hits"


def test_saved_words_index_aggregates_across_decks():
    flashcard_service.capture(
        artist="Queen",
        title="Bohemian Rhapsody",
        word="silhouette",
        sentence="I see a little silhouetto of a man",
        meaning="silüet",
    )
    manual = flashcard_service.create_deck("My Favorites")
    flashcard_service.add_card(manual["id"], "silhouette", meaning="gölge", sentence="Dark silhouette")
    flashcard_service.add_card(manual["id"], "resilient", meaning="dayanıklı", sentence="Stay resilient")

    with TestClient(app) as client:
        resp = client.get("/api/cards/saved-index")
        assert resp.status_code == 200
        body = resp.json()
        assert body["count"] == 2
        assert "silhouette" in body["words"]
        assert "resilient" in body["words"]
        assert len(body["words"]["silhouette"]["decks"]) == 2
        assert body["words"]["resilient"]["meaning"] == "dayanıklı"


def test_playlists_overview_orders_recently_updated_playlists_first():
    db.upsert_spotify_playlist(playlist_id="pl-alpha", name="Alpha", track_count=5)
    db.upsert_spotify_playlist(playlist_id="pl-zeta", name="Zeta", track_count=5)
    playlist_sync_service.ensure_playlist_deck("pl-alpha", "Alpha")
    playlist_sync_service.ensure_playlist_deck("pl-zeta", "Zeta")

    # Initially alphabetical when both have 0 words
    before = playlist_sync_service.get_playlists_overview()
    assert [p["id"] for p in before] == ["pl-alpha", "pl-zeta"]

    # Adding a word to Zeta promotes Zeta to the top
    playlist_sync_service.save_word_to_playlist("pl-zeta", word="serendipity", meaning="şans eseri")
    after = playlist_sync_service.get_playlists_overview()
    assert [p["id"] for p in after] == ["pl-zeta", "pl-alpha"]


def test_deleting_song_or_playlist_card_clears_mirrored_copies_and_saved_index():
    # Setup two Spotify playlists containing the same song
    for pid, name in (("liked_songs", "Beğenilen Şarkılar"), ("pl-rock", "Rock List")):
        db.upsert_spotify_playlist(playlist_id=pid, name=name, track_count=1)
        db.replace_playlist_tracks(
            pid,
            [
                {
                    "track_id": "sp-star",
                    "position": 0,
                    "title": "Starburster",
                    "artist": "Fontaines D.C.",
                    "album": "Romance",
                    "album_art": "",
                    "duration_ms": 221000,
                    "spotify_uri": "spotify:track:sp-star",
                    "track_norm_key": playlist_sync_service.track_norm_key("Fontaines D.C.", "Starburster"),
                }
            ],
        )
        playlist_sync_service.ensure_playlist_deck(pid, name)

    # Capture two words from the song -> mirrored to song deck + both playlists
    cap_bad = flashcard_service.capture(
        artist="Fontaines D.C.",
        title="Starburster",
        word="bad",
        sentence="It may feel bad",
        meaning="kötü",
        spotify_track_id="sp-star",
    )
    cap_fell = flashcard_service.capture(
        artist="Fontaines D.C.",
        title="Starburster",
        word="fell",
        sentence="I fell down",
        meaning="düştüm",
        spotify_track_id="sp-star",
    )
    # Also save "bad" independently in a manual deck to verify manual decks are NOT deleted
    manual = flashcard_service.create_deck("Personal Core")
    manual_bad = flashcard_service.add_card(manual["id"], "bad", meaning="manual meaning")

    # 1) Deleting "fell" from song deck MUST remove all playlist mirrors and remove it from saved-index
    flashcard_service.delete_card(cap_fell["card"]["id"])
    with TestClient(app) as client:
        idx = client.get("/api/cards/saved-index").json()["words"]
        assert "fell" not in idx
        assert "bad" in idx
        # Verify both playlist decks no longer contain "fell"
        for pid in ("liked_songs", "pl-rock"):
            det = client.get(f"/api/spotify/playlists/{pid}").json()
            words = [c["word_norm"] for c in det["cards"]]
            assert "fell" not in words
            assert "bad" in words

    # 2) Deleting "bad" from a playlist deck removes it from song deck & other playlist,
    #    while preserving the independent manual deck copy
    liked_det = playlist_sync_service.get_playlist_detail("liked_songs")
    assert liked_det is not None
    liked_bad_id = next(c["id"] for c in liked_det["cards"] if c["word_norm"] == "bad")
    flashcard_service.delete_card(liked_bad_id)

    assert db.get_card(cap_bad["card"]["id"]) is None
    rock_det = playlist_sync_service.get_playlist_detail("pl-rock")
    assert rock_det is not None
    assert all(c["word_norm"] != "bad" for c in rock_det["cards"])
    assert db.get_card(manual_bad["id"]) is not None

    # 3) Deleting an entire song deck also removes its mirrored playlist cards
    cap_carrion = flashcard_service.capture(
        artist="Fontaines D.C.",
        title="Starburster",
        word="carrion",
        sentence="Carrion birds",
        meaning="leş",
        spotify_track_id="sp-star",
    )
    flashcard_service.delete_deck(cap_carrion["deck"]["id"])
    with TestClient(app) as client:
        idx2 = client.get("/api/cards/saved-index").json()["words"]
        assert "carrion" not in idx2

