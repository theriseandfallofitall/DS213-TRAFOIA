/********************* DS213 two-fold-scope project addition *******************
  Decode.c - on-device logic capture + protocol decoders (UART/SPI/I2C).

  Captures fill the FPGA's 4096-sample buffer instead of the 360-px drawn Track[],
  so there are enough samples per bit to decode serial traffic. Each sample becomes
  a logic level in gLogic[]:
     CH C / CH D  -> native 1-bit digital inputs
     CH A / CH B  -> 8-bit analog, compared with the midpoint of its own peaks

  FPGA_SmplRd(dev) returns {analog<<8 | status | digital bit}.

  DecodeMode() is a blocking screen (like the factory Correction()): it owns the
  LCD and keys until exit, then repaints the scope. UART slicing and the scrolling
  history live in SerialView.c, which is also tested on a PC.
*******************************************************************************/
#include "Sys.h"
#include "Decode.h"
#include "Control.h"
#include "SerialView.h"
#include "File.h"
#include "FAT12.h"
#include "AppDisk.h"

extern u8 FileBuf[4096];                          /* File.c */

u8  gLogic[DEC_MAX] __attribute__((aligned(4)));   /* Views.c borrows it as words */
u16 gLogicN;

/* captured peak min/max of CH A/B, for the host (DBIT) and the on-screen volts */
u8  gDbgLo[2] = { 0, 0 }, gDbgHi[2] = { 0, 0 };

extern void DisplayWaveForm(void);
extern uc32 Y_SCALE[];                            /* Menu.c: microvolts per pixel */

/* ===================== acquisition ======================================== *
   AcqArm() starts one capture and returns at once; AcqStatus() polls it and
   AcqRead*() empties the buffer. Nothing here waits, so the live view can decode
   and draw one capture while the FPGA is already filling the next.             */
#define ACQ_ANY      0xFF     /* trigger at once: the buffer fills whatever the line does */
#define ACQ_SWING    8        /* ADC counts: less than this is a steady line     */
#define ACQ_LISTEN   1500     /* ms to wait for a start bit before looking at the
                                 line itself again (level moved, wire changed)   */

/* trigger level per analog input: -1 = not measured yet */
static s16 gTrigLevel[2] = { -1, -1 };
void DecLvlReset(void) { gTrigLevel[0] = gTrigLevel[1] = -1; }

static void AcqArm(u8 ch, u8 edge, u16 t0)        /* ch 0..3 + edge 0=fall 1=rise, or ACQ_ANY */
{
  u16 run = Menu[RUN].Val, trg = Menu[TRG].Val, pre = Menu[T_0].Val;
  u8  src = Menu[V_T].Src;
  u16 vt  = Vt[ch & 1];

  Menu[RUN].Val = SMPL;                           /* SmplStart() does nothing in HOLD */
  Menu[TRG].Val = (ch < 4) ? edge : ACQ_ANY;      /* >= 8 selects TRIG_ANY            */
  Menu[T_0].Val = t0;
  if (ch < 4) Menu[V_T].Src = ch;
  if (ch < 2) Vt[ch] = (u16)gTrigLevel[ch];
  SmplStart();                                    /* the FPGA now holds all of these  */
  Vt[ch & 1] = vt;
  Menu[V_T].Src = src;
  Menu[T_0].Val = pre;
  Menu[TRG].Val = trg;
  Menu[RUN].Val = run;
}

static u8 AcqStatus(void) { return FPGA_CtrlRW(CH_A, SMPL_ST) | FPGA_CtrlRW(CH_B, SMPL_ST); }

/* Read one line only (UART): half the bus traffic of all four, and one pass. */
static u8 AcqReadLine(u8 ch)
{
  u8  dev = (ch & 1) ? B_D_CH : A_C_CH, mask = (u8)(1u << ch), lo = 255, hi = 0, st = mask;
  int up, down;
  u16 i;
  FPGA_DataWr(dev, SMPL_RPTR, 0);
  for (i = 0; i < DEC_MAX; i++) {
    u16 s = FPGA_SmplRd(dev);
    u8  v = (ch < 2) ? (u8)(s >> 8) : (u8)((s & 1) ? 255 : 0);
    if (FpgaSpiFault || (s & EMPTY)) break;
    gLogic[i] = v;
    if (v < lo) lo = v;
    if (v > hi) hi = v;
  }
  gLogicN = i;
  if (!i) return 0;
  if (ch < 2) { gDbgLo[ch] = lo; gDbgHi[ch] = hi; }
  if (hi - lo < ACQ_SWING) {                      /* steady: arm just under the idle level */
    if (ch < 2) gTrigLevel[ch] = (lo > ACQ_SWING + 4) ? (s16)(lo - ACQ_SWING) : -1;
    memset(gLogic, mask, gLogicN);
    return 0;
  }
  if (ch < 2) gTrigLevel[ch] = (s16)((lo + hi) / 2);
  up   = (lo + hi) / 2 + (hi - lo) / 8;           /* hysteresis around the midpoint        */
  down = (lo + hi) / 2 - (hi - lo) / 8;
  if (gLogic[0] < (lo + hi) / 2) st = 0;
  for (i = 0; i < gLogicN; i++) {
    if (gLogic[i] >= up) st = mask;
    else if (gLogic[i] <= down) st = 0;
    gLogic[i] = st;
  }
  return 1;
}

/* Read all four lines (SPI/I2C). Two passes: peaks, then classify. */
static u8 AcqReadAll(void)
{
  u8  lo[2] = { 255, 255 }, hi[2] = { 0, 0 }, st[2] = { 1, 1 }, pass, c;
  u16 i = 0;
  for (pass = 0; pass < 2; pass++) {
    FPGA_DataWr(A_C_CH, SMPL_RPTR, 0);
    FPGA_DataWr(B_D_CH, SMPL_RPTR, 0);
    for (i = 0; i < DEC_MAX; i++) {
      u16 s[2];
      u8  b = 0;
      s[0] = FPGA_SmplRd(A_C_CH);
      if (FpgaSpiFault) break;
      s[1] = FPGA_SmplRd(B_D_CH);
      if (FpgaSpiFault || ((s[0] | s[1]) & EMPTY)) break;
      for (c = 0; c < 2; c++) {
        u8 v = (u8)(s[c] >> 8);
        if (!pass) { if (v < lo[c]) lo[c] = v; if (v > hi[c]) hi[c] = v; continue; }
        { int mid = (lo[c] + hi[c]) / 2, m = (hi[c] - lo[c]) / 8;
          if (m < 2) m = 2;
          if (v >= mid + m) st[c] = 1; else if (v <= mid - m) st[c] = 0; }
        if (st[c])    b |= (u8)(DL_A << c);
        if (s[c] & 1) b |= (u8)(DL_C << c);
      }
      if (pass) gLogic[i] = b;
    }
  }
  gLogicN = i;
  for (c = 0; c < 2; c++) { gDbgLo[c] = lo[c]; gDbgHi[c] = hi[c]; }
  return gLogicN != 0;
}

/* ===================== decoded-byte store ================================= */
#define DEC_BYTES_MAX 512              /* a full window of two-way SPI          */
static u8  gByteVal[DEC_BYTES_MAX];   /* decoded data bytes (hex/ascii view)   */
static u8  gByteTag[DEC_BYTES_MAX];   /* per-byte marker: 0 data, see DT_* below*/
static u16 gByteN;
static u16 gLastN;                    /* bytes of the last decode that had any, for DLOG */
static u8  gLastProto;                 /* last protocol decoded (for host DLOG)  */
static const char *gMsg;              /* short status line (e.g. "no edges")   */

static u32 gLastBaud;                  /* rate of the last host decode         */

/* level of one logic line at sample i */
#define LV(i, mask)  ((gLogic[i] & (mask)) ? 1 : 0)

/* UART baud -> samples/bit, from the rate the FPGA fills the buffer at:
   sample period = (time per div / 30 px) * 1024 / BASE_KP1[TIM]                 */
static const u32 TDIV_NS[22] = {
  1000000000u, 500000000u, 200000000u, 100000000u, 50000000u, 20000000u,
  10000000u, 5000000u, 2000000u, 1000000u, 500000u, 200000u,
  100000u, 50000u, 20000u, 10000u, 5000u, 2000u, 1000u, 500u, 200u, 100u };
static const u32 BAUDS[] = { 0, 9600, 19200, 38400, 57600, 115200 };
#define NBAUD (sizeof(BAUDS) / sizeof(BAUDS[0]))
static u8  gBaudIx   = 1;               /* index into BAUDS[]; 0 = AUTO            */
static u32 gAutoBaud = 0;               /* rate AUTO settled on, 0 = none yet      */
static u8  gAutoTim  = 12;              /* AUTO alternates 100us (to 19200) / 20us */
static u16 gBadFrames;                  /* frames without a stop bit, last capture */
static u32 gHintBaud;                   /* what the shortest pulse looks like      */

static u64 SamplePs(u8 tim) { return (u64)TDIV_NS[tim] * 1000 * 1024 / (30u * BASE_KP1[tim]); }

/* samples per bit * 256; the fraction matters, 9600 baud at 200us is 15.6 */
static u32 SpbQ8(u32 baud)
{
  u16 tim = Menu[TIM].Val;
  if (tim >= 22 || !baud) return 0;
  return (u32)(256000000000000ull / baud / SamplePs((u8)tim));
}

u32 SampleFillMs(void) { return (u32)(SamplePs((u8)Menu[TIM].Val) * DEC_MAX / 1000000000u) + 1; }

/* Timebase with about 16 samples per bit: the longest window that still slices
   reliably. A longer window means fewer characters lost between captures.       */
static u8 PickTimebase(u32 baud)
{
  u16 tim = Menu[TIM].Val;
  u8  ts, best = 12;
  u32 bestd = 0xFFFFFFFF;
  for (ts = 0; ts < 22; ts++) {
    u32 q, d;
    Menu[TIM].Val = ts;
    q = SpbQ8(baud);
    if (q < 12 * 256) continue;
    d = (q > 16 * 256) ? q - 16 * 256 : 16 * 256 - q;
    if (d < bestd) { bestd = d; best = ts; }
  }
  Menu[TIM].Val = tim;
  return best;
}

/* pre-trigger depth (units of 30 px): at least 12 bit times of idle, which is
   what lets the slicer trust the first start bit                                */
static u16 PreTrigger(void)
{
  u32 q = SpbQ8(gBaudIx ? BAUDS[gBaudIx] : 9600), t0 = q * 12 / 256 / 30 + 1;
  return (u16)(t0 > 40 ? 40 : t0);
}

/* ===================== UART (async, 8N1, idle high) ======================= */
static void DecUart(u8 src, u32 spbQ8)
{
  gByteN = UartSlice(gLogic, gLogicN, src, spbQ8, gByteVal, gByteTag, DEC_BYTES_MAX, &gBadFrames);
  if (!gByteN) gMsg = LineEdges(gLogic, gLogicN, src) ? "edges but no complete frame" : "no edges";
}

/* AUTO: slice at every standard rate this timebase can resolve and keep the one
   with the most well-framed, printable bytes and the fewest rejected frames.    */
static u8 DecUartAuto(u8 src)
{
  int bestScore = -1;
  u16 bi, i;
  u32 best = 0;
  for (bi = 1; bi < NBAUD; bi++) {
    int score = 0;
    if (SpbQ8(BAUDS[bi]) < 10 * 256) continue;
    DecUart(src, SpbQ8(BAUDS[bi]));
    for (i = 0; i < gByteN; i++)
      if (gByteTag[i] == DT_DATA)
        score += (gByteVal[i] >= 0x20 && gByteVal[i] < 0x7F) || gByteVal[i] == '\n' || gByteVal[i] == '\r' ? 4 : 1;
    score -= 3 * gBadFrames;
    if (score > bestScore) { bestScore = score; best = BAUDS[bi]; }
  }
  if (!best) best = 9600;
  gMsg = 0;
  DecUart(src, SpbQ8(best));
  gAutoBaud = best;
  return bestScore > 0;
}

/* ===================== SPI (clock-driven, mode 0 default) ================== *
   Sampled on the SCLK edge; data captured MSB-first into 8-bit bytes. Both MOSI
   and (when present) MISO are decoded, tagged so the view distinguishes them.
   CS (chip-select, active low) gates sampling and frames byte boundaries.       */
static void DecSpi(u8 clk, u8 mosi, u8 miso, u8 cs)
{
  u16 i;
  u8  cnt = 0; u8 mo = 0, mi = 0;
  u8  prevClk;
  gByteN = 0;
  if (gLogicN < 4) { gMsg = "no signal"; return; }
  prevClk = LV(0, clk);
  for (i = 1; i < gLogicN && gByteN < DEC_BYTES_MAX - 1; i++) {
    if (cs && LV(i, cs)) { cnt = 0; mo = mi = 0; prevClk = LV(i, clk); continue; } /* CS idle high */
    u8 c = LV(i, clk);
    if (prevClk == 0 && c == 1) {                     /* rising edge = sample (CPOL0/CPHA0) */
      mo = (u8)((mo << 1) | LV(i, mosi));
      if (miso) mi = (u8)((mi << 1) | LV(i, miso));
      if (++cnt == 8) {
        gByteTag[gByteN] = DT_DATA; gByteVal[gByteN++] = mo;
        if (miso && gByteN < DEC_BYTES_MAX) { gByteTag[gByteN] = DT_MISO; gByteVal[gByteN++] = mi; }
        cnt = 0; mo = mi = 0;
      }
    }
    prevClk = c;
  }
  if (gByteN == 0) gMsg = "no clocks";
}

/* ===================== I2C (clock-driven) ================================== *
   START = SDA falls while SCL high; STOP = SDA rises while SCL high. Bits are
   sampled on SCL rising edges, MSB-first; every 9th bit is the ACK/NAK. The 1st
   byte after START is the address; a NAKed byte is tagged.                      */
static void DecI2c(u8 scl, u8 sda)
{
  u16 i;
  u8  inFrame = 0, cnt = 0, val = 0, isFirst = 0;
  u8  prevScl, prevSda;
  gByteN = 0;
  if (gLogicN < 4) { gMsg = "no signal"; return; }
  prevScl = LV(0, scl); prevSda = LV(0, sda);
  for (i = 1; i < gLogicN && gByteN < DEC_BYTES_MAX; i++) {
    u8 cl = LV(i, scl), da = LV(i, sda);
    if (cl == 1 && prevScl == 1) {                    /* SCL high: look for START/STOP */
      if (prevSda == 1 && da == 0) { inFrame = 1; cnt = 0; val = 0; isFirst = 1; } /* START */
      else if (prevSda == 0 && da == 1) { inFrame = 0; }                            /* STOP  */
    }
    if (inFrame && prevScl == 0 && cl == 1) {         /* SCL rising = sample a bit */
      if (cnt < 8) { val = (u8)((val << 1) | da); cnt++; }
      else {                                          /* 9th clock = ACK/NAK */
        if (gByteN < DEC_BYTES_MAX) {
          gByteTag[gByteN] = isFirst ? DT_ADDR : (da ? DT_NAK : DT_DATA);
          gByteVal[gByteN++] = val;
        }
        cnt = 0; val = 0; isFirst = 0;
      }
    }
    prevScl = cl; prevSda = da;
  }
  if (gByteN == 0) gMsg = "no start";
}

/* Exercise the real decoders with known logic levels, without driving pins.
   Each vector fits in 192 samples and can produce at most three bytes. Restore
   scratch data and the last user decode so DLOG survives the diagnostic. */
u8 DecodeSelfTest(void)
{
  u8 saved[192], val[3], tag[3], passed = 0;
  const char *msg = gMsg;
  u16 count = gByteN, samples = gLogicN;
  memcpy(saved, gLogic, sizeof saved);
  memcpy(val, gByteVal, sizeof val);
  memcpy(tag, gByteTag, sizeof tag);

  /* UART 8N1, eight samples per bit, back-to-back 'U' and 'K'. */
  memset(gLogic, DL_A, 16);
  gLogicN = 16;
  for (int k = 0; k < 2; ++k) {
    u16 bits = 0x200 | ((k ? 'K' : 'U') << 1);
    for (int b = 0; b < 10; ++b) {
      memset(gLogic + gLogicN, bits & (1 << b) ? DL_A : 0, 8);
      gLogicN += 8;
    }
  }
  DecUart(DL_A, 8 * 256);
  if (gByteN == 2 && gByteVal[0] == 'U' && gByteVal[1] == 'K') passed |= 1;

  /* Mid-byte entry can look like E6 after only two high bit-times.
     A real long idle then starts the complete U/K burst. */
  memset(gLogic, 0, 8);
  memset(gLogic+8, DL_A, 8);
  gLogicN = 16;
  for(int k = 0; k < 3; k++) {
    if(k == 1) {
      memset(gLogic+gLogicN, DL_A, 40);
      gLogicN += 40;
    }
    u16 bits = 0x200 | ((k == 0 ? 0xe6 : k == 1 ? 'U' : 'K') << 1);
    for(int b = 0; b < 10; b++) {
      memset(gLogic+gLogicN, bits & (1 << b) ? DL_A : 0, 4);
      gLogicN += 4;
    }
  }
  DecUart(DL_A, 4 * 256);
  if(gByteN != 2 || gByteVal[0] != 'U' || gByteVal[1] != 'K') passed &= (u8)~1u;

  /* SPI mode 0 with opposing data and idle high chip select. */
  gLogic[0] = DL_D;
  gLogicN = 1;
  for (int b = 7; b >= 0; --b) {
    u8 lines = (0xa5 & (1 << b)) ? DL_A : DL_B;
    gLogic[gLogicN++] = lines;
    gLogic[gLogicN++] = lines | DL_C;
  }
  gLogic[gLogicN++] = DL_D;
  DecSpi(DL_C, DL_A, DL_B, DL_D);
  if (gByteN == 2 && gByteVal[0] == 0xa5 && gByteVal[1] == 0x5a &&
      gByteTag[1] == DT_MISO) passed |= 2;

  /* I2C: START, address 0x50 write + ACK, data 0x39 + NAK, STOP. */
  gLogic[0] = DL_C | DL_D;
  gLogic[1] = DL_C;
  gLogicN = 2;
  for (int k = 0; k < 2; ++k) {
    u16 bits = k ? (0x39 << 1) | 1 : (0xa0 << 1);
    for (int b = 8; b >= 0; --b) {
      u8 line = (bits & (1 << b)) ? DL_D : 0;
      gLogic[gLogicN++] = line;
      gLogic[gLogicN++] = line | DL_C;
    }
  }
  gLogic[gLogicN++] = 0;
  gLogic[gLogicN++] = DL_C;
  gLogic[gLogicN++] = DL_C | DL_D;
  DecI2c(DL_C, DL_D);
  if (gByteN == 2 && gByteVal[0] == 0xa0 && gByteTag[0] == DT_ADDR &&
      gByteVal[1] == 0x39 && gByteTag[1] == DT_NAK) passed |= 4;
  memcpy(gLogic, saved, sizeof saved);
  memcpy(gByteVal, val, sizeof val);
  memcpy(gByteTag, tag, sizeof tag);
  gLogicN = samples;
  gByteN = count;
  gMsg = msg;
  return passed;
}

/* ===================== modal UI =========================================== */
typedef enum { P_UART, P_SPI, P_I2C, P_END } proto_t;
static const char *PNAME[P_END] = { "UART", "SPI ", "I2C " };

/* channel labels for the 4 logic lines, indexed by bit position (A=0..D=3) */
static const char *CHNAME[4] = { "A", "B", "C", "D" };
static u8 maskBit(u8 mask) { return mask == DL_A ? 0 : mask == DL_B ? 1 : mask == DL_C ? 2 : 3; }

/* ===================== capture stream ====================================== *
   Two steps repeat: listen for a start bit (or clock edge) and, when nothing came
   for ACQ_LISTEN ms, take one untriggered look at the line so its level, and any
   traffic the trigger missed, is shown instead of nothing.                       */
static u8  gStreamFree, gStreamForced, gLineLive;
static u32 gStreamT0;

static u8 StreamLine(proto_t p, u8 uartSrc) { return p == P_UART ? maskBit(uartSrc) : p == P_SPI ? 2 : 3; }

static void StreamArm(proto_t p, u8 uartSrc, u8 force)
{
  u8 ch = StreamLine(p, uartSrc);
  gStreamForced = force;
  gStreamFree = force || (ch < 2 && gTrigLevel[ch] < 0);
  if (gStreamFree) AcqArm(ACQ_ANY, 0, 1);
  else             AcqArm(ch, p == P_SPI, p == P_UART ? PreTrigger() : 4);
  gStreamT0 = SysMillis();
}

/* 1 = a capture was read and decoded (gByteN may be 0), 0 = still waiting */
static u8 StreamPoll(proto_t p, u8 uartSrc, u8 rearm)
{
  u32 el = SysMillis() - gStreamT0, fill = SampleFillMs();
  u8  st;
  if (el < 2) return 0;                                  /* let the restart settle  */
  st = AcqStatus();
  if (!(st & FULL)) {
    if (gStreamFree) { if (el < fill + fill / 4 + 60) return 0; }
    else {
      if (el < ACQ_LISTEN + ((st & TRIGG) ? fill + 60 : 0)) return 0;
      StreamArm(p, uartSrc, 1);
      return 0;
    }
  }
  gMsg = 0; gByteN = 0; gBadFrames = 0; gHintBaud = 0;
  gLineLive = (p == P_UART) ? AcqReadLine(maskBit(uartSrc)) : AcqReadAll();
  if (rearm) StreamArm(p, uartSrc, 0);                   /* fill while we decode    */

  if (p == P_UART) {
    if (!gLineLive) gMsg = "steady line, no data";
    else {
      u16 pulse = LineMinPulse(gLogic, gLogicN, uartSrc);
      if (pulse >= 5) gHintBaud = BaudFromPulse((u32)(SamplePs((u8)Menu[TIM].Val) * pulse / 1000));
      if (gBaudIx) DecUart(uartSrc, SpbQ8(BAUDS[gBaudIx]));
      else if (!DecUartAuto(uartSrc)) {                  /* try the other speed range */
        gAutoTim = (gAutoTim == 12) ? 14 : 12;
        Menu[TIM].Val = gAutoTim;
        if (rearm) StreamArm(p, uartSrc, 0);
      }
    }
  } else if (p == P_SPI) DecSpi(DL_C, DL_A, DL_B, DL_D); /* CLK=C MOSI=A MISO=B CS=D */
  else                   DecI2c(DL_C, DL_D);             /* SCL=C SDA=D              */
  if (gByteN) { gLastN = gByteN; gLastProto = (u8)p; gLastBaud = gBaudIx ? BAUDS[gBaudIx] : gAutoBaud; }
  return 1;
}

static void UartTimebase(void)
{
  Menu[TIM].Val = gBaudIx ? PickTimebase(BAUDS[gBaudIx]) : gAutoTim;
}

static u8 CleanBytes(void)
{
  u16 i;
  for (i = 0; i < gByteN; i++) if (gByteTag[i] == DT_FERR) return 0;
  return gByteN != 0;
}

/* host DDEC <proto> <baudIx> <srcBit>: one decode without the screen. Returns the
   first clean capture, or whatever the last one held after 3.5-9 s.              */
u16 DecodeOnce(u8 proto, u8 baudIx, u8 srcBit)
{
  u8  src = (u8)(1u << (srcBit & 3)), saveBaud = gBaudIx;
  u16 saveTIM = Menu[TIM].Val;
  u32 t0 = SysMillis(), limit;
  proto_t p = (proto < P_END) ? (proto_t)proto : P_UART;
  gBaudIx = (baudIx < NBAUD) ? baudIx : 0;
  DecLvlReset();
  gByteN = 0; gMsg = "no capture"; gLastN = 0; gLastProto = (u8)p;
  if (p == P_UART) UartTimebase();
  limit = SampleFillMs() * 5 / 4 + ACQ_LISTEN + 500;     /* a slow time/div needs longer */
  limit = limit < 3500 ? 3500 : limit > 9000 ? 9000 : limit;
  StreamArm(p, src, 0);
  while (SysMillis() - t0 < limit && !KeyAct && !LongKey) {
    if (StreamPoll(p, src, 0)) {
      if (CleanBytes()) break;
      if (SysMillis() - t0 >= limit - 500) break;
      StreamArm(p, src, 0);
    }
  }
  gBaudIx = saveBaud;
  Menu[TIM].Val = saveTIM;
  SmplStart();
  return gByteN;
}

/* host DBIT: one untriggered capture, that channel's raw ADC bytes */
u16 CaptureAnalog(u8 ch, u8 *out, u16 max)
{
  u16 i, n = 0;
  u8  dev = (ch == 1) ? B_D_CH : A_C_CH, lo = 255, hi = 0;
  u32 t0 = SysMillis(), wait = SampleFillMs();
  if (wait > 3000) wait = 3000;
  AcqArm(ACQ_ANY, 0, 1);
  do Delay_mS(2); while (!(AcqStatus() & FULL) && SysMillis() - t0 < wait + wait / 4 + 60);
  FPGA_DataWr(dev, SMPL_RPTR, 0);
  for (i = 0; i < DEC_MAX && n < max; i++) {
    u16 s = FPGA_SmplRd(dev);
    if (FpgaSpiFault || (s & EMPTY)) break;
    out[n] = (u8)(s >> 8);
    if (out[n] < lo) lo = out[n];
    if (out[n] > hi) hi = out[n];
    n++;
  }
  gDbgLo[ch & 1] = lo; gDbgHi[ch & 1] = hi;
  SmplStart();
  return n;
}

/* copy the last decode's raw data bytes out (host DDEC payload) */
u16 DecodeRaw(u8 *out, u16 max)
{
  u16 i, n = (gByteN > max) ? max : gByteN;
  for (i = 0; i < n; i++) out[i] = gByteVal[i];
  return n;
}

/* baud the last host decode used */
u32 DecodeBaud(void) { return gLastBaud; }
u16 TermBuffer(u8 *out, u16 max) { return ConText(out, max); }

/* ===================== decode screen ====================================== *
   A header, a status row and a scrolling history. Each row is redrawn only when
   its content changes and the screen is cleared once, on entry, so live data does
   not flicker.                                                                  */
#define ROW_MAX 12
static u32 gRowSum[ROW_MAX + 4];                       /* header, status, hint, rows, second hint */
static u8  gRowsDrawn;

static u8  Cols(void)  { return TextSize ? 39 : CON_COLS; }
static u8  Rows(void)  { return TextSize ? 9 : ROW_MAX; }
static u8  Pitch(void) { return TextSize ? 17 : 14; }
static u8  CellW(void) { return TextSize ? 10 : 8; }

static u8 RowChanged(u8 slot, const char *text, const u8 *color)
{
  u32 sum = 5381;
  u8  i;
  for (i = 0; i < Cols(); i++) sum = sum * 33 + (u8)text[i] + (color ? (u32)color[i] << 8 : 0);
  sum |= 1;                                              /* 0 = never drawn */
  if (gRowSum[slot] == sum) return 0;
  gRowSum[slot] = sum;
  return 1;
}

static void Bar(u8 slot, u16 y, u16 color, const char *s)
{
  char pad[CON_COLS + 1];
  u8 i = 0;
  while (i < Cols() && s[i]) { pad[i] = s[i]; i++; }
  while (i < Cols()) pad[i++] = ' ';
  pad[i] = 0;
  if (RowChanged(slot, pad, 0)) DispStr(4, y, color, CHAR, (u8 *)pad);
}

static void DrawRow(u16 row, const char *text, const u8 *color)
{
  static const u16 hue[] = { GRN, GRAY, ORNG, RED, YEL, RED, CYAN, CYAN };
  u16 y = (u16)((TextSize ? 178 : 184) - row * Pitch());
  u8  i = 0, from;
  char run[CON_COLS + 1];
  if (row >= gRowsDrawn) gRowsDrawn = (u8)(row + 1);
  if (!RowChanged((u8)(row + 3), text, color)) return;
  while (i < Cols()) {
    for (from = i; i < Cols() && color[i] == color[from]; i++) run[i - from] = text[i];
    run[i - from] = 0;
    DispStr((u16)(4 + from * CellW()), y, hue[color[from]], CHAR, (u8 *)run);
  }
}

static void Volts(char *out, u8 size, u8 ch, u8 raw)     /* "3.3V" from an ADC count */
{
  s32 mv = ((s32)raw - (s32)Yn[ch]) * (s32)(Y_SCALE[Menu[ch ? RNB : RNA].Val] / 100) / 10
           * (s32)ProbeFactor(Menu[ch ? CPB : CPA].Val);
  s32 a = (mv < 0 ? -mv : mv) + 50;
  snprintf(out, size, "%s%ld.%ldV", mv < -50 ? "-" : "", (long)(a / 1000), (long)(a / 100 % 10));
}

static u8   gWrote;                                      /* the disk changed: reconnect USB on leaving */
static char gSaved[CON_COLS + 1];                        /* result of a save, until the next key */

static void DrawScreen(proto_t p, u8 uartSrc, u16 top, u16 total, u8 follow, u8 live, u8 hex)
{
  char s[72], lv[24];
  u8   ch = maskBit(uartSrc), i;

  if (p == P_UART) {
    if (gBaudIx) snprintf(s, sizeof s, "UART CH %s %lu 8N1 %s  L%lu", CHNAME[ch], (unsigned long)BAUDS[gBaudIx],
                          live ? "LIVE" : "HOLD", (unsigned long)ConLines());
    else snprintf(s, sizeof s, "UART CH %s AUTO %lu %s  L%lu", CHNAME[ch], (unsigned long)gAutoBaud,
                  live ? "LIVE" : "HOLD", (unsigned long)ConLines());
  } else
    snprintf(s, sizeof s, "%s %s %s  L%lu", PNAME[p], p == P_SPI ? "C=CLK A=MOSI B=MISO D=CS" : "C=SCL D=SDA",
             live ? "LIVE" : "HOLD", (unsigned long)ConLines());
  Bar(0, 222, live ? GRN : YEL, s);

  lv[0] = 0;
  if (p == P_UART && ch < 2 && gLogicN) {
    char lo[10], hi[10];
    Volts(lo, sizeof lo, ch, gDbgLo[ch]);
    Volts(hi, sizeof hi, ch, gDbgHi[ch]);
    if (gLineLive) snprintf(lv, sizeof lv, "%s-%s ", lo, hi);
    else           snprintf(lv, sizeof lv, "%s ", hi);
  }
  if (!follow)
    snprintf(s, sizeof s, "SCROLL row %u-%u of %u, dial down = newest", (unsigned)(top + 1),
             (unsigned)(top + Rows() > total ? total : top + Rows()), (unsigned)total);
  else if (p == P_UART && gBadFrames && gHintBaud && gHintBaud != (gBaudIx ? BAUDS[gBaudIx] : gAutoBaud))
    snprintf(s, sizeof s, "%slooks like %lu baud, tap K4", lv, (unsigned long)gHintBaud);
  else if (p == P_UART && gLogicN && !gLineLive)
    snprintf(s, sizeof s, "%sno data, hold K3 for CH %s", lv, CHNAME[(ch + 1) & 3]);
  else if (gMsg) snprintf(s, sizeof s, "%s%s", lv, gMsg);
  else if (gBadFrames) snprintf(s, sizeof s, "%sbad stop bits: check baud", lv);
  else snprintf(s, sizeof s, "%s%s", lv, gByteN ? "receiving" : "waiting for data");
  if (gSaved[0]) snprintf(s, sizeof s, "%s", gSaved);
  Bar(1, 203, follow ? (gBadFrames || gMsg ? ORNG : WHT) : YEL, s);

  gRowsDrawn = 0;
  ConDraw(top, Rows(), DrawRow);
  for (i = gRowsDrawn; i < Rows(); i++) {                /* blank the unused rows */
    u8 none[CON_COLS] = { 0 };
    char blank[CON_COLS + 1];
    memset(blank, ' ', Cols()); blank[Cols()] = 0;
    DrawRow(i, blank, none);
  }
  {
    const char *run = live ? "stop" : "go", *next = p == P_UART ? "SPI" : p == P_SPI ? "I2C" : "UART", *view = hex ? "text" : "hex";
    char input[8] = "";
    u8 uart = p == P_UART;
    if (uart) snprintf(input, sizeof input, "CH %s", CHNAME[(ch + 1) & 3]);
    snprintf(s, sizeof s, TextSize ? "Tap  K1 %-4s K2 clear K3 %-4s %s" : "Tap:   K1 %-4s   K2 clear   K3 %-4s   %s", run, next,
             uart ? "K4 baud" : "");
    Bar(2, TextSize ? 22 : 17, CYAN, s);
    snprintf(s, sizeof s, TextSize ? "Hold K1 save K2 exit  %s %-4s K4 %s" : "Hold:  K1 save   K2 exit    %s %-4s   K4 %s",
             uart ? "K3" : "  ", input, view);
    Bar(ROW_MAX + 3, 3, CYAN, s);
  }
}

/* ---- keys: a tap acts on release, so a long press never also counts as a tap ---- */
#define EV(n)      (1u << (n))
enum { EV_K1 = 1, EV_K2, EV_K3, EV_K4, EV_UP, EV_DOWN, EV_PGUP, EV_PGDN, EV_EXIT, EV_SOURCE, EV_VIEW, EV_SAVE };
static u8  gSwallow;                                     /* keys whose release is already used */
static u16 gInject;                                      /* host DKEY, same event numbers      */
static u8  gModal;

u8 DecodeIsOpen(void) { return gModal; }
int DecodeInject(int ev)
{
  if (!gModal || ev < EV_K1 || ev > EV_SAVE) return 0;
  gInject |= EV(ev);
  return 1;
}

static u16 ModalEvents(void)
{
  u16 act, ev = gInject;
  u8  k, held;
  u32 irq = __get_PRIMASK();
  __disable_irq();
  act = KeyAct; KeyAct = 0;
  held = LongKey; LongKey = 0;
  __set_PRIMASK(irq);
  gInject = 0;
  for (k = 0; k < 4; k++) {
    if (act & (K1_ACTn << k)) gSwallow &= (u8)~(1u << k);
    if (held == k + 1) { gSwallow |= (u8)(1u << k); ev |= EV(!k ? EV_SAVE : k == 1 ? EV_EXIT : k == 2 ? EV_SOURCE : EV_VIEW); }
    if (act & (K1_ACTp << k)) {
      if (gSwallow & (1u << k)) gSwallow &= (u8)~(1u << k);
      else ev |= EV(EV_K1 + k);
    }
  }
  if (act & ENCD_1p)  ev |= EV(EV_DOWN);
  if (act & ENCD_1n)  ev |= EV(EV_UP);
  if (act & ENCD_2p)  ev |= EV(EV_PGDN);
  if (act & ENCD_2n)  ev |= EV(EV_PGUP);
  return ev;
}

/* ===================== host export (Control.c DLOG) ======================= *
   Format the LAST on-device decode as text into out[] (<= max bytes). No FatFs
   in this app, so the log rides the control channel; the host writes the file.
   Layout: a header line, an ASCII line (non-printables -> '.'), then a hex line
   with per-byte tag suffix (A=addr N=nak M=miso ?=bad stop bit, data=space).                   */
u16 DecodeLog(char *out, u16 max)
{
  static const char *PN[P_END] = { "UART", "SPI", "I2C" };
  char *d = out, *end = out + (max ? max - 1 : 0);
  u16  i;
  u32  baud = gLastBaud;

  if (max < 8) { if (max) out[0] = 0; return 0; }
  d += snprintf(d, (size_t)(end - d), "%s bytes=%u",
                gLastProto < P_END ? PN[gLastProto] : "?", (unsigned)gLastN);
  if (gLastProto == P_UART)
    d += snprintf(d, (size_t)(end - d), " 8N1 baud=%u", (unsigned)baud);
  if (d < end) *d++ = '\n';

  for (i = 0; i < gLastN && d < end; i++)
    *d++ = (gByteVal[i] >= 0x20 && gByteVal[i] < 0x7F) ? (char)gByteVal[i] : '.';
  if (d < end) *d++ = '\n';

  for (i = 0; i < gLastN && d < end - 3; i++) {
    char t = gByteTag[i] == DT_ADDR ? 'A' : gByteTag[i] == DT_NAK ? 'N'
           : gByteTag[i] == DT_MISO ? 'M' : gByteTag[i] == DT_FERR ? '?' : ' ';
    d += snprintf(d, (size_t)(end - d), "%02X%c", gByteVal[i], t);
  }
  if (d < end) *d++ = '\n';
  *d = 0;
  return (u16)(d - out);
}

/* The whole history as DECODnnn.TXT on the USB disk, in the view that is on the screen. */
static void SaveHistory(proto_t p, u8 uartSrc, u8 hex)
{
  u8  name[12] = "DECOD000TXT", r;
  u16 cluster[3], k = 0, no;
  u32 dir[1], n, len = 0;
  char item[8];
  u8  size;
  if (!ConRows()) { snprintf(gSaved, sizeof gSaved, "Nothing to save yet"); return; }
  Bar(1, 203, WHT, "Saving to the USB disk");
  no = SeekMaxFileNum(name);
  name[5] = (u8)('0' + no / 100); name[6] = (u8)('0' + no / 10 % 10); name[7] = (u8)('0' + no % 10);
  r = OpenFileRd(FileBuf, name, cluster, dir);           /* 999 is there already: never write over one */
  if (r == OK) { snprintf(gSaved, sizeof gSaved, "Not saved: delete old DECOD files first"); return; }
  if (r == NEW) r = OpenFileWr(FileBuf, name, cluster, dir);
  if (r == OK) {
    if (p == P_UART) n = (u32)snprintf((char *)FileBuf, 64, "UART CH %s %lu 8N1\r\n", CHNAME[maskBit(uartSrc)],
                                       (unsigned long)(gBaudIx ? BAUDS[gBaudIx] : gAutoBaud));
    else             n = (u32)snprintf((char *)FileBuf, 64, "%s (A address, N no ACK, M MISO)\r\n", PNAME[p]);
    len = n;
    while (r == OK && (size = ConExport(&k, hex, item)) != 0) {
      u8 i;
      for (i = 0; r == OK && i < size; i++) {
        FileBuf[n++] = (u8)item[i]; len++;
        if (n == 4096) { r = ProgFileSec(FileBuf, cluster); n = 0; }
      }
    }
    if (r == OK && n) { memset(FileBuf + n, 0, 4096 - n); r = ProgFileSec(FileBuf, cluster); }
    if (r == OK) r = CloseFile(FileBuf, len, cluster, dir);
    gWrote = 1;
  }
  if (r == OK) snprintf(gSaved, sizeof gSaved, "Saved %.8s.TXT", (char *)name);
  else snprintf(gSaved, sizeof gSaved, r == OVER ? "Not saved: the USB disk is full" : "Not saved: disk error %u", r);
}

void DecodeMode(void) { DecodeModeProto(0xFF); }

void DecodeModeProto(u8 initialProto)
{
  static proto_t proto = P_UART;                         /* choices persist across entries */
  static u8 uartSrc = DL_A, hex = 0;
  u16 saveTIM = Menu[TIM].Val, top = 0;
  u8  live = 1, follow = 1, redraw = 1, rearm = 1, ended = 0;

  if (initialProto < P_END) proto = (proto_t)initialProto;
  gModal = 1; gInject = 0;
  KeyAct = 0; LongKey = 0;
  gSwallow = (u8)(~nKeySt & KEYSBIT);                    /* the key that opened us is still down */
  DecLvlReset();
  memset(gRowSum, 0, sizeof gRowSum);
  ConGeometry(Cols(), hex);
  gMsg = 0; gSaved[0] = 0; gByteN = 0; gBadFrames = 0; gLogicN = 0; gLineLive = 0;
  if (proto == P_UART) UartTimebase();
  Hw.pClrScrn(BLK);

  while (!ended) {
    u16 ev = ModalEvents();
    if (ev) { gSaved[0] = 0; Beep_mS(20); redraw = 1; if (Pop[SPDT].Val) PD_Cnt = Pop[SPDT].Val * 60; }
    if (ev & EV(EV_EXIT)) break;
    if (ev & EV(EV_K1)) { live ^= 1; rearm = 1; }
    if (ev & EV(EV_K2)) { ConReset(); follow = 1; }
    if (ev & EV(EV_K3)) {
      proto = (proto_t)((proto + 1) % P_END);
      ConBreak();
      gMsg = 0; gByteN = 0; gBadFrames = 0;
      Menu[TIM].Val = saveTIM;                           /* SPI/I2C use the scope's own time/div */
      if (proto == P_UART) UartTimebase();
      rearm = 1;
    }
    if (proto == P_UART && (ev & (EV(EV_K4) | EV(EV_SOURCE)))) {
      if (ev & EV(EV_K4))     { gBaudIx = (u8)((gBaudIx + 1) % NBAUD); UartTimebase(); }
      if (ev & EV(EV_SOURCE)) { uartSrc = (u8)(1u << ((maskBit(uartSrc) + 1) & 3)); DecLvlReset(); }
      ConBreak();
      gMsg = 0; gBadFrames = 0; gLogicN = 0;
      rearm = 1;
    }
    if (ev & EV(EV_SAVE)) SaveHistory(proto, uartSrc, hex);
    if (ev & EV(EV_VIEW)) { hex ^= 1; ConGeometry(Cols(), hex); follow = 1; }

    if (live && rearm) { StreamArm(proto, uartSrc, 0); rearm = 0; }
    if (live && StreamPoll(proto, uartSrc, 1)) {
      u32 gone = ConDropped();
      u16 i;
      for (i = 0; i < gByteN; i++) ConPush(gByteVal[i], gByteTag[i]);
      if (gByteN) ConBreak();                            /* captures are snapshots, not one stream */
      gone = ConDropped() - gone;                        /* keep the scrolled view on the same rows */
      top = (gone > top) ? 0 : (u16)(top - gone);
      redraw = 1;
    }
    if (redraw) {
      u16 total = ConRows(), last = (total > Rows()) ? (u16)(total - Rows()) : 0;
      int want = follow ? last : top;
      if (ev & EV(EV_UP))   want -= 1;
      if (ev & EV(EV_DOWN)) want += 1;
      if (ev & EV(EV_PGUP)) want -= Rows() - 1;
      if (ev & EV(EV_PGDN)) want += Rows() - 1;
      if (want < 0) want = 0;
      follow = want >= last;
      top = follow ? last : (u16)want;
      DrawScreen(proto, uartSrc, top, total, follow, live, hex);
      redraw = 0;
    }
    GenTick();                                           /* sweep and noise carry on */
    PollModalControl();                                  /* screenshots, PING, DKEY */
    Delay_mS(live ? 1 : 15);
  }

  /* back to the scope: wipe our text and have every menu cell redrawn */
  gModal = 0;
  if (gWrote) { gWrote = 0; UsbRelinkSoon(); }           /* so the PC reads the disk again */
  Menu[TIM].Val = saveTIM;
  KeyAct = 0;
  Hw.pClrScrn(BLK);
  SmplStart();
  DisplayWaveForm();
  { u32 i; for (i = 0; i < ITEM_END; i++) Menu[i].Flg |= UPDT; }
}
/********************************* END OF FILE ********************************/
