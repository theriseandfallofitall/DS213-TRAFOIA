/********************* DS213 two-fold-scope project addition *******************
  SerialView.c - see SerialView.h.
*******************************************************************************/
#include "SerialView.h"
#include <string.h>

/* ===================== UART slicing ====================================== */
#define BIT(i)  ((log[i] & mask) ? 1 : 0)
/* centre of bit b of a frame starting at edge e: 0 = start, 1..8 = data, 9 = stop */
#define MID(e, b)  ((e) + (((uint32_t)(2 * (b) + 1) * spbQ8) >> 9))

static uint8_t FrameByte(const uint8_t *log, uint8_t mask, uint32_t spbQ8, uint32_t e)
{
  uint8_t b, val = 0;
  for (b = 0; b < 8; b++) if (BIT(MID(e, b + 1))) val |= (uint8_t)(1u << b);
  return val;
}

uint16_t UartSlice(const uint8_t *log, uint16_t n, uint8_t mask, uint32_t spbQ8,
                   uint8_t *val, uint8_t *tag, uint16_t max, uint16_t *bad)
{
  uint32_t i, high, lead, idleAt = 0, start = 0, lastStop = 0;
  uint16_t got = 0, rejected = 0, chain = 0;     /* chain = good frames since the last bad one */
  uint8_t  locked = 0, seeking = 0;

  if (bad) *bad = 0;
  if (n < 16 || spbQ8 < 512) return 0;

  /* A window can open in the middle of a byte. No 8N1 frame holds ten high bits in
     a row, so an edge after that much idle is certainly a start bit. What was read
     before it is kept only if it fits (see below). A window that opens with six
     idle bits, as a triggered one does, needs no such check.                     */
  for (lead = 0; lead < n && BIT(lead); lead++) {}
  if (lead * 256 < spbQ8 * 6)
    for (i = 1, high = BIT(0); i < n; i++) {
      if (BIT(i)) { high++; continue; }
      if (high * 256 >= spbQ8 * 10 && MID(i, 9) < n && !BIT(MID(i, 0)) && BIT(MID(i, 9))) {
        start = i; idleAt = i - high; break;
      }
      high = 0;
    }

  /* Strict pass: only frames with a valid stop bit. Until the first one, ask for
     1.5 idle bits before the edge (1 bit if the idle reaches the window start).  */
  for (i = 1; i < n && got < max; ) {
    if (start && i >= start) {
      /* Fits = six good frames in a row, or the last stop bit is where the idle began. */
      uint8_t keep = chain >= 6 || (chain && (lastStop - idleAt) * 256 <= spbQ8 * 3 / 4);
      if (!keep) chain = 0;
      memmove(val, val + got - chain, chain);
      memmove(tag, tag + got - chain, chain);
      got = chain; start = 0; locked = 1; seeking = 0;
    }
    if (!(BIT(i - 1) && !BIT(i))) { i++; continue; }
    if (MID(i, 9) >= n) break;
    if (BIT(MID(i, 0))) { i++; continue; }
    if (!locked) {
      uint32_t run = 0;
      while (run < i && BIT(i - 1 - run) && run * 512 < spbQ8 * 3) run++;
      if (run * 512 < spbQ8 * 3 && !(run == i && run * 256 >= spbQ8)) { i++; continue; }
    }
    if (!BIT(MID(i, 9))) {
      rejected++; chain = 0;
      if (locked && !seeking) {                  /* show one marked byte, then look for the next start */
        tag[got] = DT_FERR;
        val[got++] = FrameByte(log, mask, spbQ8, i);
        seeking = 1;
      }
      i++; continue;
    }
    locked = 1; seeking = 0; chain++; lastStop = MID(i, 9);
    tag[got] = DT_DATA;
    val[got++] = FrameByte(log, mask, spbQ8, i);
    i = lastStop + 1;
  }
  if (bad) *bad = rejected;
  /* Many rejects mean the good ones are luck: the baud rate is wrong. */
  if (got && !(rejected >= 8 && rejected * 4 >= got)) return got;
  got = 0;

  /* Loose pass: nothing framed. Show what a UART at this rate would have read. */
  for (i = 1; i < n && got < max; ) {
    uint32_t end;
    if (!(BIT(i - 1) && !BIT(i))) { i++; continue; }
    end = MID(i, 9);
    if (end >= n) break;
    tag[got] = DT_FERR;
    val[got++] = FrameByte(log, mask, spbQ8, i);
    i = end + 1;
  }
  return got;
}

uint16_t LineEdges(const uint8_t *log, uint16_t n, uint8_t mask)
{
  uint16_t i, edges = 0;
  for (i = 1; i < n; i++) if (BIT(i) != BIT(i - 1)) edges++;
  return edges;
}

uint16_t LineMinPulse(const uint8_t *log, uint16_t n, uint8_t mask)
{
  uint16_t i, last = 0, best = 0;
  for (i = 1; i < n; i++) {
    if (BIT(i) == BIT(i - 1)) continue;
    if (last && (!best || i - last < best)) best = (uint16_t)(i - last);
    last = i;
  }
  return best;
}

uint32_t BaudFromPulse(uint32_t ns)
{
  static const uint32_t rate[] = { 300, 1200, 2400, 4800, 9600, 19200, 38400,
                                   57600, 115200, 230400, 460800, 921600 };
  uint8_t i;
  for (i = 0; ns && i < sizeof rate / sizeof rate[0]; i++) {
    uint32_t bit = 1000000000u / rate[i];
    if (ns >= bit - bit / 5 && ns <= bit + bit / 5) return rate[i];
  }
  return 0;
}

/* ===================== history ============================================ *
   One uint16_t per entry: value, tag << 8, and two flags. A line ends at CR, at
   an LF that does not follow a CR, or at a capture break.                       */
#define E_BREAK 0x8000u
#define E_JOIN  0x4000u         /* LF right after CR: part of the same line end */
#define E_VAL(e) ((uint8_t)(e))
#define E_TAG(e) ((uint8_t)(((e) >> 8) & 7))

static uint16_t ring[CON_RING];
static uint16_t oldest, held;
static uint32_t linesGone, bytesGone, rowsGone;
static uint8_t  geoCols = CON_COLS, geoHex;

static uint16_t At(uint16_t k) { uint16_t i = (uint16_t)(oldest + k); return ring[i >= CON_RING ? i - CON_RING : i]; }

static uint8_t EndsLine(uint16_t e)
{
  if (e & E_BREAK) return 1;
  if (E_TAG(e) != DT_DATA || (e & E_JOIN)) return 0;
  return E_VAL(e) == '\n' || E_VAL(e) == '\r';
}

void ConReset(void) { oldest = held = 0; linesGone = bytesGone = rowsGone = 0; }
void ConGeometry(uint8_t cols, uint8_t hex)
{
  geoCols = cols > CON_COLS ? CON_COLS : cols;
  geoHex = hex;
  rowsGone = 0;
}
uint32_t ConDropped(void) { return rowsGone; }

static void Put(uint16_t e)
{
  if (held == CON_RING) {                 /* full: drop the oldest eighth, to a line end */
    uint16_t before = ConRows(), k = 0;
    while (k < held) {
      uint16_t old = At(k++);
      if (!(old & E_BREAK)) bytesGone++;
      if (EndsLine(old)) { linesGone++; if (k >= CON_RING / 8) break; }
      else if (k >= CON_RING / 2) break;  /* one endless line: cut it anyway     */
    }
    oldest = (uint16_t)((oldest + k) % CON_RING);
    held = (uint16_t)(held - k);
    k = ConRows();
    if (before > k) rowsGone += (uint32_t)(before - k);
  }
  ring[(oldest + held) % CON_RING] = e;
  held++;
}

void ConPush(uint8_t val, uint8_t tag)
{
  uint16_t e = (uint16_t)(val | ((uint16_t)(tag & 7) << 8));
  if (val == '\n' && tag == DT_DATA && held) {
    uint16_t last = At((uint16_t)(held - 1));
    if (!(last & E_BREAK) && E_TAG(last) == DT_DATA && E_VAL(last) == '\r') e |= E_JOIN;
  }
  Put(e);
}

void ConBreak(void)
{
  uint16_t last;
  if (!held) return;
  last = At((uint16_t)(held - 1));
  if (EndsLine(last) || (last & E_JOIN)) return;
  Put(E_BREAK);
}

uint32_t ConLines(void)
{
  uint32_t lines = linesGone;
  uint16_t k;
  for (k = 0; k < held; k++) if (EndsLine(At(k))) lines++;
  if (held) {
    uint16_t last = At((uint16_t)(held - 1));
    if (!EndsLine(last) && !(last & E_JOIN)) lines++;
  }
  return lines;
}

/* ---- layout: one pass over the history, one row buffer ---- */
static struct {
  char     text[CON_COLS + 1];
  uint8_t  color[CON_COLS];
  uint16_t row, top, rows;
  uint8_t  col, open;
  ConEmit  emit;
} lay;

static void RowOpen(uint32_t number, uint8_t numbered)
{
  uint8_t i;
  if (lay.emit) {
    memset(lay.text, ' ', geoCols);
    lay.text[geoCols] = 0;
    memset(lay.color, CC_TEXT, sizeof lay.color);
    memset(lay.color, CC_GUTTER, CON_GUT);
    if (numbered)
      for (i = CON_GUT - 1; i > 0; i--) {
        uint8_t d = (uint8_t)(geoHex ? number & 15 : number % 10);
        lay.text[i - 1] = (char)(d < 10 ? '0' + d : 'A' + d - 10);
        number = geoHex ? number >> 4 : number / 10;
        if (!number && !geoHex) break;
      }
  }
  lay.col = CON_GUT;
  lay.open = 1;
}

static void RowClose(void)
{
  if (!lay.open) return;
  if (lay.emit && lay.row >= lay.top && lay.row - lay.top < lay.rows)
    lay.emit((uint16_t)(lay.row - lay.top), lay.text, lay.color);
  lay.row++;
  lay.open = 0;
}

static void Cell(uint8_t at, char c, uint8_t color)
{
  if (lay.emit && at < geoCols) { lay.text[at] = c; lay.color[at] = color; }
}

static void HexCells(uint8_t at, uint8_t v, uint8_t color)
{
  static const char digit[] = "0123456789ABCDEF";
  Cell(at, digit[v >> 4], color);
  Cell((uint8_t)(at + 1), digit[v & 15], color);
}

static uint8_t TagHue(uint8_t tag, uint8_t plain)
{
  return tag == DT_ADDR ? CC_ADDR : tag == DT_NAK ? CC_NAK : tag == DT_MISO ? CC_MISO
       : tag == DT_FERR ? CC_ERR : plain;
}

static uint16_t Layout(uint16_t top, uint16_t rows, ConEmit emit)
{
  uint32_t line = linesGone + 1, byte = bytesGone;
  uint16_t k;
  uint8_t  perRow = (uint8_t)((geoCols - CON_GUT) / 4), inRow = 0, fresh = 1;

  lay.row = 0; lay.top = top; lay.rows = rows; lay.emit = emit; lay.open = 0;
  for (k = 0; k < held; k++) {
    uint16_t e = At(k);
    uint8_t  v = E_VAL(e), tag = E_TAG(e);
    uint8_t  printable = (v >= 0x20 && v < 0x7F);
    if (geoHex) {
      if (e & E_BREAK) { RowClose(); inRow = 0; continue; }
      if (inRow == perRow) { RowClose(); inRow = 0; }
      if (!lay.open) RowOpen(byte, 1);
      HexCells((uint8_t)(CON_GUT + inRow * 3), v, TagHue(tag, CC_TEXT));
      Cell((uint8_t)(CON_GUT + perRow * 3 + inRow), printable ? (char)v : '.', CC_ASCII);
      inRow++; byte++;
      continue;
    }
    if (e & E_JOIN) continue;
    if (EndsLine(e)) {
      if (!lay.open && fresh) RowOpen(line, 1);          /* an empty line is a row too */
      RowClose(); line++; fresh = 1;
      continue;
    }
    {
      uint8_t raw = !(tag == DT_DATA && (printable || v == '\t'));
      if (lay.open && lay.col + (raw ? 2 : 1) > geoCols) RowClose();
      if (!lay.open) { RowOpen(line, fresh); fresh = 0; }
      if (raw) { HexCells(lay.col, v, TagHue(tag, CC_RAW)); lay.col = (uint8_t)(lay.col + 2); }
      else     { Cell(lay.col, v == '\t' ? ' ' : (char)v, CC_TEXT); lay.col++; }
    }
  }
  RowClose();
  return lay.row;
}

uint16_t ConRows(void) { return Layout(0, 0, 0); }
void ConDraw(uint16_t top, uint16_t rows, ConEmit emit) { (void)Layout(top, rows, emit); }

uint16_t ConText(uint8_t *out, uint16_t max)
{
  uint16_t k = held > max ? (uint16_t)(held - max) : 0, n = 0;
  for (; k < held && n < max; k++) {
    uint16_t e = At(k);
    uint8_t  v = E_VAL(e);
    if (e & E_JOIN) continue;
    if (EndsLine(e)) out[n++] = '\n';
    else out[n++] = (E_TAG(e) == DT_DATA && ((v >= 0x20 && v < 0x7F) || v == '\t')) ? v : '.';
  }
  return n;
}

uint8_t ConExport(uint16_t *k, uint8_t hex, char out[8])
{
  static const char digit[] = "0123456789ABCDEF", mark[] = " ANM?";
  static uint8_t inRow;
  uint8_t n = 0;
  if (!*k) inRow = 0;
  while (*k < held) {
    uint16_t e = At((*k)++);
    uint8_t  v = E_VAL(e), tag = E_TAG(e);
    if (hex ? (e & E_BREAK) : EndsLine(e)) { out[n++] = '\r'; out[n++] = '\n'; inRow = 0; return n; }
    if (!hex && (e & E_JOIN)) continue;
    if (!hex && tag == DT_DATA && ((v >= 0x20 && v < 0x7F) || v == '\t')) { out[n++] = (char)v; return n; }
    if (hex && inRow == 16) { out[n++] = '\r'; out[n++] = '\n'; inRow = 0; }
    inRow++;
    if (!hex) out[n++] = '<';
    out[n++] = digit[v >> 4]; out[n++] = digit[v & 15];
    if (hex || tag) out[n++] = mark[tag < 5 ? tag : 0];
    if (!hex) out[n++] = '>';
    return n;
  }
  return 0;
}
/********************************* END OF FILE ********************************/
