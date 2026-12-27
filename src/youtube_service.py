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
        r"hd|hq|4k|visualizer|live(?:\s+at\s+[^\)\]]+)?|remastered(?:\s*\d{4})?|full\s*song|"
        r"mv|clip\s*officiel|video\s*oficial|letra|sub\s*español|türkçe\s*çeviri|"
        r"tr\s*çeviri|altyazılı|explicit|clean|dirty|edited|radio\s*edit|from\s+[^\)\]]+|"
        r"soundtrack)[^\)\]]*[\)\]]",
        re.IGNORECASE,
    ),
    re.compile(
        r"\s*\|\s*(?:official|lyrics?|lyric\s*video|music\s*video|audio|hd|hq|4k|"
        r"türkçe\s*çeviri|tr\s*çeviri|çeviri|altyazılı|sub\s*español|letra|live).*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"\s+(?:official\s+(?:music\s+)?(?:video|audio|lyric\s+video)|lyrics?\s+video|lyrics?)\s*$",
        re.IGNORECASE,
    ),
    re.compile(r"\s*-\s*topic$", re.IGNORECASE),
]

_STUDIO_HINT_RE = re.compile(
    r"\b(?:official\s+audio|official\s+lyric(?:s)?\s+video|audio\s+only|provided\s+to\s+youtube)\b|"
    r"\(\s*audio\s*\)|\[\s*audio\s*\]|-\s*topic$",
    re.IGNORECASE,
)
_LYRICS_HINT_RE = re.compile(
    r"\b(?:lyrics?|lyric\s+video|letra|paroles|songtext|testo|sözleri)\b",
    re.IGNORECASE,
)
_MUSIC_VIDEO_HINT_RE = re.compile(
    r"\b(?:official\s+(?:music\s+)?video|music\s+video|clip\s+officiel|video\s+oficial|m/v|mv)\b",
    re.IGNORECASE,
)
_VARIANT_HINT_RE = re.compile(
    r"\b(?:live|acoustic|cover|remix|slowed|reverb|sped\s*up|nightcore|karaoke|instrumental|"
    r"reaction|interview|tutorial|lesson|piano\s+version|guitar\s+cover|drum\s+cover|bass\s+cover|"
    r"mashup|parody|1\s*hour|loop|glastonbury|coachella|tiny\s+desk|jools\s+holland|jimmy\s+fallon|"
    r"howard\s+stern|like\s+a\s+version|unplugged|mtv|session|concert|tour|festival|agt)\b",
    re.IGNORECASE,
)
_LENGTH_SECONDS_RE = re.compile(r'"lengthSeconds"\s*:\s*"(\d+)"')
_CHANNEL_SUFFIX_RE = re.compile(r"\b(?:vevo|official|music|records|topic|channel)\b", re.IGNORECASE)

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
        "youtube_id": "_dK2tDK9grQ",
        "title": "Shape of You",
        "artist": "Ed Sheeran",
        "language": "en",
        "genre": "Pop",
        "duration_ms": 235000,
    },
    {
        "youtube_id": "XwxLwG2_Sxk",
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
        "youtube_id": "dT4hLudO-is",
        "title": "Imagine",
        "artist": "John Lennon",
        "language": "en",
        "genre": "Classic",
        "duration_ms": 184000,
    },
    {
        "youtube_id": "4-TbQnONe_w",
        "title": "bad guy",
        "artist": "Billie Eilish",
        "language": "en",
        "genre": "Pop",
        "duration_ms": 195000,
    },
    {
        "youtube_id": "2bHBUs-k3ac",
        "title": "Despacito",
        "artist": "Luis Fonsi",
        "language": "es",
        "genre": "Latin",
        "duration_ms": 229000,
    },
    {
        "youtube_id": "5Q7PIOEmB9w",
        "title": "Bailando",
        "artist": "Enrique Iglesias",
        "language": "es",
        "genre": "Latin",
        "duration_ms": 242000,
    },
    {
        "youtube_id": "30YlLGeUReY",
        "title": "DAKITI",
        "artist": "Bad Bunny",
        "language": "es",
        "genre": "Reggaeton",
        "duration_ms": 206000,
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
        "youtube_id": "0TFNGRYMz1U",
        "title": "Je veux",
        "artist": "Zaz",
        "language": "fr",
        "genre": "Chanson",
        "duration_ms": 217000,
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
        "youtube_id": "60ItHLz5WEA",
        "title": "Faded",
        "artist": "Alan Walker",
        "language": "en",
        "genre": "Electronic",
        "duration_ms": 213000,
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
        "youtube_id": "_GOZDXq7I-I",
        "title": "Yolla",
        "artist": "Tarkan",
        "language": "tr",
        "genre": "Pop",
        "duration_ms": 286000,
    },
]

# Old curated IDs that became unavailable or had major music-video intro/length sync mismatches -> studio-synced replacements
BROKEN_CURATED_ID_MAP: dict[str, str] = {
    "Lur-SGl3uw8": "Fpu5a0Bl8eY",
    "B4-L2nfGcuE": "22lISUXgSUw",
    "JGwWNGJdvx8": "_dK2tDK9grQ",
    "4NRXx6U8ABQ": "XwxLwG2_Sxk",
    "YkgkThdzX-8": "dT4hLudO-is",
    "DyDfgMOUjCI": "4-TbQnONe_w",
    "kJQP7kiw5Fk": "2bHBUs-k3ac",
    "NUsoVlDFqZg": "5Q7PIOEmB9w",
    "TmKh7lAwnBI": "30YlLGeUReY",
    "F4tHL8reNCs": "0TFNGRYMz1U",
    "1-xGerv5FOk": "60ItHLz5WEA",
    "6fVE8kSM43I": "_GOZDXq7I-I",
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
    out = re.sub(r"\s{2,}", " ", out).strip(" -–—|/")
    if len(out) >= 2 and (
        (out[0] == '"' and out[-1] == '"')
        or (out[0] == "'" and out[-1] == "'")
        or (out[0] == "‘" and out[-1] == "’")
        or (out[0] == "“" and out[-1] == "”")
    ):
        out = out[1:-1].strip()
    return out


def _norm_compare(text: str) -> str:
    cleaned = _CHANNEL_SUFFIX_RE.sub("", (text or "").lower())
    return re.sub(r"[^a-z0-9]+", "", cleaned)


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
                ch_norm = _norm_compare(cleaned_channel)
                left_norm = _norm_compare(left)
                right_norm = _norm_compare(right)
                # Detect reversed "Title - Artist" format when channel matches right side
                # (e.g. "The Emptiness Machine (Official Music Video) - Linkin Park" on channel "Linkin Park")
                if (
                    ch_norm
                    and len(ch_norm) >= 3
                    and right_norm
                    and (right_norm == ch_norm or ch_norm in right_norm or right_norm in ch_norm)
                    and not (left_norm and (left_norm == ch_norm or ch_norm in left_norm or left_norm in ch_norm))
                ):
                    return right, left
                return left, right

    return cleaned_channel or "Unknown Artist", cleaned_title or raw_title.strip()


def classify_video_sync(raw_title: str, channel: str = "", duration_ms: int = 0) -> tuple[str, str]:
    """Classify how well a YouTube video is expected to align with studio LRC timestamps."""
    combined = f"{raw_title or ''} {channel or ''}"
    if _VARIANT_HINT_RE.search(raw_title or "") or _VARIANT_HINT_RE.search(channel or ""):
        return "variant", "Canlı / Varyasyon"
    if duration_ms and (duration_ms < 45000 or duration_ms > 900000):
        return "variant", "Kısa / Uzun Klip"
    if _STUDIO_HINT_RE.search(combined):
        return "studio", "Stüdyo / Senkron"
    if _LYRICS_HINT_RE.search(raw_title or ""):
        return "studio", "Sözlü / Senkron"
    if _MUSIC_VIDEO_HINT_RE.search(raw_title or ""):
        return "video", "Klip (intro olabilir)"
    return "standard", ""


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


def _extract_length_text(vr: dict[str, Any]) -> str:
    lt = vr.get("lengthText") or {}
    if isinstance(lt, dict):
        if lt.get("simpleText"):
            return str(lt["simpleText"])
        runs = lt.get("runs") or []
        if runs:
            txt = "".join(str(r.get("text") or "") for r in runs).strip()
            if txt:
                return txt
    return ""


def _walk_video_renderers(
    node: Any,
    out: list[dict[str, Any]],
    limit: int,
    seen: set[str] | None = None,
) -> None:
    if len(out) >= limit:
        return
    if seen is None:
        seen = set()
    if isinstance(node, dict):
        # Skip unrelated recommendation/shorts shelves inside YouTube search pages
        if "reelShelfRenderer" in node or "horizontalCardListRenderer" in node:
            return
        vr = node.get("videoRenderer")
        if isinstance(vr, dict) and vr.get("videoId"):
            vid = str(vr["videoId"])
            if vid in seen:
                return
            title_runs = (vr.get("title") or {}).get("runs") or []
            raw_title = "".join(r.get("text", "") for r in title_runs) or str(
                (vr.get("title") or {}).get("simpleText") or ""
            )
            owner_runs = (vr.get("ownerText") or {}).get("runs") or []
            channel = "".join(r.get("text", "") for r in owner_runs)
            dur_text = _extract_length_text(vr)
            views_text = str((vr.get("shortViewCountText") or {}).get("simpleText") or "")
            if dur_text:  # Skip livestreams with no duration
                seen.add(vid)
                dur_ms = parse_duration_text(dur_text)
                artist, title = parse_artist_title(raw_title, channel)
                sync_tier, sync_label = classify_video_sync(raw_title, channel, dur_ms)
                out.append(
                    {
                        "youtube_id": vid,
                        "raw_title": raw_title,
                        "artist": artist,
                        "title": title,
                        "channel": channel,
                        "duration_text": dur_text,
                        "duration_ms": dur_ms,
                        "views_text": views_text,
                        "thumbnail_url": thumbnail_for(vid),
                        "sync_tier": sync_tier,
                        "sync_label": sync_label,
                    }
                )
            return
        for key, val in node.items():
            if key in ("shelfRenderer", "reelShelfRenderer", "secondaryResults"):
                continue
            _walk_video_renderers(val, out, limit, seen)
    elif isinstance(node, list):
        for item in node:
            _walk_video_renderers(item, out, limit, seen)


def _extract_primary_search_nodes(data: dict[str, Any]) -> Any:
    try:
        sections = (
            data["contents"]["twoColumnSearchResultsRenderer"]["primaryContents"]
            ["sectionListRenderer"]["contents"]
        )
        if isinstance(sections, list) and sections:
            item_sections = [s["itemSectionRenderer"] for s in sections if isinstance(s, dict) and "itemSectionRenderer" in s]
            if item_sections:
                return item_sections
    except (KeyError, TypeError):
        pass
    return data


def _score_search_candidate(
    item: dict[str, Any],
    orig_rank: int,
    *,
    query: str = "",
    artist: str = "",
    title: str = "",
    target_duration_ms: int = 0,
    prefer_studio: bool = True,
) -> float:
    """Higher score is better for lyric-sync playback."""
    score = max(0.0, 20.0 - orig_rank * 1.4)
    q_wants_variant = bool(_VARIANT_HINT_RE.search(query or ""))
    tier = str(item.get("sync_tier") or "standard")
    dur_ms = int(item.get("duration_ms") or 0)

    if prefer_studio:
        if tier == "studio":
            score += 18.0
        elif tier == "standard":
            score += 6.0
        elif tier == "video":
            score += 1.0
        elif tier == "variant" and not q_wants_variant:
            score -= 26.0

    # Text relevance bonus when artist/title are known
    raw_norm = _norm_compare(item.get("raw_title") or "")
    ch_norm = _norm_compare(item.get("channel") or "")
    art_norm = _norm_compare(artist)
    tit_norm = _norm_compare(title)
    if tit_norm and tit_norm in raw_norm:
        score += 14.0
    if art_norm and (art_norm in raw_norm or art_norm in ch_norm):
        score += 10.0

    # Duration alignment dominates when target_duration_ms is known
    if target_duration_ms > 0 and dur_ms > 0:
        diff_s = abs(dur_ms - target_duration_ms) / 1000.0
        if diff_s <= 3.0:
            score += 45.0
        elif diff_s <= 7.0:
            score += 32.0
        elif diff_s <= 14.0:
            score += 10.0
        elif diff_s <= 30.0:
            score -= 15.0
        else:
            score -= 40.0 + min(30.0, (diff_s - 30.0) * 0.4)

    return score


def search_youtube(
    query: str,
    *,
    limit: int = 12,
    target_duration_ms: int = 0,
    prefer_studio: bool = True,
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
        max_out = max(1, min(25, limit))
        collect_limit = max(max_out * 2, 20)
        results: list[dict[str, Any]] = []
        primary = _extract_primary_search_nodes(data)
        seen: set[str] = set()
        _walk_video_renderers(primary, results, limit=collect_limit, seen=seen)
        if len(results) < max_out and primary is not data:
            _walk_video_renderers(data, results, limit=collect_limit, seen=seen)

        if len(results) > 1 and (prefer_studio or target_duration_ms > 0):
            ranked = sorted(
                enumerate(results),
                key=lambda pair: _score_search_candidate(
                    pair[1],
                    pair[0],
                    query=q,
                    target_duration_ms=target_duration_ms,
                    prefer_studio=prefer_studio,
                ),
                reverse=True,
            )
            results = [item for _, item in ranked]

        return {"status": "ok", "results": results[:max_out]}
    except (httpx.RequestError, OSError):
        return {
            "status": "offline",
            "results": [],
            "message": "İnternet bağlantısı yok. YouTube araması yapılamadı.",
        }
    finally:
        if own_client:
            http.close()


def fetch_video_duration_ms(
    video_id: str,
    *,
    client: httpx.Client | None = None,
) -> int:
    """Best-effort fetch of exact YouTube video duration in milliseconds from watch page metadata."""
    vid = extract_youtube_id(video_id)
    if not vid:
        return 0
    own_client = client is None
    http = client or httpx.Client(
        timeout=8.0,
        headers={
            "User-Agent": BROWSER_UA,
            "Accept-Language": "en-US,en;q=0.9",
        },
        follow_redirects=True,
    )
    try:
        resp = http.get(f"https://www.youtube.com/watch", params={"v": vid})
        if resp.status_code != 200:
            return 0
        m = _LENGTH_SECONDS_RE.search(resp.text)
        if m:
            sec = int(m.group(1))
            if sec > 0:
                return sec * 1000
        return 0
    except (httpx.RequestError, OSError, ValueError):
        return 0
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


def match_track_video(
    artist: str,
    title: str,
    *,
    duration_ms: int = 0,
    exclude_ids: list[str] | tuple[str, ...] | set[str] = (),
    limit: int = 8,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Find the best studio-synced, embeddable YouTube video for a given artist + title (+ optional target duration)."""
    clean_artist = (artist or "").strip()
    clean_title = (title or "").strip()
    base = f"{clean_artist} {clean_title}".strip()
    if not base:
        return {"status": "not_found", "message": "Şarkı adı veya sanatçı bilgisi eksik."}

    excluded = {eid.strip() for eid in exclude_ids if eid and eid.strip()}
    queries = [f"{base} official audio", f"{base} lyrics", base]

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
        candidates: list[tuple[float, dict[str, Any]]] = []
        seen_ids: set[str] = set(excluded)
        got_offline = False

        for q_idx, q in enumerate(queries):
            res = search_youtube(
                q,
                limit=limit,
                target_duration_ms=duration_ms,
                prefer_studio=True,
                client=http,
            )
            if res.get("status") == "offline":
                got_offline = True
                continue
            for rank, item in enumerate(res.get("results") or []):
                vid = str(item.get("youtube_id") or "")
                if not vid or vid in seen_ids:
                    continue
                seen_ids.add(vid)
                sc = _score_search_candidate(
                    item,
                    rank + q_idx * 2,
                    query=q,
                    artist=clean_artist,
                    title=clean_title,
                    target_duration_ms=duration_ms,
                    prefer_studio=True,
                )
                candidates.append((sc, item))

            # Early exit if we already found an excellent exact-duration studio candidate
            if candidates and duration_ms > 0:
                candidates.sort(key=lambda pair: pair[0], reverse=True)
                top_item = candidates[0][1]
                top_diff = abs(int(top_item.get("duration_ms") or 0) - duration_ms)
                if top_diff <= 4000 and top_item.get("sync_tier") in ("studio", "standard"):
                    if check_embeddable(top_item["youtube_id"], client=http):
                        return {
                            "status": "ok",
                            "video": top_item,
                            "verified_embeddable": True,
                            "duration_diff_ms": top_diff,
                        }
                    # Blocked — drop it and keep searching
                    candidates.pop(0)

        if not candidates:
            if got_offline:
                return {
                    "status": "offline",
                    "message": "İnternet bağlantısı yok. YouTube araması yapılamadı.",
                }
            return {
                "status": "not_found",
                "message": "Uygun YouTube videosu bulunamadı.",
            }

        candidates.sort(key=lambda pair: pair[0], reverse=True)
        for _sc, item in candidates[:10]:
            vid = str(item.get("youtube_id") or "")
            if check_embeddable(vid, client=http):
                diff_ms = (
                    abs(int(item.get("duration_ms") or 0) - duration_ms)
                    if duration_ms > 0 and int(item.get("duration_ms") or 0) > 0
                    else 0
                )
                return {
                    "status": "ok",
                    "video": item,
                    "verified_embeddable": True,
                    "duration_diff_ms": diff_ms,
                }

        return {
            "status": "not_found",
            "message": "Gömülü oynatmaya açık alternatif YouTube videosu bulunamadı.",
        }
    finally:
        if own_client:
            http.close()


def find_embeddable_alternative(
    artist: str,
    title: str,
    *,
    duration_ms: int = 0,
    exclude_ids: list[str] | tuple[str, ...] | set[str] = (),
    limit: int = 8,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Search YouTube for a verified embeddable (and duration-matched) alternative video for a song."""
    return match_track_video(
        artist,
        title,
        duration_ms=duration_ms,
        exclude_ids=exclude_ids,
        limit=limit,
        client=client,
    )


def _build_sync_warning(video_duration_ms: int, lrc_duration_ms: int) -> tuple[int, str | None]:
    if video_duration_ms <= 0 or lrc_duration_ms <= 0:
        return 0, None
    diff_ms = video_duration_ms - lrc_duration_ms
    if abs(diff_ms) <= 8000:
        return diff_ms, None
    abs_s = int(round(abs(diff_ms) / 1000.0))
    v_min, v_sec = divmod(int(round(video_duration_ms / 1000.0)), 60)
    l_min, l_sec = divmod(int(round(lrc_duration_ms / 1000.0)), 60)
    if diff_ms > 0:
        msg = (
            f"Video süresi ({v_min}:{v_sec:02d}) şarkı sözü süresinden ({l_min}:{l_sec:02d}) "
            f"{abs_s} sn daha uzun (klip introsu/outrosu olabilir). Stüdyo videosuna geçebilir veya "
            "senkron kaydırmayı kullanabilirsiniz."
        )
    else:
        msg = (
            f"Video süresi ({v_min}:{v_sec:02d}) şarkı sözü süresinden ({l_min}:{l_sec:02d}) "
            f"{abs_s} sn daha kısa (kısaltılmış klip olabilir). Tam sürüm stüdyo videosu bulabilirsiniz."
        )
    return diff_ms, msg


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
        lines = lrc_service.build_lines_from_lrc(existing["synced_lrc"], duration_ms or int(existing.get("duration_ms") or 0))
        if lines:
            dur = duration_ms or int(existing.get("duration_ms") or 0)
            lrc_dur = max((int(l["end_ms"]) for l in lines), default=0)
            diff_ms, sync_warning = _build_sync_warning(dur, lrc_dur)
            return {
                "status": "ok",
                "youtube_id": video_id,
                "exercise_id": existing["id"],
                "artist": artist_override or existing["artist"],
                "title": title_override or existing["title"],
                "language": existing.get("language", "en"),
                "genre": existing.get("genre", "Pop"),
                "duration_ms": dur,
                "lrc_duration_ms": lrc_dur,
                "duration_diff_ms": diff_ms,
                "sync_warning": sync_warning,
                "thumbnail_url": existing.get("thumbnail_url") or thumbnail_for(video_id),
                "lyrics_status": "ok",
                "lines": lines,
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

    # When resolving a pasted YouTube URL directly (duration_ms == 0), fetch actual video length
    # so LRCLIB can pick the duration-matched LRC and we can detect intro/edit mismatches.
    if dur <= 0:
        dur = fetch_video_duration_ms(video_id, client=client)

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

    lrc_dur = int(lyr.get("lrc_duration_ms") or 0)
    if not lrc_dur and lyr.get("lines"):
        lrc_dur = max((int(l["end_ms"]) for l in lyr["lines"]), default=0)
    diff_ms, sync_warning = _build_sync_warning(dur, lrc_dur)

    return {
        "status": "ok",
        "youtube_id": video_id,
        "exercise_id": existing["id"] if existing else None,
        "artist": artist,
        "title": title,
        "language": language,
        "genre": existing.get("genre", "Pop") if existing else "Pop",
        "duration_ms": dur,
        "lrc_duration_ms": lrc_dur,
        "duration_diff_ms": diff_ms,
        "sync_warning": sync_warning,
        "thumbnail_url": thumb,
        "lyrics_status": lyr.get("status", "no_lyrics"),
        "lyrics_message": lyr.get("message"),
        "lines": lyr.get("lines") or [],
        "synced_lrc": lyr.get("synced_lrc") or "",
        "plain_lyrics": lyr.get("plain_lyrics") or "",
    }
