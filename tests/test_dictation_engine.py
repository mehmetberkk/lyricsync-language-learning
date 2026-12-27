"""Tests for src/dictation_engine.py normalization, masking, options, and scoring."""

from __future__ import annotations

import random

import pytest

from src import dictation_engine as de


NORMALIZE_VECTORS: list[tuple[str, str]] = [
    ("don't", "dont"),
    ("Dont", "dont"),
    ("DON'T", "dont"),
    ("dont", "dont"),
    ("Hello,", "hello"),
    ("", ""),
    ("!!!", ""),
    ("rock'n'roll", "rocknroll"),
    ("1990s", "1990s"),
    ("corazón", "corazon"),
    ("şarkı", "sarki"),
    ("İstanbul", "istanbul"),
    ("Straße", "strasse"),
]


@pytest.mark.parametrize("raw,expected", NORMALIZE_VECTORS)
def test_normalize_vectors(raw: str, expected: str):
    assert de.normalize(raw) == expected


def test_normalize_preserve_accents_option():
    assert de.normalize("corazón", strip_accents=False) == "corazón"
    assert de.normalize("corazón", strip_accents=True) == "corazon"


@pytest.mark.parametrize(
    "line,expected_skip",
    [
        ("", True),
        ("   \t  ", True),
        ("123 456 789", True),
        ("!!! ??? ...", True),
        ("♪ ♫ —", True),
        ("Hello world 1990s", False),
        ("A", False),
    ],
)
def test_tokenize_skips_unplayable_lines(line: str, expected_skip: bool):
    tokens, skip = de.tokenize(line)
    assert skip is expected_skip
    if not line.strip():
        assert tokens == []
    else:
        assert tokens == line.strip().split()


def test_difficulty_ratios_constants():
    assert de.DIFFICULTY_RATIOS == {
        "beginner": 0.10,
        "intermediate": 0.25,
        "advanced": 0.50,
        "expert": 1.00,
    }


@pytest.mark.parametrize(
    "difficulty,expected_count",
    [
        ("beginner", 1),       # round(0.10 * 10) = 1
        ("intermediate", 2),   # round(0.25 * 10) = 2 (Python banker's rounding)
        ("advanced", 5),       # round(0.50 * 10) = 5
        ("expert", 10),        # 100% of all 10 eligible words
    ],
)
def test_pick_masked_respects_difficulty_ratios(difficulty: str, expected_count: int):
    words = [
        "alpha", "bravo", "charlie", "delta", "echo",
        "foxtrot", "golf", "hotel", "india", "juliet",
    ]
    ratio = de.DIFFICULTY_RATIOS[difficulty]
    masked = de.pick_masked(words, ratio, rng=random.Random(42))
    assert len(masked) == expected_count


def test_pick_masked_at_least_one_word_on_short_line():
    words = ["hello", "world"]
    masked = de.pick_masked(words, 0.10, rng=random.Random(7))
    assert len(masked) >= 1
    assert masked.issubset({0, 1})


def test_pick_masked_excludes_one_letter_words_with_fallback():
    # When multi-letter words exist, 1-letter words are excluded below 100%
    words = ["I", "a", "dream", "o"]
    for seed in range(25):
        masked = de.pick_masked(words, 0.50, rng=random.Random(seed))
        assert masked == {2}

    # When ONLY 1-letter words exist, falls back to eligible_all
    only_single = ["I", "a", "o"]
    masked_fallback = de.pick_masked(only_single, 0.10, rng=random.Random(1))
    assert len(masked_fallback) == 1
    assert masked_fallback.issubset({0, 1, 2})

    # Expert (ratio=1.0) masks all alphabetic words including 1-letter words, skips numbers/punct
    mixed = ["I", "love", "1999", "!!!"]
    assert de.pick_masked(mixed, 1.0, rng=random.Random(1)) == {0, 1}


def test_make_options_four_unique_choices_and_no_duplicate_norm():
    song_words = ["hello,", "world!", "dream", "night", "fire", "HELLO", "star"]
    rng = random.Random(123)
    options = de.make_options("Hello!", song_words, rng=rng, language="en")

    assert len(options) == 4
    norms = [de.normalize(opt) for opt in options]
    assert len(set(norms)) == 4
    assert "hello" in norms


def test_make_options_falls_back_to_english_pool_when_song_words_scarce():
    # Only the answer itself is in song_words -> must pull 3 distractors from pool
    options = de.make_options("unique", ["unique"], rng=random.Random(99), language="en")
    assert len(options) == 4
    norms = [de.normalize(opt) for opt in options]
    assert len(set(norms)) == 4
    assert "unique" in norms
    english_norms = {de.normalize(w) for w in de.ENGLISH_POOL}
    distractors = [n for n in norms if n != "unique"]
    assert all(d in english_norms for d in distractors)

    # Unknown language also falls back to ENGLISH_POOL
    options_unknown = de.make_options("mystery", [], rng=random.Random(5), language="zz")
    assert len(options_unknown) == 4
    assert "mystery" in [de.normalize(o) for o in options_unknown]


def test_make_options_random_answer_position_distribution():
    song_words = ["dream", "night", "light", "heart", "world", "sound"]
    rng = random.Random(2026)
    positions: set[int] = set()
    for _ in range(80):
        opts = de.make_options("dream", song_words, rng=rng, language="en")
        idx = [de.normalize(o) for o in opts].index("dream")
        positions.add(idx)
    # Answer should appear in all 4 positions across 80 trials
    assert positions == {0, 1, 2, 3}


def test_prepare_schema_modes_and_invalid_difficulty():
    lines = [
        "Is this the real life",
        "123 456",
        "Caught in a landslide",
        "",
    ]

    res_write = de.prepare(lines, "intermediate", rng=random.Random(1), mode="write")
    assert "lines" in res_write and "total_gaps" in res_write
    assert len(res_write["lines"]) == 4
    assert res_write["lines"][0]["skipped"] is False
    assert res_write["lines"][1]["skipped"] is True
    assert res_write["lines"][2]["skipped"] is False
    assert res_write["lines"][3]["skipped"] is True
    assert res_write["total_gaps"] >= 2

    counted_gaps = 0
    for line_obj in res_write["lines"]:
        for w in line_obj["words"]:
            assert set(w.keys()) == {"text", "norm", "masked", "options"}
            if w["masked"]:
                counted_gaps += 1
                assert isinstance(w["options"], list) and len(w["options"]) == 4
            else:
                assert w["options"] is None
    assert counted_gaps == res_write["total_gaps"]

    # Choice mode prepares options for masked words
    res_choice = de.prepare(lines, "advanced", rng=random.Random(2), mode="choice")
    assert res_choice["total_gaps"] >= 2

    # Karaoke mode masks nothing
    res_karaoke = de.prepare(lines, "expert", rng=random.Random(3), mode="karaoke")
    assert res_karaoke["total_gaps"] == 0
    for line_obj in res_karaoke["lines"]:
        for w in line_obj["words"]:
            assert w["masked"] is False
            assert w["options"] is None

    # Invalid difficulty raises ValueError
    with pytest.raises(ValueError):
        de.prepare(lines, "impossible")


def test_compute_score_and_grades():
    # Perfect expert score -> Grade S
    perfect = de.compute_score(
        hits=20, mistakes=0, skips=0, max_combo=20, difficulty="expert", speed_bonus=100
    )
    assert perfect["accuracy"] == 100.0
    assert perfect["grade"] == "S"
    assert perfect["score"] == int(round((20 * 100 + 20 * 25 + 100) * 3.5))

    # 98%+ accuracy WITH a skip cannot get S -> gets A
    assert de.compute_grade(98.5, skips=1) == "A"
    assert de.compute_grade(98.0, skips=0) == "S"
    assert de.compute_grade(90.0, skips=0) == "A"
    assert de.compute_grade(78.0, skips=0) == "B"
    assert de.compute_grade(60.0, skips=0) == "C"
    assert de.compute_grade(59.9, skips=0) == "D"

    # Heavy mistakes/skips clamp score at 0 (never negative)
    poor = de.compute_score(
        hits=0, mistakes=10, skips=5, max_combo=0, difficulty="beginner"
    )
    assert poor["score"] == 0
    assert poor["accuracy"] == 0.0
    assert poor["grade"] == "D"

    # Zero attempts (e.g. finished immediately) must NOT earn Grade S or 100%
    empty = de.compute_score(
        hits=0, mistakes=0, skips=0, max_combo=0, difficulty="advanced"
    )
    assert empty["score"] == 0
    assert empty["accuracy"] == 0.0
    assert empty["grade"] == "D"
