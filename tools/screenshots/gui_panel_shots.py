#!/usr/bin/env python3
"""Pictures of the browser scope's generator, analysis, frequency response and backup panels.

Usage: python tools/screenshots/gui_panel_shots.py [output folder]     (default: docs/screenshots)
Runs gui.py's synthetic backend in this process, on loopback only. No scope, page only, no desktop.
"""
import os
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "DS213-TRAFOIA" / "host"))
import gui  # noqa: E402


def main(out):
    server = ThreadingHTTPServer(("127.0.0.1", 0), gui.make_handler(gui.SyntheticBackend()))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as engine:
        browser = engine.chromium.launch(headless=True, **({"channel": "msedge"} if os.name == "nt" else {}))
        page = browser.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=1.5)
        page.on("dialog", lambda d: d.accept())
        page.goto(f"http://127.0.0.1:{server.server_port}")
        page.wait_for_function("window.DS213_READY")
        page.select_option("#gen_mode", "SWEEP")
        for name, value in {"freq": 100, "stop": 5000, "time": 1000}.items():
            page.fill(f"#gen_p_{name}", str(value))
        page.click("#gen_start")
        page.wait_for_function("document.querySelector('#gen_state').textContent.includes('SWEEP')")
        page.select_option("#view_sel", "meter")
        page.click("#view_open")
        page.wait_for_selector("#view_main")
        page.wait_for_function("!ACTION_BUSY")
        page.click("#resp_start")
        page.wait_for_function("document.querySelector('#resp_status').textContent.startsWith('done')", timeout=60000)
        page.add_style_tag(content="header{position:static !important}")       # it would cover a panel's top
        page.mouse.move(0, 0)
        for name, inside in {"generator": "#gen_state", "views": "#view_state", "response": "#resp_plot",
                             "backup": "#backup_save"}.items():
            page.locator(".sect", has=page.locator(inside)).screenshot(path=out / f"gui-{name}.png")
        browser.close()
    server.shutdown()
    print(f"4 pictures in {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "screenshots")
