"""Local SQLite persistence for LyricSync Studio (stdlib sqlite3, no ORM)."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.paths import DATA_DIR

DB_PATH: Path | str = DATA_DIR / "app.db"

DEFAULT_SETTINGS: dict[str, str] = {
    "mode": "write",
    "difficulty": "beginner",
    "game_style": "relaxed",
    "target_lang": "tr",
    "ui_lang": "tr",
    "strict_accents": "false",
    "playback_speed": "1",
    "spotify_client_id": "",
    "gemini_api_key": "",
    "ai_provider": "auto",
    "ai_api_key": "",
    "ai_model": "",
    "ai_base_url": "",
    "ai_auto_image": "false",
    "ai_auto_text": "auto",
}

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None
_conn_path: str | None = None


def utc_now_iso(now: datetime | None = None) -> str:
    dt = now or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _path_key(path: Path | str) -> str:
    return ":memory:" if str(path) == ":memory:" else str(Path(path).resolve())


def reset_connection() -> None:
    global _conn, _conn_path
    with _lock:
        if _conn is not None:
            try:
                _conn.close()
            except Exception:
                pass
        _conn = None
        _conn_path = None


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    global _conn, _conn_path
    target = DB_PATH if path is None else path
    key = _path_key(target)
    with _lock:
        if _conn is not None and _conn_path == key:
            return _conn
        if _conn is not None:
            try:
                _conn.close()
            except Exception:
                pass
            _conn = None
            _conn_path = None

        if key != ":memory:":
            Path(key).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(key, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        _conn = conn
        _conn_path = key
        return conn


def init(path: Path | str | None = None) -> None:
    with _lock:
        conn = connect(path)
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS oauth_tokens (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                access_token TEXT NOT NULL,
                refresh_token TEXT NOT NULL,
                expires_at INTEGER NOT NULL,
                scope TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS lyrics_cache (
                artist TEXT NOT NULL,
                title TEXT NOT NULL,
                duration_s INTEGER NOT NULL,
                found INTEGER NOT NULL CHECK (found IN (0, 1)),
                synced_lrc TEXT,
                plain_lyrics TEXT,
                fetched_at TEXT NOT NULL,
                PRIMARY KEY (artist, title, duration_s)
            );

            CREATE TABLE IF NOT EXISTS decks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                kind TEXT NOT NULL CHECK (kind IN ('song', 'manual', 'playlist')),
                spotify_playlist_id TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS cards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deck_id INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
                word TEXT NOT NULL,
                word_norm TEXT NOT NULL,
                sentence TEXT NOT NULL DEFAULT '',
                meaning TEXT NOT NULL DEFAULT '',
                details TEXT NOT NULL DEFAULT '',
                examples_json TEXT NOT NULL DEFAULT '[]',
                image_url TEXT NOT NULL DEFAULT '',
                source_artist TEXT NOT NULL DEFAULT '',
                source_title TEXT NOT NULL DEFAULT '',
                spotify_track_id TEXT NOT NULL DEFAULT '',
                spotify_playlist_id TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                box INTEGER NOT NULL DEFAULT 0 CHECK (box >= 0 AND box <= 4),
                due_at TEXT NOT NULL,
                UNIQUE (deck_id, word_norm)
            );

            CREATE TABLE IF NOT EXISTS spotify_playlists (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                owner_name TEXT NOT NULL DEFAULT '',
                image_url TEXT NOT NULL DEFAULT '',
                snapshot_id TEXT NOT NULL DEFAULT '',
                track_count INTEGER NOT NULL DEFAULT 0,
                spotify_url TEXT NOT NULL DEFAULT '',
                synced_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS spotify_playlist_tracks (
                playlist_id TEXT NOT NULL REFERENCES spotify_playlists(id) ON DELETE CASCADE,
                track_id TEXT NOT NULL,
                position INTEGER NOT NULL DEFAULT 0,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                album TEXT NOT NULL DEFAULT '',
                album_art TEXT NOT NULL DEFAULT '',
                duration_ms INTEGER NOT NULL DEFAULT 0,
                spotify_uri TEXT NOT NULL DEFAULT '',
                track_norm_key TEXT NOT NULL DEFAULT '',
                added_at TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (playlist_id, track_id)
            );

            CREATE INDEX IF NOT EXISTS idx_sp_tracks_track_id ON spotify_playlist_tracks(track_id);
            CREATE INDEX IF NOT EXISTS idx_sp_tracks_norm_key ON spotify_playlist_tracks(track_norm_key);

            CREATE TABLE IF NOT EXISTS exercises (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL CHECK (source IN ('youtube', 'spotify', 'curated')),
                youtube_id TEXT,
                spotify_track_id TEXT,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                language TEXT NOT NULL DEFAULT 'en',
                genre TEXT NOT NULL DEFAULT 'Pop',
                duration_ms INTEGER NOT NULL DEFAULT 0,
                thumbnail_url TEXT NOT NULL DEFAULT '',
                synced_lrc TEXT NOT NULL DEFAULT '',
                is_curated INTEGER NOT NULL DEFAULT 0 CHECK (is_curated IN (0, 1)),
                is_favorite INTEGER NOT NULL DEFAULT 0 CHECK (is_favorite IN (0, 1)),
                play_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_exercises_youtube_id ON exercises(youtube_id);
            CREATE INDEX IF NOT EXISTS idx_exercises_language ON exercises(language);

            CREATE TABLE IF NOT EXISTS game_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exercise_id INTEGER REFERENCES exercises(id) ON DELETE SET NULL,
                source TEXT NOT NULL,
                track_key TEXT NOT NULL,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                language TEXT NOT NULL DEFAULT 'en',
                mode TEXT NOT NULL,
                difficulty TEXT NOT NULL,
                game_style TEXT NOT NULL DEFAULT 'relaxed',
                score INTEGER NOT NULL DEFAULT 0,
                max_combo INTEGER NOT NULL DEFAULT 0,
                hits INTEGER NOT NULL DEFAULT 0,
                mistakes INTEGER NOT NULL DEFAULT 0,
                skips INTEGER NOT NULL DEFAULT 0,
                total_gaps INTEGER NOT NULL DEFAULT 0,
                accuracy REAL NOT NULL DEFAULT 0.0,
                grade TEXT NOT NULL DEFAULT 'B',
                completed INTEGER NOT NULL DEFAULT 1,
                played_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_game_sessions_track_key ON game_sessions(track_key);
            CREATE INDEX IF NOT EXISTS idx_game_sessions_played_at ON game_sessions(played_at);

            CREATE TABLE IF NOT EXISTS dictionary_cache (
                word_norm TEXT NOT NULL,
                source_lang TEXT NOT NULL,
                target_lang TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                fetched_at TEXT NOT NULL,
                PRIMARY KEY (word_norm, source_lang, target_lang)
            );

            CREATE TABLE IF NOT EXISTS enrichment_cache (
                cache_key TEXT PRIMARY KEY,
                provider TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                fetched_at TEXT NOT NULL
            );
            """
        )
        _migrate_schema(conn)
        conn.commit()


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Idempotent lightweight migrations for existing data/app.db files."""
    deck_cols = {r["name"] for r in conn.execute("PRAGMA table_info(decks)").fetchall()}
    deck_sql_row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='decks'"
    ).fetchone()
    deck_sql = str(deck_sql_row["sql"] or "") if deck_sql_row else ""
    if "spotify_playlist_id" not in deck_cols or "'playlist'" not in deck_sql:
        conn.execute("PRAGMA foreign_keys = OFF;")
        conn.executescript(
            """
            CREATE TABLE decks_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                kind TEXT NOT NULL CHECK (kind IN ('song', 'manual', 'playlist')),
                spotify_playlist_id TEXT,
                created_at TEXT NOT NULL
            );
            INSERT INTO decks_new (id, name, kind, spotify_playlist_id, created_at)
            SELECT id, name, kind, NULL, created_at FROM decks;
            DROP TABLE decks;
            ALTER TABLE decks_new RENAME TO decks;
            """
        )
        conn.execute("PRAGMA foreign_keys = ON;")

    conn.execute("CREATE INDEX IF NOT EXISTS idx_decks_spotify_playlist ON decks(spotify_playlist_id);")

    card_cols = {r["name"] for r in conn.execute("PRAGMA table_info(cards)").fetchall()}
    for col_name, default_val in (
        ("details", "''"),
        ("examples_json", "'[]'"),
        ("image_url", "''"),
        ("source_artist", "''"),
        ("source_title", "''"),
        ("spotify_track_id", "''"),
        ("spotify_playlist_id", "''"),
    ):
        if col_name not in card_cols:
            conn.execute(f"ALTER TABLE cards ADD COLUMN {col_name} TEXT NOT NULL DEFAULT {default_val}")


# ---------------------------------------------------------------------------
# OAuth Tokens (single row id=1)
# ---------------------------------------------------------------------------

def save_tokens(
    access_token: str,
    refresh_token: str,
    expires_at: int,
    scope: str = "",
) -> None:
    with _lock:
        conn = connect()
        conn.execute(
            """
            INSERT INTO oauth_tokens (id, access_token, refresh_token, expires_at, scope)
            VALUES (1, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                access_token = excluded.access_token,
                refresh_token = excluded.refresh_token,
                expires_at = excluded.expires_at,
                scope = excluded.scope
            """,
            (access_token, refresh_token, int(expires_at), scope or ""),
        )
        conn.commit()


def get_tokens() -> dict[str, Any] | None:
    with _lock:
        row = connect().execute(
            "SELECT access_token, refresh_token, expires_at, scope FROM oauth_tokens WHERE id = 1"
        ).fetchone()
        return dict(row) if row else None


def clear_tokens() -> None:
    with _lock:
        conn = connect()
        conn.execute("DELETE FROM oauth_tokens WHERE id = 1")
        conn.commit()


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def get_setting(key: str, default: str | None = None) -> str | None:
    with _lock:
        row = connect().execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        if row is not None:
            return str(row["value"])
        if default is not None:
            return default
        return DEFAULT_SETTINGS.get(key)


def set_setting(key: str, value: str) -> None:
    with _lock:
        conn = connect()
        conn.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, str(value)),
        )
        conn.commit()


def get_all_settings() -> dict[str, str]:
    with _lock:
        result = dict(DEFAULT_SETTINGS)
        rows = connect().execute("SELECT key, value FROM settings").fetchall()
        for row in rows:
            result[str(row["key"])] = str(row["value"])
        return result


# ---------------------------------------------------------------------------
# Lyrics Cache
# ---------------------------------------------------------------------------

def _norm_key(text: str) -> str:
    return " ".join((text or "").strip().lower().split())


def get_lyrics(artist: str, title: str, duration_s: int) -> dict[str, Any] | None:
    with _lock:
        row = connect().execute(
            """
            SELECT artist, title, duration_s, found, synced_lrc, plain_lyrics, fetched_at
            FROM lyrics_cache
            WHERE artist = ? AND title = ? AND duration_s = ?
            """,
            (_norm_key(artist), _norm_key(title), int(duration_s)),
        ).fetchone()
        return dict(row) if row else None


def put_lyrics(
    artist: str,
    title: str,
    duration_s: int,
    found: bool,
    synced_lrc: str | None = None,
    plain_lyrics: str | None = None,
    fetched_at: str | None = None,
) -> None:
    with _lock:
        conn = connect()
        conn.execute(
            """
            INSERT INTO lyrics_cache (artist, title, duration_s, found, synced_lrc, plain_lyrics, fetched_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(artist, title, duration_s) DO UPDATE SET
                found = excluded.found,
                synced_lrc = excluded.synced_lrc,
                plain_lyrics = excluded.plain_lyrics,
                fetched_at = excluded.fetched_at
            """,
            (
                _norm_key(artist),
                _norm_key(title),
                int(duration_s),
                1 if found else 0,
                synced_lrc,
                plain_lyrics,
                fetched_at or utc_now_iso(),
            ),
        )
        conn.commit()


# ---------------------------------------------------------------------------
# Decks & Cards
# ---------------------------------------------------------------------------

def create_deck(
    name: str,
    kind: str = "manual",
    created_at: str | None = None,
    spotify_playlist_id: str | None = None,
) -> dict[str, Any]:
    ts = created_at or utc_now_iso()
    with _lock:
        conn = connect()
        cur = conn.execute(
            "INSERT INTO decks (name, kind, spotify_playlist_id, created_at) VALUES (?, ?, ?, ?)",
            (name.strip(), kind, spotify_playlist_id, ts),
        )
        conn.commit()
        return get_deck(int(cur.lastrowid))  # type: ignore[return-value]


def get_deck(deck_id: int) -> dict[str, Any] | None:
    with _lock:
        row = connect().execute(
            "SELECT id, name, kind, spotify_playlist_id, created_at FROM decks WHERE id = ?",
            (int(deck_id),),
        ).fetchone()
        return dict(row) if row else None


def get_deck_by_name(name: str) -> dict[str, Any] | None:
    with _lock:
        row = connect().execute(
            "SELECT id, name, kind, spotify_playlist_id, created_at FROM decks WHERE name = ? COLLATE NOCASE",
            (name.strip(),),
        ).fetchone()
        return dict(row) if row else None


def get_deck_by_spotify_playlist_id(playlist_id: str) -> dict[str, Any] | None:
    with _lock:
        row = connect().execute(
            "SELECT id, name, kind, spotify_playlist_id, created_at FROM decks WHERE spotify_playlist_id = ?",
            (playlist_id,),
        ).fetchone()
        return dict(row) if row else None


def list_decks(now_iso: str | None = None) -> list[dict[str, Any]]:
    now = now_iso or utc_now_iso()
    with _lock:
        rows = connect().execute(
            """
            SELECT
                d.id, d.name, d.kind, d.spotify_playlist_id, d.created_at,
                COUNT(c.id) AS card_count,
                SUM(CASE WHEN c.id IS NOT NULL AND c.due_at <= ? THEN 1 ELSE 0 END) AS due_count,
                MAX(c.created_at) AS last_card_at,
                MAX(c.id) AS last_card_id
            FROM decks d
            LEFT JOIN cards c ON c.deck_id = d.id
            GROUP BY d.id
            ORDER BY
                CASE WHEN COUNT(c.id) > 0 OR d.kind != 'playlist' THEN 0 ELSE 1 END ASC,
                COALESCE(MAX(c.created_at), d.created_at) DESC,
                CASE d.kind WHEN 'song' THEN 0 WHEN 'manual' THEN 1 ELSE 2 END ASC,
                COALESCE(MAX(c.id), 0) DESC,
                d.id DESC
            """,
            (now,),
        ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "name": str(r["name"]),
                "kind": str(r["kind"]),
                "spotify_playlist_id": r["spotify_playlist_id"],
                "created_at": str(r["created_at"]),
                "card_count": int(r["card_count"] or 0),
                "due_count": int(r["due_count"] or 0),
                "last_card_at": str(r["last_card_at"]) if r["last_card_at"] else None,
            }
            for r in rows
        ]


def rename_deck(deck_id: int, new_name: str) -> dict[str, Any] | None:
    with _lock:
        conn = connect()
        cur = conn.execute(
            "UPDATE decks SET name = ? WHERE id = ?",
            (new_name.strip(), int(deck_id)),
        )
        conn.commit()
        if cur.rowcount == 0:
            return None
        return get_deck(deck_id)


def delete_deck(deck_id: int) -> bool:
    with _lock:
        conn = connect()
        cur = conn.execute("DELETE FROM decks WHERE id = ?", (int(deck_id),))
        conn.commit()
        return cur.rowcount > 0


def _hydrate_card(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    raw_ex = d.get("examples_json") or "[]"
    try:
        parsed = json.loads(raw_ex)
        d["examples"] = parsed if isinstance(parsed, list) else []
    except Exception:
        d["examples"] = []
    return d


def create_card(
    deck_id: int,
    word: str,
    word_norm: str,
    sentence: str = "",
    meaning: str = "",
    created_at: str | None = None,
    box: int = 0,
    due_at: str | None = None,
    details: str = "",
    examples: list[dict[str, str]] | None = None,
    image_url: str = "",
    source_artist: str = "",
    source_title: str = "",
    spotify_track_id: str = "",
    spotify_playlist_id: str = "",
) -> dict[str, Any]:
    ts = created_at or utc_now_iso()
    due = due_at or ts
    ex_json = json.dumps(examples or [], ensure_ascii=False)
    with _lock:
        conn = connect()
        cur = conn.execute(
            """
            INSERT INTO cards (
                deck_id, word, word_norm, sentence, meaning, details, examples_json, image_url,
                source_artist, source_title, spotify_track_id, spotify_playlist_id,
                created_at, box, due_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(deck_id),
                word.strip(),
                word_norm,
                sentence.strip(),
                meaning.strip(),
                details.strip(),
                ex_json,
                image_url.strip(),
                source_artist.strip(),
                source_title.strip(),
                spotify_track_id.strip(),
                spotify_playlist_id.strip(),
                ts,
                int(box),
                due,
            ),
        )
        conn.commit()
        return get_card(int(cur.lastrowid))  # type: ignore[return-value]


def get_card(card_id: int) -> dict[str, Any] | None:
    with _lock:
        row = connect().execute(
            """
            SELECT id, deck_id, word, word_norm, sentence, meaning, details, examples_json, image_url,
                   source_artist, source_title, spotify_track_id, spotify_playlist_id,
                   created_at, box, due_at
            FROM cards WHERE id = ?
            """,
            (int(card_id),),
        ).fetchone()
        return _hydrate_card(row)


def list_cards(deck_id: int) -> list[dict[str, Any]]:
    with _lock:
        rows = connect().execute(
            """
            SELECT id, deck_id, word, word_norm, sentence, meaning, details, examples_json, image_url,
                   source_artist, source_title, spotify_track_id, spotify_playlist_id,
                   created_at, box, due_at
            FROM cards WHERE deck_id = ?
            ORDER BY created_at DESC, id DESC
            """,
            (int(deck_id),),
        ).fetchall()
        return [_hydrate_card(r) for r in rows]  # type: ignore[misc]


def list_all_cards() -> list[dict[str, Any]]:
    with _lock:
        rows = connect().execute(
            """
            SELECT c.id, c.deck_id, d.name AS deck_name, d.kind AS deck_kind,
                   c.word, c.word_norm, c.sentence, c.meaning, c.details, c.examples_json, c.image_url,
                   c.source_artist, c.source_title, c.spotify_track_id, c.spotify_playlist_id,
                   c.created_at, c.box, c.due_at
            FROM cards c
            JOIN decks d ON d.id = c.deck_id
            ORDER BY c.id ASC
            """
        ).fetchall()
        return [_hydrate_card(r) for r in rows]  # type: ignore[misc]


def update_card(
    card_id: int,
    *,
    word: str | None = None,
    word_norm: str | None = None,
    sentence: str | None = None,
    meaning: str | None = None,
    details: str | None = None,
    examples: list[dict[str, str]] | None = None,
    image_url: str | None = None,
    box: int | None = None,
    due_at: str | None = None,
) -> dict[str, Any] | None:
    updates: list[str] = []
    params: list[Any] = []
    if word is not None:
        updates.append("word = ?")
        params.append(word.strip())
    if word_norm is not None:
        updates.append("word_norm = ?")
        params.append(word_norm)
    if sentence is not None:
        updates.append("sentence = ?")
        params.append(sentence.strip())
    if meaning is not None:
        updates.append("meaning = ?")
        params.append(meaning.strip())
    if details is not None and details.strip():
        updates.append("details = ?")
        params.append(details.strip())
    if examples is not None and len(examples) > 0:
        updates.append("examples_json = ?")
        params.append(json.dumps(examples, ensure_ascii=False))
    if image_url is not None and image_url.strip():
        updates.append("image_url = ?")
        params.append(image_url.strip())
    if box is not None:
        updates.append("box = ?")
        params.append(int(box))
    if due_at is not None:
        updates.append("due_at = ?")
        params.append(due_at)
    if not updates:
        return get_card(card_id)
    params.append(int(card_id))
    with _lock:
        conn = connect()
        cur = conn.execute(f"UPDATE cards SET {', '.join(updates)} WHERE id = ?", params)
        conn.commit()
        if cur.rowcount == 0:
            return None
        return get_card(card_id)


def update_cards_by_word_norm(
    word_norm: str,
    *,
    meaning: str | None = None,
    overwrite_meaning: bool = False,
    details: str | None = None,
    examples: list[dict[str, str]] | None = None,
    image_url: str | None = None,
) -> int:
    """Propagate enrichment data across mirrored copies of the same word (e.g. synced Spotify playlists)."""
    updates: list[str] = []
    params: list[Any] = []
    if meaning is not None and meaning.strip():
        if overwrite_meaning:
            updates.append("meaning = ?")
        else:
            updates.append("meaning = CASE WHEN meaning = '' THEN ? ELSE meaning END")
        params.append(meaning.strip())
    if details is not None and details.strip():
        updates.append("details = ?")
        params.append(details.strip())
    if examples is not None and len(examples) > 0:
        updates.append("examples_json = ?")
        params.append(json.dumps(examples, ensure_ascii=False))
    if image_url is not None and image_url.strip():
        updates.append("image_url = ?")
        params.append(image_url.strip())
    if not updates:
        return 0
    params.append(word_norm)
    with _lock:
        conn = connect()
        cur = conn.execute(f"UPDATE cards SET {', '.join(updates)} WHERE word_norm = ?", params)
        conn.commit()
        return cur.rowcount


def delete_card(card_id: int) -> bool:
    with _lock:
        conn = connect()
        cur = conn.execute("DELETE FROM cards WHERE id = ?", (int(card_id),))
        conn.commit()
        return cur.rowcount > 0


def delete_mirrored_cards(
    word_norm: str,
    *,
    deck_kinds: tuple[str, ...] = ("playlist",),
    spotify_track_id: str = "",
    source_artist: str = "",
    source_title: str = "",
    exclude_card_id: int | None = None,
) -> int:
    """Delete auto-mirrored copies of a card belonging to the same song across synced decks.

    Manual decks are never touched unless explicitly listed in ``deck_kinds``.
    """
    from src.dictation_engine import normalize

    if not word_norm or not deck_kinds:
        return 0

    tid = (spotify_track_id or "").strip()
    norm_artist = normalize(source_artist or "")
    norm_title = normalize(source_title or "")
    placeholders = ",".join("?" for _ in deck_kinds)

    with _lock:
        conn = connect()
        rows = conn.execute(
            f"""
            SELECT c.id, c.source_artist, c.source_title, c.spotify_track_id, d.kind AS deck_kind, d.name AS deck_name
            FROM cards c
            JOIN decks d ON d.id = c.deck_id
            WHERE c.word_norm = ? AND d.kind IN ({placeholders})
            """,
            (word_norm, *deck_kinds),
        ).fetchall()

        ids_to_delete: list[int] = []
        for row in rows:
            cid = int(row["id"])
            if exclude_card_id is not None and cid == int(exclude_card_id):
                continue

            row_tid = str(row["spotify_track_id"] or "").strip()
            row_artist = str(row["source_artist"] or "").strip()
            row_title = str(row["source_title"] or "").strip()
            if (not row_artist or not row_title) and row["deck_kind"] == "song":
                dname = str(row["deck_name"] or "")
                if " - " in dname:
                    left, right = dname.split(" - ", 1)
                    row_artist = row_artist or left.strip()
                    row_title = row_title or right.strip()

            row_norm_artist = normalize(row_artist)
            row_norm_title = normalize(row_title)

            matched = False
            if tid and row_tid and tid == row_tid:
                matched = True
            elif norm_artist and norm_title and row_norm_artist == norm_artist and row_norm_title == norm_title:
                matched = True
            elif norm_title and not norm_artist and row_norm_title == norm_title:
                matched = True
            elif not tid and not norm_artist and not norm_title and not row_tid and not row_norm_artist and not row_norm_title:
                matched = True

            if matched:
                ids_to_delete.append(cid)

        if not ids_to_delete:
            return 0
        id_ph = ",".join("?" for _ in ids_to_delete)
        cur = conn.execute(f"DELETE FROM cards WHERE id IN ({id_ph})", ids_to_delete)
        conn.commit()
        return cur.rowcount


def get_due_cards(deck_id: int, now_iso: str | None = None) -> list[dict[str, Any]]:
    now = now_iso or utc_now_iso()
    with _lock:
        rows = connect().execute(
            """
            SELECT id, deck_id, word, word_norm, sentence, meaning, details, examples_json, image_url,
                   source_artist, source_title, spotify_track_id, spotify_playlist_id,
                   created_at, box, due_at
            FROM cards
            WHERE deck_id = ? AND due_at <= ?
            ORDER BY due_at ASC, id ASC
            """,
            (int(deck_id), now),
        ).fetchall()
        return [_hydrate_card(r) for r in rows]  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Exercises (Curated & Custom LyricsTraining songs)
# ---------------------------------------------------------------------------

def create_exercise(
    *,
    source: str,
    title: str,
    artist: str,
    synced_lrc: str = "",
    youtube_id: str | None = None,
    spotify_track_id: str | None = None,
    language: str = "en",
    genre: str = "Pop",
    duration_ms: int = 0,
    thumbnail_url: str = "",
    is_curated: bool = False,
    created_at: str | None = None,
) -> dict[str, Any]:
    ts = created_at or utc_now_iso()
    with _lock:
        conn = connect()
        cur = conn.execute(
            """
            INSERT INTO exercises (
                source, youtube_id, spotify_track_id, title, artist, language, genre,
                duration_ms, thumbnail_url, synced_lrc, is_curated, is_favorite, play_count,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
            """,
            (
                source,
                youtube_id,
                spotify_track_id,
                title.strip(),
                artist.strip(),
                (language or "en").lower().strip(),
                (genre or "Pop").strip(),
                int(duration_ms),
                thumbnail_url or "",
                synced_lrc or "",
                1 if is_curated else 0,
                ts,
                ts,
            ),
        )
        conn.commit()
        return get_exercise(int(cur.lastrowid))  # type: ignore[return-value]


def get_exercise(exercise_id: int) -> dict[str, Any] | None:
    with _lock:
        row = connect().execute("SELECT * FROM exercises WHERE id = ?", (int(exercise_id),)).fetchone()
        return dict(row) if row else None


def get_exercise_by_youtube_id(youtube_id: str) -> dict[str, Any] | None:
    with _lock:
        row = connect().execute(
            "SELECT * FROM exercises WHERE youtube_id = ? ORDER BY is_curated ASC, id DESC LIMIT 1",
            (youtube_id,),
        ).fetchone()
        return dict(row) if row else None


def list_exercises(
    *,
    language: str | None = None,
    genre: str | None = None,
    query: str | None = None,
    only_favorites: bool = False,
    only_custom: bool = False,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if language and language != "all":
        clauses.append("language = ?")
        params.append(language.lower().strip())
    if genre and genre != "all":
        clauses.append("genre = ? COLLATE NOCASE")
        params.append(genre.strip())
    if only_favorites:
        clauses.append("is_favorite = 1")
    if only_custom:
        clauses.append("is_curated = 0")
    if query and query.strip():
        like = f"%{query.strip().lower()}%"
        clauses.append("(LOWER(title) LIKE ? OR LOWER(artist) LIKE ?)")
        params.extend([like, like])

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with _lock:
        rows = connect().execute(
            f"""
            SELECT * FROM exercises
            {where}
            ORDER BY is_favorite DESC, is_curated ASC, play_count DESC, updated_at DESC, id DESC
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]


def update_exercise(exercise_id: int, **fields: Any) -> dict[str, Any] | None:
    allowed = {
        "title", "artist", "language", "genre", "duration_ms", "thumbnail_url",
        "synced_lrc", "youtube_id", "spotify_track_id", "is_favorite", "play_count",
    }
    updates: list[str] = []
    params: list[Any] = []
    for k, v in fields.items():
        if k not in allowed or v is None:
            continue
        updates.append(f"{k} = ?")
        if k == "is_favorite":
            params.append(1 if v else 0)
        elif k in ("duration_ms", "play_count"):
            params.append(int(v))
        else:
            params.append(v)
    if not updates:
        return get_exercise(exercise_id)
    updates.append("updated_at = ?")
    params.append(utc_now_iso())
    params.append(int(exercise_id))
    with _lock:
        conn = connect()
        cur = conn.execute(f"UPDATE exercises SET {', '.join(updates)} WHERE id = ?", params)
        conn.commit()
        if cur.rowcount == 0:
            return None
        return get_exercise(exercise_id)


def increment_exercise_play(exercise_id: int) -> None:
    with _lock:
        conn = connect()
        conn.execute(
            "UPDATE exercises SET play_count = play_count + 1, updated_at = ? WHERE id = ?",
            (utc_now_iso(), int(exercise_id)),
        )
        conn.commit()


def delete_exercise(exercise_id: int) -> bool:
    with _lock:
        conn = connect()
        cur = conn.execute("DELETE FROM exercises WHERE id = ?", (int(exercise_id),))
        conn.commit()
        return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Game Sessions (Scoring, History, High Scores, Streaks)
# ---------------------------------------------------------------------------

def record_game_session(
    *,
    source: str,
    track_key: str,
    title: str,
    artist: str,
    language: str,
    mode: str,
    difficulty: str,
    game_style: str,
    score: int,
    max_combo: int,
    hits: int,
    mistakes: int,
    skips: int,
    total_gaps: int,
    accuracy: float,
    grade: str,
    completed: bool = True,
    exercise_id: int | None = None,
    played_at: str | None = None,
) -> dict[str, Any]:
    ts = played_at or utc_now_iso()
    with _lock:
        conn = connect()
        cur = conn.execute(
            """
            INSERT INTO game_sessions (
                exercise_id, source, track_key, title, artist, language,
                mode, difficulty, game_style, score, max_combo, hits, mistakes,
                skips, total_gaps, accuracy, grade, completed, played_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                exercise_id, source, track_key, title, artist, language,
                mode, difficulty, game_style, int(score), int(max_combo),
                int(hits), int(mistakes), int(skips), int(total_gaps),
                float(accuracy), grade, 1 if completed else 0, ts,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM game_sessions WHERE id = ?", (int(cur.lastrowid),)).fetchone()
        return dict(row)


def list_game_sessions(limit: int = 50, track_key: str | None = None) -> list[dict[str, Any]]:
    with _lock:
        if track_key:
            rows = connect().execute(
                "SELECT * FROM game_sessions WHERE track_key = ? ORDER BY score DESC, played_at DESC LIMIT ?",
                (track_key, int(limit)),
            ).fetchall()
        else:
            rows = connect().execute(
                "SELECT * FROM game_sessions ORDER BY played_at DESC, id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [dict(r) for r in rows]


def get_personal_best(track_key: str, mode: str, difficulty: str) -> dict[str, Any] | None:
    with _lock:
        row = connect().execute(
            """
            SELECT * FROM game_sessions
            WHERE track_key = ? AND mode = ? AND difficulty = ?
            ORDER BY score DESC, accuracy DESC LIMIT 1
            """,
            (track_key, mode, difficulty),
        ).fetchone()
        return dict(row) if row else None


def get_all_session_dates() -> list[str]:
    with _lock:
        rows = connect().execute(
            "SELECT DISTINCT substr(played_at, 1, 10) AS day FROM game_sessions ORDER BY day DESC"
        ).fetchall()
        return [str(r["day"]) for r in rows if r["day"]]


def get_aggregate_stats() -> dict[str, Any]:
    with _lock:
        row = connect().execute(
            """
            SELECT
                COUNT(*) AS total_sessions,
                COALESCE(SUM(score), 0) AS total_score,
                COALESCE(SUM(hits), 0) AS total_hits,
                COALESCE(MAX(max_combo), 0) AS best_combo,
                COALESCE(AVG(accuracy), 0.0) AS avg_accuracy
            FROM game_sessions
            """
        ).fetchone()
        return dict(row) if row else {
            "total_sessions": 0,
            "total_score": 0,
            "total_hits": 0,
            "best_combo": 0,
            "avg_accuracy": 0.0,
        }


# ---------------------------------------------------------------------------
# Dictionary Cache
# ---------------------------------------------------------------------------

def get_dictionary_cache(word_norm: str, source_lang: str, target_lang: str) -> dict[str, Any] | None:
    with _lock:
        row = connect().execute(
            """
            SELECT payload_json, fetched_at FROM dictionary_cache
            WHERE word_norm = ? AND source_lang = ? AND target_lang = ?
            """,
            (word_norm, source_lang.lower(), target_lang.lower()),
        ).fetchone()
        if not row:
            return None
        try:
            data = json.loads(row["payload_json"])
            data["fetched_at"] = row["fetched_at"]
            return data
        except Exception:
            return None


def put_dictionary_cache(
    word_norm: str,
    source_lang: str,
    target_lang: str,
    payload: dict[str, Any],
    fetched_at: str | None = None,
) -> None:
    with _lock:
        conn = connect()
        conn.execute(
            """
            INSERT INTO dictionary_cache (word_norm, source_lang, target_lang, payload_json, fetched_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(word_norm, source_lang, target_lang) DO UPDATE SET
                payload_json = excluded.payload_json,
                fetched_at = excluded.fetched_at
            """,
            (
                word_norm,
                source_lang.lower(),
                target_lang.lower(),
                json.dumps(payload, ensure_ascii=False),
                fetched_at or utc_now_iso(),
            ),
        )
        conn.commit()


# ---------------------------------------------------------------------------
# Spotify Playlists & Tracks (local synced cache)
# ---------------------------------------------------------------------------

def upsert_spotify_playlist(
    *,
    playlist_id: str,
    name: str,
    description: str = "",
    owner_name: str = "",
    image_url: str = "",
    snapshot_id: str = "",
    track_count: int = 0,
    spotify_url: str = "",
    synced_at: str | None = None,
) -> dict[str, Any]:
    ts = synced_at or utc_now_iso()
    with _lock:
        conn = connect()
        conn.execute(
            """
            INSERT INTO spotify_playlists (
                id, name, description, owner_name, image_url,
                snapshot_id, track_count, spotify_url, synced_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                description = excluded.description,
                owner_name = excluded.owner_name,
                image_url = excluded.image_url,
                snapshot_id = excluded.snapshot_id,
                track_count = excluded.track_count,
                spotify_url = excluded.spotify_url,
                synced_at = excluded.synced_at
            """,
            (
                playlist_id,
                name.strip() or "Adsız Liste",
                description or "",
                owner_name or "",
                image_url or "",
                snapshot_id or "",
                int(track_count),
                spotify_url or "",
                ts,
            ),
        )
        conn.commit()
        return get_spotify_playlist(playlist_id)  # type: ignore[return-value]


def get_spotify_playlist(playlist_id: str) -> dict[str, Any] | None:
    with _lock:
        row = connect().execute(
            "SELECT * FROM spotify_playlists WHERE id = ?",
            (playlist_id,),
        ).fetchone()
        return dict(row) if row else None


def list_spotify_playlists() -> list[dict[str, Any]]:
    with _lock:
        rows = connect().execute(
            """
            SELECT * FROM spotify_playlists
            ORDER BY CASE WHEN id = 'liked_songs' THEN 0 ELSE 1 END, LOWER(name) ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def delete_stale_spotify_playlists(active_ids: list[str]) -> None:
    with _lock:
        conn = connect()
        if not active_ids:
            conn.execute("DELETE FROM spotify_playlists")
        else:
            placeholders = ",".join("?" for _ in active_ids)
            conn.execute(f"DELETE FROM spotify_playlists WHERE id NOT IN ({placeholders})", active_ids)
        conn.commit()


def replace_playlist_tracks(playlist_id: str, tracks: list[dict[str, Any]]) -> None:
    with _lock:
        conn = connect()
        conn.execute("DELETE FROM spotify_playlist_tracks WHERE playlist_id = ?", (playlist_id,))
        for idx, t in enumerate(tracks):
            conn.execute(
                """
                INSERT OR REPLACE INTO spotify_playlist_tracks (
                    playlist_id, track_id, position, title, artist, album,
                    album_art, duration_ms, spotify_uri, track_norm_key, added_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    playlist_id,
                    str(t["track_id"]),
                    int(t.get("position", idx)),
                    str(t["title"]),
                    str(t["artist"]),
                    str(t.get("album") or ""),
                    str(t.get("album_art") or ""),
                    int(t.get("duration_ms") or 0),
                    str(t.get("spotify_uri") or ""),
                    str(t.get("track_norm_key") or ""),
                    str(t.get("added_at") or ""),
                ),
            )
        conn.commit()


def list_playlist_tracks(playlist_id: str) -> list[dict[str, Any]]:
    with _lock:
        rows = connect().execute(
            """
            SELECT * FROM spotify_playlist_tracks
            WHERE playlist_id = ?
            ORDER BY position ASC
            """,
            (playlist_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def find_playlists_containing_track(spotify_track_id: str, track_norm_key: str) -> list[dict[str, Any]]:
    tid = (spotify_track_id or "").strip()
    tkey = (track_norm_key or "").strip()
    if not tid and not tkey:
        return []
    clauses: list[str] = []
    params: list[Any] = []
    if tid:
        clauses.append("t.track_id = ?")
        params.append(tid)
    if tkey:
        clauses.append("t.track_norm_key = ?")
        params.append(tkey)
    with _lock:
        rows = connect().execute(
            f"""
            SELECT DISTINCT p.*, t.track_id AS matched_track_id
            FROM spotify_playlist_tracks t
            JOIN spotify_playlists p ON p.id = t.playlist_id
            WHERE {' OR '.join(clauses)}
            ORDER BY CASE WHEN p.id = 'liked_songs' THEN 0 ELSE 1 END, LOWER(p.name) ASC
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Enrichment Cache & Local Card Reuse
# ---------------------------------------------------------------------------

def get_enrichment_cache(cache_key: str) -> dict[str, Any] | None:
    with _lock:
        row = connect().execute(
            "SELECT cache_key, provider, payload_json, fetched_at FROM enrichment_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if row is None:
            return None
        try:
            payload = json.loads(str(row["payload_json"]))
        except Exception:
            return None
        if not isinstance(payload, dict):
            return None
        return {"provider": str(row["provider"]), "payload": payload, "fetched_at": str(row["fetched_at"])}


def put_enrichment_cache(
    cache_key: str,
    provider: str,
    payload: dict[str, Any],
    fetched_at: str | None = None,
) -> None:
    with _lock:
        conn = connect()
        conn.execute(
            """
            INSERT INTO enrichment_cache (cache_key, provider, payload_json, fetched_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                provider = excluded.provider,
                payload_json = excluded.payload_json,
                fetched_at = excluded.fetched_at
            """,
            (cache_key, provider, json.dumps(payload, ensure_ascii=False), fetched_at or utc_now_iso()),
        )
        conn.commit()


def find_enriched_card_by_word_norm(word_norm: str, exclude_card_id: int | None = None) -> dict[str, Any] | None:
    """Find an already-enriched copy of the same word in local SQLite to avoid redundant API calls."""
    with _lock:
        if exclude_card_id is not None:
            row = connect().execute(
                """
                SELECT id, deck_id, word, word_norm, sentence, meaning, details, examples_json, image_url,
                       source_artist, source_title, spotify_track_id, spotify_playlist_id,
                       created_at, box, due_at
                FROM cards
                WHERE word_norm = ? AND id != ? AND details != ''
                ORDER BY CASE WHEN image_url != '' THEN 0 ELSE 1 END, LENGTH(details) DESC, id DESC
                LIMIT 1
                """,
                (word_norm, int(exclude_card_id)),
            ).fetchone()
        else:
            row = connect().execute(
                """
                SELECT id, deck_id, word, word_norm, sentence, meaning, details, examples_json, image_url,
                       source_artist, source_title, spotify_track_id, spotify_playlist_id,
                       created_at, box, due_at
                FROM cards
                WHERE word_norm = ? AND details != ''
                ORDER BY CASE WHEN image_url != '' THEN 0 ELSE 1 END, LENGTH(details) DESC, id DESC
                LIMIT 1
                """,
                (word_norm,),
            ).fetchone()
        return _hydrate_card(row)
