# ResQ – Proje devir notu (takım ve yapay zeka asistanları için)

> Bu dosya, projeye sıfırdan bakan birinin (bir takım arkadaşı ya da başka bir yapay zeka)
> her şeyi tek yerden anlaması için yazıldı. Önce bunu, sonra `README.md` ve `docs/` klasörünü oku.
> Son güncelleme: 29 Aralık 2026.

---

## 1. Proje nedir?

**ResQ**, Arduino UNO Q üzerinde çalışan, kamerayla düşme algılayan bir ev güvenlik prototipi.
"Arduino UNO Q Türkiye İnovasyon Proje Yarışması" (Arduino / Qualcomm / Robotistan) için yapılıyor.

- Kamera, odadaki tek kişiyi izler. Kişi düşer ve kalkmazsa sistem sesli olarak sorar:
  *"Düşme algılandı. İyiyseniz C tuşuna, yardım gerekiyorsa B tuşuna basın."*
- Kişi kablosuz kumandadan **C** (iyiyim) ya da **B** (yardım) tuşuna basar.
- 30 saniye cevap gelmezse ya da B'ye basılırsa durum **ACIL** olur: siren çalar, isteğe bağlı Telegram mesajı gider.
- Kamera arızası ve Linux programının durması da algılanır, sistem çalışıyormuş gibi görünmez.

### Yarışma ile ilgili kurallar (önemli)
- Puanlama: Jüri 80 (dokümantasyon 15, özgünlük 15, çalışan prototip 20, UNO Q kullanımı 10, kod ve şema 15, BOM 5) + Project Hub etkileşimi 20.
- Takvim: geliştirme 30 Aralık 2026'ya kadar, Project Hub'da yayın 30 Aralık – 31 Ocak 2027, sonuçlar 1–8 Şubat 2027.
- Project Hub İngilizce yazılacak. Dosya adları `takimadi_...` biçiminde olacak.
- BOM linkleri, ürün Robotistan kataloğunda varsa Robotistan'a gitmeli. Sadece gerçekten kullanılan parçalar listelenmeli.
- **Hiçbir gizli bilgi yayınlanmayacak** (Telegram token, şifreler vb.). `.env` dosyası git'e girmez.

---

## 2. Mimari (iki beyin)

UNO Q'da iki işlemci var: **Linux (Qualcomm QRB2210)** ve **MCU (STM32U585)**. İkisi `arduino-router` servisi
üzerinden MessagePack-RPC ile konuşuyor ("Bridge").

```
USB kamera ─► Linux: resq_main.py + resq_vision.py
                │  MoveNet Lightning int8 (iskelet) ─► özellikler ─► durum makinesi
                │
                │  her 0.5 sn: resq_update(durum_kodu)   (aynı zamanda heartbeat)
                ▼
             MCU: sketch.ino ─► DFPlayer (ses), buzzer, yeşil LED
                ▲
                │  resq_button("ok" | "help")   ◄── 433 MHz alıcı ◄── kumanda (C / B)
```

### Durumlar (Linux karar verir, MCU gösterir)
| Kod | Durum | Anlamı | MCU davranışı |
|---|---|---|---|
| 0 | IZLEME | Normal izleme | LED sürekli yanar. İlk açılışta "Sistem aktif" (0001) |
| 1 | DUSME_SUPHESI | Hızlı düşüş + yatay pozisyon görüldü | Tek bip, LED 2 Hz |
| 2 | ONAY_BEKLENIYOR | Kalkmadı / hareketsiz, kullanıcıya soruluyor | 3 bip + 0002, 10 sn'de bir tekrar, LED 4 Hz |
| 3 | ACIL | Cevap yok ya da B'ye basıldı | Siren + 0003 (15 sn'de bir), LED 4 Hz |
| 4 | KURTARMA | C'ye basıldı | 0004 bir kez, LED sürekli yanar |
| 5 | ARIZA | Kamera 3 sn kare vermedi | LED 1 Hz, 30 sn'de bir bip |

- Python **5 sn** boyunca `resq_update` göndermezse MCU kendi arıza moduna geçer (LED 1 Hz). Bu modda kumanda yine çalışır: B yerel siren başlatır, C durdurur.
- Düşme mantığı (`resq_vision.py`, `CFG` sözlüğü): gövde açısı (omuz ve kalça ortası; 0° dik, 90° yatay), kalçanın vücut boyuna göre normalize edilmiş aşağı hızı (eşik 1.5 L/s), hareket miktarı ve en/boy oranı. Ayrıca yerde 60 sn hareketsiz kalmak da ONAY'a götürür.

---

## 3. Dosya haritası

```
HANDOFF.md              ← bu dosya
README.md               İngilizce özet + BOM (Project Hub için temel)
app/                    Arduino App Lab app'i ("ResQ")
  app.yaml              brick yok
  sketch/sketch.ino     MCU kodu (durum gösterimi, kumanda, DFPlayer, buzzer, LED, watchdog)
  python/main.py        Sadece App Lab app'ini ayakta tutuyor (görüntü işleme burada DEĞİL)
linux/                  Kartta ~/resq klasörüne kopyalanır, App Lab DIŞINDA çalışır
  resq_main.py          Ana program: görüntü + MCU bağlantısı + Telegram + olay kaydı
  resq_vision.py        Kamera, MoveNet, özellikler, FallDetector durum makinesi, --view sunucusu
  arduino/router_bridge.py  Bridge istemcisi (bizim yazdığımız; resmi paketin yerine)
  requirements.txt      numpy, opencv-python-headless, ai-edge-litert, msgpack
  .env.example          TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, ROOM
  resq.service          systemd ile otomatik başlatma (kurulu, --view açık → http://<kart-ip>:8000)
  telegram_kur.py       Telegram kurulum sihirbazı (kartta çalışır, .env yazar)
  TELEGRAM_KUR.bat      Windows'tan tek tıkla Telegram kurulumu
audio/
  sd_card/mp3/0001–0004.mp3   microSD kartın köküne /mp3/ olarak kopyalanır
  tts/generate_audio.py       Sesleri edge-tts ile üretir (tr-TR-EmelNeural)
  README.md                   Ses metinleri
docs/
  schematic.svg / .png  Bağlantı şeması (RX480E ile güncel)
  wiring.md             Pin tablosu
  setup.md              Kurulum adımları
```

Neden App Lab dışında? MoveNet için gereken TFLite kütüphanesi App Lab'in Python konteynerinde çalışmadı.
Bu yüzden görüntü işleme kartın kendi Python'unda bir venv içinde (`~/.venv`) çalışıyor.

---

## 4. Donanım ve bağlantılar

Şema: `docs/schematic.png`. Pin tablosu:

| UNO Q pini | Bağlantı |
|---|---|
| 5V | DFPlayer VCC |
| 3V3 | Buzzer VCC, RX480E alıcı +V |
| GND | Tüm modüllerin GND'si, LED direnci |
| D0 (RX) | DFPlayer TX |
| D1 (TX) | 1 kΩ üzerinden DFPlayer RX |
| D2 | RX480E **D0** = kumanda **C** → "İyiyim" (doğrudan, dirençsiz) |
| D3 | RX480E **D3** = kumanda **B** → "Yardım" (doğrudan, dirençsiz) |
| D5 | Buzzer I/O |
| D9 | Yeşil LED anot; katot → 330 Ω → GND |

Notlar:
- DFPlayer SPK1/SPK2 sadece hoparlöre gider. **Asla GND'ye bağlanmaz.**
- Buzzer modülü "aktif" diye satıldı ama **pasif** gibi davranıyor (sabit HIGH'ta tıklıyor). Kod kare dalgayla sürdüğü için iki tipte de çalışıyor.
- MCU kodu DFPlayer'ı kütüphanesiz, ham seri protokolle sürüyor (`Serial1`, 9600). Ses `/mp3/000N.mp3` dosyalarından geliyor (komut 0x12).
- 2N2222 transistörler kullanılmıyor (BOM'a yazılmayacak).
- Alıcı: **QIACHIP RX480E-4** (öğrenmeli kod, süperheterodin). 3V3 ile beslendiği için çıkışlar 3.3 V, bölücü yok.
  Eşleştirme: butona 1 kez bas (LED yanar) → kumandada bir tuşa bas (LED yanıp söner). Tek tuş tüm kumandayı öğretir.
  Silmek için butonu ~8 sn basılı tut. Mod: inching (anlık). ANT pedine ~17 cm tel.
- Parçalar: 1 × 1 kΩ (DFPlayer RX), 1 × 330 Ω.

---

## 5. Kurulum (kart sıfırlanırsa da geçerli)

Ayrıntılar `docs/setup.md`'de. Bu kartta öğrendiğimiz **tuzaklar**:

1. **App Lab terminali (`>_`) sudo şifresini kabul etmiyor**, şifre doğru olsa bile. Gizli şifre alanına
   karakterleri yanlış gönderiyor. Çözüm: Windows cmd'den `ssh arduino@<IP>` ile bağlanıp sudo komutlarını oradan çalıştırmak.
2. **Birden fazla satırı aynı anda yapıştırma.** sudo şifre sorarken sonraki satırları şifre sanıyor.
3. Flash'tan sonra `python3.13-venv` kurulu değil: `sudo apt install -y python3.13-venv`.
4. Router soketine erişim için kullanıcının gruba eklenmesi gerekiyor:
   `sudo usermod -aG arduino-router arduino`. Sonra SSH'tan çıkıp tekrar gir.
   (Hata belirtisi: soket bağlantısında `PermissionError` / `Bridge().connect()` sonucu `False`.)
5. **Kamera numarası her açılışta değişiyor** (video3, video5...). Kartın kendi dahili video cihazları da var.
   Artık kod kamerayı `/sys/class/video4linux/*/name` içinde "Rapoo" arayarak **otomatik buluyor**, `--cam` gerekmiyor.
   Elle kontrol: `for d in /sys/class/video4linux/video*; do echo $d $(cat $d/name); done`; elle seçmek için `--cam N`.
6. **IP adresi değişiyor.** Şu an ev Wi-Fi'ında `192.168.1.17`, iPhone hotspot'unda `172.20.10.3`'tü.
   `hostname -I` komutunun çıktısında 172.17.x ve 172.18.x adresleri Docker'a ait, bunları kullanma.
7. Kart yeniden başlayınca MCU sketch'i kendiliğinden başlamıyordu (belirti: `[MCU] Yanit yok: method resq_update not available`).
   Çözüm (çalıştı): SSH'te `arduino-app-cli properties set default user:resq-1` (app kimliği `arduino-app-cli app list` ile bulunur).
   App Lab'de bazı sürümlerde Run ▼ → **Run at startup** seçeneği de var.
8. MoveNet modeli (zip'te yok, yaklaşık 2.8 MB):
   `wget -O ~/resq/movenet_lightning_int8.tflite "https://tfhub.dev/google/lite-model/movenet/singlepose/lightning/tflite/int8/4?lite-format=tflite"`
9. Kartın saat dilimi UTC geliyor: `sudo timedatectl set-timezone Europe/Istanbul` (yapıldı).
10. Kartı Linux'tan kurtarmak gerekirse: Arduino Flasher CLI 0.5.4 → JCTL başlığında USB'ye en uzak iki pini jumper'la birleştir
   → `arduino-flasher-cli flash unoq` (yaklaşık 10 dk, **karttaki her şeyi siler**).

Günlük başlatma:
```
ssh arduino@192.168.1.17
source ~/.venv/bin/activate
cd ~/resq
python resq_main.py --view            # görüntü: http://<kart-ip>:8000
# otomatik başlatma kuruluysa önce: sudo systemctl stop resq
```
Terminale `ok` ya da `help` yazıp Enter'a basınca kumanda taklit ediliyor.

---

## 6. Şu anki durum

### Çalışanlar (23.12.2026'da test edildi)
- MCU ↔ Linux Bridge bağlantısı (`[MCU] Baglandi`, `MCU bagli`).
- Kamera + MoveNet yaklaşık **20–23 FPS**.
- Tam akış: IZLEME → DUSME_SUPHESI (tepe hız 1.79 L/s) → ONAY_BEKLENIYOR → 30 sn → ACIL. Siren ve sesler çalışıyor.
- Terminalden `ok` → ACIL → KURTARMA → IZLEME, sesler doğru.
- Kumanda (RX480E ile): B → ACIL + siren, C → KURTARMA + "İyi olduğunuz kaydedildi".

### Kumanda sorunu (ÇÖZÜLDÜ, 27.12.2026)
İlk alıcılar (YK04 / SC2272-M4, iki farklı set) HS2260A-R4 çipli kumandayı hiç çözemedi: ayrı beslemeyle, antenle ve
frekans vidası ayarlanarak bile VT hep 0 V kaldı. Alıcı **QIACHIP RX480E-4** (öğrenmeli) ile değiştirildi. Aynı kumanda
eşleşti, C → D0, B → D3 ölçüldü. UNO Q'nun D2/D3 pinlerine doğrudan bağlandı. B ve C ile tam akış test edildi ve çalışıyor.

## 7. Yapılacaklar
- [x] 433 MHz kumanda (RX480E ile çözüldü).
- [x] Açılıştaki yanlış "ARIZA" mesajı: ilk kare için 10 sn tolerans eklendi (`STARTUP_GRACE_S`), sonrası eski 3 sn kuralı. (kartta çalıştı)
- [x] Kamera isimle otomatik bulunuyor (`find_camera()` in `resq_vision.py`). (kartta çalıştı)
- [x] Otomatik başlatma: `resq.service` kuruldu + ResQ app'i varsayılan yapıldı. Kart açılınca her şey kendiliğinden başlıyor (27.12 test edildi).
- [x] Telegram: bot kuruldu ve çalışıyor (29.12). Kurulum aracı: `linux/TELEGRAM_KUR.bat` + `linux/telegram_kur.py`.
      Birden fazla alıcı (virgülle), internet yoksa mesaj kaybolmadan tekrar deneme. Token sadece kartta `~/resq/.env` içinde.
- [ ] Düşme eşiklerini gerçek kamera açısıyla ayarla (`python resq_vision.py --view --log`).
- [ ] Project Hub yazısı (İngilizce), demo videosu, BOM, Robotistan'a Türkçe e-posta.

## 8. BOM (satın alınanlar)
Linkler `README.md`'de. Özet: Arduino UNO Q 4GB, Rapoo C260 webcam, ORICO PAPW2AC-C3 USB-C hub (PD 100 W),
433 MHz 4 kanallı RF kumanda (Elektrovadi seti) + QIACHIP RX480E-4 alıcı (Komponentci), GP 27A 12V pil, DFPlayer Mini, 8 Ω 3 W 40 mm hoparlör,
buzzer modülü, 400 noktalı breadboard, microSD, yeşil LED, 1 × 1 kΩ, 1 × 330 Ω, jumper kablolar.
