#!/usr/bin/env python3
"""Real page tests of the frequency response panel (synthetic only). Run with pytest."""
from playwright.sync_api import expect

from test_browser import browser, ui  # noqa: F401  (fixtures)


def test_sweep_plot_and_csv(ui):
    page = ui.page
    expect(page.locator("#resp_sim")).to_contain_text("simulated RC low-pass 1 kHz")
    expect(page.locator("#resp_save")).to_be_disabled()
    ui.click("#resp_start", "/api/response/start", {"confirmed": True, "probe_a": "set"})
    expect(page.locator("#resp_status")).to_contain_text("measuring")
    expect(page.locator("#resp_status")).to_have_text("done, 11 points", timeout=20000)
    expect(page.locator("#resp_table tr")).to_have_count(12)
    with page.expect_download() as download:
        page.locator("#resp_save").click()
    lines = open(download.value.path(), encoding="utf-8").read().splitlines()
    assert lines[0] == "# DS213 frequency response, SIMULATED RC low-pass 1000 Hz"
    assert lines[1] == "freq_hz,gain_db,vin_peak_v,vout_peak_v,vdiv_a,vdiv_b,note"
    assert len(lines) == 13 and lines[8].startswith("1000,-")


def test_stop_gets_through_while_busy(ui):
    page = ui.page
    ui.click("#resp_start", "/api/response/start")
    expect(page.locator("#resp_table tr").nth(2)).to_be_visible()
    page.evaluate("ACTION_BUSY=true")
    page.locator("#resp_stop").click()
    page.evaluate("ACTION_BUSY=false")
    expect(page.locator("#resp_status")).to_contain_text("stopped after", timeout=10000)
    expect(page.locator("#resp_start")).to_be_enabled()
    ui.healthy()


def test_reload_picks_up_the_job(ui):
    page = ui.page
    ui.click("#resp_start", "/api/response/start")
    page.reload()
    expect(page.locator("#resp_status")).to_have_text("done, 11 points", timeout=20000)
    ui.posts.clear()
    page.wait_for_timeout(1600)
    assert not [p for p, _ in ui.posts if p.startswith("/api/response/")], "polls while idle"
