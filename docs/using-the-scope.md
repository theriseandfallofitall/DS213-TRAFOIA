# Using the scope

Every control on the scope itself. For a tour with pictures see [FEATURES.md](FEATURES.md); from a computer see [pc-tools.md](pc-tools.md).

## Menus and settings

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

![All menus in large text](screenshots/settings-large.png)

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

## How do I …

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

## AUTO SET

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

On the built-in generator a 1 kHz sine lands on 0.5 V/div and 200 µs/div, centred.

> The OEM firmware had no working auto-set for unlicensed units. This one is licence-gate-free and adds
> the timebase + over-range handling the original lacked.

## Serial decoder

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

## Generator: off at start, and extra modes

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

## Choose your main screen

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

## Your own start-up picture

Put `LOGO.BMP` in the root of the disk: uncompressed, up to 400×240, 1, 4, 8, 24 or 32 bits per pixel. It shows for 1.5 seconds (any key
skips it). `make_usb_files.py logo picture.png` converts and shrinks any image.

Before `LOGO.BMP`, and in update mode, the bootloader shows its own smaller picture. To replace it (256×64,
16 colours), run `ds213ctl.py boot-logo release/BOOT.BMP` (on Linux with the disk
mounted; the command unmounts it).
`boot-logo <backup>/flash.bin` puts the original back. It is written to flash pages of its own: if the power fails
meanwhile, only that picture is spoilt, the scope still starts, and you can run it again.
If a scope keeps anything else in those pages, it refuses and changes nothing.

## Other improvements over the factory firmware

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
