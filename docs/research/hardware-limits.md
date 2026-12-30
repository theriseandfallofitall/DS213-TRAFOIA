# DS213 hardware limits for new functions

Which wish-list items ([feature-ideas.md](feature-ideas.md)) are electrically safe, and the limits firmware must keep. Desk study only: nothing here was measured.

Source tags: **[S]** schematic, **[D]** datasheet read directly, **[W]** web listing or search extract only, **[C]** repo code, **[B]** BIOS of one unit, read-only dump, disassembled, **[M]** user manual, **[I]** inference or calculation, **[?]** unknown.

The schematic `docs/DS213 V2.0_SCH.pdf` is **one page**, so locations below are its grid zones (for example A1). Parts marked `#` (R47, R57) are taken as not fitted **[I]**.

## Summary

| Function | Path | Verdict | Limits firmware must keep | Confidence, source |
|---|---|---|---|---|
| Arbitrary frequency, square | PA2 TIM2_CH3, U22, R50, CN5 | SAFE WITH LIMITS | 8 MHz max; high and low time at least 4 timer counts (56 ns) | High S B D; 4 counts is a chosen margin |
| Arbitrary frequency, sine/tri/saw/user | PA4 DAC1, U12, U22, R50, CN5 | SAFE WITH LIMITS | DAC update 1 MS/s max. 20 kHz stated, 50 kHz with 20 points as a marked extension | High D B; 50 kHz quality unmeasured |
| Adjustable duty | Square path | SAFE WITH LIMITS | 1-99 %, and the 4-count rule | High |
| Amplitude, offset | Analog path | SAFE WITH LIMITS | DAC codes 273-3822 (0.2-2.8 V); 0 V to 3 V only, never negative | High D B |
| DC level | Analog path | SAFE WITH LIMITS | As above. A reference, not a supply; off at boot; load 1 kohm or more | High; continuous short unproven |
| Single pulse, counted burst | Either path | SAFE WITH LIMITS | Defined idle level; off at boot | High for hardware, medium for method |
| AM/FM, analog sweep | Analog path | SAFE WITH LIMITS | Same code and 1 MS/s limits | High |
| Captured-trace replay | Analog path | SAFE WITH LIMITS | Clamp to codes 273-3822 | High |
| Servo/ESC pulses | Square path | SAFE WITH LIMITS | Signal only; 500-2500 us; off at boot; confirm before start | High electrical |
| UART / logic pattern | PA2 as USART2_TX or GPIO | SAFE WITH LIMITS | Into inputs only, never a shared or open-drain line; 3 V logic, not RS-232 | High pin, medium register sequence |
| IR 38 kHz, WS2812 | Square path | SAFE WITH LIMITS | External transistor for the LED; power the strip first | High electrical |
| Bode plot | OUT to CH A/B | SAFE WITH LIMITS | Range guard for 0.2 V/div and below; no settings saves during the sweep | High; settling unmeasured |
| I-V / RC tester | OUT, external R, CH A/B | SAFE WITH LIMITS | R 1 kohm or more; discharged, unpowered parts only | High |
| FFT, persistence, averaging, math, XY, meter, decoders, pass/fail | CH A-D, FPGA buffer | SAFE | None electrical | High |
| Frequency / pulse counter | FPGA buffer only | SAFE | No gap-free count is possible; say so on screen | High S |
| Roll mode | FPGA buffer | SAFE | None electrical; a community firmware ships it | High |
| Trend logger | FPGA buffer, U20 flash | SAFE WITH LIMITS | Log in RAM, write only on request | High |
| **P1-P4 as outputs** (PB10, PB11, PB8, PB9) | None: no connector | **DO NOT BUILD** | These pins are power, analog power-down and FPGA lines | High S C B |
| OUT as input, or open-drain bus | CN5 | **DO NOT BUILD** | Nothing outside may drive OUT | High S D |

## Hard limits

1. **OUT is 0-3 V, about 55 ohm, for signals only.** Recommend loads of 1 kohm or more. Square/logic: 320 ohm keeps PA2 inside 8 mA, 100 ohm is the floor. **No 50 ohm termination on square or logic modes.**
2. **Never short OUT in square or logic mode.** The estimate is 25-54 mA against a 25 mA absolute maximum on PA2. The existing square output already has this exposure. Firmware cannot reliably detect it.
3. **Nothing may drive OUT.** PA2 and PA4 are not 5 V tolerant.
4. **OUT must be off at boot.** `GenX.c` does this: see [Boot and sleep](#boot-and-sleep).
5. **DAC codes 273-3822, at most 1 MS/s, DAC channel 1 only.** DAC channel 2 is PA5, which is a CH A range line.
6. **Never select 0.2 V/div or finer unless the input is already known to be within +/-3 V.** Applies to every automatic range change.
7. **Never repurpose PB8-PB11** or write whole GPIO ports. Only PA2 (BSRR bits 2 and 18) may be toggled for output.
8. **Leave TIM1, TIM3, TIM4, TIM5, TIM8 alone.** TIM2, TIM6, TIM7, USART2 and DMA1 channels 2 and 7 belong to the generator.
9. **No automatic function writes flash.** Sweeps must not change saved settings.

## Output stage

All **[S]**, zone A1-A2, unless tagged.

- Analog: U21 PA4 (DAC1, net `Fout`) to U12 SGM721 unity buffer, U22 pin 2 (NC), U22 COM, R50 51 ohm, CN5. U12 runs from 3 V and ground through L9, so it cannot go negative.
- Digital: U21 PA2 (net `Pout`) to U22 pin 5 (NO), U22 COM, R50, CN5. The MCU pin drives the connector with no buffer.
- U22 is an SGM3719 switch on 3 V, selected by PE2 (`SEL`). D9 (CESD5V0D5, 5 V) is the only clamp at CN5.
- VREF+, VDDA and VDD share the 3 V rail. R44 12 k and R45 3 k set it to 3.0 V if U17 uses a 0.6 V reference **[I]**.

What the BIOS does **[B]**:

| Call | Effect |
|---|---|
| `SGNLOUT` | TIM7 triggers DMA2 channel 4, circular 16-bit, into DAC_DHR12R1. TIM2_CH3 is set to 1 kHz, 50 %. DAC channel 1 on, output buffer on, no trigger, code 2048 |
| `SO_ANLG` | PA2 floating input, SEL = 0, DAC on |
| `SO_DGTL` | PA4 floating input, PA2 push-pull 50 MHz, SEL = 1, DAC off |

The two drivers are therefore never on together. `pFout_mV_DAC` is DAC_DHR12R1 itself: it takes a raw code, not millivolts, and acts at once while the DMA is off.

### Numbers

| Item | Value | Basis |
|---|---|---|
| Source resistance | 51 ohm + switch, about 55 ohm. Square adds the PA2 driver | S; 4 ohm switch figure is typical at 5 V **[W]** |
| PA2 current | 8 mA at full logic levels, 20 mA with up to 1.3 V drop, 25 mA absolute maximum | D |
| PA2 into a short | 54 mA with an ideal pin, about 25 mA with the weakest pin the datasheet allows | I |
| U12 output current | 67 mA typical, 52 mA minimum at 25 C, specified at 5 V supply | D; value at 3 V **[?]** |
| Analog into a short at 2.85 V | About 52 mA; R50 dissipates about 0.14 W | I; R50 and L9 ratings **[?]** |
| DAC buffer guaranteed range | 0.2 V to VDDA - 0.2 V, codes 273-3822 at 3.0 V | D, I |
| DAC speed | 1 MS/s for small steps; 3 us typical, 4 us maximum for full-scale settling | D |
| U12 | 11 MHz, 8.5 V/us, stable with 4700 pF | D |
| PA2 injected current, voltage | +/-5 mA; 4.0 V absolute maximum | D |
| PA4 injected current | 0 mA | D |

The built-in waves and user files use codes 205-3890 (0.15-2.85 V), 50 mV past the guaranteed range at each end. That risks slight flattening, not damage. New code should use 273-3822.

**Shorted, analog:** a brief short is probably harmless because R50 limits it. No datasheet here rates it as continuous.

**Driven from outside:** 5 V on OUT is below D9's action. It reaches U22's internal diode to the 3 V rail through 51 ohm, roughly 27 mA **[I]**. Related SGM3718 data warns about exactly this diode **[D]**; the SGM3719 sheet was not obtained. The same applies with the scope off. Higher voltages also overload D9 or R50.

**Risk to the circuit under test:** OUT can back-power an unpowered board through its input diodes. Power the board first, and add 330 ohm in series if unsure.

### Boot and sleep

- **Before the app starts** PA2, PA4 and PE2 are high impedance from MCU reset, so the level on OUT is undefined **[I]**.
- **At every start** `Main.c` calls `SO_ANLG`, then `GenXBoot()` opens OUT. The DAC drives 1.5 V for about 2 us in between **[C, B, I]**. OUT then stays open; the saved waveform is not started **[C]**.
- **In sleep** the app and BIOS turn off the backlight, FPGA clock, ADC and -3 V rail. `GenXTick()` opens OUT within one main-loop pass **[C, B]**.

Rules:

- Add an explicit OUT OFF and make it the start-up state: call `SO_DGTL`, then at once set PA2 to floating input with SEL still 1. OUT is then high impedance (leakage unmeasured). A few microseconds of square drive remain unless PA2 and PE2 are set directly instead.
- Skipping only the boot `SO_DGTL` is not OFF: `SO_ANLG` leaves OUT driven at mid level, 1.5 V.
- Never restore DC, servo, UART, pattern or burst modes as running.
- Use OUT OFF before `pPowerDown(ENABLE)`, `RST` and calibration.
- Show "OUT: 0-3 V, inputs only, do not short" when a new output mode starts.

## Timers, DMA and pins

BIOS column is from the dump, cross-checked with schematic pin labels. The app's own interrupts are SysTick, USB and TIM6 (`GenX.c`) **[C]**.

| Resource | Used by | New use |
|---|---|---|
| TIM1_CH1, PA8 | FPGA clock, 18 MHz | No |
| TIM2_CH3, PA2 | Square output. PWM mode 2 with inverted polarity: pin high while count < CCR | Generator only |
| TIM3_CH1, PA6 | Backlight | No |
| TIM4_CH1, PB6 | Buzzer | No |
| TIM5_CH1/CH2, PA0/PA1 | CH B / CH A offset PWM, 1024 steps | No |
| TIM6 | Generator (`GenX.c`) | Gating, pattern clock (DMA2 channel 3) |
| TIM7 + DMA2 channel 4 | DAC playback | Generator only |
| TIM8_CH4, PC9 | Charge LED | No |
| DMA2 channel 1 | BIOS screen clear (`pClrScrn`) and LCD DMA calls | No |
| DMA1 | Generator (channels 2 and 7) | Channel 1 or 2 with TIM2, channel 7 with USART2_TX |
| USART2 | Generator (`GenX.c`). The `USB_SCI` BIOS device only drives USB pins PA11/PA12 | TX on PA2 |

- Other units may carry another BIOS. **Before touching a register directly, compare the `Hw` pointers** (`pFout_TIM_PSC` = 0x40000028, `pFout_DMA_PSC` = 0x40001428, `pFout_DMA_CNT` = 0x40020448, `pFout_mV_DAC` = 0x40007408) and refuse if they differ.
- UART: turn TIM2 CC3E off, then enable only the transmitter. USART2_RX is PA3, a CH A range line; CTS, RTS and CK are PA0, PA1 and PA4. All must stay disabled.
- TIM5_CH3 is also PA2. Leave it off.
- `SO_ANLG` and `SO_DGTL` undo any direct PA2 or DAC setup, so call them first.

## Per function

### Arbitrary frequency

- Square: 72 MHz / ((PSC+1) x (ARR+1)). Exact values get sparse near the top: 8 MHz is 9 counts and really 44 % duty.
- The timer reaches 36 MHz and the pin is rated 50 MHz into 30 pF, but R50 with D9 (95 pF **[W]**) and a cable already rounds 8 MHz. Going higher is not a clear hazard; it is unproven, so do not offer it.
- Analog: 72 MHz / ((PSC+1) x (ARR+1) x points). At 1 MS/s: 50 points gives 20 kHz, 20 points gives 50 kHz. Full-scale settling limits a 2.6 Vpp sine to roughly 80 kHz **[I]**. The buffer is not the limit.
- Both timers buffer PSC and ARR, so changing them needs no re-init.

### Duty, amplitude, offset, DC

- Duty costs only CCR. 0 % and 100 % are DC on an MCU pin: use the analog path instead.
- Amplitude and offset scale the table; clamp after scaling. Square amplitude is fixed at 3 V, or use the analog path for a small square.
- DC: DMA off, one write to DAC_DHR12R1. DAC error is up to 10 mV plus 0.5 %, U12 adds 4 mV, and the accuracy of the 3 V rail is unknown. Label it approximate.

### Pulses and bursts

- TIM2 one-pulse mode stops at count 0, where the BIOS polarity leaves the pin **high**. Force the inactive level (OC3M forced mode, allowing for CC3P) before and after.
- Counted square pulses: a TIM2 update DMA table on DMA1 channel 2 is cleaner than an interrupt. Keep an interrupt count below about 50 kHz **[I]**.
- Analog bursts: non-circular DMA, buffer ending on the idle code.

### AM/FM and sweep

No new electrical risk. FM: step TIM7 ARR. AM: longer table or half-buffer refill. Refill from the main loop stalls in blocking screens, which repeats old data and is not harmful.

### UART, patterns, IR, servo, WS2812

- PA2 push-pull against a device pulling the line low is the short case. A community DS213 app does tie OUT to a DHT sensor's shared data line, always driven **[W]**. Do not copy it.
- Pattern DMA may write GPIOA BSRR only with bits 2 and 18: the same port holds range, offset, backlight, FPGA clock and USB lines.
- IR LED directly on OUT would draw about 20 mA or more. Use a transistor.
- Servo and motor supplies must be external. Never connect a coil, relay or motor to OUT.
- WS2812 input threshold at 5 V supply may exceed 3 V: a function limit, not a hazard. TIM2 with DMA1 avoids blocking interrupts.

### Bode plot and the input guard

Inputs, zones D1-D4 (CH A) and C1-C4 (CH B) **[S]**:

- 0.5 V/div and up: 1 Mohm / 20 kohm divider into U1A (U2A). Input maximum +/-40 V **[M]**.
- 0.2 V/div and finer (`RANGE_SW` row 0 = 1): S3 (S4) connects the input through only R51 (R52) 1 kohm to U1B (U2B), powered from +/-3 V. Its absolute maximum is 0.3 V past the rails **[D]**. At 40 V that is about 37 mA and 1.3 W in R51 **[I]**.
- So a high voltage with a fine range selected can damage the scope. This is possible today by hand. The manual's +/-40 V does not mention it.
- OUT itself (0-3 V) is safe on every range. An amplifier under test may not be.

Rules for any automatic ranging:

1. Start at 10 V/div. Cross to 0.2 V/div only when the 0.5 V/div reading, DC included, is within +/-3 V.
2. AC coupling hides DC. C1/C2 (1 uF, 100 V) with 1 Mohm take 1 s per time constant. Check on DC first or wait 5 s.
3. Wait at least 200 ms after crossing 0.2/0.5 V/div or changing coupling, then drop one capture. S1-S4 are rated 10 ms at 5 mA LED current, but R5-R8 give only about 1.8 mA **[D, I]**.
4. Return to a coarse range when the sweep ends or fails.

Wear: S1-S4 are solid-state CPC1017N and U3/U4/U7/U8 are CMOS switches. **There are no mechanical relays**, so range cycling has no contact wear.

Grounds: CN1-CN5 and USB share one ground through ferrites. Never clip ground to a live point while USB is connected.

### Counter, roll, FFT, math and display functions

- CH A/B reach the FPGAs through U11, and CH C/D through R31/R32. **No input reaches an MCU timer pin**, so a hardware counter is impossible with the present FPGA image. Count within the 4096-sample buffer; pulses between captures are lost.
- CH C/D: 5 V maximum **[M]**, 10 kohm series, 5 V clamp. No input voltage rating was found in the FPGA datasheet.
- Roll mode, FFT, persistence, averaging, math and XY only process samples.

### I-V and RC tester

OUT through a known resistor of 1 kohm or more: at most 2.8 mA. A charged capacitor or powered part drives current back into OUT. Show a warning and check that CH A reads near 0 V before enabling OUT.

### P1-P4

`docs/FINDINGS.md` used to list P1-P4 on PB10, PB11, PB8, PB9. The schematic, the code and the BIOS disagree:

| Pin | Real function | If driven as an output |
|---|---|---|
| PB8 | `PEN`, power hold | Low switches the scope off |
| PB9 | `nPD`, ADC enable and -3 V converter U19 | Low removes the negative rail from the input amplifiers |
| PB10 | `Clr`, both FPGAs | Breaks acquisition |
| PB11 | `Done0`, driven by FPGA U13 | Two outputs fight |

That pinout probably came from the LA104 **[I]**. PE3-PE6, PA10, PA15, PC4 and PC14 are unconnected, so no spare signal reaches the case.

## Wear

| Part | Rating | Rule |
|---|---|---|
| U20 W25Q64 | 100,000 erase cycles **[W]** | `AutoSave()` rewrites one fixed sector 3 s after any setting changes. A sweep that sets `Menu[]` and dwells over 3 s costs one cycle per point. Write timer registers instead, or suspend `AutoSave()` |
| MCU flash | 10,000 cycles **[D]** | Only the software update and `boot-logo` (five pages, on request) write it |
| Host mailbox | RAM only **[C]** | No limit |
| S1-S4, analog switches | No contacts **[D]** | Settling time only |

## Measure on the bench

Use a second scope and a current-limited setup. None of this has been done.

| # | Unknown | How |
|---|---|---|
| 1 | Are R47 and R57 really unfitted? | Power off, battery out: look, then measure PA2 to PA4 and U22 pin 2 to CN5 |
| 2 | OUT during boot, sleep, reset and OUT OFF | Second scope on OUT, 10 kohm to ground, power cycle |
| 3 | True source resistance and PA2 strength | 1 kohm, then 470 ohm load; compute from the voltage drop. Extrapolate, do not short |
| 4 | DAC span, 3 V rail, clipping at codes 205, 273, 3822, 3890 | Multimeter on DC level output; repeat with 1 kohm |
| 5 | 20 and 50 kHz sine amplitude and shape | Second scope or FFT; compare 100, 50, 20 points |
| 6 | 1-8 MHz square with a probe and with 1 m cable | Second scope with x10 probe |
| 7 | Analog short behaviour | Only if needed: 100, 47, 22 ohm steps at 1 s each, watching the 3 V rail and R50 temperature |
| 8 | Range and coupling settling | 100 Hz sine from OUT, log readings each 10 ms after a change from 0.5 to 0.2 V/div |
| 9 | OUT to CH A/B gain error at 10 Hz-20 kHz, for Bode correction | Direct loop, both channels |
| 10 | R50 and L9 sizes and ratings | Inspect the board |

Do **not** test over-voltage on fine ranges, shorts in square mode or outside drive on OUT.

## Unknowns that remain

- SGM3719 datasheet: exact on-resistance at 3 V, current rating, truth table. The BIOS confirms the select levels in use.
- AG1KLP absolute maximum input voltage.
- Whether other DS213 units have the same BIOS and board population.
- No DS213-specific reports of generator damage or limits were found on the web.

## Sources

- Repo: schematic, user manual, `Sys.c`, `Main.c`, `Menu.c`, `Process.c`, `Control.c`, `DS213HwDriver.h`. The BIOS dump is vendor code and is not published.
- [STM32F103xE datasheet DS5792](https://www.st.com/resource/en/datasheet/stm32f103ve.pdf): tables 7, 8, 30, 45, 47, 48, 63
- [RM0008 reference manual](https://www.st.com/resource/en/reference_manual/rm0008-stm32f101xx-stm32f102xx-stm32f103xx-stm32f105xx-and-stm32f107xx-advanced-armbased-32bit-mcus-stmicroelectronics.pdf): DMA tables 78 and 79
- [SGM721](https://www.sg-micro.com/rect/assets/83c993c7-16e7-4968-a4d8-6014ff9ccc35/SGM721_SGM722_SGM723_SGM724.pdf), [SGM8302](https://www.sg-micro.com/rect/assets/d52364cd-2d5e-4908-8a1b-c0542fe222b4/SGM8301_SGM8302_SGM8304.pdf), [SGM3718, related part](https://www.sg-micro.com/rect/assets/3d47e91a-f3bb-4f8e-9305-8e041848aeda/SGM3718.pdf), [CPC1017N](https://www.lemona.lt/Files/Instrukcijos/TI/En/Pdf/CPC1017N.pdf), [AG1KLP](https://atta.szlcsc.com/upload/public/pdf/source/20171116/C133766_15108221092941123691.pdf)
- Listings only: [SGM3719](https://cn.sg-micro.com/show-product-452.html), [CESD5V0D5](https://www.lcsc.com/product-detail/C77807.html), [W25Q64](https://www.pjrc.com/store/w25q64fv.pdf)
- Community: [LA104 DS213 generator driver](https://github.com/gabonator/LA104/blob/master/system/os_host/source/bios/ds213/dac.cpp), [DS213_ECHO roll mode](https://github.com/xjtuecho/DS213_ECHO)
