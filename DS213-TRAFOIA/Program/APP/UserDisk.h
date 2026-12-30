/********************* DS213 two-fold-scope project addition *******************
  UserDisk.h - loads the files described in UserFiles.h from the USB disk.
*******************************************************************************/
#ifndef __USERDISK_H
#define __USERDISK_H

  #include "Sys.h"
  #include "UserFiles.h"

  extern u8  UserWaveNo;        /* 0..9 = WAVE0.TXT .. WAVE9.TXT               */
  extern u8  UserWaveState;     /* UF_* result of the last load                */
  extern u16 UserWavePoints;    /* numbers found in the file                   */
  extern u16 UserWave[WAVE_LEN];
  u8   UserWaveLoad(u8 number);

  extern u8  UserLogoUp;
  u8   UserLogoShow(void);      /* draw LOGO.BMP; 0 = none or unreadable       */
  void UserLogoEnd(void);       /* keep it up for a moment (a key skips), clear */

#endif
/********************************* END OF FILE ********************************/
