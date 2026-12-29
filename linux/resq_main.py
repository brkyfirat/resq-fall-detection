"""
ResQ - Ana program (UNO Q, Linux tarafi)

resq_vision.py (kamera + MoveNet + dusme algilama) + MCU baglantisi (Bridge) + bildirim.

  - Her 0.5 sn MCU'ya durum gonderir (resq_update). Bu ayni zamanda heartbeat'tir:
    bu program durursa MCU 5 sn icinde ARIZA moduna gecer.
  - Kumanda tuslari MCU'dan gelir (resq_button: "ok" / "help").
  - Kamera 3 sn kare vermezse durum ARIZA olur (sistem calisiyormus gibi gorunmez).
  - ACIL durumunda (ve ARIZA'da) Telegram bildirimi gonderir (ayarlandiysa).
    Bildirimde goruntu YOK, sadece olay bilgisi.
  - Tum durum degisimleri logs/olaylar.csv dosyasina yazilir.

Calistirma (kartta):
    cd ~/resq && source ~/.venv/bin/activate
    python resq_main.py            # normal (kamera otomatik bulunur; elle: --cam 3)
    python resq_main.py --view     # gelistirme: tarayicida http://<kart-ip>:8000
Terminalden de:  ok + Enter = Iyiyim,  help + Enter = Yardim
"""
import argparse
import csv
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque

from resq_vision import CFG, Camera, DebugView, FallDetector, PoseEstimator, draw_debug, fmt

try:
    from arduino.router_bridge import Bridge
except ImportError:
    Bridge = None

STATE_CODES = {"IZLEME": 0, "DUSME_SUPHESI": 1, "ONAY_BEKLENIYOR": 2, "ACIL": 3,
               "KURTARMA": 4, "ARIZA": 5}
CAMERA_TIMEOUT_S = 3.0
STARTUP_GRACE_S = 10.0     # ilk kare icin acilista taninan sure


def load_env(path):
    """~/resq/.env dosyasini oku (TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, ROOM)."""
    env = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


# =====================================================================
# MCU baglantisi
# =====================================================================
class McuLink:
    def __init__(self, on_button):
        self.on_button = on_button
        self.state_code = STATE_CODES["IZLEME"]
        self.connected = False
        if Bridge is None:
            print("[MCU] arduino-router-bridge kurulu degil -> MCU baglantisi KAPALI")
            return
        self.bridge = Bridge()
        self.bridge.provide("resq_button", self._button)   # MCU -> Linux
        threading.Thread(target=self._loop, daemon=True).start()

    def _button(self, which):
        # Bridge'in kendi thread'inde calisir; sadece kuyruga atar
        self.on_button(str(which))

    def _loop(self):
        while not self.bridge.connect(timeout=5):
            print("[MCU] Router'a baglanilamadi, tekrar deneniyor...")
        while True:
            try:
                self.bridge.call("resq_update", self.state_code, timeout=1.0)
                if not self.connected:
                    print("[MCU] Baglandi")
                self.connected = True
            except Exception as e:  # MCU yanit vermiyor / sketch yuklu degil
                if self.connected or not hasattr(self, "_warned"):
                    print(f"[MCU] Yanit yok: {e}")
                    self._warned = True
                self.connected = False
            time.sleep(0.5)


# =====================================================================
# Bildirim (Telegram, istege bagli)
# =====================================================================
class Notifier:
    """Mesajlari sirayla gonderir. Internet yoksa SILMEZ, baglanti gelene kadar dener.
    TELEGRAM_CHAT_ID virgulle ayrilmis birden fazla kisi/grup icerebilir."""

    MAX_WAIT_S = 30.0

    def __init__(self, env):
        self.token = env.get("TELEGRAM_TOKEN")
        self.chats = [c.strip() for c in env.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]
        self.q = deque()
        self.enabled = bool(self.token and self.chats)
        if self.enabled:
            threading.Thread(target=self._loop, daemon=True).start()
            print(f"[Bildirim] Telegram acik ({len(self.chats)} alici)")
        else:
            print("[Bildirim] Telegram ayarli degil (.env) -> sadece terminale yazilacak")

    def send(self, text):
        print(f"[Bildirim] {text}")
        if self.enabled:
            for chat in self.chats:
                self.q.append((chat, text))

    def _post(self, chat, text):
        """Donus: (bitti_mi, bekleme_sn). Token hicbir zaman ekrana yazilmaz."""
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
        try:
            with urllib.request.urlopen(url, data=data, timeout=10) as r:
                json.load(r)
            print("[Bildirim] Telegram'a gonderildi")
            return True, 0
        except urllib.error.HTTPError as e:
            try:
                body = json.load(e)
            except Exception:
                body = {}
            desc = body.get("description", "")
            if e.code == 429:       # cok hizli gonderim: Telegram'in istedigi kadar bekle
                return False, body.get("parameters", {}).get("retry_after", 5)
            if e.code < 500:        # yanlis token / chat id: tekrar denemek ise yaramaz
                print(f"[Bildirim] HATA {e.code}: {desc} -> .env dosyasini kontrol edin")
                return True, 0
            print(f"[Bildirim] Telegram sunucu hatasi {e.code}, tekrar denenecek")
        except Exception as e:      # internet yok, zaman asimi...
            print(f"[Bildirim] gonderilemedi ({type(e).__name__}), tekrar denenecek")
        return False, None

    def _loop(self):
        wait = 2.0
        while True:
            if not self.q:
                time.sleep(0.2)
                continue
            done, pause = self._post(*self.q[0])
            if done:
                self.q.popleft()
                wait = 2.0
            else:
                time.sleep(wait if pause is None else pause)
                wait = min(wait * 2, self.MAX_WAIT_S)


# =====================================================================
# Ana dongu
# =====================================================================
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cam", type=int, default=-1, help="-1 = USB kamerayi isminden otomatik bul")
    ap.add_argument("--model", default="movenet_lightning_int8.tflite")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--view", action="store_true", help="gelistirme: iskelet goruntusu tarayicida")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    env = load_env(os.path.join(here, ".env"))
    room = env.get("ROOM", "Oturma odasi")
    os.makedirs(os.path.join(here, "logs"), exist_ok=True)
    event_log = open(os.path.join(here, "logs", "olaylar.csv"), "a", newline="", encoding="utf-8")
    ev_writer = csv.writer(event_log, lineterminator="\n")

    notifier = Notifier(env)
    buttons = deque()
    mcu = McuLink(on_button=buttons.append)

    cam = Camera(args.cam)
    pose = PoseEstimator(os.path.join(here, args.model), args.threads)
    view = DebugView(args.port) if args.view else None

    alarm_cause = {"text": ""}

    def on_event(old, new, why, t):
        hhmm = time.strftime("%H:%M", time.localtime(t))
        print(f">>> {time.strftime('%H:%M:%S', time.localtime(t))}  {old} -> {new}  ({why})")
        ev_writer.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)), old, new, why])
        event_log.flush()
        if new == "ONAY_BEKLENIYOR":
            alarm_cause["text"] = "Olası düşme" if "dusme" in why else "Uzun süre hareketsizlik"
        if new == "ACIL":
            if "manuel" in why:
                notifier.send(f"ResQ ACİL: Yardım isteği (kumanda) — {room} — {hhmm}")
            else:
                notifier.send(f"ResQ ACİL: {alarm_cause['text']} — {room} — {hhmm} — "
                              f"Kullanıcı yanıt vermedi")
        if old == "ACIL" and new == "KURTARMA":
            notifier.send(f"ResQ: Kullanıcı iyi olduğunu bildirdi — {room} — {hhmm}")
        if new == "IZLEME":
            pose.reset()

    det = FallDetector(on_event)

    # terminalden ok/help (test icin)
    def stdin_reader():
        for line in sys.stdin:
            buttons.append(line.strip().lower())
    threading.Thread(target=stdin_reader, daemon=True).start()

    print(f"ResQ calisiyor. Oda: {room}. Ctrl+C ile cikis.")
    if view:
        print(f"Gelistirme goruntusu: http://<kart-ip>:{args.port}")

    fault = False
    start_t = time.time()
    last_t, n, t0 = 0.0, 0, time.time()
    try:
        while True:
            now = time.time()

            # ---- tuslar ----
            while buttons:
                b = buttons.popleft()
                if b == "ok":
                    det.confirm_ok(now)
                elif b == "help":
                    det.request_help(now)

            # ---- kamera sagligi ----
            # ilk kare gelene kadar STARTUP_GRACE_S bekle (acilista yanlis ARIZA olmasin),
            # ilk kareden sonra eski kural: CAMERA_TIMEOUT_S boyunca kare yoksa ARIZA
            if cam.t:
                cam_dead = cam.age() > CAMERA_TIMEOUT_S
            else:
                cam_dead = now - start_t > STARTUP_GRACE_S
            if cam_dead and not fault:
                fault = True
                print(">>> ARIZA: kamera kare vermiyor")
                ev_writer.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), det.state, "ARIZA", "kamera"])
                event_log.flush()
                notifier.send(f"ResQ ARIZA: Kamera yanıt vermiyor, izleme yapılamıyor — {room}")
            elif not cam_dead and fault:
                fault = False
                print(">>> Kamera geri geldi")
                pose.reset()

            # ACIL/ONAY durumu kamera arizasindan once gelir (alarm kaybolmasin)
            if fault and det.state not in ("ONAY_BEKLENIYOR", "ACIL"):
                mcu.state_code = STATE_CODES["ARIZA"]
            else:
                mcu.state_code = STATE_CODES[det.state]

            # ---- goruntu ----
            frame, ft = cam.latest()
            if frame is None or ft == last_t:
                if fault:
                    # kamera yokken de zamanlayicilar islesin (ONAY -> ACIL kacmasin)
                    det.step(now, dict(visible=False, angle=None, v_down=None, peak_v=0.0,
                                       motion=None, aspect=None, was_upright=False,
                                       lying=False, upright=False))
                time.sleep(0.005)
                continue
            last_t = ft

            crop_used = pose.crop
            kps = pose(frame)
            f = det.update(ft, kps)
            n += 1

            if view:
                rem = det.remaining(ft)
                view.push(draw_debug(
                    frame, kps, f, det.state + ("" if rem is None else f"  ({rem:.0f} sn)"),
                    crop_used, f"aci {fmt(f['angle'], 0)}  tepe {fmt(f['peak_v'])}  "
                               f"hareket {fmt(f['motion'], 3)}  MCU {'OK' if mcu.connected else '--'}"))

            if time.time() - t0 >= 5.0:
                print(f"{n / (time.time() - t0):4.1f} FPS | {det.state} | "
                      f"MCU {'bagli' if mcu.connected else 'YOK'}")
                n, t0 = 0, time.time()
    except KeyboardInterrupt:
        print("\nKapatiliyor (MCU birkac saniye icinde ARIZA moduna gececek).")


if __name__ == "__main__":
    main()
