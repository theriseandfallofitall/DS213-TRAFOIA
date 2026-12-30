#!/usr/bin/env python3
"""Run the firmware's backup code (Backup.c, BackupFmt.c) on the PC against a disk in
RAM, with power cuts, and check that the PC side reads the same format. No hardware."""
import ctypes
import os
import random
import struct
import sys
import unittest
import zlib

from host_build import APP, CC, NO_CC, ROOT, HostLib

sys.path.insert(0, os.path.join(ROOT, "DS213-TRAFOIA", "host"))
import backup_format as fmt  # noqa: E402

(OK, EXISTS, NOSPACE, DIRFULL, DISK, WRITE, NOFILE, SIZE, DAMAGED, CRCBAD, SETTINGS,
 OTHER, CHAIN, CHANGED) = range(14)
HERE = os.path.dirname(os.path.abspath(__file__))
FAT1, FAT2, ROOTDIR, DATA, LAST = 0x1000, 0x2000, 0x3000, 0x7000, 2036
PRM = fmt.SETTINGS_LBA * 4096
LICENCE = 0x12345678                    # invented


def settings(value):
    sector = bytearray(4096)
    sector[0], sector[2] = fmt.PARAM_VER, value
    sector[511] = -sum(sector[:511]) & 0xFF
    return bytes(sector)


def chip_image(seed=1):
    rng = random.Random(seed)
    image = bytearray(rng.randbytes(fmt.FLASH_SIZE))
    struct.pack_into("<I", image, fmt.LICENCE_AT, LICENCE)
    return bytes(image)


@unittest.skipUnless(CC, NO_CC)
class Backup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        flags = ("-Wall", "-Wextra", "-Werror", "-Wno-pointer-sign", "-D__SYS_H",
                 "-include", os.path.join(HERE, "backup_host.h"), "-I", APP,
                 "-I", os.path.join(APP, os.pardir, "PUBLIC"), "-I", HERE,
                 *(("-Wl,--export-all-symbols",) if os.name == "nt" else ()))
        cls.lib = HostLib("BackupFmt.c", "Backup.c", os.path.join(HERE, "backup_host.c"), flags=flags)
        c = cls.c = cls.lib.c
        for name in ("BackupRun", "BackupRestore"):
            getattr(c, name).restype = ctypes.c_uint8
        c.BackupCrc.restype = c.BackupBootCrc.restype = ctypes.c_uint32
        c.BackupText.restype = ctypes.c_char_p
        cls.disk = (ctypes.c_uint8 * fmt.DISK_SIZE).in_dll(c, "Disk")
        cls.chip = (ctypes.c_uint8 * fmt.FLASH_SIZE).in_dll(c, "Chip")
        cls.current = (ctypes.c_uint8 * 4096).in_dll(c, "Current")
        cls.left = ctypes.c_int.in_dll(c, "WritesLeft")
        cls.writes = ctypes.c_int.in_dll(c, "Writes")
        cls.pc_write = ctypes.c_int.in_dll(c, "PcWriteAt")
        cls.relinks = ctypes.c_int.in_dll(c, "Relinks")
        cls.usb = ctypes.c_int.in_dll(c, "UsbOn")

    @classmethod
    def tearDownClass(cls):
        del cls.c, cls.disk, cls.chip, cls.current, cls.left, cls.writes, cls.pc_write, cls.usb, cls.relinks
        cls.lib.close()

    def setUp(self):
        self.c.HostReset()
        self.image = chip_image()
        ctypes.memmove(self.chip, self.image, len(self.image))
        ctypes.memmove(self.current, settings(7), 4096)
        self.format()

    # --- a FAT12 disk as the scope lays it out ---
    def poke(self, at, data):
        ctypes.memmove(ctypes.addressof(self.disk) + at, bytes(data), len(data))

    def peek(self, at, n):
        return ctypes.string_at(ctypes.addressof(self.disk) + at, n)

    def format(self):
        ctypes.memset(self.disk, 0, fmt.DISK_SIZE)
        boot = bytearray(64)
        struct.pack_into("<HBHBHHBH", boot, 11, 4096, 1, 1, 2, 512, 2048, 0xF8, 1)
        self.poke(0, boot)
        self.set_fat(0, 0xFF8)
        self.set_fat(1, 0xFFF)

    def fat(self, c, base=FAT1):
        word = struct.unpack("<H", self.peek(base + c + c // 2, 2))[0]
        return word >> 4 if c & 1 else word & 0xFFF

    def set_fat(self, c, value):
        for base in (FAT1, FAT2):
            word = struct.unpack("<H", self.peek(base + c + c // 2, 2))[0]
            word = (word & 0x000F) | value << 4 if c & 1 else (word & 0xF000) | value
            self.poke(base + c + c // 2, struct.pack("<H", word))

    def add_file(self, name, clusters, data, slot, size=None):
        for i, c in enumerate(clusters):
            self.set_fat(c, clusters[i + 1] if i + 1 < len(clusters) else 0xFFF)
            self.poke(DATA + (c - 2) * 4096, data[i * 4096:(i + 1) * 4096].ljust(4096, b"\0"))
        entry = bytearray(32)
        entry[:11], entry[11] = name, 0x20
        struct.pack_into("<HI", entry, 26, clusters[0], len(data) if size is None else size)
        self.poke(ROOTDIR + slot * 32, entry)

    def files(self):
        """{name: contents}, and fail on any entry that does not hold together."""
        found, used = {}, set()
        for slot in range(512):
            entry = self.peek(ROOTDIR + slot * 32, 32)
            if entry[0] == 0:
                break
            if entry[0] == 0xE5:
                continue
            c, size = struct.unpack_from("<HI", entry, 26)
            parts = []
            for _ in range((size + 4095) // 4096):
                self.assertTrue(2 <= c <= LAST, "entry points outside the disk")
                self.assertNotIn(c, used, "two files share a cluster")
                used.add(c)
                parts.append(self.peek(DATA + (c - 2) * 4096, 4096))
                c = self.fat(c)
            self.assertEqual(c, 0xFFF, "chain length does not match the size")
            found[entry[:11]] = b"".join(parts)[:size]
        return found

    def used(self):
        return sum(1 for c in range(2, LAST + 1) if self.fat(c))

    def backup_file(self):
        return self.files()[b"BACKUP  BIN"]

    # --- backup ---
    def test_the_file_is_complete_and_the_pc_reads_it(self):
        other = os.urandom(9000)
        self.add_file(b"OTHER   TXT", [2, 3, 5], other, 0)
        self.assertEqual(self.c.BackupRun(0), OK)
        files = self.files()
        self.assertEqual(files[b"OTHER   TXT"], other)
        parts = fmt.parse(files[b"BACKUP  BIN"])
        self.assertEqual((parts["flash"], parts["settings"]), (self.image, settings(7)))
        self.assertEqual((parts["firmware"], parts["licence"], parts["settings_ok"]), (8, LICENCE, True))
        self.assertEqual(files[b"BACKUP  BIN"], fmt.make(self.image, settings(7)))
        self.assertEqual(self.peek(FAT1, 4096), self.peek(FAT2, 4096))
        self.assertEqual(self.used(), 3 + 130)

    def test_replace_needs_a_yes_and_frees_the_old_file(self):
        self.assertEqual(self.c.BackupRun(0), OK)
        ctypes.memmove(self.current, settings(9), 4096)
        before = self.backup_file()
        self.assertEqual(self.c.BackupRun(0), EXISTS)
        self.assertEqual(self.backup_file(), before)
        self.assertEqual(self.c.BackupRun(1), OK)
        self.assertEqual(fmt.parse(self.backup_file())["settings"], settings(9))
        self.assertEqual((self.used(), len(self.files())), (130, 1))

    def test_no_space_no_folder_room_and_wrong_format_write_nothing_of_ours(self):
        for c in range(2, LAST - 128):
            self.set_fat(c, 0xFFF)                       # 129 clusters left, 130 needed
        self.assertEqual(self.c.BackupRun(0), NOSPACE)
        self.assertEqual(self.files(), {})
        self.format()
        for slot in range(512):
            entry = bytearray(32)
            entry[:11] = b"F%07dTXT" % slot
            self.poke(ROOTDIR + slot * 32, entry)
        self.assertEqual(self.c.BackupRun(0), DIRFULL)
        self.format()
        self.poke(13, b"\x08")                            # 8 sectors per cluster
        before = self.peek(0, PRM)
        self.assertEqual(self.c.BackupRun(0), DISK)
        self.assertEqual(self.c.BackupRestore(), DISK)
        self.assertEqual(self.peek(0, fmt.DISK_SIZE)[:PRM], before)

    def test_power_cut_at_every_write_leaves_a_good_disk(self):
        for replace in (0, 1):
            self.format()
            self.c.HostReset()
            self.add_file(b"OTHER   TXT", [2], b"keep me", 0)
            if replace:
                self.assertEqual(self.c.BackupRun(0), OK)
            ctypes.memmove(self.current, settings(9), 4096)
            start = self.peek(0, fmt.DISK_SIZE)
            self.writes.value = 0
            self.assertEqual(self.c.BackupRun(replace), OK)
            total, new = self.writes.value, self.backup_file()
            self.assertGreaterEqual(total, 134)
            for cut in range(total):
                self.poke(0, start)
                self.c.HostReset()
                self.left.value = cut
                result = self.c.BackupRun(replace)
                files = self.files()                     # checks every entry
                self.assertEqual(files[b"OTHER   TXT"], b"keep me")
                if b"BACKUP  BIN" in files:
                    data = files[b"BACKUP  BIN"]
                    fmt.parse(data)                      # always a whole backup, old or new
                    if result == OK:
                        self.assertEqual(data, new, cut)
                else:
                    self.assertFalse(replace, "the old backup disappeared")
                    self.assertNotEqual(result, OK, cut)

    # --- restore ---
    def test_the_pc_writing_meanwhile_stops_it_before_anything_is_named(self):
        self.assertEqual(self.c.BackupRun(0), OK)
        total = self.writes.value
        for at in range(total):
            self.setUp()
            before = self.peek(FAT1, 0x7000 - FAT1)
            self.pc_write.value = at
            self.relinks.value = 0
            result = self.c.BackupRun(0)
            self.assertIn(result, (OK, CHANGED))
            self.assertEqual(self.usb.value, 1)                 # USB always comes back
            self.assertEqual(self.relinks.value, result == OK)  # only a changed disk is shown again
            if result == CHANGED:
                self.assertEqual(self.peek(FAT1, 0x7000 - FAT1), before)
            else:
                self.assertGreaterEqual(at, total - 3)          # both FATs and the name: USB is held off
        self.c.HostReset()

    def test_restore_writes_the_one_sector_and_holds_it(self):
        self.assertEqual(self.c.BackupRun(0), OK)
        self.poke(PRM, settings(99))
        ctypes.memmove(self.current, settings(99), 4096)
        before = self.peek(0, fmt.DISK_SIZE)
        self.writes.value = 0
        self.assertEqual(self.c.BackupRestore(), OK)
        after = self.peek(0, fmt.DISK_SIZE)
        self.assertEqual((self.writes.value, after[PRM:PRM + 4096]), (1, settings(7)))
        self.assertEqual(before[:PRM] + before[PRM + 4096:], after[:PRM] + after[PRM + 4096:])
        self.assertNotEqual(self.c.HostSave(), 0)         # the running app may not save over it
        self.assertEqual(self.peek(PRM, 4096), settings(7))

    def refuse(self, data, want, size=None):
        self.format()
        self.c.HostReset()
        self.poke(PRM, settings(99))
        self.add_file(b"BACKUP  BIN", list(range(2, 2 + (len(data) + 4095) // 4096)), data, 0, size)
        self.assertEqual(self.c.BackupRestore(), want)
        self.assertEqual((self.writes.value, self.peek(PRM, 4096)), (0, settings(99)))

    def test_bad_files_are_refused(self):
        self.assertEqual(self.c.BackupRestore(), NOFILE)
        good = fmt.make(self.image, settings(7))
        self.refuse(good, SIZE, size=len(good) - 1)
        for at, want in ((100000, CRCBAD), (fmt.FLASH_SIZE + 2, CRCBAD), (len(good) - 4096 + 24, DAMAGED),
                         (len(good) - 4096, DAMAGED)):
            bad = bytearray(good)
            bad[at] ^= 1
            self.refuse(bytes(bad), want)
        other = bytearray(self.image)
        other[fmt.LICENCE_AT] ^= 1
        self.refuse(fmt.make(other, settings(7)), OTHER)
        self.refuse(fmt.make(self.image, bytes(4096)), SETTINGS)
        self.format()
        self.add_file(b"BACKUP  BIN", [2, 3], good[:8192], 0, size=len(good))
        self.assertEqual(self.c.BackupRestore(), CHAIN)

    # --- the checks shared with the PC ---
    def test_the_settings_version_is_the_firmware_s(self):
        with open(os.path.join(APP, os.pardir, "PUBLIC", "File.c"), "rb") as f:
            self.assertIn(b"#define PARAM_VER    0x%02X " % fmt.PARAM_VER, f.read())

    def test_checksums_match_the_pc(self):
        data = os.urandom(5000)
        self.assertEqual(self.c.BackupCrc(0, data, len(data)), zlib.crc32(data))
        self.assertEqual(self.c.BackupBootCrc(self.image), fmt.boot_crc(self.image))
        changed = bytearray(self.image)
        changed[fmt.LICENCE_AT:fmt.LICENCE_AT + 4] = b"\x11\x22\x33\x44"
        self.assertEqual(fmt.boot_crc(changed), fmt.boot_crc(self.image))
        changed[0x1000] ^= 1
        self.assertNotEqual(fmt.boot_crc(changed), fmt.boot_crc(self.image))
        for code in range(14):
            self.assertLess(len(self.c.BackupText(code)), 40)


if __name__ == "__main__":
    if not CC:
        print("SKIP:", NO_CC)
    sys.exit(0 if unittest.main(exit=False, verbosity=1).result.wasSuccessful() else 1)
