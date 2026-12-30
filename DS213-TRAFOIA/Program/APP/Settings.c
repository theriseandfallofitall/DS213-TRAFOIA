#include "Settings.h"
#include "Control.h"
#include "Decode.h"
#include "Probe.h"
#include "Shelf.h"
#include "UserDisk.h"
#include "Layout.h"
#include "GenX.h"
#include "Backup.h"
#include "DfuEntry.h"
#include "Views.h"

u8 TextSize = 0, ChannelHiddenMask = 0;
u8 LastChanSource[4] = {2, 2, 1, 1};

static u8 gOpen, gPage = SETTINGS_HOME, gSelected, gScroll, gCalConfirm;
static u8 gPlace[SETTINGS_VIEW + 1]; /* row each page was left on, until power-off */
static u8 gProbeCh, gProbeConfirm;
static u8 gAsk;                  /* Device page confirmations: ASK_... */
static u8 gMessage[64];
static u8 gDrawValid, gDrawPage, gDrawTextSize, gDrawModal;
static u8 gHomeBack, gPageBack = SETTINGS_HOME, gViewBack; /* where Menu leads: 0 = the scope */

static u8 onShelf(void) { return gPage == SETTINGS_SHELF || gPage == SETTINGS_GENERATOR; }
u8 SettingsIsShelf(void) { return gOpen && onShelf(); }
u8 SettingsIsView(void) { return gOpen && gPage == SETTINGS_VIEW; }
static void invalidate(void) {
  gDrawValid = 0;
  UiForget();
}

static const char *pageName(u8 p) {
  switch (p) {
  case SETTINGS_CHANNELS:
    return "Channels";
  case SETTINGS_REFERENCE:
    return "Math and references";
  case SETTINGS_TOOLS:
    return "Tools";
  case SETTINGS_DEVICE:
    return "Device";
  case SETTINGS_HELP:
    return "Help";
  case SETTINGS_PROBE:
    return "Probe";
  default:
    return "All menus";
  }
}
static u8 itemCount(void) {
  switch (gPage) {
  case SETTINGS_HOME:
    return 8;
  case SETTINGS_CHANNELS:
    return 4;
  case SETTINGS_REFERENCE:
    return 2;
  case SETTINGS_TOOLS:
    return 11;
  case SETTINGS_DEVICE:
    return 10;
  case SETTINGS_PROBE:
    return 4;
  default:
    return 1;
  }
}
const char *SettingsMessage(void) { return (const char *)gMessage; }
void SettingsSay(const char *s) {
  u8 i = 0;
  while (i < sizeof(gMessage) - 1 && s[i]) {
    gMessage[i] = (u8)s[i];
    i++;
  }
  gMessage[i] = 0;
}
/* plain full-width line of the confirmation screens */
static void line(u16 y, u16 color, const char *s) {
  char padded[49];
  u8 width = TextSize ? 38 : 48;
  size_t len = strlen(s);
  if (len > width) len = width;
  memcpy(padded, s, len);
  memset(padded + len, ' ', width - len);
  padded[width] = 0;
  DispStr(12, y, color, CHAR, (u8 *)padded);
}
/* one row of a settings page; the selected one is a filled bar */
static void rowBox(u8 slot, u16 y, u8 h, u16 back, u16 color, const char *s) {
  u8 gh = TextSize ? 17 : 12;
  UiText t = {8, (u8)((h - gh) / 2), TextSize ? 10 : 8, gh, color, s};
  UiBox(slot, 0, y, 400, h, back, &t, 1);
}
static void messageRow(u16 color, const char *s) { rowBox(UI_MSG, 23, 20, BLK, color, s); }
/* progress of a long job: message row of the settings, else the scope's bottom row */
void SettingsStatus(const char *s) {
  char pad[51];
  u8 i = 0;
  if (SettingsIsShelf() || SettingsIsView()) { ShelfStatus(s); return; }
  if (gOpen) { messageRow(UiAccent(), s); return; }
  while (i < 50 && s[i]) { pad[i] = s[i]; i++; }
  while (i < 50) pad[i++] = ' ';
  pad[i] = 0;
  RowPosi(0, 0);
  PrintStr(TXT2C, CHAR, (u8 *)pad);
  for (i = TM2; i <= VM1; i++) Menu[i].Flg |= UPDT;
  LayoutDirty();
}
static u8 sourceItem(u8 ch) { return ch == 0 ? CPA : ch == 1 ? CPB : ch == 2 ? T3S : T4S; }
static const char *sourceName(u8 ch, u8 value) {
  static const char *ab[] = {"OFF", "DC", "AC", "DC x10", "AC x10", "DC x100", "AC x100"};
  static const char *c[] = {"OFF", "CH(C)", "A+B", "A-B", "C AND D", "C OR D", "INV A", "INV B"};
  static const char *d[] = {"OFF", "CH(D)", "REC A", "REC B", "REC C", "REC D"};
  if (ch < 2)
    return ab[value <= 6 ? value : 0];
  if (ch == 2)
    return c[value <= 7 ? value : 0];
  return d[value <= 5 ? value : 0];
}
static const char *frequencyName(u8 ix, u8 digital) {
  static const char *freq[] = {"10Hz",   "20Hz", "50Hz",  "100Hz", "200Hz", "500Hz",  "1kHz",
                               "2kHz",   "5kHz", "10kHz", "20kHz", "50kHz", "100kHz", "200kHz",
                               "500kHz", "1MHz", "2MHz",  "4MHz",  "6MHz",  "8MHz"};
  if (!digital && ix > 10)
    ix = 10;
  if (ix > 19)
    ix = 19;
  return freq[ix];
}
static int syncVisibility(void) {
  int changed = 0;
  u8 i;
  for (i = 0; i < 4; i++) {
    u8 value = (u8)Menu[sourceItem(i)].Val, hidden = (value == 0);
    if (value)
      LastChanSource[i] = value;
    if (hidden)
      ChannelHiddenMask |= (u8)(1u << i);
    else
      ChannelHiddenMask &= (u8) ~(1u << i);
    if (YnHide[i] != hidden) {
      YnHide[i] = hidden;
      changed = 1;
    }
  }
  return changed;
}
static void setMenu(u8 item, u16 value) {
  if (value < Menu[item].Min)
    value = Menu[item].Min;
  if (value > Menu[item].Max)
    value = Menu[item].Max;
  if (item == FRQ && !GEN_DGTL(Menu[OUT].Val) && value > 10)
    value = 10;
  Menu[item].Val = value;
  Menu[item].Flg |= UPDT;
  syncVisibility();
}
void SettingsSyncVisibility(void) { (void)syncVisibility(); }

/* ---- values the quick shelf shows and changes ---- */
const char *SettingsWaveName(void) {
  static const char *waves[] = {"Sine",      "Triangle",  "Sawtooth", "Square",
                                "Pulse 25%", "Pulse 75%", "Noise",    "Sweep", "User file"};
  return waves[Menu[OUT].Val <= WUSER ? Menu[OUT].Val : 0];
}
const char *SettingsFrequencyName(void) {
  return frequencyName((u8)Menu[FRQ].Val, GEN_DGTL(Menu[OUT].Val));
}
const char *SettingsCouplingName(u8 ch) {
  u8 value = (u8)Menu[sourceItem(ch)].Val;
  return value ? sourceName(ch, value) : "Hidden";
}
void SettingsTimeName(char *out, size_t room) { /* 1 s down to 100 ns in 1-2-5 steps */
  static const char unit[][3] = {"ns", "us", "ms", "s"};
  u8 k = (u8)(21 - (Menu[TIM].Val <= 21 ? Menu[TIM].Val : 21)), zeros = (u8)(2 + k / 3);
  snprintf(out, room, "%c%s%s", "125"[k % 3], &"00"[2 - zeros % 3], unit[zeros / 3]);
}
static u16 stepRound(u16 value, int delta, u16 max) {
  int n = (int)value + delta;
  return (u16)(n < 0 ? max : n > max ? 0 : n);
}
void SettingsStepChannel(u8 ch, int delta) {
  u8 item = sourceItem(ch);
  setMenu(item, stepRound(Menu[item].Val, delta, Menu[item].Max));
}
void SettingsStepSync(int delta) { setMenu(SYN, stepRound(Menu[SYN].Val, delta, Menu[SYN].Max)); }
void SettingsStepTime(int delta) {
  int n = (int)Menu[TIM].Val + delta, max = Menu[SYN].Val == SLOW ? 5 : Menu[TIM].Max;
  setMenu(TIM, (u16)(n < 0 ? 0 : n > max ? max : n));
}
static void sayFile(void) {
  if (UserWaveState == UF_OK)
    snprintf((char *)gMessage, sizeof gMessage, "WAVE%u.TXT: %u points", UserWaveNo, UserWavePoints);
  else
    snprintf((char *)gMessage, sizeof gMessage, "WAVE%u.TXT: %s", UserWaveNo, UserFileError(UserWaveState));
}
void SettingsStepOutput(u8 row, int delta) { /* 0 wave, 1 frequency, 2 file */
  if (row == 0)
    setMenu(OUT, stepRound(Menu[OUT].Val, delta, WUSER));
  else if (row == 1)
    setMenu(FRQ, stepRound(Menu[FRQ].Val, delta, GEN_DGTL(Menu[OUT].Val) ? 19 : 10));
  else {
    UserWaveLoad((u8)((UserWaveNo + 10 + delta) % 10));
    if (Menu[OUT].Val == WUSER) Menu[OUT].Flg |= UPDT;
    sayFile();
  }
}
void SettingsPlayFile(void) {
  SettingsStepOutput(2, 0); /* read the file again */
  setMenu(OUT, WUSER);
  GenXOn();
  SettingsSay(UserWaveState == UF_OK ? "User waveform is running" : "Copy WAVE0-9.TXT to the USB disk");
}
void SettingsInit(void) {
  u8 i;
  TextSize &= 1;
  ChannelHiddenMask &= 0x0F;
  for (i = 0; i < 4; i++)
    if (!LastChanSource[i])
      LastChanSource[i] = (i < 2) ? 2 : 1;
  syncVisibility();
}
u8 SettingsIsOpen(void) { return gOpen; }
static void showPage(u8 page, u8 select) {
  u8 wasShelf = SettingsIsShelf();
  if (gOpen) /* not the way out, nor the row that wipes a probe zero without asking */
    gPlace[gPage] = (gPage == SETTINGS_HOME && gSelected == 7) || (gPage == SETTINGS_PROBE && gSelected == 3) ? 0 : gSelected;
  gCalConfirm = 0;
  gProbeConfirm = 0;
  gAsk = 0;
  SettingsSay("");
  if (SettingsIsView()) ViewsLeave();
  if (page == 0) {
    gPage = SETTINGS_HOME;
    gOpen = 0;
    ShelfClose();
    return;
  }
  syncVisibility();
  gOpen = 1;
  gPage = page;
  gSelected = select == SETTINGS_SAME ? gPlace[page] : select;
  gScroll = gSelected > 5 ? (u8)(gSelected - 5) : 0;
  if (onShelf()) {
    ShelfOpen(page == SETTINGS_GENERATOR, select != SETTINGS_SAME);
    return;
  }
  if (wasShelf) PlotFloor = 0;
  invalidate();
  if (page == SETTINGS_VIEW) { ViewsEnter(); return; }
  SettingsDraw();
}
void SettingsOpen(void) { showPage(SETTINGS_SHELF, SETTINGS_SAME); }
/* page asked for by number (the PC): always at its first row; Menu goes back over Home, as it always did */
void SettingsShowPage(u8 page) {
  if (page > SETTINGS_MAX) return;
  gHomeBack = 0;
  gPageBack = SETTINGS_HOME;
  showPage(page, 0);
  if (page) memset(gPlace, 0, sizeof gPlace);
}
/* page opened from the shelf: Menu returns to the shelf */
void SettingsEnter(u8 page, u8 select) {
  if (page == SETTINGS_HOME) gHomeBack = SETTINGS_SHELF;
  else gPageBack = SETTINGS_SHELF;
  showPage(page, select);
}
void SettingsEnterView(u8 back) {
  gViewBack = back;
  showPage(SETTINGS_VIEW, 0);
}
void SettingsBack(void) {
  if (gPage == SETTINGS_VIEW) { showPage(gViewBack, SETTINGS_SAME); return; }
  showPage(gPage == SETTINGS_SHELF ? 0 : gPage == SETTINGS_HOME ? gHomeBack : gPageBack, SETTINGS_SAME);
}
static void toggleChannel(u8 ch) {
  u8 item = sourceItem(ch);
  if (Menu[item].Val) {
    LastChanSource[ch] = (u8)Menu[item].Val;
    ChannelHiddenMask |= (u8)(1u << ch);
    YnHide[ch] = 1;
    setMenu(item, 0);
  } else {
    ChannelHiddenMask &= (u8) ~(1u << ch);
    YnHide[ch] = 0;
    if (!LastChanSource[ch])
      LastChanSource[ch] = (ch < 2) ? 2 : 1;
    setMenu(item, LastChanSource[ch]);
  }
}
static void adjustSelected(int delta) {
  u8 idx;
  if (gPage == SETTINGS_CHANNELS) {
    idx = sourceItem(gSelected);
    { int n = (int)Menu[idx].Val + delta;
      if (n < 0) n = Menu[idx].Max;
      if (n > Menu[idx].Max) n = 0;
      setMenu(idx, (u16)n); }
  } else if (gPage == SETTINGS_REFERENCE) {
    idx = gSelected ? T4S : T3S;
    int n = (int)Menu[idx].Val + delta;
    if (n < 0) n = Menu[idx].Max;
    if (n > Menu[idx].Max) n = 0;
    setMenu(idx, (u16)n);
  } else if (gPage == SETTINGS_DEVICE) {
    int n;
    if (gSelected == 0) {
      TextSize ^= 1;
    } else if (gSelected == 1) {
      n = (int)Pop[SVOL].Val + delta;
      if (n < 0)
        n = 100;
      if (n > 100)
        n = 0;
      Pop[SVOL].Val = (u16)n;
      *Hw.pBuz_Vol = (u16)n;
    } else if (gSelected == 2) {
      n = (int)Pop[SBKL].Val + delta;
      if (n < 10)
        n = 10;
      if (n > 100)
        n = 100;
      Pop[SBKL].Val = (u16)n;
      *Hw.pPwm_Bkl = (u16)n;
    } else if (gSelected == 3) {
      n = (int)Pop[SPDT].Val + delta;
      if (n < 0)
        n = 0;
      if (n > 60)
        n = 60;
      Pop[SPDT].Val = (u16)n;
      PwrDownEn = (n != 0);
      PD_Cnt = (u16)(n * 60);
    } else if (gSelected == 5)
      ThemeApply((u8)((Theme + THEME_N + delta) % THEME_N));
    else if (gSelected == 6)
      LayoutSet((u8)((Layout + LAYOUT_N + delta) % LAYOUT_N));
  } else if (gPage == SETTINGS_PROBE) {
    if (gSelected == 0) gProbeCh ^= 1;
    else if (gSelected == 2) ProbeSetEnabled(gProbeCh, !ProbeIsEnabled(gProbeCh));
  } else if (gPage == SETTINGS_TOOLS && gSelected >= 6 && gSelected < 10) {
    u8 p = (gSelected == 6) ? SWAV : (gSelected == 7) ? LWAV : (gSelected == 8) ? SBUF : SCSV;
    int n = (int)Pop[p].Val + delta;
    if (n < 0)
      n = 999;
    if (n > 999)
      n = 0;
    Pop[p].Val = (u16)n;
  }
}
static const char *fileError(u8 r) {
  switch (r) {
  case SAVE_STOP:
    return "stopped, nothing saved";
  case SAVE_NOTRIG:
    return Menu[RUN].Val == HOLD ? "paused before it was full, press K1" : "no trigger, nothing captured";
  case OVER:
    return "disk or folder is full";
  case NEW:
    return "file not found";
  case WR_ERR:
    return "capture chip not answering";
  default:
    return "disk error";
  }
}
static void runFileAction(u8 which) {
  static const char *names[] = {"TRACK%03u.DAT", "TRACK%03u.DAT", "SGNAL%03u.BUF", "SGNAL%03u.CSV"};
  static const u8 slot[] = {SWAV, LWAV, SBUF, SCSV};
  u8 a = which - 6, r;
  u16 number = Pop[slot[a]].Val;                 /* a good save moves on to the next number */
  char name[16];
  snprintf(name, sizeof name, names[a], (unsigned)number);
  SettingsStatus(a == 1 ? "Loading..." : "Saving...");
  r = a == 0 ? SaveTrack(number) : a == 1 ? LoadTrack(number) : a == 2 ? SaveBuf(number) : SaveCsv(number);
  KeyAct = 0; LongKey = 0;                       /* a press during the save is not for the menu */
  invalidate();
  if (r == OK)
    snprintf((char *)gMessage, sizeof gMessage, "%s %s", a == 1 ? "Loaded" : "Saved", name);
  else
    snprintf((char *)gMessage, sizeof gMessage, "Failed: %s", fileError(r));
}
void SettingsSaveBuffer(void) { runFileAction(8); }

/* ---- Device page rows 7-9: back up, restore settings, restart for update ---- */
enum { ASK_REPLACE = 1, ASK_RESTORE, ASK_UPDATE };

static void backUp(u8 replace) {
  u8 r;
  SettingsStatus("Backup: starting");
  r = BackupRun(replace);
  KeyAct = 0; LongKey = 0;
  invalidate();
  if (r == BK_EXISTS) gAsk = ASK_REPLACE;
  else SettingsSay(r == BK_OK ? "Saved BACKUP.BIN. USB reconnects." : BackupText(r));
}
static void deviceRow(u8 row) {
  if (row == 7)
    backUp(0);
  else if (row == 8)
    gAsk = ASK_RESTORE;
  else if (DfuEntryKnown())
    gAsk = ASK_UPDATE;
  else
    SettingsSay("Unknown bootloader: hold K4 at power-on");
}
static void askKeys(u16 act) {
  u8 what = gAsk;
  if (act & K2_ACTn) {
    gAsk = 0;
    SettingsSay("Cancelled");
  } else if (act & K3_ACTn) {
    gAsk = 0;
    if (what == ASK_REPLACE)
      backUp(1);
    else if (what == ASK_RESTORE) {
      u8 r = BackupRestore();
      KeyAct = 0; LongKey = 0;
      if (r == BK_OK) {                              /* nothing is saved until a restart: do it here */
        SettingsStatus("Restored. Restarting");
        Delay_mS(1500);
        NVIC_SystemReset();
      }
      SettingsSay(BackupText(r));
    } else {
      SaveParam();
      DfuEntryReset();
    }
    invalidate();
  } else
    return;
  SettingsDraw();
}
static void askDraw(void) {
  if (gAsk == ASK_REPLACE) {
    line(220, YEL, "REPLACE BACKUP.BIN?");
    line(176, WHT, "The disk already has a backup.");
    line(148, WHT, "Copy it to the PC first to keep it.");
    line(108, YEL, "K3 replaces. K2 cancels.");
  } else if (gAsk == ASK_RESTORE) {
    line(220, YEL, "RESTORE SETTINGS");
    line(176, WHT, "Read them from BACKUP.BIN.");
    line(148, WHT, "Current settings are lost.");
    line(108, YEL, "K3 starts. K2 cancels.");
    line(76, GRAY, "Then switch the scope off and on.");
  } else {
    line(220, YEL, "RESTART FOR UPDATE");
    line(176, WHT, "A USB disk named DFU appears.");
    line(148, WHT, "Restarts by itself in about 26 s.");
    line(120, WHT, "Start the write within 8 s.");
    line(92, YEL, "K3 restarts. K2 cancels.");
    line(64, GRAY, "No time limit: hold K4 at power-on");
  }
}
static void activate(void) {
  u8 n = gSelected;
  if (gPage == SETTINGS_HOME) {
    static const u8 pages[] = {2, 3, 4, 5, 6, SETTINGS_PROBE, 7, 0};
    gPageBack = SETTINGS_HOME;
    showPage(pages[n], SETTINGS_SAME);
    return;
  }
  if (gPage == SETTINGS_CHANNELS)
    toggleChannel(n);
  else if (gPage == SETTINGS_REFERENCE)
    adjustSelected(1);
  else if (gPage == SETTINGS_DEVICE) {
    if (n == 0) {
      TextSize ^= 1;
      SettingsSay(TextSize ? "Large text enabled" : "Normal text enabled");
    } else if (n == 4) {
      Pop[SPCL].Val ^= 1;
      SettingsSay(Pop[SPCL].Val ? "PC link enabled" : "PC link disabled");
    } else if (n >= 7)
      deviceRow(n);
    else
      adjustSelected(1);
  } else if (gPage == SETTINGS_TOOLS) {
    if (n == 0) {
      int r = ControlAutoRun();
      invalidate();
      SettingsSay(r == 0   ? "AUTO SET completed"
          : r == 2 ? "AUTO: no signal"
          : r == 3 ? "AUTO: timed out"
                   : "AUTO: cancelled");
    } else if (n == 1) {
      ControlZeroRun();
      UiForget();                                /* its message covered the key hints */
      SettingsSay("All traces and cursors centred");
    } else if (n == 2) {
      gCalConfirm = 1;
      SettingsSay("Disconnect all probe leads before calibration.");
    } else if (n <= 5) {
      DecodeModeProto((u8)(n - 3));
      invalidate();
      SettingsSay("Decoder closed");
    } else if (n == 10)
      SettingsEnterView(SETTINGS_TOOLS);
    else
      runFileAction(n);
  } else if (gPage == SETTINGS_PROBE) {
    if (n == 0) {
      gProbeCh ^= 1;
      SettingsSay(gProbeCh ? "Selected channel B" : "Selected channel A");
    } else if (n == 1) {
      gProbeConfirm = 1;
      SettingsSay("");
    } else if (n == 2) {
      ProbeSetEnabled(gProbeCh, !ProbeIsEnabled(gProbeCh));
      SettingsSay(ProbeIsEnabled(gProbeCh) ? "Probe zero compensation ON" : "Probe zero compensation OFF");
    } else {
      ProbeReset(gProbeCh);
      SettingsSay("Selected probe zero/noise reset");
    }
  }
}
void SettingsProcess(u16 act) {
  u8 count = itemCount();
  int delta = 0, changed;
  if (!gOpen)
    return;
  changed = syncVisibility();
  if (gPage == SETTINGS_VIEW) {
    if (act) ViewsKeys(act);
    return; /* ViewsRun() draws */
  }
  if (onShelf()) {
    if (act) ShelfKeys(act);
    if (SettingsIsShelf()) ShelfDraw();
    return;
  }
  if (gAsk) {
    askKeys(act);
    return;
  }
  if (gProbeConfirm) {
    if (act & K2_ACTn) {
      gProbeConfirm = 0;
      SettingsSay("Probe zero cancelled");
      SettingsDraw();
    } else if (act & K3_ACTn) {
      int r;
      invalidate();
      Hw.pClrScrn(BLK);
      line(112, YEL, "PROBE ZERO - PLEASE WAIT");
      r = ProbeZeroChannel(gProbeCh);
      gProbeConfirm = 0;
      invalidate();
      if (!r && ProbeSkippedMask == 3)
        snprintf((char *)gMessage, sizeof(gMessage), "CH %c partial: 10/20mV skipped", 'A' + gProbeCh);
      else if (!r && ProbeSkippedMask)
        snprintf((char *)gMessage, sizeof(gMessage), "CH %c partial; skip %03X",
                 'A' + gProbeCh, (unsigned)ProbeSkippedMask);
      else if (!r)
        snprintf((char *)gMessage, sizeof(gMessage), "CH %c zeroed; noise %u ADC",
                 'A' + gProbeCh, (unsigned)ProbeMaxNoise);
      else if (r == PROBE_ERR_UNSTABLE)
        SettingsSay("Probe zero failed: input noise too high");
      else if (r == PROBE_ERR_SPI)
        SettingsSay("Probe zero failed: FPGA communication");
      else
        SettingsSay("Probe zero failed: correction limit");
      SettingsDraw();
    }
    return;
  }
  if (gCalConfirm) {
    if (act & K2_ACTn) {
      gCalConfirm = 0;
      SettingsSay("Calibration cancelled");
      SettingsDraw();
    } else if (act & K3_ACTn) {
      invalidate();
      Hw.pClrScrn(BLK);
      line(112, YEL, "Calibrating - please wait");
      int ok = Correction() == 0;
      gCalConfirm = 0;
      invalidate();
      if (ok && CalBadMaskA == 3 && !CalBadMaskB)
        SettingsSay("CAL partial: A skips 10/20mV");
      else if (ok && !CalBadMaskA && CalBadMaskB == 3)
        SettingsSay("CAL partial: B skips 10/20mV");
      else if (ok && (CalBadMaskA || CalBadMaskB))
        SettingsSay("Calibration partial; low ranges skipped");
      else
        SettingsSay(ok ? "Calibration completed" : "Calibration failed. Values restored.");
      SettingsDraw();
    }
    return;
  }
  if (!act) {
    if (changed)
      SettingsDraw();
    return;
  }
  if (act & K2_ACTn) {
    SettingsBack();
    return;
  }
  if (act & (K3_ACTn | K1_ACTn))
    act &= (u16)~(ENCD_2p | ENCD_2n | ENCD_1p | ENCD_1n);
  if (act & (ENCD_2p | ENCD_2n)) SettingsSay("");
  if (act & ENCD_2p)
    gSelected = (u8)((gSelected + 1) % count);
  if (act & ENCD_2n)
    gSelected = (u8)((gSelected + count - 1) % count);
  if (act & ENCD_1n)
    delta = 1;
  if (act & ENCD_1p)
    delta = -1;
  /* A sampled key and wheel event perform only one action. */
  if (act & (K3_ACTn | K1_ACTn)) {
    u8 page = gPage;
    activate();
    if (!gOpen || gPage != page) return; /* the new page has drawn itself */
  } else if (delta) {
    if (gPage == SETTINGS_HOME) { activate(); return; }
    else adjustSelected(delta);
    SettingsSay("");
  }
  if (count > 6 && gSelected >= gScroll + 6)
    gScroll = (u8)(gSelected - 5);
  else if (gSelected < gScroll)
    gScroll = gSelected;
  if (delta || (act & (ENCD_2p | ENCD_2n | K1_ACTn | K3_ACTn)))
    SettingsDraw();
}

void SettingsNavigate(u8 op) {
  if (!gOpen) SettingsShowPage(SETTINGS_HOME);
  if (op == 3) { SettingsProcess(K2_ACTn); return; }
  /* Only physical keys may confirm or operate outputs/calibration/tools. */
  if (gCalConfirm || gProbeConfirm || gAsk) return;
  if (onShelf() && !ShelfRemoteOk(op)) return;
  if (gPage == SETTINGS_VIEW && !ViewsRemoteOk(op)) return;
  if (op == 0) SettingsProcess(ENCD_2n);
  else if (op == 1) SettingsProcess(ENCD_2p);
  else if (op == 2) {
    if (gPage == SETTINGS_TOOLS || gPage == SETTINGS_PROBE ||
        (gPage == SETTINGS_DEVICE && (gSelected == 4 || gSelected >= 7))) return;
    SettingsProcess(K3_ACTn);
  } else if (op == 4 || op == 5) {
    if (gPage == SETTINGS_HOME || gPage == SETTINGS_TOOLS ||
        gPage == SETTINGS_PROBE) return;
    SettingsProcess(op == 4 ? ENCD_1n : ENCD_1p);
  }
}
static const char *hint(void) {
  switch (gPage) {
  case SETTINGS_HOME:
    return "Dial 2: pick   K3: open   K2: back";
  case SETTINGS_CHANNELS:
    return ChannelHiddenMask & (1u << gSelected) ? "Dial 2: field  Dial 1: edit  K3: show  K2: back"
                                                 : "Dial 2: field  Dial 1: edit  K3: hide  K2: back";
  case SETTINGS_TOOLS:
    return gSelected < 6 || gSelected == 10 ? "Dial 2: pick   K3: start   K2: back"
                         : "Dial 2: pick  Dial 1: file  K3: start  K2: back";
  case SETTINGS_PROBE:
    if (gSelected & 1) return gSelected == 1 ? "Dial 2: field   K3: start   K2: back"
                                             : "Dial 2: field   K3: reset   K2: back";
    break;
  case SETTINGS_DEVICE:
    if (gSelected == 4) return "Dial 2: field   K3: switch   K2: back";
    if (gSelected >= 7) return "Dial 2: field   K3: start   K2: back";
    break;
  case SETTINGS_HELP:
    return "K2: back";
  }
  return "Dial 2: field   Dial 1: edit   K2: back";
}
void SettingsDraw(void) {
  static const char *home[] = {"Channels A / B / C / D",
                               "Math and reference sources",
                               "Signal generator",
                               "Tools / decode / calibrate / files",
                               "Device / display / USB link",
                               "Probe zero / noise",
                               "Help and shortcut guide",
                               "Close settings"};
  static const char *themes[THEME_N] = {"Classic", "Sunlight", "Blue and amber"};
  static const char *tools[] = {"Run AUTO SET",           "ZERO all traces and cursors",
                                "Calibrate zero offsets", "Launch UART decoder",
                                "Launch SPI decoder",     "Launch I2C decoder",
                                "Save waveform",          "Load waveform",
                                "Save signal buffer",     "Save CSV",
                                "Analysis views"};
  char row[72], label[64];
  u8 i, count = itemCount();
  if (!gOpen)
    return;
  if (onShelf()) {
    ShelfDraw();
    return;
  }
  if (gPage == SETTINGS_VIEW) {
    ViewsDraw();
    return;
  }
  /* Clear only when the screen layout changes; each box knows what it shows. */
  if (!gDrawValid || gDrawPage != gPage || gDrawTextSize != TextSize ||
      gDrawModal != (gAsk ? 2 + gAsk : gCalConfirm ? 1 : gProbeConfirm ? 2 : 0)) {
    invalidate();
    Hw.pClrScrn(BLK);
    gDrawValid = 1;
    gDrawPage = gPage;
    gDrawTextSize = TextSize;
    gDrawModal = gAsk ? 2 + gAsk : gCalConfirm ? 1 : gProbeConfirm ? 2 : 0;
  }
  if (gCalConfirm || gProbeConfirm || gAsk) goto modal;
  row[0] = 0;
  if (gPage != SETTINGS_HELP) snprintf(row, sizeof row, "%u of %u", gSelected + 1u, count);
  UiTitle(212, pageName(gPage), row);
  for (i = 0; gPage != SETTINGS_HELP && i < 6 && (u8)(gScroll + i) < count; i++) {
    u8 n = (u8)(gScroll + i);
    label[0] = 0;
    if (gPage == SETTINGS_HOME)
      snprintf(label, sizeof label, "%s", home[n]);
    else if (gPage == SETTINGS_CHANNELS)
      snprintf(label, sizeof label, "CH %c   %s   %s", 'A' + n,
               (ChannelHiddenMask & (1u << n)) ? "HIDDEN" : "VISIBLE",
               sourceName(n, (u8)Menu[sourceItem(n)].Val));
    else if (gPage == SETTINGS_REFERENCE) {
      u8 m = n ? T4S : T3S;
      snprintf(label, sizeof label, "%s source: %s", n ? "T4/D" : "T3/C",
               sourceName(n + 2, (u8)Menu[m].Val));
    } else if (gPage == SETTINGS_DEVICE) {
      if (n == 0)
        snprintf(label, sizeof label, "Text size: %s", TextSize ? "LARGE" : "NORMAL");
      else if (n == 1)
        snprintf(label, sizeof label, "Speaker volume: %u%%", (unsigned)Pop[SVOL].Val);
      else if (n == 2)
        snprintf(label, sizeof label, "Backlight: %u%%", (unsigned)Pop[SBKL].Val);
      else if (n == 3)
        snprintf(label, sizeof label, "Standby: %u min", (unsigned)Pop[SPDT].Val);
      else if (n == 5)
        snprintf(label, sizeof label, "Colours: %s", themes[Theme < THEME_N ? Theme : 0]);
      else if (n == 6)
        snprintf(label, sizeof label, "Screen: %s", LayoutName(Layout));
      else if (n >= 7)
        snprintf(label, sizeof label, "%s", n == 7 ? "Back up to USB disk" : n == 8 ? "Restore settings" : "Restart for update");
      else
        snprintf(label, sizeof label, "PC link: %s", Pop[SPCL].Val ? "ON" : "OFF");
    } else if (gPage == SETTINGS_TOOLS) {
      snprintf(label, sizeof label, "%s", tools[n]);
      if (n >= 6 && n < 10) {
        u8 p = (n == 6) ? SWAV : (n == 7) ? LWAV : (n == 8) ? SBUF : SCSV;
        size_t z = strlen(label);
        snprintf(label + z, sizeof(label) - z, "  #%03u", (unsigned)Pop[p].Val);
      }
    } else if (gPage == SETTINGS_PROBE) {
      if (n == 0)
        snprintf(label, sizeof label, "Channel: %c", 'A' + gProbeCh);
      else if (n == 1)
        snprintf(label, sizeof label, "Zero selected input (shorted)");
      else if (n == 2)
        snprintf(label, sizeof label, "Compensation: %s", ProbeIsEnabled(gProbeCh) ? "ON" : "OFF");
      else
        snprintf(label, sizeof label, "Reset zero/noise for CH %c", 'A' + gProbeCh);
    }
    rowBox((u8)(UI_ROW0 + i), (u16)(182 - i * 27), 24, n == gSelected ? UiAccent() : UiPanel(),
           n == gSelected ? BLK : WHT, label);
  }
  if (gPage == SETTINGS_HELP) {
    static const char *help[UI_ROWS] = {"Track C: A+B, A-B, C AND D, C OR D",
                                        "Track D: input D or a saved trace",
                                        "AUTO sets scales and trigger",
                                        "K4: trigger level   K3: channel",
                                        "Hold K2 to leave the decoder",
                                        "Calibrate with A and B unplugged"};
    for (i = 0; i < UI_ROWS; i++) rowBox((u8)(UI_ROW0 + i), (u16)(182 - i * 27), 24, UiPanel(), WHT, help[i]);
  } else if (gPage == SETTINGS_PROBE) { /* four fields; the rest of the page explains the trimmer */
    rowBox(UI_ROW0 + 4, 74, 24, BLK, UiMuted(), "x10: adjust trimmer with square wave.");
    rowBox(UI_ROW0 + 5, 47, 24, BLK, UiMuted(), "Aim for flat top. Match probe ratio.");
  }
  if (!gMessage[0] && gPage != SETTINGS_HELP && gScroll + 6 < count)
    messageRow(UiMuted(), "More below");
  else
    messageRow(UiAccent(), (char *)gMessage);
  UiFooter(hint());
  return;
modal:
  if (gAsk) {
    askDraw();
  } else if (gCalConfirm) {
    line(220, RED, "GUIDED ZERO-OFFSET CALIBRATION");
    line(180, WHT, "Remove signals from A and B.");
    line(154, WHT, "Leave both inputs open or grounded.");
    line(118, YEL, "K3 starts. K2 cancels.");
    line(66, GRAY, "Takes about 15 seconds.");
  } else if (gProbeConfirm) {
    snprintf(row, sizeof row, "PROBE ZERO - CH %c", 'A' + gProbeCh);
    line(220, YEL, row);
    line(176, WHT, "Disconnect OUT and circuit.");
    line(148, WHT, "Short input to probe ground.");
    line(108, YEL, "K3 starts. K2 cancels.");
    line(76, GRAY, "Keep the short lead brief.");
  }
  line(3, GRAY, gCalConfirm || gProbeConfirm || gAsk ? "K3 Yes  K2 No" : "K2 Back K3/K1 Enter D2 Move D1 Edit");
}
