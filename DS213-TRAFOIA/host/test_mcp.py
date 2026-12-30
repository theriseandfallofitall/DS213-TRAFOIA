#!/usr/bin/env python3
"""Offline regressions for compact MCP observation and safe configuration."""
import contextlib
import os
import sys
import types

sys.path.insert(0, os.path.dirname(__file__))
# The regression exercises plain Python tool functions, not FastMCP transport.
fastmcp = types.ModuleType("mcp.server.fastmcp")
class _FastMCP:
    def __init__(self, _name): pass
    def tool(self): return lambda fn: fn
    def run(self): pass
fastmcp.FastMCP = _FastMCP
server = types.ModuleType("mcp.server")
server.fastmcp = fastmcp
mcp_pkg = types.ModuleType("mcp")
mcp_pkg.server = server
sys.modules.setdefault("mcp", mcp_pkg)
sys.modules.setdefault("mcp.server", server)
sys.modules.setdefault("mcp.server.fastmcp", fastmcp)
import mcp_factory as mcp
import ds213ctl
mcp.gen_check = lambda mode, *rest: mode and ds213ctl.gen_command(mode, *rest)


class FakeScope:
    def __init__(self):
        self.values = {"OUT": 7, "FRQ": 19, "RUN": 1, "TRG": 1, "SYN": 0,
                       "T3S": 0, "T4S": 0, "RNA": 8, "RNB": 8,
                       "TIM": 14, "CPA": 2, "CPB": 2, "BTY": 4}
        self.writes = []
        self.calls = []
        self.scale_result = {"channel": "A", "status": "ok", "error_code": 0,
                             "range_index": 8, "position": 100, "span": 120}
        self.file_result = {"action": "SAVE_WAVE", "number": 12, "status": "ok",
                            "error_code": 0, "error_name": "OK"}
        self.test_mask = 7
        self.calibration = "OK CAL"


    def version(self): return "VER DS213-TRAFOIA 1"
    def get(self, item): return self.values[item]
    def set(self, item, val):
        self.writes.append((item, val))
        self.values[item] = val
        return f"OK {item} {val}"
    def get_position(self, ch): return 100 if ch == "A" else 110
    def get_trigger(self, ch): return (128, 0)
    def measure(self, ch): return {"Vpp": "2.00V", "Frq": "10KHz", "Duty": "50%"}
    def capture_frame(self):
        return {"tracks": {name: [100 + (i % 3) for i in range(360)]
                           for name in ("CHA", "CHB", "TRK3", "TRK4")},
                "menu": {key: self.values[key] for key in ("RNA", "RNB", "TIM", "CPA", "CPB")},
                "ypos": {"A": 100, "B": 110}}
    def text_size(self, size=None): return 1 if size is None else size
    def theme(self, name=None): return name or "classic"
    def layout(self, name=None): return name or "classic"
    def view(self, name=None, channel=None, time_div=None):
        if name == "xy" and channel: raise ValueError("ERR view")
        return {"view": name or "none", "input": channel, "time": time_div}
    def user_wave(self, number=None):
        found = number in (None, 0)
        return {"file": f"WAVE{number or 0}.TXT", "ok": found,
                "state": "ok" if found else "not on the disk", "points": 100 if found else 0}
    def generator(self, *args):
        mcp.gen_check(*args)
        self.calls.append(("generator", *args))
        return {"mode": args[0] or "OFF", "output_on": args[0] not in (None, "OFF"), "busy": False}
    def device_settings(self, **kwargs):
        self.calls.append(("device_settings", kwargs))
        return {"backlight": kwargs.get("backlight") or 50, "volume": 10, "standby": 2,
                "pc_link": 1, "text_size": 1}
    def cursors(self, **kwargs):
        self.calls.append(("cursors", kwargs))
        return {key: val if val is not None else 100 for key, val in kwargs.items()}
    def settings_page(self, page):
        self.calls.append(("page", page))
        return page
    def settings_navigate(self, action):
        self.calls.append(("navigate", action))
        return "OK NAV"
    def file_action(self, action, number, **kwargs):
        self.calls.append(("file", action, number, kwargs))
        return self.file_result
    def decode_selftest(self): return self.test_mask
    def calibrate(self): return self.calibration
    def scale_channel(self, ch):
        self.calls.append(("scale", ch))
        return self.scale_result
    def autoscale(self, ch, coupling=None):
        self.calls.append(("autoscale", ch, coupling))
        return mcp.vdiv_label(self.values["RNA"], self.values["CPA"])
    def close(self): pass


def check(name, ok):
    if not ok:
        raise AssertionError(name)


def with_fake(scope):
    @contextlib.contextmanager
    def session():
        yield scope
    return session


def timeout_then(scope, failures=1):
    state = {"calls": 0}
    @contextlib.contextmanager
    def session():
        state["calls"] += 1
        if state["calls"] <= failures:
            raise TimeoutError("mock mailbox timeout")
        yield scope
    return session


def always_timeout():
    @contextlib.contextmanager
    def session():
        raise TimeoutError("mock mailbox timeout")
        yield  # pragma: no cover
    return session


def test_scope_status_and_observe():
    fake = FakeScope()
    mcp.device = with_fake(fake)
    status = mcp.scope_status()
    check("status includes firmware and compact summaries", status["firmware"].endswith(" 1") and
          "CHA" in status["tracks"] and "samples" in status["tracks"]["CHA"])
    check("status exposes no retry on first success", status["retried"] is False)
    check("status omits raw sample arrays", "waveform" not in status and "samples_px" not in status)
    obs = mcp.scope_observe(True, 90)
    check("observation has units and downsampled points",
          obs["measurements"]["A"]["Vpp"]["display"] == "2.00V" and
          len(obs["waveform"]["CHA"]) == 90)
    check("measurement values use SI", obs["measurements"]["A"]["Frq"]["value_si"] == 10000)
    check("observation reports probe attenuation", obs["scales"]["A"]["probe_factor"] == 1)
    fake.measure = lambda ch: {"Vmax": "+308", "Frq": "----"}
    clipped = mcp.scope_observe()
    check("clipped channel gets a warning and no invented voltage",
          clipped["warnings"]["A"] and clipped["measurements"]["A"]["Vmax"]["value_si"] is None)


def test_read_only_timeout_retry():
    fake = FakeScope()
    mcp.device = timeout_then(fake)
    status = mcp.scope_status()
    check("status retries one timeout", status["ok"] and status["retried"] is True)
    mcp.device = timeout_then(fake)
    observed = mcp.scope_observe()
    check("observe retries one timeout", observed["ok"] and observed["retried"] is True)
    mcp.device = always_timeout()
    failed = mcp.scope_status()
    check("persistent timeout remains an error", not failed["ok"] and "retried" not in failed)


def test_safe_configure_and_font():
    fake = FakeScope()
    mcp.device = with_fake(fake)
    result = mcp.scope_configure({"OUT": "SINE"})
    check("configure lowers analog-only frequency before OUT", fake.writes[:2] == [("FRQ", 10), ("OUT", 0)])
    check("configure returns effective setting", result["effective"]["OUT"] == "SINE")
    writes = list(fake.writes)
    bad = mcp.scope_configure({"OUT": "SINE", "FRQ": "8MHz"})
    check("invalid analog generator pair is rejected before writes", not bad["ok"] and fake.writes == writes)
    check("user waveform is held to the analog limit",
          not mcp.scope_configure({"OUT": "USER", "FRQ": "1MHz"})["ok"])
    check("theme set and read forms", mcp.scope_theme("sunlight")["theme"] == "sunlight" and
          mcp.scope_theme()["theme"] == "classic")
    check("layout set and read forms", mcp.scope_layout("full-sweep")["layout"] == "full-sweep" and
          mcp.scope_layout()["layout"] == "classic")
    check("view open, read and refusal", mcp.scope_view("pulses", "C", "1mS")["input"] == "C" and
          mcp.scope_view()["view"] == "none" and not mcp.scope_view("xy", "A")["ok"])
    check("missing waveform file is an error", mcp.scope_user_wave(0)["ok"] and
          "not on the disk" in mcp.scope_user_wave(3)["error"])
    check("generator modes, off and refusals", mcp.scope_generator("SQR", {"freq": 440})["warning"] and
          "warning" not in mcp.scope_generator("OFF") and mcp.scope_generator()["mode"] == "OFF" and
          "confirm" in mcp.scope_generator("SERVO", {"pulse": 1500})["error"])
    check("FONT set and read forms", mcp.scope_text_size(0)["size"] == 0 and
          mcp.scope_text_size()["size"] == 1)


def test_effective_probe_scales_and_fill():
    fake = FakeScope()
    fake.values.update(CPA=6, CPB=3, RNA=9, RNB=6)
    mcp.device = with_fake(fake)
    observed = mcp.scope_observe()
    check("x100 label is effective", observed["scales"]["A"]["v_per_div"] == "1kV" and
          observed["scales"]["A"]["probe_factor"] == 100)
    check("x10 label is effective", observed["scales"]["B"]["v_per_div"] == "10V")
    check("trace fill uses 200px screen height", observed["tracks"]["CHA"]["fill_percent"] == 1)
    auto = mcp.scope_autoscale("A")
    check("autoscale defaults KEEP", fake.calls[-1] == ("autoscale", "A", "KEEP"))
    check("autoscale reports effective coupling", auto["coupling"] == "AC100" and auto["range"] == "1kV")
    ratio = mcp.scope_probe_ratio("A", 10)
    check("probe ratio preserves AC", ratio["coupling"] == "AC10" and fake.writes[-1] == ("CPA", 4))
    fake.values["CPA"] = 0
    writes = list(fake.writes)
    check("ratio change does not unhide input", not mcp.scope_probe_ratio("A", 100)["ok"] and fake.writes == writes)


def test_new_tool_forwarding_and_file_errors():
    fake = FakeScope()
    mcp.device = with_fake(fake)
    prefs = mcp.scope_device_settings(backlight=70)
    check("device settings one typed call", prefs["backlight"] == 70 and len(fake.calls) == 1)
    cursor = mcp.scope_cursors(v1=175, t2=300)
    check("cursor values and omissions forwarded", cursor["positions_px"]["v1"] == 175 and
          fake.calls[-1] == ("cursors", {"v1": 175, "v2": None, "t1": None, "t2": 300}))
    check("page forwarded", mcp.scope_settings_page(3)["page"] == 3)
    nav = mcp.scope_settings_navigate("SELECT")
    check("NAV acknowledgement does not claim mutation", nav["ok"] and "guarded" in nav["note"])
    check("new numbered save succeeds", mcp.scope_file_action("SAVE_WAVE", 12)["ok"])
    check("file overwrite disabled", fake.calls[-1] == ("file", "SAVE_WAVE", 12, {"overwrite": False}))
    fake.file_result.update(status="error", error_code=16, error_name="EXISTS")
    failure = mcp.scope_file_action("SAVE_WAVE", 12)
    check("existing file is a real failed outcome", not failure["ok"] and failure["error"] == "EXISTS")
    check("C/D getters work", mcp.scope_get_position("C")["position_px"] == 110 and
          mcp.scope_get_trigger("D")["active_source"] == "A")
    check("battery has no invented percentage", mcp.scope_battery() == {"ok": True, "state_index": 4, "maximum_state_index": 4})


def test_partial_calibration_scale_and_selftest_failures():
    fake = FakeScope()
    mcp.device = with_fake(fake)
    fake.calibration = "OK CAL PARTIAL 3 0"
    result = mcp.scope_calibrate()
    check("partial calibration states skipped ranges", result["ok"] and result["partial"] and
          result["skipped_ranges"] == {"A": ["10mV", "20mV"], "B": []} and result["warning"])
    fake.calibration = "ERR CAL failed"
    check("calibration failure is not success", not mcp.scope_calibrate()["ok"])
    good = mcp.scope_scale_channel("A")
    check("scale reports actual fill", good["ok"] and good["fill_percent"] == 60)
    fake.scale_result.update(status="no_signal_or_clipped", error_code=2, span=0)
    bad = mcp.scope_scale_channel("A")
    check("no signal cannot be reported as success", not bad["ok"] and "no_signal" in bad["error"])
    fake.test_mask = 3
    check("DTEST mask reports I2C failure", mcp.scope_decoder_selftest() == {
        "ok": False, "mask": 3, "passed": {"UART": True, "SPI": True, "I2C": False}})
    def unsupported(*args, **kwargs):
        raise mcp.UnsupportedCommand("SCALE unsupported by device")
    fake.autoscale = unsupported
    fail = mcp.scope_autoscale()
    check("old firmware scaling is explicit error", not fail["ok"] and "firmware" in fail["hint"])


def test_busy_device_guard():
    @contextlib.contextmanager
    def busy():
        raise mcp.DeviceBusyError("DS213 owned by GUI")
        yield
    mcp.device = busy
    result = mcp.scope_device_settings(volume=0)
    check("GUI ownership prevents writes and has actionable hint", not result["ok"] and "GUI" in result["hint"])


def test_screenshot_effective_labels():
    import screenshot
    snapshot = {"menu": {"CPA": 6, "RNA": 9, "CPB": 3, "RNB": 0},
                "labels": {"CPA": "AC100", "RNA": "10V", "CPB": "DC10", "RNB": "10mV"}}
    labels = screenshot.effective_labels(snapshot)
    check("rendered header uses effective labels", labels["RNA"] == "1kV" and labels["RNB"] == "0.1V")
    check("render helper does not alter snapshot", snapshot["labels"]["RNA"] == "10V")
    check("kV measurements retain SI value", mcp.meas_value("+1.25kV") == 1250)


if __name__ == "__main__":
    test_scope_status_and_observe()
    test_safe_configure_and_font()
    test_read_only_timeout_retry()
    test_effective_probe_scales_and_fill()
    test_new_tool_forwarding_and_file_errors()
    test_partial_calibration_scale_and_selftest_failures()
    test_busy_device_guard()
    test_screenshot_effective_labels()
