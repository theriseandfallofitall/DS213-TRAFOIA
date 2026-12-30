# DS213 display options

[Compare all five screens at 2×](overview.png). Each shows the same 2.4 ms capture. A is a 1 kHz sine at 1.60 V peak-to-peak. B is a 2 kHz pulse at 800 mV peak-to-peak and 40% duty. C and D are off. Each plot spans 12 time divisions and eight voltage divisions.

| Option | Best for | Firmware changes | Effort | Extra RAM estimate |
| --- | --- | --- | --- | --- |
| [1 · Sunlight](option-1.png) | Following bright white and yellow traces in strong ambient light | Change constants in Draw.c `Palette[]` only. Keep the stock header, overview strip, tags and meter cells. | S | 0 B |
| [2 · Blue and amber](option-2.png) | Telling A and B apart with red–green colour-vision deficiency. Lettered tags also identify each baseline. | Change `Palette[]` only. A uses sky blue, B amber, acquisition state mint and timebase lavender. | S | 0 B |
| [3 · Bench meter](option-3.png) | Reading peak-to-peak voltage from across the bench | Split `UpdtMainMenu` into setup and meter views. Repeat each `PrintStr` glyph pixel 3× in both axes for the readings. Map samples and tags to a shorter plot in `DisplayWaveForm` and `DrawTags`. Show `Litimg` in setup. | M | Under 64 B for view state and a reused value string |
| [4 · Full sweep](option-4.png) | Inspecting waveform shape across a 400 × 226 plot | In `DisplayWaveForm`, map columns onto the existing capture and scale grid and cursor positions with it. Use `UpdtMainMenu` for the single status row. Draw `Litimg` and `DrawTags` in setup. | L | About 128 B including growth of the two 210-word column buffers to 226 words |
| [5 · Channel ledger](option-5.png) | Comparing voltage and frequency while watching both waveforms | Narrow `DisplayWaveForm` to 262 columns. Preserve each column’s sample minimum and maximum when compressing a capture. In `UpdtMainMenu`, format each visible source’s readings into a fixed right rail. Use `DrawTags` and `Litimg` in setup. | L | Under 128 B including two 220-word column buffers replacing the 210-word pair |

The themes use the stock small-font mode with both bottom voltage and frequency meter pairs assigned to A and B. Their palette cost assumes one compiled-in theme. Any general fix for stock meter cells that still reference a newly hidden source is separate from theme selection.

For the three new layouts, a Menu tap opens the stock settings screen and a second tap returns. Keep the existing setup navigation, dials and long presses. Filter traces, tags, trigger annotations and meter cells by source visibility on each redraw. Clear vacated cells. The ledger packs visible channels in order and uses compact single-size rows for three or four sources, with timing readings for digital inputs. Bench meter pages through visible pairs with the channel key. Draw glyphs directly to LCD windows and reuse the waveform column buffers. RAM figures are design estimates.

**Recommendation: Channel ledger.** A voltage reading and a frequency stay next to their channel name. The square wave’s short high interval is still easy to see, and checking it against the sine takes no menu changes.
