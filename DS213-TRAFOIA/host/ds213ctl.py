#!/usr/bin/env python3
"""ds213ctl - host control channel for the scope firmware (Transport A').

Talks to the DS213 factory scope over its USB mass-storage disk: writes commands
to a reserved sector and reads results from another, so config can be set AND read
back with no new USB interface. Pairs with Program/APP/Control.c.

  Command  sector  host-LBA = blkcount-3   (firmware SectorAmnt-2)
  Response sector  host-LBA = blkcount-4   (firmware SectorAmnt-3)
  (firmware reports SectorAmnt as the LAST LBA -> Linux blkcount = SectorAmnt+1)

Importable:  from ds213ctl import Scope;  s=Scope();  s.set("TIM",6);  s.get("TIM")
CLI:         ds213ctl.py set TIM 6 | get TIM | ping | --list
(Linux needs rw access to the block device; Windows uses an exclusive locked volume.)
"""
import argparse, glob, mmap, os, re, shutil, subprocess, sys, time
try:
    import fcntl
except ImportError:  # native Windows has no fcntl; raw I/O lives in windows_disk
    fcntl = None

try:
    import windows_disk
except ImportError:
    windows_disk = None

ITEMS = {  # Menu.h umenu_itemu enum -> index
    "CPA":0,"RNA":1,"CPB":2,"RNB":3,"T3S":4,"T4S":5,"XNP":6,"V_T":7,"TRG":8,
    "SYN":9,"TIM":10,"OUT":11,"FRQ":12,"YNP":13,"V_1":14,"V_2":15,"T_0":16,
    "T_1":17,"T_2":18,"CAL":19,"TM2":20,"TM1":21,"VM2":22,"VM1":23,"RUN":24,"BTY":25,
}
# Named choices for every enumerated menu item (index == position in the list).
# Mirrors the firmware string tables in Program/APP/Menu.c -- keep in lockstep.
VALUES = {
    "CPA": ["HIDE","DC","AC","DC10","AC10","DC100","AC100"],                # Ch A coupling (COUPLER[]; *10=x10 probe)
    "CPB": ["HIDE","DC","AC","DC10","AC10","DC100","AC100"],                # Ch B coupling
    "RNA": ["10mV","20mV","50mV","0.1V","0.2V","0.5V",      # Ch A V/div (V_RANGE[])
            "1V","2V","5V","10V"],
    "RNB": ["10mV","20mV","50mV","0.1V","0.2V","0.5V",      # Ch B V/div
            "1V","2V","5V","10V"],
    "T3S": ["OFF","CHC","A+B","A-B","C&D","C|D",            # Track 3 source (TRACK_3[])
            "INVA","INVB"],
    "T4S": ["OFF","CHD","REC_A","REC_B","REC_C","REC_D"],   # Track 4 source (TRACK_4[])
    "TRG": ["FALL","RISE","<Vt",">Vt","<TL",">TL",          # Trigger type (TRIGTYP[])
            "<TH",">TH"],
    "SYN": ["AUTO","NORM","SNGL","SLOW"],                   # Sync mode (SYNCTYP[])
    "TIM": ["1S","500mS","200mS","100mS","50mS","20mS","10mS","5mS","2mS","1mS",
            "500uS","200uS","100uS","50uS","20uS","10uS","5uS","2uS","1uS",
            "500nS","200nS","100nS"],                       # Timebase (T_BASE[])
    "OUT": ["SINE","TRIAN","SAW","SQR",                    # Gen wave (OUT_TYP[]; 3=square)
            "PUL25","PUL75","NOISE","SWEEP","USER"],       # project: pulses, noise, sweep, WAVEn.TXT
    "FRQ": ["10Hz","20Hz","50Hz","100Hz","200Hz","500Hz",  # Gen freq (FRQSTR[])
            "1KHz","2KHz","5KHz","10KHz","20KHz","50KHz",
            "0.1MHz","0.2MHz","0.5MHz","1MHz","2MHz","4MHz","6MHz","8MHz"],
    "TM2": ["TwH","TwL","Cycl","Frqn","Duty","dT"],         # F/T meter #2 (measure_f_t)
    "TM1": ["TwH","TwL","Cycl","Frqn","Duty","dT"],         # F/T meter #1
    "VM2": ["Vmax","Vmin","Vpp","Vrms","Vavg",             # V meter #2 (measure_v)
            "dV","Vtrg","Vbat"],
    "VM1": ["Vmax","Vmin","Vpp","Vrms","Vavg",             # V meter #1
            "dV","Vtrg","Vbat"],
    "RUN": ["HOLD","SMPL"],                                 # Run state (CURR_ST[])
}
# Per-item (min, max, kind) from the Menu[] table in Menu.c. kind: "enum" items map
# their Val to VALUES above; "num" items are raw integers (positions/cursors/cal).
ITEM_META = {
    "CPA":(0,6,"enum"),  "RNA":(0,9,"enum"),  "CPB":(0,6,"enum"),  "RNB":(0,9,"enum"),
    "T3S":(0,7,"enum"),  "T4S":(0,5,"enum"),  "XNP":(0,123,"num"), "V_T":(5,195,"num"),
    "TRG":(0,7,"enum"),  "SYN":(0,3,"enum"),  "TIM":(0,21,"enum"), "OUT":(0,8,"enum"),
    "FRQ":(0,19,"enum"), "YNP":(5,195,"num"), "V_1":(2,198,"num"), "V_2":(2,198,"num"),
    "T_0":(1,132,"num"), "T_1":(2,358,"num"), "T_2":(2,358,"num"), "CAL":(256,768,"num"),
    "TM2":(0,5,"enum"),  "TM1":(0,5,"enum"),  "VM2":(0,7,"enum"),  "VM1":(0,7,"enum"),
    "RUN":(0,1,"enum"),  "BTY":(0,4,"num"),
}
# OUT choices that go through the DAC and stop at 20 kHz (FRQ index 10).
ANALOG_OUT = tuple(VALUES["OUT"].index(n) for n in ("SINE", "TRIAN", "SAW", "NOISE", "USER"))
THEMES = ("classic", "sunlight", "blue-amber")
LAYOUTS = ("classic", "bench-meter", "full-sweep", "channel-ledger")
VIEWS = ("none", "spectrum", "xy", "meter", "persist", "trend", "limits", "pulses", "rc-time")
WAVE_STATES = ("ok", "not on the disk", "read error", "not understood", "no numbers in it", "too large")
# Extra generator modes, parameters in the order GEN takes them. Mirrors MODE[] / PAR[] in GenX.c.
GEN_MODES = {
    "SQR": ("freq", "duty"), "SINE": ("freq", "amplitude", "offset"), "TRI": ("freq", "amplitude", "offset"),
    "SAW": ("freq", "amplitude", "offset"), "USER": ("freq", "amplitude", "offset"),
    "NOISE": ("freq", "amplitude", "offset"), "DC": ("offset",), "SERVO": ("pulse",), "PULSE": ("width",),
    "BURST": ("freq", "count", "duty"), "SWEEP": ("freq", "stop", "time", "log", "amplitude", "offset"),
    "AM": ("freq", "mod", "depth", "amplitude", "offset"), "FM": ("freq", "mod", "deviation", "amplitude", "offset"),
    "TRACE": ("channel", "rate", "amplitude", "offset"), "UART": ("baud", "gap"),
    "IR": ("address", "command", "repeat"),
}
GEN_PARAMS = {  # name: (min, max, default or None = must be given). Hz, %, mV, us (pulse, width), ms (time, gap)
    "freq": (1, 8000000, None), "duty": (1, 99, 50), "amplitude": (0, 2600, 2600), "offset": (200, 2800, 1500),
    "pulse": (500, 2500, None), "width": (1, 1000000, None), "count": (1, 359, None), "stop": (1, 20000, None),
    "time": (10, 600000, None), "log": (0, 1, 1), "mod": (1, 10000, None), "depth": (0, 100, 50),
    "deviation": (1, 19999, None), "channel": (0, 1, None), "rate": (0, 2777, 0), "baud": (600, 1000000, 9600),
    "gap": (0, 5000, 0), "address": (0, 65535, None), "command": (0, 255, None), "repeat": (0, 1, 0),
}
GEN_FREQ_MAX = {"SQR": 8000000, "BURST": 1000000, "SWEEP": 20000, "AM": 20000, "FM": 20000}   # others 50 kHz
GEN_NOTICE = "OUT: 0-3 V, inputs only, do not short"
BOOT_LOGO = ("written", "this picture is there already", "no BOOT.BMP on the scope's USB disk",
             "BOOT.BMP must be 256 x 64, 16 colours, uncompressed, exactly 8310 bytes",
             "the disk could not be read reliably: try again", "these flash pages are write protected: nothing changed",
             "the picture did not write correctly: try again. The scope works without it",
             "this scope keeps something else beside the picture: nothing changed")
DECODE_KEYS = {"K1": 1, "K2": 2, "K3": 3, "K4": 4, "UP": 5, "DOWN": 6, "PGUP": 7, "PGDN": 8,
               "EXIT": 9, "SOURCE": 10, "VIEW": 11, "SAVE": 12}
# Channels that scope_measure / Scope.measure can report (MEAS <ch>).
MEAS_CH = {"A": 0, "B": 1, "CHA": 0, "CHB": 1, "0": 0, "1": 1}
CMD_MAGIC = b"DS213CMD"
RSP_MAGIC = b"DS213RSP"
BLKFLSBUF = 0x1261
MAX_DISK_BYTES = 64 * 1024 * 1024
CAP_OFF = 128          # byte offset of the CAP binary payload in the rsp sector
CAP_LEN = 360          # X_SIZE: one full on-screen channel trace
NODATA  = 255          # Track[] sentinel: 0xFF = no sample at this column
TRACKS  = {"CHA": 0, "CHB": 1, "TRK3": 2, "TRK4": 3}  # CAP trk index -> name


def boot_picture(data):
    """The bootloader's picture from a BOOT.BMP or from a backup of the whole flash."""
    if len(data) == 0x80000:
        data = data[0x7D800:0x7D800 + 8310]
    if len(data) != 8310 or data[:2] != b"BM" or data[18:26] != bytes((0, 1, 0, 0, 64, 0, 0, 0)):
        raise SystemExit("boot-logo: " + BOOT_LOGO[3])
    return data


def scope_mounts(dev, mounts="/proc/mounts"):
    """Linux: the (device, folder) pairs where this disk or a partition of it is mounted."""
    pairs = [line.split()[:2] for line in _read(mounts).splitlines() if len(line.split()) > 1]
    return [(src, re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), folder))
            for src, folder in pairs if re.fullmatch(re.escape(dev) + r"\d*", src)]


def place_boot_picture(dev, drive, picture):
    """Linux: write BOOT.BMP to the mounted scope disk and unmount it, as raw control needs. Returns the device."""
    found = find_scope_disk()
    found = found if isinstance(found, list) else [found] if found else []
    if dev is None and len(found) > 1:
        raise SystemExit(f"boot-logo: more than one scope {found}; choose one with --dev")
    dev = dev or (found[0] if found else None)
    if dev is None or dev not in found:
        raise SystemExit("boot-logo: scope disk not found")
    mounts = scope_mounts(dev)
    if not mounts:
        raise SystemExit(f"boot-logo: mount the scope's disk first: udisksctl mount -b {dev}")
    if drive and os.path.realpath(drive) not in [os.path.realpath(folder) for _, folder in mounts]:
        raise SystemExit(f"boot-logo: {drive} is not the scope's disk; it is mounted at {mounts[0][1]}")
    try:
        with open(os.path.join(drive or mounts[0][1], "BOOT.BMP"), "wb") as out:
            out.write(picture)
            out.flush()
            os.fsync(out.fileno())
    except OSError as e:
        raise SystemExit(f"boot-logo: BOOT.BMP could not be written: {e}")
    for src, folder in mounts:
        command = ["udisksctl", "unmount", "-b", src] if shutil.which("udisksctl") else ["umount", folder]
        try:
            failed = subprocess.run(command, stdout=subprocess.DEVNULL).returncode
        except OSError:
            failed = True
        if failed:
            raise SystemExit(f"boot-logo: BOOT.BMP is on the disk, but {folder} could not be unmounted. "
                             "Unmount it, then run boot-logo again without a file.")
    return dev


class UnsupportedCommand(ValueError):
    """Firmware explicitly replied ERR cmd/cap for a valid host operation."""


class ScreenOpenError(ValueError):
    """The link is fine, but a screen that is open on the scope does not allow the operation."""


class DeviceBusyError(ConnectionError):
    """Another application currently owns the exclusive device session."""


def _is_ds213_model(model):
    return model.strip().lower().replace("_", " ") == "8mb disk"


def parse_cap_response(text, data):
    """Pure parser for a CAP response (no device needed -> unit-testable).

    text = ASCII result field (e.g. 'CAP 0 360'); data = the full response sector
    bytes. Returns (trk, samples) where samples is a list of CAP_LEN ints (Y-pixel
    0..200, 255 = no-data). Raises ValueError on a malformed/non-CAP response.
    """
    parts = text.split()
    if len(parts) != 3 or parts[0] != "CAP":
        raise ValueError(f"not a CAP response: {text!r}")
    trk, ln = int(parts[1]), int(parts[2])
    if CAP_OFF + ln > len(data):
        raise ValueError(f"payload {ln}B at off {CAP_OFF} exceeds sector {len(data)}")
    return trk, list(data[CAP_OFF:CAP_OFF + ln])


def gen_command(mode, params=None, text=None, confirm=False):
    """Build and check a GEN command (no device needed). Left-out parameters get their default."""
    mode, params = str(mode).upper(), dict(params or {})
    if mode in ("ON", "OFF", "FIRE"):
        if params or text is not None:
            raise ValueError(f"{mode} takes no parameters")
        return f"GEN {mode}"
    if mode not in GEN_MODES:
        raise ValueError(f"generator mode must be one of ON, OFF, FIRE, {', '.join(GEN_MODES)}")
    if (text is not None) != (mode == "UART"):
        raise ValueError("UART needs a text, the other modes take none")
    values = []
    for name in GEN_MODES[mode]:
        low, high, default = GEN_PARAMS[name]
        if name == "freq":
            high = GEN_FREQ_MAX.get(mode, 50000)
        value = params.pop(name, None)
        value = default if value is None else value
        if value is None:
            raise ValueError(f"{mode} needs {name}")
        if name == "channel" and str(value).upper() in ("A", "B"):
            value = "AB".index(str(value).upper())
        number = int(value)
        if number != float(value) or not low <= number <= high:
            raise ValueError(f"{name} must be a whole number, {low} to {high}")
        values.append(number)
    if params:
        raise ValueError(f"{mode} has no parameter {', '.join(params)} (it takes {', '.join(GEN_MODES[mode])})")
    if mode == "SERVO":
        if not confirm:
            raise ValueError("SERVO can move a motor: check the wiring, then confirm")
        values.append(1)
    if mode == "UART":
        data = text if isinstance(text, bytes) else str(text).encode()
        if not 1 <= len(data) <= 40:
            raise ValueError("the text must be 1 to 40 bytes")
        values.append(data.hex())
    return " ".join(["GEN", mode, *map(str, values)])


def parse_gen_response(text):
    """'GEN mode centi-Hz duty-permille low-mV high-mV extra busy' -> what OUT really carries."""
    parts = text.split()
    if len(parts) != 8 or parts[0] != "GEN":
        raise ValueError(f"not a GEN response: {text!r}")
    mode = parts[1]
    freq, duty, low, high, extra, busy = map(int, parts[2:])
    out = {"mode": "NORMAL" if mode == "ON" else mode, "output_on": mode != "OFF", "busy": bool(busy)}
    if mode in ("ON", "OFF"):
        return out
    out.update(low_mv=low, high_mv=high)
    if freq:
        out["frequency_hz"] = freq / 100
    if duty:
        out["duty_percent"] = duty / 10
    name = {"SERVO": "pulse_us", "PULSE": "width_ns", "BURST": "cycles", "UART": "baud", "IR": "nec_code"}.get(mode)
    if name:
        out[name] = extra
    elif mode in ("AM", "FM", "SWEEP"):
        out["stop_hz" if mode == "SWEEP" else "modulation_hz"] = extra / 100
    return out


def parse_meas_response(text, data):
    """Pure parser for a MEAS response (no device needed -> unit-testable).

    text = ASCII result field (e.g. 'MEA 0 96'); data = the full response sector.
    The firmware writes an ASCII "key=valUNIT key=valUNIT ..." blob (NUL-terminated)
    at offset CAP_OFF. Returns (ch, measurements) where measurements is an ordered
    dict {key: 'valUNIT'} -- e.g. {'Vpp': '2.04V', 'Frq': '19.9KHz', 'Duty': '49%'};
    a key with no signal reads '----'. Raises ValueError on a non-MEAS response.
    """
    parts = text.split()
    if len(parts) != 3 or parts[0] != "MEA":
        raise ValueError(f"not a MEAS response: {text!r}")
    ch, ln = int(parts[1]), int(parts[2])
    if CAP_OFF + ln > len(data):
        raise ValueError(f"payload {ln}B at off {CAP_OFF} exceeds sector {len(data)}")
    blob = data[CAP_OFF:CAP_OFF + ln].split(b"\0", 1)[0].decode("ascii", "replace")
    meas = {}
    last_key = None
    for tok in blob.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            meas[k] = v
            last_key = k
        elif last_key is not None and tok in ("uV", "mV", "V", "kV", "Hz", "KHz", "MHz", "nS", "uS", "mS", "S", "%"):
            # Older firmware padded numeric fields before appending the unit.
            meas[last_key] += tok
    return ch, meas


def probe_factor(coupling):
    """Display attenuation multiplier; this does not change input ratings."""
    if isinstance(coupling, str) and not coupling.isdigit():
        name = coupling.upper()
        if name not in VALUES["CPA"]:
            raise ValueError("invalid coupling")
        coupling = VALUES["CPA"].index(name)
    coupling = int(coupling)
    if not 0 <= coupling <= 6:
        raise ValueError("coupling must be 0..6")
    return 100 if coupling >= 5 else 10 if coupling >= 3 else 1


def vdiv_label(range_index, coupling=2):
    """Effective V/div label for the range and probe attenuation."""
    range_index = int(range_index)
    if not 0 <= range_index <= 9:
        raise ValueError("range index must be 0..9")
    labels = {1: VALUES["RNA"],
              10: ["0.1V", "0.2V", "0.5V", "1V", "2V", "5V", "10V", "20V", "50V", "100V"],
              100: ["1V", "2V", "5V", "10V", "20V", "50V", "100V", "200V", "500V", "1kV"]}
    return labels[probe_factor(coupling)][range_index]


def meas_value(s):
    """Best-effort numeric value of a 'valUNIT' measurement string in SI base units
    (volts / hertz / seconds / percent). Missing units indicate overflow on
    the DS213. Return None for these, unknown units and the '----' marker."""
    if not s or s.startswith("----"):
        return None
    num, unit, i = "", "", 0
    while i < len(s) and (s[i].isdigit() or s[i] in ".+-"):
        num += s[i]; i += 1
    unit = s[i:]
    try:
        v = float(num)
    except ValueError:
        return None
    mult = {"uV": 1e-6, "mV": 1e-3, "V": 1.0, "kV": 1e3,
            "Hz": 1.0, "KHz": 1e3, "MHz": 1e6,
            "nS": 1e-9, "uS": 1e-6, "mS": 1e-3, "S": 1.0,
            "%": 1.0}.get(unit.strip())
    return None if mult is None else v * mult


def _read(p):
    try:
        with open(p) as f: return f.read().strip()
    except OSError:
        return ""


def _linux_usb_ids(block_name):
    """Walk the resolved sysfs device ancestry to its USB device descriptor."""
    path = os.path.realpath(f"/sys/block/{block_name}/device")
    while path.startswith("/sys/"):
        vid, pid = _read(os.path.join(path, "idVendor")), _read(os.path.join(path, "idProduct"))
        if vid or pid:
            return vid.lower(), pid.lower()
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return "", ""


def find_scope_disk():
    if os.name == "nt":
        if windows_disk is None:
            return None
        hits = windows_disk.find_candidates()
        return hits[0] if len(hits) == 1 else (hits or None)
    hits = []
    for dev in sorted(glob.glob("/sys/block/sd*")):
        name = os.path.basename(dev)
        vendor = _read(f"{dev}/device/vendor"); model = _read(f"{dev}/device/model")
        vid, pid = _linux_usb_ids(name)
        bs, count, total = geometry(f"/dev/{name}")
        if (vendor.strip() == "MiniWare" and _is_ds213_model(model) and
                vid == "0483" and pid == "5720" and bs == 4096 and
                count == 2048 and total == 8 * 1024 * 1024):
            hits.append(f"/dev/{name}")
    return hits[0] if len(hits) == 1 else (hits or None)


def geometry(dev):
    name = os.path.basename(dev)
    bs = int(_read(f"/sys/block/{name}/queue/logical_block_size") or 512)
    total = int(_read(f"/sys/block/{name}/size") or 0) * 512
    return bs, total // bs, total


BACKUP_CODES = ("done", "BACKUP.BIN is already there (use --replace)", "not enough space: 520 KB needed",
                "the disk's folder is full", "disk format not recognised", "the disk write failed its check",
                "no BACKUP.BIN on the disk", "BACKUP.BIN has the wrong size", "BACKUP.BIN is not a good backup",
                "BACKUP.BIN is damaged", "the saved settings are not usable", "the backup is from another scope",
                "BACKUP.BIN is damaged on the disk", "the PC wrote to the disk during the backup: try again")


class Scope:
    _settle_item = 0                # Menu item the last idle check asked for

    def __init__(self, dev=None):
        dev = dev or find_scope_disk()
        if not dev:
            raise ConnectionError("scope disk not found; plug in & run the scope, or pass dev=")
        if isinstance(dev, list):
            raise ConnectionError(f"multiple candidate disks {dev}; pass dev=")
        self.dev = dev
        self._disk = None
        if os.name == "nt":
            if windows_disk is None:
                raise ConnectionError("Windows raw disk support module unavailable")
            try:
                self._disk = windows_disk.WindowsDisk(dev)
            except OSError as e:
                if e.errno in (32, 33):
                    raise DeviceBusyError("DS213 is busy in another host client; close the GUI or MCP session") from e
                raise
            self.bs, self.amnt = self._disk.bs, self._disk.amnt
            self.cmd_off = (self.amnt - 3) * self.bs
            self.rsp_off = (self.amnt - 4) * self.bs
            self._poll = 0.004
            self._dbuf = None
            self._rfd = None
            seq, _, _ = self._read_rsp_raw()
            if seq is None:
                self.close()
                raise ConnectionError(f"refusing {dev}: response mailbox signature missing")
            self._last_seq = seq
            return
        self.bs, amnt, total = geometry(dev)
        name = os.path.basename(dev)
        vendor = _read(f"/sys/block/{name}/device/vendor"); model = _read(f"/sys/block/{name}/device/model")
        if total == 0 or total > MAX_DISK_BYTES:
            raise ConnectionError(f"refusing {dev}: size {total} not the exact DS213 geometry")
        vid, pid = _linux_usb_ids(name)
        if (self.bs != 4096 or amnt != 2048 or total != 8 * 1024 * 1024 or
                vendor.strip() != "MiniWare" or not _is_ds213_model(model) or
                vid != "0483" or pid != "5720"):
            raise ConnectionError(f"refusing {dev}: vendor/model/geometry '{vendor}/{model}/{total}' not DS213")
        for line in _read("/proc/mounts").splitlines():
            src, mnt = (line.split() + ["", ""])[:2]
            if src == dev or src.startswith(dev):
                raise ConnectionError(f"refusing {dev}: mounted at {mnt}; unmount it before raw control")
        if amnt < 5:
            raise ConnectionError(f"{dev}: blockcount {amnt} too small")
        self.amnt = amnt
        self.cmd_off = (amnt - 3) * self.bs
        self.rsp_off = (amnt - 4) * self.bs
        self._poll = 0.004                       # poll the response sector at 4ms
        # Reads: a persistent O_DIRECT fd bypasses the page cache, so every read
        # fetches the live response sector straight off the USB device (~6ms,
        # always fresh) instead of flushing the whole block cache and re-fetching
        # (~80ms in the command loop). Falls back to a fresh fd + BLKFLSBUF where
        # O_DIRECT is unavailable. Writes stay a fresh O_RDWR|O_SYNC fd + fsync:
        # that is what reliably issues the command sector to the device rather
        # than letting the kernel coalesce it away (persistent/cached writes drop
        # ~1/3 of commands). A tracked sequence number skips the old pre-read.
        if fcntl is None:
            raise ConnectionError("POSIX disk locking is unavailable")
        self._dbuf = mmap.mmap(-1, self.bs)       # page-aligned (O_DIRECT needs it)
        self._lockfd = os.open(self.dev, os.O_RDWR | os.O_SYNC)
        try:
            fcntl.flock(self._lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            os.close(self._lockfd)
            self._lockfd = None
            if e.errno in (11, 13, 35):
                raise DeviceBusyError("DS213 is busy in another host client; close the GUI or MCP session") from e
            raise
        self._rfd = None
        try:
            self._rfd = os.open(self.dev, os.O_RDONLY | getattr(os, "O_DIRECT", 0o40000))
            self._read_rsp_raw()                  # probe: may EINVAL on odd FS
        except OSError:
            if self._rfd is not None:
                os.close(self._rfd); self._rfd = None
        seq, _, _ = self._read_rsp_raw()
        if seq is None:
            self.close()
            raise ConnectionError(f"refusing {dev}: response mailbox signature missing")
        self._last_seq = seq if seq is not None else 0

    def close(self):
        fd = getattr(self, "_rfd", None)
        if fd is not None:
            try: os.close(fd)
            except OSError: pass
            self._rfd = None
        lockfd = getattr(self, "_lockfd", None)
        if lockfd is not None:
            try:
                os.close(lockfd)
            except OSError:
                pass
            self._lockfd = None
        buf = getattr(self, "_dbuf", None)
        if buf is not None:
            try:
                buf.close()
            except BufferError:
                pass
            self._dbuf = None
        disk = getattr(self, "_disk", None)
        if disk is not None:
            disk.close()
            self._disk = None

    def __enter__(self):
        return self

    def __exit__(self, _typ, _value, _traceback):
        self.close()
        return False

    def __del__(self):
        self.close()

    def _write_cmd(self, text):
        payload = CMD_MAGIC + text.encode() + b"\0"
        if len(payload) > self.bs:
            raise ValueError("command too long for one sector")
        sector = payload + b"\0" * (self.bs - len(payload))
        if self._disk is not None:
            self._disk.write_sector(self.cmd_off, sector)
            return
        # Keep the session lock while issuing each Linux write on a fresh fd.
        fd = os.open(self.dev, os.O_RDWR | os.O_SYNC)
        try:
            if not os.path.samestat(os.fstat(fd), os.fstat(self._lockfd)):
                raise ConnectionError("DS213 disk changed during session")
            os.lseek(fd, self.cmd_off, os.SEEK_SET)
            wrote = os.write(fd, sector)
            if wrote != self.bs:
                raise OSError(f"short command-sector write: {wrote}/{self.bs}")
            os.fsync(fd)
        finally:
            os.close(fd)

    def _read_rsp_raw(self):
        """Return (seq, text, full_sector_bytes) or (None, None, b'')."""
        if self._disk is not None:
            data = self._disk.read_sector(self.rsp_off)
        elif self._rfd is not None:                 # O_DIRECT fast path (reused fd)
            n = os.preadv(self._rfd, [self._dbuf], self.rsp_off)
            if n != self.bs:
                raise OSError(f"short response-sector read: {n}/{self.bs}")
            data = bytes(self._dbuf[:self.bs])
        else:                                     # fallback: flush cache, fresh read
            fd = os.open(self.dev, os.O_RDONLY)
            try:
                fcntl.ioctl(fd, BLKFLSBUF)
                os.lseek(fd, self.rsp_off, os.SEEK_SET)
                data = os.read(fd, self.bs)
                if len(data) != self.bs:
                    raise OSError(f"short response-sector read: {len(data)}/{self.bs}")
            finally:
                os.close(fd)
        if data[:8] != RSP_MAGIC:
            return None, None, b""
        seq = int.from_bytes(data[8:12], "little")
        txt = data[12:CAP_OFF].split(b"\0", 1)[0].decode("ascii", "replace")
        return seq, txt, data

    def _read_rsp(self):
        seq, txt, _ = self._read_rsp_raw()
        return seq, txt

    @staticmethod
    def _forward(base, seq):
        """True if `seq` is a fresh advance over `base` (modular, wrap-safe).

        The firmware bumps the response sequence once per processed command. The
        host's block cache can hand back a STALE sector (an older seq) even after
        BLKFLSBUF, so 'not equal' is not enough -- we require a forward step. This
        is what stops a leftover reply (e.g. a prior MEAS) being read as the answer
        to the command we just sent."""
        return 0 < ((seq - base) & 0xFFFFFFFF) < 0x80000000

    @staticmethod
    def _matches(txt, verb, args):
        parts = txt.split()
        if not parts or parts[0] != verb:
            return False
        if args is None:
            return True
        return parts[1:1 + len(args)] == [str(a) for a in args]

    def _exchange(self, text, verb, args=None, timeout=1.5, parse=None):
        """Send `text`, return the matching response. A reply is accepted only when
        BOTH the sequence has advanced AND the response verb (+ echoed args) match
        the command we sent -- so a stale or mismatched sector is never mistaken for
        our answer. `parse(txt, data)` post-processes; default returns the text.
        Raises ValueError on an ERR reply, TimeoutError if nothing valid arrives."""
        parts0 = text.split()
        single_shot = parts0[0] in ("AUTO", "CAL", "NAV", "FILE", "SCALE", "DKEY", "DMODE", "DFU", "GEN", "BACKUP", "RESTORE") or (
            len(parts0) > 1 and parts0[0] == "PROBE" and parts0[1] == "ZERO")
        if single_shot:
            self._settle(text, timeout)
        base = self._last_seq
        self._write_cmd(text)
        deadline = time.monotonic() + timeout
        resend_at = time.monotonic() + 0.25
        accepted = False
        while time.monotonic() < deadline:        # coalesced away; re-issue until heard
            seq, txt, data = self._read_rsp_raw()
            if seq is not None and self._forward(base, seq):
                if txt.startswith("ERR"):
                    self._last_seq = seq
                    if txt.split()[:2] in (["ERR", "cmd"], ["ERR", "cap"]):
                        raise UnsupportedCommand(f"{text!r} unsupported by device: {txt!r}")
                    kind = ScreenOpenError if txt.rstrip().endswith("is open") else ValueError
                    raise kind(f"{text!r} rejected by device: {txt!r}")
                parts = txt.split()
                operation = text.split()[0]
                if len(parts) >= 2 and parts[0] == "BUSY" and parts[1] == operation:
                    self._last_seq = seq
                    accepted = True
                    base = seq
                    resend_at = float("inf")
                    time.sleep(self._poll)
                    continue
                if self._matches(txt, verb, args):
                    self._last_seq = seq
                    return parse(txt, data) if parse else txt
                base = seq                       # advanced but not ours; move on
            if not accepted and not single_shot and time.monotonic() >= resend_at:
                self._write_cmd(text); resend_at = time.monotonic() + 0.25
            time.sleep(self._poll)
        raise TimeoutError(f"no valid {verb} response to {text!r} "
                           f"(is the matching firmware flashed?)")

    def _settle(self, text, timeout=0):
        """Wait until the scope is idle, before a command that is sent only once.

        The scope drops a command that arrives while another one runs. A repeated command
        can still run after its first reply, and some redraw the screen after replying. Each
        try asks for a different item, so a late reply to an earlier try is not taken for
        this one, and waits longer, so a slow scope is heard too."""
        deadline = time.monotonic() + max(timeout, 5.0)
        wait = 0.25
        seq, _, _ = self._read_rsp_raw()                 # a reply nobody has read yet
        if seq is not None and self._forward(self._last_seq, seq):
            self._last_seq = seq
        while time.monotonic() < deadline:
            item = self._settle_item = (self._settle_item + 1) % 16
            self._write_cmd(f"GET {item}")
            next_try = min(deadline, time.monotonic() + wait)
            while time.monotonic() < next_try:
                seq, txt, _ = self._read_rsp_raw()
                if seq is not None and self._forward(self._last_seq, seq):
                    self._last_seq = seq
                    if self._matches(txt, "VAL", [item]):
                        return
                    break                        # something else just ended: ask again now
                time.sleep(self._poll)
            wait = min(wait * 2, 1.0)
        raise TimeoutError(f"the scope is busy or its PC link is off; {text!r} was not sent")

    def command(self, text, timeout=1.5):
        """Low-level send; accepts the next forward response (any verb). Prefer the
        typed helpers (get/set/capture/...) which also validate the echoed args."""
        self._settle(text, timeout)
        base = self._last_seq
        self._write_cmd(text)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            seq, txt, _ = self._read_rsp_raw()
            if seq is not None and self._forward(base, seq):
                self._last_seq = seq
                return txt
            time.sleep(self._poll)
        raise TimeoutError(f"no response to {text!r} (is the read-back firmware flashed?)")

    def ping(self):
        return self._exchange("PING", "PONG")

    def decode_selftest(self, timeout=2.0):
        """Run the firmware's deterministic UART/SPI/I2C decoder vectors.

        The response is a bit mask: bit 0 UART, bit 1 SPI, and bit 2 I2C.
        A value of 7 means all three corrected decoder vectors passed.
        """
        def parse(text, _data):
            parts = text.split()
            if len(parts) != 2 or parts[0] != "DTEST":
                raise ValueError(f"malformed DTEST response {text!r}")
            value = int(parts[1], 10)
            if not 0 <= value <= 7:
                raise ValueError(f"DTEST result outside 3-bit mask: {value}")
            return value
        return self._exchange("DTEST", "DTEST", timeout=timeout, parse=parse)

    def version(self, timeout=1.5):
        """Return the firmware's small VER identity response."""
        return self._exchange("VER", "VER", timeout=timeout)

    def text_size(self, size=None, timeout=1.5):
        """Read FONT, or set FONT to 0/1 and return the acknowledged effective size."""
        if size is None:
            return self._exchange("FONT", "FONT", timeout=timeout,
                                  parse=lambda t, d: int(t.split()[1]))
        size = int(size)
        if size not in (0, 1):
            raise ValueError("text size must be 0 or 1")
        return self._exchange(f"FONT {size}", "OK", args=["FONT", size], timeout=timeout,
                              parse=lambda t, d: int(t.split()[-1]))

    def theme(self, name=None, timeout=2.0):
        """Read the screen colour theme, or set it to a THEMES name or index."""
        text = "THEME"
        if name is not None:
            index = THEMES.index(name.lower()) if str(name).lower() in THEMES else int(name)
            if not 0 <= index < len(THEMES):
                raise ValueError(f"theme must be one of {THEMES}")
            text += f" {index}"
        return self._exchange(text, "THEME", timeout=timeout,
                              parse=lambda t, d: THEMES[int(t.split()[1])])

    def layout(self, name=None, timeout=2.0):
        """Read the main-screen layout, or set it to a LAYOUTS name or index."""
        text = "LAYOUT"
        if name is not None:
            index = LAYOUTS.index(name.lower()) if str(name).lower() in LAYOUTS else int(name)
            if not 0 <= index < len(LAYOUTS):
                raise ValueError(f"layout must be one of {LAYOUTS}")
            text += f" {index}"
        return self._exchange(text, "LAYOUT", timeout=timeout,
                              parse=lambda t, d: LAYOUTS[int(t.split()[1])])

    def view(self, name=None, channel=None, time_div=None, timeout=2.0, wait=3.0):
        """Read the analysis view on the scope's screen, or open one of VIEWS ("none" closes it).

        channel A..D and time_div (a TIM name) are for the views that have those fields. After
        opening, wait up to `wait` seconds for the first result. Returns {view, state, ready,
        rate, input, note, values}; a value of "-----" means no result and `note` says why."""
        text = "VIEW"
        if name is None and (channel is not None or time_div is not None):
            raise ValueError("give the view's name with a channel or time_div")
        if name is not None:
            if str(name).lower() not in VIEWS:
                raise ValueError(f"view must be one of {VIEWS}")
            text += f" {VIEWS.index(str(name).lower())}"
            if channel is not None or time_div is not None:
                if channel is not None and str(channel).upper() not in tuple("ABCD"):
                    raise ValueError("channel must be A, B, C or D")
                text += " -" if channel is None else f" {'ABCD'.index(str(channel).upper())}"
            if time_div is not None:
                times = [t.lower() for t in VALUES["TIM"]]
                if str(time_div).lower() not in times:
                    raise ValueError(f"time_div must be one of {VALUES['TIM']}")
                text += f" {times.index(str(time_div).lower())}"

        def parse(t, d):
            size = int(t.split()[2])
            rows = d[CAP_OFF:CAP_OFF + size].decode("ascii", "replace").splitlines()
            if CAP_OFF + size > len(d):
                raise ValueError(f"payload {size}B at off {CAP_OFF} exceeds sector {len(d)}")
            found = dict(row.split("=", 1) for row in rows)
            out = {"view": VIEWS[int(t.split()[1])]}
            found.pop("view", None)
            for key in ("state", "ready", "rate", "input", "note"):
                if key in found:
                    out[key] = found.pop(key)
            if "ready" in out:
                out["ready"] = out["ready"] == "1"
                out["values"] = found
            return out
        result = self._exchange(text, "VIEW", timeout=timeout, parse=parse)
        end = time.monotonic() + wait
        while name is not None and result.get("ready") is False and time.monotonic() < end:
            time.sleep(0.1)
            result = self._exchange("VIEW", "VIEW", timeout=timeout, parse=parse)
        return result

    def boot_logo(self, timeout=20.0):
        """Make BOOT.BMP on the scope's USB disk the bootloader's picture. Returns a BOOT_LOGO index."""
        return self._exchange("BOOTLOGO", "BOOTLOGO", timeout=timeout, parse=lambda t, d: int(t.split()[1]))

    def user_wave(self, number=None, timeout=10.0):
        """Report the generator's user waveform, or (re)load WAVE<number>.TXT (0..9)."""
        text = "WAVE"
        if number is not None:
            if not 0 <= int(number) <= 9:
                raise ValueError("wave number must be 0..9")
            text += f" {int(number)}"
        def parse(reply, _data):
            n, state, points = map(int, reply.split()[1:4])
            return {"file": f"WAVE{n}.TXT", "ok": state == 0, "state": WAVE_STATES[state], "points": points}
        return self._exchange(text, "WAVE", timeout=timeout, parse=parse)

    def generator(self, mode=None, params=None, text=None, confirm=False, timeout=3.0):
        """Drive OUT beyond the OUT / FRQ menu items, or report it (mode None).

        mode: ON (the normal OUT / FRQ generator), OFF, FIRE (repeat a one-shot) or a GEN_MODES
        name with its params. Returns what is really being sent. OUT is off at every start.
        """
        command = "GEN" if mode is None else gen_command(mode, params, text, confirm)
        args = [command.split()[1]] if mode is not None and str(mode).upper() != "FIRE" else None
        return self._exchange(command, "GEN", args=args, timeout=timeout,
                              parse=lambda t, d: parse_gen_response(t))

    def read_flash(self, start=0x08000000, length=0x8000):
        """Read the chip's flash (512 KB from 0x08000000). Nothing is written."""
        if start & 255 or not 0x08000000 <= start <= start + length <= 0x08080000:
            raise ValueError("start must be a 256-byte step inside 0x08000000..0x08080000")
        first = (start - 0x08000000) >> 8
        parse = lambda t, d: bytes(d[CAP_OFF:CAP_OFF + 256])
        data = b"".join(self._exchange(f"ROM {n}", "ROM", args=[n], parse=parse)
                        for n in range(first, first + (length + 255) // 256))
        return data[:length]

    def enter_dfu(self, timeout=5.0):
        """Restart in DFU mode without the Pause button. The scope comes back by itself
        after about 26 s, with whatever firmware it then holds. Settings are saved first."""
        return self._exchange("DFU", "OK", args=["DFU"], timeout=timeout)

    def backup_to_disk(self, replace=False, timeout=180.0):
        """Write BACKUP.BIN to the scope's own USB disk. Returns a BACKUP_CODES index."""
        return self._exchange("BACKUP 1" if replace else "BACKUP", "BACKUP", timeout=timeout,
                              parse=lambda t, d: int(t.split()[1]))

    def restore_settings(self, timeout=60.0):
        """Put back the settings sector from BACKUP.BIN. Restart the scope after a 0."""
        return self._exchange("RESTORE", "RESTORE", timeout=timeout, parse=lambda t, d: int(t.split()[1]))

    def decode_open(self, protocol="UART", timeout=2.0):
        """Open the live decode screen on the device."""
        proto = {"UART": 0, "SPI": 1, "I2C": 2}[str(protocol).upper()]
        return self._exchange(f"DMODE {proto}", "OK", args=["DMODE", proto], timeout=timeout)

    def decode_key(self, key, timeout=2.0):
        """Press a key on the open decode screen: one of DECODE_KEYS."""
        code = DECODE_KEYS[str(key).upper()]
        return self._exchange(f"DKEY {code}", "OK", args=["DKEY", code], timeout=timeout)

    def scale_channel(self, ch, timeout=20.0):
        """Scale one visible analog channel; retain coupling, trigger and timebase."""
        channel = self._probe_channel(ch)
        def parse(text, _data):
            fields = list(map(int, text.split()[1:]))
            _, code, rng, position, span = fields
            states = {0: "ok", 1: "cancelled", 2: "no_signal_or_clipped", 3: "timeout", 4: "hidden"}
            return {"channel": "AB"[channel], "status": states.get(code, "error"),
                    "error_code": code, "range_index": rng, "position": position, "yn": position,
                    "span": span, "peak_span": span}
        return self._exchange(f"SCALE {channel}", "SCALE", args=[channel], timeout=timeout, parse=parse)

    def device_settings(self, backlight=None, volume=None, standby=None, timeout=2.0):
        """Read device preferences; PC link is status-only to retain USB access."""
        keys = ("backlight", "volume", "standby", "pc_link", "text_size")
        parse = lambda t, d: dict(zip(keys, map(int, t.split()[1:])))
        current = self._exchange("DEVICE", "DEVICE", timeout=timeout, parse=parse)
        updates = {"backlight": backlight, "volume": volume, "standby": standby}
        bounds = {"backlight": (10, 100), "volume": (0, 100), "standby": (0, 60)}
        if all(value is None for value in updates.values()):
            return current
        for key, value in updates.items():
            if value is not None:
                value = int(value)
                if not bounds[key][0] <= value <= bounds[key][1]:
                    raise ValueError(f"{key} must be in {bounds[key]}")
                current[key] = value
        values = " ".join(str(current[key]) for key in updates)
        return self._exchange(f"DEVICE {values}", "DEVICE", timeout=timeout, parse=parse)

    def settings_page(self, page=1, timeout=2.0):
        """Show page 1..9 (9 = quick shelf), or 0 to return to scope; no tool is activated."""
        page = int(page)
        if not 0 <= page <= 9:
            raise ValueError("page must be 0..9")
        return self._exchange(f"PAGE {page}", "PAGE", args=[page], timeout=timeout,
                              parse=lambda t, d: int(t.split()[1]))

    def settings_navigate(self, action, timeout=2.0):
        """Guarded navigation; physical-only tools/outputs/confirmations stay guarded."""
        action = str(action).upper()
        if action not in ("UP", "DOWN", "SELECT", "BACK", "PLUS", "MINUS"):
            raise ValueError("invalid navigation action")
        return self._exchange(f"NAV {action}", "OK", args=["NAV"], timeout=timeout)

    def cursors(self, v1=None, v2=None, t1=None, t2=None):
        """Read/set cursor positions in scope pixels; voltage pixels are bottom-origin."""
        updates = {"v1": v1, "v2": v2, "t1": t1, "t2": t2}
        for name, value in updates.items():
            maximum = 198 if name.startswith("v") else 358
            if value is not None and not 2 <= int(value) <= maximum:
                raise ValueError(f"{name} must be 2..{maximum}")
        result = {}
        for name, value in updates.items():
            item = name[0].upper()+"_"+name[1]
            if value is not None:
                self.set(item, int(value))
            result[name] = self.get(item)
        return result

    def file_action(self, action, number, overwrite=False, timeout=240.0):
        """Run a numbered tool after verifying exclusive filesystem access.

        A buffer save waits for a full 4096-sample capture: over two minutes at 1 s/div."""
        actions = ("SAVE_WAVE", "LOAD_WAVE", "SAVE_BUFFER", "SAVE_CSV")
        action = str(action).upper()
        if action not in actions:
            raise ValueError(f"action must be one of {actions}")
        number = int(number)
        if not 0 <= number <= 999:
            raise ValueError("file number must be 0..999")
        if os.name == "nt":
            if not getattr(self._disk, "locked", False):
                raise DeviceBusyError("file tools require an exclusively locked DS213 volume")
        else:
            # Check the disk and every partition by major:minor in mountinfo.
            try:
                disk = os.path.basename(os.path.realpath(self.dev))
                devices = set()
                with open(f"/sys/class/block/{disk}/dev", encoding="ascii") as stream:
                    devices.add(stream.read().strip())
                for name in os.listdir(f"/sys/class/block/{disk}"):
                    if os.path.isfile(f"/sys/class/block/{disk}/{name}/partition"):
                        with open(f"/sys/class/block/{disk}/{name}/dev", encoding="ascii") as stream:
                            devices.add(stream.read().strip())
                with open("/proc/self/mountinfo", encoding="utf-8") as stream:
                    mounted = {line.split()[2] for line in stream if line.strip()}
                if devices & mounted:
                    raise DeviceBusyError("unmount DS213 filesystems before file tools")
            except OSError as error:
                raise DeviceBusyError("cannot verify DS213 filesystem is unmounted") from error
        index = actions.index(action)
        errors = {0: "OK", 1: "SEC_ERR", 2: "FAT_ERR", 3: "OVER", 4: "NOT_FOUND",
                  5: "VER_ERR", 6: "SUM_ERR", 8: "RD_ERR", 9: "WR_ERR", 10: "DISK_ERR",
                  16: "EXISTS", 17: "INVALID", 18: "OVERWRITE_UNSUPPORTED",
                  20: "STOPPED", 21: "NO_TRIGGER"}
        def parse(text, _data):
            code = int(text.split()[3])
            return {"action": action, "number": number, "status": "ok" if code == 0 else "error",
                    "error_code": code, "error_name": errors.get(code, "UNKNOWN")}
        return self._exchange(f"FILE {index} {number} {int(bool(overwrite))} 1", "FILE",
                              args=[index, number], timeout=timeout, parse=parse)

    @staticmethod
    def _probe_channel(ch):
        n = MEAS_CH[str(ch).upper()] if str(ch).upper() in MEAS_CH else int(ch)
        if n not in (0, 1):
            raise ValueError("probe channel must be A/0 or B/1")
        return n

    @staticmethod
    def _probe_range(rng):
        if isinstance(rng, str) and not rng.isdigit():
            names = [name.upper() for name in VALUES["RNA"]]
            if rng.upper() not in names:
                raise ValueError(f"unknown probe range {rng!r}")
            rng = names.index(rng.upper())
        index = int(rng)
        if not 0 <= index <= 9:
            raise ValueError("probe range must be 0..9 (10mV through 10V)")
        return index

    def probe_get(self, ch, rng, timeout=2.0):
        chn, ri = self._probe_channel(ch), self._probe_range(rng)
        def parse(text, _data):
            parts = text.split()
            if len(parts) != 6 or parts[:1] != ["PROBE"]:
                raise ValueError(f"malformed PROBE status response {text!r}")
            if int(parts[1]) != chn or int(parts[2]) != ri:
                raise ValueError(f"PROBE status did not match channel/range: {text!r}")
            enabled, offset, noise = map(int, parts[3:6])
            if enabled not in (0, 1) or not -128 <= offset <= 128 or not 0 <= noise <= 255:
                raise ValueError(f"PROBE status field outside valid bounds: {text!r}")
            return {"channel": chn, "range": ri, "enabled": bool(enabled),
                    "offset_ticks": offset, "noise_pp_adc_counts": noise}
        return self._exchange(f"PROBE GET {chn} {ri}", "PROBE", args=[chn, ri],
                              timeout=timeout, parse=parse)

    def probe_toggle(self, ch, enabled, timeout=2.0):
        chn = self._probe_channel(ch)
        op = "ON" if bool(enabled) else "OFF"
        return self._exchange(f"PROBE {op} {chn}", "OK", args=["PROBE"], timeout=timeout)

    def probe_reset(self, ch, timeout=2.0):
        chn = self._probe_channel(ch)
        return self._exchange(f"PROBE RESET {chn}", "OK", args=["PROBE"], timeout=timeout)

    def probe_zero(self, ch, shorted_confirmed=False, timeout=20.0):
        """Run the bounded one-shot calibration (up to 20 s worst case).

        The user must confirm a shorted input before this command is sent.
        """
        chn = self._probe_channel(ch)
        if shorted_confirmed is not True:
            raise ValueError("probe zero requires explicit confirmation that the input is shorted")
        def parse(text, _data):
            parts = text.split()
            if len(parts) not in (5, 6) or parts[:3] != ["OK", "PROBE", "ZERO"]:
                raise ValueError(f"malformed PROBE ZERO response {text!r}")
            if int(parts[3]) != chn:
                raise ValueError(f"PROBE ZERO response channel mismatch: {text!r}")
            noise = int(parts[4])
            if not 0 <= noise <= 255:
                raise ValueError(f"PROBE ZERO noise outside ADC range: {noise}")
            skipped_mask = int(parts[5], 0) if len(parts) == 6 else 0
            if not 0 <= skipped_mask < (1 << len(VALUES["RNA"])):
                raise ValueError(f"PROBE ZERO skipped-range mask outside 10-bit range: {skipped_mask}")
            skipped_ranges = [VALUES["RNA"][index]
                              for index in range(len(VALUES["RNA"]))
                              if skipped_mask & (1 << index)]
            return {"channel": chn, "max_noise_pp_adc_counts": noise,
                    "skipped_mask": skipped_mask, "skipped_ranges": skipped_ranges,
                    "partial": bool(skipped_mask)}
        return self._exchange(f"PROBE ZERO {chn}", "OK", args=["PROBE", "ZERO", chn],
                              timeout=timeout, parse=parse)

    def get(self, item, timeout=1.5):
        idx = item if isinstance(item, int) else ITEMS[item.upper()]
        return self._exchange(f"GET {idx}", "VAL", args=[idx],
                              timeout=timeout, parse=lambda t, d: int(t.split()[2]))

    def set(self, item, val):
        idx = item if isinstance(item, int) else ITEMS[item.upper()]
        # firmware echoes "OK <idx> <clamped-val>"; match idx (val may be clamped).
        return self._exchange(f"SET {idx} {int(val)}", "OK", args=[idx])

    def capture(self, trk=0, timeout=2.0):
        """Snapshot a waveform track. trk: 0=CHA 1=CHB 2=TRK3 3=TRK4 (or a name).

        Returns a list of CAP_LEN ints: on-screen Y-pixel positions (0..200,
        255=no-data) for the live trace -- exactly what is drawn on the device.
        """
        if isinstance(trk, str):
            trk = TRACKS[trk.upper()]
        return self._exchange(f"CAP {int(trk)}", "CAP", args=[int(trk)], timeout=timeout,
                              parse=lambda t, d: parse_cap_response(t, d)[1])

    def capture_all(self, timeout=2.0):
        """Snapshot ALL FOUR tracks in ONE round-trip (CAPA) -- ~4x faster than
        four CAP calls, the GUI's live-frame path. Returns an ordered dict
        {'CHA':[...],'CHB':[...],'TRK3':[...],'TRK4':[...]} of CAP_LEN-length
        sample lists. Raises ValueError on firmware without CAPA (it answers
        'ERR cap'); the caller can fall back to per-track capture()."""
        names = ["CHA", "CHB", "TRK3", "TRK4"]

        def parse(txt, data):
            ln = int(txt.split()[2])
            if ln != 4 * CAP_LEN or CAP_OFF + ln > len(data):
                raise ValueError(f"CAPA payload must be exactly {4 * CAP_LEN}, got {ln}")
            flat = list(data[CAP_OFF:CAP_OFF + ln])
            return {names[i]: flat[i * CAP_LEN:(i + 1) * CAP_LEN] for i in range(4)}
        return self._exchange("CAPA", "CPA", args=[4], timeout=timeout, parse=parse)

    def capture_frame(self, timeout=2.5):
        """Capture traces and frame metadata from one CAPA response when firmware
        provides the appended fields, with a bounded legacy fallback."""
        def parse(txt, data):
            parts = txt.split()
            if len(parts) < 3 or parts[0] != "CPA" or int(parts[1]) != 4 or int(parts[2]) != 4 * CAP_LEN:
                raise ValueError(f"malformed CAPA frame header {txt!r}")
            flat = list(data[CAP_OFF:CAP_OFF + 4 * CAP_LEN])
            if len(flat) != 4 * CAP_LEN:
                raise ValueError("incomplete CAPA frame")
            tracks = {nm: flat[i * CAP_LEN:(i + 1) * CAP_LEN]
                      for i, nm in enumerate(("CHA", "CHB", "TRK3", "TRK4"))}
            if len(parts) >= 10:
                vals = [int(v) for v in parts[3:10]]
                menu = dict(zip(("RNA", "RNB", "TIM", "CPA", "CPB"), vals[:5]))
                ypos = {"A": vals[5], "B": vals[6]}
                frame = {"tracks": tracks, "menu": menu, "ypos": ypos}
                if len(parts) >= 20:
                    extra = ("T3S", "T4S", "OUT", "FRQ", "RUN", "TRG", "SYN")
                    menu.update(zip(extra, map(int, parts[10:17])))
                    source, va, vb = map(int, parts[17:20])
                    frame["trigger"] = {"A": (va, source), "B": (vb, source)}
                return frame
            return {"tracks": tracks, "menu": None, "ypos": None}

        deadline = time.monotonic() + timeout
        packed = self._exchange("CAPA", "CPA", args=[4], timeout=timeout, parse=parse)
        if packed["menu"] is not None:
            return packed
        menu = {}
        for item in ("RNA", "RNB", "TIM", "CPA", "CPB"):
            remain = deadline - time.monotonic()
            if remain <= 0:
                raise TimeoutError("CAPA metadata fallback exceeded frame deadline")
            menu[item] = self.get(item, timeout=remain)
        try:
            ypos = {ch: self.get_position(ch, timeout=max(0.001, deadline - time.monotonic()))
                    for ch in ("A", "B")}
        except UnsupportedCommand:
            ypos = {"A": None, "B": None}
        return {"tracks": packed["tracks"], "menu": menu, "ypos": ypos}

    def screen_probe(self, timeout=2.0):
        """Probe whether the device's LCD GRAM can be read back (SCRN). Returns a
        list of 16 RGB565 pixel words read from mid-screen. If they are all 0x0000
        or all 0xFFFF the LCD RD strobe is not usable on this unit -> a true
        device-screen screenshot is impossible and the host reconstruction
        (snapshot()/screenshot.py) is the path. Raises ValueError without the
        SCRN firmware."""
        def parse(txt, data):
            ln = int(txt.split()[2])
            blob = data[CAP_OFF:CAP_OFF + ln].split(b"\0", 1)[0].decode("ascii", "replace")
            return [int(t, 16) for t in blob.split() if t]
        return self._exchange("SCRN", "SCR", args=[16], timeout=timeout, parse=parse)

    def screen_rows(self, y, w, n=1, x0=0, timeout=2.0):
        """Read <n> LCD rows back from GRAM starting at (x0, y), each <w> pixels
        (SROW). Returns a list of n rows, each a list of w raw RGB565 ints (the
        panel is BGR565 -- convert with screenshot.save_device_png). Needs the
        SROW firmware; raises ValueError otherwise."""
        def parse(txt, data):
            parts = txt.split()
            ww, nn = int(parts[2]), int(parts[3])
            ln = 2 * ww * nn
            raw = data[CAP_OFF:CAP_OFF + ln]
            return [[raw[r * ww * 2 + 2 * i] | (raw[r * ww * 2 + 2 * i + 1] << 8)
                     for i in range(ww)] for r in range(nn)]
        return self._exchange(f"SROW {int(y)} {int(x0)} {int(w)} {int(n)}",
                              "SRW", args=[int(y)], timeout=timeout, parse=parse)

    def device_screen(self, w=400, h=240, x0=0, y0=0, rows_per=4, progress=None):
        """Grab the WHOLE device screen from LCD GRAM -- a TRUE screenshot of what
        the scope is physically showing (graticule, traces, menu text, the lot),
        not a host reconstruction. Returns h rows of w raw RGB565 ints. Slow
        (~h/rows_per round-trips); call screenshot.save_device_png() to write a PNG.
        rows_per is bounded by the firmware (2*w*rows_per <= 3200)."""
        rows_per = max(1, min(rows_per, 3200 // (2 * w)))
        rows = []
        y = y0
        while y < y0 + h:
            n = min(rows_per, y0 + h - y)
            rows.extend(self.screen_rows(y, w, n, x0=x0))
            y += n
            if progress:
                progress(len(rows), h)
        return rows

    def measure(self, ch=0, timeout=2.0):
        """Read a channel's on-screen auto-measurements. ch: 0/'A' or 1/'B'.

        Returns an ordered dict {key: 'valUNIT'} for Vpp/Vmax/Vmin/Vavg/Vrms and
        Frq/Cyc/Duty/TwH/TwL -- exactly what the device computes and displays. A
        key reads '----' when there is no measurable signal. Use meas_value() to
        get a numeric (SI base unit) value.
        """
        if isinstance(ch, str):
            ch = MEAS_CH[ch.upper()]
        return self._exchange(f"MEAS {int(ch)}", "MEA", args=[int(ch)], timeout=timeout,
                              parse=lambda t, d: parse_meas_response(t, d)[1])

    def decode_log(self, timeout=2.0):
        """Fetch the LAST on-device protocol decode (UART/SPI/I2C) as text.

        Run the decoder on the device first (hold K3 ~0.7 s, decode, exit); the
        firmware keeps the decoded byte store, so this pulls it back as a text log
        (header + ASCII line + tagged hex line) for saving to PC storage. There is
        no FatFs on the device, so the log rides the control channel and the host
        writes the file. Needs the DLOG firmware; older builds answer 'ERR cmd'."""
        def parse(t, d):
            ln = int(t.split()[1]) if len(t.split()) > 1 else 0
            if CAP_OFF + ln > len(d):
                raise ValueError(f"payload {ln}B at off {CAP_OFF} exceeds sector {len(d)}")
            return d[CAP_OFF:CAP_OFF + ln].split(b"\0", 1)[0].decode("ascii", "replace")
        return self._exchange("DLOG", "DLOG", timeout=timeout, parse=parse)

    def decode(self, protocol="UART", baud=9600, source="A", timeout=10.0):
        """Run ONE protocol decode HEADLESSLY (no front-panel modal) and return the
        decoded bytes -- the same trigger-aligned + auto-timebase engine as the K3
        decode screen, driven over USB so a host/LLM can 'jump into' the decoder.

        protocol: UART | SPI | I2C.  baud: a standard rate (default 9600) or AUTO
        (UART only; 9600/19200/38400/57600/115200). AUTO only frames reliably up to
        19200 at the fixed UART timebase -- prefer naming the rate. source: A|B|C|D
        (UART line; A=default).
        Returns {'baud', 'bytes'(list), 'hex', 'ascii', 'text'}. Needs DDEC firmware.
        The device must be on the normal scope screen (the on-device decode MODAL
        freezes the control channel)."""
        DEC_PROTO = {"UART": 0, "SPI": 1, "I2C": 2}
        DEC_BAUDS = [0, 9600, 19200, 38400, 57600, 115200]
        DEC_SRC   = {"A": 0, "B": 1, "C": 2, "D": 3}
        p = DEC_PROTO[protocol.upper()] if isinstance(protocol, str) else int(protocol)
        if isinstance(baud, str):
            b = 0 if baud.upper() == "AUTO" else DEC_BAUDS.index(int(baud))
        else:
            b = DEC_BAUDS.index(int(baud)) if int(baud) in DEC_BAUDS else 0
        sr = DEC_SRC.get(str(source).upper(), 0)

        def parse(t, d):
            parts = t.split()
            n = int(parts[1]) if len(parts) > 1 else 0
            rate = int(parts[2]) if len(parts) > 2 else 0
            if CAP_OFF + n > len(d):
                raise ValueError(f"payload {n}B at off {CAP_OFF} exceeds sector {len(d)}")
            data = list(d[CAP_OFF:CAP_OFF + n])
            return {"baud": rate, "bytes": data,
                    "hex": " ".join("%02X" % x for x in data),
                    "ascii": "".join(chr(x) if 0x20 <= x < 0x7F else "." for x in data),
                    "text": "".join(chr(x) for x in data
                                     if 0x20 <= x < 0x7F or x in (0x0a, 0x0d, 0x09))}
        return self._exchange(f"DDEC {p} {b} {sr}", "DDC", timeout=timeout, parse=parse)

    def term_buffer(self, timeout=2.0):
        """Fetch the decode SHELL terminal's accumulated text (the green console). It
        persists after the on-device decode modal exits, so this shows exactly what the
        terminal displayed -- the decoded lines + spacing -- without a pixel screenshot
        (the modal freezes the SROW path). Run the decoder in shell view first."""
        def parse(t, d):
            n = int(t.split()[1]) if len(t.split()) > 1 else 0
            if CAP_OFF + n > len(d):
                raise ValueError(f"payload {n}B at off {CAP_OFF} exceeds sector {len(d)}")
            return bytes(d[CAP_OFF:CAP_OFF + n]).decode("ascii", "replace")
        return self._exchange("TBUF", "TBF", timeout=timeout, parse=parse)

    def autoset(self, timeout=20.0):
        """Run the device's one-button AUTO SET (the firmware Correction()-style routine,
        same as a front-panel Run/K1 long-press): finds the live channel(s), picks the
        FINEST non-clipping V/div, centres each trace so no edge is clipped, auto-picks
        the timebase to frame a few cycles, and arms a mid-trace trigger on the strongest
        channel. BLOCKING on the device (a few seconds); the scope shows 'AUTO...'. Needs
        the AUTO firmware; older builds answer 'ERR cmd'. Returns the raw 'OK AUTO' reply."""
        return self._exchange("AUTO", "OK", args=["AUTO"], timeout=timeout)

    def zero(self, timeout=6.0):
        """Zero everything: all four traces + the V/T cursors back to screen centre (the
        front-panel Menu/K2 long-press). Needs the ZERO firmware. Returns 'OK ZERO'."""
        return self._exchange("ZERO", "OK", args=["ZERO"], timeout=timeout)

    def reboot(self):
        """Warm-reboot the device (RST -> NVIC system reset). Reboots into the APP, not
        DFU (that is `enter_dfu()`). Fire-and-forget: the device resets before replying, so
        there is no response -- re-`ping()` after ~3 s to confirm it's back."""
        self._settle("RST")
        self._write_cmd("RST")
        return "RST sent (device resets; re-ping to confirm)"

    def position(self, ch, val):
        """Set track <ch> vertical position Yn[ch] (5..195 px). ch: 'A'/'B'/0..3.
        This knob lives in Yn[], not a Menu item, so it is only reachable here --
        use it to move a trace on-screen (e.g. centre a DC-coupled square)."""
        n = "ABCD".index(str(ch).upper()) if str(ch).upper() in ("A", "B", "C", "D") else int(ch)
        if n not in range(4):
            raise ValueError("channel must be A/B/C/D or 0..3")
        if not 5 <= int(val) <= 195:
            raise ValueError("position must be 5..195")
        return self._exchange(f"YN {int(n)} {int(val)}", "OK", args=["YN", int(n)])

    def get_position(self, ch, timeout=1.5):
        n = "ABCD".index(str(ch).upper()) if str(ch).upper() in ("A", "B", "C", "D") else int(ch)
        if n not in range(4):
            raise ValueError("channel must be A/B/C/D or 0..3")
        return self._exchange(f"GYN {int(n)}", "GYN", args=[int(n)], timeout=timeout,
                              parse=lambda t, d: int(t.split()[2]))

    def trigger_level(self, ch, val):
        """Set track <ch> trigger level Vt[ch] (0..255) AND select <ch> as the
        single active trigger source. ch: 'A'/'B'/0..3. The scope triggers on ONE
        channel at a time (Menu[V_T].Src); this command makes <ch> that channel, so
        the level you set is the one that arms the trigger. Pair with TRG (edge
        type) + SYN mode. Vt[] is a side array (not a Menu item), so write-only."""
        n = "ABCD".index(str(ch).upper()) if str(ch).upper() in ("A", "B", "C", "D") else int(ch)
        if n not in range(4):
            raise ValueError("channel must be A/B/C/D or 0..3")
        if not 0 <= int(val) <= 255:
            raise ValueError("trigger level must be 0..255")
        return self._exchange(f"VT {int(n)} {int(val)}", "OK", args=["VT", int(n)])

    def get_trigger(self, ch, timeout=1.5):
        n = "ABCD".index(str(ch).upper()) if str(ch).upper() in ("A", "B", "C", "D") else int(ch)
        if n not in range(4):
            raise ValueError("channel must be A/B/C/D or 0..3")
        return self._exchange(f"GVT {int(n)}", "GVT", args=[int(n)], timeout=timeout,
                              parse=lambda t, d: (int(t.split()[2]), int(t.split()[3])))

    def calibrate(self, timeout=45.0):
        """Run the device's factory zero-offset auto-calibration (Correction()).

        Recomputes the per-range Diff[] offsets + Slope[] so the trace baseline no
        longer jumps when the V/div range changes. BLOCKING on the device (~15 s) --
        the scope shows 'Correction....' while it runs. Leave the inputs
        open/grounded first (the routine assumes no applied signal). Same routine as
        the front-panel K4+K3 combo. Needs the CAL firmware; older builds answer
        'ERR cmd'. Returns the raw 'OK CAL' reply text."""
        return self._exchange("CAL", "OK", args=["CAL"], timeout=timeout)

    def get_diff(self, ch, rng):
        """Read Diff[ch][range], the per-range zero-offset coefficient (0..1023).
        ch: 0/'A' or 1/'B'. rng: 0..9 (10mV,20mV,50mV,0.1V,0.2V,0.5V,1V,2V,5V,10V).
        Needs the GDIF firmware."""
        c = MEAS_CH[str(ch).upper()] if str(ch).upper() in MEAS_CH else int(ch)
        return self._exchange(f"GDIF {int(c)} {int(rng)}", "DIF", args=[int(c), int(rng)],
                              parse=lambda t, d: int(t.split()[3]))

    def set_diff(self, ch, rng, val):
        """Set Diff[ch][range]=val (0..1023) and re-apply it live -- trims a range's
        baseline offset with more authority than the on-device CAL knob. ch: 0/'A' or
        1/'B'. Persist with a device menu save (K4+K2) / AutoSave. Needs SDIF firmware."""
        c = MEAS_CH[str(ch).upper()] if str(ch).upper() in MEAS_CH else int(ch)
        return self._exchange(f"SDIF {int(c)} {int(rng)} {int(val)}", "OK",
                              args=["DIF", int(c), int(rng)])

    # vertical ranges fine -> coarse (index into VALUES["RNA"]) for autoscale.
    _RANGES = ["0.2V", "0.5V", "1V", "2V", "5V", "10V"]

    def volts_per_division(self, ch):
        """Read the effective scale, including the selected probe attenuation."""
        channel = self._probe_channel(ch)
        coupling = self.get("CPA" if channel == 0 else "CPB")
        rng = self.get("RNA" if channel == 0 else "RNB")
        factor = probe_factor(coupling)
        base = (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10)[rng]
        return {"range_index": rng, "coupling": coupling, "probe_factor": factor,
                "volts_per_division": base*factor, "label": vdiv_label(rng, coupling)}

    def autoscale(self, ch="A", coupling=None, settle=1.2):
        """Scale one channel using firmware SCALE, preserving probe attenuation.

        Default coupling=None (or KEEP) retains AC/DC and attenuation. Explicit
        AC/DC changes coupling mode while retaining the current probe factor.
        Returns the effective V/div label; raises on failure or older firmware.
        """
        channel = self._probe_channel(ch)
        cpit, rnit = ("CPA", "RNA") if channel == 0 else ("CPB", "RNB")
        original_cp, original_range = self.get(cpit), self.get(rnit)
        original_y = self.get_position(channel)
        requested = original_cp
        if coupling is not None and str(coupling).upper() != "KEEP":
            mode = str(coupling).upper()
            if mode not in ("AC", "DC", "AC10", "DC10", "AC100", "DC100"):
                raise ValueError("coupling must be KEEP, AC or DC")
            offset = {1: 0, 10: 2, 100: 4}[probe_factor(original_cp)]
            requested = (2 if mode.startswith("AC") else 1)+offset
        try:
            if requested != original_cp:
                self.set(cpit, requested)
                time.sleep(max(0.0, float(settle)))
            result = self.scale_channel(channel)
            if result["status"] != "ok":
                raise RuntimeError(f"autoscale failed: {result['status']}")
            effective_cp = self.get(cpit)
            effective_range = self.get(rnit)
            if effective_cp != requested or effective_range != result["range_index"] or result["span"] < 6:
                raise RuntimeError("autoscale result did not match effective device state")
            return vdiv_label(effective_range, effective_cp)
        except Exception as error:
            failures = []
            for restore in (lambda: self.set(cpit, original_cp),
                            lambda: self.set(rnit, original_range),
                            lambda: self.position(channel, original_y)):
                try:
                    restore()
                except Exception as restore_error:
                    failures.append(str(restore_error))
            try:
                if (self.get(cpit), self.get(rnit), self.get_position(channel)) != (original_cp, original_range, original_y):
                    failures.append("restored state did not match the original state")
            except Exception as restore_error:
                failures.append(str(restore_error))
            if failures:
                raise RuntimeError(f"autoscale failed; rollback also failed: {'; '.join(failures)}") from error
            raise

    def snapshot(self):
        """Grab everything needed to render a device-faithful screenshot: the
        on-screen traces of the enabled tracks, the per-channel measurements, and
        the key menu state. Returns a plain dict (no rendering deps)."""
        menu = {it: self.get(it) for it in
                ("CPA", "RNA", "CPB", "RNB", "TIM", "OUT", "FRQ", "SYN", "TRG",
                 "T3S", "T4S", "RUN")}
        tracks, names = {}, ["CHA", "CHB"]
        if menu["T3S"] != 0:
            names.append("TRK3")
        if menu["T4S"] != 0:
            names.append("TRK4")
        for nm in names:
            tracks[nm] = self.capture(nm)
        meas = {}
        for ch in ("A", "B"):
            try:
                meas[ch] = self.measure(ch)
            except (TimeoutError, ValueError):
                pass
        return {"tracks": tracks, "meas": meas, "menu": menu,
                "labels": {it: (VALUES[it][menu[it]] if it in VALUES
                                and 0 <= menu[it] < len(VALUES[it]) else menu[it])
                           for it in menu}}


def _resolve_value(item, v):
    names = VALUES.get(item.upper())
    if names and not str(v).lstrip("-").isdigit():
        up = [n.upper() for n in names]
        if v.upper() not in up:
            raise SystemExit(f"unknown value {v!r} for {item} (try --list)")
        return up.index(v.upper())
    return int(v)


def main():
    ap = argparse.ArgumentParser(description="DS213 scope host control (Transport A')")
    ap.add_argument("--dev"); ap.add_argument("--list", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("set");  s.add_argument("item"); s.add_argument("value")
    s = sub.add_parser("seti"); s.add_argument("idx", type=int); s.add_argument("val", type=int)
    s = sub.add_parser("get");  s.add_argument("item")
    s = sub.add_parser("capture", help="snapshot a waveform track -> CSV/stdout")
    s.add_argument("trk", nargs="?", default="CHA",
                   help="0/CHA 1/CHB 2/TRK3 3/TRK4 (default CHA)")
    s.add_argument("-o", "--out", help="write samples to this CSV file")
    sub.add_parser("capall", help="snapshot all 4 tracks in one round-trip (CAPA firmware)")
    sub.add_parser("scrn", help="probe LCD GRAM read-back (SCRN firmware): is a true screenshot possible?")
    s = sub.add_parser("devshot", help="TRUE device-screen screenshot from LCD GRAM (SROW firmware)")
    s.add_argument("-o", "--out", default="ds213_device_screen.png", help="output PNG path")
    s.add_argument("-W", "--width", type=int, default=400, help="screen width (default 400)")
    s.add_argument("-H", "--height", type=int, default=240, help="screen height (default 240)")
    s = sub.add_parser("measure", help="read a channel's auto-measurements")
    s.add_argument("ch", nargs="?", default="A", help="A/0 or B/1 (default A)")
    s = sub.add_parser("autoscale", help="put a channel's trace on-screen (for valid measurement)")
    s.add_argument("ch", nargs="?", default="A", help="A/0 or B/1 (default A)")
    s.add_argument("--coupling", default="AC", help="AC (centres trace) or DC")
    s = sub.add_parser("screenshot", help="render a device-faithful PNG of the scope view")
    s.add_argument("-o", "--out", default="ds213_screenshot.png", help="output PNG path")
    s = sub.add_parser("ypos", help="set a track's vertical position Yn[ch] (5..195)")
    s.add_argument("ch"); s.add_argument("val", type=int)
    s = sub.add_parser("trig", help="set a track's trigger level Vt[ch] (0..255)")
    s.add_argument("ch"); s.add_argument("val", type=int)
    sub.add_parser("calibrate", help="run zero-offset auto-calibration (CAL firmware); ~15 s, leave inputs open")
    s = sub.add_parser("getdiff", help="read Diff[ch][range] zero-offset coeff (GDIF firmware)")
    s.add_argument("ch", help="A/0 or B/1"); s.add_argument("range", type=int, help="0..9 (10mV..10V)")
    s = sub.add_parser("setdiff", help="set Diff[ch][range]=val 0..1023 and apply live (SDIF firmware)")
    s.add_argument("ch"); s.add_argument("range", type=int); s.add_argument("val", type=int)
    pprobe = sub.add_parser("probe", help="probe offset/noise status and controlled zero/toggle/reset")
    psub = pprobe.add_subparsers(dest="probe_action", required=True)
    s = psub.add_parser("get", help="read one channel/range probe status")
    s.add_argument("ch", help="A/0 or B/1"); s.add_argument("range", help="0..9 or a range name such as 1V")
    for action in ("on", "off", "reset"):
        s = psub.add_parser(action); s.add_argument("ch", help="A/0 or B/1")
    s = psub.add_parser("zero", help="shorted-input zero/noise sample (single-shot)")
    s.add_argument("ch", help="A/0 or B/1")
    s.add_argument("--confirm-shorted", action="store_true", required=True,
                   help="confirm the selected input is physically shorted")
    s = sub.add_parser("decode-log", help="fetch the last on-device protocol decode as text (DLOG firmware)")
    s.add_argument("-o", "--out", help="write the log to this file (default: stdout)")
    s = sub.add_parser("decode", help="run ONE headless protocol decode over USB (DDEC firmware)")
    s.add_argument("--proto", default="UART", help="UART|SPI|I2C (default UART)")
    s.add_argument("--baud", default="9600", help="9600 (default)/19200/38400/57600/115200 or AUTO (UART)")
    s.add_argument("--src", default="A", help="UART source line A|B|C|D (default A)")
    s.add_argument("-n", type=int, default=1, help="repeat N captures (default 1)")
    sub.add_parser("autoset", help="run firmware AUTO SET: auto V/div + time/div + centre + trigger (AUTO firmware)")
    sub.add_parser("zero", help="zero all traces + cursors to screen centre (ZERO firmware)")
    sub.add_parser("reboot", help="warm-reboot the app (RST; reboots into APP, not DFU)")
    sub.add_parser("dtest", help="run synthetic UART/SPI/I2C decoder self-test (DTEST 7 = all pass)")
    sub.add_parser("dfu", help="restart in DFU mode without the Pause button (back by itself in ~26 s)")
    s = sub.add_parser("backup", help="read the chip's whole 512 KB flash into a file (read only)")
    s.add_argument("file")
    s = sub.add_parser("disk-backup", help="write BACKUP.BIN (flash and settings) to the scope's USB disk")
    s.add_argument("--replace", action="store_true", help="overwrite an existing BACKUP.BIN")
    s = sub.add_parser("boot-logo", help="replace the picture the bootloader shows at power-on and in update mode")
    s.add_argument("file", nargs="?", help="a BOOT.BMP, or a 512 KB flash backup to put its picture back; "
                                           "without it: the BOOT.BMP already on the scope's disk")
    s.add_argument("--drive", help="where the scope's USB disk is mounted (found by itself)")
    sub.add_parser("restore-settings", help="put the settings back from BACKUP.BIN on the scope, then restart it")
    s = sub.add_parser("theme", help="read or set the screen colours")
    s.add_argument("name", nargs="?", choices=THEMES)
    s = sub.add_parser("layout", help="read or set the main-screen layout")
    s.add_argument("name", nargs="?", choices=LAYOUTS)
    s = sub.add_parser("view", help="read, open or close (none) an analysis view on the scope")
    s.add_argument("name", nargs="?", choices=VIEWS)
    s.add_argument("--ch", type=str.upper, choices=tuple("ABCD"))
    s.add_argument("--time", help="time/div of the view, e.g. 1mS")
    s = sub.add_parser("wave", help="report or load the generator file WAVE<n>.TXT")
    s.add_argument("number", nargs="?", type=int)
    s = sub.add_parser("gen", help="extra generator modes, on, off or fire; nothing = report what OUT carries",
                       epilog="modes: " + "; ".join(f"{m} {' '.join(p)}" for m, p in GEN_MODES.items()))
    s.add_argument("mode", nargs="?", type=str.upper, choices=("ON", "OFF", "FIRE", *GEN_MODES))
    s.add_argument("values", nargs="*", help="in the order below, or name=value")
    s.add_argument("--text", help="UART message, up to 40 bytes; \\r and \\n work")
    s.add_argument("--confirm", action="store_true", help="SERVO: yes, the motor may move")
    s = sub.add_parser("decode-screen", help="open the live decode screen on the device")
    s.add_argument("--proto", default="UART", choices=("UART", "SPI", "I2C"))
    s = sub.add_parser("decode-key", help="press a key on the open decode screen")
    s.add_argument("key", type=str.upper, choices=tuple(DECODE_KEYS))
    sub.add_parser("ping")
    a = ap.parse_args()

    if a.list:
        print("items:", ", ".join(f"{k}={v}" for k, v in ITEMS.items()))
        for it, names in VALUES.items():
            print(f"  {it}:", ", ".join(f"{i}:{n}" for i, n in enumerate(names)))
        return

    if a.cmd == "boot-logo" and a.file:
        with open(a.file, "rb") as f:
            picture = boot_picture(f.read())
        if os.name != "nt":                        # raw control refuses a mounted disk: write the file first
            a.dev = place_boot_picture(a.dev, a.drive, picture)
    try:
        sc = Scope(a.dev)
    except (OSError, ValueError) as e:
        raise SystemExit(str(e))
    print(f"# {sc.dev} bs={sc.bs} blocks={sc.amnt} cmdLBA={sc.amnt-3} rspLBA={sc.amnt-4}")
    if a.cmd == "ping":
        print(sc.ping())
    elif a.cmd == "dtest":
        try:
            result = sc.decode_selftest()
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"dtest failed: {e} (needs decoder self-test firmware)")
        print(f"DTEST {result} ({'all UART/SPI/I2C vectors pass' if result == 7 else 'one or more vectors failed'})")
    elif a.cmd == "autoset":
        print("# AUTO SET (auto V/div + time/div + centre + trigger, ~few s)...")
        try:
            print(sc.autoset())
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"autoset failed: {e}\n(needs the AUTO firmware flashed)")
    elif a.cmd == "zero":
        try:
            print(sc.zero())
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"zero failed: {e}\n(needs the ZERO firmware flashed)")
    elif a.cmd in ("theme", "layout", "wave", "decode-screen", "decode-key"):
        try:
            print(sc.theme(a.name) if a.cmd == "theme" else sc.layout(a.name) if a.cmd == "layout"
                  else sc.user_wave(a.number) if a.cmd == "wave"
                  else sc.decode_open(a.proto) if a.cmd == "decode-screen" else sc.decode_key(a.key))
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"{a.cmd} failed: {e}\n(needs revision 8 firmware)")
    elif a.cmd == "gen":
        try:
            names = GEN_MODES.get(a.mode, ())
            if len(a.values) > len(names):
                raise ValueError(f"{a.mode} takes at most {len(names)} values")
            params = dict(v.split("=", 1) if "=" in v else (n, v) for n, v in zip(names, a.values))
            text = a.text and a.text.replace("\\r", "\r").replace("\\n", "\n")
            result = sc.generator(a.mode, params, text, a.confirm)
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"gen failed: {e}")
        print(" ".join(f"{k}={v}" for k, v in result.items()))
        if a.mode in GEN_MODES:
            print(f"# {GEN_NOTICE}")
    elif a.cmd == "view":
        try:
            shown = sc.view(a.name, a.ch, a.time)
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"view failed: {e}\n(needs firmware with analysis views)")
        for key, value in {**shown, **shown.pop("values", {})}.items():
            if key != "values":
                print(f"{key}: {value}")
    elif a.cmd == "dfu":
        print(sc.enter_dfu())
        print("Start writing within 8 s: the scope restarts by itself, 17 s from now at the earliest. If a write is cut "
              "off, power off, hold Pause, power on and write again.")
    elif a.cmd == "backup":
        with open(a.file, "wb") as out:
            out.write(sc.read_flash(0x08000000, 0x80000))
        print(f"# wrote {a.file}")
    elif a.cmd == "boot-logo":
        if a.file and os.name == "nt":
            drive = a.drive or sc.dev[-2:] + os.sep
            sc.close()                             # Windows allows no new file while we hold the disk
            with open(os.path.join(drive, "BOOT.BMP"), "wb") as out:
                out.write(picture)
                out.flush()
                os.fsync(out.fileno())
            sc = Scope(a.dev)
        try:
            code = sc.boot_logo()
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"boot-logo failed: {e}")
        text = BOOT_LOGO[code] if code < len(BOOT_LOGO) else code
        if code > 1:
            raise SystemExit(f"boot-logo: {text}")
        print(f"boot-logo: {text}. It shows from the next power-on.")
    elif a.cmd in ("disk-backup", "restore-settings"):
        try:
            code = sc.backup_to_disk(a.replace) if a.cmd == "disk-backup" else sc.restore_settings()
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"{a.cmd} failed: {e}\n(needs firmware with the backup functions)")
        if code:
            raise SystemExit(f"{a.cmd}: {BACKUP_CODES[code] if code < len(BACKUP_CODES) else code}")
        print("BACKUP.BIN written. The USB disk disconnects and comes back by itself." if a.cmd == "disk-backup"
              else "Settings restored. The scope restarts now.")
        if a.cmd == "restore-settings":
            try:
                sc.reboot()
            except TimeoutError as e:
                raise SystemExit(f"restart failed: {e}\nSwitch the scope off and on to use the restored settings.")
    elif a.cmd == "reboot":
        try:
            print(sc.reboot())
        except TimeoutError as e:
            raise SystemExit(f"reboot failed: {e}")
    elif a.cmd == "calibrate":
        print("# calibrating (zero-offset, ~15 s) -- leave inputs open/grounded...")
        try:
            print(sc.calibrate())
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"calibrate failed: {e}\n(needs the CAL firmware flashed; "
                             f"older firmware answers 'ERR cmd')")
    elif a.cmd == "get":
        print(sc.get(a.item))
    elif a.cmd == "capture":
        trk = a.trk if not str(a.trk).isdigit() else int(a.trk)
        try:
            samples = sc.capture(trk)
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"capture failed: {e}\n(needs the G3b firmware flashed; "
                             f"run build.sh then DFU-flash build/DS213_GCC.hex)")
        valid = [v for v in samples if v != NODATA]
        lo, hi = (min(valid), max(valid)) if valid else (0, 0)
        print(f"# trk={trk} n={len(samples)} valid={len(valid)} min={lo} max={hi} "
              f"{'FLAT' if hi == lo else 'varies'}")
        if a.out:
            with open(a.out, "w") as f:
                f.write("i,y\n")
                for i, v in enumerate(samples):
                    f.write(f"{i},{'' if v == NODATA else v}\n")
            print(f"# wrote {a.out}")
        else:
            print(" ".join(str(v) for v in samples))
    elif a.cmd == "capall":
        try:
            allt = sc.capture_all()
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"capall failed: {e}\n(needs the CAPA firmware flashed; "
                             f"older firmware answers 'ERR cap')")
        for nm, s in allt.items():
            valid = [v for v in s if v != NODATA]
            lo, hi = (min(valid), max(valid)) if valid else (0, 0)
            print(f"{nm:5s} n={len(s)} valid={len(valid)} min={lo} max={hi} "
                  f"{'FLAT' if hi == lo else 'varies'}")
    elif a.cmd == "scrn":
        try:
            px = sc.screen_probe()
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"scrn failed: {e}\n(needs the SCRN firmware flashed)")
        uniq = set(px)
        dead = uniq <= {0x0000} or uniq <= {0xFFFF}
        print("# SCRN GRAM read-back probe (16 px, RGB565):")
        print(" ".join(f"{v:04X}" for v in px))
        print(f"# {'DEAD: LCD RD not usable -> true screenshot NOT possible; '
                'use the host reconstruction (screenshot.py).' if dead else 'LIVE: GRAM read returns varied pixels -> a true device screenshot is feasible; '
                'worth building SCRN row-streaming.'}")
    elif a.cmd == "devshot":
        import screenshot as _shot
        import sys as _sys
        def _prog(done, total):
            _sys.stderr.write(f"\r# reading device screen {done}/{total} rows"); _sys.stderr.flush()
        try:
            rows = sc.device_screen(w=a.width, h=a.height, progress=_prog)
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"\ndevshot failed: {e}\n(needs the SROW firmware flashed)")
        _sys.stderr.write("\n")
        size = _shot.save_device_png(rows, a.out)
        print(f"# wrote {a.out} {size}  (true LCD GRAM screenshot)")
    elif a.cmd == "measure":
        try:
            meas = sc.measure(a.ch)
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"measure failed: {e}\n(needs the MEAS firmware flashed; "
                             f"run build.sh then DFU-flash build/DS213_GCC.hex)")
        print(f"# channel {a.ch}")
        for k, v in meas.items():
            print(f"{k:5s} {v}")
    elif a.cmd == "autoscale":
        rng = sc.autoscale(a.ch, coupling=a.coupling)
        print(f"# CH {a.ch}: coupling {a.coupling.upper()}, range -> {rng}")
    elif a.cmd == "getdiff":
        try:
            print(sc.get_diff(a.ch, a.range))
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"getdiff failed: {e}\n(needs the GDIF firmware flashed)")
    elif a.cmd == "setdiff":
        try:
            print(sc.set_diff(a.ch, a.range, a.val))
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"setdiff failed: {e}\n(needs the SDIF firmware flashed)")
    elif a.cmd == "probe":
        try:
            if a.probe_action == "get":
                result = sc.probe_get(a.ch, a.range)
                result["range_label"] = VALUES["RNA"][result["range"]]
                result["offset_unit"] = "DAC correction ticks"
                result["noise_unit"] = "ADC counts peak-to-peak"
                print(result)
            elif a.probe_action == "zero":
                result = sc.probe_zero(a.ch, shorted_confirmed=a.confirm_shorted)
                print(f"zeroed channel {a.ch}; max noise {result['max_noise_pp_adc_counts']} ADC counts p-p")
            elif a.probe_action == "reset":
                print(sc.probe_reset(a.ch))
            else:
                print(sc.probe_toggle(a.ch, a.probe_action == "on"))
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"probe {a.probe_action} failed: {e} (needs probe-control firmware)")
    elif a.cmd == "decode-log":
        try:
            log = sc.decode_log()
        except (TimeoutError, ValueError) as e:
            raise SystemExit(f"decode-log failed: {e}\n(needs the DLOG firmware flashed; "
                             f"run the on-device decoder first, hold K3 ~0.7 s)")
        if a.out:
            with open(a.out, "w") as f:
                f.write(log if log.endswith("\n") else log + "\n")
            print(f"# wrote {a.out} ({len(log)} chars)")
        else:
            print(log)
    elif a.cmd == "decode":
        try:
            for _ in range(max(1, a.n)):
                r = sc.decode(a.proto, a.baud, a.src)
                print(f"baud={r['baud']:<6} n={len(r['bytes']):<3} {r['hex']:<32} | {r['ascii']}")
        except (TimeoutError, ValueError, KeyError) as e:
            raise SystemExit(f"decode failed: {e}\n(needs the DDEC firmware flashed; "
                             f"keep the device on the normal scope screen, not the decode modal)")
    elif a.cmd == "ypos":
        print(sc.position(a.ch, a.val))
    elif a.cmd == "trig":
        print(sc.trigger_level(a.ch, a.val))
    elif a.cmd == "screenshot":
        import screenshot as _shot
        snap = sc.snapshot()
        size = _shot.render(snap, a.out)
        print(f"# wrote {a.out} {size}  tracks={list(snap['tracks'])}  "
              f"meas={list(snap['meas'])}")
    elif a.cmd == "seti":
        print(sc.command(f"SET {a.idx} {a.val}"))
    elif a.cmd == "set":
        it = a.item.upper()
        if it not in ITEMS: raise SystemExit(f"unknown item {it!r} (try --list)")
        print(sc.set(it, _resolve_value(it, a.value)))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
