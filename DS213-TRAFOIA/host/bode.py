#!/usr/bin/env python3
"""bode.py -- frequency response of a circuit, measured with the scope from the PC.

Wiring: OUT into the circuit, CH A on the circuit's input, CH B on its output.
The scope's own fixed sine steps (10 Hz .. 20 kHz) are used; the result is the
gain B/A in dB per step, as CSV and PNG.

    python bode.py                      # measure, writes bode.csv and bode.png
    python bode.py --simulate           # no scope: an RC low-pass is simulated

Input guard (docs/research/hardware-limits.md): every frequency starts with both
channels at 10 V/div, everything is DC coupled, and 0.2 V/div or finer is only
selected after a 0.5 V/div reading, DC included, was seen inside +/-3 V.
"""
import argparse
import math
import random
import sys
import time

from ds213ctl import NODATA, VALUES, Scope, probe_factor

FREQS = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]   # FRQ index 0..10
UV_PER_PX = [400, 800, 2000, 4000, 8000, 20000, 40000, 80000, 200000, 400000]
T_DIV = [1, .5, .2, .1, .05, .02, .01, 5e-3, 2e-3, 1e-3, 5e-4, 2e-4, 1e-4, 5e-5,
         2e-5, 1e-5, 5e-6, 2e-6, 1e-6, 5e-7, 2e-7, 1e-7]
COARSEST = 9            # 10 V/div
GATE = 5                # 0.5 V/div: the last range behind the 1 Mohm divider
LIMIT_V = 3.0           # input limit for the ranges finer than GATE
PX_PER_DIV_T = 30       # 360 columns = 12 divisions
SETTLE_S = 0.2
CH = "AB"
RANGE_ITEM = ("RNA", "RNB")
SAVED = ("CPA", "CPB", "RNA", "RNB", "TIM", "SYN", "RUN", "XNP", "OUT", "FRQ")


class SweepError(RuntimeError):
    pass


def timebase_for(freq):
    """Fastest TIM index whose screen still holds two periods."""
    return max(i for i, t in enumerate(T_DIV) if 12 * t * freq >= 2 - 1e-9)


def fit_sine(samples, dt, freq):
    """Least squares a*cos + b*sin + c at freq. samples = [(column, volts)].
    Returns (peak amplitude, residual sum of squares)."""
    w = 2 * math.pi * freq * dt
    m = [[0.0] * 4 for _ in range(3)]
    for i, v in samples:
        row = (math.cos(w * i), math.sin(w * i), 1.0, v)
        for r in range(3):
            for c in range(4):
                m[r][c] += row[r] * row[c]
    for c in range(3):
        pivot = max(range(c, 3), key=lambda r: abs(m[r][c]))
        m[c], m[pivot] = m[pivot], m[c]
        if abs(m[c][c]) < 1e-12:
            return 0.0, float("inf")
        for r in range(3):
            if r != c:
                k = m[r][c] / m[c][c]
                m[r] = [x - k * y for x, y in zip(m[r], m[c])]
    a, b, dc = (m[r][3] / m[r][r] for r in range(3))
    rss = sum((v - a * math.cos(w * i) - b * math.sin(w * i) - dc) ** 2 for i, v in samples)
    return math.hypot(a, b), rss


class Reading:
    """One channel of one capture."""

    def __init__(self, pixels, rng, yn):
        self.rng = rng
        volt = UV_PER_PX[rng] * 1e-6
        valid = [(i, p) for i, p in enumerate(pixels) if p != NODATA]
        if len(valid) < 300:
            raise SweepError(f"incomplete capture ({len(valid)} of 360 columns)")
        self.clipped = any(p <= 0 or p >= 200 for _, p in valid)
        self.samples = [(i, (p - yn) * volt) for i, p in valid]
        self.lo = min(v for _, v in self.samples)
        self.hi = max(v for _, v in self.samples)

    @property
    def inside_limit(self):
        return not self.clipped and self.lo >= -LIMIT_V and self.hi <= LIMIT_V


class Sweep:
    def __init__(self, scope, sleep=time.sleep):
        self.scope = scope
        self.sleep = sleep
        self.rng = [None, None]
        self.yn = [None, None]
        self.safe = [False, False]     # a 0.5 V/div DC reading inside +/-3 V was seen
        self.tim = 5

    # -- the only places that change a range or the signal -----------------
    def set_range(self, ch, rng):
        if rng < GATE and not self.safe[ch]:
            raise SweepError(f"refusing {VALUES['RNA'][rng]}/div on CH {CH[ch]}: input not checked")
        self.scope.set(RANGE_ITEM[ch], rng)
        self.rng[ch] = rng

    def set_position(self, ch, yn):
        self.scope.position(CH[ch], yn)
        self.yn[ch] = yn

    def coarse(self):
        self.safe = [False, False]
        for ch in (0, 1):
            self.set_range(ch, COARSEST)
        for ch in (0, 1):
            self.set_position(ch, 100)

    # -- measuring -----------------------------------------------------------
    def read(self):
        window = 12 * T_DIV[self.tim]
        self.sleep(max(SETTLE_S, window + 0.05))
        self.scope.capture_all()                      # dropped: may predate the change
        self.sleep(window + 0.05)
        tracks = self.scope.capture_all()
        out = [Reading(tracks[name], self.rng[ch], self.yn[ch])
               for ch, name in enumerate(("CHA", "CHB"))]
        for ch, r in enumerate(out):
            if r.rng == GATE:                         # everything here is DC coupled
                self.safe[ch] = r.inside_limit
            elif not r.inside_limit and r.rng < GATE:
                self.safe[ch] = False
        return out

    def plan(self, ch, r, floor, finest):
        """Next (range, position) for a channel, from its latest reading."""
        lowest = max(floor, finest if self.safe[ch] else max(finest, GATE))
        if r.rng < GATE and not self.safe[ch]:
            return max(floor, COARSEST), 100
        margin = 2 * UV_PER_PX[r.rng] * 1e-6
        for rng in range(lowest, r.rng):              # finest that still fits
            volt = UV_PER_PX[rng] * 1e-6
            yn = round(100 - (r.lo + r.hi) / 2 / volt)
            if (r.hi - r.lo + margin) / volt <= 180 and 5 <= yn <= 195:
                return rng, yn
        return r.rng, self.yn[ch]

    def autorange(self, finest=0):
        """From 10 V/div, step both channels towards a good range. Returns readings."""
        floor = [0, 0]
        readings = self.read()
        for _ in range(12):
            changes = []
            for ch, r in enumerate(readings):
                if r.clipped:
                    if r.rng == COARSEST:
                        raise SweepError(f"CH {CH[ch]} is off the screen at 10 V/div")
                    floor[ch] = r.rng + 1
                    # off a fine range: straight back to coarse, then check again
                    changes.append((ch, r.rng + 1 if r.rng >= GATE else COARSEST, 100))
                    continue
                rng, yn = self.plan(ch, r, floor[ch], finest)
                if rng != r.rng:
                    changes.append((ch, rng, yn))
            if not changes:
                return readings
            for ch, rng, yn in changes:
                self.set_range(ch, rng)
                self.set_position(ch, yn)
            readings = self.read()
        raise SweepError("ranging did not settle (unsteady signal?)")

    def point(self, index, probe):
        freq = FREQS[index]
        self.coarse()                                 # before the signal changes
        self.tim = timebase_for(freq)
        self.scope.set("TIM", self.tim)
        self.scope.set("FRQ", index)
        a, b = self.autorange()
        dt = T_DIV[self.tim] / PX_PER_DIV_T
        # the capture's own frequency, from A: the timebase is not exact
        ratio = min((0.9 + k * 0.005 for k in range(41)),
                    key=lambda k: fit_sine(a.samples, dt, freq * k)[1])
        vin = fit_sine(a.samples, dt, freq * ratio)[0]
        vout = fit_sine(b.samples, dt, freq * ratio)[0]
        pixel = [UV_PER_PX[r.rng] * 1e-6 for r in (a, b)]
        gain, note = None, ""
        if vin < 5 * pixel[0]:
            note = "no input signal on CH A"
        else:
            if vout < 0.5 * pixel[1]:
                note = "below resolution, gain is an upper limit"
                vout = 0.5 * pixel[1]
            gain = 20 * math.log10(vout * probe[1] / (vin * probe[0]))
        return {"freq_hz": freq, "gain_db": gain, "vin_peak_v": vin * probe[0],
                "vout_peak_v": vout * probe[1], "vdiv_a": VALUES["RNA"][a.rng],
                "vdiv_b": VALUES["RNB"][b.rng], "note": note}

    # -- settings --------------------------------------------------------------
    def save(self):
        saved = {item: self.scope.get(item) for item in SAVED}
        saved["yn"] = [self.scope.get_position(c) for c in CH]
        saved["gen"] = self.scope.generator()["mode"]
        return saved

    def restore(self, saved):
        """Go coarse, put the user's settings back. A fine range comes back only
        after a new check of the input. Returns a list of problems."""
        problems = []

        def attempt(what, call, *args):
            try:
                call(*args)
                return True
            except Exception as error:               # keep restoring the rest
                problems.append(f"{what}: {error}")
                return False

        self.safe = [False, False]
        for ch in (0, 1):
            attempt(f"coarse range {CH[ch]}", self.set_range, ch, COARSEST)
        for item in ("OUT", "FRQ"):                       # a SET switches OUT on: only where it is needed
            def put_back(item=item):
                if saved["gen"] == "NORMAL" or self.scope.get(item) != saved[item]:
                    self.scope.set(item, saved[item])
            attempt(item, put_back)
        if saved["gen"] != "NORMAL":                      # SET switches OUT on
            attempt("OUT off", self.scope.generator, "OFF")
            if saved["gen"] != "OFF":
                problems.append(f"OUT was sending {saved['gen']} and is now off")
        fine = [ch for ch in (0, 1) if saved[RANGE_ITEM[ch]] < GATE]
        if fine:
            def check():
                self.coarse()
                self.live()
                self.tim = 5
                self.scope.set("TIM", self.tim)
                self.autorange(finest=GATE)
            attempt("input check", check)
        for ch in (0, 1):
            want = saved[RANGE_ITEM[ch]]
            if want >= GATE or self.safe[ch]:
                attempt(f"range {CH[ch]}", self.set_range, ch, want)
            elif attempt(f"range {CH[ch]}", self.set_range, ch, COARSEST):
                problems.append(f"CH {CH[ch]} left at 10 V/div: input not shown to be within "
                                f"+/-{LIMIT_V:g} V, so {VALUES['RNA'][want]}/div was not restored")
        for ch in (0, 1):
            attempt(f"position {CH[ch]}", self.set_position, ch, saved["yn"][ch])
        for item in ("CPA", "CPB", "TIM", "SYN", "XNP", "RUN"):
            attempt(item, self.scope.set, item, saved[item])
        return problems

    def live(self):
        """DC coupled and sampling, so that a capture shows the input as it is."""
        for item, value in (("SYN", "AUTO"), ("RUN", "SMPL"), ("CPA", "DC"), ("CPB", "DC")):
            self.scope.set(item, VALUES[item].index(value))
        self.scope.set("XNP", 0)

    def run(self, probe=(None, None), report=print):
        self.scope.view("none")                       # a view would hide the live trace
        saved = self.save()
        probe = [p or probe_factor(saved[item]) for p, item in zip(probe, ("CPA", "CPB"))]
        rows = []
        try:
            self.coarse()                             # first of all
            self.live()
            self.scope.set("OUT", VALUES["OUT"].index("SINE"))
            for index in range(len(FREQS)):
                rows.append(self.point(index, probe))
                gain = rows[-1]["gain_db"]
                report(f"{FREQS[index]:>6} Hz  "
                       f"{'   --' if gain is None else format(gain, '7.2f')} dB  {rows[-1]['note']}")
        finally:
            for problem in self.restore(saved):
                report(f"WARNING {problem}")
        return rows


class SimScope:
    """Stands in for Scope: OUT drives an RC low-pass, A = its input, B = its output."""

    def __init__(self, fc=1000.0, seed=1):
        self.fc = fc
        self.random = random.Random(seed)
        self.items = {"CPA": 2, "CPB": 2, "RNA": 6, "RNB": 6, "TIM": 9, "SYN": 1,
                      "RUN": 1, "XNP": 3, "OUT": 3, "FRQ": 6}
        self.yn = {"A": 120, "B": 60}
        self.gen = "OFF"

    def get(self, item):
        return self.items[item]

    def set(self, item, value):
        self.items[item] = int(value)
        if item in ("OUT", "FRQ"):
            self.gen = "NORMAL"

    def view(self, name):
        pass

    def generator(self, mode=None):
        self.gen = mode or self.gen
        return {"mode": self.gen}

    def position(self, ch, value):
        self.yn[ch] = int(value)

    def get_position(self, ch):
        return self.yn[ch]

    def close(self):
        pass

    def circuit(self, freq):
        """(dc, peak, phase) for A and for B, in volts at the input sockets."""
        h = 1 / math.hypot(1, freq / self.fc)
        return (1.5, 1.35, 0.0), (1.5, 1.35 * h, -math.atan(freq / self.fc))

    def capture_all(self):
        freq = FREQS[min(self.items["FRQ"], len(FREQS) - 1)]
        dt = T_DIV[self.items["TIM"]] / PX_PER_DIV_T
        start = self.random.uniform(0, 2 * math.pi)
        tracks = {}
        for ch, (dc, peak, phase) in zip(CH, self.circuit(freq)):
            if VALUES["CPA"][self.items["CP" + ch]].startswith("AC"):
                dc = 0.0
            volt = UV_PER_PX[self.items["RN" + ch]] * 1e-6
            tracks["CH" + ch] = [
                min(200, max(0, round(self.yn[ch] + self.random.gauss(0, 0.3) +
                    (dc + peak * math.sin(2 * math.pi * freq * dt * i + start + phase)) / volt)))
                for i in range(360)]
        return tracks


def write_csv(rows, path, source):
    with open(path, "w", newline="") as f:
        f.write(f"# DS213 frequency response, {source}\n")
        f.write("freq_hz,gain_db,vin_peak_v,vout_peak_v,vdiv_a,vdiv_b,note\n")
        for r in rows:
            gain = "" if r["gain_db"] is None else f"{r['gain_db']:.2f}"
            f.write(f"{r['freq_hz']},{gain},{r['vin_peak_v']:.5f},{r['vout_peak_v']:.5f},"
                    f"{r['vdiv_a']},{r['vdiv_b']},\"{r['note']}\"\n")


def write_png(rows, path, source):
    from PIL import Image, ImageDraw
    width, height, left, top, right, bottom = 900, 500, 70, 40, 20, 50
    points = [(r["freq_hz"], r["gain_db"]) for r in rows if r["gain_db"] is not None]
    if not points:
        raise SweepError("no gain values to plot")
    hi = 10 * math.ceil((max(g for _, g in points) + 3) / 10)
    lo = 10 * math.floor((min(g for _, g in points) - 3) / 10)

    def x(f):
        return left + (width - left - right) * math.log10(f / 10) / math.log10(2000)

    def y(g):
        return top + (height - top - bottom) * (hi - g) / (hi - lo)

    image = Image.new("RGB", (width, height), "#04060a")
    draw = ImageDraw.Draw(image)
    grid, text = "#1b2530", "#9fb0c0"
    for f in FREQS:
        draw.line([(x(f), top), (x(f), height - bottom)], fill=grid)
        draw.text((x(f) - 9, height - bottom + 8), f"{f // 1000}k" if f >= 1000 else str(f), fill=text)
    for g in range(lo, hi + 1, 10):
        draw.line([(left, y(g)), (width - right, y(g))], fill=grid)
        draw.text((left - 40, y(g) - 6), f"{g:>4}", fill=text)
    draw.line([(x(f), y(g)) for f, g in points], fill="#50a0ff", width=2)
    for r in rows:
        if r["gain_db"] is not None:
            cx, cy = x(r["freq_hz"]), y(r["gain_db"])
            draw.ellipse([cx - 3, cy - 3, cx + 3, cy + 3],
                         outline="#ffdc3c", fill=None if r["note"] else "#ffdc3c")
    draw.text((left, 14), f"Gain B/A (dB) against frequency (Hz) - {source}", fill=text)
    image.save(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description="DS213 frequency response: OUT -> circuit, A in, B out")
    ap.add_argument("--dev", help="scope disk (default: found automatically)")
    ap.add_argument("--csv", default="bode.csv")
    ap.add_argument("--png", default="bode.png")
    ap.add_argument("--probe-a", type=int, choices=(1, 10, 100),
                    help="probe on CH A (default: from the scope's coupling setting)")
    ap.add_argument("--probe-b", type=int, choices=(1, 10, 100))
    ap.add_argument("--simulate", action="store_true", help="no scope: simulate an RC low-pass")
    ap.add_argument("--fc", type=float, default=1000.0, help="corner of the simulated low-pass, Hz")
    a = ap.parse_args(argv)
    if a.fc <= 0:
        ap.error("--fc must be above 0")
    source = f"SIMULATED RC low-pass {a.fc:g} Hz" if a.simulate else "measured"
    try:
        scope = SimScope(a.fc) if a.simulate else Scope(a.dev)
        print("OUT: 0-3 V, inputs only, do not short")
        try:
            sweep = Sweep(scope, sleep=(lambda _s: None) if a.simulate else time.sleep)
            rows = sweep.run((a.probe_a, a.probe_b))
        finally:
            scope.close()
        write_csv(rows, a.csv, source)
        write_png(rows, a.png, source)
    except (SweepError, OSError, ValueError, ImportError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"wrote {a.csv} and {a.png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
