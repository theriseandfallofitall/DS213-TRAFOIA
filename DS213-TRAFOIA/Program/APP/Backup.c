/********************* DS213 two-fold-scope project addition *******************
  Backup.c - see Backup.h and BackupFmt.h.

  Order of writing, so that a switched-off scope never leaves a file that points
  at nothing:
    1. the data, into free clusters     (nothing refers to them yet)
    2. read the data back and compare
    3. the FAT chain, both copies       (still no name points at it)
    4. one directory sector             (the file appears, or changes over)
    5. free the old file's clusters
  Stopping in between leaves at worst some unused clusters marked as used.
  The PC may write to the same disk. If it does during 1 or 2 the backup stops with
  BK_CHANGED, nothing named; during 3 to 5 (under a second) USB is held off.
  Disk writes go through ProgDiskSect(), which holds USB off for each sector and
  refuses the reserved sectors at the end of the disk.
*******************************************************************************/
#include "Backup.h"
#include "Settings.h"

#ifndef BK_CHIP                                   /* the PC tests give their own */
#define BK_CHIP ((const u8*)0x08000000)
#endif
#define BK_FW    8

extern u8  FileBuf[4096];                         /* File.c */
extern u8  PrmHold;                               /* File.c: 1 = SaveParam() writes nothing */
extern u32 SectorSize, SectorAmnt;
extern volatile u32 HostWrites;                   /* AppDisk.c: sectors written by the PC */

static const char NAME[12] = "BACKUP  BIN";

static u32 prmAt(void)     { return (SectorAmnt - 5) * BK_SECTOR; }
static u16 lastClust(void) { return (u16)(SectorAmnt - 11); }   /* cluster N is disk sector N+5 */
static u32 dataAt(u16 c)   { return FILE_BASE_8M + (u32)(c - 2) * BK_SECTOR; }

static u16 fatOf(const u8 *p, u16 c)
{
  u16 w = p[0] | (p[1] << 8);
  return (c & 1) ? (w >> 4) : (w & 0xFFF);
}
static u16 fatGet(u16 c)                           /* from the disk */
{
  u8 b[2];
  ReadDiskData(b, FAT1_BASE_8M + c + c/2, 2);
  return fatOf(b, c);
}
static void fatPut(u8 *fat, u16 c, u16 v)          /* into a copy in RAM */
{
  u8 *p = fat + c + c/2;
  if(c & 1) p[0] = (u8)((p[0] & 0x0F) | (v << 4)), p[1] = (u8)(v >> 4);
  else      p[0] = (u8)v, p[1] = (u8)((p[1] & 0xF0) | ((v >> 8) & 0x0F));
}
static u16 nextFree(u16 c)                         /* 0 = none */
{
  while(++c <= lastClust()) if(!fatGet(c)) return c;
  return 0;
}

/* The firmware's file code has this layout built in; anything else is left alone. */
static u8 diskOk(void)
{
  u8 *b = FileBuf;
  if(SectorSize != BK_SECTOR || SectorAmnt < 400 || SectorAmnt > 2047) return 0;
  ReadDiskData(b, 0, 64);
  return (b[11] | (b[12] << 8)) == BK_SECTOR && b[13] == 1 && (b[14] | (b[15] << 8)) == 1 &&
         b[16] == 2 && (b[17] | (b[18] << 8)) == 512 && (b[22] | (b[23] << 8)) == 1;
}

/* *at = the BACKUP.BIN entry, *unused = the first entry that can take a new name. */
static void findFile(u32 *at, u32 *unused)
{
  u32 sector, n;
  *at = *unused = 0;
  for(sector = ROOT_BASE_8M; sector < FILE_BASE_8M; sector += BK_SECTOR){
    ReadDiskData(FileBuf, sector, BK_SECTOR);
    for(n = 0; n < BK_SECTOR; n += 32){
      u8 *e = FileBuf + n;
      if(e[0] == 0x00 || e[0] == 0xE5){
        if(!*unused) *unused = sector + n;
        if(e[0] == 0x00) return;
      } else if(!(e[11] & 0x18) && !memcmp(e, NAME, 11)){
        *at = sector + n;
        return;
      }
    }
  }
}

static void progress(const char *what, u32 done)
{
  char s[40];
  if(done & 7) return;
  snprintf(s, sizeof s, "%s  %lu%%", what, (unsigned long)(done * 100 / BK_CLUSTERS));
  SettingsStatus(s);
}

static u8 inChain(u16 first, u16 c)
{
  u32 i;
  for(i = 0; i < BK_CLUSTERS && first >= 2 && first <= lastClust(); i++, first = fatGet(first))
    if(first == c) return 1;
  return 0;
}

static u8 gTouched;                               /* the FAT or folder was written */

static u8 run(u8 replace, u32 seen)
{
  u32 at, unused, slot, i, crcFlash = 0, crcSet = 0, a, b;
  u16 c, first, old = 0;

  if(!diskOk()) return BK_DISK;
  SaveParam();                                     /* the sector then holds what is in use now */
  findFile(&at, &unused);
  if(at && !replace) return BK_EXISTS;
  slot = at ? at : unused;
  if(!slot) return BK_DIRFULL;
  for(c = 1, i = 0; i < BK_CLUSTERS; i++) if(!(c = nextFree(c))) return BK_NOSPACE;

  for(c = 1, first = 0, i = 0; i < BK_CLUSTERS; i++){          /* 1. data */
    c = nextFree(c);
    if(!first) first = c;
    if(i < BK_FLASH_SIZE/BK_SECTOR){
      memcpy(FileBuf, BK_CHIP + i*BK_SECTOR, BK_SECTOR);
      crcFlash = BackupCrc(crcFlash, FileBuf, BK_SECTOR);
    } else if(i == BK_CLUSTERS-2){
      FlashRead(FileBuf, prmAt(), BK_SECTOR);
      if(!BackupSettingsOk(FileBuf)) return BK_SETTINGS;
      crcSet = BackupCrc(0, FileBuf, BK_SECTOR);
    } else BackupTrailer(FileBuf, BK_FW, crcFlash, crcSet);
    ProgDiskSect(FileBuf, dataAt(c));
    progress("Backup: writing", i);
  }

  for(c = 1, a = 0, i = 0; i < BK_CLUSTERS; i++){              /* 2. read it back */
    c = nextFree(c);
    ReadDiskData(FileBuf, dataAt(c), BK_SECTOR);
    if(i < BK_FLASH_SIZE/BK_SECTOR) a = BackupCrc(a, FileBuf, BK_SECTOR);
    else if(i == BK_CLUSTERS-2){ if(a != crcFlash || BackupCrc(0, FileBuf, BK_SECTOR) != crcSet) return BK_WRITE; }
    else if(!BackupTrailerOk(FileBuf, &a, &b) || a != crcFlash || b != crcSet) return BK_WRITE;
    progress("Backup: checking", i);
  }

  UsbHold();                                                   /* BackupRun() lets it go */
  if(HostWrites != seen) return BK_CHANGED;
  gTouched = 1;
  ReadDiskData(FileBuf, FAT1_BASE_8M, BK_SECTOR);              /* 3. chain */
  for(c = first, i = 1; i < BK_CLUSTERS; i++){
    u16 next = nextFree(c);
    fatPut(FileBuf, c, next);
    c = next;
  }
  fatPut(FileBuf, c, 0xFFF);
  ProgDiskSect(FileBuf, FAT1_BASE_8M);
  ProgDiskSect(FileBuf, FAT2_BASE_8M);
  if(fatGet(c) != 0xFFF) return BK_WRITE;

  a = slot & ~(BK_SECTOR-1);                                   /* 4. name */
  ReadDiskData(FileBuf, a, BK_SECTOR);
  {
    u8 *e = FileBuf + (slot & (BK_SECTOR-1));
    if(at) old = e[26] | (e[27] << 8);
    memset(e, 0, 32);
    memcpy(e, NAME, 11);
    e[11] = 0x20;
    e[26] = (u8)first, e[27] = (u8)(first >> 8);
    for(i = 0; i < 4; i++) e[28+i] = (u8)(BK_FILE_SIZE >> (8*i));
  }
  ProgDiskSect(FileBuf, a);
  {
    u8 e[32];
    ReadDiskData(e, slot, 32);
    if(memcmp(e, NAME, 11) || (e[26] | (e[27] << 8)) != first) return BK_WRITE;
  }

  if(old >= 2){                                                /* 5. old clusters */
    ReadDiskData(FileBuf, FAT1_BASE_8M, BK_SECTOR);
    for(c = old, i = 0; i < lastClust() && c >= 2 && c <= lastClust() && !inChain(first, c); i++){
      u16 next = fatOf(FileBuf + c + c/2, c);
      fatPut(FileBuf, c, 0);
      c = next;
    }
    ProgDiskSect(FileBuf, FAT1_BASE_8M);
    ProgDiskSect(FileBuf, FAT2_BASE_8M);
  }
  return BK_OK;
}

u8 BackupRun(u8 replace)
{
  u8 on = UsbIsOn(), code;
  gTouched = 0;
  code = run(replace, HostWrites);
  if(on) UsbRelease();
  if(gTouched) UsbRelinkSoon();              /* or the PC would write its old folder back */
  return code;
}

u8 BackupRestore(void)
{
  u32 at, unused, i, crcFlash, crcSet, a = 0, size;
  u16 c, first;
  u8 e[32];

  if(!diskOk()) return BK_DISK;
  findFile(&at, &unused);
  if(!at) return BK_NOFILE;
  ReadDiskData(e, at, 32);
  first = e[26] | (e[27] << 8);
  size = e[28] | ((u32)e[29] << 8) | ((u32)e[30] << 16) | ((u32)e[31] << 24);
  if(size != BK_FILE_SIZE) return BK_SIZE;
  for(c = first, i = 0; i < BK_CLUSTERS; i++, c = fatGet(c))
    if(c < 2 || c > lastClust()) return BK_CHAIN;

  for(c = first, i = 0; i < BK_CLUSTERS-1; i++) c = fatGet(c);    /* trailer first */
  ReadDiskData(FileBuf, dataAt(c), BK_SECTOR);
  if(!BackupTrailerOk(FileBuf, &crcFlash, &crcSet)) return BK_DAMAGED;

  for(c = first, i = 0; i < BK_FLASH_SIZE/BK_SECTOR; i++, c = fatGet(c)){
    ReadDiskData(FileBuf, dataAt(c), BK_SECTOR);
    if(!i && memcmp(FileBuf + BK_LICENCE_AT, BK_CHIP + BK_LICENCE_AT, 4)) return BK_OTHER;
    a = BackupCrc(a, FileBuf, BK_SECTOR);
    progress("Restore: checking", i);
  }
  if(a != crcFlash) return BK_CRCBAD;
  ReadDiskData(FileBuf, dataAt(c), BK_SECTOR);                   /* settings */
  if(BackupCrc(0, FileBuf, BK_SECTOR) != crcSet) return BK_CRCBAD;
  if(!BackupSettingsOk(FileBuf)) return BK_SETTINGS;

  PrmHold = 1;                                    /* or AutoSave would put the old ones back */
  FlashWrite(FileBuf, prmAt());
  FlashRead(FileBuf, prmAt(), BK_SECTOR);
  if(BackupCrc(0, FileBuf, BK_SECTOR) != crcSet){
    PrmHold = 0;
    SaveParam();                                  /* the settings in use, not half a sector */
    return BK_WRITE;
  }
  return BK_OK;
}

const char *BackupText(u8 code)
{
  static const char *const text[] = {
    "Done", "BACKUP.BIN is already there", "Not enough space: 520 KB needed", "Disk folder is full",
    "Disk format not recognised", "Disk write failed the check", "No BACKUP.BIN on the disk",
    "BACKUP.BIN has the wrong size", "BACKUP.BIN is not a good backup", "BACKUP.BIN is damaged",
    "Saved settings are not usable", "Backup is from another scope", "BACKUP.BIN is damaged on disk",
    "The PC used the disk: try again" };
  return code < sizeof text / sizeof text[0] ? text[code] : "Failed";
}
