# API Contract Summary (`http://127.0.0.1:8888`)

JSON, UTF-8. Beklenen hatalar HTTP 200 + `{"status": "<kod>", "message": "<kullanıcı metni>"}` ile döner (playback/lyrics), doğrulama hataları 4xx + `{"detail": "..."}`. Token'lar asla döndürülmez.

Durum kodları: `ok`, `offline`, `no_device`, `nothing_playing`, `auth_expired`, `not_connected`, `no_lyrics`, `rate_limited` (`retry_after` sn), `control_forbidden`.

## Statik / sistem
| Metod | Yol | Açıklama |
|-------|-----|----------|
| GET | `/` | `static/index.html` (ve `/static/*`) |
| GET | `/api/health` | `{"ok": true}` |

## Spotify auth (`spotify_client`)
| Metod | Yol | Açıklama |
|-------|-----|----------|
| GET | `/api/auth/status` | `{"connected": bool}` |
| POST | `/api/auth/login` | PKCE başlatır, `webbrowser.open(url)`; `{"status":"ok"}` |
| GET | `/callback?code&state` | Kodu yakalar, token takası yapar, HTML "Uygulamaya dönebilirsiniz" |
| POST | `/api/auth/logout` | Token'ları siler |

## Playback proxy
| Metod | Yol | Gövde | Yanıt |
|-------|-----|-------|-------|
| GET | `/api/playback` | — | `{"status":"ok","is_playing":bool,"progress_ms":int,"track":{"id","title","artist","duration_ms"}}` veya hata durumu |
| POST | `/api/playback/pause` | — | `{"status":"ok"}` / `control_forbidden` |
| POST | `/api/playback/play` | — | aynı |
| POST | `/api/playback/seek` | `{"position_ms":int}` | aynı |

## Lyrics (`lrc_service`)
| Metod | Yol | Yanıt |
|-------|-----|-------|
| GET | `/api/lyrics?artist&title&duration_ms` | `{"status":"ok","lines":[{"start_ms","end_ms","text"}]}` veya `no_lyrics` / `offline` |

## Dikte (`dictation_engine`)
| Metod | Yol | Gövde → Yanıt |
|-------|-----|---------------|
| GET | `/api/settings` | `{"mode":"write\|choice","difficulty":"beginner\|intermediate\|advanced\|expert"}` |
| PUT | `/api/settings` | aynı alanlar (kısmi olabilir) → güncel ayarlar |
| POST | `/api/dictation/prepare` | `{"lines":[str], "difficulty":str}` → `{"lines":[{"words":[{"text","masked":bool,"options":[4 str]\|null}]}]}`; `options` yalnızca masked kelimeler için, doğru cevap rastgele konumda |

## Flashcard / deste (`flashcard_service`)
| Metod | Yol | Gövde → Yanıt |
|-------|-----|---------------|
| GET | `/api/decks` | `[{"id","name","kind","card_count","due_count"}]` |
| POST | `/api/decks` | `{"name"}` → deste; `409` ad tekrarı |
| PATCH | `/api/decks/{id}` | `{"name"}` → deste; `409` |
| DELETE | `/api/decks/{id}` | kartlarla birlikte siler → `{"status":"ok"}` |
| GET | `/api/decks/{id}/cards` | `[{"id","word","sentence","meaning","created_at","box","due_at"}]` |
| POST | `/api/decks/{id}/cards` | `{"word","sentence","meaning"}` → kart; `409 duplicate` |
| PATCH | `/api/cards/{id}` | `{"word"?,"sentence"?,"meaning"?}` → kart |
| DELETE | `/api/cards/{id}` | `{"status":"ok"}` |
| POST | `/api/cards/capture` | `{"artist","title","word","sentence"}` → `{"deck":{...},"card":{...},"created_deck":bool}`; `409 duplicate` (mesaj: "Bu kelime zaten destede") |
| GET | `/api/decks/{id}/review` | due kartlar (`due_at ASC`); boşsa `[]` ("nothing to review" UI'da) |
| POST | `/api/cards/{id}/rate` | `{"rating":"again\|hard\|good"}` → güncel kart (`box`, `due_at`) |
