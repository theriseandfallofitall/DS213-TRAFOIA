#!/usr/bin/env python3
"""Files from make_usb_files.py must load in the firmware's own readers. No hardware."""
import ctypes
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "checks"))

import make_usb_files as make  # noqa: E402
from host_build import CC, NO_CC  # noqa: E402
import test_user_files as firmware  # noqa: E402


@unittest.skipUnless(CC, NO_CC)
class MadeFiles(firmware.UserFiles):
    def test_every_shape_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in make.SHAPES:
                target = Path(tmp) / "WAVE0.TXT"
                make.wave(name, target)
                code, out, points = self.wave(target.read_bytes())
                self.assertEqual((code, points), (firmware.OK, 100), name)
                self.assertEqual((min(out), max(out)), (firmware.LO, firmware.HI), name)

    def test_csv_column_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "in.csv", Path(tmp) / "WAVE1.TXT"
            source.write_text("t,volts\n0,1.5\n1,-2\n2,1e-3\n")
            self.assertEqual(make.wave(str(source), target, 1), 3)
            self.assertEqual(self.wave(target.read_bytes())[0], firmware.OK)

    def test_picture_loads(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "in.png", Path(tmp) / "LOGO.BMP"
            Image.new("RGB", (1000, 600), (255, 0, 0)).save(source)
            self.assertEqual(make.logo(source, target), (400, 240))
            code, got = self.draw(target.read_bytes())
            self.assertEqual((code, len(got), got[0, 0]), (firmware.OK, 96000, 0x001F))


def load_tests(loader, _tests, _pattern):
    names = [n for n in vars(MadeFiles) if n.startswith("test_")]
    return unittest.TestSuite(MadeFiles(n) for n in names)


if __name__ == "__main__":
    if not CC:
        print("SKIP:", NO_CC)
    sys.exit(0 if unittest.main(exit=False, verbosity=1).result.wasSuccessful() else 1)
