# UNO Q Home Safety – AI Fall Detection

Camera-based fall detection prototype on **Arduino UNO Q** (Arduino UNO Q Türkiye İnovasyon Proje Yarışması).

- **Linux side (QRB2210):** USB webcam + AI pose / fall detection.
- **MCU side (STM32U585):** 433 MHz remote input, DFPlayer voice prompts, buzzer, status LED.

After a fall is detected the system asks the user to press **C** (I'm OK) or **B** (Help) on the wireless remote.
No answer before the timeout is treated as "Help".

## Repository layout
```
app/                    Arduino App Lab app (loads the MCU sketch)
  app.yaml
  sketch/sketch.ino     MCU: remote, DFPlayer, buzzer, LED, link watchdog
  python/main.py        keeps the App Lab app running
linux/                  runs in ~/resq on the board (outside App Lab)
  resq_main.py          main program: vision + MCU link + Telegram + event log
  resq_vision.py        camera, MoveNet pose, features, fall state machine
  requirements.txt
  .env.example          Telegram / room settings template
  resq.service          systemd autostart
audio/                  voice prompts (microSD) + generator script
HANDOFF.md              full project context, current status, open issues (read first)
docs/
  ResQ_documentation.pdf  full documentation (overview, wiring, setup, usage, troubleshooting)
  schematic.svg/.png    wiring diagram
  wiring.md             pin map and wiring notes
  setup.md              installation on the UNO Q (also after a reflash)
```

## How it works
1. `resq_vision.py`: USB camera → MoveNet Lightning (int8) → torso angle, hip drop speed, motion.
   States: IZLEME → DUSME_SUPHESI → ONAY_BEKLENIYOR → ACIL → KURTARMA → IZLEME
   (also: lying still on the floor for 60 s → ONAY_BEKLENIYOR).
2. `resq_main.py` sends the state to the MCU every 0.5 s (`resq_update`, also the heartbeat).
3. The MCU plays the prompts and sounds for each state; remote presses go back as `resq_button` ("ok" / "help").
4. ACIL and camera faults send a Telegram message (text only, no images). Every state change is logged to `logs/olaylar.csv`.
5. If the Linux program stops, the MCU notices within 5 s, blinks the LED and keeps the remote working locally (B = siren, C = stop).

The MoveNet model file (`movenet_lightning_int8.tflite`) is not included; place it next to `resq_main.py`.

## Bill of materials
| Part | Link |
|---|---|
| Arduino UNO Q 4GB | https://www.robotistan.com/arduino-uno-q-4gb-en |
| Rapoo C260 1080p USB webcam | https://www.amazon.com.tr/dp/B08J4G4VHY |
| ORICO PAPW2AC-C3-015-WH USB-C hub (PD 100 W) | https://www.amazon.com.tr/dp/B0CHZ13LK5 |
| 433 MHz 4-channel RF remote (from the Elektrovadi kit) | https://www.elektrovadi.com/urun/4-kanal-433mhz-rf-kablosuz-kontrol-modulu-alici-verici |
| QIACHIP RX480E-4 433 MHz learning receiver | https://www.komponentci.net/rx480-e-4-kanal-433mhz-rf-alici-pmu9711 |
| GP 27A 12 V battery | https://www.robotistan.com/gp-12v-super-alkalin-27a-mn27-pil-gp27a |
| DFPlayer Mini MP3 module | https://www.robotistan.com/dfplayer-mini-arduino-mp3-modul |
| Speaker 8 Ω 3 W 40 mm | https://www.motorobit.com/hoparlor-8-ohm-3w-40mm |
| Buzzer module (sold as active, behaves as passive; driven with a square wave) | https://www.robotistan.com/buzzer-modul |
| Breadboard 400 points | https://www.robotistan.com/orta-boy-breadboard |
| microSD card, green LED, 1 × 1 kΩ, 1 × 330 Ω, jumpers | – |

## Secrets
Do not commit API keys or tokens (e.g. Telegram bot token). Put them in `~/resq/.env` (see `linux/.env.example`; `.env` is ignored by git).
