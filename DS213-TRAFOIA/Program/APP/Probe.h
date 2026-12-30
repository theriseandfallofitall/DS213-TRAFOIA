#ifndef __PROBE_H
#define __PROBE_H

#include "Sys.h"

#define PROBE_CHANNELS 2
#define PROBE_RANGES 10
#define PROBE_MAX_OFFSET 128
#define PROBE_ERR_UNSTABLE 2
#define PROBE_ERR_SPI 3
#define PROBE_ERR_LIMIT 4

extern s16 ProbeOffset[PROBE_CHANNELS][PROBE_RANGES];
extern u8 ProbeNoise[PROBE_CHANNELS][PROBE_RANGES];
extern u8 ProbeEnabled[PROBE_CHANNELS];
extern u8 ProbeLastRange;
extern u8 ProbeMaxNoise;
extern u16 ProbeSkippedMask;

s16 ProbeCorrection(u8 channel, u8 range);
u8 ProbeIsEnabled(u8 channel);
void ProbeSetEnabled(u8 channel, u8 enabled);
void ProbeReset(u8 channel);
void ProbeSetCalibrationPaused(u8 paused);
int ProbeZeroChannel(u8 channel);

#endif
