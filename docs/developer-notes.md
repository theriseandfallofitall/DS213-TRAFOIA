# Developer notes

Checks that need parts or a person, and faults worth knowing about. Automatic checks: [code.md](code.md); steps by hand: [manual-tests.md](manual-tests.md).

## Checking the keys and menus over USB

For manual verification, `KEYS` reports the current key state, last physical key
mask and physical event count. Compare it before and after separate K1, K2 and
K3 presses to distinguish a missed input from a navigation problem. `PAGE 1`
opens the list of all menus and `PAGE 9` the quick shelf; `NAV DOWN`, `NAV UP`, `NAV SELECT`, `NAV BACK`, `NAV PLUS` and
`NAV MINUS` exercise the same settings navigation. Host navigation cannot start
tools, save files, open the decoder, operate generator/probe controls, toggle PC
link or accept confirmations.
Check physical K1/K3 entry and K2 back separately. Repeat foreground LCD capture
after selection, value edits, back/entry, and hiding/restoring C and D in both text
sizes; unchanged rows should remain steady, old status text should disappear,
and visible header labels should fit without overlap. These are manual checks,
not a claim of hardware validation.

## Hardware-free browser checks

```bash
python3 -m pip install pytest playwright
python3 -m playwright install chromium
python3 -m pytest DS213-TRAFOIA/host/test_gui.py DS213-TRAFOIA/host/test_browser.py -q
```

The Windows browser fixture uses installed Microsoft Edge; other platforms use
Playwright Chromium. The tests own a loopback synthetic server and never construct
a live Scope or operate hardware. For an interactive demo, run
`python3 DS213-TRAFOIA/host/gui.py --synthetic`. Synthetic coverage checks browser
wiring and state; hardware acquisition and physical-button checks are separate.

## Deterministic Nano fixture

For repeatable end-to-end decoder checks, `tools/checks/nano_fixture/nano_fixture.ino` is a
small classic 5 V ATmega328P Nano test source. It needs no external UART, SPI, or I²C
peripheral. Wire it once as `D2 → CH A` (UART TX or SPI MOSI), `D3 → CH B` (SPI MISO),
`D4 → CH C` (clock), `D5 → CH D` (SPI CS or I²C SDA), and `GND → GND`; do not use D0/D1
for patterns. Open the Nano's USB serial port at 115200 8N1 (the default runner port is
`COM9`) and send `U`, `S`, or `I` followed by newline to arm repeated 9600 UART `DS213`
bursts, SPI mode-0 `A5`/`5A` opposing bytes, or an I²C `A0`/ACK + `39`/NAK transaction.
Send `Q` to disarm; reset also starts disarmed. The runner first requires the `?` →
`NANO_FIXTURE 1` identity handshake before proceeding.
The I²C ACK/NAK is driven push-pull by the fixture itself: use this only with isolated
scope test leads and no external I²C target or pull-up. The DS213 digital input limit is
5 V; for the 5 V Nano clock/CS lines, use a 1 kΩ series resistor and 2 kΩ shunt to ground
on each of D4/D5 (about 3.3 V at the scope) before connecting them, as a conservative
divider. Connect Nano and DS213 grounds together. The limit is from the
[DS213 manual, p. 28](https://robu-prod-media.s3.ap-south-1.amazonaws.com/uploads/2019/05/DS213-EN.pdf#page=28).
Do not connect this push-pull fixture to a live bus.

Build the sketch without uploading with Arduino CLI:

```bash
arduino-cli compile --fqbn arduino:avr:nano:cpu=atmega328 tools/checks/nano_fixture
```

After uploading the sketch, run the host loopback check from the repository root:

```bash
python3 tools/checks/nano_loopback.py --port COM9 --cases USI
```

It arms one mode at a time, invokes the DS213 headless decoder, accepts a matching decoded
byte sequence (UART `DS213`; SPI `A5 5A`; I²C `A0 39`), restores the original settings, and
sends `Q` on every exit after the fixture identity handshake succeeds. Use `--dev` to pin the DS213 disk path, `--cases U`/`S`/`I`
for one protocol, or `--attempts N` for additional capture windows. Install the only extra
host dependency with `python3 -m pip install pyserial`.

## Faults fixed, and why they happened

| Fix | What it solved |
|---|---|
| AUTO over-range + step budget | AUTO picked 10 mV/10 V at random on a 3 Vpp input; high-freq stalled at 2 µS. Now calibrated-Vpp range pick + a step budget that reaches 100 nS. |
| GUI reboot rediscovery | The reboot button hung the GUI ~280 s on a half-dead USB node. Now a grace window + clean reconnect (~14 s). |
| Trigger-drag lag | Dragging the trigger lagged a step (a device read reverted it mid-drag). Now held during drag, with one final write on release. |
| Hidden-channel draw | A HIDE-coupled channel kept showing on the GUI. Now gated to match the LCD. |
| Decode single-shot | One capture usually hit an idle gap ("decodes nothing"). Added a streaming decoder. |
| Decode screen blank or flickering | It hid anything that did not look like text, dropped repeated messages, never armed on an idle line and wiped the LCD every frame. Rewritten: all bytes shown, history kept, only changed rows drawn. |
| Save buffer lock-up | A silent wait for a trigger that never came, and a possible clash between a USB read and a flash write. |
| CSV plot artifacts | Naive plotting drew lines across inter-frame time gaps (sine → sawtooth). Now split by frame. |

See the git history for the exact commits.
