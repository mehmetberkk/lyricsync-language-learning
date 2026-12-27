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
    assert res["examples"][0]["from_song"] is True
    assert res["examples"][0]["text"] == "get out of this slump"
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
                "sentence_translation": "bu çöküşten kurtul",
                "details": "Motivasyonun veya performansın belirgin düşüşünü anlatır. İpucu: omuzların çökmesi gibi düşün.",
                "examples": [
                    {"text": "She finally broke out of her creative slump.", "translation": "Sonunda yaratıcı durgunluğundan kurtuldu."},
                    {"text": "The team is in a terrible slump this season.", "translation": "Takım bu sezon korkunç bir düşüşte."},
                ],
                "image_queries": ["exhausted person sitting"],
                "image_prompt": "A tired person sitting alone on a bench at dusk",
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

    # Create two copies of "slump" in two decks to verify mirrored context-only enrichment
    d1 = flashcard_service.create_deck("Deck A")
    d2 = flashcard_service.create_deck("Deck B")
    c1 = flashcard_service.add_card(
        d1["id"],
        "slump",
        sentence="get out of this slump",
        meaning="Çöküş",
        image_url="https://img.existing.test/user-picked.jpg",
    )
    c2 = flashcard_service.add_card(d2["id"], "slump", sentence="get out of this slump", meaning="")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = enrichment_service.enrich_card(c1["id"], generate_ai_image=False, client=client)
    client.close()

    assert res["status"] == "ok"
    assert res["provider"] == "gemini"
    # Context-only enrichment must preserve existing images and not overwrite or inject new ones
    assert res["card"]["image_url"] == "https://img.existing.test/user-picked.jpg"
    assert res["images"] == []
    # Song lyric sentence + its translation is always included first in examples
    assert len(res["card"]["examples"]) == 3
    assert res["card"]["examples"][0]["from_song"] is True
    assert res["card"]["examples"][0]["text"] == "get out of this slump"
    assert res["card"]["examples"][0]["translation"] == "bu çöküşten kurtul"

    # Mirrored copy in Deck B also received contextual details, examples, and meaning (without injecting images)
    c2_after = db.get_card(c2["id"])
    assert c2_after["image_url"] == ""
    assert c2_after["meaning"] == "Çöküş"
    assert len(c2_after["examples"]) == 3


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


def test_search_images_filters_junk_and_uses_wikimedia_commons_bitmap():
    enrichment_service._openverse_blocked_until = 0.0

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"title": "Midnight Humping", "thumbnail": "https://img.test/bad1.jpg"},
                        {"title": "Craters on Mercury", "thumbnail": "https://img.test/bad2.jpg"},
                    ]
                },
            )
        if "api.wikimedia.org" in url:
            return httpx.Response(
                200,
                json={
                    "pages": [
                        {
                            "title": "File:Book.pdf",
                            "thumbnail": {"mimetype": "application/pdf", "url": "//thumb.wikimedia.org/wikipedia/commons/thumb/a/a1/Book.pdf/60px-Book.pdf.jpg"},
                        },
                        {
                            "title": "File:Tired person sitting.jpg",
                            "thumbnail": {"mimetype": "image/jpeg", "url": "//thumb.wikimedia.org/wikipedia/commons/thumb/a/a1/Tired.jpg/60px-Tired.jpg?utm_source=x"},
                        },
                    ]
                },
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    imgs = enrichment_service.search_images("tired person", limit=4, client=client)
    client.close()

    assert len(imgs) == 1
    assert imgs[0]["source"] == "wikimedia"
    assert imgs[0]["url"] == "https://upload.wikimedia.org/wikipedia/commons/thumb/a/a1/Tired.jpg/500px-Tired.jpg"


def test_card_images_endpoint_and_local_ai_image_serving(tmp_path, monkeypatch):
    monkeypatch.setattr(enrichment_service, "CARD_IMAGES_DIR", tmp_path)
    img_bytes = b"\xff\xd8\xff\xe0" + (b"0" * 600)
    (tmp_path / "lumps-abc123.jpg").write_bytes(img_bytes)

    deck = flashcard_service.create_deck("Test Deck")
    card = flashcard_service.add_card(deck["id"], "lumps", sentence="took my lumps", meaning="darbeler")

    monkeypatch.setattr(
        enrichment_service,
        "search_images",
        lambda q, extra_queries=None, limit=8, client=None: [
            {"url": "https://img.test/boxer.jpg", "title": "Boxer", "source": "wikimedia"}
        ],
    )

    with TestClient(app) as client:
        r_imgs = client.get(f"/api/cards/{card['id']}/images", params={"q": "resilient boxer"})
        assert r_imgs.status_code == 200
        urls = [i["url"] for i in r_imgs.json()["images"]]
        assert "/api/card-images/lumps-abc123.jpg" in urls
        assert "https://img.test/boxer.jpg" in urls

        r_file = client.get("/api/card-images/lumps-abc123.jpg")
        assert r_file.status_code == 200
        assert r_file.content == img_bytes

        r_missing = client.get("/api/card-images/nonexistent.jpg")
        assert r_missing.status_code == 404


def test_token_saving_opt_in_ai_image_cache_manual_mode_and_zero_modal_calls():
    db.set_setting("gemini_api_key", "fake-gemini-key")

    gemini_text_calls = 0
    gemini_image_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal gemini_text_calls, gemini_image_calls
        url = str(request.url)
        if "generativelanguage.googleapis.com" in url:
            if "image" in url:
                gemini_image_calls += 1
                return httpx.Response(500)
            gemini_text_calls += 1
            payload = {
                "meaning": "zorlukları göğüslemek",
                "sentence_translation": "darbelerimi göğüsledim",
                "details": "Zorluklara katlanmak anlamında deyim. İpucu: ringde ayakta kalmak.",
                "examples": [{"text": "You have to take your lumps.", "translation": "Zorluklara katlanmalısın."}],
                "image_queries": ["resilient athlete standing"],
            }
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
            )
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={"results": [{"title": "Standing", "thumbnail": "https://img.openverse.test/stand.jpg"}]},
            )
        if "translate.googleapis.com" in url:
            return httpx.Response(200, json=[[["yumru", "lumps"]]])
        return httpx.Response(404)

    d1 = flashcard_service.create_deck("Token Test Deck 1")
    d2 = flashcard_service.create_deck("Token Test Deck 2")
    c1 = flashcard_service.add_card(d1["id"], "lumps", sentence="took my lumps", meaning="")
    c2 = flashcard_service.add_card(d2["id"], "lumps", sentence="took my lumps", meaning="")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    # 1) Default ai_auto_image is False -> 1 Gemini text call, 0 AI image calls!
    res1 = enrichment_service.enrich_card(c1["id"], client=client)
    assert res1["provider"] == "gemini"
    assert gemini_text_calls == 1
    assert gemini_image_calls == 0

    # 2) Opening Card Editor image carousel spends 0 Gemini tokens and reuses cached image_queries!
    imgs_res = enrichment_service.get_card_image_candidates(c1["id"], client=client)
    assert imgs_res["query"] == "resilient athlete standing"
    assert gemini_text_calls == 1
    assert gemini_image_calls == 0

    # 3) Second Gemini enrichment of the exact same (word, sentence) hits SQLite cache -> 0 new Gemini calls!
    res_cached = enrichment_service.enrich_word("lumps", sentence="took my lumps", client=client)
    assert res_cached["cached"] is True
    assert gemini_text_calls == 1

    # 4) Auto-enriching a mirrored copy reuses local DB card -> 0 API calls!
    res_reuse = enrichment_service.enrich_card(c2["id"], is_auto=True, client=client)
    assert res_reuse["provider"] == "cache"
    assert gemini_text_calls == 1

    # 5) Manual text mode ('manual') -> auto-enrich on a brand-new word uses free path (0 Gemini calls)!
    db.set_setting("ai_auto_text", "manual")
    c3 = flashcard_service.add_card(d1["id"], "resilient", sentence="stay resilient", meaning="")
    res_manual = enrichment_service.enrich_card(c3["id"], is_auto=True, client=client)
    assert res_manual["provider"] == "free"
    assert gemini_text_calls == 1
    assert gemini_image_calls == 0

    client.close()


def test_settings_api_updates_ai_token_saving_preferences():
    with TestClient(app) as client:
        s0 = client.get("/api/settings").json()
        assert s0["ai_auto_image"] == "false"
        assert s0["ai_auto_text"] == "auto"

        s1 = client.put(
            "/api/settings",
            json={"ai_auto_image": True, "ai_auto_text": "manual"},
        ).json()
        assert s1["ai_auto_image"] == "true"
        assert s1["ai_auto_text"] == "manual"

        assert client.put("/api/settings", json={"ai_auto_text": "invalid"}).status_code == 422


def test_detect_provider_from_key_prefixes():
    assert enrichment_service.detect_provider_from_key("AIzaSyDummyKey123") == "gemini"
    assert enrichment_service.detect_provider_from_key("AQ.Ab8RN6DummyKey123") == "gemini"
    assert enrichment_service.detect_provider_from_key("sk-proj-abc123") == "openai"
    assert enrichment_service.detect_provider_from_key("sk-ant-api03-xyz") == "anthropic"
    assert enrichment_service.detect_provider_from_key("sk-or-v1-xyz") == "openrouter"
    assert enrichment_service.detect_provider_from_key("gsk_live123") == "groq"
    assert enrichment_service.detect_provider_from_key("xai-secret123") == "xai"


def test_gemini_text_skips_thought_parts_and_retries_without_thinking_config():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        body = json.loads(request.content.decode("utf-8"))
        if "thinkingConfig" in body.get("generationConfig", {}):
            return httpx.Response(400, json={"error": {"message": "thinkingConfig unsupported"}})
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"thought": True, "text": "internal reasoning..."},
                                {"text": '{"ok": true}'},
                            ]
                        }
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    text, used_model, status = enrichment_service._call_gemini_text(
        "test",
        api_key="AIzaDummy",
        models=["gemini-flash-latest"],
        http=client,
    )
    client.close()
    assert status == 200
    assert used_model == "gemini-flash-latest"
    assert text == '{"ok": true}'
    assert calls == 2


def test_enrich_word_with_openai_auto_detected_and_image_generation(tmp_path, monkeypatch):
    monkeypatch.setattr(enrichment_service, "CARD_IMAGES_DIR", tmp_path)
    db.set_setting("ai_provider", "auto")
    db.set_setting("ai_api_key", "sk-proj-fake-openai-key")
    db.set_setting("ai_model", "gpt-4o-mini")

    seen_auth_headers: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://api.openai.com/v1/chat/completions":
            seen_auth_headers.append(request.headers.get("authorization", ""))
            body = json.loads(request.content.decode("utf-8"))
            assert body["model"] == "gpt-4o-mini"
            payload = {
                "meaning": "kararlılık, direnç",
                "sentence_translation": "fırtınada ayakta kal",
                "details": "Zorluklara rağmen pes etmemeyi anlatır. İpucu: rüzgâra karşı duran ağaç gibi.",
                "examples": [
                    {"text": "She showed true grit during the match.", "translation": "Maç boyunca gerçek bir kararlılık gösterdi."}
                ],
                "image_queries": ["determined runner rain"],
                "image_prompt": "A determined runner striding through warm evening rain",
            }
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": json.dumps(payload)}}]},
            )
        if url == "https://api.openai.com/v1/images/generations":
            import base64

            fake_png = b"\x89PNG\r\n\x1a\n" + (b"X" * 700)
            return httpx.Response(
                200,
                json={"data": [{"b64_json": base64.b64encode(fake_png).decode("ascii")}]},
            )
        if "api.openverse.org" in url:
            return httpx.Response(200, json={"results": []})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = enrichment_service.enrich_word(
        "grit",
        sentence="stand tall in the storm",
        generate_ai_image=True,
        client=client,
    )
    client.close()

    assert res["status"] == "ok"
    assert res["provider"] == "openai"
    assert res["provider_label"] == "OpenAI (ChatGPT)"
    assert res["meaning"] == "kararlılık, direnç"
    assert seen_auth_headers == ["Bearer sk-proj-fake-openai-key"]
    assert res["image_url"].startswith("/api/card-images/grit-")


def test_enrich_word_with_anthropic_fenced_json_and_text_only_image_guard():
    db.set_setting("ai_provider", "auto")
    db.set_setting("ai_api_key", "sk-ant-api03-fake-claude")

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://api.anthropic.com/v1/messages":
            assert request.headers.get("x-api-key") == "sk-ant-api03-fake-claude"
            assert request.headers.get("anthropic-version") == "2023-06-01"
            fenced = (
                "```json\n"
                + json.dumps(
                    {
                        "meaning": "akışına bırakmak",
                        "sentence_translation": "her şeyi akışına bırak",
                        "details": "Kontrol etmeyi bırakıp rahatlamak anlamında kullanılır.",
                        "examples": [
                            {"text": "Just let go of the past.", "translation": "Geçmişi akışına bırak."}
                        ],
                        "image_queries": ["calm ocean horizon"],
                    }
                )
                + "\n```"
            )
            return httpx.Response(
                200,
                json={"content": [{"type": "text", "text": fenced}]},
            )
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={"results": [{"title": "Ocean", "thumbnail": "https://img.openverse.test/ocean.jpg"}]},
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = enrichment_service.enrich_word("let go", sentence="just let go", client=client)
    client.close()

    assert res["status"] == "ok"
    assert res["provider"] == "anthropic"
    assert res["provider_label"] == "Anthropic (Claude)"
    assert res["meaning"] == "akışına bırakmak"
    assert res["image_url"] == "https://img.openverse.test/ocean.jpg"

    # Anthropic does not generate images -> endpoint returns a clear 400 message
    deck = flashcard_service.create_deck("Claude Deck")
    card = flashcard_service.add_card(deck["id"], "let go", sentence="just let go", meaning="akışına bırakmak")
    with TestClient(app) as api_client:
        r_img = api_client.post(f"/api/cards/{card['id']}/images/generate")
        assert r_img.status_code == 400
        assert "Anthropic (Claude)" in r_img.json()["detail"]


def test_enrich_word_with_custom_ollama_no_api_key():
    db.set_setting("ai_provider", "custom")
    db.set_setting("ai_base_url", "http://localhost:11434/v1")
    db.set_setting("ai_model", "llama3.1")
    db.set_setting("ai_api_key", "")

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "http://localhost:11434/v1/chat/completions":
            assert "authorization" not in {k.lower() for k in request.headers.keys()}
            body = json.loads(request.content.decode("utf-8"))
            assert body["model"] == "llama3.1"
            payload = {
                "meaning": "parlamak, ışıldamak",
                "sentence_translation": "karanlıkta parlıyorsun",
                "details": "Fiziksel ya da mecazi olarak ışık saçmak anlamında.",
                "examples": [{"text": "Stars gleam at night.", "translation": "Yıldızlar gece parlar."}],
                "image_queries": ["starry night sky"],
            }
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": json.dumps(payload)}}]},
            )
        if "api.openverse.org" in url:
            return httpx.Response(200, json={"results": []})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = enrichment_service.enrich_word("gleam", sentence="you gleam in the dark", client=client)
    client.close()

    assert res["status"] == "ok"
    assert res["provider"] == "custom"
    assert res["meaning"] == "parlamak, ışıldamak"


def test_settings_api_multi_provider_and_test_ai_endpoint(monkeypatch):
    with TestClient(app) as client:
        s0 = client.get("/api/settings").json()
        assert s0["has_ai_key"] is False
        assert s0["ai_api_key"] == ""
        assert any(p["id"] == "openai" for p in s0["ai_providers"])
        assert any(p["id"] == "anthropic" for p in s0["ai_providers"])
        assert any(p["id"] == "custom" for p in s0["ai_providers"])

        # Save Groq key with auto-detection
        s1 = client.put(
            "/api/settings",
            json={"ai_provider": "auto", "ai_api_key": "gsk_secret_test_key", "ai_model": "llama-3.3-70b-versatile"},
        ).json()
        assert s1["has_ai_key"] is True
        assert s1["ai_api_key"] == ""
        assert s1["ai_resolved_provider"] == "groq"
        assert s1["ai_provider_label"] == "Groq"
        assert s1["ai_supports_image"] is False
        assert s1["ai_model"] == "llama-3.3-70b-versatile"

        # Invalid provider & invalid base URL rejected
        assert client.put("/api/settings", json={"ai_provider": "unknown_xyz"}).status_code == 422
        assert client.put("/api/settings", json={"ai_base_url": "ftp://bad.url"}).status_code == 422

        # Mock connection test endpoint
        def fake_test(**kwargs):
            return {
                "status": "ok",
                "provider": "openai",
                "provider_label": "OpenAI (ChatGPT)",
                "model": "gpt-4o-mini",
                "message": "OpenAI (ChatGPT) bağlantısı başarılı! (Model: gpt-4o-mini)",
            }

        monkeypatch.setattr(enrichment_service, "test_ai_connection", fake_test)
        r_test = client.post(
            "/api/settings/test-ai",
            json={"ai_provider": "auto", "ai_api_key": "sk-proj-test"},
        )
        assert r_test.status_code == 200
        assert r_test.json()["status"] == "ok"
        assert r_test.json()["provider"] == "openai"

        # Clear key removes both ai_api_key and legacy gemini_api_key
        s2 = client.put("/api/settings", json={"clear_ai_key": True}).json()
        assert s2["has_ai_key"] is False
        assert s2["has_gemini_key"] is False


def test_popover_inline_ai_image_endpoint_and_capture_update_if_exists(monkeypatch):
    with TestClient(app) as client:
        # Without AI key -> returns helpful 400
        r_nokey = client.post("/api/enrichment/images/generate", json={"word": "horizon"})
        assert r_nokey.status_code == 400

        # With Gemini key + mocked generator -> returns generated image immediately
        db.set_setting("ai_provider", "gemini")
        db.set_setting("ai_api_key", "AIzaSyFakePopoverKey123")
        monkeypatch.setattr(
            enrichment_service,
            "generate_card_image",
            lambda **kwargs: {
                "url": "/api/card-images/horizon-abc.jpg",
                "title": f"AI: {kwargs['word']}",
                "source": "ai",
            },
        )
        r_gen = client.post(
            "/api/enrichment/images/generate",
            json={"word": "horizon", "meaning": "ufuk", "sentence": "beyond the horizon"},
        )
        assert r_gen.status_code == 200
        assert r_gen.json()["image"]["url"] == "/api/card-images/horizon-abc.jpg"

        # Capture first time -> creates card
        r_cap1 = client.post(
            "/api/cards/capture",
            json={
                "artist": "Coldplay",
                "title": "Viva La Vida",
                "word": "horizon",
                "sentence": "beyond the horizon",
                "meaning": "ufuk",
                "auto_enrich": False,
            },
        )
        assert r_cap1.status_code == 201
        assert r_cap1.json()["updated_existing"] is False

        # Default duplicate capture -> still 409
        r_dup = client.post(
            "/api/cards/capture",
            json={
                "artist": "Coldplay",
                "title": "Viva La Vida",
                "word": "horizon",
                "meaning": "ufuk çizgisi",
                "auto_enrich": False,
            },
        )
        assert r_dup.status_code == 409

        # Popover capture with update_if_exists=True -> updates existing card with AI details & image!
        r_upd = client.post(
            "/api/cards/capture",
            json={
                "artist": "Coldplay",
                "title": "Viva La Vida",
                "word": "horizon",
                "sentence": "beyond the horizon",
                "meaning": "ufuk çizgisi",
                "details": "Gökyüzü ile yeryüzünün birleştiği çizgi.",
                "examples": [{"text": "Beyond the horizon.", "translation": "Ufuk çizgisinin ötesinde.", "from_song": True}],
                "image_url": "/api/card-images/horizon-abc.jpg",
                "auto_enrich": False,
                "update_if_exists": True,
            },
        )
        assert r_upd.status_code == 201
        data = r_upd.json()
        assert data["updated_existing"] is True
        assert data["card"]["meaning"] == "ufuk çizgisi"
        assert data["card"]["details"] == "Gökyüzü ile yeryüzünün birleştiği çizgi."
        assert data["card"]["image_url"] == "/api/card-images/horizon-abc.jpg"


def test_detaylandir_endpoints_are_strictly_context_only_and_never_generate_ai_images(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(enrichment_service, "CARD_IMAGES_DIR", tmp_path)
    (tmp_path / "horizon-old123.jpg").write_bytes(b"\xff\xd8\xff\xe0" + (b"0" * 600))

    db.set_setting("ai_provider", "gemini")
    db.set_setting("ai_api_key", "AIzaSyFakeStrictContextKey")
    # Even if legacy ai_auto_image setting is enabled in DB, Detaylandır & auto-enrich must NEVER generate AI images
    db.set_setting("ai_auto_image", "true")

    ai_image_calls: list[dict] = []
    web_image_calls: list[str] = []

    def fake_generate_image(**kwargs):
        ai_image_calls.append(kwargs)
        return {"url": "/api/card-images/horizon-new.jpg", "title": f"AI: {kwargs['word']}", "source": "ai"}

    def fake_search_images(q, extra_queries=None, limit=8, client=None):
        web_image_calls.append(q)
        return [{"url": "https://img.web.test/horizon.jpg", "title": "Horizon", "source": "wikimedia"}]

    def fake_enrich_with_ai(word, **kwargs):
        assert kwargs.get("include_image_prompt") is False
        return {
            "provider": "gemini",
            "provider_label": "Google Gemini",
            "model": "gemini-flash-latest",
            "meaning": "ufuk çizgisi (şarkı bağlamı)",
            "sentence_translation": "ufkun ötesinde",
            "details": "Şarkıda yeni bir başlangıcı simgeler.",
            "examples": [
                {"text": kwargs.get("sentence") or "beyond the horizon", "translation": "ufkun ötesinde", "from_song": True},
                {"text": "The sun rose above the horizon.", "translation": "Güneş ufkun üzerinden doğdu."},
            ],
            "image_query": "sunrise horizon",
            "image_queries": ["sunrise horizon"],
            "image_prompt": "",
            "cached": False,
        }

    monkeypatch.setattr(enrichment_service, "generate_card_image", fake_generate_image)
    monkeypatch.setattr(enrichment_service, "search_images", fake_search_images)
    monkeypatch.setattr(enrichment_service, "enrich_with_ai", fake_enrich_with_ai)

    deck = flashcard_service.create_deck("Context Only Deck")
    card_with_img = flashcard_service.add_card(
        deck["id"],
        "horizon",
        sentence="beyond the horizon",
        meaning="ufuk",
        image_url="https://img.user.test/kept.jpg",
    )
    card_empty_img = flashcard_service.add_card(
        deck["id"],
        "beacon",
        sentence="be a beacon in the night",
        meaning="fener",
        image_url="",
    )

    with TestClient(app) as client:
        # 1) POST /api/cards/{id}/enrich even with generate_ai_image=True is strictly context-only
        r1 = client.post(
            f"/api/cards/{card_with_img['id']}/enrich",
            json={"overwrite_meaning": True, "generate_ai_image": True},
        )
        assert r1.status_code == 200
        b1 = r1.json()
        assert b1["card"]["meaning"] == "ufuk çizgisi (şarkı bağlamı)"
        assert b1["card"]["details"] == "Şarkıda yeni bir başlangıcı simgeler."
        assert b1["card"]["image_url"] == "https://img.user.test/kept.jpg"
        assert b1["images"] == []

        r2 = client.post(f"/api/cards/{card_empty_img['id']}/enrich", json={"overwrite_meaning": True})
        assert r2.status_code == 200
        assert r2.json()["card"]["image_url"] == ""
        assert r2.json()["images"] == []

        # 2) GET /api/enrichment/word (popover 'AI ile Detaylandır') is strictly context-only
        r_word = client.get(
            "/api/enrichment/word",
            params={"word": "horizon", "sentence": "beyond the horizon", "artist": "Coldplay", "title": "Song"},
        )
        assert r_word.status_code == 200
        bw = r_word.json()
        assert bw["meaning"] == "ufuk çizgisi (şarkı bağlamı)"
        assert bw["details"] == "Şarkıda yeni bir başlangıcı simgeler."
        assert bw["images"] == []
        assert bw["image_url"] == ""

        # 3) Background auto_enrich on capture never generates AI images or overwrites image_url
        r_cap = client.post(
            "/api/cards/capture",
            json={
                "artist": "Muse",
                "title": "Starlight",
                "word": "starlight",
                "sentence": "chasing starlight",
                "meaning": "yıldız ışığı",
                "auto_enrich": True,
            },
        )
        assert r_cap.status_code == 201
        cap_card = db.get_card(r_cap.json()["card"]["id"])
        assert cap_card["image_url"] == ""
        assert cap_card["details"] == "Şarkıda yeni bir başlangıcı simgeler."

        # Zero AI image generations and zero web image searches across all Detaylandır / auto-enrich paths!
        assert len(ai_image_calls) == 0
        assert len(web_image_calls) == 0

        # 4) GET /api/enrichment/images returns web images only (does not auto-inject local AI images)
        r_imgs = client.get("/api/enrichment/images", params={"q": "horizon"})
        assert r_imgs.status_code == 200
        urls = [img["url"] for img in r_imgs.json()["images"]]
        assert urls == ["https://img.web.test/horizon.jpg"]
        assert len(ai_image_calls) == 0

        # 5) ONLY explicit 'AI Görsel Üret' endpoints invoke generate_card_image
        r_gen_word = client.post("/api/enrichment/images/generate", json={"word": "horizon"})
        assert r_gen_word.status_code == 200
        r_gen_card = client.post(f"/api/cards/{card_with_img['id']}/images/generate")
        assert r_gen_card.status_code == 200
        assert len(ai_image_calls) == 2


def test_bing_image_search_and_bilingual_context_queries():
    seen_bing_queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "translate.googleapis.com" in url:
            q = request.url.params.get("q", "")
            if "pencere pervaz" in q.lower():
                return httpx.Response(200, json=[[["window sill", q]]])
            if "yağmurda yürüyen" in q.lower():
                return httpx.Response(200, json=[[["lonely man walking in rain", q]]])
            return httpx.Response(200, json=[[[q, q]]])
        if "bing.com/images/async" in url:
            q = request.url.params.get("q", "")
            seen_bing_queries.append(q)
            good_meta = json.dumps(
                {
                    "turl": f"https://ts1.mm.bing.net/th?id=OIP.{len(seen_bing_queries)}",
                    "murl": "https://example.com/photo.jpg",
                    "t": f"Photo for {q}",
                }
            ).replace('"', "&quot;")
            bad_meta = json.dumps(
                {
                    "turl": "https://ts1.mm.bing.net/th?id=OIP.BAD",
                    "t": "Free clipart worksheet definition",
                }
            ).replace('"', "&quot;")
            return httpx.Response(
                200,
                text=f'<a class="iusc" m="{bad_meta}"></a><a class="iusc" m="{good_meta}"></a>',
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))

    # 1) Contextual English word + lyric sentence + Turkish meaning produces bilingual queries
    ctx = enrichment_service.search_contextual_images(
        "sill",
        sentence="Sunlight resting on the wooden window sill",
        meaning="pencere pervazı",
        lang="en",
        limit=6,
        client=client,
    )
    assert ctx["images"]
    assert all(img["source"] == "bing" for img in ctx["images"])
    assert not any("BAD" in img["url"] for img in ctx["images"])
    assert any("window sill" in q.lower() for q in ctx["queries"])
    assert any("pencere pervazı" in q.lower() for q in ctx["queries"])

    # 2) Turkish manual search query searches both Turkish and translated English
    tr_res = enrichment_service.search_contextual_images(
        "yağmurda yürüyen yalnız adam",
        limit=6,
        client=client,
    )
    assert tr_res["images"]
    assert "yağmurda yürüyen yalnız adam" in tr_res["queries"]
    assert any("lonely man walking in rain" in q.lower() for q in tr_res["queries"])
    client.close()

