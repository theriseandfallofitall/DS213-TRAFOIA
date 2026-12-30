#!/usr/bin/env python3
"""Real page tests of the analysis views panel, synthetic only. Run with pytest."""
from pathlib import Path
import sys

from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_browser import browser, ui  # noqa: F401 (pytest fixtures)


def reads(ui):
    return sum(path == "/api/view/read" for path, _ in ui.posts)


def test_open_and_close_a_view(ui):
    page = ui.page
    expect(page.locator("#view_state")).to_contain_text("No view open")
    page.locator("#view_sel").select_option("meter")
    page.locator("#view_ch").select_option("B")
    page.locator("#view_tim").select_option("1mS")
    ui.click("#view_open", "/api/view/open", {"view": "meter", "channel": "B", "time_div": "1mS"})
    expect(page.locator("#view_state")).to_contain_text("Meter · LIVE · CH B")
    expect(page.locator("#view_main")).to_have_text("1.000V")
    expect(page.locator("#view_table")).to_contain_text("Vpp1.600V")
    before = reads(ui)
    page.wait_for_timeout(2300)
    assert reads(ui) > before, "an open view is not refreshed"
    ui.click("#view_close", "/api/view/open", {"view": "none"})
    expect(page.locator("#view_state")).to_contain_text("No view open")
    expect(page.locator("#view_table")).to_be_empty()
    before = reads(ui)
    page.wait_for_timeout(2300)
    assert reads(ui) == before, "polling goes on with no view open"


def test_fields_follow_the_view_and_note_shows(ui):
    page = ui.page
    page.locator("#view_sel").select_option("xy")
    expect(page.locator("#view_ch")).to_be_hidden()
    expect(page.locator("#view_tim")).to_be_hidden()
    page.locator("#view_sel").select_option("pulses")
    expect(page.locator("#view_ch option")).to_have_count(5)
    page.locator("#view_sel").select_option("rc-time")
    expect(page.locator("#view_ch")).to_be_hidden()
    ui.click("#view_open", "/api/view/open", {"view": "rc-time", "channel": ""})
    expect(page.locator("#view_note")).to_have_text("Waiting for a step")
    expect(page.locator("#view_main")).to_have_text("-----")


def test_view_closed_on_the_scope_and_open_at_load(ui):
    page = ui.page
    ui.page.request.post(ui.base + "/api/view/open", data={"view": "spectrum"})
    page.reload()
    expect(page.locator("#view_state")).to_contain_text("Spectrum · LIVE")
    expect(page.locator("#view_sel")).to_have_value("spectrum")
    ui.page.request.post(ui.base + "/api/view/open", data={"view": "none"})   # as the scope's keys would
    expect(page.locator("#view_state")).to_contain_text("No view open")


def test_screen_unavailable_and_old_firmware(ui):
    page = ui.page
    page.locator("#view_shot").click()
    expect(page.locator("#view_msg")).to_contain_text("SROW")
    expect(page.locator("#view_img")).to_be_hidden()
    page.route("**/api/view/open", lambda route: route.fulfill(
        json={"ok": False, "unsupported": True, "error": "no analysis views"}))
    page.locator("#view_open").click()
    expect(page.locator("#view_state")).to_have_text("no analysis views")
    expect(page.locator("#view_open")).to_be_disabled()
    before = reads(ui)
    page.wait_for_timeout(1500)
    assert reads(ui) == before
