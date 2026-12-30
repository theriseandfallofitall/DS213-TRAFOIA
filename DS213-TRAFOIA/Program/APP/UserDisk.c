/********************* DS213 two-fold-scope project addition *******************
  UserDisk.c - see UserDisk.h. Runs in the main loop only; shares FileBuf.
*******************************************************************************/
#include "UserDisk.h"
#include "BootLogo.h"

#define LOGO_MS 1500

extern u8 FileBuf[4096];                          /* File.c */

u8  UserWaveNo, UserWaveState = UF_NOFILE, UserLogoUp;
u16 UserWavePoints;

static u8  gName[12];
static u16 gCluster[3], gAt;
static u32 gLeft, gLogoT0;
static u8  gBroken;                                /* the file ended before its stated size */

static u8 FileOpen(void)
{
  u32 dir[1];
  gLeft = 0; gAt = 0; gBroken = 0;
  if(OpenFileRd(FileBuf, gName, gCluster, dir) != OK) return 0;
  gLeft = *(u32*)(FileBuf + (dir[0] & 0xFFF) + 0x1C);
  gAt = FAT_Param.SEC_LEN;                         /* nothing buffered yet */
  return 1;
}

static int FileNext(void)
{
  if(!gLeft) return -1;
  if(gAt >= FAT_Param.SEC_LEN){
    if(ReadFileSec(FileBuf, gCluster) != OK){ gLeft = 0; gBroken = 1; return -1; }
    gAt = 0;
  }
  gLeft--;
  return FileBuf[gAt++];
}

u8 UserWaveLoad(u8 number)
{
  u32 i;
  UserWaveNo = number % 10;
  memcpy(gName, "WAVE0   TXT", 12);
  gName[4] = '0' + UserWaveNo;
  UserWaveState = WaveParse(FileOpen, FileNext, UserWave, &UserWavePoints);
  if(gBroken) UserWaveState = UF_READ;
  if(UserWaveState != UF_OK){
    for(i = 0; i < WAVE_LEN; i++) UserWave[i] = (DAC_LO+DAC_HI)/2;
    UserWavePoints = 0;
  }
  return UserWaveState;
}

static uint32_t FileSize(void) { return gLeft; }
u8 UserBootLogo(void)
{
  memcpy(gName, "BOOT    BMP", 12);
  return BootLogoWrite(FileOpen, FileNext, FileSize);
}

static void LogoRow(u16 x, u16 y, u16 w) { LCD_WrBlock(x, y, x+w-1, y); }

u8 UserLogoShow(void)
{
  memcpy(gName, "LOGO    BMP", 12);
  if(!FileOpen()) return 0;
  Hw.pClrScrn(BLK);
  UserLogoUp = BmpDraw(FileNext, 400, 240, LogoRow, WrPxl) == UF_OK;
  if(!UserLogoUp) Hw.pClrScrn(BLK);
  gLogoT0 = SysMillis();
  return UserLogoUp;
}

void UserLogoEnd(void)
{
  if(!UserLogoUp) return;
  while(SysMillis()-gLogoT0 < LOGO_MS && !(KeyAct & Kn_ACTn)) {}
  UserLogoUp = 0;
  Hw.pClrScrn(BLK);
}
/********************************* END OF FILE ********************************/
