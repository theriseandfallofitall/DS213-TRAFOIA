Generator and feature ideas for the DS213 firmware, best first in each table; effort S is days or less, M about a week or two, L longer (estimates made before any of it was built).
The V2.0 schematic shows one output (Fout, fed by the DAC on PA4 through a unity buffer, or by the timer pin PA2) and no P1-P4 port connectors. Safety limits: [hardware-limits.md](hardware-limits.md).

## Signal generator

| Idea | What it is for | How on this hardware (name the function or peripheral) | Effort S/M/L | Risk or limit |
|---|---|---|---|---|
| Set any frequency, not only the fixed steps | Matching a baud rate, filter corner or sensor clock | Calculate timer values and write `*Hw.pFout_TIM_PSC/ARR` (square) or `*Hw.pFout_DMA_PSC/ARR` (analog), as `SetDgtlFrq` and `SetAnlgFrq` do now | S | Steps get coarse near 8 MHz (72 MHz / n). Put the control in `Settings.c`; resizing `Menu[]` breaks the saved layout |
| Adjustable duty cycle, 1-99% | PWM inputs, LED dimming, motor drivers | `GenDuty` and the CCR calculation in `SetDgtlFrq` already take any value; only the control is missing | S | Resolution is poor at high frequency (9 timer counts at 8 MHz) |
| Amplitude, offset and plain DC level for analog output | Small-signal tests, biasing, a rough voltage source | Scale and shift the table while filling `WfBuf` in `SetAnlgFrq`; DC is a flat buffer | S | About 0-3 V, positive only. Square-path amplitude stays fixed. Drive current and load accuracy unconfirmed |
| Servo and ESC pulse mode | Testing RC servos; LA104 has a servo app, though through an I2C servo driver [1] | Timer path at 50 Hz (PSC 71, ARR 19999), CCR = pulse width in microseconds (500-2500), dial adjusts it | S | 3 V signal. The servo needs its own supply and a shared ground. An ESC can spin a motor |
| UART test transmitter | Send test bytes to a board; loop back to channel A to check the decoder | PA2 (the "Pout" net) is also USART2 TX on this MCU: enable the USART2 clock after `Hw.pDevInit(SO_DGTL)`, stop the timer output, send from a small buffer | M | 3 V logic only, not RS-232. That the BIOS leaves PA2 and the output switch usable this way is unconfirmed |
| Single pulse and N-cycle burst on a key press | One clean edge for trigger tests, step response, counter inputs | Short non-repeating DAC DMA buffer, or drive PA2 as a plain GPIO with a timed delay | M | Which timer the BIOS uses for square output, and how to re-arm the DMA once only, are unconfirmed |
| Sine sweep with start, stop and time | Finding resonances and filter corners | Extend `GenTick` to step `*Hw.pFout_DMA_ARR` instead of walking the 20-entry square table | M | Sine stops at 20 kHz. Step timing follows the main loop, so it stalls in blocking screens |
| Replay a captured trace | Repeat a sensor or control waveform; some FNIRSI units do this [2] | Copy `Track[]` or `CaptureAnalog` bytes into a longer buffer and point `*Hw.pFout_DMA_CMA/CNT` at it. Share the player with the text-file waveform work | M | 1 MS/s and 0-3 V. Larger or negative inputs must be rescaled |
| Infrared remote test (38 kHz carrier, NEC frames) | Checking IR receivers; LA104 records and replays IR [1] | Timer PWM on PA2 at 38 kHz, switched on and off from a timer interrupt | M | Needs an external IR LED, resistor and probably a transistor. A free timer for gating is unconfirmed |
| Addressable LED (WS2812) test pattern | Checking LED strips; LA104 has a tester [1] | Drive PA2 through GPIOA `BSRR` with cycle-counted code, interrupts off for a short chain | M | 3 V may be below what a 5 V strip accepts. Pausing interrupts can upset USB |

## Other features

| Idea | What it is for | How on this hardware (name the function or peripheral) | Effort S/M/L | Risk or limit |
|---|---|---|---|---|
| Frequency response (Bode) plot | Filters and amplifiers: Fout into the circuit, A on input, B on output. DSO Quad has a community app for this [3] | Step `SetAnlgFrq`, read `VMIN`/`VMAX` for A and B, plot B/A. Start as a PC script over the existing control channel, then move on device | S on PC, M on device | 10 Hz-20 kHz sine. Amplitude only at first; phase is harder. Range changes need settling time |
| FFT spectrum view | Noise, ripple frequency, distortion; also in DSO Quad projects [4] | 1024-point fixed-point FFT on `CaptureAnalog` data, working in the 4 KB `gLogic[]` buffer while the decoder is idle | M | 8-bit samples give a high noise floor. No anti-alias filter control, so show the sample rate |
| Persistence, min/max envelope and averaging | Spotting glitches and jitter, or cleaning a noisy repetitive signal; Open DSO-150 has persistence [5] | Keep min and max (or a running sum) per column of `Track[]` and draw them in `DisplayWaveForm` | S | About 1-2 KB RAM for two channels. Glitches between captures are still missed |
| Large-number meter view | Reading voltage and frequency at a glance, like a multimeter | Compute from the 4096-sample buffer instead of the 360-column trace used by `TimeMeasur`; draw with `PrintWideStr` | M | 8-bit, so not multimeter accuracy. Low ranges have the known 10/20 mV offset limit |
| XY mode | Phase and Lissajous checks, transfer curves | Plot `Track[]` channel A against channel B in `Draw.c` | S | 360 points per frame. A and B position and scale must map to the two axes |
| I-V curve and RC time constant tester | Identifying diodes and LEDs, estimating capacitors; some handhelds bundle a component tester [6] | DAC triangle or square through an external resistor; A on the part, B across the resistor, XY view (current = B/R, part voltage = A-B) | M (after XY) | Needs a known resistor. 0-3 V, one polarity only. Unpowered parts only |
| More decoders: servo/PWM readout, NEC IR, 1-Wire, MIDI/LIN | Debugging common hobby buses | Add decoders beside `DecUart`/`DecSpi`/`DecI2c`, using the same `gLogic[]` capture | M each | 4096 samples limit frame length. Bus voltage and wiring still need the right front end |
| Trend logger | Battery discharge, rail drift, slow sensors | Sample `VAVG` or frequency on a timer into a ring buffer, plot it, save as CSV with the `SaveCsv` file code | M | RAM limits length. Repeated FAT writes have caused trouble here before; write only on request. Auto power-off must be held |
| Pass/fail limits with beeper | Bench checks without watching the screen | Compare `MeasT`/`VMAX`/`VMIN` with set limits after each frame; call `Beep_mS` | S | Only sees captured frames, so short faults can slip through |
| Fix the dial that sometimes steps backwards | Everyday handling; known bug in `docs/FINDINGS.md` | Log raw encoder states, then write a per-dial state machine in `SysInt` | M | Two blind fixes already failed; needs measurements from the device |

## Sources

No DS213-specific feature requests turned up in the searches, so demand above is taken from comparable devices. Rows without a number are from the code and hardware, not the web.

1. LA104 apps: https://github.com/gabonator/LA104
2. Elektor review, FNIRSI DPOX180H: https://elektormagazine.com/review/fnirsi-dpox180h-2-in-1-digital-phosphor-oscilloscope-review
3. DSO Quad frequency response application: https://forum.seeedstudio.com/t/dso-quad-frequency-response-application/15551
4. DSO Quad wiki: https://wiki.seeedstudio.com/DSO_Quad/
5. Open DSO-150 firmware: https://github.com/Jason2866/Open-DSO-150
6. Elektor shop, FNIRSI DSO-TC3: https://www.elektor.com/fnirsi-dso-tc3-3-in-1-oscilloscope-component-tester-signal-generator
