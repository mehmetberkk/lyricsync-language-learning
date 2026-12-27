"""Tests for src/spotify_client.py PKCE OAuth, token refresh, rate limits, and playback."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from src import db, spotify_client


def test_pkce_challenge_rfc7636_vector():
    # RFC 7636 Appendix B test vector
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    expected = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    assert spotify_client.make_challenge(verifier) == expected

    generated = spotify_client.make_verifier(64)
    assert len(generated) == 64


def test_build_auth_url_parameters_and_missing_client_id():
    with pytest.raises(ValueError):
        spotify_client.build_auth_url()

    url = spotify_client.build_auth_url(client_id="my-client-id")
    parsed = urlparse(url)
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == spotify_client.SPOTIFY_AUTH_URL

    qs = parse_qs(parsed.query)
    assert qs["client_id"] == ["my-client-id"]
    assert qs["response_type"] == ["code"]
    assert qs["redirect_uri"] == [spotify_client.REDIRECT_URI]
    assert qs["code_challenge_method"] == ["S256"]
    assert qs["scope"] == [spotify_client.SCOPES]
    assert len(qs["code_challenge"][0]) == 43
    assert len(qs["state"][0]) >= 24

    # Verify stored challenge matches stored verifier
    expected_challenge = spotify_client.make_challenge(spotify_client._pkce_state["verifier"])
    assert qs["code_challenge"][0] == expected_challenge


def test_exchange_code_rejects_state_mismatch_and_saves_tokens_on_success():
    url = spotify_client.build_auth_url(client_id="cid-123")
    state = parse_qs(urlparse(url).query)["state"][0]

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert str(request.url) == spotify_client.SPOTIFY_TOKEN_URL
        return httpx.Response(
            200,
            json={
                "access_token": "tok-access",
                "refresh_token": "tok-refresh",
                "expires_in": 3600,
                "scope": spotify_client.SCOPES,
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))

    # Mismatched state is rejected without network call
    bad = spotify_client.exchange_code("code-1", "wrong-state", client=client)
    assert bad["status"] == "auth_error"
    assert calls == 0
    assert db.get_tokens() is None

    # Valid state succeeds and saves tokens
    ok = spotify_client.exchange_code(
        "code-1", state, client=client, now_fn=lambda: 10000.0
    )
    assert ok == {"status": "ok"}
    assert calls == 1
    saved = db.get_tokens()
    assert saved == {
        "access_token": "tok-access",
        "refresh_token": "tok-refresh",
        "expires_at": 13600,
        "scope": spotify_client.SCOPES,
    }
    assert spotify_client.is_connected() is True
    client.close()


def test_get_valid_token_fresh_vs_expired_refresh_vs_invalid_grant():
    db.set_setting("spotify_client_id", "cid-refresh")
    db.save_tokens("fresh-token", "ref-1", expires_at=2000, scope="s")

    calls = 0
    mode = "ok"

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if mode == "ok":
            return httpx.Response(
                200,
                json={
                    "access_token": "refreshed-token",
                    "refresh_token": "ref-2",
                    "expires_in": 3600,
                },
            )
        return httpx.Response(400, json={"error": "invalid_grant"})

    client = httpx.Client(transport=httpx.MockTransport(handler))

    # Fresh token (expires_at - now = 1000 > 60) -> 0 network calls
    tok, err = spotify_client.get_valid_token(client=client, now_fn=lambda: 1000.0)
    assert err is None
    assert tok == "fresh-token"
    assert calls == 0

    # Near-expiry (expires_at - now = 30 <= 60) -> refreshes token
    tok2, err2 = spotify_client.get_valid_token(client=client, now_fn=lambda: 1970.0)
    assert err2 is None
    assert tok2 == "refreshed-token"
    assert calls == 1
    assert db.get_tokens()["refresh_token"] == "ref-2"

    # 400 invalid_grant -> auth_expired and tokens cleared
    mode = "invalid_grant"
    tok3, err3 = spotify_client.get_valid_token(
        client=client, now_fn=lambda: 10000.0
    )
    assert tok3 is None
    assert err3 is not None and err3["status"] == "auth_expired"
    assert db.get_tokens() is None
    client.close()


def test_request_429_rate_limit_skips_network_until_window_expires():
    db.save_tokens("tok-1", "ref-1", expires_at=999999, scope="s")
    now = [1000.0]
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "10"})
        return httpx.Response(204)

    client = httpx.Client(transport=httpx.MockTransport(handler))

    # First call hits 429 -> sets rate-limit window until 1010.0
    resp1, err1 = spotify_client._request(
        "GET", "/me/player", client=client, now_fn=lambda: now[0]
    )
    assert resp1 is None
    assert err1 is not None and err1["status"] == "rate_limited"
    assert err1["retry_after"] == 10
    assert calls == 1

    # Within window (t=1004) -> skips network completely
    now[0] = 1004.0
    resp2, err2 = spotify_client._request(
        "GET", "/me/player", client=client, now_fn=lambda: now[0]
    )
    assert resp2 is None
    assert err2 is not None and err2["status"] == "rate_limited"
    assert err2["retry_after"] == 6
    assert calls == 1

    # After window expires (t=1011) -> resumes network call
    now[0] = 1011.0
    resp3, err3 = spotify_client._request(
        "GET", "/me/player", client=client, now_fn=lambda: now[0]
    )
    assert err3 is None
    assert resp3 is not None and resp3.status_code == 204
    assert calls == 2
    client.close()


def test_request_connect_error_returns_offline():
    db.save_tokens("tok-1", "ref-1", expires_at=999999, scope="s")

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    resp, err = spotify_client._request("GET", "/me/player", client=client, now_fn=lambda: 1000.0)
    assert resp is None
    assert err is not None and err["status"] == "offline"
    client.close()


def test_request_401_refreshes_and_retries_once():
    db.set_setting("spotify_client_id", "cid-401")
    db.save_tokens("stale-tok", "ref-1", expires_at=999999, scope="s")

    seen_auth_headers: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == spotify_client.SPOTIFY_TOKEN_URL:
            return httpx.Response(
                200,
                json={"access_token": "new-tok", "refresh_token": "ref-2", "expires_in": 3600},
            )
        auth = request.headers.get("Authorization", "")
        seen_auth_headers.append(auth)
        if auth == "Bearer stale-tok":
            return httpx.Response(401)
        return httpx.Response(204)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    resp, err = spotify_client._request("GET", "/me/player", client=client, now_fn=lambda: 1000.0)
    assert err is None
    assert resp is not None and resp.status_code == 204
    assert seen_auth_headers == ["Bearer stale-tok", "Bearer new-tok"]
    assert db.get_tokens()["access_token"] == "new-tok"
    client.close()


def test_get_playback_200_204_404():
    db.save_tokens("tok-pb", "ref-pb", expires_at=999999, scope="s")
    responses = [
        httpx.Response(
            200,
            json={
                "is_playing": True,
                "progress_ms": 42000,
                "device": {"name": "Desktop"},
                "item": {
                    "type": "track",
                    "id": "track-1",
                    "name": "Blinding Lights",
                    "duration_ms": 200000,
                    "artists": [{"name": "The Weeknd"}],
                    "album": {
                        "name": "After Hours",
                        "images": [{"url": "https://img/cover.jpg"}],
                    },
                },
            },
        ),
        httpx.Response(204),
        httpx.Response(404),
    ]
    idx = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal idx
        r = responses[idx]
        idx += 1
        return r

    client = httpx.Client(transport=httpx.MockTransport(handler))

    pb_ok = spotify_client.get_playback(client=client, now_fn=lambda: 1000.0)
    assert pb_ok["status"] == "ok"
    assert pb_ok["is_playing"] is True
    assert pb_ok["progress_ms"] == 42000
    assert pb_ok["device_name"] == "Desktop"
    assert pb_ok["track"]["title"] == "Blinding Lights"
    assert pb_ok["track"]["artist"] == "The Weeknd"

    pb_204 = spotify_client.get_playback(client=client, now_fn=lambda: 1000.0)
    assert pb_204["status"] == "nothing_playing"

    pb_404 = spotify_client.get_playback(client=client, now_fn=lambda: 1000.0)
    assert pb_404["status"] == "no_device"
    client.close()


@pytest.mark.parametrize(
    "status_code,expected_status",
    [
        (204, "ok"),
        (403, "control_forbidden"),
        (404, "no_device"),
    ],
)
def test_pause_play_seek_statuses(status_code: int, expected_status: str):
    db.save_tokens("tok-ctrl", "ref-ctrl", expires_at=999999, scope="s")
    seen_requests: list[tuple[str, str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append((request.method, request.url.path, str(request.url.query.decode())))
        return httpx.Response(status_code)

    client = httpx.Client(transport=httpx.MockTransport(handler))

    assert spotify_client.pause(client=client, now_fn=lambda: 1000.0)["status"] == expected_status
    assert spotify_client.play(client=client, now_fn=lambda: 1000.0)["status"] == expected_status
    assert spotify_client.seek(-50, client=client, now_fn=lambda: 1000.0)["status"] == expected_status

    put_requests = [r for r in seen_requests if r[0] == "PUT"]
    assert put_requests[0][:2] == ("PUT", "/v1/me/player/pause")
    assert put_requests[1][:2] == ("PUT", "/v1/me/player/play")
    assert put_requests[2] == ("PUT", "/v1/me/player/seek", "position_ms=0")
    client.close()


def test_control_403_restriction_violated_does_not_mark_control_forbidden():
    db.save_tokens("tok-ctrl", "ref-ctrl", expires_at=999999, scope="s")

    def restriction_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={
                "error": {
                    "status": 403,
                    "message": "Player command failed: Restriction violated",
                    "reason": "UNKNOWN",
                }
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(restriction_handler))
    assert spotify_client.pause(client=client, now_fn=lambda: 1000.0) == {"status": "ok", "already": True}
    assert spotify_client.play(client=client, now_fn=lambda: 1000.0) == {"status": "ok", "already": True}
    seek_res = spotify_client.seek(5000, client=client, now_fn=lambda: 1000.0)
    assert seek_res["status"] == "restricted"
    client.close()

    def premium_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={
                "error": {
                    "status": 403,
                    "message": "Player command failed: Premium required",
                    "reason": "PREMIUM_REQUIRED",
                }
            },
        )

    client2 = httpx.Client(transport=httpx.MockTransport(premium_handler))
    assert spotify_client.pause(client=client2, now_fn=lambda: 1000.0)["status"] == "control_forbidden"
    client2.close()


def test_play_auto_selects_idle_computer_device_on_404_and_falls_back_from_context():
    db.save_tokens("tok-dev", "ref-dev", expires_at=999999, scope="s")
    seen: list[tuple[str, str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, str(request.url.query.decode())))
        if request.url.path == "/v1/me/player/devices":
            return httpx.Response(
                200,
                json={
                    "devices": [
                        {"id": "phone-1", "name": "Phone", "type": "Smartphone", "is_active": False, "is_restricted": False},
                        {"id": "pc-berk", "name": "BERK", "type": "Computer", "is_active": False, "is_restricted": False},
                    ]
                },
            )
        if request.url.path == "/v1/me/player/play":
            if "device_id=pc-berk" not in str(request.url.query.decode()):
                return httpx.Response(404)
            return httpx.Response(204)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = spotify_client.play(track_uri="spotify:track:abc123", client=client, now_fn=lambda: 1000.0)
    client.close()

    assert res == {"status": "ok", "device_name": "BERK"}
    assert seen[0] == ("PUT", "/v1/me/player/play", "")
    assert seen[1] == ("GET", "/v1/me/player/devices", "")
    assert seen[2] == ("PUT", "/v1/me/player/play", "device_id=pc-berk")


def test_play_by_search_finds_track_and_starts_playback():
    db.save_tokens("tok-search", "ref-search", expires_at=999999, scope="s")
    play_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/search":
            return httpx.Response(
                200,
                json={
                    "tracks": {
                        "items": [
                            {
                                "id": "sp-viva-1",
                                "uri": "spotify:track:sp-viva-1",
                                "name": "Viva La Vida",
                                "duration_ms": 242000,
                                "artists": [{"name": "Coldplay"}],
                                "album": {"name": "Viva", "images": [{"url": "https://img/viva.jpg"}]},
                            }
                        ]
                    }
                },
            )
        if request.url.path == "/v1/me/player/play":
            import json as _json
            play_payloads.append(_json.loads(request.content.decode()))
            return httpx.Response(204)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = spotify_client.play_by_search("Coldplay", "Viva La Vida", position_ms=12000, client=client, now_fn=lambda: 1000.0)
    client.close()

    assert res["status"] == "ok"
    assert res["track"]["id"] == "sp-viva-1"
    assert play_payloads == [{"uris": ["spotify:track:sp-viva-1"], "position_ms": 12000}]
