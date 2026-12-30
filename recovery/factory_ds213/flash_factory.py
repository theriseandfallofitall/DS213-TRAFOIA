#!/usr/bin/env python3
"""
DS213 factory firmware flasher (DFU, no SWD).

Writes the 3-file DS213_ECHO / official set to the Minidso DFU volume using RAW sector
writes - the same mechanism as recovery/dfu_write_windows.py, but generalised to any
extension (.ADR/.BIN/.HEX) and run as the full sequence. Plain Windows file copy corrupts
these and the bootloader renames them .ERR; raw write places the data exactly where the
bootloader reads it (offset 0xF000) with a clean directory entry.

The bootloader identifies each file by its 3-char EXTENSION and remounts the DFU disk after
each one (drive letter may change), so this auto-detects the DFU volume before every step.

Sequence (per DS213_ECHO README):
  1. FPGA_CFG.ADR   -> sets FPGA flash address
  2. STMU_213_018.bin -> STMU/system firmware
  3. DS213_ECHO_*.hex -> APP

Usage (device already in DFU: power off, hold Pause, power on):
  python recovery/factory_ds213/flash_factory.py
  python recovery/factory_ds213/flash_factory.py --drive G:   # force a drive
  python recovery/factory_ds213/flash_factory.py --only hex   # write just one stage

Only the DFU APP/FPGA/STMU regions are touched; the DFU bootloader (0x08000000) is not, so
this is reversible (re-flash any APP .hex, e.g. DS213-TRAFOIA/build/DS213_GCC.hex).
"""
from __future__ import annotations
import argparse, ctypes, string, struct, sys, time
from pathlib import Path

SECTOR = 512
DATA_OFFSET = 0xF000
GENERIC_RW = 0x80000000 | 0x40000000
SHARE_RW = 0x00000001 | 0x00000002
OPEN_EXISTING = 3
INVALID = ctypes.c_void_p(-1).value
FSCTL_LOCK = 0x00090018
FSCTL_DISMOUNT = 0x00090020
FSCTL_EXT_DASD = 0x00090083
DRIVE_REMOVABLE = 2

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                            ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
k32.CreateFileW.restype = ctypes.c_void_p
for fn, res in (("ReadFile", ctypes.c_int), ("WriteFile", ctypes.c_int),
                ("CloseHandle", ctypes.c_int), ("DeviceIoControl", ctypes.c_int),
                ("SetFilePointerEx", ctypes.c_int), ("GetDriveTypeW", ctypes.c_uint)):
    getattr(k32, fn).restype = res
k32.SetFilePointerEx.argtypes = [ctypes.c_void_p, ctypes.c_int64, ctypes.POINTER(ctypes.c_int64), ctypes.c_uint32]
k32.ReadFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p]
k32.WriteFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p]
k32.CloseHandle.argtypes = [ctypes.c_void_p]
k32.DeviceIoControl.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p]
k32.GetDriveTypeW.argtypes = [ctypes.c_wchar_p]


def werr(msg): return ctypes.WinError(ctypes.get_last_error(), msg)


class RawVolume:
    def __init__(self, drive):
        d = drive.rstrip("\\/")
        if len(d) == 1: d += ":"
        self.letter = d
        self.path = "\\\\.\\" + d
        self.handle = k32.CreateFileW(self.path, GENERIC_RW, SHARE_RW, None, OPEN_EXISTING, 0, None)
        if self.handle == INVALID:
            raise werr(f"open {self.path}")

    def close(self):
        if self.handle and self.handle != INVALID:
            k32.CloseHandle(self.handle); self.handle = None

    def _ioctl(self, code):
        done = ctypes.c_uint32()
        return bool(k32.DeviceIoControl(self.handle, code, None, 0, None, 0, ctypes.byref(done), None))

    def prepare(self):
        for code, label in ((FSCTL_LOCK, "lock volume"), (FSCTL_DISMOUNT, "dismount volume"),
                            (FSCTL_EXT_DASD, "allow extended DASD I/O")):
            if not self._ioctl(code):
                raise werr(label)

    def _seek(self, off):
        np = ctypes.c_int64()
        if not k32.SetFilePointerEx(self.handle, off, ctypes.byref(np), 0):
            raise werr(f"seek {off:#x}")

    def _read(self, off, length):
        self._seek(off); buf = ctypes.create_string_buffer(length); done = ctypes.c_uint32()
        if not k32.ReadFile(self.handle, buf, length, ctypes.byref(done), None):
            raise werr(f"read {off:#x}")
        if done.value != length:
            raise OSError(f"short read at {off:#x}: {done.value}/{length}")
        return buf.raw[:done.value]

    def _write(self, off, data):
        self._seek(off); buf = ctypes.create_string_buffer(data); done = ctypes.c_uint32()
        if not k32.WriteFile(self.handle, buf, len(data), ctypes.byref(done), None):
            raise werr(f"write {off:#x}")
        if done.value != len(data):
            raise OSError(f"short write {done.value}/{len(data)}")

    def read(self, off, length):
        a0 = off - (off % SECTOR)
        a1 = ((off + length + SECTOR - 1) // SECTOR) * SECTOR
        raw = self._read(a0, a1 - a0); b = off - a0
        return raw[b:b + length]

    def write(self, off, data):
        a0 = off - (off % SECTOR)
        a1 = ((off + len(data) + SECTOR - 1) // SECTOR) * SECTOR
        raw = bytearray(self._read(a0, a1 - a0)); b = off - a0
        raw[b:b + len(data)] = data
        self._write(a0, bytes(raw))

    def __enter__(self): return self
    def __exit__(self, *a): self.close()


def u16(d, o): return d[o] | (d[o + 1] << 8)


def volume_geometry(boot):
    if len(boot) != SECTOR:
        raise RuntimeError("short DFU boot sector")
    bps = u16(boot, 11); spc = boot[13]; reserved = u16(boot, 14)
    fats = boot[16]; roots = u16(boot, 17); total = u16(boot, 19); fatsec = u16(boot, 22)
    if bps != SECTOR or spc != 1 or total not in (1024, 4096):
        raise RuntimeError(f"not a DFU volume (bps={bps} spc={spc} sectors={total})")
    if reserved < 1 or fats < 1 or roots < 1 or fatsec < 1:
        raise RuntimeError("invalid DFU FAT geometry")
    root = bps * (reserved + fats * fatsec)
    root_size = ((roots * 32 + bps - 1) // bps) * bps
    volume_size = total * bps
    if root + root_size > volume_size:
        raise RuntimeError("DFU root directory extends beyond the volume")
    return {"sector_size": bps, "sectors": total, "root": root, "root_entries": roots,
            "root_size": root_size, "volume_size": volume_size}


def root_dir_offset(boot):
    return volume_geometry(boot)["root"]


def validate_hex(data: bytes) -> None:
    """Validate Intel HEX checksums and restrict every data byte to the DS213 APP range."""
    if not data:
        raise RuntimeError("empty HEX payload")
    upper = 0
    eof = False
    data_bytes = 0
    for lineno, raw in enumerate(data.splitlines(), 1):
        if not raw:
            continue
        try:
            line = raw.decode("ascii")
            if not line.startswith(":") or (len(line) - 1) % 2:
                raise ValueError("bad record framing")
            rec = bytes.fromhex(line[1:])
        except Exception as exc:
            raise RuntimeError(f"invalid Intel HEX record on line {lineno}") from exc
        if len(rec) < 5 or len(rec) != rec[0] + 5 or (sum(rec) & 0xff):
            raise RuntimeError(f"bad Intel HEX length/checksum on line {lineno}")
        count, addr, kind = rec[0], (rec[1] << 8) | rec[2], rec[3]
        body = rec[4:4 + count]
        if kind == 0:
            if eof:
                raise RuntimeError("data record after Intel HEX EOF")
            if addr + count > 0x10000:
                raise RuntimeError(f"Intel HEX data record crosses a 64 KiB boundary on line {lineno}")
            data_bytes += count
            start = upper + addr
            end = start + count
            if count and (start < 0x08008000 or end > 0x08040000):
                raise RuntimeError(f"HEX data outside DS213 APP region on line {lineno}: {start:#x}-{end:#x}")
        elif kind == 1:
            if count != 0 or addr != 0:
                raise RuntimeError(f"invalid Intel HEX EOF on line {lineno}")
            eof = True
        elif kind == 2:
            if count != 2 or addr != 0:
                raise RuntimeError(f"invalid extended segment record on line {lineno}")
            upper = int.from_bytes(body, "big") << 4
        elif kind == 4:
            if count != 2 or addr != 0:
                raise RuntimeError(f"invalid extended linear record on line {lineno}")
            upper = int.from_bytes(body, "big") << 16
        elif kind in (3, 5):
            if count != 4:
                raise RuntimeError(f"invalid start-address record on line {lineno}")
        else:
            raise RuntimeError(f"unsupported Intel HEX record type {kind} on line {lineno}")
    if not eof:
        raise RuntimeError("Intel HEX payload has no EOF record")
    if data_bytes == 0:
        raise RuntimeError("Intel HEX payload has no application data")



def is_dfu_volume(letter):
    """True if drive <letter> is the Minidso DFU FAT volume."""
    try:
        if k32.GetDriveTypeW(letter + "\\") != DRIVE_REMOVABLE:
            return False
        with RawVolume(letter) as v:
            boot = v.read(0, 512)
            root = root_dir_offset(boot)
            first = v.read(root, 11)
            return first[0:5] in (b"DFU V", b"DFU_V")
    except Exception:
        return False


def find_dfu_drive(timeout=60):
    """Poll all removable drives until the DFU volume appears."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        for c in string.ascii_uppercase:
            if is_dfu_volume(c + ":"):
                return c + ":"
        time.sleep(0.5)
    return None


def dirent(ext: str, size: int) -> bytes:
    e = bytearray(32)
    e[0:8] = b"A       "
    e[8:11] = ext.upper().ljust(3)[:3].encode("ascii")
    e[11] = 0x20
    e[26:28] = struct.pack("<H", 1)      # start cluster (bootloader reads data at 0xF000)
    e[28:32] = struct.pack("<I", size)
    return bytes(e)


def find_empty_dirent(v: "RawVolume", root: int, root_entries: int) -> int:
    """First free entry inside the boot-sector-declared root directory."""
    for index in range(root_entries):
        off = root + index * 32
        if v.read(off, 1)[0] in (0x00, 0xE5):
            return off
    raise RuntimeError("no empty root dir entry")


def write_one(drive: str, source: Path):
    data = source.read_bytes()
    ext = source.suffix.lstrip(".").upper()
    # HEX self-terminates; the proven dfuload path uses dir-entry size 0. Binary needs real size.
    size = 0 if ext == "HEX" else len(data)
    with RawVolume(drive) as v:
        v.prepare()
        boot = v.read(0, 512)
        geom = volume_geometry(boot)
        root = geom["root"]
        if v.read(root, 11)[0:5] not in (b"DFU V", b"DFU_V"):
            raise RuntimeError("root label is not DFU_V*")
        if not data:
            raise RuntimeError("refusing an empty firmware payload")
        if DATA_OFFSET + len(data) > geom["volume_size"]:
            raise RuntimeError("file too large for DFU volume")
        if ext == "HEX":
            validate_hex(data)
        slot = find_empty_dirent(v, root, geom["root_entries"])
        v.write(DATA_OFFSET, data)
        v.write(slot, dirent(ext, size))
    print(f"  wrote {source.name} ({len(data)} B) as A.{ext} @0x{DATA_OFFSET:x}, dirent@0x{slot:x}")


STAGES = [
    ("adr", "FPGA_CFG.ADR"),
    ("bin", "STMU_213_018.bin"),
    ("hex", "DS213_ECHO_v20.11.26.hex"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--drive", help="DFU drive letter e.g. G: (default: auto-detect)")
    ap.add_argument("--only", choices=[s[0] for s in STAGES], help="write only this stage")
    ap.add_argument("--dir", default=str(Path(__file__).parent), help="folder with firmware files")
    args = ap.parse_args()
    fwdir = Path(args.dir)

    stages = [s for s in STAGES if (args.only is None or s[0] == args.only)]
    # Validate every requested payload before detecting or writing any device.
    # In particular the optional upstream HEX must not be discovered missing
    # only after the ADR/BIN stages have already changed the instrument.
    sources = {}
    for ext, _name in stages:
        # locate the source file by extension (so v-number changes don't break it)
        candidates = sorted(p for p in fwdir.iterdir() if p.is_file() and p.suffix.lower() == "." + ext)
        if ext == "adr":
            candidates = [fwdir / "FPGA_CFG.ADR"] if (fwdir / "FPGA_CFG.ADR").is_file() else []
        if len(candidates) > 1:
            print(f"duplicate {ext} payloads in {fwdir}; select one explicitly", file=sys.stderr); return 2
        src = candidates[0] if candidates else None
        if not src or not src.exists():
            print(f"missing {ext} file in {fwdir}; see recovery/factory_ds213/README.md", file=sys.stderr); return 2
        try:
            payload = src.read_bytes()
            if not payload:
                raise RuntimeError("empty payload")
            if ext == "hex":
                validate_hex(payload)
        except Exception as exc:
            print(f"invalid {ext} payload {src}: {exc}", file=sys.stderr); return 2
        sources[ext] = src

    for ext, _name in stages:
        src = sources[ext]
        print(f"[{ext.upper()}] {src.name}")
        drive = args.drive or find_dfu_drive()
        if not drive:
            print("  DFU volume not found. Put the device in DFU (off, hold Pause, on).", file=sys.stderr)
            return 1
        print(f"  DFU drive: {drive}")
        try:
            write_one(drive, src)
        except Exception as exc:
            print(f"  ERROR: {exc}", file=sys.stderr); return 1

        if len(stages) > 1 and (ext, _name) != STAGES[-1]:
            print("  waiting for DFU disk to flash + remount...")
            time.sleep(3)
            drive2 = find_dfu_drive(timeout=40)
            if not drive2:
                print("  DFU disk did not remount - re-enter DFU and re-run with --only for the next stage.", file=sys.stderr)
                return 1
            args.drive = None  # re-detect each loop (letter may change)
    print("DONE. Power-cycle the DS213 (no button) to boot the new firmware.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
