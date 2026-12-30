/********************* DS213 two-fold-scope project addition *******************
  BackupFmt.c - see BackupFmt.h.
*******************************************************************************/
#include "BackupFmt.h"

static const char MAGIC[8] = { 'D','S','2','1','3','B','A','K' };

uint32_t BackupCrc(uint32_t crc, const uint8_t *p, uint32_t n)
{
  static const uint32_t T[16] = {
    0x00000000, 0x1DB71064, 0x3B6E20C8, 0x26D930AC, 0x76DC4190, 0x6B6B51F4, 0x4DB26158, 0x5005713C,
    0xEDB88320, 0xF00F9344, 0xD6D6A3E8, 0xCB61B38C, 0x9B64C2B0, 0x86D3D2D4, 0xA00AE278, 0xBDBDF21C };
  crc = ~crc;
  while(n--){
    crc ^= *p++;
    crc = (crc >> 4) ^ T[crc & 15];
    crc = (crc >> 4) ^ T[crc & 15];
  }
  return ~crc;
}

uint32_t BackupBootCrc(const uint8_t *boot)
{
  static const uint8_t zero[4] = { 0, 0, 0, 0 };
  uint32_t crc = BackupCrc(0, boot, BK_LICENCE_AT);
  crc = BackupCrc(crc, zero, 4);
  return BackupCrc(crc, boot + BK_LICENCE_AT + 4, BK_BOOT_SIZE - BK_LICENCE_AT - 4);
}

static void put32(uint8_t *p, uint32_t v) { p[0] = v; p[1] = v >> 8; p[2] = v >> 16; p[3] = v >> 24; }
static uint32_t get32(const uint8_t *p) { return p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24); }

void BackupTrailer(uint8_t *s, uint32_t fw, uint32_t crcFlash, uint32_t crcSettings)
{
  uint32_t i;
  for(i = 0; i < BK_SECTOR; i++) s[i] = 0;
  for(i = 0; i < 8; i++) s[i] = (uint8_t)MAGIC[i];
  put32(s+8, BK_FORMAT_VER);
  put32(s+12, fw);
  put32(s+16, BK_FLASH_SIZE);
  put32(s+20, BK_SECTOR);
  put32(s+24, crcFlash);
  put32(s+28, crcSettings);
  put32(s+32, BackupCrc(0, s, 32));
}

int BackupTrailerOk(const uint8_t *s, uint32_t *crcFlash, uint32_t *crcSettings)
{
  uint32_t i;
  for(i = 0; i < 8; i++) if(s[i] != (uint8_t)MAGIC[i]) return 0;
  if(get32(s+32) != BackupCrc(0, s, 32) || get32(s+8) != BK_FORMAT_VER) return 0;
  if(get32(s+16) != BK_FLASH_SIZE || get32(s+20) != BK_SECTOR) return 0;
  *crcFlash = get32(s+24);
  *crcSettings = get32(s+28);
  return 1;
}

/* The same two tests LoadParam() makes: version byte, and 512 bytes summing to zero. */
int BackupSettingsOk(const uint8_t *s)
{
  uint8_t sum = 0;
  uint32_t i;
  for(i = 0; i < 512; i++) sum += s[i];
  return s[0] == BK_PARAM_VER && sum == 0;
}
