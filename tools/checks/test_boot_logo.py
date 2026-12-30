#!/usr/bin/env python3
"""Run the firmware's boot picture writer (BootLogo.c) on the PC against a copy of the
chip's flash and check that it only ever touches its own five pages. No hardware."""
import ctypes
import os
import random
import sys
import unittest

from host_build import CC, HostLib, NO_CC, ROOT

sys.path.insert(0, os.path.join(ROOT, "DS213-TRAFOIA", "host"))
from ds213ctl import boot_picture  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OK, SAME, NOFILE, FORMAT, READ, LOCKED, WRITE, OTHER = range(8)
AT, SIZE = 0x7D800, 8310
OPEN = ctypes.CFUNCTYPE(ctypes.c_uint8)
NEXT = ctypes.CFUNCTYPE(ctypes.c_int)
LEN = ctypes.CFUNCTYPE(ctypes.c_uint32)


@unittest.skipUnless(CC, NO_CC)
class BootLogo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        flags = ("-Wall", "-Wextra", "-Werror", "-DBL_HOST", "-I", HERE,
                 "-include", os.path.join(HERE, "boot_logo_host.h"),
                 *(("-Wl,--export-all-symbols",) if os.name == "nt" else ()))
        cls.lib = HostLib("BootLogo.c", flags=flags)
        cls.flash = (ctypes.c_uint8 * 0x80000).in_dll(cls.lib.c, "Chip")
        cls.left = ctypes.c_int.in_dll(cls.lib.c, "OpsLeft")
        cls.locked = ctypes.c_int.in_dll(cls.lib.c, "Protected")
        cls.is_open = ctypes.c_int.in_dll(cls.lib.c, "Unlocked")
        with open(os.path.join(ROOT, "release", "BOOT.BMP"), "rb") as f:
            cls.picture = f.read()

    @classmethod
    def tearDownClass(cls):
        del cls.flash, cls.left, cls.locked, cls.is_open
        cls.lib.close()

    def setUp(self):
        self.before = random.Random(1).randbytes(AT + SIZE)
        self.before += b"\xff" * (0x80000 - AT - SIZE)
        ctypes.memmove(self.flash, self.before, 0x80000)
        self.left.value, self.locked.value = -1, 0

    def write(self, data, stop=None, change_at_open=0):
        state = {"at": 0, "opens": 0}

        def opened():
            if data is None:
                return 0
            state.update(at=0, opens=state["opens"] + 1)
            return 1

        def following():
            i = state["at"]
            state["at"] += 1
            if i >= len(data) or (stop and (state["opens"], i) >= stop):
                return -1
            return data[i] ^ (1 if state["opens"] == change_at_open and i == 5000 else 0)
        calls = OPEN(opened), NEXT(following), LEN(lambda: len(data))
        self.lib.c.BootLogoWrite.restype = ctypes.c_uint8
        return self.lib.c.BootLogoWrite(*calls)

    def check(self, whole=True):
        now = bytes(self.flash)
        self.assertEqual(now[:AT], self.before[:AT])        # bootloader, app, FPGA image
        self.assertEqual(self.is_open.value, 0)             # the flash is locked again
        if whole:
            self.assertEqual(now, self.before)
        return now

    def test_writes_the_picture_and_nothing_else(self):
        self.assertEqual(self.write(self.picture), OK)
        now = self.check(whole=False)
        self.assertEqual(now[AT:AT + SIZE], self.picture)
        self.assertEqual(now[AT + SIZE:], b"\xff" * (0x80000 - AT - SIZE))
        self.assertEqual(self.write(self.picture), SAME)

    def test_leaves_anything_stored_behind_the_picture(self):
        self.before = self.before[:-1] + b"\x00"
        ctypes.memmove(self.flash, self.before, 0x80000)
        self.assertEqual(self.write(self.picture), OTHER)
        self.check()

    def test_refusals_change_nothing(self):
        self.assertEqual(self.write(None), NOFILE)
        for bad in (self.picture[:-1], self.picture + b"\0"):
            self.assertEqual(self.write(bad), FORMAT)
        for at in (0, 10, 18, 19, 22, 28, 30):              # BM, offset, width, height, depth, packed
            other = bytearray(self.picture)
            other[at] ^= 1
            self.assertEqual(self.write(bytes(other)), FORMAT)
        for stop in ((1, 4000), (2, 4000)):
            self.assertEqual(self.write(self.picture, stop=stop), READ)
        self.assertEqual(self.write(self.picture, change_at_open=2), READ)
        self.locked.value = 1
        self.assertEqual(self.write(self.picture), LOCKED)
        self.check()

    def test_the_pc_takes_a_picture_or_a_backup(self):
        chip = self.before[:AT] + self.picture.ljust(0x80000 - AT, b"\xff")
        self.assertEqual(boot_picture(self.picture), self.picture)
        self.assertEqual(boot_picture(chip), self.picture)
        for bad in (self.picture[:-1], self.before, b""):
            self.assertRaises(SystemExit, boot_picture, bad)

    def test_faults_are_reported_and_stay_inside(self):
        for left in (0, 1, 4, 5, 6, 3000):
            self.setUp()
            self.left.value = left
            self.assertEqual(self.write(self.picture), WRITE)
            self.check(whole=False)
        self.setUp()
        self.assertEqual(self.write(self.picture, stop=(3, 5000)), READ)
        self.assertEqual(self.write(self.picture, change_at_open=3), WRITE)
        self.check(whole=False)
        self.assertEqual(self.write(self.picture), OK)      # and a second try mends it


if __name__ == "__main__":
    unittest.main()
