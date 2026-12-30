/********************* DS213 two-fold-scope project addition *******************
  GenMath.h - the sums behind the extra generator modes (GenX.c).
  Integer maths only and no hardware, so tools/checks/test_gen_math.py runs it
  on a PC. Limits come from docs/research/hardware-limits.md.
*******************************************************************************/
#ifndef __GENMATH_H
#define __GENMATH_H

  #include <stdint.h>

  #define GM_CLOCK      72000000u   /* timer clock, Hz                             */
  #define GM_CODE_LO    273         /* DAC codes the output buffer is rated for    */
  #define GM_CODE_HI    3822
  #define GM_MV_LO      200         /* the same, in mV with a 3.0 V rail           */
  #define GM_MV_HI      2800
  #define GM_MIN_SAMPLE 72          /* clocks per DAC sample: 1 MS/s               */
  #define GM_MIN_EDGE   4           /* timer counts a square stays high or low     */
  #define GM_BUF        360         /* points in the DMA buffer: one screen trace  */
  #define GM_PTS_MIN    20          /* fewest points in a plain analog cycle       */
  #define GM_PTS_MAX    200
  #define GM_MOD_PTS    12          /* fewest points per carrier cycle in AM / FM  */
  #define GM_NEC_SEGS   67          /* marks and spaces in one NEC frame           */

  typedef struct { uint32_t psc, count, err; } GmTimer;   /* PSC+1, ARR+1, error  */
  typedef struct { uint32_t from, num, steps : 31, log : 1; int32_t span; } GmSweep;  /* Hz * 256, or log2 * 65536 */
  enum { GM_SINE, GM_TRI, GM_SAW };

  /* Best PSC+1 and ARR+1 for num/den clocks; count >= minCount, product >= minTotal. */
  uint32_t GmTimerFor(uint32_t num, uint32_t den, uint32_t minCount, uint32_t minTotal, GmTimer *t);
  uint32_t GmCentiHz(uint32_t clocks, uint32_t mul);       /* mul * 72 MHz / clocks */
  uint32_t GmDuty(uint32_t count, uint32_t percent);       /* counts high, clamped  */
  uint32_t GmAnalogPlan(uint32_t hz, GmTimer *t);          /* returns the points    */
  uint8_t  GmModPlan(uint32_t hz, uint32_t mod, uint32_t dev, uint32_t *cycles, uint32_t *points, GmTimer *t);
  void     GmPulsePlan(uint32_t us, GmTimer *t, uint32_t *high);
  uint32_t GmTraceClocks(uint32_t timeBase);               /* clocks per trace pixel */

  int16_t  GmSin(uint16_t phase);
  int16_t  GmShape(uint8_t shape, uint16_t phase);
  int16_t  GmUser(const uint16_t *cycle, uint32_t points, uint16_t phase, uint16_t lo, uint16_t hi);
  int16_t  GmAm(uint32_t i, uint32_t points, uint32_t cycles, uint32_t depth);
  int16_t  GmFm(uint32_t i, uint32_t points, uint32_t cycles, uint32_t hz, uint32_t dev);
  uint8_t  GmTrace(const uint8_t *px, uint32_t stride, uint32_t points, uint16_t *out, uint32_t amp, uint32_t mid);
  uint16_t GmCode(int32_t sample, uint32_t ampMv, uint32_t midMv);
  uint16_t GmLevel(uint32_t mv);
  uint32_t GmMilliVolt(uint16_t code);

  void     GmSweepInit(GmSweep *s, uint32_t from, uint32_t to, uint32_t steps, uint8_t log, uint32_t points);
  uint32_t GmSweepQ8(const GmSweep *s, uint32_t step);     /* Hz * 256              */
  void     GmSweepTimer(const GmSweep *s, uint32_t step, uint16_t *psc, uint16_t *arr);

  uint32_t GmNecCode(uint32_t addr, uint32_t cmd);
  uint16_t GmNecSegment(uint32_t code, uint32_t i);        /* us; even i = mark     */

  int32_t  GmStep(int32_t v, int32_t steps, int32_t lo, int32_t hi);
  int      GmNumber(const char **p, int32_t *v);           /* 1 read, 0 none, -1 bad */
  int      GmHex(const char **p, uint8_t *out, uint32_t max); /* bytes, -1 bad       */

#endif
/********************************* END OF FILE ********************************/
