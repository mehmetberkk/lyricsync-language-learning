# LyricSync Studio

**Sevdiğin şarkıları dinlerken dil öğren: YouTube + Spotify senkron şarkı sözü oyunu, görselli kelime kartları ve akıllı Türkçe anlam quiz oyunu — tamamen ücretsiz ve bilgisayarında yerel çalışır.**

> Spotify hesabın olmasa bile YouTube modu, seçkin şarkı kütüphanesi, anlık sözlük, kelime kartları ve quiz oyunu **hiçbir hesap veya ayar gerekmeden** anında çalışır.

---

## Tek Tıkla Kolay Kurulum (Python veya Git Gerekmez!)

Kodlama, Python veya Git bilmene hiç gerek yok. **[GitHub Releases](https://github.com/mehmetberkk/lyricsync-language-learning/releases/latest)** sayfasından işletim sistemine uygun tek dosyayı indirip kurman yeterli:

### Windows (10 / 11)
1. **[Son Sürümü İndir (Releases)](https://github.com/mehmetberkk/lyricsync-language-learning/releases/latest)** sayfasına git.
2. **Assets** bölümünden **`LyricSync-Studio-Setup-v...-Windows.exe`** dosyasına tıkla ve indir.
3. İnen kurulum dosyasına çift tıkla → **İleri → Kur → Bitti**.
4. Masaüstü ve Başlat Menüsü kısayolu otomatik oluşur ve **LyricSync Studio** hemen açılır! *(Yönetici izni bile gerekmez.)*

> **Windows SmartScreen uyarısı çıkarsa:** Uygulama ücretsiz ve açık kaynaklı olduğu için ücretli dijital imza sertifikası yoktur. *"Windows kişisel bilgisayarınızı korudu"* ekranında **Ek bilgi → Yine de çalıştır** seçeneğine tıklayarak kurulumu başlatabilirsin.

### macOS
1. **[Son Sürümü İndir (Releases)](https://github.com/mehmetberkk/lyricsync-language-learning/releases/latest)** sayfasına git.
2. **Apple Silicon (M1 / M2 / M3 / M4)** Mac kullanıyorsan **`LyricSync-Studio-v...-macOS-AppleSilicon.dmg`** (varsa, yoksa Rosetta 2 ile uyumlu **`macOS-Intel.dmg`**), **Intel** Mac kullanıyorsan **`LyricSync-Studio-v...-macOS-Intel.dmg`** dosyasını indir.
3. İnen `.dmg` dosyasını aç ve **LyricSync Studio** simgesini **Applications** klasörüne sürükle.

> **macOS Gatekeeper uyarısı çıkarsa:** İlk açılışta *"geliştirici doğrulanamadı"* derse uygulamaya **Sağ Tık → Aç → Aç** de (veya Terminal'de `xattr -cr "/Applications/LyricSync Studio.app"` çalıştır).

---

<details>
<summary><strong>Alternatif: Kaynak Koddan / Python ile Kurulum (Windows, macOS, Linux)</strong></summary>

### Windows (Kaynak Kod)

1. [python.org/downloads](https://www.python.org/downloads/) adresinden Python 3.11+ kur (kurulumda **`Add python.exe to PATH`** kutucuğunu işaretle).
2. Sağ üstteki yeşil **`<> Code` → `Download ZIP`** indirip klasöre çıkar (veya `git clone https://github.com/mehmetberkk/lyricsync-language-learning.git`).
3. Klasördeki **`LyricSync Studio.exe`** veya **`start.bat`** dosyasına çift tıkla. İlk açılışta paketleri otomatik kurar ve açılır.

### macOS & Linux (Kaynak Kod)

1. Python 3.11+ kur ([python.org/downloads](https://www.python.org/downloads/) veya `brew install python`).
2. Projeyi indir/klonla ve Terminal'de klasörün içinde çalıştır:
   ```bash
   bash start-mac.command
   ```
   Tarayıcı modunda açmak için: `bash start-mac.command --web`

</details>

---

## Uygulamayı Nasıl Kullanırsın?

### 1. Keşfet & Şarkıyla Dil Pratiği (YouTube)
- **Keşfet** sekmesinde İngilizce, İspanyolca, Fransızca, Almanca, İtalyanca ve Türkçe 18 hazır şarkı seni bekler.
- Üstteki arama çubuğuna istediğin şarkıyı yazıp **YouTube’da Ara** diyebilir veya herhangi bir YouTube linkini yapıştırıp **Linki Aç**’a basabilirsin.
- **Oyun Modları:**
  - **Yaz (Write):** Şarkı çalarken boş bırakılan kelimeleri doğrudan klavyeden yaz.
  - **Seç (1–4):** 4 şıktan doğru olanı tıkla veya `1–4` tuşlarıyla seç.
  - **Karaoke:** Boşluk olmadan senkron şarkı sözlerini takip et, bilmediğin kelimelere tıkla.
- **Zorluklar:** Başlangıç (%10), Orta (%25), İleri (%50), Uzman (%100).
- **Oyun Stilleri:** **Rahat** (satır sonunda seni bekler) ve **Arcade** (can/süre barı ile heyecanlı mod).
- **Hız Kontrolü:** YouTube’da şarkıyı `0.5x`, `0.75x`, `1.0x` veya `1.25x` hızda dinleyebilirsin.

### 2. Anlık Sözlük & Görselli Kelime Kartları
- Şarkı sözlerindeki **herhangi bir kelimeye tıkla** → anında telaffuzunu dinle, Türkçe çevirisini ve tanımlarını gör.
- **Detaylı + Resimli Kart Kaydet** (veya `Ctrl + S`) ile kelimeyi o şarkının destesine kaydet.
- Kaydettiğin kelimeler ileride başka şarkılarda karşına çıktığında farklı yazı tipiyle vurgulanır ve ekranda hatırlatma bildirimi çıkar.
- **Kartlar** sekmesinde her kartı tıklayıp büyütebilir, kendi cümlelerini ekleyebilir, sağ/sol oklarla görsel seçebilir ve 5 kutulu **Aralıklı Tekrar (Spaced Repetition)** ile çalışabilirsin.

### 3. Kelime Kartı Quiz Oyunu
Sahip olduğun kartları eğlenceli bir oyuna dönüştürmek için **Kartlar** sekmesine gir:
- Tek bir destedeki kartlar için sağ üstteki **Quiz Oyunu** düğmesine,
- Tüm destelerindeki benzersiz kartlarla karışık oynamak için soldaki **Tüm Kartlarla Quiz** düğmesine tıkla.

**Quiz Modları:**
- **Anlamını Yaz (TR):** Sana yabancı kelime gösterilir, Türkçe anlamını yazarsın.
  - **Akıllı Eşleştirme:** Birebir karttaki açıklamayı yazman gerekmez! Küçük yazım hataları, Türkçe ek farkları, yakın anlamlar veya açıklamadaki anahtar kelimelerden yeteri kadar yazdığında sistem **otomatik doğru kabul eder** ve neden kabul ettiğini gösterir.
  - Kartta yazmayan geçerli bir eş anlamlı yazdıysan tek tıkla **Eş Anlamlıydı — Doğru Say** düğmesini kullanabilirsin.
- **Kelimeyi Yaz:** Türkçe anlam verilir, yabancı kelimeyi yazarsın.
- **4 Şık:** En az 4 kartın varsa hızlı çoktan seçmeli test oynarsın (`1–4` tuşları).
- **İpuçları & Tekrar:** Takılırsan şarkıdaki cümleyi/görseli veya harf ipucunu açabilir, quiz sonunda sadece yanlış yaptığın kelimelerle **Yanlışlarla Tekrar Quiz** başlatabilirsin.

### 4. Stüdyo (Kendi Alıştırmanı Oluştur)
- Senkron sözü bulunmayan bir şarkı mı var? **Stüdyo** sekmesinde YouTube linkini yapıştır, ham şarkı sözlerini ekle ve şarkı çalarken her satırın başında **`Space`** tuşuna basarak kendi zaman damgalı alıştırmanı oluştur.

---

## İsteğe Bağlı Ekstralar

### Spotify Bağlantısı (İsteğe Bağlı)
Spotify hesabını bağlarsan çalma listelerin ve Beğenilen Şarkıların uygulama içinde görünür; bir şarkıdan kaydettiğin kelimeler o şarkının bulunduğu Spotify çalma listelerine otomatik senkronlanır.

1. [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) adresine girip ücretsiz bir uygulama (**Create app**) oluştur.
2. Uygulama ayarlarında **Redirect URI** alanına tam olarak şunu ekle ve kaydet:
   ```text
   http://127.0.0.1:8888/callback
   ```
3. Dashboard’daki **Client ID** değerini kopyala *(Client Secret gerekmez)*.
4. LyricSync Studio’da **Spotify Listelerim** sekmesine (veya sağ üstteki **Ayarlar** simgesine) gir, Client ID’yi yapıştırıp **Kaydet ve Spotify’ı Bağla**’ya tıkla.

> Not: Spotify üzerinden uzaktan Oynat/Duraklat/Geri Sar kontrolü için Spotify hesabının Premium olması ve bilgisayarında/telefonunda Spotify uygulamasının açık olması gerekir. Ücretsiz Spotify hesapları şarkı takibini yapabilir veya şarkıları tek tıkla **YouTube’da Oyna** ile açabilir.

### Yapay Zeka (AI) API Anahtarı (İsteğe Bağlı — AI Kart Zenginleştirme)
Uygulama hiçbir API anahtarı olmadan ücretsiz sözlük + çeviri + fotoğraf aramasıyla çalışır. İstersen sağ üstteki **Ayarlar** menüsüne **istediğin yapay zeka sağlayıcısının API anahtarını** ekleyerek şarkı bağlamına özel açıklamalar, örnek cümleler ve (destekleyen sağlayıcılarda) kart görselleri üretebilirsin:
- **Otomatik Algılama:** Anahtarını yapıştırdığında sağlayıcı (`AIza...`, `sk-...`, `sk-ant-...`, `sk-or-...`, `gsk_...`, `xai-...`) otomatik algılanır.
- **Desteklenen Sağlayıcılar:** Google Gemini, OpenAI (ChatGPT), Anthropic (Claude), OpenRouter, Groq, DeepSeek, xAI (Grok), Mistral AI ve **Özel / OpenAI-Uyumlu** uç noktalar (Ollama, LM Studio, Together, vb.).
- İsteğe bağlı özel model adı girebilir ve kaydetmeden önce **Test Et** düğmesiyle bağlantını doğrulayabilirsin.

---

## Klavye Kısayolları

| Kısayol | Nerede | İşlev |
|---------|--------|-------|
| `Space` | Oyna | Şarkıyı duraklat / devam ettir |
| `Backspace` | Oyna | Aktif satırı tekrarla |
| `←` / `→` | Oyna | Önceki / sonraki satıra geç |
| `Tab` | Oyna | Aktif kelimeyi atla ve cevabı göster |
| `1` – `4` | Oyna / Quiz | Seç modunda şık işaretle |
| `Ctrl + S` | Oyna | Aktif kelimeyi şarkı destesine kart olarak kaydet |
| `Enter` / `Space` | Quiz | Cevabı kontrol et / Sonraki soruya geç (`Alt+H` İpucu, `Alt+D` Dinle, `Alt+A` Bilmiyorum, `Esc` Çık) |
| `R` / `Q` / `↑` `↓` / `←` `→` | Kart Listesi | Tekrara başla (`R`), Quiz (`Q`), kart seç (`↑`/`↓`, `Enter` düzenle, `D` dinle, `N` yeni kart), deste değiştir (`←`/`→`) |
| `Space` / `Enter` | Kart Tekrarı | Cevabı göster veya ön/arka yüzü çevir |
| `1–3` veya `←` / `↓` / `→` | Kart Tekrarı | Tekrar (`1`/`←`), Zor (`2`/`↓`), İyi (`3`/`→`) puanla |
| `D` / `Tab` / `E` / `Esc` | Kart Tekrarı | Telaffuzu dinle (`D`), sonraya bırak (`Tab`), kartı düzenle (`E`), listeye dön (`Esc`) |
| `Ctrl + S` / `←` `→` / `Esc` | Kart Düzenleyici | Kartı kaydet (`Ctrl+S`), görseller arasında geç (`←`/`→`), kapat (`Esc`) |
| `Space` | Stüdyo | Oynatma anında aktif satıra zaman damgası bas |
| `F11` | Masaüstü | Tam ekran aç / kapat |

---

## Sık Karşılaşılan Sorunlar

- **`start.bat` açılıp "Python bulunamadı" diyor:**
  Python’u kurarken **`Add python.exe to PATH`** kutucuğu işaretlenmemiş olabilir. Python kurulumunu tekrar çalıştırıp **Modify → Add Python to environment variables** seçeneğini işaretleyin veya yeniden kurun.
- **`8888 portu zaten kullanımda` hatası:**
  LyricSync Studio arka planda zaten açık olabilir. Diğer pencereyi kapatın veya terminalden farklı bir portla başlatın: `.\.venv\Scripts\python.exe main.py --port 8899`
- **Bir YouTube videosu gömülü oynatmaya kapalı hatası verirse:**
  Uygulama artık otomatik olarak `http://localhost:8888` üzerinden açılır ve gömülmeye kapalı nadir videolarda kendiliğinden **gömülebilir alternatif video** arar. İstersen video üzerindeki **Gömülebilir Alternatif Bul** veya **YouTube’da Aç** düğmesini de kullanabilirsin.
- **Tüm verilerim nerede saklanıyor?**
  Ayarların, kelime kartların, skorların ve önbelleklerin yalnızca kendi bilgisayarında saklanır; hiçbir sunucuya gönderilmez.
  - **Kurulum (Releases) sürümünde:** Windows'ta `%APPDATA%\LyricSync Studio\app.db`, macOS'ta `~/Library/Application Support/LyricSync Studio/app.db` (böylece uygulamayı güncellediğinde verilerin korunur).
  - **Kaynak koddan çalıştırıldığında:** proje klasöründeki `data/app.db`.

---

## Geliştiriciler İçin

```powershell
# Masaüstü penceresi yerine tarayıcıda aç (http://localhost:8888)
.\.venv\Scripts\python.exe main.py --web

# Yalnızca yerel sunucuyu başlat
.\.venv\Scripts\python.exe main.py --no-browser

# Farklı port kullan
.\.venv\Scripts\python.exe main.py --port 8899

# Testleri çalıştır
.\.venv\Scripts\pytest.exe -v
```
