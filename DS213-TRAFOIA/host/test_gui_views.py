#!/usr/bin/env python3
"""Offline checks of the analysis views panel: routes, synthetic Scope, errors."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ds213ctl
import gui
import gui_views


def check(name, ok):
    if not ok:
        raise AssertionError(name)


def post(backend, path, **req):
    return gui_views.ROUTES[path](backend, req)


def test_open_read_close():
    backend = gui.SyntheticBackend()
    check("nothing open", post(backend, "/api/view/read") == {"ok": True, "view": "none"})
    for name in ds213ctl.VIEWS[1:]:
        reply = post(backend, "/api/view/open", view=name, channel="", time_div="")
        check(name + " opens", reply["ok"] and reply["view"] == name and reply["ready"] and reply["values"])
        check(name + " reads", post(backend, "/api/view/read")["view"] == name)
    reply = post(backend, "/api/view/open", view="pulses", channel="D", time_div="1mS")
    check("input and time", reply["input"] == "CH D")
    check("close", post(backend, "/api/view/open", view="none") == {"ok": True, "view": "none"})


def test_errors():
    backend = gui.SyntheticBackend()
    for req in ({}, {"view": "nope"}, {"view": "meter", "channel": "E"}, {"view": "meter", "time_div": "3 weeks"}):
        reply = post(backend, "/api/view/open", **req)
        check(f"refused {req}", reply["ok"] is False and (reply.get("error") or reply.get("msg")))
    check("firmware refusal is explained",
          post(backend, "/api/view/open", view="xy", channel="A")["error"] == gui_views.REFUSED)
    check("nothing opened", post(backend, "/api/view/read")["view"] == "none")


def test_old_firmware():
    class Old:
        def view(self, *args, **kwargs):
            raise ds213ctl.UnsupportedCommand("ERR cmd")
    backend = gui.SyntheticBackend()
    backend.scope = Old()
    for path, req in (("/api/view/read", {}), ("/api/view/open", {"view": "meter"})):
        reply = post(backend, path, **req)
        check("unsupported flagged", reply["ok"] is False and reply["unsupported"] and reply["error"])


def test_fields_cover_the_views():
    check("fields", set(gui_views.FIELDS) == set(gui_views.NAMES) == set(ds213ctl.VIEWS[1:]))
    check("page has the panel", "function viewBuild()" in gui.PAGE and "__TIMES__" not in gui.PAGE)


if __name__ == "__main__":
    test_open_read_close()
    test_errors()
    test_old_firmware()
    test_fields_cover_the_views()
    print("gui views: ok")
