"""End-to-end API tests for src/api.py and server lifecycle tests for src/main.py."""

from __future__ import annotations

import socket
import webbrowser
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from src import (
    api,
    db,
    dictionary_service,
    lrc_service,
    main as app_main,
    spotify_client,
    youtube_service,
)


@pytest.fixture()
def client():
    with TestClient(api.app) as c:
        yield c


def test_health_and_languages(client: TestClient):
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json() == {"ok": True, "version": "2.0.0"}

    r_lang = client.get("/api/languages")
    assert r_lang.status_code == 200
    langs = r_lang.json()["languages"]
    assert any(l["code"] == "en" for l in langs)
    assert any(l["code"] == "tr" for l in langs)


def test_auth_status_no_token_leakage_login_and_callback(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    # Initially disconnected and no client_id
    r0 = client.get("/api/auth/status")
    assert r0.status_code == 200
    assert r0.json() == {"connected": False, "has_client_id": False}

    # Login without client_id reports missing_client_id
    r_missing = client.post("/api/auth/login")
    assert r_missing.status_code == 200
    assert r_missing.json()["status"] == "missing_client_id"

    # Configure client_id via settings & monkeypatch webbrowser.open
    opened_urls: list[str] = []
    monkeypatch.setattr(webbrowser, "open", lambda u: opened_urls.append(u) or True)
    db.set_setting("spotify_client_id", "test-cid-999")

    r_login = client.post("/api/auth/login")
    assert r_login.status_code == 200
    body = r_login.json()
    assert body["status"] == "ok"
    assert len(opened_urls) == 1
    assert opened_urls[0] == body["auth_url"]

    valid_state = parse_qs(urlparse(body["auth_url"]).query)["state"][0]

    # Callback with invalid state returns 400
    r_bad_cb = client.get("/callback", params={"code": "abc", "state": "wrong"})
    assert r_bad_cb.status_code == 400

    # Callback with error param returns 400
    r_err_cb = client.get("/callback", params={"error": "access_denied"})
    assert r_err_cb.status_code == 400

    # Callback with valid state & mocked exchange saves tokens and returns 200 HTML
    def fake_exchange(code: str, state: str):
        assert code == "valid-code"
        assert state == valid_state
        db.save_tokens("secret-access-token", "secret-refresh-token", 9999999999, "scope")
        return {"status": "ok"}

    monkeypatch.setattr(spotify_client, "exchange_code", fake_exchange)
    r_ok_cb = client.get("/callback", params={"code": "valid-code", "state": valid_state})
    assert r_ok_cb.status_code == 200
    assert "Spotify Bağlandı" in r_ok_cb.text

    # /api/auth/status must NEVER leak access_token or refresh_token
    r_status = client.get("/api/auth/status")
    assert r_status.status_code == 200
    status_data = r_status.json()
    assert status_data == {"connected": True, "has_client_id": True}
    assert "secret-access-token" not in r_status.text
    assert "secret-refresh-token" not in r_status.text

    # Logout clears connection
    assert client.post("/api/auth/logout").json() == {"status": "ok"}
    assert client.get("/api/auth/status").json()["connected"] is False


def test_playback_and_controls_endpoints(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        spotify_client, "get_playback", lambda: {"status": "ok", "is_playing": True, "progress_ms": 1234}
    )
    monkeypatch.setattr(spotify_client, "pause", lambda: {"status": "ok"})
    monkeypatch.setattr(spotify_client, "play", lambda: {"status": "ok"})
    monkeypatch.setattr(spotify_client, "seek", lambda pos: {"status": "ok", "pos": pos})

    assert client.get("/api/playback").json()["progress_ms"] == 1234
    assert client.post("/api/playback/pause").json() == {"status": "ok"}
    assert client.post("/api/playback/play").json() == {"status": "ok"}
    assert client.post("/api/playback/seek", json={"position_ms": 5000}).json() == {
        "status": "ok",
        "pos": 5000,
    }
    assert client.post("/api/playback/seek", json={"position_ms": -10}).status_code == 422


def test_lyrics_and_settings_and_dictation_prepare(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        lrc_service,
        "get_lyrics",
        lambda artist, title, duration_ms, fallback_search=False: {
            "status": "ok",
            "lines": [{"start_ms": 1000, "end_ms": 4000, "text": f"{artist} - {title}"}],
            "synced_lrc": f"[00:01.00]{artist} - {title}",
            "cached": False,
        },
    )

    r_lyr = client.get(
        "/api/lyrics",
        params={"artist": "Queen", "title": "Imagine", "duration_ms": 180000},
    )
    assert r_lyr.status_code == 200
    assert r_lyr.json()["status"] == "ok"

    # Settings GET/PUT and validation
    s_get = client.get("/api/settings")
    assert s_get.status_code == 200
    assert s_get.json()["mode"] == "write"

    s_put = client.put(
        "/api/settings",
        json={
            "mode": "choice",
            "difficulty": "advanced",
            "game_style": "arcade",
            "playback_speed": 1.25,
            "strict_accents": True,
        },
    )
    assert s_put.status_code == 200
    assert s_put.json()["mode"] == "choice"
    assert s_put.json()["difficulty"] == "advanced"
    assert s_put.json()["game_style"] == "arcade"
    assert s_put.json()["playback_speed"] == "1.25"
    assert s_put.json()["strict_accents"] == "true"

    # Invalid settings rejected with 422
    assert client.put("/api/settings", json={"mode": "invalid"}).status_code == 422
    assert client.put("/api/settings", json={"difficulty": "godmode"}).status_code == 422
    assert client.put("/api/settings", json={"game_style": "turbo"}).status_code == 422
    assert client.put("/api/settings", json={"playback_speed": 5.0}).status_code == 422

    # Dictation prepare
    r_prep = client.post(
        "/api/dictation/prepare",
        json={
            "lines": ["Is this the real life", "Caught in a landslide"],
            "difficulty": "intermediate",
            "language": "en",
            "mode": "write",
        },
    )
    assert r_prep.status_code == 200
    assert r_prep.json()["total_gaps"] >= 2

    r_bad_prep = client.post(
        "/api/dictation/prepare",
        json={"lines": ["Hello world"], "difficulty": "invalid"},
    )
    assert r_bad_prep.status_code == 422


def test_youtube_and_dictionary_endpoints(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        youtube_service,
        "search_youtube",
        lambda q, limit=12: {"status": "ok", "results": [{"youtube_id": "fJ9rUzIMcZQ", "title": q}]},
    )
    monkeypatch.setattr(
        youtube_service,
        "resolve_youtube_video",
        lambda url, artist_override="", title_override="", duration_ms=0: {
            "status": "ok",
            "youtube_id": "fJ9rUzIMcZQ",
            "title": title_override or "Bohemian Rhapsody",
            "artist": artist_override or "Queen",
            "lyrics_status": "ok",
            "lines": [],
        },
    )
    monkeypatch.setattr(
        dictionary_service,
        "lookup_word",
        lambda word, source_lang="en", target_lang="tr": {
            "status": "ok",
            "word": word,
            "translation": "rüya",
            "definitions": [],
            "cached": False,
        },
    )

    r_search = client.get("/api/youtube/search", params={"q": "queen", "limit": 5})
    assert r_search.status_code == 200
    assert r_search.json()["results"][0]["youtube_id"] == "fJ9rUzIMcZQ"

    r_resolve = client.get("/api/youtube/resolve", params={"url": "https://youtu.be/fJ9rUzIMcZQ"})
    assert r_resolve.status_code == 200
    assert r_resolve.json()["artist"] == "Queen"

    r_dict = client.get("/api/dictionary", params={"word": "dream", "source_lang": "en"})
    assert r_dict.status_code == 200
    assert r_dict.json()["translation"] == "rüya"

    monkeypatch.setattr(
        youtube_service,
        "find_embeddable_alternative",
        lambda artist, title, exclude_ids=(), limit=8: {
            "status": "ok",
            "video": {"youtube_id": "ALTVID12345", "title": title},
            "verified_embeddable": True,
        },
    )
    r_alt = client.get(
        "/api/youtube/alternative",
        params={"artist": "Queen", "title": "Bohemian Rhapsody", "exclude": "fJ9rUzIMcZQ"},
    )
    assert r_alt.status_code == 200
    assert r_alt.json()["video"]["youtube_id"] == "ALTVID12345"

    # Direct browser hit on 127.0.0.1 redirects to localhost so YouTube embeds work
    r_redir = client.get("http://127.0.0.1:8888/", follow_redirects=False)
    assert r_redir.status_code == 307
    assert r_redir.headers["location"] == "http://localhost:8888/"


def test_exercises_sessions_and_profile_endpoints(client: TestClient):
    # Curated exercises were seeded during lifespan startup
    r_list = client.get("/api/exercises")
    assert r_list.status_code == 200
    assert len(r_list.json()["exercises"]) == len(youtube_service.CURATED_SONGS)

    # Create custom exercise
    r_create = client.post(
        "/api/exercises",
        json={
            "title": "Test Song",
            "artist": "Test Artist",
            "synced_lrc": "[00:01.00]Hello test world\n[00:05.00]Keep learning",
            "youtube_url": "https://youtu.be/TESTVID1234",
            "language": "en",
            "genre": "Pop",
            "duration_ms": 120000,
        },
    )
    assert r_create.status_code == 201
    ex_id = r_create.json()["id"]

    # Fetch single exercise with parsed lines
    r_get = client.get(f"/api/exercises/{ex_id}")
    assert r_get.status_code == 200
    assert len(r_get.json()["lines"]) == 2

    # Update exercise
    r_upd = client.put(
        f"/api/exercises/{ex_id}",
        json={
            "title": "Test Song Updated",
            "artist": "Test Artist",
            "synced_lrc": "[00:02.00]Updated lyrics line",
            "youtube_url": "TESTVID1234",
        },
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["title"] == "Test Song Updated"

    # Toggle favorite
    r_fav = client.post(f"/api/exercises/{ex_id}/favorite")
    assert r_fav.status_code == 200
    assert r_fav.json()["is_favorite"] == 1

    # Record game session & verify profile endpoint
    r_sess = client.post(
        "/api/sessions",
        json={
            "exercise_id": ex_id,
            "source": "youtube",
            "track_key": "yt:TESTVID1234",
            "title": "Test Song Updated",
            "artist": "Test Artist",
            "language": "en",
            "mode": "write",
            "difficulty": "intermediate",
            "game_style": "arcade",
            "hits": 10,
            "mistakes": 0,
            "skips": 0,
            "total_gaps": 10,
            "max_combo": 10,
        },
    )
    assert r_sess.status_code == 201
    sess_body = r_sess.json()
    assert sess_body["is_new_best"] is True
    assert sess_body["profile"]["total_sessions"] == 1

    r_sessions = client.get("/api/sessions", params={"track_key": "yt:TESTVID1234"})
    assert r_sessions.status_code == 200
    assert len(r_sessions.json()["sessions"]) == 1

    r_profile = client.get("/api/profile")
    assert r_profile.status_code == 200
    assert r_profile.json()["profile"]["total_hits"] == 10

    # Delete exercise
    assert client.delete(f"/api/exercises/{ex_id}").status_code == 200
    assert client.get(f"/api/exercises/{ex_id}").status_code == 404


def test_decks_cards_capture_review_and_rate_endpoints(client: TestClient):
    # Create manual deck
    r_deck = client.post("/api/decks", json={"name": "Daily Vocab"})
    assert r_deck.status_code == 201
    deck_id = r_deck.json()["id"]

    # Duplicate manual deck -> 409
    assert client.post("/api/decks", json={"name": "daily vocab"}).status_code == 409

    # Rename deck
    r_ren = client.patch(f"/api/decks/{deck_id}", json={"name": "Core Vocab"})
    assert r_ren.status_code == 200
    assert r_ren.json()["name"] == "Core Vocab"

    # Add card, update card, list cards
    r_card = client.post(
        f"/api/decks/{deck_id}/cards",
        json={"word": "resilient", "sentence": "Stay resilient.", "meaning": "dayanıklı"},
    )
    assert r_card.status_code == 201
    card_id = r_card.json()["id"]

    assert (
        client.patch(f"/api/cards/{card_id}", json={"meaning": "dirençli"}).json()["meaning"]
        == "dirençli"
    )
    assert len(client.get(f"/api/decks/{deck_id}/cards").json()) == 1

    # Capture auto-creates song deck; duplicate capture returns 409
    r_cap = client.post(
        "/api/cards/capture",
        json={
            "artist": "Adele",
            "title": "Hello",
            "word": "don't",
            "sentence": "Don't forget me",
        },
    )
    assert r_cap.status_code == 201
    assert r_cap.json()["created_deck"] is True
    song_deck_id = r_cap.json()["deck"]["id"]
    song_card_id = r_cap.json()["card"]["id"]

    assert (
        client.post(
            "/api/cards/capture",
            json={"artist": "Adele", "title": "Hello", "word": "Dont"},
        ).status_code
        == 409
    )

    # Review queue & rate
    review_before = client.get(f"/api/decks/{song_deck_id}/review").json()
    assert [c["id"] for c in review_before] == [song_card_id]

    r_rate = client.post(f"/api/cards/{song_card_id}/rate", json={"rating": "good"})
    assert r_rate.status_code == 200
    assert r_rate.json()["box"] == 1

    # Invalid rating -> 422
    assert client.post(f"/api/cards/{song_card_id}/rate", json={"rating": "bad"}).status_code == 422

    # Card is no longer immediately due
    assert client.get(f"/api/decks/{song_deck_id}/review").json() == []

    # Delete card and decks
    assert client.delete(f"/api/cards/{card_id}").status_code == 200
    assert client.delete(f"/api/decks/{deck_id}").status_code == 200
    assert client.delete(f"/api/decks/{song_deck_id}").status_code == 200
    assert client.get("/api/decks").json() == []


# ---------------------------------------------------------------------------
# src/main.py Server Lifecycle Tests
# ---------------------------------------------------------------------------

def _get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_main_start_health_and_stop_on_free_port():
    port = _get_free_port()
    server, thread = app_main.start_server(host="127.0.0.1", port=port, log_level="error")
    try:
        assert app_main.wait_until_ready(host="127.0.0.1", port=port, timeout=10.0) is True
        resp = httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=2.0)
        assert resp.status_code == 200
        assert resp.json() == {"ok": True, "version": "2.0.0"}
        resp_local = httpx.get(f"http://localhost:{port}/api/health", timeout=2.0)
        assert resp_local.status_code == 200
        assert resp_local.json() == {"ok": True, "version": "2.0.0"}
    finally:
        app_main.stop_server(server, thread, timeout=5.0)
    assert not thread.is_alive()


def test_main_start_server_exits_when_port_is_busy():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        busy_port = int(blocker.getsockname()[1])

        with pytest.raises(SystemExit) as exc_info:
            app_main.start_server(host="127.0.0.1", port=busy_port)
        assert exc_info.value.code == 1


def test_desktop_window_api_custom_chrome_matches_platform(monkeypatch: pytest.MonkeyPatch):
    win_api = app_main.DesktopWindowApi()
    monkeypatch.setattr(app_main.sys, "platform", "win32")
    assert win_api.uses_custom_chrome() == {"custom": True}
    monkeypatch.setattr(app_main.sys, "platform", "darwin")
    assert win_api.uses_custom_chrome() == {"custom": False}


def test_paths_resolution_source_frozen_and_override(tmp_path, monkeypatch: pytest.MonkeyPatch):
    from src import paths

    monkeypatch.delenv("LYRICSYNC_DATA_DIR", raising=False)
    monkeypatch.delattr(paths.sys, "frozen", raising=False)
    monkeypatch.delattr(paths.sys, "_MEIPASS", raising=False)

    assert paths.is_frozen() is False
    assert (paths.get_resource_dir() / "static").is_dir()
    assert paths.get_data_dir().name == "data"

    # Explicit env override wins in both source and frozen modes
    custom_dir = tmp_path / "custom-data"
    monkeypatch.setenv("LYRICSYNC_DATA_DIR", str(custom_dir))
    assert paths.get_data_dir() == custom_dir.resolve()
    monkeypatch.delenv("LYRICSYNC_DATA_DIR", raising=False)

    # Frozen Windows mode uses _MEIPASS for resources and APPDATA for user data
    bundle_dir = tmp_path / "meipass"
    bundle_dir.mkdir()
    appdata_dir = tmp_path / "appdata"
    monkeypatch.setattr(paths.sys, "frozen", True, raising=False)
    monkeypatch.setattr(paths.sys, "_MEIPASS", str(bundle_dir), raising=False)
    monkeypatch.setattr(paths.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(appdata_dir))
    assert paths.is_frozen() is True
    assert paths.get_resource_dir() == bundle_dir.resolve()
    assert paths.get_data_dir() == appdata_dir / paths.APP_DIR_NAME

    # Frozen macOS mode uses ~/Library/Application Support/LyricSync Studio
    monkeypatch.setattr(paths.sys, "platform", "darwin")
    assert paths.get_data_dir().parts[-3:] == ("Library", "Application Support", paths.APP_DIR_NAME)

    # Frozen Linux mode respects XDG_DATA_HOME
    xdg_dir = tmp_path / "xdg"
    monkeypatch.setattr(paths.sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg_dir))
    assert paths.get_data_dir() == xdg_dir / paths.APP_DIR_NAME
