"""Pure-Python dictation engine: normalization, masking, multi-language distractors & scoring."""

from __future__ import annotations

import random
import unicodedata
from typing import Any

DIFFICULTY_RATIOS: dict[str, float] = {
    "beginner": 0.10,
    "intermediate": 0.25,
    "advanced": 0.50,
    "expert": 1.00,
}

DIFFICULTY_MULTIPLIERS: dict[str, float] = {
    "beginner": 1.0,
    "intermediate": 1.5,
    "advanced": 2.2,
    "expert": 3.5,
}

ENGLISH_POOL: list[str] = [
    "about", "above", "across", "after", "again", "against", "almost", "alone", "along", "already",
    "always", "amazing", "among", "angel", "another", "answer", "around", "away", "baby", "back",
    "beautiful", "because", "become", "before", "begin", "behind", "believe", "below", "beside", "better",
    "between", "beyond", "black", "blind", "blood", "blue", "body", "born", "break", "breath",
    "breathe", "bright", "bring", "broken", "burn", "call", "came", "care", "carry", "catch",
    "change", "child", "city", "clear", "close", "clouds", "cold", "color", "come", "control",
    "could", "count", "crazy", "cross", "crowd", "cry", "dance", "dark", "darkness", "days",
    "dead", "deep", "desire", "different", "distance", "done", "door", "down", "dream", "dreams",
    "drink", "drive", "drop", "earth", "easy", "empty", "endless", "enough", "escape", "even",
    "evening", "ever", "every", "everything", "eyes", "face", "fade", "fall", "falling", "far",
    "fast", "fate", "fear", "feel", "feeling", "feet", "fight", "find", "fine", "fire",
    "first", "flame", "flash", "floor", "flower", "fly", "follow", "fool", "forever", "forget",
    "forgive", "found", "free", "freedom", "friend", "friends", "from", "front", "full", "future",
    "game", "gave", "ghost", "girl", "give", "glass", "glow", "going", "gold", "golden",
    "gone", "good", "goodbye", "grace", "gray", "great", "green", "ground", "grow", "guess",
    "hand", "hands", "happen", "happy", "hard", "hate", "have", "head", "heal", "hear",
    "heart", "heaven", "heavy", "held", "hell", "hello", "help", "here", "hero", "hide",
    "high", "hold", "home", "honest", "hope", "hour", "house", "human", "hurt", "inside",
    "into", "just", "keep", "kind", "king", "kiss", "knew", "know", "last", "late",
    "laugh", "learn", "leave", "left", "life", "light", "like", "line", "lips", "listen",
    "little", "live", "lonely", "long", "look", "lose", "lost", "loud", "love", "lover",
    "magic", "make", "matter", "maybe", "mean", "memory", "midnight", "mind", "mine", "mirror",
    "miss", "moment", "money", "moon", "more", "morning", "most", "mother", "mountain", "move",
    "music", "myself", "name", "near", "need", "never", "night", "nothing", "ocean", "once",
    "only", "open", "other", "outside", "over", "pain", "paper", "paradise", "part", "party",
    "past", "path", "peace", "people", "perfect", "picture", "piece", "place", "play", "please",
    "point", "power", "pray", "pretty", "pride", "promise", "pull", "push", "queen", "quiet",
    "rain", "reach", "ready", "real", "reason", "remember", "rest", "return", "rhythm", "ride",
    "right", "rise", "river", "road", "rock", "room", "rose", "round", "running", "rush",
    "safe", "said", "same", "save", "saying", "scared", "scream", "season", "second", "secret",
    "seems", "seen", "send", "sense", "shadow", "shake", "shame", "shape", "share", "shine",
    "should", "shout", "show", "side", "sight", "sign", "silence", "silent", "silver", "simple",
    "sing", "skin", "sleep", "slow", "small", "smile", "smoke", "snow", "soft", "somebody",
    "someday", "someone", "something", "somewhere", "song", "soon", "sorry", "soul", "sound", "space",
    "speak", "special", "speed", "spend", "spin", "spirit", "stand", "star", "stars", "start",
    "stay", "steal", "step", "still", "stone", "stop", "storm", "story", "strange", "street",
    "strong", "summer", "sunlight", "sunrise", "sunset", "sure", "sweet", "swim", "table", "take",
    "talk", "taste", "tears", "tell", "than", "thank", "that", "their", "them", "then",
    "there", "these", "they", "thing", "think", "this", "thought", "thousand", "through", "throw",
    "thunder", "time", "tired", "today", "together", "told", "tomorrow", "tonight", "touch", "town",
    "track", "train", "trouble", "true", "trust", "truth", "turn", "under", "understand", "until",
    "voice", "wait", "waiting", "wake", "walk", "wall", "want", "warm", "watch", "water",
    "wave", "ways", "weak", "wear", "week", "well", "went", "were", "what", "when",
    "where", "which", "while", "whisper", "white", "whole", "wild", "will", "wind", "window",
    "wings", "winter", "wish", "with", "within", "without", "woman", "wonder", "word", "words",
    "work", "world", "worry", "worth", "would", "wrong", "year", "years", "yesterday", "young",
]

WORD_POOLS: dict[str, list[str]] = {
    "en": ENGLISH_POOL,
    "es": [
        "amor", "vida", "noche", "tiempo", "corazon", "cielo", "mundo", "siempre", "nunca", "todo",
        "nada", "solo", "contigo", "conmigo", "quiero", "puedo", "siento", "tengo", "donde", "cuando",
        "porque", "ahora", "antes", "despues", "ojos", "manos", "boca", "alma", "fuego", "agua",
        "luz", "sombra", "sueño", "camino", "viento", "lluvia", "sol", "luna", "mar", "tierra",
        "verdad", "mentira", "dolor", "miedo", "alegria", "cancion", "musica", "bailar", "cantar", "volar",
        "llorar", "reir", "mirar", "pensar", "volver", "esperar", "olvidar", "recordar", "perder", "ganar",
    ],
    "fr": [
        "amour", "vie", "nuit", "temps", "coeur", "ciel", "monde", "toujours", "jamais", "tout",
        "rien", "seul", "avec", "sans", "dans", "pour", "mais", "comme", "quand", "encore",
        "yeux", "mains", "voix", "ame", "feu", "eau", "lumiere", "ombre", "reve", "chemin",
        "vent", "pluie", "soleil", "lune", "mer", "terre", "verite", "peine", "peur", "joie",
        "chanson", "musique", "danser", "chanter", "voler", "pleurer", "rire", "voir", "savoir", "vouloir",
    ],
    "de": [
        "liebe", "leben", "nacht", "zeit", "herz", "himmel", "welt", "immer", "niemals", "alles",
        "nichts", "allein", "zusammen", "ohne", "durch", "gegen", "wieder", "heute", "morgen", "gestern",
        "augen", "hande", "stimme", "seele", "feuer", "wasser", "licht", "schatten", "traum", "weg",
        "wind", "regen", "sonne", "mond", "meer", "erde", "wahrheit", "schmerz", "angst", "freude",
        "lied", "musik", "tanzen", "singen", "fliegen", "weinen", "lachen", "sehen", "denken", "bleiben",
    ],
    "it": [
        "amore", "vita", "notte", "tempo", "cuore", "cielo", "mondo", "sempre", "mai", "tutto",
        "niente", "solo", "insieme", "senza", "dentro", "fuori", "ancora", "oggi", "domani", "ieri",
        "occhi", "mani", "voce", "anima", "fuoco", "acqua", "luce", "ombra", "sogno", "strada",
        "vento", "pioggia", "sole", "luna", "mare", "terra", "verita", "dolore", "paura", "gioia",
        "canzone", "musica", "ballare", "cantare", "volare", "piangere", "ridere", "vedere", "pensare", "restare",
    ],
    "pt": [
        "amor", "vida", "noite", "tempo", "coracao", "ceu", "mundo", "sempre", "nunca", "tudo",
        "nada", "sozinho", "contigo", "comigo", "quero", "posso", "sinto", "tenho", "onde", "quando",
        "olhos", "maos", "voz", "alma", "fogo", "agua", "luz", "sombra", "sonho", "caminho",
        "vento", "chuva", "sol", "lua", "mar", "terra", "verdade", "dor", "medo", "alegria",
        "cancao", "musica", "dancar", "cantar", "voar", "chorar", "rir", "olhar", "pensar", "voltar",
    ],
    "tr": [
        "ask", "hayat", "gece", "zaman", "kalp", "gokyuzu", "dunya", "her", "sehir", "hic",
        "yalniz", "seninle", "benimle", "istiyorum", "biliyorum", "nerede", "neden", "simdi", "yarin", "dun",
        "gozler", "eller", "sesin", "ruhum", "ates", "yagmur", "gunes", "ay", "deniz", "yol",
        "ruzgar", "isik", "golge", "ruya", "sarki", "muzik", "dans", "gulmek", "aglamak", "donmek",
        "beklemek", "unutmak", "hatirlamak", "sevmek", "gitmek", "kalmak", "bakmak", "duymak", "soylemek", "gelmek",
    ],
}


def normalize(s: str, *, strip_accents: bool = True) -> str:
    """Normalize a word for case/punctuation-insensitive comparison.

    Matches frontend `normalize()` identically:
    don't -> dont, Dont -> dont, DON'T -> dont, Hello, -> hello, "" -> "", !!! -> "",
    rock'n'roll -> rocknroll, 1990s -> 1990s.
    """
    if not s:
        return ""
    text = s.replace("İ", "i").replace("I", "i").replace("ı", "i").replace("ß", "ss")
    text = text.lower()
    if strip_accents:
        decomposed = unicodedata.normalize("NFKD", text)
        text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return "".join(ch for ch in text if ch.isalnum())


def _has_alpha(word_norm: str) -> bool:
    return any(ch.isalpha() for ch in word_norm)


def tokenize(line: str) -> tuple[list[str], bool]:
    """Split a lyric line into whitespace-delimited tokens and indicate if it should be skipped."""
    raw = (line or "").strip()
    if not raw:
        return [], True
    tokens = raw.split()
    has_playable_word = any(_has_alpha(normalize(tok)) for tok in tokens)
    return tokens, not has_playable_word


def pick_masked(
    words: list[str],
    ratio: float,
    rng: random.Random | None = None,
) -> set[int]:
    """Select indices of words to mask for a single line."""
    r = rng or random.Random()
    if ratio <= 0 or not words:
        return set()

    eligible_all = [i for i, w in enumerate(words) if _has_alpha(normalize(w))]
    if not eligible_all:
        return set()

    if ratio >= 1.0:
        return set(eligible_all)

    eligible_multi = [i for i in eligible_all if len(normalize(words[i])) > 1]
    pool = eligible_multi if eligible_multi else eligible_all

    count = max(1, round(ratio * len(pool)))
    count = min(count, len(pool))
    return set(r.sample(pool, count))


def _clean_display_word(word: str) -> str:
    """Strip leading/trailing punctuation for clean choice labels while keeping internal apostrophes."""
    stripped = word.strip(".,!?;:\"'()[]{}<>…—–-♪♫")
    return stripped or word


def make_options(
    answer: str,
    song_words: list[str],
    rng: random.Random | None = None,
    language: str = "en",
) -> list[str]:
    """Build 4 unique choices (1 correct + 3 distractors) in random order."""
    r = rng or random.Random()
    ans_display = _clean_display_word(answer)
    ans_norm = normalize(ans_display)

    song_candidates: list[str] = []
    seen_norms: set[str] = {ans_norm}
    for w in song_words:
        clean = _clean_display_word(w)
        wn = normalize(clean)
        if len(wn) >= 2 and _has_alpha(wn) and wn not in seen_norms:
            seen_norms.add(wn)
            song_candidates.append(clean)

    distractors: list[str] = []
    if song_candidates:
        take = min(3, len(song_candidates))
        distractors.extend(r.sample(song_candidates, take))

    if len(distractors) < 3:
        pool = WORD_POOLS.get((language or "en").lower(), ENGLISH_POOL)

        def _dedup(source: list[str]) -> list[str]:
            out: list[str] = []
            local_seen = set(seen_norms)
            for w in source:
                wn = normalize(w)
                if len(wn) >= 2 and wn not in local_seen:
                    local_seen.add(wn)
                    out.append(w)
            return out

        fallback_candidates = _dedup(pool)
        if len(fallback_candidates) < 3 - len(distractors):
            fallback_candidates = _dedup(ENGLISH_POOL)
        need = 3 - len(distractors)
        if fallback_candidates:
            picked = r.sample(fallback_candidates, min(need, len(fallback_candidates)))
            distractors.extend(picked)

    options = [ans_display] + distractors[:3]
    r.shuffle(options)
    return options


def prepare(
    lines: list[str],
    difficulty: str,
    rng: random.Random | None = None,
    language: str = "en",
    mode: str = "write",
) -> dict[str, Any]:
    """Prepare dictation masks and choice options for an entire song."""
    diff = (difficulty or "").lower().strip()
    if diff not in DIFFICULTY_RATIOS:
        raise ValueError(f"Unsupported difficulty: {difficulty}")

    r = rng or random.Random()
    ratio = 0.0 if (mode or "").lower() == "karaoke" else DIFFICULTY_RATIOS[diff]

    tokenized_lines: list[tuple[list[str], bool]] = [tokenize(line) for line in lines]
    all_song_words: list[str] = [
        tok for tokens, skip in tokenized_lines if not skip for tok in tokens
    ]

    prepared_lines: list[dict[str, Any]] = []
    total_gaps = 0

    for tokens, skip in tokenized_lines:
        if skip:
            prepared_lines.append(
                {
                    "skipped": True,
                    "words": [
                        {
                            "text": tok,
                            "norm": normalize(tok),
                            "masked": False,
                            "options": None,
                        }
                        for tok in tokens
                    ],
                }
            )
            continue

        masked_indices = pick_masked(tokens, ratio, r)
        word_entries: list[dict[str, Any]] = []
        for idx, tok in enumerate(tokens):
            is_masked = idx in masked_indices
            if is_masked:
                total_gaps += 1
            word_entries.append(
                {
                    "text": tok,
                    "norm": normalize(tok),
                    "masked": is_masked,
                    "options": make_options(tok, all_song_words, r, language=language) if is_masked else None,
                }
            )
        prepared_lines.append({"skipped": False, "words": word_entries})

    return {"lines": prepared_lines, "total_gaps": total_gaps}


def compute_grade(accuracy: float, skips: int = 0) -> str:
    if accuracy >= 98.0 and skips == 0:
        return "S"
    if accuracy >= 90.0:
        return "A"
    if accuracy >= 78.0:
        return "B"
    if accuracy >= 60.0:
        return "C"
    return "D"


def compute_score(
    *,
    hits: int,
    mistakes: int,
    skips: int,
    max_combo: int,
    difficulty: str,
    speed_bonus: int = 0,
) -> dict[str, Any]:
    mult = DIFFICULTY_MULTIPLIERS.get(difficulty.lower(), 1.0)
    raw = hits * 100 + max_combo * 25 + speed_bonus - mistakes * 20 - skips * 50
    score = max(0, int(round(raw * mult)))
    attempts = hits + mistakes + skips
    accuracy = round((hits / attempts) * 100.0, 1) if attempts > 0 else 100.0
    grade = compute_grade(accuracy, skips=skips)
    return {
        "score": score,
        "accuracy": accuracy,
        "grade": grade,
    }
