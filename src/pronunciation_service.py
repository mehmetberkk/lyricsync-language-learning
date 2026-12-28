"""High-quality native pronunciation audio service with local MP3 disk caching.

Priority cascade (zero API keys required):
1. Local disk cache (``data/tts_cache/``) — instant 0 ms replay, works offline once cached.
2. Cambridge Dictionary real human US/UK studio MP3 (English single words with exact headword match).
3. Free Dictionary API real human MP3 (English single words, preferring US/UK recording).
4. Google Translate Neural TTS MP3 (inflected words, phrases, sentences, and all 10 languages).

If all network sources fail and the audio is not cached, returns ``status="unavailable"``
so the frontend never falls back to garbled/wrong-language OS voices.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from src.dictation_engine import normalize
from src.paths import DATA_DIR, RESOURCE_DIR

BASE_DIR = RESOURCE_DIR
TTS_CACHE_DIR = DATA_DIR / "tts_cache"

CAMBRIDGE_ENTRY_URL = "https://dictionary.cambridge.org/dictionary/english/{slug}"
CAMBRIDGE_BASE_URL = "https://dictionary.cambridge.org"
FREE_DICT_URL = "https://api.dictionaryapi.dev/api/v2/entries/en/{word}"
GOOGLE_TTS_URL = "https://translate.google.com/translate_tts"

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

_SINGLE_ENGLISH_WORD_RE = re.compile(r"^[A-Za-z][A-Za-z'\-]{0,38}$")
_CAMBRIDGE_HW_RE = re.compile(r'class="hw dhw">([^<]+)<', re.IGNORECASE)
_CAMBRIDGE_US_MP3_RE = re.compile(r"/media/english/us_pron/[^\"'\s]+\.mp3", re.IGNORECASE)
_CAMBRIDGE_UK_MP3_RE = re.compile(r"/media/english/uk_pron/[^\"'\s]+\.mp3", re.IGNORECASE)

LANG_TO_GOOGLE_TL: dict[str, str] = {
    "en": "en-US",
    "es": "es",
    "fr": "fr",
    "de": "de",
    "it": "it",
    "pt": "pt-BR",
    "tr": "tr",
    "ja": "ja",
    "ko": "ko",
    "nl": "nl",
}


def _clean_text(text: str) -> str:
    cleaned = " ".join((text or "").strip().split())
    cleaned = cleaned.strip(".,!?;:\"'()[]{}<>…—–-♪♫")
    return cleaned[:200].strip()


def _is_valid_mp3(raw: bytes, content_type: str = "") -> bool:
    if not raw or len(raw) < 512:
        return False
    ct = (content_type or "").lower()
    if "html" in ct or "json" in ct or "text/" in ct:
        return False
    if raw.startswith(b"ID3"):
        return True
    if len(raw) >= 2 and raw[0] == 0xFF and (raw[1] & 0xE0) == 0xE0:
        return True
    if "audio/" in ct:
        return True
    return False


def _cache_path(text: str, lang: str, accent: str) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "-", normalize(text) or "word").strip("-")[:28] or "word"
    digest = hashlib.sha1(f"{lang}:{accent}:{text.lower()}".encode("utf-8")).hexdigest()[:12]
    return TTS_CACHE_DIR / f"{lang}_{accent}_{slug}_{digest}.mp3"


def _fetch_cambridge_human_mp3(
    word: str,
    *,
    accent: str,
    http: httpx.Client,
) -> bytes | None:
    slug = quote(word.lower().replace(" ", "-"), safe="-'")
    try:
        resp = http.get(CAMBRIDGE_ENTRY_URL.format(slug=slug))
        if resp.status_code != 200 or 'class="pr entry-body__el"' not in resp.text:
            return None

        # Strictly isolate the first dictionary entry so sidebar "Word of the Day" audio is never picked.
        entry_chunk = resp.text.split('class="pr entry-body__el"', 1)[1][:7500]
        hw_match = _CAMBRIDGE_HW_RE.search(entry_chunk)
        if not hw_match:
            return None
        headword = hw_match.group(1).strip().lower()
        # Require exact match (prevent e.g. "bruises" playing singular "bruise")
        if headword != word.lower():
            return None

        us_list = _CAMBRIDGE_US_MP3_RE.findall(entry_chunk)
        uk_list = _CAMBRIDGE_UK_MP3_RE.findall(entry_chunk)
        ordered = (uk_list + us_list) if accent == "uk" else (us_list + uk_list)
        if not ordered:
            return None

        audio_resp = http.get(f"{CAMBRIDGE_BASE_URL}{ordered[0]}")
        if audio_resp.status_code == 200 and _is_valid_mp3(
            audio_resp.content, audio_resp.headers.get("content-type", "")
        ):
            return audio_resp.content
    except (httpx.RequestError, OSError, ValueError):
        return None
    return None


def _pick_freedict_audio_url(entries: list[Any], word: str, accent: str) -> str:
    if not entries or not isinstance(entries[0], dict):
        return ""
    entry_word = str(entries[0].get("word") or "").strip().lower()
    if entry_word and entry_word != word.lower():
        return ""

    urls: list[str] = []
    for entry in entries[:2]:
        if not isinstance(entry, dict):
            continue
        for p in entry.get("phonetics") or []:
            if not isinstance(p, dict):
                continue
            u = str(p.get("audio") or "").strip()
            if u.startswith("//"):
                u = "https:" + u
            if u.startswith(("http://", "https://")) and u not in urls:
                urls.append(u)

    if not urls:
        return ""

    preferred = "-uk.mp3" if accent == "uk" else "-us.mp3"
    secondary = "-us.mp3" if accent == "uk" else "-uk.mp3"
    for marker in (preferred, secondary):
        for u in urls:
            if marker in u.lower():
                return u
    return urls[0]


def _fetch_freedict_human_mp3(
    word: str,
    *,
    accent: str,
    http: httpx.Client,
) -> bytes | None:
    try:
        resp = http.get(FREE_DICT_URL.format(word=quote(word.lower(), safe="")))
        if resp.status_code != 200:
            return None
        entries = resp.json()
        if not isinstance(entries, list):
            return None
        audio_url = _pick_freedict_audio_url(entries, word, accent)
        if not audio_url:
            return None
        audio_resp = http.get(audio_url)
        if audio_resp.status_code == 200 and _is_valid_mp3(
            audio_resp.content, audio_resp.headers.get("content-type", "")
        ):
            return audio_resp.content
    except (httpx.RequestError, OSError, ValueError):
        return None
    return None


def _fetch_google_tts_mp3(
    text: str,
    *,
    lang: str,
    accent: str,
    http: httpx.Client,
) -> bytes | None:
    if lang == "en":
        tl = "en-GB" if accent == "uk" else "en-US"
    else:
        tl = LANG_TO_GOOGLE_TL.get(lang, lang)
    try:
        resp = http.get(
            GOOGLE_TTS_URL,
            params={
                "ie": "UTF-8",
                "client": "tw-ob",
                "tl": tl,
                "q": text,
            },
        )
        if resp.status_code == 200 and _is_valid_mp3(
            resp.content, resp.headers.get("content-type", "")
        ):
            return resp.content
    except (httpx.RequestError, OSError, ValueError):
        return None
    return None


def get_pronunciation_audio(
    text: str,
    *,
    lang: str = "en",
    accent: str = "us",
    use_cache: bool = True,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Return studio-quality MP3 bytes for a word or phrase, with persistent disk caching."""
    cleaned = _clean_text(text)
    if not cleaned:
        return {"status": "invalid", "message": "Telaffuz edilecek kelime boş olamaz."}

    lang_code = (lang or "en").lower().strip()[:2] or "en"
    accent_code = "uk" if (accent or "us").lower().strip() == "uk" else "us"

    cache_file = _cache_path(cleaned, lang_code, accent_code)
    if use_cache and cache_file.is_file():
        try:
            cached_bytes = cache_file.read_bytes()
            if _is_valid_mp3(cached_bytes, "audio/mpeg"):
                return {
                    "status": "ok",
                    "audio_bytes": cached_bytes,
                    "media_type": "audio/mpeg",
                    "source": "cache",
                }
        except OSError:
            pass

    own_client = client is None
    http = client or httpx.Client(
        timeout=8.0,
        follow_redirects=True,
        headers={"User-Agent": BROWSER_UA},
    )
    try:
        audio_bytes: bytes | None = None
        source = ""

        is_single_en = lang_code == "en" and bool(_SINGLE_ENGLISH_WORD_RE.match(cleaned))
        if is_single_en:
            audio_bytes = _fetch_cambridge_human_mp3(cleaned, accent=accent_code, http=http)
            if audio_bytes:
                source = "cambridge"

        if audio_bytes is None and is_single_en:
            audio_bytes = _fetch_freedict_human_mp3(cleaned, accent=accent_code, http=http)
            if audio_bytes:
                source = "dictionaryapi"

        if audio_bytes is None:
            audio_bytes = _fetch_google_tts_mp3(cleaned, lang=lang_code, accent=accent_code, http=http)
            if audio_bytes:
                source = "google_tts"

        if not audio_bytes:
            return {
                "status": "unavailable",
                "message": "Yüksek kaliteli telaffuz şu an alınamadı. İnternet bağlantınızı kontrol edin.",
            }

        if use_cache:
            try:
                TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                cache_file.write_bytes(audio_bytes)
            except OSError:
                pass

        return {
            "status": "ok",
            "audio_bytes": audio_bytes,
            "media_type": "audio/mpeg",
            "source": source,
        }
    finally:
        if own_client:
            http.close()
