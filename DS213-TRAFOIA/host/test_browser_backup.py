#!/usr/bin/env python3
"""Backup panel in a real page, synthetic only. Run with pytest; dialogs are accepted."""
from pathlib import Path
import sys

from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_browser import browser, ui  # noqa: F401  (fixtures)


def test_backup_then_replace(ui):
    page = ui.page
    ui.click("#backup_save", "/api/backup")
    expect(page.locator("#backup_msg")).to_contain_text("BACKUP.BIN is saved")
    # the second one is "already there": the page asks, then sends replace
    page.locator("#backup_save").click()
    expect(page.locator("#backup_msg")).to_contain_text("BACKUP.BIN is saved")
    expect(page.locator("#backup_save")).to_be_enabled()
    assert [body for path, body in ui.posts if path == "/api/backup"] == [
        {}, {}, {"replace": True, "confirmed": True}]


def test_restore_without_a_backup(ui):
    ui.click("#backup_restore", "/api/backup/restore", {"confirmed": True}, error=True)
    expect(ui.page.locator("#backup_msg")).to_contain_text("No BACKUP.BIN on the disk")


def test_restore(ui):
    ui.click("#backup_save", "/api/backup")
    ui.click("#backup_restore", "/api/backup/restore", {"confirmed": True})
    expect(ui.page.locator("#backup_msg")).to_contain_text("Settings restored")


def test_refused_confirm_sends_nothing(ui):
    page = ui.page
    page.evaluate("window.confirm=()=>false")
    page.locator("#backup_restore").click()
    assert not [path for path, _ in ui.posts if path.startswith("/api/backup")]
