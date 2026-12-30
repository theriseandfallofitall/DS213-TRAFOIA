<h1 align="center"><img src="docs/screenshots/banner.svg" width="100%" alt="DS213 TRAFOIA: new firmware for the Miniware DS213 oscilloscope"></h1>

<p align="center">
<a href="https://github.com/theriseandfallofitall/DS213-TRAFOIA/actions/workflows/ci.yml"><img src="https://github.com/theriseandfallofitall/DS213-TRAFOIA/actions/workflows/ci.yml/badge.svg" alt="Checks"></a>
</p>

<p align="center">
<a href="https://theriseandfallofitall.github.io/DS213-TRAFOIA/"><b>Install from the browser</b></a> ·
<a href="docs/FEATURES.md">All features</a> ·
<a href="#control-it-from-a-computer">Control from a computer</a> ·
<a href="#docs">Docs</a> ·
<a href="#credits--this-is-built-on-others-work">Credits</a>
</p>

A pocket oscilloscope that works on its own **and** over USB at the same time: standalone on its own screen, or driven live from
a browser, a command line or an AI assistant.

> **For the Miniware DS213 only.** Do not flash it to a DS203, LA104 or anything else. This is a hobby project, not made by
> Miniware, and you use it at your own risk.

## What you get

**Four main screens, three colour themes.** Choose them under Menu, Browse, Device.

<table>
<tr>
<td width="25%" valign="top"><img src="docs/screenshots/classic.png" width="100%" alt="Classic"><br>Classic</td>
<td width="25%" valign="top"><img src="docs/screenshots/bench-meter.png" width="100%" alt="Bench meter"><br>Bench meter</td>
<td width="25%" valign="top"><img src="docs/screenshots/full-sweep.png" width="100%" alt="Full sweep"><br>Full sweep</td>
<td width="25%" valign="top"><img src="docs/screenshots/channel-ledger.png" width="100%" alt="Channel ledger"><br>Channel ledger</td>
</tr>
</table>

<table>
<tr>
<td width="33%" valign="top"><img src="docs/screenshots/theme-sunlight.png" width="100%" alt="Sunlight colours"><br>Sunlight colours</td>
<td width="33%" valign="top"><img src="docs/screenshots/theme-blue-amber.png" width="100%" alt="Blue and amber colours"><br>Blue and amber colours</td>
<td width="33%" valign="top"><img src="docs/screenshots/settings-large.png" width="100%" alt="Large text"><br>Large text</td>
</tr>
</table>

**Quick settings, auto set and trigger.** Tap K2: dial 2 picks a card, dial 1 changes it. Hold K1 and the scope sets itself. Tap K4 for the trigger level, and again to go back.

<table>
<tr>
<td width="33%" valign="top"><img src="docs/screenshots/shelf.png" width="100%" alt="Quick settings over a live trace"><br>Quick settings over a live trace</td>
<td width="33%" valign="top"><img src="docs/screenshots/trigger.png" width="100%" alt="Trigger level in one tap"><br>Trigger level in one tap</td>
<td width="33%" valign="top"><img src="docs/screenshots/page-tools.png" width="100%" alt="Auto set, calibration and files"><br>Auto set, calibration and files</td>
</tr>
<tr>
<td width="33%" valign="top"><img src="docs/screenshots/shelf-probe.png" width="100%" alt="×1, ×10 and ×100 probes"><br>×1, ×10 and ×100 probes</td>
<td width="33%" valign="top"><img src="docs/screenshots/page-probe.png" width="100%" alt="Probe zero"><br>Probe zero</td>
<td width="33%" valign="top"><img src="docs/screenshots/page-backup.png" width="100%" alt="Backup on the scope"><br>Backup on the scope</td>
</tr>
</table>

**Live serial decoder.** Hold K3. Text or hex, with scroll-back, saved to the USB disk with one long press.

<table>
<tr>
<td width="25%" valign="top"><img src="docs/screenshots/decoder.png" width="100%" alt="UART"><br>UART</td>
<td width="25%" valign="top"><img src="docs/screenshots/decoder-hex.png" width="100%" alt="The same in hex"><br>The same in hex</td>
<td width="25%" valign="top"><img src="docs/screenshots/decoder-spi.png" width="100%" alt="SPI"><br>SPI</td>
<td width="25%" valign="top"><img src="docs/screenshots/decoder-i2c.png" width="100%" alt="I²C"><br>I²C</td>
</tr>
</table>

**Bigger signal generator.** Square waves from 1 Hz to 8 MHz and the modes below. The output is off at every start.

<table>
<tr>
<td width="25%" valign="top"><img src="docs/screenshots/generator.png" width="100%" alt="Output, mode and frequency"><br>Output, mode and frequency</td>
<td width="25%" valign="top"><img src="docs/screenshots/generator-burst.png" width="100%" alt="Bursts"><br>Bursts</td>
<td width="25%" valign="top"><img src="docs/screenshots/generator-sweep.png" width="100%" alt="Sweeps"><br>Sweeps</td>
<td width="25%" valign="top"><img src="docs/screenshots/generator-am.png" width="100%" alt="AM"><br>AM</td>
</tr>
<tr>
<td width="25%" valign="top"><img src="docs/screenshots/generator-fm.png" width="100%" alt="FM"><br>FM</td>
<td width="25%" valign="top"><img src="docs/screenshots/generator-uart.png" width="100%" alt="Serial text"><br>Serial text</td>
<td width="25%" valign="top"><img src="docs/screenshots/generator-infrared.png" width="100%" alt="Infrared codes"><br>Infrared codes</td>
<td width="25%" valign="top"><img src="docs/screenshots/generator-waveform.png" width="100%" alt="Your own waveform file"><br>Your own waveform file</td>
</tr>
</table>

**Analysis on the scope.** Worked out by the scope itself, no computer needed.

<table>
<tr>
<td width="33%" valign="top"><img src="docs/screenshots/spectrum.png" width="100%" alt="Spectrum"><br>Spectrum</td>
<td width="33%" valign="top"><img src="docs/screenshots/view-xy.png" width="100%" alt="XY"><br>XY</td>
<td width="33%" valign="top"><img src="docs/screenshots/view-meter.png" width="100%" alt="Meter"><br>Meter</td>
</tr>
<tr>
<td width="33%" valign="top"><img src="docs/screenshots/view-persist.png" width="100%" alt="Persistence"><br>Persistence</td>
<td width="33%" valign="top"><img src="docs/screenshots/view-trend.png" width="100%" alt="Trend"><br>Trend</td>
<td width="33%" valign="top"><img src="docs/screenshots/view-limits.png" width="100%" alt="Pass or fail limits"><br>Pass or fail limits</td>
</tr>
<tr>
<td width="33%" valign="top"><img src="docs/screenshots/view-pulses.png" width="100%" alt="Pulse and servo timing"><br>Pulse and servo timing</td>
<td width="33%" valign="top"><img src="docs/screenshots/view-infrared.png" width="100%" alt="Infrared codes"><br>Infrared codes</td>
<td width="33%" valign="top"><img src="docs/screenshots/view-rc.png" width="100%" alt="RC time and capacitance"><br>RC time and capacitance</td>
</tr>
</table>

**Your own start-up picture.** This one is supplied.

<img src="docs/screenshots/start-up.png" width="50%" alt="The supplied start-up picture">

Most pictures are drawn on a PC by the firmware's own code with made-up signals; the others come from a real scope.
Zero calibration needs no licence, and settings survive a restart.
**[How each feature works](docs/FEATURES.md)**.

## Install

Back up first, then pick one way. The bootloader is never touched, so a bad flash can be repeated.

| Way | How |
|---|---|
| **In the browser** (Chrome or Edge) | **[Open the installer](https://theriseandfallofitall.github.io/DS213-TRAFOIA/)** and follow the steps. It can also put Miniware's own firmware 1.28 back. |
| **Windows** | `python DS213-TRAFOIA/host/flash_usb.py release/DS213_scope.hex` backs up, flashes and checks every byte. |
| **Linux** | Hold Pause while switching on, then `recovery/dfuload/dfuload /dev/sdX cp release/DS213_scope.hex` with the right device. |

macOS has not been tried. Full steps: **[docs/INSTALL.md](docs/INSTALL.md)**.

## The keys

| Key | Tap | Hold |
|---|---|---|
| **K1** Run | Run or hold | Auto set: scales, time base, centre and trigger |
| **K2** Menu | Quick settings | Centre all traces and cursors |
| **K3** Ch | Jump to the channel mode (AC, DC, probe) | Serial decoder |
| **K4** Pause | Jump to the trigger level, and back | With a dial: ten times faster |

Dial 2 picks, dial 1 changes.

## Control it from a computer

![The browser scope with made-up signals](docs/screenshots/public-gui.png)
<sub>Made-up signals from `tools/screenshots/generate_public_gui_screenshot.py`, not a measurement.</sub>

The same page also has:

<table><tr>
<td width="25%" valign="top"><img src="docs/screenshots/gui-generator.png" width="100%" alt="The generator panel"><br>Generator: every mode, and off</td>
<td width="25%" valign="top"><img src="docs/screenshots/gui-views.png" width="100%" alt="The analysis views panel"><br>Analysis views and their results</td>
<td width="25%" valign="top"><img src="docs/screenshots/gui-response.png" width="100%" alt="The frequency response panel, simulated"><br>Frequency response (simulated)</td>
<td width="25%" valign="top"><img src="docs/screenshots/gui-backup.png" width="100%" alt="The backup panel"><br>Backup and restore</td>
</tr></table>

```bash
python3 DS213-TRAFOIA/host/gui.py                # browser scope on http://127.0.0.1:8213
python3 DS213-TRAFOIA/host/gui.py --synthetic    # the same without a scope
python3 DS213-TRAFOIA/host/ds213ctl.py measure A # command line
```

**AI assistants:** `DS213-TRAFOIA/host/mcp_factory.py` offers 47 tools over MCP to set up, capture, measure and decode.
See [the MCP setup](docs/INSTALL.md#4-use-it-from-an-llm-mcp).
The installers can put a guide for AI assistants and the PC tools on the scope's own disk (`DS213AI.MD`, `DS213PC.ZIP`), so any
assistant can be told to read it there.

Good to know:

- Set the probe ratio (×1/×10/×100) to match the real probe. It changes the numbers, not what the input can take.
- Only one program can use the scope at a time. Release USB in the browser scope before starting another.
- Zeroing a probe needs its input physically shorted, and takes up to 20 seconds.

More: [the browser scope guide](docs/pc-tools.md#browser-scope-guipy).

## Docs

| Doc | Read it for |
|---|---|
| [docs/DESIGN.md](docs/DESIGN.md) | Project goals and why this is a "two-fold scope". |
| [docs/FINDINGS.md](docs/FINDINGS.md) | Hardware notes, pinout, flash map and recovery status. |
| [docs/INSTALL.md](docs/INSTALL.md) | Install, backup and restore, the web installer, flashing and MCP wiring. |
| [docs/FEATURES.md](docs/FEATURES.md) | Every feature with a picture. |
| [docs/using-the-scope.md](docs/using-the-scope.md) | Every key, menu, view and generator mode on the scope. |
| [docs/pc-tools.md](docs/pc-tools.md) | Browser scope, command line, plots and AI assistants. |
| [docs/developer-notes.md](docs/developer-notes.md) | Decoder test source, browser checks, faults fixed. |
| [docs/manual-tests.md](docs/manual-tests.md) | Checks that need the scope in hand. |
| [docs/CREDITS.md](docs/CREDITS.md) | Third-party projects, licences and attributions. |
| [docs/code.md](docs/code.md) | Code map for `tools/`. |
| [docs/moves.md](docs/moves.md) | Log of any future path moves in this repo. |
| [Feature ideas](docs/research/feature-ideas.md) | Researched generator and scope features not built yet, with effort. |
| [Hardware limits](docs/research/hardware-limits.md) | What new functions may do to the output, inputs, pins and flash. Desk study, not measured. |
| [CH C and D as outputs](docs/research/ch-c-d-outputs.md) | Whether CH C and D can be outputs, and the alternatives |
| [Screen layout options](docs/research/display-options/README.md) | Five main-screen mock-ups. The first two ship as colour themes, the other three as main-screen layouts. |
| [Menu options](docs/research/menu-options/README.md) | Four menu layout mock-ups. The quick shelf is built. |
| [Start-up pictures](docs/research/boot-options/README.md) | Eight boot screen designs and how to use one as `LOGO.BMP`. |
| [DS213 reliability review](docs/research/ds213-review-dfc23ad.md) | Original findings on the public release before the reliability changes. |

## Repo map

- `.claude/` — local Claude skills for this workspace (`ds213-control` to use the scope, `ds213-flash` to build and flash it).
- `.github/` — CI (device-free checks and firmware build) and the hand-started GitHub Pages workflow for the web installer.
- `.githooks/` — local Git hooks: `layout_check.py`, `staged_layout_check.py`, `pre-commit`.
- `.gitattributes` keeps shell scripts LF-terminated and preserves firmware checksums across platforms.
- `DS213-TRAFOIA/` — the product: self-contained firmware + host tools (see `DS213-TRAFOIA/README.md`).
- `factory-images/` — stock factory images + FPGA bitstream (recovery payloads).
- `recovery/` — un-brick tooling (DFU writer + SWD factory restore).
- `release/` — ready-to-use artifacts: `DS213_scope.hex`, `BOOT.BMP`, `LOGO.BMP`, `SHA256SUMS.txt`, `run-gui.sh`, `mcp.json`.
- `docs/` — DESIGN, FINDINGS, INSTALL, FEATURES, CREDITS, user manual PDF and screenshots.
- `tools/` — support scripts such as `tools/checks/dev_checks.py`, tools/screenshots (screenshot helpers),
  `tools/usb_files/` (make a start-up picture, a generator waveform or the AI guide) and `tools/web_installer/`
  (the browser installer, see [docs/INSTALL.md](docs/INSTALL.md#web-installer)).

## Build and test

```bash
DS213-TRAFOIA/build.sh        # needs arm-none-eabi-gcc  ->  build/DS213_GCC.hex
```

<details>
<summary>Tests</summary>

```bash
python3 DS213-TRAFOIA/host/test_wire.py    # device-free wire-format checks
python3 DS213-TRAFOIA/host/selftest.py     # live assertions on real hardware (exit 0/1)
```

For a quick local sanity check that does **not** touch hardware or DFU, run:

```bash
python3 tools/checks/dev_checks.py         # layout + device-free tests in one go (no flashing)
```

Browser checks use an owned synthetic server and do not access hardware:

```bash
python3 -m pip install pytest playwright
python3 -m playwright install chromium
python3 -m pytest DS213-TRAFOIA/host/test_gui.py DS213-TRAFOIA/host/test_browser*.py -q
```

On Windows the browser tests use installed Microsoft Edge; elsewhere they use
Playwright Chromium. These checks exercise browser controls, not real acquisition.

</details>

## Recovery

A bad **app** flash is always recoverable over DFU (the bootloader at `0x08000000` is never touched) —
re-flash any app `.hex`, or do the full stock restore in `recovery/`. **Remove all SWD/J-Link
leads before using USB** — the pads share the USB D+/D- lines (`error -71` otherwise). See
[`docs/FINDINGS.md`](docs/FINDINGS.md).

## Credits — this is built on others' work

DS213-TRAFOIA would not be possible without the projects it stands on:

- **Miniware / e-Design Co.** — the DS213 hardware + OEM firmware source · <https://www.minidso.com>
- **[DS213_ECHO](https://github.com/xjtuecho/DS213_ECHO)** (`xjtuecho`) — the open DS213 firmware this
  builds on and the stock-restore image
- **[gabonator/LA104](https://github.com/gabonator/LA104)** — the `dfuload` USB mass-storage DFU writer
  that makes flashing possible, based on **[qihaiyan/fat12](https://github.com/qihaiyan/fat12)**
- **STMicroelectronics** — STM32F10x StdPeriph + CMSIS

Please star/support them. Full acknowledgements: **[docs/CREDITS.md](docs/CREDITS.md)**.

## License

The **firmware** is built from Miniware's DS213 OEM application source (
© e-Design Co./Miniware),
published by the vendor for DS213 owners (see the V1.22 source thread on the Miniware forum:
https://forum.minidso.com/forum.php?mod=viewthread&tid=3357). That OEM code, the stock images and
FPGA bitstream remain under Miniware's original terms; this repo does **not** relicense them as MIT
or claim that the entire firmware is open-source.

The contributions original to this project — the added firmware files such as `Control.c` and `Decode.c`,
everything under `DS213-TRAFOIA/host/` and `tools/`, plus the docs in this repo — are released under the **MIT license**
([`LICENSE`](LICENSE)), with copyright (c) 2026 `theriseandfallofitall` and other
DS213 two-fold-scope contributors.

`recovery/dfuload/` is derived from the MIT-licensed LA104 project by Gabriel Valky
(<https://github.com/gabonator/LA104>), and the factory restore image under
`recovery/factory_ds213/` is an optional direct-upstream download from the GPLv3-licensed DS213_ECHO project, not a bundled binary. See
[docs/CREDITS.md](docs/CREDITS.md) for full third-party notices and licence texts.

Use on hardware is at your own risk; this is an independent enthusiast project, **not** affiliated
with or endorsed by Miniware or any of the upstream projects.
