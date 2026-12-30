---
name: ds213-flash
description: Build the DS213 scope firmware, back the scope up, flash it over USB and prove it worked. Use when the user asks to flash, reflash, update or restore the scope, ship firmware, enter DFU mode, or "build and flash the DS213". On Windows with revision 8 installed no buttons are needed. DS213 ONLY.
---

# Build, flash and check the DS213

**DS213 only.** Never build or flash for DS203, LA104 or another device. Only the app area at `0x08008000` is written.
Never write the bootloader, the FPGA image or, other than with `ds213ctl.py boot-logo`, the picture at `0x0807D800`.

## Before you start

- `arm-none-eabi-gcc` on PATH.
- No J-Link or SWD leads on the scope: they share the USB lines and break USB (`error -71`).
- USB power connected. Nothing else using the scope.

## 1. Build

`DS213-TRAFOIA/build.sh` gives `DS213-TRAFOIA/build/DS213_GCC.hex`. If the build fails, stop: never flash an old hex.

## 2. Flash on Windows

```bash
python DS213-TRAFOIA/host/flash_usb.py
```

It backs up the whole scope (about 12 minutes; `--no-backup` if there is already one), asks the running firmware to
enter DFU mode, writes, waits for the restart and compares every byte. Success is the line `VERIFIED ... 0 differ`.

Revision 7, the factory firmware or an unknown bootloader cannot enter DFU mode by themselves. The tool then asks for
the button. Tell the user:

> Power the scope off. Hold **Pause** and power it on. A USB disk called DFU appears. When the tool says the write is
> done, power it off and on again without buttons.

## 2b. Flash on Linux

1. Use the button, as above: there is then no time limit. (`ds213ctl.py dfu` also works, but the scope leaves update
   mode by itself after about 26 s, too short to check the disk safely.)
2. Find the disk that has just appeared: `lsblk -dno NAME,SIZE,RM,MODEL`. **If there is any doubt which one it is, ask.**
   Writing to the wrong disk destroys it.
3. `recovery/dfuload/dfuload /dev/sdX cp DS213-TRAFOIA/build/DS213_GCC.hex`

## 3. Check

```bash
python DS213-TRAFOIA/host/test_wire.py      # no scope needed
python DS213-TRAFOIA/host/selftest.py       # on the scope; OUT to CH A, or to CH B with --wire B
```

The generator checks need a wire from OUT to CH A or CH B. Without it exactly those fail: say so. Report the result line as it is.

## If it goes wrong

- Write cut short, or no scope: use the Pause button and flash again. The bootloader is untouched.
- Windows shows the scope with an error: unplug and replug it.
- Back to an earlier state: `flash_usb.py --restore <backup folder>`.
- Never copy a `.hex` to the DFU disk as a file, and never take `.RDY` as proof: the scope can ignore the data. Read the chip back.
- Factory firmware 1.28: the web installer (`docs/INSTALL.md`, Web installer), or `recovery/dfu_write_windows.py E:
  factory-images/DS213AppV1.28/DS213AppV1.28.hex` in DFU mode (check the drive letter). With a damaged FPGA image:
  `recovery/factory_ds213/FLASH_PROCEDURE.md`.
- **Never do a full chip erase over SWD without a backup.** It removes the bootloader and this scope's licence number.

Backups hold vendor code and that licence number. They stay in the git-ignored `recovery/device-backup/`: never publish them.

To operate the scope, use the `ds213-control` skill.
