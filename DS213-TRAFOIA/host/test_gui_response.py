#!/usr/bin/env python3
"""Device-free tests of the frequency response panel's job (synthetic backend only)."""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bode
import gui
import gui_response as resp

GO = {"confirmed": True}


def check(name, ok):
    if not ok:
        raise AssertionError(name)


def state(scope):
    return dict(scope.items), dict(scope.yn), scope.gen


def wait(backend, until=lambda s: not s["running"], seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        status = resp.status(backend, {})
        if until(status):
            return status
        time.sleep(0.01)
    raise AssertionError("timed out: " + str(resp.status(backend, {})))


def idle(backend):
    free = backend.action_lock.acquire(blocking=False)
    if free:
        backend.action_lock.release()
    return free


def test_confirmation_needed():
    backend = gui.SyntheticBackend()
    for req in ({}, {"confirmed": "true"}, {"confirmed": True, "probe_a": "7"}):
        check("refused", resp.start(backend, req)["ok"] is False)
    check("nothing ran", not resp.status(backend, {})["running"] and backend not in resp._sims)


def test_full_sweep():
    backend = gui.SyntheticBackend()
    before = state(resp.sim_scope(backend))
    check("started", resp.start(backend, GO) == {"ok": True})
    check("second start refused", "already running" in resp.start(backend, GO)["error"])
    check("other actions refused", not idle(backend))
    done = wait(backend)
    check("no error", not done["error"] and not done["messages"] and done["simulated"])
    check("all points", [r["freq_hz"] for r in done["rows"]] == bode.FREQS)
    corner = done["rows"][bode.FREQS.index(1000)]["gain_db"]
    check(f"-3 dB at 1 kHz, got {corner}", abs(corner + 3.01) < 0.6)
    check("settings restored", state(resp.sim_scope(backend)) == before)
    check("lock released", idle(backend))


def test_stop_restores():
    backend = gui.SyntheticBackend()
    scope = resp.sim_scope(backend)
    scope.items.update({"RNA": 3, "CPB": 3, "TIM": 4})   # a fine range needs the input check
    before = state(scope)
    resp.start(backend, GO)
    wait(backend, lambda s: len(s["rows"]) >= 2)
    check("stop", resp.stop(backend, {}) == {"ok": True})
    done = wait(backend)
    check("stopped early", 2 <= len(done["rows"]) < len(bode.FREQS))
    check("stop is no error", not done["error"] and not done["messages"])
    check(f"settings restored {before} {state(scope)}", state(scope) == before)
    check("lock released", idle(backend))


def test_stop_during_restore_is_ignored():
    backend = gui.SyntheticBackend()
    scope = resp.sim_scope(backend)
    scope.items["RNA"] = 3
    before = state(scope)
    resp.start(backend, GO)
    wait(backend, lambda s: s["restoring"])
    resp.stop(backend, {})
    done = wait(backend)
    check("restore finished", not done["messages"] and not done["error"] and state(scope) == before)


def test_error_is_reported():
    for error in (bode.SweepError("boom"), OSError("boom"), RuntimeError("boom"), KeyError("boom")):
        backend = gui.SyntheticBackend()
        scope = resp.sim_scope(backend)
        before = state(scope)

        def bad(raised=error):
            raise raised
        scope.capture_all = bad
        resp.start(backend, GO)
        done = wait(backend)
        check("reported " + repr(error), "boom" in done["error"] and not done["running"])
        check("restored after error", state(scope) == before)
        check("lock released", idle(backend))


def test_backend_refusal():
    backend = gui.SyntheticBackend()
    with backend.action_lock:
        answer = resp.start(backend, GO)
    check("another action", answer["ok"] is False and "already running" in answer["error"])
    check("status says refused", resp.status(backend, {})["refused"])
    backend._action_io = lambda fn, default: {**default, "msg": "USB link released for another client"}
    check("released", "released" in resp.start(backend, GO)["error"])


def test_link_busy_is_retried():
    backend = gui.SyntheticBackend()
    real, calls = backend._action_io, []

    def busy_once(fn, default):
        calls.append(1)
        return {**default, "msg": "scope I/O is busy; retry shortly"} if len(calls) == 1 else real(fn, default)
    backend._action_io = busy_once
    check("started on the second try", resp.start(backend, GO) == {"ok": True} and len(calls) == 2)
    resp.stop(backend, {})
    wait(backend)


def test_server_exit_still_restores():
    code = """if 1:
        import atexit, sys
        sys.path.insert(0, sys.argv[1])
        import gui, gui_response as resp
        backend = gui.SyntheticBackend()
        scope = resp.sim_scope(backend)
        before = (dict(scope.items), dict(scope.yn), scope.gen)
        atexit.register(lambda: print((dict(scope.items), dict(scope.yn), scope.gen) == before,
                                      len(resp.status(backend, {})["rows"]) < 11))
        resp.start(backend, {"confirmed": True})
    """
    out = subprocess.run([sys.executable, "-c", code, HERE], capture_output=True, text=True, timeout=30)
    check("restored before exit: " + out.stdout + out.stderr, out.stdout.split() == ["True", "True"])


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
