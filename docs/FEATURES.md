# Features

Everything this firmware adds to the Miniware DS213, one picture at a time. The details are in
[using-the-scope.md](using-the-scope.md) and [pc-tools.md](pc-tools.md).

Most pictures are drawn on a PC by the firmware's own code with made-up signals; the others come from a real scope.

## On the scope

### Four main screens, three colour themes

Choose them under Menu, Browse, Device. [More](using-the-scope.md#choose-your-main-screen)

<table><tr>
<td width="25%" valign="top"><img src="screenshots/classic.png" width="100%" alt="Classic"><br>Classic</td>
<td width="25%" valign="top"><img src="screenshots/bench-meter.png" width="100%" alt="Bench meter"><br>Bench meter</td>
<td width="25%" valign="top"><img src="screenshots/full-sweep.png" width="100%" alt="Full sweep"><br>Full sweep</td>
<td width="25%" valign="top"><img src="screenshots/channel-ledger.png" width="100%" alt="Channel ledger"><br>Channel ledger</td>
</tr></table>

<table><tr>
<td width="33%" valign="top"><img src="screenshots/theme-sunlight.png" width="100%" alt="Sunlight colours"><br>Sunlight colours</td>
<td width="33%" valign="top"><img src="screenshots/theme-blue-amber.png" width="100%" alt="Blue and amber colours"><br>Blue and amber colours</td>
<td width="33%" valign="top"><img src="screenshots/settings-large.png" width="100%" alt="Large text"><br>Large text</td>
</tr></table>

### Quick settings and menus

Tap Menu (K2). Dial 2 picks a card, dial 1 changes it, and the trace keeps running.
[More](using-the-scope.md#menus-and-settings)

<table><tr>
<td width="33%" valign="top"><img src="screenshots/shelf.png" width="100%" alt="Quick settings"><br>Quick settings</td>
<td width="33%" valign="top"><img src="screenshots/shelf-probe.png" width="100%" alt="×1, ×10 and ×100 probes: all readings follow"><br>×1, ×10 and ×100 probes: all readings follow</td>
<td width="33%" valign="top"><img src="screenshots/page-tools.png" width="100%" alt="Tools: auto set, calibration, files"><br>Tools: auto set, calibration, files</td>
</tr></table>

### Auto set and trigger

Hold Run (K1): it finds the signal and sets volts, time, position and trigger. Tap Pause (K4) to set the trigger level, and
tap it again to go back. [More](using-the-scope.md#auto-set)

<table><tr>
<td width="50%" valign="top"><img src="screenshots/trigger.png" width="100%" alt="Trigger level in one tap"><br>Trigger level in one tap</td>
<td width="50%" valign="top"><img src="screenshots/page-probe.png" width="100%" alt="Probe zero: removes the offset of a shorted probe"><br>Probe zero: removes the offset of a shorted probe</td>
</tr></table>

### Serial decoder

Hold Ch (K3). UART, SPI and I²C appear while they arrive, with scroll-back. Hold Run to save them to the USB disk.
[More](using-the-scope.md#serial-decoder)

<table><tr>
<td width="50%" valign="top"><img src="screenshots/decoder.png" width="100%" alt="UART as text"><br>UART as text</td>
<td width="50%" valign="top"><img src="screenshots/decoder-hex.png" width="100%" alt="The same screen in hex"><br>The same screen in hex</td>
</tr></table>

<table><tr>
<td width="50%" valign="top"><img src="screenshots/decoder-spi.png" width="100%" alt="SPI: a flash chip gives its identity"><br>SPI: a flash chip gives its identity</td>
<td width="50%" valign="top"><img src="screenshots/decoder-i2c.png" width="100%" alt="I²C: addresses yellow, unanswered bytes red"><br>I²C: addresses yellow, unanswered bytes red</td>
</tr></table>

### Signal generator

Sine, triangle, saw, noise, DC, and square waves from 1 Hz to 8 MHz with any duty, plus the modes below, servo and single
pulses. OUT is 0-3 V, for inputs only, and off at every start.
[More](using-the-scope.md#generator-off-at-start-and-extra-modes)

<table><tr>
<td width="25%" valign="top"><img src="screenshots/generator.png" width="100%" alt="Output, mode and frequency"><br>Output, mode and frequency</td>
<td width="25%" valign="top"><img src="screenshots/generator-burst.png" width="100%" alt="Bursts"><br>Bursts</td>
<td width="25%" valign="top"><img src="screenshots/generator-sweep.png" width="100%" alt="Sweeps"><br>Sweeps</td>
<td width="25%" valign="top"><img src="screenshots/generator-am.png" width="100%" alt="AM"><br>AM</td>
</tr></table>

<table><tr>
<td width="25%" valign="top"><img src="screenshots/generator-fm.png" width="100%" alt="FM"><br>FM</td>
<td width="25%" valign="top"><img src="screenshots/generator-uart.png" width="100%" alt="Serial text"><br>Serial text</td>
<td width="25%" valign="top"><img src="screenshots/generator-infrared.png" width="100%" alt="Infrared remote codes"><br>Infrared remote codes</td>
<td width="25%" valign="top"><img src="screenshots/generator-waveform.png" width="100%" alt="Your own waveform from a text file"><br>Your own waveform from a text file</td>
</tr></table>

### Analysis views

From the View card. The scope works them out itself. [More](using-the-scope.md#analysis-views)

<table><tr>
<td width="33%" valign="top"><img src="screenshots/spectrum.png" width="100%" alt="Spectrum"><br>Spectrum</td>
<td width="33%" valign="top"><img src="screenshots/view-xy.png" width="100%" alt="XY"><br>XY</td>
<td width="33%" valign="top"><img src="screenshots/view-meter.png" width="100%" alt="Meter"><br>Meter</td>
</tr></table>

<table><tr>
<td width="33%" valign="top"><img src="screenshots/view-persist.png" width="100%" alt="Persistence and averaging"><br>Persistence and averaging</td>
<td width="33%" valign="top"><img src="screenshots/view-trend.png" width="100%" alt="Trend over minutes or hours"><br>Trend over minutes or hours</td>
<td width="33%" valign="top"><img src="screenshots/view-limits.png" width="100%" alt="Pass or fail limits"><br>Pass or fail limits</td>
</tr></table>

<table><tr>
<td width="33%" valign="top"><img src="screenshots/view-pulses.png" width="100%" alt="Pulse and servo timing"><br>Pulse and servo timing</td>
<td width="33%" valign="top"><img src="screenshots/view-infrared.png" width="100%" alt="Infrared codes"><br>Infrared codes</td>
<td width="33%" valign="top"><img src="screenshots/view-rc.png" width="100%" alt="RC time and capacitance"><br>RC time and capacitance</td>
</tr></table>

### Backup and start-up picture

Back up the whole chip to the USB disk and restore the settings from the Device page
([more](INSTALL.md#backup-on-the-scope-itself)). Show [your own picture](using-the-scope.md#your-own-start-up-picture) at start.

<table><tr>
<td width="50%" valign="top"><img src="screenshots/page-backup.png" width="100%" alt="Backup on the Device page"><br>Backup on the Device page</td>
<td width="50%" valign="top"><img src="screenshots/start-up.png" width="100%" alt="The supplied start-up picture"><br>The supplied start-up picture</td>
</tr></table>

Also: settings are kept by themselves, saving shows its progress, calibration needs no licence, and channels can be hidden.
[All improvements](using-the-scope.md#other-improvements-over-the-factory-firmware)

## From a computer

The scope keeps working on its own screen while a computer uses it over USB.

<table><tr>
<td width="50%" valign="top"><img src="screenshots/public-gui.png" width="100%" alt="Browser scope: see it, set it, record it"><br><a href="pc-tools.md#browser-scope-guipy">Browser scope</a>: see it, set it, record it</td>
<td width="50%" valign="top"><img src="screenshots/bode.png" width="100%" alt="Frequency response of a filter (simulated here; not yet tried on a real circuit)"><br><a href="pc-tools.md#frequency-response-bodepy">Frequency response</a> of a filter (simulated here; not yet tried on a real circuit)</td>
</tr></table>

<table><tr>
<td width="25%" valign="top"><img src="screenshots/gui-generator.png" width="100%" alt="The generator panel"><br>Generator: every mode, and off</td>
<td width="25%" valign="top"><img src="screenshots/gui-views.png" width="100%" alt="The analysis views panel"><br>Analysis views and their results</td>
<td width="25%" valign="top"><img src="screenshots/gui-response.png" width="100%" alt="The frequency response panel, simulated"><br>Frequency response (simulated)</td>
<td width="25%" valign="top"><img src="screenshots/gui-backup.png" width="100%" alt="The backup panel"><br>Backup and restore</td>
</tr></table>

<table><tr>
<td width="50%" valign="top"><img src="screenshots/waveform_plot.png" width="100%" alt="Plot a recording"><br><a href="pc-tools.md#plot-a-recording-plot_csvpy">Plot a recording</a></td>
<td width="50%" valign="top"><img src="screenshots/lcd.png" width="100%" alt="Command line: every setting, readings and true screenshots"><br><a href="pc-tools.md#command-line-and-the-control-channel">Command line</a>: every setting, readings and true screenshots</td>
</tr></table>

An AI assistant can use it too, with [a guide on the scope's own disk](pc-tools.md#the-ai-guide-on-the-scopes-disk) and [47 MCP tools](pc-tools.md#using-the-scope-from-an-llm). Installing, updating and going back
to the factory firmware work [from a web page](https://theriseandfallofitall.github.io/DS213-TRAFOIA/).
