# PC tools

The programs that work with the scope over USB. Setup is in [INSTALL.md](INSTALL.md).

## Browser scope (`gui.py`)

![The browser scope with made-up signals](screenshots/public-gui.png)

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
- **Acquire**, **Trigger**, **Tracks** and **Meters** panels;
  trigger source A/B/C/D, positions for all four tracks, and a draggable trigger
  level. A drag previews locally and writes its final level on release.
- **Generator**: a line with what is really being sent, **Output on** / **Output off**, the OUT / FRQ waves, every
  extra mode with its fields, and **Fire again** for one-shots. Changing OUT or FRQ switches the output on.
- **Analysis views**: open a view on the scope, read its results live and close it. **Show the scope's screen** fetches
  the real picture (about 7 s), because plots such as the spectrum exist only there.
- **Frequency response**: the sweep of [`bode.py`](#frequency-response-bodepy) with a plot and CSV. It holds the link for
  up to a minute. **Stop**, **Output off** or closing the page still puts the settings back; killing `gui.py` does not.
- **Backup**: write `BACKUP.BIN` on the scope's disk, or put its settings back and restart. Press **release USB** before
  copying the file: the page locks the disk.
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

## Command line and the control channel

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

## Plot a recording (`plot_csv.py`)

The GUI recorder exports a CSV of consecutive screen snapshots. `plot_csv.py` splits it back into frames
and overlays them into one scope-sweep view (`--view screen`, default) that matches the LCD, or a
wall-clock strip (`--view strip`). A recorded 1 kHz sine, plotted:

![plot](screenshots/waveform_plot.png)

## Frequency response (`bode.py`)

![Gain against frequency of a simulated low-pass](screenshots/bode.png)

Shows how much a filter or amplifier passes at each frequency. Connect OUT to the circuit's input, put
CH A on that same input and CH B on the circuit's output, share the ground, then use the browser scope's panel, or
close that page and run:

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
  "below resolution" is an upper limit. Gain only, no phase. The sweep, Stop and the return
  of the settings were run on a real scope on 2026-12-30; gain figures from a real circuit were not.

## The AI guide on the scope's disk

`DS213AI.MD` tells an AI assistant how to work the scope safely, and `DS213PC.ZIP` holds the tools it needs, so both
travel with the scope. `flash_usb.py` writes them after an install (`--no-ai-files` leaves them out), the installer page has
a button for it, and this does it by hand:

```bash
python3 tools/usb_files/make_ai_files.py E:/       # the scope's disk, or any folder
```

Then tell the assistant: "read DS213AI.MD on the scope's disk". The files take 140 KB of the 8 MB and can be deleted.

## Using the scope from an LLM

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
