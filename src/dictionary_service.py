"""Built-in bilingual dictionary & translation lookup with local SQLite cache."""

from __future__ import annotations

from typing import Any

import httpx

from src import db
from src.dictation_engine import normalize

FREE_DICT_URL = "https://api.dictionaryapi.dev/api/v2/entries/en/{word}"
GOOGLE_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
MYMEMORY_URL = "https://api.mymemory.translated.net/get"


def lookup_word(
    word: str,
    *,
    source_lang: str = "en",
    target_lang: str = "tr",
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    cleaned = (word or "").strip().strip(".,!?;:\"'()[]{}<>…—–-♪♫")
    word_norm = normalize(cleaned)
    if not cleaned or not word_norm:
        return {"status": "invalid", "message": "Geçerli bir kelime seçin."}

    src_l = (source_lang or "en").lower().strip()[:2]
    tgt_l = (target_lang or "tr").lower().strip()[:2]

    cached = db.get_dictionary_cache(word_norm, src_l, tgt_l)
    if cached is not None:
        return {**cached, "status": "ok", "cached": True}

    own_client = client is None
    http = client or httpx.Client(timeout=8.0)

    phonetic = ""
    audio_url = ""
    definitions: list[dict[str, str]] = []
    translation = ""
    offline_errors = 0

    try:
        # 1. English dictionary definitions + phonetics + audio
        if src_l == "en":
            try:
                resp = http.get(FREE_DICT_URL.format(word=cleaned.lower()))
                if resp.status_code == 200:
                    entries = resp.json()
                    if isinstance(entries, list) and entries:
                        entry = entries[0]
                        phonetic = str(entry.get("phonetic") or "")
                        fallback_audio = ""
                        for p in entry.get("phonetics") or []:
                            if not phonetic and p.get("text"):
                                phonetic = str(p["text"])
                            cand_audio = str(p.get("audio") or "").strip()
                            if cand_audio:
                                if cand_audio.startswith("//"):
                                    cand_audio = "https:" + cand_audio
                                if "-us.mp3" in cand_audio.lower():
                                    audio_url = cand_audio
                                elif not fallback_audio:
                                    fallback_audio = cand_audio
                        if not audio_url:
                            audio_url = fallback_audio
                        for meaning in entry.get("meanings") or []:
                            pos = str(meaning.get("partOfSpeech") or "")
                            for d in (meaning.get("definitions") or [])[:2]:
                                definitions.append(
                                    {
                                        "part_of_speech": pos,
                                        "definition": str(d.get("definition") or ""),
                                        "example": str(d.get("example") or ""),
                                    }
                                )
                                if len(definitions) >= 4:
                                    break
                            if len(definitions) >= 4:
                                break
            except (httpx.RequestError, OSError):
                offline_errors += 1

        # 2. Bilingual translation (Google Translate primary, MyMemory fallback)
        if src_l != tgt_l:
            try:
                resp_g = http.get(
                    GOOGLE_TRANSLATE_URL,
                    params={"client": "gtx", "sl": src_l, "tl": tgt_l, "dt": "t", "q": cleaned},
                )
                if resp_g.status_code == 200:
                    gdata = resp_g.json()
                    if isinstance(gdata, list) and gdata and isinstance(gdata[0], list):
                        parts = [str(seg[0]) for seg in gdata[0] if isinstance(seg, list) and seg and seg[0]]
                        cand = "".join(parts).strip()
                        if cand and cand.lower() != cleaned.lower():
                            translation = cand
            except (httpx.RequestError, OSError, ValueError):
                offline_errors += 1

            if not translation:
                try:
                    resp_t = http.get(
                        MYMEMORY_URL,
                        params={"q": cleaned, "langpair": f"{src_l}|{tgt_l}"},
                    )
                    if resp_t.status_code == 200:
                        tdata = resp_t.json()
                        trans = str((tdata.get("responseData") or {}).get("translatedText") or "").strip()
                        if trans and trans.lower() != cleaned.lower():
                            translation = trans
                        else:
                            for m in tdata.get("matches") or []:
                                cand = str(m.get("translation") or "").strip()
                                if cand and cand.lower() != cleaned.lower():
                                    translation = cand
                                    break
                except (httpx.RequestError, OSError, ValueError):
                    offline_errors += 1

        if not definitions and not translation and offline_errors > 0:
            return {
                "status": "offline",
                "word": cleaned,
                "message": "Çevrimdışı: sözlük bilgisi alınamadı. Yine de flashcard olarak kaydedebilirsiniz.",
            }

        payload = {
            "word": cleaned,
            "source_lang": src_l,
            "target_lang": tgt_l,
            "phonetic": phonetic,
            "audio_url": audio_url,
            "translation": translation,
            "definitions": definitions,
        }
        if definitions or translation:
            db.put_dictionary_cache(word_norm, src_l, tgt_l, payload)

        return {**payload, "status": "ok", "cached": False}
    finally:
        if own_client:
            http.close()
