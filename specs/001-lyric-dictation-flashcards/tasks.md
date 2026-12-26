# Tasks: Lyric Dictation & Song Flashcards

**Input**: `specs/001-lyric-dictation-flashcards/` — plan.md, spec.md, data-model.md, contracts/api.md, research.md
**Tests**: İstendi (pytest; HTTP için `httpx.MockTransport`, DB için `:memory:`/`tmp_path`, API için FastAPI `TestClient`).
**Kural**: Her görev en fazla 1–2 dosyaya dokunur (genelde modül + test dosyası). Görevler sırayla uygulanır; `[P]` yalnızca farklı dosyalar ve tamamlanmamış bağımlılık yoksa.
**Etiketler**: `[US1]` Spotify + senkron lyrics · `[US2]` Dikte · `[US3]` Flashcard yakalama · `[US4]` Manuel deste + tekrar (spec.md).
**Not (sapma)**: Kullanıcı isteği doğrultusunda başlatıcı `src/main.py`'dedir (plan.md kök `main.py` diyordu); `python -m src.main` ile çalışır. plan.md T031a'da güncellenir.

Hata sözleşmesi (tüm modüller): `{"status": "<kod>", "message": "<TR metin>"}`; kodlar `offline`, `no_device`, `nothing_playing`, `auth_expired`, `no_lyrics`, `rate_limited` (+`retry_after`), `control_forbidden` (plan.md, Anayasa IV).

---

## Faz 1: Temel Altyapı

**Amaç**: İskelet, bağımlılıklar, SQLite şeması ve CRUD.

- [ ] T001 Proje iskeletini oluştur: `src/__init__.py` (boş) ve `.gitignore` (`data/`, `__pycache__/`, `.pytest_cache/`, `.venv/`)
- [ ] T002 `requirements.txt` (fastapi, uvicorn, pywebview, httpx, pytest) ve `pytest.ini` (`testpaths = tests`, `pythonpath = .`) oluştur
- [ ] T003 `src/db.py`: `connect()` (`check_same_thread=False`, modül kilidi, her bağlantıda `PRAGMA foreign_keys=ON`, `DB_PATH` değiştirilebilir/`:memory:` desteği) ve idempotent `init()` ile 5 tabloyu `CREATE TABLE IF NOT EXISTS` ile kur; kısıtlar için bkz. data-model.md `oauth_tokens.id`, `lyrics_cache` PK, `decks.name`, `decks.kind`, `cards.deck_id`, `cards.word_norm`, `cards.box`, `cards.due_at`, UNIQUE(`cards.deck_id`, `cards.word_norm`), `settings.key`. `tests/test_db.py`: `init()` iki kez çağrılınca hata yok, tablolar var, CHECK/UNIQUE ihlalleri `sqlite3.IntegrityError`
- [ ] T004 `src/db.py`: `oauth_tokens` (tek satır `id=1`; `save_tokens/get_tokens/clear_tokens`), `settings` (`get_setting/set_setting`, varsayılan `mode=write`, `difficulty=beginner`; bkz. data-model.md `settings.key`/`settings.value`) ve `lyrics_cache` (`get_lyrics/put_lyrics`, `found=0` kaydı; bkz. data-model.md `lyrics_cache.found`, `lyrics_cache.fetched_at`) CRUD'unu ekle; `tests/test_db.py`'ye bu fonksiyonların round-trip testlerini ekle (token ikinci kez kaydedilince upsert)
- [ ] T005 `src/db.py`: `decks` ve `cards` CRUD'u (`create_deck/list_decks/rename_deck/delete_deck`, `create_card/list_cards/update_card/delete_card`, `get_due_cards` `due_at ASC`; bkz. data-model.md `decks.name` NOCASE benzersizlik, `cards.word_norm`, `cards.box`, `cards.due_at`) ekle; `tests/test_db.py`'ye testler: `ON DELETE CASCADE` (deste silinince kartlar gider), ad tekrarı (büyük/küçük harf duyarsız) → `IntegrityError`, (deste, `word_norm`) tekrarı → `IntegrityError`
- [ ] T006 **Faz 1 doğrulaması**: `pytest tests/test_db.py -v` çalıştır; tüm testler geçmeli. Başarısız olanı düzeltmeden Faz 2'ye geçme.

**Checkpoint**: DB katmanı bağımsız olarak test edilmiş durumda.

---

## Faz 2: Spotify & LRC Servisleri

**Amaç**: US1 için Spotify bağlantısı/çalma durumu ve zaman damgalı lyrics.

### Spotify istemcisi — `src/spotify_client.py`

- [ ] T007 [US1] `src/spotify_client.py`: PKCE yardımcıları (`make_verifier/make_challenge` S256, `secrets`), `build_auth_url(client_id)` (redirect `http://127.0.0.1:8888/callback`, scope `user-read-playback-state user-modify-playback-state`, `state`; verifier/state bellekte), `exchange_code(code, state, client)` (`httpx.Client` enjekte edilebilir; sonucu `db.save_tokens`). `tests/test_spotify_client.py`: RFC 7636 challenge vektörü, auth URL parametreleri, `state` uyuşmazlığı reddi, `MockTransport` ile token takası ve DB'ye yazım
- [ ] T008 [US1] `src/spotify_client.py`: `get_valid_token()` (süresi dolmak üzereyse `refresh_token` ile yenile ve kaydet; yenileme 400/invalid_grant → tokenları sil, `auth_expired`), `is_connected()`, `disconnect()`. `tests/test_spotify_client.py`: süresi dolan token yenilenir, taze token için ağ çağrısı yok, geçersiz refresh → `auth_expired`
- [ ] T009 [US1] `src/spotify_client.py`: ortak `_request()` sarmalayıcı: 429 → `Retry-After` süresini modül durumunda sakla, süre dolana kadar Spotify'a istek atmadan `{"status":"rate_limited","retry_after":n,"message":...}` dön; ağ hatası → `offline`; 401 → bir kez yenile, olmazsa `auth_expired`. `tests/test_spotify_client.py`: 429 sonrası ikinci çağrıda ağ isteği yok, süre dolunca tekrar istek, `httpx.ConnectError` → `offline` (zamanı enjekte edilebilir saat ile test et)
- [ ] T010 [US1] `src/spotify_client.py`: `get_playback()` (`GET /v1/me/player`; 204 → `nothing_playing`, cihaz yok → `no_device`; başarıda `{status, is_playing, progress_ms, track{id,title,artist,duration_ms}}`), `pause()`, `play()`, `seek(position_ms)` (`PUT /me/player/pause|play|seek?position_ms=`; 403 → `control_forbidden`, 404 → `no_device`). `tests/test_spotify_client.py`: 200/204/403/404 yanıtları için sözleşme biçimleri (contracts/api.md "Playback proxy")

### LRC servisi — `src/lrc_service.py`

- [ ] T011 [P] [US1] `src/lrc_service.py`: `parse_lrc(text)` → `[{start_ms, text}]` (`[mm:ss.xx]`/`.xxx`, tek satırda çoklu zaman damgası, `[ar:]`-türü meta ve boş satırların atılması, `start_ms`'e göre sıralama). `tests/test_lrc_parser.py`: yukarıdaki tüm durumlar
- [ ] T012 [US1] `src/lrc_service.py`: `build_lines(parsed, duration_ms)` (`end_ms` = sonraki satırın `start_ms`, son satır için `duration_ms`) ve `find_line_index(lines, position_ms)` (ikili arama; ilk satırdan önce → -1). `tests/test_lrc_parser.py`: sınır değerleri, tek satır, `duration_ms` ile son satır
- [ ] T013 [US1] `src/lrc_service.py`: `get_lyrics(artist, title, duration_ms, client)`: önce `db.get_lyrics` (anahtar normalize `(artist, title, duration_s)`; `found=0` kaydı 24 saatten eskiyse yeniden dene), yoksa LRCLIB `GET https://lrclib.net/api/get?artist_name&track_name&duration` → `syncedLyrics`; 200 → önbelleğe yaz + satırlar, 404/boş → `found=0` yaz + `no_lyrics`, ağ hatası → `offline` (önbellek varsa her zaman onu kullan). `tests/test_lrc_service.py`: 200, 404 → `no_lyrics`, ağ hatası → `offline`, önbellek isabetinde ağ çağrısı yok (sayaçlı `MockTransport`), `found=0` için 24 sa kuralı

- [ ] T014 **Faz 2 doğrulaması**: `pytest tests/test_spotify_client.py tests/test_lrc_parser.py tests/test_lrc_service.py -v` çalıştır (artı regresyon için `pytest tests/test_db.py`); hepsi geçmeli.

**Checkpoint**: Spotify ve lyrics servisleri HTTP olmadan, mock'larla doğrulandı.

---

## Faz 3: İş Mantığı

**Amaç**: US2 dikte motoru ve US3/US4 flashcard servisi (saf Python).

### `src/dictation_engine.py`

- [ ] T015 [US2] `src/dictation_engine.py`: `normalize(s)` (küçük harf, yalnızca `[a-z0-9]`) ve `tokenize(line)` (kelime listesi; yalnız rakam/noktalama satırları ve kelimesiz satırlar "atlanır" olarak işaretlenir). `tests/test_dictation_engine.py`: ortak normalize vektörleri — `don't`/`Dont`/`DON'T`/`dont` → `dont`; `Hello,` → `hello`; `""`, `"!!!"` → `""`; `rock'n'roll`, `1990s`; frontend `normalize()` (T036) aynı tabloyu kullanacak, vektör listesini testte `NORMALIZE_VECTORS` sabiti olarak tut
- [ ] T016 [US2] `src/dictation_engine.py`: `DIFFICULTY_RATIOS` (beginner .10, intermediate .25, advanced .50, expert 1.0) ve `pick_masked(words, ratio, rng)` — satır başına `n = max(1, round(oran × uygun kelime))`, rastgele seçim (enjekte edilebilir `random.Random`), 1 harfliler uygun kelime varken dışlanır, yalnız 1 harfliler varsa dahil. `tests/test_dictation_engine.py`: oranlar %10/25/50/100, ≥1 kelime kuralı, 1 harfli dışlama ve yedeği, sabit tohumla tekrarlanabilirlik
- [ ] T017 [US2] `src/dictation_engine.py`: `ENGLISH_POOL` (~200 yaygın İngilizce kelime) ve `make_options(answer, song_words, rng)` → 4 benzersiz şık (1 doğru + 3 çeldirici; çeldirici ≠ doğru cevap (normalize edilmiş), 2+ harf, önce şarkıdaki diğer benzersiz kelimeler, yetmezse havuz), doğru cevap rastgele konumda. `tests/test_dictation_engine.py`: 3 benzersiz çeldirici, doğru cevaba eşit çeldirici yok, havuz yedeği (şarkıda <3 kelime), doğru cevap konumunun dağılımı (çok denemede ≥2 farklı indeks)
- [ ] T018 [US2] `src/dictation_engine.py`: `prepare(lines, difficulty, rng=None)` → contracts/api.md `POST /api/dictation/prepare` biçimi (`{"lines":[{"words":[{"text","masked","options"|null}]}]}`; `options` yalnızca masked kelimeler için; atlanan satırlarda masked yok). `tests/test_dictation_engine.py`: çıktı şeması, masked olmayanlarda `options is None`, tüm satırların bir kez işlenmesi, bilinmeyen `difficulty` → `ValueError`

### `src/flashcard_service.py`

- [ ] T019 [US3] `src/flashcard_service.py`: `song_deck_name(artist, title)` (`"Sanatçı - Şarkı Adı"`, trim) ve `capture(artist, title, word, sentence)` → `{"deck","card","created_deck"}`; deste yoksa `kind='song'` ile oluştur, `word_norm = dictation_engine.normalize(word)`; aynı kelime → `DuplicateCard` ("Bu kelime zaten destede"); boş kelime reddi (bkz. data-model.md `cards.word`, `cards.word_norm`, `decks.kind`). `tests/test_flashcard_service.py` (`:memory:`): otomatik deste adı, ikinci capture aynı desteyi kullanır (`created_deck=False`), yineleme engeli (`Dont` vs `don't`), `created_at` doldurulur
- [ ] T020 [US4] `src/flashcard_service.py`: manuel deste ve kart yönetimi — `create_deck(name)`, `rename_deck`, `delete_deck`, `list_decks()` (`card_count`, `due_count`), `add_card`, `update_card`, `delete_card`; ad trim + boş olamaz + büyük/küçük harf duyarsız benzersiz → `DuplicateDeck`; kart tekrarı → `DuplicateCard` (bkz. data-model.md `decks.name`, `cards.word`, `cards.meaning`). `tests/test_flashcard_service.py`: deste adı benzersizliği (`"Phrasal"` vs `"phrasal"`), yeniden adlandırma çakışması, silme kartları siler, `due_count` doğru
- [ ] T021 [US4] `src/flashcard_service.py`: 5 kutulu tekrar — `INTERVALS_DAYS=[1,3,7,14,30]`, `rate(card_id, rating, now)`: `again` → `box=0`, due `+10 dk`; `hard` → box aynı, due `+1 gün`; `good` → `box=min(box+1,4)`, due `+INTERVALS_DAYS[box]` gün (≥3 gün); `get_review_queue(deck_id, now)` yalnızca `due_at <= now`, `due_at ASC`; bkz. data-model.md `cards.box`, `cards.due_at`. `tests/test_flashcard_service.py`: Again < Hard < Good sıralaması, kutu üst sınırı 4, yeni kart hemen due, due sıralaması, hiç due yoksa `[]`, geçersiz rating → `ValueError` (saat enjekte edilebilir)

- [ ] T022 **Faz 3 doğrulaması**: `pytest tests/test_dictation_engine.py tests/test_flashcard_service.py -v` çalıştır, ardından tüm paket regresyonu `pytest -q` (Faz 1–3); hepsi geçmeli.

**Checkpoint**: Dikte ve flashcard mantığı API/UI olmadan bağımsız olarak doğrulandı.

---

## Faz 4: API ve Masaüstü Başlatıcı

**Amaç**: Tüm HTTP uçları (contracts/api.md) ve tek süreçli masaüstü başlatıcı.

### `src/api.py` (+ `tests/test_api.py`; her görevde `TestClient`, `tmp_path` DB, servisler gerektiğinde monkeypatch)

- [ ] T023 [US1] `src/api.py`: FastAPI `app`, `GET /api/health` → `{"ok":true}`, `GET /` → `static/index.html`, `/static` mount (klasör yoksa oluşturma hatası vermesin), `startup`'ta `db.init()`, ortak hata biçimi yardımcıları (`error(status, message)`; ham stack trace yok). `tests/test_api.py`: health, `/` 200 (geçici `index.html` ile), bilinmeyen yol 404 JSON
- [ ] T024 [US1] `src/api.py`: auth uçları — `GET /api/auth/status` (yalnızca `{"connected":bool}`, token asla dönmez), `POST /api/auth/login` (`webbrowser.open(url)`, `{"status":"ok"}`; `spotify_client_id` ayarı yoksa anlaşılır hata), `GET /callback?code&state` (takas + "Uygulamaya dönebilirsiniz" HTML), `POST /api/auth/logout`. `tests/test_api.py`: `webbrowser.open` monkeypatch, durum bağlı/bağlı değil, callback başarı ve hatalı `state`, yanıtlarda token sızıntısı yok
- [ ] T025 [US1] `src/api.py`: playback proxy — `GET /api/playback`, `POST /api/playback/pause`, `/play`, `/seek` (`{"position_ms":int}`, doğrulama 422→TR mesaj); `spotify_client` sonuçlarını olduğu gibi (normalize hata kodlarıyla) ilet. `tests/test_api.py`: `spotify_client` monkeypatch ile başarı, `nothing_playing`, `rate_limited`+`retry_after`, `control_forbidden`, geçersiz `position_ms`
- [ ] T026 [US1] `src/api.py`: `GET /api/lyrics?artist&title&duration_ms` → `lrc_service.get_lyrics` (`ok`/`no_lyrics`/`offline`; eksik parametre → 422). `tests/test_api.py`: `ok` şeması `lines[{start_ms,end_ms,text}]`, `no_lyrics`, `offline`
- [ ] T027 [US2] `src/api.py`: `GET/PUT /api/settings` (kısmi güncelleme; `mode ∈ {write, choice}`, `difficulty ∈ {beginner, intermediate, advanced, expert}`; geçersiz değer 422; kalıcılık; bkz. data-model.md `settings.key`/`settings.value`) ve `POST /api/dictation/prepare`. `tests/test_api.py`: varsayılanlar `write`/`beginner`, kısmi PUT, geçersiz değer, prepare şeması + `expert`'te tüm uygun kelimeler masked
- [ ] T028 [US4] `src/api.py`: deste ve kart CRUD — `GET/POST /api/decks`, `PATCH/DELETE /api/decks/{id}`, `GET/POST /api/decks/{id}/cards`, `PATCH/DELETE /api/cards/{id}`; ad/kart tekrarı → `409`, bulunamayan id → `404`. `tests/test_api.py`: CRUD akışı, 409 deste adı (büyük/küçük harf), 409 duplicate kart, silmede kartların gitmesi
- [ ] T029 [US3] `src/api.py`: `POST /api/cards/capture` (yanıt `{deck, card, created_deck}`; `409` + "Bu kelime zaten destede"), `GET /api/decks/{id}/review` (due kartlar, boşsa `[]`), `POST /api/cards/{id}/rate` (`again|hard|good`; geçersiz → 422). `tests/test_api.py`: ilk capture deste oluşturur, ikincisi aynı deste, yineleme 409, review sırası/boş liste, rate sonrası `box`/`due_at` değişimi

### `src/main.py` (+ `tests/test_main.py`)

- [ ] T030 `src/main.py`: `start_server()` — `uvicorn.Server(Config(app, host="127.0.0.1", port=8888))` daemon thread'de; `wait_until_ready(timeout)` `/api/health`'i yoklar; port meşgulse anlaşılır mesajla çıkış (`SystemExit(1)`); `stop_server(server)` → `should_exit=True`. `tests/test_main.py`: (boş portla) sunucu başlar ve health 200 döner, durdurulunca thread biter, meşgul portta `SystemExit`; `webview` import edilmeden test edilebilmeli
- [ ] T031 `src/main.py`: `main()` — sunucu hazır olunca `webview.create_window("LyricSync Trainer", "http://127.0.0.1:8888")` + `webview.start()` ana thread'de, pencere kapanınca `stop_server`; `if __name__ == "__main__"` ile `python -m src.main`. `tests/test_main.py`: `webview` monkeypatch ile `main()` akış sırası (sunucu → pencere → durdurma)
- [ ] T031a [P] `plan.md`'yi güncelle: kök `main.py` yerine `src/main.py` (Project Structure ve Mimari Karar 1) — tek dosya, `specs/001-lyric-dictation-flashcards/plan.md`

- [ ] T032 **Faz 4 doğrulaması**: `pytest tests/test_api.py tests/test_main.py -v` ve ardından tam regresyon `pytest -q` (Faz 1–4); hepsi geçmeli.

**Checkpoint**: Backend eksiksiz; `curl`/TestClient ile tüm sözleşme doğrulandı.

---

## Faz 5: Frontend ve Entegrasyon

**Amaç**: Tek sayfa Vanilla JS arayüzü (build yok): Dikte / Desteler / Tekrar. `static/app.js` bölümlere ayrılmış tek dosyadır; her görev bir bölüm ekler.

- [ ] T033 [US1] `static/index.html`: koyu tema iskeleti — üst durum çubuğu (`#status`), 3 sekme (Dikte/Desteler/Tekrar), Spotify bağlan/çıkış düğmesi, parça bilgisi (başlık, sanatçı, süre, konum), lyrics alanı, mod/zorluk seçicileri, ilerleme göstergesi (`tamamlanan/toplam`, `hata`), Repeat Line düğmesi, deste/tekrar panelleri; `style.css` ve `app.js` bağlantıları
- [ ] T034 [P] [US2] `static/style.css`: koyu tema, aktif satır vurgusu, boşluk/harf hücreleri, kırmızı shake/flash animasyonu (`.wrong`), elenen seçenek stili, deste/kart/tekrar kartı düzeni, durum çubuğu
- [ ] T035 [US1] `static/app.js` — çekirdek: `api()` fetch yardımcısı (hata gövdesini `#status`'a `message` olarak yaz), `setInterval(poll, 2000)` ile `/api/playback`, `anchor = {progress_ms, t: performance.now()}`, konum = `anchor.progress_ms + (now − anchor.t)` yalnızca `is_playing` iken, `rate_limited` → `retry_after` kadar ertele, hata durumlarında otomatik toparlanma, auth durumu/bağlan/çıkış düğmeleri, ayarların (mod/zorluk) yüklenmesi ve `PUT /api/settings`
- [ ] T036 [US1] `static/app.js` — lyrics: parça değişince `/api/lyrics` yükle (yalnızca güncel şarkının yanıtı kabul edilir), 50 ms `setInterval` ile ikili aramayla aktif satır indeksi, aktif satır vurgusu/kaydırma, `no_lyrics`/`offline` mesajları, manuel seek/pause sonrası yeniden hizalama. Ayrıca `normalize()` (küçük harf, yalnızca `[a-z0-9]`) ekle ve `tests/test_dictation_engine.py`'deki `NORMALIZE_VECTORS` ile aynı örnekleri `static/app.js` başında yorum olarak belgele
- [ ] T037 [US2] `static/app.js` — dikte + Write modu: şarkı yüklenince `POST /api/dictation/prepare`, masked kelimeleri boşluk hücreleri olarak çiz, aktif boşluk, harf harf giriş (`normalize` ile karşılaştır; yanlış harf → `.wrong` shake, imleç ilerlemez, çalma durmaz), kelime tamamlanınca açığa çıkar ve sonraki boşluğa geç, ilerleme/hata sayacı güncelle
- [ ] T038 [US2] `static/app.js` — Choice modu: aktif boşluk için 4 şık göster (`options`), tıklama ve `1–4` tuşları, yanlış şık kırmızı flaş + elenir, doğru şık kelimeyi açar ve sonraki boşluğa geçer, hata sayacı
- [ ] T039 [US2] `static/app.js` — auto-pause/resume: konum aktif satırın `end_ms`'ine ulaştığında tamamlanmamış boşluk varsa `POST /api/playback/pause` + `pausedByApp=true`; son boşluk tamamlanınca/Skip Word ile yalnızca `pausedByApp` ise `POST /api/playback/play`; kullanıcı kendisi durdurduysa otomatik devam yok; `control_forbidden` → mesaj göster ve auto-pause'u devre dışı bırak
- [ ] T040 [US2] `static/app.js` — Repeat Line ve kısayollar: `Backspace`/düğme → `POST /api/playback/seek` (satır başı −400 ms, çalmayı sürdür), `Tab`/`ArrowRight` → Skip Word (cevabı doldur, sonrakine geç, bekliyorsa devam), harfler yalnızca Write modunda yakalanır, giriş alanlarındayken kısayollar devre dışı
- [ ] T041 [US3] `static/app.js` — flashcard yakalama: görünen/yeni açılmış kelimeye tıklama ve `Ctrl+S` (`preventDefault`, aktif kelime) → `POST /api/cards/capture {artist,title,word,sentence}` (sentence = kaynak lyric satırı); çalmayı kesmeden "eklendi"/"Bu kelime zaten destede" (409) mesajı
- [ ] T042 [US4] `static/app.js` — Desteler görünümü: deste listesi (`card_count`, `due_count`), oluştur/yeniden adlandır/sil (silmede onay), 409 mesajı, kart listesi, manuel kart ekleme, anlam/kelime/cümle düzenleme ve silme
- [ ] T043 [US4] `static/app.js` — Tekrar görünümü: `GET /api/decks/{id}/review`, ön yüz (kelime + cümle), "Cevabı göster" ile anlam, Again/Hard/Good → `POST /api/cards/{id}/rate`, sıradaki kart; boş kuyrukta "nothing to review" mesajı
- [ ] T044 [P] Entegrasyon testi: `tests/test_api.py`'ye statik varlıkların sunulduğunu doğrulayan testler ekle (`GET /` içinde `app.js`/`style.css` referansları, `GET /static/app.js` ve `/static/style.css` 200) ve `index.html` içinde `app.js`'in kullandığı tüm element id'lerinin bulunduğunu kontrol eden basit bir test

- [ ] T045 **Faz 5 doğrulaması**: `pytest -q` (tüm testler: db, spotify_client, lrc_parser, lrc_service, dictation_engine, flashcard_service, api, main) geçmeli; ardından `python -m src.main` ile elle `quickstart.md` kontrol listesini yürüt (bağlan → lyrics → Write/Choice dikte → auto-pause/resume → capture → deste → tekrar; offline/no_device/nothing_playing/no_lyrics mesajları).

**Checkpoint**: Uçtan uca uygulama çalışır; JS kodu pytest ile yalnızca statik sunum düzeyinde, davranışı quickstart ile doğrulanır.

---

## Bağımlılıklar ve Sıra

- Faz 1 → Faz 2 → Faz 3 → Faz 4 → Faz 5 (her faz bir önceki fazın `pytest` doğrulamasının geçmesini bekler).
- Faz içi: T003→T004→T005; T007→T008→T009→T010; T011→T012→T013; T015→T016→T017→T018 (aynı dosya, sıralı); T019→T020→T021 (T019, T015'in `normalize`'ına bağlı); T023→T024…T029 (aynı dosya); T030→T031.
- `lrc_service` (T011–T013) `spotify_client`'tan (T007–T010) bağımsızdır; yalnız `db` (Faz 1) gerekir.
- `flashcard_service` (T019–T021) `dictation_engine` (T015) ve `db` (T005) gerektirir; `dictation_engine` T018'e kadar `flashcard_service`'ten bağımsızdır.
- `api.py` Faz 2–3 modüllerinin tümüne bağlıdır; `main.py` (T030) `api.app`'e bağlıdır.
- Frontend (T033–T043) çalışan backend sözleşmesine (Faz 4) bağlıdır.

## Paralel Fırsatlar

- T011 `[P]`: `lrc_service` parser, T007–T010 (`spotify_client`) ile farklı dosyalarda paralel yazılabilir.
- T015–T018 (dictation_engine) ve T011–T013 (lrc_service) birbirinden bağımsızdır (T018 hariç hiçbiri diğerini import etmez).
- T034 `[P]` (`style.css`) T033 sonrası `app.js` görevleriyle paralel; T044 `[P]` T043 ile paralel (farklı dosya).
- Aynı dosyaya dokunan görevler (`db.py`, `spotify_client.py`, `api.py`, `app.js`) paralel değildir.

## Uygulama Stratejisi

- **MVP (US1 + US2)**: Faz 1 → Faz 2 → T015–T018 → T023–T027, T030–T031 → T033–T040. Bu noktada bağlan, lyrics, dikte ve auto-pause çalışır.
- **Artımlı**: ardından US3 (T019, T029, T041), sonra US4 (T020–T021, T028, T042–T043).
- Her faz sonundaki `pytest` adımı (T006, T014, T022, T032, T045) geçmeden sonraki faza geçilmez; her görev sonrası commit önerilir.
