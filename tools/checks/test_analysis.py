#!/usr/bin/env python3
"""Run the firmware's analysis engine (Analysis.c) on the PC with synthetic data.

Builds the real source as a shared library with the host C compiler. Skips with a
clear message when there is no compiler. No hardware is used.
"""
import ctypes
import math
import random
import unittest
from ctypes import (byref, c_int, c_int32, c_uint8, c_uint16, c_uint32, c_uint64)

from host_build import CC, NO_CC, HostLib

OK, ARG, NO_SIGNAL, RANGE, TIMING, SHORT, CHECK, UNSETTLED = range(0, -8, -1)
N = 1024
NODATA = 255


class Peak(ctypes.Structure):
    _fields_ = [("bin", c_uint16), ("bin_q8", c_uint32), ("freq_mHz", c_uint64), ("level_cdB", c_int32)]


class Meter(ctypes.Structure):
    _fields_ = [("mean_q8", c_uint32), ("rms_q8", c_uint32), ("ac_rms_q8", c_uint32),
                ("period_q8", c_uint32), ("freq_mHz", c_uint64), ("duty_pm", ctypes.c_int16),
                ("pulses", c_uint16), ("min", c_uint8), ("max", c_uint8), ("pp", c_uint8)]


class Rect(ctypes.Structure):
    _fields_ = [("x", c_uint16), ("y", c_uint16), ("w", c_uint16), ("h", c_uint16)]


class Limit(ctypes.Structure):
    _fields_ = [("lo", c_int32), ("hi", c_int32), ("pass_", c_uint32), ("fail", c_uint32)]


class Point(ctypes.Structure):
    _fields_ = [("min", c_int32), ("avg", c_int32), ("max", c_int32)]


class Trend(ctypes.Structure):
    _fields_ = [("buf", ctypes.POINTER(Point)), ("cap", c_uint16), ("len", c_uint16), ("head", c_uint16)]


class Pwm(ctypes.Structure):
    _fields_ = [("high_us", c_uint32), ("min_us", c_uint32), ("max_us", c_uint32), ("period_us", c_uint32),
                ("duty_pm", ctypes.c_int16), ("pulses", c_uint16), ("servo", c_uint8)]


class Nec(ctypes.Structure):
    _fields_ = [("raw", c_uint32), ("addr", c_uint16), ("cmd", c_uint8), ("repeat", c_uint8)]


def buf(values):
    return (c_uint8 * len(values))(*values)


def sine(cycles, amp, n=N, mid=128.0, phase=0.3):
    return [min(255, max(0, round(mid + amp * math.sin(2 * math.pi * cycles * i / n + phase))))
            for i in range(n)]


@unittest.skipUnless(CC, NO_CC)
class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = HostLib("Analysis.c")
        cls.c = cls.lib.c

    @classmethod
    def tearDownClass(cls):
        del cls.c
        cls.lib.close()


class Spectrum(Base):
    def run_fft(self, samples, rate=1024000, range_db=80, cols=513, in_place=False):
        work = (c_int32 * N)()
        height = (c_uint8 * max(cols, 1))()
        peak = Peak()
        if in_place:
            ctypes.memmove(work, bytes(samples), N)
            src = ctypes.cast(work, ctypes.POINTER(c_uint8))
        else:
            src = buf(samples)
        self.assertEqual(self.c.an_spectrum(src, work, c_uint32(rate), range_db, height, cols, byref(peak)), OK)
        return list(height), peak

    def test_full_scale_sine_in_its_bin(self):
        h, p = self.run_fft(sine(100, 127))
        self.assertEqual(p.bin, 100)
        self.assertLess(abs(p.freq_mHz - 100000000), 100000)
        self.assertLessEqual(abs(p.level_cdB), 30)
        self.assertGreaterEqual(h[100], 198)
        self.assertLess(max(h[:95] + h[106:]), 200 * (80 - 45) / 80)     # 8-bit noise floor

    def test_level_follows_amplitude(self):
        h1, p1 = self.run_fft(sine(64, 100))
        h2, p2 = self.run_fft(sine(64, 10))
        self.assertLessEqual(abs((p1.level_cdB - p2.level_cdB) - 2000), 40)
        self.assertLessEqual(abs((h1[64] - h2[64]) - 50), 2)              # 20 dB of 80 = 50 px

    def test_two_tones(self):
        mix = [min(255, max(0, round(128 + 80 * math.sin(2 * math.pi * 50 * i / N) +
                                     20 * math.sin(2 * math.pi * 300 * i / N)))) for i in range(N)]
        h, p = self.run_fft(mix)
        self.assertEqual(p.bin, 50)
        self.assertLessEqual(abs((h[50] - h[300]) - 30), 2)               # 12 dB
        self.assertGreater(h[300], h[200] + 50)

    def test_between_bins_is_interpolated(self):
        for cycles in (37.25, 37.5, 37.8, 411.3):
            _, p = self.run_fft(sine(cycles, 100), rate=1024000)
            self.assertLess(abs(p.freq_mHz / 1e6 - cycles), 0.08, cycles)

    def test_dc_only_and_silence(self):
        for level in (0, 128, 255):
            h, p = self.run_fft([level] * N)
            self.assertEqual((p.bin, p.freq_mHz), (0, 0))
            self.assertEqual(max(h), 0)

    def test_clipped_square_shows_harmonics(self):
        h, p = self.run_fft([255 if (i // 32) % 2 == 0 else 0 for i in range(N)])
        self.assertEqual(p.bin, 16)
        self.assertEqual(h[16], 200)                        # fundamental 2 dB over full scale: held at the top
        self.assertGreater(p.level_cdB, 150)
        third = 255 / 2 * 4 / math.pi / 3
        self.assertLessEqual(abs(h[48] - (200 + 200 * 20 * math.log10(third / 128) / 80)), 2)

    def test_nyquist_extreme_does_not_overflow(self):
        h, _ = self.run_fft([255 if i & 1 else 0 for i in range(N)])
        self.assertEqual(h[512], 200)
        self.assertEqual(max(h[:500]), 0)

    def test_in_place_input(self):
        samples = sine(123, 90)
        self.assertEqual(self.run_fft(samples)[0], self.run_fft(samples, in_place=True)[0])

    def test_column_mapping(self):
        for cols in (1, 7, 360, 399, 700):
            h, _ = self.run_fft(sine(256, 120), cols=cols)
            best = max(range(cols), key=h.__getitem__)
            self.assertGreaterEqual(256, best * 513 // cols - 1, cols)
            self.assertLessEqual(256, max(best * 513 // cols, (best + 1) * 513 // cols - 1) + 1, cols)
            self.assertGreaterEqual(h[best], 190, cols)

    def test_bad_arguments(self):
        work, h = (c_int32 * N)(), (c_uint8 * 4)()
        s = buf([0] * N)
        self.assertEqual(self.c.an_spectrum(s, work, 1000, 0, h, 4, None), ARG)
        self.assertEqual(self.c.an_spectrum(None, work, 1000, 80, h, 4, None), ARG)
        self.assertEqual(self.c.an_spectrum(s, work, 1000, 80, None, 4, None), ARG)
        self.assertEqual(self.c.an_spectrum(s, work, 1000, 80, None, 0, None), OK)


class Traces(Base):
    def test_envelope(self):
        mn, mx = (c_uint8 * 3)(), (c_uint8 * 3)()
        self.c.an_env_reset(mn, mx, 3)
        self.assertTrue(all(a > b for a, b in zip(mn, mx)))
        for frame in ([10, NODATA, NODATA], [200, 0, NODATA], [50, NODATA, NODATA]):
            inter = [v for x in frame for v in (x, 99, 99, 99)]
            self.c.an_env_update(mn, mx, buf(inter), 4, 3)
        self.assertEqual((list(mn), list(mx)), ([10, 0, 255], [200, 0, 0]))

    def test_average(self):
        for shift in (1, 2, 3, 4):
            acc, out = (c_uint16 * 3)(), (c_uint8 * 3)()
            self.c.an_avg_reset(acc, 3)

            def push(values):
                self.assertEqual(self.c.an_avg_update(acc, buf(values), 1, out, 3, shift), OK)
                return list(out)
            self.assertEqual(push([0, 200, NODATA]), [0, 200, NODATA])
            self.assertEqual(push([160, NODATA, NODATA])[:2], [round(160 / (1 << shift)), 200])
            for _ in range(200):
                push([160, 40, NODATA])
            self.assertEqual(list(out), [160, 40, NODATA])        # settles exactly, both ways
        self.assertEqual(self.c.an_avg_update(acc, buf([1]), 1, out, 1, 0), ARG)
        self.assertEqual(self.c.an_avg_update(acc, buf([1]), 1, out, 1, 5), ARG)

    def test_xy(self):
        r = Rect(10, 20, 201, 101)
        px, py = (c_uint16 * 6)(), (c_uint16 * 6)()
        x = buf([0, 200, 100, NODATA, 50, 254])
        y = buf([0, 200, 100, 50, NODATA, 254])
        n = self.c.an_xy(x, y, 1, 6, byref(r), px, py)
        self.assertEqual(n, 4)
        self.assertEqual(list(zip(px[:n], py[:n])), [(10, 20), (210, 120), (110, 70), (210, 120)])
        self.assertEqual(self.c.an_xy(x, y, 1, 6, byref(Rect(0, 0, 0, 9)), px, py), 0)

    def test_maths(self):
        a, b = buf([100, 200, 0, NODATA, 150]), buf([100, 200, 0, 10, NODATA])

        def op(code):
            out = (c_uint8 * 5)()
            self.c.an_math(code, a, b, 1, 100, 50, 100, out, 5)
            return list(out)
        self.assertEqual(op(0), [150, 200, 0, NODATA, NODATA])      # A+B
        self.assertEqual(op(1), [50, 50, 50, NODATA, NODATA])       # A-B
        self.assertEqual(op(2), [100, 0, 200, NODATA, 50])          # -A, B not used


class Meters(Base):
    def meter(self, s, zero=128, hyst=4, rate=100000):
        m = Meter()
        self.assertEqual(self.c.an_meter(buf(s), len(s), zero, hyst, rate, byref(m)), OK)
        return m

    def test_sine(self):
        m = self.meter(sine(20.5, 100, n=4095))
        s = sine(20.5, 100, n=4095)
        self.assertLess(abs(m.mean_q8 / 256 - sum(s) / len(s)), 0.01)
        self.assertLess(abs(m.rms_q8 / 256 - 100 / math.sqrt(2)), 1)
        self.assertLess(abs(m.ac_rms_q8 / 256 - 100 / math.sqrt(2)), 1)
        self.assertEqual((m.min, m.max, m.pp), (28, 228, 200))
        self.assertAlmostEqual(m.freq_mHz / 1000, 100000 * 20.5 / 4095, delta=0.3)
        self.assertLess(abs(m.duty_pm - 500), 5)

    def test_square_duty_and_pulses(self):
        s = ([20] * 75 + [220] * 25) * 10 + [20] * 7
        m = self.meter(s, zero=20)
        self.assertEqual((m.pulses, m.duty_pm), (10, 250))
        self.assertEqual(m.freq_mHz, 1000000)
        self.assertEqual(m.period_q8, 100 * 256)
        self.assertEqual(m.rms_q8, round(math.sqrt(sum((v - 20) ** 2 for v in s) / len(s)) * 256 - 0.5))

    def test_noise_inside_hysteresis_adds_no_edges(self):
        rng = random.Random(1)
        s = [min(255, max(0, v + rng.randint(-3, 3))) for v in sine(5, 100, n=4000, phase=4.0)]
        m = self.meter(s, hyst=8)
        self.assertEqual(m.pulses, 5)
        self.assertAlmostEqual(m.period_q8 / 256, 800, delta=3)

    def test_flat_small_and_extremes(self):
        for s in ([0] * 4096, [255] * 65535, [127, 129] * 100):
            m = self.meter(s, zero=0)
            self.assertEqual((m.freq_mHz, m.duty_pm, m.pulses), (0, -1, 0))
        self.assertEqual(self.meter([255] * 65535, zero=0).rms_q8, 255 * 256)
        m = self.meter([0, 255] * 32767, zero=0)
        self.assertLessEqual(abs(m.ac_rms_q8 - 127.5 * 256), 1)
        self.assertEqual(self.meter([7]).pp, 0)
        self.assertEqual(self.c.an_meter(buf([1]), 0, 0, 1, 1, byref(Meter())), ARG)


class LimitsAndTrend(Base):
    def test_pass_fail(self):
        lim = Limit()
        self.c.an_limit_set(byref(lim), -5, 5)
        self.assertEqual([self.c.an_limit_check(byref(lim), v) for v in (-6, -5, 0, 5, 6, -2 ** 31)],
                         [0, 1, 1, 1, 0, 0])
        self.assertEqual((lim.pass_, lim.fail), (3, 3))
        lim.pass_ = 2 ** 32 - 1
        self.c.an_limit_check(byref(lim), 0)
        self.assertEqual(lim.pass_, 2 ** 32 - 1)

    def test_trend(self):
        store = (Point * 8)()
        t = Trend()
        self.c.an_trend_init(byref(t), store, 8)
        out = (Point * 16)()

        def read(cols):
            n = self.c.an_trend_read(byref(t), out, cols)
            return [(p.min, p.avg, p.max) for p in out[:n]]
        self.assertEqual(read(16), [])
        for i in range(3):
            self.c.an_trend_push(byref(t), i - 1, i, i + 1)
        self.assertEqual(read(16), [(-1, 0, 1), (0, 1, 2), (1, 2, 3)])
        for i in range(3, 13):
            self.c.an_trend_push(byref(t), i - 1, i, i + 1)
        self.assertEqual([p[1] for p in read(16)], list(range(5, 13)))
        self.assertEqual(read(2), [(4, 6, 9), (8, 10, 13)])
        self.assertEqual(len(read(3)), 3)
        self.assertEqual(read(0), [])
        big = 2 ** 31 - 1
        for _ in range(8):
            self.c.an_trend_push(byref(t), -big, big, big)
        self.assertEqual(read(1), [(-big, big, big)])


class RcTau(Base):
    def tau(self, s, t0):
        out = c_uint32()
        code = self.c.an_rc_tau(buf(s), len(s), t0, byref(out))
        return code, out.value / 256

    @staticmethod
    def step(tau, v0=20, v1=220, t0=100, n=4096):
        return [round(v0 if i <= t0 else v1 + (v0 - v1) * math.exp(-(i - t0) / tau)) for i in range(n)]

    def test_rising_and_falling(self):
        for tau in (5, 50, 500):
            for v0, v1 in ((20, 220), (220, 20), (100, 140)):
                code, got = self.tau(self.step(tau, v0, v1), 100)
                self.assertEqual(code, OK, (tau, v0, v1))
                self.assertAlmostEqual(got, tau, delta=max(0.5, tau * 0.04), msg=(tau, v0, v1))

    def test_no_result(self):
        self.assertEqual(self.tau([80] * 4096, 100)[0], NO_SIGNAL)
        self.assertEqual(self.tau(self.step(3000), 100)[0], UNSETTLED)          # still rising
        self.assertEqual(self.tau(self.step(0.2), 100)[0], TIMING)              # faster than sampling
        self.assertEqual(self.tau([min(255, v) for v in self.step(50, 20, 400)], 100)[0], RANGE)   # clipped
        self.assertEqual(self.tau([20] * 16, 0)[0], ARG)
        self.assertEqual(self.tau(self.step(5), 4090)[0], ARG)


class ServoPwm(Base):
    def pwm(self, s, ns):
        out = Pwm()
        return self.c.an_pwm(buf(s), len(s), ns, byref(out)), out

    def test_servo(self):
        s = [0] * 100 + ([1] * 150 + [0] * 1850) * 2            # 10 us samples: 1.5 ms / 20 ms
        code, p = self.pwm(s, 10000)
        self.assertEqual(code, OK)
        self.assertEqual((p.high_us, p.min_us, p.max_us, p.period_us, p.duty_pm, p.pulses, p.servo),
                         (1500, 1500, 1500, 20000, 75, 2, 1))

    def test_pwm_that_is_not_servo(self):
        code, p = self.pwm([1, 1] + ([0] * 25 + [1] * 75) * 5 + [0], 1000)   # first high is partial
        self.assertEqual(code, OK)
        self.assertEqual((p.high_us, p.period_us, p.duty_pm, p.pulses, p.servo), (75, 100, 750, 5, 0))

    def test_one_pulse_has_no_period(self):
        code, p = self.pwm([0] * 5 + [1] * 1000 + [0] * 5, 1000)
        self.assertEqual((code, p.high_us, p.period_us, p.duty_pm, p.servo), (OK, 1000, 0, -1, 1))

    def test_errors(self):
        self.assertEqual(self.pwm([0] * 100, 1000)[0], NO_SIGNAL)
        self.assertEqual(self.pwm([1] * 100, 1000)[0], NO_SIGNAL)
        self.assertEqual(self.pwm([1] * 10 + [0] * 10, 1000)[0], NO_SIGNAL)     # start not seen
        self.assertEqual(self.pwm([0, 1, 1, 0] * 10, 1000)[0], TIMING)
        self.assertEqual(self.pwm([0, 2, 0], 1000)[0], ARG)
        self.assertEqual(self.pwm([0, 1, 0], 0)[0], ARG)


def nec(data, ns=20000, mark=0, lead_space=4.5e-3, stretch=1.0, tail=3e-3, stop=True):
    """Demodulated NEC frame; data = the four bytes as sent."""
    seg = [(0, 2e-3), (1, 9e-3), (0, lead_space)]
    for byte in data:
        for k in range(8):
            seg += [(1, 562.5e-6), (0, 1687.5e-6 if byte >> k & 1 else 562.5e-6)]
    if stop:
        seg += [(1, 562.5e-6), (0, tail)]
    out, t, end = [], 0.0, 0.0
    for on, dur in seg:
        end += dur * stretch
        while t < end:
            out.append(mark if on else 1 - mark)
            t += ns * 1e-9
    return out


class InfraRed(Base):
    def decode(self, s, ns=20000, mark=0):
        out = Nec()
        return self.c.an_nec(buf(s), len(s), ns, mark, byref(out)), out

    def test_frames(self):
        for mark in (0, 1):
            for stretch in (0.9, 1.0, 1.1):
                code, f = self.decode(nec([0x04, 0xFB, 0x08, 0xF7], mark=mark, stretch=stretch), mark=mark)
                self.assertEqual((code, f.addr, f.cmd, f.repeat, f.raw), (OK, 4, 8, 0, 0xF708FB04))
        code, f = self.decode(nec([0x34, 0x12, 0xAA, 0x55]))        # extended address
        self.assertEqual((code, f.addr, f.cmd), (OK, 0x1234, 0xAA))

    def test_repeat(self):
        s = [1] * 100 + [0] * 450 + [1] * 113 + [0] * 28 + [1] * 100
        code, f = self.decode(s)
        self.assertEqual((code, f.repeat), (OK, 1))

    def test_noise_before_the_leader(self):
        code, f = self.decode([1] * 10 + [0] * 20 + [1] * 30 + nec([1, 254, 2, 253]))
        self.assertEqual((code, f.addr, f.cmd), (OK, 1, 2))

    def test_errors(self):
        good = nec([0x04, 0xFB, 0x08, 0xF7])
        self.assertEqual(self.decode([1] * 4000)[0], NO_SIGNAL)
        self.assertEqual(self.decode(good, mark=1)[0], NO_SIGNAL)
        self.assertEqual(self.decode(good[:len(good) // 2])[0], SHORT)
        self.assertEqual(self.decode(nec([0x04, 0xFB, 0x08, 0xF6]))[0], CHECK)
        bad = list(good)
        bad[800:860] = [0] * 60                                    # a mark held too long
        self.assertEqual(self.decode(bad)[0], TIMING)
        self.assertEqual(self.decode(good, ns=200000)[0], ARG)
        self.assertEqual(self.decode([3] * 10)[0], ARG)


if __name__ == "__main__":
    unittest.main()
