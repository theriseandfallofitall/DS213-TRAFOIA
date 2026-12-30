#!/usr/bin/env python3
"""Windows direct writer for Miniware DFU FAT volumes.

This mirrors tools/dfuload/dfuload.cpp for cases where Windows file copying
renames a valid HEX to .ERR.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import struct
import sys
from pathlib import Path


GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
SECTOR_SIZE = 512
FSCTL_LOCK_VOLUME = 0x00090018
FSCTL_DISMOUNT_VOLUME = 0x00090020
FSCTL_ALLOW_EXTENDED_DASD_IO = 0x00090083

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

kernel32.CreateFileW.argtypes = [
    ctypes.c_wchar_p,
    ctypes.c_uint32,
    ctypes.c_uint32,
    ctypes.c_void_p,
    ctypes.c_uint32,
    ctypes.c_uint32,
    ctypes.c_void_p,
]
kernel32.CreateFileW.restype = ctypes.c_void_p
kernel32.ReadFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p]
kernel32.ReadFile.restype = ctypes.c_int
kernel32.WriteFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p]
kernel32.WriteFile.restype = ctypes.c_int
kernel32.SetFilePointerEx.argtypes = [ctypes.c_void_p, ctypes.c_int64, ctypes.POINTER(ctypes.c_int64), ctypes.c_uint32]
kernel32.SetFilePointerEx.restype = ctypes.c_int
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.restype = ctypes.c_int
kernel32.DeviceIoControl.argtypes = [
    ctypes.c_void_p,
    ctypes.c_uint32,
    ctypes.c_void_p,
    ctypes.c_uint32,
    ctypes.c_void_p,
    ctypes.c_uint32,
    ctypes.POINTER(ctypes.c_uint32),
    ctypes.c_void_p,
]
kernel32.DeviceIoControl.restype = ctypes.c_int


def winerr(message: str) -> OSError:
    return ctypes.WinError(ctypes.get_last_error(), message)


class RawVolume:
    def __init__(self, drive: str):
        drive = drive.rstrip("\\/")
        if len(drive) == 1:
            drive = drive + ":"
        if not drive.startswith("\\\\.\\"):
            drive = "\\\\.\\" + drive
        self.path = drive
        self.handle = kernel32.CreateFileW(
            self.path,
            GENERIC_READ | GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            0,
            None,
        )
        if self.handle == INVALID_HANDLE_VALUE:
            raise winerr(f"Unable to open {self.path}")

    def close(self) -> None:
        if self.handle and self.handle != INVALID_HANDLE_VALUE:
            kernel32.CloseHandle(self.handle)
            self.handle = None

    def ioctl(self, code: int) -> bool:
        done = ctypes.c_uint32()
        return bool(kernel32.DeviceIoControl(self.handle, code, None, 0, None, 0, ctypes.byref(done), None))

    def prepare_for_raw_write(self) -> None:
        for code, name in (
            (FSCTL_LOCK_VOLUME, "lock"),
            (FSCTL_DISMOUNT_VOLUME, "dismount"),
            (FSCTL_ALLOW_EXTENDED_DASD_IO, "extended DASD I/O"),
        ):
            if not self.ioctl(code):
                raise winerr(f"Unable to {name} {self.path}")

    def seek(self, offset: int) -> None:
        new_pos = ctypes.c_int64()
        if not kernel32.SetFilePointerEx(self.handle, offset, ctypes.byref(new_pos), 0):
            raise winerr(f"Seek failed at {offset:#x}")

    def read_aligned(self, offset: int, length: int) -> bytes:
        self.seek(offset)
        buf = ctypes.create_string_buffer(length)
        done = ctypes.c_uint32()
        if not kernel32.ReadFile(self.handle, buf, length, ctypes.byref(done), None):
            raise winerr(f"Read failed at {offset:#x}")
        if done.value != length:
            raise OSError(f"Short read at {offset:#x}: {done.value} of {length}")
        return buf.raw[: done.value]

    def write_aligned(self, offset: int, data: bytes) -> None:
        self.seek(offset)
        buf = ctypes.create_string_buffer(data)
        done = ctypes.c_uint32()
        if not kernel32.WriteFile(self.handle, buf, len(data), ctypes.byref(done), None):
            raise winerr(f"Write failed at {offset:#x}")
        if done.value != len(data):
            raise OSError(f"Short write at {offset:#x}: {done.value} of {len(data)}")

    def read(self, offset: int, length: int) -> bytes:
        aligned_start = offset - (offset % SECTOR_SIZE)
        aligned_end = ((offset + length + SECTOR_SIZE - 1) // SECTOR_SIZE) * SECTOR_SIZE
        raw = self.read_aligned(aligned_start, aligned_end - aligned_start)
        begin = offset - aligned_start
        return raw[begin : begin + length]

    def write(self, offset: int, data: bytes) -> None:
        aligned_start = offset - (offset % SECTOR_SIZE)
        aligned_end = ((offset + len(data) + SECTOR_SIZE - 1) // SECTOR_SIZE) * SECTOR_SIZE
        raw = bytearray(self.read_aligned(aligned_start, aligned_end - aligned_start))
        begin = offset - aligned_start
        raw[begin : begin + len(data)] = data
        self.write_aligned(aligned_start, bytes(raw))

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()


def get_u16(data: bytes, offset: int) -> int:
    return data[offset] | (data[offset + 1] << 8)


def root_dir_offset(boot: bytes) -> int:
    bytes_per_sector = get_u16(boot, 11)
    sectors_per_cluster = boot[13]
    reserved = get_u16(boot, 14)
    fats = boot[16]
    root_entries = get_u16(boot, 17)
    total_sectors = get_u16(boot, 19)
    fat_sectors = get_u16(boot, 22)
    if bytes_per_sector != 512 or sectors_per_cluster != 1 or total_sectors not in (1024, 4096):
        raise RuntimeError(
            "Incompatible DFU volume: "
            f"bytes/sector={bytes_per_sector}, sectors/cluster={sectors_per_cluster}, sectors={total_sectors}"
        )
    if root_entries <= 0 or fat_sectors <= 0 or fats <= 0 or reserved <= 0:
        raise RuntimeError("Invalid FAT boot sector")
    root = bytes_per_sector * (reserved + fats * fat_sectors)
    root_size = ((root_entries * 32 + bytes_per_sector - 1) // bytes_per_sector) * bytes_per_sector
    if root + root_size > total_sectors * bytes_per_sector:
        raise RuntimeError("Root directory extends beyond the DFU volume")
    return root


def find_empty_dirent(volume: RawVolume, start: int, root_entries: int) -> int:
    for index in range(root_entries):
        offset = start + index * 32
        entry = volume.read(offset, 32)
        if entry[0] in (0x00, 0xE5):
            return offset
    raise RuntimeError("No empty root directory entry found")


def prepare_dirent() -> bytes:
    entry = bytearray(32)
    entry[0:8] = b"A       "
    entry[8:11] = b"HEX"
    entry[11] = 0x20
    entry[26:28] = struct.pack("<H", 1)
    entry[28:32] = struct.pack("<I", 0)
    return bytes(entry)


def validate_hex(data: bytes) -> None:
    if not data:
        raise RuntimeError("Empty HEX payload")
    upper = 0
    eof = False
    data_bytes = 0
    for lineno, raw in enumerate(data.splitlines(), 1):
        if not raw:
            continue
        try:
            line = raw.decode("ascii")
            if not line.startswith(":") or (len(line) - 1) % 2:
                raise ValueError
            record = bytes.fromhex(line[1:])
        except Exception as exc:
            raise RuntimeError(f"Invalid Intel HEX record on line {lineno}") from exc
        if len(record) < 5 or len(record) != record[0] + 5 or (sum(record) & 0xff):
            raise RuntimeError(f"Bad Intel HEX length/checksum on line {lineno}")
        count, address, kind = record[0], (record[1] << 8) | record[2], record[3]
        body = record[4:4 + count]
        if kind == 0:
            if eof:
                raise RuntimeError("Data record after Intel HEX EOF")
            if address + count > 0x10000:
                raise RuntimeError(f"Intel HEX data record crosses a 64 KiB boundary on line {lineno}")
            data_bytes += count
            start, end = upper + address, upper + address + count
            if count and (start < 0x08008000 or end > 0x08040000):
                raise RuntimeError(f"HEX data outside DS213 APP region on line {lineno}")
        elif kind == 1:
            if count != 0 or address != 0:
                raise RuntimeError(f"Invalid Intel HEX EOF on line {lineno}")
            eof = True
        elif kind == 2:
            if count != 2 or address != 0:
                raise RuntimeError(f"Invalid extended segment record on line {lineno}")
            upper = int.from_bytes(body, "big") << 4
        elif kind == 4:
            if count != 2 or address != 0:
                raise RuntimeError(f"Invalid extended linear record on line {lineno}")
            upper = int.from_bytes(body, "big") << 16
        elif kind in (3, 5):
            if count != 4:
                raise RuntimeError(f"Invalid start-address record on line {lineno}")
        else:
            raise RuntimeError(f"Unsupported Intel HEX record type {kind} on line {lineno}")
    if not eof:
        raise RuntimeError("Intel HEX payload has no EOF record")
    if data_bytes == 0:
        raise RuntimeError("Intel HEX payload has no application data")


def write_dfu(drive: str, source: Path) -> None:
    data = source.read_bytes()
    if not data:
        raise RuntimeError("Refusing an empty firmware payload")
    validate_hex(data)
    with RawVolume(drive) as volume:
        volume.prepare_for_raw_write()
        boot = volume.read(0, 512)
        print(f"Opened {volume.path}")
        print(f"OEM: {boot[3:11].decode('ascii', errors='replace')}")
        root = root_dir_offset(boot)
        root_entries = get_u16(boot, 17)
        total_sectors = get_u16(boot, 19)
        if 0xF000 + len(data) > total_sectors * SECTOR_SIZE:
            raise RuntimeError("HEX payload exceeds the DFU volume")
        first_entry = volume.read(root, 32)
        if not (first_entry[0:5] in (b"DFU V", b"DFU_V")):
            label = first_entry[0:11].decode("ascii", errors="replace")
            raise RuntimeError(f"Unsupported volume label entry: {label!r}")
        dirent = find_empty_dirent(volume, root, root_entries)
        print(f"Writing {len(data)} bytes at 0xf000")
        volume.write(0xF000, data)
        print(f"Writing A.HEX direntry at {dirent:#x}")
        volume.write(dirent, prepare_dirent())
        print("Done. Power-cycle the device if it does not reconnect automatically.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("drive", help="drive letter, e.g. G:")
    parser.add_argument("hexfile", type=Path)
    args = parser.parse_args()
    try:
        write_dfu(args.drive, args.hexfile)
        return 0
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
