"""FastAPI HTTP API and static asset server for LyricSync Studio."""

from __future__ import annotations

import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src import (
    db,
    dictation_engine,
    dictionary_service,
    enrichment_service,
    exercise_service,
    flashcard_service,
    lrc_service,
    playlist_sync_service,
    pronunciation_service,
    quiz_service,
    spotify_client,
    youtube_service,
)

from src.paths import RESOURCE_DIR, STATIC_DIR

BASE_DIR = RESOURCE_DIR

VALID_MODES = {"write", "choice", "karaoke"}
VALID_DIFFICULTIES = {"beginner", "intermediate", "advanced", "expert"}
VALID_STYLES = {"relaxed", "arcade"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init()
    exercise_service.seed_curated_exercises()
    yield


app = FastAPI(title="LyricSync Studio", version="2.0.0", lifespan=lifespan)

if not STATIC_DIR.exists():
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.exception_handler(RequestValidationError)
async def _validation_exception_handler(_request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"detail": "Geçersiz istek parametreleri.", "errors": exc.errors()},
    )


@app.exception_handler(Exception)
async def _unhandled_exception_handler(_request: Request, _exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"status": "error", "message": "Beklenmeyen bir sunucu hatası oluştu."},
    )


# ---------------------------------------------------------------------------
# Request Models
# ---------------------------------------------------------------------------

class SeekBody(BaseModel):
    position_ms: int = Field(..., ge=0)


class SettingsPatch(BaseModel):
    mode: str | None = None
    difficulty: str | None = None
    game_style: str | None = None
    target_lang: str | None = None
    ui_lang: str | None = None
    strict_accents: str | bool | None = None
    playback_speed: str | float | None = None
    spotify_client_id: str | None = None
    gemini_api_key: str | None = None
    clear_gemini_key: bool = False
    ai_provider: str | None = None
    ai_api_key: str | None = None
    clear_ai_key: bool = False
    ai_model: str | None = None
    ai_base_url: str | None = None
    ai_auto_image: str | bool | None = None
    ai_auto_text: str | None = None


class TestAiBody(BaseModel):
    ai_provider: str | None = None
    ai_api_key: str | None = None
    ai_model: str | None = None
    ai_base_url: str | None = None


class PrepareBody(BaseModel):
    lines: list[str]
    difficulty: str = "beginner"
    language: str = "en"
    mode: str = "write"


class ParseLrcBody(BaseModel):
    lrc: str
    duration_ms: int = 0


class DeckCreateBody(BaseModel):
    name: str


class CardCreateBody(BaseModel):
    word: str
    sentence: str = ""
    meaning: str = ""
    details: str = ""
    examples: list[dict[str, Any]] = Field(default_factory=list)
    image_url: str = ""
    auto_enrich: bool = False


class CardUpdateBody(BaseModel):
    word: str | None = None
    sentence: str | None = None
    meaning: str | None = None
    details: str | None = None
    examples: list[dict[str, Any]] | None = None
    image_url: str | None = None


class CaptureBody(BaseModel):
    artist: str
    title: str
    word: str
    sentence: str = ""
    meaning: str = ""
    details: str = ""
    examples: list[dict[str, Any]] = Field(default_factory=list)
    image_url: str = ""
    spotify_track_id: str = ""
    spotify_playlist_id: str | None = None
    auto_enrich: bool = False
    update_if_exists: bool = False


class GenerateWordImageBody(BaseModel):
    word: str
    prompt: str = ""
    meaning: str = ""
    sentence: str = ""
    variation: str = ""


class PlayTrackBody(BaseModel):
    track_uri: str | None = None
    context_uri: str | None = None
    offset_uri: str | None = None
    position_ms: int | None = Field(None, ge=0)
    device_id: str | None = None


class PlaySearchBody(BaseModel):
    artist: str = ""
    title: str = ""
    spotify_track_id: str = ""
    position_ms: int | None = Field(None, ge=0)


class PlaylistWordBody(BaseModel):
    word: str
    meaning: str = ""
    sentence: str = ""
    track_id: str = ""
    artist: str = ""
    title: str = ""
    auto_enrich: bool = False


class EnrichCardBody(BaseModel):
    overwrite_meaning: bool = True
    generate_ai_image: bool | None = None


class GenerateCardImageBody(BaseModel):
    prompt: str = ""
    meaning: str = ""
    sentence: str = ""
    variation: str = ""


class RateBody(BaseModel):
    rating: str


class QuizCheckBody(BaseModel):
    card_id: int | None = None
    answer: str
    direction: str = "meaning"
    word: str = ""
    meaning: str = ""
    details: str = ""


class ExerciseBody(BaseModel):
    title: str
    artist: str
    synced_lrc: str
    youtube_url: str | None = None
    spotify_track_id: str | None = None
    language: str = "en"
    genre: str = "Pop"
    duration_ms: int = 0


class SessionBody(BaseModel):
    exercise_id: int | None = None
    source: str = "youtube"
    track_key: str
    title: str
    artist: str
    language: str = "en"
    mode: str = "write"
    difficulty: str = "beginner"
    game_style: str = "relaxed"
    hits: int = Field(0, ge=0)
    mistakes: int = Field(0, ge=0)
    skips: int = Field(0, ge=0)
    total_gaps: int = Field(0, ge=0)
    max_combo: int = Field(0, ge=0)
    score: int | None = Field(None, ge=0)
    speed_bonus: int = Field(0, ge=0)
    completed: bool = True


# ---------------------------------------------------------------------------
# System & Static
# ---------------------------------------------------------------------------

@app.get("/")
def serve_index(request: Request):
    # YouTube blocks music video embeds when Referer is a raw IP (127.0.0.1);
    # redirect browser hits on 127.0.0.1 -> localhost transparently.
    if request.url.hostname == "127.0.0.1":
        port_part = f":{request.url.port}" if request.url.port else ""
        return RedirectResponse(url=f"http://localhost{port_part}/", status_code=307)
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Arayüz dosyası bulunamadı.")
    return FileResponse(str(index_path), media_type="text/html; charset=utf-8")


@app.get("/api/health")
def health():
    return {"ok": True, "version": "2.0.0"}


@app.get("/api/languages")
def get_languages():
    return {"languages": youtube_service.SUPPORTED_LANGUAGES}


# ---------------------------------------------------------------------------
# Spotify Auth
# ---------------------------------------------------------------------------

@app.get("/api/auth/status")
def auth_status():
    return {
        "connected": spotify_client.is_connected(),
        "has_client_id": bool(spotify_client.get_client_id()),
    }


@app.post("/api/auth/login")
def auth_login():
    try:
        url = spotify_client.build_auth_url()
    except ValueError as exc:
        return {"status": "missing_client_id", "message": str(exc)}
    webbrowser.open(url)
    return {"status": "ok", "auth_url": url}


@app.get("/callback")
def auth_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    if error:
        return HTMLResponse(
            content=(
                "<!doctype html><html lang='tr'><head><meta charset='utf-8'>"
                "<title>Spotify Bağlantısı İptal Edildi</title>"
                "<style>body{font-family:system-ui,sans-serif;background:#0f1115;color:#f3f4f6;"
                "display:grid;place-items:center;min-height:100vh;margin:0;text-align:center}"
                ".box{background:#181c24;padding:32px;border-radius:14px;border:1px solid #2b3240;max-width:420px}"
                "</style></head><body><div class='box'><h2>Spotify Bağlantısı İptal Edildi</h2>"
                "<p>İzin verilmedi. Bu sekmeyi kapatıp uygulamaya dönebilirsiniz.</p></div></body></html>"
            ),
            status_code=400,
        )
    if not code or not state:
        return HTMLResponse(
            content="<html><body><h2>Eksik OAuth parametreleri.</h2></body></html>",
            status_code=400,
        )
    res = spotify_client.exchange_code(code, state)
    if res.get("status") != "ok":
        msg = res.get("message", "Spotify bağlantısı tamamlanamadı.")
        return HTMLResponse(
            content=(
                "<!doctype html><html lang='tr'><head><meta charset='utf-8'>"
                "<title>Spotify Bağlantı Hatası</title>"
                "<style>body{font-family:system-ui,sans-serif;background:#0f1115;color:#f3f4f6;"
                "display:grid;place-items:center;min-height:100vh;margin:0;text-align:center}"
                ".box{background:#181c24;padding:32px;border-radius:14px;border:1px solid #ef4444;max-width:420px}"
                "</style></head><body><div class='box'><h2>Bağlantı Hatası</h2>"
                f"<p>{msg}</p></div></body></html>"
            ),
            status_code=400,
        )

    return HTMLResponse(
        content=(
            "<!doctype html><html lang='tr'><head><meta charset='utf-8'>"
            "<title>Spotify Bağlandı</title>"
            "<style>body{font-family:system-ui,sans-serif;background:#0f1115;color:#f3f4f6;"
            "display:grid;place-items:center;min-height:100vh;margin:0;text-align:center}"
            ".box{background:#181c24;padding:32px;border-radius:14px;border:1px solid #22c55e;max-width:420px}"
            "a{color:#22c55e;text-decoration:none;font-weight:600}</style></head>"
            "<body><div class='box'><h2>Spotify Bağlandı</h2>"
            "<p>Artık uygulamaya dönebilirsiniz. Bu pencereyi kapatabilirsiniz.</p>"
            "<p><a href='http://localhost:8888'>LyricSync Studio'ya Dön</a></p></div>"
            "<script>setTimeout(()=>window.close(),1500);</script></body></html>"
        )
    )


@app.post("/api/auth/logout")
def auth_logout():
    spotify_client.disconnect()
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Spotify Playback Proxy
# ---------------------------------------------------------------------------

@app.get("/api/playback")
def get_playback():
    return spotify_client.get_playback()


@app.post("/api/playback/pause")
def playback_pause():
    return spotify_client.pause()


@app.post("/api/playback/play")
def playback_play(body: PlayTrackBody | None = None):
    if body is None:
        return spotify_client.play()
    return spotify_client.play(
        track_uri=body.track_uri,
        context_uri=body.context_uri,
        offset_uri=body.offset_uri,
        position_ms=body.position_ms,
        device_id=body.device_id,
    )


@app.post("/api/playback/play-search")
def playback_play_search(body: PlaySearchBody):
    return spotify_client.play_by_search(
        artist=body.artist,
        title=body.title,
        spotify_track_id=body.spotify_track_id,
        position_ms=body.position_ms,
    )


@app.get("/api/spotify/devices")
def spotify_devices():
    return spotify_client.get_devices()


@app.post("/api/playback/seek")
def playback_seek(body: SeekBody):
    return spotify_client.seek(body.position_ms)


# ---------------------------------------------------------------------------
# Spotify User & Synced Playlists
# ---------------------------------------------------------------------------

@app.get("/api/spotify/me")
def spotify_me():
    return spotify_client.get_current_user()


@app.get("/api/spotify/playlists")
def list_spotify_playlists():
    return {
        "connected": spotify_client.is_connected(),
        "playlists": playlist_sync_service.get_playlists_overview(),
    }


@app.post("/api/spotify/playlists/sync")
def sync_spotify_playlists(force: bool = False):
    return playlist_sync_service.sync_all_playlists(force=force)


@app.get("/api/spotify/playlists/{playlist_id}")
def get_spotify_playlist_detail(playlist_id: str):
    detail = playlist_sync_service.get_playlist_detail(playlist_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Spotify çalma listesi bulunamadı.")
    return detail


@app.post("/api/spotify/playlists/{playlist_id}/words", status_code=201)
def add_word_to_spotify_playlist(
    playlist_id: str,
    body: PlaylistWordBody,
    background_tasks: BackgroundTasks,
):
    try:
        res = playlist_sync_service.save_word_to_playlist(
            playlist_id,
            word=body.word,
            meaning=body.meaning,
            sentence=body.sentence,
            track_id=body.track_id,
            artist=body.artist,
            title=body.title,
        )
        if body.auto_enrich and res.get("card", {}).get("id"):
            background_tasks.add_task(
                enrichment_service.enrich_card,
                int(res["card"]["id"]),
                generate_ai_image=False,
                include_images=False,
                is_auto=True,
            )
        return res
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        status_code = 409 if "zaten" in str(exc).lower() else 422
        raise HTTPException(status_code=status_code, detail=str(exc))


# ---------------------------------------------------------------------------
# YouTube Integration
# ---------------------------------------------------------------------------

@app.get("/api/youtube/search")
def youtube_search(
    q: str = Query(..., min_length=1),
    limit: int = Query(12, ge=1, le=25),
    duration_ms: int = Query(0, ge=0),
    prefer_studio: bool = True,
):
    if duration_ms == 0 and prefer_studio:
        return youtube_service.search_youtube(q, limit=limit)
    return youtube_service.search_youtube(
        q,
        limit=limit,
        target_duration_ms=duration_ms,
        prefer_studio=prefer_studio,
    )


@app.get("/api/youtube/resolve")
def youtube_resolve(
    url: str = Query(..., min_length=1),
    artist: str = "",
    title: str = "",
    duration_ms: int = Query(0, ge=0),
):
    return youtube_service.resolve_youtube_video(
        url,
        artist_override=artist,
        title_override=title,
        duration_ms=duration_ms,
    )


@app.get("/api/youtube/match")
def youtube_match(
    artist: str = "",
    title: str = "",
    duration_ms: int = Query(0, ge=0),
    exclude: str = "",
    limit: int = Query(8, ge=1, le=20),
):
    exclude_ids = [part.strip() for part in exclude.split(",") if part.strip()]
    return youtube_service.match_track_video(
        artist,
        title,
        duration_ms=duration_ms,
        exclude_ids=exclude_ids,
        limit=limit,
    )


@app.get("/api/youtube/alternative")
def youtube_alternative(
    artist: str = "",
    title: str = "",
    duration_ms: int = Query(0, ge=0),
    exclude: str = "",
    limit: int = Query(8, ge=1, le=20),
):
    exclude_ids = [part.strip() for part in exclude.split(",") if part.strip()]
    if duration_ms == 0:
        return youtube_service.find_embeddable_alternative(
            artist,
            title,
            exclude_ids=exclude_ids,
            limit=limit,
        )
    return youtube_service.find_embeddable_alternative(
        artist,
        title,
        duration_ms=duration_ms,
        exclude_ids=exclude_ids,
        limit=limit,
    )


# ---------------------------------------------------------------------------
# Lyrics
# ---------------------------------------------------------------------------

@app.get("/api/lyrics")
def get_lyrics(
    artist: str = Query(..., min_length=1),
    title: str = Query(..., min_length=1),
    duration_ms: int = Query(..., ge=0),
    fallback_search: bool = False,
):
    return lrc_service.get_lyrics(
        artist,
        title,
        duration_ms,
        fallback_search=fallback_search,
    )


@app.get("/api/lyrics/search")
def search_lyrics(
    q: str = Query("", max_length=200),
    artist: str = "",
    title: str = "",
    duration_ms: int = Query(0, ge=0),
):
    if not q.strip() and not (artist.strip() or title.strip()):
        raise HTTPException(status_code=422, detail="Arama sorgusu gerekli.")
    return lrc_service.search_lrclib(
        q or f"{artist} {title}",
        artist=artist,
        title=title,
        duration_ms=duration_ms,
    )


@app.post("/api/lyrics/parse")
def parse_lyrics(body: ParseLrcBody):
    lines = lrc_service.build_lines_from_lrc(body.lrc, body.duration_ms)
    if not lines:
        return {"status": "no_lyrics", "message": "Geçerli zaman damgalı satır ([mm:ss.xx]) bulunamadı."}
    return {"status": "ok", "lines": lines}


# ---------------------------------------------------------------------------
# Settings & Dictation
# ---------------------------------------------------------------------------

def _public_settings() -> dict[str, Any]:
    raw = db.get_all_settings()
    ai_cfg = enrichment_service.get_ai_config()
    has_gemini = bool(enrichment_service.get_gemini_api_key())
    raw["gemini_api_key"] = ""
    raw["ai_api_key"] = ""
    raw["has_gemini_key"] = has_gemini
    raw["has_ai_key"] = bool(ai_cfg["is_configured"])
    raw["ai_provider"] = ai_cfg["configured_provider"]
    raw["ai_resolved_provider"] = ai_cfg["provider"]
    raw["ai_provider_label"] = ai_cfg["provider_label"]
    raw["ai_supports_image"] = bool(ai_cfg["supports_image"])
    raw["ai_model"] = ai_cfg["model"]
    raw["ai_base_url"] = db.get_setting("ai_base_url", "") or ""
    raw["ai_providers"] = enrichment_service.list_ai_providers()
    return raw


@app.get("/api/settings")
def get_settings():
    return _public_settings()


@app.post("/api/settings/test-ai")
def test_ai_settings(body: TestAiBody | None = None):
    return enrichment_service.test_ai_connection(
        provider=(body.ai_provider if body and body.ai_provider is not None else None),
        api_key=(body.ai_api_key if body and body.ai_api_key else None),
        model=(body.ai_model if body and body.ai_model is not None else None),
        base_url=(body.ai_base_url if body and body.ai_base_url is not None else None),
    )


@app.put("/api/settings")
def update_settings(body: SettingsPatch):
    if body.mode is not None:
        m = body.mode.lower().strip()
        if m not in VALID_MODES:
            raise HTTPException(status_code=422, detail=f"Geçersiz oyun modu: {body.mode}")
        db.set_setting("mode", m)

    if body.difficulty is not None:
        d = body.difficulty.lower().strip()
        if d not in VALID_DIFFICULTIES:
            raise HTTPException(status_code=422, detail=f"Geçersiz zorluk seviyesi: {body.difficulty}")
        db.set_setting("difficulty", d)

    if body.game_style is not None:
        s = body.game_style.lower().strip()
        if s not in VALID_STYLES:
            raise HTTPException(status_code=422, detail=f"Geçersiz oyun stili: {body.game_style}")
        db.set_setting("game_style", s)

    if body.target_lang is not None:
        db.set_setting("target_lang", body.target_lang.lower().strip()[:5] or "tr")

    if body.ui_lang is not None:
        db.set_setting("ui_lang", body.ui_lang.lower().strip()[:5] or "tr")

    if body.strict_accents is not None:
        val = "true" if str(body.strict_accents).lower() in ("true", "1", "yes") else "false"
        db.set_setting("strict_accents", val)

    if body.playback_speed is not None:
        try:
            spd = float(body.playback_speed)
            if spd < 0.25 or spd > 2.0:
                raise ValueError
        except ValueError:
            raise HTTPException(status_code=422, detail="Oynatma hızı 0.25 ile 2.0 arasında olmalıdır.")
        db.set_setting("playback_speed", f"{spd:.2f}".rstrip("0").rstrip("."))

    if body.spotify_client_id is not None:
        db.set_setting("spotify_client_id", body.spotify_client_id.strip())

    if body.ai_provider is not None:
        prov = body.ai_provider.lower().strip()
        if prov not in enrichment_service.VALID_AI_PROVIDERS:
            raise HTTPException(status_code=422, detail=f"Geçersiz AI sağlayıcı: {body.ai_provider}")
        db.set_setting("ai_provider", prov)

    if body.ai_model is not None:
        db.set_setting("ai_model", body.ai_model.strip())

    if body.ai_base_url is not None:
        base_u = body.ai_base_url.strip()
        if base_u and not (base_u.startswith("http://") or base_u.startswith("https://")):
            raise HTTPException(status_code=422, detail="API Base URL 'http://' veya 'https://' ile başlamalıdır.")
        db.set_setting("ai_base_url", base_u)

    if body.clear_ai_key:
        db.set_setting("ai_api_key", "")
        db.set_setting("gemini_api_key", "")
    elif body.ai_api_key is not None and body.ai_api_key.strip():
        db.set_setting("ai_api_key", body.ai_api_key.strip())
        db.set_setting("gemini_api_key", "")

    if body.clear_gemini_key:
        db.set_setting("gemini_api_key", "")
        if enrichment_service.get_ai_config()["provider"] == "gemini":
            db.set_setting("ai_api_key", "")
    elif body.gemini_api_key is not None and body.gemini_api_key.strip():
        db.set_setting("gemini_api_key", body.gemini_api_key.strip())

    if body.ai_auto_image is not None:
        val = "true" if str(body.ai_auto_image).lower() in ("true", "1", "yes") else "false"
        db.set_setting("ai_auto_image", val)

    if body.ai_auto_text is not None:
        mode = body.ai_auto_text.lower().strip()
        if mode not in ("auto", "manual"):
            raise HTTPException(status_code=422, detail="Geçersiz AI metin modu ('auto' veya 'manual' olmalı).")
        db.set_setting("ai_auto_text", mode)

    return _public_settings()


@app.post("/api/dictation/prepare")
def prepare_dictation(body: PrepareBody):
    try:
        return dictation_engine.prepare(
            body.lines,
            body.difficulty,
            language=body.language,
            mode=body.mode,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


# ---------------------------------------------------------------------------
# Dictionary & Translation
# ---------------------------------------------------------------------------

@app.get("/api/dictionary")
def lookup_dictionary(
    word: str = Query(..., min_length=1),
    source_lang: str = "en",
    target_lang: str | None = None,
):
    tgt = target_lang or db.get_setting("target_lang", "tr") or "tr"
    return dictionary_service.lookup_word(word, source_lang=source_lang, target_lang=tgt)


@app.get("/api/pronounce")
def pronounce_text(
    text: str = Query(..., min_length=1, max_length=200),
    lang: str = Query("en", max_length=8),
    accent: str = Query("us", max_length=8),
):
    res = pronunciation_service.get_pronunciation_audio(text, lang=lang, accent=accent)
    if res.get("status") == "invalid":
        raise HTTPException(status_code=422, detail=res.get("message", "Geçersiz telaffuz metni."))
    if res.get("status") != "ok":
        return JSONResponse(
            status_code=503,
            content={
                "status": "unavailable",
                "message": res.get("message", "Yüksek kaliteli telaffuz şu an alınamadı."),
            },
        )
    return Response(
        content=res["audio_bytes"],
        media_type=res.get("media_type", "audio/mpeg"),
        headers={
            "Cache-Control": "public, max-age=86400",
            "X-Pronunciation-Source": str(res.get("source") or "tts"),
        },
    )


@app.get("/api/enrichment/word")
def enrich_word_preview(
    word: str = Query(..., min_length=1),
    sentence: str = "",
    artist: str = "",
    title: str = "",
    source_lang: str = "en",
    target_lang: str | None = None,
):
    return enrichment_service.enrich_word(
        word,
        sentence=sentence,
        artist=artist,
        title=title,
        source_lang=source_lang,
        target_lang=target_lang,
        generate_ai_image=False,
        include_images=False,
        allow_ai=True,
    )


@app.get("/api/enrichment/images")
def search_word_images(
    q: str = Query(..., min_length=1),
    sentence: str = "",
    meaning: str = "",
    lang: str = "en",
    limit: int = Query(6, ge=1, le=12),
):
    return enrichment_service.search_contextual_images(
        q,
        sentence=sentence,
        meaning=meaning,
        lang=lang,
        limit=limit,
    )


@app.post("/api/enrichment/images/generate")
def generate_ai_image_for_word(body: GenerateWordImageBody):
    cleaned = (body.word or "").strip()
    if not cleaned:
        raise HTTPException(status_code=422, detail="Kelime boş olamaz.")
    ai_cfg = enrichment_service.get_ai_config()
    if not ai_cfg["is_configured"]:
        raise HTTPException(
            status_code=400,
            detail="AI görsel üretmek için Ayarlar'dan bir AI API anahtarı (Gemini, OpenAI veya xAI) ekleyin.",
        )
    if not ai_cfg["supports_image"]:
        raise HTTPException(
            status_code=400,
            detail=(
                f"{ai_cfg['provider_label']} yalnızca metin zenginleştirmeyi destekler. "
                "AI görsel üretmek için Gemini, OpenAI veya xAI kullanabilir ya da oklarla ücretsiz görselleri seçebilirsiniz."
            ),
        )
    img = enrichment_service.generate_card_image(
        word=cleaned,
        meaning=body.meaning or "",
        sentence=body.sentence or "",
        visual_prompt=body.prompt or "",
        variation_seed=body.variation or "",
    )
    if not img:
        raise HTTPException(status_code=502, detail="AI görsel üretilemedi, lütfen tekrar deneyin.")
    return {"status": "ok", "image": img}


# ---------------------------------------------------------------------------
# Exercises (Curated & Custom)
# ---------------------------------------------------------------------------

@app.get("/api/exercises")
def list_exercises(
    language: str | None = None,
    genre: str | None = None,
    q: str | None = None,
    favorites: bool = False,
    custom: bool = False,
):
    items = db.list_exercises(
        language=language,
        genre=genre,
        query=q,
        only_favorites=favorites,
        only_custom=custom,
    )
    # Attach personal best summary without leaking huge LRC payload in list
    out: list[dict[str, Any]] = []
    for ex in items:
        track_key = f"yt:{ex['youtube_id']}" if ex.get("youtube_id") else f"ex:{ex['id']}"
        sessions = db.list_game_sessions(limit=1, track_key=track_key)
        best = sessions[0] if sessions else None
        out.append(
            {
                "id": ex["id"],
                "source": ex["source"],
                "youtube_id": ex["youtube_id"],
                "spotify_track_id": ex["spotify_track_id"],
                "title": ex["title"],
                "artist": ex["artist"],
                "language": ex["language"],
                "genre": ex["genre"],
                "duration_ms": ex["duration_ms"],
                "thumbnail_url": ex["thumbnail_url"],
                "has_lrc": bool((ex.get("synced_lrc") or "").strip()),
                "is_curated": bool(ex["is_curated"]),
                "is_favorite": bool(ex["is_favorite"]),
                "play_count": int(ex["play_count"]),
                "best_score": int(best["score"]) if best else 0,
                "best_grade": str(best["grade"]) if best else None,
            }
        )
    return {"exercises": out}


@app.get("/api/exercises/{exercise_id}")
def get_exercise(exercise_id: int):
    ex = db.get_exercise(exercise_id)
    if not ex:
        raise HTTPException(status_code=404, detail="Alıştırma bulunamadı.")
    lines = lrc_service.build_lines_from_lrc(ex.get("synced_lrc") or "", int(ex.get("duration_ms") or 0))
    return {**ex, "is_curated": bool(ex["is_curated"]), "is_favorite": bool(ex["is_favorite"]), "lines": lines}


@app.post("/api/exercises", status_code=201)
def create_exercise(body: ExerciseBody):
    try:
        ex = exercise_service.save_custom_exercise(
            title=body.title,
            artist=body.artist,
            synced_lrc=body.synced_lrc,
            youtube_url_or_id=body.youtube_url,
            spotify_track_id=body.spotify_track_id,
            language=body.language,
            genre=body.genre,
            duration_ms=body.duration_ms,
        )
        return ex
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.put("/api/exercises/{exercise_id}")
def update_exercise(exercise_id: int, body: ExerciseBody):
    try:
        return exercise_service.save_custom_exercise(
            title=body.title,
            artist=body.artist,
            synced_lrc=body.synced_lrc,
            youtube_url_or_id=body.youtube_url,
            spotify_track_id=body.spotify_track_id,
            language=body.language,
            genre=body.genre,
            duration_ms=body.duration_ms,
            exercise_id=exercise_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post("/api/exercises/{exercise_id}/favorite")
def favorite_exercise(exercise_id: int):
    try:
        return exercise_service.toggle_favorite(exercise_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.delete("/api/exercises/{exercise_id}")
def delete_exercise(exercise_id: int):
    if not db.delete_exercise(exercise_id):
        raise HTTPException(status_code=404, detail="Alıştırma bulunamadı.")
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Game Sessions & Profile
# ---------------------------------------------------------------------------

@app.post("/api/sessions", status_code=201)
def create_session(body: SessionBody):
    result = exercise_service.record_session(
        exercise_id=body.exercise_id,
        source=body.source,
        track_key=body.track_key,
        title=body.title,
        artist=body.artist,
        language=body.language,
        mode=body.mode,
        difficulty=body.difficulty,
        game_style=body.game_style,
        hits=body.hits,
        mistakes=body.mistakes,
        skips=body.skips,
        total_gaps=body.total_gaps,
        max_combo=body.max_combo,
        score=body.score,
        speed_bonus=body.speed_bonus,
        completed=body.completed,
    )
    return {**result, "profile": exercise_service.get_profile_stats()}


@app.get("/api/sessions")
def list_sessions(limit: int = Query(30, ge=1, le=200), track_key: str | None = None):
    return {"sessions": db.list_game_sessions(limit=limit, track_key=track_key)}


@app.get("/api/profile")
def get_profile():
    return {
        "profile": exercise_service.get_profile_stats(),
        "recent_sessions": db.list_game_sessions(limit=15),
    }


# ---------------------------------------------------------------------------
# Flashcard Decks & Spaced Repetition Review
# ---------------------------------------------------------------------------

@app.get("/api/decks")
def list_decks():
    return flashcard_service.list_decks()


@app.post("/api/decks", status_code=201)
def create_deck(body: DeckCreateBody):
    try:
        return flashcard_service.create_deck(body.name)
    except flashcard_service.DuplicateDeck as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.patch("/api/decks/{deck_id}")
def rename_deck(deck_id: int, body: DeckCreateBody):
    try:
        return flashcard_service.rename_deck(deck_id, body.name)
    except flashcard_service.DuplicateDeck as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except flashcard_service.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.delete("/api/decks/{deck_id}")
def delete_deck(deck_id: int):
    try:
        flashcard_service.delete_deck(deck_id)
        return {"status": "ok"}
    except flashcard_service.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/decks/{deck_id}/cards")
def list_cards(deck_id: int):
    try:
        return flashcard_service.list_cards(deck_id)
    except flashcard_service.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/decks/{deck_id}/cards", status_code=201)
def add_card(deck_id: int, body: CardCreateBody, background_tasks: BackgroundTasks):
    try:
        card = flashcard_service.add_card(
            deck_id,
            body.word,
            body.sentence,
            body.meaning,
            details=body.details,
            examples=body.examples,
            image_url=body.image_url,
        )
        if body.auto_enrich and not body.details:
            background_tasks.add_task(
                enrichment_service.enrich_card,
                int(card["id"]),
                generate_ai_image=False,
                include_images=False,
                is_auto=True,
            )
        return card
    except flashcard_service.DuplicateCard as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except flashcard_service.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.patch("/api/cards/{card_id}")
def update_card(card_id: int, body: CardUpdateBody):
    try:
        return flashcard_service.update_card(
            card_id,
            word=body.word,
            sentence=body.sentence,
            meaning=body.meaning,
            details=body.details,
            examples=body.examples,
            image_url=body.image_url,
        )
    except flashcard_service.DuplicateCard as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except flashcard_service.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post("/api/cards/{card_id}/enrich")
def enrich_existing_card(card_id: int, body: EnrichCardBody | None = None):
    try:
        overwrite = bool(body.overwrite_meaning) if body is not None else True
        return enrichment_service.enrich_card(
            card_id,
            overwrite_meaning=overwrite,
            generate_ai_image=False,
            include_images=False,
            is_auto=False,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/cards/{card_id}/images")
def get_card_images(
    card_id: int,
    q: str = "",
    limit: int = Query(8, ge=1, le=12),
):
    try:
        return enrichment_service.get_card_image_candidates(card_id, query=q, limit=limit)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/cards/{card_id}/images/generate")
def generate_ai_image_for_card(card_id: int, body: GenerateCardImageBody | None = None):
    card = db.get_card(card_id)
    if card is None:
        raise HTTPException(status_code=404, detail="Kart bulunamadı.")
    ai_cfg = enrichment_service.get_ai_config()
    if not ai_cfg["is_configured"]:
        raise HTTPException(
            status_code=400,
            detail="AI görsel üretmek için Ayarlar'dan bir AI API anahtarı (Gemini, OpenAI veya xAI) ekleyin.",
        )
    if not ai_cfg["supports_image"]:
        raise HTTPException(
            status_code=400,
            detail=(
                f"{ai_cfg['provider_label']} yalnızca metin zenginleştirmeyi destekler. "
                "AI görsel üretmek için Gemini, OpenAI veya xAI kullanabilir ya da ücretsiz görsel aramayı kullanabilirsiniz."
            ),
        )
    img = enrichment_service.generate_card_image(
        word=card["word"],
        meaning=(body.meaning if body and body.meaning else card.get("meaning") or ""),
        sentence=(body.sentence if body and body.sentence else card.get("sentence") or ""),
        visual_prompt=(body.prompt if body else ""),
        variation_seed=(body.variation if body else ""),
    )
    if not img:
        raise HTTPException(status_code=502, detail="AI görsel üretilemedi, lütfen tekrar deneyin.")
    return {"status": "ok", "image": img}


@app.get("/api/card-images/{filename}")
def serve_card_image(filename: str):
    safe_name = Path(filename).name
    if safe_name != filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Geçersiz dosya adı.")
    file_path = (enrichment_service.CARD_IMAGES_DIR / safe_name).resolve()
    try:
        file_path.relative_to(enrichment_service.CARD_IMAGES_DIR.resolve())
    except ValueError:
        raise HTTPException(status_code=400, detail="Geçersiz dosya yolu.")
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Görsel bulunamadı.")
    return FileResponse(str(file_path))


@app.delete("/api/cards/{card_id}")
def delete_card(card_id: int):
    try:
        flashcard_service.delete_card(card_id)
        return {"status": "ok"}
    except flashcard_service.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/cards/saved-index")
def get_saved_words_index():
    """Return all saved words keyed by normalized form for live lyric highlighting & encounter alerts."""
    rows = db.list_all_cards()
    index: dict[str, dict[str, Any]] = {}
    for row in rows:
        wn = str(row.get("word_norm") or "").strip()
        if not wn:
            continue
        deck_name = str(row.get("deck_name") or "")
        if wn not in index:
            index[wn] = {
                "word": str(row.get("word") or ""),
                "meaning": str(row.get("meaning") or ""),
                "sentence": str(row.get("sentence") or ""),
                "box": int(row.get("box") or 0),
                "decks": [deck_name] if deck_name else [],
            }
        else:
            entry = index[wn]
            if not entry["meaning"] and row.get("meaning"):
                entry["meaning"] = str(row["meaning"])
            if deck_name and deck_name not in entry["decks"]:
                entry["decks"].append(deck_name)
            entry["box"] = max(entry["box"], int(row.get("box") or 0))
    return {"count": len(index), "words": index}


@app.post("/api/cards/capture", status_code=201)
def capture_card(body: CaptureBody, background_tasks: BackgroundTasks):
    try:
        res = flashcard_service.capture(
            artist=body.artist,
            title=body.title,
            word=body.word,
            sentence=body.sentence,
            meaning=body.meaning,
            details=body.details,
            examples=body.examples,
            image_url=body.image_url,
            spotify_track_id=body.spotify_track_id,
            spotify_playlist_id=body.spotify_playlist_id,
            update_if_exists=body.update_if_exists,
        )
        if body.auto_enrich and not body.details and res.get("card", {}).get("id"):
            background_tasks.add_task(
                enrichment_service.enrich_card,
                int(res["card"]["id"]),
                overwrite_meaning=bool(body.sentence.strip()),
                generate_ai_image=False,
                include_images=False,
                is_auto=True,
            )
        return res
    except flashcard_service.DuplicateCard as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.get("/api/decks/{deck_id}/review")
def review_deck(deck_id: int):
    try:
        return flashcard_service.get_review_queue(deck_id)
    except flashcard_service.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/cards/{card_id}/rate")
def rate_card(card_id: int, body: RateBody):
    try:
        return flashcard_service.rate(card_id, body.rating)
    except flashcard_service.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


# ---------------------------------------------------------------------------
# Flashcard Quiz Game
# ---------------------------------------------------------------------------

@app.get("/api/quiz/cards")
def get_quiz_cards(
    deck_id: int | None = Query(None),
    limit: int = Query(0, ge=0, le=200),
):
    try:
        return quiz_service.get_quiz_cards(deck_id=deck_id, limit=limit)
    except flashcard_service.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/quiz/check")
def check_quiz_answer(body: QuizCheckBody):
    direction = (body.direction or "meaning").lower().strip()
    if direction not in ("meaning", "word"):
        raise HTTPException(status_code=422, detail="Geçersiz quiz yönü ('meaning' veya 'word' olmalı).")

    word = body.word
    meaning = body.meaning
    details = body.details
    if body.card_id is not None:
        card = db.get_card(body.card_id)
        if card is None:
            raise HTTPException(status_code=404, detail="Kart bulunamadı.")
        word = str(card.get("word") or "")
        meaning = str(card.get("meaning") or "")
        details = str(card.get("details") or "")

    return quiz_service.evaluate_answer(
        body.answer,
        word=word,
        meaning=meaning,
        details=details,
        direction=direction,
    )
