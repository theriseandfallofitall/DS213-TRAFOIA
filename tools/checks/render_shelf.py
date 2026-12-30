#!/usr/bin/env python3
"""Draw the scope's quick menu on the PC with the firmware's own code. No hardware.

Usage: python tools/checks/render_shelf.py [output folder]
Writes shelf-normal.png, shelf-large.png and pages.png at twice the LCD size
(default: DS213-TRAFOIA/build/shelf/, which git ignores). Needs gcc and Pillow.
"""
import ctypes
import os
import sys

from host_build import APP, CC, NO_CC, ROOT, HostLib

HERE = os.path.dirname(os.path.abspath(__file__))
K1, K2, K3 = 0x10, 0x20, 0x40                          # Run, Menu, Ch
LESS, MORE, NEXT, PREV = 0x1000, 0x2000, 0x4000, 0x8000  # dial 1, dial 2
W, H, SHELF_H = 400, 240, 102


class Scope:
    """The firmware's menu, plot and header code on a simulated LCD."""

    def __init__(self, more=(), flags=()):
        self.lib = HostLib(
            "Shelf.c", "Settings.c", "Views.c", "Draw.c", "Layout.c", "Menu.c", "Process.c", "../PUBLIC/Func.c", *more,
            os.path.join(HERE, "shelf_host.c"),
            flags=("-w", "-std=gnu11", "-fcommon", "-funsigned-char", "-D__SYS_H", "-D__BIOS_H", "-I", APP, "-I", os.path.join(APP, "../PUBLIC"),
                   "-I", HERE, "-include", os.path.join(HERE, "shelf_host.h"), *flags))
        self.c = self.lib.c
        self.c.HostMessage.restype = self.c.HostViewText.restype = ctypes.c_char_p
        self.lcd = (ctypes.c_uint16 * (W * H)).in_dll(self.c, "Lcd")
        self.jobs = (ctypes.c_uint32 * 8).in_dll(self.c, "Jobs")
        self.c.HostInit()
        self.c.HostTrace(0)
        self.keys(0, 0)

    def close(self):
        self.lcd = self.jobs = self.c = None
        self.lib.close()

    def keys(self, *acts):
        for act in acts:
            self.c.HostLoop(act)

    def pixels(self):
        return bytes(self.lcd)

    def count(self, name):
        return ctypes.c_uint32.in_dll(self.c, name).value

    def image(self):
        from PIL import Image
        rgb = bytearray()
        for y in reversed(range(H)):                   # LCD row 0 is the bottom one
            for v in self.lcd[y * W:(y + 1) * W]:
                rgb += bytes(((v & 31) * 255 // 31, (v >> 5 & 63) * 255 // 63, (v >> 11) * 255 // 31))
        return Image.frombytes("RGB", (W, H), bytes(rgb))


def sheet(images, path, columns=2):
    from PIL import Image
    rows = -(-len(images) // columns)
    out = Image.new("RGB", (columns * (2 * W + 12) - 12, rows * (2 * H + 12) - 12), (90, 90, 90))
    for i, im in enumerate(images):
        out.paste(im.resize((2 * W, 2 * H), Image.Resampling.NEAREST),
                  (i % columns * (2 * W + 12), i // columns * (2 * H + 12)))
    out.save(path)
    print(path)


def shelf_views(large, theme):
    s = Scope()
    s.c.HostLook(large, theme)
    s.keys(0)
    shots = [s.image()]
    s.keys(K2, 0)
    shots.append(s.image())                            # Wave
    s.keys(*[NEXT] * 3, 0)
    shots.append(s.image())                            # Channel B
    s.keys(*[NEXT] * 3, 0)
    shots.append(s.image())                            # Save buffer
    s.keys(K3)
    shots.append(s.image())                            # its result
    s.keys(NEXT, NEXT, 0)
    shots.append(s.image())                            # View
    s.keys(NEXT, 0)
    shots.append(s.image())                            # Browse
    s.keys(NEXT, K3, NEXT, 0)
    shots.append(s.image())                            # Generator, file
    s.keys(K2, K2, 0)
    shots.append(s.image())                            # closed again
    s.close()
    return shots


def generator_views(large):
    s = Scope()
    s.c.HostLook(large, 2)
    s.keys(K2, 0, K3, 0)
    shots = [s.image()]                                # Output card, on
    s.keys(K3, 0)
    shots.append(s.image())                            # switched off
    s.keys(NEXT, MORE, MORE, 0)
    shots.append(s.image())                            # an extra mode chosen
    s.keys(*[MORE] * 10, NEXT, 0)
    shots.append(s.image())                            # sweep and its values
    s.keys(PREV, K3, 0)
    shots.append(s.image())                            # running
    s.keys(K2, K2, 0, 0)
    shots.append(s.image())                            # the scope screen says so
    s.close()
    return shots


def page_views(large):
    s = Scope()
    s.c.HostLook(large, 2)
    shots = []
    for page, turns in ((1, 0), (2, 1), (3, 0), (5, 2), (5, 7), (6, 5), (8, 1), (7, 0)):
        s.c.HostPage(page)
        s.keys(*[NEXT] * turns, 0)
        shots.append(s.image())
    s.c.HostPage(5)
    s.keys(NEXT, NEXT, K3)
    shots.append(s.image())                            # calibration asks first
    s.keys(K2)
    s.c.HostPage(8)
    s.keys(NEXT, K3)
    shots.append(s.image())                            # so does probe zero
    s.close()
    return shots


def main():
    if not CC:
        sys.exit(NO_CC)
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "DS213-TRAFOIA", "build", "shelf")
    os.makedirs(out, exist_ok=True)
    sheet(shelf_views(0, 2), os.path.join(out, "shelf-normal.png"))
    sheet(shelf_views(1, 0), os.path.join(out, "shelf-large.png"))
    sheet(generator_views(0) + generator_views(1), os.path.join(out, "generator.png"), 3)
    sheet(page_views(0) + page_views(1), os.path.join(out, "pages.png"), 4)


if __name__ == "__main__":
    main()
