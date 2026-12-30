/**********************(C) COPYRIGHT 2018 e-Design Co.,Ltd.*********************
  DS213_APP AppDisk.c                                    Author : bure & SNAKE
*******************************************************************************/
#include "Sys.h"
#include "Control.h"                  // project: host/LLM control channel

#define TXFR_IDLE      0
#define TXFR_ONGOING   1

#define W_ADDR         0
#define ADDR           1
#define H_ADDR         2
#define OFFSET         3
#define SEC_CNT        4
#define COUNT          5
#define RD_CNT         6
#define WR_CNT         7

#define USB_ST         0
#define SEG_KIND       1
#define SEG_LEN        2
#define SEG_SUM        3
#define SEG_TMP        4
#define SEG_ST         5
#define DATA_CNT       6
#define F_TYPE         7
#define F_FLAG         8
#define SEG_DATA       9              

uc8 Inquiry_Str[] = {0x00, 0x80, 0x02, 0x02, 36-4, 0x00, 0x00, 0x00,
                      'M',  'i',  'n',  'i',  'W',  'a',  'r',  'e',
                      '8',  'M',  'B',  '_',  'D',  'i',  's',  'k',   
                     0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
                     0x00, 0x00, 0x00, 0x00};

u8   *Var, *Data; // ���̹�����  8 λ����ָ��
u32  *V32;        // ���̹����� 32 λ����ָ��
u32  SectorSize, SectorAmnt;

/* The USB interrupt reads and writes the same SPI flash. If it fires while the main
   loop is part-way through a transfer both hang or corrupt data, so hold USB off for
   one sector. The host just sees the disk answer a little later. */
volatile u32 HostWrites;                    /* file sectors the PC has written */
u8 UsbIsOn(void)
{
  return !__get_IPSR() && (NVIC->ISER[USB_LP_CAN1_RX0_IRQn >> 5] & (1u << (USB_LP_CAN1_RX0_IRQn & 31))) != 0;
}
void UsbRelease(void) { NVIC_EnableIRQ(USB_LP_CAN1_RX0_IRQn); }
u8 UsbHold(void)
{
  if(!UsbIsOn()) return 0;
  NVIC_DisableIRQ(USB_LP_CAN1_RX0_IRQn);
  __DSB(); __ISB();
  return 1;
}
void FlashWrite(u8 *pBuf, u32 Addr)
{
  u8 held = UsbHold();
  Hw.pSpiFlashSecW((u32)pBuf, Addr, SectorSize);
  if(held) NVIC_EnableIRQ(USB_LP_CAN1_RX0_IRQn);
}
void FlashRead(u8 *pBuf, u32 Addr, u16 n)
{
  u8 held = UsbHold();
  Hw.pSpiFlashRead((u32)pBuf, Addr, n);
  if(held) NVIC_EnableIRQ(USB_LP_CAN1_RX0_IRQn);
}
/*******************************************************************************
  Description  : USB Disk initial   
*******************************************************************************/
void AppDiskInit(void)
{
  SectorSize  = Hw.DiskSecSize;
  SectorAmnt  = Hw.DiskSecAmnt;
  V32         = (u32*)&DiskBuf[SectorSize+0x04];
  Var         = (u8*) &DiskBuf[SectorSize+0x24];
  Data        = (u8*) &DiskBuf[SectorSize+0x24]+SEG_DATA;
  V32[WR_CNT] = 0;
  V32[RD_CNT] = 0;
}
/* project: a bus reset or a new connection ends a transfer that was cut off, or the next
   one would go on from its place. */
void DiskTransferReset(void)
{
  if(!Var) return;
  Var[USB_ST] = TXFR_IDLE;
  V32[WR_CNT] = 0;
  V32[RD_CNT] = 0;
}

/*******************************************************************************
  Description  : USB Disk sector write  
*******************************************************************************/
void ProgDiskSect(u8 *pBuf, u32 Addr)
{
  if (ControlDiskWrite(pBuf, Addr)) return;   // project: consumed as host command
  /* The last six sectors hold settings and control mailboxes. Ordinary FAT
     writes there are discarded; SaveParam writes its own sector directly. */
  if (SectorAmnt >= 5 && Addr >= (SectorAmnt - 5) * SectorSize) return;
  if (__get_IPSR()) HostWrites++;
  FlashWrite(pBuf, Addr);
}

/*******************************************************************************
  Description  : Virtual Disk sector read   
*******************************************************************************/
void ReadDiskData(u8 *pBuf, u32 Addr, u16 n)
{
  if (ControlDiskRead(pBuf, Addr, n)) return;   // project: control response sector
  FlashRead(pBuf, Addr, n);
}

/*******************************************************************************
  Description  : Handle the Read operation from the USB disk.      
*******************************************************************************/
void Read_Memory(u32 RdOffset, u32 RdLength)
{
  static u32 Offset, Length, Block;

  if(Var[USB_ST] == TXFR_IDLE){
    Offset = RdOffset*SectorSize;
    Length = RdLength*SectorSize;
    Var[USB_ST] = TXFR_ONGOING;
  }
  if(Var[USB_ST] == TXFR_ONGOING){
    if(!V32[RD_CNT]){
      ReadDiskData(DiskBuf, Offset, SectorSize);
      // Expose unused reserved tail clusters as bad in both FAT12 mirrors.
      // Preserve allocated entries and adjacent nibbles, never rewrite flash here.
      if ((Offset == 0x1000 || Offset == 0x2000) && SectorSize == 4096 && SectorAmnt == 2047) {
        for (u32 c = 2037; c <= 2042; c++) {
          u32 pos = c + c/2, shift = (c & 1) * 4;
          u16 word = DiskBuf[pos] | ((u16)DiskBuf[pos+1] << 8);
          if (((word >> shift) & 0xfff) == 0) {
            word |= (u16)(0xff7u << shift);
            DiskBuf[pos] = (u8)word;
            DiskBuf[pos+1] = (u8)(word >> 8);
          }
        }
      }
      UserToPMABufferCopy(DiskBuf, ENDP1_TXADDR, BULK_MAX_PACKET_SIZE);
      V32[RD_CNT] = SectorSize-BULK_MAX_PACKET_SIZE;
      Block       = BULK_MAX_PACKET_SIZE;
    } else {
      UserToPMABufferCopy(DiskBuf+Block, ENDP1_TXADDR, BULK_MAX_PACKET_SIZE);
      V32[RD_CNT] -= BULK_MAX_PACKET_SIZE;
      Block       += BULK_MAX_PACKET_SIZE;
    }
    SetEPTxCount(ENDP1, BULK_MAX_PACKET_SIZE);
    SetEPTxStatus(ENDP1, EP_TX_VALID);
    Offset += BULK_MAX_PACKET_SIZE;
    Length -= BULK_MAX_PACKET_SIZE;

    CSW.dDataResidue -= BULK_MAX_PACKET_SIZE;
  }
  if(Length == 0){
    V32[RD_CNT] = 0;
    Block       = 0;
    Offset      = 0;
    Bot_State   = BOT_DATA_IN_LAST;
    Var[USB_ST] = TXFR_IDLE;
  }
}
/*******************************************************************************
  Description  : Handle the Write operation to the USB disk.  
*******************************************************************************/
void Write_Memory(u32 WrOffset, u32 WrLength)
{
  static u32 Offset, Length;
  u32 Idx, temp = V32[WR_CNT]+64;
  if(Var[USB_ST] == TXFR_IDLE){
    Offset = WrOffset*SectorSize;
    Length = WrLength*SectorSize;
    Var[USB_ST] = TXFR_ONGOING;
  }
  if(Var[USB_ST] == TXFR_ONGOING){
    for(Idx = 0; V32[WR_CNT] < temp; V32[WR_CNT]++) 
      *(u8*)(DiskBuf+V32[WR_CNT]) = Bulk_Buff[Idx++];
    Offset += Data_Len;
    Length -= Data_Len;
    if(!(Length % SectorSize)){
      V32[WR_CNT] = 0;
      ProgDiskSect(DiskBuf, Offset-SectorSize);
    }
    CSW.dDataResidue -= Data_Len;
    SetEPRxStatus(ENDP2, EP_RX_VALID);
  }
  if(Length == 0 || Bot_State == BOT_CSW_Send){
    V32[WR_CNT] = 0;
    Set_CSW(CSW_CMD_PASSED, SEND_CSW_ENABLE);
    Var[USB_ST] = TXFR_IDLE;
  }
}
/*********************************  END OF FILE  ******************************/
