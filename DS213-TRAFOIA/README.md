# scope — DS213 factory oscilloscope, from source

The firmware and PC tools. Goal and rationale: [`../docs/DESIGN.md`](../docs/DESIGN.md).

A working copy of the **OEM DS213 oscilloscope application source, V1.22** (by Miniware / e-Design); the
pristine archive is `factory-images/DS213_APP_V1_22 code.zip`. It runs directly under the DS213 DFU
bootloader, links to `0x08008000` and calls `__BiosInit @0x08000101` to fill the `HwDrvDef Hw`
hardware-driver struct. The present build is revision 8, about 134 KB of the 224 KB app slot.

## Build

```bash
./build.sh            # -> build/DS213_GCC.{elf,hex,bin}
./build.sh clean      # remove build/ and generated symlinks
```

Requires `arm-none-eabi-gcc` on PATH.

Build ports from the pristine source (Windows/IAR to GCC): forward-slash include paths in `Makefile`;
`build.sh` creates case-fix symlinks (e.g. `STM32F10x.h`) for case-sensitive filesystems; the IAR project
dirs and `.icf` are dropped.

## Where things are described

| Topic | Page |
|---|---|
| Keys, screens, generator, decoder | [`../docs/using-the-scope.md`](../docs/using-the-scope.md) |
| GUI, command line, LLM use | [`../docs/pc-tools.md`](../docs/pc-tools.md) |
| Flashing, backup, MCP setup | [`../docs/INSTALL.md`](../docs/INSTALL.md) |
| Hardware notes and limits (over-range, 10mV/20mV zero) | [`../docs/FINDINGS.md`](../docs/FINDINGS.md) |
| Control commands and firmware internals | [`../CLAUDE.md`](../CLAUDE.md) |
| Checks by hand | [`../docs/manual-tests.md`](../docs/manual-tests.md) |

## Tests

After a one-time install of `host/99-ds213.rules` (udev, no sudo):

```bash
python3 host/test_wire.py            # device-free wire-format checks, exit 0/1
python3 host/selftest.py             # live checks on the scope, OUT wired to CH A (CH B: --wire B), exit 0/1
python3 host/ds213ctl.py --help      # every command
python3 host/ds213ctl.py --list      # every controllable item and its named values
python3 host/gui.py --synthetic      # the GUI with no hardware
```

`python3 ../tools/checks/dev_checks.py` runs the layout check and all device-free tests.

## Early milestones (verified on hardware, June 2026)

- G1: builds from source and boots after a DFU flash.
- G2: control hook in the main loop, fed through a reserved USB disk sector.
- G3: read-back, waveform capture, measurements, position and trigger.
- G4: browser GUI (`host/gui.py`).

These say nothing about the present revision; use [`../docs/manual-tests.md`](../docs/manual-tests.md).

## Open items

- SPI and I²C decoding were bench-checked only, not on a live bus.
- `MEAS` reports a collapsed, too-small value when the input is over range instead of flagging it.

## Recovery

A DFU flash does not touch the bootloader: enter update mode again and flash any app `.hex`, or a stock
`DS213AppV1.2x.hex` from `factory-images/`. Remove J-Link leads before using USB (`error -71`).
SWD (`host/flash.sh swd`) shares the USB D+/D- lines, so it does not avoid that.
