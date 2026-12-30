/********************* DS213 two-fold-scope project addition *******************
  Views.c - see Views.h. Keys as in the quick shelf: dial 2 = field, dial 1 = value,
  Ch = act, Run = run/hold, Menu = back.

  Settings stay the scope's own. A view that needs another time base or trigger
  lends it to Menu[] only while SmplStart() copies it into the FPGA, so saving,
  the PC and the way back never see it. V/div is never touched.

  Memory. gLogic[] (4 KB, Decode.c) is borrowed inside one ViewsRun() call only: a
  record is read, used and forgotten there, and the decoder cannot run in between.
  PopBuf[] (6000 bytes, Draw.c) belonged to the old pop-up menu, which nothing opens
  any more. Views own it: first the trend log, which outlives the view, then Keep[],
  which belongs to the view on screen.
*******************************************************************************/
#include "Views.h"
#include "Settings.h"
#include "Shelf.h"
#include "Decode.h"
#include "Analysis.h"
#include "Control.h"

extern uc32 Y_SCALE[];                     /* Menu.c: microvolts per count  */
extern u8   WaveFormExtract(u16 Xposi);    /* Process.c                     */

/* ======================== fields ========================================== */
enum { F_VIEW, F_CH, F_TIME, F_RANGE, F_FRAMES, F_SHOW, F_MODE, F_LOGCH, F_LOGMEAS, F_EVERY,
       F_LOG, F_MEAS, F_LOW, F_HIGH, F_BEEP, F_KIND, F_LINE, F_EDGE, F_RES };
static const u8 FIELDS[VW_END][8] = {      /* the first is always F_VIEW, 0 ends the list */
  [VW_FFT]   = { F_VIEW, F_CH, F_TIME, F_RANGE },
  [VW_XY]    = { F_VIEW, F_FRAMES },
  [VW_METER] = { F_VIEW, F_CH, F_SHOW, F_TIME },
  [VW_KEEP]  = { F_VIEW, F_MODE },
  [VW_TREND] = { F_VIEW, F_LOGCH, F_LOGMEAS, F_EVERY, F_LOG, F_TIME },
  [VW_LIMIT] = { F_VIEW, F_CH, F_MEAS, F_LOW, F_HIGH, F_BEEP, F_TIME },
  [VW_PULSE] = { F_VIEW, F_KIND, F_LINE, F_TIME },
  [VW_RC]    = { F_VIEW, F_EDGE, F_RES, F_TIME },
};
static const char *const NAME[VW_END] = { "", "Spectrum", "XY", "Meter", "Persist", "Trend", "Limits", "Pulses", "RC time" };
enum { M_MEAN, M_RMS, M_AC, M_VPP, M_FREQ, M_DUTY, M_N, M_MIN = M_N, M_MAX, M_END };
static const char *const MEAS[M_N] = { "Mean", "RMS", "AC RMS", "Vpp", "Freq", "Duty" };
static const u16 EVERY[] = { 1, 2, 5, 10, 30, 60, 300, 600 };
static const u32 OHMS[]  = { 1000, 2200, 4700, 10000, 22000, 47000, 100000, 220000 };
#define N_OF(a)  (sizeof(a)/sizeof(a)[0])

/* values are s32: volts in 10 uV, frequency in 0.1 Hz, duty in 0.1 % */
#define NO_LOW   INT32_MIN
#define NO_HIGH  INT32_MAX
#define GAP      INT32_MIN                 /* trend: nothing measured in this interval */

#define COLS     360
#define TREND_N  240
#define TREND_BUF ((an_point *)PopBuf)                       /* 2880 bytes */
#define KEEP     ((u8 *)PopBuf + TREND_N*sizeof(an_point))   /* 3120 bytes */

u8 ViewNo = VW_FFT;
static u8  gField, gFirst, gLastView, gLastField;      /* last: where the views were left */
static u8  gCh, gRange = 1, gFrames = 2, gShow, gMode, gLogCh, gLogMeas, gEvery, gLogAct;
static u8  gMeas, gBeep = 1, gKind, gLine, gEdge, gRes = 3;
static u8  gTim, gPulseTim = _500uS;       /* time base of the views; own one for pulses */

/* ---- capture ---- */
#define OURS     0x5A                      /* in Trigg after our SmplStart(); any other start clears it */
#define LISTEN   5000                      /* ms on a trigger before the line is looked at again */
#define PRE_RC   40                        /* trigger depth in units of 30 samples */
static u8  gArmed, gForeign, gHold, gHeld, gWaiting, gSeen, gRise, gRecTim, gReady;
static s16 gLevel;                         /* trigger level, -1 = not known yet    */
static u32 gT0;
static u8  gLo, gHi;
static const char *gNote;                  /* why there is no result, or 0         */

/* ---- results ---- */
static s32 gVal[M_END];
static u8  gValid;                         /* bit per M_xxx up to M_DUTY           */
static u64 gWide;                          /* peak frequency in mHz, or tau in ns  */
static s16 gLevelDb;                       /* 0.01 dB                              */
static u16 gCount, gRepeats;
static u8  gHead, gGood;
static an_pwm_t gPwm;                      /* times in 10 ns                       */
static an_nec_t gNec;
static an_limit gLim = { NO_LOW, NO_HIGH, 0, 0 };
static u32 gBeepT;
static an_trend gTrend;
static struct { s32 min, max; int64_t sum; u32 next, total; u16 n; } gAcc;

/* ---- screen ---- */
static u8  gLook = 0xFF;                   /* view, text size and theme on the LCD */
static u32 gPlotSum;

/* everything the text parts of a view show, for the LCD and for the PC */
typedef struct {
  const char *label;
  char big[14];
  u8  bad, n;
  struct { const char *label; char value[14]; } it[6];
} Panel;

/* ======================== numbers ========================================= */
/* v counts pico (base 0) or nano (base 1) units; low = smallest prefix to use */
static void Si(char *o, size_t room, int64_t v, u8 base, u8 low, const char *unit)
{
  static const char prefix[][2] = { "p", "n", "u", "m", "", "k", "M", "G" };
  u64 m = v < 0 ? (u64)-v : (u64)v, div = 1;
  u32 t;
  u8  i = base;
  while(i < low || (m >= 1000*div && i < 7)) div *= 1000, i++;
  t = (u32)(div > 1 ? (m+div/2000)/(div/1000) : m*1000);
  if(t >= 99995)     snprintf(o, room, "%s%lu.%lu%s%s", v < 0 ? "-" : "", (unsigned long)((t+50)/1000), (unsigned long)((t+50)/100%10), prefix[i], unit);
  else if(t >= 9995) snprintf(o, room, "%s%lu.%02lu%s%s", v < 0 ? "-" : "", (unsigned long)((t+5)/1000), (unsigned long)((t+5)/10%100), prefix[i], unit);
  else               snprintf(o, room, "%s%lu.%03lu%s%s", v < 0 && t ? "-" : "", (unsigned long)(t/1000), (unsigned long)(t%1000), prefix[i], unit);
}
/* the same with three digits, for an axis */
static void Short(char *o, size_t room, int64_t v, u8 base, u8 low)
{
  char s[14], *p = s;
  u8   digits = 0;
  Si(s, sizeof s, v, base, low, "");
  for(; *p && room > 1; p++){
    if(*p >= '0' && *p <= '9'){ if(++digits > 3) continue; }
    else if(*p == '.' && digits >= 3) continue;
    *o++ = *p; room--;
  }
  *o = 0;
}
static void Blank(char *o) { strcpy(o, "-----"); }
static void Value(char *o, size_t room, u8 meas, s32 v)
{
  if(meas == M_DUTY)      snprintf(o, room, "%ld.%ld%%", (long)(v/10), (long)(v%10));
  else if(meas == M_FREQ) Si(o, room, (int64_t)v*100000000, 1, 4, "Hz");
  else                    Si(o, room, (int64_t)v*10000, 1, 3, "V");
}
static void Reading(char *o, size_t room, u8 meas)
{
  if(gValid >> meas & 1) Value(o, room, meas, gVal[meas]);
  else Blank(o);
}
static u8 Trace(void) { return ViewNo == VW_XY || ViewNo == VW_KEEP; }
static u8 *TimeOf(void) { return ViewNo == VW_PULSE ? &gPulseTim : &gTim; }
static u8 Source(void)                      /* input the view works on, 0..3 */
{
  return ViewNo == VW_TREND ? gLogCh : ViewNo == VW_PULSE ? gLine : ViewNo == VW_RC ? CH_A : gCh;
}
static u32 Period(u8 tim) { return (u32)(BASE_PSC[tim]+1)*(BASE_ARR[tim]+1); }   /* sample period, 10 ns */
static u32 Millis(u32 n) { return (u32)((u64)Period(gRecTim)*n/100000)+1; }
static u32 MicroVolts(u8 ch) { return Y_SCALE[Menu[ch ? RNB : RNA].Val]*ProbeFactor(Menu[ch ? CPB : CPA].Val); }

/* ======================== capture ========================================= */
static u16 Wanted(void)
{
  u16 n = 4096;
  if(ViewNo == VW_FFT) return AN_FFT_N;
  if(ViewNo != VW_PULSE && ViewNo != VW_RC) while(n > 512 && Millis(n) > 400) n /= 2;
  return n;
}
static u8 Triggered(void) { return ViewNo == VW_RC || (ViewNo == VW_PULSE && gKind); }

static void Start(u8 look)                 /* look = whatever the line does */
{
  u16 run = Menu[RUN].Val, trg = Menu[TRG].Val, t0 = Menu[T_0].Val, tim = Menu[TIM].Val;
  u8  src = Menu[V_T].Src, ch = Source();
  u16 vt  = Vt[ch & 1];
  if(gLevel < 5 || gLevel > 250) look = 1;
  gWaiting = Triggered() && !look;
  gRecTim = *TimeOf();
  Menu[RUN].Val = SMPL;                    /* SmplStart() does nothing in HOLD */
  Menu[TIM].Val = gRecTim;
  Menu[TRG].Val = !gWaiting ? 0xFF : ViewNo == VW_RC ? !gEdge : gRise;   /* 0xFF = any, 0 = falling, 1 = rising */
  Menu[T_0].Val = gWaiting && ViewNo == VW_RC ? PRE_RC : 1;
  if(gWaiting){
    Menu[V_T].Src = ch;
    if(ch < 2) Vt[ch] = (u16)gLevel;
  }
  SmplStart();
  Vt[ch & 1] = vt;
  Menu[V_T].Src = src;
  Menu[T_0].Val = t0; Menu[TRG].Val = trg; Menu[TIM].Val = tim; Menu[RUN].Val = run;
  Trigg = OURS;
  gForeign = gArmed = 1;
  gSeen = 0;
  gT0 = SysMillis();
}

static void Forget(void);

/* the FPGA works for the scope again, with the scope's settings */
void ViewsYield(void)
{
  u16 run = Menu[RUN].Val;
  if(gForeign && Trigg == OURS){
    Menu[RUN].Val = SMPL;
    SmplStart();
    Menu[RUN].Val = run;
  }
  gForeign = gArmed = 0;
}
u8 ViewsTouched(u8 item)
{
  if(item == BTY) return 0;
  if(item == TM2) UiForget();              /* AUTO SET from the PC wrote over the bottom row */
  if(ViewNo == VW_KEEP && (item == CPA || item == CPB || item == RNA || item == RNB || item == YNP ||
                           item == SYN || item == TIM || item == T_0 || item == V_T)) Forget();
  if(!gHold) gArmed = 0;
  return 1;
}

static u8 Status(void)
{
  u8 st = FPGA_CtrlRW(A_C_CH, SMPL_ST);
  if(!FpgaSpiFault) st |= FPGA_CtrlRW(B_D_CH, SMPL_ST);
  if(FpgaSpiFault) gNote = "Capture chip not answering";
  return st;
}
static u16 ReadRecord(u16 want)
{
  u8  ch = Source(), dev = ch & 1 ? B_D_CH : A_C_CH;
  u16 i;
  gLo = 255; gHi = 0; gLogicN = 0;         /* the decoder's record is gone */
  FPGA_DataWr(dev, SMPL_RPTR, 0);
  for(i = 0; i < want; i++){
    u16 s = FPGA_SmplRd(dev);
    u8  v = ch < 2 ? (u8)(s >> 8) : (u8)(s & 1);
    if(FpgaSpiFault || (s & EMPTY)) break;
    gLogic[i] = v;
    if(v < gLo) gLo = v;
    if(v > gHi) gHi = v;
  }
  return i;
}
/* samples now in gLogic[], 0 = nothing new. Never waits. */
static u16 Acquire(void)
{
  u16 want, n;
  u8  st, held = Menu[RUN].Val == HOLD, hold = held || gHold;
  if(hold && gHeld) return 0;
  if(held && !gForeign) gRecTim = (u8)Menu[TIM].Val;          /* the scope's own frozen record */
  else {
    u32 now = SysMillis(), el;
    if(!gArmed || Trigg != OURS){
      if(!hold) Start(0);
      return 0;
    }
    st = Status();
    if(FpgaSpiFault){ gArmed = 0; return 0; }
    if(gWaiting && !gSeen){
      if(st & (TRIGG | FULL)) gSeen = 1, gT0 = now;
      else if(now-gT0 >= LISTEN && !hold) Start(1);
      if(!(st & FULL)) return 0;
    }
    el = now-gT0;
    if(!(st & FULL) && el < Millis(Wanted()+64)*9/8+3) return 0;
  }
  want = Wanted();
  n = ReadRecord(want);
  if(hold) gHeld = 1;
  else if(gNote == 0 || !FpgaSpiFault) gArmed = 0;
  if(n < 64){ gNote = FpgaSpiFault ? "Capture chip not answering" : "No samples yet"; gValid = 0; return 0; }
  return n;
}

/* One complete trace in Track[], taken with the scope's own settings. */
static u8 TraceFrame(void)
{
  u32 left = Menu[SYN].Val == SLOW ? 0 : 30*Menu[XNP].Val*BASE_KP1[Menu[TIM].Val]/1024;
  u8  st, held = Menu[RUN].Val == HOLD, sync = Menu[SYN].Val == NORM || Menu[SYN].Val == SNGL;
  if(gHold || (held && gHeld)) return 0;
  st = Status();
  if(FpgaSpiFault) return 0;
  if(st & TRIGG) Trigg = 1;
  if(st & SCRNF) ScrnF = 1;
  if(!ScrnF){
    if(SysMillis()-gT0 > 2000 && !gCount) gNote = sync && !Trigg ? "Waiting for a trigger" : "Waiting for a full trace";
    return 0;
  }
  if(Menu[SYN].Val == SNGL && !Trigg) return 0;
  gSeen = Trigg;
  if(!sync || Trigg) WaveFormExtract((u16)left);
  if(held) gHeld = 1;
  else if(Menu[SYN].Val == SNGL) Menu[RUN].Val = HOLD, Menu[RUN].Flg |= UPDT, gHeld = 1;
  else SmplStart();
  return !sync || gSeen;
}

/* ======================== work ============================================ */
static const char *OffScale(u8 ch)
{
  if(ch > 1) return 0;
  if(!Menu[ch ? CPB : CPA].Val) return ch ? "CH B is switched off" : "CH A is switched off";
  return gLo == 0 || gHi == 255 ? "Off scale: coarser V/div" : 0;
}
static void MeterWork(u16 n)
{
  an_meter_t m;
  u8   ch = Source(), pp = (u8)(gHi-gLo), hyst = pp/8 < 2 ? 2 : pp/8;
  u32  per = Period(gRecTim), uv = MicroVolts(ch);
  u32  fine = per >= 1000 ? 1000 : 1;      /* slow rates in mHz: whole Hz would be too coarse */
  gValid = 0;
  if(an_meter(gLogic, n, (u8)Yn[ch], hyst, (u32)(100000000ull*fine/per), &m) != AN_OK) return;
#define VOLTS(q8)  (s32)((int64_t)(q8)*uv/2560)
  gVal[M_MEAN] = VOLTS((s32)m.mean_q8-((s32)Yn[ch] << 8));
  gVal[M_RMS]  = VOLTS(m.rms_q8);
  gVal[M_AC]   = VOLTS(m.ac_rms_q8);
  gVal[M_VPP]  = VOLTS(m.pp << 8);
  gVal[M_MIN]  = VOLTS(((s32)m.min-(s32)Yn[ch]) << 8);
  gVal[M_MAX]  = VOLTS(((s32)m.max-(s32)Yn[ch]) << 8);
  gNote = OffScale(ch);
  if(!gNote) gValid = 1 << M_MEAN | 1 << M_RMS | 1 << M_AC | 1 << M_VPP;
  if(m.freq_mHz && pp >= 8 && Menu[ch ? CPB : CPA].Val){
    gVal[M_FREQ] = (s32)(m.freq_mHz/(100*fine));
    gVal[M_DUTY] = m.duty_pm;
    gValid |= 1 << M_FREQ | 1 << M_DUTY;
  }
}
static u8 Chosen(void) { return ViewNo == VW_TREND ? gLogMeas : ViewNo == VW_LIMIT ? gMeas : gShow; }
static void MeterNote(void)                /* what the chosen reading lacks */
{
  u8 meas = Chosen(), ch = Source();
  if(gNote) return;
  if(!(gValid >> meas & 1)) gNote = gHi-gLo < 8 ? "Signal too small" : "Slower Time/div needed";
  else if(meas <= M_RMS && !(Menu[ch ? CPB : CPA].Val & 1)) gNote = "AC coupling: no DC part";
}

static void FftWork(u16 n)
{
  an_peak pk;
  u8 ch = gCh;
  if(n < AN_FFT_N){ gNote = "Record too short"; gValid = 0; return; }
  gNote = OffScale(ch);
  an_spectrum(gLogic, (int32_t *)gLogic, 1000, (u8)(40+20*gRange), KEEP, COLS, &pk);
  gWide = 100000000000ull*pk.bin_q8/(256ull*AN_FFT_N)/Period(gRecTim);
  gLevelDb = (s16)pk.level_cdB;
  gCount = (u16)((u32)pk.bin*COLS/AN_FFT_BINS);
  gGood = Menu[ch ? CPB : CPA].Val && pk.bin && gHi-gLo >= 4 && pk.level_cdB > -4200;
  if(!gGood && !gNote) gNote = "Signal too small";
}

static void PulseWork(u16 n)
{
  u8  ch = gLine, st, up, down;
  u32 ns = Period(gRecTim)*10;
  u16 i;
  int r, mark;
  gNote = 0;
  if(ch < 2){
    gNote = !Menu[ch ? CPB : CPA].Val ? OffScale(ch) : 0;
    if(gHi-gLo < 8 || gNote){
      if(!gKind) gGood = 0;
      if(!gNote) gNote = gKind ? "Waiting for a remote" : "Steady line, no pulses";
      gRise = gLo < Yn[ch]+12;               /* resting low: the code starts upwards */
      gLevel = (s16)(gRise ? gHi+12 : gLo-12);
      return;
    }
    gLevel = (s16)((gLo+gHi)/2);
    up   = (u8)(gLevel+(gHi-gLo)/8);
    down = (u8)(gLevel-(gHi-gLo)/8);
    st = gLogic[0] >= gLevel;
    for(i = 0; i < n; i++){
      if(gLogic[i] >= up) st = 1;
      else if(gLogic[i] <= down) st = 0;
      gLogic[i] = st;
    }
  }
  else {
    if(gLo == gHi) gRise = !gLo;
    gLevel = 128;                            /* the line has been looked at */
  }
  if(!gKind){
    r = an_pwm(gLogic, n, ns*100, &gPwm);            /* so its microseconds are 10 ns */
    gGood = r == AN_OK;
    if(r == AN_ERR_TIMING) gNote = "Faster Time/div needed";
    else if(r != AN_OK)    gNote = "Steady line, no pulses";
    else if(!gPwm.period_us) gNote = "Slower Time/div needed";
    return;
  }
  if(ns > 150000){ gNote = "Faster Time/div needed"; return; }
  for(mark = 0; mark < 2; mark++){
    an_nec_t got;
    r = an_nec(gLogic, n, ns, (u8)mark, &got);
    if(r == AN_OK){
      if(got.repeat) gRepeats++;
      else gNec = got, gCount++, gGood = 1;
      return;
    }
    if(r != AN_ERR_NO_SIGNAL) break;
  }
  gNote = r == AN_ERR_NO_SIGNAL ? "Waiting for a remote" : r == AN_ERR_SHORT ? "Code cut off" :
          r == AN_ERR_CHECK ? "Check byte is wrong" : "Pulses, but not NEC";
}

/* Find the step nearest the trigger, its foot and the end of its level part. Works on
   a rising step; a falling one is turned over first. */
static int StepTau(u16 n, u32 expected, u32 *tau)
{
  u8  *s = gLogic, base, peak, thr, mid;
  u32 i, at = 0, best = 0xFFFFFFFF, t0, end;
  if(gEdge){
    u8 t = gLo;
    for(i = 0; i < n; i++) s[i] = (u8)(255-s[i]);
    gLo = (u8)(255-gHi); gHi = (u8)(255-t);
  }
  if(gHi-gLo < 12) return AN_ERR_NO_SIGNAL;
  mid = (u8)((gLo+gHi)/2);
  thr = (u8)((gHi-gLo)/16 < 3 ? 3 : (gHi-gLo)/16);
  for(i = 1; i < n; i++) if(s[i-1] < mid && s[i] >= mid){
    u32 d = i > expected ? i-expected : expected-i;
    if(d < best) best = d, at = i;
  }
  if(!at) return AN_ERR_NO_SIGNAL;
  for(base = s[at], t0 = i = at; i-- > 0;){
    if(s[i] < base) base = s[i], t0 = i;
    else if(s[i] > base+thr) break;
  }
  for(i = t0; i < at; i++) if(s[i] <= base+2) t0 = i;
  for(peak = s[at], end = i = at; i < n && s[i]+2*thr >= peak; i++){
    if(s[i] > peak) peak = s[i];
    end = i;
  }
  while(end > at && s[end]+3 < peak) end--;
  if(end-t0 < 40) return AN_ERR_TIMING;
  return an_rc_tau(s, (u16)(end+1), (u16)t0, tau);
}
static void RcWork(u16 n)
{
  u32 tau, pre = (Menu[RUN].Val == HOLD && !gForeign ? Menu[T_0].Val : PRE_RC)*30u*BASE_KP1[gRecTim]/1024;
  u8  looked = !gWaiting && !gHeld, steady = gHi-gLo < 12;
  int r;
  s16 level = steady ? (s16)(gEdge ? gLo-12 : gHi+12) : (s16)((gLo+gHi)/2);
  gNote = OffScale(CH_A);
  if(gNote){ gGood = 0; return; }
  gLevel = level;
  if(looked && steady){ if(!gGood) gNote = "Waiting for a step"; return; }
  r = StepTau(n, looked ? n/3 : pre, &tau);
  if(looked && r != AN_OK){ if(!gGood) gNote = "Waiting for a step"; return; }   /* only a look at the line: the trigger comes next */
  gGood = r == AN_OK;
  if(gGood) gWide = (u64)tau*Period(gRecTim)*10/256;
  else gNote = r == AN_ERR_TIMING ? "Faster Time/div needed" : r == AN_ERR_UNSETTLED ? "Slower Time/div needed" :
               r == AN_ERR_RANGE ? "Off scale: coarser V/div" : "No clear step";
}

static void AccClear(void) { gAcc.min = NO_HIGH; gAcc.max = NO_LOW; gAcc.sum = 0; gAcc.n = 0; }
static void TrendPause(void)               /* time stood still: mark it and go on from now */
{
  if(gTrend.len && gTrend.buf[(gTrend.head ? gTrend.head : TREND_N)-1].avg != GAP)
    an_trend_push(&gTrend, GAP, GAP, GAP), gAcc.total++;
  AccClear();
  gAcc.next = SysMillis()+EVERY[gEvery]*1000u;
}
static void TrendClear(void)
{
  an_trend_init(&gTrend, TREND_BUF, TREND_N);
  gAcc.total = 0;
  TrendPause();
}
static void TrendAdd(void)
{
  s32 v = gVal[gLogMeas], lo = gLogMeas == M_MEAN ? gVal[M_MIN] : v, hi = gLogMeas == M_MEAN ? gVal[M_MAX] : v;
  if(!(gValid >> gLogMeas & 1)) return;
  if(lo < gAcc.min) gAcc.min = lo;
  if(hi > gAcc.max) gAcc.max = hi;
  gAcc.sum += v; gAcc.n++;
}
static void TrendTick(void)
{
  u32 every = EVERY[gEvery]*1000u, now = SysMillis();
  if(gHold || Menu[RUN].Val == HOLD){ gAcc.next = now+every; return; }
  if(Pop[SPDT].Val) PD_Cnt = Pop[SPDT].Val*60;       /* no standby in the middle of a log */
  for(u16 k = 0; k < TREND_N && (s32)(now-gAcc.next) >= 0; k++, gAcc.next += every){
    if(gAcc.n) an_trend_push(&gTrend, gAcc.min, (s32)(gAcc.sum/gAcc.n), gAcc.max);
    else       an_trend_push(&gTrend, GAP, GAP, GAP);
    gAcc.total++;
    AccClear();
  }
}

static void LimitWork(void)
{
  int pass;
  u32 now = SysMillis();
  gGood = 0;
  if(gLim.lo == NO_LOW && gLim.hi == NO_HIGH){ if(!gNote) gNote = "Set a Low or High limit"; return; }
  if(!(gValid >> gMeas & 1)) return;                /* no reading: not counted */
  pass = an_limit_check(&gLim, gVal[gMeas]);
  gGood = (u8)(1+pass);                             /* 1 = fail, 2 = pass */
  if(gBeep && pass == (gBeep == 2) && now-gBeepT >= 250) gBeepT = now, Beep_mS(60);
}

static void TraceWork(void)
{
  gNote = 0;
  if(ViewNo == VW_XY){
    u8 *f = KEEP+gHead*2*COLS;
    for(u16 i = 0; i < COLS; i++) f[2*i] = Track[4*i], f[2*i+1] = Track[4*i+1];
    gHead = (u8)((gHead+1) & 3);
    if(gCount < 0xFFFF) gCount++;
    if(YnHide[TRCK1] || YnHide[TRCK2]) gNote = "CH A and CH B must be on";
    return;
  }
  if(!gSeen){ gNote = "No trigger: not added"; return; }
  if(gCount < 0xFFFF) gCount++;
  for(u8 c = 0; c < 2; c++)
    if(gMode) an_avg_update((u16 *)KEEP+c*COLS, Track+c, 4, gLogic, COLS, gMode);  /* gLogic: output not used */
    else      an_env_update(KEEP+2*c*COLS, KEEP+(2*c+1)*COLS, Track+c, 4, COLS);
}

static void Forget(void)                   /* start the present view afresh */
{
  gReady = gGood = gValid = 0;
  gHeld = 0;
  if(!gHold) gArmed = 0;
  gLevel = -1;
  gNote = ViewNo == VW_RC ? "Waiting for a step" : ViewNo == VW_PULSE && gKind ? "Waiting for a remote" : 0;
  gCount = gRepeats = gHead = 0;
  gT0 = SysMillis();
  gPlotSum = 0;
  if(ViewNo == VW_KEEP) for(u8 c = 0; c < 2; c++){
    if(gMode) an_avg_reset((u16 *)KEEP+c*COLS, COLS);
    else      an_env_reset(KEEP+2*c*COLS, KEEP+(2*c+1)*COLS, COLS);
  }
  if(ViewNo == VW_FFT) memset(KEEP, 0, COLS);
}
static void Select(u8 view)
{
  ViewNo = view;
  gHold = 0;
  gField = gFirst = 0;
  if(Trace()) ViewsYield();
  Forget();
  if(!gTrend.cap) TrendClear();
  if(view == VW_TREND) TrendPause();
}

void ViewsRun(void)
{
  if(Trace()){
    if(TraceFrame()) TraceWork(), gReady = 1;
  } else {
    u16 n = Acquire();
    if(n){
      switch(ViewNo){
        case VW_FFT:   FftWork(n); break;
        case VW_PULSE: PulseWork(n); break;
        case VW_RC:    RcWork(n); break;
        default:
          MeterWork(n);
          MeterNote();
          if(ViewNo == VW_TREND) TrendAdd();
          if(ViewNo == VW_LIMIT) LimitWork();
      }
      gReady = 1;
      if(!gHold && Menu[RUN].Val != HOLD) Start(0);  /* fill while we draw */
    }
  }
  if(ViewNo == VW_TREND) TrendTick();
  ViewsDraw();
}

/* ======================== the text parts ================================== */
static void Add(Panel *p, const char *label) { p->it[p->n].label = label; Blank(p->it[p->n].value); p->n++; }
#define LAST(p)  (p)->it[(p)->n-1].value, sizeof (p)->it[0].value

static void Axis(Panel *p, u8 ch)
{
  u16 cp = Menu[ch ? CPB : CPA].Val, r = Menu[ch ? RNB : RNA].Val;
  const char *s = (const char *)(cp >= 5 ? V_RANGE_X100[r] : cp >= 3 ? V_RANGE_X10[r] : V_RANGE[r]);
  char *d;
  Add(p, ch ? "Up: CH B" : "Across: A");
  for(d = p->it[p->n-1].value; *s; s++) if(*s != ' ' && *s != '!') *d++ = *s;
  strcpy(d, "/div");
}
static void TrendRange(s32 *lo, s32 *hi, s32 *now)
{
  *lo = NO_HIGH; *hi = NO_LOW; *now = GAP;
  for(u16 i = 0; i < gTrend.len; i++){
    const an_point *q = &gTrend.buf[(gTrend.head+TREND_N-gTrend.len+i)%TREND_N];
    if(q->avg == GAP) continue;
    if(q->min < *lo) *lo = q->min;
    if(q->max > *hi) *hi = q->max;
    *now = q->avg;
  }
}
static void Describe(Panel *p)
{
  u8 i;
  p->n = p->bad = 0;
  p->label = "";
  Blank(p->big);
  switch(ViewNo){
    case VW_FFT:
      Add(p, "Peak");
      if(gGood) Si(LAST(p), (int64_t)gWide*1000000, 1, 4, "Hz");
      Add(p, "Level");
      if(gGood) snprintf(LAST(p), "%s%d.%ddB", gLevelDb < 0 ? "-" : "", (gLevelDb < 0 ? -gLevelDb : gLevelDb)/100, (gLevelDb < 0 ? -gLevelDb : gLevelDb)/10%10);
    break;
    case VW_XY:
      Axis(p, 0); Axis(p, 1);
      Add(p, "Traces"); snprintf(LAST(p), "%u", gCount);
    break;
    case VW_KEEP:
      Add(p, "Traces"); snprintf(LAST(p), "%u", gCount);
    break;
    case VW_TREND: {
      s32 lo, hi, now;
      TrendRange(&lo, &hi, &now);
      Add(p, "Now"); Reading(LAST(p), gLogMeas);
      Add(p, "Low"); if(now != GAP) Value(LAST(p), gLogMeas, lo);
      Add(p, "High"); if(now != GAP) Value(LAST(p), gLogMeas, hi);
    } break;
    case VW_METER:
      p->label = MEAS[gShow];
      Reading(p->big, sizeof p->big, gShow);
      for(i = 0; i < M_N; i++){ Add(p, MEAS[i]); Reading(LAST(p), i); }
    break;
    case VW_LIMIT:
      p->label = MEAS[gMeas];
      p->bad = gGood == 1;
      Reading(p->big, sizeof p->big, gMeas);
      Add(p, "Result"); if(gGood) strcpy(p->it[0].value, gGood == 2 ? "PASS" : "FAIL");
      Add(p, "Passed"); snprintf(LAST(p), "%lu", (unsigned long)gLim.pass);
      Add(p, "Failed"); snprintf(LAST(p), "%lu", (unsigned long)gLim.fail);
    break;
    case VW_PULSE:
      if(gKind){
        p->label = "Last code: address / command";
        if(gGood) snprintf(p->big, sizeof p->big, gNec.addr > 255 ? "%04X / %02X" : "%02X / %02X", gNec.addr, gNec.cmd);
        Add(p, "Address"); if(gGood) snprintf(LAST(p), "%u", gNec.addr);
        Add(p, "Command"); if(gGood) snprintf(LAST(p), "%u", gNec.cmd);
        Add(p, "Raw hex"); if(gGood) snprintf(LAST(p), "%08lX", (unsigned long)gNec.raw);
        Add(p, "Codes");   snprintf(LAST(p), "%u", gCount);
        Add(p, "Repeats"); snprintf(LAST(p), "%u", gRepeats);
        break;
      }
      p->label = "High time";
      if(gGood) Si(p->big, sizeof p->big, (int64_t)gPwm.high_us*10, 1, 2, "s");
      Add(p, "Period"); if(gGood && gPwm.period_us) Si(LAST(p), (int64_t)gPwm.period_us*10, 1, 2, "s");
      Add(p, "Freq");   if(gGood && gPwm.period_us) Si(LAST(p), (int64_t)(100000000000000000ull/gPwm.period_us), 1, 4, "Hz");
      Add(p, "Duty");   if(gGood && gPwm.duty_pm >= 0) Value(LAST(p), M_DUTY, gPwm.duty_pm);
      Add(p, "Shortest"); if(gGood) Si(LAST(p), (int64_t)gPwm.min_us*10, 1, 2, "s");
      Add(p, "Longest");  if(gGood) Si(LAST(p), (int64_t)gPwm.max_us*10, 1, 2, "s");
      Add(p, "Servo");                              /* 1.0 ms = 0 %, 2.0 ms = 100 % */
      if(gGood){
        if(gPwm.min_us >= 50000 && gPwm.max_us <= 250000 && gPwm.period_us >= 300000 && gPwm.period_us <= 4000000)
          snprintf(LAST(p), "%ld%%", ((long)gPwm.high_us-100000+(gPwm.high_us < 100000 ? -500 : 500))/1000);
        else strcpy(p->it[5].value, "not servo");
      }
    break;
    case VW_RC:
      p->label = "Time constant";
      if(gGood) Si(p->big, sizeof p->big, (int64_t)gWide, 1, 1, "s");
      Add(p, "C (t/R)"); if(gGood) Si(LAST(p), (int64_t)(gWide*1000/OHMS[gRes]), 0, 0, "F");
      Add(p, "-3 dB at"); if(gGood && gWide) Si(LAST(p), (int64_t)(159154943091895336ull/gWide), 1, 4, "Hz");
      Add(p, "R given"); Si(LAST(p), (int64_t)OHMS[gRes]*1000000000, 1, 4, "ohm");
    break;
  }
}

static const char *State(void)
{
  if(gHold || Menu[RUN].Val == HOLD) return "HOLD";
  return gWaiting && !Trace() && !gSeen && SysMillis()-gT0 > 1000 ? "WAIT" : "LIVE";
}
static void TimeName(char *o, size_t room, u8 tim)
{
  u16 keep = Menu[TIM].Val;
  Menu[TIM].Val = tim;
  SettingsTimeName(o, room);
  Menu[TIM].Val = keep;
}
static void Rate(char *o, size_t room)
{
  Si(o, room, (int64_t)(100000000000000000ull/Period(Trace() ? (u8)Menu[TIM].Val : gRecTim)), 1, 4, "S/s");
}
static const char *const LINE[] = { "CH A", "CH B", "CH C", "CH D" };

static const char *FieldText(u8 f, char *v, size_t room)
{
  static const char *const mode[] = { "Min/max", "Avg 2", "Avg 4", "Avg 8", "Avg 16" };
  static const char *const beep[] = { "Off", "On fail", "On pass" };
  v[0] = 0;
  switch(f){
    case F_VIEW:   snprintf(v, room, "%s", NAME[ViewNo]); return "View";
    case F_CH:     snprintf(v, room, "%s", LINE[gCh]); return "Input";
    case F_LOGCH:  snprintf(v, room, "%s", LINE[gLogCh]); return "Input";
    case F_LINE:   snprintf(v, room, "%s", LINE[gLine]); return "Input";
    case F_TIME:   TimeName(v, room, Menu[RUN].Val == HOLD && !gForeign ? (u8)Menu[TIM].Val : *TimeOf()); return "Time/div";
    case F_RANGE:  snprintf(v, room, "%u dB", 40+20*gRange); return "Height";
    case F_FRAMES: snprintf(v, room, "%u", 1u << gFrames); return "Keep";
    case F_MODE:   snprintf(v, room, "%s", mode[gMode]); return "Mode";
    case F_SHOW:   snprintf(v, room, "%s", MEAS[gShow]); return "Big";
    case F_MEAS:   snprintf(v, room, "%s", MEAS[gMeas]); return "Reading";
    case F_LOGMEAS: snprintf(v, room, "%s", MEAS[gLogMeas]); return "Reading";
    case F_EVERY:
      if(EVERY[gEvery] < 60) snprintf(v, room, "%u s", EVERY[gEvery]);
      else snprintf(v, room, "%u min", EVERY[gEvery]/60);
      return "Every";
    case F_LOG:    snprintf(v, room, "%s", gLogAct ? "Clear" : "Save CSV"); return "Log";
    case F_LOW: case F_HIGH: {
      s32 lim = f == F_LOW ? gLim.lo : gLim.hi;
      if(lim == (f == F_LOW ? NO_LOW : NO_HIGH)) strcpy(v, "none");
      else Value(v, room, gMeas, lim);
      return f == F_LOW ? "Low" : "High";
    }
    case F_BEEP:   snprintf(v, room, "%s", beep[gBeep]); return "Beep";
    case F_KIND:   snprintf(v, room, "%s", gKind ? "NEC IR" : "PWM"); return "Decode";
    case F_EDGE:   snprintf(v, room, "%s", gEdge ? "Falling" : "Rising"); return "Step";
    default:       Si(v, room, (int64_t)OHMS[gRes]*1000000000, 1, 4, ""); return "R (ohm)";
  }
}
static u8 Fields(void) { u8 n = 1; while(FIELDS[ViewNo][n]) n++; return n; }

static const char *Act(void)               /* what Ch does here, for the hint */
{
  u8 f = FIELDS[ViewNo][gField];
  switch(ViewNo){
    case VW_FFT: case VW_METER: return "A/B";
    case VW_XY: case VW_KEEP:   return "wipe";
    case VW_TREND: return f == F_LOG ? (gLogAct ? "wipe" : "save") : "";
    case VW_LIMIT: return f == F_LOW || f == F_HIGH ? "set" : "zero";
    case VW_PULSE: return "line";
  }
  return "new";
}

/* ======================== drawing ========================================= */
#define Y_CELL   22
#define Y_MID    61                         /* the part that belongs to the view: 61..211 */
#define Y_ROW    192
enum { S_ROW = UI_VIEW, S_BIG, S_AXIS, S_LEFT, S_LEFT2, S_LEFT3, S_ITEM, S_ITEMS = 6 };

#define HALF(c)  ((u16)((c) >> 1 & 0x7BEF))
static u8 Gw(void) { return TextSize ? 10 : 8; }
static u8 Gh(void) { return TextSize ? 17 : 12; }

static u32 Mix(u32 sum, u32 v) { return (sum ^ v)*16777619u; }
static u8 PlotSame(u32 sum)                 /* 1 = this picture is on the LCD already */
{
  sum = Mix(Mix(sum, Palette[TRCK1]), Palette[TRCK2]) | 1;
  if(gPlotSum == sum) return 1;
  gPlotSum = sum;
  return 0;
}
static void Items(const Panel *p, u16 x0, u8 w, u8 across, u16 yTop, int mark)
{
  u8 gw = Gw(), gh = Gh();
  for(u8 i = 0; i < S_ITEMS; i++){
    u16 x = (u16)(x0+i%across*(w+4)), y = (u16)(yTop-i/across*38);
    u8  on = i == mark;
    UiText t[2];
    if(i >= p->n){ UiBox((u8)(S_ITEM+i), x, y, w, 36, BLK, 0, 0); continue; }
    t[0] = (UiText){ 6, TextSize ? 18 : 21, gw, gh, on ? BLK : UiMuted(), p->it[i].label };
    t[1] = (UiText){ 6, TextSize ? 1 : 5, gw, gh, on ? BLK : WHT, p->it[i].value };
    UiBox((u8)(S_ITEM+i), x, y, w, 36, on ? UiAccent() : UiPanel(), t, 2);
  }
}
static void Row(const char *left, const char *right)
{
  UiText t[2] = {{ 8, TextSize ? 1 : 4, Gw(), Gh(), UiMuted(), left },
                 { (u16)(392-strlen(right)*Gw()), TextSize ? 1 : 4, Gw(), Gh(), Palette[WARNG], right }};
  UiBox(S_ROW, 0, Y_ROW, 400, 20, BLK, t, 2);
}
static void LeftLabel(u8 slot, u16 y, u16 w, const char *s)
{
  u8 fits = strlen(s)*Gw()+2 <= w, gw = fits ? Gw() : 8, gh = fits ? Gh() : 12;    /* "-100" in large text */
  UiText t = { (u16)(w-2-strlen(s)*gw), 0, gw, gh, UiMuted(), s };
  UiBox(slot, 0, y, w, gh, BLK, &t, 1);
}
static void Labels(const char *s[5], u16 x0, u16 w)       /* under the plot, evenly spread */
{
  UiText t[5];
  for(u8 i = 0; i < 5; i++){
    s32 wide = (s32)strlen(s[i])*Gw(), x = x0+i*w/4-wide/2;
    if(x > 399-wide) x = 399-wide;
    if(x < 0) x = 0;
    t[i] = (UiText){ (u16)x, 0, Gw(), Gh(), UiMuted(), s[i] };
  }
  UiBox(S_AXIS, 0, Y_MID, 400, Gh(), BLK, t, 5);
}
static void Column(const u16 *p, u8 h) { for(u8 y = 0; y < h; y++) WrPxl(p[y]); }
static void Span(u16 *p, u8 a, u8 b, u16 c) { if(a > b){ u8 t = a; a = b; b = t; } for(; a <= b; a++) p[a] = c; }

static void DrawFft(void)
{
  u8  y0 = (u8)(Y_MID+Gh()+2), h = (u8)(191-y0), db = (u8)(40+20*gRange);
  u16 col[132], x, y, line = Palette[GRIDC], ink = Palette[gCh];
  u32 sum = Mix(gCh | gRange << 4 | gGood << 8, gCount);
  char f[5][14], d[2][6];
  const char *s[5];
  for(x = 0; x < 5; x++){
    Short(f[x], sizeof f[0], (int64_t)(12500000000000000ull*x/Period(gRecTim)), 1, 4);
    if(!x) strcpy(f[0], "0Hz");
    s[x] = f[x];
  }
  Labels(s, 36, COLS);
  snprintf(d[0], sizeof d[0], "-%u", db/2);
  snprintf(d[1], sizeof d[1], "-%u", db);
  LeftLabel(S_LEFT, (u16)(191-Gh()), 34, "0");
  LeftLabel(S_LEFT2, (u16)(y0+h/2-Gh()/2), 34, d[0]);
  LeftLabel(S_LEFT3, y0, 34, d[1]);
  for(x = 0; x < COLS; x++) sum = Mix(sum, KEEP[x]);
  if(PlotSame(sum)) return;
  LCD_WrBlock(36, y0, 36+COLS-1, (u16)(y0+h-1));
  for(x = 0; x < COLS; x++){
    u8 top = (u8)(KEEP[x]*(h-1)/200), edge = x == 0 || x == COLS-1;
    for(y = 0; y < h; y++) col[y] = edge || ((x%90 == 0) && y%4 == 0) ? line : BLK;
    if(x%5 == 0) for(y = 0; y <= db; y += 10) col[y*(h-1)/db] = line;
    if(gReady && !edge){
      Span(col, 0, top, HALF(ink));
      col[top] = ink;
      if(top) col[top-1] = ink;
      if(gGood && x == gCount) for(y = top+4; y < h; y += 3) col[y] = WHT;
    }
    col[0] = col[h-1] = line;
    Column(col, h);
  }
}

static void DrawTrend(void)
{
  enum { X0 = 84, W = 312 };
  static const char *const none[5] = { "", "", "", "", "" };
  u8  y0 = (u8)(Y_MID+Gh()+2), h = (u8)(191-y0);
  u16 col[132], x, y, line = Palette[GRIDC], ink = Palette[gLogCh];
  u32 sum = Mix(gTrend.head | (u32)gTrend.len << 16, gLogCh | gLogMeas << 4 | gEvery << 8), span;
  s32 lo, hi, now, pad;
  char top[14], bot[14], ago[14];
  const char *s[5];
  memcpy(s, none, sizeof s);
  x = (u16)(TREND_N*(u32)EVERY[gEvery]/60);
  if(x < 120) snprintf(ago, sizeof ago, "-%u min", x);
  else        snprintf(ago, sizeof ago, "-%u h", x/60);
  s[0] = ago; s[4] = "now";
  Labels(s, X0, W);
  TrendRange(&lo, &hi, &now);
  if(now == GAP) top[0] = bot[0] = 0, lo = hi = 0, pad = 1;
  else {
    pad = (hi-lo)/16+(gLogMeas <= M_VPP ? (s32)(MicroVolts(gLogCh)/10) : 10);
    lo -= pad; hi += pad;
    Value(top, sizeof top, gLogMeas, hi);
    if(gLogMeas > M_VPP && lo < 0) lo = 0;
    Value(bot, sizeof bot, gLogMeas, lo);
  }
  span = (u32)(hi-lo); if(!span) span = 1;
  LeftLabel(S_LEFT, (u16)(191-Gh()), X0-2, top);
  LeftLabel(S_LEFT2, y0, X0-2, bot);
  if(PlotSame(Mix(Mix(sum, gAcc.total), (u32)lo))) return;
  LCD_WrBlock(X0, y0, X0+W-1, (u16)(y0+h-1));
  for(x = 0; x < W; x++){
    s32 at = (s32)((u32)x*TREND_N/W)-(TREND_N-gTrend.len);
    for(y = 0; y < h; y++) col[y] = x == 0 || x == W-1 || (x%78 == 0 && y%4 == 0) ? line : BLK;
    if(x%5 == 0) for(y = 1; y < 4; y++) col[y*(h-1)/4] = line;
    if(at >= 0){
      const an_point *q = &gTrend.buf[(gTrend.head+TREND_N-gTrend.len+at)%TREND_N];
      if(q->avg != GAP){
        u8 a = (u8)((u64)(u32)(q->min-lo)*(h-1)/span), b = (u8)((u64)(u32)(q->max-lo)*(h-1)/span),
           m = (u8)((u64)(u32)(q->avg-lo)*(h-1)/span);
        Span(col, a, b, HALF(ink));
        col[m] = ink;
        if(m) col[m-1] = ink;
      }
    }
    col[0] = col[h-1] = line;
    Column(col, h);
  }
}

static void DrawKeep(void)
{
  enum { H = 130 };
  u16 col[H], line = Palette[GRIDC];
  u32 sum = Mix(gMode | YnHide[TRCK1] << 4 | YnHide[TRCK2] << 5, gCount);
  u8  last[2] = { AN_NODATA, AN_NODATA };
  u16 x, y;
  for(x = 0; x < COLS; x++) sum = Mix(sum, Track[4*x] | Track[4*x+1] << 8 | KEEP[x] << 16);
  if(PlotSame(sum)) return;
  LCD_WrBlock(20, Y_MID, 20+COLS-1, Y_MID+H-1);
  for(x = 0; x < COLS; x++){
    for(y = 0; y < H; y++) col[y] = x == 0 || x == COLS-1 || (x%30 == 0 && y%4 == 0) ? line : BLK;
    if(x%6 == 0) for(y = 25; y < 200; y += 25) col[y*(H-1)/200] = line;
    for(u8 c = 0; c < 2; c++){
      u16 ink = Palette[c];
      u8  v = Track[4*x+c];
      if(YnHide[c] || !gReady) continue;
      if(gMode){
        u16 a = ((u16 *)KEEP)[c*COLS+x];
        v = a == 0xFFFF ? AN_NODATA : (u8)((a+128) >> 8);
      } else if(KEEP[2*c*COLS+x] <= KEEP[(2*c+1)*COLS+x])
        Span(col, (u8)(KEEP[2*c*COLS+x]*(H-1)/200), (u8)(KEEP[(2*c+1)*COLS+x]*(H-1)/200), HALF(ink));
      if(v != AN_NODATA){
        v = (u8)((v > 200 ? 200 : v)*(H-1)/200);
        Span(col, last[c] == AN_NODATA ? v : last[c], v, ink);
      }
      last[c] = v;
    }
    col[0] = col[H-1] = line;
    Column(col, H);
  }
}

/* two pictures of 128 x 128 dots in gLogic[]: older traces, then the newest */
static void Dot(u8 *map, u16 x, u16 y) { map[x*16+y/8] |= (u8)(1 << (y & 7)); }
static void DrawXy(void)
{
  enum { X0 = 6 };
  static const an_rect box = { 0, 0, 128, 128 };
  u8  n = (u8)(1 << gFrames);
  u32 sum = Mix(Yn[CH_A], Yn[CH_B]);
  u16 line = Palette[GRIDC], ink = Palette[TRCK1], zx, zy;
  if(gCount < n) n = (u8)gCount;
  if(gHead == 0 && gCount == 0) n = 0;
  gLogicN = 0;
  memset(gLogic, 0, 4096);
  for(u8 k = n; k-- > 0;){
    const u8 *f = KEEP+((gHead+3-k) & 3)*2*COLS;
    u8  *map = k ? gLogic : gLogic+2048, joined = 0;
    u16 x = 0, y = 0, px, py;
    for(u16 i = 0; i < COLS; i++){
      s32 dx, dy, steps;
      if(!an_xy(f+2*i, f+2*i+1, 2, 1, &box, &px, &py)){ joined = 0; continue; }
      dx = joined ? (s32)px-x : 0; dy = joined ? (s32)py-y : 0;
      steps = (dx < 0 ? -dx : dx) > (dy < 0 ? -dy : dy) ? (dx < 0 ? -dx : dx) : (dy < 0 ? -dy : dy);
      for(s32 s = 0; s < steps; s++) Dot(map, (u16)(px-dx*s/steps), (u16)(py-dy*s/steps));
      Dot(map, px, py);
      x = px; y = py; joined = 1;
    }
  }
  for(u16 i = 0; i < 1024; i++) sum = Mix(sum, ((u32 *)gLogic)[i]);
  if(PlotSame(sum)) return;
  zx = (u16)(Yn[CH_A]*127/200); zy = (u16)(Yn[CH_B]*127/200);   /* 0 V of each input */
  LCD_WrBlock(X0, Y_MID, X0+129, Y_MID+129);
  for(u16 x = 0; x < 130; x++) for(u16 y = 0; y < 130; y++){
    u16 c = BLK, a = (u16)(x-1), b = (u16)(y-1);
    if(x == 0 || y == 0 || x == 129 || y == 129) c = line;
    else {
      if((a%16 == 0 && b%4 == 0) || (b%16 == 0 && a%4 == 0)) c = HALF(line);
      if(a == zx || b == zy) c = line;
      if(gLogic[a*16+b/8] >> (b & 7) & 1) c = HALF(ink);
      if(gLogic[2048+a*16+b/8] >> (b & 7) & 1) c = ink;
    }
    WrPxl(c);
  }
}

void ViewsDraw(void)
{
  Panel p;
  char  s[52], v[14];
  const char *msg = SettingsMessage(), *act = Act();
  u8 look = (u8)(ViewNo | (TextSize & 1) << 4 | Theme << 5), i, gw = Gw(), gh = Gh();
  if(gLook != look){                        /* another view, text size or theme */
    gLook = look;
    gPlotSum = 0;
    UiForget();
    UiFill(0, Y_MID, 400, 212-Y_MID, BLK);
  }
  s[0] = 0;
  Rate(v, sizeof v);
  snprintf(s, sizeof s, "%s %s  %u/%u", State(), v, gField+1u, Fields());
  UiTitle(214, NAME[ViewNo], s);

  Describe(&p);
  s[0] = 0;
  switch(ViewNo){
    case VW_FFT: case VW_TREND:
      if(!gNote || ViewNo == VW_TREND || gGood) for(i = 0; i < p.n; i++){
        size_t n = strlen(s);
        snprintf(s+n, sizeof s-n, "%s%s %s", i ? "  " : "", p.it[i].label, p.it[i].value);
      }
      if(ViewNo == VW_FFT && !gGood) snprintf(s, sizeof s, "Peak -----");
      if(ViewNo == VW_TREND && gNote && !(gValid >> gLogMeas & 1)) snprintf(s, sizeof s, "Now -----");
      Row(s, gNote && (ViewNo == VW_FFT ? !gGood : !(gValid >> gLogMeas & 1)) ? gNote : "");
      if(ViewNo == VW_FFT) DrawFft(); else DrawTrend();
    break;
    case VW_XY:
      Row("", gNote ? gNote : "");
      Items(&p, 146, 122, 2, 154, -1);
      DrawXy();
    break;
    case VW_KEEP:
      snprintf(s, sizeof s, "Traces %u", gCount);
      Row(s, gNote ? gNote : "");
      DrawKeep();
    break;
    default: {
      UiText big = { 8, 0, 36, 48, p.bad ? Palette[WARNG] : ViewNo == VW_LIMIT && gGood == 2 ? Palette[NORMO] : WHT, p.big };
      if(gNote && ViewNo == VW_PULSE && gKind) p.label = "Last code";
      Row(p.label, gNote ? gNote : "");
      UiBox(S_BIG, 0, 141, 400, 48, BLK, &big, 1);
      Items(&p, 4, 128, 3, 101, ViewNo == VW_METER ? gShow : -1);
    }
  }

  for(i = 0; i < 4; i++){
    u8 k = (u8)(gFirst+i), on = k == gField;
    UiText t[2] = {{ 5, TextSize ? 19 : 22, gw, gh, on ? BLK : UiMuted(), 0 },
                   { 5, TextSize ?  1 :  5, gw, gh, on ? BLK : WHT, v }};
    if(k < Fields()){
      t[0].text = FieldText(FIELDS[ViewNo][k], v, sizeof v);
      UiBox((u8)(UI_ROW0+i), (u16)(3+i*99), Y_CELL, 97, 37, on ? UiAccent() : UiPanel(), t, 2);
    } else UiBox((u8)(UI_ROW0+i), (u16)(3+i*99), Y_CELL, 97, 37, BLK, 0, 0);
  }
  if(act[0]) snprintf(s, sizeof s, "Dial 2: field  Dial 1: edit  K3: %s  K2: back", act);
  else       snprintf(s, sizeof s, "Dial 2: field  Dial 1: edit  K2: back");
  UiFooter(msg[0] ? msg : s);
}

/* ======================== trend file ====================================== */
static void Fixed(char *o, size_t room, s32 v)   /* volts, Hz or % as a plain number */
{
  u32 a = v < 0 ? 0u-(u32)v : (u32)v;
  if(gLogMeas <= M_VPP) snprintf(o, room, "%s%lu.%05lu", v < 0 ? "-" : "", (unsigned long)(a/100000), (unsigned long)(a%100000));
  else                  snprintf(o, room, "%s%lu.%lu", v < 0 ? "-" : "", (unsigned long)(a/10), (unsigned long)(a%10));
}
static u8 TrendSave(char *name)             /* TRENDnnn.CSV; written on a key press only */
{
  extern u8 FileBuf[];
  static const char *const unit[] = { "V", "Hz", "pct" };
  const char *u = unit[gLogMeas <= M_VPP ? 0 : gLogMeas-M_FREQ+1];
  u8  file[12] = "TREND   CSV", r;
  u16 cluster[3], no = SeekMaxFileNum(file), k = 0;
  u32 dir[1], size = 0;
  file[5] = (u8)('0'+no/100); file[6] = (u8)('0'+no/10%10); file[7] = (u8)('0'+no%10);
  snprintf(name, 13, "%.8s.%.3s", (const char *)file, (const char *)file+8);
  r = OpenFileRd(FileBuf, file, cluster, dir);
  if(r != NEW) return r == OK ? OVER : r;    /* never over an old log */
  r = OpenFileWr(FileBuf, file, cluster, dir);
  if(r != OK) return r;
  for(int i = -1; i < gTrend.len; i++){
    char row[64];
    u8   n;
    if(i < 0) snprintf(row, sizeof row, "log_s,min_%s,avg_%s,max_%s\r\n", u, u, u);
    else {
      const an_point *q = &gTrend.buf[(gTrend.head+TREND_N-gTrend.len+i)%TREND_N];
      char a[13] = "", b[13] = "", c[13] = "";
      if(q->avg != GAP) Fixed(a, sizeof a, q->min), Fixed(b, sizeof b, q->avg), Fixed(c, sizeof c, q->max);
      snprintf(row, sizeof row, "%lu,%s,%s,%s\r\n",
               (unsigned long)((gAcc.total-gTrend.len+(u32)i+1)*EVERY[gEvery]), a, b, c);
    }
    for(n = 0; row[n]; n++){
      FileBuf[k++] = (u8)row[n];
      size++;
      if(k == 4096){
        if((r = ProgFileSec(FileBuf, cluster)) != OK) return r;
        k = 0;
      }
    }
  }
  if(k){
    memset(FileBuf+k, 0, 4096u-k);
    if((r = ProgFileSec(FileBuf, cluster)) != OK) return r;
  }
  return CloseFile(FileBuf, size, cluster, dir);
}
static void TrendKey(void)
{
  char name[14], text[40];
  u8   r;
  if(gLogAct){ TrendClear(); SettingsSay("Log cleared"); return; }
  if(!gTrend.len){ SettingsSay("Nothing logged yet"); return; }
  SettingsStatus("Saving...");
  r = TrendSave(name);
  KeyAct = 0; LongKey = 0;                  /* a press during the save is not for the view */
  if(r == OK) snprintf(text, sizeof text, "Saved %s", name);
  else snprintf(text, sizeof text, "Failed: %s", r == OVER ? "disk or folder is full" : "disk error");
  SettingsSay(text);
}

/* ======================== keys ============================================ */
static u8 Turn(u8 v, int d, u8 n) { return (u8)((v+n+d)%n); }
static s32 LimitStep(s32 v)
{
  u32 step = 10, a = v < 0 ? 0u-(u32)v : (u32)v;
  if(gMeas == M_DUTY) return 5;
  if(gMeas != M_FREQ) return (s32)(MicroVolts(gCh)/4);         /* a tenth of a division */
  while(a >= step*1000 && step < 1000000) step *= 10;
  return (s32)step;
}
static void Limit(u8 high, int d)           /* d = 0: take the present reading */
{
  s32 *v = high ? &gLim.hi : &gLim.lo;
  if(*v == (high ? NO_HIGH : NO_LOW) || !d){
    if(!(gValid >> gMeas & 1)){ SettingsSay("No reading to start from"); return; }
    *v = gVal[gMeas];
  } else {
    int64_t n = (int64_t)*v+(int64_t)LimitStep(*v)*d*(~nKeySt & K4 ? 10 : 1);
    *v = (s32)(n > INT32_MAX-1 ? INT32_MAX-1 : n < INT32_MIN+1 ? INT32_MIN+1 : n);
    if(gMeas >= M_RMS && *v < 0) *v = 0;
  }
  if(gLim.lo != NO_LOW && gLim.hi != NO_HIGH && gLim.lo > gLim.hi) *v = high ? gLim.lo : gLim.hi;
  an_limit_set(&gLim, gLim.lo, gLim.hi);
  gNote = 0;
}
static u8 SetTime(int tim)
{
  if(gHold || Menu[RUN].Val == HOLD){ SettingsSay("On hold: press K1 first"); return 0; }
  *TimeOf() = (u8)(tim < 0 ? 0 : tim > _100nS ? _100nS : tim);
  Forget();
  return 1;
}
static void SetChannel(u8 ch)
{
  if(ViewNo == VW_PULSE) gLine = ch & 3;
  else if(ViewNo == VW_TREND) gLogCh = ch & 1;
  else gCh = ch & 1;
  if(ViewNo == VW_LIMIT) an_limit_set(&gLim, NO_LOW, NO_HIGH);
  Forget();
  if(ViewNo == VW_TREND) TrendPause();
}
static void Edit(int d)
{
  u8 f = FIELDS[ViewNo][gField];
  if(gTrend.len && (f == F_LOGCH || f == F_LOGMEAS || f == F_EVERY)){ SettingsSay("Clear the log to change this"); return; }
  switch(f){
    case F_VIEW:   Select((u8)(1+Turn((u8)(ViewNo-1), d, VW_END-1))); return;
    case F_CH:     SetChannel(gCh ^ 1); return;
    case F_LOGCH:  SetChannel(gLogCh ^ 1); break;
    case F_LINE:   SetChannel(Turn(gLine, d, 4)); return;
    case F_TIME:   SetTime(*TimeOf()+d); return;
    case F_RANGE:  gRange = Turn(gRange, d, 3); Forget(); return;
    case F_FRAMES: gFrames = Turn(gFrames, d, 3); gPlotSum = 0; return;
    case F_MODE:   gMode = Turn(gMode, d, 5); Forget(); return;
    case F_SHOW:   gShow = Turn(gShow, d, M_N); gNote = 0; gHeld = 0; return;
    case F_LOGMEAS: gLogMeas = Turn(gLogMeas, d, M_N); break;
    case F_EVERY:  gEvery = Turn(gEvery, d, N_OF(EVERY)); break;
    case F_LOG:    gLogAct ^= 1; return;
    case F_MEAS:   gMeas = Turn(gMeas, d, M_N); an_limit_set(&gLim, NO_LOW, NO_HIGH); gNote = 0; gHeld = 0; return;
    case F_LOW:    Limit(0, d); return;
    case F_HIGH:   Limit(1, d); return;
    case F_BEEP:   gBeep = Turn(gBeep, d, 3); return;
    case F_KIND:   gKind ^= 1; gHold = 0; gPulseTim = gKind ? _1mS : _500uS; Forget(); return;
    case F_EDGE:   gEdge ^= 1; Forget(); return;
    case F_RES:    gRes = Turn(gRes, d, N_OF(OHMS)); return;
  }
  TrendClear();                             /* the empty log follows its settings */
}
static void Press(void)
{
  u8 f = FIELDS[ViewNo][gField];
  switch(ViewNo){
    case VW_FFT: case VW_METER: SetChannel(gCh ^ 1); break;
    case VW_PULSE: SetChannel(Turn(gLine, 1, 4)); break;
    case VW_TREND: if(f == F_LOG) TrendKey(); break;
    case VW_LIMIT:
      if(f == F_LOW || f == F_HIGH) Limit(f == F_HIGH, 0);
      else an_limit_set(&gLim, gLim.lo, gLim.hi);
    break;
    default: gHold = 0; Forget();
  }
}
void ViewsKeys(u16 act)
{
  u8 n = Fields();
  if(act & (K1_ACTn | K2_ACTn | K3_ACTn | ENCDBIT)) SettingsSay("");
  if(act & K2_ACTn){ SettingsBack(); return; }
  if(act & K3_ACTn) Press();                /* one key, one action */
  else if(act & K1_ACTn){
    if(Menu[RUN].Val == HOLD){ Menu[RUN].Val = SMPL; Menu[RUN].Flg |= UPDT; gHold = 0; }
    else gHold ^= 1;
    gHeld = 0;
    if(!gHold && !Trace()) gArmed = 0;
    if(!gHold && ViewNo == VW_TREND) TrendPause();
  } else if(act & (ENCD_2p | ENCD_2n)){
    gField = Turn(gField, act & ENCD_2p ? 1 : -1, n);
    if(gField < gFirst) gFirst = gField;
    if(gField > gFirst+3) gFirst = (u8)(gField-3);
  } else if(act & (ENCD_1p | ENCD_1n)) Edit(act & ENCD_1n ? 1 : -1);
}

/* ======================== in and out ====================================== */
const char *ViewsName(void) { return NAME[ViewNo]; }
void ViewsStep(int delta) { ViewNo = (u8)(1+Turn((u8)(ViewNo-1), delta, VW_END-1)); }
void ViewsEnter(void)
{
  gTim = (u8)Menu[TIM].Val;
  gRecTim = gTim;
  gForeign = 0;
  gLook = 0xFF;
  Hw.pClrScrn(BLK);
  Select(ViewNo);
  if(gLastView == ViewNo){ gField = gLastField; gFirst = gField > 3 ? (u8)(gField-3) : 0; }
  ViewsDraw();
}
void ViewsLeave(void) { ViewsYield(); gHold = 0; gLastView = ViewNo; gLastField = gField;
  gLogAct = 0;                              /* never come back to a key that wipes the log */
}

/* ======================== the PC ========================================== */
u8 ViewsRemoteOk(u8 op)                     /* the disk stays with the key on the scope */
{
  return !(op == 2 && ViewNo == VW_TREND);
}
/* These views capture for themselves: Track[] and the readings made from it are old. */
u8 ViewsOwnCapture(void) { return SettingsIsView() && ViewNo != VW_XY && ViewNo != VW_KEEP; }
u8 ViewsRemote(int n, int ch, int tim)
{
  if(n < 0 || n >= VW_END || ch > (n == VW_PULSE ? 3 : 1) || tim > _100nS) return 0;
  if((ch >= 0 && (n == VW_XY || n == VW_KEEP || n == VW_RC)) || (tim >= 0 && (n == VW_XY || n == VW_KEEP))) return 0;
  if(n == VW_NONE){ if(SettingsIsView()) SettingsShowPage(0); return 1; }
  if(n == VW_TREND && ch >= 0 && ch != gLogCh && gTrend.len) return 0;
  if(tim >= 0 && (Menu[RUN].Val == HOLD || (gHold && SettingsIsView() && ViewNo == n))) return 0;
  if(!SettingsIsView()){ ViewNo = (u8)n; gLastView = VW_NONE; SettingsEnterView(0); }
  else if(ViewNo != n) Select((u8)n);
  if(ch >= 0 && ch != Source()) SetChannel((u8)ch);
  if(tim >= 0 && tim != *TimeOf()) return SetTime(tim);
  return 1;
}
u16 ViewsText(char *out, u16 max)
{
  Panel p;
  char  v[16];
  u16   n;
  if(!SettingsIsView()) return (u16)snprintf(out, max, "view=none\n");
  Describe(&p);
  Rate(v, sizeof v);
  n = (u16)snprintf(out, max, "view=%s\nstate=%s\nready=%u\nrate=%s\nnote=%s\n", NAME[ViewNo], State(), gReady, v, gNote ? gNote : "");
  if(!Trace()) n += (u16)snprintf(out+n, max-n, "input=%s\n", LINE[Source()]);
  if(p.label[0]) n += (u16)snprintf(out+n, max-n, "%s=%s\n", p.label, p.big);
  for(u8 i = 0; i < p.n; i++)
    if(strcmp(p.it[i].label, p.label)) n += (u16)snprintf(out+n, max-n, "%s=%s\n", p.it[i].label, p.it[i].value);
  if(ViewNo == VW_TREND) n += (u16)snprintf(out+n, max-n, "Reading=%s\nPoints=%u\nEvery_s=%u\n", MEAS[gLogMeas], gTrend.len, EVERY[gEvery]);
  return n;
}
/********************************* END OF FILE ********************************/
