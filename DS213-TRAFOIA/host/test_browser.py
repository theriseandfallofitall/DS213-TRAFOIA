#!/usr/bin/env python3
"""Real Chromium UI regressions against an ephemeral, synthetic-only DS213 server.

No Scope is constructed and no hardware is accessed. Run with pytest; Playwright
and its Chromium browser must be installed. Every mutation below uses a browser
control; direct HTTP calls only inspect the resulting state.
"""
import os
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
import threading
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gui


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as engine:
        options = {"channel": "msedge"} if os.name == "nt" else {}
        instance = engine.chromium.launch(headless=True, **options)
        yield instance
        instance.close()


class UI:
    def __init__(self, page, base, errors):
        self.page, self.base, self.errors = page, base, errors
        self.posts = []
        page.on("request", self._request)

    def _request(self, request):
        if request.method == "POST":
            self.posts.append((urlsplit(request.url).path, request.post_data_json))

    def healthy(self):
        assert not self.errors, "JavaScript errors: " + " | ".join(self.errors)

    def get(self, path):
        response = self.page.request.get(self.base+path)
        assert response.ok, (path, response.status)
        return response.json()

    def post(self, action, path, fields=None, error=False):
        self.healthy()
        self.page.wait_for_function("!ACTION_BUSY")
        with self.page.expect_response(lambda response: urlsplit(response.url).path == path
                                       and response.request.method == "POST") as pending:
            action()
        response = pending.value
        assert response.status == 200, (path, response.status, response.text())
        payload = response.request.post_data_json
        for key, value in (fields or {}).items():
            assert payload.get(key) == value, (path, payload, fields)
        data = response.json()
        if error:
            assert data.get("error") or data.get("ok") is False, data
        else:
            assert not data.get("error") and data.get("ok") is not False, data
        self.page.wait_for_function("!ACTION_BUSY")
        self.healthy()
        return data

    def click(self, selector, path, fields=None, error=False):
        return self.post(lambda: self.page.locator(selector).click(), path, fields, error)

    def select(self, selector, value, item):
        result = self.post(lambda: self.page.locator(selector).select_option(str(value)),
                           "/api/set", {"item": item, "value": value})
        expect(self.page.locator(selector)).to_have_value(str(value))
        assert self.get("/api/menu")[item] == result["value"]
        return result

    def range_end(self, selector, path, fields=None):
        control = self.page.locator(selector)
        control.focus()
        return self.post(lambda: control.press("End"), path, fields)


@pytest.fixture
def ui(browser):
    backend = gui.SyntheticBackend()
    server = ThreadingHTTPServer(("127.0.0.1", 0), gui.make_handler(backend))
    server.daemon_threads = True
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    context = browser.new_context(viewport={"width": 1500, "height": 1100}, accept_downloads=True)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("dialog", lambda dialog: dialog.accept())
    base = f"http://127.0.0.1:{server.server_port}"
    client = UI(page, base, errors)
    try:
        page.goto(base)
        expect(page.locator("#backend")).to_contain_text("synthetic")
        expect(page.locator("#c_CPA")).to_have_value("2")
        expect(page.locator("#integrity")).to_contain_text("360/360")
        client.healthy()
        yield client
        client.healthy()
    finally:
        context.close()
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)


def test_acquisition_channels_generator_meters_and_fit(ui):
    page = ui.page
    ui.click("#runstop", "/api/set", {"item": "RUN", "value": 0})
    expect(page.locator("#c_RUN")).to_have_value("0")
    ui.click("#runstop", "/api/set", {"item": "RUN", "value": 1})
    for channel in ("A", "B"):
        ui.select("#c_CP"+channel, 1, "CP"+channel)
        ui.post(lambda ch=channel: page.locator("#c_RATIO_"+ch).select_option("100"),
                "/api/set", {"item": "CP"+channel, "value": 5})
        expect(page.locator("#c_RATIO_"+channel)).to_have_value("100")
        assert ui.get("/api/menu")["CP"+channel] == 5
        expect(page.locator("#c_RN"+channel+" option").last).to_contain_text("1kV")
        ui.select("#c_RN"+channel, 6, "RN"+channel)
        response = ui.post(lambda ch=channel: page.get_by_role("button", name="Autoscale "+ch, exact=True).click(),
                           "/api/autoscale", {"ch": channel})
        assert response["fill_pct"] > 0
        assert ui.get("/api/menu")["CP"+channel] == 5, "autoscale changed probe/coupling"
    page.locator("#fit_view").check()
    expect(page.locator("#fit_view")).to_be_checked()
    expect(page.locator("#view_scale")).not_to_be_empty()
    assert ui.get("/api/menu")["RNA"] == 6
    page.locator("#fit_view").uncheck()
    expect(page.locator("#view_scale")).to_contain_text("Physical scale")
    for item, value in (("TIM", 12), ("TRG", 0), ("SYN", 1), ("OUT", 7), ("FRQ", 12),
                        ("T3S", 2), ("T4S", 1), ("VM1", 2), ("VM2", 4), ("TM1", 3), ("TM2", 0)):
        ui.select("#c_"+item, value, item)
    for item in ("XNP", "T_0"):
        result = ui.range_end("#c_"+item, "/api/set", {"item": item})
        assert ui.get("/api/menu")[item] == result["value"]
    expect(page.locator("#battery")).not_to_be_empty()
    ui.click("#auto", "/api/autoset")
    expect(page.locator("#auto")).to_be_enabled()
    for button, endpoint in (("zero", "zero"), ("cal", "calibrate"), ("reboot", "reboot")):
        ui.click("#"+button, "/api/"+endpoint)
        expect(page.locator("#"+button)).to_be_enabled()


def test_trigger_sources_positions_drag_and_recovery(ui):
    page = ui.page
    for channel in "ABCD":
        ui.post(lambda ch=channel: page.locator("#trigsrc").select_option(ch),
                "/api/trigger", {"ch": channel})
        expect(page.locator("#trigsrc")).to_have_value(channel)
        value = ui.range_end("#c_YN_"+channel, "/api/position", {"ch": channel})["value"]
        assert ui.get("/api/menu")["YN_"+channel] == value
    ui.post(lambda: page.locator("#trigsrc").select_option("A"), "/api/trigger", {"ch": "A"})
    ui.post(lambda: page.locator("#c_V_T").dblclick(), "/api/trigger", {"value": 100})
    canvas = page.locator("#scope")
    canvas.scroll_into_view_if_needed()
    box = canvas.bounding_box()
    start = len(ui.posts)
    def drag():
        page.mouse.move(box["x"]+box["width"]/2, box["y"]+box["height"]/2)
        page.mouse.down()
        page.mouse.move(box["x"]+box["width"]/2, box["y"]+box["height"]*0.3, steps=8)
        page.mouse.up()
    dragged = ui.post(drag, "/api/trigger", {"ch": "A"})
    assert 130 <= dragged["value"] <= 150, dragged
    expect(page.locator("#c_V_T")).to_have_value(str(dragged["value"]))
    assert [path for path, _ in ui.posts[start:]] == ["/api/trigger"], "drag sent duplicate writes"
    state = {"disconnected": True}
    def connection_fault(route):
        response = route.fetch()
        body = response.json()
        if state["disconnected"]:
            body["conn"] = {"state": "disconnected", "msg": "synthetic transient"}
        route.fulfill(response=response, json=body)
    page.route("**/api/traces", connection_fault)
    expect(page.locator("#status")).to_contain_text("disconnected")
    state["disconnected"] = False
    expect(page.locator("#status")).to_contain_text("synthetic")
    page.unroute("**/api/traces", connection_fault)
    ui.click("#link_toggle", "/api/link", {"release": True})
    expect(page.locator("#link_toggle")).to_contain_text("resume")
    ui.click("#link_toggle", "/api/link", {"release": False})
    expect(page.locator("#link_toggle")).to_contain_text("release")


def test_device_probe_cursors_pages_files_and_help(ui):
    page = ui.page
    for selector, value in (("dev_backlight", 65), ("dev_volume", 17), ("dev_standby", 3)):
        page.locator("#"+selector).fill(str(value))
    page.locator("#dev_text").select_option("1")
    ui.click("#device_apply", "/api/device-settings", {"backlight": 65, "volume": 17, "standby": 3, "text_size": 1, "theme": "classic", "layout": "classic"})
    assert ui.get("/api/device-settings")["backlight"] == 65
    page.locator("#probe_ch").select_option("B")
    page.locator("#probe_range").select_option("2")
    ui.click("#probe_read", "/api/probe/status", {"ch": "B", "range": 2})
    expect(page.locator("#probe_status")).to_contain_text("ADC")
    for selector, action in (("probe_on", "on"), ("probe_off", "off"), ("probe_reset", "reset"), ("probe_zero", "zero")):
        response = ui.click("#"+selector, "/api/probe/action", {"action": action, "ch": "B"})
        if action == "zero":
            assert response["partial"] is False
    for key, value in (("v1", 150), ("v2", 70), ("t1", 60), ("t2", 280)):
        page.locator("#cursor_"+key).fill(str(value))
    ui.click("#cursor_apply", "/api/cursors", {"v1": 150, "v2": 70, "t1": 60, "t2": 280})
    assert ui.get("/api/cursors")["t2"] == 280
    page.locator("#settings_page").select_option("3")
    assert ui.click("#settings_page_apply", "/api/settings/page", {"page": 3})["page"] == 3
    for action in ("UP", "DOWN", "SELECT", "BACK", "PLUS", "MINUS"):
        ui.click("#settings_nav_"+action.lower(), "/api/settings/nav", {"action": action})
    page.locator("#file_number").fill("23")
    for action in ("SAVE_WAVE", "SAVE_BUFFER", "SAVE_CSV", "LOAD_WAVE"):
        ui.click("#file_"+action.lower(), "/api/file", {"action": action, "number": 23})
    ui.click("#file_save_wave", "/api/file", {"action": "SAVE_WAVE"}, error=True)
    page.locator("#scope_help summary").click()
    expect(page.locator("#scope_help")).to_have_attribute("open", "")
    expect(page.locator("#scope_help")).to_contain_text("physical probe")


def test_decoder_diagnostics_and_screenshot_downloads(ui):
    page = ui.page
    for protocol in ("UART", "SPI", "I2C"):
        page.locator("#dproto").select_option(protocol)
        page.locator("#dsrc").select_option("D")
        page.locator("#dbaud").select_option("19200")
        ui.click("#donce", "/api/decode", {"proto": protocol, "src": "D", "baud": "19200"})
        expect(page.locator("#decodeout")).to_contain_text("hello")
    ui.click("#decode", "/api/decode")
    ui.click("#dstream", "/api/decode")
    expect(page.locator("#dstream")).to_contain_text("stop")
    page.locator("#dstream").click()
    expect(page.locator("#dstream")).to_contain_text("stream")
    for action in ("dtest", "log", "terminal"):
        ui.click("#diag_"+action, "/api/diagnostic", {"action": action})
        expect(page.locator("#decodeout")).not_to_be_empty()
    page.locator("#decodeclear").click()
    expect(page.locator("#decodeout")).to_be_empty()
    with page.expect_download() as pending:
        page.locator("#shot").click()
    download = pending.value
    assert Path(download.path()).read_bytes().startswith(bytes.fromhex("89504e470d0a1a0a"))
    with page.expect_response(lambda response: urlsplit(response.url).path == "/api/devscreen") as pending:
        page.locator("#lcd").click()
    assert pending.value.status == 501, "synthetic must never pretend to be a physical LCD"
    expect(page.locator("#lcd")).to_be_enabled()


def test_recorder_modes_download_and_release_guard(ui):
    page = ui.page
    page.locator("#rec_mode").select_option("manual")
    ui.click("#rec_start", "/api/record/start", {"mode": "manual"})
    expect(page.locator("#rec_stop")).to_be_enabled()
    ui.click("#link_toggle", "/api/link", {"release": True}, error=True)
    page.wait_for_function("async()=> (await (await fetch('/api/record/status')).json()).frames>0")
    assert ui.click("#rec_stop", "/api/record/stop")["frames"] > 0
    with page.expect_download() as pending:
        page.locator("#rec_save").click()
    text = Path(pending.value.path()).read_text(encoding="utf-8")
    assert "Time(s),CHA(V),CHB(V)" in text and len(text.splitlines()) > 10
    for mode in ("single", "duration"):
        page.locator("#rec_mode").select_option(mode)
        page.locator("#rec_sec").fill("1")
        ui.click("#rec_start", "/api/record/start", {"mode": mode, "seconds": 1})
        expect(page.locator("#rec_start")).to_be_enabled(timeout=10000)
        assert ui.get("/api/record/status")["frames"] >= 1
    ui.healthy()


def test_responsive_layout_and_alternate_usb_control(ui):
    page = ui.page
    for width in (980, 390):
        page.set_viewport_size({"width": width, "height": 900})
        page.wait_for_function("document.documentElement.scrollWidth <= innerWidth+1")
        canvas = page.locator("#scope").bounding_box()
        assert canvas["width"] <= width, canvas
        expect(page.locator("#runstop")).to_be_visible()
        expect(page.locator("#c_CPA")).to_be_visible()
    ui.click("#link_panel", "/api/link", {"release": True})
    expect(page.locator("#link_panel")).to_contain_text("Resume")
    ui.click("#link_panel", "/api/link", {"release": False})
    expect(page.locator("#link_panel")).to_contain_text("Release")
    page.locator("#rate").select_option("0")
    expect(page.locator("#rate")).to_have_value("0")
    # Polling pause must leave manual controls operable.
    ui.select("#c_CPA", 0, "CPA")
    ui.select("#c_CPA", 2, "CPA")
    page.locator("#rate").select_option("60")
    expect(page.locator("#rate")).to_have_value("60")
    ui.healthy()
