"""Spotify OAuth 2.0 PKCE client and rate-limit-safe playback control."""

from __future__ import annotations

import base64
import hashlib
import math
import os
import secrets
import time
from typing import Any, Callable
from urllib.parse import urlencode

import httpx

from src import db

SPOTIFY_AUTH_URL = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"
SPOTIFY_API_BASE = "https://api.spotify.com/v1"
REDIRECT_URI = "http://127.0.0.1:8888/callback"
SCOPES = (
    "user-read-playback-state user-modify-playback-state "
    "playlist-read-private playlist-read-collaborative user-library-read"
)

# In-memory PKCE & rate-limit state (never persisted)
_pkce_state: dict[str, str] = {}
_rate_limited_until: float = 0.0


def reset_runtime_state() -> None:
    global _rate_limited_until
    _pkce_state.clear()
    _rate_limited_until = 0.0


def get_client_id() -> str:
    saved = (db.get_setting("spotify_client_id") or "").strip()
    if saved:
        return saved
    return os.environ.get("SPOTIFY_CLIENT_ID", "").strip()


def make_verifier(length: int = 64) -> str:
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~"
    n = max(43, min(128, length))
    return "".join(secrets.choice(alphabet) for _ in range(n))


def make_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def build_auth_url(client_id: str | None = None) -> str:
    cid = (client_id or get_client_id()).strip()
    if not cid:
        raise ValueError(
            "Spotify Client ID ayarlanmamış. Ayarlar panelinden Spotify Developer Client ID girin."
        )
    verifier = make_verifier()
    challenge = make_challenge(verifier)
    state = secrets.token_urlsafe(24)
    _pkce_state.clear()
    _pkce_state["verifier"] = verifier
    _pkce_state["state"] = state
    _pkce_state["client_id"] = cid

    params = {
        "client_id": cid,
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "code_challenge_method": "S256",
        "code_challenge": challenge,
        "state": state,
        "scope": SCOPES,
    }
    return f"{SPOTIFY_AUTH_URL}?{urlencode(params)}"


def exchange_code(
    code: str,
    state: str,
    *,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict[str, Any]:
    expected_state = _pkce_state.get("state")
    verifier = _pkce_state.get("verifier")
    client_id = _pkce_state.get("client_id") or get_client_id()

    if not expected_state or not verifier or state != expected_state:
        return {"status": "auth_error", "message": "Geçersiz OAuth state parametresi. Lütfen tekrar bağlanın."}

    own_client = client is None
    http = client or httpx.Client(timeout=10.0)
    try:
        resp = http.post(
            SPOTIFY_TOKEN_URL,
            data={
                "client_id": client_id,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": REDIRECT_URI,
                "code_verifier": verifier,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if resp.status_code != 200:
            return {
                "status": "auth_error",
                "message": "Spotify token takası başarısız oldu. Client ID ve redirect URI ayarlarını kontrol edin.",
            }
        data = resp.json()
        access_token = data.get("access_token")
        refresh_token = data.get("refresh_token") or ""
        expires_in = int(data.get("expires_in") or 3600)
        scope = str(data.get("scope") or SCOPES)
        if not access_token:
            return {"status": "auth_error", "message": "Spotify erişim anahtarı alınamadı."}

        db.save_tokens(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=int(now_fn()) + expires_in,
            scope=scope,
        )
        _pkce_state.clear()
        return {"status": "ok"}
    except (httpx.RequestError, OSError):
        return {"status": "offline", "message": "İnternet bağlantısı yok. Spotify'a ulaşılamadı."}
    finally:
        if own_client:
            http.close()


def is_connected() -> bool:
    return db.get_tokens() is not None


def disconnect() -> None:
    db.clear_tokens()
    reset_runtime_state()


def _refresh_access_token(
    refresh_token: str,
    *,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
) -> tuple[str | None, dict[str, Any] | None]:
    client_id = get_client_id()
    if not client_id or not refresh_token:
        db.clear_tokens()
        return None, {
            "status": "auth_expired",
            "message": "Spotify oturumunun süresi doldu. Lütfen tekrar bağlanın.",
        }

    own_client = client is None
    http = client or httpx.Client(timeout=10.0)
    try:
        resp = http.post(
            SPOTIFY_TOKEN_URL,
            data={
                "client_id": client_id,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if resp.status_code in (400, 401):
            db.clear_tokens()
            return None, {
                "status": "auth_expired",
                "message": "Spotify erişimi iptal edildi veya süresi doldu. Lütfen tekrar bağlanın.",
            }
        if resp.status_code != 200:
            return None, {
                "status": "auth_expired",
                "message": "Spotify oturumu yenilenemedi. Lütfen tekrar bağlanın.",
            }

        data = resp.json()
        new_access = data.get("access_token")
        new_refresh = data.get("refresh_token") or refresh_token
        expires_in = int(data.get("expires_in") or 3600)
        scope = str(data.get("scope") or SCOPES)
        if not new_access:
            db.clear_tokens()
            return None, {
                "status": "auth_expired",
                "message": "Spotify erişim anahtarı yenilenemedi.",
            }

        db.save_tokens(
            access_token=new_access,
            refresh_token=new_refresh,
            expires_at=int(now_fn()) + expires_in,
            scope=scope,
        )
        return str(new_access), None
    except (httpx.RequestError, OSError):
        return None, {
            "status": "offline",
            "message": "İnternet bağlantısı yok. Spotify oturumu yenilenemedi.",
        }
    finally:
        if own_client:
            http.close()


def get_valid_token(
    *,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
    force_refresh: bool = False,
) -> tuple[str | None, dict[str, Any] | None]:
    tokens = db.get_tokens()
    if not tokens:
        return None, {
            "status": "not_connected",
            "message": "Spotify bağlı değil. Spotify sekmesinden hesabınızı bağlayın.",
        }

    now = int(now_fn())
    if not force_refresh and int(tokens["expires_at"]) - now > 60:
        return str(tokens["access_token"]), None

    return _refresh_access_token(
        str(tokens["refresh_token"]),
        client=client,
        now_fn=now_fn,
    )


def _request(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
) -> tuple[httpx.Response | None, dict[str, Any] | None]:
    global _rate_limited_until
    now = now_fn()
    if now < _rate_limited_until:
        wait_s = max(1, int(math.ceil(_rate_limited_until - now)))
        return None, {
            "status": "rate_limited",
            "retry_after": wait_s,
            "message": f"Spotify hız sınırına ulaşıldı. {wait_s} sn sonra yeniden denenecek.",
        }

    token, err = get_valid_token(client=client, now_fn=now_fn)
    if err is not None or not token:
        return None, err

    own_client = client is None
    http = client or httpx.Client(timeout=10.0)
    url = path if path.startswith("http") else f"{SPOTIFY_API_BASE}{path}"
    try:
        resp = http.request(
            method,
            url,
            params=params,
            json=json_body,
            headers={"Authorization": f"Bearer {token}"},
        )
        if resp.status_code == 401:
            new_token, ref_err = get_valid_token(client=http, now_fn=now_fn, force_refresh=True)
            if ref_err is not None or not new_token:
                return None, ref_err
            resp = http.request(
                method,
                url,
                params=params,
                json=json_body,
                headers={"Authorization": f"Bearer {new_token}"},
            )
            if resp.status_code == 401:
                db.clear_tokens()
                return None, {
                    "status": "auth_expired",
                    "message": "Spotify erişimi geçersiz. Lütfen tekrar bağlanın.",
                }

        if resp.status_code == 429:
            raw_retry = resp.headers.get("Retry-After", "5")
            try:
                retry_s = max(1, int(math.ceil(float(raw_retry))))
            except ValueError:
                retry_s = 5
            _rate_limited_until = now_fn() + retry_s
            return None, {
                "status": "rate_limited",
                "retry_after": retry_s,
                "message": f"Spotify hız sınırına ulaşıldı. {retry_s} sn sonra yeniden denenecek.",
            }

        return resp, None
    except (httpx.RequestError, OSError):
        return None, {
            "status": "offline",
            "message": "İnternet bağlantısı yok. Spotify'a erişilemiyor.",
        }
    finally:
        if own_client:
            http.close()


def get_playback(
    *,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict[str, Any]:
    resp, err = _request("GET", "/me/player", client=client, now_fn=now_fn)
    if err is not None:
        return err
    assert resp is not None

    if resp.status_code == 204:
        return {
            "status": "nothing_playing",
            "message": "Spotify'da şu an çalan bir şarkı yok. Spotify uygulamasında bir şarkı başlatın.",
        }
    if resp.status_code == 404:
        return {
            "status": "no_device",
            "message": "Aktif Spotify cihazı bulunamadı. Spotify'ı açıp çalmayı başlatın.",
        }
    if resp.status_code != 200:
        return {
            "status": "nothing_playing",
            "message": "Spotify çalma durumu alınamadı.",
        }

    data = resp.json() or {}
    item = data.get("item")
    device = data.get("device")
    if not device:
        return {
            "status": "no_device",
            "message": "Aktif Spotify cihazı bulunamadı. Spotify'ı açın.",
        }
    if not item or item.get("type", "track") != "track":
        return {
            "status": "nothing_playing",
            "message": "Spotify'da şu an çalan bir müzik parçası yok.",
        }

    artists = ", ".join(a.get("name", "") for a in (item.get("artists") or []) if a.get("name"))
    images = (item.get("album") or {}).get("images") or []
    album_art = images[0]["url"] if images else ""

    return {
        "status": "ok",
        "is_playing": bool(data.get("is_playing", False)),
        "progress_ms": int(data.get("progress_ms") or 0),
        "device_name": str(device.get("name") or ""),
        "track": {
            "id": str(item.get("id") or ""),
            "title": str(item.get("name") or ""),
            "artist": artists,
            "album": str((item.get("album") or {}).get("name") or ""),
            "album_art": album_art,
            "duration_ms": int(item.get("duration_ms") or 0),
        },
    }


def get_devices(
    *,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict[str, Any]:
    resp, err = _request("GET", "/me/player/devices", client=client, now_fn=now_fn)
    if err is not None:
        return err
    assert resp is not None
    if resp.status_code != 200:
        return {"status": "error", "devices": [], "message": "Spotify cihazları alınamadı."}
    data = resp.json() or {}
    devices = [d for d in (data.get("devices") or []) if isinstance(d, dict) and d.get("id")]
    return {"status": "ok", "devices": devices}


def _pick_best_device(devices: list[dict[str, Any]]) -> dict[str, Any] | None:
    usable = [d for d in devices if not d.get("is_restricted") and d.get("id")]
    if not usable:
        return None
    for d in usable:
        if d.get("is_active"):
            return d
    for d in usable:
        if str(d.get("type") or "").lower() == "computer":
            return d
    return usable[0]


def _control(
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
    auto_select_device: bool = True,
) -> dict[str, Any]:
    resp, err = _request("PUT", path, params=params, json_body=json_body, client=client, now_fn=now_fn)
    if err is not None:
        return err
    assert resp is not None

    resolved_device_name = ""

    # If Spotify reports 404 (no active device), automatically find an open/idle Spotify device
    # (e.g. Spotify Desktop open on this PC) and retry targeting that device_id!
    if resp.status_code == 404 and auto_select_device and not (params and params.get("device_id")):
        dev_res = get_devices(client=client, now_fn=now_fn)
        best = _pick_best_device(dev_res.get("devices") or []) if dev_res.get("status") == "ok" else None
        if best:
            resolved_device_name = str(best.get("name") or "")
            retry_params = {**(params or {}), "device_id": str(best["id"])}
            resp2, err2 = _request(
                "PUT",
                path,
                params=retry_params,
                json_body=json_body,
                client=client,
                now_fn=now_fn,
            )
            if err2 is not None:
                return err2
            assert resp2 is not None
            resp = resp2

    if resp.status_code in (200, 202, 204):
        out: dict[str, Any] = {"status": "ok"}
        if resolved_device_name:
            out["device_name"] = resolved_device_name
        return out
    if resp.status_code == 403:
        err_reason = ""
        err_message = ""
        try:
            body = resp.json()
            if isinstance(body, dict) and isinstance(body.get("error"), dict):
                err_reason = str(body["error"].get("reason") or "").upper()
                err_message = str(body["error"].get("message") or "")
        except Exception:
            pass

        # Spotify returns 403 "Restriction violated" when calling pause on an already-paused
        # player or play on an already-playing player — this is NOT a non-Premium account error.
        if "restriction violated" in err_message.lower() and err_reason != "PREMIUM_REQUIRED":
            if path in ("/me/player/pause", "/me/player/play"):
                return {"status": "ok", "already": True}
            return {
                "status": "restricted",
                "message": "Spotify şu an bu komutu kabul etmedi. Şarkının aktif çaldığından emin olun.",
            }

        return {
            "status": "control_forbidden",
            "message": "Spotify hesabınız uzaktan oynatma kontrolünü desteklemiyor (Premium gerekir). Otomatik duraklatma kapatıldı.",
        }
    if resp.status_code == 404:
        return {
            "status": "no_device",
            "message": "Açık Spotify cihazı bulunamadı. Spotify uygulamasını açıp tekrar deneyin.",
        }
    return {
        "status": "error",
        "message": f"Spotify oynatma komutu yürütülemedi (HTTP {resp.status_code}).",
    }


def pause(*, client: httpx.Client | None = None, now_fn: Callable[[], float] = time.time) -> dict[str, Any]:
    return _control("/me/player/pause", client=client, now_fn=now_fn, auto_select_device=False)


def play(
    *,
    track_uri: str | None = None,
    context_uri: str | None = None,
    offset_uri: str | None = None,
    position_ms: int | None = None,
    device_id: str | None = None,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict[str, Any]:
    body: dict[str, Any] | None = None
    if context_uri:
        body = {"context_uri": context_uri}
        if offset_uri:
            body["offset"] = {"uri": offset_uri}
    elif track_uri:
        body = {"uris": [track_uri]}

    if position_ms is not None and position_ms >= 0:
        if body is None:
            body = {}
        body["position_ms"] = int(position_ms)

    params = {"device_id": device_id} if device_id else None
    res = _control("/me/player/play", params=params, json_body=body, client=client, now_fn=now_fn)

    # If playing via playlist context_uri failed (e.g. restricted/smart playlist) and we have a track URI,
    # fall back to playing the track URI directly!
    fallback_uri = offset_uri or track_uri
    if res.get("status") not in ("ok", "control_forbidden", "not_connected", "auth_expired", "offline") and context_uri and fallback_uri:
        fb_body: dict[str, Any] = {"uris": [fallback_uri]}
        if position_ms is not None and position_ms >= 0:
            fb_body["position_ms"] = int(position_ms)
        res = _control("/me/player/play", params=params, json_body=fb_body, client=client, now_fn=now_fn)
    return res


def seek(
    position_ms: int,
    *,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict[str, Any]:
    pos = max(0, int(position_ms))
    return _control("/me/player/seek", params={"position_ms": pos}, client=client, now_fn=now_fn)


def search_track(
    artist: str,
    title: str,
    *,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Search Spotify catalog for the best matching track by artist and title."""
    a = (artist or "").strip()
    t = (title or "").strip()
    if not a and not t:
        return {"status": "not_found", "message": "Şarkı adı veya sanatçı belirtilmedi."}

    queries: list[str] = []
    if a and t:
        queries.append(f"track:{t} artist:{a}")
        queries.append(f"{a} {t}")
    else:
        queries.append(t or a)

    for q in queries:
        resp, err = _request(
            "GET",
            "/search",
            params={"q": q, "type": "track", "limit": 5},
            client=client,
            now_fn=now_fn,
        )
        if err is not None:
            return err
        assert resp is not None
        if resp.status_code != 200:
            continue
        items = ((resp.json() or {}).get("tracks") or {}).get("items") or []
        if not items:
            continue
        item = items[0]
        artists = ", ".join(ar.get("name", "") for ar in (item.get("artists") or []) if ar.get("name"))
        album = item.get("album") or {}
        images = album.get("images") or []
        return {
            "status": "ok",
            "track": {
                "id": str(item.get("id") or ""),
                "uri": str(item.get("uri") or f"spotify:track:{item.get('id', '')}"),
                "title": str(item.get("name") or t),
                "artist": artists or a,
                "album": str(album.get("name") or ""),
                "album_art": images[0]["url"] if images else "",
                "duration_ms": int(item.get("duration_ms") or 0),
            },
        }

    return {"status": "not_found", "message": f"Spotify'da \"{a} - {t}\" parçası bulunamadı."}


def play_by_search(
    artist: str,
    title: str,
    *,
    spotify_track_id: str = "",
    position_ms: int | None = None,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Find a song on Spotify (or use its known track ID) and start playing it on an available device."""
    track_info: dict[str, Any] | None = None
    track_uri = ""
    tid = (spotify_track_id or "").strip()
    if tid:
        track_uri = tid if tid.startswith("spotify:track:") else f"spotify:track:{tid}"
        clean_id = track_uri.split(":")[-1]
        track_info = {
            "id": clean_id,
            "uri": track_uri,
            "title": title,
            "artist": artist,
            "album": "",
            "album_art": "",
            "duration_ms": 0,
        }
    else:
        found = search_track(artist, title, client=client, now_fn=now_fn)
        if found.get("status") != "ok":
            return found
        track_info = found["track"]
        track_uri = track_info["uri"]

    res = play(track_uri=track_uri, position_ms=position_ms, client=client, now_fn=now_fn)
    if res.get("status") != "ok":
        return res
    return {
        "status": "ok",
        "device_name": res.get("device_name", ""),
        "track": track_info,
    }


def get_current_user(
    *,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict[str, Any]:
    resp, err = _request("GET", "/me", client=client, now_fn=now_fn)
    if err is not None:
        return err
    assert resp is not None
    if resp.status_code != 200:
        return {"status": "auth_expired", "message": "Spotify kullanıcı profili alınamadı."}
    data = resp.json() or {}
    images = data.get("images") or []
    return {
        "status": "ok",
        "id": str(data.get("id") or ""),
        "display_name": str(data.get("display_name") or data.get("id") or "Spotify Kullanıcısı"),
        "avatar_url": images[0]["url"] if images else "",
        "product": str(data.get("product") or ""),
    }


def get_user_playlists(
    *,
    limit: int = 50,
    max_pages: int = 4,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict[str, Any]:
    playlists: list[dict[str, Any]] = []
    next_url: str | None = "/me/playlists"
    params: dict[str, Any] | None = {"limit": max(1, min(50, limit))}
    pages = 0

    while next_url and pages < max_pages:
        resp, err = _request("GET", next_url, params=params, client=client, now_fn=now_fn)
        if err is not None:
            return err
        assert resp is not None
        if resp.status_code == 403:
            return {
                "status": "scope_missing",
                "message": "Çalma listelerini okumak için Spotify'a yeniden bağlanarak liste iznini onaylayın.",
            }
        if resp.status_code != 200:
            return {"status": "error", "message": "Spotify çalma listeleri alınamadı."}

        data = resp.json() or {}
        for item in data.get("items") or []:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            images = item.get("images") or []
            owner = item.get("owner") or {}
            tracks_info = item.get("items") or item.get("tracks") or {}
            playlists.append(
                {
                    "id": str(item["id"]),
                    "name": str(item.get("name") or "Adsız Liste"),
                    "description": str(item.get("description") or ""),
                    "owner_name": str(owner.get("display_name") or owner.get("id") or ""),
                    "image_url": images[0]["url"] if images else "",
                    "snapshot_id": str(item.get("snapshot_id") or ""),
                    "track_count": int(tracks_info.get("total") or 0),
                    "spotify_url": str((item.get("external_urls") or {}).get("spotify") or ""),
                }
            )
        next_url = data.get("next")
        params = None
        pages += 1

    return {"status": "ok", "playlists": playlists}


def _parse_spotify_track_item(entry: dict[str, Any], position: int) -> dict[str, Any] | None:
    if entry.get("is_local"):
        return None
    track = entry.get("item") or entry.get("track")
    if not isinstance(track, dict):
        return None
    if track.get("is_local") or (track.get("type") and track.get("type") != "track"):
        return None
    tid = str(track.get("id") or "")
    title = str(track.get("name") or "").strip()
    if not tid or not title:
        return None
    artists = ", ".join(a.get("name", "") for a in (track.get("artists") or []) if a.get("name"))
    album = track.get("album") or {}
    images = album.get("images") or []
    return {
        "track_id": tid,
        "position": position,
        "title": title,
        "artist": artists or "Unknown Artist",
        "album": str(album.get("name") or ""),
        "album_art": images[0]["url"] if images else "",
        "duration_ms": int(track.get("duration_ms") or 0),
        "spotify_uri": str(track.get("uri") or f"spotify:track:{tid}"),
        "added_at": str(entry.get("added_at") or ""),
    }


def get_playlist_tracks(
    playlist_id: str,
    *,
    limit: int = 100,
    max_pages: int = 5,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict[str, Any]:
    tracks: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    next_url: str | None = f"/playlists/{playlist_id}/items"
    params: dict[str, Any] | None = {"limit": max(1, min(100, limit))}
    pages = 0

    while next_url and pages < max_pages:
        resp, err = _request("GET", next_url, params=params, client=client, now_fn=now_fn)
        if err is not None:
            return err
        assert resp is not None
        if pages == 0 and resp.status_code == 404 and next_url.endswith("/items"):
            next_url = f"/playlists/{playlist_id}/tracks"
            resp, err = _request("GET", next_url, params=params, client=client, now_fn=now_fn)
            if err is not None:
                return err
            assert resp is not None
        if resp.status_code != 200:
            return {"status": "error", "message": "Çalma listesi şarkıları alınamadı."}

        data = resp.json() or {}
        for item in data.get("items") or []:
            if not isinstance(item, dict):
                continue
            parsed = _parse_spotify_track_item(item, len(tracks))
            if parsed and parsed["track_id"] not in seen_ids:
                seen_ids.add(parsed["track_id"])
                tracks.append(parsed)
        next_url = data.get("next")
        params = None
        pages += 1

    return {"status": "ok", "tracks": tracks}


def get_saved_tracks(
    *,
    limit: int = 50,
    max_pages: int = 4,
    client: httpx.Client | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict[str, Any]:
    tracks: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    next_url: str | None = "/me/tracks"
    params: dict[str, Any] | None = {"limit": max(1, min(50, limit))}
    pages = 0

    while next_url and pages < max_pages:
        resp, err = _request("GET", next_url, params=params, client=client, now_fn=now_fn)
        if err is not None:
            return err
        assert resp is not None
        if resp.status_code in (403, 404):
            return {"status": "scope_missing", "tracks": []}
        if resp.status_code != 200:
            return {"status": "error", "tracks": []}

        data = resp.json() or {}
        for item in data.get("items") or []:
            if not isinstance(item, dict):
                continue
            parsed = _parse_spotify_track_item(item, len(tracks))
            if parsed and parsed["track_id"] not in seen_ids:
                seen_ids.add(parsed["track_id"])
                tracks.append(parsed)
        next_url = data.get("next")
        params = None
        pages += 1

    return {"status": "ok", "tracks": tracks}
