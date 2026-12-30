#!/usr/bin/env python3
"""Run the firmware's UART slicer and decode history (SerialView.c) on the PC.

Builds the real source as a shared library with the host C compiler. Skips with a
clear message when there is no compiler. No hardware is used.
"""
import ctypes
import random
import sys
import unittest

from host_build import CC, NO_CC, HostLib

EMIT = ctypes.CFUNCTYPE(None, ctypes.c_uint16, ctypes.c_char_p, ctypes.POINTER(ctypes.c_uint8))
DATA, FERR = 0, 4
CC_RAW, CC_ERR = 2, 3


def uart(data, spb, lead=20.0, tail=3.0, phase=0.0, gap=0.0):
    """Line levels sampled at spb samples per bit, 8N1, idle high."""
    bits = [(1, lead)]
    for byte in data:
        for bit in [0] + [(byte >> k) & 1 for k in range(8)] + [1]:
            bits.append((bit, 1.0))
        if gap:
            bits.append((1, gap))
    bits.append((1, tail))
    out, t, end = [], phase, 0.0
    for level, width in bits:
        end += width * spb
        while t < end:
            out.append(level)
            t += 1.0
    return bytes(out)


@unittest.skipUnless(CC, NO_CC)
class SerialView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = HostLib("SerialView.c")
        cls.c = cls.lib.c
        cls.c.ConLines.restype = cls.c.ConDropped.restype = ctypes.c_uint32
        cls.c.BaudFromPulse.restype = ctypes.c_uint32
        for name in ("UartSlice", "LineMinPulse", "LineEdges", "ConRows", "ConText"):
            getattr(cls.c, name).restype = ctypes.c_uint16

    @classmethod
    def tearDownClass(cls):
        del cls.c
        cls.lib.close()

    def setUp(self):
        self.c.ConReset()
        self.c.ConGeometry(48, 0)

    def export(self, hex_view):
        k, out, text = ctypes.c_uint16(0), ctypes.create_string_buffer(8), b""
        while n := self.c.ConExport(ctypes.byref(k), hex_view, out):
            self.assertLessEqual(n, 8)
            text += out.raw[:n]
        return text

    def test_file_text(self):
        self.assertEqual(self.export(0), b"")
        for v in b"Hi\tyou\r\n\x00":
            self.c.ConPush(v, DATA)
        self.c.ConPush(0x41, FERR)
        self.c.ConBreak()
        self.assertEqual(self.export(0), b"Hi\tyou\r\n<00><41?>\r\n")
        self.assertEqual(self.export(1), b"48 69 09 79 6F 75 0D 0A 00 41?\r\n")
        self.c.ConReset()
        for v in range(17):
            self.c.ConPush(v, 1 if v == 0 else DATA)
        lines = self.export(1).split(b"\r\n")
        self.assertEqual((lines[0][:6], len(lines[0]), lines[1]), (b"00A01 ", 48, b"10 "))

    def test_file_text_of_a_full_history(self):
        for v in b"0123456789\n" * 400:
            self.c.ConPush(v, DATA)
        text = self.export(0)
        self.assertGreater(len(text), 2000)
        self.assertEqual(set(text.split(b"\r\n")[1:-1]), {b"0123456789"})

    def slice(self, line, spb):
        val, tag = (ctypes.c_uint8 * 240)(), (ctypes.c_uint8 * 240)()
        bad = ctypes.c_uint16()
        line = line[:4096]
        n = self.c.UartSlice(line, len(line), 1, ctypes.c_uint32(round(spb * 256)),
                             val, tag, 240, ctypes.byref(bad))
        return bytes(val[:n]), list(tag[:n]), bad.value

    def feed(self, data, tag=DATA):
        for byte in data:
            self.c.ConPush(byte, tag)

    def rows(self, top=0, count=12):
        got = {}

        def emit(row, text, color):
            got[row] = (text.decode("ascii"), [color[i] for i in range(len(text))])
        self.c.ConDraw(top, count, EMIT(emit))
        return got

    # --- slicing ---
    def test_clean_text_at_every_rate_and_phase(self):
        for spb in (12.8, 13.02, 15.625, 25.53, 31.25):
            for step in range(16):
                for gap in (0, 0.4, 4):
                    msg = b"DS213\r\n"
                    got, tags, _ = self.slice(uart(msg, spb, phase=step / 16, gap=gap), spb)
                    self.assertEqual(got, msg, (spb, step, gap))
                    self.assertEqual(set(tags), {DATA})

    def test_repeated_bursts_from_every_offset(self):
        """A window that opens anywhere in a repeating message still starts on a byte."""
        burst = uart(b"DS213", 31.25, lead=0, tail=0) + b"\x01" * 600
        for offset in range(0, len(burst), 7):
            got = self.slice((burst * 5)[offset:], 31.25)[0]
            self.assertTrue(got.startswith(b"DS213"), (offset, got))

    def test_message_before_a_pause_is_kept(self):
        one, two = uart(b"A", 15.625, tail=0), uart(b"B", 15.625, lead=12)
        self.assertEqual(self.slice(one + two, 15.625)[0], b"AB")
        kept = []
        for offset in range(0, 14 * 156, 13):      # window opens anywhere in a running message
            text = b"Temp=23.5C OK\r\n"
            line = uart(text, 15.625, lead=0, tail=30)[offset:] + uart(b"next", 15.625, lead=0)
            got, tags, _ = self.slice(line, 15.625)
            whole = 15 - (offset // 156 + 1)
            self.assertTrue(got.endswith(b"next"), offset)
            if whole >= 8:                         # needs a few bytes to find the byte edges
                kept.append(len(got) > 4)
        self.assertGreater(sum(kept) / len(kept), 0.75)

    def test_bad_stop_bit_between_good_bytes_is_shown(self):
        broken = b"\x00" * round(15.625 * 10.5) + b"\x01" * 40
        got, tags, bad = self.slice(uart(b"A", 15.625) + broken + uart(b"B", 15.625, lead=2), 15.625)
        self.assertEqual((got, tags), (b"A\x00B", [DATA, FERR, DATA]))
        self.assertGreater(bad, 0)

    def test_two_percent_clock_error_is_tolerated(self):
        for err in (0.98, 1.02):
            self.assertEqual(self.slice(uart(b"U\x00\xffK", 15.625 * err), 15.625)[0], b"U\x00\xffK")

    def test_wrong_baud_still_shows_bytes(self):
        for true_rate, shown_rate in ((19200, 9600), (38400, 9600), (115200, 9600), (9600, 57600),
                                      (4800, 9600)):
            spb = 15.625 if shown_rate == 9600 else 26.0
            line = uart(b"Hello DS213\r\n", spb * shown_rate / true_rate)
            self.assertTrue(self.slice(line, spb)[0], (true_rate, shown_rate))

    def test_double_or_half_rate_is_marked_as_error(self):
        rnd = random.Random(213)
        for ratio in (0.5, 2):
            red = 0
            for _ in range(25):
                text = bytes(rnd.choice(b"abcdefgh 0123456789\r\n") for _ in range(60))
                got, tags, _ = self.slice(uart(text, 15.625 * ratio, lead=rnd.random() * 9), 15.625)
                self.assertTrue(got)
                red += set(tags) == {FERR}
            self.assertGreaterEqual(red, 20, ratio)

    def test_no_valid_stop_bit_is_marked_as_error(self):
        line = b"\x01" * 200 + (b"\x00" * 160 + b"\x01" * 40) * 4
        got, tags, bad = self.slice(line, 15.625)
        self.assertTrue(got)
        self.assertEqual(set(tags), {FERR})
        self.assertGreater(bad, 0)

    def test_flat_line_gives_nothing(self):
        for level in (b"\x01", b"\x00"):
            self.assertEqual(self.slice(level * 4096, 15.625)[0], b"")
            self.assertEqual(self.c.LineEdges(level * 4096, 4096, 1), 0)

    def test_noise_never_overruns(self):
        rnd = random.Random(213)
        for _ in range(300):
            n = rnd.randrange(0, 4097)
            line = bytes(rnd.getrandbits(1) for _ in range(n))
            self.assertLessEqual(len(self.slice(line, rnd.uniform(1, 60))[0]), 240)

    def test_baud_hint(self):
        for rate in (4800, 9600, 19200, 115200):
            line = uart(b"UUU", 1e9 / rate / 3333.3)
            pulse = self.c.LineMinPulse(line, len(line), 1)
            if pulse >= 6:
                self.assertEqual(self.c.BaudFromPulse(ctypes.c_uint32(int(pulse * 3333.3))), rate)

    # --- history ---
    def test_lines_are_numbered_and_crlf_counts_once(self):
        self.feed(b"one\r\ntwo\nthree\r\r\nfive")
        rows = self.rows()
        self.assertEqual([rows[i][0].split() for i in range(5)],
                         [["1", "one"], ["2", "two"], ["3", "three"], ["4"], ["5", "five"]])
        self.assertEqual(self.c.ConLines(), 5)

    def test_unprintable_and_bad_bytes_are_shown_in_hex(self):
        self.feed(b"A\x9f")
        self.feed(b"\n", FERR)
        text, color = self.rows()[0]
        self.assertEqual(text.split(), ["1", "A9F0A"])
        self.assertEqual(color[7:11], [CC_RAW, CC_RAW, CC_ERR, CC_ERR])

    def test_break_does_not_add_blank_rows(self):
        self.feed(b"a\r\n")
        for _ in range(5):
            self.c.ConBreak()
        self.feed(b"b")
        self.c.ConBreak()
        self.c.ConBreak()
        self.assertEqual(self.c.ConRows(), 2)

    def test_long_line_wraps_without_new_number(self):
        self.feed(b"x" * 100)
        rows = self.rows()
        self.assertEqual(rows[0][0], "    1 " + "x" * 42)
        self.assertEqual(rows[1][0], "      " + "x" * 42)
        self.assertEqual(self.c.ConLines(), 1)

    def test_hex_view(self):
        self.c.ConGeometry(48, 1)
        self.feed(b"ABCDEFGHIJ\r\n")
        rows = self.rows()
        self.assertEqual(rows[0][0], "00000 41 42 43 44 45 46 47 48 49 4A ABCDEFGHIJ  ")
        self.assertEqual(rows[1][0].split(), ["0000A", "0D", "0A", ".."])
        self.c.ConGeometry(39, 1)
        self.assertTrue(all(len(r[0]) == 39 for r in self.rows().values()))

    def test_old_lines_go_but_numbers_and_scroll_position_hold(self):
        for i in range(1, 1201):
            self.feed(b"line %d\n" % i)
        total, lines = self.c.ConRows(), self.c.ConLines()
        self.assertEqual(lines, 1200)
        self.assertEqual(self.c.ConDropped() + total, 1200)
        for row in self.rows(0, 12).values():
            number, _, value = row[0].split()
            self.assertEqual(number, value)
        self.assertEqual(self.rows(total - 1, 12)[0][0].split(), ["1200", "line", "1200"])

    def test_endless_line_does_not_stall(self):
        self.feed(b"z" * 20000)
        self.assertGreater(self.c.ConRows(), 10)

    def test_host_text(self):
        self.feed(b"hi\r\n\x01ok")
        out = (ctypes.c_uint8 * 64)()
        n = self.c.ConText(out, 64)
        self.assertEqual(bytes(out[:n]), b"hi\n.ok")


if __name__ == "__main__":
    if not CC:
        print("SKIP:", NO_CC)
    sys.exit(0 if unittest.main(exit=False, verbosity=1).result.wasSuccessful() else 1)
