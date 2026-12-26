# LyricSync Studio Constitution

LyricSync Studio is a local-first Windows language-learning web application (with optional
desktop shell) combining full LyricsTraining functionality with both **YouTube** and **Spotify**
integrations, synced lyrics dictation, karaoke mode, custom lyrics sync editor, instant
dictionary/translation, gamified scoring & streaks, and spaced-repetition flashcards.

## Core Principles

### I. Small, Single-Responsibility Modules
Code MUST be organized into focused modules that each own one concern: `db.py` (SQLite schema
& access), `spotify_client.py` (Spotify PKCE auth, playback control & playlists API),
`playlist_sync_service.py` (Spotify playlist & vocabulary word synchronization),
`youtube_service.py` (YouTube parsing, search & curated catalog), `lrc_service.py` (LRC
parsing/formatting, LRCLIB fetch & cache), `dictation_engine.py` (masking, multi-language
distractors & scoring), `dictionary_service.py` (word lookup/translation & cache),
`flashcard_service.py` (decks & 5-box SRS), `exercise_service.py` (custom exercises, history,
leaderboards & streaks), `api.py` (FastAPI routes), and `main.py` (server & native pywebview
desktop app launcher).

### II. Simplicity Over Abstraction (NON-NEGOTIABLE)
Code MUST be direct, readable, and runnable. Heavy ORMs, repository factories, dependency
injection containers, and frontend build toolchains are PROHIBITED. Backend uses Python 3.11+
with FastAPI + stdlib `sqlite3`; frontend uses modular Vanilla ES6 JS, HTML5, and CSS served
directly by FastAPI.

### III. Rate-Limit-Safe Media & External API Usage
Spotify playback state MUST be polled at most once every 2 seconds with client-side 50 ms
interpolation and strict HTTP 429 `Retry-After` compliance. YouTube playback uses the client-side
YouTube IFrame Player API with zero backend polling. LRCLIB and dictionary lookups MUST cache
results locally in SQLite.

### IV. Resilient, Informative Error Handling
The app MUST NOT crash or show raw stack traces for expected failures. Clear, user-readable
status messages MUST be displayed for: offline/network loss, no active Spotify device, nothing
playing, expired/revoked Spotify auth, `control_forbidden`, no synced lyrics found, rate limit,
and non-embeddable YouTube videos (with one-click alternative search).

### V. Local-First Data & Secure Auth
All settings, OAuth tokens, exercises, game history, streaks, cached lyrics, dictionary cache,
and flashcard decks MUST persist in the local SQLite file `data/app.db`. Spotify auth uses
OAuth 2.0 Authorization Code with PKCE (`http://127.0.0.1:8888/callback`); no client secret is
stored or committed, and tokens are never logged or exposed to the frontend.

## Governance

Amended from v1.0.0 to v2.0.0 per explicit user directive (2026-12-26) expanding scope to
include YouTube integration and complete LyricsTraining feature parity alongside Spotify and
flashcards.

**Version**: 2.0.0 | **Ratified**: 2026-12-17 | **Last Amended**: 2026-12-26
