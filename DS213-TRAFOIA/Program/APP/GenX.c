/********************* DS213 two-fold-scope project addition *******************
  GenX.c - extra generator modes and OUT OFF. The sums are in GenMath.c.

  Hardware used, nothing else:
    TIM2 CH3 -> PA2          square, servo, pulse, burst, IR carrier
    TIM7 + DMA2 channel 4    -> DAC channel 1 (PA4), as the BIOS set it up
    DMA1 channel 2           TIM2 update -> CCR3: counts burst cycles
    USART2 transmitter + DMA1 channel 7 -> PA2     (receiver, CTS, RTS, CK stay off)
    TIM6 + TIM6_IRQHandler   sweep steps, IR gating, UART repeat. No other user.
    PE2                      output switch, 1 = PA2

  The BIOS polarity makes PA2 high while count < CCR3, so a stopped timer at count 0
  sits high. No mode here stops the timer: CCR3 = 0 is the idle level, always low.
*******************************************************************************/
#include "Sys.h"
#include "DS213Bios.h"
#include "UserFiles.h"
#include "UserDisk.h"
#include "GenX.h"
#include "GenMath.h"

extern u16 WfBuf[GM_BUF];

enum { PATH_NONE, PATH_ANALOG, PATH_DIGITAL };

typedef struct { const char *name; s32 lo, hi, def; const char *unit; } par_t;
static const par_t PAR[GXP_N] = {
  [GXP_FREQ]   = { "Frequency", 1, 8000000, 1000, "Hz" },
  [GXP_DUTY]   = { "Duty", 1, 99, 50, "%" },
  [GXP_AMP]    = { "Amplitude", 0, 2600, 2600, "mVpp" },
  [GXP_MID]    = { "Offset", GM_MV_LO, GM_MV_HI, 1500, "mV" },
  [GXP_SERVO]  = { "Pulse", 500, 2500, 1500, "us" },
  [GXP_WIDTH]  = { "Width", 1, 1000000, 100, "us" },
  [GXP_COUNT]  = { "Cycles", 1, GM_BUF - 1, 10, "" },
  [GXP_STOP]   = { "Stop", 1, 20000, 10000, "Hz" },
  [GXP_TIME]   = { "Time", 10, 600000, 1000, "ms" },
  [GXP_LOG]    = { "Log", 0, 1, 1, "" },
  [GXP_MOD]    = { "Modulation", 1, 10000, 100, "Hz" },
  [GXP_DEPTH]  = { "Depth", 0, 100, 50, "%" },
  [GXP_DEV]    = { "Deviation", 1, 19999, 200, "Hz" },
  [GXP_CHAN]   = { "Channel", 0, 1, 0, "" },
  [GXP_RATE]   = { "Repeats", 0, 2777, 0, "Hz" },          /* 0 = as captured */
  [GXP_BAUD]   = { "Baud", 600, 1000000, 9600, "" },
  [GXP_GAP]    = { "Repeat gap", 0, 5000, 0, "ms" },       /* 0 = send once   */
  [GXP_ADDR]   = { "Address", 0, 65535, 0, "" },
  [GXP_CMD]    = { "Command", 0, 255, 0, "" },
  [GXP_REPEAT] = { "Repeat", 0, 1, 0, "" },
};

#define NO GXP_N
typedef struct { const char *name; s32 top; u8 need, par[6]; } genmode_t;
static const genmode_t MODE[GXM_N] = {                       /* top = highest GXP_FREQ */
  [GXM_NORMAL] = { "ON",    0, 0, { NO } },
  [GXM_OFF]    = { "OFF",   0, 0, { NO } },
  [GXM_SQR]    = { "SQR",   8000000, 1, { GXP_FREQ, GXP_DUTY, NO } },
  [GXM_SINE]   = { "SINE",  50000, 1, { GXP_FREQ, GXP_AMP, GXP_MID, NO } },
  [GXM_TRI]    = { "TRI",   50000, 1, { GXP_FREQ, GXP_AMP, GXP_MID, NO } },
  [GXM_SAW]    = { "SAW",   50000, 1, { GXP_FREQ, GXP_AMP, GXP_MID, NO } },
  [GXM_USER]   = { "USER",  50000, 1, { GXP_FREQ, GXP_AMP, GXP_MID, NO } },
  [GXM_NOISE]  = { "NOISE", 50000, 1, { GXP_FREQ, GXP_AMP, GXP_MID, NO } },
  [GXM_DC]     = { "DC",    0, 1, { GXP_MID, NO } },
  [GXM_SERVO]  = { "SERVO", 0, 1, { GXP_SERVO, NO } },
  [GXM_PULSE]  = { "PULSE", 0, 1, { GXP_WIDTH, NO } },
  [GXM_BURST]  = { "BURST", 1000000, 2, { GXP_FREQ, GXP_COUNT, GXP_DUTY, NO } },
  [GXM_SWEEP]  = { "SWEEP", 20000, 3, { GXP_FREQ, GXP_STOP, GXP_TIME, GXP_LOG, GXP_AMP, GXP_MID } },
  [GXM_AM]     = { "AM",    20000, 2, { GXP_FREQ, GXP_MOD, GXP_DEPTH, GXP_AMP, GXP_MID, NO } },
  [GXM_FM]     = { "FM",    20000, 3, { GXP_FREQ, GXP_MOD, GXP_DEV, GXP_AMP, GXP_MID, NO } },
  [GXM_TRACE]  = { "TRACE", 0, 1, { GXP_CHAN, GXP_RATE, GXP_AMP, GXP_MID, NO } },
  [GXM_UART]   = { "UART",  0, 2, { GXP_BAUD, GXP_GAP, NO } },
  [GXM_IR]     = { "IR",    0, 2, { GXP_ADDR, GXP_CMD, GXP_REPEAT, NO } },
};

static s32 gPar[GXP_N];                                    /* as the cards show them */
static s32 gRun[GXP_N];                                    /* as the mode in use has them */
static u8  gText[GENX_TEXT];
static volatile u8 gMode;                                  /* GXM_*, read by TIM6     */
static u8  gTextN, gPath, gRelease, gNotice, gLoaded, gSnapOut, gSnapFrq;
static u16 gPoints, gDuty, gLo, gHi;
static u32 gFreq, gExtra;                                  /* what is really sent    */
static u32 gDone, gRnd;                                    /* one-shot ends (ms), noise */
static volatile u32 gStep;                                 /* TIM6: sweep step, IR segment */
static GmSweep gSweep;

/* ------------------------------------------------------------- hardware --- */
/* Another BIOS may wire the generator differently: then no register is touched here. */
static u8 HwKnown(void)
{
  return (u32)Hw.pFout_TIM_PSC == 0x40000028 && (u32)Hw.pFout_DMA_PSC == 0x40001428 &&
         (u32)Hw.pFout_DMA_CNT == 0x40020448 && (u32)Hw.pFout_mV_DAC == 0x40007408;
}

static void PinMode(GPIO_TypeDef *port, u32 pin, u32 mode)
{
  port->CRL = (port->CRL & ~(0xFu << (pin * 4))) | (mode << (pin * 4));
}

/* OUT open: PA2 floating with the switch on it, DAC off. Drives nothing on the way. */
static void PinsOff(void)
{
  RCC->APB2ENR |= RCC_APB2Periph_GPIOA | RCC_APB2Periph_GPIOE;
  GPIOE->BSRR = GPIO_Pin_2;                                /* PA2 floats while the DAC has OUT */
  PinMode(GPIOA, 2, 4);                                    /* floating input         */
  PinMode(GPIOE, 2, 3);                                    /* push-pull, 50 MHz      */
  DAC->CR &= ~DAC_CR_EN1;
  PinMode(GPIOA, 4, 4);
  gPath = PATH_NONE;
}

/* Stop everything this file ever starts, and hand TIM2 back to the pin. */
static void Quiet(void)
{
  NVIC_DisableIRQ(TIM6_IRQn);
  RCC->APB1ENR |= RCC_APB1Periph_TIM6 | RCC_APB1Periph_USART2;
  RCC->AHBENR  |= RCC_AHBPeriph_DMA1;
  TIM6->CR1 = 0; TIM6->DIER = 0; TIM6->SR = 0;
  NVIC_ClearPendingIRQ(TIM6_IRQn);
  DMA1_Channel2->CCR = 0;
  DMA1_Channel7->CCR = 0;
  USART2->CR1 = 0; USART2->CR3 = 0;
  RCC->APB1ENR &= ~(u32)RCC_APB1Periph_USART2;            /* a clocked USART2 keeps PA2 from TIM2 */
  TIM2->DIER = 0;
  TIM2->CCER |= TIM_CCER_CC3E | TIM_CCER_CC3P;
  TIM7->CR1 &= (u16)~TIM_CR1_UDIS;
}

/* TIM2 running with its output low. PA2 is still disconnected. */
static void TimerLow(u32 psc, u32 count)
{
  TIM2->CR1 &= (u16)~(TIM_CR1_CEN | TIM_CR1_UDIS);
  TIM2->DIER = 0;
  TIM2->PSC = (u16)(psc - 1); TIM2->ARR = (u16)(count - 1); TIM2->CCR3 = 0;
  TIM2->EGR = TIM_EGR_UG;                                  /* loads them, count = 0  */
}

/* Overflow on the next count, so that the first cycle starts now, whole. */
static void TimerGo(void)
{
  TIM2->CNT = TIM2->ARR;
  TIM2->CR1 |= TIM_CR1_CEN;
}

static void ToDigital(void)
{
  Hw.pFout_DMA(DISABLE);
  Hw.pDevInit(SO_DGTL);
  gPath = PATH_DIGITAL;
}

static void Tim6Start(u32 psc, u32 count)
{
  TIM6->PSC = (u16)(psc - 1); TIM6->ARR = (u16)(count - 1);
  TIM6->EGR = TIM_EGR_UG;
  TIM6->SR = 0;
  TIM6->DIER = TIM_DIER_UIE;
  NVIC_SetPriority(TIM6_IRQn, 4);                          /* above USB and SysTick  */
  NVIC_EnableIRQ(TIM6_IRQn);
  TIM6->CR1 = TIM_CR1_CEN;
}

static void UartSend(void)
{
  DMA1_Channel7->CCR = 0;
  DMA1_Channel7->CNDTR = gTextN;
  DMA1_Channel7->CCR = DMA_CCR7_MINC | DMA_CCR7_DIR | DMA_CCR7_EN;
}

void TIM6_IRQHandler(void)
{
  TIM6->SR = 0;
  if (gMode == GXM_SWEEP) {
    u16 psc, arr;
    u32 k = gStep + 1;
    if (k >= gSweep.steps) k = 0;
    gStep = k;
    GmSweepTimer(&gSweep, k, &psc, &arr);
    TIM7->CR1 |= TIM_CR1_UDIS;                             /* both or neither        */
    TIM7->PSC = psc; TIM7->ARR = arr;
    TIM7->CR1 &= (u16)~TIM_CR1_UDIS;
  } else if (gMode == GXM_IR) {
    u32 k = gStep;
    if (k > GM_NEC_SEGS) {                                 /* the gap is over        */
      if (!gPar[GXP_REPEAT]) { TIM6->CR1 = 0; return; }
      k = 0;
    }
    TIM2->CCR3 = (k < GM_NEC_SEGS && !(k & 1)) ? (TIM2->ARR + 1u) / 3 : 0;
    TIM6->ARR = (u16)((k < GM_NEC_SEGS ? GmNecSegment(gExtra, k) : 40000) - 1);
    gStep = k + 1;
  } else if (gMode == GXM_UART && gPar[GXP_GAP]) {
    UartSend();
  } else TIM6->CR1 = 0;
}

/* ---------------------------------------------------------------- modes --- */
static void Load(void)
{
  u32 i;
  if (gLoaded) return;
  gLoaded = 1;
  for (i = 0; i < GXP_N; i++) gPar[i] = PAR[i].def;
  memcpy(gText, "DS213\r\n", gTextN = 7);
}

static void Snap(void) { gSnapOut = (u8)Menu[OUT].Val; gSnapFrq = (u8)Menu[FRQ].Val; gRelease = 0; }

static void Report(u32 freq, u32 duty, u32 extra)
{
  gFreq = freq; gDuty = (u16)duty; gExtra = extra;
  if (gPath == PATH_DIGITAL) { gLo = 0; gHi = 3000; }
}

static void Range(u32 n)                                   /* mV span of the table   */
{
  u32 i, lo = 4095, hi = 0;
  for (i = 0; i < n; i++) { if (WfBuf[i] < lo) lo = WfBuf[i]; if (WfBuf[i] > hi) hi = WfBuf[i]; }
  gLo = (u16)GmMilliVolt((u16)lo); gHi = (u16)GmMilliVolt((u16)hi);
}

static void NoiseFill(u32 n)
{
  u32 i;
  if (!gRnd) gRnd = 0x2545F491;
  for (i = 0; i < n; i++) {
    gRnd ^= gRnd << 13; gRnd ^= gRnd >> 17; gRnd ^= gRnd << 5;
    WfBuf[i] = GmCode((s32)(gRnd % 65535) - 32767, gPar[GXP_AMP], gPar[GXP_MID]);
  }
}

/* Take the DAC table away from the DMA. The output holds its last value. */
static void AnalogHold(void)
{
  Hw.pFout_DMA(DISABLE);
  if (gPath != PATH_ANALOG) PinsOff();
  Quiet();
}

static void AnalogRun(u32 n, const GmTimer *t)
{
  gPoints = (u16)n;
  *Hw.pFout_mV_DAC = WfBuf[0];
  if (gPath != PATH_ANALOG) { Hw.pDevInit(SO_ANLG); gPath = PATH_ANALOG; }
  if (!t) return;                                          /* DC                     */
  TIM7->PSC = (u16)(t->psc - 1); TIM7->ARR = (u16)(t->count - 1);
  TIM7->EGR = TIM_EGR_UG;
  *Hw.pFout_DMA_CNT = n;
  *Hw.pFout_DMA_CMA = (u32)WfBuf;
  Hw.pFout_DMA(ENABLE);
}

static u8 StartAnalog(u8 mode)
{
  GmTimer t;
  u32 f = gPar[GXP_FREQ], amp = gPar[GXP_AMP], mid = gPar[GXP_MID], n, i, cycles = 1, clocks;
  if (mode == GXM_AM || mode == GXM_FM) {
    u32 dev = mode == GXM_FM ? (u32)gPar[GXP_DEV] : 0;
    if (!GmModPlan(f, gPar[GXP_MOD], dev, &cycles, &n, &t)) return GXE_FIT;
  } else if (mode == GXM_TRACE) {
    u32 ch = gPar[GXP_CHAN];
    n = GM_BUF;
    for (i = 0; i < n && Track[ch + i * 4] == 255; i++) {}
    if (i == n) return GXE_NOTRACE;
    if (gPar[GXP_RATE]) GmTimerFor(GM_CLOCK, gPar[GXP_RATE] * n, 2, GM_MIN_SAMPLE, &t);
    else                GmTimerFor(GmTraceClocks(Menu[TIM].Val), 1, 2, GM_MIN_SAMPLE, &t);
  } else if (mode == GXM_SWEEP) {
    u32 top = f > (u32)gPar[GXP_STOP] ? f : (u32)gPar[GXP_STOP];
    n = 1000000u / top;
    if (n > 100) n = 100;
    GmTimerFor(GM_CLOCK, f * n, 2, GM_MIN_SAMPLE, &t);
  } else if (mode == GXM_DC) {
    n = 1;
  } else n = GmAnalogPlan(f, &t);

  AnalogHold();
  gMode = mode;
  if (mode == GXM_DC) {
    WfBuf[0] = GmLevel(gPar[GXP_MID]);
    AnalogRun(1, 0);
    Range(1); Report(0, 0, 0);
    return GXE_OK;
  }
  if (mode == GXM_NOISE) NoiseFill(n);
  else if (mode == GXM_TRACE) GmTrace(&Track[gPar[GXP_CHAN]], 4, n, WfBuf, amp, mid);
  else for (i = 0; i < n; i++) {
    u16 ph = (u16)(i * 65536u / n);
    s32 v = mode == GXM_AM ? GmAm(i, n, cycles, gPar[GXP_DEPTH])
          : mode == GXM_FM ? GmFm(i, n, cycles, f, gPar[GXP_DEV])
          : mode == GXM_USER ? GmUser(UserWave, WAVE_LEN, ph, DAC_LO, DAC_HI)
          : GmShape(mode == GXM_TRI ? GM_TRI : mode == GXM_SAW ? GM_SAW : GM_SINE, ph);
    WfBuf[i] = GmCode(v, amp, mid);
  }
  Range(n);
  AnalogRun(n, &t);
  clocks = t.psc * t.count * n;
  Report(GmCentiHz(clocks, cycles), 0, cycles > 1 ? GmCentiHz(clocks, 1) : 0);
  if (mode == GXM_SWEEP) {
    GmSweepInit(&gSweep, f, gPar[GXP_STOP], gPar[GXP_TIME], gPar[GXP_LOG], n);
    gStep = 0;
    gExtra = (u32)gPar[GXP_STOP] * 100;
    Tim6Start(72, 1000);                                   /* one step per ms        */
  }
  return GXE_OK;
}

static void StartSquare(u8 mode)
{
  GmTimer t = { 72, 20000, 0 };                            /* servo: 1 us, 50 Hz     */
  u32 high = gPar[GXP_SERVO], old = (TIM2->PSC + 1u) * (TIM2->ARR + 1u);
  if (mode == GXM_SQR) {
    GmTimerFor(GM_CLOCK, gPar[GXP_FREQ], 2 * GM_MIN_EDGE, 2 * GM_MIN_EDGE, &t);
    high = GmDuty(t.count, gPar[GXP_DUTY]);
  }
  if (gMode == mode && gPath == PATH_DIGITAL) {            /* running: next cycle changes */
    TIM2->CR1 |= TIM_CR1_UDIS;
    TIM2->PSC = (u16)(t.psc - 1); TIM2->ARR = (u16)(t.count - 1); TIM2->CCR3 = (u16)high;
    TIM2->CR1 &= (u16)~TIM_CR1_UDIS;
    if (mode == GXM_SQR && old > GM_CLOCK / 20) TIM2->EGR = TIM_EGR_UG;   /* do not wait a second */
  } else {
    PinsOff(); Quiet();
    TimerLow(t.psc, t.count);
    ToDigital();
    gMode = mode;
    TIM2->CCR3 = (u16)high;
    TimerGo();
  }
  Report(GmCentiHz(t.psc * t.count, 1), high * 1000 / t.count, mode == GXM_SERVO ? high : 0);
}

/* Cycle k runs with the CCR3 value loaded during cycle k-1; the last value is 0 = low. */
static u8 StartBurst(u8 mode)
{
  GmTimer t;
  u32 high, n = 1, i;
  if (mode == GXM_PULSE) GmPulsePlan(gPar[GXP_WIDTH], &t, &high);
  else {
    n = gPar[GXP_COUNT];
    GmTimerFor(GM_CLOCK, gPar[GXP_FREQ], 2 * GM_MIN_EDGE, 2 * GM_MIN_EDGE, &t);
    high = GmDuty(t.count, gPar[GXP_DUTY]);
  }
  if (gPath != PATH_DIGITAL || gMode == GXM_UART) PinsOff();
  Hw.pFout_DMA(DISABLE);
  Quiet();
  TimerLow(t.psc, t.count);
  if (gPath != PATH_DIGITAL) ToDigital();                  /* low from the start     */
  gMode = mode;
  for (i = 0; i < n; i++) WfBuf[i] = (u16)high;
  WfBuf[n] = 0;
  DMA1_Channel2->CPAR = (u32)&TIM2->CCR3;
  DMA1_Channel2->CMAR = (u32)WfBuf;
  DMA1_Channel2->CNDTR = n + 1;
  DMA1_Channel2->CCR = DMA_CCR2_PL | DMA_CCR2_MSIZE_0 | DMA_CCR2_PSIZE_0 | DMA_CCR2_MINC | DMA_CCR2_DIR | DMA_CCR2_EN;
  TIM2->DIER = TIM_DIER_UDE;
  for (i = 0; i < 20; i++) (void)DMA1_Channel2->CNDTR;     /* a left-over request would run now */
  if (DMA1_Channel2->CNDTR == n + 1) TIM2->EGR = TIM_EGR_UG;
  for (i = 0; i < 1000 && DMA1_Channel2->CNDTR == n + 1; i++) {}
  if (DMA1_Channel2->CNDTR != n) { GenXOff(); return GXE_HARDWARE; }
  TimerGo();
  Report(mode == GXM_PULSE ? 0 : GmCentiHz(t.psc * t.count, 1), mode == GXM_PULSE ? 0 : high * 1000 / t.count,
         mode == GXM_PULSE ? (u32)((u64)high * t.psc * 1000 / 72) : n);
  gDone = SysMillis() + (n + 1) * 100000u / GmCentiHz(t.psc * t.count, 1) + 2;
  return GXE_OK;
}

static u8 StartUart(void)
{
  u32 brr = (36000000u + gPar[GXP_BAUD] / 2) / gPar[GXP_BAUD], baud = (36000000u + brr / 2) / brr;
  u32 ms10 = (gTextN + 1) * 100000u / baud + 2;            /* idle frame and message, 0.1 ms */
  if (!gTextN) return GXE_TEXT;
  if (AFIO->MAPR & AFIO_MAPR_USART2_REMAP) return GXE_HARDWARE;
  if ((RCC->CFGR & RCC_CFGR_PPRE1) != RCC_CFGR_PPRE1_DIV2) return GXE_HARDWARE;    /* 36 MHz */
  PinsOff(); Quiet();
  gMode = GXM_UART;
  TIM2->CCER &= (u16)~TIM_CCER_CC3E;
  RCC->APB1ENR |= RCC_APB1Periph_USART2;
  USART2->CR2 = 0;
  USART2->BRR = (u16)brr;
  USART2->CR3 = USART_CR3_DMAT;
  USART2->CR1 = USART_CR1_UE | USART_CR1_TE;               /* transmitter only: idles high */
  ToDigital();
  DMA1_Channel7->CPAR = (u32)&USART2->DR;
  DMA1_Channel7->CMAR = (u32)gText;
  Delay_mS(2);                                             /* one idle character or more */
  UartSend();
  if (gPar[GXP_GAP]) Tim6Start(7200, ms10 + gPar[GXP_GAP] * 10);
  Report(0, 0, baud);
  gDone = SysMillis() + ms10 / 10 + 2;
  return GXE_OK;
}

static void StartIr(void)
{
  PinsOff(); Quiet();
  TimerLow(1, 1895);                                       /* 37.995 kHz             */
  ToDigital();
  TIM2->CR1 |= TIM_CR1_CEN;
  gMode = GXM_IR;
  gStep = 0;
  Report(GmCentiHz(1895, 1), 333, GmNecCode(gPar[GXP_ADDR], gPar[GXP_CMD]));
  Tim6Start(72, 100);
}

static u8 Launch(u8 mode)
{
  switch (mode) {
    case GXM_SQR: case GXM_SERVO:   StartSquare(mode); return GXE_OK;
    case GXM_PULSE: case GXM_BURST: return StartBurst(mode);
    case GXM_UART:                  return StartUart();
    case GXM_IR:                    StartIr(); return GXE_OK;
  }
  return StartAnalog(mode);
}

static u8 OneShot(u8 mode)
{
  return mode == GXM_PULSE || mode == GXM_BURST || (mode == GXM_UART && !gPar[GXP_GAP]) ||
         (mode == GXM_IR && !gPar[GXP_REPEAT]);
}

/* -------------------------------------------------------------- the API --- */
u8 GenXMode(void)  { return gMode; }
u8 GenXIsOff(void) { return gMode == GXM_OFF; }

u8 GenXBusy(void)
{
  if (!OneShot(gMode)) return 0;
  if (gMode == GXM_IR) return (TIM6->CR1 & TIM_CR1_CEN) != 0;
  return (s32)(gDone - SysMillis()) > 0;
}

u8 GenXStart(u8 mode)
{
  u8 was = gMode, err;
  Load();
  if (mode >= GXM_N) return GXE_MODE;
  if (mode == GXM_OFF)    { GenXOff(); return GXE_OK; }
  if (mode == GXM_NORMAL) { GenXOn();  return GXE_OK; }
  if (!HwKnown()) return GXE_HARDWARE;
  if (GenXBusy()) return GXE_BUSY;
  if (MODE[mode].top && gPar[GXP_FREQ] > MODE[mode].top) return GXE_RANGE;
  if ((err = Launch(mode)) != GXE_OK) return err;
  memcpy(gRun, gPar, sizeof gRun);
  Snap();
  if (was == GXM_OFF || was == GXM_NORMAL) gNotice = 1;
  return GXE_OK;
}

u8 GenXFire(void) { return OneShot(gMode) ? GenXStart(gMode) : GXE_MODE; }

void GenXOff(void)
{
  if (HwKnown()) {
    PinsOff();
    Quiet();
    Hw.pFout_DMA(DISABLE);
  } else {                                                 /* unknown board: hold it low */
    *Hw.pFout_TIM_CCR = 0;
    Hw.pDevInit(SO_DGTL);
  }
  gMode = GXM_OFF;
  Snap();
}

/* Give the timers back as the BIOS set them; the caller runs GenApply(). */
static void End(void)
{
  if (HwKnown()) {
    PinsOff();
    Quiet();
    Hw.pFout_DMA(DISABLE);
    TimerLow(72, 1000);
    TIM2->CCR3 = 500;
    TIM2->CR1 |= TIM_CR1_CEN;
    TIM7->PSC = 19; TIM7->ARR = 99; TIM7->EGR = TIM_EGR_UG;
  }
  gMode = GXM_NORMAL;
  gRelease = 0;
}

void GenXRelease(void) { gRelease = 1; }
void GenXOn(void) { if (gMode != GXM_NORMAL) { gRelease = 1; GenApply(); } }

s32 GenXGet(u8 par) { Load(); return par < GXP_N ? gPar[par] : 0; }

u8 GenXUses(u8 mode, u8 nth) { return mode < GXM_N && nth < 6 ? MODE[mode].par[nth] : GXP_N; }

u8 GenXPut(u8 par, s32 value)
{
  s32 old;
  u8 i, use = GXP_N, err;
  Load();
  if (par >= GXP_N) return GXE_MODE;
  if (value < PAR[par].lo || value > PAR[par].hi) return GXE_RANGE;
  for (i = 0; i < 6 && (use = MODE[gMode].par[i]) != par && use != NO; i++) {}
  if (use != par) i = 6;                                   /* the mode in use has no such value */
  else memcpy(gPar, gRun, sizeof gPar);                    /* drop what was dialled for another mode */
  old = gPar[par];
  if (value == old) return GXE_OK;
  if (i < 6 && par == GXP_FREQ && value > MODE[gMode].top) return GXE_RANGE;
  if (i < 6 && GenXBusy()) return GXE_BUSY;
  gPar[par] = value;
  if (i == 6) return GXE_OK;
  if (!OneShot(gMode) && (err = Launch(gMode)) != GXE_OK) { gPar[par] = old; return err; }
  err = GXE_OK;                                            /* one-shots wait for GenXFire */
  gRun[par] = value;
  return err;
}

void GenXStep(u8 mode, u8 par, s32 steps)
{
  s32 hi, v;
  if (par >= GXP_N || mode >= GXM_N) return;
  hi = PAR[par].hi;
  if (par == GXP_FREQ && MODE[mode].top) hi = MODE[mode].top;
  Load();
  v = GmStep(mode == gMode ? gRun[par] : gPar[par], steps, PAR[par].lo, hi);
  if (mode == gMode) (void)GenXPut(par, v);
  else gPar[par] = v;                                      /* for the next start only */
}

const char *GenXModeName(u8 mode) { return mode < GXM_N ? MODE[mode].name : "?"; }
const char *GenXParName(u8 par)   { return par < GXP_N ? PAR[par].name : "?"; }

void GenXParText(u8 par, char *out, u16 room)
{
  s32 v = GenXGet(par);
  if (par >= GXP_N)          snprintf(out, room, "?");
  else if (par == GXP_CHAN)  snprintf(out, room, "CH %c", v ? 'B' : 'A');
  else if (par == GXP_LOG)   snprintf(out, room, v ? "log" : "linear");
  else if (par == GXP_REPEAT || (par == GXP_GAP && !v)) snprintf(out, room, v ? "yes" : "once");
  else if (par == GXP_RATE && !v) snprintf(out, room, "as captured");
  else snprintf(out, room, "%ld%s%s", (long)v, PAR[par].unit[0] ? " " : "", PAR[par].unit);
}

/* GEN <mode> <centi-Hz> <duty per mille> <low mV> <high mV> <extra> <busy>
   extra: burst cycles, pulse ns, servo us, baud, modulation or sweep stop centi-Hz, IR code */
void GenXStatus(char *out, u16 room)
{
  u8 on = gMode > GXM_OFF;
  snprintf(out, room, "GEN %s %lu %lu %lu %lu %lu %u", MODE[gMode].name, (unsigned long)(on ? gFreq : 0),
           (unsigned long)(on ? gDuty : 0), (unsigned long)(on ? gLo : 0), (unsigned long)(on ? gHi : 0),
           (unsigned long)(on ? gExtra : 0), (unsigned)GenXBusy());
}

u8 GenXSetText(const u8 *bytes, u8 n)
{
  Load();
  if (!n || n > GENX_TEXT) return GXE_TEXT;
  if (gMode == GXM_UART) {                                 /* the DMA reads this buffer */
    if (GenXBusy()) return GXE_BUSY;
    NVIC_DisableIRQ(TIM6_IRQn);
    DMA1_Channel7->CCR = 0;
  }
  memcpy(gText, bytes, n);
  gTextN = n;
  return gMode == GXM_UART && gPar[GXP_GAP] ? Launch(GXM_UART) : GXE_OK;
}

const char *GenXError(u8 code)
{
  static const char *const T[] = { "ok", "hardware not recognised", "mode", "range", "number", "busy",
                                   "no trace", "confirm", "does not fit", "text" };
  return code < sizeof T / sizeof T[0] ? T[code] : "?";
}

/* ---------------------------------------------------------------- hooks --- */
void GenXBoot(void)
{
  GenXOff();                                               /* first: SO_ANLG has just run */
  Load();
}

/* OUT and FRQ are flagged for redraw by many screens. Only a new value, SET or GEN ON
   counts as "turn it on"; anything else leaves an extra mode, or OFF, as it is. */
u8 GenXKeeps(void)
{
  if (gMode == GXM_NORMAL) return 0;
  if (!gRelease && Menu[OUT].Val == gSnapOut && Menu[FRQ].Val == gSnapFrq) {
    if (gMode == GXM_OFF) GenXOff();                       /* calibration may have used the DAC */
    return 1;
  }
  if (gMode == GXM_OFF) gNotice = 1;                       /* OUT comes on: say what it may feed */
  End();
  return 0;
}

u8 GenXTick(void)
{
  if (gMode != GXM_OFF && PD_Cnt == 0 && PwrDownEn && *Hw.pSt_Vin == 0) GenXOff();   /* sleep, as in Main.c */
  if (gMode == GXM_NOISE) NoiseFill(gPoints);
  return gMode != GXM_NORMAL;
}

void GenXCalibrate(void) { if (gMode > GXM_OFF) GenXOff(); }

u8 GenXNoticeDue(void) { u8 n = gNotice; gNotice = 0; return n; }

/* ON | OFF | FIRE | nothing (status) | <mode> <parameters in MODE[] order>. Left-out
   parameters take their default. UART ends with the message in hex, SERVO with a 1. */
static u8 Command(const char *p)
{
  s32 keep[GXP_N], v = 0;
  u8  text[GENX_TEXT], mode, i, err = GXE_OK;
  char name[6];
  int got, n = 0;

  Load();
  while (*p == ' ') p++;
  if (!*p) return GXE_OK;
  for (i = 0; i < sizeof name - 1 && *p && *p != ' '; ) name[i++] = *p++;
  name[i] = 0;
  if (*p && *p != ' ') return GXE_MODE;
  if (!strcmp(name, "FIRE")) return GmNumber(&p, &v) ? GXE_NUMBER : GenXFire();
  for (mode = 0; mode < GXM_N && strcmp(name, MODE[mode].name); mode++) {}
  if (mode == GXM_N) return GXE_MODE;
  if (GenXBusy() && mode > GXM_OFF) return GXE_BUSY;

  memcpy(keep, gPar, sizeof keep);
  for (i = 0; i < 6 && MODE[mode].par[i] != NO; i++) {
    u8 par = MODE[mode].par[i];
    s32 hi = par == GXP_FREQ ? MODE[mode].top : PAR[par].hi;
    v = PAR[par].def;
    got = GmNumber(&p, &v);
    if (got < 0 || (!got && i < MODE[mode].need)) { err = GXE_NUMBER; break; }
    if (v < PAR[par].lo || v > hi) { err = GXE_RANGE; break; }
    keep[par] = v;
  }
  if (!err && mode == GXM_UART) {
    n = GmHex(&p, text, GENX_TEXT);
    if (n < 1) err = GXE_TEXT;
  }
  if (!err && mode == GXM_SERVO) {
    got = GmNumber(&p, &v);
    if (got < 0) err = GXE_NUMBER;
    else if (gMode != GXM_SERVO && !(got && v == 1)) err = GXE_CONFIRM;
  }
  if (!err && GmNumber(&p, &v)) err = GXE_NUMBER;          /* anything left over     */
  if (err) return err;
  if (!HwKnown() && mode > GXM_OFF) return GXE_HARDWARE;

  if (mode > GXM_OFF) {                                    /* swap, try, swap back   */
    for (i = 0; i < GXP_N; i++) { v = gPar[i]; gPar[i] = keep[i]; keep[i] = v; }
    if (n) {
      if (gMode == GXM_UART) GenXOff();
      memcpy(gText, text, n);
      gTextN = (u8)n;
    }
  }
  err = GenXStart(mode);
  if (err && mode > GXM_OFF) memcpy(gPar, keep, sizeof keep);
  return err;
}

void GenXCommand(const char *args, char *rsp, u16 room)
{
  u8 err = Command(args);
  if (err) snprintf(rsp, room, "ERR gen %s", GenXError(err));
  else     GenXStatus(rsp, room);
}
/********************************* END OF FILE ********************************/
