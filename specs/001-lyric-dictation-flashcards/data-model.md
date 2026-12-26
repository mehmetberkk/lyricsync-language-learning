# Data Model

Dosya: `data/app.db` (SQLite). `db.init()` idempotent çalışır; her bağlantıda `PRAGMA foreign_keys=ON`. Zamanlar ISO-8601 UTC metin.

## Tablolar

### `oauth_tokens` (tek satır, `id=1`)
| Sütun | Tip | Not |
|-------|-----|-----|
| id | INTEGER PK CHECK(id=1) | |
| access_token | TEXT NOT NULL | asla loglanmaz/frontend'e gitmez |
| refresh_token | TEXT NOT NULL | |
| expires_at | INTEGER NOT NULL | epoch sn |
| scope | TEXT | |

PKCE `code_verifier`/`state` bellekte tutulur (kalıcı değil).

### `lyrics_cache`
| Sütun | Tip | Not |
|-------|-----|-----|
| artist | TEXT NOT NULL | normalize (lower/trim) |
| title | TEXT NOT NULL | normalize |
| duration_s | INTEGER NOT NULL | |
| found | INTEGER NOT NULL | 1 bulundu / 0 yok |
| synced_lrc | TEXT | ham LRC |
| fetched_at | TEXT NOT NULL | found=0 ise 24 sa sonra tekrar denenir |
| PK | (artist, title, duration_s) | |

### `decks`
| Sütun | Tip | Not |
|-------|-----|-----|
| id | INTEGER PK AUTOINCREMENT | |
| name | TEXT NOT NULL UNIQUE COLLATE NOCASE | |
| kind | TEXT NOT NULL CHECK(kind IN ('song','manual')) | |
| created_at | TEXT NOT NULL | |

### `cards`
| Sütun | Tip | Not |
|-------|-----|-----|
| id | INTEGER PK AUTOINCREMENT | |
| deck_id | INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE | |
| word | TEXT NOT NULL | |
| word_norm | TEXT NOT NULL | `normalize(word)`; yineleme kontrolü |
| sentence | TEXT NOT NULL DEFAULT '' | |
| meaning | TEXT NOT NULL DEFAULT '' | düzenlenebilir |
| created_at | TEXT NOT NULL | |
| box | INTEGER NOT NULL DEFAULT 0 | 0–4 |
| due_at | TEXT NOT NULL | yeni kart: oluşturulma anı |
| UNIQUE | (deck_id, word_norm) | FR-016 |

### `settings` (anahtar/değer)
| Sütun | Tip | Not |
|-------|-----|-----|
| key | TEXT PK | `mode` (`write`/`choice`), `difficulty` (`beginner`/`intermediate`/`advanced`/`expert`), `spotify_client_id` |
| value | TEXT NOT NULL | varsayılan: `write`, `beginner` |

## Bellek içi / istemci durumu (kalıcı değil)

- **Line Session State** (istemci): şarkı yüklenince `prepare` yanıtı ile gelen maskeli kelime indeksleri, tamamlanan boşluklar, hata sayısı, `pausedByApp`.
- **Spotify bağlantı durumu**: `oauth_tokens` satırı varlığı → `connected`.

## Doğrulama kuralları ve geçişler

- Deste adı: trim, boş olamaz, büyük/küçük harf duyarsız benzersiz → aksi `409`.
- Kart: `word` boş olamaz; (deste, `word_norm`) benzersiz → `409 duplicate`.
- Review geçişi: bkz. [plan.md](plan.md) madde 5 (`Again`/`Hard`/`Good` → `box`, `due_at`).
- Silme: deste silinince kartlar CASCADE ile silinir (UI onay ister).
- Deste `kind='song'` yalnızca capture ile oluşur; yeniden adlandırma yalnızca `manual` için zorunlu desteklenir.
