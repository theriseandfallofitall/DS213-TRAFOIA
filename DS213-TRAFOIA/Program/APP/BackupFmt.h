/********************* DS213 two-fold-scope project addition *******************
  BackupFmt.h - layout and checks of BACKUP.BIN. Plain C, no hardware: the same
  file is compiled into the PC tests.

  BACKUP.BIN = 512 KB flash image, the 4096-byte settings sector, then one
  4096-byte trailer. Trailer, little-endian:
     0  "DS213BAK"        8 bytes
     8  format version    1
    12  firmware revision
    16  flash size        524288
    20  settings size     4096
    24  CRC-32 of the flash image
    28  CRC-32 of the settings sector
    32  CRC-32 of the 32 bytes above
    36  zeros
*******************************************************************************/
#ifndef __BACKUP_FMT_H
#define __BACKUP_FMT_H
#include <stdint.h>

#define BK_PARAM_VER      0x10          /* first byte of the settings sector      */
#define BK_SECTOR         4096u
#define BK_FLASH_SIZE     (512u*1024u)
#define BK_FILE_SIZE      (BK_FLASH_SIZE + 2u*BK_SECTOR)
#define BK_CLUSTERS       (BK_FILE_SIZE / BK_SECTOR)
#define BK_FORMAT_VER     1u
#define BK_BOOT_SIZE      0x8000u
#define BK_LICENCE_AT     0xFCu         /* per-unit word inside the bootloader    */
#define BK_BOOT_CRC       0x200F3E41u   /* bootloader V3.73C, that word as zero   */

uint32_t BackupCrc(uint32_t crc, const uint8_t *p, uint32_t n);    /* zlib CRC-32, start with 0 */
uint32_t BackupBootCrc(const uint8_t *boot);                       /* 32 KB, licence word as 0  */
void     BackupTrailer(uint8_t *sector, uint32_t fw, uint32_t crcFlash, uint32_t crcSettings);
int      BackupTrailerOk(const uint8_t *sector, uint32_t *crcFlash, uint32_t *crcSettings);
int      BackupSettingsOk(const uint8_t *sector);                  /* version and checksum      */

#endif
