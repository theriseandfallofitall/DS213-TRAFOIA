/* GenX.c on a PC: just enough register and BIOS stand-ins to run it. test_gen.py maps
   plain memory at the real peripheral addresses, so the code under test is unchanged. */
#define __SYS_H                         /* keep the real, hardware-bound headers out */
#define __BIOS_H
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#pragma GCC diagnostic ignored "-Wpointer-to-int-cast"
#pragma GCC diagnostic ignored "-Wint-to-pointer-cast"
#pragma GCC diagnostic ignored "-Wsign-compare"

typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64; typedef int32_t s32;
typedef volatile u8 vu8; typedef volatile u16 vu16; typedef volatile u32 vu32;
#define R16(n) vu16 n; u16 n##_
typedef struct { R16(CR1); R16(CR2); R16(SMCR); R16(DIER); R16(SR); R16(EGR); R16(CCMR1); R16(CCMR2);
                 R16(CCER); R16(CNT); R16(PSC); R16(ARR); R16(RCR); R16(CCR1); R16(CCR2); R16(CCR3); } TIM_TypeDef;
typedef struct { vu32 CRL, CRH, IDR, ODR, BSRR; } GPIO_TypeDef;
typedef struct { vu32 CCR, CNDTR, CPAR, CMAR; } DMA_Channel_TypeDef;
typedef struct { vu32 CR, CFGR, CIR, APB2RSTR, APB1RSTR, AHBENR, APB2ENR, APB1ENR; } RCC_TypeDef;
typedef struct { vu32 CR, SWTRIGR, DHR12R1; } DAC_TypeDef;
typedef struct { R16(SR); R16(DR); R16(BRR); R16(CR1); R16(CR2); R16(CR3); } USART_TypeDef;
typedef struct { vu32 EVCR, MAPR; } AFIO_TypeDef;
#define TIM2   ((TIM_TypeDef *)0x40000000)
#define TIM6   ((TIM_TypeDef *)0x40001000)
#define TIM7   ((TIM_TypeDef *)0x40001400)
#define USART2 ((USART_TypeDef *)0x40004400)
#define DAC    ((DAC_TypeDef *)0x40007400)
#define AFIO   ((AFIO_TypeDef *)0x40010000)
#define GPIOA  ((GPIO_TypeDef *)0x40010800)
#define GPIOE  ((GPIO_TypeDef *)0x40011800)
#define RCC    ((RCC_TypeDef *)0x40021000)
#define DMA1_Channel2 (Burst())
#define DMA1_Channel7 ((DMA_Channel_TypeDef *)0x40020080)
#define DMA2_Channel4 ((DMA_Channel_TypeDef *)0x40020444)
enum { TIM_CR1_CEN = 1, TIM_CR1_UDIS = 2, TIM_EGR_UG = 1, TIM_DIER_UIE = 1, TIM_DIER_UDE = 0x100,
       TIM_CCER_CC3E = 0x100, TIM_CCER_CC3P = 0x200, DAC_CR_EN1 = 1, GPIO_Pin_2 = 4,
       RCC_APB2Periph_GPIOA = 4, RCC_APB2Periph_GPIOE = 0x40, RCC_APB1Periph_TIM6 = 0x10,
       RCC_APB1Periph_USART2 = 0x20000, RCC_AHBPeriph_DMA1 = 1, RCC_CFGR_PPRE1 = 0x700, RCC_CFGR_PPRE1_DIV2 = 0x400,
       AFIO_MAPR_USART2_REMAP = 8, USART_CR1_TE = 8, USART_CR1_UE = 0x2000, USART_CR3_DMAT = 0x80,
       DMA_CCR2_EN = 1, DMA_CCR2_DIR = 0x10, DMA_CCR2_MINC = 0x80, DMA_CCR2_PSIZE_0 = 0x100, DMA_CCR2_MSIZE_0 = 0x400,
       DMA_CCR2_PL = 0x3000, DMA_CCR7_EN = 1, DMA_CCR7_DIR = 0x10, DMA_CCR7_MINC = 0x80 };
enum { DISABLE, ENABLE };
enum { SO_ANLG = 11, SO_DGTL };
enum { TIM = 10, OUT, FRQ };
enum { TIM6_IRQn = 54 };

/* TIM2's update request: one software update moves one CCR3 value */
static DMA_Channel_TypeDef *Burst(void)
{
  DMA_Channel_TypeDef *c = (DMA_Channel_TypeDef *)0x4002001C;
  if ((TIM2->DIER & TIM_DIER_UDE) && TIM2->EGR && (c->CCR & 1) && c->CNDTR) c->CNDTR--;
  TIM2->EGR = 0;
  return c;
}

static u32 Dev(u32 d)
{
  GPIOE->CRL = (GPIOE->CRL & ~0xF00u) | 0x300;
  if (d == SO_ANLG) { GPIOA->CRL = (GPIOA->CRL & ~0xF0F00u) | 0x400; GPIOE->ODR = 0; DAC->CR = 1; }
  else              { GPIOA->CRL = (GPIOA->CRL & ~0xF0F00u) | 0x40B00; GPIOE->ODR = 4; DAC->CR = 0; }
  return 0;
}
static u32 Dma(u32 on) { DMA2_Channel4->CCR = on; return 0; }

vu8 gVin = 1;
struct { u32 (*pDevInit)(u32); vu8 *pSt_Vin; vu16 *pFout_TIM_PSC, *pFout_TIM_CCR, *pFout_DMA_PSC; vu32 *pFout_DMA_CNT,
         *pFout_DMA_CMA; vu16 *pFout_mV_DAC; u32 (*pFout_DMA)(u32); } Hw = {
  Dev, &gVin, (vu16 *)0x40000028, (vu16 *)0x4000003C, (vu16 *)0x40001428, (vu32 *)0x40020448,
  (vu32 *)0x40020450, (vu16 *)0x40007408, Dma };
void WrongBios(int on) { Hw.pFout_mV_DAC = on ? (vu16 *)0x40007420 : (vu16 *)0x40007408; }

struct { u16 Val; } Menu[26];
u8   Track[361 * 4], PwrDownEn = 1, UserWaveState;
vu16 PD_Cnt = 100;
u32  gNow, gNormal, gIrq;
u16  WfBuf[360], UserWave[100];
u32  SysMillis(void) { return gNow; }
static void Delay_mS(u32 ms) { gNow += ms; }
static void NVIC_DisableIRQ(int n) { (void)n; gIrq = 0; }
static void NVIC_EnableIRQ(int n)  { (void)n; gIrq = 1; }
static void NVIC_ClearPendingIRQ(int n) { (void)n; }
static void NVIC_SetPriority(int n, u32 p) { (void)n; (void)p; }
void GenApply(void);

#include "../../DS213-TRAFOIA/Program/APP/GenMath.c"
#include "../../DS213-TRAFOIA/Program/APP/GenX.c"

void GenApply(void) { if (GenXKeeps()) return; gNormal++; }   /* as in Sys.c */
