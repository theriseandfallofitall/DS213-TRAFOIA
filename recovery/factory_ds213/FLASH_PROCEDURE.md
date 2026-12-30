# DS213 factory firmware restore (DFU, no SWD)

> **Before any SWD work:** never do a full chip erase, or write the bootloader, without a full backup
> of your own chip's 512 KB flash. The licence number (the word at `0x080000FC`) lives in the
> bootloader and belongs to that one scope. See [docs/INSTALL.md](../../docs/INSTALL.md#keep-the-licence-number).


Restores a working stock-style scope. Firmware = **DS213_ECHO** (official Miniware v1.27 base
+ bug fixes + roll mode; the closest readily-available stock image — full official set). For
pure Miniware stock instead, use a `.hex` from `factory-images/` and the same procedure.

Before restoring, follow [the recovery download instructions](README.md) to obtain and verify
the optional DS213_ECHO application image. It is no longer bundled. This does not affect the
project's included custom firmware at `release/DS213_scope.hex`.

Files (ADR/BIN remain bundled; download the HEX from upstream):
- `FPGA_CFG.ADR` (11 B) - sets the FPGA flash start address
- `STMU_213_018.bin` (46808 B) - FPGA bitstream (goes to 0x08070000)
- `DS213_ECHO_v20.11.26.hex` (90802 B) - APP (flashes to 0x08008000)

This overwrites whatever APP currently sits at 0x08008000 (e.g. the scope build). The
DFU bootloader at 0x08000000 is NOT touched (it's the flash channel), so it is fully reversible:
re-flash any APP `.hex` the same way (e.g. `DS213-TRAFOIA/build/DS213_GCC.hex`).

## Procedure

1. **Enter DFU mode:** power the DS213 OFF. Hold **Pause** and power it ON. A removable
   disk appears on the PC (the Minidso `DFU_V3` volume). Unplug the J-Link from the USB port
   first - use a normal USB data cable to the PC.

2. **Copy `FPGA_CFG.ADR`** to the root of the DFU disk. The disk restarts/remounts.

3. **Copy `STMU_213_018.bin`** to the DFU disk root. It restarts/remounts again.

4. **Copy `DS213_ECHO_v20.11.26.hex`** to the DFU disk root. The bootloader
   renames it `.RDY` or `.ERR`. `.ERR` means it was rejected. `.RDY` does not prove that it was installed: a plain
   copy can be ignored (`docs/FINDINGS.md`, Recovery / DFU notes). Check which app starts, and use the fallback
   below if it is not this one.

5. **Restart the DS213** (power off/on, no button). It should boot the stock scope UI.

> If your DS213 already runs official latest firmware (FPGA 018), steps 2-3 can be skipped.
> A DFU write of the FPGA image did not take on the test unit: if the scope says "FPGA configuration
> error", write it over SWD (`docs/FINDINGS.md`, FPGA bitstream).

## Fallback if a file is rejected (`.ERR`) or ignored (`.RDY`, but the old app starts)

Use the repo's direct writer (replace `F:` with the
actual DFU drive letter):

```powershell
python recovery/dfu_write_windows.py F: recovery/factory_ds213/DS213_ECHO_v20.11.26.hex
```

That writer takes `.hex` only. `python recovery/factory_ds213/flash_factory.py` writes all three files
with raw writes (`--only adr|bin|hex` for one).

## Source

- DS213_ECHO: https://github.com/xjtuecho/DS213_ECHO (Release/)
- Pure Miniware stock: `factory-images/`, or https://www.minidso.com
