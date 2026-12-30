"""Draw eight DS213 start-up pictures at LCD resolution. Requires Pillow."""

import math
import struct
from pathlib import Path

from PIL import Image, ImageDraw


OUT = Path(__file__).resolve().parent
LCD = (400, 240)
NAME = "DS213 TRAFOIA"


def panel_color(value):
    """Pick the RGB888 preview of a colour the panel can display in RGB565."""
    r, g, b = bytes.fromhex(value)
    return r & 248 | r >> 5, g & 252 | g >> 6, b & 248 | b >> 5


def palette(values):
    return [panel_color(value) for value in values.split()]


# Original cut-paper letter outlines on a 10 by 14 grid. A second contour
# cuts a counter out of the ink mask, so the paper beneath can be any colour.
OUTLINES = {
    "D": [[(0,0),(7,0),(10,3),(10,11),(7,14),(0,14)],
          [(3,3),(6,3),(7,4),(7,10),(6,11),(3,11)]],
    "S": [[(2,0),(10,0),(10,3),(4,3),(3,4),(3,5),(8,6),(10,8),(10,12),
            (8,14),(0,14),(0,11),(6,11),(7,10),(7,9),(2,8),(0,6),(0,2)]],
    "2": [[(2,0),(8,0),(10,2),(10,6),(8,8),(3,11),(10,11),(10,14),(0,14),
            (0,10),(2,8),(7,5),(7,3),(3,3),(3,4),(0,4),(0,2)]],
    "1": [[(0,3),(4,0),(7,0),(7,11),(10,11),(10,14),(0,14),(0,11),(4,11),(4,4),(0,6)]],
    "3": [[(0,0),(8,0),(10,2),(10,6),(8,7),(10,8),(10,12),(8,14),(0,14),
           (0,11),(6,11),(7,10),(7,9),(6,8),(2,8),(2,6),(6,6),(7,5),(7,4),(6,3),(0,3)]],
    "T": [[(0,0),(10,0),(10,3),(6.5,3),(6.5,14),(3.5,14),(3.5,3),(0,3)]],
    "R": [[(0,0),(8,0),(10,2),(10,7),(8,9),(11,14),(7,14),(4,9),(3,9),(3,14),(0,14)],
          [(3,3),(6,3),(7,4),(7,5),(6,6),(3,6)]],
    "A": [[(0,14),(0,5),(3,0),(7,0),(10,5),(10,14),(7,14),(7,10),(3,10),(3,14)],
          [(3,7),(3,5),(4.5,3),(5.5,3),(7,5),(7,7)]],
    "F": [[(0,0),(10,0),(10,3),(3,3),(3,6),(8,6),(8,9),(3,9),(3,14),(0,14)]],
    "O": [[(3,0),(7,0),(10,3),(10,11),(7,14),(3,14),(0,11),(0,3)],
          [(3,4),(4,3),(6,3),(7,4),(7,10),(6,11),(4,11),(3,10)]],
    "I": [[(0,0),(3,0),(3,14),(0,14)]],
}


def headline(im, box, words, color, lean=0):
    """Fit the ink bounds to the supplied box without resampling the strokes."""
    left, top, right, bottom = box
    assert 0 <= left < right < im.width and 0 <= top < bottom < im.height
    widths = {"I": 3, " ": 4, "R": 11}
    units = sum(widths.get(c, 10) for c in words) + 2 * (len(words) - 1)
    mask = Image.new("1", (right - left + 1, bottom - top + 1))
    pen = ImageDraw.Draw(mask)
    scale_x = (right - left - lean) / units
    origin = 0
    for ch in words:
        for index, contour in enumerate(OUTLINES.get(ch, [])):
            points = [(round((origin + x) * scale_x + lean * (1 - y / 14)),
                       round(y * (bottom - top) / 14)) for x, y in contour]
            pen.polygon(points, fill=int(index == 0))
        origin += widths.get(ch, 10) + 2
    im.paste(color, (left, top, right + 1, bottom + 1), mask)


# Original five-column pixel alphabet. Rows are stored as five-bit numbers.
PIXELS = {
    "A": (14,17,17,31,17,17,17), "B": (30,17,17,30,17,17,30),
    "C": (15,16,16,16,16,16,15), "D": (30,17,17,17,17,17,30),
    "E": (31,16,16,30,16,16,31), "F": (31,16,16,30,16,16,16),
    "G": (15,16,16,23,17,17,15), "H": (17,17,17,31,17,17,17),
    "I": (31,4,4,4,4,4,31),      "J": (7,2,2,2,2,18,12),
    "K": (17,18,20,24,20,18,17), "L": (16,16,16,16,16,16,31),
    "M": (17,27,21,21,17,17,17), "N": (17,25,25,21,19,19,17),
    "O": (14,17,17,17,17,17,14), "P": (30,17,17,30,16,16,16),
    "Q": (14,17,17,17,21,18,13), "R": (30,17,17,30,20,18,17),
    "S": (15,16,16,14,1,1,30),   "T": (31,4,4,4,4,4,4),
    "U": (17,17,17,17,17,17,14), "V": (17,17,17,17,17,10,4),
    "W": (17,17,17,21,21,27,17), "X": (17,17,10,4,10,17,17),
    "Y": (17,17,10,4,4,4,4),      "Z": (31,1,2,4,8,16,31),
    "1": (4,12,4,4,4,4,14),       "2": (14,17,1,2,4,8,31),
    "3": (30,1,1,14,1,1,30),      "4": (2,6,10,18,31,2,2),
    "5": (31,16,16,30,1,1,30),    "6": (14,16,16,30,17,17,14),
    "7": (31,1,2,4,8,8,8),        "8": (14,17,17,14,17,17,14),
    " ": (0,) * 7,
}


def label(im, x, y, words, color, size=2, centered=False):
    width = (len(words) * 6 - 1) * size
    if centered:
        x -= width // 2
    assert x >= 0 and x + width <= im.width and y >= 0 and y + 7 * size <= im.height
    pen = ImageDraw.Draw(im)
    for ch in words:
        for row, bits in enumerate(PIXELS[ch]):
            for col in range(5):
                if bits & (16 >> col):
                    u, v = x + col * size, y + row * size
                    pen.rectangle((u, v, u + size - 1, v + size - 1), fill=color)
        x += 6 * size


def press():
    red, ink, paper = palette("e34830 14141c fff8e2")
    im = Image.new("RGB", LCD, red)
    d = ImageDraw.Draw(im)
    d.rectangle((20, 18, 379, 21), fill=ink)
    headline(im, (20, 32, 379, 123), "DS213", ink, lean=18)
    headline(im, (20, 137, 379, 202), "TRAFOIA", paper, lean=14)
    d.rectangle((20, 216, 379, 221), fill=ink)
    return im


def wire_script():
    navy, gold, copper, white = palette("131729 ffd76a bc8251 fff4cc")
    im = Image.new("RGB", LCD, navy)
    d = ImageDraw.Draw(im)
    label(im, 200, 50, "DS213", white, 4, centered=True)
    # A single wire enters and leaves each hand-lettered character at y=48.
    # Short retraced strokes allow crossbars without breaking the wire.
    letters = {
        "T": [(0,48),(12,48),(20,0),(4,0),(35,0),(20,0),(12,48),(39,48)],
        "R": [(0,48),(8,48),(17,0),(32,0),(37,5),(34,18),(28,23),(13,23),
              (23,23),(34,48),(39,48)],
        "A": [(0,48),(21,0),(28,0),(32,48),(30,29),(9,29),(30,29),(32,48),(39,48)],
        "F": [(0,48),(7,48),(16,0),(38,0),(16,0),(12,22),(29,22),(12,22),(7,48),(39,48)],
        "O": [(0,48),(10,48),(5,42),(11,7),(18,0),(32,0),(38,7),(32,41),(26,48),(10,48),(39,48)],
        "I": [(0,48),(12,48),(20,0),(12,48),(24,48)],
    }
    x, y = 51, 105
    path = [(20, y+48), (31, y+48), (37, y+36), (43, y+59), (49, y+48)]
    for ch in "TRAFOIA":
        path.extend((x + a, y + b) for a, b in letters[ch])
        x += letters[ch][-1][0] + 5
    path.extend([(345,y+48),(351,y+36),(358,y+59),(364,y+48),(379,y+48)])
    d.line(path, fill=gold, width=4)
    for x in (18,381):
        d.ellipse((x-4,149,x+4,157), fill=navy, outline=white, width=2)
    for x in range(56, 345, 8):
        d.point((x, 181), fill=copper)
    return im


def drawing():
    blue, edge, construction, ice, yellow = palette("13365b 77b3ce 386483 e0f7ff ffdb81")
    im = Image.new("RGB", LCD, blue)
    d = ImageDraw.Draw(im)
    d.rectangle((14,14,385,225), outline=edge)
    for x in range(26, 380, 12):
        for y in range(25, 169, 12):
            d.point((x,y), fill=construction)

    # Oblique view: the bezel, glass and button caps share a projection.
    def project(x, y, depth=0):
        return round(94+x+.52*y), round(136-.18*x-.72*y+depth)

    def face(x, y, w, h, depth=0, color=ice):
        pts = [project(x+a, y+b, depth) for a,b in [(0,0),(w,0),(w,h),(0,h)]]
        d.polygon(pts, fill=blue)
        d.line(pts + pts[:1], fill=color, width=2)

    face(0,0,167,90,12,edge)
    face(0,0,167,90)
    for x,y in [(0,0),(167,0),(167,90)]:
        d.line([project(x,y), project(x,y,12)], fill=ice, width=2)
    face(12,12,123,64,color=edge)
    face(16,16,115,56,color=ice)
    for y in (19,36,53,70):
        face(145,y,11,7,color=yellow)
    for a,b in [((86,137),(73,140)),((305,42),(319,39))]:
        d.line([a,b], fill=edge)
    d.line((53,143,110,133), fill=construction)
    d.line((280,46,332,36), fill=construction)
    for x,y in [(52,143),(333,36)]:
        d.line((x-4,y-4,x+4,y+4),fill=edge)
        d.line((x-4,y+4,x+4,y-4),fill=edge)
    d.line((14,167,385,167), fill=edge)
    headline(im,(26,180,283,211),NAME,ice)
    d.line((297,167,297,225),fill=edge)
    label(im,310,181,"CASE",yellow)
    label(im,310,201,"VIEW",ice)
    return im


def phosphor():
    black, rim, glass, grid, green, light = palette("020804 316143 092518 1d4830 7ce782 c2ffc0")
    im = Image.new("RGB", LCD, black)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((21,16,378,223), radius=43, outline=rim, width=2)
    d.rounded_rectangle((28,23,371,216), radius=37, fill=glass)
    for x in range(80, 321, 24):
        d.line((x,45,x,146), fill=grid)
    for y in range(48,145,24):
        d.line((61,y,338,y), fill=grid)
    # A stationary two-frequency beam figure. Three solid inks suggest a
    # phosphor trace without blurring fine strokes or the name.
    points = []
    for i in range(721):
        t = math.tau * i / 720
        points.append((round(200+95*math.sin(t)),round(96+41*math.sin(2*t+.42))))
    d.line(points, fill=rim, width=5)
    d.line(points, fill=green, width=2)
    d.line(points[441:520], fill=light, width=2)
    label(im,200,165,NAME,light,3,centered=True)
    return im


def phosphor_strip():
    """Green glass as the bootloader's own picture: 256 x 64, 16 colours, on its black screen."""
    black, rim, glass, grid, green, light = palette("000000 316143 092518 1d4830 7ce782 c2ffc0")
    im = Image.new("RGB", (256, 64), black)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0,0,255,63), radius=18, outline=rim, width=1)
    d.rounded_rectangle((3,3,252,60), radius=15, fill=glass)
    for x in range(22, 83, 12):
        d.line((x,10,x,53), fill=grid)
    for y in range(14, 51, 12):
        d.line((15,y,88,y), fill=grid)
    points = []
    for i in range(721):
        t = math.tau * i / 720
        points.append((round(52+28*math.sin(t)),round(32+16*math.sin(2*t+.42))))
    d.line(points, fill=green, width=2)
    d.line(points[441:520], fill=light, width=2)
    label(im,172,18,"DS213",light,2,centered=True)
    label(im,172,38,"TRAFOIA",light,2,centered=True)
    return im


def save_strip(path):
    """The exact layout the bootloader reads: 118 byte header, then 64 rows of 128 bytes."""
    im = phosphor_strip()
    inks = [c for _, c in sorted(im.getcolors(), reverse=True)]
    rows = [[inks.index(im.getpixel((x, y))) for x in range(256)] for y in range(63, -1, -1)]
    colours = b"".join(bytes((b, g, r, 0)) for r, g, b in inks + [(0, 0, 0)] * (16 - len(inks)))
    head = struct.pack("<2sIIIIiiHHIIiiII", b"BM", 8310, 0, 118, 40, 256, 64, 1, 4, 0, 8192, 0, 0, 16, 0)
    path.write_bytes(head + colours + bytes(r[x] << 4 | r[x+1] for r in rows for x in range(0, 256, 2)))


def rising_edge():
    paper, indigo, ink = palette("f7f3de 233d9a 151d39")
    im = Image.new("RGB", LCD, paper)
    d = ImageDraw.Draw(im)
    d.ellipse((157,48,242,133), fill=indigo)
    d.polygon([(150,102),(189,102),(204,72),(249,72),
               (249,80),(210,80),(195,110),(150,110)], fill=paper)
    headline(im,(89,157,310,181),NAME,ink)
    return im


def night_shift():
    dark, wall, blue, violet, wood, light, mint, amber = palette(
        "181933 343259 626596 989cc6 c17d61 f8dca7 79f7cb f4b367")
    im = Image.new("RGB", LCD, dark)
    d = ImageDraw.Draw(im)
    # All scene geometry snaps to a four-pixel lattice, including cable bends.
    def box(x,y,w,h,color):
        d.rectangle((4*x,4*y,4*(x+w)-1,4*(y+h)-1), fill=color)

    def tiles(points, color):
        d.polygon([(4*x,4*y) for x,y in points], fill=color)

    label(im,200,22,NAME,light,4,centered=True)
    box(0,18,100,31,wall)
    box(0,48,100,2,amber)
    box(0,50,100,5,wood)
    box(0,54,100,1,dark)
    # Lamp, including its stepped shade and the pool of light on the wall.
    tiles([(17,32),(21,32),(34,47),(9,47)],blue)
    for x,y,w,h in [(6,46,12,2),(11,38,2,8),(10,32,2,7),(9,26,2,7),
                    (10,24,2,3),(12,22,7,2),(18,24,2,3)]:
        box(x,y,w,h,violet)
    for x,y,w in [(17,26,4),(16,27,6),(15,28,8),(14,29,10)]:
        box(x,y,w,1,amber)
    box(14,30,10,1,light)
    # Handheld scope in a dark shell, resting on two short feet.
    box(37,24,34,1,dark)
    box(36,25,36,20,dark)
    box(37,26,34,18,blue)
    box(38,25,32,1,violet)
    box(39,28,23,13,dark)
    for x,y in enumerate([35,35,35,34,33,32,31,32,33,34,35,36,37,38,37,36,35,35,35]):
        box(41+x,y,1,1,mint)
    for y in (28,32,36):
        box(65,y,3,2,light)
    for x in (39,65):
        box(x,45,4,3,dark)
    # A lead curls down to the probe lying on the bench.
    for x,y,w,h in [(72,37,3,2),(74,38,2,5),(75,42,2,3),(76,44,2,2),
                    (78,46,7,1),(85,44,2,2),(85,42,2,2),(81,41,4,1)]:
        box(x,y,w,h,dark)
    box(77,40,5,2,amber)
    box(74,40,3,1,light)
    return im


def field_card():
    ink, white, paper, yellow = palette("182e38 fffff7 e7ead7 f5ce56")
    im = Image.new("RGB", LCD, ink)
    d = ImageDraw.Draw(im)
    d.rectangle((12,12,387,227), fill=paper)
    label(im,25,24,"CHANNEL GUIDE",ink)
    headline(im,(25,51,374,85),NAME,ink)
    d.rectangle((25,99,374,101),fill=ink)
    d.line((200,112,200,166),fill=ink)
    for x, pair, kind in [(26,"AB","ANALOG"),(217,"CD","DIGITAL")]:
        label(im,x,112,kind,ink)
        for col, ch in enumerate(pair):
            u = x + col * 42
            d.rectangle((u,135,u+33,164),fill=ink)
            label(im,u+17,143,ch,white,2,centered=True)
    d.rectangle((12,179,387,227),fill=yellow)
    label(im,25,196,"HOLD RUN",ink)
    d.line([(142,203),(171,203),(164,196)],fill=ink,width=2)
    d.line((171,203,164,210),fill=ink,width=2)
    label(im,217,196,"AUTO SET",ink)
    return im


def kite():
    sky, ink, red, lemon, pink, paper = palette("a5e4e2 22213e f05242 ffd651 ee8fab fff7db")
    im = Image.new("RGB", LCD, sky)
    d = ImageDraw.Draw(im)
    # The wind pulls the kite line through two loose arcs below the title.
    points = []
    for i in range(276):
        x = 31+i
        u = i/275
        y = round(199 - 68*u**3 + 14*math.sin(math.tau*u*1.5))
        points.append((x,y))
    d.line(points,fill=ink,width=2)
    for i in (112,167,213):
        x,y = points[i]
        d.polygon([(x-7,y-7),(x,y),(x-7,y+4)], fill=red)
        d.polygon([(x,y),(x+5,y-5),(x+7,y+6)], fill=red)
    top, right, base, left, hub = (300,21),(365,59),(314,144),(254,79),(303,73)
    for a,b,col in [(top,right,lemon),(right,base,red),(base,left,pink),(left,top,paper)]:
        d.polygon([a,b,hub], fill=col)
    d.line([top,right,base,left,top],fill=ink,width=3)
    d.line([top,hub,base],fill=ink,width=2)
    d.line([left,hub,right],fill=ink,width=2)
    headline(im,(29,65,192,99),"DS213",ink)
    headline(im,(29,111,232,153),"TRAFOIA",ink)
    return im


OPTIONS = [
    ("Vermilion press", press),
    ("Wire script", wire_script),
    ("Case study", drawing),
    ("Green glass", phosphor),
    ("Rising edge", rising_edge),
    ("Night shift", night_shift),
    ("Field card", field_card),
    ("Signal kite", kite),
]


def main():
    backing, caption = palette("24272a f4f1e4")
    overview = Image.new("RGB",(1648,2192),backing)
    for index, (name, render) in enumerate(OPTIONS):
        im = render()
        im.save(OUT / f"option-{index+1}.png")
        x = 16 + 816 * (index % 2)
        y = 16 + 544 * (index // 2)
        overview.paste(im.resize((800,480),Image.Resampling.NEAREST),(x,y))
        label(overview,x,y+497,f"{index+1}  {name.upper()}",caption,3)
    overview.save(OUT / "overview.png")
    phosphor_strip().save(OUT / "boot-strip.png")
    save_strip(OUT.parents[2] / "release" / "BOOT.BMP")


if __name__ == "__main__":
    main()
