/* project: selectable main-screen layouts (positions, scaled plot, big readings). */
#ifndef __LAYOUT_H
#define __LAYOUT_H

#include "Sys.h"

typedef enum { LAY_CLASSIC, LAY_BENCH, LAY_FULL, LAY_LEDGER, LAYOUT_N } layout_id;

typedef struct { u16 x; u8 y, w, h, scale; } LayoutBox;   /* w <= 255, y = lowest row */
typedef struct { u16 x0, y0, x1, y1; } LayoutRect;        /* corners included, y0 = lowest row */

extern u8 Layout;                        /* layout_id, saved with the settings */

void LayoutSet(u8 n);
const char *LayoutName(u8 n);
LayoutRect LayoutPlot(void);             /* where the waveform is on the screen, frame included */

LayoutBox LayoutCell(u16 item);          /* cell of a Menu[] item; new layouts only */
u16  LayoutX(u16 item);
u16  LayoutY(u16 item);
u16  LayoutNext(u16 item, u8 forward);   /* where dial 2 goes: the next cell as they lie on the screen */
u8   LayoutPrefix(u16 item);             /* the cell starts with its channel letter */
void LayoutBegin(u8 was, u8 now);        /* before the cells are drawn: clear leftovers */
void LayoutDirty(void);                  /* a message was written over the cells */
void MsgPosi(void);                      /* place a short message on the bottom row */

void MeterLabel(u16 item, u8 color, u8 mode, u8 *str);
void MeterStr(u8 color, u8 mode, u8 *str);
void MeterEnd(void);
u8   MeterHidden(u16 item, u8 mode);     /* 1 = drawn here, 0 = the classic cell code does it */
void LayoutBar(void);

void ClassicWaveForm(void);              /* Draw.c */
u16  TallGlyph(u16 bits);                /* Draw.c */

#endif
