# Quickstart / Validation Guide — LyricSync Studio

## Önkoşullar
- Windows 10/11 (veya macOS / Linux), Python 3.11+.
- **YouTube modu için hiçbir hesap veya API anahtarı gerekmez** (doğrudan çalışır).
- **Spotify (isteğe bağlı)**: Spotify Developer Uygulaması Client ID'si (`Ayarlar` veya `Spotify Listelerim` ekranından girilir; Redirect URI: `http://127.0.0.1:8888/callback`; Client Secret gerekmez). Uzaktan oynat/duraklat/sar için Spotify Premium gerekir.
- **Yapay Zeka (isteğe bağlı)**: Ayarlar'dan Gemini (`AIza...` / `AQ....`), OpenAI, Anthropic, OpenRouter, Groq, DeepSeek, xAI, Mistral veya yerel Ollama Base URL eklenebilir; anahtar yoksa ücretsiz sözlük + görsel modu çalışır.

## Kurulum ve Çalıştırma
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py            # Masaüstü uygulaması (pywebview -> http://localhost:8888)
# veya: python main.py --web   /   python -m src.main --no-browser
```

## Otomatik Testler
```powershell
.\.venv\Scripts\python.exe -m pytest -q
```
Beklenen: tüm testler (`132+`) ağsız geçer (`httpx.MockTransport`, `:memory:`/`tmp_path` DB, Node Python/JS `normalize()` parite ve DOM ID bütünlüğü dahil).

## Elle Doğrulama Senaryoları
1. **YouTube Arama & Stüdyo Senkronu (US1)**: Keşfet'te `starburster` (11 harfli kelime) ara → YouTube sonuçları `Stüdyo / Senkron` rozetiyle gelir, `Spotify / YouTube / Stüdyo` butonları karttan taşmaz; bir klip açıldığında >8 sn süre farkı varsa **Senkron Uyarısı** ve tek tıkla **Stüdyo Videosu Bul** çalışır.
2. **Spotify Bağlantı & Çalma Listeleri (US1/US4)**: Spotify bağla → yeniden başlatınca bağlı kalır; **Spotify Listelerim**'de listeleri senkronla, bir parçayı **Spotify'da Çal** veya süre uyumlu **YouTube'da Oyna** ile aç.
3. **Dikte, Kısayollar & Canlı Senkron (US2)**:
   - Yaz / Seç (1–4) / Karaoke modları, 4 zorluk (`Expert` 1 harflileri de maskeler) ve Rahat / Arcade stilleri.
   - `Space` oynat/duraklat, `←`/`→` önceki/sonraki satır, `Backspace` satır tekrarı, `Tab` kelime atla, `Alt+←/→` veya **Söz Senkronu** (`-2s..+2s`, **Bu Satıra Eşitle**) ile anlık hizalama (parça bazlı kalıcı).
   - 0 denemeyle **Bitir** dendiğinde `0%` ve `D` notu (asla `S` değil).
4. **Satır İçi Kelime Popover & AI (US3)**: Aktif satırdaki kelimeye tıkla → sözlük + görsel karuseli (`‹ / ›`) açılır → **AI ile Detaylandır** (şarkı bağlamı + cümle çevirisi) ve **AI Görsel Üret** doğrudan popover'da çalışır → `Enter` ile `"Sanatçı - Şarkı"` destesine kaydedilir (eşleşen Spotify listelerine yansır; mevcut kart varsa güncellenir).
5. **Stüdyo, Desteler, SRS Tekrar & Quiz (US4)**: Stüdyo'da Space ile damgala veya toplu `-2s/-0.5s/+0.5s/+2s` kaydır ve kaydet; Kartlar'da **Tekrara Başla** (`Again < Hard < Good`), **Kart Düzenle** modalı ve **Quiz Oyunu** (bulanık anlam kontrolü + yanlışlarla tekrar).
6. **Hata Dayanıklılığı & Responsive Düzen (Anayasa IV, SC-006)**: Çevrimdışı önbellekli şarkı/sözlük/kart çalışır; gömülemez YouTube videosu alternatif bulur; `980px`, `1024px` ve `1366px` genişliklerde 0 taşma ve 0 kırık görsel.
7. **Kalıcılık (SC-008)**: Uygulamayı kapat/aç → ayarlar, token, listeler, alıştırmalar, skorlar/seri, desteler ve kartlar korunur.
