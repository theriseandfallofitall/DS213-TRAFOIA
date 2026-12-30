#!/usr/bin/env python3
"""Headless pictures of the web installer's demo: wide, narrow and phone width.

Usage: python tools/screenshots/web_installer_shots.py [output folder]
Default output: .work/web-installer-shots/ (git-ignored). Page only, no desktop, no network.
"""
import os
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "web_installer"))
import build_site  # noqa: E402

SHOTS = {"wide": ("dark", 1200), "pane": ("dark", 720), "phone": ("light", 390)}


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as engine:
        build_site.main(["--out", tmp])
        browser = engine.chromium.launch(headless=True, **({"channel": "msedge"} if os.name == "nt" else {}))
        for name, (scheme, width) in SHOTS.items():
            page = browser.new_page(viewport={"width": width, "height": 844}, color_scheme=scheme)
            page.goto((Path(tmp) / "index.html").as_uri() + "?demo")
            page.screenshot(path=out / f"{name}-start.png", full_page=True)
            page.click("#install")
            expect(page.locator("#status")).to_contain_text("Installed")
            page.click("#wrong summary")
            page.screenshot(path=out / f"{name}-done.png", full_page=True)
            wide = page.evaluate("document.documentElement.scrollWidth")
            print(f"{name}: page width {wide} in a {width} window")
            page.close()
        browser.close()
    print(out)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / ".work" / "web-installer-shots")
