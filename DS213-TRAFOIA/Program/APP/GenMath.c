/********************* DS213 two-fold-scope project addition *******************
  GenMath.c - see GenMath.h.
*******************************************************************************/
#include "GenMath.h"

/* ---------------------------------------------------------------- timers --- */
uint32_t GmTimerFor(uint32_t num, uint32_t den, uint32_t minCount, uint32_t minTotal, GmTimer *t)
{
  uint32_t ideal = num / den, p = (ideal >> 16) + 1, last = p + 200;
  t->psc = 1; t->count = minTotal; t->err = 0xFFFFFFFFu;
  if (ideal < minTotal) return minTotal;                   /* faster than allowed  */
  if (last > 65536) last = 65536;
  for (; p <= last && t->err; p++) {
    uint32_t step = den * p, a, made, err;
    if (step > num) break;
    a = (num - step / 2) / step + 1;                       /* nearest, 1 or more   */
    if (num % step == 0) a = num / step;
    if (a > 65536) a = 65536;
    if (a < minCount || a * p < minTotal) continue;
    made = step * a;
    err = made > num ? made - num : num - made;
    if (err < t->err) { t->psc = p; t->count = a; t->err = err; }
  }
  return t->psc * t->count;
}

uint32_t GmCentiHz(uint32_t clocks, uint32_t mul)
{
  return (uint32_t)(((uint64_t)GM_CLOCK * 100 * mul + clocks / 2) / clocks);
}

uint32_t GmDuty(uint32_t count, uint32_t percent)
{
  uint32_t high = (count * percent + 49) / 100;
  if (high < GM_MIN_EDGE) high = GM_MIN_EDGE;
  if (high > count - GM_MIN_EDGE) high = count - GM_MIN_EDGE;
  return high;
}

uint32_t GmAnalogPlan(uint32_t hz, GmTimer *t)
{
  uint32_t top = 1000000u / hz, n, best = 0;
  if (top > GM_PTS_MAX) top = GM_PTS_MAX;
  if (top < GM_PTS_MIN) top = GM_PTS_MIN;
  t->err = 0xFFFFFFFFu;
  for (n = top; n >= GM_PTS_MIN && n >= top - top / 5 && t->err; n--) {
    GmTimer x;
    GmTimerFor(GM_CLOCK, hz * n, 2, GM_MIN_SAMPLE, &x);
    if (!best || x.err < t->err) { *t = x; best = n; }
  }
  return best;
}

/* One modulation cycle fills the buffer and holds a whole number of carrier cycles, so the
   DMA repeats it without a seam. dev = 0 for AM. Returns 0 when it cannot fit. */
uint8_t GmModPlan(uint32_t hz, uint32_t mod, uint32_t dev, uint32_t *cycles, uint32_t *points, GmTimer *t)
{
  uint32_t n = (hz + mod / 2) / mod, pts;
  if (n < 2 || dev >= hz) return 0;
  if ((uint64_t)n * (hz + dev) * GM_MOD_PTS > (uint64_t)hz * GM_BUF) return 0;
  pts = (uint32_t)((uint64_t)1000000u * n / hz);           /* 1 MS/s               */
  if (pts > GM_BUF) pts = GM_BUF;
  if ((uint64_t)n * (hz + dev) * GM_MOD_PTS > (uint64_t)hz * pts) return 0;
  GmTimerFor(GM_CLOCK * n, hz * pts, 2, GM_MIN_SAMPLE, t);
  *cycles = n; *points = pts;
  return 1;
}

void GmPulsePlan(uint32_t us, GmTimer *t, uint32_t *high)
{
  uint32_t clocks = us * 72, gap;
  t->psc = (clocks + 64999) / 65000;
  *high = (clocks + t->psc / 2) / t->psc;
  gap = *high / 128;
  t->count = *high + (gap < 16 ? 16 : gap);
  t->err = 0;
}

uint32_t GmTraceClocks(uint32_t timeBase)
{
  static const uint32_t DIV[3] = { 2400000, 1200000, 480000 }; /* 1 s, 0.5 s, 0.2 s over 30 px */
  uint32_t c = DIV[timeBase % 3], k = timeBase / 3;
  while (k--) c /= 10;
  return c < GM_MIN_SAMPLE ? GM_MIN_SAMPLE : c;
}

/* ---------------------------------------------------------------- shapes --- */
static const int16_t QUARTER[65] = {
      0,   804,  1608,  2410,  3212,  4011,  4808,  5602,  6393,  7179,  7962,  8739,  9512,
  10278, 11039, 11793, 12539, 13279, 14010, 14732, 15446, 16151, 16846, 17530, 18204, 18868,
  19519, 20159, 20787, 21403, 22005, 22594, 23170, 23731, 24279, 24811, 25329, 25832, 26319,
  26790, 27245, 27683, 28105, 28510, 28898, 29268, 29621, 29956, 30273, 30571, 30852, 31113,
  31356, 31580, 31785, 31971, 32137, 32285, 32412, 32521, 32609, 32678, 32728, 32757, 32767
};

int16_t GmSin(uint16_t phase)
{
  uint32_t x = phase & 0x3FFF;
  int32_t v;
  if (phase & 0x4000) x = 0x4000 - x;
  v = QUARTER[x >> 8];
  if (x & 255) v += ((QUARTER[(x >> 8) + 1] - v) * (int32_t)(x & 255) + 128) >> 8;
  return (int16_t)((phase & 0x8000) ? -v : v);
}

int16_t GmShape(uint8_t shape, uint16_t phase)
{
  int32_t v;
  if (shape == GM_SINE) return GmSin(phase);
  if (shape == GM_SAW) v = (int32_t)phase - 32767;
  else v = phase < 0x8000 ? (int32_t)phase * 2 - 32767 : 32767 - ((int32_t)phase - 0x8000) * 2;
  return (int16_t)(v > 32767 ? 32767 : v < -32767 ? -32767 : v);
}

int16_t GmUser(const uint16_t *cycle, uint32_t points, uint16_t phase, uint16_t lo, uint16_t hi)
{
  uint32_t at = (uint32_t)phase * points, i = at >> 16, f = (at >> 8) & 255;
  int32_t a = cycle[i], b = cycle[i + 1 < points ? i + 1 : 0];
  int32_t v = (a * 256 + (b - a) * (int32_t)f) / 256;
  v = (v - lo) * 65534 / (hi - lo) - 32767;
  return (int16_t)(v > 32767 ? 32767 : v < -32767 ? -32767 : v);
}

int16_t GmAm(uint32_t i, uint32_t points, uint32_t cycles, uint32_t depth)
{
  int32_t car = GmSin((uint16_t)(cycles * i * 65536u / points));
  int32_t mod = GmSin((uint16_t)(i * 65536u / points));
  int32_t env = (3276700 + (int32_t)depth * mod) / (int32_t)(100 + depth);
  return (int16_t)(car * env / 32767);
}

int16_t GmFm(uint32_t i, uint32_t points, uint32_t cycles, uint32_t hz, uint32_t dev)
{
  int64_t swing = (int64_t)dev * cycles * 10430 * GmSin((uint16_t)(i * 65536u / points));
  int32_t phase = (int32_t)(cycles * i * 65536u / points) + (int32_t)(swing / ((int64_t)hz * 32767));
  return GmSin((uint16_t)phase);
}

uint16_t GmCode(int32_t sample, uint32_t ampMv, uint32_t midMv)
{
  int32_t mid = (int32_t)(midMv * 4095u * 16 / 3000), half = (int32_t)(ampMv * 4095u * 8 / 3000);
  int32_t c = (mid + sample * half / 32767 + 8) >> 4;
  return (uint16_t)(c < GM_CODE_LO ? GM_CODE_LO : c > GM_CODE_HI ? GM_CODE_HI : c);
}
uint16_t GmLevel(uint32_t mv) { return GmCode(0, 0, mv); }
uint32_t GmMilliVolt(uint16_t code) { return ((uint32_t)code * 3000 + 2047) / 4095; }

/* Screen pixels to DAC codes: the lowest and highest pixel become the bottom and top.
   Columns without data (0xFF) repeat the last one. Returns 0 if there is no data. */
uint8_t GmTrace(const uint8_t *px, uint32_t stride, uint32_t points, uint16_t *out, uint32_t amp, uint32_t mid)
{
  uint32_t i, lo = 255, hi = 0, last = 255;
  for (i = 0; i < points; i++) {
    uint32_t v = px[i * stride];
    if (v == 255) continue;
    if (last == 255) last = v;
    if (v < lo) lo = v;
    if (v > hi) hi = v;
  }
  if (last == 255) return 0;
  for (i = 0; i < points; i++) {
    if (px[i * stride] != 255) last = px[i * stride];
    out[i] = GmCode(hi == lo ? 0 : (int32_t)((last - lo) * 65534u / (hi - lo)) - 32767, amp, mid);
  }
  return 1;
}

/* ----------------------------------------------------------------- sweep --- */
static uint32_t Log2Q16(uint32_t v)
{
  uint32_t whole = 0, frac = 0, i;
  uint64_t x = (uint64_t)v << 30;
  while (v > 1) { v >>= 1; x >>= 1; whole++; }
  for (i = 0; i < 16; i++) {
    x = (x * x) >> 30;
    frac <<= 1;
    if (x >= (uint64_t)2 << 30) { x >>= 1; frac |= 1; }
  }
  return (whole << 16) | frac;
}

static const uint16_t POW2[33] = {                          /* 32768 * 2^(i/32)     */
  32768, 33486, 34219, 34968, 35734, 36516, 37316, 38133, 38968, 39821, 40693, 41584, 42495,
  43425, 44376, 45348, 46341, 47356, 48393, 49452, 50535, 51642, 52773, 53928, 55109, 56316,
  57549, 58809, 60097, 61413, 62757, 64132, 65535
};

static uint32_t Exp2Q8(uint32_t lg)
{
  uint32_t i = (lg >> 11) & 31, f = lg & 2047, w = lg >> 16;
  uint32_t m = ((uint32_t)POW2[i] << 8) + (((uint32_t)(POW2[i + 1] - POW2[i]) * f) >> 3);
  return w >= 15 ? m << (w - 15) : (m + (1u << (14 - w))) >> (15 - w);
}

void GmSweepInit(GmSweep *s, uint32_t from, uint32_t to, uint32_t steps, uint8_t log, uint32_t points)
{
  s->from = log ? Log2Q16(from) : from << 8;
  s->span = (int32_t)((log ? Log2Q16(to) : to << 8) - s->from);
  s->steps = steps; s->log = log & 1;
  s->num = GM_CLOCK / points * 256;
}

uint32_t GmSweepQ8(const GmSweep *s, uint32_t k)
{
  uint32_t v = s->from + (uint32_t)(int32_t)((int64_t)s->span * k / (int32_t)s->steps);
  return s->log ? Exp2Q8(v) : v;
}

void GmSweepTimer(const GmSweep *s, uint32_t k, uint16_t *psc, uint16_t *arr)
{
  uint32_t f = GmSweepQ8(s, k), d = (s->num + f / 2) / f, p;
  if (d < GM_MIN_SAMPLE) d = GM_MIN_SAMPLE;
  p = d / 65000 + 1;
  *psc = (uint16_t)(p - 1);
  *arr = (uint16_t)((d + p / 2) / p - 1);
}

/* -------------------------------------------------------------- infrared --- */
uint32_t GmNecCode(uint32_t addr, uint32_t cmd)
{
  if (addr < 256) addr |= (~addr & 255) << 8;              /* above 255: extended NEC */
  return addr | (cmd << 16) | ((~cmd & 255) << 24);
}

uint16_t GmNecSegment(uint32_t code, uint32_t i)
{
  if (i == 0) return 9000;
  if (i == 1) return 4500;
  if (!(i & 1)) return 560;
  return ((code >> ((i - 3) / 2)) & 1) ? 1690 : 560;
}

/* --------------------------------------------------------------- numbers --- */
/* Dial steps: the second digit of the number moves, so 1000 -> 1100 and 1000 -> 990. */
int32_t GmStep(int32_t v, int32_t steps, int32_t lo, int32_t hi)
{
  while (steps) {
    int32_t ref = steps > 0 ? v : v - 1, unit = 1;
    while (ref / unit >= 100) unit *= 10;
    if (steps > 0) { v = (v / unit + 1) * unit; steps--; }
    else           { v = ref / unit * unit; steps++; }
    if (v >= hi) { v = hi; if (steps > 0) break; }
    if (v <= lo) { v = lo; if (steps < 0) break; }
  }
  return v;
}

int GmNumber(const char **p, int32_t *v)
{
  int32_t n = 0;
  while (**p == ' ') (*p)++;
  if (!**p) return 0;
  if (**p < '0' || **p > '9') return -1;
  while (**p >= '0' && **p <= '9') {
    if (n > 99999999) return -1;
    n = n * 10 + (**p - '0'); (*p)++;
  }
  if (**p && **p != ' ') return -1;
  *v = n;
  return 1;
}

static int Digit(char c)
{
  return c >= '0' && c <= '9' ? c - '0' : c >= 'A' && c <= 'F' ? c - 'A' + 10 : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
}

int GmHex(const char **p, uint8_t *out, uint32_t max)
{
  uint32_t n = 0;
  while (**p == ' ') (*p)++;
  while (**p && **p != ' ') {
    int a = Digit(**p), b = a < 0 ? -1 : Digit((*p)[1]);
    if (b < 0 || n >= max) return -1;
    out[n++] = (uint8_t)(a * 16 + b);
    *p += 2;
  }
  return (int)n;
}
/********************************* END OF FILE ********************************/
