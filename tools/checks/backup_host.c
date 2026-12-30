/* The disk, chip and helpers Backup.c needs, with a switch that cuts the power:
   after WritesLeft sector writes, further writes are lost. */
#include "backup_host.h"
#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API
#endif

API u8 Disk[2048*4096];
API u8 Chip[512*1024];
API u8 Current[4096];                 /* what SaveParam() writes: the settings in use */
u8  FileBuf[4096];
u8  PrmHold;
u32 SectorSize = 4096, SectorAmnt = 2047;
API int WritesLeft = -1;
API int Writes;
API int PcWriteAt = -1;              /* the PC writes a file sector just before this write */
API int UsbOn = 1;
volatile u32 HostWrites;

static void write4k(const u8 *buf, u32 addr)
{
  if(PcWriteAt == Writes && UsbOn) HostWrites++;
  Writes++;
  if(!WritesLeft) return;
  if(WritesLeft > 0) WritesLeft--;
  memcpy(Disk + addr, buf, 4096);
}
void ReadDiskData(u8 *buf, u32 addr, u16 n) { memcpy(buf, Disk + addr, n); }
void FlashRead(u8 *buf, u32 addr, u16 n)    { memcpy(buf, Disk + addr, n); }
void FlashWrite(u8 *buf, u32 addr)          { write4k(buf, addr); }
void ProgDiskSect(u8 *buf, u32 addr)        { if(addr < (SectorAmnt-5)*4096) write4k(buf, addr); }
u8 SaveParam(void)
{
  if(PrmHold) return 10;
  write4k(Current, (SectorAmnt-5)*4096);
  return 0;
}
u8   UsbIsOn(void)    { return (u8)UsbOn; }
u8   UsbHold(void)    { u8 was = (u8)UsbOn; UsbOn = 0; return was; }
void UsbRelease(void) { UsbOn = 1; }
API int Relinks;
void UsbRelinkSoon(void) { Relinks++; }
void SettingsStatus(const char *s) { (void)s; }
API void HostReset(void) { PrmHold = 0; WritesLeft = -1; Writes = 0; PcWriteAt = -1; UsbOn = 1; }
API int  HostSave(void)  { return SaveParam(); }
