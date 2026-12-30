#!/usr/bin/env python3
"""Draw the feature pictures in docs/screenshots with the firmware's own code. No hardware.

Usage: python tools/screenshots/feature_shots.py [output folder]
Every signal is made up. Needs gcc, Pillow and, for the frequency response, matplotlib. It does not
touch the pictures taken from a real scope (docs/code.md lists which are which).
"""
import ctypes
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools" / "checks"), str(ROOT / "tools" / "usb_files")]
import make_usb_files  # noqa: E402
import render_layouts  # noqa: E402
import test_gen  # noqa: E402
from host_build import CC, NO_CC  # noqa: E402
from render_shelf import K3, MORE, NEXT  # noqa: E402
from render_views import FFT, KEEP, LIMIT, METER, PULSE, RC, TREND, XY, Bench, levels, nec  # noqa: E402

LINKS = "Mode IsOff Off On Start Fire Step Uses ModeName ParName ParText Error".split()
ITEMS = render_layouts.ITEMS
UART, SPI, I2C = range(3)
DEFINES = ("-DHOST_SHOTS", "-DK1_ACTp=0x0100", "-DKEYSBIT=0x0F", "-D__get_PRIMASK()=0", "-D__disable_irq()=",
           "-D__set_PRIMASK(x)=(void)(x)")               # the rest of Sys.h that Decode.c asks for
VIEW_KEY = 11                                            # text or hex, as in Decode.c


class Studio(Bench):
    """The simulated scope with the real decoder and the real generator."""

    def __init__(self, out):
        self.out = out
        test_gen.Modes.setUpClass()
        self.gen = test_gen.Modes()
        self.gen.setUp()
        super().__init__(("Decode.c", "SerialView.c"), DEFINES)

    def keys(self, *acts):
        link = (ctypes.c_void_p * len(LINKS)).in_dll(self.c, "GenLink")
        for i, name in enumerate(LINKS):
            link[i] = ctypes.cast(getattr(self.gen.c, "GenX" + name), ctypes.c_void_p).value
        super().keys(*acts)

    def close(self):
        super().close()
        self.gen.tearDown()

    def set(self, **items):
        for name, value in items.items():
            self.c.HostSet(ITEMS.index(name), value)

    def save(self, name, image=None):
        (image or self.image()).save(self.out / f"{name}.png", optimize=True)
        print(name)

    def decode(self, name, proto, passes, key=0):
        self.c.HostDecode(proto, passes, key)
        shot = (ctypes.c_uint16 * (400 * 240)).in_dll(self.c, "Shot")
        ctypes.memmove(self.lcd, shot, 400 * 240 * 2)
        self.save(name)

    def trace(self, volts):
        """volts(seconds) on channel A, 1 V/div, in the part of the plot above the cards."""
        dt = self.period(self.c.HostGet(ITEMS.index("TIM")))
        for x in range(361):
            self.c.HostPoint(x, 0, round(108 + 28 * volts(x * dt)))


def views(s):
    s.sine(0, 2000, 60, 11, offset=100 - s.yn[0])
    s.sine(1, 3000, 60, 11, offset=100 - s.yn[1])
    s.put("Triggers", 1)
    s.view(XY, passes=60)
    s.save("view-xy")
    s.set(CPA=1)
    s.sine(0, 2000, 60, 11, offset=20)
    s.view(METER, 0)
    s.save("view-meter")
    s.view(KEEP, passes=2)
    s.keys(K3)
    for k in range(12):
        s.sine(0, 2000, 30 + k, 11, noise=3)
        s.sine(1, 1000, 25, 11, noise=2, phase=k * .02)
        s.keys(*[0] * 3)
    s.save("view-persist")
    s.put("Triggers", 0)
    s.view(TREND, passes=2)
    s.put("Step", 100)
    for k in range(200):
        s.sine(0, 2000, 12, 11, offset=35 * math.sin(k / 17) + 10 * math.sin(k / 5))
        s.keys(*[0] * 10)
    s.put("Step", 20)
    s.save("view-trend")
    s.sine(0, 2000, 60, 11)
    s.view(LIMIT, 0)
    s.keys(*[NEXT] * 2, MORE, MORE, MORE, NEXT, K3, *[0x1000] * 5, NEXT, K3, *[MORE] * 5, *[0] * 40)
    s.save("view-limits")
    dt = s.period(10)
    s.feed(0, lambda i: s.yn[0] + (70 if i * dt % .02 < .0015 else 0))
    s.view(PULSE, 0)
    s.save("view-pulses")
    s.view(PULSE, 2)
    s.keys(NEXT, MORE, *[0] * 5)
    s.feed(2, levels(nec(0x04, 0x08), s.period(9)), 1)
    s.put("Triggers", 1)
    s.keys(*[0] * 60)
    s.save("view-infrared")
    dt = s.period(11)
    s.feed(0, lambda i: s.yn[0] + (0 if i < 1200 else 100 * (1 - math.exp(-(i - 1200) * dt / 47e-5))), 1)
    s.view(RC, tim=11, passes=200)
    s.save("view-rc")
    s.view(0)


def frame(data, unit):
    """UART 8N1 as (level, microseconds)."""
    out = [(1, 20 * unit)]
    for byte in data:
        out += [(0, unit), *((byte >> bit & 1, unit) for bit in range(8)), (1, 2 * unit)]
    return out + [(1, 10**9)]


def spi(pairs, us):
    """Lines (clock, MOSI, MISO, select) step by step."""
    steps = [(0, 0, 0, 1)] * 4
    for out, back in pairs:
        for bit in range(7, -1, -1):
            a, b = out >> bit & 1, back >> bit & 1
            steps += [(0, a, b, 0), (1, a, b, 0)]
    steps += [(0, 0, 0, 0), (0, 0, 0, 1)]
    return [levels([(row[n], us) for row in steps] + [(steps[-1][n], 10**9)], 1e-6) for n in range(4)]


def i2c(messages, us):
    """Lines (SCL, SDA); a message is (bytes, last one acknowledged)."""
    steps = [(1, 1)] * 4
    for data, answered in messages:
        steps += [(1, 1), (1, 0), (0, 0)]
        for k, byte in enumerate(data):
            bits = byte << 1 | (0 if answered or k < len(data) - 1 else 1)
            for bit in range(8, -1, -1):
                sda = bits >> bit & 1
                steps += [(0, sda), (1, sda), (0, sda)]
        steps += [(0, 0), (1, 0), (1, 1), (1, 1), (1, 1)]
    return [levels([(row[n], us) for row in steps] + [(1, 10**9)], 1e-6) for n in range(2)]


def decoders(s):
    s.put("Step", 5)
    s.put("Triggers", 1)
    tim, high = 13, 90
    dt = s.period(tim)
    s.set(TIM=tim, RNA=6, CPA=1)
    # a flash chip answers its identity, a BME280 sensor its chip number
    clock, mosi, miso, select = spi([(0x9F, 0xFF), (0, 0xEF), (0, 0x40), (0, 0x18)], 5)
    s.feed(2, lambda i: clock(i * dt * 1e6))
    s.feed(0, lambda i: s.yn[0] + high * mosi(i * dt * 1e6))
    s.feed(1, lambda i: s.yn[1] + high * miso(i * dt * 1e6))
    s.feed(3, lambda i: select(i * dt * 1e6))
    s.decode("decoder-spi", SPI, 120)
    scl, sda = i2c([((0xEC, 0xD0), True), ((0xED, 0x60), False)], 5)
    s.feed(2, lambda i: scl(i * dt * 1e6))
    s.feed(3, lambda i: sda(i * dt * 1e6))
    s.decode("decoder-i2c", I2C, 120)
    line, dt = levels(frame(b"T=21.5C H=48%\r\n", 1e6 / 9600), 1e-6), s.period(11)      # 9600 baud: 200 us/div
    s.feed(0, lambda i: s.yn[0] + high * line(i * dt * 1e6))
    s.decode("decoder-hex", UART, 200, VIEW_KEY)


def generator(s):
    beat = make_usb_files.SHAPES["heartbeat"]
    points = [beat(k / 400) for k in range(400)]
    low, span = min(points), max(points) - min(points)
    burst, carrier = 1.0 / 1000, 2 * math.pi
    ir = levels([(1 - v, us) for v, us in nec(4, 8)], 1e-6)
    text = levels(frame(b"DS213", 1e6 / 9600), 1e-6)

    def swept(t, start=100, stop=2000, time=.05):
        k = math.log(stop / start) / time
        return 1.5 + 1.3 * math.sin(carrier * start * (math.exp(k * (t % time)) - 1) / k)
    shots = (
        ("generator-burst", "burst 1000 5", 9, 3, lambda t: 3.0 * (.002 <= t < .007 and (t - .002) % burst < burst / 2)),
        ("generator-sweep", "sweep 100 2000 50", 7, 3, swept),
        ("generator-am", "am 1000 100 80", 8, 3,
         lambda t: 1.5 + .72 * (1 + .8 * math.sin(carrier * 100 * t)) * math.sin(carrier * 1000 * t)),
        ("generator-fm", "fm 1000 100 500", 8, 3,
         lambda t: 1.5 + 1.3 * math.sin(carrier * 1000 * t - 5 * math.cos(carrier * 100 * t))),
        ("generator-uart", "uart 9600 100 4453323133", 10, 2, lambda t: 3.0 * text(t * 1e6)),
        ("generator-infrared", "ir 4 8", 7, 2,
         lambda t: 3.0 * (ir(t * 1e6) and t * 38000 % 1 < .5)),
        ("generator-waveform", "user 200", 9, 2, lambda t: .2 + 2.6 * (beat(t * 200 % 1) - low) / span),
    )
    for name, command, tim, card, volts in shots:
        s.c.HostPage(0)
        s.keys(0)
        s.set(CPA=1, CPB=0, T3S=0, T4S=0, RNA=6, TIM=tim)
        s.keys(0, 0)
        s.gen.gen("OFF")
        s.gen.var("gNow").value += 10_000                # a one-shot before this one has ended
        reply = s.gen.gen(command.upper())
        if reply.startswith("ERR"):
            raise SystemExit(f"gen {command}: {reply}")
        s.trace(volts)
        s.c.HostPage(4)
        s.keys(0, *[NEXT] * card, 0)
        s.save(name)


def pages(s):
    s.c.HostPage(0)
    s.set(CPA=3, CPB=0, T3S=0, T4S=0, RNA=4, TIM=11)     # 0.2 V/div behind a x10 probe is 2 V/div
    s.keys(0, 0)
    s.trace(lambda t: 1.5 + 1.2 * math.sin(2 * math.pi * 1000 * t))
    s.c.HostPage(9)
    s.keys(0, NEXT, NEXT, 0)
    s.save("shelf-probe")
    s.c.HostLook(0, 0)
    for name, page, turns in (("page-tools", 5, 0), ("page-backup", 6, 7), ("page-probe", 8, 1)):
        s.c.HostPage(page)
        s.keys(0, *[NEXT] * turns, 0)
        s.save(name)
    s.c.HostLook(1, 0)
    s.c.HostPage(1)
    s.keys(0)
    s.save("settings-large")


def themes(out):
    screen = render_layouts.Screen()
    try:
        for n, name in enumerate(render_layouts.THEMES[1:], 1):
            raw = screen.run(["layout 0", f"theme {n}", *render_layouts.AB, "menu", "wave", "dump"])
            render_layouts.png(raw, out / f"theme-{name}.png", 1)
            print(f"theme-{name}")
    finally:
        screen.close()


def main():
    if not CC:
        sys.exit(NO_CC)
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    s = Studio(out)
    try:
        for part in (views, generator, decoders, pages):
            part(s)
    finally:
        s.close()
    themes(out)
    Image.open(ROOT / "release" / "LOGO.BMP").convert("RGB").save(out / "start-up.png", optimize=True)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, str(ROOT / "DS213-TRAFOIA" / "host" / "bode.py"), "--simulate",
                        "--csv", os.path.join(tmp, "bode.csv"), "--png", str(out / "bode.png")], check=True)


if __name__ == "__main__":
    main()
