#!/usr/bin/env python3
"""Offline regressions for GUI frame ownership and recorder conversion."""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(__file__))
import gui


def check(name, ok):
    if not ok:
        raise AssertionError(name)


class _BlockedBackend:
    label = "offline test backend"

    def __init__(self):
        self.release = threading.Event()

    def invalidate_frame(self):
        pass

    def read_frame(self):
        self.release.wait(3)
        return {"tracks": {}, "menu": {}, "ypos": {}}


def test_record_csv_scales_and_unknowns():
    backend = _BlockedBackend()
    rec = gui.Recorder(backend)
    rec.start("manual")
    frame = {
        "tracks": {"CHA": [125], "CHB": [75]},
        "menu": {"RNA": 8, "RNB": 8, "TIM": 14, "CPA": 3, "CPB": 2},
        "ypos": {"A": 100, "B": 100},
    }
    rec.observe(rec.token(), frame)
    rows = "".join(rec.csv_rows()).splitlines()
    data = rows[-1].split(",")
    one_v_div = gui.range_volts(gui.VALUES["RNA"][8])
    expected = 25 * (one_v_div / gui.PX_PER_DIV_Y) * 10
    check("AC10 scales CSV voltage by probe factor", abs(float(data[1]) - expected) < 1e-5)
    check("ordinary probe keeps bottom-origin negative polarity",
          abs(float(data[2]) + 25 * one_v_div / gui.PX_PER_DIV_Y) < 1e-5)

    rec.start("manual")
    unknown = dict(frame, menu={"RNA": None, "RNB": None, "TIM": None,
                               "CPA": None, "CPB": None},
                   ypos={"A": None, "B": None})
    rec.observe(rec.token(), unknown)
    cols = "".join(rec.csv_rows()).splitlines()[-1].split(",")
    check("unknown scale and time stay blank", cols == ["", "", ""])


def test_record_stop_start_rejects_late_frame():
    backend = _BlockedBackend()
    rec = gui.Recorder(backend)
    rec.start("manual")
    late = rec.token()                 # an in-flight acquisition captured this id
    rec.stop()
    rec.start("manual")
    rec.observe(late, {"tracks": {"CHA": [1]}, "menu": {}, "ypos": {}})
    check("old session cannot append into restarted recorder", rec.status()["frames"] == 0)
    backend.release.set()


def test_record_history_is_bounded():
    backend = _BlockedBackend()
    rec = gui.Recorder(backend)
    rec.start("manual")
    token = rec.token()
    for i in range(rec.MAX_FRAMES + 2):
        rec.observe(token, {"tracks": {"CHA": [i]}, "menu": {}, "ypos": {}})
    check("recorder history stays bounded", rec.status()["frames"] == rec.MAX_FRAMES)
    backend.release.set()


def test_empty_capture_is_dropped():
    backend = _BlockedBackend()
    rec = gui.Recorder(backend)
    rec.start("single")
    rec.observe(rec.token(), {"tracks": {"CHA": [], "CHB": []}})
    state = rec.status()
    backend.release.set()
    check("empty frame cannot become a successful capture",
          not state["recording"] and state["frames"] == 0 and state["dropped"] == 1)


def test_autoscale_preserves_probe_and_reports_fill():
    from unittest.mock import Mock
    backend = object.__new__(gui.LiveBackend)
    backend.ypos = {"A": 100}
    backend.invalidate_frame = Mock()
    scope = Mock()
    scope.scale_channel.return_value = {"status": "ok", "range_index": 6, "yn": 94, "span": 142}
    scope.get.return_value = 6
    backend._action_io = lambda fn, default: fn(scope)
    result = backend.autoscale("A")
    scope.scale_channel.assert_called_once_with("A")
    scope.set.assert_not_called()
    check("effective 100x range label", result["range"] == gui.ds213ctl.vdiv_label(6, 6))
    check("honest physical fill", result["fill_pct"] == 71 and result["yn"] == 94)


def test_autoset_uses_firmware_and_digital_source():
    from unittest.mock import Mock
    backend = object.__new__(gui.LiveBackend)
    backend.invalidate_frame = Mock()
    scope = Mock()
    scope.autoset.return_value = "AUTO ok"
    scope.get_trigger.return_value = (90, 3)
    scope.get.return_value = 14
    backend._action_io = lambda fn, default: fn(scope)
    result = backend.autoset()
    scope.autoset.assert_called_once()
    scope.set.assert_not_called()
    check("digital trigger source retained", result["ch"] == "D" and result["ok"])


def test_open_screen_keeps_the_link():
    from unittest.mock import Mock
    backend = object.__new__(gui.LiveBackend)
    backend._cache_lock = threading.Lock()
    backend._frame_cache, backend._frame_cache_at = None, 0
    backend._capa, backend._capa_probe_at = None, 0
    backend.menu, backend.ypos = {}, {}
    backend.conn = {"state": "live", "dev": "x", "msg": ""}
    backend._track_names = lambda: ["CHA"]
    backend._io = lambda fn, default: fn(scope)
    scope = backend.scope = Mock()
    scope.capture_frame.side_effect = scope.measure.side_effect = gui.ds213ctl.ScreenOpenError("view is open")
    check("no trace", backend.read_frame()["tracks"] == {"CHA": []})
    check("no values", backend.read_meas() == {"A": None, "B": None})
    check("link kept and explained", backend.scope is scope and backend.conn["state"] == "live"
          and backend.conn["msg"] == gui.SCREEN_OPEN)
    scope.capture_frame.side_effect = None
    scope.capture_frame.return_value = {"tracks": {"CHA": [1]}, "menu": {}, "ypos": {"A": 1, "B": 1}}
    check("trace back", backend.read_frame()["tracks"] == {"CHA": [1]} and backend.conn["msg"] == "")


if __name__ == "__main__":
    test_open_screen_keeps_the_link()
    test_empty_capture_is_dropped()
    test_autoscale_preserves_probe_and_reports_fill()
    test_autoset_uses_firmware_and_digital_source()
    test_record_csv_scales_and_unknowns()
    test_record_stop_start_rejects_late_frame()
    test_record_history_is_bounded()
