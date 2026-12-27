"""Tests for src/pronunciation_service.py and GET /api/pronounce."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from src import pronunciation_service as ps
from src.api import app

FAKE_MP3 = b"ID3" + b"\x00" * 1024


def test_cambridge_exact_human_audio_and_disk_cache():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if "/dictionary/english/constellation" in url:
            html = (
                '<div class="pr entry-body__el">'
                '<span class="hw dhw">constellation</span>'
                '<source type="audio/mpeg" src="/media/english/uk_pron/u/const.mp3"/>'
                '<source type="audio/mpeg" src="/media/english/us_pron/c/constellation.mp3"/>'
                "</div>"
            )
            return httpx.Response(200, text=html)
        if url.endswith("/media/english/us_pron/c/constellation.mp3"):
            return httpx.Response(200, content=FAKE_MP3, headers={"content-type": "audio/mpeg"})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res1 = ps.get_pronunciation_audio("constellation", lang="en", accent="us", client=client)
    assert res1["status"] == "ok"
    assert res1["source"] == "cambridge"
    assert res1["audio_bytes"] == FAKE_MP3
    assert len(calls) == 2

    # Second request hits local disk cache with 0 network calls
    res2 = ps.get_pronunciation_audio("constellation", lang="en", accent="us", client=client)
    assert res2["status"] == "ok"
    assert res2["source"] == "cache"
    assert res2["audio_bytes"] == FAKE_MP3
    assert len(calls) == 2
    client.close()


def test_cambridge_lemma_mismatch_skips_to_google_tts():
    """Inflected word 'bruises' must NOT play singular Cambridge recording 'bruise'."""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if "/dictionary/english/bruises" in url:
            html = (
                '<div class="pr entry-body__el">'
                '<span class="hw dhw">bruise</span>'
                '<source type="audio/mpeg" src="/media/english/us_pron/b/bruise.mp3"/>'
                "</div>"
            )
            return httpx.Response(200, text=html)
        if "api.dictionaryapi.dev" in url:
            return httpx.Response(200, json=[{"word": "bruise", "phonetics": [{"audio": "https://x/bruise.mp3"}]}])
        if "translate.google.com/translate_tts" in url:
            assert request.url.params.get("tl") == "en-US"
            assert request.url.params.get("q") == "bruises"
            return httpx.Response(200, content=FAKE_MP3, headers={"content-type": "audio/mpeg"})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = ps.get_pronunciation_audio("bruises", lang="en", accent="us", client=client)
    assert res["status"] == "ok"
    assert res["source"] == "google_tts"
    assert not any("bruise.mp3" in u for u in calls)
    client.close()


def test_freedict_prefers_us_audio_when_cambridge_missing():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "dictionary.cambridge.org" in url:
            return httpx.Response(404)
        if "api.dictionaryapi.dev" in url:
            return httpx.Response(
                200,
                json=[
                    {
                        "word": "ephemeral",
                        "phonetics": [
                            {"audio": "https://audio.example/ephemeral-au.mp3"},
                            {"audio": "https://audio.example/ephemeral-us.mp3"},
                        ],
                    }
                ],
            )
        if url == "https://audio.example/ephemeral-us.mp3":
            return httpx.Response(200, content=FAKE_MP3, headers={"content-type": "audio/mpeg"})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = ps.get_pronunciation_audio("ephemeral", lang="en", accent="us", client=client)
    assert res["status"] == "ok"
    assert res["source"] == "dictionaryapi"
    client.close()


def test_non_english_and_phrase_use_google_tts_and_offline_returns_unavailable():
    def es_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        assert "translate.google.com/translate_tts" in url
        assert request.url.params.get("tl") == "es"
        return httpx.Response(200, content=FAKE_MP3, headers={"content-type": "audio/mpeg"})

    c_es = httpx.Client(transport=httpx.MockTransport(es_handler))
    res_es = ps.get_pronunciation_audio("corazón", lang="es", client=c_es)
    assert res_es["status"] == "ok"
    assert res_es["source"] == "google_tts"
    c_es.close()

    def offline_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline")

    c_off = httpx.Client(transport=httpx.MockTransport(offline_handler))
    res_off = ps.get_pronunciation_audio("wallow", lang="en", client=c_off)
    assert res_off["status"] == "unavailable"
    c_off.close()


def test_pronounce_api_endpoint(monkeypatch):
    monkeypatch.setattr(
        ps,
        "get_pronunciation_audio",
        lambda text, lang="en", accent="us": (
            {"status": "ok", "audio_bytes": FAKE_MP3, "media_type": "audio/mpeg", "source": "cambridge"}
            if text != "offline"
            else {"status": "unavailable", "message": "Çevrimdışı"}
        ),
    )

    with TestClient(app) as client:
        ok = client.get("/api/pronounce", params={"text": "constellation", "lang": "en"})
        assert ok.status_code == 200
        assert ok.headers["content-type"].startswith("audio/mpeg")
        assert ok.headers["x-pronunciation-source"] == "cambridge"
        assert ok.content == FAKE_MP3

        err = client.get("/api/pronounce", params={"text": "offline", "lang": "en"})
        assert err.status_code == 503
        assert err.json()["status"] == "unavailable"
