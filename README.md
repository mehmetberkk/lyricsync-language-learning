# LyricSync Studio

**Sevdiğin şarkıları dinlerken dil öğren: YouTube + Spotify senkron şarkı sözü oyunu, görselli kelime kartları ve akıllı Türkçe anlam quiz oyunu — tamamen ücretsiz ve bilgisayarında yerel çalışır.**

> Spotify hesabın olmasa bile YouTube modu, seçkin şarkı kütüphanesi, anlık sözlük, kelime kartları ve quiz oyunu **hiçbir hesap veya ayar gerekmeden** anında çalışır.

---

## 3 Adımda Süper Kolay Kurulum

Kodlama veya Git bilmene gerek yok. Windows ve macOS için aşağıdaki 3 adımı takip etmen yeterli:

---

### Windows İçin Kurulum

#### Adım 1: Python’u Kur (Sadece 1 Kez)
Bilgisayarında Python yoksa indirip kur:
1. [python.org/downloads](https://www.python.org/downloads/) adresine gir ve sarı **Download Python** düğmesine bas.
2. İndirdiğin kurulum dosyasını aç.
3. **ÇOK ÖNEMLİ:** Açılan ilk ekranın en altındaki **`Add python.exe to PATH`** kutucuğunu **mutlaka işaretle**, ardından **Install Now**’a bas.

#### Adım 2: Uygulamayı İndir
- **En Kolay Yol (ZIP ile — Git gerekmez):**
  1. Bu GitHub sayfasında sağ üstteki yeşil **`<> Code`** düğmesine tıkla.
  2. **`Download ZIP`** seçeneğine bas.
  3. İnen `.zip` dosyasına sağ tıkla → **`Tümünü Ayıkla...` (Extract All)** diyerek bir klasöre çıkar (ör. Masaüstü veya Belgeler).
- **Alternatif (Git kullananlar için):**
  ```powershell
  git clone https://github.com/mehmetberkk/lyricsync-language-learning.git
  cd lyricsync-language-learning
  ```

#### Adım 3: Logolu Uygulamaya Çift Tıkla ve Başlat!
Çıkardığın klasörün içindeki logolu **`LyricSync Studio.exe`** dosyasına (veya `start.bat` dosyasına) **çift tıkla**:

```text
LyricSync Studio.exe
```

- **İlk açılışta** gerekli Python paketlerini otomatik kurar (yaklaşık 30–60 saniye sürer) ve **LyricSync Studio** masaüstü penceresini kendiliğinden açar.
- **Sonraki açılışlarda** logolu **`LyricSync Studio.exe`** dosyasına çift tıklaman yeterli — hiçbir siyah pencere açılmadan saniyeler içinde açılır! *(İstersen masaüstüne kısayol oluşturup görev çubuğuna da sabitleyebilirsin.)*

---

### macOS İçin Kurulum

#### Adım 1: Python 3’ü Kur (Yoksa, Sadece 1 Kez)
Mac’inde Python 3 yoksa [python.org/downloads](https://www.python.org/downloads/) adresinden macOS kurulum dosyasını indirip kur (veya Homebrew varsa Terminal’de `brew install python`).

#### Adım 2: Uygulamayı İndir
- GitHub’da yeşil **`<> Code`** → **`Download ZIP`** indir ve ZIP’e çift tıklayarak klasörü aç (veya `git clone https://github.com/mehmetberkk/lyricsync-language-learning.git`).

#### Adım 3: Başlat!
1. **Terminal** uygulamasını aç, `cd ` yazıp indirdiğin klasörü Terminal penceresinin içine sürükleyip **Enter**’a bas.
2. Şu tek komutu yapıştırıp **Enter**’a bas:
   ```bash
   bash start-mac.command
   ```
- **İlk açılışta** sanal ortamı (`.venv`) ve gerekli paketleri otomatik kurar, ardından **LyricSync Studio**’yu yerel macOS penceresinde (veya gerekirse otomatik olarak Safari/Chrome’da `http://localhost:8888` adresinde) açar.
- **Finder’dan çift tıklayarak açmak istersen** (sadece 1 kez izin ver):
  ```bash
  chmod +x start-mac.command
  ```
  Bundan sonra klasördeki **`start-mac.command`** dosyasına çift tıklayarak açabilirsin!

<details>
<summary><strong>Linux Kurulumu (Tıkla ve Aç)</strong></summary>

Terminalde proje klasörüne girip şu komutu çalıştırın:
```bash
bash start-mac.command
```
veya tarayıcı modunda açmak için:
```bash
bash start-mac.command --web
```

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
  Ayarların, kelime kartların, skorların ve önbelleklerin yalnızca kendi bilgisayarındaki `data/app.db` dosyasında saklanır; hiçbir sunucuya gönderilmez.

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
