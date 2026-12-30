/********************* DS213 two-fold-scope project addition *******************
  SerialView.h - UART bit slicing and the decode screen's scroll-back history.
  No hardware access, so tools/checks/test_serial_view.py runs it on a PC.
*******************************************************************************/
#ifndef __SERIALVIEW_H
#define __SERIALVIEW_H

  #include <stdint.h>

  /* what a decoded byte is */
  #define DT_DATA  0
  #define DT_ADDR  1            /* I2C address byte                      */
  #define DT_NAK   2            /* I2C byte was NAKed                    */
  #define DT_MISO  3            /* SPI MISO (vs MOSI) byte               */
  #define DT_FERR  4            /* UART byte without a valid stop bit    */

  /* Slice 8N1 frames out of log[] (one line = bit(s) in mask, idle high).
     spbQ8 = samples per bit * 256. If few or no frames have a valid stop bit the
     line is sliced anyway and every byte is tagged DT_FERR, so a wrong baud rate shows
     garbage instead of nothing. Returns bytes; *bad = rejected frames.          */
  uint16_t UartSlice(const uint8_t *log, uint16_t n, uint8_t mask, uint32_t spbQ8,
                     uint8_t *val, uint8_t *tag, uint16_t max, uint16_t *bad);
  /* shortest complete pulse in samples, 0 = no complete pulse */
  uint16_t LineMinPulse(const uint8_t *log, uint16_t n, uint8_t mask);
  uint16_t LineEdges(const uint8_t *log, uint16_t n, uint8_t mask);
  /* nearest standard rate for a pulse of that many ns, 0 = none within 20% */
  uint32_t BaudFromPulse(uint32_t ns);

  /* ---- history ---- */
  #define CON_RING  2560        /* entries kept (bytes + capture breaks)  */
  #define CON_COLS  48
  #define CON_GUT   6           /* line number / offset gutter            */

  enum { CC_TEXT, CC_GUTTER, CC_RAW, CC_ERR, CC_ADDR, CC_NAK, CC_MISO, CC_ASCII };

  /* row = index in the window, text/color = cols cells, text NUL-terminated */
  typedef void (*ConEmit)(uint16_t row, const char *text, const uint8_t *color);

  void     ConReset(void);
  void     ConGeometry(uint8_t cols, uint8_t hex);   /* hex 0 = text view, 1 = hex grid */
  void     ConPush(uint8_t val, uint8_t tag);
  void     ConBreak(void);                           /* end of one capture       */
  uint16_t ConRows(void);                            /* display rows held        */
  uint32_t ConLines(void);                           /* lines received in total  */
  uint32_t ConDropped(void);                         /* display rows dropped so far */
  void     ConDraw(uint16_t top, uint16_t rows, ConEmit emit);
  uint16_t ConText(uint8_t *out, uint16_t max);      /* newest text, for the host */

  /* One history entry as file text in out[], *k = where to go on (start at 0); 0 = end.
     hex 0: printable bytes as they are, others as <0A>; 1: hex pairs, 16 to a line.
     A mark follows special bytes: A address, N not acknowledged, M MISO, ? bad stop bit. */
  uint8_t  ConExport(uint16_t *k, uint8_t hex, char out[8]);

#endif
/********************************* END OF FILE ********************************/
