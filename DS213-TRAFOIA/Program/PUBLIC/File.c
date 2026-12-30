/********************* (C) COPYRIGHT 2018 e-Design Co.,Ltd. ********************
  File.c Ver: 2.0                                                Author : bure
*******************************************************************************/
#include "File.h"
#include "Sys.h"
#include "Probe.h"
#include "Settings.h"
#include "UserDisk.h"
#include "Decode.h"
#include "Layout.h"

#define PARAM_VER    0x10   // 参数表版本号
#define APP_VER      0x05   // project: app-settings schema (migrates new defaults
                            // WITHOUT bumping PARAM_VER, so calibration is preserved)

u8  SaveByte(u8 *p, u8 Char);
u8  SaveRecd(u8 *p, u8 Recd);

uc8 BmpHead[56]  = { 0x42, 0x4D, 0xF8, 0xB, 0x00, 0x00, 0x00, 0x00, 
                     0x00, 0x00, 0x76, 0x0, 0x00, 0x00, 0x28, 0x00,
                     0x00, 0x00, 0x90, 0x1, 0x00, 0x00, 0xF0, 0x00,
                     0x00, 0x00, 0x01, 0x0, 0x04, 0x00, 0x00, 0x00,
                     0x00, 0x00, 0x82, 0xB, 0x00, 0x00, 0x12, 0x0B,
                     0x00, 0x00, 0x12, 0xB, 0x00, 0x00, 0x00, 0x00,
                     0x00, 0x00, 0x00, 0x0, 0x00, 0x00, 0x00, 0x00};
uc16 BmpColor[]  = { WHT,  CYAN, CYAN_, YEL,  YEL_, PRPL, PRPL_, GRN,   
                     GRN_, GRAY, ORNG,  BLUE, RED,  BLK,  BLK,   BLK};    
uc8 F_NAME[][12] = {"TRACK   DAT", "TRACK   DAT", "SGNAL   BUF", "SGNAL   CSV"};

u8  FileBuf[4096];//, TrckBuf[1440+10];

/*******************************************************************************
 求出当前颜色的对应调色板编号
*******************************************************************************/
u8 Color_Num(u16 Color)
{
  if(Theme){                                    // project: nearest colour of the theme
    u32 best = 0xFFFFFFFF; u8 k = 0;
    for(u8 i = 0; i < 16; i++){
      int b = (Color>>11)-(Palette[i]>>11), g = ((Color>>5)&63)-((Palette[i]>>5)&63), r = (Color&31)-(Palette[i]&31);
      u32 d = 4*b*b + g*g + 4*r*r;
      if(d < best) best = d, k = i;
    }
    return k;
  }
  if(Color == WHT)                 return 0;
  else if((Color & CYAN )== CYAN ) return 1;
  else if((Color & YEL  )== YEL  ) return 3;
  else if((Color & PRPL )== PRPL ) return 5;
  else if((Color & GRN  )== GRN  ) return 7;
  else if((Color & CYAN_)== CYAN_) return 2;
  else if((Color & YEL_ )== YEL_ ) return 4;
  else if((Color & PRPL_)== PRPL_) return 6;
  else if((Color & GRN_ )== GRN_ ) return 8;
  else if((Color & GRAY )== GRAY ) return 9;
  else if((Color & ORNG )== ORNG ) return 10;
  else if((Color & BLUE )== BLUE ) return 11;
  else if((Color & RED  )== RED  ) return 12;
  else                             return 13;
}
/* --- project: settings persistence in a FIXED reserved SPI-flash sector ------
   The OEM stored settings as a <SN>.PRM *file* via the FAT directory. The
   project's AutoSave() writes settings far more often than the OEM (which only
   saved on K4+K2), and the OEM FAT12 directory code accumulates duplicate
   <SN>.PRM/.BAK entries under that load until OpenFileRd() returns a junk match
   -> LoadParam() reads a bad cluster, the checksum fails, and every reboot falls
   back to compile-time defaults (the "settings not kept" bug).
   Fix: store the PRM image in a fixed reserved sector written directly to SPI
   flash (no directory entry, no cluster allocation), so it cannot corrupt the
   root dir no matter how often it is saved. The sector sits just below the
   control-channel cmd/rsp sectors (SectorAmnt-2/-3) and above normal file data. */
extern u32 SectorSize, SectorAmnt;
#define PRM_RSVD_SECT  5
u8  PrmHold;                    // project: restored settings must not be saved over
static u32 PrmSectAddr(void){ return (SectorAmnt - PRM_RSVD_SECT) * SectorSize; }

/*******************************************************************************
  Save Parameter: store current settings in the reserved sector  Return: 0 = OK
*******************************************************************************/
u8 SaveParam(void)
{
  u8  Sum = 0;
  u16 *p = (u16*)FileBuf;
  if(PrmHold || SectorAmnt < PRM_RSVD_SECT) return DISK_ERR;
  Mem32Set((u32*)FileBuf, 0, SectorSize/4);                  // clear whole sector
  *p++ =(Item << 8)+ PARAM_VER;                              // version + Curr Item
  for(u32 i = 0; i < ITEM_END; i++){
    *p++ = Menu[i].Val;
    *p++ = (Menu[i].Src << 8)+(Menu[i].Flg | UPDT);          // Menu[]
  }
  for(u32 i = 0; i < 10; i++){ *p++ = Diff[CH_A][i], *p++ = Diff[CH_B][i]; }
  for(u32 i = 0; i < 10; i++){ *p++ = Gain[CH_A][i], *p++ = Gain[CH_B][i]; }
  *p++ = Slope[CH_A], *p++ = Slope[CH_B];
  for(u32 i = 0; i < 4; i++) *p++ = (Vt[i] << 8)+Yn[i];      // position params
  for(u32 i = 0; i < (SPCL-3); i++) *p++ = Pop[SVOL+i].Val;  // pop settings
  *p++ = (APP_VER << 8);                                     // app schema ver
  *p++ = (u16)(TextSize & 1);
  *p++ = (u16)(ChannelHiddenMask & 0x0F);
  *p++ = (u16)((LastChanSource[0] & 0x0F) | ((LastChanSource[1] & 0x0F) << 4) |
               ((LastChanSource[2] & 0x0F) << 8) | ((LastChanSource[3] & 0x0F) << 12));
  *p++ = (u16)((ProbeEnabled[0] & 1) | ((ProbeEnabled[1] & 1) << 1));
  for(u32 ch = 0; ch < PROBE_CHANNELS; ch++)
    for(u32 range = 0; range < PROBE_RANGES; range++) {
      *p++ = (u16)ProbeOffset[ch][range];
      *p++ = ProbeNoise[ch][range];
    }
  *p++ = (u16)(SlowBackTim | (Theme << 8));                  // app schema 4
  *p++ = UserWaveNo;
  *p++ = Layout;                                             // app schema 5
  for(u32 i = 0; i < 511; i++) Sum += FileBuf[i];            // sector checksum
  FileBuf[511] = (~Sum)+ 1;
  FlashWrite(FileBuf, PrmSectAddr());                        // direct flash write
  return OK;
}
/*******************************************************************************
  Load Parameter: restore settings from the reserved sector     Return: 0 = OK
*******************************************************************************/
u8 LoadParam(void)
{
  u8  Sum = 0;
  u16 *p =(u16*)FileBuf;
  if(SectorAmnt < PRM_RSVD_SECT) return RD_ERR;
  FlashRead(FileBuf, PrmSectAddr(), 512);
  if(PARAM_VER !=(*p & 0xFF)) return VER_ERR;                // version mismatch
  for(u32 i = 0; i < 512; i++) Sum += FileBuf[i];
  if(Sum != 0) return SUM_ERR;                               // checksum error
  Item = *p++ >> 8;                                          // Curr Item
  for(u32 i = 0; i < ITEM_END; i++){
    Menu[i].Val = *p++, Menu[i].Src = *p >> 8;
    Menu[i].Flg = 0xFF & *p++;
  }
  for(u32 i = 0; i < 10; i++){ Diff[CH_A][i] = *p++, Diff[CH_B][i] = *p++; }
  for(u32 i = 0; i < 10; i++){ Gain[CH_A][i] = *p++, Gain[CH_B][i] = *p++; }
  Slope[CH_A] = *p++, Slope[CH_B] = *p++;
  for(u32 i = 0; i < 4; i++){ Vt[i] = *p >> 8, Yn[i] = 0xFF & *p++; }
  for(u32 i = 0; i < (SPCL-3); i++) Pop[SVOL+i].Val = *p++;
  { u8 appver = (u8)(*p++ >> 8);
    if(appver < 2){
      if(appver == 0){ Pop[SVOL].Val = 10; Pop[SPCL].Val = 1; }
      TextSize = 0;
      ChannelHiddenMask = 0;
      LastChanSource[0] = LastChanSource[1] = 2;
      LastChanSource[2] = LastChanSource[3] = 1;
    } else {
      TextSize = (u8)(*p++ & 1);
      ChannelHiddenMask = (u8)(*p++ & 0x0F);
      { u16 packed = *p++;
        for(u32 i=0;i<4;i++) LastChanSource[i] = (u8)((packed >> (4*i)) & 0x0F); }
    }
    ProbeEnabled[0] = ProbeEnabled[1] = 0;
    for(u32 ch = 0; ch < PROBE_CHANNELS; ch++)
      for(u32 range = 0; range < PROBE_RANGES; range++) {
        ProbeOffset[ch][range] = 0;
        ProbeNoise[ch][range] = 0;
      }
    if(appver >= 3) {
      u16 enabled = *p++;
      ProbeEnabled[0] = enabled & 1;
      ProbeEnabled[1] = (enabled >> 1) & 1;
      for(u32 ch = 0; ch < PROBE_CHANNELS; ch++)
        for(u32 range = 0; range < PROBE_RANGES; range++) {
          ProbeOffset[ch][range] = (s16)*p++;
          ProbeNoise[ch][range] = (u8)*p++;
        }
    }
    if(appver >= 4) {
      SlowBackTim = (u8)*p;
      if(SlowBackTim > 21 || Menu[SYN].Val != SLOW) SlowBackTim = 0xFF;
      ThemeApply((u8)(*p++ >> 8));
      UserWaveNo = (u8)(*p++ % 10);
    }
    LayoutSet(appver >= 5 ? (u8)*p++ : LAY_CLASSIC);
  }
  for(u32 i = 0; i < 4; i++) Pop[i].Val = SeekMaxFileNum((u8*)&F_NAME[i][0]);
  return OK;
}
/*******************************************************************************
  Clean stale <SN>.PRM/.BAK directory entries left by the old FAT-file save path
  (settings now live in the reserved sector). One-time on boot; only writes a
  directory sector when it actually changed, so it adds no flash wear once clean.
*******************************************************************************/
void CleanParamDir(void)
{
  u8 FileName[12];
  u32To8HexStr(FileName, GetDev_SN());
  for(u32 addr = FAT_Param.ROOT_BASE; addr < FAT_Param.FILE_BASE; addr += FAT_Param.SEC_LEN){
    u8 dirty = 0;
    ReadDiskData(FileBuf, addr, FAT_Param.SEC_LEN);
    for(u32 n = 0; n < FAT_Param.SEC_LEN; n += 32){
      if(FileBuf[n] == 0x00 || FileBuf[n] == 0xE5) continue;
      u8 same = 1;
      for(u32 i = 0; i < 8; i++) if(FileBuf[n+i] != FileName[i]){ same = 0; break; }
      if(!same) continue;
      u8 *e = &FileBuf[n+8];
      if((e[0]=='P'&&e[1]=='R'&&e[2]=='M') || (e[0]=='B'&&e[1]=='A'&&e[2]=='K')){
        FileBuf[n] = 0xE5; dirty = 1;          // mark entry deleted
      }
    }
    if(dirty) ProgDiskSect(FileBuf, addr);
  }
}
/*******************************************************************************
  查找盘中当前文件类型最大的编号+1              Return: FileName with MaxNum+1
*******************************************************************************/
u16 SeekMaxFileNum(u8 *FileName)
{
  s32 Max = -1;  
  for(u32 pDir = FAT_Param.ROOT_BASE; pDir < FAT_Param.FILE_BASE;){
    ReadDiskData(FileBuf, pDir, FAT_Param.SEC_LEN);
    for(u32 n = 0; n < FAT_Param.SEC_LEN; n += 32){
      s16 Val = -1;
      u16 Same = 1;
      for(u32 i = 0; i < 11; i++){
        if((i < 5 || i > 7) && FileBuf[n+i] != FileName[i]) Same = 0;
      }
      u8 *p = &FileBuf[n+5];
      if(Same) Val = (*p-'0')*100+(*(p+1)-'0')*10+*(p+2)-'0';
      if(Max < Val) Max = Val;
      pDir += 32;
    }
  }  
  if(Max >= 999) Max = -1;     // 超过 999 则从 0 开始
  return Max+1;
}
/*******************************************************************************
  BMP 格式保存当前屏幕显示图像                             Return: 0 = Success
*******************************************************************************/
u8 Snapshot(void)
{
  u8  NumStr[6], FileName[12] = "IMAGE   BMP";
  u16 n = SeekMaxFileNum(FileName);
  u16 pCluster[3];
  u32 pDirAddr[1];
  
  u16To5DecStr(NumStr, n);
  FileName[5] = NumStr[2], FileName[6] = NumStr[3], FileName[7] = NumStr[4];
  if(OpenFileWr(FileBuf, FileName, pCluster, pDirAddr)!=OK) return DISK_ERR;
  memcpy(FileBuf, BmpHead, 54);
  u16 i = 0x0036;                               // 调色板存放开始地址
  for(u32 j = 0; j < 16; j++){
    FileBuf[j*4 +i+0]=((Theme ? Palette[j] : BmpColor[j])& 0xF800)>>8; // Bule
    FileBuf[j*4 +i+1]=((Theme ? Palette[j] : BmpColor[j])& 0x07E0)>>3; // Green
    FileBuf[j*4 +i+2]=((Theme ? Palette[j] : BmpColor[j])& 0x001F)<<3; // Red
    FileBuf[j*4 +i+3]= 0;                       // Alpha
  }
  u16 k = 0;
  i = 0x0076;                                   // 图像数据开始存放地址
  for(u32 y = 0; y < 240; y++){
    for(u32 x = 0; x < 400; x += 2){
      LCD_RdBlock(x, y, x+1, y);
      FileBuf[i++] =(Color_Num(RdPxl()) << 4) | Color_Num(RdPxl());
      if(i >= SectorSize){
        if(ProgFileSec(FileBuf, pCluster)!= OK) return WR_ERR; // 写入数据
        i = 0; 
        if(y > 12){
          MsgPosi();
          PrintStr(TXT2C, CHAR, " Saveing     ");
        }
        if(y > 12) PrintClk(372, 0, (k++ >> 1)& 3);            // 进度指示
      }
    }
  }
  if(i != 0) if(ProgFileSec(FileBuf, pCluster) != OK) return WR_ERR; // 写入数据
  if(CloseFile(FileBuf, 0xBC00, pCluster, pDirAddr)!= OK) return WR_ERR;
  return 0; 
}
/*******************************************************************************
  保存当前屏幕波形轨迹数据                                 Return: 0 = Success 
*******************************************************************************/
u8 SaveTrack(u16 FileNum)
{
  u8  NumStr[6], FileName[12];
  u16 pCluster[3];
  u32 pDirAddr[1];
  u16To5DecStr(NumStr, FileNum);
  memcpy(FileName, &F_NAME[0][0], 12);
  FileName[5] = NumStr[2], FileName[6] = NumStr[3], FileName[7] = NumStr[4];
  { u8 result = OpenFileWr(FileBuf, FileName, pCluster, pDirAddr); if(result != OK) return result; }
  Mem32Set((u32*)FileBuf, 0, 4096/4);
  Mem32Cpy((u32*)FileBuf, (u32*)Track, 360);             // 轨迹数据
  for(u32 j = 0; j < 4; j++) ((u8*)FileBuf)[4*359+j] = Yn[j];     // 轨迹位置
  { u8 result = ProgFileSec(FileBuf, pCluster); if(result != OK) return result; } // 写入数据
  { u8 result = CloseFile(FileBuf, 512*4, pCluster, pDirAddr); if(result != OK) return result; }
  if(Pop[SWAV].Val < Pop[SWAV].Max) Pop[SWAV].Val++;
  return OK;
}
/* project: say what a save is doing. Row 24 of the settings screen, or the bottom
   row of the scope screen when the PC started it. */
void SaveProgress(u8 *name, u32 done, u32 total)
{
  char s[40];
  snprintf(s, sizeof s, "Saving %.8s.%.3s  %lu%%", name, name+8, (unsigned long)(done >= total ? 99 : done*100/total));
  SettingsStatus(s);
}
/* project: wait for a complete 4096-sample buffer, visibly and with a way out.
   A steady input never triggers, so AUTO and SLOW then take an untriggered buffer. */
static u8 WaitBufferFull(void)
{
  u32 fill = SampleFillMs(), t0 = SysMillis(), begin = t0, shown = 0;
  u32 patience = 300+fill/8;                           // time for the part before the trigger
  u8  trig = 0;
  if(Menu[RUN].Val != HOLD && Menu[SYN].Val != AUTO && Menu[SYN].Val != SLOW) patience += 10000;
  KeyAct = 0;
  while(1){
    u32 now = SysMillis();
    u8  st;
    if(KeyAct & Kn_ACTn){ KeyAct = 0; LongKey = 0; return SAVE_STOP; }
    st = FPGA_CtrlRW(CH_A, SMPL_ST);
    if(!FpgaSpiFault) st |= FPGA_CtrlRW(CH_B, SMPL_ST);
    if(FpgaSpiFault) return WR_ERR;
    if(st & FULL) return OK;
    if(!trig && (st & TRIGG)) trig = 1, t0 = now;
    if(now-t0 >= (trig ? fill+fill/4+300 : patience)){
      u16 trg = Menu[TRG].Val;
      if(trig || Menu[RUN].Val == HOLD || patience >= 10000) return SAVE_NOTRIG;
      Menu[TRG].Val = 0xFF;                            // any trigger
      SmplStart();
      Menu[TRG].Val = trg;
      trig = 1, t0 = SysMillis();
    }
    if(now-begin >= 300 && now-shown >= 250){
      char s[48];
      shown = now;
      if(trig) snprintf(s, sizeof s, "Capturing %lu/%lus  any key stops", (unsigned long)((now-t0)/1000), (unsigned long)(fill/1000+1));
      else     snprintf(s, sizeof s, "Waiting for trigger  any key stops");
      SettingsStatus(s);
    }
    Delay_mS(1);
  }
}
/* project: one sample of all four channels; an error instead of invented data. */
static u8 ReadSample(u32 n, u32 *ac, u32 *bd)
{
  *ac = FPGA_SmplRd(A_C_CH);
  if(FpgaSpiFault) return WR_ERR;
  *bd = FPGA_SmplRd(B_D_CH);
  if(FpgaSpiFault) return WR_ERR;
  return (n < 4090 && ((*ac | *bd) & EMPTY)) ? SAVE_NOTRIG : OK;
}
/*******************************************************************************
  加载保存的屏幕波形轨迹数据    Track Data -> FileBuf      Return: 0 = Success 
*******************************************************************************/
u8 LoadTrack(u16 FileNum)
{
  u8  NumStr[6]; 
  u8  FileName[12];
  u16 pCluster[3];
  u32 pDirAddr[1];
  u16To5DecStr(NumStr, FileNum);
  memcpy(FileName, &F_NAME[1][0], 12);
  FileName[5] = NumStr[2], FileName[6] = NumStr[3], FileName[7] = NumStr[4];
  u32 r = OpenFileRd(FileBuf, FileName, pCluster, pDirAddr);
  if(r != OK) return r;
  { u8 result = ReadFileSec(FileBuf, pCluster); if(result != OK) return result; }
  Mem32Cpy((u32*)Recod, (u32*)FileBuf, 360);
  return 0;
}
/*******************************************************************************
  保存采样缓存区数据                                       Return: 0 = Success     
*******************************************************************************/
u8 SaveBuf(u16 FileNum)
{
  u8  NumStr[6], FileName[12];
  u16 pCluster[3];
  u32 pDirAddr[1];
  
  u16To5DecStr(NumStr, FileNum);
  memcpy(FileName, &F_NAME[2][0], 12);
  FileName[5] = NumStr[2], FileName[6] = NumStr[3], FileName[7] = NumStr[4];
  { u8 result = WaitBufferFull(); if(result != OK) return result; }
  SaveProgress(FileName, 0, 5);
  { u8 result = OpenFileWr(FileBuf, FileName, pCluster, pDirAddr); if(result != OK) return result; }
  FPGA_DataWr(A_C_CH, SMPL_RPTR, 0);
  FPGA_DataWr(B_D_CH, SMPL_RPTR, 0); // 读指针清零
  for(u32 i = 0; i < 4; i++){
    u8* p = FileBuf;
    for(u32 n = 0; n <1024; n++){
      u32 SmplAC, SmplBD;
      u8  result = ReadSample(i*1024+n, &SmplAC, &SmplBD);
      if(result != OK) return result;
      *p++ = SmplAC >> 8, *p++ = SmplBD >> 8;
      *p++ = SmplAC &  1, *p++ = SmplBD &  1;
    }
    { u8 result = ProgFileSec(FileBuf, pCluster); if(result != OK) return result; } // 写入数据
    SaveProgress(FileName, i+1, 5);
  }
  Mem32Set((u32*)FileBuf, 0, 1024);
  u16* p =(u16*)FileBuf;
  for(u32 i = 0; i < ITEM_END; i++){
    if(i == RNA || i == RNB || i == TIM || i == T_0 || i == XNP){
      *p++ =  Menu[i].Val;
      *p++ = (Menu[i].Src << 8)+(Menu[i].Flg | UPDT);      // 保存 Menu 中相关的项
    }
  }
  for(u32 i = 0; i < 4; i++) *p++ = (Vt[i] << 8)+Yn[i];    // 保存位置参数
  { u8 result = ProgFileSec(FileBuf, pCluster); if(result != OK) return result; }   // 写入数据
  { u8 result = CloseFile(FileBuf, 0x4200, pCluster, pDirAddr); if(result != OK) return result; }
  if(Pop[SBUF].Val < Pop[SBUF].Max) Pop[SBUF].Val++;
  return 0;
}
/*******************************************************************************
      
*******************************************************************************/
u8 SaveByte(u8 *p, u8 Char)
{
  u16 pCluster[3];
  *p = Char;
  if(++p == FileBuf+SectorSize){
    { u8 result = ProgFileSec(FileBuf, pCluster); if(result != OK) return result; } // 写入数据
    p = FileBuf;
  }
  return OK;
}
/*******************************************************************************
  
*******************************************************************************/
u8 SaveRecd(u8 *p, u8 Recd)
{
  u8 Str[4];
  u8To3DecStr(Str, Recd);
  if(SaveByte(p, Str[0]) != OK) return WR_ERR;
  if(SaveByte(p, Str[1]) != OK) return WR_ERR;
  if(SaveByte(p, Str[2]) != OK) return WR_ERR;
  if(SaveByte(p, ',')    != OK) return WR_ERR;
  return OK;
}
/*******************************************************************************
  保存数据采集缓存区为 CSV 格式                            Return: 0 = Success    
*******************************************************************************/
u8 SaveCsv(u16 FileNum)
{ 
  u8  NumStr[6], Num[4], Ch[4], FileName[12]; 
  u32 k = 0, n = 0;
  u16 pCluster[3];
  u32 pDirAddr[1]; 
  
  u16To5DecStr(NumStr, FileNum);
  memcpy(FileName, &F_NAME[3][0], 12);
  FileName[5] = NumStr[2], FileName[6] = NumStr[3], FileName[7] = NumStr[4];

  u32 Len = 4096;
  { u8 result = WaitBufferFull(); if(result != OK) return result; }
  SaveProgress(FileName, 0, 18);
  { u8 result = OpenFileWr(FileBuf, FileName, pCluster, pDirAddr); if(result != OK) return result; }

  memcpy(FileBuf,     "CH_A", 4);     k+= 4;                            
  memcpy(&FileBuf[k], (u8*)Menu[CPA].STR+ 8*Menu[CPA].Val, 4); k += 4;
  memcpy(&FileBuf[k], (u8*)Menu[RNA].STR+ 8*Menu[RNA].Val, 4); k += 4;                    
  memcpy(&FileBuf[k], ",CH_B", 5);    k += 5;                       
  memcpy(&FileBuf[k], (u8*)Menu[CPB].STR+ 8*Menu[CPB].Val, 4); k += 4;                   
  memcpy(&FileBuf[k], (u8*)Menu[RNB].STR+ 8*Menu[RNB].Val, 4); k += 4;                    
  memcpy(&FileBuf[k], ",CH_C", 5);    k += 5;                          
  memcpy(&FileBuf[k], ",CH_D", 5);    k += 5;                           
  memcpy(&FileBuf[k], ",T_BASE ", 8); k += 8;                        
  memcpy(&FileBuf[k], (u8*)Menu[TIM].STR + 8 * Menu[TIM].Val, 5);  k+= 5;                   
  FileBuf[k] = 0x0D;  k++;                                       
  FileBuf[k] = 0x0A;  k++;

  FPGA_DataWr(A_C_CH, SMPL_RPTR, 0);
  FPGA_DataWr(B_D_CH, SMPL_RPTR, 0); // 读指针清零
  for(u32 i = 0; i < 4096; i++){
    u32 SmplAC, SmplBD;
    { u8 result = ReadSample(i, &SmplAC, &SmplBD); if(result != OK) return result; }
    Ch[0] = SmplAC >> 8, Ch[1] = SmplBD >> 8;
    Ch[2] = SmplAC &  1, Ch[3] = SmplBD &  1;
    for(u32 j = 0; j < 4; j++){
      u8To3DecStr(Num, Ch[j]);
      for(u32 Count = 0; Count < 3; Count++){
        if(Num[Count] == 0) break;
        FileBuf[k++] = Num[Count];
        if(k >= Len){
          { u8 result = ProgFileSec(FileBuf, pCluster); if(result != OK) return result; } // 写入数据
          SaveProgress(FileName, ++n, 18);
          k = 0;
        }
      }
      FileBuf[k++] = 0x2c;
      if(k >= Len){
        { u8 result = ProgFileSec(FileBuf, pCluster); if(result != OK) return result; }   // 写入数据
        SaveProgress(FileName, ++n, 18);
        k = 0;
      }
    }
    FileBuf[k++] = 0x0d;
    if(k >= Len){
      { u8 result = ProgFileSec(FileBuf, pCluster); if(result != OK) return result; }     // 写入数据
      SaveProgress(FileName, ++n, 18);
      k = 0;
    }
    FileBuf[k++] = 0x0a;
    if(k >= Len){
      { u8 result = ProgFileSec(FileBuf, pCluster); if(result != OK) return result; }     // 写入数据
      SaveProgress(FileName, ++n, 18);
      k = 0;
    }
  }
  u32 actualLength = n*Len+k;
  if(k != 0){
    memset(&FileBuf[k],0,(Len-k));
    k=0;
    { u8 result = ProgFileSec(FileBuf, pCluster); if(result != OK) return result; }       // 写入数据
    SaveProgress(FileName, ++n, 18);  
  }
  { u8 result = CloseFile(FileBuf, actualLength, pCluster, pDirAddr); if(result != OK) return result; }
  if(Pop[SCSV].Val < Pop[SCSV].Max) Pop[SCSV].Val++;
  return OK;
}
/******************************** END OF FILE *********************************/


/* Remote numbered tools: probe the directory before any write. */
u8 RemoteFileAction(u8 action, u16 number, u8 overwrite)
{
  u8 name[12], result;
  u16 cluster[3];
  u32 directory[1];
  if(action > 3 || number > 999 || overwrite > 1) return 17;
  memcpy(name, F_NAME[action], 12);
  name[5] = '0'+number/100;
  name[6] = '0'+number/10%10;
  name[7] = '0'+number%10;
  if(action != 1) {
    result = OpenFileRd(FileBuf, name, cluster, directory);
    if(result == OK) return overwrite ? 18 : 16;
    if(result != NEW) return result;
  }
  if(action == 0) return SaveTrack(number);
  if(action == 1) return LoadTrack(number);
  if(action == 2) return SaveBuf(number);
  return SaveCsv(number);
}
