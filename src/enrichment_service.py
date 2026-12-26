"""Rich flashcard enrichment: Gemini AI (optional) + Free multi-source dictionary + Openverse/Wikimedia images."""

from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx

from src import db
from src.dictation_engine import normalize

GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
)
GOOGLE_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
FREE_DICT_URL = "https://api.dictionaryapi.dev/api/v2/entries/en/{word}"
OPENVERSE_URL = "https://api.openverse.org/v1/images/"
WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "LyricSyncStudio/2.0 (https://localhost)"

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def get_gemini_api_key() -> str:
    saved = (db.get_setting("gemini_api_key") or "").strip()
    if saved:
        return saved
    return os.environ.get("GEMINI_API_KEY", "").strip()


def _strip_tags(text: str) -> str:
    return " ".join(_HTML_TAG_RE.sub("", text or "").split()).strip()


def _translate_text(text: str, source_lang: str, target_lang: str, http: httpx.Client) -> str:
    if not text.strip() or source_lang == target_lang:
        return ""
    try:
        r = http.get(
            GOOGLE_TRANSLATE_URL,
            params={"client": "gtx", "sl": source_lang, "tl": target_lang, "dt": "t", "q": text},
        )
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, list) and data and isinstance(data[0], list):
                return "".join(str(seg[0]) for seg in data[0] if isinstance(seg, list) and seg and seg[0]).strip()
    except Exception:
        pass
    return ""


def search_images(
    query: str,
    *,
    limit: int = 4,
    client: httpx.Client | None = None,
) -> list[dict[str, str]]:
    """Find free, meaning-specific visual thumbnails via Openverse (primary) and Wikipedia (fallback)."""
    q = (query or "").strip()
    if not q:
        return []

    own_client = client is None
    http = client or httpx.Client(timeout=8.0, headers={"User-Agent": USER_AGENT})
    images: list[dict[str, str]] = []
    seen: set[str] = set()

    try:
        # 1. Openverse Creative Commons photographic search (zero API key)
        try:
            r = http.get(
                OPENVERSE_URL,
                params={"q": q, "page_size": max(4, limit * 2), "mature": "false"},
            )
            if r.status_code == 200:
                for item in (r.json().get("results") or []):
                    url = str(item.get("thumbnail") or item.get("url") or "").strip()
                    if not url or url in seen or url.lower().endswith(".svg"):
                        continue
                    seen.add(url)
                    images.append(
                        {
                            "url": url,
                            "title": str(item.get("title") or q),
                            "source": "openverse",
                        }
                    )
                    if len(images) >= limit:
                        return images
        except (httpx.RequestError, OSError, ValueError):
            pass

        # 2. Wikipedia PageImages fallback
        if len(images) < limit:
            try:
                r2 = http.get(
                    WIKIPEDIA_API_URL,
                    params={
                        "action": "query",
                        "generator": "search",
                        "gsrsearch": q,
                        "gsrlimit": 5,
                        "prop": "pageimages",
                        "piprop": "thumbnail",
                        "pithumbsize": 480,
                        "format": "json",
                    },
                )
                if r2.status_code == 200:
                    pages = (r2.json().get("query") or {}).get("pages") or {}
                    for page in pages.values():
                        thumb = (page.get("thumbnail") or {}).get("source")
                        if not thumb or thumb in seen or ".svg" in thumb.lower():
                            continue
                        seen.add(thumb)
                        images.append(
                            {
                                "url": str(thumb),
                                "title": str(page.get("title") or q),
                                "source": "wikipedia",
                            }
                        )
                        if len(images) >= limit:
                            break
            except (httpx.RequestError, OSError, ValueError):
                pass
    finally:
        if own_client:
            http.close()

    return images


def enrich_with_gemini(
    word: str,
    *,
    sentence: str = "",
    source_lang: str = "en",
    target_lang: str = "tr",
    api_key: str | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any] | None:
    key = (api_key or get_gemini_api_key()).strip()
    if not key:
        return None

    lang_label = {"tr": "Turkish", "en": "English", "de": "German", "es": "Spanish", "fr": "French"}.get(
        target_lang, "Turkish"
    )
    prompt = (
        f"You are a concise, engaging vocabulary tutor helping a {lang_label} speaker learn the word/phrase '{word}' "
        f"(source language: {source_lang}).\n"
        f"Song lyric context (if any): {sentence or 'None'}\n"
        "Return ONLY valid JSON with these exact keys:\n"
        '{\n'
        f'  "meaning": "crisp primary translation and top 2-3 nuances in {lang_label} (max 90 chars)",\n'
        f'  "details": "2-sentence friendly explanation in {lang_label} of how native speakers use this word + a short vivid memory tip",\n'
        '  "examples": [\n'
        f'    {{"text": "natural example sentence 1 in {source_lang}", "translation": "accurate {lang_label} translation"}},\n'
        f'    {{"text": "natural example sentence 2 in {source_lang}", "translation": "accurate {lang_label} translation"}},\n'
        f'    {{"text": "natural example sentence 3 in {source_lang}", "translation": "accurate {lang_label} translation"}}\n'
        '  ],\n'
        '  "image_query": "1 to 2 simple concrete English words that visually depict the meaning for photo search (e.g. exhausted, castle, ocean)"\n'
        "}"
    )

    own_client = client is None
    http = client or httpx.Client(timeout=18.0, headers={"User-Agent": USER_AGENT})
    try:
        resp = http.post(
            GEMINI_ENDPOINT,
            params={"key": key},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.4,
                    "responseMimeType": "application/json",
                },
            },
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        text = (
            (((data.get("candidates") or [{}])[0]).get("content") or {}).get("parts") or [{}]
        )[0].get("text", "")
        if not text:
            return None
        parsed = json.loads(text)
        examples = [
            {
                "text": str(ex.get("text") or "").strip(),
                "translation": str(ex.get("translation") or "").strip(),
            }
            for ex in (parsed.get("examples") or [])
            if isinstance(ex, dict) and str(ex.get("text") or "").strip()
        ][:4]
        return {
            "provider": "gemini",
            "meaning": str(parsed.get("meaning") or "").strip(),
            "details": str(parsed.get("details") or "").strip(),
            "examples": examples,
            "image_query": str(parsed.get("image_query") or word).strip(),
        }
    except Exception:
        return None
    finally:
        if own_client:
            http.close()


def enrich_free(
    word: str,
    *,
    sentence: str = "",
    source_lang: str = "en",
    target_lang: str = "tr",
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Free zero-key enrichment using Google Translate rich dict (bd/ex) + Free Dictionary API."""
    own_client = client is None
    http = client or httpx.Client(timeout=10.0, headers={"User-Agent": USER_AGENT})
    meaning = ""
    detail_parts: list[str] = []
    raw_examples: list[str] = []
    seen_ex: set[str] = set()

    try:
        # 1. Google Translate rich dictionary (translation + parts of speech + examples)
        if source_lang != target_lang:
            try:
                r = http.get(
                    GOOGLE_TRANSLATE_URL,
                    params=[
                        ("client", "gtx"),
                        ("sl", source_lang),
                        ("tl", target_lang),
                        ("dt", "t"),
                        ("dt", "bd"),
                        ("dt", "ex"),
                        ("q", word),
                    ],
                )
                if r.status_code == 200:
                    data = r.json()
                    if isinstance(data, list) and data and isinstance(data[0], list):
                        meaning = "".join(
                            str(seg[0]) for seg in data[0] if isinstance(seg, list) and seg and seg[0]
                        ).strip()
                    if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list):
                        pos_lines: list[str] = []
                        pos_map = {
                            "noun": "İsim",
                            "verb": "Fiil",
                            "adjective": "Sıfat",
                            "adverb": "Zarf",
                            "preposition": "Edat",
                            "conjunction": "Bağlaç",
                            "interjection": "Ünlem",
                        }
                        for block in data[1][:3]:
                            if isinstance(block, list) and len(block) >= 2 and isinstance(block[1], list):
                                pos = pos_map.get(str(block[0]).lower(), str(block[0]).capitalize())
                                syns = ", ".join(str(x) for x in block[1][:4])
                                if syns:
                                    pos_lines.append(f"{pos}: {syns}")
                        if pos_lines:
                            detail_parts.append(" · ".join(pos_lines))
                    if isinstance(data, list) and len(data) > 13 and data[13] and isinstance(data[13][0], list):
                        for ex_item in data[13][0][:4]:
                            if isinstance(ex_item, list) and ex_item:
                                clean_ex = _strip_tags(str(ex_item[0]))
                                if clean_ex and clean_ex.lower() not in seen_ex:
                                    seen_ex.add(clean_ex.lower())
                                    raw_examples.append(clean_ex)
            except (httpx.RequestError, OSError, ValueError):
                pass

        # 2. Free Dictionary API (English definitions + usage examples)
        if source_lang == "en":
            try:
                rd = http.get(FREE_DICT_URL.format(word=word.lower()))
                if rd.status_code == 200:
                    entries = rd.json()
                    if isinstance(entries, list) and entries:
                        defs_added = 0
                        for m in entries[0].get("meanings") or []:
                            pos = str(m.get("partOfSpeech") or "")
                            for d in (m.get("definitions") or [])[:2]:
                                def_txt = str(d.get("definition") or "").strip()
                                if def_txt and defs_added < 2:
                                    detail_parts.append(f"({pos}) {def_txt}" if pos else def_txt)
                                    defs_added += 1
                                ex_txt = str(d.get("example") or "").strip()
                                if ex_txt and ex_txt.lower() not in seen_ex:
                                    seen_ex.add(ex_txt.lower())
                                    raw_examples.insert(0, ex_txt)
            except (httpx.RequestError, OSError, ValueError):
                pass

        # 3. Translate top 3 examples into target language
        examples: list[dict[str, str]] = []
        for ex_txt in raw_examples[:3]:
            tr_ex = _translate_text(ex_txt, source_lang, target_lang, http)
            examples.append({"text": ex_txt, "translation": tr_ex})

        return {
            "provider": "free",
            "meaning": meaning,
            "details": "\n".join(detail_parts).strip(),
            "examples": examples,
            "image_query": word,
        }
    finally:
        if own_client:
            http.close()


def enrich_word(
    word: str,
    *,
    sentence: str = "",
    source_lang: str = "en",
    target_lang: str | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    cleaned = (word or "").strip().strip(".,!?;:\"'()[]{}<>…—–-♪♫")
    if not cleaned or not normalize(cleaned):
        return {"status": "invalid", "message": "Geçerli bir kelime girin."}

    tgt = (target_lang or db.get_setting("target_lang", "tr") or "tr").lower().strip()[:2]
    src = (source_lang or "en").lower().strip()[:2]

    # Prefer Gemini when API key is configured, seamlessly fall back to rich free enrichment
    rich = enrich_with_gemini(
        cleaned,
        sentence=sentence,
        source_lang=src,
        target_lang=tgt,
        client=client,
    )
    if rich is None:
        rich = enrich_free(
            cleaned,
            sentence=sentence,
            source_lang=src,
            target_lang=tgt,
            client=client,
        )

    # Fetch meaning-specific visual images (try contextual query first, then bare word)
    img_query = (rich.get("image_query") or cleaned).strip()
    imgs = search_images(img_query, limit=4, client=client)
    if not imgs and img_query.lower() != cleaned.lower():
        imgs = search_images(cleaned, limit=4, client=client)

    return {
        "status": "ok",
        "word": cleaned,
        "provider": rich["provider"],
        "meaning": rich["meaning"],
        "details": rich["details"],
        "examples": rich["examples"],
        "image_url": imgs[0]["url"] if imgs else "",
        "image_candidates": [i["url"] for i in imgs],
    }


def enrich_card(
    card_id: int,
    *,
    overwrite_meaning: bool = False,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    card = db.get_card(card_id)
    if card is None:
        raise KeyError("Kart bulunamadı.")

    rich = enrich_word(
        card["word"],
        sentence=card.get("sentence") or "",
        client=client,
    )
    if rich.get("status") != "ok":
        return {"status": "error", "card": card, "message": "Kart zenginleştirilemedi."}

    new_meaning = rich["meaning"] if (overwrite_meaning or not (card.get("meaning") or "").strip()) else card["meaning"]
    updated = db.update_card(
        card_id,
        meaning=new_meaning,
        details=rich["details"],
        examples=rich["examples"],
        image_url=rich["image_url"] or card.get("image_url") or "",
    )
    # Mirror details/examples/image to any synced copies of the same word in Spotify playlist decks!
    db.update_cards_by_word_norm(
        card["word_norm"],
        meaning=new_meaning,
        details=rich["details"],
        examples=rich["examples"],
        image_url=rich["image_url"] or card.get("image_url") or "",
    )
    return {
        "status": "ok",
        "provider": rich["provider"],
        "card": updated or card,
        "image_candidates": rich["image_candidates"],
    }
