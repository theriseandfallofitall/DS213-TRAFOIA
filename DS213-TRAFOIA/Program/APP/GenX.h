/********************* DS213 two-fold-scope project addition *******************
  GenX.h - extra generator modes on top of the OUT / FRQ menu items, and OUT OFF.

  GXM_NORMAL is the plain OUT / FRQ generator. Every other mode replaces it until
  OUT or FRQ is changed. The scope always starts in GXM_OFF. Nothing here is saved.
  Limits: docs/research/hardware-limits.md. Include AFTER "Sys.h".
*******************************************************************************/
#ifndef __GENX_H
#define __GENX_H

  enum { GXM_NORMAL, GXM_OFF, GXM_SQR, GXM_SINE, GXM_TRI, GXM_SAW, GXM_USER, GXM_NOISE, GXM_DC,
         GXM_SERVO, GXM_PULSE, GXM_BURST, GXM_SWEEP, GXM_AM, GXM_FM, GXM_TRACE, GXM_UART, GXM_IR, GXM_N };

  enum { GXP_FREQ, GXP_DUTY, GXP_AMP, GXP_MID, GXP_SERVO, GXP_WIDTH, GXP_COUNT, GXP_STOP,
         GXP_TIME, GXP_LOG, GXP_MOD, GXP_DEPTH, GXP_DEV, GXP_CHAN, GXP_RATE, GXP_BAUD, GXP_GAP,
         GXP_ADDR, GXP_CMD, GXP_REPEAT, GXP_N };

  enum { GXE_OK, GXE_HARDWARE, GXE_MODE, GXE_RANGE, GXE_NUMBER, GXE_BUSY, GXE_NOTRACE, GXE_CONFIRM, GXE_FIT, GXE_TEXT };

  #define GENX_NOTICE "OUT: 0-3 V, inputs only, do not short"
  #define GENX_TEXT   40                       /* longest UART message, bytes     */

  /* --- for a menu or the header --- */
  u8   GenXMode(void);                         /* GXM_*                           */
  u8   GenXIsOff(void);                        /* 1 = OUT is high impedance       */
  u8   GenXStart(u8 mode);                     /* GXE_*; a refusal changes nothing */
  void GenXOff(void);                          /* OUT OFF                         */
  void GenXOn(void);                           /* back to the OUT / FRQ generator */
  u8   GenXFire(void);                         /* PULSE, BURST, one-shot UART, IR */
  u8   GenXBusy(void);                         /* 1 = a one-shot is still going   */
  s32  GenXGet(u8 par);                        /* GXP_*                           */
  u8   GenXPut(u8 par, s32 value);             /* GXE_*; applied at once if in use */
  void GenXStep(u8 mode, u8 par, s32 steps);   /* one dial click = +1 or -1, for this mode */
  u8   GenXUses(u8 mode, u8 nth);              /* nth parameter of a mode, GXP_N = no more */
  const char *GenXModeName(u8 mode);
  const char *GenXParName(u8 par);
  void GenXParText(u8 par, char *out, u16 room);   /* "1000 Hz"                   */
  void GenXStatus(char *out, u16 room);        /* what is really being sent       */
  u8   GenXSetText(const u8 *bytes, u8 n);     /* UART message                    */
  const char *GenXError(u8 code);
  /* GXM_SERVO can move a motor: ask the user before the first GenXStart(). */

  /* --- hooks --- */
  void GenXBoot(void);                         /* Main.c, in place of SO_DGTL     */
  u8   GenXKeeps(void);                        /* GenApply: 1 = leave OUT alone   */
  u8   GenXTick(void);                         /* GenTick: 1 = not the normal one */
  void GenXRelease(void);                      /* next GenApply turns the output on */
  void GenXCalibrate(void);                    /* Correction: end an extra mode   */
  u8   GenXNoticeDue(void);                    /* 1 once after a new mode starts  */
  void GenXCommand(const char *args, char *rsp, u16 room);   /* "GEN ..."          */

#endif
/********************************* END OF FILE ********************************/
