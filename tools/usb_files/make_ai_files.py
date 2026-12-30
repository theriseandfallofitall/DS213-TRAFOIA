#!/usr/bin/env python3
"""The two files that let an AI assistant work the scope, kept on the scope's own USB disk.

DS213AI.MD   the ds213-control skill, with how to set it up from this disk
DS213PC.ZIP  the PC tools and guides that it uses

Usage: python tools/usb_files/make_ai_files.py FOLDER     (the scope's disk, or any folder)
flash_usb.py and the installer page put them there after an install. Standard library only.
"""
import argparse
import io
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUIDE, TOOLS = "DS213AI.MD", "DS213PC.ZIP"
SITE = "https://github.com/theriseandfallofitall/DS213-TRAFOIA"
SKILL = ".claude/skills/ds213-control/SKILL.md"
TOP = "DS213-PC/"
SETUP = f"""
## Set up from the scope's disk

This file and `{TOOLS}` were put on the scope's USB disk by its installer. Everything below works from the unpacked zip:

1. Copy `{TOOLS}` to the PC and unpack it. Work in its `DS213-PC` folder, not on the scope's disk: the tools lock that disk.
2. It needs Python 3.10 or newer. `python DS213-TRAFOIA/host/ds213ctl.py ping` must answer `PONG`.
   Pictures and the browser scope need `pip install pillow`. The tools run on Windows and Linux, not on macOS.
3. Without MCP tools, use that command line for everything (`--help` lists the commands). For the `scope_*` tools:
   `pip install "mcp[cli]" pillow`, then add `DS213-TRAFOIA/host/mcp_factory.py` as an MCP server.
   Claude Code started in the folder uses its `.mcp.json`, which needs only `uv`.
4. To keep it as a skill, copy this file to `.claude/skills/ds213-control/SKILL.md` in your own project or home folder.

Newest version: {SITE}
"""
MCP = b"""{
  "mcpServers": {
    "ds213_factory": {
      "command": "uv",
      "args": ["run", "--with", "mcp[cli]", "--with", "pillow", "python", "DS213-TRAFOIA/host/mcp_factory.py"]
    }
  }
}
"""
REPLACE = (
    ("| Install firmware | the `ds213-flash` skill |",
     "| Install firmware | the user does it: https://theriseandfallofitall.github.io/DS213-TRAFOIA/ |"),
    ("| Full backup to the PC (Windows) | `python DS213-TRAFOIA/host/flash_usb.py --backup-only`, about 12 minutes |",
     "| Full backup | `python DS213-TRAFOIA/host/ds213ctl.py disk-backup` writes BACKUP.BIN on the scope's disk; copy it to the PC |"),
    ("They stay in the git-ignored\n`recovery/device-backup/`. Never publish,", "Never publish,"),
    ("Every command and limit: `CLAUDE.md` (Control channel), ", "Every command and limit: "),
)


def guide():
    text = (ROOT / SKILL).read_text(encoding="utf-8")
    for old, new in REPLACE:
        if text.count(old) != 1:
            raise SystemExit(f"{SKILL} changed: {GUIDE} needs a look at {old[:40]!r}")
        text = text.replace(old, new)
    head, title, rest = text.partition("# Drive the DS213 scope\n")
    return (head + title + SETUP + rest).encode("utf-8")


def tool_files():
    host = ROOT / "DS213-TRAFOIA" / "host"
    names = [p for p in host.glob("*.py")
             if not p.name.startswith("test_") and p.name not in ("flash_usb.py", "selftest.py")]
    names += [host / "99-ds213.rules", ROOT / "tools/usb_files/make_usb_files.py", ROOT / "LICENSE",
              ROOT / "docs/using-the-scope.md", ROOT / "docs/pc-tools.md", ROOT / "docs/research/hardware-limits.md"]
    return sorted((p.relative_to(ROOT).as_posix(), p.read_bytes().replace(b"\r\n", b"\n")) for p in names)


def build():
    """{name on the disk: bytes}"""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in tool_files() + [(".mcp.json", MCP)]:
            entry = zipfile.ZipInfo(TOP + name, (2020, 1, 1, 0, 0, 0))
            entry.compress_type, entry.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(entry, data)
    return {GUIDE: guide().replace(b"\r\n", b"\n"), TOOLS: out.getvalue()}


def put(folder):
    """Write both files. Returns their names."""
    files = build()
    for name, data in files.items():
        path = Path(folder) / name
        if path.is_file() and path.read_bytes() == data:
            continue
        with open(path, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    return list(files)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    folder = ap.parse_args(argv).folder
    if not folder.is_dir():
        raise SystemExit(f"{folder} is not a folder")
    print("wrote", " and ".join(put(folder)), "to", folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
