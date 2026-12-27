# Data Model

Dosya: `data/app.db` (SQLite, stdlib `sqlite3`). `db.init()` idempotent çalışır, mevcut veritabanları için sütun/şema göçlerini uygular ve her bağlantıda `PRAGMA foreign_keys = ON` etkinleştirir. Tüm zaman damgaları ISO-8601 UTC metindir (`YYYY-MM-DDTHH:MM:SSZ`). Yerel üretilen AI kart görselleri `data/card_images/` altında saklanır.

## Tablolar

### `oauth_tokens` (tek satır, `id=1`)
| Sütun | Tip & Kısıt | Not |
|-------|-------------|-----|
| `id` | `INTEGER PRIMARY KEY CHECK(id = 1)` | Tek kullanıcı oturumu |
| `access_token` | `TEXT NOT NULL` | Asla loglanmaz veya frontend'e döndürülmez |
| `refresh_token` | `TEXT NOT NULL` | Token yenileme için |
| `expires_at` | `INTEGER NOT NULL` | Epoch saniye |
| `scope` | `TEXT NOT NULL DEFAULT ''` | Onaylanan Spotify izinleri |

PKCE `code_verifier`/`state` ve 429 `_rate_limited_until` yalnızca bellekte tutulur.

### `settings` (anahtar/değer)
| Sütun | Tip & Kısıt | Not |
|-------|-------------|-----|
| `key` | `TEXT PRIMARY KEY` | `mode`, `difficulty`, `game_style`, `target_lang`, `ui_lang`, `strict_accents`, `playback_speed`, `spotify_client_id`, `gemini_api_key`, `ai_provider`, `ai_api_key`, `ai_model`, `ai_base_url`, `ai_auto_image`, `ai_auto_text` |
| `value` | `TEXT NOT NULL` | `mode ∈ {write, choice, karaoke}` (varsayılan `write`); `difficulty ∈ {beginner, intermediate, advanced, expert}` (`beginner`); `game_style ∈ {relaxed, arcade}` (`relaxed`); `strict_accents ∈ {true, false}` (`false`); `playback_speed ∈ [0.25, 2.0]` (`1`); `ai_provider ∈ {auto, gemini, openai, anthropic, openrouter, groq, deepseek, xai, mistral, custom}` (`auto`); `ai_base_url` boş veya `http(s)://`; `ai_auto_image ∈ {true, false}` (`false`); `ai_auto_text ∈ {auto, manual}` (`auto`). `ai_api_key` ve `gemini_api_key` yanıt JSON'unda asla açık dönmez. |

### `lyrics_cache`
| Sütun | Tip & Kısıt | Not |
|-------|-------------|-----|
| `artist` | `TEXT NOT NULL` | Normalize (lower/trim); bileşik PK parçası |
| `title` | `TEXT NOT NULL` | Normalize (lower/trim); bileşik PK parçası |
| `duration_s` | `INTEGER NOT NULL` | Saniye cinsinden süre; bileşik PK parçası |
| `found` | `INTEGER NOT NULL CHECK(found IN (0, 1))` | `1` bulundu / `0` bulunamadı |
| `synced_lrc` | `TEXT` | Ham zaman damgalı LRC metni |
| `plain_lyrics` | `TEXT` | Opsiyonel düz şarkı sözleri |
| `fetched_at` | `TEXT NOT NULL` | ISO-8601 UTC; `found=0` ise 24 saat sonra yeniden denenir |
| **PK** | `(artist, title, duration_s)` | |

### `decks`
| Sütun | Tip & Kısıt | Not |
|-------|-------------|-----|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | |
| `name` | `TEXT NOT NULL UNIQUE COLLATE NOCASE` | Trim, boş olamaz; çakışmada `409` |
| `kind` | `TEXT NOT NULL CHECK(kind IN ('song', 'manual', 'playlist'))` | `'song'` yakalama ile, `'playlist'` Spotify senkronuyla oluşur |
| `spotify_playlist_id` | `TEXT` | `kind='playlist'` için kaynak Spotify liste kimliği (indeksli) |
| `created_at` | `TEXT NOT NULL` | ISO-8601 UTC |

### `cards`
| Sütun | Tip & Kısıt | Not |
|-------|-------------|-----|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | |
| `deck_id` | `INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE` | Deste silinince kartlar silinir |
| `word` | `TEXT NOT NULL` | Trim, boş olamaz |
| `word_norm` | `TEXT NOT NULL` | Unicode `normalize(word)`; yineleme kontrolü |
| `sentence` | `TEXT NOT NULL DEFAULT ''` | Kaynak şarkı satırı / örnek cümle |
| `meaning` | `TEXT NOT NULL DEFAULT ''` | Düzenlenebilir anlam (TR/EN) |
| `details` | `TEXT NOT NULL DEFAULT ''` | Bağlam nüansı ve hatırlama ipucu |
| `examples_json` | `TEXT NOT NULL DEFAULT '[]'` | JSON dizisi `[{"text","translation","from_song"?}]` |
| `image_url` | `TEXT NOT NULL DEFAULT ''` | Harici görsel veya `/api/card-images/<dosya>` |
| `source_artist` | `TEXT NOT NULL DEFAULT ''` | Kaynak sanatçı |
| `source_title` | `TEXT NOT NULL DEFAULT ''` | Kaynak şarkı adı |
| `spotify_track_id` | `TEXT NOT NULL DEFAULT ''` | Liste eşleştirme için Spotify parça ID |
| `spotify_playlist_id` | `TEXT NOT NULL DEFAULT ''` | Açık kaynak Spotify liste ID |
| `created_at` | `TEXT NOT NULL` | ISO-8601 UTC |
| `box` | `INTEGER NOT NULL DEFAULT 0 CHECK(box >= 0 AND box <= 4)` | 5 kutulu SRS kutusu (`0–4`) |
| `due_at` | `TEXT NOT NULL` | ISO-8601 UTC; yeni kart için oluşturulma anı |
| **UNIQUE** | `(deck_id, word_norm)` | FR-016 |

### `spotify_playlists`
| Sütun | Tip & Kısıt | Not |
|-------|-------------|-----|
| `id` | `TEXT PRIMARY KEY` | Spotify playlist ID veya `'liked_songs'` |
| `name` | `TEXT NOT NULL` | Liste adı |
| `description` | `TEXT NOT NULL DEFAULT ''` | |
| `owner_name` | `TEXT NOT NULL DEFAULT ''` | |
| `image_url` | `TEXT NOT NULL DEFAULT ''` | Kapak görseli |
| `snapshot_id` | `TEXT NOT NULL DEFAULT ''` | Artımlı senkron için |
| `track_count` | `INTEGER NOT NULL DEFAULT 0` | |
| `spotify_url` | `TEXT NOT NULL DEFAULT ''` | |
| `synced_at` | `TEXT NOT NULL` | ISO-8601 UTC |

### `spotify_playlist_tracks`
| Sütun | Tip & Kısıt | Not |
|-------|-------------|-----|
| `playlist_id` | `TEXT NOT NULL REFERENCES spotify_playlists(id) ON DELETE CASCADE` | Bileşik PK parçası |
| `track_id` | `TEXT NOT NULL` | Spotify parça ID; indeksli; bileşik PK parçası |
| `position` | `INTEGER NOT NULL DEFAULT 0` | Liste sırası |
| `title` | `TEXT NOT NULL` | |
| `artist` | `TEXT NOT NULL` | |
| `album` | `TEXT NOT NULL DEFAULT ''` | |
| `album_art` | `TEXT NOT NULL DEFAULT ''` | |
| `duration_ms` | `INTEGER NOT NULL DEFAULT 0` | Süre uyumlu YouTube eşleştirmesinde kullanılır |
| `spotify_uri` | `TEXT NOT NULL DEFAULT ''` | |
| `track_norm_key` | `TEXT NOT NULL DEFAULT ''` | `normalize(artist)::normalize(title)`; indeksli |
| `added_at` | `TEXT NOT NULL DEFAULT ''` | |
| **PK** | `(playlist_id, track_id)` | |

### `exercises`
| Sütun | Tip & Kısıt | Not |
|-------|-------------|-----|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | |
| `source` | `TEXT NOT NULL CHECK(source IN ('youtube', 'spotify', 'curated'))` | |
| `youtube_id` | `TEXT` | 11 karakterlik YouTube ID (indeksli) |
| `spotify_track_id` | `TEXT` | |
| `title` | `TEXT NOT NULL` | |
| `artist` | `TEXT NOT NULL` | |
| `language` | `TEXT NOT NULL DEFAULT 'en'` | ISO-639-1 dil kodu (indeksli) |
| `genre` | `TEXT NOT NULL DEFAULT 'Pop'` | |
| `duration_ms` | `INTEGER NOT NULL DEFAULT 0` | |
| `thumbnail_url` | `TEXT NOT NULL DEFAULT ''` | |
| `synced_lrc` | `TEXT NOT NULL DEFAULT ''` | Zaman damgalı LRC |
| `is_curated` | `INTEGER NOT NULL DEFAULT 0 CHECK(is_curated IN (0, 1))` | |
| `is_favorite` | `INTEGER NOT NULL DEFAULT 0 CHECK(is_favorite IN (0, 1))` | |
| `play_count` | `INTEGER NOT NULL DEFAULT 0` | |
| `created_at` | `TEXT NOT NULL` | ISO-8601 UTC |
| `updated_at` | `TEXT NOT NULL` | ISO-8601 UTC |

### `game_sessions`
| Sütun | Tip & Kısıt | Not |
|-------|-------------|-----|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | |
| `exercise_id` | `INTEGER REFERENCES exercises(id) ON DELETE SET NULL` | Opsiyonel alıştırma bağı |
| `source` | `TEXT NOT NULL` | `'youtube'` veya `'spotify'` |
| `track_key` | `TEXT NOT NULL` | Örn. `yt:<id>`, `sp:<id>`, `ex:<id>` (indeksli) |
| `title` | `TEXT NOT NULL` | |
| `artist` | `TEXT NOT NULL` | |
| `language` | `TEXT NOT NULL DEFAULT 'en'` | |
| `mode` | `TEXT NOT NULL` | `write` / `choice` / `karaoke` |
| `difficulty` | `TEXT NOT NULL` | `beginner` / `intermediate` / `advanced` / `expert` |
| `game_style` | `TEXT NOT NULL DEFAULT 'relaxed'` | `relaxed` / `arcade` |
| `score` | `INTEGER NOT NULL DEFAULT 0` | `>= 0` |
| `max_combo` | `INTEGER NOT NULL DEFAULT 0` | `>= 0` |
| `hits` | `INTEGER NOT NULL DEFAULT 0` | `>= 0` |
| `mistakes` | `INTEGER NOT NULL DEFAULT 0` | `>= 0` |
| `skips` | `INTEGER NOT NULL DEFAULT 0` | `>= 0` |
| `total_gaps` | `INTEGER NOT NULL DEFAULT 0` | `>= 0` |
| `accuracy` | `REAL NOT NULL DEFAULT 0.0` | `0.0–100.0` (0 deneme → `0.0`) |
| `grade` | `TEXT NOT NULL DEFAULT 'B'` | `S` / `A` / `B` / `C` / `D` |
| `completed` | `INTEGER NOT NULL DEFAULT 1` | `1` tamamlandı / `0` Arcade Game Over |
| `played_at` | `TEXT NOT NULL` | ISO-8601 UTC (indeksli; günlük seri hesabı) |

### `dictionary_cache`
| Sütun | Tip & Kısıt | Not |
|-------|-------------|-----|
| `word_norm` | `TEXT NOT NULL` | Bileşik PK parçası |
| `source_lang` | `TEXT NOT NULL` | Bileşik PK parçası |
| `target_lang` | `TEXT NOT NULL` | Bileşik PK parçası |
| `payload_json` | `TEXT NOT NULL` | Fonetik, ses URL, çeviri, tanımlar JSON |
| `fetched_at` | `TEXT NOT NULL` | ISO-8601 UTC |
| **PK** | `(word_norm, source_lang, target_lang)` | |

### `enrichment_cache`
| Sütun | Tip & Kısıt | Not |
|-------|-------------|-----|
| `cache_key` | `TEXT PRIMARY KEY` | `(word, sentence, source_lang, target_lang)` hash anahtarı |
| `provider` | `TEXT NOT NULL` | Kullanılan AI sağlayıcı kimliği |
| `payload_json` | `TEXT NOT NULL` | Anlam, cümle çevirisi, detay, örnekler, `image_queries` JSON |
| `fetched_at` | `TEXT NOT NULL` | ISO-8601 UTC |

## Bellek içi / İstemci Durumu

- **Line Session State** (`game.js`): aktif satır, maskeli boşluklar, `hits/mistakes/skips/combo/score`, `pausedByApp`, `arcadeLife`, `repeatLeadIn`, `lyricsOffsetMs` (`localStorage` `lyricsync_offset:<trackKey>` ile kalıcı).
- **Player State** (`player.js`): `ytLoadingVideo`, `ytPendingSeek`, `ytClockAnchor` (YouTube), `spotifyAnchor`, `spotifyCommandSeq`, `spotifySuppressPollUntil` (Spotify).

## Doğrulama Kuralları ve Geçişler

- **Deste adı**: trim, boş olamaz, `COLLATE NOCASE` benzersiz → çakışmada `409`. Yeniden adlandırma tüm destelerde desteklenir; `kind='song'` deste yeniden adlandırılırsa sonraki yakalamada yeni `"Sanatçı - Şarkı Adı"` destesi oluşturulur.
- **Kart**: `word` boş olamaz; `(deck_id, word_norm)` benzersiz → `409` (ancak `POST /api/cards/capture` isteğinde `update_if_exists=true` verildiğinde mevcut kart yerinde güncellenir ve eşleşen liste kopyalarına yansıtılır).
- **SRS Geçişi**: `Again` → `box=0`, `due_at = now + 10 dk`; `Hard` → `box` aynı, `due_at = now + INTERVALS_DAYS[0]` (`1 gün`); `Good` → `box = min(box + 1, 4)`, `due_at = now + INTERVALS_DAYS[box]` (`3/7/14/30 gün`).
- **Silme**: Deste silinince `cards` `ON DELETE CASCADE` ile silinir (UI onay ister); alıştırma silinince `game_sessions.exercise_id` `ON DELETE SET NULL` olur.
