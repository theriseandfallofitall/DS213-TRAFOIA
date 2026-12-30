---
name: ds213-control
description: Operate the DS213 oscilloscope over USB - measure voltage and frequency, capture and screenshot waveforms, find a signal, drive its signal generator, decode UART/SPI/I2C, plot frequency response, change its screen, save files, back it up. Use whenever the user asks to look at, measure, probe, decode or generate a signal with the scope, or asks what the scope shows. For building or flashing its firmware use ds213-flash.
---

# Drive the DS213 scope

Use the `scope_*` MCP tools (server `ds213_factory`, in `.mcp.json`). Without them, use the command line, which does
the same: `python DS213-TRAFOIA/host/ds213ctl.py <command>` (`--help` lists all). One program at a time: close the
browser GUI and wait for other commands to end first.

## Safety, before anything else

- **Inputs:** 3 V at most, plus or minus, on 0.2 V/div and finer. Start at 10 V/div on an unknown signal. A x10 probe
  must be set to x10 on the probe and in the scope (`scope_probe_ratio`).
- **All grounds are joined**, and through USB to the PC. Never clip ground to a live point or probe mains.
- **OUT** gives 0-3 V, into inputs only. Never short it, never join it to a line something else drives, never power a
  motor, relay or LED from it. It is off at every start. Switch it off when you finish: `scope_generator(mode="OFF")`.
- **Ask the user first** for: `SERVO` (can move a motor), `scope_probe_zero` (input must really be shorted),
  `scope_calibrate` (inputs open or grounded, takes 15 s), replacing a file or backup, restoring a backup.
- You cannot see the wiring. Ask what is connected where when it matters.

## Measure

1. `scope_ping` checks the link.
2. `scope_status` names the firmware; note the settings you will change.
3. Unknown voltage: first `scope_configure({"CPA": "DC", "RNA": "10V"})` and read Vavg, Vmax and Vmin. Then
   `scope_autoset` finds the signal. It takes a few seconds and picks V/div, time/div and trigger. Otherwise
   `scope_configure({"RNA": "1V", "TIM": "500uS", "CPA": "DC"})`. `scope_list_items` has every name and value.
4. `scope_observe`: both channels' readings, warnings and what is visible. Add `include_waveform=true` only when the
   shape matters.
5. **Check before you report.** `----` means no steady reading, not zero. A clipped trace, less than one cycle on
   screen, a trace under one division high, or a time/div far too slow for the signal gives wrong numbers: change the range or time and read again.
6. `scope_device_screenshot` shows the real screen (about 7 s). `scope_screenshot` is a fast redraw.
7. Put the user's settings back, unless they wanted them changed.

## Generator

`scope_generator(mode, params, text, confirm)`; no mode only reports. The reply is what is really sent: report that.

| Want | Call |
|---|---|
| Square, 25 % duty | `mode="SQR", params={"freq": 12345, "duty": 25}` |
| Sine, 1 Vpp around 1.5 V | `mode="SINE", params={"freq": 440, "amplitude": 1000, "offset": 1500}` |
| Steady voltage | `mode="DC", params={"offset": 1200}` (mV, approximate) |
| Five cycles, again | `mode="BURST", params={"freq": 1000, "count": 5}`, then `mode="FIRE"` |
| Send serial text | `mode="UART", params={"baud": 9600, "gap": 100}, text="Hello\r\n"` |
| Own waveform | copy `WAVE0.TXT`-`WAVE9.TXT` to the scope's disk, `scope_user_wave(n)`, then `mode="USER", params={"freq": 1000}` |

Also `TRI SAW NOISE PULSE SWEEP AM FM TRACE IR SERVO`; the tool's own description lists their parameters.
Make a waveform file with `tools/usb_files/make_usb_files.py`.

## Decode serial data

`scope_decode(protocol="UART", baud="9600", source="A", repeat=5)`. Name the baud rate when you know it. An empty
capture only means the line was quiet then: repeat. Bytes marked as framing errors usually mean the wrong baud rate.
It is refused while the decode screen is open on the scope; `scope_term_buffer` reads that screen's text instead.

## Other jobs

| Job | How |
|---|---|
| Spectrum, XY, meter, trend, pass/fail limits, servo or IR pulses, RC time | `scope_view(...)` opens it on the scope and returns its readings; close it with `none` |
| Let the user work it by hand | `python DS213-TRAFOIA/host/gui.py`, then http://127.0.0.1:8213; your own commands wait until it is closed |
| Gain against frequency | `python DS213-TRAFOIA/host/bode.py`: OUT to the circuit and CH A, circuit output to CH B |
| Main screen, colours, text | `scope_layout`, `scope_theme`, `scope_text_size` |
| Save on the scope's disk | `scope_file_action`; an existing number is refused, take another |
| Full backup to the PC (Windows) | `python DS213-TRAFOIA/host/flash_usb.py --backup-only`, about 12 minutes |
| Install firmware | the `ds213-flash` skill |

**Backups hold the scope's own licence number and vendor code.** They stay in the git-ignored
`recovery/device-backup/`. Never publish, upload, print or commit them, or repeat the licence number.

## When it does not answer

1. Another program is using it, or PC link is off (Menu, Device, PC link).
2. A menu question is open on the scope: ask the user to press Menu. The decode screen: ask them to hold Menu.
3. Windows lists it with an error: unplug and replug USB.
4. `error -71` on Linux: J-Link or SWD leads are still on the pads that USB shares. Remove them.

Every command and limit: `CLAUDE.md` (Control channel), `docs/using-the-scope.md`, `docs/pc-tools.md`, `docs/research/hardware-limits.md`.
