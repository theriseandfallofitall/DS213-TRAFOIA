/********************* DS213 two-fold-scope project addition *******************
  UserFiles.c - see UserFiles.h.
*******************************************************************************/
#include "UserFiles.h"

const char *UserFileError(uint8_t code)
{
  static const char *text[] = { "OK", "not on the disk", "read error", "not understood",
                                "no numbers in it", "too large" };
  return text[code <= UF_SIZE ? code : UF_READ];
}

/* ===================== waveform text ====================================== *
   Numbers separated by spaces, commas, semicolons, tabs or new lines. '#' starts
   a comment. Two optional words: "range <low> <high>" fixes the values that mean
   bottom and top of the output (default: the file's own minimum and maximum), and
   "step" holds each value instead of drawing a line to the next one.
   Any scale from 1e-30 to 1e30.                                                  */

typedef struct {
  UfNext  next;
  float   lo, hi;
  uint8_t ranged, step, bad;
  int     c;
} WaveScan;

static int IsSpace(int c) { return c == ' ' || c == '\t' || c == '\r' || c == '\n' || c == ',' || c == ';'; }

static uint8_t ScanNumber(WaveScan *s, float *out)    /* s->c = first character */
{
  float   v = 0;
  int     scale = 0;
  uint8_t neg = 0, digits = 0, dot = 0;
  int     e = 0, eneg = 0;
  if (s->c == '-' || s->c == '+') { neg = s->c == '-'; s->c = s->next(); }
  for (;; s->c = s->next()) {
    if (s->c == '.' && !dot) { dot = 1; continue; }
    if (s->c < '0' || s->c > '9') break;
    digits = 1;
    if (v < 1e9f) { v = v * 10 + (s->c - '0'); if (dot) scale--; }
    else if (!dot && scale < 100) scale++;
  }
  if (!digits) return 0;
  if (s->c == 'e' || s->c == 'E') {
    s->c = s->next();
    if (s->c == '-' || s->c == '+') { eneg = s->c == '-'; s->c = s->next(); }
    if (s->c < '0' || s->c > '9') return 0;
    for (; s->c >= '0' && s->c <= '9'; s->c = s->next()) if (e < 100) e = e * 10 + s->c - '0';
  }
  if (s->c != -1 && s->c != '#' && !IsSpace(s->c)) return 0;
  e = (eneg ? -e : e) + scale;
  for (; e > 0 && v && v < 1e30f; e--) v *= 10;
  for (; e < 0 && v > 1e-30f; e++) v /= 10;
  if (v > 1e30f) v = 1e30f;
  if (v < 1e-30f) v = 0;
  *out = neg ? -v : v;
  return 1;
}

static uint8_t ScanValue(WaveScan *s, float *out)     /* next sample; 0 = end or error */
{
  for (;;) {
    char    word[6] = { 0 };
    uint8_t n = 0;
    while (IsSpace(s->c)) s->c = s->next();
    if (s->c == -1) return 0;
    if (s->c == '#') { while (s->c != '\n' && s->c != -1) s->c = s->next(); continue; }
    if ((s->c >= '0' && s->c <= '9') || s->c == '-' || s->c == '+' || s->c == '.') {
      if (ScanNumber(s, out)) return 1;
      s->bad = 1; return 0;
    }
    for (; s->c != -1 && s->c != '#' && !IsSpace(s->c); s->c = s->next()) {
      if (n < 5) word[n] = (char)(s->c | 0x20);
      n++;
    }
    if (n == 4 && word[0] == 's' && word[1] == 't' && word[2] == 'e' && word[3] == 'p') { s->step = 1; continue; }
    if (n == 5 && word[0] == 'r' && word[1] == 'a' && word[2] == 'n' && word[3] == 'g' && word[4] == 'e') {
      float lo, hi;
      while (IsSpace(s->c) && s->c != '\n') s->c = s->next();
      if (!ScanNumber(s, &lo)) { s->bad = 1; return 0; }
      while (IsSpace(s->c) && s->c != '\n') s->c = s->next();
      if (!ScanNumber(s, &hi) || hi <= lo) { s->bad = 1; return 0; }
      s->lo = lo; s->hi = hi; s->ranged = 1;
      continue;
    }
    s->bad = 1;
    return 0;
  }
}

static uint16_t ToDac(const WaveScan *s, float v)
{
  if (s->hi <= s->lo) return (DAC_LO + DAC_HI) / 2;     /* a flat file: mid level */
  if (v < s->lo) v = s->lo;
  if (v > s->hi) v = s->hi;
  return (uint16_t)(DAC_LO + (v - s->lo) / (s->hi - s->lo) * (DAC_HI - DAC_LO) + 0.5f);
}

uint8_t WaveParse(UfOpen open, UfNext next, uint16_t out[WAVE_LEN], uint16_t *points)
{
  WaveScan s = { next, 0, 0, 0, 0, 0, 0 };
  float    v, first = 0, prev = 0, lo = 0, hi = 0;
  uint32_t n = 0, i;
  uint16_t k = 0;

  *points = 0;
  if (!open()) return UF_NOFILE;
  s.c = next();
  while (ScanValue(&s, &v)) {
    if (!n || v < lo) lo = v;
    if (!n || v > hi) hi = v;
    if (++n > 60000) return UF_SIZE;
  }
  if (s.bad) return UF_FORMAT;
  if (!n) return UF_EMPTY;
  if (!s.ranged) { s.lo = lo; s.hi = hi; }

  if (!open()) return UF_READ;
  s.c = next();
  for (i = 0; i <= n; i++) {                            /* sample n wraps to sample 0 */
    if (i == n) v = first;
    else if (!ScanValue(&s, &v)) return UF_READ;
    if (!i) first = v;
    else
      for (; k < WAVE_LEN && (uint32_t)k * n < i * WAVE_LEN; k++) {
        int32_t frac = (int32_t)((uint32_t)k * n - (i - 1) * WAVE_LEN);
        out[k] = ToDac(&s, s.step ? prev : prev + (v - prev) * frac / WAVE_LEN);
      }
    prev = v;
  }
  *points = (uint16_t)n;
  return UF_OK;
}

/* ===================== BMP ================================================ */
static uint32_t Le(UfNext next, uint8_t bytes)
{
  uint32_t v = 0;
  uint8_t  i;
  for (i = 0; i < bytes; i++) v |= (uint32_t)(next() & 255) << (8 * i);
  return v;
}

static uint16_t Bgr(uint8_t b, uint8_t g, uint8_t r)    /* the panel wants blue on top */
{
  return (uint16_t)((b >> 3) << 11 | (g >> 2) << 5 | r >> 3);
}

uint8_t BmpDraw(UfNext next, uint16_t maxW, uint16_t maxH, UfRow row, UfPixel pixel)
{
  uint16_t pal[256];
  uint32_t data, head, colours, pos, rowBytes, x, y, i;
  int32_t  w, h;
  uint16_t bpp;
  uint8_t  topDown = 0;

  if (next() != 'B' || next() != 'M') return UF_FORMAT;
  (void)Le(next, 4); (void)Le(next, 4);
  data = Le(next, 4);
  head = Le(next, 4);
  if (head < 40 || head > 200) return UF_FORMAT;
  w = (int32_t)Le(next, 4); h = (int32_t)Le(next, 4);
  if (Le(next, 2) != 1) return UF_FORMAT;
  bpp = (uint16_t)Le(next, 2);
  if (Le(next, 4) != 0) return UF_FORMAT;               /* compressed */
  (void)Le(next, 4); (void)Le(next, 4); (void)Le(next, 4);
  colours = Le(next, 4); (void)Le(next, 4);
  if (h < 0 && h > -100000) { h = -h; topDown = 1; }
  if (w < 1 || h < 1) return UF_FORMAT;
  if (w > maxW || h > maxH) return UF_SIZE;
  if (bpp != 1 && bpp != 4 && bpp != 8 && bpp != 24 && bpp != 32) return UF_FORMAT;
  pos = 14 + 40;
  for (; pos < 14 + head; pos++) (void)next();
  if (bpp <= 8) {
    if (!colours || colours > (1u << bpp)) colours = 1u << bpp;
    for (i = 0; i < 256; i++) pal[i] = 0;
    for (i = 0; i < colours; i++) {
      uint8_t b = (uint8_t)next(), g = (uint8_t)next(), r = (uint8_t)next();
      (void)next();
      pal[i] = Bgr(b, g, r);
    }
    pos += colours * 4;
  }
  if (data < pos || data - pos > 4096) return UF_FORMAT;
  for (; pos < data; pos++) (void)next();

  rowBytes = ((uint32_t)w * bpp + 31) / 32 * 4;
  for (y = 0; y < (uint32_t)h; y++) {
    uint32_t used = 0;
    int      c = 0;
    row((uint16_t)((maxW - w) / 2), (uint16_t)((maxH - h) / 2 + (topDown ? (uint32_t)h - 1 - y : y)), (uint16_t)w);
    for (x = 0; x < (uint32_t)w; x++) {
      if (bpp >= 24) {
        int b = next(), g = next(), r = next();
        used += 3;
        if (bpp == 32) { (void)next(); used++; }
        if (r < 0) return UF_READ;
        pixel(Bgr((uint8_t)b, (uint8_t)g, (uint8_t)r));
      } else {
        uint8_t per = (uint8_t)(8 / bpp), slot = (uint8_t)(x % per);
        if (!slot) { c = next(); used++; if (c < 0) return UF_READ; }
        pixel(pal[(c >> (8 - bpp * (slot + 1))) & ((1 << bpp) - 1)]);
      }
    }
    for (; used < rowBytes; used++) (void)next();
  }
  return UF_OK;
}
/********************************* END OF FILE ********************************/
