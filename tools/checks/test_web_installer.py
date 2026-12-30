#!/usr/bin/env python3
"""The web installer: its logic with node, and the whole demo flow in a headless browser.
Each part skips itself when node, Playwright or a browser is missing. No hardware."""
import base64
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "web_installer"))
import build_site  # noqa: E402
import make_ai_files  # noqa: E402  (build_site adds its folder)

NODE = shutil.which("node")
try:
    from playwright.sync_api import Error as PlaywrightError, expect, sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(NODE, "node not found")
class Logic(unittest.TestCase):
    def test_core(self):
        done = subprocess.run([NODE, str(ROOT / "tools/checks/web_installer_test.js")],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


class Site(unittest.TestCase):
    def test_built_folder_carries_the_release_firmware(self):
        with tempfile.TemporaryDirectory() as tmp:
            build_site.main(["--out", tmp])
            text = (Path(tmp) / "firmware.js").read_text()
            data = base64.b64decode(re.search(r'"base64": "([^"]+)"', text).group(1))
            self.assertEqual(data, (ROOT / "release/DS213_scope.hex").read_bytes())
            page = (Path(tmp) / "index.html").read_text(encoding="utf-8")
            for name in re.findall(r'(?:src|href)="([^"]+)"', page):
                if not name.startswith("#"):
                    self.assertTrue((Path(tmp) / name.partition("?")[0]).is_file(), name)
            text = (Path(tmp) / "factory.js").read_text()
            data = base64.b64decode(re.search(r'"base64": "([^"]+)"', text).group(1))
            self.assertEqual(data, build_site.FACTORY.read_bytes())
            for name in os.listdir(tmp):
                if name not in ("firmware.js", "factory.js", "aifiles.js", "shots"):
                    self.assertNotRegex((Path(tmp) / name).read_text(encoding="utf-8"),
                                        r"https?://|fetch\(|XMLHttpRequest|sendBeacon|WebSocket", name)


@unittest.skipUnless(sync_playwright, "playwright not installed")
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        build_site.main(["--out", cls.tmp.name])
        cls.url = (Path(cls.tmp.name) / "index.html").as_uri()
        cls.engine = sync_playwright().start()
        try:
            options = {"channel": "msedge"} if os.name == "nt" else {}
            cls.browser = cls.engine.chromium.launch(headless=True, **options)
        except PlaywrightError as error:
            cls.engine.stop()
            cls.tmp.cleanup()
            raise unittest.SkipTest(f"no headless browser: {str(error).splitlines()[0]}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.engine.stop()
        cls.tmp.cleanup()

    def open(self, query="?demo"):
        page = self.browser.new_page()
        self.errors, self.requests = [], []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        page.on("request", lambda r: self.requests.append(r.url))
        page.goto(self.url + query)
        self.addCleanup(page.close)
        return page

    def healthy(self):
        self.assertEqual(self.errors, [])
        self.assertTrue(all(u.startswith(("file:", "blob:")) for u in self.requests), self.requests)

    def test_one_press_installs(self):
        page = self.open()
        page.click("#install")
        expect(page.locator("#status")).to_contain_text("Installed. Now switch")
        page.click("#check summary")
        page.click("#verify")
        expect(page.locator("#verify-status")).to_contain_text("Every byte")
        self.healthy()

    def test_copy_first_then_install_and_compare(self):
        page = self.open()
        page.click("#copy")
        expect(page.locator("#copy")).to_contain_text("pick a folder")
        page.click("#copy")
        expect(page.locator("#copy-status")).to_contain_text("Copied and checked 3 file(s)")
        expect(page.locator("#copy-status")).to_contain_text("BACKUP.BIN is complete")
        page.click("#check summary")
        page.click("#verify")
        expect(page.locator("#verify-status")).to_contain_text("bytes differ")
        page.click("#install")
        expect(page.locator("#status")).to_contain_text("Installed")
        page.click("#verify")
        expect(page.locator("#verify-status")).to_contain_text("unchanged")
        self.healthy()

    def test_the_normal_disk_is_never_written(self):
        page = self.open()
        page.evaluate("DS213App.pickers.dfu = DS213App.pickers.scope")
        page.click("#install")
        expect(page.locator("#status")).to_contain_text("not the DFU disk")
        expect(page.locator("#status")).to_contain_text("Nothing was written")
        self.assertFalse(page.evaluate("DS213App.pickers.scope().then((d) => d.items.has('DS213.HEX'))"))
        self.healthy()

    def test_a_refused_file_and_a_closed_picker(self):
        page = self.open()
        page.evaluate("DS213App.pickers.dfu().then((d) => { d.spoil = (b) => { b[17000] ^= 1; return b; }; })")
        page.click("#install")
        expect(page.locator("#status")).to_contain_text("refused")
        page.evaluate("() => { DS213App.pickers.dfu = async () => { throw new DOMException('closed', 'AbortError'); }; }")
        page.click("#install")
        expect(page.locator("#status")).to_have_text("")
        expect(page.locator("#install")).to_be_enabled()
        self.healthy()

    def test_factory_firmware_goes_the_same_way(self):
        page = self.open("")
        expect(page.locator("#install")).to_have_attribute("title", "Installs revision 8")
        page.evaluate("DS213App.state.fastest = Infinity; DS213App.refresh()")
        expect(page.locator("#factory")).to_be_enabled()
        page.evaluate("() => { window.disk = DS213Fake.updateDisk(); DS213App.pickers.dfu = async () => window.disk; }")
        page.click("#back summary")
        page.click("#factory")
        expect(page.locator("#factory-status")).to_contain_text("Installed")
        expect(page.locator("#status")).to_have_text("")
        data = page.evaluate("Array.from(window.disk.items.get('_DS213.HEX').bytes)")
        self.assertEqual(bytes(data)[16384:], build_site.FACTORY.read_bytes())
        self.healthy()

    def test_ai_guide_goes_on_the_scope(self):
        page = self.open()
        page.click("#ai")
        expect(page.locator("#ai-status")).to_contain_text("read DS213AI.MD")
        data = page.evaluate("DS213App.pickers.scope().then((d) => Array.from(d.items.get('DS213PC.ZIP').bytes))")
        self.assertEqual(bytes(data), make_ai_files.build()["DS213PC.ZIP"])
        page.evaluate("DS213App.pickers.scopeToWrite = DS213App.pickers.dest")
        page.click("#ai")
        expect(page.locator("#ai-status")).to_contain_text("Check that it is the scope's disk")
        page.evaluate("DS213App.pickers.scopeToWrite = DS213App.pickers.dfu")
        page.click("#ai")
        expect(page.locator("#ai-status")).to_contain_text("DFU disk")
        self.healthy()

    def test_gallery_slides_and_order(self):
        page = self.open()
        top = lambda s: page.locator(s).bounding_box()["y"]
        self.assertLess(top("#slides"), top("#copy"))
        self.assertLess(top("#copy"), top("#install"))
        slides = page.locator("#slides")
        still = lambda: expect(slides).to_have_js_property("scrollLeft", 0)
        expect(slides).not_to_have_js_property("scrollLeft", 0, timeout=6000)      # by itself
        page.click("#play")
        expect(page.locator("#play")).to_have_text("Play")
        page.evaluate("document.querySelector('#slides').scrollTo({ left: 0, behavior: 'instant' })")
        still()
        page.click("#next-slide")
        expect(slides).not_to_have_js_property("scrollLeft", 0)
        page.click("#play")
        expect(page.locator("#play")).to_have_text("Pause")
        page.focus("#slides")
        expect(page.locator("#play")).to_have_text("Play")
        for image in page.locator("#slides img").all():
            self.assertGreater(image.evaluate("(i) => i.naturalWidth"), 300)
        self.healthy()

    def test_every_feature_has_its_picture(self):
        page = self.open()
        for one in page.locator("#features details").all():
            one.locator("summary").click()
            for image in one.locator("img").all():
                image.scroll_into_view_if_needed()
                expect(image).to_have_js_property("complete", True)
                self.assertGreater(image.evaluate("(i) => i.naturalWidth"), 300)
        self.healthy()

    def test_no_answer_is_not_called_installed(self):
        page = self.open()
        page.evaluate("() => { window.disk = new DS213Fake.MemDir(''); DS213App.state.wait = 500; DS213App.pickers.dfu = async () => window.disk; }")
        page.click("#install")                                        # an empty nameless disk: asked first
        expect(page.locator("#status")).to_contain_text("Nothing was written")
        page.click("#back summary")
        page.click("#factory")                                        # the other button asks for itself
        expect(page.locator("#factory-status")).to_contain_text("Nothing was written")
        self.assertEqual(page.evaluate("window.disk.items.size"), 0)
        page.click("#install")
        expect(page.locator("#status")).to_contain_text("Nothing was written")
        page.click("#install")
        expect(page.locator("#own-file")).to_be_disabled()
        expect(page.locator("#status")).to_contain_text("not certain")
        expect(page.locator("#status")).to_have_class("note")
        self.healthy()

    def test_own_file_is_checked(self):
        page = self.open()
        page.click("#other summary")
        page.set_input_files("#own-file", files=[{"name": "bad.hex", "mimeType": "text/plain",
                                                   "buffer": b":00000001FF\n"}])
        expect(page.locator("#firmware")).to_contain_text("holds no firmware")
        expect(page.locator("#download")).to_be_enabled()          # the good one is kept
        expect(page.locator("#firmware")).to_contain_text("still installs the demo")
        expect(page.locator("#install")).to_be_enabled()
        page.set_input_files("#own-file", files=[str(ROOT / "release/DS213_scope.hex")])
        expect(page.locator("#firmware")).to_contain_text("SHA-256")
        expect(page.locator("#install")).to_be_enabled()
        expect(page.locator("#status")).to_have_text("")
        with page.expect_download() as got:
            page.click("#download")
        self.assertEqual(Path(got.value.path()).read_bytes(), (ROOT / "release/DS213_scope.hex").read_bytes())
        self.healthy()

    def test_bundled_firmware_and_keyboard(self):
        page = self.open("")
        expect(page.locator("#install")).to_have_attribute("title", "Installs revision 8")
        page.focus("#wrong summary")
        page.keyboard.press("Enter")
        expect(page.locator("#wrong p").first).to_be_visible()
        self.healthy()

    def test_browser_without_folder_access_is_told(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.add_init_script("delete window.showDirectoryPicker")
        page.goto(self.url)
        expect(page.locator("#status")).to_contain_text("cannot install")
        expect(page.locator("#install")).to_be_disabled()


if __name__ == "__main__":
    unittest.main()
