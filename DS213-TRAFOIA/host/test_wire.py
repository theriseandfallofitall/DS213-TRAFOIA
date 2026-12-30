#!/usr/bin/env python3
"""test_wire - device-free unit test of the control-channel wire format.

Builds response sectors byte-for-byte the way Program/APP/Control.c does, then
runs the host parser over them. This pins the host<->firmware contract WITHOUT a
device or a reflash, so the CAP (G3b) parsing is verified before hardware is
available. Run:  python3 host/test_wire.py   (exit 0 = all pass).
"""
import sys, os, time
sys.path.insert(0, os.path.dirname(__file__))
import ds213ctl
from ds213ctl import (RSP_MAGIC, CAP_OFF, CAP_LEN, NODATA, parse_cap_response,
                      parse_meas_response, meas_value)

BS = 512
PASS = FAIL = 0
def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' - ' + detail) if detail else ''}")
    PASS += ok; FAIL += (not ok)


def build_rsp_sector(seq, text, payload=b""):
    """Mirror Control.c ControlDiskRead: magic+seq+ASCII@12, CAP payload@128."""
    sec = bytearray(BS)
    sec[0:8] = RSP_MAGIC
    sec[8:12] = seq.to_bytes(4, "little")
    t = text.encode()
    sec[12:12 + len(t)] = t                      # NUL-terminated (buffer is zeroed)
    if payload:
        sec[CAP_OFF:CAP_OFF + len(payload)] = payload
    return bytes(sec)


def main():
    # firmware snapshots Track[trk + i*4]; emulate a known ramp+sentinel trace
    track = bytes((i % 201) if i % 37 else NODATA for i in range(CAP_LEN))
    sec = build_rsp_sector(7, f"CAP 1 {CAP_LEN}", track)

    # parser round-trips the payload exactly
    trk, samples = parse_cap_response(sec[12:CAP_OFF].split(b"\0", 1)[0].decode(), sec)
    check("CAP trk parsed", trk == 1, f"got {trk}")
    check("CAP length", len(samples) == CAP_LEN, f"got {len(samples)}")
    check("CAP payload byte-exact", bytes(samples) == track)
    check("sentinel (255) survives round-trip", NODATA in samples and samples[0] == NODATA,
          f"first={samples[0]}, has255={NODATA in samples}")

    # payload sits clear of the 64-byte text field (no overlap with byte 12 region)
    check("payload offset >= 76 (clears text field)", CAP_OFF >= 12 + 64)
    check("payload fits in sector", CAP_OFF + CAP_LEN <= BS, f"{CAP_OFF + CAP_LEN}")

    # malformed responses are rejected, not silently mis-parsed
    for bad in ("PONG", "OK 10 6", "VAL 10 6", "ERR cap", ""):
        try:
            parse_cap_response(bad, build_rsp_sector(1, bad))
            check(f"reject non-CAP {bad!r}", False, "did not raise")
        except ValueError:
            check(f"reject non-CAP {bad!r}", True)

    # truncated payload (firmware refused: len claimed but sector too short)
    try:
        parse_cap_response("CAP 0 4000", build_rsp_sector(1, "CAP 0 4000"))
        check("reject oversized len", False, "did not raise")
    except ValueError:
        check("reject oversized len", True)

    # ---- MEAS wire format (Control.c MeasChannel -> ASCII blob @ CAP_OFF) ----
    blob = (b"Vpp=2.04V Vmax=2.04V Vmin=0.00V Vavg=1.40V Vrms=1.44V "
            b"Frq=19.9KHz Cyc=50.0uS Duty=49% TwH=25.0uS TwL=25.0uS")
    msec = build_rsp_sector(8, f"MEA 0 {len(blob)}", blob)
    ch, meas = parse_meas_response(msec[12:CAP_OFF].split(b"\0", 1)[0].decode(), msec)
    check("MEAS ch parsed", ch == 0, f"got {ch}")
    check("MEAS keys complete",
          set(meas) == {"Vpp","Vmax","Vmin","Vavg","Vrms","Frq","Cyc","Duty","TwH","TwL"},
          f"got {sorted(meas)}")
    check("MEAS Vpp string", meas["Vpp"] == "2.04V", meas.get("Vpp"))
    check("MEAS Frq string", meas["Frq"] == "19.9KHz", meas.get("Frq"))
    # numeric SI conversion
    check("meas_value V", abs(meas_value("2.04V") - 2.04) < 1e-9)
    check("meas_value mV", abs(meas_value("500mV") - 0.5) < 1e-9)
    check("meas_value KHz", abs(meas_value("19.9KHz") - 19900.0) < 1e-6)
    check("meas_value uS", abs(meas_value("50.0uS") - 50e-6) < 1e-12)
    check("meas_value percent", meas_value("49%") == 49.0)
    check("meas_value void -> None", meas_value("----") is None)
    check("unitless LCD overflow is not a voltage", meas_value("+308") is None)
    check("unknown suffix is not SI", meas_value("10xyz") is None)

    # void measurements (no signal) parse as the '----' marker
    vblob = b"Vpp=0uV Vrms=---- Frq=---- Duty=----"
    vsec = build_rsp_sector(9, f"MEA 1 {len(vblob)}", vblob)
    _, vmeas = parse_meas_response(vsec[12:CAP_OFF].split(b"\0", 1)[0].decode(), vsec)
    check("MEAS void marker preserved", vmeas["Frq"] == "----" and meas_value(vmeas["Frq"]) is None)

    # malformed / non-MEAS responses rejected
    for bad in ("PONG", "CAP 0 360", "ERR meas", ""):
        try:
            parse_meas_response(bad, build_rsp_sector(1, bad))
            check(f"reject non-MEAS {bad!r}", False, "did not raise")
        except ValueError:
            check(f"reject non-MEAS {bad!r}", True)

    # ---- GEN: command text and reply ----
    gen = ds213ctl.gen_command
    for want, got in (("GEN OFF", gen("off")), ("GEN SQR 12345 50", gen("sqr", {"freq": 12345})),
                      ("GEN SWEEP 100 10000 1000 1 2600 1500", gen("SWEEP", {"freq": 100, "stop": 10000, "time": 1000})),
                      ("GEN SERVO 1500 1", gen("SERVO", {"pulse": 1500}, confirm=True)),
                      ("GEN TRACE 1 0 2600 1500", gen("TRACE", {"channel": "B"})),
                      ("GEN UART 9600 0 48690a", gen("UART", {}, "Hi\n"))):
        check(f"GEN builds {want!r}", got == want, got)
    for mode, params, text in (("SQR", {}, None), ("SQR", {"freq": 8000001}, None), ("SINE", {"freq": 50001}, None),
                               ("SQR", {"freq": 1.5}, None), ("SQR", {"freq": 1, "amplitude": 5}, None),
                               ("SERVO", {"pulse": 1500}, None), ("DC", {"offset": 2801}, None),
                               ("UART", {}, None), ("UART", {}, "x" * 41), ("OFF", {"freq": 1}, None),
                               ("WS2812", {}, None)):
        try:
            gen(mode, params, text)
            check(f"GEN refuses {mode} {params}", False, "did not raise")
        except ValueError:
            check(f"GEN refuses {mode} {params}", True)
    longest = gen("UART", {"baud": 1000000, "gap": 5000}, "x" * 40)
    check("longest GEN command fits the mailbox", len(longest) < 115, f"{len(longest)}")
    reply = ds213ctl.parse_gen_response("GEN AM 100000 0 200 2800 10000 0")
    check("GEN reply parsed", reply == {"mode": "AM", "output_on": True, "busy": False, "low_mv": 200, "high_mv": 2800,
                                        "frequency_hz": 1000.0, "modulation_hz": 100.0}, str(reply))
    check("GEN off parsed", ds213ctl.parse_gen_response("GEN OFF 0 0 0 0 0 0")["output_on"] is False)

    one_shot_after_repeat()

    print(f"\n{PASS} passed, {FAIL} failed")
    sys.exit(1 if FAIL else 0)


class RepeatedZero(ds213ctl.Scope):
    """A scope whose repeated ZERO is accepted too, and runs on after the first reply.
    Like the firmware, it drops whatever arrives while a command runs."""
    def __init__(self):
        self._last_seq, self._poll = 0, 0.002
        self.seq, self.reply, self.jobs, self.dropped, self.zeros = 0, "", [], [], 0

    def close(self):
        pass

    def _write_cmd(self, text):
        now = time.monotonic()
        self._read_rsp_raw()
        repeat = text == "ZERO" and self.zeros == 1
        if self.jobs and not repeat:
            self.dropped.append(text)
            return
        answer, seconds = {"ZERO": ("OK ZERO", 60), "GEN": ("GEN OFF 0 0 0 0 0 0", 0)}.get(text, (None, 0))
        if repeat:                                   # the first ends as its copy arrives
            self.jobs[0] = (now, "OK ZERO")
            seconds = 0.8
        self.zeros += text == "ZERO"
        self.jobs.append((now + seconds, answer or f"VAL {text.split()[-1]} 3"))

    def _read_rsp_raw(self):
        while self.jobs and time.monotonic() >= self.jobs[0][0]:
            self.reply = self.jobs.pop(0)[1]
            self.seq += 1
        return self.seq, self.reply, b""


def one_shot_after_repeat():
    scope = RepeatedZero()
    scope.zero()
    check("ZERO was repeated and still runs", scope.zeros == 2 and len(scope.jobs) == 1)
    try:
        got = scope.generator(timeout=1.5)
        check("a one-shot command waits for a repeated one", got["mode"] == "OFF" and "GEN" not in scope.dropped)
    except TimeoutError as e:
        check("a one-shot command waits for a repeated one", False, str(e))

    scope = RepeatedZero()                               # an older GET reply is still to come
    scope._settle_item = 4
    scope.jobs = [(time.monotonic() + 0.1, "VAL 4 3"), (time.monotonic() + 0.8, "OK ZERO")]
    check("a late GET reply is not taken for idle",
          scope.generator()["mode"] == "OFF" and "GEN" not in scope.dropped)

    for name, job in (("a long command", "OK AUTO"), ("a front-panel job", "VAL 1 3")):
        scope = RepeatedZero()
        start = time.monotonic()
        scope.jobs = [(start + 1.9, job)]
        scope._settle("GEN")
        check(f"idle is noticed soon after {name}", time.monotonic() - start < 3.2)

    scope = RepeatedZero()                               # a GET reply nobody has read yet
    scope.seq, scope.reply = 1, "VAL 1 3"
    write = scope._write_cmd
    def slow_get(text):
        write(text)
        if text.startswith("GET") and scope.jobs:
            scope.jobs[-1] = (time.monotonic() + 0.1, scope.jobs[-1][1])
    scope._write_cmd = slow_get
    try:
        ok = scope.generator(timeout=0.5)["mode"] == "OFF"
    except TimeoutError:
        ok = False
    check("an unread GET reply is not taken for idle", ok and "GEN" not in scope.dropped)

    scope = RepeatedZero()                               # redraws after replying, nothing repeated
    scope.jobs = [(time.monotonic() + 0.3, "OK DEVICE")]
    check("a one-shot command waits for a redraw",
          scope.generator()["mode"] == "OFF" and "GEN" not in scope.dropped)

    scope = RepeatedZero()
    scope.jobs = [(time.monotonic() + 0.3, "OK ZERO")]
    scope.reboot()
    check("reboot waits for a running command", "RST" not in scope.dropped)


if __name__ == "__main__":
    main()
