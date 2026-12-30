/* Simulated LCD, capture chip and jobs behind shelf_host.h. The LCD takes pixels
   up each column first, like the panel; writes outside its window are counted. */
#include "Settings.h"
#include "Shelf.h"
#include "Layout.h"
#include "Decode.h"
#include "Probe.h"
#include "UserDisk.h"
#include "Views.h"
#ifndef HOST_SHOTS
#include "gen_stub.h"
#else                               /* feature_shots.py: GenX.c runs in the library of gen_host.c */
#include "GenX.h"
#ifdef _WIN32
__declspec(dllexport)
#endif
void *GenLink[12];
#define LINK(n, type, args) ((type (*) args)GenLink[n])
u8   GenXMode(void) { return LINK(0, u8, (void))(); }
u8   GenXIsOff(void) { return LINK(1, u8, (void))(); }
void GenXOff(void) { LINK(2, void, (void))(); }
void GenXOn(void) { LINK(3, void, (void))(); }
u8   GenXStart(u8 m) { return LINK(4, u8, (u8))(m); }
u8   GenXFire(void) { return LINK(5, u8, (void))(); }
void GenXStep(u8 m, u8 p, s32 n) { LINK(6, void, (u8, u8, s32))(m, p, n); }
u8   GenXUses(u8 m, u8 n) { return LINK(7, u8, (u8, u8))(m, n); }
const char *GenXModeName(u8 m) { return LINK(8, const char *, (u8))(m); }
const char *GenXParName(u8 p) { return LINK(9, const char *, (u8))(p); }
void GenXParText(u8 p, char *out, u16 room) { LINK(10, void, (u8, char *, u16))(p, out, room); }
const char *GenXError(u8 e) { return LINK(11, const char *, (u8))(e); }
#endif

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API
#endif

API u16 Lcd[240][400];
API u32 Writes, Below, Bad, Jobs[8], Applied[ITEM_END];
static u32 wx1, wy1, wx2, wy2, px, py;
static vu8 r8; static vu16 r16;
HwDrvDef Hw;
vu16 PD_Cnt; u8 Flashing, PwrDownEn; u16 Vsum = 3900*8, nKeySt = 15, FpsCnt;
volatile u16 KeyAct; vu8 LongKey; volatile u8 FpgaSpiFault;
u8 UserWaveNo, UserWaveState, UserLogoUp; u16 UserWavePoints = 100, UserWave[WAVE_LEN];
u8 ProbeMaxNoise; u16 ProbeSkippedMask;
u16 CalBadMaskA, CalBadMaskB;

void LCD_WrBlock(u16 x1, u16 y1, u16 x2, u16 y2)
{
  if(x1 > x2 || y1 > y2 || x2 > 399 || y2 > 239) Bad++;
  wx1 = px = x1; wy1 = py = y1; wx2 = x2; wy2 = y2;
}
void PxlPosi(u16 x, u16 y) { LCD_WrBlock(x, y, 399, 239); }
void WrPxl(u16 c)
{
  Writes++;
  if(py < SHELF_H) Below++;
  if(px < 400 && py < 240) Lcd[py][px] = c; else Bad++;
  if(++py > wy2){ py = wy1; if(++px > wx2) px = wx1; }
}
static u32 dmaWait(void) { return 0; }
static u32 dmaSend(u32 at, u32 n)              /* the firmware passes 32 bits of a stack address */
{
  u16 here, *p = (u16 *)(((uintptr_t)&here & ~(uintptr_t)0xFFFFFFFFu) | at);
  while(n--) WrPxl(*p++);
  return 0;
}
static u32 clear(u32 c) { LCD_WrBlock(0, 0, 399, 239); for(u32 i = 0; i < 96000; i++) WrPxl((u16)c); return 0; }
/* The boot ROM owns the real 8x14 font; the confirmation text here is only a likeness. */
void DispStr(u16 x, u16 y, u16 color, u8 mode, u8 *s)
{
  u8 gw = TextSize ? 10 : 8, gh = TextSize ? 17 : 14;
  UiText t = { 0, 0, gw, gh, color, (const char *)s };
  (void)mode;
  UiBox(UI_CARD0, x, y, (u16)(400-x), gh, BLK, &t, 1);
  UiForget();
}
void Delay_mS(vu32 ms) { (void)ms; }
void PollDisplayReads(void) {}

/* Capture chip. Off (Live = 0) it answers nothing, which is all the menu needs. Record[0]
   is what an untriggered capture finds and Record[1] a triggered one; samples arrive as
   Clock runs. The chip keeps the settings of the last start. */
API u8  Record[2][4][4096];
API u32 Live, Clock, Step, Triggers, Starts, Beeps, ChipTim, ChipTrg, ChipSrc, ChipPre;
static u32 started, rptr;
#ifndef HOST_SHOTS
u8 gLogic[4096] __attribute__((aligned(4))); u16 gLogicN;
#endif
u32 SysMillis(void) { return Clock; }
void Beep_mS(u16 ms) { (void)ms; Beeps++; }
void SmplStart(void)
{
  if(Menu[RUN].Val == HOLD) return;
  Starts++; started = Clock;
  ChipTim = Menu[TIM].Val; ChipTrg = Menu[TRG].Val; ChipSrc = Menu[V_T].Src; ChipPre = Menu[T_0].Val;
  Trigg = ScrnF = 0;
}
static u32 taken(void)
{
  uint64_t n = (uint64_t)(Clock-started)*100000/((uint64_t)(BASE_PSC[ChipTim]+1)*(BASE_ARR[ChipTim]+1));
  return n > 4096 ? 4096 : (u32)n;
}
static u32 fired(void) { return ChipTrg >= 8 || Triggers; }
u16 FPGA_SmplRd(u8 d)
{
  u32 i = rptr >> d*16 & 0xFFFF, bank = ChipTrg < 8;
  if(!Live) return 0;
  if(i >= taken()) return EMPTY;
  rptr += 1u << d*16;
  return (u16)(Record[bank][d][i] << 8 | (Record[bank][2+d][i] & 1));
}
u8 FPGA_CtrlRW(u8 d, u8 c)
{
  (void)d; (void)c;
  return !Live ? 0 : (fired() ? TRIGG : 0) | (taken() >= 1200 ? SCRNF : 0) | (fired() && taken() >= 4096 ? FULL : 0);
}
u8 FPGA_DataWr(u8 d, u8 c, u16 v) { if(c == SMPL_RPTR) rptr = d ? (rptr & 0xFFFF) | (u32)v << 16 : (rptr & 0xFFFF0000) | v; return 0; }
/* USB disk: one file */
API u8  FileData[65536]; API char FileName[12]; API u32 FileLen, Sectors; API int FileState = NEW;
u8 FileBuf[4096];
u16 SeekMaxFileNum(u8 *name) { (void)name; return 7; }
u8 OpenFileRd(u8 *b, u8 *n, u16 *c, u32 *d) { (void)b; (void)n; (void)c; (void)d; return (u8)FileState; }
u8 OpenFileWr(u8 *b, u8 *n, u16 *c, u32 *d) { (void)b; (void)c; (void)d; memcpy(FileName, n, 11); Sectors = 0; return OK; }
u8 ProgFileSec(u8 *b, u16 *c) { (void)c; memcpy(FileData+4096*Sectors++, b, 4096); return OK; }
u8 CloseFile(u8 *b, u32 len, u16 *c, u32 *d) { (void)b; (void)c; (void)d; FileLen = len; return OK; }
void TrackClr(void) {}
u8 FPGA_ByteRd(u8 d, u8 c) { (void)d; (void)c; return 150; }
u8 FPGA_ByteWr(u8 d, u8 c, u8 v) { (void)d; (void)c; (void)v; return 0; }
void SetRangeA(u8 r) { (void)r; }
void SetRangeB(u8 r) { (void)r; }
void SetBase(u8 b) { (void)b; }
void SetOffsetA(u8 r, u8 o) { (void)r; (void)o; }
void SetOffsetB(u8 r, u8 o) { (void)r; (void)o; }
void SetTriggTyp(u8 t, u8 s) { (void)t; (void)s; }
void SetPreSmplDpth(u16 d) { (void)d; }
void GenApply(void) { Applied[OUT]++; if(!GEN_DGTL(Menu[OUT].Val) && Menu[FRQ].Val > 10) Menu[FRQ].Val = 10; }
/* jobs the menu starts */
enum { J_AUTO, J_ZERO, J_CAL, J_DECODE, J_SAVE, J_PROBE, J_WAVE };
int ControlAutoRun(void) { Jobs[J_AUTO]++; return 0; }
void ControlZeroRun(void) { Jobs[J_ZERO]++; }
u8 Correction(void) { Jobs[J_CAL]++; return 0; }
#ifndef HOST_SHOTS
void DecodeModeProto(u8 p) { Jobs[J_DECODE] += 1+p; clear(0); DisplayWaveForm(); }
#else                               /* the real decode screen: a key on its first pass, a picture and exit on the last */
API u16 Shot[240][400];
static u32 passes, lastPass, firstKey;
void GenTick(void) {}
void UsbRelinkSoon(void) {}
void PollModalControl(void)
{
  Clock += Step;
  if(++passes == 1 && firstKey) DecodeInject((int)firstKey);
  if(passes == lastPass){ memcpy(Shot, Lcd, sizeof Shot); DecodeInject(9); }
}
API void HostDecode(int proto, u32 n, u32 key) { passes = 0; lastPass = n; firstKey = key; DecodeModeProto((u8)proto); }
#endif
static u8 save(u16 n) { Jobs[J_SAVE] += 1; (void)n; SettingsStatus("Saving SGNAL000.BUF  40%"); return OK; }
u8 SaveTrack(u16 n) { return save(n); }
u8 LoadTrack(u16 n) { return save(n); }
u8 SaveBuf(u16 n) { u8 r = save(n); Pop[SBUF].Val++; return r; }
u8 SaveCsv(u16 n) { return save(n); }
u8 SaveParam(void) { return 0; }
u8 ProbeIsEnabled(u8 c) { (void)c; return 1; }
void ProbeSetEnabled(u8 c, u8 e) { (void)c; (void)e; }
void ProbeReset(u8 c) { (void)c; }
int ProbeZeroChannel(u8 c) { (void)c; Jobs[J_PROBE]++; return 0; }
u8 UserWaveLoad(u8 n) { UserWaveNo = n; Jobs[J_WAVE]++; return UserWaveState; }
const char *UserFileError(uint8_t c) { return c ? "not on the disk" : "OK"; }

/* Backup.c and DfuEntry.c have their own tests; here only what the menu asks of them */
API int Bk[5];                      /* backups, replacing, restores, DFU, restarts */
API int BkExists, BkUnknownBoot;
u8 BackupRun(u8 replace) { if(BkExists && !replace) return 1; Bk[replace ? 1 : 0]++; return 0; }
u8 BackupRestore(void) { Bk[2]++; return 0; }
const char *BackupText(u8 code) { return code ? "Failed" : "Done"; }
u8 DfuEntryKnown(void) { return !BkUnknownBoot; }
void DfuEntryReset(void) { Bk[3]++; }
void NVIC_SystemReset(void) { Bk[4]++; }

/* ---- the test's side ---- */
API void HostInit(void)
{
  Hw.MaxLcdCol = 399; Hw.MaxLcdRow = 239;
  Hw.pLCD_DmaWait = dmaWait; Hw.pLCD_DmaSend = dmaSend; Hw.pClrScrn = clear;
  Hw.pOut_A_Coupl = Hw.pOut_B_Coupl = &r8;
  Hw.pBuz_Vol = Hw.pPwm_Bkl = &r16;
  Menu[TIM].Val = 11; Menu[OUT].Val = WUSER; Menu[RNA].Val = Menu[RNB].Val = 5;
  MaxA = 180; MinA = 120; MaxB = 90; MinB = 60;
  clear(0);
  SettingsInit();
}
API void HostTrace(int phase)
{
  for(int x = 0; x <= X_SIZE; x++){
    int s = (x+phase)%100;
    Track[x*4]   = (u8)(150 + (s < 50 ? s : 100-s) - 25);
    Track[x*4+1] = (x+phase)%75 < 30 ? 130 : 105;
    Track[x*4+2] = (x/40 & 1) ? 70 : 50;
    Track[x*4+3] = (x/25 & 1) ? 45 : 25;
  }
}
API void HostPoint(int x, int ch, int y) { Track[x*4+ch] = (u8)y; }
/* one pass of the main loop, as in Main.c */
API void HostLoop(u16 act)
{
  Clock += Step;
  if(SettingsIsOpen()){
    if(SettingsIsShelf()) SettingsDraw();
    for(u32 i = 0; i < ITEM_END; ++i) if(Menu[i].Flg & UPDT){
      Menu[i].Flg &= ~UPDT;
      Applied[i]++;
      if(!SettingsIsView() || ViewsTouched((u8)i)) CtrlUpdate((u8)i);
    }
    if(SettingsIsShelf()) DisplayWaveForm();
    else if(SettingsIsView()) ViewsRun();
  } else { UpdtMainMenu(); DisplayWaveForm(); }
  if(SettingsIsOpen()) SettingsProcess(act);
  else if(act & K2_ACTn){ SettingsOpen(); PopHide = 1; }
}
API int  HostGet(int item) { return Menu[item].Val; }
API void HostSet(int item, int v) { Menu[item].Val = (u16)v; Menu[item].Flg |= UPDT; }
API int  HostTap(u16 keys, u8 open, u32 now) { return PauseTap(keys, open, now); }
API void HostJump(int back) { TrigLevelJump((u8)back); }
API void HostTurn(u16 act, int tenfold, u32 now) { TrigLevelTurn(act, (u8)tenfold, now); }
API int  HostNext(int item, int fwd) { return LayoutNext((u16)item, (u8)fwd); }
API int  HostMode(int item, int up) { return ChannelModeStep((u16)item, (u8)up); }
API void HostChannel(void) { ChannelJump(); }
API int  HostHidden(int item) { return MenuCellHidden((u16)item); }
API void HostSource(int item, int ch) { Menu[item].Src = (u8)ch; }
API int  HostX(int item) { return LayoutX((u16)item); }
API int  HostY(int item) { return LayoutY((u16)item); }
API int  HostItem(void) { return Item; }
API void HostPick(int item) { Item = (u16)item; }
API int  HostVt(int ch) { return Vt[ch]; }
API int  HostYn(int ch) { return Yn[ch]; }
API u32  HostPeriod(int t) { return (u32)(BASE_PSC[t]+1)*(BASE_ARR[t]+1); }      /* 10 ns */
API int  HostView(int n, int ch, int t) { return ViewsRemote(n, ch, t); }
API const char *HostViewText(void) { static char s[512]; ViewsText(s, sizeof s); return s; }
API int  HostPop(int item) { return Pop[item].Val; }
API int  HostOpen(void) { return SettingsIsOpen() ? 1+SettingsIsShelf() : 0; }
API void HostPage(int p) { SettingsShowPage((u8)p); }
API void HostNav(int op) { SettingsNavigate((u8)op); }
API int  HostGen(void) { return GenXMode(); }
API void HostLayout(int n) { LayoutSet((u8)n); }
API void HostLook(int large, int theme) { TextSize = (u8)large; ThemeApply((u8)theme); }
API void HostFile(int state) { UserWaveState = (u8)state; }
API const char *HostMessage(void) { return SettingsMessage(); }
API void HostTime(int t, char *out) { u16 k = Menu[TIM].Val; Menu[TIM].Val = (u16)t; SettingsTimeName(out, 16); Menu[TIM].Val = k; }
/* built here because its static Power() clashes with the one shelf_host.h brings in from Func.h */
#define Power anPower
#include "Analysis.c"
