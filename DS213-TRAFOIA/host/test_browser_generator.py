#!/usr/bin/env python3
"""Real page tests of the generator panel against the synthetic server. Run with pytest."""
from playwright.sync_api import expect

from test_browser import browser, ui  # noqa: F401  (pytest fixtures)
import ds213ctl

SET = "/api/gen/set"


def test_load_and_mode_picking_never_switch_on(ui):  # noqa: F811
    page = ui.page
    expect(page.locator("#gen_state")).to_have_text("OUTPUT OFF")
    for mode, names in ds213ctl.GEN_MODES.items():
        page.locator("#gen_mode").select_option(mode)
        for name in names:
            expect(page.locator("#gen_p_" + name)).to_have_count(1)
    assert not [path for path, _ in ui.posts if path == SET]


def test_on_start_fire_off(ui):  # noqa: F811
    page, state = ui.page, ui.page.locator("#gen_state")
    ui.click("#gen_on", SET, {"mode": "ON"})
    expect(state).to_contain_text("OUTPUT ON: normal")
    page.locator("#gen_mode").select_option("BURST")
    page.locator("#gen_p_freq").fill("1000")
    page.locator("#gen_p_count").fill("5")
    ui.click("#gen_start", SET, {"mode": "BURST", "params": {"freq": 1000, "count": 5, "duty": 50}})
    expect(state).to_contain_text("5 cycles")
    ui.click("#gen_fire", SET, {"mode": "FIRE"})
    page.locator("#gen_mode").select_option("UART")
    page.locator("#gen_p_text").fill("<b>hi</b>")
    ui.click("#gen_start", SET, {"mode": "UART", "text": "<b>hi</b>"})
    expect(state).to_contain_text("9600 baud")
    ui.click("#gen_off", SET, {"mode": "OFF"})
    expect(state).to_have_text("OUTPUT OFF")
    expect(page.locator("#gen_fire")).to_be_hidden()


def test_errors_and_servo_confirm(ui):  # noqa: F811
    page = ui.page
    page.locator("#gen_mode").select_option("SINE")
    ui.click("#gen_start", SET, error=True)
    expect(page.locator("#status")).to_contain_text("needs freq")
    page.locator("#gen_mode").select_option("SERVO")
    page.locator("#gen_p_pulse").fill("1500")
    ui.click("#gen_start", SET, {"mode": "SERVO", "confirmed": True})   # the fixture accepts the dialog
    expect(page.locator("#gen_state")).to_contain_text("pulse 1500 us")


def test_out_row_rereads_state_and_old_firmware(ui):  # noqa: F811
    page = ui.page
    with page.expect_response("**/api/gen/state"):
        page.locator("#c_OUT").select_option("1")
    page.route("**/api/gen/**", lambda route: route.fulfill(json={
        "ok": False, "unsupported": True, "error": "This firmware has no generator modes (GEN)."}))
    ui.click("#gen_off", SET, error=True)
    expect(page.locator("#gen_state")).to_contain_text("no generator modes")
    ui.select("#c_FRQ", 5, "FRQ") if page.locator("#c_FRQ").evaluate("e=>e.tagName") == "SELECT" \
        else ui.range_end("#c_FRQ", "/api/set", {"item": "FRQ"})
