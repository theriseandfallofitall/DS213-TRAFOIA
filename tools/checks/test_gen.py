#!/usr/bin/env python3
"""Run the extra generator modes (GenMath.c, GenX.c) on the PC. No hardware.

The register checks prove what the firmware writes, not what comes out of the socket.
"""
import ctypes
import math
import mmap
import os
import sys
import unittest

from host_build import CC, NO_CC, ROOT, HostLib

# GenX.c names one BIOS header outside its own folder; gcc and clang both search CPATH
os.environ["CPATH"] = os.path.join(ROOT, "DS213-TRAFOIA", "Program", "PUBLIC")

u32 = ctypes.c_uint32
LO, HI = 273, 3822
CLOCK = 72_000_000


class Timer(ctypes.Structure):
    _fields_ = [("psc", u32), ("count", u32), ("err", u32)]


@unittest.skipUnless(CC, NO_CC)
class Maths(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = HostLib("GenMath.c")
        cls.c = cls.lib.c
        for name in ("GmTimerFor", "GmCentiHz", "GmDuty", "GmAnalogPlan", "GmTraceClocks", "GmMilliVolt",
                     "GmSweepQ8", "GmNecCode"):
            getattr(cls.c, name).restype = u32
        for name in ("GmSin", "GmShape", "GmUser", "GmAm", "GmFm"):
            getattr(cls.c, name).restype = ctypes.c_int16
        for name in ("GmCode", "GmLevel", "GmNecSegment"):
            getattr(cls.c, name).restype = ctypes.c_uint16
        cls.c.GmTrace.restype = cls.c.GmModPlan.restype = ctypes.c_uint8

    @classmethod
    def tearDownClass(cls):
        del cls.c
        cls.lib.close()

    def square(self, hz):
        t = Timer()
        self.c.GmTimerFor(CLOCK, hz, 8, 8, ctypes.byref(t))
        return t

    def test_square_frequencies(self):
        for hz in [*range(1, 400), 440, 999, 1000, 12345, 38000, 99999, 100000, 700001, 1000000, 3333333, 8000000]:
            t = self.square(hz)
            self.assertTrue(1 <= t.psc <= 65536 and 8 <= t.count <= 65536, hz)
            best = CLOCK / max(1, round(CLOCK / hz))        # what one 32-bit counter could do
            limit = max(abs(best - hz) / hz, 1e-5) * 1.01
            self.assertLessEqual(abs(CLOCK / t.psc / t.count - hz) / hz, limit, hz)
        self.assertEqual((self.square(8000000).psc, self.square(8000000).count), (1, 9))
        for hz in (1, 10, 50, 1000, 100000, 1000000):
            t = self.square(hz)
            self.assertEqual(t.psc * t.count * hz, CLOCK)

    def test_duty_keeps_four_counts_each_way(self):
        for hz in (1, 1000, 100000, 1000000, 4000000, 8000000):
            count = self.square(hz).count
            for duty in range(1, 100):
                high = self.c.GmDuty(count, duty)
                self.assertTrue(4 <= high <= count - 4)
                if count >= 400:
                    self.assertAlmostEqual(high / count * 100, duty, delta=0.13)

    def test_analog_plans_respect_one_megasample(self):
        for hz in [*range(1, 300), 440, 1000, 4999, 7777, 12345, 19999, 20000, 33333, 50000]:
            t = Timer()
            n = self.c.GmAnalogPlan(hz, ctypes.byref(t))
            total = t.psc * t.count
            self.assertTrue(20 <= n <= 200 and total >= 72, hz)
            self.assertLess(abs(CLOCK / total / n - hz) / hz, 0.007, hz)
        self.assertEqual(self.c.GmAnalogPlan(20000, ctypes.byref(t)), 50)
        self.assertEqual(self.c.GmAnalogPlan(50000, ctypes.byref(t)), 20)

    def test_codes_never_leave_the_safe_range(self):
        for amp in range(0, 2601, 100):
            for mid in range(200, 2801, 100):
                for s in (-32767, 0, 32767):
                    self.assertTrue(LO <= self.c.GmCode(s, amp, mid) <= HI)
        self.assertEqual((self.c.GmLevel(200), self.c.GmLevel(2800)), (273, 3822))
        self.assertEqual(self.c.GmMilliVolt(self.c.GmLevel(1234)), 1234)
        self.assertEqual((self.c.GmCode(-32767, 2600, 1500), self.c.GmCode(32767, 2600, 1500)), (273, 3822))

    def test_shapes(self):
        for i in range(0, 65536, 97):
            self.assertAlmostEqual(self.c.GmSin(i), 32767 * math.sin(i * math.tau / 65536), delta=4)
        self.assertEqual((self.c.GmShape(1, 0), self.c.GmShape(1, 32768), self.c.GmShape(2, 0)), (-32767, 32767, -32767))
        cycle = (ctypes.c_uint16 * 100)(*[205] * 50 + [3890] * 50)
        self.assertEqual((self.c.GmUser(cycle, 100, 10000, 205, 3890), self.c.GmUser(cycle, 100, 40000, 205, 3890)),
                         (-32767, 32767))

    def test_modulation(self):
        n, pts, t = u32(), u32(), Timer()
        plan = lambda f, m, d: self.c.GmModPlan(f, m, d, ctypes.byref(n), ctypes.byref(pts), ctypes.byref(t))
        self.assertTrue(plan(1000, 100, 0))
        self.assertEqual((n.value, pts.value), (10, 360))
        env = [abs(self.c.GmAm(i, 360, 10, 100)) for i in range(360)]
        self.assertGreater(max(env[60:120]), 32000)
        self.assertLess(max(env[262:278]), 700)
        self.assertTrue(plan(1000, 100, 500))
        for i in range(360):
            phase = 10 * i / 360 + 5 / math.tau * math.sin(math.tau * i / 360)
            self.assertAlmostEqual(self.c.GmFm(i, 360, 10, 1000, 500), 32767 * math.sin(math.tau * phase), delta=40)
        for bad in ((1000, 1, 0), (1000, 900, 0), (1000, 100, 1000), (1000, 40, 900)):
            self.assertFalse(plan(*bad), bad)
        for f in (1, 50, 1000, 7000, 20000):
            for ratio in (2, 5, 10, 30):
                if f >= ratio and plan(f, f // ratio, 0):
                    self.assertGreaterEqual(t.psc * t.count, 72)
                    self.assertLess(abs(CLOCK * n.value / (t.psc * t.count * pts.value) - f) / f, 0.007)

    def test_sweep(self):
        s = (ctypes.c_uint32 * 8)()
        psc, arr = ctypes.c_uint16(), ctypes.c_uint16()
        for a, b in ((1, 20000), (20000, 1), (100, 10000), (500, 500)):
            points = min(100, 1000000 // max(a, b))
            for log in (0, 1):
                self.c.GmSweepInit(s, a, b, 1000, log, points)
                for k in (0, 1, 250, 500, 999):
                    want = a * (b / a) ** (k / 1000) if log else a + (b - a) * k / 1000
                    got = self.c.GmSweepQ8(s, k) / 256
                    self.assertAlmostEqual(got, want, delta=want * 5e-4 + 0.01)
                    self.c.GmSweepTimer(s, k, ctypes.byref(psc), ctypes.byref(arr))
                    total = (psc.value + 1) * (arr.value + 1)
                    self.assertGreaterEqual(total, 72)
                    self.assertAlmostEqual(CLOCK / total / points, want, delta=want * 0.008 + 0.01)

    def test_pulse_width(self):
        t, high = Timer(), u32()
        for us in (1, 2, 10, 100, 902, 903, 12345, 1000000):
            self.c.GmPulsePlan(us, ctypes.byref(t), ctypes.byref(high))
            self.assertTrue(4 <= high.value <= t.count - 4 and t.count <= 65536 and t.psc <= 65536)
            self.assertAlmostEqual(high.value * t.psc / 72, us, delta=us * 1e-4)

    def test_trace_replay(self):
        px = [255] * 3 + [20 + i % 100 for i in range(354)] + [255] * 3
        src, out = (ctypes.c_uint8 * 1440)(*[v for p in px for v in (p, 1, 2, 3)]), (ctypes.c_uint16 * 360)()
        self.assertEqual(self.c.GmTrace(src, 4, 360, out, 2000, 1500), 1)
        self.assertEqual((out[0], out[3], out[359]), (out[3], self.c.GmLevel(500), out[356]))
        self.assertAlmostEqual(max(out), self.c.GmLevel(2500), delta=1)
        self.assertEqual(self.c.GmTrace((ctypes.c_uint8 * 1440)(*[255] * 1440), 4, 360, out, 2000, 1500), 0)
        self.assertEqual([self.c.GmTraceClocks(i) for i in (0, 1, 2, 9, 12, 21)], [2400000, 1200000, 480000, 2400, 240, 72])

    def test_nec_frame(self):
        code = self.c.GmNecCode(0x04, 0x08)
        self.assertEqual(code, 0xF708FB04)
        seg = [self.c.GmNecSegment(code, i) for i in range(67)]
        bits = [seg[3 + 2 * i] > 1000 for i in range(32)]
        self.assertEqual(sum(b << i for i, b in enumerate(bits)), code)
        self.assertEqual((seg[:3], seg[66], self.c.GmNecCode(0x1234, 5) & 0xFFFF), ([9000, 4500, 560], 560, 0x1234))
        self.assertEqual(sum(seg), 9000 + 4500 + 33 * 560 + 16 * 1690 + 16 * 560)

    def test_dial_steps(self):
        step = lambda v, n: self.c.GmStep(v, n, 1, 8000000)
        self.assertEqual([step(1000, 1), step(1000, -1), step(990, 1), step(9, 1), step(1, -1), step(8000000, 5),
                          step(1234, 1), step(1234, -1)], [1100, 990, 1000, 10, 1, 8000000, 1300, 1200])


PATH = {"none": 0x40400, "digital": 0x40B00, "analog": 0x00400}


@unittest.skipUnless(CC, NO_CC)
class Modes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        size = 0x23000
        if os.name == "nt":
            alloc = ctypes.windll.kernel32.VirtualAlloc
            alloc.restype, alloc.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_size_t, u32, u32]
            got = alloc(0x40000000, size, 0x3000, 4)
        else:
            fn = ctypes.CDLL(None, use_errno=True).mmap
            fn.restype, fn.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int,
                                                        ctypes.c_int, ctypes.c_long]
            got = fn(0x40000000, size, mmap.PROT_READ | mmap.PROT_WRITE,
                     mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS, -1, 0)
        if got != 0x40000000:
            raise unittest.SkipTest("the peripheral addresses are taken in this process")

    def setUp(self):
        ctypes.memset(0x40000000, 0, 0x23000)
        self.lib = HostLib(os.path.join(os.path.dirname(os.path.abspath(__file__)), "gen_host.c"))
        self.c = self.lib.c
        for name in ("Mode", "IsOff", "Busy", "Start", "Fire", "Put", "Uses", "Keeps", "Tick", "NoticeDue"):
            getattr(self.c, "GenX" + name).restype = ctypes.c_uint8
        self.reg(0x40021004, 0x400)                          # APB1 = 36 MHz
        self.reg(0x40000020, 0x300)                          # TIM2 as the BIOS leaves it
        self.reg(0x40001400, 0x85)
        self.c.GenXBoot()

    def tearDown(self):
        del self.c
        self.lib.close()

    def reg(self, address, value=None):
        cell = u32.from_address(address)
        if value is not None:
            cell.value = value
        return cell.value

    def gen(self, text=""):
        out = ctypes.create_string_buffer(116)
        self.c.GenXCommand(b" " + text.encode() if text else b"", out, 116)
        return out.value.decode()

    def path(self):
        return next(k for k, v in PATH.items() if v == self.reg(0x40010800) & 0xF0F00)

    def var(self, name, kind=u32):
        return kind.in_dll(self.c, name)

    def buf(self, n):
        return list((ctypes.c_uint16 * 360).in_dll(self.c, "WfBuf"))[:n]

    def test_starts_off_and_stays_off(self):
        self.assertEqual((self.gen(), self.path(), self.c.GenXIsOff()), ("GEN OFF 0 0 0 0 0 0", "none", 1))
        for _ in range(3):                                   # redraws, menus, decoder exit
            self.c.GenApply()
            self.c.GenXTick()
        self.assertEqual((self.var("gNormal").value, self.path()), (0, "none"))
        self.reg(0x40010800, PATH["analog"])                 # calibration borrowed the DAC
        self.c.GenApply()
        self.assertEqual(self.path(), "none")

    def test_change_set_and_on_start_the_normal_generator(self):
        menu = (ctypes.c_uint16 * 26).in_dll(self.c, "Menu")
        menu[12] = 3
        self.c.GenApply()
        self.assertEqual((self.var("gNormal").value, self.c.GenXMode()), (1, 0))
        self.gen("OFF"); self.c.GenXRelease(); self.c.GenApply()       # SET with the same value
        self.assertEqual(self.var("gNormal").value, 2)
        self.gen("OFF")
        self.assertEqual(self.gen("ON"), "GEN ON 0 0 0 0 0 0")
        self.assertEqual(self.var("gNormal").value, 3)
        self.assertEqual((self.reg(0x40000028), self.reg(0x4000002C), self.reg(0x4000003C)), (71, 999, 500))
        self.c.GenXTick()
        self.assertEqual(self.c.GenXTick(), 0)

    def test_square_and_servo(self):
        self.assertEqual(self.gen("SQR 12345 25"), "GEN SQR 1234568 250 0 3000 0 0")
        self.assertEqual(self.path(), "digital")
        self.assertEqual(self.gen("SQR 8000000"), "GEN SQR 800000000 444 0 3000 0 0")
        self.assertEqual(self.gen("SERVO 1500"), "ERR gen confirm")
        self.assertEqual(self.gen("SERVO 1500 1"), "GEN SERVO 5000 75 0 3000 1500 0")
        self.assertEqual(self.gen("SERVO 2500"), "GEN SERVO 5000 125 0 3000 2500 0")
        self.assertEqual((self.reg(0x40000028), self.reg(0x4000002C), self.reg(0x4000003C)), (71, 19999, 2500))

    def test_analog_modes_stay_in_range(self):
        for text in ("SINE 1000", "TRI 1000 2600 2800", "SAW 50000", "USER 1000", "NOISE 1000", "DC 200", "DC 2800",
                     "AM 1000 100 80", "FM 1000 100 500", "SWEEP 100 10000 1000 1", "SINE 1 1000 700"):
            reply = self.gen(text)
            self.assertTrue(reply.startswith("GEN " + text.split()[0]), (text, reply))
            self.assertEqual(self.path(), "analog")
            n = self.reg(0x40020448) if not text.startswith("DC") else 1
            self.assertTrue(all(LO <= v <= HI for v in self.buf(n)), text)
            self.assertEqual(self.reg(0x40020444), int(not text.startswith("DC")))
            self.assertGreaterEqual((self.reg(0x40001428) + 1) * (self.reg(0x4000142C) + 1), 72)
        self.assertEqual(self.gen("SINE 1000 1000 1000").split()[4:6], ["500", "1500"])

    def test_burst_ends_low_and_waits_for_fire(self):
        self.assertEqual(self.gen("BURST 1000 3 50"), "GEN BURST 100000 500 0 3000 3 1")
        self.assertEqual(self.buf(4), [18000, 18000, 18000, 0])
        self.assertEqual((self.reg(0x40020020), self.gen("FIRE")), (3, "ERR gen busy"))
        self.var("gNow").value += 100
        self.assertEqual(self.gen("FIRE").split()[-1], "1")
        self.var("gNow").value += 100
        self.assertEqual(self.gen("PULSE 100"), "GEN PULSE 0 0 0 3000 100000 1")
        self.assertEqual(self.buf(2), [7200, 0])
        self.assertEqual(self.gen("OFF"), "GEN OFF 0 0 0 0 0 0")
        self.assertEqual(self.path(), "none")

    def test_uart_uses_the_transmitter_only(self):
        self.assertEqual(self.gen("UART 9600 0 5355"), "GEN UART 0 0 0 3000 9600 1")
        self.assertEqual((self.reg(0x4000440C), self.reg(0x40004410), self.reg(0x40004414)), (0x2008, 0, 0x80))
        self.assertEqual((self.reg(0x40004408), self.reg(0x40000020), self.reg(0x40020084)), (3750, 0x200, 2))
        self.var("gNow").value += 100
        self.assertEqual(self.gen("UART 115200 10 5355").split()[-1], "0")
        self.assertEqual(self.var("gIrq").value, 1)
        self.reg(0x40020084, 0)
        self.c.TIM6_IRQHandler()
        self.assertEqual(self.reg(0x40020084), 2)
        self.gen("OFF")
        self.assertEqual((self.reg(0x4000440C), self.reg(0x40000020), self.var("gIrq").value), (0, 0x300, 0))

    def test_infrared_gate(self):
        self.gen("IR 4 8")
        seen = []
        for _ in range(68):
            self.c.TIM6_IRQHandler()
            seen.append((self.reg(0x4000003C) > 0, self.reg(0x4000102C) + 1))
        self.assertEqual(seen[:4], [(True, 9000), (False, 4500), (True, 560), (False, 560)])
        self.assertEqual(seen[66:], [(True, 560), (False, 40000)])
        self.assertEqual(self.c.GenXBusy(), 1)
        self.c.TIM6_IRQHandler()
        self.assertEqual((self.c.GenXBusy(), self.reg(0x4000003C)), (0, 0))

    def test_trace(self):
        track = (ctypes.c_uint8 * 1444).in_dll(self.c, "Track")
        for i in range(1444):
            track[i] = 255
        self.assertEqual(self.gen("TRACE 0"), "ERR gen no trace")
        self.assertEqual(self.path(), "none")
        for i in range(360):
            track[i * 4] = 50 + i % 60
        (ctypes.c_uint16 * 26).in_dll(self.c, "Menu")[10] = 9          # 1 ms/div: 12 ms
        self.gen("OFF")
        self.assertEqual(self.gen("TRACE 0").split()[2], "8333")
        self.assertEqual(self.gen("TRACE 0 1000").split()[2], "100000")

    def test_refusals_change_nothing(self):
        self.gen("SINE 1000 1000 1000")
        before = self.gen()
        for text, why in (("SINE", "number"), ("SINE 50001", "range"), ("SINE 0", "range"), ("SQR 8000001", "range"),
                          ("SQR 1000 0", "range"), ("SQR 1000 100", "range"), ("SQR 1000 x", "number"),
                          ("SQR 1000 50 7", "number"), ("SQR -5", "number"), ("DC 199", "range"), ("DC 2801", "range"),
                          ("SERVO 499 1", "range"), ("SERVO 2501 1", "range"), ("BURST 1000 360", "range"),
                          ("BURST 1000001 2", "range"), ("SWEEP 1 20001 100", "range"), ("AM 1000 1", "does not fit"),
                          ("UART 9600 0", "text"), ("UART 9600 0 5", "text"), ("UART 9600 0 " + "55" * 41, "text"),
                          ("UART 100 0 55", "range"), ("IR 1", "number"), ("WS2812 1", "mode"), ("FIRE", "mode"),
                          ("SINE 99999999999", "number"), ("OFF 1", "number")):
            self.assertEqual(self.gen(text), "ERR gen " + why, text)
            self.assertEqual(self.gen(), before, text)

    def test_unknown_bios_touches_no_register(self):
        self.gen("OFF")
        self.c.WrongBios(1)
        before = ctypes.string_at(0x40000000, 0x23000)
        for text in ("SQR 1000", "SINE 1000", "SERVO 1500 1", "UART 9600 0 55", "IR 1 1", "PULSE 5"):
            self.assertEqual(self.gen(text), "ERR gen hardware not recognised")
        self.assertEqual(ctypes.string_at(0x40000000, 0x23000), before)

    def test_sleep_and_calibration_switch_off(self):
        self.gen("ON")
        self.var("PD_Cnt", ctypes.c_uint16).value = 0
        self.c.GenXTick()
        self.assertEqual(self.c.GenXIsOff(), 0)              # on USB power it stays awake
        self.var("gVin", ctypes.c_uint8).value = 0
        self.c.GenXTick()
        self.assertEqual((self.c.GenXIsOff(), self.path()), (1, "none"))
        self.var("PD_Cnt", ctypes.c_uint16).value = 100
        self.gen("SINE 1000")
        self.c.GenXCalibrate()
        self.assertEqual(self.c.GenXIsOff(), 1)

    def test_values_can_be_dialled_before_a_mode_runs(self):
        OFF, SINE, DC, FREQ = 1, 3, 8, 0
        for running in (OFF, DC):
            self.assertEqual(self.c.GenXStart(running), 0)
            self.assertEqual(self.c.GenXPut(FREQ, 1000), 0)
            self.c.GenXStep(SINE, FREQ, 1)
            self.assertEqual((self.c.GenXGet(FREQ), self.c.GenXMode()), (1100, running))   # starts nothing
        self.assertEqual(self.c.GenXPut(FREQ, 50000), 0)
        self.c.GenXStep(SINE, FREQ, 1)
        self.assertEqual(self.c.GenXGet(FREQ), 50000)                                       # the mode's own limit
        self.assertEqual(self.c.GenXStart(SINE), 0)

    def test_another_modes_card_does_not_touch_the_running_one(self):
        SQR, SINE, FREQ = 2, 3, 0
        self.assertEqual(self.c.GenXPut(FREQ, 1000), 0)
        self.assertEqual(self.c.GenXStart(SINE), 0)
        AMP = self.c.GenXUses(SINE, 1)
        for _ in range(30):
            self.c.GenXStep(SQR, FREQ, 5)
        self.assertGreater(self.c.GenXGet(FREQ), 50000)
        self.c.GenXStep(SINE, AMP, -1)
        self.assertEqual((self.c.GenXGet(FREQ), self.gen().split()[2]), (1000, "100000"))

    def test_menu_calls(self):
        text = ctypes.create_string_buffer(24)
        self.assertEqual(self.c.GenXStart(2), 0)
        self.assertEqual((self.c.GenXNoticeDue(), self.c.GenXNoticeDue()), (1, 0))
        self.c.GenXStep(2, 0, 1)
        self.assertEqual((self.c.GenXGet(0), self.gen().split()[2]), (1100, "109999"))
        self.assertEqual((self.c.GenXPut(0, 0), self.c.GenXPut(1, 25)), (3, 0))
        self.c.GenXParText(0, text, 24)
        self.assertEqual(text.value, b"1100 Hz")
        self.assertEqual([self.c.GenXUses(2, i) for i in range(3)], [0, 1, self.c.GenXUses(0, 0)])


if __name__ == "__main__":
    if not CC:
        print("SKIP:", NO_CC)
    sys.exit(0 if unittest.main(exit=False, verbosity=1).result.wasSuccessful() else 1)
