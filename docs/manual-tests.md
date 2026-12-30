# Manual tests, revision 8

Checks that need the scope in hand. Nothing here is marked as passed: note results elsewhere.
Keys: Run (K1), Menu (K2), Ch (K3), Pause (K4); the screen says K1 to K4. Dial 1 changes a value, dial 2 moves between items or fields.

## Safety first

- With 0.2 V/div or finer selected, an input takes **+/-3 V at most**, DC included ([hardware limits](research/hardware-limits.md)). Start at a coarse range.
- AC coupling does not protect the input. Raise V/div before connecting an unknown signal.
- OUT is 0 to 3 V and goes into inputs only. Never wire it to a shared or driven line, and do not short it.
- Run these with nothing else connected to the scope's inputs or OUT.
- Copy your files off the USB disk first. `BACKUP.BIN` holds your licence number: keep it private.
- On the test unit, CH A at 0.2 V/div and finer read about 1/30 of the signal ([findings](FINDINGS.md)). Use 0.5 V/div or coarser below.

## Start-up

| Step | You should see |
|---|---|
| Install the pictures: `python DS213-TRAFOIA/host/ds213ctl.py boot-logo release/BOOT.BMP`, and copy `release/LOGO.BMP` to the disk. | `boot-logo: written` or `this picture is there already`. |
| Switch off and on. | The bootloader strip (green figure eight, DS213 TRAFOIA), then `LOGO.BMP` for about 1.5 s, then the scope. |
| Switch off and on, press a key while `LOGO.BMP` shows. | The scope screen appears at once. |
| Delete `LOGO.BMP`, eject, switch off and on. | The bootloader strip, then the text "Oscilloscope APP". |

## Main-screen layouts

| Step | You should see |
|---|---|
| Menu, dial 2 to Browse, Ch, then Device, Screen. Dial 1 to Classic, Menu back to the scope. | The original screen; all cells readable, the selected one flashes. |
| Repeat with Bench meter. | Large voltage and time readings under a lower plot. |
| Repeat with Full sweep. | The plot uses the full width. |
| Repeat with Channel ledger. | A narrower, taller plot with readings by channel beside it. |
| In each layout, turn dial 2 through the whole screen. | Every value can be selected; no text overlaps or is left behind. |
| Switch off and on. | The chosen layout is kept. |

## Dials on the scope screen

| Step | You should see |
|---|---|
| Turn dial 2 slowly through every item, on each of the four screens. | The flashing cell moves row by row, left to right (Classic: once round the edge). It never skips back and never stops on a hidden channel. |
| Turn it the other way. | The same path backwards. |
| Select Time/div, tap Ch, tap Ch again. | The mode (DC, AC) of the first shown channel is selected, then that of the next one. |
| On channel B's mode turn dial 1 both ways, all the way round. | DC, AC, DC10, AC10, DC100, AC100. The channel stays on the screen. |

## Trigger level

| Step | You should see |
|---|---|
| On the scope screen select Time/div with dial 2, then tap Pause. | The trigger level (Vtrg) is selected and flashes. |
| Turn dial 1 slowly, then fast. | The level mark moves one step a click, then faster. It stops at the ends of the screen. |
| Tap Pause again. | Time/div is selected again. |
| Hold Pause and turn dial 1, then let go. | The value moves ten steps a click; the selection does not jump. |
| Menu, Trigger card, Ch. | The shelf closes with the trigger level selected. |

## Menus open where they were left

| Step | You should see |
|---|---|
| Menu, Browse, Ch, Tools, Ch, dial 2 to the fourth row. Menu back to the scope. | The scope screen. |
| Menu, Ch, Ch. | Browse is selected, then Tools, then the fourth row again. |
| The same with a generator card and with a field of a view. | The same card and field again. |

## Quick shelf and generator cards

| Step | You should see |
|---|---|
| Tap Menu. | "Quick settings" covers the lower plot; the trace above stays live; the count reads "1 of 10". |
| Turn dial 2 through all cards. | Wave, Frequency, Channel A, Channel B, Trigger, Time/div, Save buffer, Decoder, View, Browse; the bottom line changes with the card. |
| On Time/div turn dial 1. | The value and the trace change at once. |
| Press Run twice. | The header shows HOLD, then RUN. |
| On Wave press Ch. | "Generator" with cards Output, Mode, Wave, Frequency, File. |
| Turn dial 2 and dial 1 on each card. | Dial 2 moves the highlight, dial 1 changes only the highlighted value (Output is switched by Ch). |
| Press Menu twice. | Back to the shelf, then the scope screen, fully redrawn. |

## Hiding a channel and SLOW

| Step | You should see |
|---|---|
| Shelf, Channel A, dial 1 to Hidden, Menu. | A's trace, top cells, trigger line and readings are gone. |
| Switch off and on. | A stays hidden. |
| Shelf, Channel A, dial 1 to DC. | Everything of A is back. |
| Shelf, Time/div: set 1ms. Shelf, Trigger: Slow. | The time base becomes 20ms and the trace rolls slowly. |
| On Time/div turn dial 1 towards faster. | It stops at 20ms. |
| Trigger: Auto. | Time/div returns to 1ms. |

## Generator output (OUT wired to CH A)

| Step | You should see |
|---|---|
| Wire OUT to CH A; set CH A to DC, 1 V/div. Switch off and on. | Shelf shows "Wave: off"; CH A is flat. |
| Wave card: dial 1 to Square; Frequency card: 1kHz. | A square wave between about 0 and 3 V, 1 kHz. |
| Step Wave through Sine, Triangle, Sawtooth, Pulse 25%, Pulse 75%, Noise. | Each shape, within 0 to 3 V. |
| Choose Sweep, turn Frequency. | The square's frequency walks; the card reads "Sweep speed". |
| Generator cards, Output: press Ch. | "Output is off" and a flat trace. |
| Press Ch again. | "Output is on" and the wave is back. |

## AUTO SET and ZERO

| Step | You should see |
|---|---|
| OUT square 1 kHz into CH A; choose a poor V/div and Time/div. Hold Run. | "AUTO..." then "AUTO OK": a few full cycles, not clipped, CH A left on AC. |
| Hold Run and tap Run again while it works. | "AUTO stop"; the old settings are back. |
| Unplug the wire, hold Run. | "AUTO none"; settings unchanged. |
| With a signal source: about 300 mVpp, within +/-3 V DC, into CH A, hold Run. | The signal is found. |
| Hold Menu. | "ZERO OK"; traces and cursors are centred and the shelf does not open. |

## Saving the buffer (OUT into CH A)

| Step | You should see |
|---|---|
| Shelf, Save buffer, Ch. | "Capturing ...", "Saving SGNALnnn.BUF" with a percentage, then "Saved SGNALnnn.BUF"; the card's number goes up. |
| Trigger Normal, no signal, save, then press a key at "Waiting for trigger". | "Failed: stopped, nothing saved". |
| Same, but wait at least 10 s. | "Failed: no trigger, nothing captured". |
| Switch off and on, then open the USB disk on the PC. | The saved `.BUF` file is there. |

## UART decode (OUT into CH A)

| Step | You should see |
|---|---|
| Generator cards, Mode: UART; set Baud 9600 and Repeat gap 100 ms; on Mode press Ch. | "Output is on". |
| Menu back to the scope, hold Ch. | The decode screen, "UART CH A 9600 8N1 LIVE", lines of DS213 arriving. |
| Tap Run; tap Run again. | HOLD: nothing new. Then LIVE again. |
| Turn dial 1, then dial 2. | Scrolls by row, then by page; status says "SCROLL row ...". |
| Turn down to the newest row. | New data is followed again. |
| Hold Pause, twice. | Hex, then text again. |
| Tap Pause once. | Another baud; bad bytes show in red or a hint names the likely rate. Tap round to 9600. |
| Tap Menu. | The history is cleared and fills again. |
| Tap Ch three times; hold Ch. | SPI, I2C, UART; then UART input B. The bottom lines name the next one each time. |
| Hold Run. | "Saved DECOD000.TXT" (or the next number). After leaving the decoder the file is on the USB disk. |
| Hold Menu. | Back to the scope with the old Time/div. |

## Analysis views (OUT into CH A and CH B)

Open with the View card (dial 1 picks, Ch opens). The View field also switches.

| Step | You should see |
|---|---|
| In any view: turn dial 2 and dial 1; press Run twice; press Menu. | Fields move and change; HOLD then LIVE; back where you came from, scope Time/div unchanged. |
| Spectrum, sine 1 kHz. | A peak near 1 kHz with its level. |
| XY, sine into both inputs. | A diagonal line; Ch wipes. |
| Meter, square 1 kHz. | A large reading; Vpp about 3 V, Freq about 1 kHz, Duty about 50 %. |
| Persist, square; then change the frequency and come back. | Traces with a band between lowest and highest; Ch wipes. |
| Trend, Every 1 s; wait; on Log choose Save CSV and press Ch. | The plot grows; "Saved TRENDnnn.CSV". |
| Limits: on Low press Ch, on High press Ch, then turn them apart and together. | PASS or FAIL with counters; the chosen beep sounds. |
| Pulses, square 1 kHz. | High time about 500 us, period about 1 ms, duty about 50 %. |
| Pulses, NEC IR, with a 38 kHz receiver on the input (if you have one). | Address and command of the remote's key. |
| RC time, square into an RC circuit on A (or OUT direct). | A time constant; with a direct wire, "-----" or a very short value with a reason. |

## Zero calibration (inputs open)

| Step | You should see |
|---|---|
| Unplug everything from A, B and OUT. Menu, Browse, Tools, Calibrate zero offsets, Ch. | "GUIDED ZERO-OFFSET CALIBRATION" and the warning. |
| Press Menu. | "Calibration cancelled". |
| Choose it again, press Ch twice. | "Calibrating - please wait", about 15 s, then "Calibration completed" or a partial result. |
| Step V/div on both channels from 10 V down to 50 mV. | Traces stay on their zero line (10 and 20 mV may not). |

## Standby

| Step | You should see |
|---|---|
| Start the generator. Device, Standby: 1 min. Unplug USB, leave the keys alone. | After about a minute the screen goes dark and OUT stops. |
| Press a key. | The screen returns; OUT stays off. |
| Plug in USB and wait over a minute. | No standby. Set Standby back afterwards. |

## Backup, restore, update restart

| Step | You should see |
|---|---|
| Menu, Browse, Device, Back up to USB disk, Ch. | "Backup: writing", "Backup: checking", "Saved BACKUP.BIN. USB reconnects." in about 10 s. |
| Watch the PC. | The disk reconnects by itself and shows `BACKUP.BIN`, 520 KB. |
| Back up again, press Menu at the question; repeat and press Ch. | "REPLACE BACKUP.BIN?"; cancelled, then replaced. |
| Change the backlight, wait 5 s, choose Restore settings, Ch. | "Restored. Restarting", then the scope restarts with the old backlight. |
| Choose Restart for update, Ch. Write nothing. | A USB disk named DFU and the bootloader picture; the scope restarts by itself after about 26 s. |

## Web installer

| Step | You should see |
|---|---|
| Open the [installer page](https://theriseandfallofitall.github.io/DS213-TRAFOIA/) in Edge, then in Chrome on macOS and Linux. Follow its steps, also *Add the AI guide*. | "Installed", and revision 8 starts. `DS213AI.MD` and `DS213PC.ZIP` are on its normal disk. |
| Run `python DS213-TRAFOIA/host/flash_usb.py --backup-only` and compare `flash.bin` with `release/DS213_scope.hex`, or use *Check every byte afterwards* on the page. | No byte differs. The page's own message is not proof. |

## PC link

| Step | You should see |
|---|---|
| Device, PC link: press Ch to set OFF. Run `ds213ctl.py ping` on the PC. | No PONG (an error or time-out); the USB disk still opens. |
| Switch off and on. | PC link is still OFF. |
| Set PC link ON, run `ping` again. | `PONG`. |
