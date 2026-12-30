#!/usr/bin/env python3
"""Run the analysis views (Views.c) on the PC: real capture, drawing and key code, simulated chip and LCD."""
import ctypes
import math
import sys
import unittest

from host_build import CC, NO_CC
from render_shelf import K1, K2, K3, LESS, MORE, NEXT, PREV, W
from render_views import FFT, KEEP, LIMIT, METER, PULSE, RC, TREND, XY, Bench, levels, nec

CPA, RNA, V_T, TRG, SYN, TIM, RUN, BTY = 0, 1, 7, 8, 9, 10, 24, 25
ITEMS = 26
CLOSED, FULL, SHELF = range(3)
NONE = "-----"
SCALE = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "M": 1e6}


def number(text):
    digits = text.rstrip("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ/%")
    unit = text[len(digits):]
    return float(digits) * (SCALE.get(unit[0], 1) if len(unit) > 1 else 1)


@unittest.skipUnless(CC, NO_CC)
class Views(unittest.TestCase):
    def setUp(self):
        self.s = Bench()
        self.c = self.s.c

    def tearDown(self):
        self.assertEqual(self.s.count("Bad"), 0, "wrote outside the LCD")
        del self.c
        self.s.close()

    def settings(self):
        return [self.c.HostGet(i) for i in range(ITEMS)]

    # --- results ---
    def test_spectrum_finds_the_sine(self):
        for tim, freq, amp in ((11, 7300, 60), (11, 31000, 30), (5, 500, 80), (15, 120e3, 20)):
            self.s.sine(0, freq, amp, tim)
            self.s.view(FFT, 0, tim, passes=80)
            got = self.s.text()
            step = 1 / self.s.period(tim) / 1024
            self.assertAlmostEqual(number(got["Peak"]), freq, delta=step / 4 + freq * 1e-3)
            self.assertAlmostEqual(number(got["Level"]), 20 * math.log10(amp / 128), delta=1.6)
            self.assertAlmostEqual(number(got["rate"]), 1 / self.s.period(tim), delta=1e-3 / self.s.period(tim))

    def test_meter(self):
        self.c.HostSet(CPA, 1)
        self.s.keys(0)
        self.s.sine(0, 2000, 60, 11, offset=20)
        self.s.view(METER, 0, 11)
        got = {k: number(v) for k, v in self.s.text().items() if k in ("Mean", "RMS", "AC RMS", "Vpp", "Freq", "Duty")}
        volts = 0.5 / 25                                              # 0.5 V/div, 25 counts a division
        for name, want in (("Mean", 20 * volts), ("AC RMS", 60 * volts / 2 ** .5), ("Vpp", 120 * volts),
                           ("RMS", math.hypot(20, 60 / 2 ** .5) * volts), ("Freq", 2000), ("Duty", 50)):
            self.assertAlmostEqual(got[name], want, delta=abs(want) * .03, msg=name)
        self.c.HostSet(CPA, 3)                                        # x10 probe
        self.s.keys(*[0] * 12)
        self.assertAlmostEqual(number(self.s.text()["Vpp"]), 1200 * volts, delta=1)

    def test_no_result_says_why(self):
        def says(view, field, note, passes=60):
            self.s.view(view, passes=passes)
            got = self.s.text()
            self.assertEqual((got[field], got["note"]), (NONE, note))
        says(FFT, "Peak", "Signal too small")
        says(PULSE, "High time", "Steady line, no pulses", 200)
        says(RC, "Time constant", "Waiting for a step")
        self.s.view(METER)
        self.assertEqual(self.s.text()["Freq"], NONE)
        self.s.sine(0, 2000, 200, 11)
        says(METER, "Mean", "Off scale: coarser V/div")
        self.c.HostSet(CPA, 0)
        says(METER, "Mean", "CH A is switched off")
        says(RC, "Time constant", "CH A is switched off")

    def test_meter_time_is_right_or_blank_on_slow_signals(self):
        self.s.sine(0, 10, 60, 11)                                    # a fraction of a period
        self.s.view(METER, 0, 11)
        self.assertEqual(self.s.text()["Freq"], NONE)
        self.s.sine(0, 10, 60, 5)
        self.s.view(METER, 0, 5, passes=200)
        self.assertAlmostEqual(number(self.s.text()["Freq"]), 10, delta=.1)

    def test_pwm_and_servo(self):
        dt = self.s.period(10)
        for ch, high in ((0, 70), (2, 1)):
            low = self.s.yn[0] if ch == 0 else 0
            self.s.feed(ch, lambda i: low + (high if i * dt % .02 < .0015 else 0))
            self.s.view(PULSE, ch, 10, passes=60)
            got = self.s.text()
            self.assertAlmostEqual(number(got["High time"]), 1.5e-3, delta=2e-5)
            self.assertAlmostEqual(number(got["Period"]), .02, delta=2e-5)
            self.assertEqual(got["Servo"], "50%")
        self.s.feed(2, lambda i: i // 40 & 1)
        self.s.keys(*[0] * 60)
        self.assertEqual(self.s.text()["Servo"], "not servo")

    def test_infrared(self):
        dt = self.s.period(9)
        self.s.view(PULSE, 2)
        self.s.keys(NEXT, MORE, *[0] * 5)
        self.assertEqual(self.s.text()["note"], "Waiting for a remote")
        for ch, mark in ((2, 0), (0, 0), (0, 1)):                     # receiver module on C and A, photodiode on A
            at = levels(nec(0x04, 0x08, mark), dt)
            base = self.s.yn[0]
            f = at if ch else lambda i: base + 70 * at(i)
            self.s.put("Triggers", 0)
            self.s.feed(ch, lambda i: f(0), 0)                        # resting line
            self.s.feed(ch, f, 1)
            self.s.view(PULSE, (ch + 1) & 3, passes=1)
            self.s.view(PULSE, ch, passes=60)
            self.assertEqual(self.c.HostViewText().decode().count(NONE), 4)
            self.s.put("Triggers", 1)
            self.s.keys(*[0] * 20)
            got = self.s.text()
            self.assertEqual((got["Address"], got["Command"], got["Raw hex"]), ("4", "8", "F708FB04"), (ch, mark))
            self.assertEqual(ctypes.c_uint32.in_dll(self.c, "ChipTrg").value, mark, "trigger edge")

    def test_rc_both_ways(self):
        dt, tau = self.s.period(11), 470e-6
        for falling in (0, 1):
            rest = 100 * falling + self.s.yn[0] - 100
            self.s.feed(0, lambda i: rest, 0)

            def step(i):
                x = 0 if i < 1200 else 100 * (1 - math.exp(-(i - 1200) * dt / tau))
                return rest + (-x if falling else x)
            self.s.feed(0, step, 1)
            self.s.put("Triggers", 0)
            self.s.view(RC, tim=11, passes=30)
            if falling:
                self.s.keys(NEXT, MORE)
            self.s.keys(*[0] * 30)
            self.assertEqual(self.s.text()["Time constant"], NONE)
            self.s.put("Triggers", 1)
            self.s.keys(*[0] * 30)
            got = self.s.text()
            self.assertAlmostEqual(number(got["Time constant"]), tau, delta=tau * .03)
            self.assertAlmostEqual(number(got["C (t/R)"]), tau / 1e4, delta=tau / 1e4 * .03)

    def test_limits_count_and_beep(self):
        self.s.sine(0, 2000, 60, 11)
        self.s.view(LIMIT, 0, 11)
        self.assertEqual((self.s.text()["Passed"], self.s.text()["Failed"]), ("0", "0"))
        self.s.keys(NEXT, NEXT, MORE, MORE, MORE, NEXT, K3, *[LESS] * 5, NEXT, K3, *[MORE] * 5, *[0] * 40)
        got = self.s.text()
        self.assertEqual((got["Result"], got["Failed"], self.s.count("Beeps")), ("PASS", "0", 0))
        self.assertGreater(int(got["Passed"]), 5)
        self.s.sine(0, 2000, 80, 11)
        self.s.keys(*[0] * 40)
        self.assertEqual(self.s.text()["Result"], "FAIL")
        self.assertGreater(self.s.count("Beeps"), 0)
        self.s.sine(0, 2000, 200, 11)                                 # off scale: no reading, not counted
        self.s.keys(*[0] * 10)
        was = self.s.text()
        self.s.keys(*[0] * 40)
        self.assertEqual((was["Vpp"], was), (NONE, self.s.text()))

    def test_trend_logs_on_time_and_saves_on_a_key_only(self):
        self.s.sine(0, 2000, 30, 11)
        self.s.view(TREND, passes=0)
        self.s.put("Step", 50)
        self.s.keys(*[0] * 401)                                       # 20 s
        self.assertEqual(self.s.text()["Points"], "20")
        self.s.keys(*[NEXT] * 4)
        self.c.HostNav(2)                                             # Ch from the PC
        self.assertEqual(self.s.count("FileLen"), 0)
        self.s.keys(K3)
        size = self.s.count("FileLen")
        rows = bytes((ctypes.c_uint8 * size).in_dll(self.c, "FileData")).decode().split("\r\n")
        self.assertEqual(self.c.HostMessage(), b"Saved TREND007.CSV")
        self.assertEqual((rows[0], len(rows), rows[-1]), ("log_s,min_V,avg_V,max_V", 22, ""))
        t, low, avg, high = map(float, rows[20].split(","))
        self.assertEqual(t, 20)
        self.assertAlmostEqual(low, -.6, delta=.03)
        self.assertAlmostEqual(high, .6, delta=.03)
        self.assertAlmostEqual(avg, 0, delta=.03)
        self.s.keys(PREV, MORE)                                       # a filled log keeps its settings
        self.assertEqual((self.s.text()["Every_s"], self.c.HostMessage()), ("1", b"Clear the log to change this"))
        self.s.view(METER)
        self.s.view(TREND, passes=2)
        self.assertGreaterEqual(int(self.s.text()["Points"]), 20)     # survives other views

    # --- the scope behind it ---
    def test_scope_settings_and_capture_come_back(self):
        for tim, trg in ((11, 1), (7, 0)):
            self.c.HostSet(TIM, tim)
            self.c.HostSet(TRG, trg)
            self.s.keys(0, 0)
            was = self.settings()
            self.c.HostSet(RUN, 1)
            self.s.keys(0)
            chip = [self.s.count(n) for n in ("ChipTim", "ChipTrg", "ChipSrc", "ChipPre")]
            self.assertEqual(chip[:2], [tim, trg])
            for view in range(1, 9):
                self.s.view(view, tim=-1 if view in (XY, KEEP) else 9)
                self.assertEqual(self.settings(), was)
                self.s.view(0)
                self.assertEqual(self.settings(), was)
                self.assertEqual([self.s.count(n) for n in ("ChipTim", "ChipTrg", "ChipSrc", "ChipPre")],
                                 chip, f"view {view}")

    def test_battery_tick_does_not_disturb_the_trigger(self):
        self.s.view(RC, passes=10)
        starts = self.s.count("Starts")
        for _ in range(5):
            self.c.HostSet(BTY, self.c.HostGet(BTY))
            self.s.keys(0)
        self.assertEqual(self.s.count("Starts"), starts)

    def test_held_scope_record_is_read_not_replaced(self):
        self.s.sine(0, 2000, 60, 11)
        self.c.HostSet(TIM, 11)
        self.s.keys(*[0] * 5)
        self.s.view(METER)                                            # leaves a record at 200 us behind
        self.s.view(0)
        self.s.keys(*[0] * 5)
        self.c.HostSet(RUN, 0)
        self.s.keys(0)
        starts = self.s.count("Starts")
        for view, field in ((METER, "Freq"), (FFT, "Peak")):
            self.s.view(view, 0)
            self.assertEqual(self.s.text()["state"], "HOLD")
            self.assertAlmostEqual(number(self.s.text()[field]), 2000, delta=20)
        self.s.view(0)
        self.assertEqual(self.s.count("Starts"), starts)
        self.s.view(METER, 0)
        self.s.keys(K1, *[0] * 5)
        self.assertEqual((self.s.text()["state"], self.c.HostGet(RUN)), ("LIVE", 1))

    def test_run_key_holds_the_view_only(self):
        self.s.sine(0, 2000, 60, 11)
        self.s.view(METER, 0, 11)
        self.s.keys(K1, *[0] * 10)
        was = self.s.text()
        self.s.sine(0, 3000, 30, 11)
        self.s.keys(*[0] * 20)
        self.assertEqual((self.s.text(), was["state"], self.c.HostGet(RUN)), (was, "HOLD", 1))
        self.s.keys(K1, *[0] * 20)
        self.assertAlmostEqual(number(self.s.text()["Freq"]), 3000, delta=20)

    # --- drawing ---
    def test_closing_restores_every_layout(self):
        self.s.put("Triggers", 1)
        for large in (0, 1):
            self.c.HostLook(large, 0)
            for layout in range(4):
                self.c.HostLayout(layout)
                self.c.HostTrace(0)
                self.c.HostPage(9)
                self.s.keys(K2, 0, 0, 0)
                before = self.s.pixels()
                for view in range(1, 9):
                    self.s.view(view, passes=20)
                    self.assertNotEqual(self.s.pixels(), before)
                    self.s.view(0, passes=0)
                    self.c.HostTrace(0)                               # XY and persistence took new traces
                    self.s.keys(0, 0, 0)
                    self.assertTrue(self.s.pixels() == before, f"layout {layout} large {large} view {view}")

    def test_nothing_is_rewritten_without_a_change(self):
        self.s.put("Triggers", 1)
        self.s.feed(0, lambda i: self.s.yn[0] + (i >= 1200) * 80 * (1 - math.exp((1200 - i) / 60)), 1)
        for large in (0, 1):
            self.c.HostLook(large, 0)
            for view in (FFT, XY, METER, KEEP, PULSE, RC):
                self.s.view(view, passes=40)
                self.s.keys(K1, *[0] * 5) if view in (XY, KEEP) else None
                writes = self.s.count("Writes")
                self.s.keys(*[0] * 40)
                self.assertEqual(self.s.count("Writes"), writes, f"view {view}")
                self.s.keys(NEXT)                                     # two field boxes and the counter
                self.assertLessEqual(self.s.count("Writes") - writes, 2 * 97 * 37 + 400 * 44, f"view {view}")
                self.s.keys(K1) if view in (XY, KEEP) else None

    def test_parts_stay_in_their_boxes(self):
        self.s.put("Triggers", 1)
        self.s.sine(0, 2000, 90, 11)
        self.s.sine(1, 3000, 90, 11)
        for large in (0, 1):
            self.c.HostLook(large, 0)
            for view in range(1, 9):
                self.s.view(view, passes=70)
                self.s.keys(*[NEXT] * 7, MORE, *[0] * 10)
                lcd = self.s.pixels()
                for row in (20, 21, 59, 60, 213):
                    self.assertEqual(lcd[row * W * 2:(row + 1) * W * 2], bytes(W * 2), f"view {view} row {row}")

    # --- moving about ---
    def test_menu_goes_back_where_the_view_was_opened(self):
        self.s.keys(K2, PREV, PREV, MORE, K3, 0)                      # shelf card: XY
        self.assertEqual((self.s.text()["view"], self.c.HostOpen()), ("XY", FULL))
        self.s.keys(K2)
        self.assertEqual(self.c.HostOpen(), SHELF)
        self.s.keys(K2)
        self.assertEqual(self.c.HostOpen(), CLOSED)
        self.c.HostPage(5)
        self.s.keys(PREV, K3, 0)                                      # last row of Tools
        self.assertEqual(self.s.text()["view"], "XY")
        self.s.keys(K2)
        self.assertEqual((self.s.text()["view"], self.c.HostOpen()), ("none", FULL))
        self.s.keys(K3, 0)                                            # the same row is still chosen
        self.assertEqual(self.s.text()["view"], "XY")

    def test_every_field_turns_both_ways(self):
        for view in range(1, 9):
            self.s.view(view, passes=3)
            for _ in range(8):
                self.s.keys(LESS, 0, MORE, 0, MORE, 0, K3, 0, NEXT)
                self.s.view(view, passes=0)

    def test_remote_limits(self):
        for bad in ((9, -1, -1), (1, 2, -1), (7, 4, -1), (1, 0, 22), (2, 0, -1), (4, -1, 3), (8, 1, -1)):
            self.assertEqual(self.c.HostView(*bad), 0, bad)
        self.c.HostPage(10)
        self.assertEqual(self.c.HostOpen(), CLOSED)
        self.s.view(PULSE, 3, 8)
        self.assertEqual(self.s.text()["input"], "CH D")


if __name__ == "__main__":
    if not CC:
        print("SKIP:", NO_CC)
    sys.exit(0 if unittest.main(exit=False, verbosity=1).result.wasSuccessful() else 1)
