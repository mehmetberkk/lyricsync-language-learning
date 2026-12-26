# Feature Specification: Lyric Dictation & Song Flashcards

**Feature Branch**: `001-lyric-dictation-flashcards`

**Created**: 2026-12-17

**Status**: Draft

**Input**: User description: "Windows English-learning app synced with Spotify: listening dictation (Write/Choice modes, 4 difficulty levels) with auto-pause at line end, one-click flashcard capture, automatic per-song decks and manual decks, simple review screen. Out of scope: cloud sync, multi-user, speech recognition, YouTube."

## Clarifications

### Session 2026-12-17

- Q: Which game modes exist? → A: Two modes, Write (letter-by-letter typing, wrong letter rejected with brief red shake/flash, cursor does not advance, case/punctuation ignored) and Choice (4 options per active blank: 1 correct + 3 distractors, picked by click or keys 1–4, wrong option flashes red and is eliminated).
- Q: Where do Choice distractors come from? → A: Different words from other lines of the same song when enough exist; otherwise from a simple built-in English word pool; chosen randomly.
- Q: Which difficulty levels exist? → A: Beginner (10%), Intermediate (25%), Advanced (50%), Expert (100%, all words) replace the former Easy / Full Line split; masked words are randomly chosen when the song loads, excluding 1-letter words when possible.
- Q: What happens on a wrong letter/option? → A: Playback does NOT stop immediately; the user has until the line ends.
- Q: When does auto-pause/resume occur? → A: Pause via Spotify when the active line's end timestamp is reached with blanks still incomplete; resume automatically the moment the last blank is correctly completed (only if that pause was caused by the app).
- Q: How do Repeat Line and Skip Word work? → A: Repeat Line (Backspace or UI button) seeks Spotify to the active line's start (300–500 ms earlier if needed) and keeps/starts playing. Skip Word (Tab or Right Arrow) fills the active blank with the correct answer, reveals it, moves to the next blank, and resumes playback if waiting.
- Q: What in-song feedback is shown? → A: A simple progress/accuracy indicator: completed blanks / total blanks and mistake count.
- Q: How is flashcard capture triggered? → A: In both modes, clicking any visible or newly revealed word, or pressing Ctrl+S for the active word, adds the word plus its lyric line to the "Artist - Song Title" deck.
- Q: Spotify sign-in? → A: Exception accepted: the Spotify login page opens in the system browser; unchanged.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Connect Spotify and see synced lyrics (Priority: P1)

The user connects their Spotify account once. While an English song plays on any of their Spotify devices, the app shows the current track (title, artist, duration, position) and the time-synced lyrics, highlighting the current line. When the song changes, lyrics for the new song load automatically and are remembered for next time.

**Why this priority**: Everything else depends on knowing what is playing and having timed lyrics.

**Independent Test**: Connect an account, play a song with synced lyrics, and verify track info and the highlighted line follow playback, including after a track change and after restarting the app (cached lyrics load without re-downloading).

**Acceptance Scenarios**:

1. **Given** the user is not connected, **When** they choose "Connect Spotify" and approve access, **Then** the app shows the connected state and stays connected after restart.
2. **Given** a song is playing, **When** the app is open, **Then** it shows title, artist, duration and position, and the current lyric line is highlighted in time with the audio.
3. **Given** the song changes, **When** the new track starts, **Then** its lyrics are fetched automatically and shown; **Given** the same song is played again, **Then** its lyrics appear from local storage.
4. **Given** no synced lyrics exist for the song, **When** it plays, **Then** the app shows a clear "no synced lyrics found" message and does not crash.

---

### User Story 2 - Live dictation with auto-pause (Priority: P1)

While a song plays, the active line is shown with masked words (blanks). The user chooses one of two game modes and one of four difficulty levels.

**Modes**: **Write** (the user types the masked word letter by letter; a wrong letter is not accepted, gives a brief red shake/flash and the cursor does not advance; case and punctuation are ignored) and **Choice** (each active blank shows 4 options, 1 correct and 3 distractors; the user clicks or presses keys 1–4; a wrong option flashes red and is eliminated).

**Difficulty (masking ratio)**: Beginner 10%, Intermediate 25%, Advanced 50%, Expert 100% (all words). Masked words are picked randomly when the song loads, excluding 1-letter words when possible.

Mistakes never stop the song immediately. If the active line's end timestamp is reached while any blank is incomplete, the app pauses Spotify and waits; when the last blank of that line is completed correctly, the app resumes playback automatically. The user can press Repeat Line (Backspace or button) to rewind to the line start, or Skip Word (Tab or Right Arrow) to reveal the active blank's answer and move on. A simple indicator shows completed/total blanks and the mistake count.

**Why this priority**: This is the core learning loop and the product's differentiator.

**Independent Test**: In Write mode at Beginner level, type a wrong letter and confirm a red flash with no cursor movement and playback continuing; leave a blank incomplete until the line ends and confirm Spotify pauses; complete it and confirm automatic resume. Repeat in Choice mode and at Expert level.

**Acceptance Scenarios**:

1. **Given** Write mode and an active blank, **When** the user types the correct next letter, **Then** the cursor advances; when the word is complete it is revealed and the next blank becomes active.
2. **Given** Write mode, **When** the user types a wrong letter, **Then** the letter is rejected, a brief red shake/flash is shown, the cursor does not advance, and playback is not paused.
3. **Given** Choice mode and an active blank, **Then** 4 options are shown (1 correct, 3 distractors from other lines of the song, or the built-in English pool if too few); **When** the user clicks an option or presses 1–4 and it is correct, **Then** the word is revealed and the next blank becomes active.
4. **Given** Choice mode, **When** the user picks a wrong option, **Then** it flashes red and is eliminated, and playback is not paused.
5. **Given** an active line, **When** the line's end timestamp is reached with any blank incomplete, **Then** the app pauses Spotify and waits.
6. **Given** playback was paused by the app for this reason, **When** the last blank of the line is correctly completed, **Then** Spotify resumes automatically.
7. **Given** an active line, **When** the user presses Backspace or the Repeat Line button, **Then** Spotify seeks to the line's start (300–500 ms earlier if needed) and keeps playing.
8. **Given** an active blank, **When** the user presses Tab or Right Arrow, **Then** the blank is filled with the correct answer and revealed, the next blank becomes active, and playback resumes if it was waiting.
9. **Given** the correct word is "don't", **When** the user types "Dont", "DON'T" or "dont", **Then** all are accepted (case and punctuation ignored).
10. **Given** the difficulty levels, **When** a song loads, **Then** the share of masked words is about 10% (Beginner), 25% (Intermediate), 50% (Advanced) or 100% (Expert), selected randomly and excluding 1-letter words when possible.
11. **Given** dictation is in progress, **Then** a progress indicator shows completed blanks / total blanks and the mistake count.

---

### User Story 3 - One-click flashcard capture into automatic song decks (Priority: P2)

During dictation, in both Write and Choice modes, the user clicks any visible or newly revealed word, or presses Ctrl+S for the active word, and it is instantly saved as a flashcard. The card stores the word/phrase, the example sentence (the lyric line it came from), an editable meaning (Turkish or English), and a creation date. The card is added to an automatic deck named "Artist - Song Title"; if that deck does not exist yet, it is created.

**Why this priority**: Turns listening into lasting vocabulary; builds on stories 1–2.

**Independent Test**: While a song plays, click a word; verify a card appears in a deck named "Artist - Song Title" with the line as example sentence and today's date; edit the meaning; add another word from the same song and confirm no duplicate deck.

**Acceptance Scenarios**:

1. **Given** a song is playing with no deck for it, **When** the user clicks a word, **Then** a deck "Artist - Song Title" is created and the card is added to it without interrupting listening.
2. **Given** the deck exists, **When** the user captures another word from that song, **Then** it is added to the same deck.
3. **Given** a card, **When** the user edits its meaning, **Then** the change persists.
4. **Given** the word is already in that deck, **When** the user captures it again, **Then** no duplicate is created and the user is informed.

---

### User Story 4 - Manual decks and review (Priority: P3)

The user can create decks with their own names (e.g. "Phrasal Verbs"), add cards manually, and review any deck. The review screen shows the front (word + example sentence), reveals the back (meaning) on request, and the user rates the card "Again / Hard / Good". The rating determines when the card is shown next.

**Why this priority**: Completes the learning loop, but capture alone already has value.

**Independent Test**: Create a manual deck, add a card, review it, rate it, and verify its next-due order changes accordingly across sessions.

**Acceptance Scenarios**:

1. **Given** the user enters a deck name, **When** they create it, **Then** it appears in the deck list; duplicate names are rejected with a message.
2. **Given** a manual deck, **When** the user adds a word, sentence and meaning, **Then** a card is created.
3. **Given** a deck with due cards, **When** the user starts review, **Then** each card shows word + sentence first and the meaning after reveal.
4. **Given** a revealed card, **When** the user chooses Again, Hard or Good, **Then** the card is rescheduled so that Again returns soonest, Hard later, Good latest, and the next card is shown.
5. **Given** no cards are due, **When** the user starts review, **Then** a "nothing to review" message is shown.

---

### Edge Cases

- No internet, or lyrics service unreachable: show a clear status; cached songs still work; recover automatically.
- No active Spotify device or nothing playing: show "start playback in Spotify" message; no crash.
- Spotify account unable to remote-control playback (pause/resume refused): show a clear message and continue dictation without auto-pause.
- User pauses, seeks, or skips manually mid-line: dictation re-aligns to the new position and line.
- Spotify access expires or is revoked: the app renews it silently or asks the user to reconnect.
- Instrumental gaps / lines with no words, or lines with only numbers/punctuation: skipped for dictation.
- Songs with non-English or mixed lines: lines are shown; dictation still works but accuracy is the user's concern.
- Very short lines where the user cannot finish in time: Spotify pauses at the line end, user can complete the blanks or use Repeat Line / Skip Word.
- Pause was caused by the user (not the app): the app does not auto-resume.
- Choice mode with fewer than 3 usable distractor words in the song: the built-in English word pool fills the gap; a distractor never equals the correct word.
- Line with fewer words than the masking ratio implies: at least 1 eligible word is masked when any exists.
- Rapid track changes: only the currently playing song's lyrics and deck are used.
- Deleting a deck: user must confirm; its cards are deleted with it.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Users MUST be able to connect and disconnect their Spotify account, and the connection MUST persist across app restarts.
- **FR-002**: System MUST display the currently playing track's title, artist, duration and playback position.
- **FR-003**: System MUST automatically obtain time-synced lyrics when the track changes and store them locally; previously fetched lyrics MUST be loaded locally without a new download.
- **FR-004**: System MUST highlight the current lyric line in time with playback, staying aligned after pause, seek and skip.
- **FR-005**: System MUST show a clear status message when there is no internet, no active device, nothing playing, expired access, or no synced lyrics, and MUST NOT crash.
- **FR-006**: Users MUST be able to choose between two game modes, Write and Choice, and between four difficulty levels: Beginner (10%), Intermediate (25%), Advanced (50%), Expert (100%); the choices MUST persist.
- **FR-007**: System MUST show the active line with masked word slots, and MUST choose the masked words randomly at song load according to the difficulty ratio, excluding 1-letter words when possible.
- **FR-008**: In Write mode the system MUST accept input letter by letter, ignoring letter case and punctuation; a wrong letter MUST be rejected with a brief red shake/flash and the cursor MUST NOT advance.
- **FR-009**: In Choice mode the system MUST show 4 options per active blank (1 correct + 3 distractors) selectable by click or keys 1–4; distractors MUST come from other words of the same song when enough exist, otherwise from a built-in English word pool, chosen randomly; a wrong option MUST flash red and be eliminated.
- **FR-010**: A wrong letter or option MUST NOT pause playback immediately. When the active line's end timestamp is reached with any blank incomplete, the system MUST pause Spotify and wait; when the last blank is correctly completed it MUST resume Spotify automatically (only if the app caused the pause).
- **FR-011**: Repeat Line (Backspace or UI button) MUST seek Spotify to the active line's start (300–500 ms earlier if needed) and continue playing. Skip Word (Tab or Right Arrow) MUST fill and reveal the active blank with the correct answer, activate the next blank, and resume playback if waiting.
- **FR-011a**: System MUST show a progress/accuracy indicator with completed blanks / total blanks and the mistake count.
- **FR-012**: In both modes, users MUST be able to add any visible or newly revealed word to flashcards by clicking it, or the active word via Ctrl+S, without stopping playback; the word and its lyric line are saved to the "Artist - Song Title" deck.
- **FR-013**: Each flashcard MUST store: word/phrase, example sentence (auto-filled from the source lyric line), meaning (editable, Turkish or English), and creation date.
- **FR-014**: When a card is captured from a song, the system MUST add it to a deck named "Artist - Song Title", creating the deck if absent.
- **FR-015**: Users MUST be able to create, rename and delete manual decks with unique names and add, edit and delete cards in any deck.
- **FR-016**: System MUST prevent duplicate cards (same word) within one deck and inform the user.
- **FR-017**: Users MUST be able to review a deck: front shows word + example sentence, back shows meaning.
- **FR-018**: During review, users MUST rate each card Again, Hard or Good, and the system MUST update the card's next review time accordingly and persist it.
- **FR-019**: System MUST keep all settings, decks, cards, scheduling data and cached lyrics on the user's device only.
- **FR-020**: System MUST NOT include cloud sync, multi-user accounts, microphone speech recognition or YouTube integration.

### Key Entities

- **Spotify Connection**: the user's authorization state; persists across restarts.
- **Song**: title, artist, duration; identifies lyrics and the automatic deck.
- **Lyrics**: time-stamped lines for a song, cached locally.
- **Dictation Settings**: game mode (Write/Choice), difficulty level (Beginner/Intermediate/Advanced/Expert).
- **Line Session State**: per-song masked word selection, completed blanks, mistake count, and whether the app paused playback.
- **Deck**: name, type (automatic song deck or manual), creation date; contains cards.
- **Card**: word/phrase, example sentence, meaning, creation date, review schedule state; belongs to one deck.
- **Review Rating**: Again / Hard / Good outcome that updates a card's next review time.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A first-time user can connect Spotify and see synced lyrics for a playing song in under 2 minutes.
- **SC-002**: The highlighted lyric line is within 0.5 seconds of the audio for 95% of lines during normal playback.
- **SC-003**: Playback pauses within 1 second of an incomplete line's end timestamp, resumes within 1 second of the last blank being completed, and Repeat Line seeks within 1 second.
- **SC-004**: A user can save a word to a flashcard in a single click or shortcut, with the deck created automatically, in under 2 seconds and without interrupting playback.
- **SC-005**: 100% of previously fetched songs display lyrics without a network connection.
- **SC-006**: In every listed failure condition (offline, no device, nothing playing, no lyrics), the user sees an understandable message and the app stays usable.
- **SC-007**: 90% of test users complete the flow "dictate a line, capture a word, review it" on their first attempt without help.
- **SC-008**: All decks, cards and settings remain intact after closing and reopening the app.

## Assumptions

- Users are on Windows, have a Spotify account, and use an official Spotify client for actual audio playback; the app only observes and controls playback.
- Remote pause/resume requires a Spotify account type that permits playback control; if not permitted, auto-pause is unavailable and the user is told so.
- Synced lyrics come from a free public lyrics service; coverage is incomplete and some songs will have none.
- Masked words are chosen randomly at song load per the difficulty ratio; the user cannot pick them manually in this version.
- The Spotify sign-in page opens in the system browser (accepted exception).
- Default meaning is empty until the user fills it in; automatic translation is out of scope.
- Review scheduling uses a simple box-style interval system (Again soonest, Hard later, Good latest); exact intervals are a planning detail.
- Single user, single device, local data only; the app is used with an internet connection except for cached lyrics.
- Keyboard shortcuts: Ctrl+S add-to-flashcards, Backspace Repeat Line, Tab / Right Arrow Skip Word, 1–4 choose option in Choice mode.
