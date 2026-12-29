See also: schematic.png (diagram) and ../HANDOFF.md (full context and status).

# Wiring (Arduino UNO Q, MCU side)

## Power
USB-C PD adapter (5 V / 3 A) → ORICO USB-C hub (PD input) → UNO Q USB-C.
Rapoo C260 webcam → hub USB-A port.

## UNO Q pin map
| UNO Q pin | Connected to |
|---|---|
| 5V | DFPlayer VCC |
| 3V3 | Buzzer module VCC, RX480E receiver +V |
| GND | All module grounds, LED resistor |
| D0 (RX) | DFPlayer TX |
| D1 (TX) | DFPlayer RX through 1 kΩ |
| D2 | RX480E **D0** = remote button **C** ("I'm OK"), direct, no resistor |
| D3 | RX480E **D3** = remote button **B** ("Help"), direct, no resistor |
| D5 | Buzzer module I/O (driven with a square wave in firmware) |
| D9 | Green LED anode; cathode → 330 Ω → GND (system-running indicator) |

## 433 MHz receiver: QIACHIP RX480E-4
- Pins: `GND, +V, D0, D1, D2, D3, VT`. Powered from 3V3, so outputs are 3.3 V logic: no voltage divider.
- Learning-code receiver. Pairing: press the button once (LED on), press a remote button (LED blinks = learned).
  One button teaches the whole remote. Hold the button ~8 s to erase.
- Mode: inching (momentary), the default after one press.
- Measured mapping with our remote: C → D0, B → D3. D1, D2 and VT unused.
- Antenna: ~17 cm wire on the ANT pad.

## Notes
- DFPlayer SPK1 / SPK2 go only to the 8 Ω speaker. Never connect either to GND.
- Parts: 1 × 1 kΩ (DFPlayer RX), 1 × 330 Ω. The 2N2222 transistors are not used.
- The first receivers (YK04 / SC2272-M4, two kits) never decoded our HS2260A remote and were replaced by the RX480E.
