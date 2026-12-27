"""Rich flashcard enrichment:
- Context-aware Gemini AI (song lyric meaning, lyric sentence translation, everyday examples, visual prompts)
- Nano Banana 2 Lite (gemini-3.1-flash-lite-image) bespoke visual generation cached locally
- Smart multi-source photographic image search (Openverse + Wikimedia Commons bitmap + Wikipedia filtered)
- Free multi-source dictionary & translation fallback (always translating the song lyric sentence too)
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import httpx

from src import db
from src.dictation_engine import normalize

BASE_DIR = Path(__file__).resolve().parent.parent
CARD_IMAGES_DIR = BASE_DIR / "data" / "card_images"

GEMINI_MODELS = (
    "gemini-flash-latest",
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
)
GEMINI_IMAGE_MODELS = (
    "gemini-3.1-flash-lite-image",
    "gemini-3.1-flash-image",
)
GEMINI_ENDPOINT = (
    f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODELS[0]}:generateContent"
)
GOOGLE_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
FREE_DICT_URL = "https://api.dictionaryapi.dev/api/v2/entries/en/{word}"
OPENVERSE_URL = "https://api.openverse.org/v1/images/"
WIKIMEDIA_COMMONS_SEARCH_URL = "https://api.wikimedia.org/core/v1/commons/search/page"
WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "LyricSyncStudio/2.0 (https://localhost)"

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WIKI_THUMB_SIZE_RE = re.compile(r"/\d+px-")
_BAD_IMAGE_TITLE_RE = re.compile(
    r"\b(svg|pdf|logo|icon|flag|coat of arms|emblem|seal|map|diagram|chart|graph|census|"
    r"signature|autograph|grave|cemetery|tombstone|fort|asteroid|planet|crater|mercury|"
    r"humping|porn|nude|nsfw|geograph\.org\.uk|sheet music|book cover|magazine|newspaper|"
    r"screenshot|band|concert|album|discography|statue of|monument)\b",
    re.IGNORECASE,
)

# Avoid wasting latency on Openverse after 429 daily quota exhaustion
_openverse_blocked_until: float = 0.0


def get_gemini_api_key() -> str:
    saved = (db.get_setting("gemini_api_key") or "").strip()
    if saved:
        return saved
    return os.environ.get("GEMINI_API_KEY", "").strip()


def is_auto_ai_image_enabled() -> bool:
    """Opt-in setting for automatic AI image generation (False by default to save Gemini tokens)."""
    return (db.get_setting("ai_auto_image", "false") or "false").strip().lower() in ("true", "1", "yes")


def is_auto_ai_text_enabled() -> bool:
    """Whether automatic background card capture may call Gemini text ('auto') or wait for manual click ('manual')."""
    return (db.get_setting("ai_auto_text", "auto") or "auto").strip().lower() != "manual"


def _enrichment_cache_key(word: str, sentence: str, source_lang: str, target_lang: str) -> str:
    w_norm = normalize(word)
    s_norm = " ".join((sentence or "").strip().lower().split())
    s_hash = hashlib.sha1(s_norm.encode("utf-8")).hexdigest()[:12] if s_norm else "nosent"
    return f"v1:{source_lang}:{target_lang}:{w_norm}:{s_hash}"


def _strip_tags(text: str) -> str:
    return " ".join(_HTML_TAG_RE.sub("", text or "").split()).strip()


def _is_good_photo_candidate(url: str, title: str = "", mime: str = "") -> bool:
    u = (url or "").strip()
    if not u:
        return False
    low_u = u.lower()
    if any(ext in low_u for ext in (".svg", ".pdf", ".tif", ".tiff", ".ogg", ".ogv", ".webm", ".djvu", ".gif")):
        return False
    if mime and not mime.lower().startswith("image/"):
        return False
    if mime and any(bad in mime.lower() for bad in ("svg", "tiff", "gif")):
        return False
    combined = f"{title} {u}"
    if _BAD_IMAGE_TITLE_RE.search(combined):
        return False
    return True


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
                return "".join(
                    str(seg[0]) for seg in data[0] if isinstance(seg, list) and seg and seg[0]
                ).strip()
    except Exception:
        pass
    return ""


def _upgrade_wikimedia_thumb(url: str, width: int = 500) -> str:
    u = (url or "").strip()
    if u.startswith("//"):
        u = "https:" + u
    u = u.split("?", 1)[0]
    u = u.replace("https://thumb.wikimedia.org/", "https://upload.wikimedia.org/")
    if "/thumb/" in u:
        u = _WIKI_THUMB_SIZE_RE.sub(f"/{width}px-", u)
    return u


def _search_openverse(q: str, limit: int, http: httpx.Client, seen: set[str]) -> list[dict[str, str]]:
    global _openverse_blocked_until
    if time.time() < _openverse_blocked_until:
        return []
    out: list[dict[str, str]] = []
    try:
        r = http.get(
            OPENVERSE_URL,
            params={"q": q, "category": "photograph", "page_size": max(6, limit * 2), "mature": "false"},
        )
        if r.status_code == 429:
            retry_after = float(r.headers.get("Retry-After") or 3600)
            _openverse_blocked_until = time.time() + max(60.0, min(retry_after, 86400.0))
            return []
        if r.status_code == 200:
            for item in (r.json().get("results") or []):
                url = str(item.get("thumbnail") or item.get("url") or "").strip()
                title = str(item.get("title") or q)
                if not url or url in seen or not _is_good_photo_candidate(url, title):
                    continue
                seen.add(url)
                out.append({"url": url, "title": title, "source": "openverse"})
                if len(out) >= limit:
                    break
    except (httpx.RequestError, OSError, ValueError):
        pass
    return out


def _search_wikimedia_commons(q: str, limit: int, http: httpx.Client, seen: set[str]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    try:
        r = http.get(
            WIKIMEDIA_COMMONS_SEARCH_URL,
            params={"q": f"filetype:bitmap {q}", "limit": max(8, limit * 2)},
        )
        if r.status_code == 200:
            for page in (r.json().get("pages") or []):
                thumb = page.get("thumbnail") or {}
                raw_url = str(thumb.get("url") or "").strip()
                mime = str(thumb.get("mimetype") or "")
                title = str(page.get("title") or q).removeprefix("File:")
                if not raw_url:
                    continue
                url = _upgrade_wikimedia_thumb(raw_url, width=500)
                if url in seen or not _is_good_photo_candidate(url, title, mime):
                    continue
                seen.add(url)
                out.append({"url": url, "title": title, "source": "wikimedia"})
                if len(out) >= limit:
                    break
    except (httpx.RequestError, OSError, ValueError):
        pass
    return out


def _search_wikipedia(q: str, limit: int, http: httpx.Client, seen: set[str]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    try:
        r = http.get(
            WIKIPEDIA_API_URL,
            params={
                "action": "query",
                "generator": "search",
                "gsrsearch": q,
                "gsrlimit": max(6, limit * 2),
                "prop": "pageimages",
                "piprop": "thumbnail",
                "pithumbsize": 500,
                "format": "json",
            },
        )
        if r.status_code == 200:
            pages = (r.json().get("query") or {}).get("pages") or {}
            for page in pages.values():
                raw_thumb = str((page.get("thumbnail") or {}).get("source") or "").strip()
                title = str(page.get("title") or q)
                if not raw_thumb:
                    continue
                url = _upgrade_wikimedia_thumb(raw_thumb, width=500)
                if url in seen or not _is_good_photo_candidate(url, title):
                    continue
                seen.add(url)
                out.append({"url": url, "title": title, "source": "wikipedia"})
                if len(out) >= limit:
                    break
    except (httpx.RequestError, OSError, ValueError):
        pass
    return out


def search_images(
    query: str,
    *,
    extra_queries: list[str] | None = None,
    limit: int = 8,
    client: httpx.Client | None = None,
) -> list[dict[str, str]]:
    """Find clean, meaning-specific photographic thumbnails across Openverse, Wikimedia Commons, and Wikipedia."""
    queries: list[str] = []
    for raw in [query, *(extra_queries or [])]:
        cleaned = (raw or "").strip()
        if cleaned and cleaned.lower() not in {x.lower() for x in queries}:
            queries.append(cleaned)
    if not queries:
        return []

    own_client = client is None
    http = client or httpx.Client(timeout=8.0, headers={"User-Agent": USER_AGENT})
    images: list[dict[str, str]] = []
    seen: set[str] = set()

    try:
        # 1. Try Openverse (when not rate-limited; fast and great for mocks & fresh quotas)
        for q in queries:
            if len(images) >= limit:
                break
            images.extend(_search_openverse(q, limit - len(images), http, seen))

        # 2. Wikimedia Commons Core v1 (bitmap photographs, no 10/day quota wall)
        for q in queries:
            if len(images) >= limit:
                break
            images.extend(_search_wikimedia_commons(q, limit - len(images), http, seen))

        # 3. Wikipedia PageImages filtered fallback
        for q in queries:
            if len(images) >= limit:
                break
            images.extend(_search_wikipedia(q, limit - len(images), http, seen))
    finally:
        if own_client:
            http.close()

    return images[:limit]


def generate_card_image(
    *,
    word: str,
    meaning: str = "",
    sentence: str = "",
    visual_prompt: str = "",
    api_key: str | None = None,
    client: httpx.Client | None = None,
    variation_seed: str = "",
) -> dict[str, Any] | None:
    """Generate a tailored, text-free flashcard illustration via Nano Banana 2 Lite and cache it locally."""
    key = (api_key or get_gemini_api_key()).strip()
    if not key:
        return None

    scene = (visual_prompt or "").strip()
    if not scene:
        context_bits = [f"vocabulary concept '{word}'"]
        if meaning:
            context_bits.append(f"meaning '{meaning}'")
        if sentence:
            context_bits.append(f"in the context of the lyric: \"{sentence}\"")
        scene = (
            f"Create a clear, memorable, realistic photographic or warm editorial illustration representing "
            f"{', '.join(context_bits)}. Express the emotion and meaning vividly. Strictly NO text, NO letters, NO watermarks."
        )
    else:
        scene = f"{scene} Clean cinematic editorial photography style, vivid lighting, strictly NO text, NO letters, NO watermarks."

    if variation_seed:
        scene = f"{scene} (Visual angle/mood variation: {variation_seed})"

    own_client = client is None
    http = client or httpx.Client(timeout=28.0, headers={"User-Agent": USER_AGENT})
    try:
        for model in GEMINI_IMAGE_MODELS:
            endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            try:
                resp = http.post(
                    endpoint,
                    params={"key": key},
                    json={
                        "contents": [{"parts": [{"text": scene}]}],
                        "generationConfig": {"responseModalities": ["IMAGE"]},
                    },
                )
                if resp.status_code != 200:
                    continue
                data = resp.json()
                parts = (((data.get("candidates") or [{}])[0]).get("content") or {}).get("parts") or []
                for part in parts:
                    inline = part.get("inlineData") or part.get("inline_data")
                    if not isinstance(inline, dict) or not inline.get("data"):
                        continue
                    mime = str(inline.get("mimeType") or inline.get("mime_type") or "image/jpeg").lower()
                    ext = ".png" if "png" in mime else ".webp" if "webp" in mime else ".jpg"
                    raw_bytes = base64.b64decode(inline["data"])
                    if len(raw_bytes) < 512:
                        continue
                    CARD_IMAGES_DIR.mkdir(parents=True, exist_ok=True)
                    slug = re.sub(r"[^a-z0-9]+", "-", normalize(word) or "word").strip("-")[:28] or "word"
                    digest = hashlib.sha1(raw_bytes).hexdigest()[:12]
                    filename = f"{slug}-{digest}{ext}"
                    out_path = CARD_IMAGES_DIR / filename
                    out_path.write_bytes(raw_bytes)
                    return {
                        "url": f"/api/card-images/{filename}",
                        "title": f"AI Görsel · {word}",
                        "source": "ai",
                        "model": model,
                    }
            except Exception:
                continue
        return None
    finally:
        if own_client:
            http.close()


def list_local_card_images(word: str) -> list[dict[str, str]]:
    """Return previously generated AI images for a word (newest first)."""
    if not CARD_IMAGES_DIR.exists():
        return []
    slug = re.sub(r"[^a-z0-9]+", "-", normalize(word) or "word").strip("-")[:28] or "word"
    prefix = f"{slug}-"
    files = sorted(
        (p for p in CARD_IMAGES_DIR.iterdir() if p.is_file() and p.name.startswith(prefix)),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return [
        {"url": f"/api/card-images/{p.name}", "title": f"AI Görsel · {word}", "source": "ai"}
        for p in files[:6]
    ]


def _prepend_song_sentence_example(
    examples: list[dict[str, str]],
    sentence: str,
    sentence_translation: str,
) -> list[dict[str, str]]:
    clean_sentence = (sentence or "").strip()
    if not clean_sentence:
        return examples
    clean_tr = (sentence_translation or "").strip()
    norm_s = normalize(clean_sentence)
    filtered = [ex for ex in examples if normalize(ex.get("text", "")) != norm_s]
    song_entry: dict[str, Any] = {
        "text": clean_sentence,
        "translation": clean_tr,
        "from_song": True,
    }
    return [song_entry, *filtered[:3]]


def enrich_with_gemini(
    word: str,
    *,
    sentence: str = "",
    source_lang: str = "en",
    target_lang: str = "tr",
    artist: str = "",
    title: str = "",
    include_image_prompt: bool = False,
    use_cache: bool = True,
    api_key: str | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any] | None:
    key = (api_key or get_gemini_api_key()).strip()
    if not key:
        return None

    cache_key = _enrichment_cache_key(word, sentence, source_lang, target_lang)
    if use_cache:
        cached = db.get_enrichment_cache(cache_key)
        if cached and cached.get("provider") == "gemini":
            payload = dict(cached["payload"])
            if not include_image_prompt or payload.get("image_prompt"):
                payload["cached"] = True
                return payload

    lang_label = {
        "tr": "Turkish",
        "en": "English",
        "de": "German",
        "es": "Spanish",
        "fr": "French",
    }.get(target_lang, "Turkish")

    ctx_parts = [f"Word: '{word}' ({source_lang}->{lang_label})"]
    if artist or title:
        ctx_parts.append(f"Song: {artist} - {title}")
    if sentence:
        ctx_parts.append(f"Lyric: {sentence}")

    img_prompt_schema = ',"image_prompt":"1 vivid text-free illustration scene in English"' if include_image_prompt else ""
    prompt = (
        "\n".join(ctx_parts)
        + "\nReturn ONLY compact JSON for a language flashcard. Prioritize the exact contextual/idiomatic meaning in the lyric:\n"
        + "{"
        + f'"meaning":"concise contextual {lang_label} meaning (<=85 chars)",'
        + f'"sentence_translation":"natural {lang_label} translation of Lyric or empty string",'
        + f'"details":"2 short {lang_label} sentences: lyric nuance + brief memory tip",'
        + f'"examples":[{{"text":"short everyday {source_lang} sentence","translation":"{lang_label}"}},'
        + f'{{"text":"short everyday {source_lang} sentence","translation":"{lang_label}"}}],'
        + '"image_queries":["2-4 word concrete English photo scene","2-4 word concrete English photo scene"]'
        + img_prompt_schema
        + "}"
    )

    own_client = client is None
    http = client or httpx.Client(timeout=22.0, headers={"User-Agent": USER_AGENT})
    try:
        for model in GEMINI_MODELS:
            endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            try:
                resp = http.post(
                    endpoint,
                    params={"key": key},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0.3,
                            "maxOutputTokens": 450,
                            "responseMimeType": "application/json",
                        },
                    },
                )
                if resp.status_code != 200:
                    continue
                data = resp.json()
                text = (
                    (((data.get("candidates") or [{}])[0]).get("content") or {}).get("parts") or [{}]
                )[0].get("text", "")
                if not text:
                    continue
                parsed = json.loads(text)
                examples = [
                    {
                        "text": str(ex.get("text") or "").strip(),
                        "translation": str(ex.get("translation") or "").strip(),
                    }
                    for ex in (parsed.get("examples") or [])
                    if isinstance(ex, dict) and str(ex.get("text") or "").strip()
                ][:3]
                sentence_tr = str(parsed.get("sentence_translation") or "").strip()
                if sentence and not sentence_tr:
                    sentence_tr = _translate_text(sentence, source_lang, target_lang, http)
                final_examples = _prepend_song_sentence_example(examples, sentence, sentence_tr)

                raw_queries = parsed.get("image_queries")
                image_queries: list[str] = []
                if isinstance(raw_queries, list):
                    image_queries = [str(x).strip() for x in raw_queries if str(x).strip()][:3]
                legacy_q = str(parsed.get("image_query") or "").strip()
                if legacy_q and legacy_q not in image_queries:
                    image_queries.insert(0, legacy_q)
                if not image_queries:
                    image_queries = [word]

                result = {
                    "provider": "gemini",
                    "model": model,
                    "meaning": str(parsed.get("meaning") or "").strip(),
                    "sentence_translation": sentence_tr,
                    "details": str(parsed.get("details") or "").strip(),
                    "examples": final_examples,
                    "image_query": image_queries[0],
                    "image_queries": image_queries,
                    "image_prompt": str(parsed.get("image_prompt") or "").strip(),
                    "cached": False,
                }
                db.put_enrichment_cache(cache_key, "gemini", result)
                return result
            except Exception:
                continue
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
    """Free zero-key enrichment using Google Translate rich dict (bd/ex) + Free Dictionary API + lyric translation."""
    own_client = client is None
    http = client or httpx.Client(timeout=10.0, headers={"User-Agent": USER_AGENT})
    meaning = ""
    detail_parts: list[str] = []
    raw_examples: list[str] = []
    seen_ex: set[str] = set()

    try:
        # 1. Translate the song lyric sentence itself if present
        sentence_tr = _translate_text(sentence, source_lang, target_lang, http) if sentence.strip() else ""

        # 2. Google Translate rich dictionary (translation + parts of speech + examples)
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

        # 3. Free Dictionary API (English definitions + usage examples)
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

        # 4. Translate top examples and always prepend the song lyric sentence + translation
        examples: list[dict[str, str]] = []
        for ex_txt in raw_examples[:3]:
            tr_ex = _translate_text(ex_txt, source_lang, target_lang, http)
            examples.append({"text": ex_txt, "translation": tr_ex})

        final_examples = _prepend_song_sentence_example(examples, sentence, sentence_tr)

        return {
            "provider": "free",
            "meaning": meaning,
            "sentence_translation": sentence_tr,
            "details": "\n".join(detail_parts).strip(),
            "examples": final_examples,
            "image_query": word,
            "image_queries": [word],
            "image_prompt": "",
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
    artist: str = "",
    title: str = "",
    generate_ai_image: bool = False,
    allow_gemini: bool = True,
    use_cache: bool = True,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    cleaned = (word or "").strip().strip(".,!?;:\"'()[]{}<>…—–-♪♫")
    if not cleaned or not normalize(cleaned):
        return {"status": "invalid", "message": "Geçerli bir kelime girin."}

    tgt = (target_lang or db.get_setting("target_lang", "tr") or "tr").lower().strip()[:2]
    src = (source_lang or "en").lower().strip()[:2]

    # Prefer Gemini when API key is configured and allowed, seamlessly fall back to rich free enrichment
    rich: dict[str, Any] | None = None
    if allow_gemini:
        rich = enrich_with_gemini(
            cleaned,
            sentence=sentence,
            source_lang=src,
            target_lang=tgt,
            artist=artist,
            title=title,
            include_image_prompt=generate_ai_image,
            use_cache=use_cache,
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

    img_queries = list(rich.get("image_queries") or [])
    primary_q = (img_queries[0] if img_queries else rich.get("image_query") or cleaned).strip()
    extra_q = [q for q in img_queries[1:] if q.lower() != primary_q.lower()]

    imgs = search_images(primary_q, extra_queries=extra_q, limit=8, client=client)
    if not imgs and primary_q.lower() != cleaned.lower():
        imgs = search_images(cleaned, limit=8, client=client)

    candidate_items: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    # Reuse locally cached AI images for this word first (0 tokens)
    local_ai_imgs = list_local_card_images(cleaned)
    for local_img in local_ai_imgs:
        if local_img["url"] not in seen_urls:
            seen_urls.add(local_img["url"])
            candidate_items.append(local_img)

    # Optional bespoke AI flashcard visual via Nano Banana 2 Lite (only when opted in and no cached AI image exists)
    if generate_ai_image and rich["provider"] == "gemini" and not local_ai_imgs:
        ai_img = generate_card_image(
            word=cleaned,
            meaning=rich.get("meaning") or "",
            sentence=sentence,
            visual_prompt=rich.get("image_prompt") or "",
            client=client,
        )
        if ai_img and ai_img.get("url"):
            candidate_items.insert(0, ai_img)
            seen_urls.add(ai_img["url"])

    for item in imgs:
        if item["url"] not in seen_urls:
            seen_urls.add(item["url"])
            candidate_items.append(item)

    return {
        "status": "ok",
        "word": cleaned,
        "provider": rich["provider"],
        "cached": bool(rich.get("cached", False)),
        "meaning": rich["meaning"],
        "sentence_translation": rich.get("sentence_translation") or "",
        "details": rich["details"],
        "examples": rich["examples"],
        "image_query": primary_q,
        "image_queries": img_queries or [primary_q],
        "image_prompt": rich.get("image_prompt") or "",
        "image_url": candidate_items[0]["url"] if candidate_items else "",
        "image_candidates": [i["url"] for i in candidate_items],
        "images": candidate_items,
    }


def enrich_card(
    card_id: int,
    *,
    overwrite_meaning: bool = False,
    generate_ai_image: bool | None = None,
    is_auto: bool = False,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    card = db.get_card(card_id)
    if card is None:
        raise KeyError("Kart bulunamadı.")

    # When triggered automatically on capture/add, reuse an already-enriched copy in SQLite with 0 API calls
    if is_auto:
        existing_rich = db.find_enriched_card_by_word_norm(card["word_norm"], exclude_card_id=card_id)
        if existing_rich and existing_rich.get("details"):
            reused_meaning = (
                card["meaning"]
                if (card.get("meaning") or "").strip()
                else (existing_rich.get("meaning") or "")
            )
            reused_image = (card.get("image_url") or "").strip() or (existing_rich.get("image_url") or "")
            updated = db.update_card(
                card_id,
                meaning=reused_meaning,
                details=existing_rich.get("details") or "",
                examples=existing_rich.get("examples") or [],
                image_url=reused_image,
            )
            return {
                "status": "ok",
                "provider": "cache",
                "card": updated or card,
                "image_query": card["word"],
                "image_candidates": [reused_image] if reused_image else [],
                "images": [{"url": reused_image, "title": "Mevcut Görsel", "source": "current"}] if reused_image else [],
            }

    effective_ai_image = is_auto_ai_image_enabled() if generate_ai_image is None else bool(generate_ai_image)
    allow_gemini = is_auto_ai_text_enabled() if is_auto else True

    rich = enrich_word(
        card["word"],
        sentence=card.get("sentence") or "",
        artist=card.get("source_artist") or "",
        title=card.get("source_title") or "",
        generate_ai_image=effective_ai_image,
        allow_gemini=allow_gemini,
        use_cache=True,
        client=client,
    )
    if rich.get("status") != "ok":
        return {"status": "error", "card": card, "message": "Kart zenginleştirilemedi."}

    new_meaning = (
        rich["meaning"]
        if (overwrite_meaning or not (card.get("meaning") or "").strip()) and rich.get("meaning")
        else card["meaning"]
    )
    new_image = rich["image_url"] or card.get("image_url") or ""
    updated = db.update_card(
        card_id,
        meaning=new_meaning,
        details=rich["details"],
        examples=rich["examples"],
        image_url=new_image,
    )
    # Mirror details/examples/image (and contextual meaning if overwritten) to synced Spotify playlist copies!
    db.update_cards_by_word_norm(
        card["word_norm"],
        meaning=new_meaning,
        overwrite_meaning=overwrite_meaning,
        details=rich["details"],
        examples=rich["examples"],
        image_url=new_image,
    )
    return {
        "status": "ok",
        "provider": rich["provider"],
        "card": updated or card,
        "image_query": rich.get("image_query") or card["word"],
        "image_candidates": rich["image_candidates"],
        "images": rich.get("images") or [],
    }


def get_card_image_candidates(
    card_id: int,
    *,
    query: str = "",
    limit: int = 8,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Return sensible image candidates for a card's arrow carousel (0 Gemini tokens spent on modal open)."""
    card = db.get_card(card_id)
    if card is None:
        raise KeyError("Kart bulunamadı.")

    search_q = (query or "").strip()
    extra_qs: list[str] = []

    if not search_q:
        # Reuse cached Gemini image_queries if this card was previously enriched (0 tokens)
        tgt = (db.get_setting("target_lang", "tr") or "tr").lower().strip()[:2]
        cache_key = _enrichment_cache_key(card["word"], card.get("sentence") or "", "en", tgt)
        cached = db.get_enrichment_cache(cache_key)
        if cached and isinstance(cached.get("payload"), dict):
            c_qs = [str(x).strip() for x in (cached["payload"].get("image_queries") or []) if str(x).strip()]
            if c_qs:
                search_q = c_qs[0]
                extra_qs = c_qs[1:3]
        if not search_q:
            search_q = card["word"]

    combined: list[dict[str, str]] = []
    seen: set[str] = set()

    cur_url = (card.get("image_url") or "").strip()
    if cur_url:
        seen.add(cur_url)
        combined.append(
            {
                "url": cur_url,
                "title": "Mevcut Görsel",
                "source": "ai" if cur_url.startswith("/api/card-images/") else "current",
            }
        )

    for local_img in list_local_card_images(card["word"]):
        if local_img["url"] not in seen:
            seen.add(local_img["url"])
            combined.append(local_img)

    web_imgs = search_images(search_q, extra_queries=extra_qs, limit=limit, client=client)
    for img in web_imgs:
        if img["url"] not in seen:
            seen.add(img["url"])
            combined.append(img)

    return {
        "status": "ok",
        "query": search_q,
        "images": combined[: max(limit + 2, 10)],
        "has_gemini_key": bool(get_gemini_api_key()),
    }
