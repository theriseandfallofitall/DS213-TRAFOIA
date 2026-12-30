#ifndef __SETTINGS_H
#define __SETTINGS_H

#include "Sys.h"

#define SETTINGS_HOME 1
#define SETTINGS_CHANNELS 2
#define SETTINGS_REFERENCE 3
#define SETTINGS_GENERATOR 4
#define SETTINGS_TOOLS 5
#define SETTINGS_DEVICE 6
#define SETTINGS_HELP 7
#define SETTINGS_PROBE 8
#define SETTINGS_SHELF 9
#define SETTINGS_MAX SETTINGS_SHELF
#define SETTINGS_VIEW 10 /* Views.c; above MAX, so PAGE cannot ask for it */

void SettingsInit(void);
void SettingsSyncVisibility(void);
void SettingsOpen(void);
void SettingsShowPage(u8 page);
u8 SettingsIsOpen(void);
u8 SettingsIsView(void);  /* a full-screen analysis view */
void SettingsEnterView(u8 back); /* back: SETTINGS_SHELF, SETTINGS_TOOLS or 0 = the scope */
u8 SettingsIsShelf(void); /* quick shelf or generator: the plot above stays live */
void SettingsProcess(u16 act);
void SettingsDraw(void);
void SettingsStatus(const char *s); /* progress line of a long job */
void SettingsNavigate(u8 op); /* 0 up,1 down,2 select,3 back,4 plus,5 minus */

/* shared with Shelf.c */
#define SETTINGS_SAME 0xFF       /* select: the row this page was left on */
void SettingsEnter(u8 page, u8 select);
void SettingsBack(void);
void SettingsSay(const char *s);
const char *SettingsMessage(void);
const char *SettingsWaveName(void);
const char *SettingsFrequencyName(void);
const char *SettingsCouplingName(u8 ch);
void SettingsTimeName(char *out, size_t room);
void SettingsStepOutput(u8 row, int delta); /* 0 wave, 1 frequency, 2 file */
void SettingsStepChannel(u8 ch, int delta);
void SettingsStepSync(int delta);
void SettingsStepTime(int delta);
void SettingsPlayFile(void);
void SettingsSaveBuffer(void);

int ControlAutoRun(void);
void ControlZeroRun(void);

#endif
