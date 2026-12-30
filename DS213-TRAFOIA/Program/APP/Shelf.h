/********************* DS213 two-fold-scope project addition *******************
  Shelf.h - the quick menu: a strip of cards over the lower part of the plot
  while the trace above it stays live, plus the flicker-free text boxes the
  full-screen settings pages are drawn with.
*******************************************************************************/
#ifndef __SHELF_H
#define __SHELF_H

  #include "Sys.h"

  #define SHELF_H      102      /* the shelf owns LCD rows 0..SHELF_H-1        */
  #define SHELF_SHOWN  3        /* cards side by side                          */

  /* one piece of text inside a box: dx, dy from its lower left corner */
  typedef struct { u16 dx; u8 dy, gw, gh; u16 color; const char *text; } UiText;

  /* boxes that are on the LCD now; a box is written only when it would change */
  enum { UI_HEAD, UI_TITLE, UI_COUNT, UI_RULE, UI_MSG, UI_FOOT, UI_ROW0, UI_ROWS = 6,
         UI_CARD0 = UI_ROW0, UI_VIEW = UI_ROW0+UI_ROWS, UI_END = UI_VIEW+12 };

  void UiForget(void);          /* the LCD was painted over: write every box again */
  void UiFill(u16 x, u16 y, u16 w, u16 h, u16 color);
  void UiBox(u8 slot, u16 x, u16 y, u16 w, u8 h, u16 back, const UiText *t, u8 n);
  void UiTitle(u16 y, const char *title, const char *count);
  void UiFooter(const char *hint);
  u16  UiAccent(void);
  u16  UiPanel(void);
  u16  UiMuted(void);

  void ShelfOpen(u8 generator, u8 fresh);  /* fresh: start at the first card   */
  void ShelfClose(void);                   /* give plot, marks and cells back  */
  void ShelfDraw(void);                    /* every main-loop pass while open  */
  void ShelfKeys(u16 act);
  void ShelfStatus(const char *s);         /* progress of a long job           */
  u8   ShelfRemoteOk(u8 op);               /* may the PC do this NAV step?     */

  /* the scope screen's short way to the trigger level */
  u8   PauseTap(u16 keys, u8 open, u32 now);  /* K4 pressed and let go, nothing else used */
  void ChannelJump(void);                     /* select the mode of the next shown channel */
  void TrigLevelJump(u8 back);                /* select it; back: a second time returns   */
  void TrigLevelTurn(u16 act, u8 tenfold, u32 now);

#endif
/********************************* END OF FILE ********************************/
