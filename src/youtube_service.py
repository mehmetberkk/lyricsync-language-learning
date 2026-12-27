"""YouTube URL parsing, oEmbed metadata, search, and curated multi-language song library."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from src import db, lrc_service

YOUTUBE_OEMBED_URL = "https://www.youtube.com/oembed"
YOUTUBE_SEARCH_URL = "https://www.youtube.com/results"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_NOISE_PATTERNS = [
    re.compile(
        r"\s*[\(\[](?:official\s*)?(?:music\s*)?(?:video|audio|lyric(?:s)?(?:\s*video)?|"
        r"hd|hq|4k|visualizer|live|remastered(?:\s*\d{4})?|full\s*song|mv|clip\s*officiel|"
        r"video\s*oficial|letra|sub\s*español|türkçe\s*çeviri)[^\)\]]*[\)\]]",
        re.IGNORECASE,
    ),
    re.compile(r"\s*\|\s*(?:official|lyrics?|music\s*video).*$", re.IGNORECASE),
    re.compile(r"\s*-\s*topic$", re.IGNORECASE),
]

SUPPORTED_LANGUAGES: list[dict[str, str]] = [
    {"code": "en", "name": "English", "native": "English", "flag": "EN"},
    {"code": "es", "name": "Spanish", "native": "Español", "flag": "ES"},
    {"code": "fr", "name": "French", "native": "Français", "flag": "FR"},
    {"code": "de", "name": "German", "native": "Deutsch", "flag": "DE"},
    {"code": "it", "name": "Italian", "native": "Italiano", "flag": "IT"},
    {"code": "pt", "name": "Portuguese", "native": "Português", "flag": "PT"},
    {"code": "tr", "name": "Turkish", "native": "Türkçe", "flag": "TR"},
    {"code": "ja", "name": "Japanese", "native": "日本語", "flag": "JA"},
    {"code": "ko", "name": "Korean", "native": "한국어", "flag": "KO"},
    {"code": "nl", "name": "Dutch", "native": "Nederlands", "flag": "NL"},
]

# Curated LyricsTraining-style starter library across languages.
# Songs without pre-embedded LRC automatically fetch synced lyrics from LRCLIB on first play.
CURATED_SONGS: list[dict[str, Any]] = [
    {
        "youtube_id": "fJ9rUzIMcZQ",
        "title": "Bohemian Rhapsody",
        "artist": "Queen",
        "language": "en",
        "genre": "Rock",
        "duration_ms": 355000,
    },
    {
        "youtube_id": "JGwWNGJdvx8",
        "title": "Shape of You",
        "artist": "Ed Sheeran",
        "language": "en",
        "genre": "Pop",
        "duration_ms": 234000,
    },
    {
        "youtube_id": "4NRXx6U8ABQ",
        "title": "Blinding Lights",
        "artist": "The Weeknd",
        "language": "en",
        "genre": "Synthpop",
        "duration_ms": 200000,
    },
    {
        "youtube_id": "rYEDA3JcQqw",
        "title": "Rolling in the Deep",
        "artist": "Adele",
        "language": "en",
        "genre": "Soul",
        "duration_ms": 228000,
    },
    {
        "youtube_id": "dvgZkm1xWPE",
        "title": "Viva La Vida",
        "artist": "Coldplay",
        "language": "en",
        "genre": "Alternative",
        "duration_ms": 242000,
    },
    {
        "youtube_id": "YkgkThdzX-8",
        "title": "Imagine",
        "artist": "John Lennon",
        "language": "en",
        "genre": "Classic",
        "duration_ms": 183000,
    },
    {
        "youtube_id": "DyDfgMOUjCI",
        "title": "bad guy",
        "artist": "Billie Eilish",
        "language": "en",
        "genre": "Pop",
        "duration_ms": 194000,
    },
    {
        "youtube_id": "kJQP7kiw5Fk",
        "title": "Despacito",
        "artist": "Luis Fonsi",
        "language": "es",
        "genre": "Latin",
        "duration_ms": 229000,
    },
    {
        "youtube_id": "NUsoVlDFqZg",
        "title": "Bailando",
        "artist": "Enrique Iglesias",
        "language": "es",
        "genre": "Latin",
        "duration_ms": 243000,
    },
    {
        "youtube_id": "TmKh7lAwnBI",
        "title": "DAKITI",
        "artist": "Bad Bunny",
        "language": "es",
        "genre": "Reggaeton",
        "duration_ms": 205000,
    },
    {
        "youtube_id": "K5KAc5CoCuk",
        "title": "Dernière Danse",
        "artist": "Indila",
        "language": "fr",
        "genre": "Pop",
        "duration_ms": 213000,
    },
    {
        "youtube_id": "oiKj0Z_Xnjc",
        "title": "Papaoutai",
        "artist": "Stromae",
        "language": "fr",
        "genre": "Electronic",
        "duration_ms": 232000,
    },
    {
        "youtube_id": "F4tHL8reNCs",
        "title": "Je veux",
        "artist": "Zaz",
        "language": "fr",
        "genre": "Chanson",
        "duration_ms": 216000,
    },
    {
        "youtube_id": "Fpu5a0Bl8eY",
        "title": "99 Luftballons",
        "artist": "Nena",
        "language": "de",
        "genre": "Pop",
        "duration_ms": 235000,
    },
    {
        "youtube_id": "W3q8Od5qJio",
        "title": "Du Hast",
        "artist": "Rammstein",
        "language": "de",
        "genre": "Rock",
        "duration_ms": 235000,
    },
    {
        "youtube_id": "1-xGerv5FOk",
        "title": "Faded",
        "artist": "Alan Walker",
        "language": "en",
        "genre": "Electronic",
        "duration_ms": 212000,
    },
    {
        "youtube_id": "22lISUXgSUw",
        "title": "Soldi",
        "artist": "Mahmood",
        "language": "it",
        "genre": "Pop",
        "duration_ms": 201000,
    },
    {
        "youtube_id": "6fVE8kSM43I",
        "title": "Yolla",
        "artist": "Tarkan",
        "language": "tr",
        "genre": "Pop",
        "duration_ms": 244000,
    },
]

# Old curated IDs that became unavailable/unplayable on YouTube -> working embeddable replacements
BROKEN_CURATED_ID_MAP: dict[str, str] = {
    "Lur-SGl3uw8": "Fpu5a0Bl8eY",
    "B4-L2nfGcuE": "22lISUXgSUw",
}

_EMBEDDED_PLAYER_RE = re.compile(r'"embedded_player_response"\s*:\s*"((?:\\.|[^"\\])*)"')
_LOCAL_EMBED_REFERER = "http://localhost:8888/"


def thumbnail_for(video_id: str) -> str:
    return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"


def extract_youtube_id(url_or_id: str) -> str | None:
    raw = (url_or_id or "").strip()
    if not raw:
        return None
    if _ID_RE.match(raw):
        return raw

    if not re.match(r"^https?://", raw, re.IGNORECASE):
        if "youtu" in raw.lower():
            raw = "https://" + raw
        else:
            return None

    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m."):
        host = host[2:]

    if host == "youtu.be":
        seg = parsed.path.strip("/").split("/")[0]
        return seg if _ID_RE.match(seg) else None

    if host in ("youtube.com", "music.youtube.com", "youtube-nocookie.com"):
        qs = parse_qs(parsed.query)
        if "v" in qs and qs["v"]:
            cand = qs["v"][0]
            if _ID_RE.match(cand):
                return cand
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] in ("embed", "shorts", "live", "v"):
            cand = parts[1]
            if _ID_RE.match(cand):
                return cand
    return None


def _clean_text(text: str) -> str:
    out = (text or "").strip()
    for pat in _NOISE_PATTERNS:
        out = pat.sub("", out)
    out = re.sub(r"\s{2,}", " ", out).strip(" -–—|")
    return out


def parse_artist_title(raw_title: str, channel_name: str = "") -> tuple[str, str]:
    cleaned_title = _clean_text(raw_title)
    cleaned_channel = _clean_text(channel_name)
    cleaned_channel = re.sub(r"vevo$", "", cleaned_channel, flags=re.IGNORECASE).strip()

    for sep in (" - ", " – ", " — ", " | "):
        if sep in cleaned_title:
            left, right = cleaned_title.split(sep, 1)
            left = _clean_text(left)
            right = _clean_text(right)
            if left and right:
                return left, right

    return cleaned_channel or "Unknown Artist", cleaned_title or raw_title.strip()


def parse_duration_text(text: str) -> int:
    """Convert '3:45' or '1:02:10' into milliseconds."""
    parts = [p for p in (text or "").strip().split(":") if p.isdigit()]
    if not parts:
        return 0
    total_s = 0
    for p in parts:
        total_s = total_s * 60 + int(p)
    return total_s * 1000


def fetch_oembed(video_id: str, *, client: httpx.Client | None = None) -> dict[str, Any]:
    own_client = client is None
    http = client or httpx.Client(timeout=10.0, headers={"User-Agent": BROWSER_UA})
    try:
        resp = http.get(
            YOUTUBE_OEMBED_URL,
            params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
        )
        if resp.status_code != 200:
            return {
                "status": "not_found",
                "message": "YouTube videosu bulunamadı veya erişilemiyor.",
            }
        data = resp.json()
        raw_title = str(data.get("title") or "")
        author = str(data.get("author_name") or "")
        artist, title = parse_artist_title(raw_title, author)
        return {
            "status": "ok",
            "youtube_id": video_id,
            "raw_title": raw_title,
            "channel": author,
            "artist": artist,
            "title": title,
            "thumbnail_url": str(data.get("thumbnail_url") or thumbnail_for(video_id)),
        }
    except (httpx.RequestError, OSError):
        return {
            "status": "offline",
            "message": "İnternet bağlantısı yok. YouTube bilgisi alınamadı.",
        }
    finally:
        if own_client:
            http.close()


def _extract_yt_initial_data(html: str) -> dict[str, Any] | None:
    markers = ("var ytInitialData = ", "window[\"ytInitialData\"] = ", "ytInitialData = ")
    for marker in markers:
        idx = html.find(marker)
        if idx == -1:
            continue
        start = idx + len(marker)
        # Walk JSON braces safely
        depth = 0
        in_str = False
        escape = False
        end = -1
        for pos in range(start, len(html)):
            ch = html[pos]
            if in_str:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        end = pos + 1
                        break
        if end > start:
            try:
                return json.loads(html[start:end])
            except json.JSONDecodeError:
                continue
    return None


def _walk_video_renderers(node: Any, out: list[dict[str, Any]], limit: int) -> None:
    if len(out) >= limit:
        return
    if isinstance(node, dict):
        vr = node.get("videoRenderer")
        if isinstance(vr, dict) and vr.get("videoId"):
            vid = str(vr["videoId"])
            title_runs = (vr.get("title") or {}).get("runs") or []
            raw_title = "".join(r.get("text", "") for r in title_runs) or str(
                (vr.get("title") or {}).get("simpleText") or ""
            )
            owner_runs = (vr.get("ownerText") or {}).get("runs") or []
            channel = "".join(r.get("text", "") for r in owner_runs)
            dur_text = str((vr.get("lengthText") or {}).get("simpleText") or "")
            views_text = str((vr.get("shortViewCountText") or {}).get("simpleText") or "")
            if dur_text:  # Skip livestreams with no duration
                artist, title = parse_artist_title(raw_title, channel)
                out.append(
                    {
                        "youtube_id": vid,
                        "raw_title": raw_title,
                        "artist": artist,
                        "title": title,
                        "channel": channel,
                        "duration_text": dur_text,
                        "duration_ms": parse_duration_text(dur_text),
                        "views_text": views_text,
                        "thumbnail_url": thumbnail_for(vid),
                    }
                )
            return
        for val in node.values():
            _walk_video_renderers(val, out, limit)
    elif isinstance(node, list):
        for item in node:
            _walk_video_renderers(item, out, limit)


def search_youtube(
    query: str,
    *,
    limit: int = 12,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    q = (query or "").strip()
    if not q:
        return {"status": "ok", "results": []}

    own_client = client is None
    http = client or httpx.Client(
        timeout=10.0,
        headers={
            "User-Agent": BROWSER_UA,
            "Accept-Language": "en-US,en;q=0.9",
        },
        follow_redirects=True,
    )
    try:
        resp = http.get(YOUTUBE_SEARCH_URL, params={"search_query": q})
        if resp.status_code != 200:
            return {"status": "offline", "results": [], "message": "YouTube araması şu an yanıt vermiyor."}
        data = _extract_yt_initial_data(resp.text)
        if not data:
            return {"status": "ok", "results": []}
        results: list[dict[str, Any]] = []
        _walk_video_renderers(data, results, limit=max(1, min(25, limit)))
        return {"status": "ok", "results": results}
    except (httpx.RequestError, OSError):
        return {
            "status": "offline",
            "results": [],
            "message": "İnternet bağlantısı yok. YouTube araması yapılamadı.",
        }
    finally:
        if own_client:
            http.close()


def check_embeddable(
    video_id: str,
    *,
    referer: str = _LOCAL_EMBED_REFERER,
    client: httpx.Client | None = None,
) -> bool:
    """Return True if YouTube allows embedded playback of `video_id` from a localhost origin."""
    vid = extract_youtube_id(video_id)
    if not vid:
        return False

    own_client = client is None
    http = client or httpx.Client(
        timeout=8.0,
        headers={
            "User-Agent": BROWSER_UA,
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": referer,
        },
        follow_redirects=True,
    )
    try:
        resp = http.get(
            f"https://www.youtube.com/embed/{vid}",
            headers={"Referer": referer},
        )
        if resp.status_code != 200:
            return False
        m = _EMBEDDED_PLAYER_RE.search(resp.text)
        if not m:
            # Page layout changed or consent wall — don't falsely reject
            return True
        raw_json = json.loads('"' + m.group(1) + '"')
        data = json.loads(raw_json)
        ps = data.get("previewPlayabilityStatus") or {}
        status = str(ps.get("status") or "").upper()
        if status and status != "OK":
            return False
        if ps.get("playableInEmbed") is False:
            return False
        return True
    except (httpx.RequestError, OSError, json.JSONDecodeError, ValueError):
        return True
    finally:
        if own_client:
            http.close()


def find_embeddable_alternative(
    artist: str,
    title: str,
    *,
    exclude_ids: list[str] | tuple[str, ...] | set[str] = (),
    limit: int = 8,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Search YouTube for a verified embeddable alternative video for a song."""
    clean_artist = (artist or "").strip()
    clean_title = (title or "").strip()
    base = f"{clean_artist} {clean_title}".strip()
    if not base:
        return {"status": "not_found", "message": "Şarkı adı veya sanatçı bilgisi eksik."}

    excluded = {eid.strip() for eid in exclude_ids if eid and eid.strip()}
    queries = [f"{base} lyrics", f"{base} official audio"]

    own_client = client is None
    http = client or httpx.Client(
        timeout=10.0,
        headers={
            "User-Agent": BROWSER_UA,
            "Accept-Language": "en-US,en;q=0.9",
        },
        follow_redirects=True,
    )
    try:
        seen_candidates: set[str] = set(excluded)
        fallback_candidate: dict[str, Any] | None = None
        for q in queries:
            res = search_youtube(q, limit=limit, client=http)
            if res.get("status") == "offline":
                return res
            for item in res.get("results") or []:
                vid = str(item.get("youtube_id") or "")
                if not vid or vid in seen_candidates:
                    continue
                seen_candidates.add(vid)
                if fallback_candidate is None:
                    fallback_candidate = item
                if check_embeddable(vid, client=http):
                    return {"status": "ok", "video": item, "verified_embeddable": True}

        if fallback_candidate is not None:
            return {
                "status": "not_found",
                "message": "Gömülü oynatmaya açık alternatif YouTube videosu bulunamadı.",
            }
        return {
            "status": "not_found",
            "message": "Alternatif YouTube videosu bulunamadı.",
        }
    finally:
        if own_client:
            http.close()


def resolve_youtube_video(
    url_or_id: str,
    *,
    artist_override: str = "",
    title_override: str = "",
    duration_ms: int = 0,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Resolve a YouTube URL or ID to track metadata + synced lyrics (local exercise or LRCLIB)."""
    video_id = extract_youtube_id(url_or_id)
    if not video_id:
        return {"status": "invalid_url", "message": "Geçerli bir YouTube bağlantısı veya video kimliği girin."}

    existing = db.get_exercise_by_youtube_id(video_id)
    if existing and (existing.get("synced_lrc") or "").strip():
        parsed = lrc_service.parse_lrc(existing["synced_lrc"])
        if parsed:
            dur = duration_ms or int(existing.get("duration_ms") or 0)
            return {
                "status": "ok",
                "youtube_id": video_id,
                "exercise_id": existing["id"],
                "artist": artist_override or existing["artist"],
                "title": title_override or existing["title"],
                "language": existing.get("language", "en"),
                "genre": existing.get("genre", "Pop"),
                "duration_ms": dur,
                "thumbnail_url": existing.get("thumbnail_url") or thumbnail_for(video_id),
                "lyrics_status": "ok",
                "lines": lrc_service.build_lines(parsed, dur),
                "synced_lrc": existing["synced_lrc"],
            }

    artist = (artist_override or (existing["artist"] if existing else "")).strip()
    title = (title_override or (existing["title"] if existing else "")).strip()
    thumb = (existing.get("thumbnail_url") if existing else "") or thumbnail_for(video_id)
    language = existing.get("language", "en") if existing else "en"
    dur = duration_ms or (int(existing.get("duration_ms") or 0) if existing else 0)

    if not artist or not title:
        meta = fetch_oembed(video_id, client=client)
        if meta.get("status") != "ok":
            return meta
        artist = artist or meta["artist"]
        title = title or meta["title"]
        thumb = meta["thumbnail_url"]

    lyr = lrc_service.get_lyrics(
        artist,
        title,
        dur,
        client=client,
        fallback_search=True,
    )

    # Persist discovered LRC onto curated exercise so subsequent loads are instant & offline
    if existing and lyr.get("status") == "ok" and lyr.get("synced_lrc"):
        db.update_exercise(int(existing["id"]), synced_lrc=lyr["synced_lrc"])

    return {
        "status": "ok",
        "youtube_id": video_id,
        "exercise_id": existing["id"] if existing else None,
        "artist": artist,
        "title": title,
        "language": language,
        "genre": existing.get("genre", "Pop") if existing else "Pop",
        "duration_ms": dur,
        "thumbnail_url": thumb,
        "lyrics_status": lyr.get("status", "no_lyrics"),
        "lyrics_message": lyr.get("message"),
        "lines": lyr.get("lines") or [],
        "synced_lrc": lyr.get("synced_lrc") or "",
        "plain_lyrics": lyr.get("plain_lyrics") or "",
    }
