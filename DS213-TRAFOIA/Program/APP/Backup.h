/********************* DS213 two-fold-scope project addition *******************
  Backup.h - write BACKUP.BIN to the scope's own USB disk, and put the settings
  sector back from it. Main loop only; uses FileBuf.
*******************************************************************************/
#ifndef __BACKUP_H
#define __BACKUP_H

#include "Sys.h"
#include "BackupFmt.h"

#define BK_OK        0
#define BK_EXISTS    1          /* BACKUP.BIN is there and replace was not asked   */
#define BK_NOSPACE   2
#define BK_DIRFULL   3
#define BK_DISK      4          /* the disk is not formatted as the scope expects  */
#define BK_WRITE     5          /* what was read back differs                      */
#define BK_NOFILE    6
#define BK_SIZE      7
#define BK_DAMAGED   8          /* trailer: not a backup, or damaged               */
#define BK_CRCBAD    9
#define BK_SETTINGS 10
#define BK_OTHER    11          /* made on another scope                           */
#define BK_CHAIN    12
#define BK_CHANGED  13          /* the PC wrote to the disk meanwhile              */

u8 BackupRun(u8 replace);
u8 BackupRestore(void);         /* BK_OK: restart before anything saves again      */
const char *BackupText(u8 code);

#endif
