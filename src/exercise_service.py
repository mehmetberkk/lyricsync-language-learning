"""Custom & curated LyricsTraining exercises, game history, leaderboards, and daily streak."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from src import db, dictation_engine, lrc_service, youtube_service


def seed_curated_exercises() -> int:
    """Idempotently populate curated multi-language YouTube exercises into SQLite."""
    added = 0
    songs_by_id = {song["youtube_id"]: song for song in youtube_service.CURATED_SONGS}
    all_existing = db.list_exercises()

    # Auto-repair any previously seeded curated rows whose YouTube video became unavailable or out-of-sync
    for ex in all_existing:
        old_vid = ex.get("youtube_id")
        if ex.get("is_curated") and old_vid in youtube_service.BROKEN_CURATED_ID_MAP:
            new_vid = youtube_service.BROKEN_CURATED_ID_MAP[old_vid]
            song = songs_by_id.get(new_vid)
            new_dur = song.get("duration_ms", ex.get("duration_ms", 0)) if song else None
            old_dur = int(ex.get("duration_ms") or 0)
            reset_lrc = "" if (new_dur and abs(int(new_dur) - old_dur) > 8000) else None
            db.update_exercise(
                int(ex["id"]),
                youtube_id=new_vid,
                thumbnail_url=youtube_service.thumbnail_for(new_vid),
                duration_ms=new_dur,
                synced_lrc=reset_lrc,
            )

    existing = {
        ex.get("youtube_id")
        for ex in db.list_exercises()
        if ex.get("youtube_id")
    }
    for song in youtube_service.CURATED_SONGS:
        vid = song["youtube_id"]
        if vid in existing:
            continue
        db.create_exercise(
            source="curated",
            youtube_id=vid,
            title=song["title"],
            artist=song["artist"],
            language=song["language"],
            genre=song["genre"],
            duration_ms=song.get("duration_ms", 0),
            thumbnail_url=youtube_service.thumbnail_for(vid),
            synced_lrc=song.get("synced_lrc", ""),
            is_curated=True,
        )
        added += 1
    return added


def save_custom_exercise(
    *,
    title: str,
    artist: str,
    synced_lrc: str,
    youtube_url_or_id: str | None = None,
    spotify_track_id: str | None = None,
    language: str = "en",
    genre: str = "Pop",
    duration_ms: int = 0,
    exercise_id: int | None = None,
) -> dict[str, Any]:
    clean_title = (title or "").strip()
    clean_artist = (artist or "").strip()
    if not clean_title or not clean_artist:
        raise ValueError("Şarkı adı ve sanatçı boş olamaz.")

    parsed = lrc_service.parse_lrc(synced_lrc or "")
    if not parsed:
        raise ValueError("En az bir zaman damgalı şarkı sözü satırı ([mm:ss.xx]) gereklidir.")

    vid = youtube_service.extract_youtube_id(youtube_url_or_id or "") if youtube_url_or_id else None
    source = "youtube" if vid else "spotify"
    thumb = youtube_service.thumbnail_for(vid) if vid else ""
    normalized_lrc = lrc_service.format_lrc(parsed, meta={"artist": clean_artist, "title": clean_title})

    if exercise_id is not None:
        updated = db.update_exercise(
            exercise_id,
            title=clean_title,
            artist=clean_artist,
            language=language,
            genre=genre,
            duration_ms=duration_ms,
            youtube_id=vid,
            spotify_track_id=spotify_track_id,
            thumbnail_url=thumb or None,
            synced_lrc=normalized_lrc,
        )
        if updated is None:
            raise KeyError("Alıştırma bulunamadı.")
        return updated

    return db.create_exercise(
        source=source,
        youtube_id=vid,
        spotify_track_id=spotify_track_id,
        title=clean_title,
        artist=clean_artist,
        language=language,
        genre=genre,
        duration_ms=duration_ms,
        thumbnail_url=thumb,
        synced_lrc=normalized_lrc,
        is_curated=False,
    )


def toggle_favorite(exercise_id: int) -> dict[str, Any]:
    ex = db.get_exercise(exercise_id)
    if not ex:
        raise KeyError("Alıştırma bulunamadı.")
    new_val = not bool(ex["is_favorite"])
    updated = db.update_exercise(exercise_id, is_favorite=new_val)
    assert updated is not None
    return updated


def record_session(
    *,
    source: str,
    track_key: str,
    title: str,
    artist: str,
    language: str,
    mode: str,
    difficulty: str,
    game_style: str,
    hits: int,
    mistakes: int,
    skips: int,
    total_gaps: int,
    max_combo: int,
    score: int | None = None,
    speed_bonus: int = 0,
    completed: bool = True,
    exercise_id: int | None = None,
    played_at: str | None = None,
) -> dict[str, Any]:
    computed = dictation_engine.compute_score(
        hits=hits,
        mistakes=mistakes,
        skips=skips,
        max_combo=max_combo,
        difficulty=difficulty,
        speed_bonus=speed_bonus,
    )
    final_score = int(score) if score is not None else computed["score"]
    accuracy = computed["accuracy"]
    grade = computed["grade"]

    prev_best = db.get_personal_best(track_key, mode, difficulty)
    is_new_best = prev_best is None or final_score > int(prev_best["score"])

    session = db.record_game_session(
        exercise_id=exercise_id,
        source=source,
        track_key=track_key,
        title=title,
        artist=artist,
        language=language,
        mode=mode,
        difficulty=difficulty,
        game_style=game_style,
        score=final_score,
        max_combo=max_combo,
        hits=hits,
        mistakes=mistakes,
        skips=skips,
        total_gaps=total_gaps,
        accuracy=accuracy,
        grade=grade,
        completed=completed,
        played_at=played_at,
    )
    if exercise_id:
        db.increment_exercise_play(exercise_id)

    return {
        "session": session,
        "is_new_best": is_new_best,
        "previous_best": int(prev_best["score"]) if prev_best else 0,
    }


def compute_daily_streak(day_strings: list[str], today: date | None = None) -> int:
    if not day_strings:
        return 0
    ref = today or datetime.now(timezone.utc).date()
    days = sorted({date.fromisoformat(d) for d in day_strings}, reverse=True)
    if not days:
        return 0
    if days[0] < ref - timedelta(days=1):
        return 0

    streak = 1
    for idx in range(1, len(days)):
        if days[idx - 1] - days[idx] == timedelta(days=1):
            streak += 1
        else:
            break
    return streak


def get_profile_stats(today: date | None = None) -> dict[str, Any]:
    agg = db.get_aggregate_stats()
    dates = db.get_all_session_dates()
    streak = compute_daily_streak(dates, today=today)
    xp = int(agg["total_score"]) // 10
    level = 1 + int(xp // 500)
    level_progress = xp % 500
    return {
        "level": level,
        "xp": xp,
        "level_progress": level_progress,
        "level_cap": 500,
        "streak_days": streak,
        "total_sessions": int(agg["total_sessions"]),
        "total_score": int(agg["total_score"]),
        "total_hits": int(agg["total_hits"]),
        "best_combo": int(agg["best_combo"]),
        "avg_accuracy": round(float(agg["avg_accuracy"]), 1),
    }
