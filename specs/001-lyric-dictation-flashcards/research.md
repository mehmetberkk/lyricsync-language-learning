# Research: Lyric Dictation & Song Flashcards

Açık "NEEDS CLARIFICATION" yok; kararlar aşağıda.

| Konu | Karar | Gerekçe | Alternatifler |
|------|-------|---------|---------------|
| Süreç modeli | uvicorn daemon thread + pywebview ana thread | pywebview ana thread'i ister; tek süreç test ve paketlemeyi kolaylaştırır | Ayrı süreç (karmaşık), `js_api` köprüsü (HTTP ile test edilemez) |
| Veritabanı | stdlib `sqlite3`, `check_same_thread=False` + modül kilidi | Bağımlılık yok; FastAPI thread'lerinden güvenli | SQLAlchemy (gereksiz) |
| Spotify auth | Authorization Code + PKCE (S256), `webbrowser.open`, `/callback` | Secret gerekmez; anayasa istisnası belgelendi | Gömülü webview'de giriş (sosyal giriş çalışmaz) |
| Spotify endpoint'leri | `GET /v1/me/player`, `PUT /me/player/pause`, `/play`, `/seek?position_ms=` | Resmî API; `/seek` ve `/pause` Premium gerektirir → 403 `control_forbidden` | — |
| 429 | `Retry-After` sn saklanır; süre dolana kadar istek atılmaz | Anayasa III | Sabit bekleme |
| Lyrics | LRCLIB `GET https://lrclib.net/api/get?artist_name&track_name&duration` → `syncedLyrics` | Anayasa izinli servisi; API anahtarı yok | Diğer servisler (anayasa dışı) |
| Zamanlama | İstemci enterpolasyonu (50 ms `setInterval`) | 2 sn polling ile ±0.5 sn hedefi | Daha sık polling (yasak) |
| Çeldirici | Şarkıdaki diğer benzersiz kelimeler (≠ cevap, normalize edilmiş, 2+ harf) → yetmezse yerleşik ~200 kelimelik havuz | Spec FR-009 | Harici sözlük (yasak) |
| Maskeleme | `n = max(1, round(oran × uygun kelime))` satır başına; rastgele seçim; 1 harfliler uygun yoksa dahil | FR-007, kenar durum | Küresel şarkı oranı (satır başı ≥1 kuralıyla çelişir) |
| HTTP testi | `httpx.MockTransport` | `respx` gibi ek bağımlılık gerekmez | respx |
