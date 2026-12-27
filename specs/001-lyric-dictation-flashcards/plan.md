# Implementation Plan: LyricSync Studio

**Branch**: `001-lyric-dictation-flashcards` | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

## Summary

Tek süreçli, çapraz platform (Windows/macOS/Linux) yerel dil öğrenme masaüstü/web uygulaması. Kök `main.py` başlatıcısı `src/main.py` üzerinden FastAPI'yi (`uvicorn`) arka plan daemon thread'inde IPv4 `127.0.0.1:8888` + IPv6 `::1:8888` soketlerinde başlatır, ana thread'de `pywebview` penceresini `http://localhost:8888` adresinde açar (YouTube gömülü müzik videosu Referer uyumluluğu için `127.0.0.1` istekleri şeffaf olarak `localhost`'a yönlendirilir; `--web` ve `--no-browser` desteklenir). Medya oynatma YouTube IFrame Player API (0 backend polling, akıcı saat enterpolasyonu) ve Spotify Web API proxy (≤ 1/2 sn polling, RTT telafisi, 429 `Retry-After`) arasında soyutlanır. Tüm veri yerel `sqlite3` (`data/app.db`, ORM yok) ve `data/card_images/` içinde tutulur.

## Technical Context

**Language/Version**: Python 3.11+ (backend), Modular Vanilla ES6 JS / HTML5 / CSS3 (frontend, build adımı yok)  
**Primary Dependencies**: `fastapi`, `uvicorn`, `pywebview`, `httpx`, `pytest` (yalnızca hafif bağımlılıklar; `sqlite3`, `hashlib`, `secrets`, `webbrowser`, `unicodedata` stdlib)  
**Storage**: SQLite (`data/app.db`, 11 tablo, idempotent `CREATE TABLE IF NOT EXISTS` + hafif şema göçü) ve yerel AI görselleri (`data/card_images/`)  
**Testing**: `pytest` (`httpx.MockTransport` ile ağsız HTTP mock, `:memory:`/`tmp_path` DB, FastAPI `TestClient`, Node ile Python/JS `normalize()` parite testi ve DOM ID bütünlük testi)  
**Target Platform**: Windows 10/11 (çerçevesiz `pywebview` WebView2), macOS & Linux (yerel `pywebview` veya `--web`)  
**Project Type**: desktop-app (tek süreç: FastAPI thread + `pywebview` ana thread)  
**Performance Goals**: Satır vurgusu ±0.5 sn (SC-002); auto-pause/resume/seek/step ≤1 sn (SC-003); standart kart kaydı <2 sn (SC-004); `980px–1366px+` sıfır UI taşması (SC-006)  
**Constraints**: Spotify polling ≤ 1/2 sn + 429 `Retry-After`; YouTube IFrame 0 backend polling; LRCLIB/sözlük/AI önbellekli; OAuth token ve AI API anahtarları asla frontend'e sızmaz  
**Scale/Scope**: tek kullanıcı, tek cihaz, 6 görünümlü tek sayfa UI (Keşfet, Spotify Listelerim, Oyna, Stüdyo, Kartlar, Profil) + Kelime Popover + Kart Düzenleyici + Ayarlar modalları

## Constitution Check

*GATE: Constitution v2.1.0 ilkeleriyle tam uyumlu.*

| İlke | Durum | Not |
|------|-------|-----|
| I. Küçük, tek sorumluluklu modüller | ✅ | `db`, `spotify_client`, `playlist_sync_service`, `youtube_service`, `lrc_service`, `dictation_engine`, `dictionary_service`, `enrichment_service`, `flashcard_service`, `quiz_service`, `exercise_service`, `api`, `src/main.py` (+ kök `main.py` delegasyon shim'i). |
| II. Basitlik | ✅ | ORM/DI/factory ve frontend build zinciri yok; backend düz fonksiyon modülleri, frontend modüler Vanilla ES6 (`static/js/*.js`). |
| III. Rate-limit güvenli medya & dış API | ✅ | Spotify 2 sn polling + 50 ms RTT telafili enterpolasyon + 429 `Retry-After`; YouTube IFrame 0 backend polling + akıcı saat enterpolasyonu; LRCLIB, sözlük, AI metin ve AI görselleri yerel önbellekli. |
| IV. Dayanıklı hata yönetimi | ✅ | Normalize TR hata yanıtları (`offline`, `no_device`, `nothing_playing`, `auth_expired`, `not_connected`, `no_lyrics`, `rate_limited`, `control_forbidden`), gömülemez YouTube videosu otomatik/tek tıkla süre-uyumlu kurtarma, >8 sn süre uyuşmazlığı uyarısı, geçersiz/görsel desteklemeyen AI anahtarı uyarıları. |
| V. Local-first & güvenli auth | ✅ | Tüm 11 tablo `data/app.db`'de, görseller `data/card_images/`'de; PKCE (`http://127.0.0.1:8888/callback`), secret yok; OAuth token'ları ve AI API anahtarları loglanmaz ve `GET /api/settings` yanıtlarında boş maskelenir. |

**Anayasa istisnası (belgelendi)**: Spotify giriş sayfası `webbrowser.open` ile sistem tarayıcısında açılır (`/callback` yalnızca kodu yakalar ve token takası yapar).

**Complexity Tracking**: İhlal yok.

## Mimari Kararlar

1. **Çalıştırma modeli**: Kök `main.py`, `src/main.py:main()` fonksiyonunu çağırır (hem `python main.py` hem `python -m src.main` desteklenir). `src/main.py` `uvicorn.Server` ile `127.0.0.1` + `::1` port `8888`'i daemon thread'de açar, `/api/health` hazır olunca `pywebview` penceresini `"LyricSync Studio"` başlığıyla `http://localhost:8888` adresinde başlatır (`min_size=(980, 640)`). `GET /` üzerindeki `127.0.0.1` istekleri YouTube embed uyumluluğu için `307` ile `localhost`'a yönlendirilir.
2. **YouTube Arama, Ayrıştırma & Eşleştirme**: `youtube_service.py` yalnızca ana arama konteynerini yürür, `videoId` tekilleştirir, kanal adıyla ters `"Şarkı - Sanatçı"` başlıklarını düzeltir, stüdyo/audio/sözlü videoları kliplerin ve canlı/varyasyonların önüne sıralar. `match_track_video` (`/api/youtube/match`) ve `find_embeddable_alternative` (`/api/youtube/alternative`) hedef süreye (`duration_ms`) en yakın ve `check_embeddable` doğrulamalı videoyu seçer. 11 harfli normal arama kelimeleri (`starburster` vb.) JS'de video ID sanılmaz.
3. **LRC & Senkron Motoru**: `lrc_service.build_lines_from_lrc()` boş zaman damgalarını (`[01:45.00]`) enstrümantal ara/bitiş işaretçisi olarak kullanır; `resolve_youtube_video` eksik video süresini `fetch_video_duration_ms()` ile tamamlar ve video/LRC süre farkı `> 8000 ms` ise `sync_warning` üretir. Frontend'de `MediaController` (`player.js`) video değişiminde eski zaman korumasını (`ytLoadingVideo`), kısa seek/tekrar korumasını (`ytPendingSeek`), YouTube saat enterpolasyonunu ve Spotify RTT/2 telafisini uygular. `GameEngine` (`game.js`) parça bazlı `localStorage` kalıcılı canlı `lyricsOffsetMs` kaydırması ve tek tıkla "Bu Satıra Eşitle" sunar; satır vurgusu yalnızca `#lyrics-stage` içinde kayar.
4. **Dikte & Puanlama**: `dictation_engine.py` Unicode NFKD aksan katlamalı `normalize(text, strip_accents=True)` uygular (Python/JS ortak vektörleriyle `test_frontend_integrity.py` tarafından doğrulanır). 1 harfli kelimeler yalnızca `ratio < 1.0` iken dışlanır; `expert` (`1.0`) tüm harfli kelimeleri maskeler. `compute_score()` 0 denemeli oturumlara `accuracy=0.0`, `grade="D"` verir (`S` verilmez).
5. **Çoklu AI Sağlayıcı & Satır İçi Popover Zenginleştirme**: `enrichment_service.py` API anahtarı önekinden (`AIza`/`AQ.` → Gemini, `sk-ant-` → Anthropic, `sk-or-` → OpenRouter, `gsk_` → Groq, `xai-` → xAI, `sk-` → OpenAI) veya açık seçimden (DeepSeek, Mistral, Custom/Ollama) sağlayıcıyı çözümler. Gemini flash thinking modellerinde `thinkingConfig: {"thinkingBudget": 0}` ve düşünme-dışı parça seçimi kullanılır. `WordPopover` (`dictionary.js`) üzerinden doğrudan `GET /api/enrichment/word` (AI ile Detaylandır), `POST /api/enrichment/images/generate` (AI Görsel Üret), görsel karuseli (`‹ / ›`) ve `update_if_exists=true` ile mevcut kartı yerinde güncelleme çalışır.
6. **5 Kutulu SRS & Akıllı Quiz**: `flashcard_service.py` `INTERVALS_DAYS = [1, 3, 7, 14, 30]` kullanır: `Again` → `box=0`, `+10 dk`; `Hard` → `box` sabit, `+INTERVALS_DAYS[0]` (`+1 gün`); `Good` → `box=min(box+1, 4)`, `+INTERVALS_DAYS[box]` (`3/7/14/30 gün`). `quiz_service.py` çok anlamlı/parantezli cevaplarda bulanık eşleşme (`exact`/`close`/`wrong`) yapar.
7. **Spotify Çalma Listesi Senkronu**: Scope'lar `user-read-playback-state user-modify-playback-state playlist-read-private playlist-read-collaborative user-library-read`. `playlist_sync_service.py` kullanıcının listelerini ve Beğenilen Şarkılarını senkronlar, şarkıdan yakalanan kelimeleri o şarkıyı içeren tüm liste destelerine yansıtır.

## Project Structure

### Documentation (this feature)

```text
specs/001-lyric-dictation-flashcards/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   └── api.md
├── checklists/
│   └── requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
main.py                           # Kök başlatıcı shim -> src.main.main()
requirements.txt                  # fastapi, uvicorn, pywebview, httpx, pytest
pytest.ini
src/
├── __init__.py
├── db.py
├── spotify_client.py
├── playlist_sync_service.py
├── youtube_service.py
├── lrc_service.py
├── dictation_engine.py
├── dictionary_service.py
├── enrichment_service.py
├── flashcard_service.py
├── quiz_service.py
├── exercise_service.py
├── api.py
└── main.py
static/
├── index.html
├── tokens.css
├── style.css
├── icon.png / icon.ico
└── js/
    ├── api.js
    ├── player.js
    ├── dictionary.js
    ├── card_editor.js
    ├── game.js
    ├── library.js
    ├── editor.js
    ├── flashcards.js
    ├── playlists.js
    └── app.js
data/                             # app.db, app.log, card_images/ (git dışı)
tests/
├── conftest.py
├── test_db.py
├── test_spotify_client.py
├── test_playlist_sync.py
├── test_lrc_service.py
├── test_dictation_engine.py
├── test_youtube_dictionary_exercise.py
├── test_enrichment.py
├── test_flashcard_service.py
├── test_quiz_service.py
├── test_api_and_main.py
└── test_frontend_integrity.py
```

## Frontend Planı

- Koyu stüdyo teması (`tokens.css` + `style.css`), 6 görünüm (Keşfet, Spotify Listelerim, Oyna, Stüdyo, Kartlar, Profil), sıfır build adımı, modüler ES6 (`static/js/*.js`).
- **Kısayollar**:
  - **Oyna**: `Space` Oynat/Duraklat; `←`/`→` Önceki/sonraki satır; `Backspace` Satır tekrarla (önceki satır sonundan lead-in, `>= 0` kırpılmış); `Tab` Kelime atla; `1–4` Choice şıkları; `Alt+←/→` Senkron ±0.25 sn; `Ctrl+S` Aktif kelimeyi yakala; Popover açıkken `Enter`/`Ctrl+S` Kaydet, `Esc` Kapat.
  - **Kart Listesi**: `R` Tekrara başla; `Q` Quiz; `↑`/`↓` (veya `J`/`K`) Kart seç; `Enter` Seçili kartı düzenle; `D` Telaffuzu dinle; `N` Yeni kart alanına odaklan; `←`/`→` Önceki/sonraki deste; `Esc` Seçimi temizle.
  - **Kart Tekrarı (SRS)**: `Space`/`Enter` Cevabı göster (`Space` ön/arka çevir); `1`/`←` Tekrar, `2`/`↓` Zor, `3`/`→` İyi (Numpad destekli, çift tıklama korumalı); `D` Telaffuzu dinle; `Tab` Kartı oturum sonuna bırak; `E` Kartı düzenle; `Esc` (veya bitişte `Enter`) Kart listesine dön.
  - **Kart Quiz & Düzenleyici**: 4 şıkta `1–4`, `H`/`Alt+H` İpucu, `D`/`Alt+D` Dinle, `Tab`/`Alt+A` Bilmiyorum, `Enter`/`Space` Sonraki, `E` Eş anlamlıyı doğru say, özet ekranında `R` Yeni quiz / `M` Yanlışlarla tekrar, `Esc` Çık; Kart Düzenleyici modalında `Ctrl+S` Kaydet, `←`/`→` Görsel seç, `Esc` Kapat; `F11` Tam ekran.
- **Responsive Düzen**: `980px` minimum masaüstü penceresinden `1366px+` geniş ekranlara kadar sıfır yatay taşma; YouTube arama kartlarında 3 eşit sütunlu `Spotify / YouTube / Stüdyo` butonları; Seç (1–4) şıkları `1366×860` ekranda kaydırmasız görünür.

## Test Stratejisi

| Test Dosyası | Kapsam |
|--------------|--------|
| `test_db.py` | 11 tablo idempotent şema, CRUD, CASCADE silme, UNIQUE/CHECK kısıtları |
| `test_spotify_client.py` | PKCE, token takası/yenileme, 429 `Retry-After`, 403 `Restriction violated` vs `control_forbidden`, 404 otomatik cihaz seçimi, `play_by_search` |
| `test_playlist_sync.py` | Çalma listesi/Beğenilen Şarkılar senkronu, geriye dönük ve canlı kelime yansıtma |
| `test_lrc_service.py` | LRC ayrıştırma/biçimlendirme, boş bitiş işaretçileri, noktalama/ters meta eşleştirme, LRCLIB önbellek & 24 sa TTL |
| `test_dictation_engine.py` | Unicode `normalize()` vektörleri, oranlar, 1 harfli kuralı (Expert dahil), çeldiriciler, skor/not (0 deneme → `0%`/`D`) |
| `test_youtube_dictionary_exercise.py` | YouTube ID/başlık/ters başlık ayrıştırma, stüdyo sıralama & `match_track_video`, süre uyuşmazlığı uyarısı, gömülebilirlik kurtarma, sözlük önbelleği, alıştırma & seri |
| `test_enrichment.py` | Ücretsiz zenginleştirme, çoklu AI sağlayıcı (Gemini/OpenAI/Anthropic/Groq/Ollama), Gemini `thinkingConfig` & `AQ.` algılama, token tasarrufu, popover inline AI görsel üretimi ve `update_if_exists` |
| `test_flashcard_service.py` | Otomatik şarkı/manuel deste, yineleme engeli, 5 kutulu SRS sıralaması |
| `test_quiz_service.py` | Bulanık anlam/kelime değerlendirme, 4 şıklı quiz |
| `test_api_and_main.py` | Tüm FastAPI uçları, token/anahtar sızıntısı koruması, `src/main.py` sunucu başlatma/port çakışması/platform krom testi |
| `test_frontend_integrity.py` | Statik varlıklar, HTML/JS DOM ID bütünlüğü, kelime havuzu tekilliği, Node ile Python/JS `normalize()` paritesi |
