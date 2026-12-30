"""Verified, locked raw-sector access to a DS213 USB disk on Windows.

Only removable USB disks with the DS213 geometry and identity are eligible. A
read-only response-mailbox signature check runs before a command-sector write.
"""
from __future__ import annotations

import ctypes
import mmap
import os
import string
from ctypes import wintypes

BS = 4096
BLOCKS = 2048
RSP_MAGIC = b"DS213RSP"
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
FILE_FLAG_NO_BUFFERING = 0x20000000
FILE_FLAG_WRITE_THROUGH = 0x80000000
FILE_SHARE_READ = 1
FILE_SHARE_WRITE = 2
DRIVE_REMOVABLE = 2
FSCTL_LOCK_VOLUME = 0x00090018
FSCTL_UNLOCK_VOLUME = 0x0009001C
IOCTL_DISK_GET_DRIVE_GEOMETRY_EX = 0x000700A0
IOCTL_STORAGE_GET_DEVICE_NUMBER = 0x002D1080
IOCTL_STORAGE_QUERY_PROPERTY = 0x002D1400
StorageDeviceProperty = 0
PropertyStandardQuery = 0
BusTypeUsb = 7


class WindowsDiskError(OSError):
    pass


class DISK_GEOMETRY_EX(ctypes.Structure):
    _fields_ = [("Cylinders", ctypes.c_longlong), ("MediaType", wintypes.DWORD),
                ("TracksPerCylinder", wintypes.DWORD), ("SectorsPerTrack", wintypes.DWORD),
                ("BytesPerSector", wintypes.DWORD), ("DiskSize", ctypes.c_longlong)]


class STORAGE_DEVICE_NUMBER(ctypes.Structure):
    _fields_ = [("DeviceType", wintypes.DWORD), ("DeviceNumber", wintypes.DWORD),
                ("PartitionNumber", wintypes.DWORD)]


class STORAGE_PROPERTY_QUERY(ctypes.Structure):
    _fields_ = [("PropertyId", wintypes.DWORD), ("QueryType", wintypes.DWORD),
                ("AdditionalParameters", ctypes.c_ubyte * 1)]


def _kernel():
    global _KERNEL
    if os.name != "nt":
        raise WindowsDiskError("Windows raw disk support is only available on Windows")
    if _KERNEL is None:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype = wintypes.HANDLE
        k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                                  wintypes.HANDLE]
        k.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID,
                                      wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                      ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.SetFilePointerEx.argtypes = [wintypes.HANDLE, ctypes.c_longlong,
                                       ctypes.POINTER(ctypes.c_longlong), wintypes.DWORD]
        k.ReadFile.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                               ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
        k.WriteFile.argtypes = [wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD,
                                ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
        k.FlushFileBuffers.argtypes = [wintypes.HANDLE]
        k.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
        _KERNEL = k
    return _KERNEL


_KERNEL = None


def _call(ok, name):
    if not ok:
        code = ctypes.get_last_error()
        raise WindowsDiskError(code, f"{name}: {ctypes.FormatError(code).strip()}")


def _open(path, writable=False):
    k = _kernel()
    k.CreateFileW.restype = wintypes.HANDLE
    access = GENERIC_READ | (GENERIC_WRITE if writable else 0)
    h = k.CreateFileW(path, access, FILE_SHARE_READ | FILE_SHARE_WRITE, None,
                      OPEN_EXISTING, FILE_FLAG_NO_BUFFERING | FILE_FLAG_WRITE_THROUGH, None)
    _call(h not in (0, wintypes.HANDLE(-1).value), "CreateFile")
    return h


def _ioctl(handle, code, out_size):
    k = _kernel()
    out = ctypes.create_string_buffer(out_size)
    got = wintypes.DWORD()
    _call(k.DeviceIoControl(handle, code, None, 0, out, out_size,
                            ctypes.byref(got), None), "DeviceIoControl")
    return out.raw[:got.value]


def _storage_identity(handle):
    query = STORAGE_PROPERTY_QUERY(StorageDeviceProperty, PropertyStandardQuery, (ctypes.c_ubyte * 1)(0))
    out = ctypes.create_string_buffer(4096)
    got = wintypes.DWORD()
    k = _kernel()
    _call(k.DeviceIoControl(handle, IOCTL_STORAGE_QUERY_PROPERTY,
                            ctypes.byref(query), ctypes.sizeof(query), out, len(out),
                            ctypes.byref(got), None), "storage identity query")
    raw = out.raw[:got.value]
    if len(raw) < 36:
        raise WindowsDiskError("short storage identity descriptor")
    bus = int.from_bytes(raw[28:32], "little")
    vendor_off = int.from_bytes(raw[12:16], "little")
    product_off = int.from_bytes(raw[16:20], "little")
    def field(offset):
        if not offset or offset >= len(raw):
            return ""
        return raw[offset:].split(b"\0", 1)[0].decode("ascii", "replace").strip()
    number_raw = _ioctl(handle, IOCTL_STORAGE_GET_DEVICE_NUMBER,
                        ctypes.sizeof(STORAGE_DEVICE_NUMBER))
    number = STORAGE_DEVICE_NUMBER.from_buffer_copy(number_raw[:ctypes.sizeof(STORAGE_DEVICE_NUMBER)])
    return bus, field(vendor_off), field(product_off), number.DeviceNumber


def _drive_letters():
    bits = _kernel().GetLogicalDrives()
    k = _kernel()
    return [f"{letter}:" for i, letter in enumerate(string.ascii_uppercase)
            if bits & (1 << i) and k.GetDriveTypeW(f"{letter}:\\") == DRIVE_REMOVABLE]


def _verified(handle):
    geom_raw = _ioctl(handle, IOCTL_DISK_GET_DRIVE_GEOMETRY_EX, 128)
    geom = DISK_GEOMETRY_EX.from_buffer_copy(geom_raw[:ctypes.sizeof(DISK_GEOMETRY_EX)])
    if geom.BytesPerSector != BS or geom.DiskSize != BS * BLOCKS:
        return False
    bus, vendor, model, _number = _storage_identity(handle)
    if (bus != BusTypeUsb or vendor.strip() != "MiniWare" or
            model.strip().lower().replace("_", " ") != "8mb disk"):
        return False
    return True


def find_candidates():
    """Return candidate volume paths; callers still verify the response mailbox."""
    hits = []
    for letter in _drive_letters():
        path = "\\\\.\\" + letter
        try:
            h = _open(path)
            try:
                if _verified(h):
                    hits.append(path)
            finally:
                _kernel().CloseHandle(h)
        except OSError:
            continue
    return hits


class WindowsDisk:
    """Exclusive locked volume with aligned, exact-size sector transfers."""

    def __init__(self, path):
        self.path = path if path.startswith("\\\\.\\") else "\\\\.\\" + path
        self.handle = _open(self.path, writable=True)
        self.locked = False
        self.buf = mmap.mmap(-1, 65536)
        try:
            if not _verified(self.handle):
                raise WindowsDiskError("refusing disk: wrong USB identity or geometry")
            k = _kernel()
            _call(k.DeviceIoControl(self.handle, FSCTL_LOCK_VOLUME, None, 0,
                                    None, 0, ctypes.byref(wintypes.DWORD()), None),
                  "lock volume")
            self.locked = True
            self.bs, self.amnt = BS, BLOCKS
            _bus, _vendor, _model, self.device_number = _storage_identity(self.handle)
            if self.read_sector((BLOCKS - 4) * BS)[:8] != RSP_MAGIC:
                raise WindowsDiskError("refusing disk: DS213 response mailbox signature missing")
        except Exception:
            self.close()
            raise

    def read_sector(self, offset):
        if offset % BS:
            raise WindowsDiskError("unaligned read offset")
        k = _kernel()
        ov = ctypes.c_longlong(offset)
        # SetFilePointerEx is used on the raw volume handle; the allocation and
        # requested transfer lengths satisfy FILE_FLAG_NO_BUFFERING alignment.
        _call(k.SetFilePointerEx(self.handle, ov, None, 0), "seek")
        got = wintypes.DWORD()
        view = (ctypes.c_ubyte * BS).from_buffer(self.buf)
        _call(k.ReadFile(self.handle, view, BS, ctypes.byref(got), None), "read sector")
        if got.value != BS:
            raise WindowsDiskError(f"short sector read: {got.value}/{BS}")
        return bytes(self.buf[:BS])

    def write_sector(self, offset, data):
        if offset % BS or len(data) != BS:
            raise WindowsDiskError("unaligned or short sector write")
        self.buf[:BS] = data
        k = _kernel()
        _call(k.SetFilePointerEx(self.handle, ctypes.c_longlong(offset), None, 0), "seek")
        wrote = wintypes.DWORD()
        view = (ctypes.c_ubyte * BS).from_buffer(self.buf)
        _call(k.WriteFile(self.handle, view, BS, ctypes.byref(wrote), None), "write sector")
        if wrote.value != BS:
            raise WindowsDiskError(f"short sector write: {wrote.value}/{BS}")
        _call(k.FlushFileBuffers(self.handle), "flush sector write")

    def close(self):
        if getattr(self, "handle", None):
            if getattr(self, "locked", False):
                try:
                    _kernel().DeviceIoControl(self.handle, FSCTL_UNLOCK_VOLUME, None, 0,
                                              None, 0, ctypes.byref(wintypes.DWORD()), None)
                except OSError:
                    pass
                self.locked = False
            _kernel().CloseHandle(self.handle)
            self.handle = None
        if getattr(self, "buf", None):
            try:
                self.buf.close()
            except BufferError:
                pass
            self.buf = None


FSCTL_DISMOUNT_VOLUME = 0x00090020
FSCTL_ALLOW_EXTENDED_DASD_IO = 0x00090083


def _control(handle, code):
    return bool(_kernel().DeviceIoControl(handle, code, None, 0, None, 0,
                                          ctypes.byref(wintypes.DWORD()), None))


def _whole(path, data=None, sectors=BLOCKS):
    """Read the scope's disk, or write the first sectors of it. Identity is checked first;
    unlike WindowsDisk this does not need our firmware, so a factory scope works too."""
    handle = _open(path, writable=data is not None)
    buf = mmap.mmap(-1, BS)
    out = []
    try:
        if not _verified(handle):
            raise WindowsDiskError("refusing disk: wrong USB identity or geometry")
        if data is not None:
            for code, name in ((FSCTL_LOCK_VOLUME, "lock volume"), (FSCTL_DISMOUNT_VOLUME, "dismount volume")):
                _call(_control(handle, code), name)
        _control(handle, FSCTL_ALLOW_EXTENDED_DASD_IO)
        k = _kernel()
        view = (ctypes.c_ubyte * BS).from_buffer(buf)
        done = wintypes.DWORD()
        _call(k.SetFilePointerEx(handle, ctypes.c_longlong(0), None, 0), "seek")
        for n in range(sectors):
            if sectors == BLOCKS and n % 256 == 0:
                print(f"  {'read' if data is None else 'written'} {n * 100 // BLOCKS}%", flush=True)
            if data is None:
                _call(k.ReadFile(handle, view, BS, ctypes.byref(done), None), "read sector")
                out.append(bytes(buf[:BS]))
            else:
                buf[:BS] = data[n * BS:(n + 1) * BS]
                _call(k.WriteFile(handle, view, BS, ctypes.byref(done), None), "write sector")
            if done.value != BS:
                raise WindowsDiskError(f"short transfer at sector {n}")
        if data is not None:
            _call(k.FlushFileBuffers(handle), "flush")
        del view
        return b"".join(out)
    finally:
        _kernel().CloseHandle(handle)
        try:
            buf.close()
        except BufferError:
            pass


def read_image(path):
    return _whole(path)


def write_image(path, data, sectors):
    if len(data) != BS * BLOCKS:
        raise WindowsDiskError("disk image has the wrong size")
    _whole(path, data, sectors)
