/********************* DS213 two-fold-scope project addition *******************
  DfuEntry.h - enter the bootloader's DFU mode without the Pause button.
*******************************************************************************/
#ifndef __DFUENTRY_H
#define __DFUENTRY_H

  #include "Sys.h"

  u8   DfuEntryKnown(void);     /* 1 = this exact bootloader was studied        */
  void DfuEntryReset(void);     /* does not return                              */

#endif
/********************************* END OF FILE ********************************/
