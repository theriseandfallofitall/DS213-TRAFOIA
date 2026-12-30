#!/usr/bin/env python3
"""gui.py - zero-dependency live web GUI for the DS213 scope.

The PC-side oscilloscope view (DESIGN.md goal 3). Serves a browser page with a
live graticule + colored traces + the scope's own measurements, plus a full
control panel that drives every menu item, the generator, autoscale, run/hold and
the position/trigger side-knobs -- all over the existing USB control channel
(ds213ctl.Scope, no new USB interface). Stdlib only (http.server): no Qt / Tk /
Flask / numpy, so it runs anywhere Python does.

  python3 gui.py                 # drive the real device (auto-find /dev/sdX)
  python3 gui.py --synthetic     # no hardware: a moving fake signal, for UI work
  python3 gui.py --port 9000 --dev /dev/sdb --host 0.0.0.0

Then open http://127.0.0.1:8213 . The control channel is ~0.3 s/command, so the
trace refresh is a steady ~1-2 Hz, not a CRT -- honest to what the channel gives.
Pairs with ds213ctl.py (CLI / API) and screenshot.py (static PNG of the same data).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import threading
import time
from urllib.parse import urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import ds213ctl
import gui_backup
import gui_generator
import gui_response
import gui_views
import screenshot
from ds213ctl import ITEMS, VALUES, ITEM_META, MEAS_CH, NODATA, meas_value

# Panels in their own files. Each has JS (a function named BUILD that returns its section),
# ROUTES {path: fn(backend, request)} and Fake, the part of ds213ctl.Scope it needs for --synthetic.
PANELS = (gui_generator, gui_views, gui_response, gui_backup)

# Control items surfaced in the GUI panel (curated subset of ITEMS -- the live
# scope knobs, not the cursor/cal internals like CAL/V_1/T_0/XNP/BTY).
CONTROL_ITEMS = ["CPA", "RNA", "CPB", "RNB", "TIM", "TRG", "SYN", "V_T",
                 "OUT", "FRQ", "T3S", "T4S", "TM1", "TM2", "VM1", "VM2", "RUN", "XNP", "T_0", "BTY"]
MEAS_ORDER = ["Vpp", "Vmax", "Vmin", "Vavg", "Vrms", "Frq", "Cyc", "Duty"]

_TIM_UNIT = {"S": 1.0, "mS": 1e-3, "uS": 1e-6, "nS": 1e-9}


def tim_seconds(label):
    """'500mS' / '2uS' / '1S' -> seconds-per-division as a float."""
    m = re.match(r"([\d.]+)\s*([a-zA-Z]+)", label)
    return float(m.group(1)) * _TIM_UNIT[m.group(2)]


def pick_tim(frq, cycles=3, divs=12):
    """TIM index that shows ~`cycles` periods across the `divs`-division screen for
    a signal of `frq` Hz. Picks the timebase whose sec/div is closest to the ideal."""
    if not frq or frq <= 0:
        return None
    target = cycles / (frq * divs)
    secs = [tim_seconds(lbl) for lbl in VALUES["TIM"]]
    return min(range(len(secs)), key=lambda i: abs(secs[i] - target))


def _is_flat(samples):
    """A capture with no usable swing (off-screen, hidden, or no signal)."""
    valid = [v for v in samples if v != NODATA and 0 <= v <= 200]
    return (not valid) or (max(valid) - min(valid) < 5)


def track_integrity(tracks):
    """Per-track sanity of a capture, so the user can SEE the data is real and not
    a clipped/empty/garbled frame: valid sample count (!= no-data), value range
    (must be 0..200 px), and whether the trace is flat (off-screen or no signal).
    A track is 'ok' when it has a healthy number of in-range samples."""
    out, all_ok = {}, True
    for name, s in tracks.items():
        n = len(s)
        valid = [v for v in s if v != NODATA]
        inrange = [v for v in valid if 0 <= v <= 200]
        lo, hi = (min(inrange), max(inrange)) if inrange else (0, 0)
        ok = n > 0 and len(inrange) == len(valid) and len(valid) >= n // 3
        out[name] = {"n": n, "valid": len(valid), "bad": len(valid) - len(inrange),
                     "lo": lo, "hi": hi, "flat": hi == lo, "ok": ok}
        all_ok = all_ok and ok
    return {"tracks": out, "ok": all_ok}


# --------------------------------------------------------------------------- #
# Backends: a live one wrapping Scope, and a hardware-free synthetic one. Both
# expose the same surface; the HTTP layer never touches the device directly.
# --------------------------------------------------------------------------- #
SCREEN_OPEN = "An analysis view or the decoder is open on the scope: close it to see the trace"


class LiveBackend:
    """Serialised access to a real DS213 over the control channel, resilient to the
    device disappearing: the DS213 re-enumerates on a power blip (/dev/sdb<->sdc,
    transient size 0), so every device call runs under _io(), which transparently
    reconnects and degrades to a clean 'disconnected' state instead of crashing."""

    synthetic = False

    def __init__(self, dev=None):
        self._dev_arg = dev
        self.scope = None
        self.lock = threading.Lock()
        self.action_lock = threading.Lock()
        self._cache_lock = threading.Lock()
        self.menu = {}                       # last-read menu values, for track gating
        self.ypos = {"A": None, "B": None, "C": None, "D": None}   # refreshed from device readback
        self._capa = None                    # None=unknown, True/False=CAPA support
        self._capa_probe_at = 0.0
        self._frame_cache = None
        self._frame_cache_at = 0.0
        self._reboot_until = 0.0             # don't touch the block device until this time
        self.paused = False                  # explicit USB release for MCP/other clients
        self.conn = {"state": "connecting", "dev": None, "msg": ""}
        self._connect()                      # best-effort; never fatal at startup

    @property
    def label(self):
        return f"device {self.scope.dev}" if self.scope else "device (waiting…)"

    # -- connection lifecycle ------------------------------------------------ #
    def _connect(self):
        """(Re)find one verified scope disk. Ambiguous candidates stay disconnected;
        the next poll retries discovery after re-enumeration."""
        if self._dev_arg is not None:
            cands = [self._dev_arg]
        else:
            found = ds213ctl.find_scope_disk()
            cands = found if isinstance(found, list) else ([found] if found else [])
        if len(cands) > 1:
            self.scope = None
            self.conn = {"state": "disconnected", "dev": None,
                         "msg": f"multiple DS213 candidates: {cands}"}
            return False
        last = "no scope disk found"
        for d in cands:
            try:
                sc = ds213ctl.Scope(d)
            except (OSError, ValueError) as e:
                last = str(e); continue
            self.scope = sc
            self._capa = None                # re-probe CAPA on the fresh device
            self.conn = {"state": "live", "dev": sc.dev, "msg": ""}
            return True
        self.scope = None
        self.conn = {"state": "disconnected", "dev": None, "msg": last}
        return False

    def _drop(self, e):
        """Tear down after an I/O error (unplug); the next call re-finds the disk."""
        try:
            if self.scope:
                self.scope.close()
        except OSError:
            pass
        self.scope = None
        with self._cache_lock:
            self._frame_cache = None
        self.conn = {"state": "disconnected", "dev": None, "msg": str(e)}

    def invalidate_frame(self):
        with self._cache_lock:
            self._frame_cache = None

    def _io(self, fn, default, wait=0.2):
        """Run fn(scope) under the lock, reconnecting first if needed. An OSError
        (device gone) drops the link and returns `default`; per-command TimeoutError/
        ValueError are left for fn to swallow item-by-item.

        During the post-reboot grace window we do NOT touch the block device at all:
        right after RST the old /dev/sdX node lingers in a half-dead state and an
        O_DIRECT read on it BLOCKS for the kernel USB I/O timeout (tens of seconds)
        while holding this lock -- which stalls every GUI request and is why the GUI
        appeared unable to rediscover the scope. Waiting the window out lets the device
        finish re-enumerating, then the first reconnect opens the fresh node cleanly."""
        if not self.lock.acquire(timeout=wait):
            self.conn = {"state": "busy", "dev": getattr(self.scope, "dev", None),
                         "msg": "scope I/O is still pending"}
            return self._failure(default, TimeoutError("scope I/O is busy; retry shortly"))
        try:
            if time.monotonic() < self._reboot_until:
                self.conn = {"state": "rebooting", "dev": None,
                             "msg": "device rebooting…"}
                return default
            if self.paused:
                return self._failure(default, RuntimeError("USB link released for another client"))
            if self.scope is None and not self._connect():
                return default
            try:
                result = fn(self.scope)
                if self.conn.get("state") == "busy":
                    self.conn = {"state": "live", "dev": self.scope.dev, "msg": ""}
                return result
            except TimeoutError as e:
                self._drop(e)
                return self._failure(default, e)
            except OSError as e:
                self._drop(e)
                return self._failure(default, e)
            except ValueError as e:
                return self._failure(default, e)
        finally:
            self.lock.release()

    def _action_io(self, fn, default):
        """Serialize a mutating GUI action separately from background reads. It waits for a
        read that is under way: a button press must not be lost to the page's own polling."""
        if not self.action_lock.acquire(blocking=False):
            return {"ok": False, "error": "another device action is already running"}
        try:
            return self._io(fn, default, wait=3.0)
        finally:
            self.action_lock.release()

    def link(self, release):
        if not self.lock.acquire(timeout=0.2):
            return {"ok": False, "error": "scope I/O is busy"}
        try:
            if release:
                if self.scope:
                    self.scope.close()
                    self.scope = None
                self.invalidate_frame()
                self.paused = True
                self.conn = {"state": "released", "dev": None, "msg": "USB link released for another client"}
                return {"ok": True, "released": True}
            self.paused = False
            if time.monotonic() < self._reboot_until:
                return {"ok": False, "released": False, "conn": self.conn,
                        "error": "device is rebooting; wait for reconnect"}
            if self.scope is None:
                self._connect()
            return {"ok": self.scope is not None, "released": False, "conn": self.conn,
                    **({"error": self.conn.get("msg") or "device not connected"} if self.scope is None else {})}
        finally:
            self.lock.release()

    @staticmethod
    def _failure(default, error):
        if isinstance(default, dict) and default.get("ok") is False:
            return {**default, "msg": str(error), **({"error": str(error)} if "error" in default else {})}
        if isinstance(default, dict) and "error" in default:
            return {**default, "error": str(error)}
        return default

    def read_menu(self, items=None):
        items = items or CONTROL_ITEMS
        if self.paused or time.monotonic() < self._reboot_until or self.action_lock.locked():
            return {**{it: self.menu.get(it) for it in items},
                    **{"YN_"+ch: value for ch, value in self.ypos.items()},
                    "conn": dict(self.conn), "released": self.paused}

        def fn(s):
            out = {}
            for it in items:
                try:
                    out[it] = s.get(it)
                except ds213ctl.UnsupportedCommand:
                    out[it] = None
                except (TimeoutError, OSError, ValueError) as e:
                    self._drop(e)
                    out.update({name: None for name in items if name not in out})
                    return out
            self.menu.update({k: v for k, v in out.items() if v is not None})
            for ch in ("A", "B", "C", "D"):
                try:
                    self.ypos[ch] = s.get_position(ch)
                except ds213ctl.UnsupportedCommand:
                    break
                except (OSError, ValueError) as e:
                    self._drop(e)
                    break
            for ch in "ABCD":
                out["YN_"+ch] = self.ypos[ch]
            try:
                out["trigger_source"] = "ABCD"[s.get_trigger("A")[1]]
            except ds213ctl.UnsupportedCommand:
                pass
            return out
        result = self._io(fn, {it: None for it in items})
        return {**result, "conn": dict(self.conn), "released": self.paused}

    def _track_names(self):
        names = ["CHA", "CHB"]
        if self.menu.get("T3S", 0):
            names.append("TRK3")
        if self.menu.get("T4S", 0):
            names.append("TRK4")
        return names

    def read_traces(self):
        return self.read_frame()["tracks"]

    def read_frame(self):
        """Return traces with scale, timebase and ground from one serialized frame.
        The short cache lets the GUI and recorder share acquisitions."""
        now = time.monotonic()
        with self._cache_lock:
            if self._frame_cache is not None and now - self._frame_cache_at < 0.12:
                return self._frame_cache
            cached = self._frame_cache
        names = self._track_names()

        def fn(s):
            now = time.monotonic()
            if self._capa is not False or now >= self._capa_probe_at:
                try:
                    if hasattr(s, "capture_frame"):
                        packed = s.capture_frame()
                        allt, values, ypos = packed["tracks"], packed["menu"], packed["ypos"]
                    else:
                        allt = s.capture_all()
                        values = {item: s.get(item) for item in ("RNA", "RNB", "TIM", "CPA", "CPB")}
                        ypos = {"A": s.get_position("A"), "B": s.get_position("B")}
                    self._capa = True
                    self.menu.update(values)
                    tracks = {nm: allt[nm] for nm in self._track_names() if nm in allt}
                except ds213ctl.UnsupportedCommand:
                    self._capa = False
                    self._capa_probe_at = now + 30.0
                    try:
                        values = {item: s.get(item) for item in ("RNA", "RNB", "TIM", "CPA", "CPB")}
                        ypos = {"A": s.get_position("A"), "B": s.get_position("B")}
                        tracks = self._capture_individual(s, names)
                    except ds213ctl.ScreenOpenError:
                        return self._screen_open(names)
                    except (TimeoutError, OSError, ValueError) as e:
                        self._drop(e)
                        return self._empty_frame(names)
                except ds213ctl.ScreenOpenError:
                    return self._screen_open(names)
                except (TimeoutError, OSError, ValueError) as e:
                    self._drop(e)
                    return self._empty_frame(names)
            else:
                try:
                    values = {item: s.get(item) for item in ("RNA", "RNB", "TIM", "CPA", "CPB")}
                    ypos = {"A": s.get_position("A"), "B": s.get_position("B")}
                    tracks = self._capture_individual(s, names)
                except ds213ctl.ScreenOpenError:
                    return self._screen_open(names)
                except (TimeoutError, OSError, ValueError) as e:
                    self._drop(e)
                    return self._empty_frame(names)
            if self.conn.get("msg") == SCREEN_OPEN:
                self.conn = {**self.conn, "msg": ""}
            self.menu.update(values)
            self.ypos = ypos
            frame = {"tracks": tracks, "menu": dict(values), "ypos": dict(self.ypos)}
            with self._cache_lock:
                self._frame_cache, self._frame_cache_at = frame, time.monotonic()
            return frame
        result = self._io(fn, self._empty_frame(names))
        # Keep the last good trace visible while a slow USB request is pending.
        if not result["tracks"] and cached is not None and self.conn.get("state") == "busy":
            return cached
        return result

    def _screen_open(self, names):
        """The link works: say why there is no trace and keep it."""
        self.conn = {**self.conn, "msg": SCREEN_OPEN}
        return self._empty_frame(names)

    @staticmethod
    def _empty_frame(names):
        return {"tracks": {nm: [] for nm in names}, "menu": {}, "ypos": {"A": None, "B": None}}

    @staticmethod
    def _capture_individual(s, names):
        return {nm: s.capture(nm) for nm in names}

    def read_meas(self):
        def fn(s):
            out = {}
            for ch in ("A", "B"):
                try:
                    out[ch] = s.measure(ch)
                except (ds213ctl.UnsupportedCommand, ds213ctl.ScreenOpenError):
                    out[ch] = None
                except (TimeoutError, OSError, ValueError) as e:
                    self._drop(e)
                    out[ch] = None
                    out.update({later: None for later in ("A", "B") if later not in out})
                    break
            return out
        return self._io(fn, {"A": None, "B": None})

    def set_item(self, item, val):
        def fn(s):
            reply = s.set(item, val)
            cur = int(reply.split()[-1]) if isinstance(reply, str) else s.get(item)
            self.menu[item] = cur
            self.invalidate_frame()
            return cur
        return self._action_io(fn, {"error": "device disconnected or write outcome unknown"})

    def device_settings(self, **kwargs):
        def fn(s):
            text_size = kwargs.pop("text_size", None)
            looks = {key: kwargs.pop(key, None) for key in ("theme", "layout")}
            out = s.device_settings(**kwargs)
            if text_size is not None:
                out["text_size"] = s.text_size(text_size)
            for key, value in looks.items():
                try:
                    out[key] = getattr(s, key)(value)
                except ds213ctl.UnsupportedCommand:      # firmware without it
                    if value is not None:
                        raise
            return out
        return self._action_io(fn,
                               {"ok": False, "error": "device settings unavailable"})

    def settings_page(self, page):
        return self._action_io(lambda s: {"page": s.settings_page(page)},
                               {"ok": False, "error": "settings page unavailable"})

    def settings_navigate(self, action):
        return self._action_io(lambda s: {"action": action, "page": s.settings_navigate(action)},
                               {"ok": False, "error": "settings navigation unavailable"})

    def cursors(self, **kwargs):
        return self._action_io(lambda s: s.cursors(**kwargs),
                               {"ok": False, "error": "cursor control unavailable"})

    def probe_status(self, ch, rng):
        return self._io(lambda s: s.probe_get(ch, rng), {"ok": False, "error": "probe status unavailable"})

    def probe_action(self, action, ch, rng=None, confirmed=False):
        def fn(s):
            if action == "zero":
                if confirmed is not True:
                    return {"ok": False, "error": "confirm the physically shorted input first"}
                return {"ok": True, **s.probe_zero(ch, shorted_confirmed=True)}
            if action == "status":
                return {"ok": True, **s.probe_get(ch, rng)}
            if action == "reset":
                return {"ok": True, "response": s.probe_reset(ch)}
            if action in ("on", "off"):
                return {"ok": True, "response": s.probe_toggle(ch, action == "on")}
            raise ValueError("unknown probe action")
        return self._action_io(fn, {"ok": False, "error": "probe action unavailable"})

    def user_wave(self, number):
        def fn(scope):
            result = scope.user_wave(number)
            return result if result["ok"] else {**result, "error": f"{result['file']}: {result['state']}"}
        return self._action_io(fn, {"ok": False, "error": "user waveform unavailable"})

    def file_action(self, action, number, overwrite=False):
        def fn(scope):
            result = scope.file_action(action, number, overwrite=False)
            ok = result.get("status") == "ok" and result.get("error_code", 0) == 0
            return {**result, "ok": ok,
                    **({} if ok else {"error": result.get("error_name") or "file operation failed"})}
        return self._action_io(fn, {"ok": False, "error": "file tool unavailable"})

    def snapshot(self):
        return self._io(lambda s: s.snapshot(), None, wait=3.0)

    def device_screen(self):
        """TRUE LCD screenshot rows, or None if the SROW firmware isn't present."""
        return self._io(lambda s: s.device_screen(), None, wait=3.0)

    def autoscale(self, ch, coupling=None):
        """Use the calibrated device sweep without changing probe or coupling."""
        key = str(ch).upper()
        if key not in ("A", "B"):
            raise ValueError("autoscale requires A or B")
        def fn(scope):
            result = dict(scope.scale_channel(key))
            result["range"] = ds213ctl.vdiv_label(result["range_index"], scope.get("CP" + key))
            result["fill_pct"] = round(result["span"] / 2, 1)
            self.ypos[key] = result["yn"]
            self.invalidate_frame()
            if result["status"] != "ok":
                result["error"] = result["status"].replace("_", " ")
            return result
        return self._action_io(fn, {"error": "device disconnected or scale outcome unknown"})

    def position(self, ch, val):
        key = "ABCD"[int(ch)] if str(ch).isdigit() else str(ch).upper()
        def fn(s):
            s.position(ch, val)
            actual = int(s.get_position(ch))
            self.ypos[key] = actual
            self._frame_cache = None
            return actual
        return self._action_io(fn, {"error": "device disconnected or write outcome unknown"})

    def trigger(self, ch, val):
        return self._action_io(lambda scope: (scope.trigger_level(ch, val), scope.get_trigger(ch)[0])[1],
                               {"error": "device disconnected or trigger outcome unknown"})

    def autoset(self, src="A"):
        """Delegate calibrated scaling and timebase selection to firmware AUTO."""
        def fn(scope):
            response = scope.autoset()
            self.invalidate_frame()
            source = scope.get_trigger("A")[1]
            ch = "ABCD"[source]
            out = {"ok": "none" not in response.lower() and "t/o" not in response.lower(),
                   "msg": response, "ch": ch, "tim": VALUES["TIM"][scope.get("TIM")]}
            if ch in "AB":
                out["range"] = ds213ctl.vdiv_label(scope.get("RN"+ch), scope.get("CP"+ch))
            return out
        return self._action_io(fn, {"ok": False, "msg": "device disconnected or AUTO outcome unknown"})

    # --- on-device routines exposed straight from the firmware control channel ---
    def fw_autoset(self):
        """Run the FIRMWARE auto set (on-device AUTO: auto V/div + time/div + centre +
        trigger). Blocking on the device (~few s). Distinct from autoset() above, which
        is the host-side hunt; both frame the signal but this one runs entirely on-chip."""
        return self._io(lambda s: {"ok": True, "msg": s.autoset()},
                        {"ok": False, "msg": "device disconnected or operation outcome unknown"})

    def zero(self):
        return self._io(lambda s: {"ok": True, "msg": s.zero()},
                        {"ok": False, "msg": "device not connected"})

    def calibrate(self):
        def fn(scope):
            response = scope.calibrate()
            fields = response.split()
            partial = fields[:3] == ["OK", "CAL", "PARTIAL"]
            if fields != ["OK", "CAL"] and not (partial and len(fields) == 5):
                return {"ok": False, "error": response or "calibration failed"}
            masks = {"A": int(fields[3]), "B": int(fields[4])} if partial else {"A": 0, "B": 0}
            skipped = {ch: [VALUES["RNA"][i] for i in range(10) if mask & (1 << i)]
                       for ch, mask in masks.items()}
            details = "; ".join(ch+": "+", ".join(ranges) for ch, ranges in skipped.items() if ranges)
            return {"ok": True, "partial": partial, "skipped_ranges": skipped,
                    "msg": "Calibration partial; skipped "+details if partial else response}
        return self._action_io(fn, {"ok": False, "msg": "device not connected"})

    def reboot(self):
        if not self.lock.acquire(timeout=0.2):
            return {"ok": False, "msg": "scope I/O is busy; reboot command was not sent"}
        try:
            if self.paused:
                return {"ok": False, "msg": "USB link is released; resume it before reboot"}
            if time.monotonic() < self._reboot_until:
                return {"ok": False, "msg": "device is already rebooting; wait for reconnect"}
            if self.scope is None and not self._connect():
                return {"ok": False, "msg": "device not connected"}
            try:
                msg = self.scope.reboot()
            except (TimeoutError, OSError, ValueError) as e:
                return {"ok": False, "msg": f"reboot outcome unknown: {e}"}
            self._drop(Exception("device rebooting"))
            self._reboot_until = time.monotonic() + 10.0
            self.conn = {"state": "rebooting", "dev": None, "msg": "device rebooting…"}
            return {"ok": True, "msg": msg}
        finally:
            self.lock.release()

    def diagnostic(self, action):
        methods = {"dtest": "dtest", "log": "decode_log", "terminal": "term_buffer"}
        if action not in methods:
            raise ValueError("unknown diagnostic")
        return self._action_io(lambda scope: {"ok": True, "result": (scope._exchange("DTEST", "DTEST", parse=lambda text, data: text) if action == "dtest" else getattr(scope, methods[action])())},
                               {"ok": False, "error": "diagnostic unavailable"})

    def decode(self, proto="UART", baud="9600", src="A"):
        return self._io(lambda s: {"ok": True, **s.decode(proto, baud, src)},
                        {"ok": False, "msg": "device not connected"})


class FakeScope(*(panel.Fake for panel in PANELS)):
    """What the panels ask of a Scope, without one."""


class SyntheticBackend:
    """No device: a slowly drifting sine (CH A) + square (CH B) so the UI and
    canvas can be built/demoed with nothing plugged in. Mirrors the live surface."""

    synthetic = True

    def __init__(self):
        self.lock = threading.Lock()
        self.action_lock = threading.Lock()
        self.scope = FakeScope()
        self.menu = {it: (ITEM_META[it][0]) for it in CONTROL_ITEMS}
        self.menu.update({"RNA": 8, "RNB": 8, "TIM": 14, "OUT": 3, "FRQ": 10,
                          "RUN": 1, "CPA": 2, "CPB": 2, "V_T": 100})
        self.ypos = {"A": 100, "B": 100, "C": 100, "D": 100}
        self.files = set()
        self.trigger_source = "A"
        self.device_prefs = {"backlight": 80, "volume": 10, "standby": 5, "pc_link": True, "text_size": 0,
                             "theme": "classic", "layout": "classic"}
        self.cursor_values = {"v1": 112, "v2": 87, "t1": 90, "t2": 120}
        self.phase = 0.0

    label = "synthetic (no device)"
    conn = {"state": "synthetic", "dev": "synthetic", "msg": ""}

    def link(self, release):
        self.paused = bool(release)
        self.conn = {"state": "released" if release else "synthetic", "dev": "synthetic", "msg": ""}
        return {"ok": True, "released": self.paused, "conn": self.conn}

    def read_menu(self, items=None):
        items = items or CONTROL_ITEMS
        return {**{it: self.menu.get(it) for it in items}, **{"YN_"+ch:v for ch,v in self.ypos.items()},
                "trigger_source": self.trigger_source, "conn": dict(self.conn), "released": getattr(self,"paused",False)}

    def _io(self, fn, default, wait=0.2):
        try:
            return fn(self.scope)
        except (OSError, ValueError) as e:
            return LiveBackend._failure(default, e)

    def _action_io(self, fn, default):
        if not self.action_lock.acquire(blocking=False):
            return {"ok": False, "error": "another device action is already running"}
        try:
            return self._io(fn, default)
        finally:
            self.action_lock.release()

    def read_traces(self):
        return self.read_frame()["tracks"]

    def read_frame(self):
        now = time.monotonic()
        with self.lock:
            if getattr(self, "_frame_cache", None) is not None and now - self._frame_cache_at < 0.12:
                return self._frame_cache
            tracks = self._make_traces()
            self._frame_cache = {"tracks": tracks, "menu": dict(self.menu),
                                 "ypos": dict(self.ypos)}
            self._frame_cache_at = time.monotonic()
            return self._frame_cache

    def invalidate_frame(self):
        with self.lock:
            self._frame_cache = None

    def _make_traces(self):
        self.phase += 0.35
        a = [int(100 + 80 * math.sin(x / 14 + self.phase)) for x in range(360)]
        period = 40
        b = [60 if ((x + int(self.phase * 6)) // (period // 2)) % 2 else 150
             for x in range(360)]
        out = {"CHA": a, "CHB": b}
        if self.menu.get("T3S", 0):
            out["TRK3"] = [(av + bv) // 2 for av, bv in zip(a, b)]
        if self.menu.get("T4S", 0):
            out["TRK4"] = [200 - av for av in a]
        return out

    def read_meas(self):
        return {"A": {"Vpp": "1.60V", "Vmax": "1.80V", "Vmin": "0.20V",
                      "Vavg": "1.00V", "Vrms": "1.13V", "Frq": "13.3KHz",
                      "Cyc": "75.0uS", "Duty": "50%"},
                "B": {"Vpp": "2.20V", "Vmax": "1.10V", "Vmin": "-1.10V",
                      "Vavg": "0.00V", "Vrms": "1.10V", "Frq": "20.0KHz",
                      "Cyc": "50.0uS", "Duty": "50%"}}

    def _clamp(self, item, val):
        lo, hi, _ = ITEM_META[item]
        return max(lo, min(hi, int(val)))

    def set_item(self, item, val):
        self.menu[item] = self._clamp(item, val)
        return self.menu[item]

    def device_settings(self, **kwargs):
        self.device_prefs.update({k:v for k,v in kwargs.items() if v is not None})
        return dict(self.device_prefs)

    def user_wave(self, number):
        return {"ok": True, "file": f"WAVE{int(number)}.TXT", "state": "ok", "points": 100}
    def settings_page(self, page): return {"page": int(page)}
    def settings_navigate(self, action): return {"action": action, "page": 0}
    def cursors(self, **kwargs):
        self.cursor_values.update(kwargs)
        return {"ok": True, **self.cursor_values}
    def probe_status(self, ch, rng):
        return {"channel": 0 if str(ch).upper() == "A" else 1, "range": int(rng),
                "enabled": False, "offset_ticks": 0, "noise_pp_adc_counts": 0}
    def probe_action(self, action, ch, rng=None, confirmed=False):
        if action == "zero" and confirmed is not True:
            return {"ok": False, "error": "confirm the physically shorted input first"}
        return {"ok": True, "action": action, "channel": ch, "range": rng,
                "partial": False, "skipped_ranges": []}
    def file_action(self, action, number, overwrite=False):
        number = int(number)
        kind = "SAVE_WAVE" if action == "LOAD_WAVE" else action
        key = (kind, number)
        if action == "LOAD_WAVE" and key not in self.files:
            return {"ok": False, "error": "file does not exist", "error_code": 4}
        if action.startswith("SAVE"):
            if key in self.files and not overwrite:
                return {"ok": False, "error": "file already exists", "error_code": 5}
            self.files.add(key)
        return {"ok": True, "action": action, "number": number, "status": "synthetic", "error_code": 0, "error_name": "OK"}

    def snapshot(self):
        tracks = self.read_traces()
        labels = {it: (VALUES[it][self.menu[it]] if it in VALUES
                       and 0 <= self.menu.get(it, 0) < len(VALUES[it]) else self.menu.get(it))
                  for it in CONTROL_ITEMS}
        return {"tracks": tracks, "meas": self.read_meas(), "labels": labels}

    def device_screen(self):
        return None                              # no hardware to read GRAM from

    def autoscale(self, ch, coupling=None):
        key = "A" if ch in ("A", "a", 0, "0") else "B"
        self.ypos[key] = 100
        return {"range": "2V", "yn": 100, "fill_pct": 80}

    def position(self, ch, val):
        key = "ABCD"[int(ch)] if str(ch).isdigit() else str(ch).upper()
        self.ypos[key] = int(val)
        return int(val)

    def trigger(self, ch, val):
        self.trigger_source = str(ch).upper()
        self.menu["V_T"] = int(val)
        return int(val)

    def autoset(self, src="A"):
        self.menu.update({"RUN": 1, "SYN": 0, "TRG": 1, "TIM": 14, "V_T": 100})
        return {"ok": True, "ch": "A", "range": "1V", "tim": VALUES["TIM"][14],
                "frq": 13300.0, "vpp": 1.6, "channels": ["A", "B"]}

    def fw_autoset(self):
        self.menu.update({"RUN": 1, "SYN": 0, "TRG": 1, "TIM": 14})
        return {"ok": True, "msg": "OK AUTO (synthetic)"}

    def zero(self):
        return {"ok": True, "msg": "OK ZERO (synthetic)"}

    def calibrate(self):
        return {"ok": True, "msg": "OK CAL (synthetic)"}

    def reboot(self):
        return {"ok": True, "msg": "RST (synthetic)"}

    def diagnostic(self, action):
        return {"ok": True, "result": "DTEST 7" if action == "dtest" else "Synthetic decoder " + action}

    def decode(self, proto="UART", baud="9600", src="A"):
        return {"ok": True, "baud": 9600, "bytes": list(b"hello\r\n"),
                "hex": "68 65 6C 6C 6F 0D 0A", "ascii": "hello..",
                "text": "hello\r\n"}


# --------------------------------------------------------------------------- #
# Waveform recorder: server-side capture of live frames -> standard scope CSV.
# Pixels are converted to engineering units using the live menu state -- the
# screen is 12 horizontal divisions of TIM sec/div (30 px/div) and 8 vertical
# divisions of V/div (25 px/div), with ground at the tracked Yn.
# --------------------------------------------------------------------------- #
PX_PER_DIV_X = ds213ctl.CAP_LEN / 12.0     # 360 px / 12 div = 30 px/div
PX_PER_DIV_Y = 200 / 8.0                    # 200 px / 8 div  = 25 px/div
_V_UNIT = {"uV": 1e-6, "mV": 1e-3, "V": 1.0}


def range_volts(label):
    """'10mV' / '0.5V' / '10V' -> volts-per-division as a float."""
    m = re.match(r"([\d.]+)\s*([a-zA-Z]+)", label)
    return float(m.group(1)) * _V_UNIT[m.group(2)]


def _idx_label(item, idx):
    return VALUES[item][idx] if (idx is not None and 0 <= idx < len(VALUES[item])) else None


class Recorder:
    """Capture live frames over time and export a standard oscilloscope CSV
    (metadata header + Time(s),CHA(V),CHB(V)). Three modes:
      manual   -- record until stop()
      duration -- record for N seconds then stop on its own
      single   -- capture one armed frame then stop (the 'trigger-armed' shot)
    A worker remains active when browser polling pauses. Backend frame caching lets
    polling clients share its acquisition; session ids reject late frames after a
    Stop/Start. History is bounded."""

    MAX_FRAMES = 1000

    def __init__(self, backend):
        self.backend = backend
        self.lock = threading.Lock()
        self.frames = []
        self.dropped = 0
        self._latest = None
        self.active = False
        self.mode = None
        self.seconds = 0.0
        self.t_start = 0.0
        self._session = 0

    def start(self, mode="manual", seconds=10.0):
        with self.lock:
            if self.active:
                return self._status_locked()
            self._session += 1
            self.frames = []
            self.dropped = 0
            self._latest = None
            self.mode = mode if mode in ("manual", "duration", "single") else "manual"
            self.seconds = max(0.1, float(seconds))
            self.active = True
            self.t_start = time.monotonic()
            token = self._session
        if hasattr(self.backend, "invalidate_frame"):
            self.backend.invalidate_frame()
        threading.Thread(target=self._run, args=(token,), daemon=True).start()
        return self.status()

    def _run(self, token):
        while True:
            with self.lock:
                if token != self._session or not self.active:
                    return
                if self.mode == "duration" and time.monotonic() - self.t_start >= self.seconds:
                    self.active = False
                    return
            frame = self.backend.read_frame()
            self.observe(token, frame)
            with self.lock:
                if token != self._session or not self.active:
                    return
                if self.mode == "single":
                    return
            time.sleep(0.05)

    def token(self):
        with self.lock:
            if self.active and self.mode == "duration" and time.monotonic() - self.t_start >= self.seconds:
                self.active = False
            return self._session if self.active else None

    def observe(self, token, frame):
        if token is None:
            return
        with self.lock:
            if token != self._session or not self.active:
                return
            if self.mode == "duration" and time.monotonic() - self.t_start >= self.seconds:
                self.active = False
                return
            menu, ypos = frame.get("menu", {}), frame.get("ypos", {})
            if not any(frame.get("tracks", {}).get(ch) for ch in ("CHA", "CHB")):
                self._latest = None
                self.dropped += 1
                if self.mode == "single":
                    self.active = False
                return
            self._latest = frame
            self.frames.append({
                "t": time.monotonic() - self.t_start,
                "CHA": frame.get("tracks", {}).get("CHA", []),
                "CHB": frame.get("tracks", {}).get("CHB", []),
                "rna": menu.get("RNA"), "rnb": menu.get("RNB"), "tim": menu.get("TIM"),
                "cpa": menu.get("CPA"), "cpb": menu.get("CPB"),
                "yna": ypos.get("A"), "ynb": ypos.get("B"),
            })
            if len(self.frames) > self.MAX_FRAMES:
                count = len(self.frames) - self.MAX_FRAMES
                del self.frames[:count]
                self.dropped += count
            if self.mode == "single":
                self.active = False

    def stop(self):
        with self.lock:
            self._session += 1
            self.active = False
        return self.status()

    def _status_locked(self):
        return {"recording": self.active, "frames": len(self.frames),
                "mode": self.mode,
                "dropped": self.dropped,
                "elapsed": round(time.monotonic() - self.t_start, 2) if self.t_start else 0.0}

    def status(self):
        with self.lock:
            return self._status_locked()

    def latest_frame(self):
        with self.lock:
            return self._latest if self.active else None

    def csv_rows(self):
        """Yield CSV rows so HTTP can stream without a second full-size copy."""
        with self.lock:
            frames = tuple(self.frames)
            mode = self.mode
        yield "# DS213 scope waveform export\n"
        yield f"# backend,{self.backend.label}\n# mode,{mode}\n# frames,{len(frames)}\n"
        if frames:
            f0 = frames[0]
            yield (f"# timebase,{_idx_label('TIM', f0['tim']) or '?'}\n"
                   f"# CHA_Vdiv,{_idx_label('RNA', f0['rna']) or '?'}\n"
                   f"# CHB_Vdiv,{_idx_label('RNB', f0['rnb']) or '?'}\n"
                   f"# px_per_div_x,{PX_PER_DIV_X:g}\n# px_per_div_y,{PX_PER_DIV_Y:g}\n")
        yield "Time(s),CHA(V),CHB(V)\n"

        def to_v(sample, yn, vpp):
            if sample is None or sample == NODATA or not (0 <= sample <= 200):
                return ""
            if yn is None or vpp is None:
                return ""
            return f"{(sample - yn) * vpp:.5g}"

        for fr in frames:
            tl = _idx_label("TIM", fr["tim"])
            dt = (tim_seconds(tl) / PX_PER_DIV_X) if tl else None
            ra, rb = _idx_label("RNA", fr["rna"]), _idx_label("RNB", fr["rnb"])
            va = (range_volts(ra) / PX_PER_DIV_Y) if ra else None
            vb = (range_volts(rb) / PX_PER_DIV_Y) if rb else None
            if fr["cpa"] is not None and va is not None: va *= (100 if fr["cpa"] >= 5 else 10 if fr["cpa"] >= 3 else 1)
            if fr["cpb"] is not None and vb is not None: vb *= (100 if fr["cpb"] >= 5 else 10 if fr["cpb"] >= 3 else 1)
            a, b = fr["CHA"], fr["CHB"]
            for i in range(max(len(a), len(b))):
                t = fr["t"] + i * dt if dt is not None else None
                ca = to_v(a[i], fr["yna"], va) if i < len(a) else ""
                cb = to_v(b[i], fr["ynb"], vb) if i < len(b) else ""
                yield f"{t:.7g}" if t is not None else ""
                yield f",{ca},{cb}\n"


# --------------------------------------------------------------------------- #
# HTTP layer
# --------------------------------------------------------------------------- #
def _meta():
    """Static description of the control surface for the frontend to build itself."""
    controls = []
    for it in CONTROL_ITEMS:
        lo, hi, kind = ITEM_META[it]
        controls.append({"id": it, "kind": kind, "min": lo, "max": hi,
                         "values": VALUES.get(it)})
    return {"controls": controls, "meas_order": MEAS_ORDER,
            "x_size": ds213ctl.CAP_LEN, "y_size": 200, "nodata": ds213ctl.NODATA,
            "track_style": {"CHA": "#50a0ff", "CHB": "#ffdc3c",
                            "TRK3": "#dc6ee6", "TRK4": "#5adc78"}}


def make_handler(backend):
    recorder = Recorder(backend)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):                 # quiet; we narrate ourselves
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj))

        def do_GET(self):
            p = self.path.split("?", 1)[0]
            if p == "/":
                return self._send(200, PAGE, "text/html; charset=utf-8")
            if p == "/api/meta":
                return self._json({"backend": backend.label, **_meta()})
            if p == "/api/menu":
                return self._json(backend.read_menu())
            if p == "/api/device-settings":
                return self._json(backend.device_settings())
            if p == "/api/cursors":
                return self._json(backend.cursors())
            if p == "/api/traces":
                frame = recorder.latest_frame() or (backend.read_frame() if hasattr(backend, "read_frame") else {
                    "tracks": backend.read_traces(), "menu": getattr(backend, "menu", {}),
                    "ypos": getattr(backend, "ypos", {})})
                tracks = frame["tracks"]
                return self._json({"tracks": tracks,
                                   "integrity": track_integrity(tracks),
                                   "conn": getattr(backend, "conn", None)})
            if p == "/api/meas":
                return self._json({"meas": backend.read_meas()})
            if p == "/api/record/status":
                return self._json(recorder.status())
            if p == "/api/record/csv":
                self.send_response(200)
                self.send_header("Content-Type", "text/csv")
                self.send_header("Content-Disposition",
                                 "attachment; filename=ds213_waveform.csv")
                self.end_headers()
                for row in recorder.csv_rows():
                    self.wfile.write(row.encode())
                return
            if p == "/api/screenshot":
                try:
                    snapshot = backend.snapshot()
                    if snapshot is None:
                        return self._json({"error": "device snapshot unavailable"}, 503)
                    png = screenshot.render_bytes(snapshot)
                except (ValueError, TimeoutError, OSError) as e:
                    return self._json({"error": str(e)}, 500)
                return self._send(200, png, "image/png")
            if p == "/api/devscreen":
                try:
                    rows = backend.device_screen()
                except (ValueError, TimeoutError, OSError) as e:
                    return self._json({"error": str(e)}, 500)
                if not rows:
                    return self._json({"error": "true LCD screenshot needs the SROW "
                                       "firmware flashed (or no hardware)"}, 501)
                return self._send(200, screenshot.device_png_bytes(rows), "image/png")
            return self._json({"error": "not found"}, 404)

        def do_POST(self):
            origin = self.headers.get("Origin")
            host = self.headers.get("Host", "")
            try:
                target = urlsplit("http://"+host)
                allowed = {"localhost", "127.0.0.1", "::1", str(self.server.server_address[0])}
                if target.hostname not in allowed or target.port != self.server.server_port or target.username or target.password:
                    return self._json({"error": "invalid local host"}, 403)
            except ValueError:
                return self._json({"error": "invalid local host"}, 403)
            if origin is not None and origin not in ("http://"+host, "https://"+host):
                return self._json({"error": "cross-origin write refused"}, 403)
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
                return self._json({"error": "application/json required"}, 415)
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 <= n <= 65536:
                    raise ValueError()
            except ValueError:
                return self._json({"error": "invalid content length"}, 400)
            try:
                req = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._json({"error": "bad json"}, 400)
            try:
                return self._json(self._dispatch(self.path, req))
            except KeyError as e:
                return self._json({"error": f"unknown {e}"}, 400)
            except (ValueError, TimeoutError, OSError) as e:
                return self._json({"error": str(e)}, 500)

        def _dispatch(self, path, req):
            if path == "/api/diagnostic":
                return backend.diagnostic(req["action"])
            if path == "/api/link":
                if req.get("release") and recorder.status().get("recording"):
                    return {"ok": False, "error": "stop recording before releasing USB"}
                return backend.link(bool(req.get("release")))
            if path == "/api/set":
                item = req["item"].upper()
                if item not in ITEMS:
                    raise KeyError(item)
                names = VALUES.get(item)
                raw = req["value"]
                if names and isinstance(raw, str) and not raw.lstrip("-").isdigit():
                    val = [n.upper() for n in names].index(raw.upper())
                else:
                    val = int(raw)
                value = backend.set_item(item, val)
                return value if isinstance(value, dict) and value.get("error") else {
                    "item": item, "value": value}
            if path == "/api/autoscale":
                ch = req.get("ch", "A")
                args = {"coupling": req["coupling"]} if "coupling" in req else {}
                return {"ch": ch, **backend.autoscale(ch, **args)}
            if path == "/api/position":
                value = backend.position(req["ch"], int(req["value"]))
                return value if isinstance(value, dict) and value.get("error") else {
                    "ch": req["ch"], "value": value}
            if path == "/api/trigger":
                value = backend.trigger(req["ch"], int(req["value"]))
                return value if isinstance(value, dict) and value.get("error") else {
                    "ch": req["ch"], "value": value}
            if path == "/api/device-settings":
                return backend.device_settings(**{k: req[k] for k in
                    ("backlight", "volume", "standby", "text_size", "theme", "layout") if k in req})
            if path == "/api/user-wave":
                return backend.user_wave(int(req["number"]))
            if path == "/api/settings/page":
                return backend.settings_page(req["page"])
            if path == "/api/settings/nav":
                return backend.settings_navigate(req["action"])
            if path == "/api/cursors":
                vals = {k: int(req[k]) for k in ("v1", "v2", "t1", "t2") if k in req}
                return backend.cursors(**vals)
            if path == "/api/probe/status":
                return backend.probe_status(req.get("ch", "A"), req.get("range", 6))
            if path == "/api/probe/action":
                action = str(req.get("action", "")).lower()
                if action == "zero" and req.get("confirmed") is not True:
                    return {"ok": False, "error": "confirm the physically shorted input first"}
                return backend.probe_action(action, req.get("ch", "A"), req.get("range"),
                                            req.get("confirmed") is True)
            if path == "/api/file":
                action = str(req.get("action", "")).upper()
                if action == "LOAD_WAVE" and req.get("confirmed") is not True:
                    return {"ok": False, "error": "confirm loading a waveform file"}
                return backend.file_action(action, int(req.get("number", 0)),
                                           False if action.startswith("SAVE_") else req.get("overwrite") is True)
            if path == "/api/autoset":
                return backend.autoset(req.get("src", "A"))
            if path == "/api/fw_autoset":
                return backend.fw_autoset()
            if path == "/api/zero":
                return backend.zero()
            if path == "/api/calibrate":
                if req.get("confirmed") is not True:
                    return {"ok": False, "error": "confirm calibration first"}
                return backend.calibrate()
            if path == "/api/reboot":
                if req.get("confirmed") is not True:
                    return {"ok": False, "error": "confirm reboot first"}
                return backend.reboot()
            if path == "/api/decode":
                return backend.decode(req.get("proto", "UART"),
                                      req.get("baud", "9600"), req.get("src", "A"))
            if path == "/api/record/start":
                return recorder.start(req.get("mode", "manual"),
                                      req.get("seconds", 10))
            if path == "/api/record/stop":
                return recorder.stop()
            if path in ("/api/response/start", "/api/backup", "/api/backup/restore") \
                    and recorder.status().get("recording"):
                return {"ok": False, "error": "stop recording first"}
            for panel in PANELS:
                if path in panel.ROUTES:
                    return panel.ROUTES[path](backend, req)
            raise KeyError(path)

    return Handler


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DS213 scope</title>
<style>
  :root { --bg:#0a0c10; --panel:#12161d; --panel2:#161b23; --line:#222b38;
          --ink:#d2dbe4; --dim:#7b8794; --acc:#50a0ff; --ok:#5adc78;
          --warn:#ffb454; --err:#ff6b6b; --cha:#50a0ff; --chb:#ffdc3c; }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--ink);
         font:13px/1.4 ui-monospace,Menlo,Consolas,monospace; }
  header { flex-wrap:wrap; display:flex; align-items:center; gap:14px; padding:9px 16px;
           border-bottom:1px solid var(--line); background:var(--panel);
           position:sticky; top:0; z-index:5; }
  header b { font-size:15px; letter-spacing:1px; color:#fff; }
  #backend { color:var(--dim); }
  #status { font-weight:600; }
  #status.live { color:var(--ok); } #status.err { color:var(--err); }
  #status.busy { color:var(--warn); }
  #integrity { color:var(--dim); font-size:11px; }
  main { display:grid; grid-template-columns:minmax(0,1fr) 500px; gap:16px; padding:16px; align-items:start; }
  #left { flex:1 1 560px; min-width:0; width:100%; }
  #scopebox { background:var(--panel); border:1px solid var(--line);
              border-radius:8px; padding:12px; }
  canvas { display:block; width:100%; aspect-ratio:1440/800; background:#04060a;
           border-radius:4px; border:1px solid #0d1218; }
  #decodebox { margin-top:12px; background:var(--panel); border:1px solid var(--line);
               border-radius:8px; padding:10px 12px; }
  #decodehdr { display:flex; align-items:center; gap:6px; flex-wrap:wrap;
               color:var(--dim); font-size:12px; margin-bottom:6px; }
  #decodehdr b { color:var(--ink); }
  #decodehdr select { font-size:11px; padding:2px 4px; background:var(--panel2);
                      color:var(--ink); border:1px solid var(--line); border-radius:4px; }
  #decodehdr button { font-size:11px; padding:2px 9px; }
  #decodemeta { flex:1; min-width:80px; }
  #decodeclear { font-size:11px; padding:2px 8px; }
  #decodeout { margin:0; max-height:180px; overflow:auto; white-space:pre-wrap;
               word-break:break-all; font:12px/1.45 ui-monospace,monospace;
               color:var(--ok); background:#04060a; border:1px solid var(--line);
               border-radius:5px; padding:8px; min-height:38px; }
  #readout { display:flex; gap:12px; margin-top:12px; }
  .card { flex:1; background:var(--panel2); border:1px solid var(--line);
          border-left-width:3px; border-radius:6px; padding:8px 11px; }
  .card .ttl { font-weight:700; margin-bottom:4px; letter-spacing:.5px; }
  .card .grid { display:grid; grid-template-columns:repeat(4,1fr); gap:3px 10px;
                font-size:11.5px; }
  .card .grid span b { color:var(--ink); font-weight:600; }
  .card .grid span { color:var(--dim); }
  .nosig { color:var(--dim); font-style:italic; }
  #side { width:500px; max-width:100%; display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px;
          align-content:start; }
  .sect { min-width:0; background:var(--panel); border:1px solid var(--line);
          border-radius:8px; padding:11px 13px; }
  .sect.wide { grid-column:1 / -1; }
  .sect h3 { margin:0 0 9px; font-size:10.5px; text-transform:uppercase;
             letter-spacing:1.2px; color:var(--dim);
             display:flex; align-items:center; gap:7px; }
  .sect h3::before { content:""; width:7px; height:7px; border-radius:2px;
                     background:var(--acc); opacity:.7; }
  .sect.chA h3::before { background:var(--cha); }
  .sect.chB h3::before { background:var(--chb); }
  .sect.wide .body { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:0 18px; }
  .row { display:flex; align-items:center; justify-content:space-between;
         gap:8px; margin:6px 0; min-height:24px; }
  .row > * { min-width:0; }
  .row > label { color:var(--dim); font-size:12px; }
  select, input[type=range] { background:#0a0e14; color:var(--ink);
         border:1px solid var(--line); border-radius:5px; }
  select { padding:3px 5px; min-width:96px; max-width:118px; cursor:pointer; }
  select:hover, input[type=range]:hover { border-color:#33404f; }
  input[type=range] { -webkit-appearance:none; height:5px; width:100px; max-width:100%;
         padding:0; accent-color:var(--acc); }
  .sld { min-width:0; display:flex; align-items:center; gap:8px; }
  .num { width:34px; text-align:right; color:var(--acc); font-size:12px; }
  button { background:#1b2735; color:var(--ink); border:1px solid var(--line);
           border-radius:5px; padding:5px 11px; cursor:pointer; font:inherit; }
  button:hover:not(:disabled) { border-color:var(--acc); background:#22354a; }
  button:disabled { opacity:.5; cursor:default; }
  button.primary { background:#1d3b28; border-color:#2f6b46; color:#aef0c4;
                   font-weight:700; letter-spacing:.5px; }
  button.primary:hover:not(:disabled) { background:#27502f; border-color:var(--ok); }
  button.full { width:100%; margin-top:4px; }
  .btnrow { flex-wrap:wrap; display:flex; gap:8px; margin-top:6px; }
  .btnrow button { flex:1; }
  .hint { color:var(--dim); font-size:10.5px; margin-top:9px; line-height:1.45; }
@media(max-width:1279px){main{grid-template-columns:minmax(0,1fr)}#side{width:100%}}
@media(max-width:640px){main{padding:8px;gap:8px}#side{grid-template-columns:1fr;width:100%}.sect.wide .body{grid-template-columns:1fr}#readout{flex-wrap:wrap}.card .grid{grid-template-columns:repeat(2,1fr)}header{position:static} .row select{min-width:65px} .card{min-width:0;flex-basis:100%} #decodehdr select{min-width:65px} }
</style></head>
<body>
<header>
  <b>DS213</b><span id="backend">…</span>
  <span id="status">connecting…</span>
  <span id="integrity" title="per-frame data validation"></span>
  <span style="flex:1"></span>
  <button id="runstop" title="run/pause acquisition (RUN: SMPL/HOLD)">⏸ pause</button>
  <button id="auto" class="primary" title="Firmware AUTO: calibrated non-clipping V/div, timebase, centre and trigger; preserves probe ratios">⚡ Auto Set</button>

  <button id="zero" title="zero all traces + cursors to screen centre">⦵ Zero</button>
  <button id="cal" title="zero-offset auto-calibration (~15s; leave inputs open)">cal</button>
  <button id="decode" title="headless UART decode of CH A over USB (DDEC firmware)">decode</button>
  <button id="reboot" title="warm-reboot the scope app (RST; into APP, not DFU)">reboot</button>
  <button id="shot" title="render a PNG of the device view from trace+menu data">device PNG</button>
  <button id="lcd" title="grab the TRUE LCD framebuffer over USB (~7s; needs SROW firmware)">real LCD</button>
  <button id="link_toggle" title="release the raw USB disk so MCP or another client can use it">release USB</button>
  <label style="color:var(--dim)">rate
    <select id="rate"><option value="60">fast</option>
      <option value="350" selected>normal</option>
      <option value="1000">slow</option>
      <option value="0">paused</option></select></label>
</header>
<main>
  <div id="left">
    <div id="scopebox"><canvas id="scope" width="1440" height="800"></canvas>
      <div class="row"><label><input type="checkbox" id="fit_view"> Fit view (visual zoom)</label><span id="view_scale" class="hint">Physical scale · 1×</span></div>
      <div class="hint">Fit view enlarges visible traces to 80% height. V/div controls and measurements always use the physical device scale.</div><div id="readout"></div></div>
    <div id="decodebox">
      <div id="decodehdr"><b>Decode</b>
        <select id="dproto" title="protocol"><option>UART</option><option>SPI</option><option>I2C</option></select>
        <select id="dbaud" title="baud (UART)"><option>9600</option><option>19200</option><option>38400</option><option>57600</option><option>115200</option><option>AUTO</option></select>
        <select id="dsrc" title="source line"><option>A</option><option>B</option><option>C</option><option>D</option></select>
        <button id="dstream" title="stream: keep capturing until stopped">▶ stream</button>
        <button id="donce" title="one capture">once</button>
        <span id="decodemeta"></span>
        <button id="decodeclear" title="clear">clear</button></div>
      <pre id="decodeout"></pre><div class="btnrow"><button id="diag_dtest">Decoder self-test</button><button id="diag_log">Last decode log</button><button id="diag_terminal">Terminal buffer</button></div>
      <details id="scope_help" class="hint"><summary>Help and front-panel controls</summary>Hold Run: Auto Set. Hold Menu: Zero All. Hold Ch: decoder. Firmware calibration adjusts zero offsets; it is not a full voltage calibration. Probe ×1 / ×10 / ×100 must match the physical probe. C/D are digital inputs. Headless decode snapshots may skip stream data. Exit the front-panel decoder before USB commands. Release USB before another client connects; resume here afterward.</details></div>
  </div>
  <div id="side"></div>
</main>
<script>
const X=360, Y=200, NODATA=255;
let META=null, MENU={}, MEAS={}, polling=false, CMAP={}, ACTION_BUSY=false, ACTION_VERSION=0;
let USB_RELEASED=false, STATUS_UNTIL=0, LAST_CONN_STATE='';
const TRIG={src:'A'};                 // active trigger source (single-channel)
const YPOS={A:100,B:100,C:100,D:100};             // last-sent vertical positions (write-only)
const YSLD={};                        // Y-pos slider refs, so autoscale can follow Yn
const $ = s => document.querySelector(s);
$('#fit_view').onchange=()=>{if(LASTTRACKS)draw(LASTTRACKS);};
['dtest','log','terminal'].forEach(action=>$('#diag_'+action).onclick=async()=>{try{const r=await actionPost('/api/diagnostic',{action});$('#decodeout').textContent=r.error||String(typeof r.result==='object'?JSON.stringify(r.result,null,2):r.result);setStatus(r.error||'Diagnostic complete',r.error?'err':'live');}catch(e){setStatus(String(e),'err');}});

let GUI_IO=0; window.DS213_READY=false;
async function getJSON(u){ GUI_IO++; try{const r=await fetch(u); return await r.json();}finally{GUI_IO--;} }
async function postJSON(u,b){ GUI_IO++; try{const r=await fetch(u,{method:'POST',
  headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}); const j=await r.json();
  if((!r.ok||j.ok===false) && !j.error) j.error=j.msg||'HTTP '+r.status; return j;}finally{GUI_IO--;} }
async function actionPost(u,b){
  if(ACTION_BUSY){ setStatus('device action already running','busy'); return {error:'device action already running'}; }
  ACTION_BUSY=true; ACTION_VERSION++;
  try{return await postJSON(u,b);}
  catch(e){return {ok:false,error:String(e)};}
  finally{ACTION_BUSY=false; ACTION_VERSION++;}
}

function setStatus(t,cls,background=false,force=false){
  if(background && !force && cls==='live' && Date.now()<STATUS_UNTIL)return;
  if(!background)STATUS_UNTIL=Date.now()+6000;
  const s=$('#status'); s.textContent=t; s.className=cls||'';
}
function syncLinkState(released,conn){
  USB_RELEASED=!!released;
  const top=$('#link_toggle'),panel=$('#link_panel');
  if(top){top.dataset.released=USB_RELEASED?'1':'0';top.textContent=USB_RELEASED?'resume USB':'release USB';}
  if(panel){panel.dataset.released=USB_RELEASED?'1':'0';panel.textContent=USB_RELEASED?'Resume USB link':'Release USB for another client';}
  const reboot=$('#reboot');if(reboot)reboot.disabled=USB_RELEASED||!!(conn&&conn.state==='rebooting');
}
async function toggleUsbLink(){
  const release=!USB_RELEASED,r=await actionPost('/api/link',{release});
  if(r.error||r.ok===false){if(r.conn)syncLinkState(r.released,r.conn);setStatus(r.error||r.msg||'USB link failed','err');return;}
  if(release)setStream(false);
  syncLinkState(r.released??release,r.conn);
  setStatus(release?'USB released for another client':'USB link resumed',release?'busy':'live');
  if(!release){await refreshMenu();await loadToolState();}
}

// ---- canvas: graticule + traces + trigger/ground overlay ------------------
// a channel is hidden on the device when its coupling is "HIDE" (CPA/CPB index 0);
// the device stops drawing it, so the GUI must too (the sample buffer still carries
// live data, which is why a hidden CHB used to keep showing on the GUI but not the LCD).
function chHidden(name){
  if(name==='CHA') return MENU['CPA']===0;
  if(name==='CHB') return MENU['CPB']===0;
  return false;
}
let VIEW={gain:1,mid:100};
const viewY=v=>100+(v-VIEW.mid)*VIEW.gain;
const deviceY=v=>VIEW.mid+(v-100)/VIEW.gain;
let LASTTRACKS=null;                   // last drawn frame, so trigger-drag can redraw live
function draw(tracks){
  LASTTRACKS=tracks;
  VIEW={gain:1,mid:100};
  if($('#fit_view').checked){
    const values=Object.entries(tracks||{}).filter(([n])=>!chHidden(n)).flatMap(([,a])=>(a||[]).filter(v=>v!==NODATA&&v>=0&&v<=Y));
    if(values.length){const lo=Math.min(...values),hi=Math.max(...values);if(hi-lo>=2)VIEW={gain:Math.max(1,Math.min(20,160/(hi-lo))),mid:(lo+hi)/2};}
  }
  $('#view_scale').textContent=VIEW.gain>1?'Visual zoom '+VIEW.gain.toFixed(2)+'× · physical V/div unchanged':'Physical scale · 1×';
  const c=$('#scope'), g=c.getContext('2d'), W=c.width, H=c.height;
  const sx=W/X, sy=H/Y;
  g.fillStyle='#04060a'; g.fillRect(0,0,W,H);
  g.strokeStyle='#161c24'; g.lineWidth=1;
  for(let i=1;i<12;i++){ const x=Math.round(W*i/12)+.5;
    g.beginPath(); g.moveTo(x,0); g.lineTo(x,H); g.stroke(); }
  for(let i=1;i<8;i++){ const y=Math.round(H*i/8)+.5;
    g.beginPath(); g.moveTo(0,y); g.lineTo(W,y); g.stroke(); }
  g.strokeStyle='#283340'; g.beginPath(); g.moveTo(0,H/2); g.lineTo(W,H/2); g.stroke();
  g.strokeStyle='#39434d'; g.strokeRect(.5,.5,W-1,H-1);
  const style=META.track_style;
  for(const [name,samples] of Object.entries(tracks||{})){
    if(!samples||!samples.length||chHidden(name)) continue;   // skip hidden channels
    g.strokeStyle=style[name]||'#cccccc'; g.lineWidth=2;
    g.lineJoin='round'; g.beginPath();
    let pen=false;
    for(let x=0;x<samples.length;x++){ const yv=samples[x];
      if(yv===NODATA||yv>Y){ pen=false; continue; }
      const px=x*sx, py=(Y-viewY(yv))*sy;        // device Y origin is bottom -> flip
      if(pen) g.lineTo(px,py); else { g.moveTo(px,py); pen=true; }
    }
    g.stroke();
  }
  drawOverlay(g,W,H,sy);
}

// channel ground markers (left edge) + the single trigger-level line (V_T).
function drawOverlay(g,W,H,sy){
  g.font='bold 17px ui-monospace,monospace';
  g.textAlign='center'; g.textBaseline='middle';
  for(const ch of ['A','B']){
    if(chHidden('CH'+ch)) continue;     // hidden channel: no ground marker either
    const col = ch==='A'?META.track_style.CHA:META.track_style.CHB;
    const y = (Y-viewY(YPOS[ch]))*sy;          // match the flipped trace orientation
    g.fillStyle=col;
    g.beginPath(); g.moveTo(0,y); g.lineTo(15,y-9); g.lineTo(15,y+9); g.closePath(); g.fill();
    g.fillStyle='#04060a'; g.fillText(ch,8,y+1);
  }
  const vt=MENU['V_T'];
  if(vt!=null){
    const y=(Y-viewY(vt))*sy;                  // match the flipped trace orientation
    const col=META.track_style[{A:'CHA',B:'CHB',C:'TRK3',D:'TRK4'}[TRIG.src]];
    g.strokeStyle=col; g.globalAlpha=.85; g.setLineDash([10,7]); g.lineWidth=1.5;
    g.beginPath(); g.moveTo(0,y); g.lineTo(W,y); g.stroke();
    g.setLineDash([]); g.globalAlpha=1;
    g.fillStyle=col;
    g.beginPath(); g.moveTo(W,y); g.lineTo(W-17,y-9); g.lineTo(W-17,y+9); g.closePath(); g.fill();
    g.fillStyle='#04060a'; g.fillText('T',W-9,y+1);
  }
}

function drawReadout(){
  const order=META.meas_order;
  const box=$('#readout'); box.innerHTML='';
  for(const ch of ['A','B']){
    if(chHidden('CH'+ch)) continue;       // hidden channel: no measurement card
    const m=MEAS[ch];
    const color = ch==='A'?META.track_style.CHA:META.track_style.CHB;
    const card=document.createElement('div'); card.className='card';
    card.style.borderLeftColor=color;
    let inner=`<div class="ttl" style="color:${color}">CH ${ch}</div>`;
    if(!m){ inner+='<span class="nosig">no signal — autoscale or Auto Set</span>'; }
    else { inner+='<div class="grid">'+order.filter(k=>k in m)
      .map(k=>`<span>${k} <b>${m[k]}</b></span>`).join('')+'</div>'; }
    card.innerHTML=inner; box.appendChild(card);
  }
}

// ---- control widgets ------------------------------------------------------
function menuRow(id){
  const c=CMAP[id]; if(!c) return null;
  const row=document.createElement('div'); row.className='row';
  const lab=document.createElement('label'); lab.textContent=id; row.appendChild(lab);
  if(c.values){
    const sel=document.createElement('select'); sel.id='c_'+id;
    c.values.forEach((v,i)=>{ const o=document.createElement('option');
      o.value=i; o.textContent=v; sel.appendChild(o); });
    sel.onchange=()=>sendSet(id, parseInt(sel.value));
    row.appendChild(sel);
  } else {
    const wrap=document.createElement('span'); wrap.className='sld';
    const rng=document.createElement('input'); rng.type='range'; rng.id='c_'+id;
    rng.min=c.min; rng.max=c.max;
    const num=document.createElement('span'); num.className='num'; num.id='n_'+id;
    rng.oninput=()=>num.textContent=rng.value;
    rng.onchange=()=>sendSet(id, parseInt(rng.value));
    wrap.appendChild(rng); wrap.appendChild(num); row.appendChild(wrap);
  }
  return row;
}

// opts: {id, dflt}. If dflt is given, double-tap/click the slider snaps it back to
// that midpoint (and fires oninput+onchange so the device follows).
function sliderRow(label,min,max,val,oninput,onchange,opts){
  opts=opts||{};
  const row=document.createElement('div'); row.className='row';
  const l=document.createElement('label'); l.textContent=label; row.appendChild(l);
  const wrap=document.createElement('span'); wrap.className='sld';
  const rng=document.createElement('input'); rng.type='range';
  rng.min=min; rng.max=max; rng.value=val; if(opts.id) rng.id=opts.id;
  const num=document.createElement('span'); num.className='num'; num.textContent=val;
  if(opts.id) num.id='n_'+opts.id.replace(/^c_/,'');
  const apply=v=>{ rng.value=v; num.textContent=v;
    if(oninput) oninput(parseInt(v)); onchange(parseInt(v)); };
  rng.oninput=()=>{ num.textContent=rng.value; if(oninput) oninput(parseInt(rng.value)); };
  rng.onchange=()=>onchange(parseInt(rng.value));
  if(opts.dflt!=null){ rng.title='double-tap to reset to '+opts.dflt;
    rng.ondblclick=()=>apply(opts.dflt); }
  wrap.appendChild(rng); wrap.appendChild(num); row.appendChild(wrap);
  return {row,rng,num,apply};
}

function section(title,cls){
  const s=document.createElement('div'); s.className='sect'+(cls?' '+cls:'');
  const h=document.createElement('h3'); h.textContent=title; s.appendChild(h);
  const body=document.createElement('div'); body.className='body'; s.appendChild(body);
  s.body=body; return s;
}

function autoscaleBtn(ch){
  const b=document.createElement('button'); b.className='full';
  b.textContent='Autoscale '+ch;
  b.onclick=async()=>{ setStatus('autoscaling '+ch+'…','busy'); b.disabled=true;
    const r=await actionPost('/api/autoscale',{ch});
    if(r.yn!=null){ YPOS[ch]=r.yn;                 // backend centred + reported Yn
      const sld=YSLD[ch]; if(sld){ sld.rng.value=r.yn; sld.num.textContent=r.yn; } }
    setStatus('CH '+ch+' → '+(r.range||r.error)+(r.yn!=null?' @Y'+r.yn:'')+(r.fill_pct!=null?' · '+r.fill_pct+'% physical height':''),
      r.error?'err':'live');
    b.disabled=false; refreshMenu(); };
  return b;
}

function couplingParts(v){
  v=+v; return {hide:v===0, ac:v===2||v===4||v===6, ratio:v>=5?100:v>=3?10:1};
}
function effectiveRange(label,ratio){
  const m=/^([\d.]+)(mV|V)$/.exec(label||''); if(!m)return label;
  const volts=Number(m[1])*(m[2]==='mV'?.001:1)*ratio;
  return volts>=1000?Number((volts/1000).toPrecision(6))+'kV':volts>=1?Number(volts.toPrecision(6))+'V':Number((volts*1000).toPrecision(6))+'mV';
}
function syncProbeCoupling(item){
  const v=MENU[item]; if(v==null)return; const p=couplingParts(v), ch=item==='CPA'?'A':'B';
  const base=$('#c_'+item), ratio=$('#c_RATIO_'+ch); if(base)base.value=p.hide?0:(p.ac?2:1); if(ratio)ratio.value=p.ratio;
  const rng=$('#c_RN'+ch), vals=(CMAP['RN'+ch]||{}).values||[];
  if(rng) Array.from(rng.options).forEach((o,i)=>o.textContent=effectiveRange(vals[i],p.ratio));
}
function probeCouplingRow(ch,item,rnit){
  const row=document.createElement('div'); row.className='row'; row.innerHTML='<label>Coupling / probe</label>';
  const base=document.createElement('select'); base.id='c_'+item;base.style.cssText='min-width:60px;width:70px'; [['HIDE',0],['DC',1],['AC',2]].forEach(([t,v])=>{const o=document.createElement('option');o.textContent=t;o.value=v;base.appendChild(o);});
  const ratio=document.createElement('select'); ratio.id='c_RATIO_'+ch;ratio.style.cssText='min-width:58px;width:65px'; [1,10,100].forEach(v=>{const o=document.createElement('option');o.textContent='×'+v;o.value=v;ratio.appendChild(o);});
  const apply=async()=>{const old=MENU[item]??1, b=+base.value, r=+ratio.value; if(b===0){await sendSet(item,0);return;} const val=b===2?(r===100?6:r===10?4:2):(r===100?5:r===10?3:1); await sendSet(item,val); if(MENU[item]===null)MENU[item]=old; syncProbeCoupling(item);};
  base.onchange=apply; ratio.onchange=apply; row.appendChild(base);row.appendChild(ratio); return row;
}
function probeRangeRow(ch,rnit){
  const row=document.createElement('div'); row.className='row'; row.innerHTML='<label>V/div (input)</label>';
  const sel=document.createElement('select'); sel.id='c_'+rnit; ((CMAP[rnit]||{}).values||[]).forEach((v,i)=>{const o=document.createElement('option');o.value=i;o.textContent=v;sel.appendChild(o);}); sel.onchange=()=>sendSet(rnit,+sel.value); row.appendChild(sel); return row;
}

// Single place to move the trigger level: keeps the on-screen line, the slider and
// (when send=true) the device in sync. Visual-only while dragging; the device write
// fires once on release so a drag doesn't spam the control channel.
let TRIGSLD=null;                      // the Level slider ref, set in buildTrigger()
function setTriggerLevel(v, send){
  const old=MENU['V_T'];
  v=Math.max(5,Math.min(195,Math.round(v)));
  MENU['V_T']=v;
  if(TRIGSLD){ TRIGSLD.rng.value=v; TRIGSLD.num.textContent=v; }
  if(LASTTRACKS) draw(LASTTRACKS);     // live redraw of the dashed trigger line
  if(send){
    actionPost('/api/trigger',{ch:TRIG.src,value:v})
      .then(t=>{ if(t.error){ MENU['V_T']=old; syncControl('V_T');
          if(LASTTRACKS) draw(LASTTRACKS); setStatus('trigger write: '+t.error,'err'); } })
      .catch(e=>{ MENU['V_T']=old; syncControl('V_T'); setStatus('trigger write: '+e,'err'); });
  }
}

// Drag the trigger level up/down with the mouse, like a bench scope. Grab anywhere
// near the dashed line; the cursor turns to a vertical-resize arrow when in range.
// The line follows the mouse every frame and the device is updated LIVE (throttled),
// so the scope's trigger tracks the drag in real time instead of lagging a step.
let DRAGGING=false;
function initCanvasDrag(){
  const c=$('#scope'); if(!c) return;
  let lastSend=0;
  const evToV=e=>{ const r=c.getBoundingClientRect();
    const cy=(e.clientY-r.top)*(c.height/r.height);   // client px -> canvas px
    return deviceY(200 - cy/(c.height/Y)); };                  // canvas px -> device V (5..195)
  c.addEventListener('mousedown',e=>{
    const v=evToV(e), vt=MENU['V_T'];
    if(vt!=null && Math.abs(v-vt)<14){ DRAGGING=true; lastSend=0; e.preventDefault();
      setTriggerLevel(v,false); }});
  window.addEventListener('mousemove',e=>{
    if(DRAGGING){
      const v=evToV(e), now=performance.now(), send=false;  // throttle device writes
      if(send) lastSend=now;
      setTriggerLevel(v,send);                         // line follows every move; device ~11Hz
      return;
    }
    const r=c.getBoundingClientRect();
    if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom) return;
    const vt=MENU['V_T'];
    c.style.cursor=(vt!=null && Math.abs(evToV(e)-vt)<14)?'ns-resize':'crosshair'; });
  window.addEventListener('mouseup',e=>{ if(DRAGGING){ DRAGGING=false; setTriggerLevel(evToV(e),true); }});
}

function buildTrigger(){
  const s=section('Trigger');
  const srow=document.createElement('div'); srow.className='row';
  const sl=document.createElement('label'); sl.textContent='Source'; srow.appendChild(sl);
  const ssel=document.createElement('select'); ssel.id='trigsrc';
  ['A','B','C','D'].forEach(c=>{const o=document.createElement('option');
    o.value=c;o.textContent='CH '+c;ssel.appendChild(o);});
  srow.appendChild(ssel); s.body.appendChild(srow);

  // Level drives V_T (the on-screen trigger line) and arms the source channel.
  // setTriggerLevel keeps the line, this slider and the device in lock-step, and is
  // shared with the mouse-drag handler on the canvas.
  const armLevel=v=>setTriggerLevel(v,true);
  const lv=sliderRow('Level',5,195,100,null,armLevel,{id:'c_V_T',dflt:100});
  TRIGSLD=lv;                     // expose to the canvas drag handler
  s.body.appendChild(lv.row);     // id/dflt: syncControl updates it; dbl-tap centres

  ssel.onchange=()=>{ TRIG.src=ssel.value;
    actionPost('/api/trigger',{ch:TRIG.src,value:MENU['V_T']??100}); };

  const h=document.createElement('div'); h.className='hint';
  h.textContent='Triggers on ONE channel. The dashed line on screen is the level; '
    +'its colour follows the source. Drag the line up/down on the scope to set it.';
  s.appendChild(h);
  return s;
}

function numberRow(id,label,value,min,max){
  const row=document.createElement('div'); row.className='row';
  const l=document.createElement('label'); l.textContent=label; row.appendChild(l);
  const n=document.createElement('input'); n.type='number'; n.id=id; n.value=value;
  n.min=min; n.max=max; n.style.cssText='width:76px;background:#0a0e14;color:var(--ink);border:1px solid var(--line);border-radius:5px;padding:3px 5px;';
  row.appendChild(n); return row;
}

function buildDeviceTools(){
  const s=section('Device settings','wide');
  [['dev_backlight','Backlight',80,0,100],['dev_volume','Volume',10,0,100],['dev_standby','Standby (min)',5,0,60]].forEach(x=>s.body.appendChild(numberRow(...x)));
  const row=document.createElement('div'); row.className='row';
  row.innerHTML='<label>Text size</label><select id="dev_text"><option value="0">normal</option><option value="1">large</option></select>'; s.body.appendChild(row);
  const colours=document.createElement('div'); colours.className='row';
  colours.innerHTML='<label>Screen colours</label><select id="dev_theme" disabled><option value="classic">classic</option><option value="sunlight">sunlight</option><option value="blue-amber">blue and amber</option></select>'; s.body.appendChild(colours);
  const layout=document.createElement('div'); layout.className='row';
  layout.innerHTML='<label>Main screen</label><select id="dev_layout" disabled><option value="classic">classic</option><option value="bench-meter">bench meter</option><option value="full-sweep">full sweep</option><option value="channel-ledger">channel ledger</option></select>'; s.body.appendChild(layout);
  const b=document.createElement('button'); b.id='device_apply'; b.className='full'; b.textContent='Apply device settings';
  b.onclick=async()=>{const r=await actionPost('/api/device-settings',{backlight:+$('#dev_backlight').value,volume:+$('#dev_volume').value,standby:+$('#dev_standby').value,text_size:+$('#dev_text').value,...($('#dev_theme').disabled?{}:{theme:$('#dev_theme').value}),...($('#dev_layout').disabled?{}:{layout:$('#dev_layout').value})}); setStatus(r.error||'device settings applied',r.error?'err':'live');}; s.body.appendChild(b);
  const hint=document.createElement('div'); hint.className='hint'; hint.textContent='PC link status is read-only. Release USB below before using MCP or another raw-disk client.'; s.appendChild(hint);
  const rel=document.createElement('button'); rel.id='link_panel'; rel.textContent='Release USB for another client'; rel.className='full';
  rel.onclick=toggleUsbLink; s.appendChild(rel); return s;
}

function buildProbeTools(){
  const s=section('Probe compensation','wide');
  s.body.appendChild((()=>{const r=document.createElement('div');const vals=(CMAP.RNA||{}).values||[];r.className='row';r.innerHTML='<label>Channel / range</label><select id="probe_ch"><option>A</option><option>B</option></select><select id="probe_range">'+vals.map((v,i)=>`<option value="${i}">${v}</option>`).join('')+'</select>';return r;})());
  const out=document.createElement('div'); out.id='probe_status'; out.className='hint'; out.textContent='No probe status read yet.'; s.appendChild(out);
  const row=document.createElement('div'); row.className='btnrow';
  [['probe_read','Status'],['probe_on','Enable'],['probe_off','Disable'],['probe_reset','Reset']].forEach(([id,text])=>{const b=document.createElement('button');b.id=id;b.textContent=text;row.appendChild(b);}); s.body.appendChild(row);
  const zero=document.createElement('button'); zero.id='probe_zero'; zero.textContent='Zero (input must be shorted)'; zero.className='full'; s.body.appendChild(zero);
  const read=async()=>{const r=await actionPost('/api/probe/status',{ch:$('#probe_ch').value,range:+$('#probe_range').value}); if(r.error){out.textContent=r.error;return;} out.textContent=`${r.enabled?'enabled':'disabled'} · offset ${r.offset_ticks} DAC ticks · noise ${r.noise_pp_adc_counts} ADC counts p-p`;};
  const writeProbe=async action=>{if(action==='reset'&&!confirm('Reset probe compensation for this channel?'))return;const r=await actionPost('/api/probe/action',{action,ch:$('#probe_ch').value});if(r.error){setStatus('probe '+action+': '+r.error,'err');return;}setStatus('probe '+action+' applied','live');await read();};
  s.querySelector('#probe_read').onclick=read; s.querySelector('#probe_on').onclick=()=>writeProbe('on'); s.querySelector('#probe_off').onclick=()=>writeProbe('off'); s.querySelector('#probe_reset').onclick=()=>writeProbe('reset');
  zero.onclick=async()=>{if(!confirm('Physically short the selected input first. Continue?'))return;const r=await actionPost('/api/probe/action',{action:'zero',ch:$('#probe_ch').value,confirmed:true});setStatus(r.error||('probe zero '+(r.partial?'partial; skipped '+(r.skipped_ranges||[]).join(', '):'complete')),r.error?'err':(r.partial?'busy':'live'));if(!r.error)read();};
  const h=document.createElement('div');h.className='hint';h.textContent='Zero is one channel at a time and may take up to 20 s. Partial results list skipped ranges; never use with an attached signal.';s.appendChild(h);return s;
}

function buildCursorTools(){
  const s=section('Cursors & settings','wide');
  ['v1','v2','t1','t2'].forEach((id,i)=>s.body.appendChild(numberRow('cursor_'+id,id.toUpperCase(),i<2?(i?87:112):(i===2?90:120),i<2?2:2,i<2?198:358)));
  const b=document.createElement('button');b.id='cursor_apply';b.textContent='Apply cursors';b.className='full';b.onclick=async()=>{const r=await actionPost('/api/cursors',{v1:+$('#cursor_v1').value,v2:+$('#cursor_v2').value,t1:+$('#cursor_t1').value,t2:+$('#cursor_t2').value});setStatus(r.error||'cursors applied',r.error?'err':'live');};s.body.appendChild(b);
  const p=document.createElement('div');p.className='row';p.innerHTML='<label>Settings page</label><select id="settings_page">'+['Scope','Home','Channels','Math','Generator','Tools','Device','Help','Probe','Quick shelf'].map((x,i)=>`<option value="${i}">${i} · ${x}</option>`).join('')+'</select>';s.body.appendChild(p); const pb=document.createElement('button');pb.id='settings_page_apply';pb.textContent='Open page';pb.onclick=async()=>{const r=await actionPost('/api/settings/page',{page:+$('#settings_page').value});setStatus(r.error||'settings page '+r.page,r.error?'err':'live');};s.body.appendChild(pb);
  const nav=document.createElement('div');nav.className='btnrow';['UP','DOWN','SELECT','BACK','PLUS','MINUS'].forEach(a=>{const b=document.createElement('button');b.id='settings_nav_'+a.toLowerCase();b.textContent=a;b.onclick=async()=>{const r=await actionPost('/api/settings/nav',{action:a});setStatus(r.error||'settings '+a,r.error?'err':'live');};nav.appendChild(b);});s.body.appendChild(nav);return s;
}

function buildFileTools(){
  const s=section('File tools','wide');
  const row=document.createElement('div'); row.className='row';
  row.innerHTML='<label>File number</label><input id="file_number" type="number" min="0" max="999" value="0" style="width:76px;background:#0a0e14;color:var(--ink);border:1px solid var(--line);border-radius:5px;padding:3px 5px;">'; s.body.appendChild(row);
  const b=document.createElement('div'); b.className='btnrow';
  [['SAVE_WAVE','Save wave'],['SAVE_BUFFER','Save buffer'],['SAVE_CSV','Save CSV'],['LOAD_WAVE','Load wave']].forEach(([a,t])=>{const x=document.createElement('button');x.textContent=t;x.id='file_'+a.toLowerCase();x.onclick=async()=>{if(a==='LOAD_WAVE'&&!confirm('Load this waveform into the scope?'))return;const r=await actionPost('/api/file',{action:a,number:+$('#file_number').value,confirmed:a==='LOAD_WAVE'});const failed=r.error||r.ok===false||r.status==='error';setStatus(failed?(r.error||r.error_name||'File operation failed'):((r.status||'ok')+' '+a+' '+r.number),failed?'err':'live');};b.appendChild(x);}); s.body.appendChild(b);
  const h=document.createElement('div');h.className='hint';h.textContent='Choose an unused number for saves; overwrite is never offered. Loading replaces the current waveform.';s.appendChild(h); return s;
}

function buildSide(){
  const side=$('#side');
  CMAP={}; META.controls.forEach(c=>CMAP[c.id]=c);

  const chA=section('Channel A','chA');
  chA.body.appendChild(probeCouplingRow('A','CPA','RNA')); chA.body.appendChild(probeRangeRow('A','RNA'));
  YSLD.A=sliderRow('Y pos',5,195,YPOS.A,
    v=>{}, async v=>{ const r=await actionPost('/api/position',{ch:'A',value:v});
      if(r.error){setStatus('CH A position: '+r.error,'err');
        YSLD.A.rng.value=YPOS.A;YSLD.A.num.textContent=YPOS.A;return;}
      YPOS.A=r.value; YSLD.A.rng.value=r.value; YSLD.A.num.textContent=r.value; },
    {id:'c_YN_A',dflt:100});
  chA.body.appendChild(YSLD.A.row);
  chA.body.appendChild(autoscaleBtn('A'));

  const chB=section('Channel B','chB');
  chB.body.appendChild(probeCouplingRow('B','CPB','RNB')); chB.body.appendChild(probeRangeRow('B','RNB'));
  YSLD.B=sliderRow('Y pos',5,195,YPOS.B,
    v=>{}, async v=>{ const r=await actionPost('/api/position',{ch:'B',value:v});
      if(r.error){setStatus('CH B position: '+r.error,'err');
        YSLD.B.rng.value=YPOS.B;YSLD.B.num.textContent=YPOS.B;return;}
      YPOS.B=r.value; YSLD.B.rng.value=r.value; YSLD.B.num.textContent=r.value; },
    {id:'c_YN_B',dflt:100});
  chB.body.appendChild(YSLD.B.row);
  chB.body.appendChild(autoscaleBtn('B'));

  const advanced=section('Advanced controls','wide');
  ['XNP','T_0'].forEach(id=>advanced.body.appendChild(menuRow(id)));
  const battery=document.createElement('div'); battery.id='battery'; battery.className='hint'; advanced.appendChild(battery);
  const acq=section('Acquire');
  ['TIM','TRG','SYN','RUN'].forEach(id=>acq.body.appendChild(menuRow(id)));

  const trk=section('Tracks','wide');
  ['C','D'].forEach(ch=>{YPOS[ch]=100;YSLD[ch]=sliderRow(ch+' Y pos',5,195,100,null,async value=>{const r=await actionPost('/api/position',{ch,value});if(r.error)setStatus(r.error,'err');await refreshMenu();},{id:'c_YN_'+ch,dflt:100});trk.body.appendChild(YSLD[ch].row);});
  ['T3S','T4S'].forEach(id=>trk.body.appendChild(menuRow(id)));

  const met=section('Meters','wide');
  ['VM1','VM2','TM1','TM2'].forEach(id=>met.body.appendChild(menuRow(id)));

  [chA,chB,acq,buildTrigger(),...PANEL_BUILDERS.map(build=>build()),trk,met,advanced,buildDeviceTools(),buildProbeTools(),buildCursorTools(),buildFileTools(),buildRecorder()].forEach(s=>side.appendChild(s));
}

/*PANELS*/
// ---- waveform recorder (CSV) ----------------------------------------------
let RECTIMER=null;
function buildRecorder(){
  const s=section('Recorder','wide');
  const mrow=document.createElement('div'); mrow.className='row';
  const ml=document.createElement('label'); ml.textContent='Mode'; mrow.appendChild(ml);
  const msel=document.createElement('select'); msel.id='rec_mode';
  [['manual','manual (stop)'],['duration','duration (s)'],['single','single shot']]
    .forEach(([v,t])=>{const o=document.createElement('option');o.value=v;o.textContent=t;msel.appendChild(o);});
  mrow.appendChild(msel); s.body.appendChild(mrow);

  const srow=document.createElement('div'); srow.className='row';
  const sl=document.createElement('label'); sl.textContent='Seconds'; srow.appendChild(sl);
  const sec=document.createElement('input'); sec.type='number'; sec.id='rec_sec';
  sec.min=1; sec.max=3600; sec.value=10; sec.style.cssText=
    'width:64px;background:#0a0e14;color:var(--ink);border:1px solid var(--line);border-radius:5px;padding:3px 5px;';
  srow.appendChild(sec); s.body.appendChild(srow);

  const br=document.createElement('div'); br.className='btnrow';
  const start=document.createElement('button'); start.id='rec_start'; start.textContent='● Rec';
  start.className='primary'; start.onclick=recStart;
  const stop=document.createElement('button'); stop.id='rec_stop'; stop.textContent='■ Stop';
  stop.disabled=true; stop.onclick=recStop;
  const save=document.createElement('button'); save.id='rec_save'; save.textContent='Save CSV';
  save.onclick=recSave;
  br.appendChild(start); br.appendChild(stop); br.appendChild(save); s.body.appendChild(br);

  const st=document.createElement('div'); st.className='hint'; st.id='rec_status';
  st.textContent='idle — capture live frames, then Save CSV (Time,CHA(V),CHB(V)).';
  s.appendChild(st);
  return s;
}
function recUI(r){
  const act=!!r.recording;
  $('#rec_start').disabled=act; $('#rec_stop').disabled=!act;
  $('#rec_status').textContent=(act?'● recording':'stopped')
    +` — ${r.frames||0} frame(s)`+(r.mode?' ['+r.mode+']':'')
    +(r.dropped?` · ${r.dropped} oldest frame(s) dropped at history limit`:'')
    +(act&&r.elapsed?` ${r.elapsed}s`:'');
}
async function recStart(){
  const mode=$('#rec_mode').value, seconds=parseInt($('#rec_sec').value)||10;
  recUI(await postJSON('/api/record/start',{mode,seconds}));
  clearInterval(RECTIMER);
  RECTIMER=setInterval(async()=>{ const r=await getJSON('/api/record/status');
    recUI(r); if(!r.recording) clearInterval(RECTIMER); },500);
}
async function recStop(){ clearInterval(RECTIMER);
  recUI(await postJSON('/api/record/stop',{})); }
function recSave(){ const a=document.createElement('a');
  a.href='/api/record/csv'; a.download='ds213_waveform.csv'; a.click(); }

async function sendSet(item,value){
  const r=await actionPost('/api/set',{item,value});
  if(r.error){ setStatus('set '+item+': '+r.error,'err'); syncControl(item); return; }
  MENU[item]=r.value; syncControl(item);            // reflect clamp
}

function syncControl(id){
  const v=MENU[id]; if(v==null) return;
  if(id==='CPA'||id==='CPB'){ syncProbeCoupling(id); return; }
  const el=$('#c_'+id); if(!el) return;
  if(el.tagName==='SELECT'){ el.value=v; return; }
  el.value=v; const n=$('#n_'+id); if(n) n.textContent=v;
}

async function refreshMenu(){
  const version=ACTION_VERSION;
  let m;try{m=await getJSON('/api/menu');}catch(e){setStatus('menu read: '+e,'err');return;}
  if(ACTION_BUSY||version!==ACTION_VERSION)return;
  if(m.conn)syncLinkState(m.released??m.conn.state==='released',m.conn);
  // Don't let a device read clobber an in-progress trigger drag: the device's V_T
  // hasn't caught up to the dragged value yet, so keeping the device value would
  // snap the line back and make the drag look one step behind.
  if(DRAGGING && MENU['V_T']!=null) m['V_T']=MENU['V_T'];
  MENU=m;
  if(m.trigger_source){TRIG.src=m.trigger_source;$('#trigsrc').value=TRIG.src;}
  ['C','D'].forEach(ch=>{if(m['YN_'+ch]!=null){YPOS[ch]=m['YN_'+ch];if(YSLD[ch]){YSLD[ch].rng.value=YPOS[ch];YSLD[ch].num.textContent=YPOS[ch];}}});
  if(m.YN_A!=null) YPOS.A=m.YN_A;
  if(m.YN_B!=null) YPOS.B=m.YN_B;
  if(m.YN_A!=null && YSLD.A){ YSLD.A.rng.value=m.YN_A; YSLD.A.num.textContent=m.YN_A; }
  if(m.YN_B!=null && YSLD.B){ YSLD.B.rng.value=m.YN_B; YSLD.B.num.textContent=m.YN_B; }
  Object.keys(CMAP).forEach(syncControl);
  if($('#battery'))$('#battery').textContent='Battery indicator: '+(m.BTY??'unavailable');
  updateRunStop();                  // keep the Run/Stop button in sync with device RUN
}
const PANEL_LOAD=[];              // panels add functions here: run on start and after a USB resume
async function loadToolState(){
  PANEL_LOAD.forEach(load=>load());
  try{
    const d=await getJSON('/api/device-settings');
    if(d.backlight!=null)$('#dev_backlight').value=d.backlight;
    if(d.volume!=null)$('#dev_volume').value=d.volume;
    if(d.standby!=null)$('#dev_standby').value=d.standby;
    if(d.text_size!=null)$('#dev_text').value=d.text_size;
    if(d.theme){$('#dev_theme').value=d.theme;$('#dev_theme').disabled=false;}
    if(d.layout){$('#dev_layout').value=d.layout;$('#dev_layout').disabled=false;}
    const c=await getJSON('/api/cursors');
    ['v1','v2','t1','t2'].forEach(k=>{if(c[k]!=null)$('#cursor_'+k).value=c[k];});
  }catch(e){ setStatus('device settings read: '+e,'err'); }
}

// ---- live loop ------------------------------------------------------------
function drawIntegrity(integ){
  const el=$('#integrity'); if(!integ){ el.textContent=''; return; }
  const parts=Object.entries(integ.tracks).map(([k,v])=>
    v.bad? `${k} ${v.bad} BAD` : v.flat? `${k} flat` : `${k} ${v.valid}/${v.n} ${v.lo}-${v.hi}`);
  el.textContent = (integ.ok?'✓ ':'⚠ ') + parts.join('  ·  ');
  el.style.color = integ.ok ? 'var(--ok)' : 'var(--warn)';
}

let measTick=0;
async function tick(){
  const frameStart=performance.now();
  if(ACTION_BUSY){ schedule(); return; }
  if(polling){ schedule(); return; }
  const period=parseInt($('#rate').value);
  if(period===0){ schedule(); return; }
  polling=true;
  try{
    const t=await getJSON('/api/traces'); draw(t.tracks); drawIntegrity(t.integrity);
    const c=t.conn,connectionChanged=!!c&&c.state!==LAST_CONN_STATE;
    if(c)LAST_CONN_STATE=c.state;
    if(c)syncLinkState(c.state==='released',c);
    if(c && c.state==='rebooting'){
      setStatus('↻ device rebooting — reconnecting…','busy',true,connectionChanged);
    } else if(c && c.state==='released'){
      setStatus('USB released — MCP may use the device','busy',true,connectionChanged);
    } else if(c && c.state==='disconnected'){
      setStatus('⚠ device disconnected — searching…','err',true,connectionChanged);
    } else if(c && c.state==='live' && c.msg){
      setStatus(c.msg,'busy',true,true);
    } else {
      if(measTick++ % 3===0){ const m=await getJSON('/api/meas'); MEAS=m.meas; drawReadout(); }
      setStatus(c && c.state==='synthetic' ? '● synthetic' : '● live','live',true,connectionChanged);
    }
  }catch(e){ setStatus('error: '+e,'err'); }
  finally{ polling=false; schedule(Math.max(0,period-(performance.now()-frameStart))); }
}

async function autoSet(){
  const btn=$('#auto'); const old=btn.textContent;
  btn.disabled=true; btn.textContent='detecting…'; setStatus('auto-detecting…','busy');
  try{
    const r=await actionPost('/api/autoset',{src:TRIG.src});
    if(r.ok===false){ setStatus('auto: '+(r.msg||'no signal'),'err'); }
    else {
      if(r.ch){ TRIG.src=r.ch; const ss=$('#trigsrc'); if(ss) ss.value=r.ch; }
      setStatus('auto → CH'+r.ch+' '+(r.range||'')+(r.tim?' '+r.tim:'')
        +(r.frq?' '+(r.frq>=1e3?(r.frq/1e3).toFixed(1)+'kHz':r.frq.toFixed(0)+'Hz'):''),'live');
    }
    await refreshMenu();
    const m=await getJSON('/api/meas'); MEAS=m.meas; drawReadout();
  }catch(e){ setStatus('auto error: '+e,'err'); }
  finally{ btn.disabled=false; btn.textContent=old; }
}

async function grabPNG(btn, endpoint, fname, label){
  const old=btn.textContent; btn.textContent=label; btn.disabled=true;
  try{
    const r=await fetch(endpoint);
    if(!r.ok){ setStatus('screenshot: '+((await r.json()).error||r.status),'err'); return; }
    const blob=await r.blob(), url=URL.createObjectURL(blob);
    const a=document.createElement('a'); a.href=url; a.download=fname; a.click();
    URL.revokeObjectURL(url); setStatus('saved '+fname,'live');
  }catch(e){ setStatus('screenshot error: '+e,'err'); }
  finally{ btn.textContent=old; btn.disabled=false; }
}
const saveDevicePNG = ()=>grabPNG($('#shot'),'/api/screenshot','ds213_device.png','rendering…');
const saveRealLCD   = ()=>grabPNG($('#lcd'),'/api/devscreen','ds213_lcd.png','grabbing ~7s…');

// Generic blocking on-device action button: POST endpoint, narrate result, refresh.
async function fwAction(btn, endpoint, busy, body){
  const old=btn.textContent; btn.disabled=true; btn.textContent=busy;
  setStatus(busy,'busy');
  try{
    const r=await actionPost(endpoint, body||{});
    if(r.ok===false||r.error){ setStatus((r.msg||r.error||'failed'),'err'); }
    else { setStatus(r.msg||r.ascii||r.text||'ok',r.partial?'busy':'live'); }
    await refreshMenu();
    try{ const m=await getJSON('/api/meas'); MEAS=m.meas; drawReadout(); }catch(e){}
    return r;
  }catch(e){ setStatus('error: '+e,'err'); }
  finally{ btn.disabled=false; btn.textContent=old; }
}

const fwZero    = ()=>fwAction($('#zero'),'/api/zero','zeroing…');
const fwCal = ()=>{if(confirm('Run zero-offset calibration? Leave inputs open or grounded.'))return fwAction($('#cal'),'/api/calibrate','calibrating ~15s…',{confirmed:true});};
const fwReboot = ()=>{if(confirm('Reboot the DS213 scope app?'))return fwAction($('#reboot'),'/api/reboot','rebooting…',{confirmed:true});};
// ---- protocol decode: single capture + continuous stream ------------------
let DSTREAM=false, DSTIMER=null, DEMPTY=0;
function dparams(){ return {proto:$('#dproto').value, baud:$('#dbaud').value, src:$('#dsrc').value}; }
function appendDecode(r,p){
  const meta=$('#decodemeta'), out=$('#decodeout');
  const tag = p.proto==='UART' ? `CH${p.src} @${r.baud||p.baud} 8N1` : p.proto;
  meta.textContent = `${tag} — last ${(r.bytes||[]).length}B`;
  if(r.bytes && r.bytes.length){
    DEMPTY=0;
    const ts=new Date().toLocaleTimeString();
    out.textContent += `[${ts}] ${r.ascii||''}\n          ${r.hex||''}\n`;
    if(out.textContent.length>20000) out.textContent=out.textContent.slice(-16000);
    out.scrollTop=out.scrollHeight;          // keep the newest line in view
  } else { DEMPTY++; }
}
async function decodeOnce(announce){
  const p=dparams();
  let r; try{ r=await postJSON('/api/decode',{proto:p.proto,baud:p.baud,src:p.src}); }
  catch(e){ if(announce) setStatus('decode error: '+e,'err'); return null; }
  if(!r || r.error || r.ok===false){ if(announce) setStatus('decode: '+((r&&(r.msg||r.error))||'failed'),'err'); return r; }
  appendDecode(r,p);
  if(announce) setStatus('decode '+p.proto+': '+((r.bytes||[]).length?(r.ascii||''):'(idle window — try stream)'),'live');
  return r;
}
function setStream(on){
  DSTREAM=on; DEMPTY=0;
  const b=$('#dstream'); if(b){ b.textContent=on?'■ stop':'▶ stream'; b.classList.toggle('primary',on); }
  if(on) streamTick(); else if(DSTIMER){ clearTimeout(DSTIMER); DSTIMER=null; }
}
async function streamTick(){
  if(!DSTREAM) return;
  await decodeOnce(false);
  if(DEMPTY && DEMPTY%25===0) setStatus('decode streaming — no bytes yet (check source line / baud)','busy');
  if(DSTREAM) DSTIMER=setTimeout(streamTick, 120);   // ~8 captures/s, accumulating
}
// the header 'decode' button = one capture; the panel has once + stream.
async function fwDecode(){ await decodeOnce(true); }

// ---- run / pause acquisition (RUN: SMPL=run, HOLD=hold) -------------------
function updateRunStop(){
  const b=$('#runstop'); if(!b) return;
  const running = MENU['RUN']===1;
  b.textContent = running ? '⏸ pause' : '▶ run';
  b.classList.toggle('primary', !running);   // green 'run' when currently paused
}
async function toggleRunStop(){
  const nv = MENU['RUN']===1 ? 0 : 1;         // SMPL<->HOLD
  const old=MENU['RUN'];
  const r=await actionPost('/api/set',{item:'RUN',value:nv});
  if(r.error){ MENU['RUN']=old; updateRunStop(); setStatus('run/hold: '+r.error,'err'); return; }
  MENU['RUN']=r.value; syncControl('RUN'); updateRunStop();
  setStatus(nv?'running':'paused (HOLD)', nv?'live':'busy');
}
let timer=null;
function schedule(delay){ clearTimeout(timer);
  const p=parseInt($('#rate').value)||500;
  timer=setTimeout(tick, delay==null?p:delay); }

async function init(){
  META=await getJSON('/api/meta');
  $('#backend').textContent=META.backend;
  buildSide();
  $('#auto').onclick=autoSet;

  $('#zero').onclick=fwZero;
  $('#cal').onclick=fwCal;
  $('#decode').onclick=fwDecode;
  $('#reboot').onclick=fwReboot;
  $('#shot').onclick=saveDevicePNG;
  $('#lcd').onclick=saveRealLCD;
  $('#decodeclear').onclick=()=>{ $('#decodeout').textContent=''; };
  $('#donce').onclick=()=>decodeOnce(true);
  $('#dstream').onclick=()=>setStream(!DSTREAM);
  $('#dsrc').value='A';
  $('#runstop').onclick=toggleRunStop;
  $('#link_toggle').onclick=toggleUsbLink;
  initCanvasDrag();                 // mouse-drag the trigger level on the canvas
  await refreshMenu();
  await loadToolState();
  if($('#probe_read')) await $('#probe_read').onclick();
  window.DS213_READY=true;
  updateRunStop();
  drawReadout();
  tick();
}
init();
</script>
</body></html>
"""
PAGE = PAGE.replace("/*PANELS*/", "\n".join(panel.JS for panel in PANELS) +
                    f"\nconst PANEL_BUILDERS=[{','.join(panel.BUILD for panel in PANELS)}];\n")


def main():
    ap = argparse.ArgumentParser(description="DS213 scope live web GUI (stdlib only)")
    ap.add_argument("--synthetic", action="store_true", help="no hardware: fake signal")
    ap.add_argument("--dev", help="block device (default: auto-find)")
    ap.add_argument("--host", default="127.0.0.1", help="bind address (default 127.0.0.1)")
    ap.add_argument("--port", type=int, default=8213, help="port (default 8213)")
    a = ap.parse_args()

    backend = SyntheticBackend() if a.synthetic else LiveBackend(a.dev)
    httpd = ThreadingHTTPServer((a.host, a.port), make_handler(backend))
    url = f"http://{a.host}:{a.port}"
    print(f"DS213 web GUI  [{backend.label}]  ->  {url}")
    print("Ctrl-C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
        httpd.shutdown()


if __name__ == "__main__":
    main()
