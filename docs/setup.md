# Setup on the UNO Q (also after a reflash)

A reflash wipes `~/resq` and `~/.venv`, so redo these steps.

## 1. MCU sketch (App Lab)
1. App Lab → **Apps → +** → name it `ResQ`.
2. Copy `app/sketch/sketch.ino` to `sketch/sketch.ino` and `app/python/main.py` to `python/main.py`
   (the App Lab Python part only keeps the app running; vision runs outside App Lab).
3. **Run**. You should hear one short beep and the green LED blinks at 1 Hz
   (= MCU running, Linux program not started yet).
4. Run at startup: click the arrow (▼) next to **Run** and switch **Run at startup** ON.
   A **DEFAULT** badge appears next to the app; the MCU sketch then starts on every boot.
   If the toggle is not in your App Lab version, use the CLI over SSH (this is what worked for us):
   `arduino-app-cli app list` → `arduino-app-cli properties set default user:resq-1`

## 2. Linux program (over SSH from your PC: `ssh arduino@<board-ip>`)
Use SSH, not the App Lab terminal: the App Lab terminal does not pass the sudo password correctly.
```bash
mkdir -p ~/resq/logs && cd ~/resq
# from the PC (repo folder):  scp -r linux/* linux/.env.example arduino@<board-ip>:~/resq/
wget -O ~/resq/movenet_lightning_int8.tflite "https://tfhub.dev/google/lite-model/movenet/singlepose/lightning/tflite/int8/4?lite-format=tflite"

sudo apt install -y python3.13-venv                 # missing after a reflash
sudo usermod -aG arduino-router arduino             # access to the Bridge socket; log out + in
python3 -m venv ~/.venv
source ~/.venv/bin/activate
pip install -r requirements.txt
cp .env.example .env && nano .env  # optional: Telegram token / chat id, room name
```

## 3. Test
```bash
cd ~/resq && source ~/.venv/bin/activate
python resq_vision.py --view       # vision only, skeleton at http://<board-ip>:8000
python resq_main.py --view         # full system with the MCU (camera found automatically; force with --cam N)
```
Expected: "Sistem aktif." plays, LED becomes solid, terminal prints `MCU bagli`.
Typing `ok` / `help` + Enter in the terminal simulates the remote.

## 4. Autostart for the demo
```bash
sudo cp ~/resq/resq.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now resq
journalctl -u resq -f
```

## LED / sound meaning
| LED | Meaning |
|---|---|
| Solid | Monitoring (IZLEME) or user confirmed OK (KURTARMA) |
| 2 Hz blink + one beep | Fall suspected (DUSME_SUPHESI) |
| 4 Hz blink + `0002.mp3` every 10 s | Waiting for C / B (ONAY_BEKLENIYOR) |
| 4 Hz blink + siren + `0003.mp3` | Emergency (ACIL) |
| 1 Hz blink | Camera fault (ARIZA) or Linux program not running |

The service starts the program on every boot (camera is found by name, so the changing /dev/videoN number does not matter)
and restarts it 3 s after a crash. Together with "Run at startup" in App Lab, the board works without a PC.
Stop / start by hand: `sudo systemctl stop resq` / `sudo systemctl start resq`.
While the service runs, do not start `resq_main.py` by hand at the same time (the camera can only be opened once).

## 5. Telegram (optional)
1. Telegram → @BotFather → `/newbot` → copy the token.
2. Everyone who should get alerts sends `/start` to the bot (or add the bot to a group and write a message there).
3. Easiest setup, from the Windows PC: double-click `linux/TELEGRAM_KUR.bat`. It copies `resq_main.py` and
   `telegram_kur.py` to the board (old `resq_main.py` is kept as `resq_main.py.yedek`), asks for the token without
   showing it, lists the people/groups that wrote to the bot, sends a test message, writes `~/resq/.env` (mode 600)
   and restarts the service.
   Manual alternative on the board: `python3 ~/resq/telegram_kur.py`, then `sudo systemctl restart resq`.
4. `TELEGRAM_CHAT_ID` may hold several ids separated by commas. Messages are queued and retried until the
   internet is back; a wrong token / chat id is reported in the log (`journalctl -u resq -f`).
5. Test: press B on the remote → a "ResQ ACİL" message should arrive. Never commit `.env`.
