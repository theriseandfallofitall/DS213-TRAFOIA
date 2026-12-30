/* PC stand-in for the hardware part of Sys.h. Passed to gcc with -include and
   -D__SYS_H, so the firmware's own Shelf.c, Settings.c, Draw.c, Menu.c, Process.c
   and Func.c compile unchanged against a simulated LCD. */
#ifndef SHELF_HOST_H
#define SHELF_HOST_H
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint8_t u8;   typedef uint16_t u16;  typedef uint32_t u32;  typedef uint64_t u64;
typedef int8_t s8;    typedef int16_t s16;   typedef int32_t s32;
typedef const uint8_t uc8;    typedef const uint16_t uc16;    typedef const uint32_t uc32;
typedef volatile uint8_t vu8; typedef volatile uint16_t vu16; typedef volatile uint32_t vu32;
#define DISABLE 0
#define ENABLE  1
#include "DS213HwDriver.h"
#include "Fpga.h"
#include "Func.h"
#include "Process.h"
#include "Menu.h"
#include "Draw.h"
#include "Calibrat.h"
/* the parts of Sys.h and File.h that touch no register */
#define CALIBRAT(k, n) (((k)*(n)+512)/1024)
#define K1 1
#define K2 2
#define K3 4
#define K4 8
#define K1_ACTn 0x0010
#define K2_ACTn 0x0020
#define K3_ACTn 0x0040
#define K4_ACTn 0x0080
#define K4_ACTp 0x0800
#define ENCD_1p 0x1000
#define ENCD_1n 0x2000
#define ENCD_2p 0x4000
#define ENCD_2n 0x8000
#define ENCDBIT 0xF000
#define CHAR 0
#define INVR 1
#define SYMB 2
#define VOID 4
#define OK 0
#define OVER 3
#define NEW 4
#define WR_ERR 9
#define SAVE_STOP 20
#define SAVE_NOTRIG 21
extern HwDrvDef Hw;
extern vu16 PD_Cnt;
extern u8 Flashing, PwrDownEn;
extern u16 Vsum, nKeySt;
extern volatile u16 KeyAct;
extern vu8 LongKey;
extern volatile u8 FpgaSpiFault;
void Delay_mS(vu32 ms);
void NVIC_SystemReset(void);
u32  SysMillis(void);
void Beep_mS(u16 ms);
void WrPxl(u16 c);
void PxlPosi(u16 x, u16 y);
void LCD_WrBlock(u16 x1, u16 y1, u16 x2, u16 y2);
void DispStr(u16 x, u16 y, u16 color, u8 mode, u8 *s);
void SmplStart(void);
void TrackClr(void);
u16 FPGA_SmplRd(u8 dev);
u8 FPGA_ByteRd(u8 dev, u8 cmd);
u8 FPGA_CtrlRW(u8 dev, u8 cmd);
u8 FPGA_ByteWr(u8 dev, u8 cmd, u8 v);
u8 FPGA_DataWr(u8 dev, u8 cmd, u16 v);
void SetRangeA(u8 r); void SetRangeB(u8 r); void SetBase(u8 b);
void SetOffsetA(u8 r, u8 o); void SetOffsetB(u8 r, u8 o);
void SetTriggTyp(u8 t, u8 s); void SetPreSmplDpth(u16 d);
u16 SeekMaxFileNum(u8 *name);
u8 OpenFileRd(u8 *b, u8 *name, u16 *cluster, u32 *dir); u8 OpenFileWr(u8 *b, u8 *name, u16 *cluster, u32 *dir);
u8 ProgFileSec(u8 *b, u16 *cluster); u8 CloseFile(u8 *b, u32 len, u16 *cluster, u32 *dir);
u8 SaveParam(void); u8 SaveTrack(u16 n); u8 LoadTrack(u16 n); u8 SaveBuf(u16 n); u8 SaveCsv(u16 n);
/* Func.c swaps bytes with two ARM instructions; nothing drawn here uses them */
#define asm(...)
#endif
