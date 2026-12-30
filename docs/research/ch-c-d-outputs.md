# Can CH C and CH D be outputs?

**Not with firmware alone.** It takes a new FPGA image, and then only weak, slow 3 V signals come out. Nothing here was
tried on a scope. [S] schematic, [D] datasheet, [C] code, [W] web, [I] inferred.

| Channel | From socket to chip [S] |
|---|---|
| C | CN3, clamp D1 and R33 (100k) to ground, **R31 10k in series**, net `Cin`, U13 pin 26 |
| D | CN4, clamp D2 and R34 (100k) to ground, **R32 10k in series**, net `Din`, U14 pin 26 |

- U13 and U14 are AGM AG1KLP FPGAs on 3 V. Neither net reaches the MCU [S]. The firmware can only read C and D
  (`FPGA_SmplRd`); `Fpga.h` has no register that drives them [C].
- The FPGA pins could drive [D], but the present image has the output of pin 26 switched off and nothing routed to it. This
  was read from `STMU_213_018.bin` with [rodinia](https://github.com/mmicko/rodinia), not confirmed by the maker [I].

## What each way takes

| Way | Verdict |
|---|---|
| Firmware only | Not possible. |
| New FPGA image | No DS213 source was found, so the capture design would have to be written again. The app could probably load a trial image into the FPGA's RAM without touching flash, undone by a power cycle [I]. A permanent image goes to `0x08070000` over SWD only. A wrong one could drive pins the ADC also drives [I]. |
| Wires inside the scope | Unused MCU pins PE3-PE6 and PA15 [S], each through 330 ohm to 1 kohm to the socket side of R31/R32. Logic, slow clocks and software UART; PA15 may give a second PWM [I]. Fine soldering on a 100-pin chip. |

With a new image and the 10k in place: about 2.7 V without load, 0.3 mA at most, usable to roughly 50-100 kHz, into CMOS inputs
only [I]. Lower resistors make it faster and weaken the input protection.

## Better

- **OUT:** 3 V through 51 ohm, PWM and clock to 8 MHz, logic, UART or analog, one at a time.
- **Several outputs:** let OUT send UART to a small external microcontroller. No change to the scope.
- **Not "P1-P4":** no such connector exists; PB8-PB11 are power hold, ADC supply and FPGA lines [S].
