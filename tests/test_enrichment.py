"""Tests for Gemini/free card enrichment, Openverse/Wikipedia image search, and API endpoints."""

from __future__ import annotations

import json

import httpx
from fastapi.testclient import TestClient

from src import db, enrichment_service, flashcard_service
from src.api import app


def test_enrich_word_free_path_with_images_and_examples():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "translate.googleapis.com" in url:
            q = request.url.params.get("q", "")
            if q == "slump":
                return httpx.Response(
                    200,
                    json=[
                        [["çöküş", "slump"]],
                        [
                            ["noun", ["çökme", "durgunluk", "ani düşüş"]],
                            ["verb", ["çökmek", "birden düşmek"]],
                        ],
                        None, None, None, None, None, None, None, None, None, None, None,
                        [[["a <b>slump</b> in profits"], ["get out of this <b>slump</b>"]]],
                    ],
                )
            return httpx.Response(200, json=[[[f"TR:{q}", q]]])
        if "dictionaryapi.dev" in url:
            return httpx.Response(
                200,
                json=[
                    {
                        "meanings": [
                            {
                                "partOfSpeech": "noun",
                                "definitions": [
                                    {
                                        "definition": "A sudden severe or prolonged fall in price, value, or mood.",
                                        "example": "He fell into a deep slump after the defeat.",
                                    }
                                ],
                            }
                        ]
                    }
                ],
            )
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"title": "Tired person", "thumbnail": "https://img.openverse.test/slump.jpg"},
                        {"title": "SVG skip", "thumbnail": "https://img.openverse.test/icon.svg"},
                    ]
                },
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = enrichment_service.enrich_word("slump", sentence="get out of this slump", client=client)
    client.close()

    assert res["status"] == "ok"
    assert res["provider"] == "free"
    assert res["meaning"] == "çöküş"
    assert "İsim:" in res["details"]
    assert len(res["examples"]) >= 2
    assert res["examples"][0]["translation"].startswith("TR:")
    assert res["image_url"] == "https://img.openverse.test/slump.jpg"
    assert res["image_candidates"] == ["https://img.openverse.test/slump.jpg"]


def test_enrich_word_uses_gemini_when_api_key_configured_and_mirrors_card():
    db.set_setting("gemini_api_key", "fake-gemini-key")

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "generativelanguage.googleapis.com" in url:
            payload = {
                "meaning": "çöküş, ruhsal durgunluk",
                "details": "Motivasyonun veya performansın belirgin düşüşünü anlatır. İpucu: omuzların çökmesi gibi düşün.",
                "examples": [
                    {"text": "She finally broke out of her creative slump.", "translation": "Sonunda yaratıcı durgunluğundan kurtuldu."},
                    {"text": "The team is in a terrible slump this season.", "translation": "Takım bu sezon korkunç bir düşüşte."},
                ],
                "image_query": "exhausted",
            }
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
            )
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={"results": [{"title": "Exhausted", "thumbnail": "https://img.openverse.test/exhausted.jpg"}]},
            )
        return httpx.Response(404)

    # Create two copies of "slump" in two decks to verify mirrored enrichment
    d1 = flashcard_service.create_deck("Deck A")
    d2 = flashcard_service.create_deck("Deck B")
    c1 = flashcard_service.add_card(d1["id"], "slump", sentence="get out of this slump", meaning="Çöküş")
    c2 = flashcard_service.add_card(d2["id"], "slump", sentence="get out of this slump", meaning="")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = enrichment_service.enrich_card(c1["id"], client=client)
    client.close()

    assert res["status"] == "ok"
    assert res["provider"] == "gemini"
    assert res["card"]["image_url"] == "https://img.openverse.test/exhausted.jpg"
    assert len(res["card"]["examples"]) == 2

    # Mirrored copy in Deck B also received details, examples, image, and meaning!
    c2_after = db.get_card(c2["id"])
    assert c2_after["image_url"] == "https://img.openverse.test/exhausted.jpg"
    assert c2_after["meaning"] == "Çöküş"
    assert len(c2_after["examples"]) == 2


def test_settings_hides_gemini_key_and_exposes_has_gemini_key():
    with TestClient(app) as client:
        s0 = client.get("/api/settings").json()
        assert s0["has_gemini_key"] is False
        assert s0["gemini_api_key"] == ""

        s1 = client.put("/api/settings", json={"gemini_api_key": "AIza-secret-test"}).json()
        assert s1["has_gemini_key"] is True
        assert s1["gemini_api_key"] == ""

        s2 = client.put("/api/settings", json={"clear_gemini_key": True}).json()
        assert s2["has_gemini_key"] is False
