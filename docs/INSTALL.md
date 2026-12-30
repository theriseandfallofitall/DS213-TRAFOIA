# Install & setup

See [Windows](#windows) for native USB control and flashing. Linux commands follow below.
macOS live control has not been validated.

## 0. What you need

| For | Install |
|---|---|
| Running the GUI / CLI / tests | **Python 3.10+** and the platform setup below |
| Screenshots (`screenshot`, `devshot`, `scope_screenshot`) | **Pillow** — `pip install pillow` |
| Plotting recorded CSVs (`plot_csv.py`) | **matplotlib** — `pip install matplotlib` |
| Building the firmware | **`arm-none-eabi-gcc`** (13.2.x verified) |
| Flashing on Linux | **`dfuload`**: run `bash build.sh` in `recovery/dfuload/` (needs `g++`) |
| Recovery only | a **J-Link / ST-Link** SWD probe |

The DS213 shows up as a USB mass-storage disk (`0483:5720`, "MiniWare"/"8MB Disk"). The host tools talk
to it through a reserved sector of that disk — **no special driver, no extra USB interface.**

## Windows

Use an administrator PowerShell for raw USB access. The setup below assumes Git for Windows,
Node.js with npm, and uv. The compiler and GNU Make stay under your user profile.

```powershell
uv venv .venv --python 3.12
uv pip install pillow matplotlib 'mcp[cli]>=1.9,<2'
$tools = "$env:LOCALAPPDATA\DS213-tools"
New-Item -ItemType Directory -Force $tools | Out-Null
Push-Location $tools
npm.cmd install xpm
npm.cmd pkg set name=ds213-tools version=1.0.0 xpack.minimumXpmRequired=0.19.0
.\node_modules\.bin\xpm.cmd install @xpack-dev-tools/arm-none-eabi-gcc@13.3.1-1.1.1 @xpack-dev-tools/windows-build-tools@4.4.1-3.1
Pop-Location
```

From the repository root, set up the current shell and build the DS213 application.

```powershell
$x = "$env:LOCALAPPDATA\DS213-tools\xpacks\@xpack-dev-tools"
$env:Path = "$x\arm-none-eabi-gcc\.content\bin;$x\windows-build-tools\.content\bin;$PWD\.venv\Scripts;$env:Path"
& 'C:\Program Files\Git\bin\bash.exe' DS213-TRAFOIA/build.sh
python tools/checks/dev_checks.py
```

### Back up and flash

Remove all debug leads and close programs using the scope disk. With the scope switched on and
showing its normal screen:

```powershell
python DS213-TRAFOIA/host/flash_usb.py DS213-TRAFOIA/build/DS213_GCC.hex
```

It makes a backup, asks the running firmware to restart in update (DFU) mode, writes the hex and
reads it back. If the firmware cannot do the restart (a factory scope), it asks you to power off,
hold Pause and power on; power-cycle without buttons when it says so.

| Option | What it does |
|---|---|
| (none) | Backup into `recovery/device-backup/<date-time>/` (ignored by git), then flash. |
| `--button` | Do not try the software restart; wait for Pause at power-on. |
| `--backup-dir <folder>` | Put the backup in this empty folder. |
| `--backup-only` | Back up and stop. |
| `--no-backup` | Flash without a backup. |
| `--restore <folder>` | Flash the application from that backup's `flash.bin` and put its settings back. |
| `--restore-disk` | With `--restore`: also overwrite the USB disk with `disk.img`. |

A backup holds `disk.img` (the 8 MB USB disk, with your files), `flash.bin` (the whole 512 KB chip),
`settings.bin`, `SHA256SUMS.txt` and a `README.txt` that says what each file is. It is private to
your scope: its `README.txt` and `flash.bin` hold the licence number (the 32-bit word at
`0x080000FC`).

**A factory scope cannot be read out before the install.** The tool backs up its disk (the factory
settings and calibration are the `<serial>.PRM` file) and reads the chip afterwards, into
`flash-after-install.bin`. The factory application itself is not saved. Before you install, write
down or photograph the serial and licence numbers the scope shows at start-up. This firmware
deletes the `<serial>.PRM` file from the disk when it starts; the backup keeps it.

`--restore` refuses an image with a wrong size, a different bootloader or another scope's licence. The licence cannot
be compared when the scope is already in update mode, so check then that the backup is from this scope.
It never writes the bootloader, FPGA image or logo. It cannot restore a factory application: flash
the maker's `.hex`, then copy your `<serial>.PRM` back.

The single-purpose writer is still there:

```powershell
python recovery/dfu_write_windows.py G: DS213-TRAFOIA/build/DS213_GCC.hex
```

Substitute the newly appeared **DFU** drive letter for `G:`. The normal 8 MB scope disk is never
the DFU target. Entering update mode with the Pause button is described on
[page 28 of the DS213 manual](https://robu-prod-media.s3.ap-south-1.amazonaws.com/uploads/2019/05/DS213-EN.pdf#page=28).

After DFU completes, power-cycle without pressing buttons. Run one client at a time.
Keep the PC link enabled in the instrument's settings.

```powershell
python DS213-TRAFOIA/host/ds213ctl.py ping
python DS213-TRAFOIA/host/gui.py
```

The live self-test changes the generator and acquisition settings. Disconnect external
circuits and connect OUT to CH A (or to CH B, with `--wire B`) for its frequency and duty-cycle checks.
The probe-zero control is separate: use it only with the selected input physically shorted;
it sweeps ten ranges and can take up to 20 seconds. Run
`python3 DS213-TRAFOIA/host/ds213ctl.py dtest` to check deterministic in-firmware
UART/SPI/I²C vectors; `DTEST 7` means all three pass, and does not test an external
wire or signal source.

## Backup on the scope itself

Revision 8 has three rows on the Device settings page (Menu, Browse, Device):

- **Back up to USB disk** writes `BACKUP.BIN` (520 KB): the 512 KB chip flash, the 4 KB settings
  sector and a block with checksums. It takes about 10 s and asks before replacing an older one. The USB disk then
  reconnects by itself so the computer sees the file. From the PC: `ds213ctl.py disk-backup [--replace]`.
- **Restore settings** puts the settings sector from `BACKUP.BIN` back, only if the file passes its
  checks and was made on the same scope. The scope then restarts by itself. From the PC:
  `ds213ctl.py restore-settings`.
- **Restart for update** enters update mode without the Pause button. The scope restarts by itself
  after about 26 s, so a write must start within 8 s.
  Measured from Windows on 2026-12-30: the write takes 6.9 s and ends 9.1 s after the request; the earliest restart is at 17 s.

## Web installer

`tools/web_installer/` is a page for desktop Chrome or Edge: a button to back up the scope's disk, one that writes
the firmware file to the DFU disk, and one that puts the [AI guide](pc-tools.md#the-ai-guide-on-the-scopes-disk) on the scope. Folded below: use another file, compare afterwards,
or go back to Miniware's own firmware 1.28 (`factory-images/DS213AppV1.28`, built in unchanged; proven on a real scope). It also shows the features in a sliding gallery and in full, with pictures from `docs/screenshots/`. A browser cannot read the chip or
raw disk sectors, so it cannot replace the backup `flash_usb.py` makes.

```bash
python3 tools/web_installer/build_site.py     # -> tools/web_installer/site/ (git-ignored)
```

Open `tools/web_installer/site/index.html`; add `?demo` to try it with no scope. The page carries
`release/DS213_scope.hex` as it is at build time. It is online at
<https://theriseandfallofitall.github.io/DS213-TRAFOIA/>. To publish a new version, start the *Publish web installer*
workflow by hand (`.github/workflows/pages.yml`); nothing publishes on push.

How it writes: 16 KB of harmless records and then the firmware, in one file named `_DS213.HEX`; then an end marker
(`_END.HEX`) that the scope takes only when the whole firmware came before it; then an empty `DS213.HEX`,
which the scope renames to `.RDY` or `.ERR`. The reason is in [FINDINGS.md](FINDINGS.md#recovery--dfu-notes). The first version
wrote a plain `DS213.HEX`: the scope often ignored the data and still answered `.RDY`, so the page said Installed while the
chip kept its old firmware. After any change to the writing, read the chip back; `.RDY` alone is not proof.

Proven on a real scope on 2026-12-30 (Chrome on Windows): 15 of 15 installs arrived as sent. 14 were compared byte for byte in the
chip; the other was the factory firmware, which started and showed 1.28. macOS and Linux have not been tried with the page.

Entered with the Pause button, update mode lasts until power-off: the bootloader does not restart by itself, and a
web page cannot restart it. A plain file copy of a `.hex` is not reliable: it can be rejected (`.ERR`), or ignored
and still renamed `.RDY`.
The DFU disk is made fresh at every start and holds `._.Trashes`, `.Trashes` and `.fseventsd` of its own; the page knows it by
those or by its name, and asks before it writes to a disk with neither.

## Keep the licence number

The bootloader checks one word at `0x080000FC` against the chip. App installs and DFU never write
it. **Never do a full chip erase, or write the bootloader, over SWD without a full backup of your own
chip** (`flash.bin` or `BACKUP.BIN`).

## 1. USB access without sudo (one time)

```bash
sudo cp DS213-TRAFOIA/host/99-ds213.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
```
This grants the `plugdev` group read/write on the scope's block device; your user must be in it. Without
the rule, run the host tools with `sudo`.

## 2. Flash the firmware

Use the release image (or `DS213-TRAFOIA/build.sh` to build your own):

```bash
# 1. Enter DFU: `python3 DS213-TRAFOIA/host/ds213ctl.py dfu` (revision 8, write within 8 s), or
#    power the scope OFF, HOLD the Pause button, power ON (keep holding ~1 s).
#    It enumerates as a small "DFU Disk", e.g. /dev/sdb  (check: lsblk -o NAME,SIZE,MODEL)
recovery/dfuload/dfuload /dev/sdb cp release/DS213_scope.hex

# 2. Power-cycle the scope (no buttons). It boots into the new firmware as an 8 MB disk.
```

Verify it's alive:
```bash
python3 DS213-TRAFOIA/host/ds213ctl.py ping     # -> PONG
python3 DS213-TRAFOIA/host/selftest.py          # live checks, exit 0/1; connect OUT to CH A (or B: --wire B)
```

> **Gotcha:** flashing/SWD shares the USB D+/D- lines. **Remove all J-Link/ST-Link leads before using
> USB**, or enumeration fails with `error -71`.

DFU never touches the bootloader at `0x08000000`, so a bad app flash is always recoverable — re-flash
any app `.hex`, or do the full stock restore under `recovery/`.

## 3. Run the browser GUI

```bash
python3 DS213-TRAFOIA/host/gui.py        # then open http://127.0.0.1:8213
# options: --port 9000   --host 0.0.0.0   --dev /dev/sdb   --synthetic (no hardware)
```
Or the launcher: `release/run-gui.sh`.

## 4. Use it from an LLM (MCP)

`mcp_factory.py` uses the MCP Python SDK. For Linux, install it in the repository environment.

```bash
python3 -m venv .venv && .venv/bin/pip install "mcp[cli]>=1.9,<2" pillow
```

The repository's `.mcp.json` uses uv from the repository root. For clients that start
elsewhere, adapt **`release/mcp.json`** with absolute paths. On Windows use the interpreter
under `.venv\Scripts\python.exe`. Close the GUI before starting a live MCP session
so the client can acquire the USB disk lock.

```json
{
  "mcpServers": {
    "ds213": {
      "command": "/ABSOLUTE/PATH/DS213-TRAFOIA/.venv/bin/python",
      "args": ["/ABSOLUTE/PATH/DS213-TRAFOIA/DS213-TRAFOIA/host/mcp_factory.py"]
    }
  }
}
```
Edit the two absolute paths. For **Claude Code**: `claude mcp add ds213 -- /ABS/.venv/bin/python /ABS/DS213-TRAFOIA/host/mcp_factory.py`.
The server exposes 47 `scope_*` tools; the client lists them. Start with `scope_status`.

`scope_probe_zero(ch, shorted_confirmed=true)` is the probe calibration operation:
the selected input must be physically shorted, and the call may block for up to 20 seconds.
Probe offsets are signed DAC-correction ticks; noise is peak-to-peak ADC counts. The operation
rejects unstable/noisy or out-of-limit results and retains the prior calibration.

For example, an MCP client invokes the zero operation as
`scope_probe_zero(ch="A", shorted_confirmed=true)` and reads back
`{"ok":true,"channel":0,"max_noise_pp_adc_counts":...}`. Use
`scope_probe_status(ch="A", rng="1V")` to inspect the enabled flag, offset ticks, and stored
noise for a range before changing it.

## 5. (Optional) Auto-launch the GUI when the scope is plugged in

**Can the GUI "live on the scope" and start on connect?** Not literally — modern OSes disable USB
autorun for security, and the DS213 is a mass-storage device that can't launch PC code. **But on Linux
you can keep the GUI always running** as a systemd user service; it connects when the scope is plugged in.
Install it:

```bash
DS213-TRAFOIA/host/install-autostart.sh        # installs and starts the user service
```
`gui.py` then stays up on `http://127.0.0.1:8213` (`PORT=9000` before the command changes the port). Remove with
`DS213-TRAFOIA/host/install-autostart.sh --uninstall`. (You can also copy the host scripts onto the
scope's 8 MB FAT disk so they travel with the device — but they still need Python on the PC to run.)

## Troubleshooting

- **`scope disk not found`** → not plugged in / not flashed with this firmware / udev rule missing (try sudo).
- **`error -71` / flaky enumeration** → J-Link leads attached. Remove them.
- **GUI shows "rebooting…" forever** → give it ~15 s after a reboot; the device re-enumerates.
- **"decode screen is open"** → leave the decode screen on the device (hold Menu).
- **`decode` returns nothing** → use the GUI's decode **stream** (single shots land in idle gaps), and
  pick the right source line + baud.
- **Measurements read wrong / clip** → the trace must be fully on-screen; press **Auto Set** first.
