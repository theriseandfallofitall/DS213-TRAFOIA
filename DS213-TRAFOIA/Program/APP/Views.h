/********************* DS213 two-fold-scope project addition *******************
  Views.h - full-screen analysis views: spectrum, XY, meter, persistence, trend,
  pass/fail, pulse decoders and RC time constant. Arithmetic: Analysis.c.
*******************************************************************************/
#ifndef __VIEWS_H
#define __VIEWS_H

  #include "Sys.h"

  enum { VW_NONE, VW_FFT, VW_XY, VW_METER, VW_KEEP, VW_TREND, VW_LIMIT, VW_PULSE, VW_RC, VW_END };

  extern u8 ViewNo;                        /* the view on screen, or the last one    */

  const char *ViewsName(void);
  void ViewsStep(int delta);               /* shelf card: choose without opening     */
  void ViewsEnter(void);                   /* Settings.c opens the page              */
  void ViewsLeave(void);                   /* and closes it: the scope gets its capture back */
  void ViewsRun(void);                     /* one main-loop pass: capture, work, draw */
  void ViewsDraw(void);                    /* write what changed                     */
  void ViewsKeys(u16 act);
  u8   ViewsRemoteOk(u8 op);               /* may the PC do this NAV step?           */

  /* main loop, before CtrlUpdate(item) while a view is open; 0 = skip it. The battery
     tick would put the scope's own trigger type back into the FPGA every 240 ms.    */
  u8   ViewsTouched(u8 item);
  void ViewsYield(void);                   /* put the scope's own capture back (FILE) */

  u8   ViewsOwnCapture(void);              /* 1 = CAP and MEAS would give old values */

  /* host VIEW: n = VW_*, ch 0..3 and time/div index, -1 = leave as it is; 0 = refused */
  u8   ViewsRemote(int n, int ch, int tim);
  u16  ViewsText(char *out, u16 max);      /* the open view as key=value lines       */

#endif
/********************************* END OF FILE ********************************/
