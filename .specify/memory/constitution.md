# LyricSync Studio Constitution

LyricSync Studio is a local-first cross-platform (Windows, macOS, Linux) language-learning desktop
and web application combining full LyricsTraining functionality with both **YouTube** and
**Spotify** integrations, studio-ranked YouTube search & live lyrics sync controls, synced lyrics
dictation, karaoke mode, custom lyrics sync studio, instant dictionary/translation, optional
multi-provider AI flashcard enrichment & visual generation, gamified scoring/streaks, smart
flashcard quizzes, and 5-box spaced-repetition flashcards.

## Core Principles

### I. Small, Single-Responsibility Modules
Code MUST be organized into focused modules that each own one concern:
- `src/db.py` (SQLite schema, idempotent migrations & data access)
- `src/spotify_client.py` (Spotify PKCE auth, playback proxy, device auto-selection, track search & playlists API)
- `src/playlist_sync_service.py` (Spotify playlist & Liked Songs sync + playlist-linked vocabulary mirroring)
- `src/youtube_service.py` (YouTube URL parsing, oEmbed, studio-ranked search, duration-aware embeddable track matching & curated catalog)
- `src/lrc_service.py` (LRC parsing/formatting, stop-marker line timing, LRCLIB fetch/search & cache)
- `src/dictation_engine.py` (Unicode normalization, masking, multi-language distractors & scoring/grades)
- `src/dictionary_service.py` (word lookup/translation & SQLite cache)
- `src/enrichment_service.py` (multi-provider AI contextual enrichment, AI/web image retrieval & local visual cache)
- `src/flashcard_service.py` (song/manual/playlist decks, capture/update & 5-box SRS review)
- `src/quiz_service.py` (fuzzy answer evaluation & multi-mode flashcard quiz generation)
- `src/exercise_service.py` (curated/custom exercises, favorites, game history, personal bests & daily streaks)
- `src/api.py` (FastAPI routes & static asset serving)
- `src/main.py` & root `main.py` shim (single-process uvicorn thread + pywebview desktop shell / `--web` fallback)

### II. Simplicity Over Abstraction (NON-NEGOTIABLE)
Code MUST be direct, readable, and runnable. Heavy ORMs, repository factories, dependency
injection containers, and frontend build toolchains are PROHIBITED. Backend uses Python 3.11+
with FastAPI + stdlib `sqlite3`; frontend uses modular Vanilla ES6 JS (`static/js/*.js`), HTML5,
and CSS served directly by FastAPI with zero build step.

### III. Rate-Limit-Safe Media & External API Usage
Spotify playback state MUST be polled at most once every 2 seconds with client-side 50 ms
interpolation (with RTT compensation) and strict HTTP 429 `Retry-After` compliance. YouTube
playback uses the client-side YouTube IFrame Player API with zero backend polling and smooth
client-side clock interpolation. LRCLIB, dictionary lookups, AI text enrichment, and generated AI
card visuals MUST cache results locally in SQLite / `data/card_images/` to prevent redundant calls
and minimize token usage.

### IV. Resilient, Informative Error Handling
The app MUST NOT crash or show raw stack traces for expected failures. Clear, user-readable
Turkish status messages MUST be displayed for: offline/network loss, no active Spotify device,
nothing playing, expired/revoked Spotify auth, `control_forbidden`, no synced lyrics found, rate
limit (`retry_after`), non-embeddable YouTube videos (with automatic & one-click duration-matched
alternative search), video-vs-lyrics duration mismatches (with one-click studio video swap), and
misconfigured/unsupported AI provider credentials.

### V. Local-First Data & Secure Auth
All settings, OAuth tokens, synced playlists, exercises, game history, streaks, cached lyrics,
dictionary cache, enrichment cache, and flashcard decks MUST persist locally in `data/app.db`
(with generated card visuals in `data/card_images/`). Spotify auth uses OAuth 2.0 Authorization
Code with PKCE (`http://127.0.0.1:8888/callback`; UI served on `http://localhost:8888` for YouTube
embed compatibility); no client secret is stored or committed, and neither OAuth tokens nor
optional AI API keys are ever logged or exposed to the frontend.

## Governance

- Amended v1.0.0 → v2.0.0 (2026-12-26) per explicit user directive expanding scope to YouTube
  integration and complete LyricsTraining parity alongside Spotify and flashcards.
- Amended v2.0.0 → v2.1.0 (2026-12-27) to codify `enrichment_service.py`, `quiz_service.py`,
  cross-platform desktop/web launcher support, studio-ranked YouTube search & live sync controls,
  and non-exposure guarantees for optional multi-provider AI API keys.

**Version**: 2.1.0 | **Ratified**: 2026-12-17 | **Last Amended**: 2026-12-27
