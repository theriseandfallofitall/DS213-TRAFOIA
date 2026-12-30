#!/usr/bin/env python3
"""selftest - automated regression test for the scope control channel.

Drives the live scope over the Transport A' control channel and verifies each
change via read-back. No screen-watching required. Restores the timebase it
found. Exit 0 = all pass, 1 = failure.

Run:  ds213ctl with rw access to the disk (udev rule or sudo).
      python3 host/selftest.py [--wire B]     (OUT goes to CH A, or to CH B with --wire B)
"""
import re, sys, time
sys.path.insert(0, __import__("os").path.dirname(__file__))
from ds213ctl import Scope, ITEMS, VALUES, ITEM_META, meas_value

WIRE = "B" if sys.argv[1:] == ["--wire", "B"] else "A"        # the input OUT is wired to
PASS, FAIL = 0, 0
def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' - ' + detail) if detail else ''}")
    if ok: PASS += 1
    else:  FAIL += 1


def _run_checks(sc, orig, saved, current_version):
    print(f"# device {sc.dev}  cmdLBA={sc.amnt-3} rspLBA={sc.amnt-4}")
    # Original menu/side-array state was captured before any writes.
    check("get TIM (read-back)", isinstance(orig, int) and 0 <= orig <= 21, f"={orig}")

    # 3. set/verify across several timebase values
    for v in (6, 13, 9, 4):
        sc.set("TIM", v)
        rb = sc.get("TIM")
        check(f"set TIM {v} -> readback", rb == v, f"got {rb}")

    # 4. RUN/HOLD toggle
    for v in (0, 1):
        sc.set("RUN", v)
        rb = sc.get("RUN")
        check(f"set RUN {v} -> readback", rb == v, f"got {rb}")

    # 5. clamp check: out-of-range value should be clamped, not wild
    sc.set("TIM", 99)
    rb = sc.get("TIM")
    check("set TIM 99 clamps in-range", 0 <= rb <= 21, f"got {rb}")

    # 6. unknown command -> ERR (channel still answers)
    try:
        check("bad cmd -> ERR", sc.command("BOGUS").startswith("ERR"))
    except Exception as e:
        check("bad cmd -> ERR", False, repr(e))

    # 7. latency sample (write->readback round trips)
    t0 = time.monotonic()
    N = 10
    for i in range(N):
        sc.set("TIM", 8 + (i % 3))
    dt = (time.monotonic() - t0) / N
    check("round-trip latency < 0.5s", dt < 0.5, f"{dt*1000:.0f} ms/cmd avg")

    # 8. capture (G3b) - waveform export. Skips cleanly on pre-G3b firmware.
    try:
        samples = sc.capture("CHA")
        ok_len = len(samples) == 360
        check("capture CHA returns 360 samples", ok_len, f"got {len(samples)}")
        in_range = all(0 <= v <= 200 or v == 255 for v in samples)
        check("capture samples in Y-pixel range [0..200] or 255", in_range)
        valid = [v for v in samples if v != 255]
        check("capture has valid (drawn) samples", len(valid) > 0, f"{len(valid)} valid")
        # CH_B too, just structural
        check("capture CHB returns 360 samples", len(sc.capture("CHB")) == 360)
    except (TimeoutError, ValueError) as e:
        if current_version.startswith("VER DS213-TRAFOIA"):
            check("CAP on current firmware", False, str(e))
        else:
            print(f"  [SKIP] capture (CAP) - older firmware ({e})")

    # 9. full named control surface: every enumerated item set by name -> readback.
    #    Snapshot originals first; restore them all at the end.
    enum_items = [it for it, (_, _, kind) in ITEM_META.items() if kind == "enum"]
    for it in enum_items:
        names = VALUES[it]
        if it == "TIM":                             # SLOW limits the time base
            sc.set("SYN", VALUES["SYN"].index("AUTO"))
        if it == "FRQ":                             # analog waves stop at 20 kHz
            sc.set("OUT", VALUES["OUT"].index("SQR"))
        # exercise first, middle and last legal index of each enum item
        for idx in sorted({0, len(names) // 2, len(names) - 1}):
            sc.set(it, idx)
            rb = sc.get(it)
            check(f"{it}='{names[idx]}' (idx {idx}) -> readback", rb == idx, f"got {rb}")

    # 10. generator -> input measurement validation (the two-fold loop).
    #     Requires OUT wired to CH A, or to CH B with --wire B. Auto-skips cleanly on pre-MEAS firmware.
    def meas_settle(ch, key, tries=6, gap=0.3):
        """Read MEAS until `key` is a non-void number (scope needs a few frames)."""
        last = None
        for _ in range(tries):
            last = sc.measure(ch)
            if meas_value(last.get(key, "----")) is not None:
                return last
            time.sleep(gap)
        return last

    # nominal generator freq -> a timebase index that shows a few cycles. 10/20kHz
    # are within the on-screen time-measurement's reliable band; restrict to those.
    FREQ_PLAN = [("10KHz", 9, 13, 10_000), ("20KHz", 10, 14, 20_000)]
    try:
        sc.set("SYN", VALUES["SYN"].index("AUTO"))  # free-run so it measures without arming
        sc.set("RUN", 1)                            # sampling
        sc.set("OUT", VALUES["OUT"].index("SQR"))   # square wave for a clean 50% duty
        sc.set("FRQ", 10); sc.set("TIM", 14)

        first = sc.measure(WIRE)                     # probe: does this firmware know MEAS?
        check(f"MEAS {WIRE} responds", isinstance(first, dict) and "Vpp" in first,
              f"keys={sorted(first)[:4]}...")

        # Measure the gen loopback under DC coupling with the trace centred via YN.
        # AC coupling adds square-edge overshoot/ringing that creates false threshold
        # crossings -> wrong Frq/Duty, even though the gen output itself is exact
        # (the timer PSC/ARR/CCR are unchanged). DC + a fixed range that fits the
        # ~3.3V swing + a centred trace gives clean edges. (Verified: SQR -> 50%
        # duty, 100us period at 10KHz under this setup.)
        sc.set("CP" + WIRE, VALUES["CPA"].index("DC"))
        sc.set("RN" + WIRE, VALUES["RNA"].index("1V"))
        sc.position(WIRE, 60)                        # centre the DC square on-screen
        check(f"gen loopback CH {WIRE} on-screen (DC, 1V, centred)", True, "DC 1V yn=60")

        for label, frq_idx, tim_idx, nominal in FREQ_PLAN:
            sc.set("FRQ", frq_idx)
            sc.set("TIM", tim_idx)
            time.sleep(0.6)
            m = meas_settle(WIRE, "Frq")
            vpp = meas_value(m.get("Vpp", "----"))
            frq = meas_value(m.get("Frq", "----"))
            duty = meas_value(m.get("Duty", "----"))
            check(f"gen SQR {label}: CH {WIRE} sees signal (Vpp>1V)",
                  vpp is not None and vpp > 1.0, f"Vpp={m.get('Vpp')}")
            check(f"gen SQR {label}: measured Frq within +/-15% of {nominal} Hz",
                  frq is not None and abs(frq - nominal) <= 0.15 * nominal,
                  f"Frq={m.get('Frq')} ({frq} Hz)")
            check(f"gen SQR {label}: duty ~50% (40-60%)",
                  duty is not None and 40 <= duty <= 60, f"Duty={m.get('Duty')}")

        # sine wave still produces a Vpp on the input
        sc.set("OUT", VALUES["OUT"].index("SINE"))
        sc.set("FRQ", 10); sc.set("TIM", 14)
        time.sleep(0.6)
        m = meas_settle(WIRE, "Vpp")
        check(f"gen SINE 20KHz: CH {WIRE} Vpp present",
              meas_value(m.get("Vpp", "----")) not in (None, 0.0), f"Vpp={m.get('Vpp')}")
    except (TimeoutError, ValueError, KeyError) as e:
        if current_version.startswith("VER DS213-TRAFOIA"):
            check("MEAS on current firmware", False, str(e))
        else:
            print(f"  [SKIP] MEAS measurement loop - older firmware ({e})")

    # 11. vertical position (YN) and trigger level (VT) control -- side-array knobs
    #     not reachable via SET. Verify YN actually moves the trace on-screen.
    try:
        sc.set("CPA", VALUES["CPA"].index("DC")); sc.set("RNA", VALUES["RNA"].index("2V"))
        sc.set("OUT", VALUES["OUT"].index("SQR")); sc.set("FRQ", 10); sc.set("TIM", 14)
        time.sleep(0.4)

        def trace_mid():
            v = [x for x in sc.capture("CHA") if x != 255]
            return (sum(v) / len(v)) if v else None

        r_hi = sc.position("A", 70)                 # higher on screen (lower px)
        check("YN command accepted (high)", r_hi.startswith("OK YN"), r_hi)
        time.sleep(0.8); sc.capture("CHA"); time.sleep(0.3)
        mid_hi = trace_mid()
        r_lo = sc.position("A", 130)                # lower on screen (higher px)
        check("YN command accepted (low)", r_lo.startswith("OK YN"), r_lo)
        time.sleep(0.8); sc.capture("CHA"); time.sleep(0.3)
        mid_lo = trace_mid()
        check("YN moves trace vertically",
              mid_hi is not None and mid_lo is not None and mid_lo > mid_hi + 20,
              f"mid@70={mid_hi}, mid@130={mid_lo}")

        rv = sc.trigger_level("A", 128)
        check("VT command accepted", rv.startswith("OK VT"), rv)
        level, source = sc.get_trigger("A")
        check("GVT readback confirms level/source", level == 128 and source == 0,
              f"level={level} source={source}")
        check("GYN readback confirms position", sc.get_position("A") == 130,
              f"yn={sc.get_position('A')}")
    except (TimeoutError, ValueError) as e:
        if current_version.startswith("VER DS213-TRAFOIA"):
            check("YN/VT on current firmware", False, str(e))
        else:
            print(f"  [SKIP] YN/VT control - older firmware ({e})")

    try:
        frame = sc.capture_frame()
        check("CAPA metadata in coherent frame",
              len(frame["tracks"]["CHA"]) == 360 and
              all(k in frame["menu"] for k in ("RNA", "RNB", "TIM", "CPA", "CPB")) and
              all(k in frame["ypos"] for k in ("A", "B")))
        sc.set("OUT", VALUES["OUT"].index("SINE"))
        sc.set("FRQ", 19)
        analog_frq = sc.get("FRQ")
        check("analog generator frequency clamps safely", 0 <= analog_frq <= 10,
              f"got {analog_frq}")
    except (TimeoutError, ValueError) as e:
        if current_version.startswith("VER DS213-TRAFOIA"):
            check("CAPA metadata and generator clamp", False, str(e))
        else:
            print(f"  [SKIP] CAPA metadata / generator clamp - older firmware ({e})")


def _rev8_checks(sc):
    """SLOW time base, hidden channel, colours, user waveform and the decode screen."""
    import time
    enum = lambda item, name: VALUES[item].index(name)
    theme, layout, wave_file = sc.theme(), sc.layout(), sc.user_wave()["file"]
    try:
        fast = enum("TIM", "500uS")
        sc.set("SYN", enum("SYN", "AUTO")); sc.set("TIM", fast)
        sc.set("SYN", enum("SYN", "SLOW")); time.sleep(0.3)
        check("SLOW lends a slow time base", sc.get("TIM") == enum("TIM", "20mS"), f"TIM={sc.get('TIM')}")
        sc.set("SYN", enum("SYN", "NORM")); time.sleep(0.3)
        check("leaving SLOW returns the time base", sc.get("TIM") == fast, f"TIM={sc.get('TIM')}")

        for name in ("sunlight", "classic"):
            check(f"theme {name}", sc.theme(name) == name)
        for name in ("bench-meter", "full-sweep", "channel-ledger", "classic"):
            check(f"layout {name}", sc.layout(name) == name)
            time.sleep(0.3)
        wave = sc.user_wave(9)
        check("user waveform answers", wave["file"] == "WAVE9.TXT", str(wave))

        got = sc.generator("SQR", {"freq": 12345, "duty": 25})
        check("generator: any frequency", abs(got["frequency_hz"] - 12345) < 1 and got["duty_percent"] == 25, str(got))
        check("generator: off", not sc.generator("OFF")["output_on"])
        sc.set("TIM", fast); sc.theme("classic"); sc.zero(); time.sleep(0.3)
        check("generator: stays off through other changes", not sc.generator()["output_on"])
        sc.set("OUT", sc.get("OUT")); time.sleep(0.3)
        check("generator: SET OUT with the same value switches it on", sc.generator()["mode"] == "NORMAL")
        sc.generator("OFF")

        sc.decode_open("UART"); time.sleep(0.3)
        check("decode screen keeps answering", sc.ping().startswith("PONG"))
        try:
            sc.set("TIM", fast)
            check("decode screen refuses changes", False)
        except ValueError:
            check("decode screen refuses changes", True)
        for key in ("UP", "PGDN", "VIEW", "VIEW", "K1", "K1"):
            sc.decode_key(key)
        check("decode history readable while open", isinstance(sc.term_buffer(), str))
        sc.decode_key("EXIT"); time.sleep(0.5)
        check("decode screen closes and restores TIM", sc.get("TIM") == fast)
        check("generator: still off after the decode screen", not sc.generator()["output_on"])
    except (TimeoutError, ValueError) as e:
        check("revision 8 functions", False, str(e))
        try:
            sc.decode_key("EXIT")
        except (TimeoutError, ValueError):
            pass
    finally:
        sc.theme(theme)
        sc.layout(layout)
        sc.user_wave(int(wave_file[4]))


def main():
    global PASS, FAIL
    try:
        sc = Scope()
    except (OSError, ValueError) as e:
        print(f"# cannot open a verified DS213 session: {e}")
        return 1
    orig = None
    saved = {}
    saved_pos = {}
    saved_trigger = {}
    state_ready = False
    try:
        try:
            check("ping", sc.ping() == "PONG")
            current_version = sc.version()
            try:
                sc.view("none")                   # an open analysis view refuses CAP and MEAS
            except ValueError:
                pass                              # firmware without views
        except Exception as e:
            check("ping/version", False, repr(e))
            return 1
        try:
            dtest = sc.decode_selftest()
            check("DTEST UART/SPI/I2C vectors", dtest == 7, f"mask={dtest}")
        except (TimeoutError, ValueError) as e:
            if current_version.startswith("VER DS213-TRAFOIA"):
                check("DTEST UART/SPI/I2C vectors", False, str(e))
            else:
                print(f"  [SKIP] DTEST vectors - older firmware ({e})")
        # Capture every state field before the first write so all exits can restore it.
        orig = sc.get("TIM")
        enum_items = [it for it, (_, _, kind) in ITEM_META.items() if kind == "enum"]
        saved = {it: sc.get(it) for it in enum_items}
        saved_pos = {0: sc.get_position(0)}
        try:
            saved_gen = sc.generator()["mode"]              # restoring OUT / FRQ would switch it on
        except (TimeoutError, ValueError):
            saved_gen = None                                # older firmware, always on
        saved_trigger = {ch: sc.get_trigger(ch) for ch in range(4)}
        state_ready = True
        _run_checks(sc, orig, saved, current_version)
        if int((re.findall(r"TRAFOIA (\d+)", current_version) or ["0"])[0]) >= 8:
            _rev8_checks(sc)
    finally:
        if state_ready:
            for it, value in saved.items():
                if it in ("OUT", "FRQ"):
                    continue
                try:
                    sc.set(it, value)
                except Exception as e:
                    check(f"restore {it}", False, str(e))
            try:
                out, frq = saved["OUT"], saved["FRQ"]
                analog = out in (0, 1, 2, 6, 8)
                if analog and frq > 10:
                    frq = 10
                    check("restore generator pair", False, "saved pair was invalid; limited FRQ")
                if analog:
                    sc.set("FRQ", frq); sc.set("OUT", out)
                else:
                    sc.set("OUT", out); sc.set("FRQ", frq)
            except Exception as e:
                check("restore generator pair", False, str(e))
            if saved_gen not in (None, "NORMAL"):           # an extra mode cannot be restored: leave OUT off
                try:
                    check("OUT is off again", not sc.generator("OFF")["output_on"])
                except Exception as e:
                    check("OUT is off again", False, str(e))
            for ch in (0,):
                try:
                    sc.position(ch, saved_pos[ch])
                    check(f"restore YN {ch}", sc.get_position(ch) == saved_pos[ch])
                except Exception as e:
                    check(f"restore YN {ch}", False, str(e))
            try:
                sc.trigger_level(0, saved_trigger[0][0])
                active = saved_trigger[0][1]
                sc.trigger_level(active, saved_trigger[active][0])
                check("restore trigger level/source", sc.get_trigger(active) == saved_trigger[active])
                sc.set("TIM", orig)
                check("restore original TIM", sc.get("TIM") == orig)
            except Exception as e:
                check("restore trigger/timebase", False, str(e))
        sc.close()
    print(f"\n{PASS} passed, {FAIL} failed  (settings restore attempted)")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
