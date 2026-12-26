# Quickstart / Validation Guide

## Önkoşullar
- Windows 10/11, Python 3.11+, Spotify Premium hesabı (pause/seek için), Spotify Developer uygulaması.
- Developer Dashboard'da redirect URI: `http://127.0.0.1:8888/callback`. Client ID `settings` tablosundaki `spotify_client_id` (veya `SPOTIFY_CLIENT_ID` ortam değişkeni) ile verilir; secret kullanılmaz.

## Kurulum ve çalıştırma
```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

## Otomatik testler
```powershell
pytest -q
```
Beklenen: tüm testler ağsız geçer (HTTP mock'lu).

## Elle doğrulama senaryoları
1. **Bağlanma (US1)**: "Connect Spotify" → sistem tarayıcısında giriş → uygulamada "bağlı"; yeniden başlatınca hâlâ bağlı.
2. **Senkron söz**: Spotify'da senkron sözü olan şarkı çal → başlık/sanatçı/konum görünür, satır sesle ±0.5 sn hizalı; şarkıyı değiştir/tekrar çal → ikinci seferde ağ yok (önbellek).
3. **Dikte (US2)**: Write+Beginner: yanlış harf → kırmızı sallanma, imleç ilerlemez, çalma sürer; boş bırakıp satır sonunu bekle → Spotify duraklar; tamamla → otomatik devam. Backspace = satır tekrarı, Tab/→ = kelime atla. `Dont`/`DON'T` → `don't` kabul. Choice modunda 1–4 ve eleme. Expert = tüm kelimeler.
4. **Yakalama (US3)**: kelimeye tıkla veya Ctrl+S → "Sanatçı - Şarkı" destesi oluşur; aynı kelime tekrar → "zaten destede" mesajı; anlam düzenle.
5. **Desteler/tekrar (US4)**: manuel deste oluştur (aynı ad reddedilir), kart ekle, Tekrar'da Again/Hard/Good → sıralama değişir; kart yokken "tekrar edilecek kart yok".
6. **Hata mesajları (anayasa IV)**: Wi-Fi kapat (offline), Spotify'ı kapat (no device), duraklat/boş (nothing playing), uygulama erişimini Spotify hesabından kaldır (auth expired), sözsüz şarkı (no synced lyrics) → her birinde anlaşılır mesaj, çökme yok, koşul düzelince otomatik toparlanma.
7. **Kalıcılık (SC-008)**: uygulamayı kapat/aç → ayarlar, desteler, kartlar duruyor.
