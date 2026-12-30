"""Render menu studies with the DS213 ROM glyphs. Requires Pillow."""
import math
import re
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent
APP = OUT.parents[2] / "DS213-TRAFOIA/Program/APP"
source = re.sub(r"//[^\n]*", "", (APP / "Draw.c").read_text(encoding="gbk"))
table = source.split("FONT_8x11[]", 1)[1].split("};", 1)[0]
font = [int(n, 16) for n in re.findall(r"0x[\da-fA-F]+", table)]


def rgb(code):
    r, g, b = bytes.fromhex(code)
    return r & 248 | r >> 5, g & 252 | g >> 6, b & 248 | b >> 5


black, white, panel, grid, muted, aqua, peach, blue, amber, mint, lilac, yellow = map(
    rgb, "000000 ffffff 14212a 344754 a7bbc6 6ce9da ffb464 56b4e9 ffb000 98d5bc bdadc9 ffef00".split())
pages = ["Channels", "Math", "Generator", "Tools", "Device", "Probe", "Help", "Close"]
names = ["Trace drawer", "Tile index", "Setting tabs", "Quick shelf"]


def label(im, x, y, s, color=white, scale=1):
    assert x >= 0 and x + len(s)*8*scale <= im.width
    assert y >= 0 and y + 12*scale <= im.height
    draw = ImageDraw.Draw(im)
    for ch in s:
        if ch != " ":
            for col in range(8):
                bits = font[(ord(ch)-34)*8 + col]
                for row in range(12):
                    if bits & (1 << row):
                        u, v = x+col*scale, y+row*scale
                        draw.rectangle((u,v,u+scale-1,v+scale-1), fill=color)
        x += 8*scale


def box(im, x, y, w, h, color):
    ImageDraw.Draw(im).rectangle((x,y,x+w-1,y+h-1), fill=color)


def trace(im, height, a, b):
    draw = ImageDraw.Draw(im)
    for x in range(0,400,25):
        for y in range(22,height,4):
            draw.point((x,y), grid)
    for y in range(32,height,25):
        for x in range(0,400,4):
            draw.point((x,y), grid)
    for x in range(399):
        def sample(i):
            return round(22+(height-24)*(.32-.18*math.sin(i*2*math.pi/150)))
        draw.line((x,sample(x),x+1,sample(x+1)), fill=a)
        def pulse(i):
            return round(22+(height-24)*(.68 if i%75<30 else .84))
        draw.line((x,pulse(x),x+1,pulse(x+1)), fill=b)
    label(im,6,4,"RUN",mint)
    label(im,50,4,"A 0.5V",a)
    label(im,112,4,"B 0.5V",b)


def footer(im, text):
    box(im,0,216,400,24,panel)
    label(im,8,222,text)


def drawer(im, gen):
    trace(im,216,aqua,peach)
    box(im,214,0,186,216,panel)
    box(im,214,0,2,216,aqua)
    label(im,226,8,"Generator" if gen else "Settings",aqua,2)
    if gen:
        for i,(key,val) in enumerate(fields):
            y = 43+i*55
            label(im,228,y,key,muted)
            if i == 0:
                box(im,224,y+16,167,24,aqua)
            label(im,232,y+21,val,black if i==0 else white)
    else:
        for i,s in enumerate(pages):
            y = 39+21*i
            if i==0:
                box(im,222,y-3,170,19,aqua)
            label(im,230,y,s,black if i==0 else white)
    footer(im,"Dial 2: field   Dial 1: edit   Menu: back" if gen else
           "Dial 2: choose   Ch: open   Menu: close")


# One-colour tile pictograms, each inside a 25 x 23 cell.
def icon(im,x,y,i,color):
    d = ImageDraw.Draw(im)
    def stroke(points):
        d.line([(x+a,y+b) for a,b in points], fill=color,width=2)
    if i==0:
        stroke([(0,7),(5,7),(8,1),(13,13),(16,7),(24,7)])
        stroke([(0,20),(6,20),(6,15),(16,15),(16,20),(24,20)])
    elif i==1:
        stroke([(1,7),(14,7)]); stroke([(7,1),(7,14)]); stroke([(11,18),(24,18)])
    elif i==2:
        stroke([(0,17),(4,17),(4,3),(14,3),(14,17),(24,17)])
    elif i==3:
        stroke([(2,20),(14,8),(13,3),(17,0),(17,5),(22,6),(24,2),(24,8),(19,12),(15,11),(5,22),(2,20)])
    elif i==4:
        for a,b in [(3,5),(12,13),(21,7)]:
            stroke([(a,1),(a,21)]); box(im,x+a-2,y+b,6,4,color)
    elif i==5:
        stroke([(1,21),(8,14),(7,12),(17,2),(21,6),(11,16),(8,14)])
        stroke([(19,4),(23,0)])
    elif i==6:
        label(im,x+3,y,"?",color,1)
    else:
        stroke([(8,2),(2,2),(2,21),(8,21)])
        stroke([(7,11),(23,11),(17,5)]); stroke([(23,11),(17,17)])


fields = [("Wave","User file"),("File","WAVE0.TXT"),("Frequency","1 kHz")]


def tiles(im,gen):
    label(im,8,5,"Generator" if gen else "Settings",yellow,2)
    if gen:
        box(im,8,40,384,84,yellow)
        icon(im,20,52,2,black)
        label(im,56,55,"Wave",black)
        label(im,56,80,"User file",black,2)
        for i,(k,v) in enumerate(fields[1:]):
            x=8+i*194
            box(im,x,130,190,76,panel)
            label(im,x+12,142,k,muted)
            label(im,x+12,168,v)
    else:
        for i,s in enumerate(pages):
            x,y=8+(i%4)*97,40+(i//4)*86
            c=black if i==0 else white
            box(im,x,y,92,80,yellow if i==0 else panel)
            icon(im,x+34,y+12,i,c)
            label(im,x+(92-len(s)*8)//2,y+52,s,c)
    footer(im,"Dial 2: field   Dial 1: edit   Menu: back" if gen else
           "Dial 2: choose tile   Ch: open   Menu: close")


def tabs(im,gen):
    for i,(x,s) in enumerate(zip([4,82,128,176,230,300,360],
                                 ["Channels","Math","Gen","Tools","Device","Probe","Help"])):
        active=i==(2 if gen else 0)
        label(im,x,9,s,amber if active else muted)
        if active:
            box(im,x,25,len(s)*8,3,amber)
    label(im,10,41,"Signal generator" if gen else "Channels",blue,2)
    entries=fields if gen else [(f"Channel {ch}",v) for ch,v in zip("ABCD",["Visible","Visible","Hidden","Hidden"])]
    for i,(k,v) in enumerate(entries):
        y=82+i*31
        box(im,8,y+22,382,1,grid)
        label(im,12,y+4,k)
        if i==0:
            box(im,220,y,168,21,blue)
        label(im,230,y+4,v,black if i==0 else white)
    footer(im,"Ch: tab  Dial 2: row  Dial 1: edit  Menu: close")


def shelf(im,gen):
    trace(im,115,aqua,peach)
    label(im,298,4,"200us/div",muted)
    box(im,0,115,400,2,peach)
    label(im,8,125,"Generator" if gen else "Quick settings",peach,2)
    entries=fields if gen else [("Wave","User file"),("Channel A","Visible"),("Browse","All menus")]
    for i,(k,v) in enumerate(entries):
        x=6+i*131
        box(im,x,159,126,49,peach if i==0 else panel)
        label(im,x+7,165,k,black if i==0 else muted)
        label(im,x+7,185,v,black if i==0 else white)
    footer(im,"Dial 2: field   Dial 1: edit   Menu: back" if gen else
           "Dial 2: pick  Dial 1: edit  Ch: open  Menu: close")


def main():
    overview=Image.new("RGB",(1600,4*544),black)
    for i,render in enumerate([drawer,tiles,tabs,shelf]):
        pair=Image.new("RGB",(800,240),black)
        for j in range(2):
            screen=Image.new("RGB",(400,240),black)
            render(screen,bool(j))
            pair.paste(screen,(400*j,0))
        pair.save(OUT/f"option-{i+1}.png")
        y=i*544
        label(overview,16,y+16,f"{i+1}  {names[i]}  /  Entry",white,2)
        label(overview,816,y+16,"Signal generator",muted,2)
        overview.paste(pair.resize((1600,480),Image.Resampling.NEAREST),(0,y+64))
    overview.save(OUT/"overview.png")


if __name__=="__main__":
    main()
