# LyricSync Studio

**Spotify + YouTube entegrasyonlu, yerel (local-first) LyricsTraining dil öğrenme stüdyosu ve aralıklı tekrar (Spaced Repetition) kelime kartı uygulaması.**

## Özellikler

- **YouTube Entegrasyonu (Kurulumsuz)**
  - Uygulama içinden doğrudan canlı YouTube araması veya herhangi bir YouTube linki/ID yapıştırma
  - Gömülü YouTube IFrame oynatıcısı, 0.5x / 0.75x / 1.0x / 1.25x hız kontrolü, anlık 50 ms satır senkronizasyonu
  - Gömülmeye kapalı videolarda tek tıkla **Gömülebilir Alternatif Bul** kurtarma
  - 18 seçkin çok dilli başlangıç şarkısı (İngilizce, İspanyolca, Fransızca, Almanca, İtalyanca, Türkçe)
- **Spotify Canlı & Çalma Listesi Senkronizasyonu**
  - OAuth 2.0 Authorization Code + **PKCE** (`http://127.0.0.1:8888/callback`, Client Secret gerekmez)
  - **Spotify Listelerim**: Tüm Spotify çalma listelerin ve **Beğenilen Şarkılar** uygulama içinde şarkı listesiyle görünür
  - **Çalma Listesi ↔ Kelime Senkronizasyonu**: Şarkı dinlerken veya liste içinden kaydettiğin her kelime, o şarkının bulunduğu tüm Spotify çalma listelerinin kelime desteleriyle otomatik senkronlanır ve 5 kutulu aralıklı tekrarla çalışılabilir
  - Listedeki herhangi bir şarkıyı tek tıkla **Spotify’da Çal** veya **YouTube’da Oyna** (YouTube’da oynarken kaydedilen kelimeler bile Spotify çalma listene senkronlanır)
  - 2 sn’de bir hız-sınırına uyumlu polling (HTTP 429 `Retry-After` destekli) + 50 ms istemci enterpolasyonu ve otomatik satır sonu duraklatma/devam/geri sarma
- **LyricsTraining Oyun Modları & Zorluklar**
  - **Yaz (Write)**: Harf harf yazım, büyük/küçük harf, noktalama ve (isteğe bağlı) aksan toleransı, yanlış harfte kırmızı sallanma (çalma hemen durmaz)
  - **Seç (Choice)**: 4 şık (`1–4` tuşları veya tıklama), şarkı içi ve çok dilli havuz çeldiricileri, yanlış şık elenir
  - **Karaoke**: Dikkat dağıtmayan senkron şarkı sözü takibi ve sözlük/kart yakalama
  - **4 Zorluk**: Başlangıç (%10), Orta (%25), İleri (%50), Uzman (%100 tüm kelimeler)
  - **2 Oyun Stili**: **Rahat** (satır sonunda otomatik bekleme) ve **Arcade** (LyricsTraining süre/can barı + Game Over)
  - **Skor, Kombo, S/A/B/C/D Notu, Günlük Seri, XP/Seviye ve Kişisel Rekorlar**
- **Anlık Sözlük & Çeviri**
  - Herhangi bir kelimeye tıklayınca telaffuz (ses + TTS), İngilizce tanım ve hedef dile çeviri (yerel SQLite önbellekli)
- **Stüdyo (Lyrics Sync Editor — "Make a New Exercise")**
  - Kendi YouTube alıştırmanı oluştur, ham sözleri yapıştır, video çalarken **Space** ile canlı zaman damgası bas, `±0.2 sn` ince ayar yap, `.lrc` içe/dışa aktar ve kütüphaneye kaydet
- **Kelime Kartları (Flashcards), Görsel Hafıza & 5 Kutulu Aralıklı Tekrar**
  - Tek tıkla veya `Ctrl+S` ile `"Sanatçı - Şarkı Adı"` otomatik destesine kesintisiz kart yakalama ve kayıtlı kelimeleri şarkı sözlerinde farklı serif font + canlı bildirimle öne çıkarma
  - Her kart için detaylı anlam, çoklu İngilizce–Türkçe örnek cümleler ve ücretsiz Openverse/Wikimedia görsel arama (isteğe bağlı **Gemini API Key** ile yapay zeka destekli derin açıklama ve hafıza ipucu)
  - Manuel desteler, düzenleme, yineleme koruması ve `Tekrar (10 dk)` / `Zor (1 gün)` / `İyi (3–30 gün)` görselli tekrar ekranı

## Hızlı Başlangıç (Windows Masaüstü Uygulaması)

Konsol penceresi olmadan doğrudan yerel masaüstü uygulaması olarak açmak için çift tıklayın:
```text
LyricSync Studio.vbs
```
veya:
```bat
start.bat
```

Veya terminalden:
```powershell
.\.venv\Scripts\python.exe main.py
```

Uygulama varsayılan olarak yerel **Windows masaüstü uygulaması (`pywebview`)** penceresinde açılır.

### İsteğe Bağlı Komut Satırı Seçenekleri
- `python main.py --web` — Masaüstü penceresi yerine tarayıcıda (`http://127.0.0.1:8888`) açar
- `python main.py --no-browser` — Yalnızca yerel sunucuyu arka planda başlatır
- `python main.py --port 8888` — Farklı port belirtir

## Spotify Bağlantısı (İsteğe Bağlı)

1. [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) üzerinden ücretsiz bir uygulama oluşturun.
2. **Redirect URI** olarak `http://127.0.0.1:8888/callback` ekleyin.
3. Uygulamada sağ üstteki **Ayarlar** simgesine tıklayın ve **Spotify Developer Client ID** alanına Client ID’nizi yapıştırıp kaydedin.
4. Üst bardaki **Spotify Bağla** düğmesine tıklayın.

> YouTube modu, seçkin kütüphane, Stüdyo, sözlük ve kelime kartları Spotify bağlantısı olmadan da tamamen çalışır.

## Klavye Kısayolları

| Kısayol | İşlev |
|---------|-------|
| `Space` (Oyna) | Şarkıyı duraklat / devam ettir (YouTube & Spotify) |
| `Backspace` | Aktif satırı tekrarla (`-400 ms` geriye sar) |
| `Tab` / `→` | Aktif kelimeyi atla ve cevabı göster |
| `1` – `4` | Seç (Choice) modunda şık işaretle |
| `Ctrl + S` | Aktif kelimeyi şarkı destesine kart olarak yakala |
| `Space` (Stüdyo) | Oynatma anında aktif satıra zaman damgası bas |
| `Space` / `1-3` (Tekrar) | Kart cevabını göster / Tekrar–Zor–İyi puanla |

## Testler

```powershell
.\.venv\Scripts\pytest.exe -v
```
