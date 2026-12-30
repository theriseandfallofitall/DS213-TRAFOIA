/********************* DS213 two-fold-scope project addition *******************
  Analysis.h - the arithmetic behind the analysis views: spectrum, persistence,
  averaging, XY, meter, channel maths, pass/fail, trend, RC time constant and
  servo / NEC infrared decoding.

  Integer only, no hardware access, no malloc, no static RAM: every buffer comes
  from the caller. tools/checks/test_analysis.py runs it on a PC.

  A "track" is a row of screen Y values, 0..200, AN_NODATA = no sample there.
  "stride" is the step between two columns: 4 for Track[] in Process.c.
*******************************************************************************/
#ifndef __ANALYSIS_H
#define __ANALYSIS_H

  #include <stdint.h>

  #define AN_NODATA   255
  #define AN_YMAX     200
  #define AN_FFT_N    1024
  #define AN_FFT_BINS 513           /* 0 (DC) .. 512 (half the sample rate)   */

  enum {
    AN_OK            =  0,
    AN_ERR_ARG       = -1,          /* bad argument or non 0/1 logic sample   */
    AN_ERR_NO_SIGNAL = -2,          /* nothing to measure                     */
    AN_ERR_RANGE     = -3,          /* level pinned at the end of the scale   */
    AN_ERR_TIMING    = -4,          /* widths wrong, or too coarsely sampled  */
    AN_ERR_SHORT     = -5,          /* frame cut off                          */
    AN_ERR_CHECK     = -6,          /* check byte wrong                       */
    AN_ERR_UNSETTLED = -7           /* step has not levelled off              */
  };

  /* ---- 1. spectrum ------------------------------------------------------- */
  typedef struct {
    uint16_t bin;                   /* 2..511, 0 = no signal                  */
    uint32_t bin_q8;                /* interpolated bin * 256                 */
    uint64_t freq_mHz;              /* interpolated peak frequency            */
    int32_t  level_cdB;             /* peak bin in 0.01 dB, 0 = full scale    */
  } an_peak;

  /* in: AN_FFT_N samples; it may be the start of work (the caller's copy).
     work: AN_FFT_N words (4096 bytes). height[cols]: 0..200, 200 = full-scale
     sine (amplitude 128), 0 = range_db or more below that. The cols columns
     cover bins 0..512, each showing its strongest bin. peak may be NULL.      */
  int an_spectrum(const uint8_t *in, int32_t *work, uint32_t rate_hz,
                  uint8_t range_db, uint8_t *height, uint16_t cols, an_peak *peak);

  /* ---- 2. persistence envelope and running average ------------------------ */
  void an_env_reset(uint8_t *mn, uint8_t *mx, uint16_t cols);   /* mn > mx = empty */
  void an_env_update(uint8_t *mn, uint8_t *mx, const uint8_t *trk, uint8_t stride,
                     uint16_t cols);
  void an_avg_reset(uint16_t *acc, uint16_t cols);
  /* shift 1..4 = weight 1/2, 1/4, 1/8, 1/16 for the new frame */
  int  an_avg_update(uint16_t *acc, const uint8_t *trk, uint8_t stride,
                     uint8_t *out, uint16_t cols, uint8_t shift);

  /* ---- 3. XY -------------------------------------------------------------- */
  typedef struct { uint16_t x, y, w, h; } an_rect;      /* y counts upwards   */
  /* returns the number of points written; columns with no data are skipped    */
  uint16_t an_xy(const uint8_t *tx, const uint8_t *ty, uint8_t stride, uint16_t cols,
                 const an_rect *r, uint16_t *px, uint16_t *py);

  /* ---- 4. meter ----------------------------------------------------------- */
  typedef struct {
    uint32_t mean_q8;
    uint32_t rms_q8;                /* about the zero level passed in         */
    uint32_t ac_rms_q8;             /* about the mean                         */
    uint32_t period_q8;             /* samples * 256, 0 = none                */
    uint64_t freq_mHz;              /* 0 = none                               */
    int16_t  duty_pm;               /* per mille high, -1 = none              */
    uint16_t pulses;                /* complete high pulses                   */
    uint8_t  min, max, pp;
  } an_meter_t;

  /* hyst: counts each side of the mid level that a sample must pass */
  int an_meter(const uint8_t *s, uint16_t n, uint8_t zero, uint8_t hyst,
               uint32_t rate_hz, an_meter_t *m);

  /* ---- 5. channel maths --------------------------------------------------- */
  enum { AN_ADD, AN_SUB, AN_INV };              /* AN_INV ignores b           */
  /* za, zb = screen row of 0 V for each input, zo = for the result            */
  void an_math(uint8_t op, const uint8_t *a, const uint8_t *b, uint8_t stride,
               uint8_t za, uint8_t zb, uint8_t zo, uint8_t *out, uint16_t cols);

  /* ---- 6. pass / fail ----------------------------------------------------- */
  typedef struct { int32_t lo, hi; uint32_t pass, fail; } an_limit;
  void an_limit_set(an_limit *l, int32_t lo, int32_t hi);   /* clears counters */
  int  an_limit_check(an_limit *l, int32_t value);          /* 1 = pass        */

  /* ---- 7. trend ------------------------------------------------------------ */
  typedef struct { int32_t min, avg, max; } an_point;
  typedef struct { an_point *buf; uint16_t cap, len, head; } an_trend;
  void     an_trend_init(an_trend *t, an_point *buf, uint16_t cap);
  void     an_trend_push(an_trend *t, int32_t min, int32_t avg, int32_t max);
  /* oldest first into out[cols]; returns the columns filled (min(len, cols)).
     A longer history is squeezed: lowest min, mean avg, highest max.          */
  uint16_t an_trend_read(const an_trend *t, an_point *out, uint16_t cols);

  /* ---- 8. RC time constant ------------------------------------------------- */
  /* s[t0] = the last sample before the step. tau_q8 = samples * 256 to 63.2 %.
     The record must hold at least 4 time constants after t0.                  */
  int an_rc_tau(const uint8_t *s, uint16_t n, uint16_t t0, uint32_t *tau_q8);

  /* ---- 9. pulse decoders: s[] holds only 0 and 1 --------------------------- */
  typedef struct {
    uint32_t high_us, min_us, max_us;   /* mean, shortest, longest high pulse */
    uint32_t period_us;                 /* 0 = only one rising edge           */
    int16_t  duty_pm;                   /* -1 = no period                     */
    uint16_t pulses;
    uint8_t  servo;                     /* 1 = 500..2500 us, period 3..40 ms  */
  } an_pwm_t;
  int an_pwm(const uint8_t *s, uint16_t n, uint32_t sample_ns, an_pwm_t *out);

  typedef struct {
    uint32_t raw;                       /* 32 bits, first received = bit 0    */
    uint16_t addr;                      /* 8 bit, or 16 bit (extended NEC)    */
    uint8_t  cmd;
    uint8_t  repeat;                    /* 1 = repeat code, no address/cmd    */
  } an_nec_t;
  /* mark: the sample value while the carrier is on (0 for a receiver module).
     sample_ns at most 150000. The 38 kHz carrier must already be removed.     */
  int an_nec(const uint8_t *s, uint16_t n, uint32_t sample_ns, uint8_t mark,
             an_nec_t *out);

#endif
/********************************* END OF FILE ********************************/
