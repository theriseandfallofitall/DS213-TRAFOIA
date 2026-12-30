#!/usr/bin/env python3
"""Run flash_usb.py's backup, install and restore against a fake scope. No hardware, no
raw disk access: every device call is replaced."""
import contextlib
import ctypes
import io
import os
import re
import struct
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "DS213-TRAFOIA" / "host"), str(ROOT / "recovery")]
with patch.object(ctypes, "WinDLL", create=True, return_value=MagicMock()):
    import dfu_write_windows  # noqa: E402
import backup_format as fmt  # noqa: E402
import flash_usb  # noqa: E402

LICENCE = 0x12345678                                   # invented


def settings(value=1):
    sector = bytearray(4096)
    sector[0], sector[2] = fmt.PARAM_VER, value
    sector[511] = -sum(sector[:511]) & 0xFF
    return bytes(sector)


def chip(licence=LICENCE, app=b"\x11" * 3000):
    image = bytearray(b"\xff" * fmt.FLASH_SIZE)
    image[:fmt.BOOT_SIZE] = bytes(i % 251 for i in range(fmt.BOOT_SIZE))
    struct.pack_into("<I", image, fmt.LICENCE_AT, licence)
    at = fmt.APP - fmt.FLASH
    image[at:at + 8] = struct.pack("<2I", 0x2000C000, fmt.APP + 9)
    image[at + 8:at + 8 + len(app)] = app
    return bytes(image)


KNOWN_CRC = fmt.boot_crc(chip())                       # stands for the real bootloader in these tests


class Device:
    """One scope: chip, disk, and whether it runs our firmware or sits in DFU mode."""

    def __init__(self, drive, ours=True):
        self.flash = bytearray(chip())
        self.disk = bytearray(os.urandom(64)).ljust(fmt.DISK_SIZE, b"\0")
        self.disk[fmt.SETTINGS_LBA * 4096:(fmt.SETTINGS_LBA + 1) * 4096] = settings()
        if ours:
            self.disk[2044 * 4096:2044 * 4096 + 8] = b"DS213RSP"
        self.ours, self.dfu, self.log, self.drive = ours, False, [], drive
        self.restore_code, self.flaky_reads, self.mangle_boot = 0, 0, False

    # what flash_usb calls
    def scope(self, _dev):
        if self.dfu or not self.ours:
            raise ConnectionError("no mailbox")
        return FakeScope(self)

    def open_scope(self):
        return None if self.dfu or not self.ours else FakeScope(self)

    def read_image(self, _path):
        data = bytes(self.disk)
        if self.flaky_reads:
            self.flaky_reads -= 1
            data = bytes([self.flaky_reads]) + data[1:]
        return data

    def write_image(self, _path, data, sectors):
        self.log.append("write disk")
        self.disk[:sectors * 4096] = data[:sectors * 4096]

    def write_dfu(self, _drive, path):
        self.log.append("write app")
        dfu_write_windows.validate_hex(Path(path).read_bytes())
        for address, byte in flash_usb.load_hex(path).items():
            assert fmt.APP <= address < fmt.APP_END
            self.flash[address - fmt.FLASH] = byte
        if self.mangle_boot:
            self.flash[0x100] ^= 1
        self.dfu, self.ours = False, True


class FakeScope:
    dev = "\\\\.\\Q:"

    def __init__(self, device):
        self.d = device

    def read_flash(self, start, length):
        return bytes(self.d.flash[start - fmt.FLASH:start - fmt.FLASH + length])

    def enter_dfu(self):
        self.d.dfu = True
        return "OK DFU"

    def version(self):
        return "VER test"

    def restore_settings(self):
        data = (Path(self.d.drive) / "BACKUP.BIN").read_bytes()
        parts = fmt.parse(data)
        self.d.log.append("restore settings")
        self.d.restored = parts["settings"]
        return self.d.restore_code

    def reboot(self):
        self.d.log.append("reboot")

    def close(self):
        pass


class Flasher(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        (self.tmp / "drive").mkdir()
        self.d = Device(self.tmp / "drive")
        self.free = 7000000
        self.hex = self.tmp / "new.hex"
        self.hex.write_bytes(fmt.app_hex(chip(app=b"\x22" * 4000)))
        disk = types.SimpleNamespace(find_candidates=lambda: ["\\\\.\\Q:"], read_image=self.d.read_image,
                                     write_image=self.d.write_image)
        real = Path
        for item in (patch.object(flash_usb, "windows_disk", disk),
                     patch.object(flash_usb, "Scope", self.d.scope),
                     patch.object(flash_usb, "open_scope", self.d.open_scope),
                     patch.object(flash_usb, "scope_back", lambda s: self.d.open_scope()),
                     patch.object(flash_usb, "dfu_drive", lambda: "Z:" if self.d.dfu else None),
                     patch.object(flash_usb, "Path", lambda p: real(self.d.drive) if p == "Q:\\" else real(p)),
                     patch.object(flash_usb, "BACKUPS", self.tmp / "backups"),
                     patch.object(flash_usb.time, "sleep", lambda s: None),
                     patch.object(fmt, "BOOT_CRC", KNOWN_CRC),
                     patch.object(sys, "platform", "win32"),
                     patch.object(flash_usb.shutil, "disk_usage", lambda _d: types.SimpleNamespace(free=self.free)),
                     patch.object(ctypes, "windll", MagicMock(), create=True),
                     patch.dict(sys.modules, {"dfu_write_windows": types.SimpleNamespace(
                         write_dfu=self.d.write_dfu, validate_hex=dfu_write_windows.validate_hex)})):
            item.start()
            self.addCleanup(item.stop)

    def run_tool(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            try:
                code = flash_usb.main([str(a) for a in args])
            except SystemExit as stop:
                code = stop.code
        self.assertNotIn("%08X" % LICENCE, out.getvalue(), "the licence number went to the console")
        return code, out.getvalue()

    def folder(self):
        found = sorted((self.tmp / "backups").iterdir())
        return found[0]

    def test_backup_holds_everything_and_says_the_licence(self):
        code, _ = self.run_tool("--backup-only", "--backup-dir", self.tmp / "b")
        self.assertEqual((code, self.d.log), (0, []))
        b = self.tmp / "b"
        self.assertEqual((b / "flash.bin").read_bytes(), bytes(self.d.flash))
        self.assertEqual((b / "disk.img").read_bytes(), bytes(self.d.disk))
        self.assertEqual((b / "settings.bin").read_bytes(), settings())
        text = (b / "README.txt").read_text()
        self.assertIn("LICENCE: 12345678", text)
        self.assertIn("0x080000FC", text)
        self.assertEqual(sorted(flash_usb.check_folder(b)), ["README.txt", "disk.img", "flash.bin", "settings.bin"])
        self.assertNotEqual(self.run_tool("--backup-only", "--backup-dir", b)[0], 0, "overwrote a backup")

    def test_no_licence_stops_before_anything_is_written(self):
        for value in (0, 0xFFFFFFFF):
            self.d.flash[:] = chip(value)
            code, _ = self.run_tool(self.hex)
            self.assertIn("licence", code)
            self.assertEqual(self.d.log, [])

    def test_disk_that_will_not_read_the_same_stops(self):
        self.d.flaky_reads = 9
        code, _ = self.run_tool(self.hex)
        self.assertIn("differ", code)
        self.assertEqual(self.d.log, [])

    def test_install_leaves_the_ai_guide_on_the_disk(self):
        drive = Path(self.d.drive)
        code, out = self.run_tool(self.hex, "--no-backup", "--no-ai-files")
        self.assertEqual((code, list(drive.glob("DS213*"))), (0, []), out)
        code, out = self.run_tool(self.hex, "--no-backup")
        self.assertEqual((code, sorted(p.name for p in drive.glob("DS213*"))), (0, ["DS213AI.MD", "DS213PC.ZIP"]), out)
        guide = (drive / "DS213AI.MD").read_text(encoding="utf-8")
        self.assertTrue(guide.startswith("---\nname: ds213-control"))
        with zipfile.ZipFile(drive / "DS213PC.ZIP") as z:
            names = z.namelist()
        for path in re.findall(r"`(?:python )?((?:DS213-TRAFOIA|docs|tools)/[\w./-]+)", guide):
            self.assertIn("DS213-PC/" + path, names)            # the guide names only what the zip holds

    def test_install_backs_up_first_and_checks_the_bootloader(self):
        code, text = self.run_tool(self.hex)
        self.assertEqual(code, 0, text)
        self.assertIn("bootloader and licence unchanged", text)
        self.assertIn("VERIFIED", text)
        self.assertEqual((self.folder() / "flash.bin").read_bytes(), chip())
        self.d.log.clear()
        self.d.mangle_boot = True
        code, text = self.run_tool(self.hex, "--backup-dir", self.tmp / "b2")
        self.assertEqual(code, 1)
        self.assertIn("WARNING", text)

    def test_factory_scope_is_backed_up_from_the_disk_and_read_afterwards(self):
        self.d.ours = False
        self.d.disk[2044 * 4096:2044 * 4096 + 8] = bytes(8)
        with patch.object(flash_usb, "wait_for", lambda what, probe, s: (setattr(self.d, "dfu", True), "Z:")[1]):
            code, text = self.run_tool(self.hex)
        self.assertEqual(code, 0, text)
        self.assertIn("NOT BACKED UP", text)
        b = self.folder()
        self.assertFalse((b / "flash.bin").exists())
        self.assertEqual((b / "flash-after-install.bin").read_bytes(), bytes(self.d.flash))
        self.assertIn("LICENCE: 12345678", (b / "README.txt").read_text())
        flash_usb.check_folder(b)
        code, _ = self.run_tool("--restore", b)
        self.assertIn("no application", code)

    def test_no_backup_and_update_mode(self):
        self.d.dfu = True
        self.assertIn("update mode", self.run_tool(self.hex)[0])
        self.assertEqual(self.d.log, [])
        self.assertEqual(self.run_tool(self.hex, "--no-backup")[0], 0)
        self.assertFalse((self.tmp / "backups").exists())

    def test_bad_hex_stops_before_the_backup(self):
        self.hex.write_bytes(b":00000001FF\n")
        self.assertIn("no application data", self.run_tool(self.hex)[0])
        self.assertEqual(self.d.log, [])

    def test_restore_puts_back_app_and_settings_only(self):
        old = bytes(self.d.flash)
        self.assertEqual(self.run_tool("--backup-only", "--backup-dir", self.tmp / "b")[0], 0)
        self.assertEqual(self.run_tool(self.hex)[0], 0)
        self.assertNotEqual(bytes(self.d.flash), old)
        self.d.log.clear()
        code, text = self.run_tool("--restore", self.tmp / "b")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.d.log, ["write app", "restore settings", "reboot"])
        at = fmt.APP - fmt.FLASH
        self.assertEqual(self.d.flash[:at + 3008], old[:at + 3008])
        self.assertEqual(self.d.restored, settings())
        self.d.log.clear()
        code, text = self.run_tool("--restore", self.tmp / "b", "--restore-disk")
        self.assertEqual((code, self.d.log), (0, ["write app", "restore settings", "reboot", "write disk"]), text)

    def test_restore_keeps_every_backup_found_on_the_scope(self):
        self.assertEqual(self.run_tool("--backup-only", "--backup-dir", self.tmp / "b")[0], 0)
        on_disk = self.tmp / "drive" / "BACKUP.BIN"
        on_disk.write_bytes(b"the user's own")
        self.assertEqual(self.run_tool("--restore", self.tmp / "b")[0], 0)
        kept = list((self.tmp / "b").glob("BACKUP-from-scope-*.BIN"))
        self.assertEqual([k.read_bytes() for k in kept], [b"the user's own"])
        self.free = 1000
        on_disk.write_bytes(b"second")
        self.assertEqual(self.run_tool("--restore", self.tmp / "b")[0], 1)
        self.assertEqual(on_disk.read_bytes(), b"second")

    def test_reserved_clusters_shown_as_bad_are_no_mismatch(self):
        plain = bytearray(0x3000)
        shown = flash_usb.tail_marked(plain)
        self.assertNotEqual(shown, bytes(plain))
        self.assertEqual(flash_usb.tail_marked(shown), shown)
        self.assertEqual([i for i in range(0x3000) if shown[i]][0], 0x1000 + 2037 * 3 // 2)

    def test_restore_refuses_wrong_images(self):
        self.assertEqual(self.run_tool("--backup-only", "--backup-dir", self.tmp / "b")[0], 0)
        b = self.tmp / "b"

        def with_flash(data):
            (b / "flash.bin").write_bytes(data)
            flash_usb.write_sums(b)
            code, _ = self.run_tool("--restore", b)
            self.assertEqual(self.d.log, [])
            return code
        (b / "flash.bin").write_bytes(chip(app=b"changed"))
        self.assertIn("changed since", self.run_tool("--restore", b)[0])
        self.assertIn("expected", with_flash(chip()[:-1]))
        bad = bytearray(chip())
        bad[0x200] ^= 1
        self.assertIn("checksum", with_flash(bytes(bad)))
        self.assertIn("licence", with_flash(chip(0xFFFFFFFF)))
        self.assertIn("not this scope", with_flash(chip(LICENCE + 1)))
        self.assertIn("no application", with_flash(chip()[:0x8000] + b"\xff" * (fmt.FLASH_SIZE - 0x8000)))
        self.assertNotEqual(self.run_tool("--restore-disk")[0], 0)


if __name__ == "__main__":
    unittest.main()
