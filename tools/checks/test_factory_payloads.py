#!/usr/bin/env python3
"""Device-free preflight regressions; never opens a raw volume."""
import ctypes
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('factory_restore', ROOT / 'recovery/factory_ds213/flash_factory.py')
assert spec is not None and spec.loader is not None
factory = importlib.util.module_from_spec(spec)
with patch.object(ctypes, 'WinDLL', create=True, return_value=MagicMock()):
    spec.loader.exec_module(factory)


def record(address: int, kind: int, data: bytes = b"") -> bytes:
    body = bytes((len(data), address >> 8, address & 0xff, kind)) + data
    checksum = (-sum(body)) & 0xff
    return b":" + (body + bytes((checksum,))).hex().upper().encode("ascii") + b"\n"


class PayloadPreflightTests(unittest.TestCase):
    def test_hex_checksum_and_ds213_app_bounds(self):
        valid = record(0, 4, b"\x08\x00") + record(0x8000, 0, b"\x01\x02") + record(0, 1)
        factory.validate_hex(valid)
        with self.assertRaises(RuntimeError):
            factory.validate_hex(valid.replace(b"0102", b"0103"))
        outside = record(0x0000, 4, b"\x08\x04") + record(0, 0, b"\xAA") + record(0, 1)
        with self.assertRaises(RuntimeError):
            factory.validate_hex(outside)

    def test_root_geometry_rejects_root_outside_volume(self):
        boot = bytearray(512)
        boot[11:13] = (512).to_bytes(2, "little")
        boot[13] = 1
        boot[14:16] = (1).to_bytes(2, "little")
        boot[16] = 2
        boot[17:19] = (512).to_bytes(2, "little")
        boot[19:21] = (1024).to_bytes(2, "little")
        boot[22:24] = (1000).to_bytes(2, "little")
        with self.assertRaises(RuntimeError):
            factory.volume_geometry(bytes(boot))

    def test_duplicate_hex_stops_before_device_detection(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'one.hex').write_bytes(record(0, 4, b'\x08\x00') + record(0x8000, 0, b'\x01') + record(0, 1))
            (root / 'two.hex').write_bytes(record(0, 4, b'\x08\x00') + record(0x8000, 0, b'\x01') + record(0, 1))
            with patch.object(sys, 'argv', ['flash_factory.py', '--only', 'hex', '--dir', str(root)]), \
                 patch.object(factory, 'find_dfu_drive') as detect:
                self.assertEqual(factory.main(), 2)
                detect.assert_not_called()

    def test_missing_hex_stops_before_device_detection(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'FPGA_CFG.ADR').write_bytes(b'address')
            (root / 'STMU_213_018.bin').write_bytes(b'binary')
            with patch.object(sys, 'argv', ['flash_factory.py', '--dir', str(root)]), \
                 patch.object(factory, 'find_dfu_drive', return_value=None) as detect, \
                 patch.object(factory, 'write_one') as write:
                self.assertEqual(factory.main(), 2)
                detect.assert_not_called()
                write.assert_not_called()

    def test_single_hex_mode_does_not_require_other_payloads(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image = root / 'demo.hex'
            image.write_bytes(record(0, 4, b'\x08\x00') + record(0x8000, 0, b'\x01') + record(0, 1))
            with patch.object(sys, 'argv', ['flash_factory.py', '--only', 'hex', '--dir', str(root)]), \
                 patch.object(factory, 'find_dfu_drive', return_value='TEST:'), \
                 patch.object(factory, 'write_one') as write:
                self.assertEqual(factory.main(), 0)
                write.assert_called_once_with('TEST:', image)


if __name__ == '__main__':
    unittest.main()
