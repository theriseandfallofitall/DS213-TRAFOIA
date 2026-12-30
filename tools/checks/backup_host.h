/* PC stand-in for the hardware under Backup.c: passed to gcc with -include and
   -D__SYS_H, so the firmware's own Backup.c compiles unchanged against a disk in RAM. */
#ifndef BACKUP_HOST_H
#define BACKUP_HOST_H
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint8_t u8;  typedef uint16_t u16;  typedef uint32_t u32;
typedef int8_t s8;   typedef int16_t s16;   typedef int32_t s32;
typedef const uint8_t uc8;  typedef const uint16_t uc16;
typedef volatile uint8_t vu8;  typedef volatile uint16_t vu16;  typedef volatile uint32_t vu32;
#include "FAT12.h"
extern u8 Chip[];
#define BK_CHIP Chip
void ReadDiskData(u8 *buf, u32 addr, u16 n);
void ProgDiskSect(u8 *buf, u32 addr);
void FlashRead(u8 *buf, u32 addr, u16 n);
void FlashWrite(u8 *buf, u32 addr);
u8   SaveParam(void);
u8   UsbIsOn(void);
u8   UsbHold(void);
void UsbRelease(void);
void UsbRelinkSoon(void);
#endif
