// ResQ – MCU side (STM32U585 on Arduino UNO Q)
//
// Linux (~/resq/resq_main.py) decides the state; the MCU only shows it:
//   Linux -> MCU : resq_update(state_code)   every 0.5 s (also the heartbeat)
//   MCU -> Linux : resq_button("ok" | "help") when a remote button is pressed
//
// State codes (same as STATE_CODES in resq_main.py):
//   0 IZLEME           monitoring            LED solid
//   1 DUSME_SUPHESI    fall suspected        LED 2 Hz blink, one short beep
//   2 ONAY_BEKLENIYOR  waiting for answer    beeps + 0002.mp3 every 10 s, LED fast
//   3 ACIL             emergency             siren + 0003.mp3 every 15 s, LED fast
//   4 KURTARMA         user said OK          0004.mp3 once, LED solid
//   5 ARIZA            camera fault          LED 1 Hz blink, short beep every 30 s
// If no resq_update arrives for 5 s, the MCU enters its own fault mode
// (Linux program stopped). In that mode button B still starts a local siren
// and button C stops it, so the remote keeps working without Linux.
//
// Pins (docs/wiring.md):
//   D0/D1 DFPlayer (Serial1, RX via 1k)   D2 remote C "OK"   D3 remote B "Help"
//   D5 buzzer I/O                          D9 green LED (330R to GND)

#include <Arduino_RouterBridge.h>

// ---------- Pins ----------
const uint8_t PIN_BTN_OK   = 2;
const uint8_t PIN_BTN_HELP = 3;
const uint8_t PIN_BUZZER   = 5;
const uint8_t PIN_LED      = 9;

#define DFP Serial1   // UART on D0/D1 – check the UNO Q pinout if audio does not play

// ---------- Audio (/mp3/000N.mp3 on the microSD card) ----------
const uint16_t TR_SYSTEM_ON    = 1;  // "Sistem aktif."
const uint16_t TR_FALL_PROMPT  = 2;  // "Düşme algılandı. İyiyseniz C..., yardım gerekiyorsa B..."
const uint16_t TR_CALLING_HELP = 3;  // "Yardım çağrılıyor."
const uint16_t TR_OK           = 4;  // "İyi olduğunuz kaydedildi, alarm iptal."
const uint8_t  VOLUME          = 22; // 0..30

// ---------- States ----------
enum : int { S_IZLEME = 0, S_SUPHE = 1, S_ONAY = 2, S_ACIL = 3, S_KURTARMA = 4, S_ARIZA = 5 };
const int S_NONE = -1;

// ---------- Timing ----------
const unsigned long LINK_TIMEOUT_MS  = 5000;
const unsigned long PROMPT_REPEAT_MS = 10000;
const unsigned long HELP_REPEAT_MS   = 15000;
const unsigned long FAULT_BEEP_MS    = 30000;
const unsigned long DEBOUNCE_MS      = 250;

int  pendingState = S_NONE;   // written by resq_update (between loop() runs)
int  curState     = S_NONE;
unsigned long lastUpdate  = 0;
bool everConnected = false;
bool linkLost      = true;
bool localSiren    = false;    // help pressed while Linux is down

unsigned long stateStart = 0, lastPrompt = 0, lastBeep = 0;

struct Button { uint8_t pin; bool last; unsigned long lastEdge; };
Button btnOk   = {PIN_BTN_OK, false, 0};
Button btnHelp = {PIN_BTN_HELP, false, 0};

// ---------- Prototypes ----------
void dfpSend(uint8_t cmd, uint16_t param);
void playTrack(uint16_t n);
void beep(unsigned int freq, unsigned int ms);
void siren();
bool pressed(Button &b);
void enterState(int s, unsigned long now);
void runState(unsigned long now);
void updateLed(unsigned long now);

// ---------- DFPlayer (raw serial protocol, no library) ----------
void dfpSend(uint8_t cmd, uint16_t param) {
  uint8_t buf[10] = {0x7E, 0xFF, 0x06, cmd, 0x00,
                     (uint8_t)(param >> 8), (uint8_t)(param & 0xFF),
                     0x00, 0x00, 0xEF};
  int16_t sum = 0;
  for (int i = 1; i < 7; i++) sum += buf[i];
  sum = -sum;
  buf[7] = (uint8_t)(sum >> 8);
  buf[8] = (uint8_t)(sum & 0xFF);
  DFP.write(buf, 10);
}
void playTrack(uint16_t n) { dfpSend(0x12, n); }   // /mp3/000n.mp3

// ---------- Buzzer (square wave: works for passive and active modules) ----------
void beep(unsigned int freq, unsigned int ms) {
  unsigned long halfUs = 500000UL / freq;
  unsigned long cycles = (unsigned long)freq * ms / 1000;
  for (unsigned long i = 0; i < cycles; i++) {
    digitalWrite(PIN_BUZZER, HIGH); delayMicroseconds(halfUs);
    digitalWrite(PIN_BUZZER, LOW);  delayMicroseconds(halfUs);
  }
}
void siren() { beep(3000, 120); beep(2200, 120); }

// ---------- Remote buttons (rising edge + debounce) ----------
bool pressed(Button &b) {
  bool v = digitalRead(b.pin) == HIGH;
  bool edge = false;
  if (v && !b.last && millis() - b.lastEdge > DEBOUNCE_MS) {
    edge = true;
    b.lastEdge = millis();
  }
  b.last = v;
  return edge;
}

// ---------- Called by Linux ----------
bool resq_update(int state) {
  pendingState = state;
  lastUpdate = millis();
  return true;
}

// ---------- State entry actions ----------
void enterState(int s, unsigned long now) {
  int prev = curState;
  curState = s;
  stateStart = lastPrompt = lastBeep = now;

  switch (s) {
    case S_IZLEME:
      if (prev == S_NONE || prev == S_ARIZA) playTrack(TR_SYSTEM_ON);
      break;
    case S_SUPHE:
      beep(2000, 100);
      break;
    case S_ONAY:
      for (int i = 0; i < 3; i++) { beep(2500, 150); delay(100); }
      playTrack(TR_FALL_PROMPT);
      break;
    case S_ACIL:
      playTrack(TR_CALLING_HELP);
      break;
    case S_KURTARMA:
      playTrack(TR_OK);
      break;
    case S_ARIZA:
      beep(1500, 300);
      break;
  }
}

// ---------- Repeating actions while in a state ----------
void runState(unsigned long now) {
  switch (curState) {
    case S_ONAY:
      if (now - lastPrompt > PROMPT_REPEAT_MS) {
        lastPrompt = now;
        beep(2500, 150);
        playTrack(TR_FALL_PROMPT);
      }
      break;
    case S_ACIL:
      if (now - lastBeep > 1000) { lastBeep = now; siren(); }
      if (now - lastPrompt > HELP_REPEAT_MS) { lastPrompt = now; playTrack(TR_CALLING_HELP); }
      break;
    case S_ARIZA:
      if (now - lastBeep > FAULT_BEEP_MS) { lastBeep = now; beep(1500, 100); }
      break;
    default:
      break;
  }
}

// ---------- LED ----------
void updateLed(unsigned long now) {
  bool on;
  if (linkLost) {
    on = (now / 500) % 2;                       // 1 Hz: Linux program not running
    if (localSiren) on = (now / 125) % 2;
  } else {
    switch (curState) {
      case S_SUPHE:  on = (now / 250) % 2; break;  // 2 Hz
      case S_ONAY:
      case S_ACIL:   on = (now / 125) % 2; break;  // 4 Hz
      case S_ARIZA:  on = (now / 500) % 2; break;  // 1 Hz
      default:       on = true;            break;  // IZLEME / KURTARMA
    }
  }
  digitalWrite(PIN_LED, on ? HIGH : LOW);
}

void setup() {
  pinMode(PIN_BTN_OK, INPUT);     // dividers pull the inputs to GND when idle
  pinMode(PIN_BTN_HELP, INPUT);
  pinMode(PIN_BUZZER, OUTPUT);
  pinMode(PIN_LED, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);
  digitalWrite(PIN_LED, LOW);

  Bridge.begin();
  Bridge.provide_safe("resq_update", resq_update);

  DFP.begin(9600);
  delay(1500);                    // DFPlayer boot time
  dfpSend(0x06, VOLUME);
  delay(200);
  beep(2000, 80);                 // MCU is alive
}

void loop() {
  unsigned long now = millis();
  bool ok   = pressed(btnOk);
  bool help = pressed(btnHelp);

  // ----- link to Linux -----
  bool alive = everConnected ? (now - lastUpdate < LINK_TIMEOUT_MS)
                             : (lastUpdate != 0);
  if (alive && lastUpdate != 0) everConnected = true;

  if (alive) {
    if (linkLost) {               // (re)connected
      linkLost = false;
      localSiren = false;
      curState = S_NONE;          // force entry action of the current state
    }
    // short beep = button received (1 beep: C / OK, 2 beeps: B / Help)
    if (ok)   { beep(4000, 60); Bridge.notify("resq_button", "ok"); }
    if (help) { beep(4000, 60); delay(80); beep(4000, 60); Bridge.notify("resq_button", "help"); }

    if (pendingState != S_NONE && pendingState != curState) {
      enterState(pendingState, now);
    }
    runState(now);
  } else {
    if (!linkLost) {              // just lost Linux
      linkLost = true;
      beep(1500, 300); delay(150); beep(1500, 300);
    }
    // remote still works locally
    if (help && !localSiren) { localSiren = true; lastPrompt = 0; playTrack(TR_CALLING_HELP); }
    if (ok && localSiren)    { localSiren = false; playTrack(TR_OK); }
    if (localSiren) {
      if (now - lastBeep > 1000) { lastBeep = now; siren(); }
      if (now - lastPrompt > HELP_REPEAT_MS) { lastPrompt = now; playTrack(TR_CALLING_HELP); }
    }
  }

  updateLed(now);
}
