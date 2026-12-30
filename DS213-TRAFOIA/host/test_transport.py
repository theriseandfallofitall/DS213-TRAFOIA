#!/usr/bin/env python3
"""Offline regressions for the DS213 mailbox transport."""
import os
import sys
import tempfile
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
import ds213ctl


def check(name, ok):
    if not ok:
        raise AssertionError(name)


def _sector(seq, text, payload=b""):
    data = bytearray(4096)
    data[:8] = ds213ctl.RSP_MAGIC
    data[8:12] = seq.to_bytes(4, "little")
    raw = text.encode("ascii")
    data[12:12 + len(raw)] = raw
    data[ds213ctl.CAP_OFF:ds213ctl.CAP_OFF + len(payload)] = payload
    return bytes(data)


def test_busy_long_command_is_not_resent():
    scope = ds213ctl.Scope.__new__(ds213ctl.Scope)
    scope._settle = lambda *_: None                  # idle; the check itself is in test_wire.py
    scope._last_seq, scope._poll = 0, 0.05
    writes = []
    state = {"busy": True}
    scope._write_cmd = writes.append
    def read_reply():
        if state["busy"]:
            state["busy"] = False
            return 1, "BUSY AUTO", _sector(1, "BUSY AUTO")
        if clock[0] < 0.30:
            return None, None, b""
        return 2, "OK AUTO", _sector(2, "OK AUTO")
    scope._read_rsp_raw = read_reply
    # _exchange deliberately sleeps between mailbox polls. Use a virtual clock so
    # this regression cannot lose to a slow Windows scheduler on a 50 ms deadline.
    real_monotonic, real_sleep = ds213ctl.time.monotonic, ds213ctl.time.sleep
    clock = [0.0]
    ds213ctl.time.monotonic = lambda: clock[0]
    ds213ctl.time.sleep = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
    try:
        result = scope._exchange("AUTO", "OK", ["AUTO"], timeout=1.0)
    finally:
        ds213ctl.time.monotonic = real_monotonic
        ds213ctl.time.sleep = real_sleep
    check("BUSY then final response accepted", result == "OK AUTO")
    check("accepted AUTO has one command write", writes == ["AUTO"])


def test_unsupported_command_has_specific_type():
    scope = ds213ctl.Scope.__new__(ds213ctl.Scope)
    scope._last_seq, scope._poll = 4, 0
    scope._write_cmd = lambda _text: None
    scope._read_rsp_raw = lambda: (5, "ERR cap", _sector(5, "ERR cap"))
    try:
        scope._exchange("CAPA", "CPA", [4], timeout=0.01)
    except ds213ctl.UnsupportedCommand:
        pass
    else:
        raise AssertionError("ERR cap must raise UnsupportedCommand")


def test_nav_lost_reply_is_not_resent():
    scope = ds213ctl.Scope.__new__(ds213ctl.Scope)
    scope._settle = lambda *_: None                  # idle; the check itself is in test_wire.py
    scope._last_seq, scope._poll = 0, 0.05
    writes = []
    scope._write_cmd = writes.append
    scope._read_rsp_raw = lambda: (None, None, b"")
    real_monotonic, real_sleep = ds213ctl.time.monotonic, ds213ctl.time.sleep
    clock = [0.0]
    ds213ctl.time.monotonic = lambda: clock[0]
    ds213ctl.time.sleep = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
    try:
        try:
            scope._exchange("NAV 2", "OK", ["NAV"], timeout=0.30)
        except TimeoutError:
            pass
        else:
            raise AssertionError("lost NAV reply must time out")
    finally:
        ds213ctl.time.monotonic = real_monotonic
        ds213ctl.time.sleep = real_sleep
    check("lost NAV reply sends one command write", writes == ["NAV 2"])


def test_capture_all_rejects_short_payload():
    scope = ds213ctl.Scope.__new__(ds213ctl.Scope)
    def exchange(_text, _verb, args=None, timeout=0, parse=None):
        return parse("CPA 4 720", _sector(1, "CPA 4 720", bytes(720)))
    scope._exchange = exchange
    try:
        scope.capture_all()
    except ValueError:
        pass
    else:
        raise AssertionError("short CAPA payload must fail closed")


def test_capture_frame_metadata_is_atomic():
    scope = ds213ctl.Scope.__new__(ds213ctl.Scope)
    payload = bytes([100]) * (4 * ds213ctl.CAP_LEN)
    def exchange(_text, _verb, args=None, timeout=0, parse=None):
        return parse("CPA 4 1440 8 9 14 3 2 101 119", _sector(1, "CPA 4 1440", payload))
    scope._exchange = exchange
    frame = scope.capture_frame()
    check("CAPA includes scale and coupling metadata", frame["menu"] == {
        "RNA": 8, "RNB": 9, "TIM": 14, "CPA": 3, "CPB": 2})
    check("CAPA includes coherent vertical readback", frame["ypos"] == {"A": 101, "B": 119})
    check("CAPA frame retains all tracks", len(frame["tracks"]) == 4)


def test_probe_zero_requires_confirmation_and_parses_result():
    scope = ds213ctl.Scope.__new__(ds213ctl.Scope)
    scope._settle = lambda *_: None                  # idle; the check itself is in test_wire.py
    scope._last_seq, scope._poll = 0, 0
    writes = []
    scope._write_cmd = writes.append
    scope._read_rsp_raw = lambda: (1, "OK PROBE ZERO 0 3", _sector(1, "OK PROBE ZERO 0 3"))
    try:
        scope.probe_zero("A")
    except ValueError:
        pass
    else:
        raise AssertionError("probe zero must require explicit shorted-input confirmation")
    check("unconfirmed probe zero sends no command", writes == [])
    result = scope.probe_zero("A", shorted_confirmed=True)
    check("probe zero parses channel and noise", result == {
        "channel": 0, "max_noise_pp_adc_counts": 3,
        "skipped_mask": 0, "skipped_ranges": [], "partial": False})
    check("confirmed probe zero sends one command", writes == ["PROBE ZERO 0"])

    scope._last_seq = 1
    scope._read_rsp_raw = lambda: (2, "OK PROBE ZERO 0 4 3", _sector(2, "OK PROBE ZERO 0 4 3"))
    partial = scope.probe_zero("A", shorted_confirmed=True)
    check("probe zero reports partial skipped ranges", partial["partial"] and
          partial["skipped_mask"] == 3 and partial["skipped_ranges"] == ["10mV", "20mV"])


def test_decode_selftest_parses_three_vector_mask():
    scope = ds213ctl.Scope.__new__(ds213ctl.Scope)
    scope._last_seq, scope._poll = 0, 0
    scope._write_cmd = lambda _text: None
    scope._read_rsp_raw = lambda: (1, "DTEST 7", _sector(1, "DTEST 7"))
    check("DTEST 7 is accepted", scope.decode_selftest() == 7)


def test_boot_picture_goes_to_the_scope_disk_only():
    """Linux: written to the scope's own mount, then unmounted, because raw control refuses a mounted disk."""
    with tempfile.TemporaryDirectory() as top:
        top = top.replace(os.sep, "/")
        disk, other, table = f"{top}/my disk", f"{top}/other", f"{top}/mounts"
        os.mkdir(disk)
        os.mkdir(other)
        with open(table, "w", encoding="ascii") as f:
            f.write(f"/dev/sda1 {other} ext4 rw 0 0\n/dev/sdb {disk.replace(' ', chr(92) + '040')} vfat rw 0 0\n")
        check("only this disk's mounts", ds213ctl.scope_mounts("/dev/sdb", table) == [("/dev/sdb", disk)])
        mounts = ds213ctl.scope_mounts

        def place(dev=None, drive=None, found="/dev/sdb", code=0, mounted=True):
            with mock.patch.object(ds213ctl, "find_scope_disk", lambda: found), \
                 mock.patch.object(ds213ctl, "scope_mounts", lambda d: mounts(d, table) if mounted else []), \
                 mock.patch.object(ds213ctl.shutil, "which", lambda _name: "udisksctl"), \
                 mock.patch.object(ds213ctl.subprocess, "run") as run:
                run.return_value.returncode = code
                try:
                    return ds213ctl.place_boot_picture(dev, drive, b"picture"), run.call_args_list
                except SystemExit as error:
                    return str(error), run.call_args_list

        for bad in ({"drive": other}, {"dev": "/dev/sda"}, {"found": None}, {"mounted": False},
                    {"found": ["/dev/sdb", "/dev/sdc"]}):
            text, calls = place(**bad)
            check(f"refused {bad}", text.startswith("boot-logo: ") and not calls)
            check(f"nothing written {bad}", not os.listdir(disk) and not os.listdir(other))
        for good in ({}, {"drive": disk}, {"dev": "/dev/sdb"}):
            dev, calls = place(**good)
            check("returns the device", dev == "/dev/sdb")
            check("unmounts it", calls[0].args[0] == ["udisksctl", "unmount", "-b", "/dev/sdb"])
            with open(f"{disk}/BOOT.BMP", "rb") as f:
                check("picture written", f.read() == b"picture")
        check("a failed unmount is said", "could not be unmounted" in place(code=1)[0])


if __name__ == "__main__":
    test_boot_picture_goes_to_the_scope_disk_only()
    test_busy_long_command_is_not_resent()
    test_unsupported_command_has_specific_type()
    test_nav_lost_reply_is_not_resent()
    test_capture_all_rejects_short_payload()
    test_capture_frame_metadata_is_atomic()
    test_probe_zero_requires_confirmation_and_parses_result()
    test_decode_selftest_parses_three_vector_mask()
