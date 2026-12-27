"""Tests for youtube_service, dictionary_service, and exercise_service."""

from __future__ import annotations

import json
from datetime import date

import httpx
import pytest

from src import db, dictionary_service, exercise_service, youtube_service


# ---------------------------------------------------------------------------
# YouTube Service
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "raw,expected",
    [
        ("https://www.youtube.com/watch?v=fJ9rUzIMcZQ", "fJ9rUzIMcZQ"),
        ("https://youtu.be/fJ9rUzIMcZQ?t=30", "fJ9rUzIMcZQ"),
        ("https://www.youtube.com/embed/fJ9rUzIMcZQ", "fJ9rUzIMcZQ"),
        ("https://www.youtube.com/shorts/fJ9rUzIMcZQ", "fJ9rUzIMcZQ"),
        ("https://music.youtube.com/watch?v=fJ9rUzIMcZQ&feature=share", "fJ9rUzIMcZQ"),
        ("youtube.com/watch?v=fJ9rUzIMcZQ", "fJ9rUzIMcZQ"),
        ("fJ9rUzIMcZQ", "fJ9rUzIMcZQ"),
        ("https://example.com/watch?v=fJ9rUzIMcZQ", None),
        ("not-a-valid-id", None),
        ("", None),
    ],
)
def test_extract_youtube_id(raw: str, expected: str | None):
    assert youtube_service.extract_youtube_id(raw) == expected


@pytest.mark.parametrize(
    "raw_title,channel,expected_artist,expected_title",
    [
        (
            "Queen - Bohemian Rhapsody (Official Video Remastered)",
            "Queen Official",
            "Queen",
            "Bohemian Rhapsody",
        ),
        (
            "Ed Sheeran - Shape of You [Official Music Video]",
            "Ed Sheeran",
            "Ed Sheeran",
            "Shape of You",
        ),
        (
            "Blinding Lights (Lyrics)",
            "TheWeekndVEVO",
            "TheWeeknd",
            "Blinding Lights",
        ),
        (
            "Imagine | Official Video",
            "John Lennon - Topic",
            "John Lennon",
            "Imagine",
        ),
    ],
)
def test_parse_artist_title_strips_noise(
    raw_title: str, channel: str, expected_artist: str, expected_title: str
):
    artist, title = youtube_service.parse_artist_title(raw_title, channel)
    assert artist == expected_artist
    assert title == expected_title


def test_fetch_oembed_with_mock_transport():
    def handler(request: httpx.Request) -> httpx.Response:
        if "missing1234" in str(request.url):
            return httpx.Response(404)
        if "offline1234" in str(request.url):
            raise httpx.ConnectError("no net", request=request)
        return httpx.Response(
            200,
            json={
                "title": "Adele - Hello (Official Music Video)",
                "author_name": "AdeleVEVO",
                "thumbnail_url": "https://i.ytimg.com/vi/YQHsXMglC9A/hqdefault.jpg",
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))

    ok = youtube_service.fetch_oembed("YQHsXMglC9A", client=client)
    assert ok["status"] == "ok"
    assert ok["artist"] == "Adele"
    assert ok["title"] == "Hello"

    not_found = youtube_service.fetch_oembed("missing1234", client=client)
    assert not_found["status"] == "not_found"

    offline = youtube_service.fetch_oembed("offline1234", client=client)
    assert offline["status"] == "offline"
    client.close()


def test_search_youtube_parses_initial_data_and_skips_livestreams():
    yt_data = {
        "contents": {
            "items": [
                {
                    "videoRenderer": {
                        "videoId": "fJ9rUzIMcZQ",
                        "title": {"runs": [{"text": "Queen - Bohemian Rhapsody (Official Video)"}]},
                        "ownerText": {"runs": [{"text": "Queen Official"}]},
                        "lengthText": {"simpleText": "5:55"},
                        "shortViewCountText": {"simpleText": "1.8B views"},
                    }
                },
                {
                    "videoRenderer": {
                        "videoId": "LIVE1234567",
                        "title": {"runs": [{"text": "24/7 Lofi Stream"}]},
                        "ownerText": {"runs": [{"text": "Lofi Girl"}]},
                        # No lengthText -> livestream -> should be skipped
                    }
                },
            ]
        }
    }
    html = f"<html><script>var ytInitialData = {json.dumps(yt_data)};</script></html>"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=html)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = youtube_service.search_youtube("bohemian rhapsody", limit=5, client=client)
    assert res["status"] == "ok"
    assert len(res["results"]) == 1
    item = res["results"][0]
    assert item["youtube_id"] == "fJ9rUzIMcZQ"
    assert item["artist"] == "Queen"
    assert item["title"] == "Bohemian Rhapsody"
    assert item["duration_ms"] == 355000

    assert youtube_service.search_youtube("   ", client=client) == {"status": "ok", "results": []}
    client.close()


def test_resolve_youtube_video_local_exercise_and_lrclib_fallback():
    # Invalid URL
    assert youtube_service.resolve_youtube_video("not-valid")["status"] == "invalid_url"

    # 1) Local exercise with synced_lrc returns with 0 HTTP calls
    db.create_exercise(
        source="curated",
        youtube_id="LOCAL123456",
        title="Local Song",
        artist="Local Artist",
        duration_ms=120000,
        synced_lrc="[00:01.00]Hello local world\n[00:05.00]Second line",
        is_curated=True,
    )

    def fail_handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("Should not make HTTP calls when local LRC exists")

    fail_client = httpx.Client(transport=httpx.MockTransport(fail_handler))
    local_res = youtube_service.resolve_youtube_video(
        "https://youtu.be/LOCAL123456", client=fail_client
    )
    assert local_res["status"] == "ok"
    assert local_res["lyrics_status"] == "ok"
    assert len(local_res["lines"]) == 2
    fail_client.close()

    # 2) Curated exercise without LRC -> fetches LRCLIB via fallback_search and persists LRC
    ex_no_lrc = db.create_exercise(
        source="curated",
        youtube_id="FETCH123456",
        title="Blinding Lights",
        artist="The Weeknd",
        duration_ms=200000,
        synced_lrc="",
        is_curated=True,
    )

    def lrclib_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/get":
            return httpx.Response(404)
        if request.url.path == "/api/search":
            return httpx.Response(
                200,
                json=[
                    {
                        "artistName": "The Weeknd",
                        "trackName": "Blinding Lights",
                        "duration": 200,
                        "syncedLyrics": "[00:10.00]I've been tryna call",
                    }
                ],
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(lrclib_handler))
    resolved = youtube_service.resolve_youtube_video("FETCH123456", client=client)
    assert resolved["status"] == "ok"
    assert resolved["lyrics_status"] == "ok"
    assert resolved["lines"][0]["text"] == "I've been tryna call"

    # Discovered LRC persisted onto the exercise
    persisted = db.get_exercise(ex_no_lrc["id"])
    assert persisted is not None
    assert "[00:10.00]I've been tryna call" in persisted["synced_lrc"]
    client.close()


def test_check_embeddable_and_find_embeddable_alternative():
    def _embed_html(status: str, playable: bool | None) -> str:
        inner = json.dumps({"previewPlayabilityStatus": {"status": status, "playableInEmbed": playable}})
        escaped = json.dumps(inner)  # JSON-encoded string literal
        return f'<html><script>{{"embedded_player_response":{escaped}}}</script></html>'

    search_data = {
        "contents": {
            "items": [
                {
                    "videoRenderer": {
                        "videoId": "EXCLUDED123",
                        "title": {"runs": [{"text": "Artist - Song (Blocked Original)"}]},
                        "ownerText": {"runs": [{"text": "Channel"}]},
                        "lengthText": {"simpleText": "3:30"},
                    }
                },
                {
                    "videoRenderer": {
                        "videoId": "BLOCKED1234",
                        "title": {"runs": [{"text": "Artist - Song (Also Blocked)"}]},
                        "ownerText": {"runs": [{"text": "Channel"}]},
                        "lengthText": {"simpleText": "3:30"},
                    }
                },
                {
                    "videoRenderer": {
                        "videoId": "PLAYABLE123",
                        "title": {"runs": [{"text": "Artist - Song (Lyrics)"}]},
                        "ownerText": {"runs": [{"text": "Lyrics Channel"}]},
                        "lengthText": {"simpleText": "3:31"},
                    }
                },
            ]
        }
    }
    search_html = f"<html><script>var ytInitialData = {json.dumps(search_data)};</script></html>"

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/results" in url:
            return httpx.Response(200, text=search_html)
        if "/embed/BLOCKED1234" in url:
            return httpx.Response(200, text=_embed_html("UNPLAYABLE", False))
        if "/embed/PLAYABLE123" in url:
            return httpx.Response(200, text=_embed_html("OK", True))
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert youtube_service.check_embeddable("BLOCKED1234", client=client) is False
    assert youtube_service.check_embeddable("PLAYABLE123", client=client) is True

    alt = youtube_service.find_embeddable_alternative(
        "Artist", "Song", exclude_ids=["EXCLUDED123"], client=client
    )
    assert alt["status"] == "ok"
    assert alt["video"]["youtube_id"] == "PLAYABLE123"
    assert alt["verified_embeddable"] is True
    client.close()


def test_seed_curated_exercises_repairs_broken_youtube_ids():
    broken_row = db.create_exercise(
        source="curated",
        youtube_id="Lur-SGl3uw8",
        title="99 Luftballons",
        artist="Nena",
        language="de",
        genre="Pop",
        duration_ms=233000,
        is_curated=True,
    )
    exercise_service.seed_curated_exercises()
    repaired = db.get_exercise(broken_row["id"])
    assert repaired is not None
    assert repaired["youtube_id"] == "Fpu5a0Bl8eY"


def test_parse_artist_title_handles_reversed_title_artist_and_noise():
    artist, title = youtube_service.parse_artist_title(
        "The Emptiness Machine (Official Music Video) - Linkin Park",
        "Linkin Park",
    )
    assert artist == "Linkin Park"
    assert title == "The Emptiness Machine"

    artist2, title2 = youtube_service.parse_artist_title(
        "EMINEM - Beautiful | Türkçe Çeviri",
        "Some Channel",
    )
    assert artist2 == "EMINEM"
    assert title2 == "Beautiful"

    artist3, title3 = youtube_service.parse_artist_title(
        "Linkin Park - The Emptiness Machine / Lyrics",
        "Lyrics Channel",
    )
    assert artist3 == "Linkin Park"
    assert title3 == "The Emptiness Machine"


def test_search_youtube_deduplicates_ranks_studio_and_matches_duration():
    yt_data = {
        "contents": {
            "twoColumnSearchResultsRenderer": {
                "primaryContents": {
                    "sectionListRenderer": {
                        "contents": [
                            {
                                "itemSectionRenderer": {
                                    "contents": [
                                        {
                                            "videoRenderer": {
                                                "videoId": "MV_LONG_123",
                                                "title": {"runs": [{"text": "Fontaines D.C. - Starburster (Official Video)"}]},
                                                "ownerText": {"runs": [{"text": "Fontaines DC"}]},
                                                "lengthText": {"simpleText": "4:25"},
                                            }
                                        },
                                        {
                                            "videoRenderer": {
                                                "videoId": "LIVE_VER_12",
                                                "title": {"runs": [{"text": "Fontaines D.C. - Starburster (Live at Glastonbury)"}]},
                                                "ownerText": {"runs": [{"text": "BBC Music"}]},
                                                "lengthText": {"simpleText": "4:37"},
                                            }
                                        },
                                        {
                                            "videoRenderer": {
                                                "videoId": "STUDIO_1234",
                                                "title": {"runs": [{"text": "Fontaines D.C. - Starburster (Official Audio)"}]},
                                                "ownerText": {"runs": [{"text": "Fontaines DC"}]},
                                                "lengthText": {"simpleText": "3:42"},
                                            }
                                        },
                                        {
                                            # Duplicate ID should be ignored
                                            "videoRenderer": {
                                                "videoId": "STUDIO_1234",
                                                "title": {"runs": [{"text": "Fontaines D.C. - Starburster (Official Audio)"}]},
                                                "ownerText": {"runs": [{"text": "Fontaines DC"}]},
                                                "lengthText": {"simpleText": "3:42"},
                                            }
                                        },
                                    ]
                                }
                            }
                        ]
                    }
                }
            }
        }
    }
    html = f"<html><script>var ytInitialData = {json.dumps(yt_data)};</script></html>"

    def handler(request: httpx.Request) -> httpx.Response:
        if "/results" in str(request.url):
            return httpx.Response(200, text=html)
        if "/embed/" in str(request.url):
            inner = json.dumps({"previewPlayabilityStatus": {"status": "OK", "playableInEmbed": True}})
            return httpx.Response(200, text=f'<script>{{"embedded_player_response":{json.dumps(inner)}}}</script>')
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = youtube_service.search_youtube("Fontaines D.C. Starburster", limit=10, client=client)
    assert res["status"] == "ok"
    ids = [r["youtube_id"] for r in res["results"]]
    assert len(ids) == 3  # deduplicated
    assert ids[0] == "STUDIO_1234"
    assert ids[-1] == "LIVE_VER_12"
    assert res["results"][0]["sync_tier"] == "studio"

    matched = youtube_service.match_track_video(
        "Fontaines D.C.",
        "Starburster",
        duration_ms=221000,
        client=client,
    )
    assert matched["status"] == "ok"
    assert matched["video"]["youtube_id"] == "STUDIO_1234"
    assert matched["duration_diff_ms"] == 1000
    client.close()


def test_resolve_youtube_video_detects_duration_sync_mismatch():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "oembed" in url:
            return httpx.Response(
                200,
                json={
                    "title": "Fontaines D.C. - Starburster (Official Video)",
                    "author_name": "Fontaines DC",
                    "thumbnail_url": "https://i.ytimg.com/vi/KHocVRUlvkk/hqdefault.jpg",
                },
            )
        if "/watch" in url:
            return httpx.Response(200, text='<html>"lengthSeconds":"265"</html>')
        if request.url.path == "/api/get":
            return httpx.Response(404)
        if request.url.path == "/api/search":
            return httpx.Response(
                200,
                json=[
                    {
                        "artistName": "Fontaines D.C.",
                        "trackName": "Starburster",
                        "duration": 221,
                        "syncedLyrics": "[00:18.12]It may feel bad\n[03:33.13]Momentary blissness\n[03:38.32]",
                    }
                ],
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    resolved = youtube_service.resolve_youtube_video("KHocVRUlvkk", client=client)
    assert resolved["status"] == "ok"
    assert resolved["duration_ms"] == 265000
    assert resolved["lrc_duration_ms"] == 221000
    assert resolved["duration_diff_ms"] == 44000
    assert resolved["sync_warning"] is not None
    assert "44 sn" in resolved["sync_warning"]
    # Stop marker [03:38.32] capped the last line's end_ms instead of stretching to 4:25
    assert resolved["lines"][-1]["end_ms"] == 218320
    client.close()


# ---------------------------------------------------------------------------
# Dictionary Service
# ---------------------------------------------------------------------------

def test_dictionary_lookup_mock_cache_and_offline_fallback():
    assert dictionary_service.lookup_word("!!!")["status"] == "invalid"

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if "dictionaryapi.dev" in str(request.url):
            return httpx.Response(
                200,
                json=[
                    {
                        "phonetic": "/driːm/",
                        "phonetics": [{"audio": "https://audio/dream.mp3"}],
                        "meanings": [
                            {
                                "partOfSpeech": "noun",
                                "definitions": [
                                    {"definition": "A series of thoughts during sleep.", "example": "I had a dream."}
                                ],
                            }
                        ],
                    }
                ],
            )
        if "translate.googleapis.com" in str(request.url):
            return httpx.Response(200, json=[[["rüya", "dream", None, None, 10]]])
        if "mymemory.translated.net" in str(request.url):
            return httpx.Response(
                200,
                json={"responseData": {"translatedText": "rüya"}},
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))

    res1 = dictionary_service.lookup_word("dream,", source_lang="en", target_lang="tr", client=client)
    assert res1["status"] == "ok"
    assert res1["cached"] is False
    assert res1["phonetic"] == "/driːm/"
    assert res1["audio_url"] == "https://audio/dream.mp3"
    assert res1["translation"] == "rüya"
    assert len(res1["definitions"]) == 1
    assert calls == 2

    # Cache hit makes 0 network requests
    res2 = dictionary_service.lookup_word("DREAM", source_lang="en", target_lang="tr", client=client)
    assert res2["status"] == "ok"
    assert res2["cached"] is True
    assert res2["translation"] == "rüya"
    assert calls == 2
    client.close()

    # Offline graceful fallback
    def offline_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    offline_client = httpx.Client(transport=httpx.MockTransport(offline_handler))
    res_off = dictionary_service.lookup_word("starlight", source_lang="en", target_lang="tr", client=offline_client)
    assert res_off["status"] == "offline"
    assert res_off["word"] == "starlight"
    offline_client.close()


# ---------------------------------------------------------------------------
# Exercise Service
# ---------------------------------------------------------------------------

def test_exercise_service_seed_custom_favorite_session_streak_and_profile():
    # Idempotent seeding
    added1 = exercise_service.seed_curated_exercises()
    assert added1 == len(youtube_service.CURATED_SONGS)
    added2 = exercise_service.seed_curated_exercises()
    assert added2 == 0

    # Save custom exercise & update it
    custom = exercise_service.save_custom_exercise(
        title="My Custom Track",
        artist="Indie Band",
        synced_lrc="[00:01.00]Hello world\n[00:04.00]Sing along",
        youtube_url_or_id="https://youtu.be/CUSTOM12345",
        language="en",
        genre="Indie",
        duration_ms=180000,
    )
    assert custom["source"] == "youtube"
    assert custom["youtube_id"] == "CUSTOM12345"
    assert custom["is_curated"] == 0

    updated = exercise_service.save_custom_exercise(
        title="My Custom Track v2",
        artist="Indie Band",
        synced_lrc="[00:01.00]Updated lyric line",
        youtube_url_or_id="CUSTOM12345",
        exercise_id=custom["id"],
    )
    assert updated["title"] == "My Custom Track v2"
    assert "[00:01.00]Updated lyric line" in updated["synced_lrc"]

    with pytest.raises(ValueError):
        exercise_service.save_custom_exercise(title="", artist="Band", synced_lrc="[00:01.00]Hi")
    with pytest.raises(ValueError):
        exercise_service.save_custom_exercise(title="Song", artist="Band", synced_lrc="no timestamps")
    with pytest.raises(KeyError):
        exercise_service.save_custom_exercise(
            title="Song", artist="Band", synced_lrc="[00:01.00]Hi", exercise_id=999999
        )

    # Toggle favorite
    fav1 = exercise_service.toggle_favorite(custom["id"])
    assert fav1["is_favorite"] == 1
    fav2 = exercise_service.toggle_favorite(custom["id"])
    assert fav2["is_favorite"] == 0

    # Record sessions & personal best detection
    r1 = exercise_service.record_session(
        exercise_id=custom["id"],
        source="youtube",
        track_key="yt:CUSTOM12345",
        title=updated["title"],
        artist=updated["artist"],
        language="en",
        mode="write",
        difficulty="intermediate",
        game_style="relaxed",
        hits=8,
        mistakes=2,
        skips=0,
        total_gaps=10,
        max_combo=5,
        played_at="2026-07-08T10:00:00Z",
    )
    assert r1["is_new_best"] is True
    assert r1["previous_best"] == 0
    assert db.get_exercise(custom["id"])["play_count"] == 1

    # Lower score is NOT a new personal best
    r2 = exercise_service.record_session(
        exercise_id=custom["id"],
        source="youtube",
        track_key="yt:CUSTOM12345",
        title=updated["title"],
        artist=updated["artist"],
        language="en",
        mode="write",
        difficulty="intermediate",
        game_style="relaxed",
        hits=4,
        mistakes=6,
        skips=0,
        total_gaps=10,
        max_combo=2,
        played_at="2026-07-09T10:00:00Z",
    )
    assert r2["is_new_best"] is False
    assert r2["previous_best"] == r1["session"]["score"]

    # Higher score IS a new personal best
    r3 = exercise_service.record_session(
        exercise_id=custom["id"],
        source="youtube",
        track_key="yt:CUSTOM12345",
        title=updated["title"],
        artist=updated["artist"],
        language="en",
        mode="write",
        difficulty="intermediate",
        game_style="arcade",
        hits=10,
        mistakes=0,
        skips=0,
        total_gaps=10,
        max_combo=10,
        played_at="2026-07-10T10:00:00Z",
    )
    assert r3["is_new_best"] is True
    assert r3["session"]["grade"] == "S"

    # Daily streak calculations
    assert exercise_service.compute_daily_streak([], today=date(2026, 7, 10)) == 0
    assert (
        exercise_service.compute_daily_streak(
            ["2026-07-10", "2026-07-09", "2026-07-08", "2026-07-05"],
            today=date(2026, 7, 10),
        )
        == 3
    )
    assert (
        exercise_service.compute_daily_streak(
            ["2026-07-09", "2026-07-08"],
            today=date(2026, 7, 10),
        )
        == 2
    )
    assert (
        exercise_service.compute_daily_streak(
            ["2026-07-07", "2026-07-06"],
            today=date(2026, 7, 10),
        )
        == 0
    )

    # Profile stats reflect all 3 recorded sessions & 3-day streak
    stats = exercise_service.get_profile_stats(today=date(2026, 7, 10))
    assert stats["total_sessions"] == 3
    assert stats["streak_days"] == 3
    assert stats["best_combo"] == 10
    assert stats["total_hits"] == 22
    assert stats["xp"] == stats["total_score"] // 10
    assert stats["level"] == 1 + (stats["xp"] // 500)
