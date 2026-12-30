/* project: main-screen layouts.

   The classic screen keeps its own code in Draw.c and Menu.c. The other layouts
   are a table of cell positions plus one waveform painter that maps the 360 x 200
   samples of Track[] onto any plot size. Track[], cursors and trigger positions
   always stay in sample units. y = 0 is the bottom row of the LCD. */
#include "Layout.h"
#include "Control.h"

extern uc16 FONT_8x11[];
extern uc8  TAG_IMG[][7];

u8 Layout;
static u8 gDirty;

#define PLOT_H_MAX  226                  /* tallest plot below, rounded up to even */
#define BAR_H       3                    /* overview bar: record, view window, trigger */

typedef struct { LayoutRect plot; u16 msgX; u8 barY; LayoutBox cell[ITEM_END]; } layout_def;

/* two rows holding everything but the four readings, in dial order */
#define HEADER_ROWS \
    [RUN] = {  0,228,33,12,1}, [BTY] = { 34,228,33,12,1}, [CPA] = { 69,228,49,12,1},\
    [RNA] = {119,228,33,12,1}, [CPB] = {155,228,49,12,1}, [RNB] = {205,228,33,12,1},\
    [T3S] = {241,228,41,12,1}, [T4S] = {284,228,41,12,1}, [XNP] = {328,228,33,12,1},\
    [V_T] = {363,228,33,12,1},                                                      \
    [TRG] = {  0,216,33,12,1}, [SYN] = { 35,216,41,12,1}, [TIM] = { 77,216,41,12,1},\
    [OUT] = {122,216,49,12,1}, [FRQ] = {172,216,49,12,1}, [YNP] = {224,216,25,12,1},\
    [V_1] = {249,216,25,12,1}, [V_2] = {274,216,25,12,1}, [T_0] = {299,216,25,12,1},\
    [T_1] = {324,216,25,12,1}, [T_2] = {349,216,25,12,1}, [CAL] = {375,216,25,12,1},

static const layout_def LAYOUTS[LAYOUT_N - 1] = {
  { {0, 73, 399, 212}, 202, 213, {                                    /* Bench meter */
    HEADER_ROWS
    [VM1] = {  0, 24,198,48,3}, [VM2] = {202, 24,198,48,3},
    [TM1] = {  0,  0,198,24,2}, [TM2] = {202,  0,198,24,2} } },
  { {0, 12, 399, 212}, 300, 213, {                                    /* Full sweep */
    HEADER_ROWS
    [VM1] = {  0,  0,97,12,1}, [VM2] = {100,  0,97,12,1},
    [TM1] = {200,  0,97,12,1}, [TM2] = {300,  0,97,12,1} } },
  { {0, 0, 261, 224}, 266, 225, {                                     /* Channel ledger */
    [RUN] = {  0,228,33,12,1}, [BTY] = { 35,228,33,12,1}, [XNP] = { 74,228,33,12,1},
    [V_T] = {109,228,33,12,1}, [TRG] = {144,228,33,12,1}, [SYN] = {183,228,41,12,1},
    [TIM] = {226,228,41,12,1}, [OUT] = {300,228,49,12,1}, [FRQ] = {351,228,49,12,1},
    [CPA] = {266,212,49,12,1}, [RNA] = {320,212,33,12,1},
    [CPB] = {266,199,49,12,1}, [RNB] = {320,199,33,12,1},
    [T3S] = {266,186,41,12,1}, [T4S] = {312,186,41,12,1},
    [YNP] = {266, 13,25,12,1}, [V_1] = {299, 13,25,12,1}, [V_2] = {332, 13,25,12,1},
    [T_0] = {365, 13,25,12,1},
    [T_1] = {266,  0,25,12,1}, [T_2] = {299,  0,25,12,1}, [CAL] = {332,  0,25,12,1},
    /* the four readings change places: LayoutCell() lists them channel by channel */
    [VM1] = {266,141,134,36,2}, [VM2] = {266,103,134,36,2},
    [TM1] = {266, 65,134,36,2}, [TM2] = {266, 27,134,36,2} } },
};
#define LAY  (&LAYOUTS[Layout - 1])

void LayoutSet(u8 n) { Layout = n < LAYOUT_N ? n : LAY_CLASSIC; }

const char *LayoutName(u8 n)
{
  static const char *names[LAYOUT_N] = {"Classic", "Bench meter", "Full sweep", "Channel ledger"};
  return names[n < LAYOUT_N ? n : 0];
}

LayoutRect LayoutPlot(void)
{
  LayoutRect r = {MIN_X, MIN_Y, MAX_X, MAX_Y};
  return Layout ? LAY->plot : r;
}

/* Channel of a reading; 4 = none (battery, cursor time), 5 = its channel is hidden. */
static u8 MeterChannel(u16 item)
{
  if(MenuCellHidden(item)) return 5;
  if(item >= VM2) return Menu[item].Val == B_V ? 4 : Menu[item].Src & 1;
  return Menu[item].Val == D_T ? 4 : Menu[item].Src & 3;
}
static u8 MeterRank(u16 item)
{
  u8 rank = 0, key = (u8)(MeterChannel(item) * 4 + (VM1 - item));
  for(u16 i = TM2; i <= VM1; i++) if(MeterChannel(i) * 4 + (VM1 - i) < key) rank++;
  return rank;
}
LayoutBox LayoutCell(u16 item)
{
  LayoutBox b = LAY->cell[item];
  if(Layout == LAY_LEDGER && item >= TM2 && item <= VM1) b.y = LAY->cell[VM1 - MeterRank(item)].y;
  return b;
}
u16 LayoutX(u16 item)
{
  if(Layout) return LayoutCell(item).x;
  return item <= FRQ ? MenuTopX(item) : Menu[item].X0;
}
u16 LayoutY(u16 item) { return Layout ? LayoutCell(item).y : Menu[item].Y0; }

/* Row by row from the top, left to right. The classic screen keeps the factory's round:
   along the top, down the right side, back along the bottom. */
u16 LayoutNext(u16 item, u8 forward)
{
  const s32 all = 240*400;
  u16 best = item;
  s32 least = all;
  if(!Layout){
    do item = forward ? (item >= VM1 ? 0 : item+1) : (item > 0 ? item-1 : VM1);
    while(MenuCellHidden(item));
    return item;
  }
  LayoutBox b = LayoutCell(item);
  s32 here = (239 - b.y)*400 + b.x;
  for(u16 i = 0; i <= VM1; i++){
    if(i == item || MenuCellHidden(i)) continue;
    b = LayoutCell(i);
    s32 way = (239 - b.y)*400 + b.x - here;
    if(!forward) way = -way;
    if(way < 0) way += all;
    if(way < least) least = way, best = i;
  }
  return best;
}

u8 LayoutPrefix(u16 item)
{
  if(Layout) return (item == CPA || item == CPB) && LAY->cell[item].w >= 49;
  return !TextSize && (!Menu[T3S].Val || !Menu[T4S].Val) && item <= RNB;
}

/*******************************************************************************
  Repainting
*******************************************************************************/
static void Fill(u16 x, u16 y, u16 w, u16 h, u16 color)
{
  LCD_WrBlock(x, y, x + w - 1, y + h - 1);
  for(u32 n = (u32)w * h; n; n--) WrPxl(color);
}
void LayoutDirty(void) { gDirty = 1; }

/* The message row is y = 0 because Snapshot() reads the LCD from the bottom up and
   writes its progress there once those rows are read. */
void MsgPosi(void)
{
  if(Layout) gDirty = 1;
  RowPosi(Layout ? LAY->msgX : Menu[TM2].X0, 0);
}

/* was/now: bits 5-6 = layout, bits 0-4 = text size and hidden channels. was = 255 at start-up. */
void LayoutBegin(u8 was, u8 now)
{
  static u8 order;
  u8 redraw = 0;
  if((was >> 5) != Layout || (Layout && (was != now || gDirty))){
    Hw.pClrScrn(BLK);
    for(u8 i = 0; i < ITEM_END; i++) Menu[i].Flg |= FLSH;
    if(was == now) Litimg();                       /* else UpdtMainMenu() draws it */
  } else if(gDirty){
    Fill(0, 0, 400, 12, Palette[BLANK]);
    redraw = 1;
  }
  gDirty = 0;
  if(Layout == LAY_LEDGER){                        /* readings moved to another slot */
    u8 o = 0;
    for(u8 i = TM2; i <= VM1; i++) o = (u8)(o << 2 | MeterRank(i));
    if(o != order) order = o, redraw = 1;
  }
  if(redraw) for(u8 i = TM2; i <= VM1; i++) Menu[i].Flg |= FLSH;
}

/*******************************************************************************
  Text boxes: glyphs enlarged 1-3x, always filled to the full box so that nothing
  has to be wiped first
*******************************************************************************/
static struct { u16 left, fg, bg; u8 scale, pad; } gBox;

static void BoxOpen(u16 x, u8 y, u16 w, u8 h, u8 scale, u8 color, u8 mode)
{
  gBox.fg = Palette[mode ? BLANK : color], gBox.bg = Palette[mode ? color : BLANK];
  gBox.left = w, gBox.scale = scale, gBox.pad = (u8)((h - 12*scale) / 2);
  LCD_WrBlock(x, y, x + w - 1, y + h - 1);
}
static void BoxColumn(u16 bits)
{
  u8 s = gBox.scale, i;
  if(!gBox.left) return;
  gBox.left--;
  for(i = gBox.pad; i; i--) WrPxl(gBox.bg);
  for(u16 mask = 0x800; mask; mask >>= 1){
    u16 c = (bits & mask) ? gBox.fg : gBox.bg;
    for(i = s; i; i--) WrPxl(c);
  }
  for(i = gBox.pad; i; i--) WrPxl(gBox.bg);
}
static void BoxStr(const u8 *s)
{
  for(; *s; s++)
    for(u8 col = 0; col < (*s == '!' ? 4 : 8); col++){
      u16 bits = (*s <= 0x21) ? 0 : FONT_8x11[(*s - 0x22)*8 + col];
      if(TextSize) bits = TallGlyph(bits);
      for(u8 i = gBox.scale; i; i--) BoxColumn(bits);
    }
}
static void BoxClose(void) { while(gBox.left) BoxColumn(0); }

/*******************************************************************************
  Readings. A large cell has its label above the value, or left of it when the
  cell is only as tall as the value. The label carries the inverse video and the
  selection flash; the value stays plain.
*******************************************************************************/
#define LABEL_W  61                      /* "A Vp-p:" and a gap */
static u8 gMeterBig;

static void MeterOpen(u16 item, u8 color, u8 mode, const char *prefix, const u8 *str)
{
  LayoutBox b = LayoutCell(item);
  u8 vh = (u8)(12 * b.scale), above = b.h > vh;
  u8 lw = (u8)(1 + 8 * (strlen(prefix) + strlen((const char *)str)));
  BoxOpen(b.x, above ? b.y + vh : b.y, lw, above ? b.h - vh : vh, 1, color, mode);
  BoxColumn(0);
  BoxStr((const u8 *)prefix);
  BoxStr(str);
  BoxClose();
  u16 rest = (above ? b.w : LABEL_W) - lw;
  if(rest) Fill(b.x + lw, above ? b.y + vh : b.y, rest, above ? b.h - vh : vh, Palette[BLANK]);
  BoxOpen(b.x + (above ? 0 : LABEL_W), b.y, b.w - (above ? 0 : LABEL_W), vh, b.scale, color, CHAR);
  BoxColumn(0);
}
void MeterLabel(u16 item, u8 color, u8 mode, u8 *str)
{
  char prefix[3] = {(char)('A' + color), ' ', 0};
  gMeterBig = Layout && LayoutCell(item).scale > 1;
  if(!gMeterBig){ PrintStr(color, mode, str); return; }
  if(color > TRCK4) prefix[0] = 0;                 /* battery or cursor time: no channel */
  MeterOpen(item, color, mode, prefix, str);
}
void MeterStr(u8 color, u8 mode, u8 *str)
{
  if(gMeterBig) BoxStr(str);
  else AddStr(color, mode, str);
}
void MeterEnd(void) { if(gMeterBig) BoxClose(); }

u8 MeterHidden(u16 item, u8 mode)
{
  if(!Layout) return 0;
  LayoutBox b = LayoutCell(item);
  if(b.scale == 1) return 0;
  if(item == Item){                                /* under the dial: keep the cell visible */
    MeterOpen(item, Menu[item].Src, mode, "", (const u8 *)"hidden");
    BoxClose();
  } else Fill(b.x, b.y, b.w, b.h, Palette[BLANK]);
  return 1;
}

/*******************************************************************************
  Overview bar: the 4096-sample record, the part on screen, the trigger point
*******************************************************************************/
void LayoutBar(void)
{
  u16 y = LAY->barY;
  u16 view = Menu[XNP].Val*30*400/4096, trig = Menu[T_0].Val*30*400/4096;
  Fill(0, y, 400, BAR_H, Palette[BLANK]);
  Fill(0, y + 1, 400, 1, Palette[XATTR]);
  Fill(view, y, view + 36 > 400 ? 400 - view : 36, BAR_H, WHT);
  if(trig < 3) trig = 3;
  Fill(trig - 3, y, 7, BAR_H, Palette[BLANK]);     /* a gap, for a trigger as white as the window */
  Fill(trig - 1, y, 3, BAR_H, Palette[Menu[V_T].Src]);
}

/*******************************************************************************
  Waveform
*******************************************************************************/
/* Vertical span the classic painter gives sample cur after prev; 0 = nothing to draw. */
static u8 Span(u32 prev, u32 cur, u32 *lo, u32 *hi)
{
  u32 a = cur, b = cur;
  if(cur == 0xFF) return 0;
  if(cur > 0 && cur < Y_SIZE){
    if(prev < 1)                a = 1;
    else if(prev > Y_SIZE-1)    b = Y_SIZE-1;
    else if(prev < cur)         a = prev;
    else                        b = prev;
  } else {
    if(prev < 1 || prev > Y_SIZE-1) return 0;
    a = b = prev;                                  /* leaves the screen here */
  }
  if(a < *lo) *lo = a;
  if(b > *hi) *hi = b;
  return 1;
}

static void LayoutWave(void)
{
  u16 buf[2][PLOT_H_MAX];
  u8  ym[Y_SIZE+1];
  LayoutRect r = LAY->plot;
  u32 xl = r.x1 - r.x0, yl = r.y1 - r.y0;          /* last column and row */
#define XM(v)  (((v)*xl + X_SIZE/2) / X_SIZE)
  s32 t0 = ((s32)Menu[T_0].Val - (s32)Menu[XNP].Val)*30;
  s32 x0 = (t0 >= 0 && t0 <= X_SIZE) ? (s32)XM((u32)t0) : -9;
  s32 x1 = XM(Menu[T_1].Val), x2 = XM(Menu[T_2].Val);
  u32 src = Menu[V_T].Src;
  u16 VtC = Palette[src], CsC = Palette[CURSR], GrC = Palette[GRIDC], BgC = Palette[BLANK];
  u32 fill = BgC | (u32)BgC << 16, edge = GrC | (u32)BgC << 16;
  u32 major = 0, minor = 0, last = 0;

  for(u32 i = 0; i <= Y_SIZE; i++) ym[i] = (u8)((i*yl + Y_SIZE/2) / Y_SIZE);
  /* the two voltage cursors and the trigger level: row, colour, dashed line shown */
  u8  lv[3] = {ym[Menu[V_1].Val], ym[Menu[V_2].Val], ym[Vt[src] <= Y_SIZE ? Vt[src] : Y_SIZE]};
  u16 lc[3] = {CsC, CsC, VtC};
  u8  ln[3] = {Menu[V_1].Flg & INVR, Menu[V_2].Flg & INVR, Menu[V_T].Flg & INVR};
  u8  marks = YnHide[src] ? 2 : 3;
  /* the trigger point and the two time cursors */
  s32 tx[3] = {x0, x1, x2};
  u16 tc[3] = {VtC, CsC, CsC};
  u8  tl[3] = {Menu[T_0].Flg & INVR, Menu[T_1].Flg & INVR, Menu[T_2].Flg & INVR};

  FpsCnt++;
  LCD_WrBlock(r.x0, r.y0, r.x1, r.y1);
  for(u32 c = 0; c <= xl; c++){
    if((c & 63) == 0) PollDisplayReads();
    u16* p = buf[c & 1];
    u32* p32 = (u32*)p;
    u32 side = c < xl-c ? c : xl-c;                /* distance to the nearer edge */
    u32 word = side ? fill : edge;
    for(u32 i = 0; i <= yl/2; i++) p32[i] = word;
    p[0] = p[yl] = GrC;
    if(c == XM(major)){ major += 30; for(u32 y = 5;  y < Y_SIZE; y += 5)  p[ym[y]] = GrC; }
    if(c == XM(minor)){ minor += 6;  for(u32 y = 25; y < Y_SIZE; y += 25) p[ym[y]] = GrC; }

    u32 s = (c*X_SIZE + xl/2) / xl;                /* sample shown in this column */
    if(side){
      for(u32 n = 0; n < 4; n++){
        if(YnHide[n]) continue;
        u32 lo = 0xFF, hi = 0;
        u8 any = 0;
        if(s == last) any = Span(Track[s*4+n], Track[s*4+n], &lo, &hi);
        else for(u32 k = last+1; k <= s; k++) any |= Span(Track[k*4-4+n], Track[k*4+n], &lo, &hi);
        if(!any) continue;
        lo = ym[lo], hi = ym[hi];
        if(lo == hi) lo--, hi++;                   /* a level line is three rows, as in classic */
        if(lo < 1) lo = 1;
        if(hi > yl-1) hi = yl-1;
        u16 TrkC = Palette[n];
        if(hi-lo > 5) TrkC &= 0xBDF7;
        for(u32 y = lo; y <= hi; y++) p[y] |= TrkC;
      }
    }
    last = s;

    if(c >= 1 && c <= 11){                         /* channel tags, on top of the traces */
      for(u32 n = 0; n < 4; n++){
        if(YnHide[n] || (Item == YNP && Menu[YNP].Src == n && !Flashing)) continue;
        u32 at = ym[Yn[n] <= Y_SIZE ? Yn[n] : Y_SIZE], col = c-1;
        for(u32 y = 0; y < 9; y++){
          if(at+y < 5 || at+y-4 >= yl) continue;
          if(col < 7) p[at+y-4] = ((TAG_IMG[n][col] >> y) & 1) ? BgC : Palette[n];
          else if(y >= col-6 && y < 15-col) p[at+y-4] = Palette[n];
        }
      }
    }
    for(u32 i = 0; i < marks; i++){
      if(side <= 2){                               /* arrow heads on both edges */
        for(s32 y = (s32)(lv[i]+side)-2; y <= (s32)(lv[i]+2-side); y++)
          if(y >= 0 && y <= (s32)yl) p[y] = lc[i];
      } else if(ln[i] && c%3 == 0) p[lv[i]] |= lc[i];
    }
    for(u32 i = 3; i-- > 0;){                      /* the trigger point is drawn last */
      s32 d = (s32)c - tx[i];
      if(d < -2 || d > 2) continue;
      if(d < 0) d = -d;
      if(d == 0 && tl[i]) for(u32 y = 1; y <= yl; y += 3) p[y] |= tc[i];
      for(s32 k = 0; k <= 2-d; k++) p[k] = p[yl-k] = tc[i];
    }
    Hw.pLCD_DmaWait();
    Hw.pLCD_DmaSend((u32)p, yl + 1);
  }
  Hw.pLCD_DmaWait();
}

void DisplayWaveForm(void)
{
  if(Layout && !PlotFloor) LayoutWave();          /* the quick shelf uses the classic plot */
  else ClassicWaveForm();
}
