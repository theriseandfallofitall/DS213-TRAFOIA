/********************* DS213 two-fold-scope project addition *******************
  Analysis.c - see Analysis.h. Pure C: no hardware headers, no static RAM.
*******************************************************************************/
#include <stddef.h>
#include "Analysis.h"

/* sin(2*pi*i/1024) in Q15, first quarter: FFT twiddles and the Hann window */
static const int16_t cSin[257] = {
      0,   201,   402,   603,   804,  1005,  1206,  1407,  1608,  1809,
   2009,  2210,  2411,  2611,  2811,  3012,  3212,  3412,  3612,  3812,
   4011,  4211,  4410,  4609,  4808,  5007,  5205,  5404,  5602,  5800,
   5998,  6195,  6393,  6590,  6787,  6983,  7180,  7376,  7571,  7767,
   7962,  8157,  8351,  8546,  8740,  8933,  9127,  9319,  9512,  9704,
   9896, 10088, 10279, 10469, 10660, 10850, 11039, 11228, 11417, 11605,
  11793, 11980, 12167, 12354, 12540, 12725, 12910, 13095, 13279, 13463,
  13646, 13828, 14010, 14192, 14373, 14553, 14733, 14912, 15091, 15269,
  15447, 15624, 15800, 15976, 16151, 16326, 16500, 16673, 16846, 17018,
  17190, 17361, 17531, 17700, 17869, 18037, 18205, 18372, 18538, 18703,
  18868, 19032, 19195, 19358, 19520, 19681, 19841, 20001, 20160, 20318,
  20475, 20632, 20788, 20943, 21097, 21251, 21403, 21555, 21706, 21856,
  22006, 22154, 22302, 22449, 22595, 22740, 22884, 23028, 23170, 23312,
  23453, 23593, 23732, 23870, 24008, 24144, 24279, 24414, 24548, 24680,
  24812, 24943, 25073, 25202, 25330, 25457, 25583, 25708, 25833, 25956,
  26078, 26199, 26320, 26439, 26557, 26674, 26791, 26906, 27020, 27133,
  27246, 27357, 27467, 27576, 27684, 27791, 27897, 28002, 28106, 28209,
  28311, 28411, 28511, 28610, 28707, 28803, 28899, 28993, 29086, 29178,
  29269, 29359, 29448, 29535, 29622, 29707, 29792, 29875, 29957, 30038,
  30118, 30196, 30274, 30350, 30425, 30499, 30572, 30644, 30715, 30784,
  30853, 30920, 30986, 31050, 31114, 31177, 31238, 31298, 31357, 31415,
  31471, 31527, 31581, 31634, 31686, 31737, 31786, 31834, 31881, 31927,
  31972, 32015, 32058, 32099, 32138, 32177, 32214, 32251, 32286, 32319,
  32352, 32383, 32413, 32442, 32470, 32496, 32522, 32546, 32568, 32590,
  32610, 32629, 32647, 32664, 32679, 32693, 32706, 32718, 32729, 32738,
  32746, 32753, 32758, 32762, 32766, 32767, 32767
};

static int32_t Sin1024(uint32_t i)
{
  uint32_t q = i & 511;
  int32_t  v = cSin[q <= 256 ? q : 512 - q];
  return (i & 512) ? -v : v;
}
static int32_t Cos1024(uint32_t i) { return Sin1024(i + 256); }

__attribute__((always_inline))
static inline int32_t MulQ15(int32_t a, int32_t b)
{
  return (int32_t)(((int64_t)a * b + 16384) >> 15);
}

static uint32_t ISqrt64(uint64_t v)
{
  uint64_t r = 0, bit = (uint64_t)1 << 62;
  while (bit > v) bit >>= 2;
  while (bit) {
    if (v >= r + bit) { v -= r + bit; r = (r >> 1) + bit; }
    else r >>= 1;
    bit >>= 2;
  }
  return (uint32_t)r;
}

/* ---- 1. spectrum --------------------------------------------------------- */

/* A sine of amplitude 128 counts on a bin centre reads |X| = 2^27 here. */
#define FULL_LOG2_Q16  (54 << 16)

static int32_t Log2Q16(uint64_t v)          /* v > 0 */
{
  int      msb = 63 - __builtin_clzll(v), i;
  uint32_t m = (uint32_t)(msb > 31 ? v >> (msb - 31) : v << (31 - msb));
  int32_t  r = msb;
  for (i = 0; i < 16; i++) {
    uint64_t sq = (uint64_t)m * m >> 31;
    r <<= 1;
    if (sq >> 32) { r |= 1; sq >>= 1; }
    m = (uint32_t)sq;
  }
  return r;
}

/* radix-2 complex FFT of AN_FFT_N/2 points held as re,im pairs */
static void Fft512(int32_t *z)
{
  uint32_t i, j = 0, len, k;
  for (i = 1; i < 512; i++) {                 /* bit-reversed order */
    uint32_t bit = 256;
    for (; j & bit; bit >>= 1) j ^= bit;
    j |= bit;
    if (i < j) {
      int32_t re = z[2*i], im = z[2*i+1];
      z[2*i] = z[2*j]; z[2*i+1] = z[2*j+1];
      z[2*j] = re;     z[2*j+1] = im;
    }
  }
  for (len = 2; len <= 512; len <<= 1) {
    for (k = 0; k < len/2; k++) {
      int32_t c = Cos1024(k * (1024/len)), s = Sin1024(k * (1024/len));
      for (i = k; i < 512; i += len) {
        int32_t *a = &z[2*i], *b = &z[2*i + len];
        int32_t re = MulQ15(b[0], c) + MulQ15(b[1], s);
        int32_t im = MulQ15(b[1], c) - MulQ15(b[0], s);
        b[0] = a[0] - re; b[1] = a[1] - im;
        a[0] += re;       a[1] += im;
      }
    }
  }
}

/* |X[k]|^2 of the real input, k = 0..512, from the half-size complex result */
static uint64_t Power(const int32_t *z, uint32_t k)
{
  const int32_t *a = &z[2*(k & 511)], *b = &z[2*((512 - k) & 511)];
  int32_t c = Cos1024(k), s = Sin1024(k);
  int32_t er = (a[0] + b[0]) >> 1, ei = (a[1] - b[1]) >> 1;
  int32_t dr = (a[1] + b[1]) >> 1, di = (b[0] - a[0]) >> 1;
  int32_t re = er + MulQ15(dr, c) + MulQ15(di, s);
  int32_t im = ei + MulQ15(di, c) - MulQ15(dr, s);
  return (uint64_t)((int64_t)re * re) + (uint64_t)((int64_t)im * im);
}

int an_spectrum(const uint8_t *in, int32_t *work, uint32_t rate_hz,
                uint8_t range_db, uint8_t *height, uint16_t cols, an_peak *peak)
{
  uint32_t i, k, sum = 0, mean_q8;
  if (!in || !work || !range_db || (cols && !height)) return AN_ERR_ARG;
  for (i = 0; i < AN_FFT_N; i++) sum += in[i];
  mean_q8 = (sum + 2) >> 2;                   /* sum * 256 / 1024 */
  /* from the top down, so that in may be the first 1024 bytes of work */
  for (i = AN_FFT_N; i-- > 0;) {
    int32_t x = (int32_t)((uint32_t)in[i] << 8) - (int32_t)mean_q8;
    int32_t w = (32768 - Cos1024(i)) >> 1;    /* Hann, Q15 */
    work[i] = (int32_t)(((int64_t)x * w) >> 11);
  }
  Fft512(work);                               /* even samples re, odd im */

  for (i = 0; i < cols; i++) {
    uint32_t lo = i * AN_FFT_BINS / cols, hi = (i + 1) * AN_FFT_BINS / cols;
    uint64_t best = 0;
    int64_t  h = 0;
    for (k = lo; k == lo || k < hi; k++) {
      uint64_t p = Power(work, k);
      if (p > best) best = p;
    }
    if (best) {                               /* 10*log10(2) = 3.0103 dB */
      h = (int64_t)(Log2Q16(best) - FULL_LOG2_Q16) * (30103 * AN_YMAX);
      h = AN_YMAX + h / ((int64_t)10000 * 65536 * range_db);
    }
    height[i] = (uint8_t)(h < 0 ? 0 : h > AN_YMAX ? AN_YMAX : h);
  }

  if (peak) {
    uint64_t best = 0;
    peak->bin = 0; peak->bin_q8 = 0; peak->freq_mHz = 0; peak->level_cdB = -20000;
    /* bins 0 and 1 are left out: they hold what remains of the DC offset */
    for (k = 2; k < 512; k++) {
      uint64_t p = Power(work, k);
      if (p > best) { best = p; peak->bin = (uint16_t)k; }
    }
    if (peak->bin) {
      uint64_t pa = Power(work, peak->bin - 1u), pc = Power(work, peak->bin + 1u);
      int32_t  b = Log2Q16(best);
      int32_t  a = Log2Q16(pa ? pa : 1), c = Log2Q16(pc ? pc : 1);
      int32_t  den = a - 2*b + c, off = 0;
      if (den < 0) off = (int32_t)((int64_t)(a - c) * 128 / den);   /* parabola */
      if (off > 128) off = 128;
      if (off < -128) off = -128;
      peak->bin_q8 = ((uint32_t)peak->bin << 8) + off;
      peak->freq_mHz = (uint64_t)rate_hz * peak->bin_q8 * 1000 / (256 * AN_FFT_N);
      peak->level_cdB = (int32_t)((int64_t)(b - FULL_LOG2_Q16) * 30103 / (100 * 65536));
    }
  }
  return AN_OK;
}

/* ---- 2. persistence and averaging ---------------------------------------- */

void an_env_reset(uint8_t *mn, uint8_t *mx, uint16_t cols)
{
  uint16_t i;
  for (i = 0; i < cols; i++) { mn[i] = 255; mx[i] = 0; }
}

void an_env_update(uint8_t *mn, uint8_t *mx, const uint8_t *trk, uint8_t stride,
                   uint16_t cols)
{
  uint16_t i;
  for (i = 0; i < cols; i++, trk += stride) {
    uint8_t v = *trk;
    if (v == AN_NODATA) continue;
    if (v < mn[i]) mn[i] = v;
    if (v > mx[i]) mx[i] = v;
  }
}

#define AVG_EMPTY  0xFFFF

void an_avg_reset(uint16_t *acc, uint16_t cols)
{
  uint16_t i;
  for (i = 0; i < cols; i++) acc[i] = AVG_EMPTY;
}

int an_avg_update(uint16_t *acc, const uint8_t *trk, uint8_t stride,
                  uint8_t *out, uint16_t cols, uint8_t shift)
{
  uint16_t i;
  if (shift < 1 || shift > 4) return AN_ERR_ARG;
  for (i = 0; i < cols; i++, trk += stride) {
    uint8_t v = *trk;
    if (v != AN_NODATA) {                     /* a gap keeps the old value */
      int32_t target = (int32_t)v << 8;
      if (acc[i] == AVG_EMPTY) acc[i] = (uint16_t)target;
      else acc[i] = (uint16_t)(acc[i] + ((target - (int32_t)acc[i]) >> shift));
    }
    out[i] = (acc[i] == AVG_EMPTY) ? AN_NODATA : (uint8_t)((acc[i] + 128) >> 8);
  }
  return AN_OK;
}

/* ---- 3. XY --------------------------------------------------------------- */

uint16_t an_xy(const uint8_t *tx, const uint8_t *ty, uint8_t stride, uint16_t cols,
               const an_rect *r, uint16_t *px, uint16_t *py)
{
  uint16_t i, n = 0;
  if (!r->w || !r->h) return 0;
  for (i = 0; i < cols; i++, tx += stride, ty += stride) {
    uint32_t x = *tx, y = *ty;
    if (x == AN_NODATA || y == AN_NODATA) continue;
    if (x > AN_YMAX) x = AN_YMAX;
    if (y > AN_YMAX) y = AN_YMAX;
    px[n] = (uint16_t)(r->x + (x * (r->w - 1u) + AN_YMAX/2) / AN_YMAX);
    py[n] = (uint16_t)(r->y + (y * (r->h - 1u) + AN_YMAX/2) / AN_YMAX);
    n++;
  }
  return n;
}

/* ---- 4. meter ------------------------------------------------------------ */

int an_meter(const uint8_t *s, uint16_t n, uint8_t zero, uint8_t hyst,
             uint32_t rate_hz, an_meter_t *m)
{
  uint32_t sum = 0, i;
  uint64_t sq = 0, zsq = 0;
  uint8_t  lo = 255, hi = 0;
  int32_t  mid, state = -1;                   /* -1 unknown, 0 low, 1 high */
  int32_t  up = -1, down = -1;                /* latest mid crossings, q8  */
  int32_t  first = -1, last = -1, fall = -1;
  uint32_t high = 0, high_done = 0;
  uint16_t rises = 0;

  if (!s || !n || !m) return AN_ERR_ARG;
  for (i = 0; i < n; i++) {
    int32_t d = (int32_t)s[i] - zero;
    sum += s[i];
    sq  += (uint32_t)s[i] * s[i];
    zsq += (uint32_t)(d * d);
    if (s[i] < lo) lo = s[i];
    if (s[i] > hi) hi = s[i];
  }
  m->min = lo; m->max = hi; m->pp = (uint8_t)(hi - lo);
  m->mean_q8 = (uint32_t)((((uint64_t)sum << 8) + n/2) / n);
  m->rms_q8 = ISqrt64((zsq << 16) / n);
  m->ac_rms_q8 = ISqrt64((((uint64_t)n * sq - (uint64_t)sum * sum) << 16)
                         / ((uint64_t)n * n));
  m->period_q8 = 0; m->freq_mHz = 0; m->duty_pm = -1; m->pulses = 0;

  mid = (lo + hi) * 128;
  for (i = 0; i < n; i++) {
    int32_t v = (int32_t)s[i] << 8;
    if (i) {
      int32_t u = (int32_t)s[i-1] << 8;
      if ((u <= mid && v > mid) || (u >= mid && v < mid)) {
        int32_t t = (int32_t)((i - 1) << 8) + (int32_t)((int64_t)(mid - u) * 256 / (v - u));
        if (v > mid) up = t; else down = t;
      }
    }
    if (v > mid + (hyst << 8)) {
      if (state == 0) {                       /* rising edge */
        if (first < 0) first = up;
        else high_done = high;
        last = up;
        fall = -1;
        rises++;
      }
      state = 1;
    } else if (v < mid - (hyst << 8)) {
      if (state == 1 && first >= 0) {         /* end of a complete pulse */
        fall = down;
        high += (uint32_t)(fall - last);
        m->pulses++;
      }
      state = 0;
    }
  }
  if (rises >= 2 && last > first) {
    uint32_t span = (uint32_t)(last - first);
    m->period_q8 = span / (rises - 1u);
    m->freq_mHz = (uint64_t)rate_hz * 256000u * (rises - 1u) / span;
    m->duty_pm = (int16_t)(((uint64_t)high_done * 1000 + span/2) / span);
  }
  return AN_OK;
}

/* ---- 5. channel maths ---------------------------------------------------- */

void an_math(uint8_t op, const uint8_t *a, const uint8_t *b, uint8_t stride,
             uint8_t za, uint8_t zb, uint8_t zo, uint8_t *out, uint16_t cols)
{
  uint16_t i;
  for (i = 0; i < cols; i++) {
    uint8_t va = a[(uint32_t)i * stride];
    uint8_t vb = (op == AN_INV) ? 0 : b[(uint32_t)i * stride];
    int32_t r = va - za;
    if (va == AN_NODATA || vb == AN_NODATA) { out[i] = AN_NODATA; continue; }
    if (op == AN_ADD)      r += vb - zb;
    else if (op == AN_SUB) r -= vb - zb;
    else                   r = -r;
    r += zo;
    out[i] = (uint8_t)(r < 0 ? 0 : r > AN_YMAX ? AN_YMAX : r);
  }
}

/* ---- 6. pass / fail ------------------------------------------------------ */

void an_limit_set(an_limit *l, int32_t lo, int32_t hi)
{
  l->lo = lo; l->hi = hi; l->pass = 0; l->fail = 0;
}

int an_limit_check(an_limit *l, int32_t value)
{
  int ok = value >= l->lo && value <= l->hi;
  uint32_t *count = ok ? &l->pass : &l->fail;
  if (*count != UINT32_MAX) (*count)++;
  return ok;
}

/* ---- 7. trend ------------------------------------------------------------ */

void an_trend_init(an_trend *t, an_point *buf, uint16_t cap)
{
  t->buf = buf; t->cap = cap; t->len = 0; t->head = 0;
}

void an_trend_push(an_trend *t, int32_t min, int32_t avg, int32_t max)
{
  an_point *p;
  if (!t->cap) return;
  p = &t->buf[t->head];
  p->min = min; p->avg = avg; p->max = max;
  if (++t->head >= t->cap) t->head = 0;
  if (t->len < t->cap) t->len++;
}

uint16_t an_trend_read(const an_trend *t, an_point *out, uint16_t cols)
{
  uint16_t n = t->len < cols ? t->len : cols, c;
  uint32_t oldest = (uint32_t)t->head + t->cap - t->len;
  for (c = 0; c < n; c++) {
    uint32_t i = (uint32_t)c * t->len / n, end = (uint32_t)(c + 1) * t->len / n;
    an_point r = t->buf[(oldest + i) % t->cap];
    int64_t  sum = r.avg;
    uint32_t k;
    for (k = i + 1; k < end; k++) {
      const an_point *p = &t->buf[(oldest + k) % t->cap];
      if (p->min < r.min) r.min = p->min;
      if (p->max > r.max) r.max = p->max;
      sum += p->avg;
    }
    r.avg = (int32_t)(sum / (int32_t)(end - i));
    out[c] = r;
  }
  return n;
}

/* ---- 8. RC time constant ------------------------------------------------- */

static int32_t MeanQ8(const uint8_t *s, uint32_t n)
{
  uint32_t i, sum = 0;
  for (i = 0; i < n; i++) sum += s[i];
  return (int32_t)(((sum << 8) + n/2) / n);
}

int an_rc_tau(const uint8_t *s, uint16_t n, uint16_t t0, uint32_t *tau_q8)
{
  uint32_t w, i;
  int32_t  v0, vf, vp, swing, size, drift, limit, target;

  if (!s || !tau_q8 || n < 32 || t0 > n - 32) return AN_ERR_ARG;
  w = (uint32_t)(n - t0) / 16;
  if (w < 4) w = 4;
  v0 = (int32_t)s[t0] << 8;
  vf = MeanQ8(s + n - w, w);
  vp = MeanQ8(s + n - 2*w, w);
  swing = vf - v0;
  size = swing < 0 ? -swing : swing;
  if (size < (10 << 8)) return AN_ERR_NO_SIGNAL;
  if (vf == 0 || vf == (255 << 8)) return AN_ERR_RANGE;
  drift = vf - vp < 0 ? vp - vf : vf - vp;
  limit = size / 50 > 384 ? size / 50 : 384;
  if (drift > limit) return AN_ERR_UNSETTLED;

  target = v0 + (int32_t)((int64_t)swing * 41427 / 65536);      /* 0.63212 */
  for (i = t0 + 1u; i < n; i++) {
    int32_t v = (int32_t)s[i] << 8;
    if (swing > 0 ? v >= target : v <= target) {
      int32_t  u = (int32_t)s[i-1] << 8;
      uint32_t t = ((i - 1u - t0) << 8) + (uint32_t)((int64_t)(target - u) * 256 / (v - u));
      if (t < 2*256) return AN_ERR_TIMING;
      if ((uint64_t)t * 4 > (uint64_t)(n - t0) << 8) return AN_ERR_UNSETTLED;
      *tau_q8 = t;
      return AN_OK;
    }
  }
  return AN_ERR_UNSETTLED;
}

/* ---- 9. pulse decoders --------------------------------------------------- */

static int IsLogic(const uint8_t *s, uint32_t n)
{
  uint32_t i;
  for (i = 0; i < n; i++) if (s[i] > 1) return 0;
  return 1;
}

static uint32_t Us(uint64_t samples, uint32_t sample_ns, uint32_t per)
{
  uint64_t v = (samples * sample_ns + (uint64_t)per * 500) / ((uint64_t)per * 1000);
  return v > UINT32_MAX ? UINT32_MAX : (uint32_t)v;
}

int an_pwm(const uint8_t *s, uint16_t n, uint32_t sample_ns, an_pwm_t *out)
{
  uint32_t i, rise = 0, first = 0, last = 0, width = 0, total = 0, done = 0;
  uint32_t shortest = UINT32_MAX, longest = 0, rises = 0, pulses = 0;

  if (!s || !out || n < 2 || !sample_ns || !IsLogic(s, n)) return AN_ERR_ARG;
  for (i = 1; i < n; i++) {
    if (s[i] && !s[i-1]) {
      if (!rises) first = i;
      else done = total;                      /* high time inside whole periods */
      last = rise = i;
      rises++;
    } else if (!s[i] && s[i-1] && rises) {
      width = i - rise;
      total += width;
      pulses++;
      if (width < shortest) shortest = width;
      if (width > longest) longest = width;
    }
  }
  if (!pulses) return AN_ERR_NO_SIGNAL;
  if (total < 4 * pulses) return AN_ERR_TIMING;
  out->pulses = (uint16_t)pulses;
  out->high_us = Us(total, sample_ns, pulses);
  out->min_us = Us(shortest, sample_ns, 1);
  out->max_us = Us(longest, sample_ns, 1);
  out->period_us = 0;
  out->duty_pm = -1;
  if (rises >= 2) {
    out->period_us = Us(last - first, sample_ns, rises - 1);
    out->duty_pm = (int16_t)((done * 1000u + (last - first)/2) / (last - first));
  }
  out->servo = out->min_us >= 500 && out->max_us <= 2500 &&
               (!out->period_us || (out->period_us >= 3000 && out->period_us <= 40000));
  return AN_OK;
}

/* length of the run of equal samples starting at i, in microseconds */
static uint32_t Run(const uint8_t *s, uint32_t n, uint32_t *i, uint32_t sample_ns)
{
  uint32_t start = *i;
  if (start >= n) return 0;
  while (*i < n && s[*i] == s[start]) (*i)++;
  return Us(*i - start, sample_ns, 1);
}

#define IN(v, lo, hi)  ((v) >= (lo) && (v) <= (hi))

int an_nec(const uint8_t *s, uint16_t n, uint32_t sample_ns, uint8_t mark,
           an_nec_t *out)
{
  uint32_t i = 0, t, raw = 0, bit;

  if (!s || !out || !n || !sample_ns || sample_ns > 150000 || mark > 1 ||
      !IsLogic(s, n)) return AN_ERR_ARG;
  for (;;) {                                  /* find 9 ms mark + space */
    uint32_t j;
    while (i < n && s[i] != mark) i++;
    if (i >= n) return AN_ERR_NO_SIGNAL;
    t = Run(s, n, &i, sample_ns);
    if (!IN(t, 6750, 11250)) continue;
    j = i;
    t = Run(s, n, &j, sample_ns);
    if (IN(t, 3400, 5600)) { i = j; break; }
    if (IN(t, 1700, 2800) && j < n) {         /* repeat code */
      t = Run(s, n, &j, sample_ns);
      if (!IN(t, 280, 845)) return AN_ERR_TIMING;
      out->raw = 0; out->addr = 0; out->cmd = 0; out->repeat = 1;
      return AN_OK;
    }
    if (j >= n) return AN_ERR_SHORT;
  }
  for (bit = 0; bit < 32; bit++) {
    if (i >= n) return AN_ERR_SHORT;
    t = Run(s, n, &i, sample_ns);             /* mark  */
    if (i >= n) return AN_ERR_SHORT;
    if (!IN(t, 280, 845)) return AN_ERR_TIMING;
    t = Run(s, n, &i, sample_ns);             /* space */
    if (i >= n) return AN_ERR_SHORT;
    if (IN(t, 1180, 2200)) raw |= (uint32_t)1 << bit;
    else if (!IN(t, 390, 735)) return AN_ERR_TIMING;
  }
  t = Run(s, n, &i, sample_ns);               /* stop mark */
  if (t > 845 || (i < n && t < 280)) return AN_ERR_TIMING;
  if ((((raw >> 16) ^ (raw >> 24)) & 0xFF) != 0xFF) return AN_ERR_CHECK;
  out->raw = raw;
  out->addr = (((raw ^ (raw >> 8)) & 0xFF) == 0xFF) ? (uint16_t)(raw & 0xFF)
                                                    : (uint16_t)raw;
  out->cmd = (uint8_t)(raw >> 16);
  out->repeat = 0;
  return AN_OK;
}
/********************************* END OF FILE ********************************/
