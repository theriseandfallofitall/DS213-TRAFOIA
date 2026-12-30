#!/usr/bin/env python3
"""Main-screen layouts, checked on the firmware's own drawing code on the PC. No hardware."""
import struct
import sys
import unittest

from host_build import CC, NO_CC
from render_layouts import AB, ALL, ITEMS, LAYOUTS, Screen, layout

W, H = 400, 240
HIDES = ("", "T3S T4S", "CPA", "CPB T3S", "CPA CPB T3S T4S")
METERS = ("TM2", "TM1", "VM2", "VM1")
SOURCES = {"CPA": "CPA", "RNA": "CPA", "CPB": "CPB", "RNB": "CPB", "T3S": "T3S", "T4S": "T4S"}


def hide(names):
    return [f"val {n} 0" for n in names.split()]


def at(raw, x, y):
    """Pixel of a dump; y = 0 is the bottom row, as in the firmware."""
    return struct.unpack_from("<H", raw, 2 * ((H - 1 - y) * W + x))[0]


@unittest.skipUnless(CC, NO_CC)
class Layouts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.screen = Screen()

    @classmethod
    def tearDownClass(cls):
        cls.screen.close()

    def plot(self, name):
        return struct.unpack("<4H", self.screen.run([layout(name), "plot"]))

    def assertSame(self, a, b, msg):
        bad = [i // 2 for i in range(0, len(a), 2) if a[i:i + 2] != b[i:i + 2]]
        if bad:
            self.fail(f"{msg}: {len(bad)} pixels differ, first x={bad[0] % W} y={H - 1 - bad[0] // W}")

    def test_no_two_cells_overlap(self):
        for name in LAYOUTS:
            x0, y0, x1, y1 = self.plot(name)
            for state in (AB, ALL):
                for hidden in HIDES:
                    for large in (0, 1):
                        with self.subTest(layout=name, hidden=hidden, large=large):
                            raw = self.screen.run([layout(name), f"large {large}", *state, *hide(hidden),
                                                   "menu", *(f"cell {i}" for i in ITEMS)])
                            owner = {}
                            for n, item in enumerate(ITEMS):
                                page = raw[n * W * H:(n + 1) * W * H]
                                used = [i for i, v in enumerate(page) if v]
                                gone = item in SOURCES and SOURCES[item] in hidden.split()
                                if name == "classic" and item in SOURCES and "val T3S 0" in state:
                                    gone = gone or item in ("T3S", "T4S")
                                if item in ("T3S", "T4S") and f"val {item} 0" in state:
                                    gone = True
                                self.assertEqual(not used, gone, f"{item} drawn")
                                for i in used:
                                    x, y = i % W, H - 1 - i // W
                                    self.assertNotIn(i, owner, f"{item} over {owner.get(i)} at {x},{y}")
                                    self.assertFalse(x0 <= x <= x1 and y0 <= y <= y1, f"{item} in the plot")
                                    owner[i] = item

    def test_text_fits_its_cell(self):
        for name in LAYOUTS[1:]:
            raw = self.screen.run([layout(name), *ALL, "menu", *(f"box {i}" for i in ITEMS)])
            pages = self.screen.run([layout(name), *ALL, "menu", *(f"cell {i}" for i in ITEMS)])
            for n, item in enumerate(ITEMS):
                x, y, w, h = struct.unpack_from("<4H", raw, 8 * n)
                self.assertTrue(x + w <= W and y + h <= H, f"{name} {item} off the screen")
                page = pages[n * W * H:(n + 1) * W * H]
                for i, v in enumerate(page):
                    if v:
                        self.assertTrue(x <= i % W < x + w and y <= H - 1 - i // W < y + h, f"{name} {item}")

    def test_every_dial_item_shows_when_selected(self):
        """The cell under the dial changes between the two flash phases, and nothing else does."""
        for name in LAYOUTS[1:]:
            for state in (ALL, AB):
                boxes = self.screen.run([layout(name), *state, "menu", *(f"box {i}" for i in ITEMS)])
                for n, item in enumerate(ITEMS[:24]):
                    if state is AB and item in ("T3S", "T4S"):
                        continue
                    x, y, w, h = struct.unpack_from("<4H", boxes, 8 * n)
                    raw = self.screen.run([layout(name), *state, f"item {item} 0", "menu", "dump",
                                           f"item {item} 1", "menu", "dump"])
                    a, b = raw[:W * H * 2], raw[W * H * 2:]
                    diff = [i // 2 for i in range(0, len(a), 2) if a[i:i + 2] != b[i:i + 2]]
                    self.assertGreater(len(diff), 100, f"{name} {item} does not flash")
                    for i in diff:
                        self.assertTrue(x <= i % W < x + w and y <= H - 1 - i // W < y + h, f"{name} {item}")

    def test_no_leftovers(self):
        for name in LAYOUTS:
            for state in (AB, ALL):
                want = self.screen.run([layout(name), *state, "menu", "wave", "dump"])
                end = ["menu", "wave", "dump"]
                for other in LAYOUTS:
                    if other != name:
                        got = self.screen.run([layout(other), *state, "menu", "wave", "noise", layout(name), *end])
                        self.assertSame(got, want, f"{other} to {name}")
                base = [layout(name), *state, "menu", "wave"]
                self.assertSame(self.screen.run([*base, "noise", "clear", *end]), want, f"{name} after settings")
                self.assertSame(self.screen.run([*base, "message 0", *end]), want, f"{name} after a message")
                self.assertSame(self.screen.run([*base, "status", *end]), want, f"{name} after progress text")
                if name != "classic":           # classic keeps the stock progress clock's place
                    self.assertSame(self.screen.run([*base, "message 0 1", *end]), want, f"{name} after a snapshot")
                self.assertSame(self.screen.run([*base, "val CPA 0", "menu", "wave", "val CPA 4" if state is ALL
                                                 else "val CPA 2", *end]), want, f"{name} after hiding A")

    def test_readings_follow_their_channel_in_the_ledger(self):
        def tops(cmds):
            raw = self.screen.run([layout("channel-ledger"), *AB, *cmds, "menu", *(f"box {i}" for i in METERS)])
            return dict(zip(METERS, (struct.unpack_from("<4H", raw, 8 * i)[1] for i in range(4))))
        t = tops([])
        self.assertTrue(t["VM1"] > t["TM1"] > t["VM2"] > t["TM2"], t)
        t = tops(["src TM1 1", "src TM2 0"])
        self.assertTrue(t["VM1"] > t["TM2"] > t["VM2"] > t["TM1"], t)
        t = tops(["val CPA 0"])                      # hidden channels go last
        self.assertTrue(t["VM2"] > t["TM2"] > t["VM1"] > t["TM1"], t)
        moved = self.screen.run([layout("channel-ledger"), *AB, "menu", "src TM1 1", "src TM2 0", "menu", "wave", "dump"])
        fresh = self.screen.run([layout("channel-ledger"), *AB, "src TM1 1", "src TM2 0", "menu", "wave", "dump"])
        self.assertSame(moved, fresh, "readings changing places")

    def test_waveform_mapping(self):
        cyan = 0xFFE0
        for name in LAYOUTS[1:]:
            x0, y0, x1, y1 = self.plot(name)
            raw = self.screen.run([layout(name), *AB, "signal 1", "val T_0 0", "val XNP 1", "menu", "wave", "dump"])
            peak = y0 + round(190 * (y1 - y0) / 200)
            tall = [x for x in range(x0 + 15, x1 - 5) if at(raw, x, peak) & 0x0400 and at(raw, x, peak) & 0x8000
                    and at(raw, x, peak - 8) & 0x8000]
            self.assertTrue(tall, f"{name} lost a one-sample spike")
            self.assertLess(abs(tall[0] - (x0 + 180 * (x1 - x0) / 360)), 3)
            level = y0 + round(20 * (y1 - y0) / 200)
            self.assertEqual(at(raw, x0 + 60, level), cyan)
            hidden = self.screen.run([layout(name), *AB, "signal 1", "val CPA 0", "menu", "wave", "dump"])
            self.assertNotEqual(at(hidden, x0 + 61, level), cyan, f"{name} draws a hidden channel")
            for sig in (2, 3):                       # over range and blank samples must stay inside
                raw = self.screen.run([layout(name), *ALL, f"signal {sig}", "yn 0 195", "yn 1 5", "vt 0 200",
                                       "src V_T 0", "val V_1 198", "val V_2 2", "val T_1 2", "val T_2 358",
                                       "val T_0 1", "menu", "dump", "wave", "dump"])
                a, b = raw[:W * H * 2], raw[W * H * 2:]
                for i in range(0, len(a), 2):
                    x, y = i // 2 % W, H - 1 - i // 2 // W
                    if not (x0 <= x <= x1 and y0 <= y <= y1) and a[i:i + 2] != b[i:i + 2]:
                        self.fail(f"{name} waveform outside its plot at {x},{y}")

    def test_settings_versions(self):
        def load(*cmds):
            return [int(v) for v in self.screen.run(["layout 3", "theme 2", "wavefile 7", "save", *cmds,
                                                     "layout 1", "theme 0", "wavefile 0", "load"]).split()]
        self.assertEqual(load(), [0, 3, 2, 7])
        self.assertEqual(load("oldver 5"), [0, 3, 2, 7])
        self.assertEqual(load("oldver 4"), [0, 0, 2, 7])     # older settings keep all they had
        self.assertEqual(load("oldver 3")[:2], [0, 0])


if __name__ == "__main__":
    if not CC:
        print("SKIP:", NO_CC)
        sys.exit(0)
    unittest.main()
