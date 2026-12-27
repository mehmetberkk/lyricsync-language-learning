"""Tests for src/quiz_service.py and /api/quiz/* endpoints."""

from __future__ import annotations

import random

from fastapi.testclient import TestClient

from src import api, db, flashcard_service, quiz_service


def test_evaluate_meaning_exact_ascii_fuzzy_stem_and_explanation_keywords():
    details = (
        "İsim: çökme, durgunluk, ani düşüş, düşme · "
        "Fiil: çökmek, birden düşmek, pat diye düşmek, kaymak\n"
        "(noun) A heavy or helpless collapse; a period of poor activity or performance."
    )

    # Exact & Turkish-ASCII normalized
    r1 = quiz_service.evaluate_answer("Çöküş", word="slump", meaning="Çöküş", details=details)
    assert r1["accepted"] is True
    assert r1["verdict"] == "exact"

    r2 = quiz_service.evaluate_answer("cokus", word="slump", meaning="Çöküş", details=details)
    assert r2["accepted"] is True
    assert r2["verdict"] == "exact"

    # Synonym from details line
    r3 = quiz_service.evaluate_answer("durgunluk", word="slump", meaning="Çöküş", details=details)
    assert r3["accepted"] is True

    r4 = quiz_service.evaluate_answer("ani dusus", word="slump", meaning="Çöküş", details=details)
    assert r4["accepted"] is True

    # Small typo (fuzzy)
    r5 = quiz_service.evaluate_answer("durgunlk", word="slump", meaning="Çöküş", details=details)
    assert r5["accepted"] is True
    assert r5["verdict"] in ("close", "keyword")

    # Turkish stem variation
    r6 = quiz_service.evaluate_answer(
        "dayaniklilik",
        word="resilient",
        meaning="dayanıklı, dirençli",
        details="Zorluklar karşısında çabuk toparlanan ve direnç gösteren.",
    )
    assert r6["accepted"] is True

    # Multiple keywords from explanation (even when not typing exact primary meaning)
    r7 = quiz_service.evaluate_answer(
        "zorluklar karsisinda toparlanan direnc gosteren",
        word="resilient",
        meaning="dayanıklı",
        details="Zorluklar karşısında çabuk toparlanan ve direnç gösteren kişi.",
    )
    assert r7["accepted"] is True
    assert r7["verdict"] == "keyword"
    assert len(r7["matched_words"]) >= 2

    # Multi-word explanation phrase with partial keyword overlap
    r8 = quiz_service.evaluate_answer(
        "birden dusme ve durgunluk",
        word="slump",
        meaning="Çöküş",
        details=details,
    )
    assert r8["accepted"] is True


def test_evaluate_meaning_rejects_wrong_stopwords_and_target_word_echo():
    details = (
        "İsim: çökme, durgunluk, ani düşüş · Fiil: çökmek\n"
        "(noun) A slump is a sudden fall in performance."
    )

    # Typing the English target word itself should NOT count as knowing Turkish meaning
    r_echo = quiz_service.evaluate_answer("slump", word="slump", meaning="Çöküş", details=details)
    assert r_echo["accepted"] is False

    # Unrelated answers rejected
    r_wrong = quiz_service.evaluate_answer("araba sürmek", word="slump", meaning="Çöküş", details=details)
    assert r_wrong["accepted"] is False
    assert r_wrong["verdict"] == "wrong"

    # Empty / pure punctuation / single character rejected
    assert quiz_service.evaluate_answer("", word="slump", meaning="Çöküş")["accepted"] is False
    assert quiz_service.evaluate_answer("a", word="slump", meaning="Çöküş")["accepted"] is False
    assert quiz_service.evaluate_answer("...", word="slump", meaning="Çöküş")["accepted"] is False

    # Pure stopwords rejected
    assert (
        quiz_service.evaluate_answer("ve bir için olan", word="slump", meaning="Çöküş", details=details)[
            "accepted"
        ]
        is False
    )


def test_evaluate_word_direction_exact_typo_and_wrong():
    r_exact = quiz_service.evaluate_answer(
        "resilient", word="resilient", meaning="dayanıklı", direction="word"
    )
    assert r_exact["accepted"] is True
    assert r_exact["verdict"] == "exact"

    r_typo = quiz_service.evaluate_answer(
        "resilent", word="resilient", meaning="dayanıklı", direction="word"
    )
    assert r_typo["accepted"] is True
    assert r_typo["verdict"] == "close"

    r_wrong = quiz_service.evaluate_answer(
        "umbrella", word="resilient", meaning="dayanıklı", direction="word"
    )
    assert r_wrong["accepted"] is False


def test_get_quiz_cards_deduplicates_mirrored_cards_and_builds_choices():
    d1 = flashcard_service.create_deck("Song Deck", kind="song")
    d2 = flashcard_service.create_deck("Playlist Deck", kind="playlist")

    # Same word in two decks: d2 copy is richer (has details) -> should pick d2 copy once
    flashcard_service.add_card(d1["id"], "slump", meaning="çöküş")
    flashcard_service.add_card(d2["id"], "slump", meaning="çöküş", details="İsim: durgunluk, ani düşüş")

    # Additional cards for 4-option multiple choice
    flashcard_service.add_card(d1["id"], "hump", meaning="kambur")
    flashcard_service.add_card(d1["id"], "resilient", meaning="dayanıklı")
    flashcard_service.add_card(d1["id"], "breakthrough", meaning="büyük atılım")
    # Card without meaning or details should be skipped
    flashcard_service.add_card(d1["id"], "mystery", meaning="", details="")

    all_quiz = quiz_service.get_quiz_cards(deck_id=None, rng=random.Random(42))
    assert all_quiz["total_unique_cards"] == 5
    assert all_quiz["quizzable_count"] == 4
    assert all_quiz["skipped_no_meaning"] == 1
    assert len(all_quiz["cards"]) == 4

    slump_card = next(c for c in all_quiz["cards"] if c["word_norm"] == "slump")
    assert "durgunluk" in slump_card["details"]
    assert len(slump_card["choices"]) == 4
    assert "çöküş" in slump_card["choices"]


def test_quiz_api_endpoints():
    with TestClient(api.app) as client:
        d = client.post("/api/decks", json={"name": "Quiz API Deck"}).json()
        c = client.post(
            f"/api/decks/{d['id']}/cards",
            json={
                "word": "breakthrough",
                "meaning": "büyük atılım, çığır açıcı gelişme",
                "details": "Uzun uğraşlar sonucu elde edilen önemli ilerleme ve buluş.",
            },
        ).json()

        r_cards = client.get("/api/quiz/cards", params={"deck_id": d["id"]})
        assert r_cards.status_code == 200
        assert r_cards.json()["quizzable_count"] == 1

        r_ok = client.post(
            "/api/quiz/check",
            json={"card_id": c["id"], "answer": "onemli ilerleme ve bulus", "direction": "meaning"},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["accepted"] is True

        r_bad = client.post(
            "/api/quiz/check",
            json={"card_id": c["id"], "answer": "kahve fincanı", "direction": "meaning"},
        )
        assert r_bad.status_code == 200
        assert r_bad.json()["accepted"] is False

        assert (
            client.post(
                "/api/quiz/check",
                json={"card_id": c["id"], "answer": "test", "direction": "invalid"},
            ).status_code
            == 422
        )
