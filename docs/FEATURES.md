# Features & patches

## Full-screen settings

Tap Menu (K2) to open the quick shelf. It covers the lower part of the plot; the
trace above it stays live. Dial 2 moves between the cards and dial 1 changes the
highlighted value at once. An arrow beside the card number shows there are more
cards on that side. Run (K1) still runs and holds the scope. Menu closes the shelf.
The screen calls the keys K1 (Run), K2 (Menu), K3 (Ch) and K4 (Pause). Every menu, page and view opens at the place where it
was left, until the scope is switched off. The Channel A and B cards open their own row, and a page asked for by the PC its first.

| Card | Dial 1 | Ch (K3) |
|---|---|---|
| Wave, Frequency | Generator wave, frequency | Opens the Generator cards: output on/off, mode, and the settings of that mode |
| Channel A, Channel B | Hidden, or the coupling and probe ratio | Opens the Channels page |
| Trigger | Auto, Normal, Single or Slow | Closes the shelf and selects the trigger level |
| Time/div | Time base (20 ms and slower in Slow) | – |
| Save buffer | File number | Saves the raw capture; progress and result replace the key hints |
| Decoder | UART, SPI or I²C | Opens the decoder |
| View | Analysis view | Opens it (see [Analysis views](#analysis-views)) |
| Browse | – | Opens all menus |

Browse opens the full-screen pages below. There dial 2 moves the highlighted bar,
Ch or Run opens or starts it, dial 1 edits it and Menu goes back. The bottom line
always names the keys. Calibration and probe-zero confirmations require Ch (K3);
Menu cancels. Acquisition continues behind these pages. The decoder has its own
controls. Hold Menu to exit it.

![DS213 large text settings screen](screenshots/settings-large.png)

Choose Device → Text size → LARGE to enlarge the settings and decoder text and
use taller characters in the scope's fixed-height readouts. Setting C or D to OFF
also removes its top-bar cell and skips it during scope dial navigation. Hiding A or B
removes its trace, top-bar cells, trigger line and readings. Restore a channel through
the shelf or its Channels page. The released space gives A/B explicit channel labels in
NORMAL mode and wider A/B, timebase and sync text in LARGE mode. The overview
strip resizes between the channel ranges and timebase.

| Page | What you can do |
|---|---|
| Channels | Hide unused tracks, including C and D. Select a hidden track again to restore its source. |
| Math and references | Choose the signal or calculation on track 3 and the live or recorded source on track 4. |
| Signal generator | Choose the output waveform and frequency. Analog modes top out at 20 kHz. In SWEEP mode the frequency knob sets sweep speed from 1 to 20. The File card picks `WAVE0.TXT`–`WAVE9.TXT`; press Ch on it to read the file again and play it. This page uses the shelf, so the trace stays visible. |
| Tools | Run AUTO SET or ZERO, calibrate, open UART, SPI or I²C decoding, save and load files, or open the analysis views. |
| Device | Text size, volume, backlight, standby, PC link, screen colours (Classic, Sunlight, Blue and amber), main screen ([see below](#choose-your-main-screen)), then back up, restore settings and restart for update ([INSTALL](INSTALL.md#backup-on-the-scope-itself)). Turning PC link off stops remote control; turn it on again here. |
| Probe zero / noise | Zero a shorted input, switch the correction on or off, reset it. |
| Help | Review the shortcuts and what the main functions do. |

For zero-offset calibration, disconnect OUT and any external signal from A and B.
Leave the inputs open or grounded, choose calibration in Tools and confirm with Ch.
Menu cancels before the routine starts. Reconnect the signal after it finishes.
The USB probe-zero operation is deliberately stricter: it requires an explicit
`shorted_confirmed=true` acknowledgement and calibrates one channel at a time.
It sweeps all ten ranges, records the peak-to-peak noise, and restores the prior
range/state; allow up to 20 seconds. Probe offsets are signed DAC-correction
ticks (±128), while noise is peak-to-peak ADC counts (0–255). A noisy, SPI-faulted,
or out-of-limit pass is rejected and its previous calibration is retained.
On this unit the 10mV and 20mV ranges are known hardware limits: a successful
response may include `partial=true`, `skipped_ranges=["10mV", "20mV"]`, and the
corresponding bit mask. `scope_probe_zero` returns these fields; `CAL` remains a
raw response string (including `OK CAL PARTIAL <badMaskA> <badMaskB>`) in both MCP
and GUI responses.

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

## Analysis views

Full-screen tools that work on the captured samples. Open one from the shelf card View or
from the last row of Tools. Dial 2 picks a field, dial 1 changes it, Run holds and
continues, Menu goes back. The first field switches to another view. Ch does what the
bottom line says.

| View | What it shows | Ch |
|---|---|---|
| Spectrum | Strength against frequency for A or B, strongest frequency and its level. 0 dB is a sine that fills the converter. | Other input |
| XY | A across, B up, with the last 1, 2 or 4 traces | Wipe |
| Meter | One large figure plus mean, RMS, AC RMS, Vpp, frequency and duty of A or B | Other input |
| Persist | A and B with the band between their lowest and highest values, or a running average of 2, 4, 8 or 16 | Wipe |
| Trend | Lowest, average and highest of one reading per interval (1 s to 10 min), 240 intervals | Save or clear, on the Log field |
| Limits | One reading against a low and a high limit, with counters and a beep on fail or pass | On a limit: take the present reading. Elsewhere: counters to zero |
| Pulses | High time, period, duty and servo position, or NEC infrared codes, on A, B, C or D | Next input |
| RC time | Time constant of a step on A, the capacitor for a chosen resistor, and the -3 dB frequency | Measure again |

- A view has its own Time/div; the title line shows the sample rate. The scope's time base
  and trigger are untouched and return when you leave. XY and Persist use the scope's own
  settings, and Persist adds only triggered traces.
- `-----` means there is no result; the reason stands beside it.
- **V/div is never changed for you.** Start coarse. A signal far too large for the range can
  fold into a small, believable reading instead of "Off scale".
- Spectrum has **no alias filter**: anything above half the sample rate appears at a false
  frequency. If a peak moves when you change Time/div, it is false.
- Readings use the same scale as the scope's own and need the same calibration. Mean and RMS
  lack the DC part with AC coupling.
- A voltage limit moves a tenth of a division per click; hold the Pause key (K4) for steps ten times larger.
- The trend log lives in memory: it runs only while its view is open, survives a visit to other
  views and is lost at power-off. A gap is one empty row, however long it lasted. Save writes
  `TRENDnnn.CSV` to the USB disk; the PC sees a new file after you reconnect the disk.
- Infrared needs a 38 kHz receiver module (pulses low) on the input. A bare photodiode shows
  the carrier and is not decoded. Servo position counts 1.0 ms as 0 % and 2.0 ms as 100 %.
- RC time needs a clean step and at least four time constants of record after it.
- From the PC, `VIEW` opens, closes and reads views and all other commands still answer.
  `CAP` and `MEAS` answer an error while a view with its own capture is open: the trace behind it is old.
  As on any digital scope, a signal much faster than the sample rate shows a false, lower frequency: check it at a
  second time/div.

## Finding the less visible DS213 functions

The [DS213 user manual](https://robu-prod-media.s3.ap-south-1.amazonaws.com/uploads/2019/05/DS213-EN.pdf)
describes the original controls, trigger options and reference-waveform comparison.
This build exposes those functions through the scope menus and USB. The following
settings refer to this project's firmware.

| Goal | Control | What to expect |
|---|---|---|
| Compare a signal with a saved capture | Save a waveform, load it, then set track 4 to REC_A, REC_B, REC_C or REC_D | The recorded trace occupies track 4. Match the original range and timebase for a meaningful visual comparison. |
| Inspect a difference | Set track 3 to A-B | The display subtracts the two traces in screen units. Use matching ranges and probe factors. |
| Combine two logic inputs | Set track 3 to C&D or C\|D | The logic trace replaces the usual C trace. Select CHD as track 4 source for live D data. |
| Inspect an intermittent pulse | Choose the pulse-width trigger, set the time cursors and select single acquisition | The time cursor separation sets the width threshold. |
| Keep a copy of the actual screen | Hold K4 and tap Run, or use the device screenshot tool over USB | The button combination saves to the instrument disk. The host tool reads the LCD. |
| Keep more data than the visible trace | Save a BUF file | The firmware stores 4,096 raw samples per input and setup information. A host screen capture contains 360 columns. |
| Pick an item on the scope screen | Turn dial 2 | It goes through the cells as they lie on the screen: row by row, or once round the edge on the Classic screen. Cells of hidden channels are left out; show the channel to change its readings. |
| Change AC, DC or probe ratio | Tap Ch (again for the next channel), then dial 1 | Ch jumps there from any cell in the top rows, except the trigger, Yp, cursors and CAL, where it keeps its own job. |
| Hide a channel | Menu, Channel A or B, Hidden | C and D: Menu, Browse, Channels. Dial 1 on the channel cell never switches it off. |
| Set the trigger level | Tap Pause (K4), turn dial 1, tap Pause again | Pause selects the level and then returns to the item you had. A fast turn moves four steps a click, holding Pause ten. It stops at the ends of the screen. |
| Move a control quickly | Hold K4 while turning the value encoder | The shortcut uses a larger increment where supported. |
| Save the settings immediately | Hold K4 and tap Menu | This avoids waiting for the normal autosave delay. |

Hiding a trace does not disconnect the physical input. The generator remains active
when its menu is closed. ZERO centres traces and cursors. Calibration changes the
analog coefficients and requires open or grounded inputs.

Everything below is **added on top of the Miniware OEM DS213 scope** — the device still works as a
standalone scope on its own screen; these extend it and add live USB/LLM control. Screenshots are from
earlier DS213 captures driven over USB; they do not establish validation of the current revision.

| The browser GUI (everything in one place) |
|---|
| ![GUI](screenshots/gui.png) |

---

## 1. One-button AUTO SET (the headline feature)

Hold **Run** on the device, or use Tools → Run AUTO SET, the **Auto Set** button in the GUI, `ds213ctl.py autoset` or
`scope_autoset` (MCP). It frames an unknown signal end-to-end. A short tap on Run cancels; it gives up after 15 s.

- **Small signals** are accepted from about 300 mVpp at 0.5 V/div and up. It goes below 0.5 V/div only when the
  input, DC included, is within +/-3 V.
- **Coupling** of a channel where it finds a signal is left AC.

- **V/div** — picks the finest range that fills the screen **without clipping**. It tracks the
  *calibrated* peak-to-peak (raw swing × per-range scale), so the DS213's **over-range collapse**
  (a too-fine range folds to a near-full pixel swing but a tiny true voltage) can't fool it.
- **Timebase** — drives the FPGA capture itself while blocking, measures the period, and steps the
  time/div so ~2–4 cycles show. Verified tracking **100 Hz → 2 MHz** (2 mS → 100 nS/div).
- **Vertical centre** — moves the trace so its midpoint sits at screen centre (no clipped peaks).
- **Trigger** — arms a mid-trace rising edge on the strongest channel.

Validated on the built-in generator: a 1 kHz sine lands on 0.5 V/div, 200 µS/div, centred — the same
view whether you read the LCD or the GUI:

| GUI canvas | True device LCD (read back over USB) |
|---|---|
| ![GUI sine](screenshots/gui.png) | ![LCD sine](screenshots/lcd.png) |

> The OEM firmware had no working auto-set for unlicensed units. This one is licence-gate-free and adds
> the timebase + over-range handling the original lacked.

## 2. Protocol decode (UART / SPI / I2C)

- **On device:** hold **Ch**. The screen is live at once and lists every byte it reads, with line numbers.
  Bytes without a valid stop bit are shown in red instead of being hidden, so a wrong baud rate looks wrong rather
  than empty, and the status row says which rate the signal looks like. When the line is idle it shows its voltage.

| Control | Does |
|---|---|
| Dial 1 / dial 2 | Scroll back by row / by page. New data keeps arriving; scroll to the bottom to follow it again. |
| Run (K1) | Tap: stop or go. Hold: save the whole history as `DECODnnn.TXT` on the USB disk |
| Menu (K2) | Tap: clear. Hold: exit |
| Ch (K3) | Tap: UART → SPI → I²C. Hold: UART input A → B → C → D |
| Pause (K4) | Tap: baud 9600 → 19200 → 38400 → 57600 → 115200 → AUTO. Hold: text or hex |

  It reads the line in windows of 4096 samples (about 27 ms at 9600 baud), so a source that never pauses loses
  characters between windows. Two lines at the bottom say what a tap and a hold of each key do, and an idle line says how to
  try the next input.
- **Saved text:** for UART the first line names the protocol, input and baud rate; for SPI and I²C the protocol
  and the marks. In the text view other bytes are written as `<0A>`, in
  the hex view as pairs, 16 to a line. A mark follows special bytes: `A` address, `N` not acknowledged, `M` MISO, `?` bad stop bit.
  USB reconnects when you leave the decoder, so that the PC sees the file.
- **Over USB:** the same engine driven headlessly — `ds213ctl.py decode`, `scope_decode` (MCP), and a
  **streaming decoder in the GUI** (protocol / baud / source selectors + a *stream* toggle that
  accumulates packets). Single shots often land in an idle gap; streaming reads a live UART cleanly:

```
[17:24:01] 10375
           32 35 33 37 35 0D 0A
[17:24:01] 10433..10
           31 30 34 33 33 0D 0A 31 30
```

UART defaults to 9600 8N1; AUTO baud, SPI (CLK/MOSI/MISO/CS) and I2C (START/STOP/ACK) are supported.

### Deterministic Nano fixture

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

## 3. Full remote control (the control channel)

Command/response over a **reserved sector of the USB mass-storage disk** — no new USB descriptor, no
driver, no enumeration risk. From `ds213ctl.py` / the `Scope` class:

- `set`/`get` **any** menu item (named enums: `set OUT SQR`, `set TIM 1mS`, `set CPA AC10`).
- `measure` — the scope's own Vpp/Vmax/Vmin/Vavg/Vrms + Frq/Cyc/Duty/TwH/TwL.
- `capture` / `capall` — on-screen waveform samples (1 or all 4 tracks).
- `ypos` / `trig` — vertical position and trigger level (side-array knobs the menu can't reach).
- `autoset`, `zero`, `calibrate`, `reboot`.
- `view [name] [--ch A] [--time 1mS]` — open, close (`none`) or read an analysis view.
- `getdiff`/`setdiff` — per-range zero-offset calibration coefficients.
- `probe get A 1V`, `probe on|off A`, `probe reset A`, and `probe zero A --confirm-shorted`
  — per-channel/range probe correction. `probe zero` is bounded to 20 seconds and must
  only be used with the selected input physically shorted. Status reports enabled state,
  signed DAC correction ticks, and peak-to-peak ADC-count noise.
- `ds213ctl.py dtest` — run the built-in synthetic UART/SPI/I²C decoder vectors; `DTEST 7`
  means all three vectors passed. It does not require, stimulate, or validate an external input.
- `screenshot` (reconstructed) and `devshot` (**true LCD GRAM read-back** → real device PNG).

| Reconstructed view (`screenshot`) | True LCD GRAM (`devshot`) |
|---|---|
| ![reconstructed](screenshots/scope_reconstructed.png) | ![lcd](screenshots/lcd.png) |

## 4. Browser GUI (`gui.py`, stdlib only)

The GUI has one **Auto Set** button for the firmware routine: calibrated range selection,
timebase, vertical centre and trigger. **Autoscale A** and **Autoscale B** run the
per-channel `SCALE` routine, preserving coupling, probe factor, trigger and timebase.
A hidden input stays hidden. Cancellation, timeout and no-signal/clipped results are
reported as outcomes rather than successful scaling.

Open `http://127.0.0.1:8213` after starting `python3 DS213-TRAFOIA/host/gui.py`.
The controls include:

- Live traces, measurement cards and per-frame integrity, with **pause / run**
  (holds and restarts acquisition) and a refresh **rate** selector. Pausing refresh
  there does not pause acquisition.
- Separate **Coupling / probe** selectors for A and B: HIDE/DC/AC and ×1/×10/×100.
  **V/div (input)** shows the effective scale: a physical 0.5 V/div range reads
  5 V/div at ×10 and 50 V/div at ×100. Match each selector to its physical probe.
  Ratios scale voltage labels, measurements and exported voltage data; they do not
  change analog gain, calibration or permitted input voltage. C/D are digital
  inputs and have no analog probe-ratio selector. Restore a hidden analog input
  before setting its ratio.
- **Acquire**, **Trigger**, **Generator**, **Tracks** and **Meters** panels;
  trigger source A/B/C/D, positions for all four tracks, and a draggable trigger
  level. A drag previews locally and writes its final level on release.
- **Advanced controls** for XNP and T_0, a coarse battery state (not volts or a
  percentage), and **Cursors & settings** for V/T cursors and guarded PAGE/NAV.
- **Device settings** for backlight (10–100%), volume (0–100%), standby
  (0–60 minutes; 0 disables it) and normal/large text. PC-link status is read-only
  remotely. **release USB** / **resume USB**, or the matching panel control,
  release and reacquire the host connection for another client such as MCP.
  This differs from disabling PC link on the instrument, which requires the
  local Device menu to re-enable it. Stop recording before releasing USB.
- **Probe compensation** status, enable/disable, reset and physically-shorted
  zero, with signed DAC-tick offsets, ADC-count noise and partial-calibration
  reporting. Probe ratio and probe compensation are separate functions.
- **Recorder** manual, duration and single-shot capture with host CSV download;
  **device PNG** reconstructs the scope view, while **real LCD** reads the actual
  framebuffer. These downloads do not create instrument files.
- **File tools** save/load numbered waveforms, buffers and CSV files. Numbers are
  0–999; saves protect existing names. Choose an unused number. LOAD replaces the
  current waveform and asks for confirmation. The host needs an exclusively
  locked Windows volume or a verified unmounted Linux disk. File error codes
  remain visible; failed acquisition waits occur before creating a new file.
- Decode **once** / **stream**, **Decoder self-test**, **Last decode log**,
  **Terminal buffer**, and expandable **Help and front-panel controls**.
  **cal** and **reboot** require confirmation. Exit the local decoder modal
  before issuing USB commands.

### Physical scaling and Fit view

A small trace can indicate over-range folding rather than a weak signal. The
reported starting example was about **5% screen height at 0.2 V/div**, while
**0.5 V/div produced about 69%**. Making the range finer was counterproductive:
the calibrated physical amplitude, clipping and position must be checked together.

Use **Autoscale A/B** first and inspect its actual range, position and physical
fill percentage. Discrete hardware steps may still leave unused space. Optional
**Fit view (visual zoom)** targets 80% height using one shared transform of visible
traces, ground markers and the trigger overlay. Its zoom factor is shown explicitly;
trigger dragging uses the inverse transform. Fit changes only browser presentation.
V/div controls, measurements, recorded voltages and device screenshots retain the
physical scale. It cannot recover clipping or missing samples.

### Hardware-free browser checks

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

## 5. Recorded-waveform plotting (`plot_csv.py`)

The GUI recorder exports a CSV of consecutive screen snapshots. `plot_csv.py` splits it back into frames
and overlays them into one scope-sweep view (`--view screen`, default) that matches the LCD, or a
wall-clock strip (`--view strip`). A recorded 1 kHz sine, plotted:

![plot](screenshots/waveform_plot.png)

### Frequency response (`bode.py`)

Shows how much a filter or amplifier passes at each frequency. Connect OUT to the circuit's input, put
CH A on that same input and CH B on the circuit's output, share the ground, then run on the PC (close the
browser GUI first):

```bash
python3 DS213-TRAFOIA/host/bode.py             # writes bode.csv and bode.png
python3 DS213-TRAFOIA/host/bode.py --simulate  # no scope needed: a made-up RC low-pass
```

It steps through the fixed sine frequencies from 10 Hz to 20 kHz and reports the gain from A to B in dB.
OUT is 0 to 3 V, so power the circuit first and never connect anything that drives OUT.

- **Input protection.** Each frequency starts at 10 V/div with DC coupling. 0.2 V/div or finer is used only
  after a 0.5 V/div reading, DC included, was within +/-3 V. Your old fine range comes back only after the
  same check; otherwise the channel stays at 10 V/div and the script says so.
- **Your settings** are put back at the end, also after an error or Ctrl-C. If the USB link is lost it cannot
  do that, and prints a warning.
- **Flash wear.** The scope saves settings 3 s after the last change. The script changes something more often
  than that, so it should save nothing during a sweep, and nothing afterwards if all settings came back.
  Not yet measured on the scope.
- **Limits.** Because of DC coupling, a small signal riding on a DC level stays on a coarse range. A low-pass
  filter keeps OUT's 1.5 V DC level, so expect poor accuracy below about -35 dB. A point marked
  "below resolution" is an upper limit. Gain only, no phase. Not yet tried on real hardware.

## 6. Using the scope from an LLM

Start with `scope_status()` for the firmware, active channels, trigger and trace quality.
Use `scope_list_items()` to see accepted names without accessing the instrument.
For example, to show A in DC mode, hide C and D and use 20 µs/div, call
`scope_configure` with the following arguments.

```json
{"settings":{"CPA":"DC","T3S":"OFF","T4S":"OFF","TIM":"20uS"}}
```

Check the returned effective settings. A failed batch can leave some changes applied.
Read `scope_observe()` for both channels. Request `include_waveform` only when the
shape matters. Measurements are read sequentially after the trace capture.
`scope_text_size()` reports the LCD preference. Pass 1 for large or 0 for normal.

`mcp_factory.py` exposes **47 `scope_*` tools**. In addition to capture,
measurement, configuration, decode and screenshots, it exposes effective
`scope_probe_ratio`, `scope_volts_per_division`, and `scope_scale_channel`;
`scope_device_settings`, `scope_cursors`, `scope_settings_page`, and guarded
`scope_settings_navigate`; protected `scope_file_action`; `scope_decoder_selftest`;
and position, trigger and battery readback. `scope_text_size` sets normal/large
text separately, `scope_theme` the colours, `scope_layout` the main screen, `scope_view` opens and reads an analysis view, and `scope_user_wave` loads a generator file. `scope_list_items` describes menu values, while the MCP client's
tool list describes callable operations.

`scope_scale_channel(ch="A")` returns outcome, effective range, position, span and
physical fill percentage while retaining coupling/probe/trigger/timebase. Use
`scope_volts_per_division(ch="A")` to read the effective scale. Set probe ratios
with `scope_probe_ratio(ch="A", ratio=100)` after restoring a hidden input.
`scope_decoder_selftest()` returns the UART/SPI/I²C vector mask; 7 means all
synthetic vectors pass and says nothing about external wiring.

`scope_probe_zero` requires `shorted_confirmed=true`, reports noise in peak-to-peak
ADC counts, and may block for up to 20 seconds. Probe status offsets are signed
DAC-correction ticks. Read `scope_status()` first and `scope_observe()` for a
compact reading. The GUI must release USB before an MCP client opens the device;
resume it when the other client has closed its session.

Remote PAGE/NAV can display pages, move selection and edit permitted rows. It
cannot activate local tools, operate generator/probe action rows, toggle PC link
or accept physical confirmations. An acknowledged navigation command can therefore
leave a guarded row unchanged. Dedicated remote APIs provide the supported
operations instead. Local-only operations include physical confirmation/navigation
checks and turning PC link back on. Opening the decoder screen, pressing its keys
(`decode-screen`, `decode-key`) and entering DFU (`dfu`) are in the CLI, not in MCP. Per-range Diff coefficient access is available
through CLI/MCP; the GUI exposes probe correction rather than arbitrary coefficient
editing. Browser Fit view and host recording are GUI features, not instrument menus.

Example MCP calls: `scope_probe_status(ch="A", rng="1V")` and
`scope_probe_zero(ch="A", shorted_confirmed=true)`. The latter must never be used
with an attached signal; it is a physical short calibration, not an external-input test.

## 7. Firmware quality-of-life (on top of OEM)

- **Settings auto-persist** across reboot (OEM only saved on a manual key combo).
- **Zero-offset auto-calibration re-enabled** — the factory `Correction()` was licence-gated so
  unlicensed units couldn't calibrate. It is available through **K4+Ch**, the `calibrate` command and MCP.
- **Probe correction controls** — USB/MCP can inspect, enable, disable, reset, and zero one probe
  channel/range. Zeroing requires a physically shorted input, is bounded to 20 seconds, and rolls back
  offsets/noise on instability, SPI failure, or correction limits. Offset units are signed DAC ticks;
  reported noise is peak-to-peak ADC counts.
- **Decoder self-test** — `DTEST` runs deterministic in-firmware UART, SPI, and I²C vectors. `DTEST 7`
  means all three synthetic vectors pass; it is not an external-signal acquisition test.
- **Probe ×1/×10/×100 per analog input** — DC/AC variants scale shown voltage units and measurements; analog gain and input limits are unchanged.
- **Extended signal generator** (see below for more modes) — 9 choices: Sine/Tri/Saw/Square + 25 %/75 % pulse, **noise**,
  **sweep** and **your own waveform** (the OEM had 4 and a fixed 50 % square).
- **Saves that talk** — a buffer or CSV save shows capture and write progress, any key stops the capture,
  and the result or the reason for failure stays on screen. With no trigger, AUTO and SLOW save an
  untriggered capture; NORM and SNGL wait at least 10 s, then report it. A scope paused before its buffer was full
  has nothing complete to save and says so.
- **Before a front-panel save, let the PC finish with the scope's disk.** Both write the same folder and file table, so a
  PC writing at that moment can damage it.
- **USB and saves no longer collide** — a PC reading the disk is held off for each sector the scope writes.
- **SLOW gives your time/div back** — it needs 20 ms/div or slower, and returns to the previous setting when you leave it.
- **PC-link toggle** + **APP_VER migration** that preserves calibration across updates.

### Choose your main screen

Settings → Device → Screen. All four work with every colour theme, show every value the dials can select and
flash the selected one. The choice is saved.

| Screen | What it does |
|---|---|
| Classic | The original screen, unchanged. |
| Bench meter | The two voltage readings in triple-size digits and the two time readings in double size, under a lower plot. |
| Full sweep | The plot uses the full 400-pixel width. |
| Channel ledger | A taller, narrower plot, and beside it double-size readings sorted by channel. |

In the three new screens channel and cursor markers sit inside the plot, and the overview strip is a thin bar above
it: white is the part you see, the coloured mark is the trigger. LARGE text makes their characters taller; only Classic
also widens the top bar when C or D is hidden. Captures, cursors and saved files are the same in every screen.
From a PC: `ds213ctl.py layout full-sweep`, the browser's device settings, or `scope_layout`.

### Generator: off at start, and extra modes

**OUT is off at every start.** Your last wave and frequency are remembered; change either one, or send `gen on`, to start
the output. `gen off` disconnects it. Standby and leaving an extra mode for a calibration also switch it off.

**OUT is 0-3 V, into inputs only. Do not short it**, do not connect it to a line something else drives, and do not
power a motor, relay, coil or LED from it directly.

On the scope: Menu, open the Wave card, then Output (Ch switches it on or off) and Mode (Ch starts it). UART
text is set from the PC. From the PC: `ds213ctl.py gen <mode> <values>`, or `scope_generator` from an LLM. They end when you
change OUT or FRQ on the scope. The reply is what is really sent, since the timer cannot make every number exactly.

| Command | Sends | Limits |
|---|---|---|
| `gen sqr 12345 25` | Square, any frequency, 25 % duty | 1 Hz-8 MHz, 1-99 %, at least 56 ns high and low |
| `gen sine 440 1000 1500` | 1000 mV peak to peak around 1500 mV. Also `tri`, `saw`, `user`, `noise` | 1 Hz-50 kHz; above 20 kHz fewer than 50 points per cycle |
| `gen dc 1200` | Steady 1200 mV, approximate | 200-2800 mV |
| `gen servo 1500 --confirm` | 1500 us pulse, 50 times a second. The servo or ESC needs its own supply | 500-2500 us |
| `gen pulse 100`, `gen burst 1000 5` | One 100 us pulse; five cycles of 1 kHz. Low before and after. `gen fire` repeats it | 1 us-1 s; 1-359 cycles, up to 1 MHz |
| `gen sweep 100 10000 2000` | Sine from 100 Hz to 10 kHz in 2 s, over and over; add `0` for linear | 1 Hz-20 kHz, 10 ms-10 min; near 20 kHz it moves in steps of about 1.4 % |
| `gen am 1000 100 80`, `gen fm 1000 100 500` | 1 kHz sine, 100 Hz modulation, 80 % depth or 500 Hz deviation | Carrier to 20 kHz. The modulation is the carrier divided by a whole number from 2 to 30, fewer with a large deviation |
| `gen trace a` | The CH A trace on the screen, at the speed of the present time/div | Lowest point becomes 200 mV, highest 2800 mV. The end jumps to the beginning, so expect a step there. Faster than 50 us/div plays slower than it was |
| `gen uart 9600 100 --text "Hello\r\n"` | Text as 8N1 serial, 3 V, every 100 ms; gap `0` sends once | 600-1000000 baud, 40 bytes. Not RS-232 |
| `gen ir 4 8` | One NEC remote-control frame, address 4, command 8, 38 kHz; add `1` to repeat | Drive the LED through a transistor |

Amplitude and offset are clipped to 0.2-2.8 V. Nothing here is saved.

### Your own generator waveform

Copy a text file named `WAVE0.TXT` … `WAVE9.TXT` to the root of the scope's USB disk and eject it. Then
open the Generator cards (Menu, Wave card, Ch), pick the File card and press Ch.

```
# one cycle, any number of points up to 60000, any scale
0  0.5  1  0.5  0  -0.5  -1  -0.5
```

Numbers may be separated by spaces, commas, semicolons or new lines. The file's own minimum and maximum become
the bottom and top of the output, and the points are joined with lines and resampled to 100 per cycle. Two optional
words: `range -2 2` fixes which values mean bottom and top, and `step` holds each value instead of joining them.
Up to 20 kHz from the scope's menus, like the other analog waves; the top-bar name reads `NoFile` when the file is missing or unreadable.
`tools/usb_files/make_usb_files.py` writes one from a CSV column or a built-in shape (`heartbeat`, `ringing`, …).

### Your own start-up picture

Put `LOGO.BMP` in the root of the disk: uncompressed, up to 400×240, 1, 4, 8, 24 or 32 bits per pixel. It shows for 1.5 seconds (any key
skips it). `make_usb_files.py logo picture.png` converts and shrinks any image.

Before `LOGO.BMP`, and in update mode, the bootloader shows its own smaller picture. To replace it (256×64,
16 colours), run `ds213ctl.py boot-logo release/BOOT.BMP` (on Linux with the disk
mounted; the command unmounts it).
`boot-logo <backup>/flash.bin` puts the original back. It is written to flash pages of its own: if the power fails
meanwhile, only that picture is spoilt, the scope still starts, and you can run it again.
If a scope keeps anything else in those pages, it refuses and changes nothing.

## Patches in this line (recent)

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
