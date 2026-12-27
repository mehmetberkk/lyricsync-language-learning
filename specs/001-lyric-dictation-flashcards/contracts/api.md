# API Contract Summary (`http://localhost:8888`)

JSON, UTF-8. Beklenen medya/dış servis hataları HTTP 200 + `{"status": "<kod>", "message": "<TR metin>"}` ile döner; doğrulama/çakışma/eksik kaynak hataları 4xx + `{"detail": "..."}` döner. OAuth token'ları ve AI API anahtarları asla yanıtlarda açık döndürülmez.

Durum kodları: `ok`, `offline`, `no_device`, `nothing_playing`, `auth_expired`, `not_connected`, `no_lyrics`, `rate_limited` (`retry_after` sn), `control_forbidden`, `restricted`, `invalid_url`, `not_found`, `scope_missing`, `missing_client_id`.

## Statik & Sistem
| Metod | Yol | Açıklama |
|-------|-----|----------|
| GET | `/` | `static/index.html` (`127.0.0.1` isteklerini YouTube embed uyumu için `307` ile `localhost`'a yönlendirir) |
| GET | `/static/*` | Modüler JS (`static/js/*.js`), CSS ve ikonlar |
| GET | `/api/health` | `{"ok": true, "version": "2.0.0"}` |
| GET | `/api/languages` | Desteklenen 10 dil listesi (`en`, `es`, `fr`, `de`, `it`, `pt`, `tr`, `ja`, `ko`, `nl`) |

## Spotify Auth & Çalma Proxy (`spotify_client`)
| Metod | Yol | Gövde / Parametre | Yanıt |
|-------|-----|-------------------|-------|
| GET | `/api/auth/status` | — | `{"connected": bool, "has_client_id": bool}` |
| POST | `/api/auth/login` | — | PKCE başlatır, `webbrowser.open(url)` → `{"status":"ok","auth_url"}` veya `missing_client_id` |
| GET | `/callback` | `?code&state&error` | Token takası + "Spotify Bağlandı" HTML |
| POST | `/api/auth/logout` | — | Token'ları siler → `{"status":"ok"}` |
| GET | `/api/playback` | — | `{"status":"ok","is_playing","progress_ms","device_name","track":{...}}` veya hata durumu |
| POST | `/api/playback/pause` | — | `{"status":"ok"}` / `control_forbidden` / `no_device` |
| POST | `/api/playback/play` | `{"track_uri"?,"context_uri"?,"offset_uri"?,"position_ms"?,"device_id"?}` | 404'te boşta cihaz otomatik seçilir |
| POST | `/api/playback/play-search` | `{"artist","title","spotify_track_id"?,"position_ms"?}` | Şarkıyı Spotify'da bulup başlatır |
| POST | `/api/playback/seek` | `{"position_ms": int >= 0}` | `{"status":"ok"}` veya hata durumu |
| GET | `/api/spotify/devices` | — | `{"status":"ok","devices":[...]}` |
| GET | `/api/spotify/me` | — | Kullanıcı profili |

## Spotify Çalma Listesi Senkronu (`playlist_sync_service`)
| Metod | Yol | Açıklama |
|-------|-----|----------|
| GET | `/api/spotify/playlists` | Bağlantı durumu + kelime sayılarıyla yerel çalma listeleri |
| POST | `/api/spotify/playlists/sync?force=false` | Kullanıcının listelerini + Beğenilen Şarkılarını senkronlar, mevcut kartları eşleştirir |
| GET | `/api/spotify/playlists/{playlist_id}` | Liste ayrıntısı, parça başına kelime sayıları ve liste kartları |
| POST | `/api/spotify/playlists/{playlist_id}/words` | Listeye kelime kaydeder (`201`), diğer eşleşen listelere yansıtır |

## YouTube Arama, Çözümleme & Akıllı Eşleştirme (`youtube_service`)
| Metod | Yol | Parametre | Yanıt |
|-------|-----|-----------|-------|
| GET | `/api/youtube/search` | `?q&limit=12&duration_ms=0&prefer_studio=true` | Tekilleştirilmiş, stüdyo/senkron sıralı sonuçlar (`sync_tier`, `sync_label`, `duration_ms`) |
| GET | `/api/youtube/resolve` | `?url&artist=&title=&duration_ms=0` | Metadata + gerçek video süresi + LRC satırları + `lrc_duration_ms`, `duration_diff_ms`, `sync_warning` |
| GET | `/api/youtube/match` | `?artist&title&duration_ms=0&exclude=&limit=8` | Süreye en yakın, gömülebilirliği doğrulanmış stüdyo/audio videosu |
| GET | `/api/youtube/alternative` | `?artist&title&duration_ms=0&exclude=&limit=8` | Gömülemez video kurtarma için süre uyumlu alternatif |

## Şarkı Sözleri (`lrc_service`)
| Metod | Yol | Açıklama |
|-------|-----|----------|
| GET | `/api/lyrics?artist&title&duration_ms&fallback_search=false` | Önce yerel önbellek, sonra LRCLIB (`/api/get` → opsiyonel `/api/search`); `lines`, `synced_lrc`, `lrc_duration_ms` |
| GET | `/api/lyrics/search?q&artist=&title=&duration_ms=0` | LRCLIB serbest metin araması |
| POST | `/api/lyrics/parse` | `{"lrc": str, "duration_ms": int}` → boş bitiş işaretçilerini gözeten satır listesi |

## Ayarlar, Dikte, Sözlük & Çoklu AI Zenginleştirme
| Metod | Yol | Açıklama |
|-------|-----|----------|
| GET | `/api/settings` | Tüm ayarlar + AI sağlayıcı listesi (`ai_api_key` ve `gemini_api_key` boş maskelenir) |
| PUT | `/api/settings` | Kısmi güncelleme (oyun ayarları, `spotify_client_id`, `ai_provider`, `ai_api_key`, `ai_model`, `ai_base_url`, `ai_auto_image`, `ai_auto_text`, `clear_ai_key`) |
| POST | `/api/settings/test-ai` | Girilen/kayıtlı AI kimlik bilgilerini minimal istekle doğrular |
| POST | `/api/dictation/prepare` | `{"lines","difficulty","language","mode"}` → maskeli kelimeler + 4'lü şıklar + `total_gaps` |
| GET | `/api/dictionary?word&source_lang=en&target_lang=` | Önbellekli sözlük tanımı, telaffuz sesi ve çeviri |
| GET | `/api/enrichment/word?word&sentence=&artist=&title=&source_lang=en` | Yalnızca şarkı bağlamlı AI (veya zengin ücretsiz) anlam, detay ve örnek cümleler (görsel üretmez/değiştirmez) |
| GET | `/api/enrichment/images?q&limit=6` | Ücretsiz web görsel adayları (Openverse/Wikimedia/Wikipedia; otomatik AI görsel eklemez) |
| POST | `/api/enrichment/images/generate` | `{"word","prompt","meaning","sentence","variation"}` → yalnızca kullanıcı `AI Görsel Üret`'e bastığında popover'da AI görsel üretimi |
| GET | `/api/card-images/{filename}` | Yerel üretilen kart görselini güvenli yol kontrolüyle sunar |

## Alıştırmalar, Oyun Oturumları & Profil (`exercise_service`)
| Metod | Yol | Açıklama |
|-------|-----|----------|
| GET | `/api/exercises` | Dil/tür/favori/özel/arama filtreli alıştırma listesi + kişisel en iyi skor/not |
| GET | `/api/exercises/{id}` | Alıştırma ayrıntısı ve ayrıştırılmış LRC satırları |
| POST / PUT | `/api/exercises` / `/api/exercises/{id}` | Özel alıştırma kaydet / güncelle |
| POST / DELETE | `/api/exercises/{id}/favorite` / `/api/exercises/{id}` | Favori aç-kapa / sil |
| POST / GET | `/api/sessions` | Oyun oturumu kaydet (skor, doğruluk, not, seri) / geçmişi listele |
| GET | `/api/profile` | Seviye, XP, günlük seri, toplam istatistikler ve son oyunlar |

## Desteler, Kartlar, SRS Tekrar & Akıllı Quiz (`flashcard_service`, `quiz_service`)
| Metod | Yol | Açıklama |
|-------|-----|----------|
| GET / POST | `/api/decks` | Desteleri listele / manuel deste oluştur (`409` ad tekrarı) |
| PATCH / DELETE | `/api/decks/{id}` | Yeniden adlandır (`409` çakışma) / sil (kartlarla CASCADE) |
| GET / POST | `/api/decks/{id}/cards` | Deste kartlarını listele / manuel kart ekle (`409` yineleme) |
| PATCH / DELETE | `/api/cards/{id}` | Kartı güncelle / sil |
| POST | `/api/cards/{id}/enrich` | Kartı yalnızca şarkı bağlamlı metinle (anlam, detay, örnekler) zenginleştirir ve eşleşen liste kopyalarına yansıtır; görsel üretmez ve mevcut görseli değiştirmez |
| GET / POST | `/api/cards/{id}/images` / `/images/generate` | Kart görsel karusel adayları / bağlama özel AI görsel üretimi |
| GET | `/api/cards/saved-index` | Canlı şarkı sözü vurgusu için tüm kayıtlı kelimeler indeksi |
| POST | `/api/cards/capture` | Şarkıdan kelime yakala (`"Artist - Title"` destesi + Spotify liste yansıtma; `update_if_exists=true` ile mevcut kartı güncelle; aksi halde `409`) |
| GET | `/api/decks/{id}/review` | Vadesi gelen kartlar (`due_at ASC`) |
| POST | `/api/cards/{id}/rate` | `{"rating": "again\|hard\|good"}` → güncellenmiş `box` ve `due_at` |
| GET / POST | `/api/quiz/cards` / `/api/quiz/check` | Quiz kartları (deste veya tüm kartlar) / bulanık cevap kontrolü |
