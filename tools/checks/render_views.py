#!/usr/bin/env python3
"""Draw the scope's analysis views on the PC with the firmware's own code. No hardware.

Usage: python tools/checks/render_views.py [output folder]
Writes views-normal.png and views-large.png at twice the LCD size
(default: DS213-TRAFOIA/build/views/, which git ignores). Needs gcc and Pillow.
"""
import ctypes
import math
import os
import random
import sys

from host_build import CC, NO_CC, ROOT
from render_shelf import K1, K2, K3, LESS, MORE, NEXT, PREV, Scope, sheet

FFT, XY, METER, KEEP, TREND, LIMIT, PULSE, RC = range(1, 9)
N = 4096


class Bench(Scope):
    """The menu host plus a capture chip that hands out synthetic records."""

    def __init__(self, *build):
        super().__init__(*build)
        self.records = (ctypes.c_uint8 * (2 * 4 * N)).in_dll(self.c, "Record")
        self.yn = [self.c.HostYn(ch) for ch in range(4)]
        self.put("Live", 1)
        self.put("Step", 20)
        for ch in range(4):
            self.feed(ch, lambda i, z=self.yn[ch] if ch < 2 else 1: z)

    def close(self):
        self.records = None
        super().close()

    def put(self, name, value):
        ctypes.c_uint32.in_dll(self.c, name).value = value

    def feed(self, ch, f, bank=None):
        """f(sample number) -> 0..255 (A, B) or 0/1 (C, D); bank 0 untriggered, 1 triggered."""
        data = bytes(max(0, min(255, round(f(i)))) for i in range(N))
        for b in (0, 1) if bank is None else (bank,):
            ctypes.memmove(ctypes.addressof(self.records) + (b * 4 + ch) * N, data, N)

    def period(self, tim):
        """Sample period in seconds."""
        return self.c.HostPeriod(tim) * 1e-8

    def sine(self, ch, freq, amplitude, tim, offset=0, noise=0, phase=0.0):
        rnd, dt = random.Random(ch), self.period(tim)
        self.feed(ch, lambda i: self.yn[ch] + offset + amplitude * math.sin(2 * math.pi * freq * i * dt + phase)
                  + rnd.uniform(-noise, noise))

    def view(self, n, ch=-1, tim=-1, passes=12):
        if not self.c.HostView(n, ch, tim):
            raise AssertionError(f"view {n} {ch} {tim} refused")
        self.keys(*[0] * passes)

    def text(self):
        return dict(row.split("=", 1) for row in self.c.HostViewText().decode().splitlines())


def nec(addr, cmd, mark=0):
    """Line levels as (level, microseconds), idle first."""
    raw = addr | (addr ^ 255) << 8 | cmd << 16 | (cmd ^ 255) << 24
    out = [(1 - mark, 900), (mark, 9000), (1 - mark, 4500)]
    for bit in range(32):
        out += [(mark, 560), (1 - mark, 1690 if raw >> bit & 1 else 560)]
    return out + [(mark, 560), (1 - mark, 10**9)]


def levels(parts, dt):
    """Turn (level, microseconds) into a sample function."""
    edges, t = [], 0.0
    for level, us in parts:
        t += us * 1e-6
        edges.append((t, level))

    def at(i):
        return next(level for end, level in edges if i * dt < end)
    return at


def views(large, theme):
    s, shots = Bench(), []

    def shot():
        shots.append(s.image())
    s.c.HostLook(large, theme)
    s.keys(K2, *[PREV] * 2, 0)
    shot()                                             # the card
    s.keys(K2)
    s.sine(0, 7300, 60, 11, noise=2)
    s.view(FFT, 0, 11)
    shot()
    s.feed(1, lambda i: s.yn[1])
    s.view(FFT, 1)
    shot()                                             # nothing connected
    s.sine(0, 2000, 60, 11)
    s.sine(1, 3000, 40, 11)
    s.put("Triggers", 1)
    s.view(XY, passes=60)
    shot()
    s.sine(0, 2000, 60, 11, offset=20)
    s.view(METER, 0)
    shot()
    s.sine(0, 2000, 160, 11)
    s.view(METER, passes=20)
    s.keys(NEXT, NEXT, MORE, *[0] * 5)
    shot()                                             # off scale, other big figure
    s.sine(0, 2000, 40, 11, noise=5)
    s.view(KEEP)
    for k in range(12):
        s.sine(0, 2000, 40 + k, 11, noise=5)
        s.sine(1, 1000, 25, 11, noise=2, phase=k * .02)
        s.keys(*[0] * 3)
    shot()
    s.keys(NEXT, MORE, MORE, *[0] * 30)
    shot()
    s.put("Triggers", 0)
    s.view(TREND, passes=2)
    for k in range(130):
        s.sine(0, 2000, 30, 11, offset=25 * math.sin(k / 9))
        s.put("Step", 100)
        s.keys(*[0] * 10)
    s.put("Step", 20)
    shot()
    s.sine(0, 2000, 60, 11)
    s.view(LIMIT, 0)
    shot()                                             # no limits yet
    s.keys(*[NEXT] * 2, MORE, MORE, MORE, NEXT, K3, *[LESS] * 5, NEXT, K3, *[MORE] * 5, *[0] * 40)
    shot()
    s.sine(0, 2000, 80, 11)
    s.keys(NEXT, *[0] * 40)
    shot()
    dt = s.period(10)
    s.feed(0, lambda i: s.yn[0] + (70 if i * dt % .02 < .0015 else 0))
    s.view(PULSE, 0)
    shot()                                             # one servo pulse only
    dt = s.period(7)
    s.feed(0, lambda i: s.yn[0] + (70 if (i * dt + .01) % .02 < .0015 else 0))
    s.view(PULSE, 0, 7, passes=60)
    shot()
    s.view(PULSE, 2)
    s.keys(NEXT, MORE, *[0] * 5)
    shot()                                             # infrared, nothing yet
    code = levels(nec(0x04, 0x08), s.period(9))
    s.feed(2, code, 1)
    s.put("Triggers", 1)
    s.keys(*[0] * 400)
    shot()
    s.view(RC, passes=400)
    s.put("Triggers", 0)
    s.keys(K3, *[0] * 40)
    shot()                                             # waiting for a step
    dt = s.period(11)
    s.feed(0, lambda i: s.yn[0] + (0 if i < 1200 else 100 * (1 - math.exp(-(i - 1200) * dt / 47e-5))), 1)
    s.put("Triggers", 1)
    s.view(RC, tim=11, passes=200)
    shot()
    s.view(0)
    s.c.HostPage(5)
    s.keys(PREV, 0)
    shot()                                             # Tools
    s.close()
    return shots


def main():
    if not CC:
        sys.exit(NO_CC)
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "DS213-TRAFOIA", "build", "views")
    os.makedirs(out, exist_ok=True)
    sheet(views(0, 0), os.path.join(out, "views-normal.png"), 3)
    sheet(views(1, 2), os.path.join(out, "views-large.png"), 3)


if __name__ == "__main__":
    main()
