# Implementation Plan: Lyric Dictation & Song Flashcards

**Branch**: `001-lyric-dictation-flashcards` | **Date**: 2026-12-17 | **Spec**: [spec.md](spec.md)

## Summary

Tek süreçli Windows masaüstü uygulaması. `main.py` FastAPI'yi (uvicorn) arka plan thread'inde `http://127.0.0.1:8888` üzerinde başlatır, ana thread'de `pywebview` penceresini aynı adrese açar. Spotify çalma durumu 2 sn'de bir çekilir, aradaki süre istemcide enterpole edilir. Dikte mantığı (maskeleme, çeldirici, karşılaştırma) saf Python'dadır; veri yerel `sqlite3` dosyasındadır (ORM yok).

## Technical Context

**Language/Version**: Python 3.11+ (backend), Vanilla JS/HTML/CSS (frontend, build adımı yok)
**Primary Dependencies**: `fastapi`, `uvicorn`, `pywebview`, `httpx`, `pytest` (başka bağımlılık yok; `webbrowser`, `sqlite3`, `hashlib`, `secrets` stdlib)
**Storage**: SQLite (`data/app.db`, stdlib `sqlite3`, idempotent `CREATE TABLE IF NOT EXISTS`)
**Testing**: `pytest`; `httpx.MockTransport` ile HTTP mock; DB testleri `:memory:` / `tmp_path`
**Target Platform**: Windows 10/11 (pywebview, WebView2)
**Project Type**: desktop-app (tek süreç: FastAPI thread + pywebview ana thread)
**Performance Goals**: Satır vurgusu ±0.5 sn (SC-002); pause/resume/seek ≤1 sn (SC-003); kart kaydı <2 sn (SC-004)
**Constraints**: Spotify polling ≤ 1/2 sn; 429'da `Retry-After`; önbellekli şarkılar çevrimdışı çalışır; token frontend'e verilmez
**Scale/Scope**: tek kullanıcı, tek cihaz, tek sayfa UI (Dikte, Desteler, Tekrar görünümleri)

## Constitution Check

*GATE: Phase 0 öncesi geçti; Phase 1 sonrası yeniden doğrulandı.*

| İlke | Durum | Not |
|------|-------|-----|
| I. Küçük, tek sorumluluklu modüller | ✅ | `db`, `spotify_client`, `lrc_service`, `dictation_engine`, `flashcard_service`, `api`, `main`; her biri tek sorumluluk. `main.py` yalnızca başlatır; FastAPI app ve route'lar `api.py`'dedir (anayasadaki "main.py: FastAPI app ve pywebview" ifadesinden küçük, belgelenmiş sapma: app nesnesi `api.py`'de, `main.py` onu çalıştırır). |
| II. Basitlik | ✅ | Repository/DI/factory yok; modüller düz fonksiyonlar. |
| III. Rate-limit güvenli Spotify | ✅ | İstemci 2 sn'de bir poll eder; backend 429 `Retry-After` süresini saklar, süre dolana kadar Spotify'a gitmeden `rate_limited` + `retry_after` döner. Vurgu istemcide 50 ms `setInterval` ile enterpole edilir, her poll'da yeniden senkronlanır. |
| IV. Dayanıklı hata yönetimi | ✅ | Backend hataları `{"status": "<kod>", "message": "<TR metin>"}` olarak normalize eder (`offline`, `no_device`, `nothing_playing`, `auth_expired`, `no_lyrics`, `rate_limited`, `control_forbidden`). Ham stack trace yok; UI koşul düzelince otomatik toparlanır. |
| V. Local-first & güvenli auth | ✅ | PKCE, redirect `http://127.0.0.1:8888/callback`, client secret yok; token yalnızca `oauth_tokens` tablosunda, loglanmaz, frontend'e yalnızca `connected: bool`. Dış servisler: Spotify Web API + LRCLIB. |

**Anayasa istisnası (belgelendi)**: Spotify giriş sayfası `webbrowser.open` ile **sistem tarayıcısında** açılır (anayasa: "PKCE callback gerektiriyorsa", spec'te kabul edildi). Sebep: giriş sayfası gömülü webview'de sosyal giriş/passkey'leri desteklemez ve kullanıcının oturumu sistem tarayıcısındadır. Uygulama arayüzü asla harici tarayıcıda açılmaz; `/callback` yalnızca kodu yakalar, token takasını yapar ve "Uygulamaya dönebilirsiniz" sayfası gösterir.

**Complexity Tracking**: İhlal yok.

## Mimari Kararlar

1. **Çalıştırma modeli**: `main.py` → `uvicorn.Server(Config(app, host="127.0.0.1", port=8888))` daemon thread'de; `/api/health` hazır olana dek beklenir; `webview.create_window("LyricSync Trainer", "http://127.0.0.1:8888")` + `webview.start()` ana thread'de. Pencere kapanınca `server.should_exit = True`. Port meşgulse anlaşılır hata ve çıkış.
2. **Dikte sorumluluk dağılımı**: Maskeleme ve çeldirici üretimi backend'de (`dictation_engine`, `POST /api/dictation/prepare`). Harf harf giriş, satır sonu tespiti ve pause/resume tetiği frontend'de (gecikmesiz). Frontend `normalize()` kuralı (küçük harf, yalnızca `[a-z0-9]`) `dictation_engine.normalize()` ile birebir aynıdır; aynı vektörlerle (`don't`/`Dont`/`DON'T`) doğrulanır.
3. **Auto-pause**: İstemci konumu aktif satırın `end_ms`'ine ulaştığında boşluk tamamlanmamışsa `POST /api/playback/pause` çağırır ve `pausedByApp=true` tutar; son boşluk tamamlanınca/Skip Word ile `pausedByApp` ise `POST /api/playback/play`. Kullanıcı kendisi durdurduysa otomatik devam yok. Pause/play 403 → `control_forbidden` mesajı, auto-pause devre dışı.
4. **Satır bitişi**: satır `end_ms` = sonraki satırın `start_ms`'i (son satır için `duration_ms`). Kelimesiz/yalnız rakam-noktalama satırları dikteden atlanır.
5. **Tekrar aralığı** (`flashcard_service`): kutu `box` 0–4, aralıklar `[1, 3, 7, 14, 30]` gün. `Again` → box=0, due=+10 dk. `Hard` → box aynı, due=+1 gün. `Good` → box=min(box+1,4), due=+`aralık[box]` gün (≥3 gün). Böylece Again < Hard < Good. Due: `due_at <= now`, sıralama `due_at ASC`.
6. **Kart yakalama**: `POST /api/cards/capture {artist, title, word, sentence}` → `"Sanatçı - Şarkı Adı"` destesi yoksa oluşturulur (`kind='song'`); aynı kelime → `409 duplicate`.
7. **Lyrics önbelleği**: anahtar `(artist, title, duration_s)`; bulunamadı sonucu `found=0` olarak yazılır, 24 saat sonra yeniden denenir. Her zaman önce önbellek okunur (çevrimdışı çalışır).
8. **Spotify scope'ları**: `user-read-playback-state user-modify-playback-state`.

## Project Structure

### Documentation (this feature)

```text
specs/001-lyric-dictation-flashcards/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   └── api.md
└── tasks.md             # /speckit-tasks çıktısı
```

### Source Code (repository root)

```text
main.py                  # uvicorn thread + pywebview penceresi
requirements.txt         # fastapi, uvicorn, pywebview, httpx, pytest
src/
├── __init__.py
├── db.py
├── spotify_client.py
├── lrc_service.py
├── dictation_engine.py
├── flashcard_service.py
└── api.py
static/
├── index.html
├── style.css
└── app.js
data/                    # app.db (git'e eklenmez)
tests/
├── test_db.py
├── test_lrc_parser.py
├── test_lrc_service.py
├── test_spotify_client.py
├── test_dictation_engine.py
└── test_flashcard_service.py
```

**Structure Decision**: Tek proje, düz `src/` paketi; katman yok, `api.py` servis fonksiyonlarını doğrudan çağırır.

## Frontend Planı

- Koyu tema, tek sayfa, 3 görünüm (Dikte / Desteler / Tekrar), build yok.
- **Polling**: `setInterval(poll, 2000)`; yanıt `progress_ms`, `is_playing`, `track` → `anchor = {progress_ms, t: performance.now()}`. Konum = `anchor.progress_ms + (now - anchor.t)` yalnızca `is_playing` iken; 50 ms `setInterval` ile satır indeksi (ikili arama) güncellenir. Her poll'da yeniden senkron. `rate_limited` → `retry_after` kadar ertele.
- **Kısayollar**: `Backspace` → satır başına seek (−400 ms); `Tab`/`ArrowRight` → kelime atla; `1–4` → Choice seçeneği; `Ctrl+S` → `preventDefault` + aktif kelimeyi yakala; harfler Write modunda. Kelimeye tıklama da kart yakalar.
- **Durum çubuğu**: backend `message` alanını gösterir.

## Test Stratejisi

| Modül | Tür | Kapsam |
|-------|-----|--------|
| `dictation_engine` | birim | oranlar %10/25/50/100, ≥1 kelime kuralı, 1 harfliler dışlanır, 3 benzersiz çeldirici ve doğru cevaba eşit değil, havuz yedeği, normalize vektörleri |
| `lrc_service` parser | birim | `[mm:ss.xx]`/`.xxx`, çoklu zaman damgası, meta/boş satırlar, sıralama, zamana göre satır bulma |
| `lrc_service` HTTP | httpx mock | 200, 404 → no_lyrics, ağ hatası → offline, önbellek isabetinde ağ çağrısı yok |
| `spotify_client` | httpx mock | PKCE verifier/challenge, token takası, süresi dolan token yenileme, 204 → nothing_playing, 429 `Retry-After`, 403 → control_forbidden |
| `flashcard_service` | birim (`:memory:`) | otomatik deste adı, yineleme engeli, deste adı benzersizliği, Again<Hard<Good, due sıralaması |
| `db` | birim | şema idempotent, CRUD, deste silinince kartlar silinir (`ON DELETE CASCADE`) |

Anayasa IV mesajları `quickstart.md` içindeki elle doğrulama listesinde yer alır.
