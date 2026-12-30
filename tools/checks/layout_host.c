/* PC stand-in for the DS213 screen. Linked with the firmware's own Draw.c, Menu.c and
   Layout.c by render_layouts.py. Reads one command per line on stdin; see main(). */
#include <stdint.h>
#include <stdlib.h>
#include "Sys.h"
#include "UserFiles.h"
#include "Probe.h"
#include <time.h>
#ifndef BASELINE
#include "Layout.h"
#include "gen_stub.h"
#endif

HwDrvDef Hw;
static u16 lcd[240][400];
static u8 touched[240][400], tagging, noPixels;
static u32 wx1, wy1, wx2, wy2, wx, wy;
static unsigned long pixels, windows;

/* ---- LCD: a window is filled column by column, bottom row first, and wraps ---- */
static u32 block(u32 x1, u32 y1, u32 x2, u32 y2)
{
  windows++;
  if(x1 > x2 || y1 > y2 || x2 > 399 || y2 > 239){ fprintf(stderr, "bad window %u,%u-%u,%u\n", x1, y1, x2, y2); exit(3); }
  wx = wx1 = x1; wy = wy1 = y1; wx2 = x2; wy2 = y2;
  return 0;
}
void WrPxl(u16 c)
{
  pixels++;
  lcd[wy][wx] = c;
  if(!tagging) touched[wy][wx] = 1;
  if(++wy > wy2){ wy = wy1; if(++wx > wx2) wx = wx1; }
}
void LCD_WrBlock(u16 a, u16 b, u16 c, u16 d) { block(a, b, c, d); }
void PxlPosi(u16 x, u16 y) { block(x, y, 399, 239); }
static u32 clear(u32 c) { block(0, 0, 399, 239); for(u32 i = 0; i < 96000; i++) WrPxl((u16)c); return 0; }
static u32 dmaWait(void) { return 0; }
/* The firmware passes a stack address in 32 bits; give it back the upper half. */
static u32 dmaSend(u32 a, u32 n)
{
  uintptr_t here = (uintptr_t)&here;
  u16 *p = (u16 *)((here & ~(uintptr_t)0xFFFFFFFF) | a);
  if(noPixels) return 0;
  while(n--) WrPxl(*p++);
  return 0;
}

/* ---- the rest of the firmware, as far as the screen needs it ---- */
u8 Flashing, PwrDownEn, TextSize, ChannelHiddenMask, SlowBackTim, UserWaveState, Trigg, ScrnF;
u16 Vsum = 3900*8, RmsA = 28, RmsB = 14, MaxA = 170, MinA = 122, MaxB = 74, MinB = 34, FpsCnt, MeasT[4][6];
vu16 PD_Cnt;
static vu16 pwm;
void CtrlUpdate(u8 i) { (void)i; }
u8 FPGA_ByteRd(u8 d, u8 c) { (void)c; return d ? 54 : 146; }
void PollDisplayReads(void) {}
void Delay_mS(vu32 n) { (void)n; }
#ifdef BASELINE
u8 SaveParam(void) { return 0; }
#else
/* SaveParam() and LoadParam() as they stand in File.c, with a buffer for the flash sector */
u32 SectorSize = 512, SectorAmnt = 16000;
u8 FileBuf[4096], LastChanSource[4], UserWaveNo, ProbeEnabled[2], ProbeNoise[2][10];
uc8 F_NAME[4][12];
s16 ProbeOffset[2][10];
static u8 flash[512];
void FlashWrite(u8 *p, u32 a) { (void)a; memcpy(flash, p, 512); }
void FlashRead(u8 *p, u32 a, u16 n) { (void)a; memcpy(p, flash, n); }
u16 SeekMaxFileNum(u8 *n) { (void)n; return 0; }
#include "params.inc"
static void oldVersion(int v)    /* turn the saved image into one written by app schema v */
{
  u16 *p = (u16 *)flash;
  u8 sum = 0;
  p[1 + 2*ITEM_END + 42 + 4 + 4] = v << 8;
  if(v < 5) p[1 + 2*ITEM_END + 42 + 4 + 4 + 48] = 0x5A02;       /* not a layout there yet */
  flash[511] = 0;
  for(int i = 0; i < 511; i++) sum += flash[i];
  flash[511] = -sum;
}
#endif
u8 SaveTrack(u16 n) { return (u8)(n * 0); }
u8 LoadTrack(u16 n) { return (u8)(n * 0); }
u8 SaveBuf(u16 n) { return (u8)(n * 0); }
u8 SaveCsv(u16 n) { return (u8)(n * 0); }
void HostTag(void)              /* Menu.c is compiled with UpdateTag renamed to this */
{
  extern void UpdateTag(void);
  tagging = 1; UpdateTag(); tagging = 0;
}

static void signal(int kind)
{
  for(int x = 0; x <= X_SIZE; x++){
    int t = x % 150, sq = x % 75 < 30;
    int s = t < 75 ? t : 150 - t;                               /* 0..75..0 */
    Track[x*4+0] = kind == 1 ? (x == 180 ? 190 : 20)             /* one-sample spike */
                 : kind == 2 ? (x % 60 < 20 ? 0 : x % 60 < 40 ? 100 : 200)
                 : kind == 3 ? 0xFF : (u8)(122 + s*s*(225-2*s)*48/421875);
    Track[x*4+1] = kind == 3 ? (x < 100 ? 60 : 0xFF) : sq ? 74 : 34;
    Track[x*4+2] = x % 40 < 20 ? 62 : 50;
    Track[x*4+3] = x % 24 < 12 ? 37 : 25;
  }
}
static void visibility(void)     /* as syncVisibility() in Settings.c */
{
  static const u8 item[] = {CPA, CPB, T3S, T4S};
  for(int i = 0; i < 4; i++) YnHide[i] = !Menu[item[i]].Val;
}
static void dump(void)
{
  for(int y = 239; y >= 0; y--) fwrite(lcd[y], 2, 400, stdout);
  fflush(stdout);
}

int main(int argc, char **argv)
{
  char cmd[16];
  int a, b;
  (void)argc;
  FILE *out = freopen(argv[1], "wb", stdout);
  if(!out) return 2;
  Hw.MaxLcdCol = 399, Hw.MaxLcdRow = 239;
  Hw.pLCD_W_Block = block, Hw.pClrScrn = clear;
  Hw.pLCD_DmaWait = dmaWait, Hw.pLCD_DmaSend = dmaSend;
  Hw.pPwm_Bkl = Hw.pBuz_Vol = &pwm;
  for(int i = 0; i < 4; i++) MeasT[i][PTWH] = i ? 30 : 75, MeasT[i][PTWL] = i ? 45 : 75;
  signal(0);
  while(scanf("%15s %d %d", cmd, &a, &b) == 3){
    if(!strcmp(cmd, "val")) Menu[a].Val = b, Menu[a].Flg |= UPDT, visibility();
    else if(!strcmp(cmd, "src")) Menu[a].Src = b, Menu[a].Flg |= UPDT;
    else if(!strcmp(cmd, "yn")) Yn[a] = b;
    else if(!strcmp(cmd, "vt")) Vt[a] = b;
    else if(!strcmp(cmd, "meas")) MeasT[a][PTWH] = MeasT[a][PTWL] = b;
    else if(!strcmp(cmd, "item")) Item = a, Flashing = b;
    else if(!strcmp(cmd, "large")) TextSize = a;
    else if(!strcmp(cmd, "theme")) { ThemeApply(a); for(int i = 0; i < ITEM_END; i++) Menu[i].Flg |= FLSH; Litimg(); }
    else if(!strcmp(cmd, "signal")) signal(a);
    else if(!strcmp(cmd, "noise")) for(int i = 0; i < 96000; i++) lcd[i/400][i%400] = 0xF81F;
    else if(!strcmp(cmd, "clear")) { clear(BLK); for(int i = 0; i < ITEM_END; i++) Menu[i].Flg |= UPDT; }
    else if(!strcmp(cmd, "menu")) UpdtMainMenu();
    else if(!strcmp(cmd, "wave")) DisplayWaveForm();
    else if(!strcmp(cmd, "zero")) pixels = windows = 0;
    else if(!strcmp(cmd, "cost")) printf("%lu %lu\n", pixels, windows), fflush(stdout);
    else if(!strcmp(cmd, "dump")) dump();
    else if(!strcmp(cmd, "time")){       /* CPU time of a frames, pixel transfer (DMA) left out */
      clock_t t = clock();
      noPixels = 1;
      for(int i = 0; i < a; i++) DisplayWaveForm();
      noPixels = 0;
      printf("%ld\n", (long)(clock() - t)), fflush(stdout); }
    else if(!strcmp(cmd, "cell")){       /* pixels one cell writes: 96000 bytes */
      memset(touched, 0, sizeof touched);
      for(int i = 0; i < ITEM_END; i++) Menu[i].Flg &= ~(UPDT | FLSH);
      Menu[a].Flg |= FLSH;
      UpdtMainMenu();
      for(int y = 239; y >= 0; y--) fwrite(touched[y], 1, 400, stdout);
    }
#ifndef BASELINE
    else if(!strcmp(cmd, "layout")) LayoutSet(a);
    else if(!strcmp(cmd, "save")) SaveParam();
    else if(!strcmp(cmd, "oldver")) oldVersion(a);
    else if(!strcmp(cmd, "load")) { a = LoadParam();
      printf("%d %d %d %d\n", a, Layout, Theme, UserWaveNo), fflush(stdout); }
    else if(!strcmp(cmd, "wavefile")) UserWaveNo = a;
    else if(!strcmp(cmd, "message")) { MsgPosi(); AddStr(TXT2C, CHAR, (u8 *)" Saveing Err ");
      if(b) PrintClk(372, 0, 0); if(!Layout) Menu[TM2].Flg |= UPDT; }
    else if(!strcmp(cmd, "status")) {    /* SettingsStatus() */
      RowPosi(0, 0); PrintStr(TXT2C, CHAR, (u8 *)"WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW");
      for(int i = TM2; i <= VM1; i++) Menu[i].Flg |= UPDT;
      LayoutDirty(); }
    else if(!strcmp(cmd, "plot")) { LayoutRect r = LayoutPlot(); fwrite(&r, 2, 4, stdout); }
    else if(!strcmp(cmd, "box")) { LayoutBox c = LayoutCell(a); u16 v[4] = {c.x, c.y, c.w, c.h}; fwrite(v, 2, 4, stdout); }
#else
    else if(!strcmp(cmd, "layout")) {}
#endif
    else { fprintf(stderr, "unknown command %s\n", cmd); return 2; }
  }
  return 0;
}
