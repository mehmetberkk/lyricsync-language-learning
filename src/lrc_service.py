"""LRC parser/formatter and LRCLIB client with local SQLite caching."""

from __future__ import annotations

import re
import unicodedata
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
_FEAT_RE = re.compile(r"\s*[\(\[]?\b(?:feat\.?|ft\.?|featuring)\b[^\)\]]*[\)\]]?", re.IGNORECASE)
_VARIANT_TRACK_RE = re.compile(
    r"\b(?:live|acoustic|karaoke|instrumental|remix|slowed|reverb|sped\s*up|nightcore|cover)\b",
    re.IGNORECASE,
)


def _norm_meta(text: str) -> str:
    s = _FEAT_RE.sub("", (text or "").strip().lower())
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _parse_timestamp_match(m: re.Match[str], offset_ms: int) -> int:
    minutes = int(m.group(1))
    seconds = int(m.group(2))
    frac = m.group(3) or "0"
    if len(frac) == 1:
        ms = int(frac) * 100
    elif len(frac) == 2:
        ms = int(frac) * 10
    else:
        ms = int(frac[:3])
    return max(0, (minutes * 60 + seconds) * 1000 + ms + offset_ms)


def _parse_iso(ts: str) -> datetime:
    cleaned = ts.replace("Z", "+00:00")
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_lrc_events(text: str) -> tuple[list[dict[str, Any]], list[int]]:
    """Parse LRC text into (lyric_entries, stop_marker_timestamps_ms)."""
    if not text:
        return [], []

    offset_ms = 0
    entries: list[dict[str, Any]] = []
    stops: list[int] = []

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
            if _META_RE.match(line):
                continue
            continue

        lyric_text = _TIMESTAMP_RE.sub("", line).strip()
        for m in matches:
            start_ms = _parse_timestamp_match(m, offset_ms)
            if lyric_text:
                entries.append({"start_ms": start_ms, "text": lyric_text})
            else:
                stops.append(start_ms)

    entries.sort(key=lambda item: item["start_ms"])
    stops.sort()
    return entries, stops


def parse_lrc(text: str) -> list[dict[str, Any]]:
    """Parse LRC text into sorted list of {'start_ms': int, 'text': str}."""
    entries, _stops = _parse_lrc_events(text)
    return entries


def build_lines_from_lrc(text: str, duration_ms: int) -> list[dict[str, Any]]:
    """Parse LRC and build lyric lines while respecting empty timestamp stop-markers (instrumental breaks/outros)."""
    entries, stops = _parse_lrc_events(text)
    if not entries:
        return []
    lines = build_lines(entries, duration_ms)
    if not stops:
        return lines

    # If an empty timestamp marker sits strictly between line[i].start_ms and line[i].end_ms,
    # cap line[i].end_ms at that stop marker (keeping at least 500ms window).
    for item in lines:
        start = int(item["start_ms"])
        end = int(item["end_ms"])
        pos = bisect_right(stops, start)
        if pos < len(stops):
            stop_ms = stops[pos]
            if stop_ms < end:
                item["end_ms"] = max(start + 500, stop_ms)
    return lines


def _intrinsic_lrc_duration_ms(text: str) -> int:
    entries, stops = _parse_lrc_events(text)
    if not entries:
        return 0
    last_lyric = int(entries[-1]["start_ms"])
    last_stop = stops[-1] if stops and stops[-1] >= last_lyric else 0
    return last_stop if last_stop > 0 else last_lyric + 5000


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
    artist_n = _norm_meta(artist)
    title_n = _norm_meta(title)
    wants_variant = bool(_VARIANT_TRACK_RE.search(f"{artist} {title}"))

    def _pair_score(ia: str, it: str, target_a: str, target_t: str) -> int:
        pts = 0
        if target_t:
            if target_t == it:
                pts += 6
            elif target_t in it or it in target_t:
                pts += 3
            else:
                t_toks = set(target_t.split())
                i_toks = set(it.split())
                if t_toks and i_toks and (t_toks & i_toks):
                    pts += 1
        if target_a:
            if target_a == ia:
                pts += 5
            elif target_a in ia or ia in target_a:
                pts += 3
            else:
                a_toks = set(target_a.split())
                i_toks = set(ia.split())
                if a_toks and i_toks and (a_toks & i_toks):
                    pts += 1
        return pts

    def score_item(item: dict[str, Any]) -> tuple[float, float]:
        ia = _norm_meta(str(item.get("artistName") or ""))
        it = _norm_meta(str(item.get("trackName") or ""))
        direct_pts = _pair_score(ia, it, artist_n, title_n)
        swapped_pts = _pair_score(ia, it, title_n, artist_n) if (artist_n and title_n) else 0
        match_pts = float(max(direct_pts, swapped_pts))

        if not wants_variant and _VARIANT_TRACK_RE.search(str(item.get("trackName") or "")):
            match_pts -= 2.5

        item_dur = float(item.get("duration") or 0)
        dur_diff = abs(item_dur - duration_s) if (duration_s > 0 and item_dur > 0) else 0.0
        if duration_s > 0 and item_dur > 0:
            if dur_diff <= 3.0:
                match_pts += 4.0
            elif dur_diff <= 8.0:
                match_pts += 2.0
            elif dur_diff > 25.0:
                match_pts -= 1.5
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
        clean_artist = _FEAT_RE.sub("", (artist or "").strip()).strip()
        clean_title = _FEAT_RE.sub("", (title or "").strip()).strip()
        if clean_title and clean_artist:
            params["track_name"] = clean_title
            params["artist_name"] = clean_artist
        else:
            params["q"] = query.strip()

        resp = http.get(LRCLIB_SEARCH_URL, params=params)
        if resp.status_code != 200:
            return {"status": "no_lyrics", "message": "Senkron şarkı sözü bulunamadı."}
        data = resp.json()
        if not isinstance(data, list) or not data:
            if "track_name" in params:
                fallback_q = query.strip() or f"{clean_artist} {clean_title}".strip()
                if fallback_q:
                    resp2 = http.get(LRCLIB_SEARCH_URL, params={"q": fallback_q})
                    data = resp2.json() if resp2.status_code == 200 else []
            if (not isinstance(data, list) or not data) and clean_title:
                resp3 = http.get(LRCLIB_SEARCH_URL, params={"q": clean_title})
                data = resp3.json() if resp3.status_code == 200 else []
        if not isinstance(data, list) or not data:
            return {"status": "no_lyrics", "message": "Senkron şarkı sözü bulunamadı."}

        best = _pick_best_search_match(data, int(round(duration_ms / 1000.0)), artist=artist, title=title)
        if not best:
            return {"status": "no_lyrics", "message": "Bu şarkı için zaman damgalı söz bulunamadı."}

        synced_lrc = str(best.get("syncedLyrics") or "")
        lrc_dur_ms = int(round(float(best.get("duration") or 0) * 1000)) or _intrinsic_lrc_duration_ms(synced_lrc)
        dur = duration_ms or lrc_dur_ms
        lines = build_lines_from_lrc(synced_lrc, dur)
        if not lines:
            return {"status": "no_lyrics", "message": "Zaman damgalı şarkı sözü ayrıştırılamadı."}

        return {
            "status": "ok",
            "lines": lines,
            "synced_lrc": synced_lrc,
            "artist": best.get("artistName") or artist,
            "title": best.get("trackName") or title,
            "duration_ms": dur,
            "lrc_duration_ms": lrc_dur_ms,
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
            lines = build_lines_from_lrc(cached["synced_lrc"], duration_ms)
            if lines:
                intrinsic = _intrinsic_lrc_duration_ms(cached["synced_lrc"])
                return {
                    "status": "ok",
                    "lines": lines,
                    "synced_lrc": cached["synced_lrc"],
                    "lrc_duration_ms": intrinsic,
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
        lrc_duration_ms = 0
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
                if payload.get("duration"):
                    lrc_duration_ms = int(round(float(payload["duration"]) * 1000))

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
                lrc_duration_ms = int(search_res.get("lrc_duration_ms") or 0)
            elif search_res.get("status") == "offline":
                return search_res

        lines = build_lines_from_lrc(synced_lrc, duration_ms) if synced_lrc else []
        if lines:
            if not lrc_duration_ms:
                lrc_duration_ms = _intrinsic_lrc_duration_ms(synced_lrc)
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
                "lines": lines,
                "synced_lrc": synced_lrc,
                "lrc_duration_ms": lrc_duration_ms,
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
