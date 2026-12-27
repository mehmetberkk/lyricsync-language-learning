"""Flashcard Quiz Game engine with Turkish-aware fuzzy & keyword meaning evaluation."""

from __future__ import annotations

import difflib
import random
import re
import unicodedata
from typing import Any

from src import db, flashcard_service

# Common Turkish + English function words ignored during keyword coverage checks
STOPWORDS: set[str] = {
    # Turkish
    "ve", "veya", "ya", "da", "de", "bir", "bu", "su", "o", "ile", "icin", "olan", "olarak",
    "gibi", "cok", "daha", "en", "ki", "mi", "mu", "sey", "sekilde", "halde", "kadar", "uzere",
    "gore", "ancak", "fakat", "ama", "ise", "her", "hic", "hem", "ne", "kim", "nasil", "neden",
    "kendi", "biri", "birini", "birine", "birinin", "birsey", "birisi", "etmek", "olmak",
    "yapmak", "edilmek", "olunan", "edilen", "vermek", "almak", "gelmek", "gitmek", "kullanilir",
    "anlaminda", "anlamina", "anlami", "demek", "durum", "durumu", "durumda",
    # POS labels
    "isim", "fiil", "sifat", "zarf", "unlem", "baglac", "edat", "zamir", "deyim", "mecaz",
    "argo", "noun", "verb", "adj", "adjective", "adverb", "pronoun", "preposition",
    # English
    "a", "an", "the", "of", "in", "on", "to", "for", "with", "from", "by", "at", "as", "is",
    "are", "was", "were", "be", "been", "being", "or", "and", "that", "this", "it", "its",
    "when", "which", "who", "into", "out", "up", "down", "over", "under", "about", "after",
    "before", "some", "any", "not", "no", "so", "if", "than", "then", "also", "very", "more",
    "most", "such", "used", "especially", "someone", "something", "person", "thing",
}

_PAREN_RE = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_POS_PREFIX_RE = re.compile(
    r"^(?:isim|fiil|sıfat|sifat|zarf|ünlem|unlem|bağlaç|baglac|edat|zamir|deyim|not|ipucu|"
    r"noun|verb|adjective|adverb|adj|adv)\s*[:\-]\s*",
    re.IGNORECASE,
)
_SEGMENT_SPLIT_RE = re.compile(r"[,;/|·\n—–]+|\s+-\s+|\b(?:veya|ya da)\b", re.IGNORECASE)
_EN_DEF_LINE_RE = re.compile(r"^\((?:noun|verb|adjective|adverb|interjection|preposition|conjunction)\)", re.IGNORECASE)

_TR_SUFFIXES: tuple[str, ...] = (
    "lasmak", "lesmek", "lastirmak", "lestirmek",
    "masi", "mesi", "mayi", "meyi", "maya", "meye", "mak", "mek",
    "lari", "leri", "lar", "ler",
    "lik", "luk", "cik", "cuk", "siz", "suz",
    "iyor", "uyor", "yor",
    "dan", "den", "tan", "ten", "dir", "dur", "tir", "tur",
    "mis", "mus", "sin", "sun",
    "ma", "me", "li", "lu", "ci", "cu",
    "da", "de", "ta", "te", "ya", "ye", "in", "un", "di", "du", "ti", "tu",
    "is", "us",
)


def normalize_text(text: str) -> str:
    """Lowercase, map Turkish letters to ASCII equivalents, strip accents and punctuation."""
    if not text:
        return ""
    s = (
        text.replace("İ", "i")
        .replace("I", "i")
        .replace("ı", "i")
        .replace("Ğ", "g")
        .replace("ğ", "g")
        .replace("Ü", "u")
        .replace("ü", "u")
        .replace("Ş", "s")
        .replace("ş", "s")
        .replace("Ö", "o")
        .replace("ö", "o")
        .replace("Ç", "c")
        .replace("ç", "c")
        .replace("ß", "ss")
        .lower()
    )
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    return " ".join(s.split())


def stem_tr(word: str) -> str:
    """Lightweight Turkish suffix stripper (keeps stem >= 3 chars)."""
    w = normalize_text(word).replace(" ", "")
    if len(w) <= 3:
        return w
    for _ in range(2):
        changed = False
        for suf in _TR_SUFFIXES:
            if w.endswith(suf) and len(w) - len(suf) >= 3:
                w = w[: -len(suf)]
                changed = True
                break
        if not changed:
            break
    return w


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def string_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    seq = difflib.SequenceMatcher(None, a, b).ratio()
    max_len = max(len(a), len(b))
    lev = 1.0 - (levenshtein(a, b) / max_len) if max_len > 0 else 0.0
    return max(seq, lev)


def words_match(user_word: str, ref_word: str) -> bool:
    """Return True if two normalized words match via exact, Turkish stem, prefix, or typo tolerance."""
    if not user_word or not ref_word:
        return False
    if user_word == ref_word:
        return True

    su = stem_tr(user_word)
    sr = stem_tr(ref_word)
    if len(su) >= 3 and su == sr:
        return True

    # Shared stem prefix for Turkish inflections (e.g. 'dayanik' vs 'dayaniklilik', 'cozum' vs 'coz')
    min_s = min(len(su), len(sr))
    max_s = max(len(su), len(sr))
    if min_s >= 4 and (su.startswith(sr) or sr.startswith(su)) and (min_s / max_s) >= 0.62:
        return True

    # Fuzzy typo tolerance for words >= 4 chars
    min_w = min(len(user_word), len(ref_word))
    max_w = max(len(user_word), len(ref_word))
    if min_w >= 4:
        dist = levenshtein(user_word, ref_word)
        if dist <= 1 and max_w >= 4:
            return True
        if dist <= 2 and max_w >= 7:
            return True
        if string_similarity(user_word, ref_word) >= 0.78:
            return True

    if min_s >= 4 and string_similarity(su, sr) >= 0.80:
        return True

    return False


def _content_words(text: str, *, exclude: set[str] | None = None) -> list[str]:
    norm = normalize_text(text)
    if not norm:
        return []
    ex = exclude or set()
    tokens = [t for t in norm.split() if len(t) >= 2 and t not in STOPWORDS and t not in ex]
    if not tokens:
        tokens = [t for t in norm.split() if len(t) >= 2 and t not in ex]
    # Preserve order while deduplicating
    seen: set[str] = set()
    out: list[str] = []
    for tok in tokens:
        if tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out


def _extract_segments(text: str, *, max_words: int | None = None) -> list[str]:
    if not text or not text.strip():
        return []
    cleaned = _PAREN_RE.sub(" ", text)
    segments: list[str] = []
    seen: set[str] = set()
    for raw_seg in _SEGMENT_SPLIT_RE.split(cleaned):
        seg = _POS_PREFIX_RE.sub("", raw_seg.strip()).strip(" .:-–—\"'“”")
        norm = normalize_text(seg)
        if not norm or len(norm) < 2:
            continue
        if max_words is not None and len(norm.split()) > max_words:
            continue
        if norm not in seen:
            seen.add(norm)
            segments.append(seg)
    return segments


def _split_details_turkish_and_all(details: str) -> tuple[list[str], str]:
    """Extract concise Turkish synonym segments (e.g. `İsim: ... · Fiil: ...`) and full details text."""
    if not details or not details.strip():
        return [], ""
    syn_segments: list[str] = []
    seen: set[str] = set()
    for line in details.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        # English dictionary definition lines start with `(noun)` / `(verb)` — keep in full explanation, not as short synonyms
        if _EN_DEF_LINE_RE.match(stripped):
            continue
        for seg in _extract_segments(stripped, max_words=5):
            norm = normalize_text(seg)
            if norm and norm not in seen:
                seen.add(norm)
                syn_segments.append(seg)
    return syn_segments, details


def _fuzzy_match_segment(user_norm: str, seg_norm: str) -> tuple[bool, float]:
    if not user_norm or not seg_norm:
        return False, 0.0
    if user_norm == seg_norm:
        return True, 1.0
    sim = string_similarity(user_norm, seg_norm)
    min_len = min(len(user_norm), len(seg_norm))
    max_len = max(len(user_norm), len(seg_norm))
    dist = levenshtein(user_norm, seg_norm)

    if min_len >= 4 and dist <= 1:
        return True, max(sim, 0.85)
    if min_len >= 7 and dist <= 2:
        return True, max(sim, 0.80)
    if min_len >= 3 and sim >= 0.76:
        return True, sim
    if max_len >= 8 and min_len >= 5 and sim >= 0.72:
        return True, sim
    return False, sim


def evaluate_answer(
    user_answer: str,
    *,
    word: str,
    meaning: str = "",
    details: str = "",
    direction: str = "meaning",
) -> dict[str, Any]:
    """Evaluate a quiz answer with Turkish-aware fuzzy + explanation keyword matching.

    direction:
      - 'meaning': user is shown the foreign `word` and types its Turkish meaning/explanation.
      - 'word': user is shown the Turkish `meaning` and types the foreign `word`.
    """
    raw_input = (user_answer or "").strip()
    user_norm = normalize_text(raw_input)
    expected_primary = (meaning or "").strip() if direction == "meaning" else (word or "").strip()

    if not user_norm or len(user_norm) < 2:
        return {
            "accepted": False,
            "verdict": "wrong",
            "similarity_pct": 0,
            "matched_words": [],
            "matched_target": "",
            "expected": expected_primary,
            "feedback": "Lütfen bir cevap yazın.",
        }

    # --- Direction 2: Typing the foreign word (TR -> EN) ---
    if direction == "word":
        target_norm = normalize_text(word)
        if not target_norm:
            return {
                "accepted": False,
                "verdict": "wrong",
                "similarity_pct": 0,
                "matched_words": [],
                "matched_target": "",
                "expected": word,
                "feedback": "Kartta hedef kelime eksik.",
            }
        if user_norm == target_norm:
            return {
                "accepted": True,
                "verdict": "exact",
                "similarity_pct": 100,
                "matched_words": [word],
                "matched_target": word,
                "expected": word,
                "feedback": "Tam doğru!",
            }
        sim = string_similarity(user_norm, target_norm)
        dist = levenshtein(user_norm, target_norm)
        if (len(target_norm) >= 4 and dist <= 1) or (len(target_norm) >= 7 and dist <= 2) or (len(user_norm) >= 3 and sim >= 0.80):
            pct = int(round(sim * 100))
            return {
                "accepted": True,
                "verdict": "close",
                "similarity_pct": pct,
                "matched_words": [word],
                "matched_target": word,
                "expected": word,
                "feedback": f"Çok yakın ({pct}%) — Doğru kabul edildi! Asıl yazım: {word}",
            }
        return {
            "accepted": False,
            "verdict": "wrong",
            "similarity_pct": int(round(sim * 100)),
            "matched_words": [],
            "matched_target": "",
            "expected": word,
            "feedback": f"Doğru kelime: {word}",
        }

    # --- Direction 1: Typing the Turkish meaning / explanation (EN -> TR) ---
    word_exclude = set(normalize_text(word).split())
    meaning_segments = _extract_segments(meaning)
    detail_synonyms, full_details = _split_details_turkish_and_all(details)

    # Include full meaning itself as a candidate target
    primary_targets = list(meaning_segments)
    if meaning.strip() and normalize_text(meaning) not in {normalize_text(s) for s in primary_targets}:
        primary_targets.insert(0, meaning.strip())

    all_synonym_targets = [(seg, "meaning") for seg in primary_targets] + [
        (seg, "details") for seg in detail_synonyms if normalize_text(seg) not in {normalize_text(s) for s in primary_targets}
    ]

    # 1) Exact normalized match against meaning or synonym segments
    for seg, src in all_synonym_targets:
        seg_norm = normalize_text(seg)
        if not seg_norm or seg_norm in word_exclude:
            continue
        if user_norm == seg_norm:
            return {
                "accepted": True,
                "verdict": "exact",
                "similarity_pct": 100,
                "matched_words": [seg],
                "matched_target": seg,
                "expected": expected_primary or seg,
                "feedback": "Tam doğru!" if src == "meaning" else f"Doğru! Açıklamadaki anlamla eşleşti: “{seg}”",
            }

    # 2) Close fuzzy string match against any synonym segment
    best_fuzzy_sim = 0.0
    best_fuzzy_seg = ""
    best_fuzzy_ok = False
    for seg, _src in all_synonym_targets:
        seg_norm = normalize_text(seg)
        if not seg_norm or seg_norm in word_exclude:
            continue
        ok, sim = _fuzzy_match_segment(user_norm, seg_norm)
        if sim > best_fuzzy_sim:
            best_fuzzy_sim = sim
            best_fuzzy_seg = seg
            best_fuzzy_ok = ok
        elif ok and not best_fuzzy_ok:
            best_fuzzy_sim = sim
            best_fuzzy_seg = seg
            best_fuzzy_ok = True

    if best_fuzzy_ok:
        pct = int(round(best_fuzzy_sim * 100))
        return {
            "accepted": True,
            "verdict": "close",
            "similarity_pct": pct,
            "matched_words": [best_fuzzy_seg],
            "matched_target": best_fuzzy_seg,
            "expected": expected_primary or best_fuzzy_seg,
            "feedback": f"Yakın eşleşme (%{pct}) — Doğru kabul edildi! (“{best_fuzzy_seg}”)",
        }

    # 3) Keyword / Turkish-stem coverage against synonym segments
    u_words = _content_words(raw_input, exclude=word_exclude)
    if not u_words:
        return {
            "accepted": False,
            "verdict": "wrong",
            "similarity_pct": int(round(best_fuzzy_sim * 100)),
            "matched_words": [],
            "matched_target": "",
            "expected": expected_primary,
            "feedback": "Lütfen hedef kelimenin Türkçe anlamını yazın.",
        }

    for seg, _src in all_synonym_targets:
        s_words = _content_words(seg, exclude=word_exclude)
        if not s_words:
            continue
        matched_user = [uw for uw in u_words if any(words_match(uw, sw) for sw in s_words)]
        matched_ref = [sw for sw in s_words if any(words_match(uw, sw) for uw in u_words)]
        if not matched_ref:
            continue
        recall = len(matched_ref) / len(s_words)
        precision = len(matched_user) / len(u_words)

        seg_ok = False
        if len(s_words) == 1 and len(matched_ref) == 1 and precision >= 0.5:
            seg_ok = True
        elif len(s_words) == 2 and len(matched_ref) == 2 and precision >= 0.5:
            seg_ok = True
        elif len(s_words) == 2 and len(matched_ref) == 1 and len(matched_ref[0]) >= 5 and precision >= 0.5:
            seg_ok = True
        elif len(s_words) >= 3 and len(matched_ref) >= 2 and recall >= 0.55 and precision >= 0.5:
            seg_ok = True

        if seg_ok:
            pct = max(int(round(recall * 100)), int(round(best_fuzzy_sim * 100)))
            return {
                "accepted": True,
                "verdict": "keyword",
                "similarity_pct": min(99, max(75, pct)),
                "matched_words": matched_user,
                "matched_target": seg,
                "expected": expected_primary or seg,
                "feedback": f"Anlamla eşleşti (“{seg}”) — Doğru kabul edildi!",
            }

    # 4) Broad explanation keyword coverage (meaning + details)
    combined_explanation = f"{meaning}\n{full_details}".strip()
    exp_words = _content_words(combined_explanation, exclude=word_exclude)
    matched_in_exp: list[str] = []
    if exp_words:
        for uw in u_words:
            if any(words_match(uw, ew) for ew in exp_words):
                matched_in_exp.append(uw)

    precision = len(matched_in_exp) / len(u_words) if u_words else 0.0
    if len(matched_in_exp) >= 2 and precision >= 0.5:
        pct = min(96, max(75, int(round(precision * 90))))
        joined = ", ".join(matched_in_exp[:4])
        return {
            "accepted": True,
            "verdict": "keyword",
            "similarity_pct": pct,
            "matched_words": matched_in_exp,
            "matched_target": expected_primary,
            "expected": expected_primary,
            "feedback": f"Açıklamadaki anahtar kelimelerle eşleşti ({joined}) — Doğru kabul edildi!",
        }

    # Single strong Turkish keyword matching the main meaning directly
    meaning_words = _content_words(meaning, exclude=word_exclude)
    matched_meaning_single = [
        uw for uw in u_words if len(uw) >= 4 and any(words_match(uw, mw) for mw in meaning_words)
    ]
    if matched_meaning_single and precision >= 0.5:
        return {
            "accepted": True,
            "verdict": "keyword",
            "similarity_pct": 80,
            "matched_words": matched_meaning_single,
            "matched_target": expected_primary,
            "expected": expected_primary,
            "feedback": f"Anahtar kelime eşleşti ({', '.join(matched_meaning_single)}) — Doğru kabul edildi!",
        }

    # Not accepted — give helpful partial feedback if any word matched
    sim_pct = int(round(best_fuzzy_sim * 100))
    if matched_in_exp:
        fb = f"Tam eşleşmedi (yakalanan: {', '.join(matched_in_exp)}). Kart anlamı: {expected_primary or '—'}"
    else:
        fb = f"Kart anlamı: {expected_primary or '—'}"

    return {
        "accepted": False,
        "verdict": "wrong",
        "similarity_pct": sim_pct,
        "matched_words": matched_in_exp,
        "matched_target": best_fuzzy_seg,
        "expected": expected_primary,
        "feedback": fb,
    }


def _card_richness(card: dict[str, Any]) -> tuple[int, int, int, int]:
    return (
        1 if (card.get("meaning") or "").strip() else 0,
        1 if (card.get("details") or "").strip() else 0,
        1 if (card.get("image_url") or "").strip() else 0,
        len(card.get("details") or "") + len(card.get("meaning") or ""),
    )


def _display_meaning_for_choice(card: dict[str, Any]) -> str:
    m = (card.get("meaning") or "").strip()
    if m:
        return m
    syn, _ = _split_details_turkish_and_all(card.get("details") or "")
    if syn:
        return syn[0]
    return ""


def get_quiz_cards(
    *,
    deck_id: int | None = None,
    limit: int = 0,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Build a shuffled, deduplicated quiz set from a specific deck or all user cards."""
    if deck_id is not None:
        raw_cards = flashcard_service.list_cards(deck_id)
        scope_label = (db.get_deck(deck_id) or {}).get("name") or "Seçili Deste"
    else:
        raw_cards = db.list_all_cards()
        scope_label = "Tüm Kartlarım"

    # Deduplicate mirrored cards across synced decks (keep richest copy per normalized word)
    best_by_norm: dict[str, dict[str, Any]] = {}
    for c in raw_cards:
        wn = str(c.get("word_norm") or "").strip() or normalize_text(str(c.get("word") or ""))
        if not wn:
            continue
        prev = best_by_norm.get(wn)
        if prev is None or _card_richness(c) > _card_richness(prev):
            best_by_norm[wn] = c

    unique_cards = list(best_by_norm.values())
    quizzable = [
        c for c in unique_cards if (c.get("meaning") or "").strip() or (c.get("details") or "").strip()
    ]
    skipped_no_meaning = len(unique_cards) - len(quizzable)

    r = rng or random.Random()
    r.shuffle(quizzable)
    if limit and limit > 0:
        selected = quizzable[:limit]
    else:
        selected = quizzable

    # Precompute 4-option multiple-choice distractors from all quizzable cards (when possible)
    meaning_pool = [
        (str(c["word_norm"]), _display_meaning_for_choice(c))
        for c in quizzable
        if _display_meaning_for_choice(c)
    ]

    questions: list[dict[str, Any]] = []
    for c in selected:
        correct_label = _display_meaning_for_choice(c)
        other_labels = [
            lbl for wn, lbl in meaning_pool
            if wn != str(c["word_norm"]) and normalize_text(lbl) != normalize_text(correct_label)
        ]
        # Deduplicate distractor labels
        dedup_others: list[str] = []
        seen_lbls: set[str] = {normalize_text(correct_label)}
        for lbl in other_labels:
            nl = normalize_text(lbl)
            if nl and nl not in seen_lbls:
                seen_lbls.add(nl)
                dedup_others.append(lbl)
        choices: list[str] = []
        if correct_label and len(dedup_others) >= 3:
            choices = [correct_label] + r.sample(dedup_others, 3)
            r.shuffle(choices)
        questions.append(
            {
                "id": c["id"],
                "deck_id": c["deck_id"],
                "word": c["word"],
                "word_norm": c["word_norm"],
                "meaning": c.get("meaning") or "",
                "display_meaning": correct_label,
                "sentence": c.get("sentence") or "",
                "details": c.get("details") or "",
                "examples": c.get("examples") or [],
                "image_url": c.get("image_url") or "",
                "box": int(c.get("box") or 0),
                "choices": choices,
            }
        )

    return {
        "scope": scope_label,
        "deck_id": deck_id,
        "total_unique_cards": len(unique_cards),
        "quizzable_count": len(quizzable),
        "skipped_no_meaning": skipped_no_meaning,
        "cards": questions,
    }
