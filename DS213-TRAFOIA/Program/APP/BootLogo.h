/********************* DS213 two-fold-scope project addition *******************
  BootLogo.h - replaces the picture the bootloader shows at every power-on and in
  DFU mode with BOOT.BMP from the USB disk.

  It is a plain 256 x 64, 16 colour BMP in five flash pages of its own. The
  bootloader draws it without checking it, so a write that is cut off leaves a
  spoilt picture and nothing else. This file is the only code that writes there.
*******************************************************************************/
#ifndef __BOOTLOGO_H
#define __BOOTLOGO_H
#include <stdint.h>

#define BL_BASE   0x0807D800u
#define BL_SIZE   8310u                /* 118 header + 256*64/2 */
#define BL_PAGE   2048u
#define BL_PAGES  5u                   /* up to 0x0807FFFF; the FPGA image ends at 0x0807B6D8 */

enum { BL_OK, BL_SAME, BL_NOFILE, BL_FORMAT, BL_READ, BL_LOCKED, BL_WRITE,
       BL_OTHER };                     /* something else is stored behind the picture: nothing changed */

/* open: 1 = file found, at its start. next: the next byte, -1 = end. size: of the open file. */
uint8_t BootLogoWrite(uint8_t (*open)(void), int (*next)(void), uint32_t (*size)(void));
uint8_t UserBootLogo(void);            /* UserDisk.c: the same, from BOOT.BMP */
#endif
