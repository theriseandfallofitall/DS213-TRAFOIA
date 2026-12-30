#!/usr/bin/env python3
"""Make files for the DS213's USB disk: a start-up picture or a generator waveform.

    python tools/usb_files/make_usb_files.py logo picture.png            -> LOGO.BMP
    python tools/usb_files/make_usb_files.py wave heartbeat              -> WAVE0.TXT
    python tools/usb_files/make_usb_files.py wave recording.csv -n 3     -> WAVE3.TXT

Copy the result to the root of the scope's disk. "logo" needs Pillow.
"""
import argparse
import csv
import math
from pathlib import Path

LCD = (400, 240)


def _bump(x, centre, width, height):
    return height * math.exp(-((x - centre) / width) ** 2)


# One cycle each, x runs 0..1.
SHAPES = {
    "heartbeat": lambda x: (_bump(x, .2, .03, .15) + _bump(x, .36, .008, -.12) + _bump(x, .4, .012, 1)
                            + _bump(x, .44, .01, -.25) + _bump(x, .65, .05, .3)),
    "stairs": lambda x: min(int(x * 8), 7),
    "ringing": lambda x: math.exp(-6 * x) * math.cos(2 * math.pi * 8 * x),
    "sinc": lambda x: math.sin(20 * math.pi * (x - .5)) / (20 * math.pi * (x - .5)) if x != .5 else 1,
    "harmonics": lambda x: sum(math.sin(2 * math.pi * k * x) / k for k in (1, 3, 5)),
}


def logo(source, target, colours=256):
    from PIL import Image
    im = Image.open(source).convert("RGBA")
    im.thumbnail(LCD)
    flat = Image.new("RGB", im.size, "black")
    flat.paste(im, mask=im.getchannel("A"))
    flat.quantize(colours).save(target, "BMP")          # 8-bit, uncompressed: under 100 KB
    return im.size


def csv_column(path, column):
    """Numbers from one column; header and blank rows are skipped."""
    values = []
    with open(path, newline="", encoding="utf-8-sig") as stream:
        for row in csv.reader(stream):
            try:
                values.append(float(row[column]))
            except (ValueError, IndexError):
                continue
    if not values:
        raise SystemExit(f"no numbers in column {column} of {path}")
    return values


def wave(source, target, column=0):
    if source in SHAPES:
        values, name = [SHAPES[source](i / 100) for i in range(100)], source
    else:
        values, name = csv_column(source, column), "from a CSV file"
    if len(values) > 60000:
        raise SystemExit("the scope reads at most 60000 numbers")
    text = f"# DS213 generator waveform: {name}\n" + "".join(f"{v:.6g}\n" for v in values)
    Path(target).write_text(text, encoding="ascii")
    return len(values)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-o", "--out", default=".", help="folder for the file (default: here)")
    sub = ap.add_subparsers(dest="kind", required=True)
    s = sub.add_parser("logo"); s.add_argument("picture")
    s = sub.add_parser("wave"); s.add_argument("source", help="a CSV file or: " + ", ".join(SHAPES))
    s.add_argument("-n", type=int, default=0, choices=range(10), metavar="0-9", help="file number")
    s.add_argument("-c", "--column", type=int, default=0, help="CSV column, first = 0")
    a = ap.parse_args()
    if a.kind == "logo":
        target = Path(a.out) / "LOGO.BMP"
        print(target, "%dx%d" % logo(a.picture, target))
    else:
        target = Path(a.out) / f"WAVE{a.n}.TXT"
        print(target, wave(a.source, target, a.column), "points")


if __name__ == "__main__":
    main()
