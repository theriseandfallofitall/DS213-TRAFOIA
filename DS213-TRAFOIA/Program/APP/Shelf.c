/********************* DS213 two-fold-scope project addition *******************
  Shelf.c - see Shelf.h. Everything is written box by box, column by column, with
  text and background composed first, so nothing blinks. Dial and key meaning:
  dial 2 = card, dial 1 = value, Ch = open/act, Run = run/hold, Menu = back.
*******************************************************************************/
#include "Shelf.h"
#include "Settings.h"
#include "Decode.h"
#include "UserDisk.h"
#include "Layout.h"
#include "GenX.h"
#include "Views.h"

enum { C_WAVE, C_FREQ, C_CHA, C_CHB, C_SYNC, C_TIME, C_SAVE, C_DECODE, C_VIEW, C_BROWSE, C_FILE,
       C_OUTPUT, C_MODE, C_PAR = 32 /* + GXP_* */ };

static const u8 QUICK[] = { C_WAVE, C_FREQ, C_CHA, C_CHB, C_SYNC, C_TIME, C_SAVE, C_DECODE, C_VIEW, C_BROWSE };
static const u8 GENERATOR[] = { C_WAVE, C_FREQ, C_FILE };  /* after Output and Mode, in the normal mode */
static const char *const PROTO[] = { "UART", "SPI", "I2C" };

static u32 gBox[UI_END];                 /* checksum of what each box shows, 0 = unknown */
static u8  gGen, gSel, gFirst, gQuickSel, gQuickFirst, gGenSel, gGenFirst, gProto;
static u8  gGenMode, gServoAsk;            /* mode chosen on the generator cards; GXM_NORMAL = wave and frequency */

/* ======================== text boxes ====================================== */
void UiForget(void) { memset(gBox, 0, sizeof gBox); }
u16  UiAccent(void) { return Palette[TRCK2]; }
u16  UiPanel(void)  { return BGR(20, 33, 42); }
u16  UiMuted(void)  { return BGR(167, 187, 198); }

void UiFill(u16 x, u16 y, u16 w, u16 h, u16 color)
{
  u32 n = (u32)w*h;
  if(!n) return;
  LCD_WrBlock(x, y, (u16)(x+w-1), (u16)(y+h-1));
  while(n--) WrPxl(color);
}

/* The scope font keeps small wave shapes where '#' and ',' should be. */
static u16 GlyphColumn(char c, u8 i)
{
  extern uc16 FONT_8x11[];
  static uc16 hash[8]  = { 0x090, 0x3FC, 0x090, 0x090, 0x3FC, 0x090, 0, 0 };
  static uc16 comma[8] = { 0, 0, 0x700, 0x300, 0, 0, 0, 0 };
  if(c == '#') return hash[i];
  if(c == ',') return comma[i];
  if(c <= 0x21 || c > 0x7E) return 0;
  return FONT_8x11[(c-0x22)*8+i];
}

static u32 Mix(u32 sum, u32 v) { return (sum ^ v)*16777619u; }

void UiBox(u8 slot, u16 x, u16 y, u16 w, u8 h, u16 back, const UiText *t, u8 n)
{
  u16 col[48], len[5];
  u32 sum = Mix(Mix(Mix(2166136261u, x | (u32)y << 16), w | (u32)h << 16), back | (u32)n << 16);
  u16 c;
  u8  i, r;
  if(h > 48 || n > 5) return;
  for(i = 0; i < n; i++){
    const char *s = t[i].text;
    sum = Mix(Mix(sum, t[i].dx | (u32)t[i].dy << 16), t[i].color | (u32)t[i].gw << 16 | (u32)t[i].gh << 24);
    for(len[i] = 0; *s; len[i]++) sum = Mix(sum, (u8)*s++);
    sum = Mix(sum, 0x100);
  }
  sum |= 1;
  if(gBox[slot] == sum) return;
  gBox[slot] = sum;
  LCD_WrBlock(x, y, (u16)(x+w-1), (u16)(y+h-1));
  for(c = 0; c < w; c++){
    for(r = 0; r < h; r++) col[r] = back;
    for(i = 0; i < n; i++){
      u16 k = (u16)(c-t[i].dx), bits;
      if(c < t[i].dx || k >= len[i]*t[i].gw) continue;
      bits = GlyphColumn(t[i].text[k/t[i].gw], (u8)(k%t[i].gw*8/t[i].gw));
      for(r = 0; r < t[i].gh && t[i].dy+r < h; r++)
        if(bits >> (11-r*12/t[i].gh) & 1) col[t[i].dy+r] = t[i].color;
    }
    for(r = 0; r < h; r++) WrPxl(col[r]);
  }
}

void UiTitle(u16 y, const char *title, const char *count)
{
  u8 gw = TextSize ? 10 : 8, gh = TextSize ? 17 : 12;
  u16 split = (u16)(16+strlen(title)*16), room = (u16)(400-split);
  UiText big  = { 8, 0, 16, 24, UiAccent(), title };
  UiText side = { (u16)(room-8-strlen(count)*gw), (u8)((24-gh)/2), gw, gh, UiMuted(), count };
  UiBox(UI_TITLE, 0, y, split, 24, BLK, &big, 1);
  UiBox(UI_COUNT, split, y, room, 24, BLK, &side, 1);
}

void UiFooter(const char *hint)
{
  UiText t = { 4, TextSize ? 1 : 4, 8, TextSize ? 17 : 12, WHT, hint };
  UiBox(UI_FOOT, 0, 0, 400, 20, UiPanel(), &t, 1);
}

/* ======================== cards =========================================== */
static u8 Card(u8 i)
{
  if(!gGen) return QUICK[i];
  if(i < 2) return i ? C_MODE : C_OUTPUT;
  return gGenMode == GXM_NORMAL ? GENERATOR[i-2] : (u8)(C_PAR+GenXUses(gGenMode, (u8)(i-2)));
}
static u8 Count(void)
{
  u8 n = 2;
  if(!gGen) return sizeof QUICK;
  if(gGenMode == GXM_NORMAL) return 2+sizeof GENERATOR;
  while(n < 8 && GenXUses(gGenMode, (u8)(n-2)) < GXP_N) n++;
  return n;
}
static u8 OneShot(u8 mode) { return mode == GXM_PULSE || mode == GXM_BURST || mode == GXM_UART || mode == GXM_IR; }

static void CardText(u8 card, const char **label, char *value, size_t room)
{
  static const char *const sync[] = { "Auto", "Normal", "Single", "Slow" };
  const char *v = "";
  value[0] = 0;
  if(card >= C_PAR){
    *label = GenXParName((u8)(card-C_PAR));
    GenXParText((u8)(card-C_PAR), value, (u16)room);
    return;
  }
  switch(card){
    case C_OUTPUT:
      *label = "Output";
      v = GenXIsOff() ? "Off" : GenXMode() == gGenMode ? "On" : "On, other";
    break;
    case C_MODE:
      *label = "Mode";
      v = gGenMode == GXM_NORMAL ? "Normal" : GenXModeName(gGenMode);
    break;
    case C_WAVE:
      *label = GenXIsOff() ? "Wave: off" : "Wave";
      if(!gGen && GenXMode() > GXM_OFF){ v = GenXModeName(GenXMode()); break; }
      v = Menu[OUT].Val == WUSER && UserWaveState ? "No file" : SettingsWaveName();
    break;
    case C_FREQ:
      *label = Menu[OUT].Val == SWEEP ? "Sweep speed" : "Frequency";
      v = SettingsFrequencyName();
      if(Menu[OUT].Val == SWEEP) snprintf(value, room, "%u of 20", Menu[FRQ].Val+1u);
    break;
    case C_FILE:
      *label = UserWaveState == UF_OK ? "File" : UserWaveState == UF_NOFILE ? "Missing" : "Bad file";
      snprintf(value, room, "WAVE%u.TXT", UserWaveNo);
    break;
    case C_CHA: case C_CHB:
      *label = card == C_CHA ? "Channel A" : "Channel B";
      v = SettingsCouplingName(card == C_CHB);
    break;
    case C_SYNC:   *label = "Trigger";     v = sync[Menu[SYN].Val & 3]; break;
    case C_TIME:
      *label = "Time/div";
      SettingsTimeName(value, room);
    break;
    case C_SAVE:
      *label = "Save buffer";
      snprintf(value, room, "File %03u", Pop[SBUF].Val);
    break;
    case C_DECODE: *label = "Decoder";     v = PROTO[gProto]; break;
    case C_VIEW:   *label = "View";        v = ViewsName(); break;
    default:       *label = "Browse";      v = "All menus";
  }
  if(!value[0]) snprintf(value, room, "%s", v);
}

static const char *Hint(u8 card)
{
  if(card == C_OUTPUT) return GenXIsOff() ? "0-3 V, inputs only.  K3: switch on  K2: back"
                                          : "0-3 V, inputs only.  K3: switch off K2: back";
  if(card == C_MODE) return "Dial 2: field Dial 1: mode K3: start K2: back";
  if(gGen) return card == C_FILE ? "Dial 2: field  Dial 1: edit  K3: play  K2: back"
                                 : "Dial 2: field   Dial 1: edit   K2: back";
  switch(card){
    case C_SYNC:   return "Dial 2: pick Dial 1: edit K3: level K2: close";
    case C_TIME:   return "Dial 2: pick  Dial 1: edit  K2: close";
    case C_SAVE:   return "Dial 2: pick  Dial 1: edit  K3: save  K2: close";
    case C_BROWSE: return "Dial 2: pick  K3: open  K2: close";
  }
  return "Dial 2: pick  Dial 1: edit  K3: open  K2: close";
}

/* The strip above the plot: the scope's own cells are not redrawn while the shelf is up. */
static void Header(void)
{
  u8   gw = TextSize ? 10 : 8, gh = TextSize ? 17 : 12, dy = (u8)((239-MAX_Y-gh)/2), ch;
  char volt[2][8], time[16];
  UiText t[4];
  t[0] = (UiText){ 6, dy, gw, gh, Palette[Menu[RUN].Val ? NORMO : WARNG], Menu[RUN].Val ? "RUN" : "HOLD" };
  for(ch = 0; ch < 2; ch++){
    u16 coupling = Menu[ch ? CPB : CPA].Val, range = Menu[ch ? RNB : RNA].Val;
    const char *s = (const char *)(coupling >= 5 ? V_RANGE_X100[range] : coupling >= 3 ? V_RANGE_X10[range] : V_RANGE[range]);
    u8 n = 0;
    volt[ch][n++] = (char)('A'+ch); volt[ch][n++] = ' ';
    for(; *s; s++) if(*s != ' ' && *s != '!' && n < 7) volt[ch][n++] = *s;
    volt[ch][coupling ? n : 0] = 0;
    t[1+ch] = (UiText){ (u16)(ch ? 138 : 62), dy, gw, gh, Palette[ch], volt[ch] };
  }
  SettingsTimeName(time, sizeof time);
  strcat(time, "/div");
  t[3] = (UiText){ (u16)(394-strlen(time)*gw), dy, gw, gh, UiMuted(), time };
  UiBox(UI_HEAD, 0, MAX_Y+1, 400, 239-MAX_Y, BLK, t, 4);
}

void ShelfDraw(void)
{
  const char *msg = SettingsMessage();
  char count[32] = "";
  u8   i, gw = TextSize ? 10 : 8, gh = TextSize ? 17 : 12;
  if(Menu[TM2].Flg & UPDT) gBox[UI_FOOT] = 0;   /* AUTO SET from the PC wrote over the bottom row */
  Header();
  UiBox(UI_RULE, 0, SHELF_H-2, 400, 2, UiAccent(), 0, 0);
  if(Count() > SHELF_SHOWN)
    snprintf(count, sizeof count, "%c %u of %u %c", gFirst ? '<' : ' ', gSel+1u, Count(),
             gFirst+SHELF_SHOWN < Count() ? '>' : ' ');
  UiTitle(73, gGen ? "Generator" : "Quick settings", count);
  for(i = 0; i < SHELF_SHOWN; i++){
    char value[16];
    u8 on = gFirst+i == gSel;
    UiText t[2] = {{ 7, TextSize ? 25 : 27, gw, gh, on ? BLK : UiMuted(), 0 },
                   { 7, TextSize ?  4 :  8, gw, gh, on ? BLK : WHT, value }};
    CardText(Card((u8)(gFirst+i)), &t[0].text, value, sizeof value);
    UiBox((u8)(UI_CARD0+i), (u16)(6+i*131), 24, 126, 46, on ? UiAccent() : UiPanel(), t, 2);
  }
  UiFooter(msg[0] ? msg : Hint(Card(gSel)));
}

void ShelfStatus(const char *s) { UiFooter(s); }

/* ======================== opening and closing ============================= */
void ShelfOpen(u8 generator, u8 fresh)
{
  u8 overPlot = PlotFloor != 0;
  gGen = generator;
  if(fresh) gQuickSel = gQuickFirst = gGenSel = gGenFirst = 0;
  gServoAsk = 0;
  if(generator && !GenXIsOff()) gGenMode = GenXMode();
  gSel = generator ? gGenSel : gQuickSel;
  gFirst = generator ? gGenFirst : gQuickFirst;
  if(gSel >= Count() || gFirst+SHELF_SHOWN > Count()) gSel = gFirst = 0;   /* another mode has fewer cards */
  if(!overPlot){                                 /* not just another set of cards */
    PlotFloor = SHELF_H-MIN_Y;
    UiForget();
    UiFill(0, 0, 400, SHELF_H, BLK);
    UiFill(0, SHELF_H, MIN_X, MAX_Y+1-SHELF_H, BLK);
    UiFill(MAX_X+1, SHELF_H, 399-MAX_X, MAX_Y+1-SHELF_H, BLK);
    ShelfDraw();
    DisplayWaveForm();
  } else ShelfDraw();
}

/* Plot first, from the samples in Track, then the strips round it; the main loop
   writes the header cells, the marks at the edges and the readings. FLSH repaints
   without CtrlUpdate(), so neither the capture nor the generator restarts. */
void ShelfClose(void)
{
  u32 i;
  PlotFloor = 0;
  UiForget();
  if(Layout){ LayoutDirty(); return; }            /* the main loop clears and repaints it all */
  DisplayWaveForm();
  UiFill(0, 0, 400, MIN_Y, BLK);
  UiFill(0, MIN_Y, MIN_X, MAX_Y+1-MIN_Y, BLK);
  UiFill(MAX_X+1, MIN_Y, 399-MAX_X, MAX_Y+1-MIN_Y, BLK);
  UiFill(0, MAX_Y+1, 400, 239-MAX_Y, BLK);
  for(i = 0; i < ITEM_END; i++) Menu[i].Flg |= FLSH;
  Litimg();
}

/* ======================== keys ============================================ */
static void Start(void)
{
  u8 err;
  if(gGenMode == GXM_SERVO && GenXMode() != GXM_SERVO && !gServoAsk){
    gServoAsk = 1;
    SettingsSay("A motor may move. Press K3 again to start");
    return;
  }
  gServoAsk = 0;
  err = GenXStart(gGenMode);
  SettingsSay(err ? GenXError(err) : OneShot(gGenMode) ? "Sent" : "Output is on");
}

static void Edit(u8 card, int step)
{
  if(card >= C_PAR){ GenXStep(gGenMode, (u8)(card-C_PAR), step); return; }
  switch(card){
    case C_MODE:                                  /* choosing starts nothing */
      gGenMode = (u8)((gGenMode+GXM_N+step)%GXM_N);
      if(gGenMode == GXM_OFF) gGenMode = (u8)(gGenMode+step);
      gServoAsk = 0;
    break;
    case C_WAVE:   SettingsStepOutput(0, step); break;
    case C_FREQ:   SettingsStepOutput(1, step); break;
    case C_FILE:   SettingsStepOutput(2, step); break;
    case C_CHA:    SettingsStepChannel(0, step); break;
    case C_CHB:    SettingsStepChannel(1, step); break;
    case C_SYNC:   SettingsStepSync(step); break;
    case C_TIME:   SettingsStepTime(step); break;
    case C_SAVE:   Pop[SBUF].Val = (u16)((Pop[SBUF].Val+1000+step)%1000); break;
    case C_DECODE: gProto = (u8)((gProto+3+step)%3); break;
    case C_VIEW:   ViewsStep(step); break;
  }
}

static void Act(u8 card)
{
  if(gGen){
    if(card == C_FILE) SettingsPlayFile();
    if(card == C_MODE || (card == C_OUTPUT && GenXIsOff())) Start();
    else if(card == C_OUTPUT){ GenXOff(); SettingsSay("Output is off"); }
    return;
  }
  switch(card){
    case C_WAVE: case C_FREQ: SettingsEnter(SETTINGS_GENERATOR, SETTINGS_SAME); break;
    case C_CHA:    SettingsEnter(SETTINGS_CHANNELS, 0); break;
    case C_CHB:    SettingsEnter(SETTINGS_CHANNELS, 1); break;
    case C_SYNC:   SettingsBack(); TrigLevelJump(0); break;
    case C_SAVE:   SettingsSaveBuffer(); break;
    case C_DECODE:
      DecodeModeProto(gProto);                    /* returns with a cleared LCD */
      UiForget();
    break;
    case C_VIEW:   SettingsEnterView(SETTINGS_SHELF); break;
    case C_BROWSE: SettingsEnter(SETTINGS_HOME, SETTINGS_SAME); break;
  }
}

void ShelfKeys(u16 act)
{
  u8 card = Card(gSel), n = Count();
  if(act & (K1_ACTn | K2_ACTn | K3_ACTn | ENCDBIT)) SettingsSay("");
  if(act && !(act & K3_ACTn)) gServoAsk = 0;      /* the question is over once anything else is touched */
  if(act & K2_ACTn){ SettingsBack(); return; }
  if(act & K3_ACTn){                              /* one key, one action */
    Act(card);
    return;
  }
  if(act & K1_ACTn){
    Menu[RUN].Val = Menu[RUN].Val ? HOLD : SMPL;
    Menu[RUN].Flg |= UPDT;
  } else if(act & (ENCD_2p | ENCD_2n)){
    gSel = (u8)((gSel+(act & ENCD_2p ? 1 : n-1))%n);
    if(gSel < gFirst) gFirst = gSel;
    if(gSel >= gFirst+SHELF_SHOWN) gFirst = (u8)(gSel+1-SHELF_SHOWN);
    if(gGen){ gGenSel = gSel; gGenFirst = gFirst; }
    else    { gQuickSel = gSel; gQuickFirst = gFirst; }
  } else if(act & (ENCD_1p | ENCD_1n)) Edit(card, act & ENCD_1n ? 1 : -1);
}

/* From the PC: look and change the screen settings, but never the generator, a
   file, or the decoder. Those stay with the keys on the scope. */
u8 ShelfRemoteOk(u8 op)
{
  u8 card = Card(gSel);
  if(op == 0 || op == 1 || op == 3) return 1;
  if(card == C_SYNC || card == C_TIME || card == C_CHA || card == C_CHB || card == C_VIEW) return 1;
  return op == 2 && !gGen && (card == C_WAVE || card == C_FREQ || card == C_BROWSE);
}

/* ======================== trigger level on the scope screen =============== */
static u16 gFrom = VM1;                           /* the last item that was not the level */

u8 PauseTap(u16 keys, u8 open, u32 now)
{
  static u32 since;
  static u8  down;
  if(Item != V_T) gFrom = Item;                   /* called every pass, so the dial counts too */
  if((keys & K4_ACTn) && !open){ down = 1; since = now; }
  if(open || (keys & (ENCDBIT | K1_ACTn | K2_ACTn | K3_ACTn))) down = 0;   /* K4 was used as a shift key */
  if(!down || !(keys & K4_ACTp)) return 0;
  down = 0;
  return now-since < 700;
}

void TrigLevelJump(u8 back)
{
  Menu[Item].Flg |= FLSH;
  if(Item != V_T){ gFrom = Item; Item = V_T; }
  else if(back) Item = MenuCellHidden(gFrom) ? SYN : gFrom;
  Menu[Item].Flg |= FLSH;
}

/* Ch on a cell where it has no other job: to the mode of the first channel, then the next one. */
void ChannelJump(void)
{
  static const u8 cell[] = {CPA, CPB, T3S, T4S};
  u8 at = Item <= RNA ? 0 : Item <= RNB ? 1 : Item == T3S ? 2 : 3;      /* anywhere else: before A */
  for(u8 n = 1; n <= 4; n++){
    u8 to = cell[(at+n)&3];
    if(MenuCellHidden(to)) continue;
    Menu[Item].Flg |= FLSH;
    Item = to;
    Menu[Item].Flg |= FLSH;
    return;
  }
}

/* One step a click, four when turned fast; it stops at the ends of the screen. */
void TrigLevelTurn(u16 act, u8 tenfold, u32 now)
{
  static u32 last;
  static u16 way;
  u16 dir = act & (ENCD_1n | ENCD_1p);
  s32 step = tenfold ? 10 : dir == way && now-last < 120 ? 4 : 1, v;
  u16 *level = &Vt[Menu[V_T].Src & 1];
  last = now; way = dir;
  if(Menu[V_T].Src >= CH_C) return;               /* a logic input has no level */
  v = *level+(dir & ENCD_1n ? step : -step);
  if(v < Menu[V_T].Min) v = Menu[V_T].Min;
  if(v > Menu[V_T].Max) v = Menu[V_T].Max;
  *level = (u16)v;
  Menu[V_T].Flg |= UPDT;
}
/********************************* END OF FILE ********************************/
