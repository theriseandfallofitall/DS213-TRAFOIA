#!/usr/bin/env python3
"""Device-free checks of the backup panel: codes, guards, replace, restart after restore."""
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(__file__))
import gui
import gui_backup
from ds213ctl import BACKUP_CODES

BACKUP, RESTORE = "/api/backup", "/api/backup/restore"
SURE = {"replace": True, "confirmed": True}


def check(name, ok):
    if not ok:
        raise AssertionError(name)


class Backend:
    """Records the order of calls; the lock flag shows that reboot() comes after the action."""

    synthetic = False

    def __init__(self, code=0, reboots=None, error=None):
        self.code, self.error = code, error
        self.reboots = list(reboots or [{"ok": True}])
        self.calls, self.locked, self.busy_links = [], False, 0
        self.action_lock = threading.Lock()

    def _action_io(self, fn, default):
        self.locked = True
        try:
            return fn(self)
        except (OSError, ValueError) as e:
            return gui.LiveBackend._failure(default, e)      # what the real link answers
        finally:
            self.locked = False

    def backup_to_disk(self, replace=False):
        self.calls.append(("backup", replace))
        if self.error:
            raise self.error
        return self.code

    def restore_settings(self):
        self.calls.append("restore")
        if self.error:
            raise self.error
        return self.code

    def reboot(self):
        check("reboot only after the action has returned", not self.locked)
        self.calls.append("reboot")
        return self.reboots.pop(0)

    def link(self, release):
        self.calls.append(("link", release))
        if self.busy_links:
            self.busy_links -= 1
            return {"ok": False, "error": "scope I/O is busy"}
        return {"ok": True, "released": release}


def call(backend, path, req):
    return gui_backup.ROUTES[path](backend, req)


def test_link_is_taken_back_when_busy():
    wait, gui_backup.RELINK_S = gui_backup.RELINK_S, 0
    try:
        b = Backend()
        b.busy_links = 2
        check("saved", call(b, BACKUP, {})["ok"])
        check("let go, then taken back", b.calls[-1] == ("link", False) and b.busy_links == 0
              and b.calls.count(("link", True)) == 3)
    finally:
        gui_backup.RELINK_S = wait


def test_codes():
    check("one message per code", len(gui_backup.MESSAGES) == len(BACKUP_CODES))
    check("no command line wording", not any("--" in m for m in gui_backup.MESSAGES))
    for code in range(1, len(BACKUP_CODES) + 2):
        for path, req in ((BACKUP, {}), (RESTORE, {"confirmed": True})):
            b = Backend(code)
            r = call(b, path, req)
            check("failure is readable", r["ok"] is False and r["code"] == code and r["error"].endswith("."))
            check("no restart after a failure", "reboot" not in b.calls)


def test_replace_guard():
    for req in ({}, {"confirmed": True}, {"replace": "true", "confirmed": True}, {"replace": 1}):
        b = Backend()
        call(b, BACKUP, req)
        check(f"never replaces for {req}", b.calls[0] == ("backup", False))
    for req in ({"replace": True}, {"replace": True, "confirmed": "yes"}):
        b = Backend()
        check(f"refuses {req}", call(b, BACKUP, req)["ok"] is False and not b.calls)
    b = Backend()
    check("replaces when confirmed", call(b, BACKUP, SURE)["ok"] and b.calls[0] == ("backup", True))


def test_disk_reconnect():
    b = Backend()
    check("backup ok", call(b, BACKUP, {})["ok"])
    check("link let go and taken back", b.calls == [("backup", False), ("link", True), ("link", False)])
    b = Backend(1)
    call(b, BACKUP, {})
    check("nothing written, link kept", b.calls == [("backup", False)])
    b = Backend(error=TimeoutError("no valid BACKUP response"))
    r = call(b, BACKUP, {})
    check("timeout is reported", r["ok"] is False and "no valid" in r["error"])


def test_restore():
    b = Backend()
    for req in ({}, {"confirmed": "true"}, {"confirmed": 1}):
        check(f"refuses {req}", call(b, RESTORE, req)["ok"] is False and not b.calls)
    check("restore ok", call(b, RESTORE, {"confirmed": True})["ok"])
    check("restore, then restart", b.calls == ["restore", "reboot"])


def test_restart_failure():
    busy = {"ok": False, "msg": "scope I/O is busy; reboot command was not sent"}
    b = Backend(reboots=[busy, {"ok": True}])
    check("busy is retried", call(b, RESTORE, {"confirmed": True})["ok"] and b.calls.count("reboot") == 2)
    for reboots in ([{"ok": False, "msg": "reboot outcome unknown: gone"}], [busy] * 10):
        b = Backend(reboots=list(reboots))
        r = call(b, RESTORE, {"confirmed": True})
        check("says to power cycle", r["ok"] is False and "off and on" in r["error"])
        check("tries as often as expected", b.calls.count("reboot") == len(reboots))
    r = call(Backend(error=TimeoutError("no valid RESTORE response")), RESTORE, {"confirmed": True})
    check("lost answer says to power cycle", "off and on" in r["error"])


def test_synthetic():
    b = gui.SyntheticBackend()
    check("no backup to restore", call(b, RESTORE, {"confirmed": True})["code"] == 6)
    check("first backup", call(b, BACKUP, {})["ok"])
    check("already there", call(b, BACKUP, {})["code"] == 1)
    check("replaced", call(b, BACKUP, SURE)["ok"])
    check("restored", call(b, RESTORE, {"confirmed": True})["ok"])
    check("lock is free", not b.action_lock.locked())
    b.action_lock.acquire()
    check("second action refused", "already running" in call(b, BACKUP, {})["error"])
    check("panel is in the page", "buildBackupPanel" in gui.PAGE)


def test_live_backend():
    """The real locking and reboot code of LiveBackend, on a fake scope."""
    class Scope:
        dev = "fake"

        def __init__(self):
            self.calls = []

        def restore_settings(self):
            self.calls.append("restore")
            return 0

        def reboot(self):
            self.calls.append("reboot")
            return "RST sent"

        def close(self):
            self.calls.append("close")

    scope = Scope()

    class Live(gui.LiveBackend):
        def _connect(self):
            self.scope = scope
            self.conn = {"state": "live", "dev": "fake", "msg": ""}
            return True

    b = Live("fake")
    check("restore ok", call(b, RESTORE, {"confirmed": True})["ok"])
    check("restart sent", scope.calls == ["restore", "reboot", "close"])
    check("page shows rebooting", b.conn["state"] == "rebooting" and not b.action_lock.locked())


def main():
    gui_backup.time.sleep = lambda s: None
    failed = 0
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            try:
                test()
                print("ok  ", name)
            except Exception as e:
                failed += 1
                print("FAIL", name, type(e).__name__, e)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
