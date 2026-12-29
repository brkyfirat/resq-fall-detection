import os
HERE = os.path.dirname(os.path.abspath(__file__))
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
                                Image, PageBreak, KeepTogether)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

F = "/usr/share/fonts/truetype/dejavu/"
pdfmetrics.registerFont(TTFont("DV", F + "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("DVB", F + "DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("DVM", F + "DejaVuSansMono.ttf"))
from reportlab.lib.fonts import addMapping
addMapping("DV", 0, 0, "DV"); addMapping("DV", 1, 0, "DVB")

TEAL = colors.HexColor("#0F6E56")
LIGHT = colors.HexColor("#E1F5EE")
GRAY = colors.HexColor("#555555")

body = ParagraphStyle("b", fontName="DV", fontSize=10.5, leading=15, spaceAfter=6)
small = ParagraphStyle("s", parent=body, fontSize=9.5, leading=13)
cell = ParagraphStyle("c", parent=body, fontSize=9.5, leading=12.5, spaceAfter=0)
cellb = ParagraphStyle("cb", parent=cell, fontName="DVB")
h1 = ParagraphStyle("h1", fontName="DVB", fontSize=16, leading=20, textColor=TEAL, spaceBefore=10, spaceAfter=8)
h2 = ParagraphStyle("h2", fontName="DVB", fontSize=12.5, leading=16, textColor=TEAL, spaceBefore=8, spaceAfter=5)
title = ParagraphStyle("t", fontName="DVB", fontSize=24, leading=29, textColor=TEAL, spaceAfter=6)
sub = ParagraphStyle("st", fontName="DV", fontSize=12, leading=17, textColor=GRAY, spaceAfter=14)
code = ParagraphStyle("code", fontName="DVM", fontSize=8.8, leading=12, backColor=colors.HexColor("#F3F3F3"),
                      borderPadding=5, leftIndent=4, rightIndent=4, spaceBefore=3, spaceAfter=8)
bullet = ParagraphStyle("bl", parent=body, leftIndent=12, bulletIndent=2, spaceAfter=3)


def P(t, s=body): return Paragraph(t, s)
def B(items): return [Paragraph(i, bullet, bulletText="•") for i in items]
def C(t): return Paragraph(t.replace("\n", "<br/>"), code)


def table(rows, widths, header=True):
    data = [[Paragraph(str(c), cellb if (header and r == 0) else cell) for c in row]
            for r, row in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    st = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#BBBBBB")),
          ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if header:
        st.append(("BACKGROUND", (0, 0), (-1, 0), LIGHT))
    t.setStyle(TableStyle(st))
    return t


def footer(c, d):
    c.saveState()
    c.setFont("DV", 8); c.setFillColor(GRAY)
    c.drawString(18 * mm, 10 * mm, "ResQ – AI fall detection on Arduino UNO Q – Documentation")
    c.drawRightString(A4[0] - 18 * mm, 10 * mm, f"{d.page}")
    c.restoreState()


W = A4[0] - 36 * mm
s = []
s += [P("ResQ", title),
      P("AI fall detection with a voice-guided wireless remote on Arduino UNO Q<br/>Project documentation", sub)]

s += [P("1. Overview", h1),
      P("ResQ watches a room with an ordinary USB camera and detects falls with on-device pose estimation. "
        "When a fall is detected, it asks out loud whether the person is OK. The person answers with a "
        "433 MHz wireless remote: <b>C</b> = I'm OK, <b>B</b> = Help. If help is requested or no answer comes "
        "within 30 seconds, a siren sounds and family or caregivers get a Telegram message."),
      P("All video processing runs on the board. No images are stored or sent; notifications are text only.")]

s += [P("2. Architecture", h1),
      P("ResQ uses both processors of the UNO Q. They communicate over the App Lab Bridge "
        "(arduino-router, MessagePack-RPC)."),
      table([["Part", "Runs on", "Responsibility"],
             ["Vision + logic", "Linux (Qualcomm QRB2210)",
              "USB camera → MoveNet SinglePose Lightning (int8) at ~20–23 FPS → features → fall state machine. "
              "Telegram alerts, event log, camera fault detection."],
             ["Real-time I/O", "MCU (STM32U585)",
              "433 MHz remote, voice prompts (DFPlayer Mini), buzzer siren, status LED, link watchdog."]],
            [32 * mm, 42 * mm, W - 74 * mm]),
      Spacer(1, 6),
      C("USB camera ─► Linux: resq_main.py + resq_vision.py\n"
        "                 │  every 0.5 s: resq_update(state)   (also the heartbeat)\n"
        "                 ▼\n"
        "              MCU: sketch.ino ─► DFPlayer (voice), buzzer, LED\n"
        "                 ▲\n"
        "                 │  resq_button(\"ok\" | \"help\")  ◄── RX480E receiver ◄── remote"),
      P("Fall features (resq_vision.py): torso angle (shoulder mid-point to hip mid-point, 0° upright, "
        "90° horizontal), hip drop speed normalised to body length, motion over the last second, and the "
        "keypoint bounding-box aspect ratio as a fallback when the torso is not visible.")]

s += [P("States", h2),
      table([["Code", "State", "Trigger", "Device behaviour"],
             ["0", "MONITORING", "normal", "LED solid; \"Sistem aktif.\" at start-up"],
             ["1", "FALL SUSPECTED", "fast hip drop + body horizontal", "one beep, LED 2 Hz"],
             ["2", "WAITING FOR ANSWER", "no stand-up / still for 5 s, or still on the floor for 60 s",
              "3 beeps + prompt 0002 every 10 s, LED 4 Hz"],
             ["3", "EMERGENCY", "B pressed or no answer in 30 s", "siren + prompt 0003 every 15 s, Telegram alert"],
             ["4", "RECOVERY", "C pressed", "prompt 0004 once, back to monitoring"],
             ["5", "FAULT", "camera gives no frames for 3 s", "LED 1 Hz, beep every 30 s, Telegram warning"]],
            [15 * mm, 36 * mm, 52 * mm, W - 103 * mm]),
      Spacer(1, 6),
      P("Safety behaviour", h2)]
s += B(["If the Linux program stops, the MCU notices within 5 s and enters its own fault mode. "
        "The remote keeps working: B starts a local siren, C stops it.",
        "B works as a panic button at any time, not only after a fall.",
        "Telegram messages are queued and retried until the internet is back.",
        "At start-up the camera gets a 10 s grace period, so no false fault alarm is sent while it opens."])

s += [P("3. Hardware", h1),
      Image(os.path.join(HERE, "schematic.png"), width=W * 0.78, height=W * 0.78 * 870 / 680),
      P("Wiring diagram (docs/schematic.png).", small)]

s += [KeepTogether([P("Pin map", h2),
      table([["UNO Q pin", "Connected to"],
             ["5V", "DFPlayer VCC"],
             ["3V3", "Buzzer module VCC, RX480E receiver +V"],
             ["GND", "All module grounds, LED resistor"],
             ["D0 (RX)", "DFPlayer TX"],
             ["D1 (TX)", "DFPlayer RX through 1 kΩ"],
             ["D2", "RX480E D0 = remote C (I'm OK), direct"],
             ["D3", "RX480E D3 = remote B (Help), direct"],
             ["D5", "Buzzer module I/O (driven with a square wave)"],
             ["D9", "Green LED anode; cathode → 330 Ω → GND"]],
            [30 * mm, W - 30 * mm])]),
      Spacer(1, 6)]
s += B(["Power: 5 V / 3 A USB-C PD adapter → USB-C hub (PD input) → UNO Q. The camera connects to the hub.",
        "DFPlayer SPK1 / SPK2 go only to the 8 Ω speaker. Never connect either of them to GND.",
        "RX480E is powered from 3V3, so its outputs are 3.3 V logic and need no voltage divider.",
        "Antenna: a ~17 cm straight wire on the receiver's ANT pad."])

s += [P("Bill of materials", h2),
      table([["Part", "Qty", "Source"],
             ["Arduino UNO Q 4GB", "1", "robotistan.com/arduino-uno-q-4gb-en"],
             ["Rapoo C260 1080p USB webcam", "1", "amazon.com.tr/dp/B08J4G4VHY"],
             ["ORICO USB-C hub, PD 100 W", "1", "amazon.com.tr/dp/B0CHZ13LK5"],
             ["QIACHIP RX480E-4 433 MHz learning receiver", "1", "komponentci.net"],
             ["433 MHz 4-button RF remote", "1", "elektrovadi.com"],
             ["GP 27A 12 V battery", "1", "robotistan.com/gp-12v-super-alkalin-27a-mn27-pil-gp27a"],
             ["DFPlayer Mini MP3 module", "1", "robotistan.com/dfplayer-mini-arduino-mp3-modul"],
             ["Speaker 8 Ω 3 W 40 mm", "1", "motorobit.com/hoparlor-8-ohm-3w-40mm"],
             ["Buzzer module", "1", "robotistan.com/buzzer-modul"],
             ["Breadboard 400 points", "1", "robotistan.com/orta-boy-breadboard"],
             ["microSD card ≤32 GB, green LED, 1 kΩ, 330 Ω, jumpers", "–", "–"]],
            [70 * mm, 12 * mm, W - 82 * mm])]

s += [P("4. Software", h1),
      table([["File", "Purpose"],
             ["app/sketch/sketch.ino", "MCU: state display, remote input, DFPlayer (raw serial), siren, LED, watchdog"],
             ["app/python/main.py", "Keeps the App Lab app running (vision runs outside App Lab)"],
             ["linux/resq_main.py", "Main program: vision + Bridge link + Telegram + event log (logs/olaylar.csv)"],
             ["linux/resq_vision.py", "Camera (auto-detected by name), MoveNet, features, fall state machine, --view"],
             ["linux/arduino/router_bridge.py", "Bridge client for the arduino-router socket"],
             ["linux/telegram_kur.py, TELEGRAM_KUR.bat", "Telegram setup wizard (writes ~/resq/.env)"],
             ["linux/resq.service", "systemd autostart"],
             ["audio/sd_card/mp3/", "Voice prompts for the microSD card"]],
            [62 * mm, W - 62 * mm]),
      Spacer(1, 6),
      P("Voice prompts (Turkish)", h2),
      table([["File", "Text", "Meaning"],
             ["0001.mp3", "Sistem aktif.", "System active"],
             ["0002.mp3", "Düşme algılandı. İyiyseniz C tuşuna, yardım gerekiyorsa B tuşuna basın.",
              "Fall detected. Press C if you are OK, B if you need help."],
             ["0003.mp3", "Yardım çağrılıyor.", "Calling for help"],
             ["0004.mp3", "İyi olduğunuz kaydedildi, alarm iptal.", "Marked as OK, alarm cancelled"]],
            [22 * mm, 80 * mm, W - 102 * mm]),
      Spacer(1, 6),
      P("Why vision runs outside App Lab: the MoveNet runtime (ai-edge-litert) did not run inside App Lab's "
        "Python container, so the vision program runs in a Python virtual environment on the board as a "
        "systemd service. The App Lab app runs the MCU sketch. Both start automatically at boot.", small)]

s += [P("5. Setup", h1)]
steps = [
    ("microSD", "Format FAT32 (≤32 GB) and copy the <font face='DVM'>mp3</font> folder (0001–0004.mp3) to the root."),
    ("Receiver pairing", "Press the RX480E button once (LED on), then press a remote button: the LED blinks when "
     "the remote is learned. One button teaches the whole remote. Hold the button ~8 s to erase."),
    ("MCU", "In App Lab, create or import the ResQ app and press Run. Make it the default app so it starts "
     "at boot (Run at startup, or <font face='DVM'>arduino-app-cli properties set default user:resq-1</font>)."),
    ("Linux side", "Over SSH (not the App Lab terminal), copy the linux/ files to ~/resq and install:"),
]
for n, (t, d) in enumerate(steps, 1):
    s.append(P(f"<b>{n}. {t}.</b> {d}"))
s.append(C("sudo apt install -y python3.13-venv\n"
           "sudo usermod -aG arduino-router arduino      # Bridge socket access, then log in again\n"
           "python3 -m venv ~/.venv && source ~/.venv/bin/activate\n"
           "cd ~/resq && pip install -r requirements.txt\n"
           "wget -O movenet_lightning_int8.tflite \\\n"
           "  \"https://tfhub.dev/google/lite-model/movenet/singlepose/lightning/tflite/int8/4?lite-format=tflite\"\n"
           "sudo timedatectl set-timezone Europe/Istanbul"))
s.append(P("<b>5. Autostart.</b>"))
s.append(C("sudo cp ~/resq/resq.service /etc/systemd/system/\n"
           "sudo systemctl daemon-reload && sudo systemctl enable --now resq\n"
           "journalctl -u resq -f       # live log"))
s.append(P("<b>6. Telegram (optional).</b> Create a bot with @BotFather, send /start to it from every phone "
           "that should receive alerts (or use a group), then run <font face='DVM'>TELEGRAM_KUR.bat</font> on "
           "the PC or <font face='DVM'>python3 ~/resq/telegram_kur.py</font> on the board. The token is stored only "
           "in ~/resq/.env on the board and is never committed."))

s += [P("6. Using ResQ", h1)]
s += B(["Plug in the power. After about 1–2 minutes the board says \"Sistem aktif\" and the green LED stays on.",
        "After a fall the device asks out loud. Press <b>C</b> if you are OK, <b>B</b> for help. "
        "No answer within 30 s calls for help automatically.",
        "Press <b>B</b> at any time to call for help.",
        "LED: solid = monitoring, 2 Hz = fall suspected, 4 Hz = waiting / emergency, 1 Hz = fault.",
        "Live skeleton view for testing and demos: <font face='DVM'>http://&lt;board-ip&gt;:8000</font>."])

s += [P("7. Troubleshooting", h1),
      table([["Symptom", "Check"],
             ["No sound", "microSD file names (/mp3/0001.mp3 …), FAT32, DFPlayer TX/RX wiring and the 1 kΩ resistor"],
             ["\"Camera not found\" / FAULT", "Camera plugged into the hub, hub powered. The camera is found by name; "
              "list devices with: for d in /sys/class/video4linux/video*; do echo $d $(cat $d/name); done"],
             ["\"method resq_update not available\"", "The MCU sketch is not running: run the ResQ app in App Lab "
              "and make it the default app"],
             ["Bridge connect fails (PermissionError)", "User not in the arduino-router group: usermod, then log in again"],
             ["Remote does nothing", "Re-pair the RX480E (hold button ~8 s, then learn again); check 3V3/GND and the antenna"],
             ["No Telegram message", "Board needs internet; look for errors with journalctl -u resq -f; rerun telegram_kur.py"],
             ["sudo rejects the password", "Use SSH from the PC instead of the App Lab terminal; type the password, do not paste several lines"]],
            [50 * mm, W - 50 * mm])]

doc = SimpleDocTemplate(os.path.join(HERE, "ResQ_documentation.pdf"), pagesize=A4,
                        leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
                        title="ResQ – Documentation", author="ResQ team")
doc.build(s, onFirstPage=footer, onLaterPages=footer)
print("ok")
