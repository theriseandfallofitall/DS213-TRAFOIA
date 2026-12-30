#!/usr/bin/env python3
"""Device-free tests of bode.py: the input guard and the measured gain."""
import math
import os
import shutil
import tempfile
import unittest

import bode
from ds213ctl import VALUES

FINE = bode.GATE                                    # ranges below this index are fine
DC = VALUES["CPA"].index("DC")


class Recorder(bode.SimScope):
    """A fake Scope that keeps the order of calls and checks each fine range."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.calls = []
        self.checked = {"A": False, "B": False}     # set by a good 0.5 V/div DC capture
        self.violations = []
        self.changed_at = 0                         # captures since the last change

    def set(self, item, value):
        self.calls.append(("set", item, value))
        if item in ("RNA", "RNB") and value < FINE and not self.checked[item[2]]:
            self.violations.append((item, value, self.items["FRQ"]))
        if item in ("FRQ", "OUT") and value != self.items[item]:
            self.checked = {"A": False, "B": False}
            if min(self.items["RNA"], self.items["RNB"]) < FINE:
                self.violations.append((item, "changed while on a fine range"))
        super().set(item, value)

    def position(self, ch, value):
        self.calls.append(("position", ch, value))
        super().position(ch, value)

    def capture_all(self):
        self.calls.append(("capture",))
        tracks = super().capture_all()
        for ch, (dc, peak, _) in zip("AB", self.circuit(bode.FREQS[min(self.items["FRQ"], 10)])):
            if self.items["RN" + ch] == bode.GATE and self.items["CP" + ch] == DC:
                pixels = tracks["CH" + ch]
                self.checked[ch] = (min(pixels) > 0 and max(pixels) < 200
                                    and dc - peak >= -3.05 and dc + peak <= 3.05)
        return tracks

    def ranges(self, item):
        return [c[2] for c in self.calls if c[0] == "set" and c[1] == item]


def sweep(scope, sleep=None):
    log = []
    rows = bode.Sweep(scope, sleep=sleep or (lambda _s: None)).run(report=log.append)
    return rows, log


def state(scope):
    return dict(scope.items), dict(scope.yn)


class Guard(unittest.TestCase):
    def test_coarsest_first_and_settings_restored(self):
        s = Recorder()
        before = state(s)
        sweep(s)
        self.assertEqual(s.calls[0], ("set", "RNA", 9))
        self.assertEqual(s.calls[1], ("set", "RNB", 9))
        first_capture = s.calls.index(("capture",))
        self.assertIn(("set", "CPA", DC), s.calls[:first_capture])
        self.assertIn(("set", "CPB", DC), s.calls[:first_capture])
        self.assertEqual(state(s), before)
        self.assertEqual(s.violations, [])

    def test_every_frequency_starts_coarse(self):
        s = Recorder()
        sweep(s)
        for index in range(1, len(bode.FREQS)):
            at = s.calls.index(("set", "FRQ", index))
            done = [c for c in s.calls[:at] if c[0] == "set" and c[1] in ("RNA", "RNB")]
            self.assertEqual({c[1]: c[2] for c in done}, {"RNA": 9, "RNB": 9}, index)

    def test_high_voltage_never_gets_a_fine_range(self):
        class High(Recorder):
            def circuit(self, freq):
                return (1.5, 1.35, 0), (0.0, 12.0, 0)       # an amplifier: +/-12 V out
        s = High()
        s.items["RNB"] = 2                                  # the user had 50 mV/div
        rows, log = sweep(s)
        self.assertEqual(s.violations, [])
        self.assertGreaterEqual(min(s.ranges("RNB")), FINE)
        self.assertEqual(s.items["RNB"], 9)                 # not restored, and said so
        self.assertTrue(any("was not restored" in line for line in log))
        self.assertAlmostEqual(rows[0]["gain_db"], 20 * math.log10(12 / 1.35), delta=0.3)

    def test_high_dc_hidden_by_ac_coupling_is_seen(self):
        class Offset(Recorder):
            def circuit(self, freq):
                return (1.5, 1.35, 0), (15.0, 0.05, 0)
        s = Offset()                                        # starts AC coupled
        s.items["RNB"] = 0
        sweep(s)
        self.assertGreaterEqual(min(s.ranges("RNB")), FINE)

    def test_overvoltage_only_at_one_frequency(self):
        class Resonant(Recorder):
            def circuit(self, freq):
                return (1.5, 1.35, 0), (0.0, 20.0 if freq == 1000 else 0.05, 0)
        s = Resonant()
        sweep(s)
        self.assertEqual(s.violations, [])
        self.assertLess(min(s.ranges("RNB")), FINE)          # fine elsewhere

    def test_small_signal_uses_a_fine_range_after_the_check(self):
        class Small(Recorder):
            def circuit(self, freq):
                return (1.5, 1.35, 0), (0.0, 0.03, 0)
        s = Small()
        rows, _ = sweep(s)
        self.assertEqual(s.violations, [])
        self.assertLess(min(s.ranges("RNB")), FINE)
        self.assertAlmostEqual(rows[3]["gain_db"], 20 * math.log10(0.03 / 1.35), delta=0.5)

    def test_flat_quiet_input_still_goes_through_the_half_volt_check(self):
        class Quiet(Recorder):
            def circuit(self, freq):
                return (1.5, 1.35, 0), (0.0, 0.0, 0)
        s = Quiet()
        s.random.gauss = lambda mean, sigma: 0.0
        sweep(s)
        self.assertEqual(s.violations, [])
        self.assertLess(min(s.ranges("RNB")), FINE)

    def test_reading_outside_the_limit_does_not_unlock_fine_ranges(self):
        s = Recorder()
        s.items.update(CPA=DC, CPB=DC, TIM=5, FRQ=4)
        s.circuit = lambda freq: ((1.5, 1.35, 0), (1.7, 1.6, 0))     # up to 3.3 V, on screen
        sw = bode.Sweep(s, sleep=lambda _s: None)
        for ch in (0, 1):
            sw.set_range(ch, bode.GATE)
            sw.set_position(ch, 15)
        a, b = sw.read()
        self.assertFalse(b.clipped)
        self.assertEqual(sw.safe, [True, False])
        with self.assertRaises(bode.SweepError):
            sw.set_range(1, FINE - 1)

    def test_fine_user_range_returns_after_a_check(self):
        s = Recorder()
        s.items.update(RNA=3, RNB=4)
        before = state(s)
        sweep(s)
        self.assertEqual(state(s), before)
        self.assertEqual(s.violations, [])

    def test_signal_that_jumps_on_a_fine_range_goes_back_to_coarse(self):
        class Jumps(Recorder):
            jumped = False

            def circuit(self, freq):
                return (1.5, 1.35, 0), (0.0, 12.0 if self.jumped else 0.03, 0)

            def capture_all(self):
                if self.items["RNB"] < FINE:
                    self.jumped = True
                    self.checked["B"] = False
                return super().capture_all()
        s = Jumps()
        sweep(s)
        self.assertEqual(s.violations, [])
        ranges = s.ranges("RNB")
        first_fine = next(i for i, r in enumerate(ranges) if r < FINE)
        self.assertEqual(ranges[first_fine + 1], 9)

    def test_restore_check_samples_even_if_the_user_had_hold(self):
        s = Recorder()
        s.items.update(RUN=0, RNA=3)
        sweep(s)
        last_frq = max(i for i, c in enumerate(s.calls) if c[:2] == ("set", "FRQ"))
        tail = s.calls[last_frq:]
        self.assertLess(tail.index(("set", "RUN", 1)), tail.index(("capture",)))
        self.assertEqual(s.items["RUN"], 0)

    def test_off_screen_at_10v_stops_the_sweep(self):
        class Huge(Recorder):
            def circuit(self, freq):
                return (1.5, 1.35, 0), (0.0, 80.0, 0)
        s = Huge()
        with self.assertRaises(bode.SweepError):
            sweep(s)
        self.assertEqual((s.items["RNB"], s.items["OUT"], s.items["CPB"]), (6, 3, 2))

    def test_an_output_that_was_on_stays_on(self):
        s = Recorder()
        s.gen = "NORMAL"
        _, log = sweep(s)
        self.assertEqual(s.gen, "NORMAL")
        self.assertFalse(any("now off" in line for line in log))

    def test_a_failed_read_does_not_end_the_restore(self):
        scope = bode.SimScope()
        before, real, seen = dict(scope.items), scope.get, []

        def get(item):
            if scope.gen == "NORMAL" and item == "OUT" and not seen:       # the first read of the restore
                seen.append(item)
                raise TimeoutError("lost")
            return real(item)
        scope.get = get
        log = []
        bode.Sweep(scope, sleep=lambda _s: None).run(report=log.append)
        self.assertEqual((seen, scope.gen), (["OUT"], "OFF"))
        self.assertTrue(any("OUT: lost" in line for line in log), log)
        self.assertEqual({k: v for k, v in scope.items.items() if k != "OUT"},
                         {k: v for k, v in before.items() if k != "OUT"})

    def test_error_in_mid_sweep_restores(self):
        for failure in (OSError("gone"), KeyboardInterrupt()):
            class Fails(Recorder):
                def capture_all(self):
                    if self.items["FRQ"] == 4:
                        raise failure
                    return super().capture_all()
            s = Fails()
            before = state(s)
            with self.assertRaises(type(failure)):
                sweep(s)
            self.assertEqual(state(s), before)
            self.assertEqual(s.gen, "OFF")                  # as it was: SET alone would leave OUT on
            after = [c for c in s.calls[max(i for i, c in enumerate(s.calls) if c == ("set", "FRQ", 4)):]
                     if c[0] == "set" and c[1] in ("RNA", "RNB")]
            self.assertIn(("set", "RNA", 9), after)
            self.assertIn(("set", "RNB", 9), after)

    def test_lost_scope_is_reported_not_hidden(self):
        class Dies(Recorder):
            def set(self, item, value):
                if getattr(self, "dead", False):
                    raise OSError("unplugged")
                super().set(item, value)

            def capture_all(self):
                self.dead = True
                raise OSError("unplugged")
        log = []
        with self.assertRaises(OSError):
            bode.Sweep(Dies(), sleep=lambda _s: None).run(report=log.append)
        self.assertTrue(any("coarse range A" in line for line in log))

    def test_set_range_refuses_unchecked(self):
        s = Recorder()
        with self.assertRaises(bode.SweepError):
            bode.Sweep(s).set_range(0, FINE - 1)
        self.assertEqual(s.calls, [])

    def test_waits_and_drops_a_capture_after_every_range_change(self):
        s = Recorder()

        def sleep(seconds):
            s.calls.append(("sleep", seconds))
        sweep(s, sleep)
        pending = False
        waits = captures = 0
        for call in s.calls:
            if call[0] == "set" and call[1] in ("RNA", "RNB"):
                waits = captures = 0
                pending = True
            elif call[0] == "sleep":
                self.assertGreaterEqual(call[1], 0.0)
                waits += call[1] >= 0.2 and not captures
            elif call[0] == "capture" and pending:
                self.assertGreaterEqual(waits, 1)
                captures += 1
                pending = captures < 2
        for i, call in enumerate(s.calls):                  # never a lone capture
            if call == ("capture",):
                self.assertIn(("capture",), (s.calls[i - 2], s.calls[i + 2]))

    def test_time_between_changes_stays_below_the_autosave_delay(self):
        s = Recorder()
        clock = [0.0, 0.0, 0.0]                             # now, last change, longest gap

        def sleep(seconds):
            clock[0] += seconds
        original = s.set

        def timed(item, value):
            if s.items[item] != value:
                clock[2] = max(clock[2], clock[0] - clock[1])
                clock[1] = clock[0]
            original(item, value)
        s.set = timed
        sweep(s, sleep)
        self.assertLess(clock[2], 2.5)
        self.assertGreater(clock[2], 0.2)


class Result(unittest.TestCase):
    def test_rc_low_pass(self):
        rows, _ = sweep(bode.SimScope(fc=1000))
        self.assertEqual([r["freq_hz"] for r in rows], bode.FREQS)
        for r in rows:
            want = -10 * math.log10(1 + (r["freq_hz"] / 1000) ** 2)
            self.assertAlmostEqual(r["gain_db"], want, delta=0.3, msg=r)

    def test_timebase_holds_two_periods(self):
        for f in bode.FREQS:
            self.assertGreaterEqual(12 * bode.T_DIV[bode.timebase_for(f)] * f, 2 - 1e-9)
            self.assertLess(12 * bode.T_DIV[bode.timebase_for(f)] * f, 5.1)

    def test_files(self):
        folder = tempfile.mkdtemp(prefix="ds213-")
        try:
            csv, png = os.path.join(folder, "b.csv"), os.path.join(folder, "b.png")
            try:
                import PIL  # noqa: F401
            except ImportError:
                self.skipTest("Pillow not installed")
            self.assertEqual(bode.main(["--simulate", "--csv", csv, "--png", png]), 0)
            with open(csv) as f:
                lines = f.read().splitlines()
            self.assertEqual(len(lines), 2 + len(bode.FREQS))
            self.assertIn("SIMULATED", lines[0])
            with open(png, "rb") as f:
                self.assertEqual(f.read(4), b"\x89PNG")
        finally:
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
