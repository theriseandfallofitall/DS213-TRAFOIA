#!/usr/bin/env python3
"""Make the installer's web folder from the page and the release firmware.

Usage: python tools/web_installer/build_site.py [--hex FILE] [--out FOLDER]
The default folder, tools/web_installer/site/, is ignored by git. Publishes nothing.
"""
import argparse
import base64
import ctypes
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FACTORY = ROOT / "factory-images" / "DS213AppV1.28" / "DS213AppV1.28.hex"     # Miniware's own, unchanged
FACTORY_SHA256 = "9db2215162f9dc39bc4b3fd22e1878e734275a51e34b2ae4a36ecce0e88166b7"
SHOTS = re.findall(r'src="shots/([\w-]+)\.png"', (HERE / "index.html").read_text(encoding="utf-8"))
sys.path.insert(0, str(ROOT / "tools" / "usb_files"))
import make_ai_files  # noqa: E402

PAGE = ("index.html", "style.css", "core.js", "fake.js", "app.js")


def check_hex(data):
    """The DFU writer's own rules. That module expects Windows; the check does not need it."""
    had = hasattr(ctypes, "WinDLL")
    if not had:
        class NoDll:
            def __init__(self, *a, **k):
                pass

            def __getattr__(self, name):
                return type("F", (), {})()
        ctypes.WinDLL = NoDll
    sys.path.insert(0, str(ROOT / "recovery"))
    try:
        from dfu_write_windows import validate_hex
        validate_hex(data)
    finally:
        sys.path.pop(0)
        if not had:
            del ctypes.WinDLL


def firmware(path):
    data = path.read_bytes()
    check_hex(data)
    digest = hashlib.sha256(data).hexdigest()
    sums = path.parent / "SHA256SUMS.txt"
    if sums.is_file():
        for line in sums.read_text(encoding="ascii").splitlines():
            want, _, name = line.partition("  ")
            if name == path.name and want != digest:
                raise SystemExit(f"{path.name} does not match {sums.name}: not building")
    image, upper = {}, 0
    for line in data.decode("ascii").split():
        record = bytes.fromhex(line[1:])
        if record[3] in (2, 4):
            upper = int.from_bytes(record[4:6], "big") << (4 if record[3] == 2 else 16)
        elif record[3] == 0:
            at = upper + (record[1] << 8 | record[2])
            image.update((at + i, b) for i, b in enumerate(record[4:-1]))
    flat = bytes(image.get(a, 0xFF) for a in range(min(image), max(image) + 1))
    found = re.search(rb"DS213-TRAFOIA [0-9][0-9.]*", flat)
    return {"name": path.name, "sha256": digest,
            "revision": found.group().decode() if found else "not named in the file",
            "backupMenu": b"Back up to USB disk" in flat,
            "base64": base64.b64encode(data).decode("ascii")}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hex", type=Path, default=ROOT / "release" / "DS213_scope.hex")
    ap.add_argument("--out", type=Path, default=HERE / "site")
    a = ap.parse_args(argv)
    info = firmware(a.hex)
    a.out.mkdir(parents=True, exist_ok=True)
    for name in PAGE:
        shutil.copyfile(HERE / name, a.out / name)
    shutil.copyfile(ROOT / "LICENSE", a.out / "LICENSE.txt")
    (a.out / "firmware.js").write_text(f"window.DS213_FIRMWARE = {json.dumps(info)};\n", encoding="ascii",
                                       newline="\n")
    factory = FACTORY.read_bytes()
    check_hex(factory)
    if hashlib.sha256(factory).hexdigest() != FACTORY_SHA256:
        raise SystemExit(f"{FACTORY.name} is not the file it should be: not building")
    info2 = {"name": FACTORY.name, "sha256": FACTORY_SHA256, "base64": base64.b64encode(factory).decode("ascii")}
    (a.out / "factory.js").write_text(f"window.DS213_FACTORY = {json.dumps(info2)};\n", encoding="ascii", newline="\n")
    ai = [{"name": name, "base64": base64.b64encode(data).decode("ascii")}
          for name, data in make_ai_files.build().items()]
    (a.out / "aifiles.js").write_text(f"window.DS213_AI = {json.dumps(ai)};\n", encoding="ascii", newline="\n")
    (a.out / "shots").mkdir(exist_ok=True)
    for name in SHOTS:
        shutil.copyfile(ROOT / "docs" / "screenshots" / f"{name}.png", a.out / "shots" / f"{name}.png")
    print(f"{a.out}: {info['name']} ({info['revision']}, back-up menu: {info['backupMenu']}), "
          f"SHA-256 {info['sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
