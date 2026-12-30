"""Render offline DS213 display studies. Run from any working directory."""
from pathlib import Path
import math
import re

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent
SOURCE = OUT.parents[2] / "DS213-TRAFOIA/Program/APP/Draw.c"
source = re.sub(r"//[^\n]*", "", SOURCE.read_text(encoding="gbk"))
font = [int(s, 16) for s in re.findall(
    r"0x[\da-fA-F]+", source.split("FONT_8x11[]", 1)[1].split("};", 1)[0])]
NAMES = ["Sunlight", "Blue and amber", "Bench meter", "Full sweep", "Channel ledger"]


def rgb(hexcode):
    """Replicate bits from a 5:6:5 LCD pixel into PNG colour components."""
    r, g, b = bytes.fromhex(hexcode)
    return (r & 248 | r >> 5, g & 252 | g >> 6, b & 248 | b >> 5)


BLACK = rgb("000000")
WHITE = rgb("ffffff")


def label(im, x, y, string, ink, paper=None, scale=1):
    """Row zero in the PNG is the last bit sent to the bottom-origin LCD."""
    pen = ImageDraw.Draw(im)
    for char in string:
        width = 4 if char == "!" else 8
        assert x >= 0 and x + width * scale <= im.width and 0 <= y <= im.height-12*scale
        if paper is not None:
            pen.rectangle((x, y, x+width*scale-1, y+12*scale-1), fill=paper)
        for col in range(width):
            bits = font[(ord(char)-34)*8+col] if char > "!" else 0
            for row in range(12):
                if bits & (1 << row):
                    u, v = x+col*scale, y+row*scale
                    pen.rectangle((u, v, u+scale-1, v+scale-1), fill=ink)
        x += width*scale


# Selected display state: A and B on, DC coupled at 0.5 V/div.
# 12 horizontal divisions at 200 us/div. A period = 5 div, B = 2.5 div.
channels = [
    [144+round(40*math.sin(2*math.pi*i/150)) for i in range(361)],
    [54+(20 if i % 75 < 30 else -20) for i in range(361)],
]


def plot(im, box, colors, grid, stock=False):
    left, top, right, bottom = box
    pen = ImageDraw.Draw(im)
    pen.rectangle(box, outline=grid)
    width, height = right-left, bottom-top
    for div in range(13):
        x = left+round(div*width/12)
        for j in range(1, 40):
            pen.point((x, bottom-round(j*height/40)), grid)
    for div in range(1, 8):
        y = bottom-round(div*height/8)
        for j in range(1, 60):
            pen.point((left+round(j*width/60), y), grid)
    for samples, color in zip(channels, colors):
        previous = bottom-round(samples[0]*height/200)
        for i in range(1, width):
            y = bottom-round(samples[round(i*360/width)]*height/200)
            end = max(y, previous) + int(stock and y == previous)
            pen.line((left+i, min(previous, y), left+i, end), fill=color)
            previous = y


def stock_view(im, a, b, attr, out, status, grid):
    pen = ImageDraw.Draw(im)
    plot(im, (11, 25, 371, 225), (a, b), grid, True)

    def cell(x, y, s, color, inverse=False):
        label(im, x+1, y, s, BLACK if inverse else color, color if inverse else BLACK)
        if inverse:
            pen.line((x, y, x, y+11), fill=color)

    for x, s, c in [(1,"!RUN!",status),(37,"A  DC ",a),(94,"B  DC ",b),
                    (151,"Xpos",attr),(187,"Vtrg",a),(223,"! \\ !",a),
                    (278,"!AUTO!",attr),(349,'Sin"""',out)]:
        cell(x, 0, s, c, True)
    for x, s, c in [(1,"{;;}",status),(37,"A 0.5V",a),(94,"B 0.5V",b),
                    (278,"200uS",attr),(349," 1KHz ",out)]:
        cell(x, 12, s, c)
    pattern = (32,64,128,64,32,16,8,16)
    for col in range(127):
        for bit in range(12):
            if col < 2 or col >= 125 or pattern[col%8] >> bit & 1:
                pen.point((151+col,23-bit), attr)
    pen.rectangle((153,13,163,22), outline=WHITE)
    pen.line((157,13,157,23), fill=a, width=2)
    pen.rectangle((155,12,160,13), fill=a)
    for j,(s,c,inv) in enumerate([("!Yp!",a,1),("!V1!",WHITE,0),("!V2!",WHITE,0),
                                  ("!T0!",a,1),("!T1!",WHITE,0),("!T2!",WHITE,0),("CAL",a,1)]):
        # CAL reaches the physical right edge: omit the firmware's leading pad.
        if s == "CAL":
            label(im,376,168,s,BLACK,c)
        else:
            label(im,376,72+j*16,s,BLACK if inv else c,c if inv else BLACK)
    for x,s,c in [(0,"Vp-p:1.60V",a),(100,"Vp-p:800mV",b),
                  (200,"Frqn:1.00KHz",a),(300,"Frqn:2.00KHz",b)]:
        cell(x,228,s,c)
    for baseline, c, mask in [(144,a,[0,62,104,200,104,62,0]),
                              (54,b,[0,254,146,146,146,108,0])]:
        for x in range(11):
            for bit in range(9):
                on = not (mask[x] >> bit & 1) if x<7 else x-6 <= bit < 15-x
                if on:
                    pen.point((x,229-baseline-bit),c)
    for x,c in [(101,WHITE),(131,WHITE),(191,a)]:
        for y,step in [(25,1),(225,-1)]:
            pen.line((x-1,y,x+1,y), fill=c)
            pen.point((x,y+step),c)


def render(index):
    im = Image.new("RGB",(400,240),BLACK)
    pen = ImageDraw.Draw(im)
    if index < 2:
        palette = (["ffffff","ffef00","dddddd","98ff80","ffffff","909090"],
                   ["56b4e9","ffb000","bdadc9","d4cbad","98d5bc","526070"])[index]
        stock_view(im,*map(rgb,palette))
        return im
    a,b,grid,muted = map(rgb,["6ce9da","ffb464","344754","a7bbc6"])
    if index == 3:
        plot(im,(0,0,399,225),(a,b),grid)
        label(im,4,228,"RUN",WHITE)
        label(im,52,228,"A 0.5V",a)
        label(im,124,228,"B 0.5V",b)
        label(im,234,228,"200us/div",WHITE)
        label(im,342,228,"Menu",muted)
        return im
    label(im,6,2,"RUN",BLACK,a)
    label(im,48,2,"AUTO",WHITE)
    label(im,160,2,"200us/div",muted)
    label(im,310,2,"Menu: setup",muted)
    if index == 2:
        plot(im,(0,20,399,150),(a,b),grid)
        for x,c,ch,value in [(6,a,"A","1.60 V"),(208,b,"B","800 mV")]:
            label(im,x,160,ch,BLACK,c)
            label(im,x+16,160,"Peak-peak",muted)
            label(im,x,178,value,c,scale=3)
            label(im,x,222,"DC   0.5V/div",WHITE)
        pen.line((199,156,199,237), fill=grid)
    else:
        plot(im,(0,20,261,239),(a,b),grid)
        for y,c,ch,peak,freq in [(24,a,"A","1.60 V","1.00 kHz"),(134,b,"B","800 mV","2.00 kHz")]:
            label(im,270,y," "+ch+" ",BLACK,c)
            label(im,302,y,"DC  0.5V/div",muted)
            label(im,270,y+18,"Peak-peak",muted)
            label(im,270,y+32,peak,c,scale=2)
            label(im,270,y+64,"Frequency",muted)
            label(im,270,y+80,freq,WHITE)
        pen.line((270,127,396,127), fill=grid)
    return im


if __name__ == "__main__":
    sheet = Image.new("RGB",(1648,1616),rgb("18242d"))
    for i,name in enumerate(NAMES):
        screen = render(i)
        screen.save(OUT / f"option-{i+1}.png")
        x,y = 16+816*(i%2), 14+536*(i//2)
        label(sheet,x,y,f"{i+1}  {name}",WHITE,scale=2)
        sheet.paste(screen.resize((800,480),Image.Resampling.NEAREST),(x,y+32))
    sheet.save(OUT / "overview.png")

