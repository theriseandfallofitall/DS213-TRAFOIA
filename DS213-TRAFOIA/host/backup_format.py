"""The DS213 backup formats, on the PC side. No hardware; the firmware side is
Program/APP/BackupFmt.c, and tools/checks/test_backup.py compares the two.

BACKUP.BIN = 512 KB flash image + 4096-byte settings sector + 4096-byte trailer.
"""
import struct
import zlib

FLASH = 0x08000000
FLASH_SIZE = 0x80000
APP = 0x08008000
APP_END = 0x08040000
SECTOR = 4096
BLOCKS = 2048                          # the scope's 8 MB USB disk
DISK_SIZE = SECTOR * BLOCKS
SETTINGS_LBA = 2042                    # the settings sector; the disk refuses writes from here on
FILE_SIZE = FLASH_SIZE + 2 * SECTOR
BOOT_SIZE = 0x8000
LICENCE_AT = 0xFC                      # one word inside the bootloader, different on every scope
BOOT_CRC = 0x200F3E41                  # bootloader V3.73C with that word taken as zero
PARAM_VER = 0x10
MAGIC = b"DS213BAK"


def boot_crc(flash):
    boot = bytearray(flash[:BOOT_SIZE])
    boot[LICENCE_AT:LICENCE_AT + 4] = bytes(4)
    return zlib.crc32(boot)


def licence(flash):
    """The licence word, or None when the image does not hold one."""
    if len(flash) < LICENCE_AT + 4:
        return None
    value = struct.unpack_from("<I", flash, LICENCE_AT)[0]
    return None if value in (0, 0xFFFFFFFF) else value


def settings_ok(sector):
    return len(sector) == SECTOR and sector[0] == PARAM_VER and sum(sector[:512]) & 0xFF == 0


def make(flash, settings, firmware=8):
    """The bytes of a BACKUP.BIN."""
    if len(flash) != FLASH_SIZE or len(settings) != SECTOR:
        raise ValueError("flash image or settings sector has the wrong size")
    head = MAGIC + struct.pack("<6I", 1, firmware, FLASH_SIZE, SECTOR,
                               zlib.crc32(flash), zlib.crc32(settings))
    head += struct.pack("<I", zlib.crc32(head))
    return bytes(flash) + bytes(settings) + head.ljust(SECTOR, b"\0")


def parse(data):
    """Check a BACKUP.BIN and return its parts; ValueError says what is wrong."""
    if len(data) != FILE_SIZE:
        raise ValueError(f"wrong size: {len(data)} bytes, expected {FILE_SIZE}")
    flash, settings, tail = data[:FLASH_SIZE], data[FLASH_SIZE:-SECTOR], data[-SECTOR:]
    version, firmware, flash_size, settings_size, flash_crc, settings_crc, head_crc = \
        struct.unpack_from("<7I", tail, 8)
    if tail[:8] != MAGIC or head_crc != zlib.crc32(tail[:32]):
        raise ValueError("not a DS213 backup, or its last block is damaged")
    if (version, flash_size, settings_size) != (1, FLASH_SIZE, SECTOR):
        raise ValueError("unknown backup format")
    if zlib.crc32(flash) != flash_crc:
        raise ValueError("the flash image is damaged (checksum)")
    if zlib.crc32(settings) != settings_crc:
        raise ValueError("the settings are damaged (checksum)")
    if licence(flash) is None:
        raise ValueError("the image holds no licence number")
    return {"firmware": firmware, "flash": flash, "settings": settings,
            "licence": licence(flash), "settings_ok": settings_ok(settings)}


def _record(address, kind, data=b""):
    body = bytes((len(data), address >> 8, address & 0xFF, kind)) + data
    return ":" + (body + bytes((-sum(body) & 0xFF,))).hex().upper() + "\r\n"


def app_hex(flash):
    """An Intel HEX of the application area of a 512 KB image, for the DFU disk."""
    if len(flash) != FLASH_SIZE:
        raise ValueError(f"flash image has the wrong size: {len(flash)}")
    app = flash[APP - FLASH:APP_END - FLASH]
    stack, reset = struct.unpack_from("<2I", app)
    if not (0x20000000 < stack <= 0x2000C000 and APP <= reset < APP_END):
        raise ValueError("the image holds no application")
    app = app[:(len(app.rstrip(b"\xff")) + 255) & ~255]
    out, upper = [], None
    for at in range(0, len(app), 16):
        address = APP + at
        if address >> 16 != upper:
            upper = address >> 16
            out.append(_record(0, 4, upper.to_bytes(2, "big")))
        out.append(_record(address & 0xFFFF, 0, app[at:at + 16]))
    out.append(_record(0, 1))
    return "".join(out).encode("ascii")
