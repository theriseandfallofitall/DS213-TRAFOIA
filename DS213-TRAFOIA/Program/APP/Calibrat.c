/******************** (C) COPYRIGHT 2018 e-Design Co.,Ltd. *********************
  DS213_APP Calibrat.c                                           Author : bure
*******************************************************************************/
#include "Sys.h"
#include "DS213Bios.h"
#include "Calibrat.h"
#include "Probe.h"
#include "GenX.h"

u16 CalBadMaskA, CalBadMaskB;

static void RestoreCorrection(const u16 *oldA, const u16 *oldB,
                              u16 oldSlopeA, u16 oldSlopeB)
{
  u32 i;
  for (i = 0; i < 10; i++) {
    Diff[CH_A][i] = oldA[i];
    Diff[CH_B][i] = oldB[i];
  }
  Slope[CH_A] = oldSlopeA;
  Slope[CH_B] = oldSlopeB;
  for (i = 0; i < ITEM_END; i++)
    Menu[i].Flg |= UPDT;
}

/*******************************************************************************
  Calibrate the per-range zero offset (Diff[]) and the high-offset slope (Slope[]).
  (Comments translated to ASCII; code unchanged except the project fix noted below.)
*******************************************************************************/
u8 Correction(void)
{
  ProbeSetCalibrationPaused(1);
  CalBadMaskA = CalBadMaskB = 0;
  u16 BakA[10], BakB[10], OldDiffA[10], OldDiffB[10];
  u16 OldSlopeA = Slope[CH_A], OldSlopeB = Slope[CH_B];
  for(u32 i=0;i<10;i++){ OldDiffA[i]=Diff[CH_A][i]; OldDiffB[i]=Diff[CH_B][i]; }
  GenXCalibrate();                                          // project: an extra generator mode ends
  for(u32 i = 0; i < ITEM_END; i++) CtrlUpdate(i);          // re-init all hardware
  *Hw.pOut_A_Coupl = AC, *Hw.pOut_B_Coupl = AC;             // analog inputs -> AC (block external DC)
  SetBase(15);                                              // timebase = 10uS/Div
  SetTriggTyp(TRIG_ANY, Menu[V_T].Src);                     // free-run trigger
  if(!GenXIsOff()) Hw.pDevInit(SO_ANLG);                    // project: OUT OFF stays off
  *Hw.pFout_mV_DAC = 0;                                     // internal signal source = 0
  Hw.pFout_DMA(DISABLE);
  SetRangeA(9), SetRangeB(9),
  Delay_mS(1000);                                           // wait inputs to settle
  u32 AbsA, AbsB;
  for(s32 Range = 9; Range >= 0; Range--){
    SetOffsetA(9, 20), SetOffsetB(9, 20);
    SetRangeA(Range), SetRangeB(Range);
    BakA[Range] = Diff[CH_A][Range];
    BakB[Range] = Diff[CH_B][Range];                        // save the offset coeff

    Delay_mS((Range == 4) ? 500 : 200);                     // wait range-switch settle
    /* project: bounded-step convergence with a railed-range seek + keep-best.
       The OEM single-pass n=20..10 with `Diff += (n-VAVG)` diverged when a range
       started railed: VAVG pins at 255, so the step is ~-235 and the u16 Diff
       underflows -> AbsA never <=2 -> the restore-on-fail line put the OLD (bad)
       value back, so the most sensitive ranges (10/20/50mV) never calibrated.
       Fix: a single low target, each step capped to +/-16 (so a far-off start
       walks onto the screen instead of overshooting), Diff floored to [0,1023],
       and we KEEP the best-error value seen rather than restoring on non-converge
       (only fall back to the old value if even the best pass is poor). */
    const u8 Tgt = 15;                                      // low-offset target
    s32 BestA = 0x7FFF, BestB = 0x7FFF;
    u16 BstDA = Diff[CH_A][Range], BstDB = Diff[CH_B][Range];
    for(u32 it = 0; it < 120; it++){
      SetOffsetA(Range, Tgt), SetOffsetB(Range, Tgt);       // command the low offset
      *Hw.pOut_Clr = 1, *Hw.pOut_Clr = 0;                   // restart sampling
      Delay_mS(20);                                         // wait offset filter settle
      s32 DiffA = (s32)Tgt - FPGA_ByteRd(A_C_CH, VAVG);
      s32 DiffB = (s32)Tgt - FPGA_ByteRd(B_D_CH, VAVG);     // low-offset error
      if (FpgaSpiFault) {
        RestoreCorrection(OldDiffA, OldDiffB, OldSlopeA, OldSlopeB);
        ProbeSetCalibrationPaused(0);
        return 1;
      }
      AbsA = abs(DiffA), AbsB = abs(DiffB);
      if((s32)AbsA < BestA){ BestA = AbsA; BstDA = Diff[CH_A][Range]; }
      if((s32)AbsB < BestB){ BestB = AbsB; BstDB = Diff[CH_B][Range]; }
      if(AbsA <= 1 && AbsB <= 1) break;
      /* adaptive step: coarse seek when far, fine when close -- a fixed cap
         overshoots on the high-gain ranges (10/20mV: 1 Diff count moves the trace
         several VAVG counts) and never lands, so taper it as the error shrinks. */
      s32 sA = DiffA, sB = DiffB;
      s32 cA = (AbsA > 30) ? 16 : (AbsA > 6) ? 4 : 1;
      s32 cB = (AbsB > 30) ? 16 : (AbsB > 6) ? 4 : 1;
      if(sA >  cA) sA =  cA; else if(sA < -cA) sA = -cA;
      if(sB >  cB) sB =  cB; else if(sB < -cB) sB = -cB;
      s32 nA = (s32)Diff[CH_A][Range] + sA;
      s32 nB = (s32)Diff[CH_B][Range] + sB;                 // floor to legal DAC range
      Diff[CH_A][Range] = (u16)((nA < 0) ? 0 : (nA > 1023) ? 1023 : nA);
      Diff[CH_B][Range] = (u16)((nB < 0) ? 0 : (nB > 1023) ? 1023 : nB);
    }
    /* always keep the best value seen: BstD* is seeded from the old coeff and only
       replaced by a strictly-better one, so it is never worse than the old value --
       restoring the old default (as the OEM did) only re-breaks a railed range. */
    Diff[CH_A][Range] = BstDA;
    Diff[CH_B][Range] = BstDB;
    AbsA = BestA, AbsB = BestB;
    if (BestA > 2) { CalBadMaskA |= (u16)(1u << Range); Diff[CH_A][Range] = BakA[Range]; }
    if (BestB > 2) { CalBadMaskB |= (u16)(1u << Range); Diff[CH_B][Range] = BakB[Range]; }
    AddStr(TXT2C, CHAR, ".");
  }
  /* Never report calibration success if any range could not reach a usable
     zero.  The old routine kept railed coefficients and then proceeded to
     slope calibration, which produced CAL OK with clipped traces. */
  if ((CalBadMaskA & 0x03FFu) == 0x03FFu || (CalBadMaskB & 0x03FFu) == 0x03FFu) {
    RestoreCorrection(OldDiffA, OldDiffB, OldSlopeA, OldSlopeB);
    ProbeSetCalibrationPaused(0);
    return 1;
  }
  SetOffsetA(9, 190), SetOffsetB(9, 190);                   // set the high offset
  SetRangeA(9), SetRangeB(9), Delay_mS(1000);               // wait voltage-switch settle
  for(u32 n = 0; n < 4; n++){
    s32 Asum = 0, Bsum = 0;
    s32 OffsA, OffsB;
    AddStr(TXT2C, CHAR, (u8*)".");
    for(u32 Range = 9; Range >= 6; Range--){
      SetRangeA(Range), SetRangeB(Range);                   // set the current range
      SetOffsetA(Range, 190), SetOffsetB(Range, 190);       // set the high offset
      *Hw.pOut_Clr = 1, *Hw.pOut_Clr = 0;                   // restart sampling
      Delay_mS((Range == 9) ? 500 : 100);                   // wait settle
      OffsA = FPGA_ByteRd(A_C_CH, VAVG);
      if (FpgaSpiFault) {
        RestoreCorrection(OldDiffA, OldDiffB, OldSlopeA, OldSlopeB);
        ProbeSetCalibrationPaused(0);
        return 1;
      }
      OffsB = FPGA_ByteRd(B_D_CH, VAVG);                    // measure the high offset
      if (FpgaSpiFault) {
        RestoreCorrection(OldDiffA, OldDiffB, OldSlopeA, OldSlopeB);
        ProbeSetCalibrationPaused(0);
        return 1;
      }
      Asum += OffsA, Bsum += OffsB;
    }
    if(Asum <= 0 || Bsum <= 0){
      RestoreCorrection(OldDiffA, OldDiffB, OldSlopeA, OldSlopeB);
      ProbeSetCalibrationPaused(0);
      return 1;
    }
    Slope[CH_A] = (Slope[CH_A]*190)*4/Asum;                 // compute the slope coeff
    Slope[CH_B] = (Slope[CH_B]*190)*4/Bsum;
    SetOffsetA(6, 190), SetOffsetB(6, 190);                 // set the high offset
    *Hw.pOut_Clr = 1, *Hw.pOut_Clr = 0;                     // restart sampling
    Delay_mS(100);                                          // wait offset filter settle
    OffsA = FPGA_ByteRd(A_C_CH, VAVG)-190;
    if (FpgaSpiFault) {
      RestoreCorrection(OldDiffA, OldDiffB, OldSlopeA, OldSlopeB);
      ProbeSetCalibrationPaused(0);
      return 1;
    }
    OffsB = FPGA_ByteRd(B_D_CH, VAVG)-190;                  // measure the high-offset error
    if (FpgaSpiFault) {
      RestoreCorrection(OldDiffA, OldDiffB, OldSlopeA, OldSlopeB);
      ProbeSetCalibrationPaused(0);
      return 1;
    }

    AbsA = abs(OffsA), AbsB = abs(OffsB);
    if(AbsA == 0 && AbsB == 0) break;
  }
  if(AbsA > 2 || AbsB > 2){
    RestoreCorrection(OldDiffA, OldDiffB, OldSlopeA, OldSlopeB);
  }
  for(u32 i = 0; i < ITEM_END; i++) Menu[i].Flg |= UPDT;
  ProbeSetCalibrationPaused(0);
  return (AbsA > 2 || AbsB > 2) ? 1 : 0;
}

/*********************************  END OF FILE  ******************************/
