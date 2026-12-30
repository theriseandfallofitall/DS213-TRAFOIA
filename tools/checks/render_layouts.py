#!/usr/bin/env python3
"""Render the scope's main screen on the PC with the firmware's own drawing code.

Draw.c, Menu.c and Layout.c are compiled unchanged against layout_host.c, which stands in
for the LCD and the capture chip. No hardware.

    python tools/checks/render_layouts.py -o .work/layouts        # PNGs + drawing cost
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile

from host_build import CC, NO_CC, ROOT

PROG = os.path.join(ROOT, "DS213-TRAFOIA", "Program")
ITEMS = ("CPA RNA CPB RNB T3S T4S XNP V_T TRG SYN TIM OUT FRQ YNP V_1 V_2 T_0 T_1 T_2 "
         "CAL TM2 TM1 VM2 VM1 RUN BTY").split()
LAYOUTS = ("classic", "bench-meter", "full-sweep", "channel-ledger")
THEMES = ("classic", "sunlight", "blue-amber")
STM = """#ifndef HOST_STM32
#define HOST_STM32
#include <stdint.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32;
typedef int8_t s8; typedef int16_t s16; typedef int32_t s32;
typedef const uint8_t uc8; typedef const uint16_t uc16; typedef const uint32_t uc32;
typedef volatile uint8_t vu8; typedef volatile uint16_t vu16; typedef volatile uint32_t vu32;
enum { DISABLE, ENABLE };
#endif
"""


class Screen:
    """The compiled screen. `old` = folder with another revision's Program/APP to compare with."""

    def __init__(self, old=None):
        self.tmp = tempfile.mkdtemp(prefix="ds213-screen-")
        for name in ("STM32F10x.h", "stm32f10x.h"):
            with open(os.path.join(self.tmp, name), "w") as f:
                f.write(STM)
        for name in ("istr", "scsi", "regs", "conf", "lib", "bot", "mem", "pwr", "desc", "prop"):
            open(os.path.join(self.tmp, f"USB_{name}.h"), "w").close()
        app = old or os.path.join(PROG, "APP")
        with open(os.path.join(PROG, "PUBLIC", "File.c"), "rb") as f:     # settings save and load
            text = f.read()
        start = text.index(b"#define PRM_RSVD_SECT")
        end = text.index(b"return OK;", text.index(b"u8 LoadParam(void)")) + len(b"return OK;\r\n}")
        with open(os.path.join(self.tmp, "params.inc"), "wb") as f:
            f.writelines(x.split(b"//")[0] + b"\n" for x in text.splitlines()
                         if x.startswith((b"#define PARAM_VER", b"#define APP_VER")))
            f.write(text[start:end] + b"\n")
        self.exe = os.path.join(self.tmp, "screen.exe")
        flags = ["-O1", "-w", "-std=gnu11", "-fcommon", "-funsigned-char", "-fno-strict-aliasing",
                 "-DSTM32F10X_HD", "-I", self.tmp, "-I", app, "-I", os.path.join(PROG, "APP"),
                 "-I", os.path.join(PROG, "PUBLIC")] + (["-DBASELINE"] if old else [])
        jobs = [(os.path.join(app, "Draw.c"), []),
                (os.path.join(app, "Menu.c"), ["-DUpdateTag=HostTag"]),
                (os.path.join(PROG, "PUBLIC", "Func.c"), ["-Dasm(x)="]),
                (os.path.join(ROOT, "tools", "checks", "layout_host.c"), [])]
        if not old:
            jobs.append((os.path.join(app, "Layout.c"), []))
        objs = []
        for i, (src, extra) in enumerate(jobs):
            objs.append(os.path.join(self.tmp, f"{i}.o"))
            subprocess.run([CC, *flags, *extra, "-c", src, "-o", objs[-1]], check=True, timeout=60)
        subprocess.run([CC, *objs, *(["-shared-libgcc"] if os.name == "nt" else []), "-o", self.exe], check=True, timeout=60)

    def run(self, commands):
        """Commands are strings such as 'layout 1', 'val CPA 0', 'dump'. Returns the raw output."""
        lines = []
        for c in commands:
            words = c.split()
            args = [str(ITEMS.index(w)) if w in ITEMS else w for w in words[1:]]
            lines.append(" ".join([words[0], *args, "0", "0"][:3]))
        out = os.path.join(self.tmp, "out.bin")
        env = {**os.environ, "PATH": os.path.dirname(CC) + os.pathsep + os.environ.get("PATH", "")}
        subprocess.run([self.exe, out], input="\n".join(lines) + "\n", text=True, check=True,
                       timeout=60, env=env)
        with open(out, "rb") as f:
            return f.read()

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def layout(name):
    return f"layout {LAYOUTS.index(name)}"


# What a user normally sees: A and B on, readings for both, C and D off.
AB = ["val T3S 0", "val T4S 0", "val VM1 2", "val VM2 2", "src TM1 0", "val TM1 3", "src TM2 1",
      "val TM2 3", "val TIM 11", "val RNA 5", "val RNB 5", "yn 0 146", "yn 1 54", "vt 0 146",
      "src V_T 0", "src TRG 0", "src T_0 0"]
ALL = ["yn 0 146", "yn 1 54", "val VM1 1", "val VM2 6", "val TM2 0", "val CPA 4"]
STATES = {
    "ab": AB,
    "all": ALL,
    "ab-large": ["large 1", *AB],
    "a-hidden": [*AB, "val CPA 0", "item VM1 1"],
}


def png(raw, path, scale=2):
    from PIL import Image
    px = struct.unpack("<96000H", raw)
    im = Image.new("RGB", (400, 240))
    im.putdata([((p & 31) << 3 | (p & 31) >> 2, (p >> 5 & 63) << 2 | (p >> 5 & 63) >> 4,
                 (p >> 11) << 3 | p >> 13) for p in px])          # the panel is BGR565
    im.resize((400 * scale, 240 * scale), Image.Resampling.NEAREST).save(path)


def compare(rev):
    """Is the classic screen pixel for pixel the one of git revision rev?"""
    folder = tempfile.mkdtemp(prefix="ds213-old-")
    new = old = None
    try:
        for name in ("Draw.c", "Draw.h", "Menu.c", "Menu.h"):
            blob = subprocess.run(["git", "show", f"{rev}:DS213-TRAFOIA/Program/APP/{name}"], cwd=ROOT,
                                  capture_output=True, check=True, timeout=30).stdout
            with open(os.path.join(folder, name), "wb") as f:
                f.write(blob)
        new, old = Screen(), Screen(folder)
        same = total = 0
        for theme in range(3):
            for large in (0, 1):
                for hide in ("", "T3S", "T4S", "T3S T4S", "CPA", "CPB T3S T4S"):
                    for sig in range(4):
                        for item in range(24):
                            cmds = [f"theme {theme}", f"large {large}", f"signal {sig}",
                                    *(f"val {h} 0" for h in hide.split()), "val XNP 40", "val TM2 5",
                                    f"item {item} {item % 2}", "menu", "wave", "dump"]
                            if item % 5 == 0:       # the other cells only change the menu
                                cmds.insert(-3, "val V_1 99")
                            total += 1
                            same += new.run(cmds) == old.run(cmds)
                            if sig and item > 4:
                                break
        print(f"classic screen against {rev}: {same} of {total} states identical")
        return same == total
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        for s in (new, old):
            if s:
                s.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-o", "--out", default=os.path.join(ROOT, ".work", "layouts"))
    ap.add_argument("--compare", metavar="REV", help="instead: check the classic screen against a git revision")
    a = ap.parse_args()
    if not CC:
        sys.exit(NO_CC)
    if a.compare:
        sys.exit(0 if compare(a.compare) else 1)
    os.makedirs(a.out, exist_ok=True)
    screen = Screen()
    try:
        for name in LAYOUTS:
            for state, setup in STATES.items():
                raw = screen.run([layout(name), *setup, "menu", "wave", "dump"])
                png(raw, os.path.join(a.out, f"{name}-{state}.png"))
            for theme in THEMES[1:]:
                raw = screen.run([layout(name), f"theme {THEMES.index(theme)}", *AB, "menu", "wave", "dump"])
                png(raw, os.path.join(a.out, f"{name}-{theme}.png"))
            cost = screen.run([layout(name), *AB, "menu", "zero", "wave", "cost", "zero", "item CPA 1",
                               "menu", "cost"]).decode().split()
            cpu = min(int(screen.run([layout(name), *AB, "menu", "time 3000"])) for _ in range(5))
            base = cpu if name == "classic" else base
            print(f"{name:15} frame {int(cost[0]):6} pixels {cpu/base:4.2f}x classic CPU   "
                  f"selection flash {int(cost[2]):6} pixels {cost[3]:>5} windows")
    finally:
        screen.close()
    print("PNGs in", a.out)


if __name__ == "__main__":
    main()
