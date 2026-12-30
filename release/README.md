# DS213 release artifacts

Ready-to-use bits for someone who just wants to flash and run. Full instructions:
[`../docs/INSTALL.md`](../docs/INSTALL.md).

| File | What it is |
|---|---|
| `DS213_scope.hex` | The firmware image, revision 8. DFU-flash it (see below). |
| `SHA256SUMS.txt` | Checksums of the hex and both pictures — `sha256sum -c SHA256SUMS.txt`. |
| `BOOT.BMP` | The same look for the bootloader: shown at every power-on and in update mode. Install with revision 8 running: `python ../DS213-TRAFOIA/host/ds213ctl.py boot-logo BOOT.BMP` (on Linux with the disk mounted; the command unmounts it). |
| `LOGO.BMP` | Start-up picture. Copy it to the top level of the scope's USB disk; delete it there for none. |
| `run-gui.sh` | Launch the browser GUI in one command. |
| `mcp.json` | Drop-in MCP server config (edit the two absolute paths). |

## Flash

Windows: `python ../DS213-TRAFOIA/host/flash_usb.py DS213_scope.hex` makes a full backup (about 12 minutes), installs and
checks the result. With revision 8 already on the scope no button is needed. Linux:

```bash
# Enter DFU: `python3 ../DS213-TRAFOIA/host/ds213ctl.py dfu`, or power OFF, hold Pause, power ON -> mounts as a small "DFU Disk", e.g. /dev/sdb
../recovery/dfuload/dfuload /dev/sdb cp DS213_scope.hex
# Power-cycle (no buttons) -> the scope boots the new firmware.
```
Remove any J-Link/ST-Link leads before using USB (`error -71` otherwise). A bad app flash is always
recoverable over DFU.

## Run the GUI

```bash
./run-gui.sh            # -> http://127.0.0.1:8213   (PORT=9000 ./run-gui.sh to change port)
```

## MCP (LLM control)

```bash
cd ..  &&  python3 -m venv .venv  &&  .venv/bin/pip install "mcp[cli]>=1.9,<2" pillow
```
Edit the absolute paths in `mcp.json`, then register it with your MCP client (47 `scope_*` tools).
Start with `scope_status`, use `scope_configure` for grouped changes and request
`scope_observe` for a compact reading. Probe tools include status/noise, enable/disable,
reset, and `scope_probe_zero`; the latter requires `shorted_confirmed=true` and may take
up to 20 seconds. Probe offsets are signed DAC-correction ticks and noise is peak-to-peak
ADC counts. Close the GUI before using MCP.

Run `python3 ../DS213-TRAFOIA/host/ds213ctl.py dtest` to check deterministic synthetic
UART/SPI/I²C decoder vectors; `DTEST 7` means all three pass. It does not validate an
external signal or wiring.

## Verify

```bash
python3 ../DS213-TRAFOIA/host/ds213ctl.py ping     # -> PONG
python3 ../DS213-TRAFOIA/host/selftest.py          # live checks; connect OUT to CH A first (CH B: --wire B)
```
