"""Tests for src/lrc_service.py parsing, formatting, binary search, and LRCLIB HTTP caching."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import pytest

from src import db, lrc_service


def test_parse_lrc_formats_multi_timestamps_offset_metadata_and_sorting():
    raw = """
    [ar:Queen]
    [ti:Bohemian Rhapsody]
    [offset:500]

    [00:10.500]Line with milliseconds
    [00:05.25]Line with centiseconds
    [00:02.5][01:02.5]Chorus repeated
    [00:08.00]
    Untimed line should be skipped
    """
    parsed = lrc_service.parse_lrc(raw)
    assert parsed == [
        {"start_ms": 3000, "text": "Chorus repeated"},       # 2500 + 500
        {"start_ms": 5750, "text": "Line with centiseconds"}, # 5250 + 500
        {"start_ms": 11000, "text": "Line with milliseconds"},# 10500 + 500
        {"start_ms": 63000, "text": "Chorus repeated"},       # 62500 + 500
    ]


def test_parse_lrc_negative_offset_clamps_to_zero():
    raw = "[offset:-5000]\n[00:02.00]Early line\n[00:10.00]Later line"
    parsed = lrc_service.parse_lrc(raw)
    assert parsed == [
        {"start_ms": 0, "text": "Early line"},
        {"start_ms": 5000, "text": "Later line"},
    ]


def test_format_lrc_round_trip():
    original = [
        {"start_ms": 1520, "text": "First line"},
        {"start_ms": 65080, "text": "Second line"},
    ]
    formatted = lrc_service.format_lrc(
        original,
        meta={"artist": "Adele", "title": "Hello", "album": "25"},
    )
    assert "[ar:Adele]" in formatted
    assert "[ti:Hello]" in formatted
    assert "[al:25]" in formatted
    assert "[00:01.52]First line" in formatted
    assert "[01:05.08]Second line" in formatted

    reparsed = lrc_service.parse_lrc(formatted)
    assert reparsed == original


def test_build_lines_end_ms_and_duration_ms():
    parsed = [
        {"start_ms": 1000, "text": "Line 1"},
        {"start_ms": 1200, "text": "Line 2 (very close)"},
        {"start_ms": 10000, "text": "Last line"},
    ]
    lines = lrc_service.build_lines(parsed, duration_ms=18000)
    assert lines[0]["end_ms"] == 1500   # min 500ms window when next start is 200ms away
    assert lines[1]["end_ms"] == 10000
    assert lines[2]["end_ms"] == 18000

    # Fallback +5000ms when duration_ms is 0 or <= last start
    lines_no_dur = lrc_service.build_lines(parsed, duration_ms=0)
    assert lines_no_dur[-1]["end_ms"] == 15000
    assert lrc_service.build_lines([], 10000) == []


def test_find_line_index_binary_search_edge_cases():
    lines = [
        {"start_ms": 1000, "end_ms": 3000, "text": "A"},
        {"start_ms": 3000, "end_ms": 6000, "text": "B"},
        {"start_ms": 6000, "end_ms": 9000, "text": "C"},
    ]
    assert lrc_service.find_line_index([], 1000) == -1
    assert lrc_service.find_line_index(lines, 0) == -1
    assert lrc_service.find_line_index(lines, 999) == -1
    assert lrc_service.find_line_index(lines, 1000) == 0
    assert lrc_service.find_line_index(lines, 2999) == 0
    assert lrc_service.find_line_index(lines, 3000) == 1
    assert lrc_service.find_line_index(lines, 6000) == 2
    assert lrc_service.find_line_index(lines, 999999) == 2


def test_get_lyrics_200_and_cache_hit_makes_zero_network_requests():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.url.path == "/api/get"
        return httpx.Response(
            200,
            json={
                "syncedLyrics": "[00:01.00]Hello\n[00:04.00]It's me",
                "plainLyrics": "Hello\nIt's me",
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res1 = lrc_service.get_lyrics("Adele", "Hello", 295000, client=client)
    assert res1["status"] == "ok"
    assert res1["cached"] is False
    assert len(res1["lines"]) == 2
    assert calls == 1

    # Second call hits SQLite cache -> 0 network requests
    res2 = lrc_service.get_lyrics("adele", "HELLO", 295000, client=client)
    assert res2["status"] == "ok"
    assert res2["cached"] is True
    assert len(res2["lines"]) == 2
    assert calls == 1
    client.close()


def test_get_lyrics_404_caches_negative_and_retries_after_24h_ttl():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(404, json={"message": "Not found"})
        return httpx.Response(
            200,
            json={"syncedLyrics": "[00:02.00]Found after TTL"},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    t0 = datetime(2026, 6, 1, 10, 0, 0, tzinfo=timezone.utc)

    # First call -> 404 -> cached as found=0
    r1 = lrc_service.get_lyrics("Unknown", "Song", 180000, client=client, now=t0)
    assert r1["status"] == "no_lyrics"
    assert r1["cached"] is False
    assert calls == 1

    # 23 hours later -> still within 24h TTL -> 0 network calls
    r2 = lrc_service.get_lyrics(
        "Unknown", "Song", 180000, client=client, now=t0 + timedelta(hours=23)
    )
    assert r2["status"] == "no_lyrics"
    assert r2["cached"] is True
    assert calls == 1

    # 24 hours later -> TTL expired -> retries network and succeeds
    r3 = lrc_service.get_lyrics(
        "Unknown", "Song", 180000, client=client, now=t0 + timedelta(hours=24)
    )
    assert r3["status"] == "ok"
    assert r3["cached"] is False
    assert r3["lines"][0]["text"] == "Found after TTL"
    assert calls == 2
    client.close()


def test_get_lyrics_connect_error_returns_offline_without_caching():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("No internet", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = lrc_service.get_lyrics("Coldplay", "Yellow", 269000, client=client)
    assert res["status"] == "offline"
    assert db.get_lyrics("Coldplay", "Yellow", 269) is None
    client.close()


def test_get_lyrics_fallback_search_succeeds_after_404():
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/api/get":
            return httpx.Response(404)
        if request.url.path == "/api/search":
            return httpx.Response(
                200,
                json=[
                    {
                        "artistName": "Other Artist",
                        "trackName": "Wrong Song",
                        "duration": 200,
                        "syncedLyrics": "[00:01.00]Wrong",
                    },
                    {
                        "artistName": "Coldplay",
                        "trackName": "Viva La Vida",
                        "duration": 242,
                        "syncedLyrics": "[00:05.00]I used to rule the world",
                    },
                ],
            )
        return httpx.Response(500)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = lrc_service.get_lyrics(
        "Coldplay", "Viva La Vida", 242000, client=client, fallback_search=True
    )
    assert res["status"] == "ok"
    assert res["lines"][0]["text"] == "I used to rule the world"
    assert paths == ["/api/get", "/api/search"]
    client.close()


def test_build_lines_from_lrc_respects_empty_stop_markers():
    raw = (
        "[00:10.00]Verse one ends here\n"
        "[00:14.50]\n"
        "[00:45.00]Verse two after instrumental\n"
        "[00:50.00]\n"
    )
    lines = lrc_service.build_lines_from_lrc(raw, duration_ms=180000)
    assert len(lines) == 2
    assert lines[0]["start_ms"] == 10000
    assert lines[0]["end_ms"] == 14500  # capped by instrumental stop marker, not 45000!
    assert lines[1]["start_ms"] == 45000
    assert lines[1]["end_ms"] == 50000  # capped by outro stop marker, not 180000!


def test_pick_best_search_match_handles_punctuation_and_swapped_metadata():
    candidates = [
        {
            "artistName": "Other Band",
            "trackName": "Starburster (Live)",
            "duration": 260,
            "syncedLyrics": "[00:01.00]Wrong",
        },
        {
            "artistName": "Fontaines D.C.",
            "trackName": "Starburster",
            "duration": 221,
            "syncedLyrics": "[00:18.00]It may feel bad",
        },
    ]
    best1 = lrc_service._pick_best_search_match(candidates, 222, artist="Fontaines DC", title="Starburster")
    assert best1 is not None
    assert best1["artistName"] == "Fontaines D.C."

    # Even if artist & title were reversed in YouTube title
    best2 = lrc_service._pick_best_search_match(candidates, 222, artist="Starburster", title="Fontaines DC")
    assert best2 is not None
    assert best2["artistName"] == "Fontaines D.C."
