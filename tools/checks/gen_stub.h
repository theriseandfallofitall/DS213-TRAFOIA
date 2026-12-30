/* Generator stand-in for the drawing tests: on/off, a mode, and values that can be
   stepped. GenX.c itself is tested by test_gen.py; the names here are its longest ones. */
#include "GenX.h"
static u8  gStubMode;                          /* normal output running, as the tests expect */
static s32 gStubPar[GXP_N];
u8   GenXMode(void) { return gStubMode; }
u8   GenXIsOff(void) { return gStubMode == GXM_OFF; }
void GenXOff(void) { gStubMode = GXM_OFF; }
void GenXOn(void) { gStubMode = GXM_NORMAL; }
u8   GenXStart(u8 m) { gStubMode = m; return GXE_OK; }
u8   GenXFire(void) { return GXE_OK; }
void GenXStep(u8 m, u8 p, s32 n) { (void)m; gStubPar[p] += n; }
u8   GenXUses(u8 m, u8 n)
{
  static const u8 sweep[6] = { GXP_FREQ, GXP_STOP, GXP_TIME, GXP_LOG, GXP_AMP, GXP_MID };
  return m <= GXM_OFF ? GXP_N : m == GXM_SWEEP ? sweep[n < 6 ? n : 5] : n ? GXP_N : GXP_FREQ;
}
const char *GenXModeName(u8 m) { return m == GXM_NORMAL ? "ON" : m == GXM_OFF ? "OFF" : m == GXM_SWEEP ? "SWEEP" : "BURST"; }
const char *GenXParName(u8 p) { return p == GXP_FREQ ? "Frequency" : p == GXP_MID ? "Offset" : "Repeat gap"; }
void GenXParText(u8 p, char *out, u16 room) { snprintf(out, room, p == GXP_FREQ ? "%ld Hz" : "%ld mVpp", 8000000L-(long)gStubPar[p]); }
const char *GenXError(u8 e) { return e ? "out of range" : "OK"; }
