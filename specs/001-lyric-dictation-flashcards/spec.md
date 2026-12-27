# Feature Specification: LyricSync Studio (Synced Lyric Dictation, YouTube/Spotify & Visual Flashcards)

**Feature Branch**: `001-lyric-dictation-flashcards`  
**Created**: 2026-12-17  
**Updated**: 2026-12-27 (Aligned to Constitution v2.1.0)  
**Status**: Implemented & Verified  
**Input**: Local-first cross-platform language-learning app combining Spotify & YouTube synced lyric dictation (Write, Choice, Karaoke; 4 difficulty levels; Relaxed & Arcade styles), live sync controls, Lyrics Sync Studio, Spotify playlist vocabulary sync, instant dictionary/translation with optional multi-provider AI contextual enrichment & visual generation, smart flashcard quiz, and 5-box SRS review. Out of scope: cloud sync, multi-user accounts, microphone speech recognition.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Discover, Search & Play Synced Lyrics via YouTube or Spotify (Priority: P1)

The user can start learning immediately without login by choosing a song from the multi-language curated library or searching/pasting any YouTube song, OR by connecting their Spotify account once to follow live Spotify playback (or launch songs directly on Spotify). The app displays track metadata, playback timeline, and time-synced lyrics, highlighting the current line cleanly in time with audio and providing live sync controls whenever a video has an intro/offset.

**Why this priority**: Reliable media playback, studio-accurate search, and tight audio-to-lyrics synchronization are the foundation for every learning flow.

**Independent Test**: Search `starburster` (an 11-letter word) and verify YouTube search results load ranked for studio sync with `Spotify / YouTube / Stüdyo` actions; play a song and verify synced highlighting, live sync offset (`-2s..+2s` / Snap to Active Line), mismatch banner on music videos, and offline reload from SQLite cache; connect Spotify and confirm playback tracking and persistence across restarts.

**Acceptance Scenarios**:

1. **Given** the user enters a search query (including 11-letter words like `starburster`) in Discover, **When** they submit, **Then** YouTube search returns deduplicated, studio/audio-prioritized results with sync badges (`Stüdyo / Senkron`, `Sözlü / Senkron`, `Klip (intro olabilir)`, `Canlı / Varyasyon`) and full visible `Spotify`, `YouTube`, and `Stüdyo` actions.
2. **Given** the user pastes a YouTube URL or video ID, **When** it resolves, **Then** track metadata, duration, and synced lyrics load automatically (or from local cache without network calls); if video duration differs from lyrics duration by >8 s, a Sync Warning banner offers one-click duration-matched studio video replacement.
3. **Given** a YouTube video blocks embedding (error 101/150/153), **When** playback fails, **Then** the app displays a clear Turkish error overlay and automatically/on-click searches for a verified embeddable, duration-matched alternative.
4. **Given** the user connects Spotify via PKCE in the system browser, **When** a song plays on any Spotify device, **Then** track info and synced lyrics update automatically, stay aligned via client interpolation, and persist connection across restarts.
5. **Given** any failure state (offline, no device, nothing playing, expired auth, rate limit, `control_forbidden`, no synced lyrics), **When** it occurs, **Then** a clear Turkish status message is shown, the app stays usable, and it recovers automatically when resolved.

---

### User Story 2 - Live Dictation, Karaoke, Navigation & Gamified Scoring (Priority: P1)

While a song plays (YouTube or Spotify), the user practices in **Write** (letter-by-letter), **Choice** (4 options via click or keys `1–4`), or **Karaoke** (sing-along) mode across four difficulty levels (**Beginner 10%**, **Intermediate 25%**, **Advanced 50%**, **Expert 100%**) and two game styles (**Relaxed** auto-pause at line end, **Arcade** draining life bar). Users control playback and line navigation seamlessly via keyboard shortcuts, adjust live lyric sync offset per song, and earn scores, combos, grades, XP, and daily streaks.

**Why this priority**: Core active-listening loop and user engagement engine.

**Independent Test**: Play a track in Write + Beginner: verify wrong letter triggers red shake without advancing cursor or pausing audio; reach line end with an incomplete blank and verify auto-pause + automatic resume upon completion; test `←`/`→` line stepping, `Tab` skip word, `Backspace` repeat line, `Space` play/pause, `Alt+←/→` sync offset, Choice `1–4` elimination, Expert 100% including 1-letter words, and Profile session history/grade calculation.

**Acceptance Scenarios**:

1. **Given** Write mode and an active blank, **When** the user types correct letters (with Unicode accent folding unless `strict_accents=true`), **Then** the cursor advances and completes the word; wrong letters trigger a brief red shake/flash without advancing the cursor or stopping playback.
2. **Given** Choice mode and an active blank, **Then** 4 unique options (1 correct + 3 distractors from the song or language word pool) appear above the fold; wrong options flash red and are eliminated without pausing playback.
3. **Given** Relaxed style and an incomplete blank at `end_ms` (respecting LRC stop-markers for instrumental breaks), **When** playback reaches `end_ms`, **Then** playback pauses automatically and resumes only when the last blank on that line is solved or skipped (never auto-resuming user-initiated pauses).
4. **Given** Arcade style, **When** paused waiting at line end or making mistakes, **Then** the Arcade life bar drains and triggers Game Over summary at 0% (with option to continue in Relaxed mode).
5. **Given** Play Stage shortcuts, **When** pressing `Space` (play/pause), `←`/`→` (prev/next line), `Backspace` (repeat line with lead-in clamped `>= 0`), `Tab` (skip active word & resume if waiting), or `Alt+←/→` (sync ±0.25 s), **Then** each action executes immediately with `lyricsOffsetMs` preserved and without scrolling the outer toolbar behind the topbar.
6. **Given** a finished session, **When** recorded, **Then** score, accuracy (0% / Grade `D` when 0 attempts, never `S`), grade (`S/A/B/C/D`), personal best, XP, level, and daily streak persist to SQLite and display in Profile.

---

### User Story 3 - Inline Word Popover, Instant AI Enrichment/Visuals & Automatic Decks (Priority: P2)

During playback, clicking any word on the active line (or Shift/Alt+clicking any lyric word) opens a viewport-safe Word Popover showing instant dictionary definitions, pronunciation audio, translation, and a candidate image carousel (`‹ / ›`). Directly inside the popover—without navigating to the Cards tab—the user can trigger **AI ile Detaylandır** (song-context meaning, nuance, lyric translation, and bilingual examples) and **AI Görsel Üret** (bespoke visual generation), then save via **Enter** / **Ctrl+S** / button into the automatic `"Artist - Song Title"` deck (updating the card in place if already saved after inline enrichment/image selection). Saved words are highlighted in lyrics with live encounter alerts.

**Why this priority**: Eliminates friction between hearing an unknown word and creating a rich visual memory card.

**Independent Test**: Click a lyric word, verify dictionary + image carousel load without clipping, click **AI ile Detaylandır** and **AI Görsel Üret**, press **Enter** to save into `"Artist - Song Title"`, verify zero duplicate deck creation and synced mirroring to any matching Spotify playlist decks, and verify saved words highlight in lyrics.

**Acceptance Scenarios**:

1. **Given** an open Word Popover, **When** the user clicks **AI ile Detaylandır**, **Then** the configured AI provider (or rich free fallback) returns song-context Turkish/target meaning, details, lyric sentence translation, and examples directly inside the popover within viewport bounds.
2. **Given** an open Word Popover with an image-capable AI provider configured, **When** the user clicks **AI Görsel Üret**, **Then** a bespoke card image is generated, cached locally under `data/card_images/`, and shown immediately in the popover carousel before saving.
3. **Given** the user saves a word via Popover (`Enter`/`Ctrl+S`/click) or active-word capture (`Ctrl+S`), **Then** the `"Artist - Song Title"` deck is auto-created if absent, the card persists without interrupting playback, and any matching synced Spotify playlist decks receive a mirrored copy.
4. **Given** the word already exists in that song deck, **When** captured directly without inline enrichment/image edits, **Then** no duplicate is created (`409` message); **When** saved from the popover after inline AI enrichment or custom image selection (`update_if_exists=true`), **Then** the existing card is updated in place.

---

### User Story 4 - Spotify Playlist Sync, Custom Sync Studio, Manual Decks, SRS Review & Quiz (Priority: P3)

Users can sync their Spotify playlists and Liked Songs locally (launching any track on Spotify or duration-matched YouTube while mirroring saved words across all containing playlists), author/edit timed LRC exercises in **Lyrics Sync Studio** (Spacebar tap-to-sync, per-line ±200 ms nudge, bulk ±0.5s/±2s shift, `.lrc` import/export), manage manual/song/playlist decks with an expanded Card Editor modal, review due cards via 5-box SRS (`Again / Hard / Good`), and practice via a fuzzy-graded **Flashcard Quiz** (Write Meaning, Write Word, or 4-Choice, single deck or all cards).

**Why this priority**: Completes end-to-end authoring, playlist integration, and long-term retention loops.

**Independent Test**: Sync Spotify playlists and launch a track via duration-matched YouTube; create/edit a custom exercise in Studio with bulk offset shift and save; edit a card in the expanded Card Editor modal; complete an SRS review rating (`Again < Hard < Good`); run a Flashcard Quiz and verify fuzzy grading and missed-word retry.

**Acceptance Scenarios**:

1. **Given** Spotify is connected, **When** the user syncs playlists, **Then** user playlists and Liked Songs persist locally in SQLite, linked playlist decks are created, and existing song cards retroactively mirror to matching playlists.
2. **Given** Lyrics Sync Studio, **When** the user loads a YouTube video, pastes lyrics or fetches LRCLIB, stamps rows with Space or shifts all rows with `-2s/-0.5s/+0.5s/+2s`, and clicks Save & Play, **Then** the custom exercise persists in SQLite and launches immediately in Play Stage.
3. **Given** the Flashcards view, **When** the user creates/renames/deletes manual decks (case-insensitive unique names; deleting confirms and cascades cards) or edits a card in the Card Editor modal, **Then** changes persist across restarts.
4. **Given** a deck with due cards, **When** the user runs SRS Review and rates `Again`, `Hard`, or `Good`, **Then** scheduling updates strictly as `Again (+10 min, box=0) < Hard (+1 day, same box) < Good (+INTERVALS_DAYS[box], box=min(box+1,4))`; when none are due, a clear Turkish empty-queue message is shown.
5. **Given** Flashcard Quiz, **When** the user answers in Write Meaning, Write Word, or 4-Choice mode, **Then** fuzzy/synonym matching grades exact/close/wrong responses accurately, optionally updates SRS boxes, and offers retry on missed words.

---

### Edge Cases

- **No internet / external API unreachable**: Clear Turkish status banner; cached exercises, cached lyrics, cached dictionary/enrichment entries, synced playlists, and all flashcards continue working offline; auto-recovers on reconnect.
- **No active Spotify device / nothing playing / `control_forbidden` (non-Premium) / 429 rate limit / expired auth**: Normalized error status codes with clear Turkish messages; automatic idle device fallback on 404; `Restriction violated` 403 on redundant play/pause does not disable controls; 429 honors `Retry-After` without hammering Spotify.
- **11-letter search queries (e.g., `starburster`, `radioactive`)**: Treated as YouTube search terms, never misclassified as raw 11-char YouTube video IDs.
- **Music video intros / shortened radio edits**: Video duration vs LRC duration difference > 8 s triggers Sync Warning banner with one-click studio video swap plus per-track persisted sync offset controls.
- **YouTube video switch & short `Backspace` repeat**: Guards discard stale `getCurrentTime()` from previous video or pre-seek position so lyrics never jump ahead or prematurely re-pause.
- **Instrumental breaks & trailing LRC timestamps**: Empty timestamp lines (`[01:45.00]`) act as stop-markers capping the preceding line's `end_ms`; lines with no alphabetic words are skipped from dictation.
- **Non-English / accented lyrics & `strict_accents`**: Unicode NFKD normalization folds accents (`corazón` → `corazon`, `şarkı` → `sarki`, `İstanbul` → `istanbul`, `Straße` → `strasse`) when `strict_accents=false`, and preserves accents when `strict_accents=true`.
- **1-letter words in Expert vs lower difficulties**: Excluded when `ratio < 1.0` if multi-letter words exist (fallback if line has only 1-letter words); Expert (`ratio = 1.0`) masks all alphabetic words including 1-letter words.
- **Zero-attempt session finish**: Clicking Finish with 0 attempts produces `0%` accuracy and Grade `D` (never `100%` / `S`).
- **Rapid track changes & closed popover races**: Monotonic sequence guards discard stale Spotify polls, lyrics fetches, and late popover AI responses.
- **Deck rename on `kind='song'` vs `kind='manual'`**: Renaming is allowed on any non-playlist deck (case-insensitive unique check, `409` on conflict); if a `kind='song'` deck is renamed, subsequent captures from that song create a fresh `"Artist - Song Title"` deck without data loss.
- **Broken external image URLs & AI provider without image support**: Broken external thumbnails auto-prune via `onerror`; text-only AI providers (e.g., Anthropic, Groq) return a clear 400 Turkish explanation on image generation requests.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Users MUST be able to connect and disconnect their Spotify account via OAuth 2.0 PKCE (with `spotify_client_id` configurable via Settings API/UI or env var), and the connection MUST persist across app restarts without exposing tokens to the frontend.
- **FR-002**: System MUST support both **YouTube** (search, URL/ID resolution, studio-ranked results, duration-matched embeddable selection, curated library, speed `0.5x–1.25x`) and **Spotify** (live playback tracking, direct track/search playback, device auto-selection, seek/play/pause) as synchronized media sources.
- **FR-003**: System MUST automatically obtain time-synced lyrics (from local exercise, SQLite cache, or LRCLIB exact/search fallback), respect empty timestamp stop-markers, and serve cached lyrics offline without network requests.
- **FR-004**: System MUST highlight the active lyric line in time with playback (50 ms client interpolation with YouTube clock smoothing and Spotify RTT compensation), keep outer page chrome stationary while scrolling only the lyrics panel, and support live per-track sync offset adjustment (`-2s..+2s`, `Alt+←/→`, Snap to Active Line, persisted in `localStorage`) plus video-vs-lyrics duration mismatch detection (>8 s) with one-click studio video replacement.
- **FR-005**: System MUST display clear, user-readable Turkish status messages without crashing for all expected failures: `offline`, `no_device`, `nothing_playing`, `auth_expired`, `not_connected`, `no_lyrics`, `rate_limited` (honoring `Retry-After`), `control_forbidden`, non-embeddable YouTube videos (auto & one-click alternative search), and invalid/unsupported AI provider settings.
- **FR-006**: Users MUST be able to choose and persist game mode (`write`, `choice`, `karaoke`), difficulty (`beginner` 10%, `intermediate` 25%, `advanced` 50%, `expert` 100%), game style (`relaxed`, `arcade`), target translation language, accent strictness (`strict_accents`), playback speed, and optional multi-provider AI settings.
- **FR-007**: System MUST randomly mask words per line at song load according to difficulty ratio (at least 1 eligible word when any exists), excluding 1-letter words only when `ratio < 1.0` (with fallback if only 1-letter words exist) and masking all alphabetic words in `expert` (`1.0`).
- **FR-008**: In Write mode, the system MUST accept letter-by-letter input using Unicode-aware `normalize()` (with identical Python/JS parity vectors and optional `strict_accents`); wrong letters MUST trigger a brief red shake/flash without advancing the cursor or pausing playback.
- **FR-009**: In Choice mode, the system MUST display 4 unique options per active blank (1 correct + 3 distractors from other song words or the matching language word pool), selectable by click or keys `1–4`; wrong options MUST flash red and be eliminated without pausing playback.
- **FR-010**: In Relaxed style, reaching an active line's `end_ms` with incomplete blanks MUST pause playback and auto-resume upon completing or skipping the last blank (only if the app caused the pause); in Arcade style, waiting or mistakes MUST drain the life bar and trigger Game Over at 0%.
- **FR-011**: Playback & line navigation shortcuts MUST work cleanly: `Space` (play/pause), `←` / `→` (previous / next lyric line), `Backspace` or Repeat button (repeat line with lead-in clamped `>= 0`), `Tab` or Skip button (fill/reveal active blank, advance, resume if waiting), and `Alt+←/→` (sync offset ±0.25 s).
- **FR-011a**: System MUST display live progress/HUD metrics (score, combo, completed/total blanks, mistakes, accuracy) and persist completed game sessions, grades (`S/A/B/C/D`, with 0 attempts yielding `0%` / `D`), personal bests, XP/levels, and daily streaks in Profile.
- **FR-012**: Clicking any active-line word (or Shift/Alt+clicking any lyric word) MUST open the viewport-safe Word Popover with dictionary definitions, audio pronunciation, translation, free candidate image carousel (`‹ / ›`), inline context-only **AI ile Detaylandır** (meaning, details, song-context examples; never generates or replaces images), explicit on-demand **AI Görsel Üret** (the sole trigger for AI image generation in popover), and save via `Enter` / `Ctrl+S` / button; pressing `Ctrl+S` directly during play MUST capture the active word without interrupting playback.
- **FR-013**: Each flashcard MUST store word, normalized word, example sentence, editable meaning, details, bilingual examples JSON, image URL, source song/Spotify metadata, creation date, SRS box (`0–4`), and due timestamp.
- **FR-014**: Capturing a word from a song MUST add it to the `"Artist - Song Title"` deck (creating it as `kind='song'` if absent) and mirror it to all synced Spotify playlist decks containing that song.
- **FR-015**: Users MUST be able to create, rename, and delete manual decks (case-insensitive unique names, cascade-deleting cards on confirmed delete), add/edit/delete cards in any deck, and expand any card into the full Card Editor modal with manual image search, strictly on-demand **AI Görsel Üret**, and context-only **Bağlamla Detaylandır** (which updates meaning/details/examples without generating or overwriting images).
- **FR-016**: System MUST prevent duplicate cards (same `word_norm`) within one deck (`409` message), while supporting explicit in-place update (`update_if_exists=true`) when re-saving from the Word Popover after inline AI enrichment or custom image selection.
- **FR-017**: Users MUST be able to review due cards per deck (front: word + sentence; back: meaning, details, examples, visual) and practice with a multi-mode Flashcard Quiz (Write Meaning, Write Word, 4-Choice; single deck or all cards; fuzzy grading and missed-word retry).
- **FR-018**: During SRS review (and optionally quiz), rating `Again`, `Hard`, or `Good` MUST update and persist `box` and `due_at` (`Again` < `Hard` < `Good`).
- **FR-019**: Users MUST be able to sync Spotify playlists and Liked Songs locally, view per-track saved word counts, launch tracks on Spotify or duration-matched YouTube, and author/edit custom timed LRC exercises in Lyrics Sync Studio (Spacebar stamping, ±200 ms row nudge, bulk ±0.5s/±2s shift, `.lrc` import/export).
- **FR-020**: All application data MUST remain local-first in `data/app.db` and `data/card_images/` with zero secret/token exposure to the frontend; cloud sync, multi-user accounts, and microphone speech recognition remain strictly out of scope.

### Key Entities

- **OAuth Token (`oauth_tokens`)**: Single-row Spotify PKCE authorization record; persists across restarts.
- **Setting (`settings`)**: Key/value user preferences, Spotify Client ID, and optional multi-provider AI configuration.
- **Lyrics Cache (`lyrics_cache`)**: Locally cached synced/plain lyrics keyed by normalized `(artist, title, duration_s)`.
- **Deck (`decks`)**: Named container (`kind`: `'song'`, `'manual'`, or `'playlist'`, optionally linked to `spotify_playlist_id`).
- **Card (`cards`)**: Vocabulary item with word, `word_norm`, sentence, meaning, details, examples JSON, image URL, source metadata, SRS `box` (`0–4`), and `due_at`.
- **Spotify Playlist & Track (`spotify_playlists`, `spotify_playlist_tracks`)**: Synced playlists/Liked Songs and their track lists for cross-playlist vocabulary mirroring.
- **Exercise (`exercises`)**: Curated or custom timed-lyrics song entry (`youtube`, `spotify`, or `curated`) with favorite flag and play count.
- **Game Session (`game_sessions`)**: Recorded dictation/arcade outcome with score, accuracy, grade, combo, and timestamp for personal bests and streaks.
- **Dictionary & Enrichment Cache (`dictionary_cache`, `enrichment_cache`)**: Local SQLite caches preventing redundant dictionary and AI calls.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A first-time user can launch a curated or searched YouTube song (or connect Spotify) and see synced lyrics in under 2 minutes.
- **SC-002**: Highlighted lyric lines track audio within ±0.5 seconds during normal playback, with live sync offset and video-vs-lyrics mismatch detection (>8 s) resolving intro/edit drift in one click.
- **SC-003**: Auto-pause, auto-resume, line stepping (`←`/`→`), and Repeat Line (`Backspace`) execute within 1 second without stale-timestamp jumpbacks.
- **SC-004**: Users can enrich, generate/pick an image, and save a word to its auto-created song deck (and synced playlists) directly from the Word Popover in under 2 seconds for standard saves, without interrupting playback.
- **SC-005**: 100% of previously fetched exercises, lyrics, dictionary lookups, AI enrichments, and generated visuals load locally with zero network requests.
- **SC-006**: Every listed failure condition displays an understandable Turkish message with zero unhandled crashes or UI overflow/clipping across desktop widths `980px–1366px+`.
- **SC-007**: 90% of test users complete "play song → dictate line → enrich & capture word → review/quiz" on their first attempt without assistance.
- **SC-008**: All settings, OAuth tokens, synced playlists, exercises, sessions, streaks, decks, and cards persist intact across application restarts.

## Assumptions

- Target platforms are Windows 10/11 (primary, frameless pywebview desktop window with `--web` fallback), macOS, and Linux.
- Spotify remote play/pause/seek requires Spotify Premium and an open Spotify client; non-Premium users can still observe playback or play any playlist track via duration-matched YouTube.
- Optional AI enrichment works with any user-supplied key (Gemini, OpenAI, Anthropic, OpenRouter, Groq, DeepSeek, xAI, Mistral, or local Ollama/OpenAI-compatible endpoint) and degrades gracefully to a zero-key rich dictionary + Openverse/Wikimedia image mode.
- Keyboard shortcuts: Play (`Space` Play/Pause, `←`/`→` Prev/Next line, `Backspace` Repeat Line, `Tab` Skip Word, `1–4` Choice options, `Alt+←/→` Sync ±0.25 s, `Ctrl+S` Capture active word); Word Popover (`Enter`/`Ctrl+S` save, `Esc` close); Card List (`R` Start Review, `Q` Quiz, `↑`/`↓` select card, `Enter` edit card, `D` pronounce, `N` new card, `←`/`→` switch deck); SRS Review (`Space`/`Enter` reveal/flip, `1`/`←` Again, `2`/`↓` Hard, `3`/`→` Good, `D` pronounce, `Tab` postpone, `E` edit card, `Esc` back); Flashcard Quiz (`1–4` choices, `H`/`Alt+H` hint, `D`/`Alt+D` pronounce, `Tab`/`Alt+A` skip, `Enter`/`Space` next, `E` override, `R`/`M` retry, `Esc` back); Card Editor (`Ctrl+S` save, `←`/`→` image carousel, `Esc` close); `F11` desktop fullscreen.
