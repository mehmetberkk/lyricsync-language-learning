"""Rich flashcard enrichment:
- Multi-provider context-aware AI (Gemini, OpenAI, Anthropic Claude, OpenRouter, Groq, DeepSeek, xAI, Mistral, or Custom OpenAI-compatible / Ollama)
- Bespoke AI visual generation (Gemini, OpenAI, xAI, or OpenAI-compatible image endpoint) cached locally
- Smart multi-source photographic image search (Openverse + Wikimedia Commons bitmap + Wikipedia filtered)
- Free multi-source dictionary & translation fallback (always translating the song lyric sentence too)
"""

from __future__ import annotations

import base64
import hashlib
import html as html_lib
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import httpx

from src import db
from src.dictation_engine import normalize
from src.paths import DATA_DIR, RESOURCE_DIR

BASE_DIR = RESOURCE_DIR
CARD_IMAGES_DIR = DATA_DIR / "card_images"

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

AI_PROVIDERS: dict[str, dict[str, Any]] = {
    "gemini": {
        "id": "gemini",
        "label": "Google Gemini",
        "style": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "models": GEMINI_MODELS,
        "supports_image": True,
        "image_models": GEMINI_IMAGE_MODELS,
        "placeholder": "AIza...",
        "env_var": "GEMINI_API_KEY",
    },
    "openai": {
        "id": "openai",
        "label": "OpenAI (ChatGPT)",
        "style": "openai",
        "base_url": "https://api.openai.com/v1",
        "models": ("gpt-4o-mini", "gpt-4.1-mini"),
        "supports_image": True,
        "image_models": ("gpt-image-1-mini", "gpt-image-1", "dall-e-3"),
        "placeholder": "sk-proj-... veya sk-...",
        "env_var": "OPENAI_API_KEY",
    },
    "anthropic": {
        "id": "anthropic",
        "label": "Anthropic (Claude)",
        "style": "anthropic",
        "base_url": "https://api.anthropic.com/v1",
        "models": ("claude-haiku-4-5-20251001", "claude-3-5-haiku-latest", "claude-3-5-sonnet-latest"),
        "supports_image": False,
        "image_models": (),
        "placeholder": "sk-ant-...",
        "env_var": "ANTHROPIC_API_KEY",
    },
    "openrouter": {
        "id": "openrouter",
        "label": "OpenRouter",
        "style": "openai",
        "base_url": "https://openrouter.ai/api/v1",
        "models": ("google/gemini-2.5-flash", "openai/gpt-4o-mini"),
        "supports_image": False,
        "image_models": (),
        "placeholder": "sk-or-v1-...",
        "env_var": "OPENROUTER_API_KEY",
    },
    "groq": {
        "id": "groq",
        "label": "Groq",
        "style": "openai",
        "base_url": "https://api.groq.com/openai/v1",
        "models": ("llama-3.3-70b-versatile", "llama-3.1-8b-instant"),
        "supports_image": False,
        "image_models": (),
        "placeholder": "gsk_...",
        "env_var": "GROQ_API_KEY",
    },
    "deepseek": {
        "id": "deepseek",
        "label": "DeepSeek",
        "style": "openai",
        "base_url": "https://api.deepseek.com",
        "models": ("deepseek-chat",),
        "supports_image": False,
        "image_models": (),
        "placeholder": "sk-...",
        "env_var": "DEEPSEEK_API_KEY",
    },
    "xai": {
        "id": "xai",
        "label": "xAI (Grok)",
        "style": "openai",
        "base_url": "https://api.x.ai/v1",
        "models": ("grok-3-mini", "grok-2-latest"),
        "supports_image": True,
        "image_models": ("grok-2-image",),
        "placeholder": "xai-...",
        "env_var": "XAI_API_KEY",
    },
    "mistral": {
        "id": "mistral",
        "label": "Mistral AI",
        "style": "openai",
        "base_url": "https://api.mistral.ai/v1",
        "models": ("mistral-small-latest",),
        "supports_image": False,
        "image_models": (),
        "placeholder": "Mistral API Key...",
        "env_var": "MISTRAL_API_KEY",
    },
    "custom": {
        "id": "custom",
        "label": "Özel / OpenAI Uyumlu (Ollama, Together, vb.)",
        "style": "openai",
        "base_url": "",
        "models": ("gpt-4o-mini",),
        "supports_image": True,
        "image_models": ("dall-e-3",),
        "placeholder": "API Key (yerel Ollama için boş bırakılabilir)",
        "env_var": "AI_API_KEY",
    },
}

VALID_AI_PROVIDERS = ("auto", *AI_PROVIDERS.keys())

GOOGLE_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
FREE_DICT_URL = "https://api.dictionaryapi.dev/api/v2/entries/en/{word}"
BING_IMAGES_ASYNC_URL = "https://www.bing.com/images/async"
OPENVERSE_URL = "https://api.openverse.org/v1/images/"
WIKIMEDIA_COMMONS_SEARCH_URL = "https://api.wikimedia.org/core/v1/commons/search/page"
WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "LyricSyncStudio/2.0 (https://localhost)"
BING_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,tr;q=0.8",
}

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WIKI_THUMB_SIZE_RE = re.compile(r"/\d+px-")
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.IGNORECASE)
_BING_META_RE = re.compile(r'\bm="(\{[^"]+\})"')
_TURKISH_CHAR_RE = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
_WORD_TOKEN_RE = re.compile(r"[A-Za-zçğıöşüÇĞİÖŞÜ'’-]+")
_CONTEXT_STOPWORDS = frozenset(
    {
        "i", "me", "my", "mine", "myself", "you", "your", "yours", "yourself",
        "he", "him", "his", "she", "her", "hers", "it", "its", "we", "us", "our",
        "they", "them", "their", "the", "a", "an", "and", "or", "but", "if", "so",
        "as", "of", "at", "by", "for", "with", "about", "into", "through", "from",
        "up", "down", "in", "out", "on", "off", "over", "under", "to", "too",
        "very", "just", "only", "now", "then", "here", "there", "when", "where",
        "why", "how", "all", "any", "both", "each", "few", "more", "most", "some",
        "such", "no", "nor", "not", "own", "same", "than", "that", "this", "these",
        "those", "is", "am", "are", "was", "were", "be", "been", "being", "have",
        "has", "had", "do", "does", "did", "will", "would", "shall", "should",
        "can", "could", "may", "might", "must", "im", "ive", "id", "ill", "youre",
        "youve", "hes", "shes", "its", "were", "theyre", "dont", "doesnt", "didnt",
        "cant", "wont", "aint", "gonna", "wanna", "gotta", "yeah", "yea", "oh",
        "ooh", "ah", "uh", "la", "na", "hey", "like", "know", "got", "get", "make",
        "made", "let", "say", "said", "see", "come", "came", "go", "went", "take",
        "took", "one", "two", "still", "even", "ever", "never", "back", "way",
        "ve", "veya", "ama", "fakat", "bir", "bu", "su", "o", "ben", "sen", "biz",
        "siz", "onlar", "da", "de", "ki", "mi", "mu", "ile", "icin", "gibi", "cok",
        "daha", "en", "ne", "nasil", "neden", "kadar", "olarak", "olan", "olmak",
        "etmek", "yapmak", "sey", "biraz", "icinde", "uzerinde", "anlam", "demek",
    }
)
_BAD_IMAGE_TITLE_RE = re.compile(
    r"\b(svg|pdf|logo|icon|flag|coat of arms|emblem|seal|map|diagram|chart|graph|census|"
    r"signature|autograph|grave|cemetery|tombstone|fort|asteroid|planet|crater|mercury|"
    r"humping|porn|nude|nsfw|geograph\.org\.uk|sheet music|book cover|magazine|newspaper|"
    r"screenshot|band|concert|album|discography|statue of|monument|"
    r"clipart|coloring page|worksheet|crossword|scrabble|word art|flashcard|definition|"
    r"pronunciation|dictionary|thesaurus|grammar|lyrics|chords|quote|meme)\b",
    re.IGNORECASE,
)

# Avoid wasting latency on Openverse after 429 daily quota exhaustion
_openverse_blocked_until: float = 0.0


def list_ai_providers() -> list[dict[str, Any]]:
    """Return UI-friendly metadata for all supported AI providers."""
    out: list[dict[str, Any]] = [
        {
            "id": "auto",
            "label": "Otomatik Algıla (API anahtarından)",
            "default_model": "",
            "placeholder": "AIza... / sk-... / sk-ant-... / sk-or-... / gsk_... / xai-...",
            "supports_image": True,
            "needs_base_url": False,
        }
    ]
    for pid, meta in AI_PROVIDERS.items():
        out.append(
            {
                "id": pid,
                "label": meta["label"],
                "default_model": meta["models"][0] if meta["models"] else "",
                "placeholder": meta["placeholder"],
                "supports_image": bool(meta["supports_image"]),
                "needs_base_url": pid == "custom",
            }
        )
    return out


def detect_provider_from_key(api_key: str) -> str:
    """Infer the AI provider from common API key prefixes."""
    k = (api_key or "").strip()
    if not k:
        return ""
    if k.startswith("AIza") or k.startswith("AQ."):
        return "gemini"
    if k.startswith("sk-ant-"):
        return "anthropic"
    if k.startswith("sk-or-"):
        return "openrouter"
    if k.startswith("gsk_"):
        return "groq"
    if k.startswith("xai-"):
        return "xai"
    if k.startswith("sk-"):
        return "openai"
    return "openai"


def provider_label(provider_id: str) -> str:
    if provider_id in AI_PROVIDERS:
        return str(AI_PROVIDERS[provider_id]["label"])
    if provider_id == "cache":
        return "Yerel Önbellek"
    return "Zengin Sözlük"


def get_ai_config(
    *,
    provider_override: str | None = None,
    api_key_override: str | None = None,
    model_override: str | None = None,
    base_url_override: str | None = None,
) -> dict[str, Any]:
    """Resolve the active AI provider configuration from DB settings, legacy gemini_api_key, and env vars."""
    raw_provider = (
        provider_override
        if provider_override is not None
        else (db.get_setting("ai_provider", "auto") or "auto")
    ).strip().lower()
    if raw_provider not in VALID_AI_PROVIDERS:
        raw_provider = "auto"

    custom_model = (
        model_override if model_override is not None else (db.get_setting("ai_model") or "")
    ).strip()
    custom_base_url = (
        base_url_override if base_url_override is not None else (db.get_setting("ai_base_url") or "")
    ).strip()

    key = (api_key_override or "").strip()
    used_legacy_gemini = False
    detected_env_provider = ""

    if not key:
        key = (db.get_setting("ai_api_key") or "").strip()

    if not key:
        legacy_gem = (db.get_setting("gemini_api_key") or "").strip()
        if legacy_gem and raw_provider in ("auto", "gemini"):
            key = legacy_gem
            used_legacy_gemini = True

    if not key:
        if raw_provider in AI_PROVIDERS:
            env_name = AI_PROVIDERS[raw_provider]["env_var"]
            key = os.environ.get(env_name, "").strip() or os.environ.get("AI_API_KEY", "").strip()
        else:
            generic_env = os.environ.get("AI_API_KEY", "").strip()
            if generic_env:
                key = generic_env
            else:
                for pid, meta in AI_PROVIDERS.items():
                    if pid == "custom":
                        continue
                    val = os.environ.get(meta["env_var"], "").strip()
                    if val:
                        key = val
                        detected_env_provider = pid
                        break

    if raw_provider == "auto":
        if used_legacy_gemini:
            resolved = "gemini"
        elif detected_env_provider:
            resolved = detected_env_provider
        elif custom_base_url and not key:
            resolved = "custom"
        elif key:
            resolved = detect_provider_from_key(key)
        else:
            resolved = ""
    else:
        resolved = raw_provider

    meta = AI_PROVIDERS.get(resolved)
    effective_base_url = custom_base_url or (str(meta["base_url"]) if meta else "")
    is_configured = bool(key) or (resolved == "custom" and bool(effective_base_url))

    if not is_configured:
        resolved = ""
        meta = None

    return {
        "configured_provider": raw_provider,
        "provider": resolved,
        "provider_label": str(meta["label"]) if meta else "",
        "style": str(meta["style"]) if meta else "",
        "api_key": key,
        "model": custom_model,
        "base_url": effective_base_url,
        "has_key": bool(key),
        "is_configured": is_configured,
        "supports_image": bool(meta["supports_image"]) if meta else False,
    }


def get_gemini_api_key() -> str:
    """Backwards-compatible accessor for Gemini API key."""
    saved = (db.get_setting("gemini_api_key") or "").strip()
    if saved:
        return saved
    cfg = get_ai_config()
    if cfg["provider"] == "gemini" and cfg["api_key"]:
        return str(cfg["api_key"])
    return os.environ.get("GEMINI_API_KEY", "").strip()


def has_ai_configured() -> bool:
    return bool(get_ai_config()["is_configured"])


def is_auto_ai_image_enabled() -> bool:
    """Opt-in setting for automatic AI image generation (False by default to save AI tokens)."""
    return (db.get_setting("ai_auto_image", "false") or "false").strip().lower() in ("true", "1", "yes")


def is_auto_ai_text_enabled() -> bool:
    """Whether automatic background card capture may call AI text ('auto') or wait for manual click ('manual')."""
    return (db.get_setting("ai_auto_text", "auto") or "auto").strip().lower() != "manual"


def _extract_json_object(text: str) -> dict[str, Any] | None:
    """Robustly parse a JSON object from LLM text output (handles ```json fences and stray prose)."""
    raw = (text or "").strip()
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    m = _JSON_FENCE_RE.search(raw)
    if m:
        try:
            parsed = json.loads(m.group(1).strip())
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(raw[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return None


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


def _search_bing_images(q: str, limit: int, http: httpx.Client, seen: set[str]) -> list[dict[str, str]]:
    """Fetch high-relevance photographic thumbnails from Bing Images (works natively in EN & TR)."""
    out: list[dict[str, str]] = []
    if not q or limit <= 0:
        return out
    try:
        r = http.get(
            BING_IMAGES_ASYNC_URL,
            params={
                "q": q,
                "first": 1,
                "count": max(12, limit * 3),
                "mmasync": 1,
                "adlt": "strict",
            },
            headers=BING_HEADERS,
        )
        if r.status_code != 200 or not r.text:
            return out
        for raw_meta in _BING_META_RE.findall(r.text):
            try:
                obj = json.loads(html_lib.unescape(raw_meta))
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            # Prefer Bing's fast CDN thumbnail (turl) which never 403-hotlink-blocks
            url = str(obj.get("turl") or obj.get("murl") or "").strip()
            title = str(obj.get("t") or q).strip()
            if not url or not url.startswith(("http://", "https://")) or url in seen:
                continue
            if not _is_good_photo_candidate(url, title):
                continue
            seen.add(url)
            out.append({"url": url, "title": title[:110], "source": "bing"})
            if len(out) >= limit:
                break
    except (httpx.RequestError, OSError, ValueError):
        pass
    return out


def _looks_turkish(text: str) -> bool:
    if not text:
        return False
    if _TURKISH_CHAR_RE.search(text):
        return True
    toks = {normalize(t) for t in _WORD_TOKEN_RE.findall(text)}
    tr_hints = {
        "ve", "bir", "icin", "gibi", "olan", "olmak", "etmek", "yapmak", "adam",
        "kadin", "insan", "cocuk", "gece", "gunes", "yagmur", "deniz", "dag", "yol",
        "kalp", "goz", "el", "ev", "pencere", "sokak", "sehir", "uzgun", "mutlu",
        "yalniz", "karanlik", "isik", "ates", "su", "ruzgar", "bulut", "yildiz",
    }
    return bool(toks & tr_hints)


def _extract_meaning_core(meaning: str) -> str:
    raw = (meaning or "").strip()
    if not raw:
        return ""
    raw = re.sub(r"\([^)]*\)", " ", raw)
    first = re.split(r"[;,\n|/•·—–]", raw, maxsplit=1)[0].strip()
    words = [w for w in first.split() if w][:6]
    return " ".join(words).strip(" .:-")


def _extract_sentence_context_query(word: str, sentence: str) -> str:
    clean_w = (word or "").strip()
    clean_s = (sentence or "").strip()
    if not clean_w or not clean_s:
        return ""
    tokens = _WORD_TOKEN_RE.findall(clean_s)
    if not tokens:
        return ""
    w_norm = normalize(clean_w)
    target_idx = next((i for i, t in enumerate(tokens) if normalize(t) == w_norm), -1)

    neighbors: list[tuple[int, str]] = []
    seen_norms = {w_norm}
    for idx, tok in enumerate(tokens):
        tn = normalize(tok)
        if not tn or len(tn) < 3 or tn in seen_norms or tn in _CONTEXT_STOPWORDS:
            continue
        seen_norms.add(tn)
        dist = abs(idx - target_idx) if target_idx >= 0 else idx
        neighbors.append((dist, tok.lower()))

    neighbors.sort(key=lambda item: item[0])
    picked = [tok for _, tok in neighbors[:3]]
    if not picked:
        return ""
    return f"{clean_w} {' '.join(picked)}".strip()


def build_contextual_image_queries(
    word: str = "",
    *,
    sentence: str = "",
    meaning: str = "",
    lang: str = "en",
    manual_query: str = "",
    cached_queries: list[str] | None = None,
    http: httpx.Client | None = None,
) -> list[str]:
    """Build prioritized bilingual (EN + TR) visual search queries from context sentence, meaning, or manual query."""
    queries: list[str] = []
    seen_low: set[str] = set()

    def _add(q: str) -> None:
        cleaned = " ".join((q or "").strip().split())
        if cleaned and cleaned.lower() not in seen_low:
            seen_low.add(cleaned.lower())
            queries.append(cleaned)

    manual = (manual_query or "").strip()
    if manual:
        _add(manual)
        if http is not None and _looks_turkish(manual):
            en_tr = _translate_text(manual, "tr", "en", http)
            if en_tr and en_tr.lower() != manual.lower():
                _add(en_tr)
        return queries[:3]

    # 1. Pre-computed AI visual scene queries (0 extra tokens if cached)
    for cq in cached_queries or []:
        _add(cq)

    clean_w = (word or "").strip()
    meaning_core = _extract_meaning_core(meaning)

    # 2. Contextual meaning (both translated English visual phrase + native Turkish phrase)
    if meaning_core:
        if http is not None and _looks_turkish(meaning_core):
            en_meaning = _translate_text(meaning_core, "tr", "en", http)
            if en_meaning:
                en_clean = " ".join(en_meaning.strip().split())
                if clean_w and normalize(clean_w) not in normalize(en_clean) and len(en_clean.split()) <= 3:
                    _add(f"{clean_w} {en_clean}")
                else:
                    _add(en_clean)
        elif clean_w and normalize(meaning_core) != normalize(clean_w):
            _add(f"{clean_w} {meaning_core}")
        _add(meaning_core)

    # 3. Context words extracted directly from the song lyric sentence around the word
    sent_q = _extract_sentence_context_query(clean_w, sentence)
    if sent_q:
        _add(sent_q)
        if http is not None and lang != "en" and lang:
            en_sent = _translate_text(sent_q, lang, "en", http)
            if en_sent and en_sent.lower() != sent_q.lower():
                _add(en_sent)

    # 4. Bare word fallback (prefer concrete photo framing only when no context existed)
    if clean_w:
        if not queries and lang == "en":
            _add(f"{clean_w} photo scene")
        _add(clean_w)

    return queries[:4]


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
    """Find context-accurate photographic thumbnails across Bing Images (EN+TR), Openverse, Wikimedia, and Wikipedia."""
    queries: list[str] = []
    for raw in [query, *(extra_queries or [])]:
        cleaned = (raw or "").strip()
        if cleaned and cleaned.lower() not in {x.lower() for x in queries}:
            queries.append(cleaned)
    if not queries:
        return []

    own_client = client is None
    http = client or httpx.Client(timeout=8.0, follow_redirects=True, headers={"User-Agent": USER_AGENT})
    images: list[dict[str, str]] = []
    seen: set[str] = set()

    try:
        # 1. Bing Images Async (primary: works natively in both English & Turkish with rich visual relevance)
        if len(queries) > 1:
            per_q = max(3, (limit + len(queries) - 1) // min(len(queries), 3))
            for q in queries[:3]:
                if len(images) >= limit:
                    break
                images.extend(_search_bing_images(q, min(per_q, limit - len(images)), http, seen))
        if len(images) < limit:
            for q in queries:
                if len(images) >= limit:
                    break
                images.extend(_search_bing_images(q, limit - len(images), http, seen))

        # 2. Openverse fallback
        for q in queries:
            if len(images) >= limit:
                break
            images.extend(_search_openverse(q, limit - len(images), http, seen))

        # 3. Wikimedia Commons Core v1 fallback
        for q in queries:
            if len(images) >= limit:
                break
            images.extend(_search_wikimedia_commons(q, limit - len(images), http, seen))

        # 4. Wikipedia PageImages fallback
        for q in queries:
            if len(images) >= limit:
                break
            images.extend(_search_wikipedia(q, limit - len(images), http, seen))
    finally:
        if own_client:
            http.close()

    return images[:limit]


def search_contextual_images(
    query: str,
    *,
    sentence: str = "",
    meaning: str = "",
    lang: str = "en",
    limit: int = 8,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Search images using bilingual context (word + lyric sentence + TR/EN meaning or manual query)."""
    cleaned_q = (query or "").strip()
    if not cleaned_q:
        return {"query": "", "queries": [], "images": []}

    own_client = client is None
    http = client or httpx.Client(timeout=8.0, follow_redirects=True, headers={"User-Agent": USER_AGENT})
    try:
        has_context = bool((sentence or "").strip() or (meaning or "").strip())
        if has_context:
            qs = build_contextual_image_queries(
                word=cleaned_q,
                sentence=sentence,
                meaning=meaning,
                lang=lang,
                http=http,
            )
        else:
            qs = build_contextual_image_queries(manual_query=cleaned_q, http=http)

        primary = qs[0] if qs else cleaned_q
        extras = qs[1:] if len(qs) > 1 else []
        imgs = search_images(primary, extra_queries=extras, limit=limit, client=http)
        return {"query": primary, "queries": qs or [cleaned_q], "images": imgs}
    finally:
        if own_client:
            http.close()


def _save_generated_image_bytes(
    word: str,
    raw_bytes: bytes,
    *,
    mime: str = "image/jpeg",
    model: str = "",
    provider: str = "",
) -> dict[str, Any] | None:
    if len(raw_bytes) < 512:
        return None
    low_mime = (mime or "image/jpeg").lower()
    ext = ".png" if "png" in low_mime else ".webp" if "webp" in low_mime else ".jpg"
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
        "provider": provider,
    }


def _generate_image_gemini(
    *,
    word: str,
    scene: str,
    api_key: str,
    http: httpx.Client,
) -> dict[str, Any] | None:
    for model in GEMINI_IMAGE_MODELS:
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            resp = http.post(
                endpoint,
                params={"key": api_key},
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
                mime = str(inline.get("mimeType") or inline.get("mime_type") or "image/jpeg")
                raw_bytes = base64.b64decode(inline["data"])
                saved = _save_generated_image_bytes(word, raw_bytes, mime=mime, model=model, provider="gemini")
                if saved:
                    return saved
        except Exception:
            continue
    return None


def _generate_image_openai_compat(
    *,
    word: str,
    scene: str,
    provider: str,
    base_url: str,
    api_key: str,
    models: tuple[str, ...],
    http: httpx.Client,
) -> dict[str, Any] | None:
    if not base_url:
        return None
    endpoint = base_url.rstrip("/")
    if not endpoint.endswith("/images/generations"):
        endpoint = f"{endpoint}/images/generations"

    headers: dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    for model in models:
        payload: dict[str, Any] = {
            "model": model,
            "prompt": scene,
            "n": 1,
        }
        if not model.startswith("gpt-image"):
            payload["response_format"] = "b64_json"
            if model.startswith("dall-e"):
                payload["size"] = "1024x1024"
        else:
            payload["size"] = "1024x1024"
            payload["quality"] = "low"

        try:
            resp = http.post(endpoint, headers=headers, json=payload)
            if resp.status_code != 200:
                continue
            data = resp.json()
            items = data.get("data") or []
            if not items or not isinstance(items[0], dict):
                continue
            first = items[0]
            if first.get("b64_json"):
                raw_bytes = base64.b64decode(first["b64_json"])
                saved = _save_generated_image_bytes(
                    word, raw_bytes, mime="image/png", model=model, provider=provider
                )
                if saved:
                    return saved
            elif first.get("url"):
                img_resp = http.get(str(first["url"]))
                if img_resp.status_code == 200 and img_resp.content:
                    mime = img_resp.headers.get("content-type", "image/png")
                    saved = _save_generated_image_bytes(
                        word, img_resp.content, mime=mime, model=model, provider=provider
                    )
                    if saved:
                        return saved
        except Exception:
            continue
    return None


def generate_card_image(
    *,
    word: str,
    meaning: str = "",
    sentence: str = "",
    visual_prompt: str = "",
    api_key: str | None = None,
    provider: str | None = None,
    base_url: str | None = None,
    client: httpx.Client | None = None,
    variation_seed: str = "",
) -> dict[str, Any] | None:
    """Generate a tailored, text-free flashcard illustration via the configured AI provider and cache it locally."""
    cfg = get_ai_config(
        provider_override=provider,
        api_key_override=api_key,
        base_url_override=base_url,
    )
    if not cfg["is_configured"] or not cfg["supports_image"]:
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
    http = client or httpx.Client(timeout=32.0, headers={"User-Agent": USER_AGENT})
    try:
        resolved = cfg["provider"]
        if resolved == "gemini":
            return _generate_image_gemini(
                word=word,
                scene=scene,
                api_key=cfg["api_key"],
                http=http,
            )
        meta = AI_PROVIDERS.get(resolved) or {}
        img_models = tuple(meta.get("image_models") or ())
        if not img_models:
            return None
        return _generate_image_openai_compat(
            word=word,
            scene=scene,
            provider=resolved,
            base_url=cfg["base_url"],
            api_key=cfg["api_key"],
            models=img_models,
            http=http,
        )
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


def _candidate_models(cfg: dict[str, Any]) -> list[str]:
    custom = (cfg.get("model") or "").strip()
    defaults = list((AI_PROVIDERS.get(cfg["provider"]) or {}).get("models") or ())
    if custom:
        return [custom, *[m for m in defaults if m != custom]]
    return defaults


def _extract_gemini_text_from_response(data: dict[str, Any]) -> str:
    candidates = data.get("candidates") or []
    if not candidates or not isinstance(candidates[0], dict):
        return ""
    parts = ((candidates[0].get("content") or {}).get("parts") or [])
    if not isinstance(parts, list):
        return ""
    # Prefer non-thought text parts (Gemini 2.5/3.x thinking models may emit thought parts first)
    non_thought = [
        str(p.get("text") or "")
        for p in parts
        if isinstance(p, dict) and p.get("text") and not p.get("thought")
    ]
    if non_thought:
        return "".join(non_thought).strip()
    any_text = [str(p.get("text") or "") for p in parts if isinstance(p, dict) and p.get("text")]
    return "".join(any_text).strip()


def _call_gemini_text(
    prompt: str,
    *,
    api_key: str,
    models: list[str],
    http: httpx.Client,
    max_tokens: int = 1024,
    json_mode: bool = True,
) -> tuple[str, str, int]:
    last_status = 0
    eff_tokens = max(256, int(max_tokens))
    for model in models:
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        gen_cfg: dict[str, Any] = {
            "temperature": 0.3,
            "maxOutputTokens": eff_tokens,
            # Disable thinking tokens on flash models so JSON output isn't starved by MAX_TOKENS
            "thinkingConfig": {"thinkingBudget": 0},
        }
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        try:
            resp = http.post(
                endpoint,
                params={"key": api_key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": gen_cfg,
                },
            )
            # Some Gemini models (e.g. non-thinking or lite variants) reject thinkingConfig with 400
            if resp.status_code == 400 and "thinkingConfig" in gen_cfg:
                cfg_no_think = {k: v for k, v in gen_cfg.items() if k != "thinkingConfig"}
                resp = http.post(
                    endpoint,
                    params={"key": api_key},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": cfg_no_think,
                    },
                )
            last_status = resp.status_code
            if resp.status_code in (401, 403):
                # Invalid / unauthorized key won't succeed on other models either — fail fast
                return "", "", last_status
            if resp.status_code != 200:
                continue
            data = resp.json()
            text = _extract_gemini_text_from_response(data)
            if text:
                return text, model, 200
        except Exception:
            continue
    return "", "", last_status


def _call_openai_compat_text(
    prompt: str,
    *,
    provider: str,
    base_url: str,
    api_key: str,
    models: list[str],
    http: httpx.Client,
    max_tokens: int = 500,
    json_mode: bool = True,
) -> tuple[str, str, int]:
    if not base_url:
        return "", "", 0
    endpoint = base_url.rstrip("/")
    if not endpoint.endswith("/chat/completions"):
        endpoint = f"{endpoint}/chat/completions"

    headers: dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if provider == "openrouter":
        headers["HTTP-Referer"] = "http://localhost:8888"
        headers["X-Title"] = "LyricSync Studio"

    system_msg = (
        "You are a concise language-learning assistant. Reply with a single valid JSON object only."
        if json_mode
        else "You are a helpful assistant."
    )

    last_status = 0
    for model in models:
        body: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.3,
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            resp = http.post(endpoint, headers=headers, json=body)
            # Some OpenAI-compatible servers (e.g. older Ollama/custom models) reject response_format
            if resp.status_code == 400 and "response_format" in body:
                body_no_fmt = {k: v for k, v in body.items() if k != "response_format"}
                resp = http.post(endpoint, headers=headers, json=body_no_fmt)
            last_status = resp.status_code
            if resp.status_code != 200:
                continue
            data = resp.json()
            msg = ((data.get("choices") or [{}])[0]).get("message") or {}
            content = msg.get("content") or ""
            if isinstance(content, list):
                content = "".join(
                    str(part.get("text") or "") for part in content if isinstance(part, dict)
                )
            if content:
                return str(content), model, 200
        except Exception:
            continue
    return "", "", last_status


def _call_anthropic_text(
    prompt: str,
    *,
    base_url: str,
    api_key: str,
    models: list[str],
    http: httpx.Client,
    max_tokens: int = 550,
    json_mode: bool = True,
) -> tuple[str, str, int]:
    endpoint = (base_url or "https://api.anthropic.com/v1").rstrip("/")
    if not endpoint.endswith("/messages"):
        endpoint = f"{endpoint}/messages"

    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    system_msg = (
        "You are a concise language-learning assistant. Respond with a single valid JSON object only, no markdown or extra commentary."
        if json_mode
        else "You are a helpful assistant."
    )

    last_status = 0
    for model in models:
        try:
            resp = http.post(
                endpoint,
                headers=headers,
                json={
                    "model": model,
                    "max_tokens": max_tokens,
                    "temperature": 0.3,
                    "system": system_msg,
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            last_status = resp.status_code
            if resp.status_code != 200:
                continue
            data = resp.json()
            blocks = data.get("content") or []
            text = "".join(
                str(b.get("text") or "")
                for b in blocks
                if isinstance(b, dict) and b.get("type") == "text"
            ).strip()
            if text:
                return text, model, 200
        except Exception:
            continue
    return "", "", last_status


def _call_provider_text(
    prompt: str,
    cfg: dict[str, Any],
    http: httpx.Client,
    *,
    max_tokens: int = 500,
    json_mode: bool = True,
) -> tuple[str, str, int]:
    models = _candidate_models(cfg)
    if not models:
        return "", "", 0
    style = cfg["style"]
    if style == "gemini":
        return _call_gemini_text(
            prompt,
            api_key=cfg["api_key"],
            models=models,
            http=http,
            max_tokens=max_tokens,
            json_mode=json_mode,
        )
    if style == "anthropic":
        return _call_anthropic_text(
            prompt,
            base_url=cfg["base_url"],
            api_key=cfg["api_key"],
            models=models,
            http=http,
            max_tokens=max_tokens,
            json_mode=json_mode,
        )
    return _call_openai_compat_text(
        prompt,
        provider=cfg["provider"],
        base_url=cfg["base_url"],
        api_key=cfg["api_key"],
        models=models,
        http=http,
        max_tokens=max_tokens,
        json_mode=json_mode,
    )


def test_ai_connection(
    *,
    provider: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Verify the configured (or unsaved) AI provider credentials with a minimal token request."""
    cfg = get_ai_config(
        provider_override=provider,
        api_key_override=api_key,
        model_override=model,
        base_url_override=base_url,
    )
    if not cfg["is_configured"]:
        if cfg["configured_provider"] == "custom":
            return {
                "status": "error",
                "message": "Özel sağlayıcı için en azından Base URL adresini girin (örn. http://localhost:11434/v1).",
            }
        return {
            "status": "error",
            "message": "Test etmek için önce bir API anahtarı girin.",
        }

    own_client = client is None
    http = client or httpx.Client(timeout=18.0, headers={"User-Agent": USER_AGENT})
    try:
        text, used_model, status_code = _call_provider_text(
            'Reply ONLY with JSON: {"ok": true}',
            cfg,
            http,
            max_tokens=128,
            json_mode=True,
        )
        if text:
            return {
                "status": "ok",
                "provider": cfg["provider"],
                "provider_label": cfg["provider_label"],
                "model": used_model,
                "supports_image": cfg["supports_image"],
                "message": f"{cfg['provider_label']} bağlantısı başarılı! (Model: {used_model})",
            }
        if status_code in (401, 403):
            msg = f"{cfg['provider_label']}: API anahtarı geçersiz veya yetkisiz (HTTP {status_code})."
        elif status_code == 429:
            msg = f"{cfg['provider_label']}: Kota veya hız limiti aşıldı (HTTP 429)."
        elif status_code == 404:
            msg = f"{cfg['provider_label']}: Model veya uç nokta bulunamadı (HTTP 404). Model adını / Base URL'yi kontrol edin."
        elif status_code:
            msg = f"{cfg['provider_label']} yanıt vermedi (HTTP {status_code}). Anahtar, sağlayıcı ve model adını kontrol edin."
        else:
            msg = f"{cfg['provider_label']} sunucusuna bağlanılamadı. İnternet bağlantısını veya Base URL adresini kontrol edin."
        return {
            "status": "error",
            "provider": cfg["provider"],
            "provider_label": cfg["provider_label"],
            "message": msg,
        }
    finally:
        if own_client:
            http.close()


def enrich_with_ai(
    word: str,
    *,
    sentence: str = "",
    source_lang: str = "en",
    target_lang: str = "tr",
    artist: str = "",
    title: str = "",
    include_image_prompt: bool = False,
    use_cache: bool = True,
    provider: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any] | None:
    cfg = get_ai_config(
        provider_override=provider,
        api_key_override=api_key,
        model_override=model,
        base_url_override=base_url,
    )
    if not cfg["is_configured"]:
        return None

    resolved_provider = cfg["provider"]
    cache_key = _enrichment_cache_key(word, sentence, source_lang, target_lang)
    if use_cache:
        cached = db.get_enrichment_cache(cache_key)
        if cached and cached.get("provider") == resolved_provider:
            payload = dict(cached["payload"])
            if not include_image_prompt or payload.get("image_prompt"):
                payload["cached"] = True
                payload.setdefault("provider_label", provider_label(resolved_provider))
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
    http = client or httpx.Client(timeout=24.0, headers={"User-Agent": USER_AGENT})
    try:
        text, used_model, _status = _call_provider_text(
            prompt,
            cfg,
            http,
            max_tokens=900,
            json_mode=True,
        )
        if not text:
            return None
        parsed = _extract_json_object(text)
        if not parsed:
            return None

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
            "provider": resolved_provider,
            "provider_label": cfg["provider_label"],
            "model": used_model,
            "meaning": str(parsed.get("meaning") or "").strip(),
            "sentence_translation": sentence_tr,
            "details": str(parsed.get("details") or "").strip(),
            "examples": final_examples,
            "image_query": image_queries[0],
            "image_queries": image_queries,
            "image_prompt": str(parsed.get("image_prompt") or "").strip(),
            "cached": False,
        }
        db.put_enrichment_cache(cache_key, resolved_provider, result)
        return result
    finally:
        if own_client:
            http.close()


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
    """Backwards-compatible wrapper for Gemini enrichment."""
    return enrich_with_ai(
        word,
        sentence=sentence,
        source_lang=source_lang,
        target_lang=target_lang,
        artist=artist,
        title=title,
        include_image_prompt=include_image_prompt,
        use_cache=use_cache,
        provider="gemini",
        api_key=api_key,
        client=client,
    )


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
        ctx_queries = build_contextual_image_queries(
            word=word,
            sentence=sentence,
            meaning=meaning,
            lang=source_lang,
            http=http,
        )
        if not ctx_queries:
            ctx_queries = [word]

        return {
            "provider": "free",
            "provider_label": "Zengin Sözlük",
            "meaning": meaning,
            "sentence_translation": sentence_tr,
            "details": "\n".join(detail_parts).strip(),
            "examples": final_examples,
            "image_query": ctx_queries[0],
            "image_queries": ctx_queries,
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
    include_images: bool = True,
    allow_gemini: bool = True,
    allow_ai: bool | None = None,
    use_cache: bool = True,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    cleaned = (word or "").strip().strip(".,!?;:\"'()[]{}<>…—–-♪♫")
    if not cleaned or not normalize(cleaned):
        return {"status": "invalid", "message": "Geçerli bir kelime girin."}

    tgt = (target_lang or db.get_setting("target_lang", "tr") or "tr").lower().strip()[:2]
    src = (source_lang or "en").lower().strip()[:2]
    can_use_ai = allow_gemini if allow_ai is None else bool(allow_ai)
    want_ai_image = bool(generate_ai_image and include_images)

    # Prefer configured AI provider when allowed, seamlessly fall back to rich free enrichment
    rich: dict[str, Any] | None = None
    if can_use_ai:
        rich = enrich_with_ai(
            cleaned,
            sentence=sentence,
            source_lang=src,
            target_lang=tgt,
            artist=artist,
            title=title,
            include_image_prompt=want_ai_image,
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

    candidate_items: list[dict[str, str]] = []
    if include_images:
        imgs = search_images(primary_q, extra_queries=extra_q, limit=8, client=client)
        if not imgs and primary_q.lower() != cleaned.lower():
            imgs = search_images(cleaned, limit=8, client=client)

        seen_urls: set[str] = set()

        # Reuse locally cached AI images for this word first (0 tokens)
        local_ai_imgs = list_local_card_images(cleaned)
        for local_img in local_ai_imgs:
            if local_img["url"] not in seen_urls:
                seen_urls.add(local_img["url"])
                candidate_items.append(local_img)

        # Optional bespoke AI flashcard visual (only when explicitly opted in via direct service call)
        if want_ai_image and rich["provider"] not in ("free", "cache") and not local_ai_imgs:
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
        "provider_label": rich.get("provider_label") or provider_label(rich["provider"]),
        "cached": bool(rich.get("cached", False)),
        "meaning": rich["meaning"],
        "sentence_translation": rich.get("sentence_translation") or "",
        "details": rich["details"],
        "examples": rich["examples"],
        "image_query": primary_q,
        "image_queries": img_queries or [primary_q],
        "image_prompt": rich.get("image_prompt") or "" if include_images else "",
        "image_url": candidate_items[0]["url"] if candidate_items else "",
        "image_candidates": [i["url"] for i in candidate_items],
        "images": candidate_items,
    }


def enrich_card(
    card_id: int,
    *,
    overwrite_meaning: bool = False,
    generate_ai_image: bool | None = None,
    include_images: bool = False,
    is_auto: bool = False,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Enrich a card with song-contextual meaning, details, and examples only.

    AI images are never generated during card enrichment; they are strictly
    on-demand via the explicit 'AI Görsel Üret' endpoints.
    """
    _ = generate_ai_image  # Kept for signature compatibility; AI images are strictly on-demand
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
            updated = db.update_card(
                card_id,
                meaning=reused_meaning,
                details=existing_rich.get("details") or "",
                examples=existing_rich.get("examples") or [],
                image_url=None,
            )
            cur_image = (card.get("image_url") or "").strip()
            return {
                "status": "ok",
                "provider": "cache",
                "provider_label": "Yerel Önbellek",
                "card": updated or card,
                "image_query": card["word"],
                "image_candidates": [cur_image] if cur_image else [],
                "images": [],
            }

    allow_ai = is_auto_ai_text_enabled() if is_auto else True

    rich = enrich_word(
        card["word"],
        sentence=card.get("sentence") or "",
        artist=card.get("source_artist") or "",
        title=card.get("source_title") or "",
        generate_ai_image=False,
        include_images=bool(include_images),
        allow_ai=allow_ai,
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
    new_image: str | None = (rich["image_url"] or None) if include_images else None
    updated = db.update_card(
        card_id,
        meaning=new_meaning,
        details=rich["details"],
        examples=rich["examples"],
        image_url=new_image,
    )
    # Mirror contextual details/examples (and contextual meaning if overwritten) to synced Spotify playlist copies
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
        "provider_label": rich.get("provider_label") or provider_label(rich["provider"]),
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
    """Return sensible bilingual context-aware image candidates for a card's carousel (0 AI tokens spent)."""
    card = db.get_card(card_id)
    if card is None:
        raise KeyError("Kart bulunamadı.")

    manual_q = (query or "").strip()
    cached_qs: list[str] = []

    if not manual_q:
        # Reuse cached AI image_queries if this card was previously enriched (0 tokens)
        tgt = (db.get_setting("target_lang", "tr") or "tr").lower().strip()[:2]
        cache_key = _enrichment_cache_key(card["word"], card.get("sentence") or "", "en", tgt)
        cached = db.get_enrichment_cache(cache_key)
        if cached and isinstance(cached.get("payload"), dict):
            cached_qs = [str(x).strip() for x in (cached["payload"].get("image_queries") or []) if str(x).strip()]

    own_client = client is None
    http = client or httpx.Client(timeout=8.0, follow_redirects=True, headers={"User-Agent": USER_AGENT})
    try:
        built_qs = build_contextual_image_queries(
            word=card["word"],
            sentence=card.get("sentence") or "",
            meaning=card.get("meaning") or "",
            lang="en",
            manual_query=manual_q,
            cached_queries=cached_qs,
            http=http,
        )
        search_q = built_qs[0] if built_qs else (manual_q or card["word"])
        extra_qs = built_qs[1:] if len(built_qs) > 1 else []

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

        web_imgs = search_images(search_q, extra_queries=extra_qs, limit=limit, client=http)
        for img in web_imgs:
            if img["url"] not in seen:
                seen.add(img["url"])
                combined.append(img)
    finally:
        if own_client:
            http.close()

    ai_cfg = get_ai_config()
    return {
        "status": "ok",
        "query": search_q,
        "images": combined[: max(limit + 2, 10)],
        "has_gemini_key": bool(get_gemini_api_key()),
        "has_ai_key": bool(ai_cfg["is_configured"]),
        "ai_supports_image": bool(ai_cfg["supports_image"]),
    }
