# DS213 menu options

[Compare the four layouts at 2×](overview.png). Each pair shows the entry view on the left and the generator on the right. The filled field takes Dial 1 edits immediately.

| Option | Best for | Key presses from scope to first wave change, now → proposed | Firmware functions touched | Effort | Extra UI RAM, estimated |
| --- | --- | --- | --- | --- | --- |
| [1 · Trace drawer](option-1.png) | Adjusting output while watching both live traces | 2 → 2. Menu, two Dial 2 clicks, Ch, turn Dial 1 | SettingsDraw, SettingsProcess, main, DispSync, DisplayWaveForm | L | ≤64 B |
| [2 · Tile index](option-2.png) | Finding a function by its name and icon | 2 → 2. Menu, two Dial 2 clicks, Ch, turn Dial 1 | SettingsDraw, SettingsProcess | S | ≤32 B |
| [3 · Setting tabs](option-3.png) | Moving between settings without returning home | 2 → 3. Menu, Ch twice, turn Dial 1 | SettingsOpen, SettingsDraw, SettingsProcess, SettingsNavigate | M | ≤32 B |
| [4 · Quick shelf](option-4.png) | Changing the wave in one press with the trace visible | 2 → 1. Menu, turn Dial 1 | SettingsOpen, SettingsDraw, SettingsProcess, SettingsNavigate, main, DispSync, DisplayWaveForm | L | ≤64 B |

**Main-screen pairings.** The drawer replaces the right rail of **5 · Channel ledger**. The tiles use the yellow and white of **1 · Sunlight**. The tabs use **2 · Blue and amber** for field and page focus. The shelf slides into the lower plot area of **4 · Full sweep** as an opaque strip.

Counts start from a fresh Menu tap and end at one wave step. Dial turns and closing the menu are excluded. Today's two-press route uses Ch to enter Generator. Dial 1 can also enter from Home, reducing today's minimum to one press at the cost of another dial turn. The mock-ups expose the user-wave slot from the file subsystem. All four need the generator branch of adjustSelected, itemCount and SettingsDraw to support the file row and User file value.

Drawer and tiles open all seven existing pages. Tabs cycle through all seven with Ch, with Run activating a selected action and Menu closing. On the shelf, Ch opens the highlighted card. Browse opens the complete existing menu. Long lists scroll, and Close or Menu returns to the scope. Calibration and probe zero keep their preparation prompts and separate physical Ch-to-start and Menu-to-cancel steps.

Cache field values and focus indices. Repaint only changed fields and old/new focus cells. Keep icons in flash. For the drawer and shelf, continue acquisition and clip waveform column writes at the panel edge. Restore exposed columns from the current trace on close. Estimates assume reuse of the existing text and column buffers.

**Recommendation.** Choose the quick shelf if wave changes are frequent. It removes the category search, and the upper trace stays visible while Dial 1 changes the output. The tile index is the smaller firmware change if menu discovery matters more.
