#!/usr/bin/env python3
"""Run the firmware's waveform and BMP readers (UserFiles.c) on the PC. No hardware."""
import ctypes
import random
import struct
import sys
import unittest

from host_build import CC, NO_CC, HostLib

NEXT = ctypes.CFUNCTYPE(ctypes.c_int)
OPEN = ctypes.CFUNCTYPE(ctypes.c_uint8)
ROW = ctypes.CFUNCTYPE(None, ctypes.c_uint16, ctypes.c_uint16, ctypes.c_uint16)
PIXEL = ctypes.CFUNCTYPE(None, ctypes.c_uint16)
OK, NOFILE, READ, FORMAT, EMPTY, SIZE = range(6)
LO, HI = 205, 3890


def bmp(w, h, bpp, pixels, palette=(), top_down=False, gap=0):
    """pixels[y][x], y = 0 at the top: an (r, g, b) tuple or a palette index."""
    rows = []
    for line in pixels:
        if bpp == 24:
            raw = b"".join(bytes((b, g, r)) for r, g, b in line)
        else:
            bits = "".join(format(i, "0%db" % bpp) for i in line)
            bits += "0" * (-len(bits) % 8)
            raw = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))
        rows.append(raw + bytes(-len(raw) % 4))
    if not top_down:
        rows.reverse()
    pal = b"".join(bytes((b, g, r, 0)) for r, g, b in palette) + bytes(gap)
    head = struct.pack("<IiiHHIIiiII", 40, w, -h if top_down else h, 1, bpp, 0, 0, 0, 0, len(palette), 0)
    return b"BM" + struct.pack("<III", 0, 0, 54 + len(pal)) + head + pal + b"".join(rows)


@unittest.skipUnless(CC, NO_CC)
class UserFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = HostLib("UserFiles.c")
        cls.c = cls.lib.c
        cls.c.WaveParse.restype = cls.c.BmpDraw.restype = ctypes.c_uint8

    @classmethod
    def tearDownClass(cls):
        del cls.c
        cls.lib.close()

    def source(self, data):
        pos = [0]

        def restart():
            pos[0] = 0
            return 1

        def following():
            pos[0] += 1
            return data[pos[0] - 1] if pos[0] <= len(data) else -1
        return OPEN(restart), NEXT(following)

    def wave(self, text):
        start, following = self.source(text if isinstance(text, bytes) else text.encode())
        out, points = (ctypes.c_uint16 * 100)(), ctypes.c_uint16()
        code = self.c.WaveParse(start, following, out, ctypes.byref(points))
        return code, list(out), points.value

    def draw(self, data):
        got, at = {}, [0, 0]

        def row(x, y, _w):
            at[:] = [x, y]

        def pixel(value):
            got[at[0], at[1]] = value
            at[0] += 1
        _, following = self.source(data)
        return self.c.BmpDraw(following, 400, 240, ROW(row), PIXEL(pixel)), got

    # --- waveforms ---
    def test_hundred_points_map_one_to_one(self):
        code, out, points = self.wave("\n".join(str(i) for i in range(100)))
        self.assertEqual((code, points), (OK, 100))
        for i, got in enumerate(out):
            self.assertAlmostEqual(got, LO + i * (HI - LO) / 99, delta=1)

    def test_short_file_is_joined_with_lines_and_wraps(self):
        code, out, _ = self.wave("0, 1")
        self.assertEqual(code, OK)
        self.assertEqual((out[0], out[50]), (LO, HI))
        self.assertAlmostEqual(out[25], (LO + HI) // 2, delta=2)
        self.assertAlmostEqual(out[75], (LO + HI) // 2, delta=2)

    def test_step_holds_values(self):
        out = self.wave("step\n0 1 0 1")[1]
        self.assertEqual(out, ([LO] * 25 + [HI] * 25) * 2)

    def test_range_fixes_the_scale_and_clips(self):
        out = self.wave("RANGE -1 1\n0 0.5 -3 9")[1]
        self.assertEqual((out[0], out[25], out[50], out[75]),
                         (2048, 2969, LO, HI))

    def test_any_scale_fills_the_output(self):
        for text in ("0 0.0001 0.0002 0.0001", "0 1e-12 2e-12 0", "0 1e9 2000000000 0", "5000 5000.5 5001 5000", "-1e99 0 1e99 0"):
            out = self.wave(text)[1]
            self.assertEqual((min(out), max(out)), (LO, HI), text)

    def test_formats_people_paste(self):
        text = "# made in Excel\r\n-1.5e0;\t+2.25,\r\n.5 # half\r\n1E-1\r\n"
        self.assertEqual(self.wave(text)[::2], (OK, 4))

    def test_long_file_is_reduced(self):
        code, out, points = self.wave(" ".join(str(i % 5000) for i in range(5000)))
        self.assertEqual((code, points), (OK, 5000))
        self.assertEqual(out, sorted(out))

    def test_flat_file_is_mid_level(self):
        self.assertEqual(set(self.wave("7 7 7")[1]), {(LO + HI) // 2})

    def test_bad_files_are_refused(self):
        for text, want in (("", EMPTY), ("# nothing\n", EMPTY), ("1 2 banana", FORMAT), ("1 2x", FORMAT),
                           ("range 3 1\n1", FORMAT), ("range", FORMAT), ("<xml>1</xml>", FORMAT),
                           ("-", FORMAT), ("1e", FORMAT), ("1 " * 60001, SIZE)):
            self.assertEqual(self.wave(text)[0], want, text[:20])

    def test_random_text_never_leaves_the_dac_range(self):
        rnd = random.Random(213)
        for _ in range(400):
            text = "".join(rnd.choice("0123456789.-+eE ,;\n#stprange") for _ in range(rnd.randrange(80)))
            code, out, _ = self.wave(text)
            if code == OK:
                self.assertTrue(all(LO <= v <= HI for v in out), text)

    # --- pictures ---
    def test_24_bit_colour_order_position_and_direction(self):
        red, green, blue = (255, 0, 0), (0, 255, 0), (0, 0, 255)
        for top_down in (False, True):
            code, got = self.draw(bmp(3, 2, 24, [[red, green, blue], [blue, red, green]], top_down=top_down))
            self.assertEqual(code, OK)
            x, y = (400 - 3) // 2, (240 - 2) // 2
            self.assertEqual([got[x + i, y + 1] for i in range(3)], [0x001F, 0x07E0, 0xF800])
            self.assertEqual([got[x + i, y] for i in range(3)], [0xF800, 0x001F, 0x07E0])

    def test_palette_images(self):
        pal = [(0, 0, 0), (255, 255, 255), (255, 0, 0), (0, 255, 0)]
        for bpp, colours in ((1, pal[:2]), (4, pal), (8, pal)):
            line = [i % len(colours) for i in range(13)]
            code, got = self.draw(bmp(13, 1, bpp, [line], colours, gap=8))
            self.assertEqual(code, OK, bpp)
            want = [{0: 0, 1: 0xFFFF, 2: 0x001F, 3: 0x07E0}[i] for i in line]
            self.assertEqual([got[(400 - 13) // 2 + i, 119] for i in range(13)], want, bpp)

    def test_full_screen_and_too_large(self):
        code, got = self.draw(bmp(400, 240, 1, [[1] * 400] * 240, [(0, 0, 0), (255, 255, 255)]))
        self.assertEqual((code, len(got)), (OK, 96000))
        self.assertEqual(self.draw(bmp(401, 1, 1, [[1] * 401], [(0, 0, 0)] * 2))[0], SIZE)

    def test_damaged_pictures_are_refused(self):
        good = bmp(8, 8, 24, [[(1, 2, 3)] * 8] * 8)
        self.assertEqual(self.draw(b"PNG" + good)[0], FORMAT)
        self.assertEqual(self.draw(good[:100])[0], READ)
        rnd = random.Random(213)
        for _ in range(300):
            data = bytearray(good)
            for _ in range(4):
                data[rnd.randrange(54)] = rnd.randrange(256)
            for x, y in self.draw(bytes(data))[1]:
                self.assertTrue(0 <= x < 400 and 0 <= y < 240)


if __name__ == "__main__":
    if not CC:
        print("SKIP:", NO_CC)
    sys.exit(0 if unittest.main(exit=False, verbosity=1).result.wasSuccessful() else 1)
