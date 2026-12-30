# CLAUDE.md

Guidance for Claude Code (claude.ai/code) working in this repo.

## What this is

Build/extension workspace for the **Miniware DS213 oscilloscope** — **DS213 ONLY**. It builds the
Miniware OEM scope app from full source and adds a host/LLM control channel, so the device is a
standalone scope on its own screen **and** live-controllable over USB at the same time. Goal +
rationale: `docs/DESIGN.md`. Hardware facts / flash map / recovery: `docs/FINDINGS.md`.

**Critical mandate:** never build or flash for DS203, LA104, or any other device. Every linker script,
pin map and image here assumes DS213 hardware.

## Layout

- `DS213-TRAFOIA/` — **the product.** OEM scope from source + control channel. Self-contained
  (own `Libraries/`, `Makefile`, `STM32F103VCT6_APP.ld`); depends on nothing else in the repo.
  - `Program/APP/Control.c` — host command/response hook + front-panel long-press actions.
  - `Program/APP/Decode.c` — on-device logic capture + UART/SPI/I2C decoders (K3 long-press modal);
    `SerialView.c` (UART slicer + history) and `UserFiles.c` (WAVE/LOGO parsers) are hardware-free and PC-tested.
  - `Program/APP/Analysis.c` — integer analysis engine (spectrum, persistence, XY, meter, maths, trend, RC, servo/NEC); hardware-free, PC-tested.
  - `Program/APP/Views.c` — the full-screen views that draw it (`docs/using-the-scope.md`, "Analysis views").
  - `host/` — PC tools: `ds213ctl.py` (the `Scope` class + CLI), `gui.py` (browser scope; its larger panels are
    `gui_generator.py`, `gui_views.py`, `gui_response.py`, `gui_backup.py`, see `PANELS`),
    `mcp_factory.py` (LLM/MCP surface), `screenshot.py`, `bode.py` (gain against frequency, OUT into a circuit),
    `plot_csv.py` (plot a recorded
    waveform CSV; `--view screen` overlays frames into one LCD-comparable sweep),
    `selftest.py`, `test_wire.py`.
  - `build.sh` → `build/DS213_GCC.hex`. See `DS213-TRAFOIA/README.md`.
- `recovery/` — un-brick tooling. `dfuload/` (DFU writer used to flash, built from source),
  `dfu_write_windows.py` (Windows DFU writer), `factory_ds213/` (DFU + SWD factory restore).
- `factory-images/` — stock factory images + FPGA bitstream; recovery payloads consumed by
  `recovery/factory_ds213/`. Keep the zips **and** the extracted trees (tooling reads the latter).
- `release/` — ready-to-use artifacts: `DS213_scope.hex`, `SHA256SUMS.txt`, `run-gui.sh`, `mcp.json`.
- `docs/` — `DESIGN.md` (goal/rationale), `FINDINGS.md` (hardware, pinout, flash map, recovery,
  status), `INSTALL.md` (flash + deps + MCP setup), `FEATURES.md` (picture tour), `using-the-scope.md`, `pc-tools.md`, `developer-notes.md`,
  `CREDITS.md`. Board schematic: `docs/DS213 V2.0_SCH.pdf`.

## Build / flash / test

```bash
DS213-TRAFOIA/build.sh                                   # -> build/DS213_GCC.hex (arm-none-eabi-gcc)
python DS213-TRAFOIA/host/flash_usb.py                   # Windows: back up, enter DFU mode, write, verify; no buttons on rev 8
# Linux: ds213ctl.py dfu (or power off, hold Pause, power on), then
recovery/dfuload/dfuload /dev/sdX cp DS213-TRAFOIA/build/DS213_GCC.hex
# Skills: `ds213-flash` (build, flash, check) and `ds213-control` (use the scope), in .claude/skills/.

# Host control + tests (no reflash needed to drive the control surface):
python3 DS213-TRAFOIA/host/ds213ctl.py set OUT SQR        # set any Menu[] item (named values)
python3 DS213-TRAFOIA/host/ds213ctl.py get TIM           # read any item back
python3 DS213-TRAFOIA/host/ds213ctl.py --list            # every item + its named values
python3 DS213-TRAFOIA/host/ds213ctl.py measure A          # the scope's own Vpp/Frq/Duty/...
python3 DS213-TRAFOIA/host/ds213ctl.py autoscale A        # put a trace on-screen
python3 DS213-TRAFOIA/host/ds213ctl.py set CPA AC10       # x10 probe: AC coupling, V/div+measure x10
python3 DS213-TRAFOIA/host/ds213ctl.py screenshot -o s.png    # render the scope view (Pillow)
python3 DS213-TRAFOIA/host/ds213ctl.py devshot -o lcd.png     # TRUE LCD-GRAM device screenshot
python3 DS213-TRAFOIA/host/gui.py                        # browser scope -> :8213 (stdlib only)
python3 DS213-TRAFOIA/host/selftest.py                   # live tests on the scope, exit 0/1
python3 DS213-TRAFOIA/host/test_wire.py                  # wire format, no scope needed
```

- **No sudo** once `DS213-TRAFOIA/host/99-ds213.rules` is installed (udev rw on `0483:5720`).
- `selftest.py` is the live regression suite — run it after any control-surface change (unattended,
  exit 0/1). `test_wire.py` runs the wire-format checks with no device. `gui.py --synthetic` runs the
  GUI with no hardware.
- **MCP/LLM surface**: `host/mcp_factory.py` wraps the `Scope` class as 47 `scope_*` tools, including —
  `ping`, `list_items`, `get`, `set` (CPA/CPB `AC10`/`DC10` = x10 probe), `measure`, `autoscale`,
  `status`, `configure`, `observe`, `text_size`, `probe_status`, `probe_noise`, `probe_toggle`,
  `probe_reset`, `probe_zero` (requires physically shorted input; up to 20 s; signed DAC ticks and
  peak-to-peak ADC-count noise), `set_position`, `set_trigger`, `capture`, `capture_all`,
  `calibrate` (zero-offset auto-cal),
  `autoset` (on-device AUTO: V/div + time/div + centre + trigger), `zero` (traces+cursors to centre),
  `reboot` (RST warm-reboot, into APP not DFU), `decode_log` / `term_buffer` (last decode text / shell),
  `get_diff` / `set_diff` (per-range zero-offset trim), `screenshot` (reconstructed),
  `device_screenshot` (true LCD GRAM), and `decode` (headless UART/SPI/I2C protocol decode over USB —
  the on-device decode engine, driven remotely; the device must be off the front-panel decode modal). Registered in root `.mcp.json`, launched with `uv run python`.

## Control channel (`Program/APP/Control.c` + `host/ds213ctl.py`)

Command/response over a **reserved sector of the USB mass-storage disk** — no new USB descriptor, so no
enumeration risk. Hooks in `AppDisk.c` (`ControlDiskWrite`/`ControlDiskRead`). Mailbox LBAs on the
8 MB disk: cmd `blkcount-3`, rsp `blkcount-4` (firmware reports `SectorAmnt` as the LAST LBA, so the
Linux block count = firmware `SectorAmnt + 1`).

Command set:
- `SET`/`GET <idx> <val>` — any `Menu[]` item (host names every enum in `ds213ctl.py` VALUES).
- `CAP <trk>` — one waveform snapshot (360 samples); `CAPA` — all 4 tracks in one reply (~10 Hz GUI).
  `Track[]` Y-pixels run **0=bottom .. 200=top** (high voltage = large value), so the host renderers
  (`gui.py` canvas, `screenshot.py`) plot `Y_SIZE - sample` to match the physical screen right-side-up.
- `MEAS <ch>` — on-screen auto-measurements (Vpp/Vmax/Vmin/Vavg/Vrms + Frq/Cyc/Duty/TwH/TwL).
- `YN <ch> <val>` / `VT <ch> <val>` — vertical position `Yn[ch]` / trigger level `Vt[ch]`; `VT` also
  selects that channel as the single trigger source `Menu[V_T].Src` (the scope triggers on one channel
  at a time). These drive side-array knobs the factory UI keeps outside `Menu[]`, so they are **not**
  reachable via `SET`.
- `GDIF`/`SDIF <ch> <range> [val]` — read/set the per-range zero-offset coeff `Diff[ch][range]` over USB
  (host-side offset trim + cal diagnostics, more authority than the on-device `Menu[CAL]` knob). Host:
  `ds213ctl.py getdiff/setdiff`, `Scope.get_diff()`/`set_diff()`; MCP `scope_get_diff`/`scope_set_diff`.
- `SCRN`/`SROW` — LCD GRAM read-back → true device-screen screenshot (`devshot`; 400×240 in ~6.7 s;
  panel is BGR565 and GRAM reads bottom-to-top, both undone in `screenshot.device_image`).
- `CAL` — run the factory zero-offset auto-calibration (`Correction()`): recomputes the per-range
  `Diff[]` offsets + `Slope[]` so the baseline stops shifting when V/div changes. Blocking (~15 s);
  leave inputs open/grounded. Same routine as the front-panel **K4+K3** combo (`ds213ctl.py calibrate`).
- `PROBE GET/ON/OFF/RESET/ZERO` — inspect or control per-channel probe correction. `GET` reports
  enabled, signed offset in DAC-correction ticks (±128), and peak-to-peak noise in ADC counts.
  `ZERO` sweeps all ten ranges and must only be issued after the selected input is physically shorted;
  it is bounded by the host to 20 seconds and restores the previous calibration on unstable/noisy,
  SPI-fault, or out-of-limit failure.
- `DTEST` → `DTEST 7` when the deterministic synthetic UART/SPI/I²C decoder vectors all pass.
  Host invocation: `python3 DS213-TRAFOIA/host/ds213ctl.py dtest`.
  This is an in-firmware decoder self-test, not an external-input or wiring test.
- `DLOG` — export the **last on-device protocol decode** (UART/SPI/I2C) as a text log (header + ASCII
  line + tagged hex line) into the response sector. The modal `DecodeMode()` keeps its byte store after
  exit, so the host fetches it post-decode (no FatFs on the device → the host writes the file). Host:
  `ds213ctl.py decode-log [-o file]`, `Scope.decode_log()`; MCP `scope_decode_log`.
- `DDEC <proto> <baudIx> <src>` — run ONE protocol decode **headlessly** (no front-panel modal,
  same trigger-aligned + auto-timebase engine as `DecodeMode()`) and return the decoded data bytes
  raw in the response sector. proto 0=UART/1=SPI/2=I2C; baudIx 0=AUTO else index into
  9600/19200/38400/57600/115200; src 0=A..3=D. Host: `ds213ctl.py decode [--proto/--baud/--src/-n]`,
  `Scope.decode()`, MCP `scope_decode`. The device must be on the normal scope screen (the
  modal answers `ERR decode screen is open`).
- `DBIT <ch>` — debug: one fresh logic acquisition, return that channel's RAW pre-threshold analog
  bytes (ch 0=A 1=B) for off-device threshold/bit-slice analysis. `Scope._exchange("DBIT …")`.
- `TBUF` — dump the newest decode history text (works during and after the modal) so the on-screen
  console is inspectable over USB without a pixel screenshot. `Scope.term_buffer()`.
- `DFU` — restart into DFU mode (`DfuEntry.c`), only with the known bootloader; the watchdog restarts the scope after
  about 26 s. Start writing within 8 s. Host: `dfu`, used by `flash_usb.py`. Not over MCP.
- `BACKUP [1]`, `RESTORE` — write `BACKUP.BIN` (512 KB flash + settings) to the USB disk (1 = replace), or put its
  settings back (nothing is saved after that until a restart; the panel and `restore-settings` restart it). Codes: `BackupText()`. Host: `disk-backup`, `restore-settings`. Not over MCP.
- `BOOTLOGO` — copy `BOOT.BMP` from the USB disk to the bootloader's picture. Host: `boot-logo [file]`. Not over MCP.
- `ROM <n>` — 256 bytes of flash, read only; used to verify and back up.
- `RST` — warm-reboot the app (`NVIC_SystemReset`, persists settings first). No reply (device resets); `Scope.reboot()` is fire-and-forget.
- `AUTO` — run the one-button AUTO SET on-device (same as a Run/K1 long-press): auto V/div + time/div +
  vertical centre + trigger. Blocking (~few s). Host: `ds213ctl.py autoset`, `Scope.autoset()`,
  `scope_autoset` MCP, GUI **Auto Set** button.
- `ZERO` — all traces + cursors back to screen centre (Menu/K2 long-press). Host: `ds213ctl.py zero`,
  `Scope.zero()`, `scope_zero` MCP, GUI **Zero** button.
- `THEME [n]`, `WAVE [n]` — screen colours; report or load `WAVE<n>.TXT` (`WAVE n state points`, state 0 = OK).
  Host: `theme`, `wave`; MCP `scope_theme`, `scope_user_wave`.
- `LAYOUT [n]` — main-screen layout 0..3 (classic, bench-meter, full-sweep, channel-ledger). Host: `layout`; MCP `scope_layout`.
- `VIEW [n [ch|- [tim]]]` — read, open (1..8) or close (0) an analysis view; replies `VIEW <n> <len>` + key=value lines. Host: `view`; MCP `scope_view`.
- `DMODE <proto>`, `DKEY <1..12>` — open the decode screen and press its keys (`decode-screen`, `decode-key`). Not over MCP.
- `GEN [ON|OFF|FIRE|<mode> params]` — extra generator modes and OUT OFF. Answers what is really sent:
  `GEN mode centi-Hz duty‰ low-mV high-mV extra busy`. Modes and limits: `MODE[]`/`PAR[]` in `GenX.c`, mirrored by
  `GEN_MODES`/`GEN_PARAMS` in `ds213ctl.py`. Host: `gen`, `Scope.generator()`, `scope_generator`.
- `PING` → `PONG`.

`CAPA`/`SCRN`/`SROW` need the rebuilt hex flashed; the host auto-detects and falls back on older
firmware. Transport is fast + validated: on Linux, response reads use a persistent `O_DIRECT` fd (~6 ms, fresh)
and every reply is matched to its command (verb+args+seq) — a 2-ch GUI frame is ~103 ms (~10 Hz).

## Firmware behaviour added on top of OEM

- **Settings auto-persist** across reboot (`AutoSave()` in `Control.c`, debounced ~3 s; the OEM only
  saved on K4+K2). Persistence lives in a **fixed reserved SPI-flash sector** (`SaveParam`/`LoadParam`
  in `File.c`, sector `SectorAmnt-5` via `Hw.pSpiFlashSecW/Read`), **not** a FAT `<SN>.PRM` file. The
  OEM stored it as a directory file; under the project's frequent `AutoSave` the OEM FAT12 dir code piled
  up duplicate `<SN>.PRM`/`.BAK` entries until `OpenFileRd` returned a junk match → `LoadParam` read a
  bad cluster, checksum failed, and **every reboot fell back to defaults** (the "settings not kept" bug,
  fixed 2026-06-15). A fixed sector has no dir entry, so no save frequency can corrupt the FAT.
  `CleanParamDir()` (called at boot from `Main.c`) one-time-purges the stale `<SN>.PRM`/`.BAK` dir
  entries (writes a dir sector only when it changed → no wear once clean). `SettingsSum()` excludes the
  live `BTY` battery item so a battery voltage on a threshold can't churn the dirty-check.
- **PC link is togglable** in the settings menu (Menu, Device, PC link; `SPCL` Pop entry) — OFF makes the firmware
  ignore the host: command writes are swallowed, never run (only the device menu can re-enable).
- **Zero-offset auto-calibration is reachable again** (`Main.c` K3 handler): the factory wired its
  `Correction()` cal to **hold K4 + tap K3**, but gated it behind `Hw.LicenceOk` — unlicenced units
  *powered off* on that combo instead of calibrating, leaving the per-range `Diff[]`/`Slope[]` offsets
  uncalibrated, so the trace baseline jumped when V/div changed. The licence gate is removed: K4+K3 now
  always runs `Correction()`. Also exposed over the control channel (`CAL`) / `scope_calibrate` MCP tool.
  (`Menu[CAL]` remains the *manual* per-range offset trim — encoder adjusts `Diff[Track][Range]`.)
- Default speaker volume 10%. Migration uses an `APP_VER` byte in the PRM so calibration is preserved
  (no `PARAM_VER` bump).
- **10x/100x probe attenuation** (x10 is in the OEM V1.26/V1.27 changelog): the per-channel coupling item (`CPA`/`CPB`)
  also has `DC10`/`AC10`/`DC100`/`AC100` (`COUPLER[]` is 7 wide, `Menu[CPx].Max`=6). `ProbeFactor()` gives x10 for
  `Val` 3-4 and x100 for 5-6; the SHOWN V/div label (`V_RANGE_X10[]`/`V_RANGE_X100[]`) and every computed/measured
  voltage scale with it (`UpdtMainMenu` and `Control.c MeasChannel`) — display-only; the analog gain/`Gain[]`/
  `Diff[]`/`Slope[]` calibration is unchanged. `Value & 1` already maps the DC entries to DC and the AC entries to AC in
  `CtrlUpdate`, so the hardware path is untouched. Selectable on the device coupling knob, via the GUI
  coupling dropdown, or `SET CPA AC10`; persists with the normal menu save (no extra PRM field).
- **SaveBuf/SaveCSV anti-freeze** (OEM V1.26 changelog): the `while(~St & FULL)` FPGA "buffer full"
  polls in `File.c` `SaveBuf`/`SaveCsv` were unbounded (a stuck FPGA hung the UI). Now
  `WaitBufferFull()` waits by the clock with progress on screen, stops on any key (`SAVE_STOP`) and gives up without
  a trigger (`SAVE_NOTRIG`).
- **Not reproduced** (OEM V1.24/V1.26 "ADC-model param tables by DFU string"): the DFU bios fills
  `Hw.pAdcTypStr`, but selecting per-ADC calibration needs the vendor's per-ADC `Diff[]`/`Gain[]`/
  `Slope[]` constants, which are not in any source here — inventing them would mis-calibrate real
  hardware, so it is intentionally left out. (Boot already loads the U-disk PRM via `LoadParam()` in
  `Main.c` before the main loop.)
- **Front-panel one-button AUTO SET** (`Control.c` `AutoSet()`): **hold Run (K1) ~0.7 s** (or the `AUTO`
  control command / `scope_autoset` MCP / GUI **Auto Set** button) — finds the live channel(s), picks the
  **finest non-clipping V/div** (sweeps ranges tracking the *calibrated* Vpp = raw swing × `cYSCALE[r]`, so
  the **over-range collapse can't fool it** — an over-ranged range folds to a near-full raw swing but a
  much smaller true voltage; the coarsest range anchors the true amplitude and it takes the finest range
  whose Vpp stays ≥ half that, swing ≤ `AUTO_SWING_MAX`=176 of 200px), centres each trace (midpoint→Y 100,
  no clipped edges), **auto-picks the timebase** and arms a mid-trace rising trigger on the strongest. A short Run tap
  cancels; gives up after ~15 s (`AUTO none`/`AUTO stop`). Blocking, like the factory `Correction()` —
  drives hardware via `CtrlUpdate()` and reads live min/max via `FPGA_ByteRd`, re-arming each frame with
  `SmplStart()` + waiting `ScrnF` (the draw loop is paused while it runs, so it can't lean on it).
  **Auto-timebase** (`AutoTimebase()`/`AutoCycle()`): it now drives `WaveFormExtract()` itself to fill
  `Track[]` while blocking, then `TimeMeasur()` for the primary channel's cycle width in px, and steps
  `TIM` so a period spans ~`AUTO_CYC_MIN..MAX` (80..220 of 360px ≈ 2-4 cycles) — a faster timebase widens
  each cycle, slower narrows it; when <1 cycle frames (cycle reads 0) it steps slower to pull cycles in,
  and on a genuinely aperiodic line (e.g. UART) it restores the entry timebase.
- **Front-panel ZERO ALL** (`Control.c` `ResetChannels()`): **hold Menu (K2) ~0.7 s** — all tracks back
  to screen centre (`Yn`→100, `Vt`→128). The V cursors also move to the screen middle (`V_1`=112,
  `V_2`=87 — straddling 100, factory 25px gap kept); the T cursors stay at the factory columns
  (`T_1`=90, `T_2`=120).
- **Extended signal generator** (`Sys.c` `GenApply`/`GenTick`, OUT/FRQ knobs): the OUT wave list grows
  from 4 to 9 — `Sin/Tri/Saw/Sqr` plus `Pul25`/`Pul75` (25%/75%-duty pulses; the square `CCR` is now
  `(ARR+1)*GenDuty/100`, OEM was a fixed 50%), `Noise` (analog DAC/DMA path with `WfBuf` refilled by a
  PRNG each `GenTick`), and `Sweep` (square that walks the `DGTL` freq table; the FRQ knob = sweep rate), and `User` (`WAVEn.TXT`).
  No `Menu[]`/`Pop[]` array resize (the bios PRM layout only persists the mutable `.Val`/`.Src`, and
  `Menu[OUT].Max` is a const layout field = `WUSER`, the ninth entry: `WAVEn.TXT`). `GenInit()` leaves OUT off after `LoadParam()`.
  `GEN_DGTL()` (Menu.h) marks the square-family outputs that may use the full FRQ table up to 8 MHz.
- **OUT is off at every start; extra generator modes** (`GenX.c` hardware, `GenMath.c` hardware-free sums): `OFF` and the
  extra modes are an overlay on OUT/FRQ, never saved. `GenApply()` leaves them alone unless OUT/FRQ really changed, `SET`
  touched them (`GenXRelease()`) or `GEN ON` came, so a redraw (`UPDT`) never switches the output on. `GenXIsOff()` is for
  the header. `TIM6_IRQHandler` belongs to `GenX.c`. Burst counting uses DMA1 channel 2, UART DMA1 channel 7.
  Limits are binding: `docs/research/hardware-limits.md`. Tests: `tools/checks/test_gen.py`.
- **On-device protocol decode** (`Decode.c` + hardware-free `SerialView.c`): **hold Ch (K3) ~0.7 s** → a modal
  screen, live on entry. User-facing keys and behaviour: `docs/using-the-scope.md`, "Serial decoder". Internals:
  - `StreamArm`/`StreamPoll` never block. UART arms a falling-edge trigger at the line's measured midpoint with
    pre-trigger; after 1.5 s without a start bit it takes one untriggered look, so an idle or odd line is still
    measured and reported. The next capture is armed before the last one is decoded. SPI/I2C arm on a clock rise
    or SDA fall with the same fallback.
  - Timebase is ~16 samples/bit for the chosen baud (`PickTimebase`), restored on exit. `SpbQ8` keeps the
    fraction. AUTO (not the default) alternates 100 µs and 20 µs per division.
  - `UartSlice` keeps frames with a valid stop bit; if a window has none, or mostly rejects, it slices anyway and tags every byte
    `DT_FERR`. Never add a "looks like text" filter: that is what made the old screen blank.
  - History is a 2560-entry ring (`ConPush`/`ConDraw`), kept until cleared. Rows are redrawn only when their
    hash changes; the LCD is cleared once, on entry.
  - While it is open `PollModalControl()` answers only PING, CAP, GET, VER, TBUF, DLOG, SCRN, SROW, KEYS and DKEY.
    Anything else gets `ERR decode screen is open`.
  - Hold Run saves the history (`SaveHistory`, text from `ConExport`) as `DECODnnn.TXT`; USB reconnects on leaving.
  - Tests: `tools/checks/test_serial_view.py` (PC) and `DTEST` (device).
- **Files from the USB disk** (`UserDisk.c` reads, hardware-free `UserFiles.c` parses): `WAVE0-9.TXT` → `OUT=USER`,
  `LOGO.BMP` → start-up picture. Formats: `docs/using-the-scope.md`. `BOOT.BMP` (exactly 256x64, 4 bpp,
  8310 bytes) → the bootloader's own picture at flash `0x0807D800`, shown at power-on and in DFU mode. Only `BootLogo.c`
  may write there, on `BOOTLOGO`; it touches those five pages and nothing else (`tools/checks/test_boot_logo.py`).
- **SLOW time base**: `CtrlUpdate()` limits TIM to 20 ms/div in SLOW and keeps the old value in `SlowBackTim`.
- **Colour themes**: `THEMES[]` in `Draw.c`, applied by `ThemeApply()`. Text drawn with fixed colours is unaffected.
- **Main-screen layouts** (`Layout.c`): a table of cell boxes per layout, one scaled waveform painter, `LayoutPlot()` = plot
  rectangle on screen. Classic keeps its own code in `Draw.c`/`Menu.c`. `Track[]`, cursors and trigger stay in 360x200 sample units.
  Text drawn over cells: position it with `MsgPosi()` or call `LayoutDirty()` after it. Check with `tools/checks/test_layouts.py`.
- **Dials on the scope screen**: dial 2 follows `LayoutNext()` (screen order; Classic keeps the factory round), dial 1 on
  CPA/CPB/T3S/T4S uses `ChannelModeStep()`, which leaves out "off". Ch on a
  cell without a job of its own selects the next channel's mode (`ChannelJump`). Tap Pause = trigger level and back (`PauseTap`,
  `TrigLevelJump`, `TrigLevelTurn` in `Shelf.c`).
- **Analysis views** (`Views.c`, page `SETTINGS_VIEW`): a view lends its time base and trigger to `Menu[]` only around `SmplStart()`,
  so nothing is saved or left behind. `ViewsLeave()` restarts the scope's own capture. `gLogic[]` is borrowed within one
  `ViewsRun()` call only; `PopBuf[]` (the unused OEM pop-up) belongs to the views. Check with `tools/checks/test_views.py`.
- **Flash access from the main loop goes through `FlashRead`/`FlashWrite`** (`AppDisk.c`). They hold the USB
  interrupt off for one sector, because it uses the same SPI flash.
- Long-press is detected in the key scanner (`Sys.c` `SysInt`, 20 ms tick): a held key for ~0.7 s sets
  the `LongKey` global (1=K1…4=K4), consumed once in `PollControl()`: K1 `AutoSet`, K2 `ResetChannels`,
  K3 `DecodeMode`.

## Recovery / hardware safety

- Flashing needs DFU mode: `flash_usb.py` enters it by software on revision 8, otherwise hold Pause at power-on.
- Never do a full chip erase over SWD without a backup: it removes the bootloader and the licence number stored in it.
  Backups live in the git-ignored `recovery/device-backup/`. Never publish them or the number.
- DFU never touches the bootloader at `0x08000000`, so a bad app flash is recoverable: re-flash any APP
  `.hex`, or do the full stock restore — `recovery/factory_ds213/FLASH_PROCEDURE.md`.
- `.RDY` on the DFU disk is not proof of an install: the bootloader can ignore a file and still say so. Its rules are in
  `docs/FINDINGS.md` (Recovery / DFU notes) and bind `tools/web_installer/core.js`. After a change there, read the chip back.
- **FPGA bitstream** (flash `0x08070000`) can only be reliably written over **SWD**, not DFU
  (`docs/FINDINGS.md`). **SWD shares the USB D+/D- lines** — enter SWD-alive mode by holding the **2
  centre buttons at power-on**, and **remove all J-Link leads before using USB** (stray leads →
  `error -71`).

## Conventions

- Keep the OEM diff tiny: `Control.c` is the behavioural addition; touch other `Program/` files only
  when necessary.
- After any control-surface change: rebuild if firmware changed, then run `selftest.py` (live) and
  `test_wire.py` (device-free).
- No new top-level dirs for small tests.

## Repo layout

- Keep the stable `DS213-TRAFOIA/` firmware/package root, build entry point, host imports, recovery scripts and release paths in place. Never move them merely to satisfy layout conventions.
- Root files and allowed docs/groups are declared in `.layout.json`. New support scripts belong under `tools/<job>/`; document them in `docs/code.md` and the README Repo map.
- Keep the README a quick introduction and entry point, with a Docs index and Repo map. Preserve technical detail in topic docs; retain third-party notices and original licence scopes.
- Record moves in `docs/moves.md` and update in-repo references. Report cross-repo dependencies; do not edit other repos without approval.
- Run `python3 tools/checks/dev_checks.py` for layout plus device-free host checks. Live selftests and firmware flashing are separate, hardware-affecting operations; never run them as part of documentation checks.
- Enable the staged-snapshot hook once per clone with `git config core.hooksPath .githooks`, preserving any existing hook chain. The hook checks staged docs/config/content, not unstaged fixes. Local hooks can be bypassed; they are not a security boundary.
- Keep generated build/cache/scratch output out of git. Screenshot generators must use an owned loopback-only synthetic backend and page-only headless capture, never desktop capture or private hardware data.
- Before publication, audit the exact candidate tree, image metadata and commit identities. MIT applies only to original contributions; official vendor source publication does not itself establish an MIT grant for vendor material.
