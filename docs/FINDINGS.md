# Findings — DS213 hardware, flash map, recovery, status

Technical facts and constraints discovered working with the Miniware DS213. Canonical status for the
firmware is here; the feature tour is in [FEATURES.md](FEATURES.md).

## Status (2026-12-30): revision 8 released as v2.0.0, all goals met

Open:

- The settings live in one flash sector. Losing power during a save falls back to the defaults; a second copy would prevent it.
- Not tried with real parts: the servo mode, the user-timing mode, Bode plots with a circuit. The free stack was not measured.
- Not tried with a real scope: the installer page on macOS or Linux, or in Edge. The rest is in [manual-tests.md](manual-tests.md).
- `ds213ctl.py disk-backup` blames old firmware when the scope is only busy. After a failed restart `flash_usb.py --restore-disk` is
  skipped without saying so.

### How it works

`DS213-TRAFOIA/` builds the Miniware OEM scope app (V1.22) from source on Linux (`build.sh`,
`arm-none-eabi-gcc` 13.2.1), DFU-flashed to `0x08008000`, and boots the scope UI. A host **control
channel** (`Program/APP/Control.c`) sets/reads every config item, captures waveforms, reads the scope's
own measurements, drives position/trigger, and grabs a true device screenshot — live, while the screen
keeps running. It rides a **reserved sector of the USB mass-storage disk** (no new USB descriptor → no
enumeration risk). Verified on hardware: `host/selftest.py` 102/102 (revision 8, 2026-12-30), device-free
`host/test_wire.py` 57/57. Both project goals (standalone scope + live LLM control), plus the PC GUI (`host/gui.py`), are
met. Mailbox LBAs (8 MB disk, 2048 blocks of 4 KB): cmd `blkcount-3` (=2045), rsp `blkcount-4` (=2044) —
firmware reports `SectorAmnt` as the LAST LBA, so the Linux block count = firmware `SectorAmnt + 1`.

The standalone scope also gained **front-panel long-presses** (HW-verified 2026-06-13): hold **Run** =
AUTO SET (autoscale + centre + trigger), hold **Menu** = ZERO ALL (tracks + cursors to default), hold
**Ch** = UART/SPI/I2C protocol decode (modal screen; also drivable headlessly via `DDEC`/`scope_decode`). The 2026-06-14 hardware
check on a live 9600 UART counter was of the decoder that revision 8 replaced.
See "Firmware internals" below, [FEATURES.md](FEATURES.md), and the canonical decode description in
`CLAUDE.md`.

**Zero-offset auto-calibration** (HW-verified 2026-06-13): the trace baseline shifted when changing V/div
because the per-range offset coefficients `Diff[CH][Range]` were uncalibrated. The factory `Correction()`
routine fixes this — re-enabled (was licence-gated on **K4+K3**, also `CAL` over USB / `scope_calibrate`)
and hardened so it converges on the sensitive ranges (the OEM single-pass `Diff += (n-VAVG)` underflowed
on a railed range and the restore-on-fail then put the bad default back). Result: **ranges 50mV..10V
calibrate to within ±2 px** of centre. **Hardware limit:** 10mV and 20mV cannot be zeroed on this unit —
even AC-coupled (input = true 0) they sit railed/+55 px and 10mV won't move with any offset or position.
The front-end amp's intrinsic offset, referred through the high gain, needs a DAC position below the
`Diff + CALIBRAT(Slope,100)` = 211 floor at the centre detent; the offset DAC can't reach it (the OEM
defaults railed them too). An analog-range limit of the two most sensitive ranges, not firmware-fixable.
`Diff[ch][range]` is readable/settable over USB via `GDIF`/`SDIF` (`ds213ctl.py getdiff/setdiff`).

Selected OEM-changelog features were back-ported (HW-verified 2026-06-13, no vendor source): **10x
probe** as two extra coupling stops `DC10`/`AC10` on `CPA`/`CPB` (`Val>=3` → shown V/div label and
every measured voltage scale x10; display-only, calibration untouched — confirmed exactly ×10 on
hardware; `DC100`/`AC100` do the same ×100), and a **SaveBuf/SaveCSV anti-freeze** bound on the FPGA buffer-full poll. The ADC-model
parameter-table selection (V1.24/V1.26) was *not* reproduced: it needs the vendor's per-ADC
`Diff[]`/`Gain[]`/`Slope[]` constants, absent from any source here. Live `selftest.py` passes in full with
the generator OUT looped to CH A, or to CH B with `--wire B` (the gen check now measures under DC — AC overshoot used to red 3 of
them); with no loopback wire the gen-signal assertions fail as expected (environmental, not firmware).

The custom-kernel "llmshell" WebUSB-RPC line that was once carried as a fallback has been removed (it
never enumerated RPC on hardware); it is recoverable from git history if ever needed.

## Hardware & architecture

- **Device:** Miniware DS213 (PCB rev V2.0, see `DS213 V2.0_SCH.pdf`).
- **MCU:** STM32F103VET6 (Cortex-M3, 512 KB flash, 64 KB RAM). DPIDR `0x1BA01477`, IDCODE `0x10036414`
  (STM32F103 high-density), Cortex-M3 r1p1.
- **FPGA:** SRAM-based, drives ADC sampling/timebase. Reconfigured **every boot** from a bitstream in
  flash at `0x08070000`, by the resident bootloader routine `BiosInit @0x08000101` (the app calls it).
- **Flash map:** DFU bootloader `0x08000000`, APP `0x08008000`, FPGA bitstream `0x08070000`
  (size `0x0D800`), LOGO `0x0807D800`: a plain 256x64, 16-colour BMP (8310 bytes) in pages of its own. The bootloader draws
  it at every power-on, before it chooses between the app and DFU mode, takes only palette and pixels from it and checks
  nothing (read from the bootloader's own code, V3.73C). The FPGA image ends at `0x0807B6D8`.
- **Screen:** 400×240 LCD; its GRAM is readable, which is what makes the true-screenshot path possible.

## Pinout (physical ↔ MCU)

- **No spare digital ports.** The schematic shows no P1–P4 connector, and driving `PB8`–`PB11` is harmful:
  `PB8` holds the power on, `PB9` enables the ADC and the -3 V rail, `PB10` and `PB11` are FPGA lines. The only output is OUT (`PA4` DAC or
  `PA2` timer). Limits: [research/hardware-limits.md](research/hardware-limits.md).
- **Analog inputs:** CH1 (A, yellow) and CH2 (B, blue).
- **SWD / USB (shared):** `SWD` pad = SWDIO = `PA13` (pin 72), `SWC` pad = SWCLK = `PA14` (pin 76).
  Tied to the USB data lines via `R59`/`R60` (USB D+ = PA13, D− = PA14) — see the SWD section below for
  why only one of USB/SWD is active at a time.

## FPGA bitstream — SWD write latches, DFU does NOT

The FPGA bitstream cannot be reliably programmed via the DFU disk on this unit: a DFU `.ADR`/`.bin`
write reports the full clean success markers (`FPGA_CFG.SET`→`.USE`, `STMU_213_018.rdy`) but the FPGA
never configures ("FPGA configuration error" persists). **The fix: write the bitstream directly to flash
`0x08070000` over SWD with J-Link** (`verifybin` = byte-for-byte match), then flash a factory app. After
that the device boots the stock UI normally.

- Recovery tooling: `recovery/factory_ds213/swd_flash.ps1` (`-Probe` to verify attach, no arg to
  flash), `swd_probe.jlink`, `swd_flash_factory.jlink`. Flashes `STMU_213_018.bin` → `0x08070000`
  (verified) + a factory app `.hex`; leaves the DFU bootloader untouched. `swd_flash.ps1` holds the path of
  `JLink.exe`: set it for your PC first.
- The factory FPGA payload is version-independent: `STMU_213_018.bin` is byte-identical across factory
  APP 1.24/1.26/1.27, and `FPGA_CFG.ADR` = `0x08070000` in all. Only the write *method* (SWD vs DFU)
  matters, not the app version.

## SWD attach — the 2-centre-button trick

**USB and SWD share the same MCU lines** (USB D+ = SWDIO/PA13, D− = SWCLK/PA14, via `R59`/`R60`), so
only one can be active at a time. In a normal boot AND in DFU mode, SWD fails ("Failed to initialize
DAP") even though VTref reads ~3.29 V. **SWD only comes alive when you hold the TWO CENTRE buttons at
power-on** — that mode keeps SWJ enabled. No NRST needed (there is no NRST breakout pad). Wire J-Link
VTref→3V3, SWDIO→`SWD` pad, SWCLK→`SWC` pad, GND→GND. BOOT0→3V3 (ROM bootloader) is an alternative
SWD-alive method if the 2-button mode ever fails.

- **Gotcha:** the J-Link tristates SWDIO/SWCLK when no session is open, but **stray flying leads left on
  the SWD pads corrupt USB enumeration** (`descriptor read/64, error -71`) — the pads are the USB D+/D−
  lines. Remove all leads before using USB.

## Recovery / DFU notes

- DFU mode = power off, hold **Pause**, power on → a removable `DFU_V3` disk appears.
- DFU writes only the APP/FPGA/STMU regions; the bootloader at `0x08000000` is never touched, so a bad
  app flash is fully reversible — re-flash any APP `.hex` (e.g. `DS213-TRAFOIA/build/DS213_GCC.hex`)
  or run the full stock restore: `recovery/factory_ds213/FLASH_PROCEDURE.md`.
- On Linux flashing uses `recovery/dfuload/dfuload`; on Windows, `recovery/dfu_write_windows.py`
  (`flash_usb.py` uses it; a `.hex` needs the raw writer: a plain file copy can be renamed `.ERR`, or ignored and still renamed `.RDY`). `.ADR` files copy
  fine; `.bin` needs a raw write too (`recovery/factory_ds213/flash_factory.py`).
- **How the bootloader (V3.73C) takes a `.hex`**, read from its code (handler at `0x080001A8`, directory scan at
  `0x08000560`) and confirmed on a scope on 2026-12-30:
  - It parses and programs each data sector as it arrives, in the order it arrives, wherever it lies on the disk. It erases
    a 2 KB page when data for the page's first address arrives, so a file must start each page it uses at its beginning.
  - Until it sees a `.HEX` entry with a start cluster, it ignores sectors below disk offset `0xAA00`, and those up to `0x1000` behind the last sector it had seen at its last
    reset. That is no error. A file placed there loses its first 4 KB, or everything.
  - Once it takes data, each record must be `:`, hex, CR LF. Anything else, also data after the end record that does not start with a line feed, is an error, and it
    ignores all data until the next reset.
  - `.RDY` means "no error so far", not "installed". `.NOT` means an address outside the app area. `.ERR` means an error, or an ending it does not know (also a
    browser's `.crswap`). After any of them, the disk drops off USB for about 0.8 s and the bootloader resets.
  - Names starting with `_` are left alone, but their data is still programmed.
  - The raw writers put the data at `0xF000`, clear of all this. A normal file copy lands wherever the system finds room, so
    whether it works is luck.

## Firmware build notes

- The `Makefile` builds with `-Og`; the linker script `STM32F103VCT6_APP.ld` links the APP at
  `0x08008000`. The scope tree builds with `arm-none-eabi-gcc` via its own `Makefile`/`build.sh`
  on Linux and Windows (Windows→Linux build fixes are documented inline in `build.sh`).

## Firmware internals (key scan, acquisition, trace orientation)

Non-obvious facts learned adding the front-panel AUTO SET:

- **Keys / long-press.** `Sys.c SysInt()` is the 1 ms tick; keys are scanned every 20 ms into `nKeySt`
  (active-low bits K1=0x1..K4=0x8), with press edges in `KeyAct` bits 4–7 (`Kn_ACTn`) and release in
  bits 8–11. K1 = Run/Hold, K2 = quick shelf, K3 = source or channel of the selected item, K4 = trigger-level
  tap and shift modifier (`K4+Kx` combos).
  Long-press is a project addition: a key held ~0.7 s (35 × 20 ms) sets the `LongKey` global, consumed
  in `PollControl()` → `AutoSet()` (K1) / `ResetChannels()` (K2) / `DecodeMode()` (K3). The **K4+K3**
  short combo (in `Main.c`) runs `Correction()` (zero-offset auto-calibration); the factory gated it
  behind `Hw.LicenceOk`, now removed.
- **VMAX/VMIN need a completed capture — and a settled one after a gain change.**
  `FPGA_ByteRd(dev, VMAX/VMIN)` is only valid **after** the FPGA raises `ScrnF` (screen-full); the factory
  re-arms the next capture with `SmplStart()` from `DispSync()` in the draw loop. A **blocking** routine
  (`Correction()`, `AutoSet()`) freezes that loop, so it must re-arm and wait for `ScrnF` itself before
  each read — otherwise it reads stale registers (this is why the first AutoSet once "never detected" a
  signal). Additionally, the **first** captured frame right after a range/gain change (`SetRange` via
  `CtrlUpdate`) is still contaminated by the previous gain (analog settle + the frame already in flight),
  so it under-reads the swing. `AutoMinMax()` (`Control.c`) therefore takes **two** captures and keeps the
  second; without that, AutoSet's first sweep saw a small swing and picked too coarse a range until a
  second run. (The one-time DC→AC settle is a separate `AUTO_AC_mS` = 900 ms delay.)
- **0.2 V/div and finer read about 1/30 of the signal on the test unit's CH A**, measured 2026-12-30 with OUT wired to
  CH A: 100, 300 and 600 mVpp at 1 kHz, AC and DC coupled, all shrink alike, while 0.5 V/div and up are right. So it is
  not only over-range (next item). **It is a hardware fault of this unit's CH A:** CH B reads the same signals correctly
  from 1 V/div to 50 mV/div (measured the same day), the range code is unchanged from `main`, and CH A's two finest ranges
  never calibrated (offset 0). These ranges use an input path of their own: S3, R51 and U1B are the parts to check.
  Software cannot repair it: the signal is lost before the converter, and no setting reaches that path.
- **Over-range collapses small, it does not rail.** When the input Vpp exceeds the screen full-scale
  (`8 × V/div`), the analog front-end saturates and its output **collapses toward mid-scale** (small bumps
  near centre) instead of railing top/bottom — so VMAX−VMIN, and every Vpp built from it, reads a tiny
  wrong value (e.g. a 2.5 V square at 0.2V/div reads ~88 mV). Device on-screen and host `MEAS` agree, so
  it is the analog input-range limit, not a firmware/scale bug; the reading is correct at every range
  where the signal fits. This also fools autoscale (it measures the collapsed value). The menu
  `AC10`/`DC10` is display-scaling only and does **not** extend input range — large signals need a real
  10x attenuating probe.
- **`Track[]` Y-pixels are bottom-origin.** Trace samples (and `FPGA_ByteRd` min/max) run **0 = bottom,
  200 = top** — higher voltage is a *larger* value. The device LCD draws them that way; the host
  renderers (`gui.py`, `screenshot.py`) must plot `Y_SIZE - sample` or the trace shows upside-down.
- **`CtrlUpdate(item)` applies one menu item to hardware immediately** (range/coupling/offset/timebase/
  trigger), independent of the draw loop — which is what lets AutoSet drive the scope while blocked. But
  the on-screen menu indicator only refreshes when `Menu[item].Flg |= UPDT` is also set; changing `.Val`
  + `CtrlUpdate` alone leaves the displayed value (e.g. RUN/HOLD) stale.

## Open / optional

- **Transport B (a composite CDC/WebUSB interface) is not implemented and probably not needed.** The
  reserved-sector channel is ~95 ms/cmd host-bound and a live GUI frame is one round-trip (`CAPA`,
  ~10 Hz) — fine for control + the browser GUI. A composite interface would only buy a much
  higher-framerate PC GUI, at the cost of reintroducing USB-descriptor / enumeration risk.

## Known bug — front-panel dial occasionally reverses direction (UNFIXED, 2026-06-15)

One of the two rotary encoders occasionally registers a step in the **wrong direction** while turning.
Cause: the decode in `Sys.c` `SysInt()` (2 ms sample) derives direction from a single A-falling /
B-rising edge with **no quadrature state validation and no bounce rejection** — at a detent, mechanical
contact bounce produces a stray edge that decodes as a reverse step.

The two encoders are **different types** and must be handled differently: one behaves as a normal
quadrature encoder; the other (call it **dial X**) effectively changes *both* lines per detent, so any
decoder that splits that into an intermediate `01`/`10` state misreads the direction (this is *also* the
mechanism of the occasional reversal). Two blind fixes were tried and **reverted** because each broke
dial X — a quadrature transition-table + accumulator (dial X netted to zero → **dead**), and a 2-sample
input glitch-filter (split dial X's both-line change → **one direction only**). A uniform decoder can't
serve both.

**To fix properly:** flash an instrumented build that keeps the stock decode (so the device stays usable)
and adds a hidden ring buffer logging the raw 4-bit encoder state (`EncdInp >> 12`) on every change, plus
a control command to dump it (mirror `TBUF`/`DLOG` in `Control.c`). Capture dial X turning one detent CW
then one CCW, read the two state sequences over USB, and from them build a **per-encoder state machine**
tuned to each dial's actual pattern + rest state. Do NOT attempt another blind/uniform decoder change.
Stock decode is currently shipped (both dials work both ways, reversal present).
