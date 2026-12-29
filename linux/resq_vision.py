"""
ResQ - Goruntu isleme ve dusme algilama cekirdegi (UNO Q, Linux tarafi)
Tek kisi icin.

Akis:  Kamera -> MoveNet (akilli kirpma) -> eklem yumusatma -> ozellikler -> FallDetector (durum makinesi)

Ozellikler:
  - Govde acisi (omuz ortasi - kalca ortasi, 0 = dik, 90 = yatay)
  - Kalcanin asagi hizi, vucut boyuna gore normalize (olcekten / kameraya uzakliktan bagimsiz)
  - Pencere icindeki tepe asagi hiz
  - Hareket miktari (son 1 sn'de eklemlerin ortalama yer degistirmesi / vucut boyu)
  - Kutu en/boy orani (govde tam gorunmediginde yedek "yatiyor" olcutu)

Durumlar:
  IZLEME -> DUSME_SUPHESI -> ONAY_BEKLENIYOR -> ACIL -> KURTARMA -> IZLEME
  Hareketsizlik yolu: IZLEME (yerde uzun sure hareketsiz) -> ONAY_BEKLENIYOR

Bu dosya hem tek basina calisir (test) hem de ana uygulamadan modul olarak kullanilir:
    from resq_vision import Camera, PoseEstimator, FallDetector

Test calistirma (kartta):
    cd ~/resq && source ~/.venv/bin/activate
    python resq_vision.py --log --view      # --view: tarayicida http://<kart-ip>:8000
Calisirken terminale  ok  yazip Enter = "Iyiyim",  help  + Enter = "Yardim"  (MCU gelene kadar)
"""
import argparse
import csv
import math
import os
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

try:
    from ai_edge_litert.interpreter import Interpreter
except ImportError:
    from tflite_runtime.interpreter import Interpreter

# =====================================================================
# AYARLAR - test sonuclarina gore degistirin
# =====================================================================
CFG = dict(
    SCORE_MIN=0.3,            # eklem guven esigi
    SMOOTH=0.5,               # eklem yumusatma (0 = yok, 0.9 = cok yumusak/gecikmeli)
    UPRIGHT_DEG=30.0,         # bunun altinda "dik"
    LYING_DEG=60.0,           # bunun ustunde "yatay"
    LYING_ASPECT=1.3,         # kutu en/boy bundan buyukse (govde gorunmese de) "yatay" say
    FALL_WINDOW_S=1.5,        # dik -> yatay gecis bu sure icinde olmali
    V_THRESH=1.5,             # tepe asagi hiz esigi (vucut boyu / sn)
    STILL_M=0.05,             # hareket miktari bunun altindaysa "hareketsiz"
    STILL_AFTER_FALL_S=5.0,   # dusme sonrasi bu kadar hareketsiz -> onay iste
    SUSPECT_MAX_S=30.0,       # dusme sonrasi kalkamadan bu kadar gecerse -> onay iste
    LYING_STILL_S=60.0,       # dusme olmadan yerde bu kadar hareketsiz -> onay iste
    STAND_UP_S=1.0,           # bu kadar dik kalirsa "kalkti"
    CONFIRM_S=30.0,           # "Iyiyim" icin bekleme suresi -> sonra ACIL
    RECOVERY_S=10.0,          # KURTARMA'dan IZLEME'ye donus (en fazla)
)
TORSO = [5, 6, 11, 12]  # sol/sag omuz, sol/sag kalca


# =====================================================================
# Kamera: ayri thread, her zaman en yeni kare (gecikme birikmez)
# =====================================================================
SKIP_CAMERA_NAMES = ("ope_", "qcom", "venus")   # UNO Q'nun dahili video cihazlari


def find_camera(prefer="Rapoo", base="/sys/class/video4linux"):
    """USB kamerayi /sys/class/video4linux altindaki isimlerden bul.
    Numara (video3, video5...) her acilista degisebildigi icin --cam yerine bunu kullan.
    Ayni kameranin goruntu ve metadata kanallari ayni ismi tasir; en kucuk numara
    (index == 0 olan) goruntu kanalidir. Bulamazsa None doner."""
    found = []
    try:
        names = os.listdir(base)
    except OSError:
        return None
    for d in names:
        if not d.startswith("video"):
            continue
        try:
            num = int(d[5:])
            name = open(os.path.join(base, d, "name")).read().strip()
        except (ValueError, OSError):
            continue
        if any(s in name for s in SKIP_CAMERA_NAMES):
            continue
        try:  # metadata kanali index=1 olur, goruntu kanali index=0
            idx = int(open(os.path.join(base, d, "index")).read().strip())
        except (ValueError, OSError):
            idx = 0
        if idx != 0:
            continue
        found.append((prefer.lower() not in name.lower(), num, name))
    if not found:
        return None
    found.sort()
    _, num, name = found[0]
    print(f"[Kamera] /dev/video{num} bulundu ({name})")
    return num


class Camera:
    def __init__(self, index=None, width=640, height=480):
        if index is None or index < 0:
            index = find_camera()
            if index is None:
                raise RuntimeError("USB kamera bulunamadi (takili mi?)")
        self.cap = cv2.VideoCapture(index, cv2.CAP_V4L2)
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.cap.set(cv2.CAP_PROP_FPS, 30)
        if not self.cap.isOpened():
            raise RuntimeError(f"/dev/video{index} acilamadi")
        self.frame, self.t = None, 0.0
        self.lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            ok, f = self.cap.read()
            if ok:
                with self.lock:
                    self.frame, self.t = f, time.time()
            else:
                time.sleep(0.01)

    def latest(self):
        """(kare, zaman_damgasi). Kare yoksa (None, 0)."""
        with self.lock:
            return self.frame, self.t

    def age(self):
        """Son karenin yasi (sn). Kamera koptuysa buyur -> FAULT icin kullanilacak."""
        with self.lock:
            return time.time() - self.t if self.t else float("inf")


# =====================================================================
# Poz tahmini: MoveNet SinglePose + akilli kirpma + yumusatma
# =====================================================================
class PoseEstimator:
    """Donus: (17,3) [x_px, y_px, skor], tam kare koordinatinda."""

    def __init__(self, model_path, threads=4):
        self.it = Interpreter(model_path=model_path, num_threads=threads)
        self.it.allocate_tensors()
        d = self.it.get_input_details()[0]
        self.in_idx, self.in_dtype, self.size = d["index"], d["dtype"], int(d["shape"][1])
        self.out_idx = self.it.get_output_details()[0]["index"]
        self.crop = None      # (x0, y0, kenar); None = tum kare
        self.smoothed = None

    def __call__(self, frame):
        h, w = frame.shape[:2]
        x0, y0, side = self.crop if self.crop else (0, 0, max(h, w))
        region = np.zeros((side, side, 3), dtype=np.uint8)  # kare disi = siyah dolgu
        fx0, fy0, fx1, fy1 = max(0, x0), max(0, y0), min(w, x0 + side), min(h, y0 + side)
        if fx1 > fx0 and fy1 > fy0:
            region[fy0 - y0:fy1 - y0, fx0 - x0:fx1 - x0] = frame[fy0:fy1, fx0:fx1]
        img = cv2.resize(cv2.cvtColor(region, cv2.COLOR_BGR2RGB), (self.size, self.size))
        self.it.set_tensor(self.in_idx, np.expand_dims(img, 0).astype(self.in_dtype))
        self.it.invoke()
        out = self.it.get_tensor(self.out_idx)[0, 0]  # (17,3): y, x, skor (0-1)

        kps = np.empty((17, 3), dtype=np.float32)
        kps[:, 0] = x0 + out[:, 1] * side
        kps[:, 1] = y0 + out[:, 0] * side
        kps[:, 2] = out[:, 2]
        kps = self._smooth(kps)
        self._update_crop(kps, w, h)
        return kps

    def _smooth(self, kps):
        """Ussel yumusatma: model titresimini azaltir. Dusuk skorlu eklem gecmisi bozmaz."""
        a = CFG["SMOOTH"]
        if self.smoothed is None or a <= 0:
            self.smoothed = kps.copy()
            return kps
        out = kps.copy()
        good = (kps[:, 2] > CFG["SCORE_MIN"]) & (self.smoothed[:, 2] > CFG["SCORE_MIN"])
        out[good, :2] = a * self.smoothed[good, :2] + (1 - a) * kps[good, :2]
        self.smoothed = out
        return out

    def _update_crop(self, kps, w, h):
        ok = kps[:, 2] > CFG["SCORE_MIN"]
        if kps[TORSO, 2].min() < CFG["SCORE_MIN"] or ok.sum() < 6:
            self.crop = None  # kisi kayboldu -> bir sonraki karede tum kareye bak
            return
        pts = kps[ok, :2]
        cx, cy = pts.mean(axis=0)
        ext = np.abs(pts - [cx, cy]).max() * 2 * 1.4   # %40 pay (hizli harekette kacmasin)
        side = int(min(max(ext, 0.35 * max(w, h)), max(w, h)))
        self.crop = (int(cx - side / 2), int(cy - side / 2), side)

    def reset(self):
        self.crop, self.smoothed = None, None


# =====================================================================
# Ozellik cikarimi
# =====================================================================
class Features:
    def __init__(self):
        self.body_len = None   # omuz-kalca mesafesi (px), dikken guncellenir
        self.hist = deque()    # (t, kalca_y, aci)
        self.pts = deque()     # (t, (17,2), gorunmeyen = nan)

    def reset(self):
        self.hist.clear()
        self.pts.clear()

    def update(self, t, kps):
        c = CFG
        f = dict(visible=False, angle=None, v_down=None, peak_v=0.0, motion=None,
                 aspect=None, was_upright=False, lying=False, upright=False)
        ok = kps[:, 2] > c["SCORE_MIN"]

        if ok.sum() >= 6:
            p = kps[ok, :2]
            f["aspect"] = float(np.ptp(p[:, 0]) / max(np.ptp(p[:, 1]), 1.0))

        if kps[TORSO, 2].min() >= c["SCORE_MIN"]:
            f["visible"] = True
            S = (kps[5, :2] + kps[6, :2]) / 2
            H = (kps[11, :2] + kps[12, :2]) / 2
            dx, dy = abs(S[0] - H[0]), abs(H[1] - S[1])   # goruntu y'si asagi dogru artar
            ang = math.degrees(math.atan2(dx, dy))
            L = float(np.hypot(dx, dy))
            if self.body_len is None:
                self.body_len = L
            elif ang < c["UPRIGHT_DEG"]:
                self.body_len = 0.9 * self.body_len + 0.1 * L
            f["angle"] = ang
            self.hist.append((t, float(H[1]), ang))

        # yatay / dik karari (aci yoksa kutu oranina bak)
        if f["angle"] is not None:
            f["lying"] = f["angle"] > c["LYING_DEG"]
            f["upright"] = f["angle"] < c["UPRIGHT_DEG"]
        elif f["aspect"] is not None:
            f["lying"] = f["aspect"] > c["LYING_ASPECT"]

        while self.hist and t - self.hist[0][0] > c["FALL_WINDOW_S"] + 0.5:
            self.hist.popleft()

        if self.body_len and len(self.hist) > 2:
            L, h = self.body_len, list(self.hist)
            ti, yi, _ = h[-1]
            prev = [e for e in h if ti - e[0] >= 0.2]
            if prev:
                tj, yj, _ = prev[-1]
                f["v_down"] = (yi - yj) / (L * (ti - tj))
            recent = [e for e in h if t - e[0] <= c["FALL_WINDOW_S"]]
            for i, (ti, yi, _) in enumerate(recent):          # pencere icindeki tepe hiz
                for tj, yj, _ in reversed(recent[:i]):
                    if ti - tj >= 0.2:
                        f["peak_v"] = max(f["peak_v"], (yi - yj) / (L * (ti - tj)))
                        break
            f["was_upright"] = any(a < c["UPRIGHT_DEG"] for _, _, a in recent)

        arr = np.where(ok[:, None], kps[:, :2], np.nan)
        self.pts.append((t, arr))
        while self.pts and t - self.pts[0][0] > 1.0:
            self.pts.popleft()
        if self.body_len and len(self.pts) > 2 and t - self.pts[0][0] > 0.5:
            d = np.linalg.norm(self.pts[-1][1] - self.pts[0][1], axis=1)
            if np.any(~np.isnan(d)):
                f["motion"] = float(np.nanmean(d)) / self.body_len
        return f


# =====================================================================
# Dusme algilayici (durum makinesi)
# =====================================================================
class FallDetector:
    """
    Kullanim:
        det = FallDetector(on_event=fonksiyon)   # fonksiyon(eski, yeni, sebep, t)
        det.step(t, features)                    # her karede
        det.confirm_ok(t) / det.request_help(t)  # tuslardan (ileride MCU'dan Bridge ile)
    """

    def __init__(self, on_event=None):
        self.features = Features()
        self.state, self.since, self.reason = "IZLEME", time.time(), ""
        self.still_since = self.lying_since = self.upright_since = None
        self.on_event = on_event or (lambda old, new, why, t: None)

    def _go(self, new, t, why):
        old = self.state
        self.state, self.since, self.reason = new, t, why
        self.still_since = self.lying_since = self.upright_since = None
        if new in ("IZLEME", "KURTARMA"):
            self.features.reset()
        self.on_event(old, new, why, t)

    # --- dis girdiler ---
    def confirm_ok(self, t):
        if self.state in ("DUSME_SUPHESI", "ONAY_BEKLENIYOR", "ACIL"):
            self._go("KURTARMA", t, "Iyiyim")

    def request_help(self, t):
        if self.state != "ACIL":
            self._go("ACIL", t, "manuel yardim istegi")

    def remaining(self, t):
        return max(0.0, CFG["CONFIRM_S"] - (t - self.since)) \
            if self.state == "ONAY_BEKLENIYOR" else None

    # --- her kare ---
    def update(self, t, kps):
        f = self.features.update(t, kps)
        self.step(t, f)
        return f

    def step(self, t, f):
        c, st = CFG, self.state
        still = f["motion"] is not None and f["motion"] < c["STILL_M"]

        if st == "IZLEME":
            if f["lying"] and f["was_upright"] and f["peak_v"] > c["V_THRESH"]:
                self._go("DUSME_SUPHESI", t, f"tepe hiz {f['peak_v']:.2f} L/s")
            elif f["lying"] and still:
                self.lying_since = self.lying_since or t
                if t - self.lying_since >= c["LYING_STILL_S"]:
                    self._go("ONAY_BEKLENIYOR", t, "yerde uzun hareketsizlik")
            else:
                self.lying_since = None

        elif st == "DUSME_SUPHESI":
            if f["upright"]:
                self.upright_since = self.upright_since or t
                if t - self.upright_since >= c["STAND_UP_S"]:
                    return self._go("IZLEME", t, "kalkti")
            else:
                self.upright_since = None
            # kisi gorunmuyorsa (ornegin mobilya arkasina dustu) hareketsiz say
            if still or not f["visible"]:
                self.still_since = self.still_since or t
                if t - self.still_since >= c["STILL_AFTER_FALL_S"]:
                    return self._go("ONAY_BEKLENIYOR", t, "dusme + hareketsizlik")
            else:
                self.still_since = None
            if t - self.since >= c["SUSPECT_MAX_S"]:
                self._go("ONAY_BEKLENIYOR", t, "dusme sonrasi kalkamadi")

        elif st == "ONAY_BEKLENIYOR":
            if t - self.since >= c["CONFIRM_S"]:
                self._go("ACIL", t, "onay gelmedi")

        elif st == "KURTARMA":
            if f["upright"]:
                self.upright_since = self.upright_since or t
            if (self.upright_since and t - self.upright_since >= 3.0) or \
                    t - self.since >= c["RECOVERY_S"]:
                self._go("IZLEME", t, "izlemeye donuldu")


# =====================================================================
# Hata ayiklama goruntusu (--view): iskelet + durum, tarayicida MJPEG
# Gercek sistemde kapali. Sadece gelistirme sirasinda gormek icin.
# =====================================================================
EDGES = [(5, 6), (5, 7), (7, 9), (6, 8), (8, 10), (5, 11), (6, 12), (11, 12),
         (11, 13), (13, 15), (12, 14), (14, 16), (0, 5), (0, 6)]
STATE_COLORS = {"IZLEME": (0, 180, 0), "DUSME_SUPHESI": (0, 200, 255),
                "ONAY_BEKLENIYOR": (0, 140, 255), "ACIL": (0, 0, 255),
                "KURTARMA": (255, 200, 0)}


def draw_debug(frame, kps, f, state, crop, line2):
    img = frame.copy()
    smin = CFG["SCORE_MIN"]
    for a, b in EDGES:
        if kps[a, 2] > smin and kps[b, 2] > smin:
            cv2.line(img, tuple(kps[a, :2].astype(int)), tuple(kps[b, :2].astype(int)),
                     (0, 255, 0), 2)
    for x, y, s in kps:
        if s > smin:
            cv2.circle(img, (int(x), int(y)), 4, (0, 0, 255), -1)
    if crop:
        x0, y0, side = crop
        cv2.rectangle(img, (x0, y0), (x0 + side, y0 + side), (120, 120, 120), 1)
    w = img.shape[1]
    cv2.rectangle(img, (0, 0), (w, 52), (0, 0, 0), -1)
    cv2.putText(img, state, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                STATE_COLORS.get(state, (255, 255, 255)), 2)
    cv2.putText(img, line2, (8, 44), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (220, 220, 220), 1)
    return img


class DebugView:
    def __init__(self, port):
        self.jpg = None
        self.cond = threading.Condition()
        view = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path == "/":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(b"<html><body style='margin:0;background:#111;"
                                     b"text-align:center'><img src='/stream' "
                                     b"style='max-width:100%'></body></html>")
                    return
                if self.path != "/stream":
                    return self.send_error(404)
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.end_headers()
                try:
                    while True:
                        with view.cond:
                            view.cond.wait(timeout=2)
                            jpg = view.jpg
                        if jpg:
                            self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
                                             + jpg + b"\r\n")
                except (BrokenPipeError, ConnectionResetError):
                    pass

        srv = ThreadingHTTPServer(("0.0.0.0", port), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()

    def push(self, img):
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
        if ok:
            with self.cond:
                self.jpg = buf.tobytes()
                self.cond.notify_all()


# =====================================================================
# Tek basina test calistirma
# =====================================================================
def fmt(x, nd=2):
    return "-" if x is None else f"{x:.{nd}f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cam", type=int, default=-1, help="-1 = USB kamerayi isminden otomatik bul")
    ap.add_argument("--model", default="movenet_lightning_int8.tflite")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--log", action="store_true", help="kare basina olcumleri logs/ altina CSV yaz")
    ap.add_argument("--view", action="store_true", help="iskelet+durum goruntusunu tarayiciya yayinla")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    view = DebugView(args.port) if args.view else None

    cam = Camera(args.cam)
    pose = PoseEstimator(args.model, args.threads)

    def on_event(old, new, why, t):
        print(f">>> {time.strftime('%H:%M:%S', time.localtime(t))}  {old} -> {new}  ({why})")
        if new == "IZLEME":
            pose.reset()

    det = FallDetector(on_event)

    # terminalden "ok" / "help" (MCU baglanana kadar)
    cmds = deque()

    def stdin_reader():
        for line in sys.stdin:
            cmds.append(line.strip().lower())
    threading.Thread(target=stdin_reader, daemon=True).start()

    writer = None
    if args.log:
        os.makedirs("logs", exist_ok=True)
        path = time.strftime("logs/olcum_%Y%m%d_%H%M%S.csv")
        writer = csv.writer(open(path, "w", newline=""), lineterminator="\n")
        writer.writerow(["t", "state", "visible", "angle", "v_down", "peak_v", "motion",
                         "aspect", "lying", "upright"])
        print(f"Kayit: {path}")

    if view:
        print(f"Goruntu: http://<kart-ip>:{args.port}")
    print("Hazir. 'ok' + Enter = Iyiyim, 'help' + Enter = Yardim, Ctrl+C = cikis")
    last_t, n, t0, ms_sum = 0.0, 0, time.time(), 0.0
    try:
        while True:
            frame, ft = cam.latest()
            if frame is None or ft == last_t:
                time.sleep(0.002)
                continue
            last_t = ft

            while cmds:
                c = cmds.popleft()
                if c == "ok":
                    det.confirm_ok(ft)
                elif c == "help":
                    det.request_help(ft)

            crop_used = pose.crop
            t1 = time.perf_counter()
            kps = pose(frame)
            ms_sum += (time.perf_counter() - t1) * 1000
            f = det.update(ft, kps)
            n += 1

            if writer:
                writer.writerow([f"{ft:.3f}", det.state, int(f["visible"]), fmt(f["angle"], 1),
                                 fmt(f["v_down"], 3), fmt(f["peak_v"], 3), fmt(f["motion"], 4),
                                 fmt(f["aspect"], 3), int(f["lying"]), int(f["upright"])])

            if view:
                rem = det.remaining(ft)
                view.push(draw_debug(
                    frame, kps, f, det.state + ("" if rem is None else f"  ({rem:.0f} sn)"),
                    crop_used, f"aci {fmt(f['angle'], 0)}  hiz {fmt(f['v_down'])}  "
                               f"tepe {fmt(f['peak_v'])}  hareket {fmt(f['motion'], 3)}"))

            el = time.time() - t0
            if el >= 1.0:
                rem = det.remaining(ft)
                print(f"{n / el:4.1f} FPS | {ms_sum / n:4.1f} ms | {det.state:<16}"
                      f"{'' if rem is None else f'({rem:.0f} sn) '}"
                      f"| aci {fmt(f['angle'], 0):>3} | hiz {fmt(f['v_down']):>5} | "
                      f"tepe {fmt(f['peak_v']):>5} | hareket {fmt(f['motion'], 3):>5} | "
                      f"en/boy {fmt(f['aspect'])}")
                n, t0, ms_sum = 0, time.time(), 0.0
    except KeyboardInterrupt:
        print("\nKapatiliyor.")


if __name__ == "__main__":
    main()
