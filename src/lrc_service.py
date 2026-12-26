"""LRC parser/formatter and LRCLIB client with local SQLite caching."""

from __future__ import annotations

import re
from bisect import bisect_right
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from src import db

LRCLIB_GET_URL = "https://lrclib.net/api/get"
LRCLIB_SEARCH_URL = "https://lrclib.net/api/search"
USER_AGENT = "LyricSyncStudio/2.0 (https://localhost)"

_TIMESTAMP_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:\.(\d{1,3}))?\]")
_OFFSET_RE = re.compile(r"^\[offset:\s*([+-]?\d+)\s*\]$", re.IGNORECASE)
_META_RE = re.compile(r"^\[[a-zA-Z]{1,12}:.*\]$")


def _parse_iso(ts: str) -> datetime:
    cleaned = ts.replace("Z", "+00:00")
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_lrc(text: str) -> list[dict[str, Any]]:
    """Parse LRC text into sorted list of {'start_ms': int, 'text': str}."""
    if not text:
        return []

    offset_ms = 0
    entries: list[dict[str, Any]] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        offset_match = _OFFSET_RE.match(line)
        if offset_match:
            try:
                offset_ms = int(offset_match.group(1))
            except ValueError:
                pass
            continue

        matches = list(_TIMESTAMP_RE.finditer(line))
        if not matches:
            # Skip metadata lines like [ar:Artist] or untimed lines
            if _META_RE.match(line):
                continue
            continue

        lyric_text = _TIMESTAMP_RE.sub("", line).strip()
        if not lyric_text:
            continue

        for m in matches:
            minutes = int(m.group(1))
            seconds = int(m.group(2))
            frac = m.group(3) or "0"
            if len(frac) == 1:
                ms = int(frac) * 100
            elif len(frac) == 2:
                ms = int(frac) * 10
            else:
                ms = int(frac[:3])
            start_ms = max(0, (minutes * 60 + seconds) * 1000 + ms + offset_ms)
            entries.append({"start_ms": start_ms, "text": lyric_text})

    entries.sort(key=lambda item: item["start_ms"])
    return entries


def format_lrc(lines: list[dict[str, Any]], meta: dict[str, str] | None = None) -> str:
    """Serialize structured lyric lines back to LRC text."""
    out: list[str] = []
    if meta:
        for tag, key in (("ar", "artist"), ("ti", "title"), ("al", "album")):
            val = (meta.get(key) or "").strip()
            if val:
                out.append(f"[{tag}:{val}]")
    for item in sorted(lines, key=lambda x: int(x.get("start_ms", 0))):
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        ms_total = max(0, int(item.get("start_ms", 0)))
        minutes = ms_total // 60000
        seconds = (ms_total % 60000) // 1000
        centis = (ms_total % 1000) // 10
        out.append(f"[{minutes:02d}:{seconds:02d}.{centis:02d}]{text}")
    return "\n".join(out)


def build_lines(parsed: list[dict[str, Any]], duration_ms: int) -> list[dict[str, Any]]:
    """Attach end_ms to each parsed lyric line."""
    if not parsed:
        return []
    result: list[dict[str, Any]] = []
    total = len(parsed)
    for idx, item in enumerate(parsed):
        start = int(item["start_ms"])
        if idx + 1 < total:
            end = max(start + 500, int(parsed[idx + 1]["start_ms"]))
        else:
            fallback_end = start + 5000
            end = max(int(duration_ms), start + 500) if duration_ms and duration_ms > start else fallback_end
        result.append({"start_ms": start, "end_ms": end, "text": item["text"]})
    return result


def find_line_index(lines: list[dict[str, Any]], position_ms: int) -> int:
    """Binary search for the active lyric line index at position_ms (-1 if before first line)."""
    if not lines:
        return -1
    starts = [int(line["start_ms"]) for line in lines]
    idx = bisect_right(starts, int(position_ms)) - 1
    return idx if idx >= 0 else -1


def _pick_best_search_match(
    candidates: list[dict[str, Any]],
    duration_s: int,
    artist: str = "",
    title: str = "",
) -> dict[str, Any] | None:
    synced = [c for c in candidates if isinstance(c, dict) and (c.get("syncedLyrics") or "").strip()]
    if not synced:
        return None
    artist_l = (artist or "").lower().strip()
    title_l = (title or "").lower().strip()

    def score_item(item: dict[str, Any]) -> tuple[int, float]:
        match_pts = 0
        ia = str(item.get("artistName") or "").lower()
        it = str(item.get("trackName") or "").lower()
        if title_l and (title_l in it or it in title_l):
            match_pts += 2
        if artist_l and (artist_l in ia or ia in artist_l):
            match_pts += 2
        item_dur = float(item.get("duration") or 0)
        dur_diff = abs(item_dur - duration_s) if (duration_s > 0 and item_dur > 0) else 0.0
        return (-match_pts, dur_diff)

    synced.sort(key=score_item)
    return synced[0]


def search_lrclib(
    query: str,
    *,
    artist: str = "",
    title: str = "",
    duration_ms: int = 0,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Search LRCLIB for synced lyrics by free-text query."""
    own_client = client is None
    http = client or httpx.Client(timeout=10.0, headers={"User-Agent": USER_AGENT})
    try:
        params: dict[str, str] = {}
        if title and artist:
            params["track_name"] = title
            params["artist_name"] = artist
        else:
            params["q"] = query.strip()

        resp = http.get(LRCLIB_SEARCH_URL, params=params)
        if resp.status_code != 200:
            return {"status": "no_lyrics", "message": "Senkron şarkı sözü bulunamadı."}
        data = resp.json()
        if not isinstance(data, list) or not data:
            if "track_name" in params and query.strip():
                resp2 = http.get(LRCLIB_SEARCH_URL, params={"q": query.strip()})
                data = resp2.json() if resp2.status_code == 200 else []
        if not isinstance(data, list) or not data:
            return {"status": "no_lyrics", "message": "Senkron şarkı sözü bulunamadı."}

        best = _pick_best_search_match(data, int(round(duration_ms / 1000.0)), artist=artist, title=title)
        if not best:
            return {"status": "no_lyrics", "message": "Bu şarkı için zaman damgalı söz bulunamadı."}

        synced_lrc = str(best.get("syncedLyrics") or "")
        parsed = parse_lrc(synced_lrc)
        if not parsed:
            return {"status": "no_lyrics", "message": "Zaman damgalı şarkı sözü ayrıştırılamadı."}

        dur = duration_ms or int(float(best.get("duration") or 0) * 1000)
        return {
            "status": "ok",
            "lines": build_lines(parsed, dur),
            "synced_lrc": synced_lrc,
            "artist": best.get("artistName") or artist,
            "title": best.get("trackName") or title,
            "duration_ms": dur,
            "source": "lrclib_search",
        }
    except (httpx.RequestError, OSError):
        return {"status": "offline", "message": "İnternet bağlantısı yok veya şarkı sözü servisine ulaşılamıyor."}
    finally:
        if own_client:
            http.close()


def get_lyrics(
    artist: str,
    title: str,
    duration_ms: int,
    *,
    client: httpx.Client | None = None,
    now: datetime | None = None,
    fallback_search: bool = False,
) -> dict[str, Any]:
    """Fetch synced lyrics from local SQLite cache first, then LRCLIB."""
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    duration_s = max(0, int(round(int(duration_ms) / 1000.0)))

    cached = db.get_lyrics(artist, title, duration_s)
    if cached is not None:
        if int(cached["found"]) == 1 and cached.get("synced_lrc"):
            parsed = parse_lrc(cached["synced_lrc"])
            if parsed:
                return {
                    "status": "ok",
                    "lines": build_lines(parsed, duration_ms),
                    "synced_lrc": cached["synced_lrc"],
                    "cached": True,
                }
        else:
            fetched_dt = _parse_iso(cached["fetched_at"])
            if current_time - fetched_dt < timedelta(hours=24):
                return {
                    "status": "no_lyrics",
                    "message": "Bu şarkı için senkron şarkı sözü bulunamadı.",
                    "cached": True,
                }

    own_client = client is None
    http = client or httpx.Client(timeout=10.0, headers={"User-Agent": USER_AGENT})
    try:
        synced_lrc = ""
        plain_lyrics = ""
        if artist.strip() and title.strip() and duration_s > 0:
            resp = http.get(
                LRCLIB_GET_URL,
                params={
                    "artist_name": artist.strip(),
                    "track_name": title.strip(),
                    "duration": str(duration_s),
                },
            )
            if resp.status_code == 200:
                payload = resp.json()
                synced_lrc = str(payload.get("syncedLyrics") or "").strip()
                plain_lyrics = str(payload.get("plainLyrics") or "").strip()

        if not synced_lrc and fallback_search:
            query = f"{artist} {title}".strip()
            search_res = search_lrclib(
                query,
                artist=artist,
                title=title,
                duration_ms=duration_ms,
                client=http,
            )
            if search_res.get("status") == "ok":
                synced_lrc = str(search_res.get("synced_lrc") or "").strip()
            elif search_res.get("status") == "offline":
                return search_res

        parsed = parse_lrc(synced_lrc) if synced_lrc else []
        if parsed:
            db.put_lyrics(
                artist,
                title,
                duration_s,
                found=True,
                synced_lrc=synced_lrc,
                plain_lyrics=plain_lyrics or None,
                fetched_at=db.utc_now_iso(current_time),
            )
            return {
                "status": "ok",
                "lines": build_lines(parsed, duration_ms),
                "synced_lrc": synced_lrc,
                "cached": False,
            }

        db.put_lyrics(
            artist,
            title,
            duration_s,
            found=False,
            synced_lrc=None,
            plain_lyrics=plain_lyrics or None,
            fetched_at=db.utc_now_iso(current_time),
        )
        return {
            "status": "no_lyrics",
            "message": "Bu şarkı için senkron şarkı sözü bulunamadı.",
            "plain_lyrics": plain_lyrics or None,
            "cached": False,
        }
    except (httpx.RequestError, OSError):
        return {
            "status": "offline",
            "message": "İnternet bağlantısı yok veya LRCLIB servisine ulaşılamıyor.",
        }
    finally:
        if own_client:
            http.close()
