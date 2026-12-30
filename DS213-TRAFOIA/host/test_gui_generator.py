#!/usr/bin/env python3
"""Device-free regressions for the generator panel: routes and the synthetic fake."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ds213ctl
import gui
import gui_response
import gui_generator


def check(name, ok):
    if not ok:
        raise AssertionError(name)


def call(backend, path, **req):
    return gui_generator.ROUTES[path](backend, req)


def send(backend, mode, **req):
    return call(backend, "/api/gen/set", mode=mode, **req)


def state(backend):
    return call(backend, "/api/gen/state")


def test_off_at_start_on_off_start():
    b = gui.SyntheticBackend()
    check("starts off", state(b) == {"ok": True, "mode": "OFF", "output_on": False, "busy": False})
    r = send(b, "ON")
    check("on", r["mode"] == "NORMAL" and r["output_on"])
    r = send(b, "SINE", params={"freq": 1000})
    check("defaults filled", r["ok"] and r["frequency_hz"] == 1000 and (r["low_mv"], r["high_mv"]) == (200, 2800))
    check("state kept", state(b)["mode"] == "SINE")
    check("off", not send(b, "OFF")["output_on"])


def test_every_mode_starts():
    b = gui.SyntheticBackend()
    for mode, names in ds213ctl.GEN_MODES.items():
        params = {n: ds213ctl.GEN_PARAMS[n][0] for n in names if ds213ctl.GEN_PARAMS[n][2] is None}
        r = send(b, mode, params=params, text="hi" if mode == "UART" else None, confirmed=True)
        check(mode + " starts: " + str(r), r["ok"] and r["mode"] == mode)


def test_validation_errors_leave_output_alone():
    b = gui.SyntheticBackend()
    for mode, req in (("SINE", {}), ("SINE", {"params": {"freq": 50001}}), ("SQR", {"params": {"freq": 1.5}}),
                      ("DC", {"params": {"freq": 5}}), ("NOPE", {}), ("ON", {"params": {"freq": 1}}),
                      ("UART", {"text": ""}), ("UART", {"text": "x" * 41}), ("SINE", {"params": [1]}),
                      ("SINE", {"params": {"freq": [1]}}), ("SINE", {"params": {"freq": float("inf")}}),
                      (None, {}), ("UART", {"text": 5})):
        r = send(b, mode, **req)
        check(f"{mode} {req} refused", r["ok"] is False and r["error"])
    check("still off", not state(b)["output_on"])


def test_servo_needs_confirm():
    b = gui.SyntheticBackend()
    for extra in ({}, {"confirmed": "yes"}, {"confirmed": False}):
        r = send(b, "SERVO", params={"pulse": 1500}, **extra)
        check("servo refused", r["ok"] is False and "confirm" in r["error"])
    check("still off", not state(b)["output_on"])
    r = send(b, "SERVO", params={"pulse": 1500}, confirmed=True)
    check("servo confirmed", r["ok"] and r["pulse_us"] == 1500 and r["frequency_hz"] == 50)


def test_uart_and_fire():
    b = gui.SyntheticBackend()
    check("nothing to fire", send(b, "FIRE")["ok"] is False)
    r = send(b, "UART", text="Hello")
    check("uart", r["baud"] == 9600)
    check("fire", send(b, "FIRE")["mode"] == "UART")
    send(b, "UART", params={"gap": 100}, text="Hello")
    check("a repeating text is not fired", send(b, "FIRE")["ok"] is False)


class Broken:
    def __init__(self, error):
        self.error = error

    def generator(self, *args, **kwargs):
        raise self.error


def test_off_ends_a_sweep():
    b = gui.SyntheticBackend()
    gui_response.sim_scope(b).gen = "NORMAL"            # the user's own output, which the restore puts back
    check("sweep runs", gui_response.start(b, {"confirmed": True})["ok"])
    check("other modes wait", send(b, "DC", params={"offset": 1000})["ok"] is False)
    r = send(b, "OFF")
    check("off", r["ok"] and not r["output_on"] and not gui_response.status(b, {})["running"])


def test_raising_generator():
    for error in (ds213ctl.UnsupportedCommand("'GEN' unsupported"), ValueError("ERR gen busy"),
                  OSError("gone"), TimeoutError("slow")):
        b = gui.SyntheticBackend()
        b.scope = Broken(error)
        for r in (state(b), send(b, "OFF")):
            check(f"{error!r} reported", r["ok"] is False and r["error"])
            check("unsupported flagged", bool(r.get("unsupported")) == isinstance(error, ds213ctl.UnsupportedCommand))
        check("action lock released", b.action_lock.acquire(blocking=False))


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
    print("generator panel: ok")
