#include "Probe.h"

s16 ProbeOffset[PROBE_CHANNELS][PROBE_RANGES];
u8 ProbeNoise[PROBE_CHANNELS][PROBE_RANGES];
u8 ProbeEnabled[PROBE_CHANNELS];
u8 ProbeLastRange;
u8 ProbeMaxNoise;
u16 ProbeSkippedMask;
static u8 ProbeDrift;
static u8 gCalibrationPaused;

s16 ProbeCorrection(u8 channel, u8 range) {
  if (channel >= PROBE_CHANNELS || range >= PROBE_RANGES || gCalibrationPaused ||
      !ProbeEnabled[channel])
    return 0;
  return ProbeOffset[channel][range];
}

u8 ProbeIsEnabled(u8 channel) {
  return (channel < PROBE_CHANNELS) ? ProbeEnabled[channel] : 0;
}

void ProbeSetEnabled(u8 channel, u8 enabled) {
  u8 item;
  if (channel >= PROBE_CHANNELS)
    return;
  ProbeEnabled[channel] = enabled ? 1 : 0;
  item = channel ? RNB : RNA;
  Menu[item].Flg |= UPDT;
  CtrlUpdate(item);
}

void ProbeReset(u8 channel) {
  u8 range;
  if (channel >= PROBE_CHANNELS)
    return;
  for (range = 0; range < PROBE_RANGES; range++) {
    ProbeOffset[channel][range] = 0;
    ProbeNoise[channel][range] = 0;
  }
  ProbeSetEnabled(channel, 0);
}

void ProbeSetCalibrationPaused(u8 paused) { gCalibrationPaused = paused ? 1 : 0; }

static int sample(u8 channel, u8 *mean, u8 *noise) {
  u16 sum = 0;
  u8 avgLo = 255, avgHi = 0, spans[16], i, j;
  for (i = 0; i < 16; i++) {
    /* VAVG is latched by the FPGA acquisition engine.  Re-arm before every
       read; otherwise this loop measures one stale frame 16 times and reports
       zero noise on a noisy input. */
    *Hw.pOut_Clr = 1;
    *Hw.pOut_Clr = 0;
    Delay_mS(2);
    u8 dev = channel ? B_D_CH : A_C_CH;
    u8 v = FPGA_ByteRd(dev, VAVG);
    if (FpgaSpiFault)
      return PROBE_ERR_SPI;
    u8 vmax = FPGA_ByteRd(dev, VMAX);
    if (FpgaSpiFault)
      return PROBE_ERR_SPI;
    u8 vmin = FPGA_ByteRd(dev, VMIN);
    if (FpgaSpiFault)
      return PROBE_ERR_SPI;
    if (v < avgLo)
      avgLo = v;
    if (v > avgHi)
      avgHi = v;
    /* Reject a driven/AC input, not just slowly drifting DC. */
    spans[i] = (vmax >= vmin) ? (u8)(vmax - vmin) : 255;
    sum += v;
    Delay_mS(4);
  }
  *mean = (u8)((sum + 8) / 16);
  /* Ignore an isolated FPGA-extrema glitch, while retaining rejection of a
     genuinely driven input whose frame span stays high. */
  for (i = 0; i < 16; i++)
    for (j = (u8)(i + 1); j < 16; j++)
      if (spans[j] < spans[i]) { u8 t = spans[i]; spans[i] = spans[j]; spans[j] = t; }
  {
    u8 drift = (u8)(avgHi - avgLo);
    ProbeDrift = drift;
    u8 medianSpan = spans[8];
    *noise = medianSpan > drift ? medianSpan : drift;
  }
  return 0;
}

int ProbeZeroChannel(u8 channel) {
  s16 oldOffset[PROBE_RANGES];
  u8 oldNoise[PROBE_RANGES];
  u8 oldEnabled, oldRange, oldTime, oldRun, oldTrig, oldSync, oldCouplA, oldCouplB;
  u8 range, pass;
  u8 item, maxNoise = 0;
  int result = 0;

  ProbeLastRange = 0;
  ProbeMaxNoise = 0;
  ProbeSkippedMask = 0;
  if (channel >= PROBE_CHANNELS)
    return PROBE_ERR_LIMIT;
  item = channel ? RNB : RNA;
  oldRange = (u8)Menu[item].Val;
  oldTime = (u8)Menu[TIM].Val;
  oldRun = (u8)Menu[RUN].Val;
  oldTrig = (u8)Menu[TRG].Val;
  oldSync = (u8)Menu[SYN].Val;
  oldCouplA = *Hw.pOut_A_Coupl;
  oldCouplB = *Hw.pOut_B_Coupl;
  oldEnabled = ProbeEnabled[channel];
  for (range = 0; range < PROBE_RANGES; range++) {
    oldOffset[range] = ProbeOffset[channel][range];
    oldNoise[range] = ProbeNoise[channel][range];
  }

  ProbeEnabled[channel] = 1;
  /* A zero measurement must include DC offset.  Use a free-running, fast
     acquisition while the routine is active; restore the user's state below. */
  *Hw.pOut_A_Coupl = DC;
  *Hw.pOut_B_Coupl = DC;
  Menu[RUN].Val = SMPL;
  Menu[SYN].Val = 0;
  SetBase(15);
  SetTriggTyp(TRIG_ANY, Menu[V_T].Src);
  for (range = 0; range < PROBE_RANGES; range++) {
    u8 mean = 0, noise = 0;
    s16 correction = ProbeOffset[channel][range];
    s16 bestCorrection = correction;
    s32 bestAbs = 0x7FFFFFFF;
    ProbeLastRange = range;
    if (channel)
      SetRangeB(range);
    else
      SetRangeA(range);
    for (pass = 0; pass < 8; pass++) {
      s32 error;
      if (channel)
        SetOffsetB(range, Y_SIZE / 2);
      else
        SetOffsetA(range, Y_SIZE / 2);
      Delay_mS(20);
      result = sample(channel, &mean, &noise);
      if (result)
        goto restore;
      if (ProbeDrift > 8)
        { result = PROBE_ERR_UNSTABLE; goto restore; }
      /* A pinned VAVG is a hardware-limit/range problem, not input noise. */
      if (mean == 0 || mean == 255 ||
          ((mean > (Y_SIZE / 2)) ? mean - (Y_SIZE / 2) : (Y_SIZE / 2) - mean) > 32)
        goto skip_range;
      /* The most sensitive ranges have a larger legitimate shorted-input
         span; limits taper with range instead of rejecting their baseline. */
      { static const u8 lim[PROBE_RANGES] = {60,36,22,16,14,12,10,10,10,10};
      if (noise > lim[range]) {
        result = PROBE_ERR_UNSTABLE;
        goto restore;
      }
      }
      ProbeNoise[channel][range] = noise;
      if (noise > maxNoise)
        maxNoise = noise;
      /* Track and VAVG use the 0..200 screen coordinate system. */
      error = (Y_SIZE / 2) - (s32)mean;
      if (error < 0 ? -error < bestAbs : error < bestAbs) {
        bestAbs = error < 0 ? -error : error;
        bestCorrection = correction;
      }
      if (error >= -2 && error <= 2)
        break;
      /* High-gain ranges can move several ADC counts per DAC tick.  Taper
         the correction step near the target instead of hunting past it. */
      {
        s32 lim = (error < -error ? -error : error) > 30 ? 8 :
                  (error < -error ? -error : error) > 8 ? 2 : 1;
        if (error > lim) error = lim;
        else if (error < -lim) error = -lim;
      }
      correction = (s16)(correction + error);
      if (correction > PROBE_MAX_OFFSET || correction < -PROBE_MAX_OFFSET) {
        goto skip_range;
      }
      ProbeOffset[channel][range] = correction;
    }
    if (pass == 8 && bestAbs > 2) {
      goto skip_range;
    }
    ProbeOffset[channel][range] = bestCorrection;
    continue;
skip_range:
    ProbeSkippedMask |= (u16)(1u << range);
    ProbeOffset[channel][range] = oldOffset[range];
    ProbeNoise[channel][range] = oldNoise[range];
  }
  ProbeMaxNoise = maxNoise;
  if (ProbeSkippedMask == 0x03FFu) {
    result = PROBE_ERR_UNSTABLE;
    goto restore;
  }
  goto finish;

restore:
  for (range = 0; range < PROBE_RANGES; range++) {
    ProbeOffset[channel][range] = oldOffset[range];
    ProbeNoise[channel][range] = oldNoise[range];
  }
finish:
  ProbeEnabled[channel] = oldEnabled;
  Menu[item].Val = oldRange;
  Menu[item].Flg |= UPDT;
  CtrlUpdate(item);
  /* Restore acquisition and coupling state even after a successful zero. */
  Menu[TIM].Val = oldTime;
  Menu[RUN].Val = oldRun;
  Menu[TRG].Val = oldTrig;
  Menu[SYN].Val = oldSync;
  *Hw.pOut_A_Coupl = oldCouplA;
  *Hw.pOut_B_Coupl = oldCouplB;
  SetBase(oldTime);
  SetTriggTyp(oldTrig, Menu[V_T].Src);
  *Hw.pOut_Clr = 1;
  *Hw.pOut_Clr = 0;
  if (oldRun == SMPL)
    SmplStart();
  return result;
}
