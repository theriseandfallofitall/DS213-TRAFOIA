# DS213 reliability review · 27 December 2026

Reviewed origin/main at dfc23ad04e67c1d3d61b6640a8b0cc81b39bc8a0. Local main at 3bb3956 matches history/main. The two trees have identical DS213-TRAFOIA product sources. The public release changes recovery, configuration, tooling and documentation. All paths under Program and host below are relative to DS213-TRAFOIA.

## Historical results and current release status

The findings below begin with the original remote firmware review. Rev1 and Rev2
results are historical live runs. Rev3 now has limited live results recorded below;
external-signal decode, storage, and publication claims remain out of scope.

### Original firmware review

The follow-up covered the application, firmware build, GUI, transport, recovery tools
and MCP integration. The original Windows build produced a 58,952-byte application;
its release HEX had SHA-256
`777dec51298aa3f15c899433f6a2928885a3502bc8a9f5453da1dd3f649f5068`.
Intel HEX validation, vector/address checks, binary comparison and offline developer
checks passed. The original data-volume warning, calibration skip, and other untested
items remain historical observations, not Rev3 results.

### Rev1 historical live run

With explicit permission to use the DS213, both application uploads returned A.RDY
on DFU_V3_73C0. The first live run found and fixed the SWEEP timer-driver bug.
The corrected Rev1 image passed 82/82 live checks with OUT connected to A. Square
waves measured 10.0 and 20.0 kHz at 50% duty; the 20 kHz sine measured 2.56 Vpp.
The test restored the original controls.

| Windows round trip | Rev1 median, 20 calls | Rev2 median, 40 calls | Rev2 p95, 40 calls | Rev2 maximum, 40 calls |
|---|---:|---:|---:|---:|
| Ping | 26.9 ms | 29.5 ms | 30.6 ms | 39.4 ms |
| Capture | 28.0 ms | 30.0 ms | 30.9 ms | 31.1 ms |
| Measure | 36.0 ms | 30.9 ms | 51.8 ms | 62.7 ms |

The Rev2 USB write median was 12.7 ms and the read median was 6.4 ms.

An earlier 20-call run on the corrected image had a measurement median of 164.6 ms
and a maximum of 354.5 ms. The cause remains unconfirmed. USB reads can now run
during LCD redraw. The main LLM improvement comes from fewer requests per operation.
A real MCP client discovered 30 tools and completed status in 225 ms and observation
in 265 ms in one session.
Out-of-range voltage readings now produce a warning and null numeric value.
The live GUI backend reconnected after a simulated handle drop and recorded a frame.
LCD readback verified menu rendering and both text sizes.

Windows reports a warning on the original data volume. A local backup contains
readable logical sectors 0–2045 and the original settings. No filesystem repair
was attempted. Calibration requires disconnected inputs and was skipped. Physical
key navigation, protocol decoding with known bus traffic, near-full storage, Linux
hardware I/O and independent validation of the bootloader remain untested.

### Rev2 historical live run

The final DS213 Rev2 image was 63,448 bytes with SHA-256
`65ecacb6a34feb899afdbe6904f04938e8e03145f54acd44fa44d62d70e4d762`.
That historical live run passed 83/83 checks, including decoder self-test mask `DTEST 7`.
The data volume was healthy under `chkdsk` after verified metadata repair. Two full
logical reads were identical and deduplicated to one backup file; an earlier partial
image was retained separately. Settings were verified and six reserved clusters
were accounted for. These results supersede the earlier image size/checksum and
82/82 count above, which remain as historical measurements from the review run.

The Nano fixture sketch was verified at 2,700 bytes and its `NANO_FIXTURE 1`
serial handshake was verified. This records fixture identity only; it does not
claim an external-signal decode result or a calibration result.

On this unit, both probes were shorted and swapped between inputs for a range check.
Channel A saturated at 200 px on 10mV and averaged approximately +174 px on 20mV; the other eight A
ranges and all ten B ranges stayed near centre. This is an observation of this
instrument, not a limit attributed to all DS213 devices, and it is not a calibration
result. Probe zero was rejected on Rev2 because of measured noise.

### Rev3 release artifact and live status

The uploaded Rev3 release image is 66,852 bytes with SHA-256
`f1a7c6e7ec3466f2da498f61a26904894944d16dbbd04cfecb21f4829ccf22c4`.
The upload returned bootloader `A.RDY`. Live checks reported `VER 3` and `DTEST 7`.
Eight normal/large-text and C/D-visibility combinations were confirmed through LCD
GRAM readback. NAV Select/Back/Plus/Minus passed; physical K3 produced mask 64 and
the Channels page was visible. Subjective flicker confirmation remains pending.
Physical K3 was subsequently confirmed to open Channels, and scrolling caused no
visible flashes. One SROW screenshot request timed out during physical menu use;
the cause is unconfirmed.

With shorted, swapped probes, `CAL PARTIAL 3 0` completed in 10.98 s. Channel A
saturated at 200 px on 10 mV and measured 173.2 px on 20 mV (centre is 100 px).
Probe zero rejected A twice with `NOISE` at range index 2. Channel B passed all
ranges with maximum reported noise 34 ADC counts; compensation was OFF during the
test. These are observations of this instrument, not universal hardware limits.

Forty-call latency samples (median/p95/max, milliseconds) were: ping
28.9/29.5/102.2, capture-all 29.4/29.9/30.3, and measure 29.2/30.0/30.2.
The first MCP status call failed after 1,652 ms for an unknown reason; after the
retry patch, real status/observe calls completed in 228/262 ms with no retries.
The earlier subsequent
calls succeeded (status 226 ms, observe 220 ms, probe status 184 ms, probe noise
195 ms), and 20/20 repeated status calls succeeded.

The Rev3 generator/self-test run with OUT routed to A passed 83/83 checks. SQR
measured 10.0 kHz at 50% and 19.7 kHz at 48%; SINE at 20 kHz measured 1.48 Vpp.
The original frame/menu state was restored and verified. These are internal
generator results. The separate hardware-free UART burst regression is documented
under Rev4 below, not attributed to this live Rev3 run.

The Nano fixture's D2-to-A wiring was verified as common ground only. A known DS213
source was captured at 9,600 baud; in a repeated burst test, 8/10 captures contained
the full sequence, with some garbage prefixes. SPI and I²C remain untested.

### Rev4 UART correction

The Rev4 release artifact is 67,188 bytes with SHA-256
`9ef07c0c846d3e2a06c867e31b87c7df03b67b6c5cf24e7f06e7d9f1cb96b5af`.
Rev4 booted with `A.RDY`; runtime reported `VER DS213-TRAFOIA 4` and `DTEST 7`.
In 20/20 single-attempt live UART runs at 9,600 baud, D2-to-A plus common ground
produced complete `DS213` sequences, sometimes including the start of the next
repeat; there was no leading garbage, and the fixture was disarmed afterward.
The decoder deliberately discards an ambiguous short-idle prefix when a later
confirmed burst follows ten high bits, so preceding partial bytes may be skipped.
Separately, the hardware-free UART regression passed all 8,650 fractional offsets for the
31.25-sample burst and all 8 offsets for the compact stream, with no missing
payloads or leading garbage. SPI and I²C remain untested.

Rev4 live OUT→A testing passed 83/83 checks: 10.0 and 20.0 kHz square waves were
observed, commands averaged 33 ms, and the frame menu was restored. Forty-call
latency samples (median/p95/max, milliseconds) were ping 29.7/50.9/51.5,
capture-all 30.1/31.3/41.2, and measure 40.3/72.9/75.0. MCP status/observe took
234/259 ms with no retries. Fifteen transport/GUI/MCP pytest tests passed.

## Findings on the remote revision

1. **File writes can collide with settings and the USB mailbox.** Program/PUBLIC/FAT12.c lines 78–128 and 213–230, FAT12.h lines 28–36, File.c lines 59–85, Program/APP/Control.c lines 112–143. With the documented geometry, a file cluster maps to LBA cluster + 5. Clusters 2037, 2039 and 2040 therefore map to settings, response and command sectors 2042, 2044 and 2045. SeekBlank scans up to 4094, can cross the first FAT, does not skip those clusters and returns OK on exhaustion. ProgFileSec writes before validating the chain. Actual collisions depend on the disk's allocation map. Protect these blocks in both the filesystem and device allocation logic, validate each destination before writing, and fail closed on full media. Test near-full synthetic FAT images and verify sentinel data in all reserved sectors survives every save.

2. **Host generator settings can read beyond both timer tables.** Program/APP/Menu.c lines 59–63 and 180, Main.c lines 237–243, Control.c lines 258–269, Sys.c lines 459–464 and 500–534. Analog tables have 11 entries. The host accepts frequency indices through 19 and bypasses the front-panel limit. Changing from a high digital frequency to analog also carries over the invalid index. This can program arbitrary timer values and recur after loading settings. Normalize the pair centrally before applying or saving, report the effective value, and test all waveform/frequency combinations plus boot restoration.

3. **A stalled FPGA can freeze the entire scope.** Program/APP/Sys.c lines 253–381 waits indefinitely for SPI flags. The outer poll limits in Program/PUBLIC/File.c lines 259 and 343 cannot interrupt a stuck inner transfer. Main.c lines 141–145 services USB commands, settings and display on one loop. Add a hardware timer deadline inside the SPI primitives, release chip select and propagate an error. Check recovery with simulated RXNE/TXE stalls.

4. **Calibration can divide by zero or disappear after power-off.** Program/APP/Calibrat.c lines 79–105 divides by each channel's summed ADC readings without checking for zero. Control.c lines 372–387 and 769–795 acknowledges calibration and offset changes, but the autosave calculation omits Diff, Gain and Slope even though File.c saves them. After the initial save, a coefficient-only update can stay in RAM indefinitely. Reject invalid readings, restore prior coefficients on failure, report the result and track actual coefficient changes. Test zero readings and calibration-only changes after the debounce period.

## Connection failures and latency

5. **Silent device can hold the GUI lock for 25.5 seconds on one menu read.** host/gui.py lines 35–36 and 148–225, host/ds213ctl.py lines 270–316. Simulated timeouts produced 17 GET attempts and left the connection marked live. Each allows 1.5 seconds. The first failed batch capture plus two individual captures adds up to 6 seconds for a separate trace request. One transient failure disables batching until reconnection. These are configured budgets. Blocking open, write, fsync and read calls can exceed them. Use one request deadline, stop on transport failure, distinguish unsupported commands from timeouts and periodically retry batching. TimeoutError is an OSError subclass, so the current outer exception ordering also misclassifies uncaught timeouts.

6. **Failed writes look successful.** host/gui.py lines 227–236, 261–267 and 709–727 returned requested settings, position and trigger with no device. The cached ground changed too. host/ds213ctl.py lines 486–495 reported RST sent even for a simulated permission failure. Return explicit failure or uncertain completion, update cached values only on acknowledgement, and keep the reboot grace period inside the original lock. Currently gui.py lines 368–381 releases that lock before installing the grace period, allowing a queued reader onto a stale disk.

7. **The host can write to an unverified disk.** host/ds213ctl.py lines 144–184 and 215–224, host/gui.py lines 119–135, Program/APP/Control.c lines 116–128. A small disk matching a broad vendor or model substring can pass and the GUI chooses the first candidate that opens. The firmware routes writes to ordinary flash when PC link is disabled. Require a verified device identity, exact geometry and a read-only mailbox signature before sending commands. Reject ambiguity and revalidate after re-enumeration. Test with disk doubles only.

8. **Replies can be stale or incomplete.** host/ds213ctl.py lines 215–243, 270–294 and 342–349. Short writes and direct reads are ignored, the latter leaving old bytes in the reused buffer. Cache-flush errors are suppressed. CAPA accepts fewer than four tracks. Require exact sector transfers, fail on unavailable freshness guarantees and validate 1,440 payload bytes. The GUI and MCP locks are process-local. A second client can consume or overwrite replies, especially repeated commands with matching verbs. Serialize across processes or use a single broker with request IDs.

9. **Excess polling and UI delay.** host/ds213ctl.py lines 276–292 resends even long-running CAL and AUTO every 250 ms. Control.c lines 121–127 and 748 discards commands while busy. Lines 142–153 copy the previous binary payload even on subsequent text replies. Use explicit busy status and avoid retrying accepted operations. In host/gui.py lines 853, 1225–1242 and 1347 the fastest 150 ms pause starts after a frame finishes. Even with zero I/O that limits updates to 6.7 Hz. A hypothetical 100 ms trace fetch yields 4 Hz before measurements. Schedule from the prior frame start and share acquisitions with the recorder.

10. **USB capacity reports disagree.** Program/MSD/USB_scsi.c lines 46–53, 62–70 and 204. Format capacity uses sector size as block count. READ CAPACITY advertises the last LBA, but the transfer check rejects the final two single-block addresses. This can cause end-of-disk probes to fail. Use one authoritative geometry, check transfer lengths against remaining blocks, and preserve mailbox compatibility during migration.

## Measurement and recording

11. **CSV voltage can be ten times too low.** host/gui.py lines 534–561 and 597–612 omits CPA/CPB attenuation. A synthetic AC10 frame at 1 V/div with a sample 25 pixels above ground exported 1 V where the probe reading is 10 V. Ground starts at an assumed 100 pixels and can also become stale after front-panel changes, ZERO or AUTO. Missing range/time metadata becomes zero. Capture scale, position and timebase with the same frame, mark unknown values unavailable and test both probe settings with shifted baselines.

12. **Recording can mix sessions and exhaust memory.** host/gui.py lines 524–585 and 602–614. Stop only clears a shared flag. A restart before the previous read returns lets the previous worker append to the new session. Manual recording keeps every frame, then CSV generation builds a row list and joined copy. Give each run a cancellation token, reject late frames, stream output and bound retained history. Test stop/start during a blocked read.

13. **AUTO reports success even on failure.** Program/APP/Control.c lines 440–442 and 676–721 always replies OK AUTO. The cancel and no-signal paths leave RUN, SYN and TRG changed. The 12-second host timeout in host/ds213ctl.py line 472 also matches the firmware search cutoff before its status delay. Preserve all modified settings on failure, return a specific outcome and allow time for the final reply.

## Integration and recovery

14. **MCP startup and disconnect handling fail.** The public .mcp.json has a shell command after the JSON object. Python's JSON validator reports extra data at line 9. host/ds213ctl.py lines 164–181 raises SystemExit on missing media. host/mcp_factory.py lines 69–76 and 105–111 catches Exception at the tool boundary, which misses SystemExit. Restore valid JSON and use a typed connection exception. Test startup without hardware and retry after a simulated reconnect.

15. **Recovery selection is ambiguous.** recovery/factory_ds213/flash_factory.py lines 211–243 selects the first BIN and HEX matching the extension and redetects any DFU drive between stages. recovery/dfu_write_windows.py lines 155–182 reads the declared root entry count but scans a fixed window. Reject duplicate candidates, validate payloads and target identity before each stage, and bound directory scans by the actual root size. Use temporary files and mock volumes for regressions.

## Initial static review environment, before installation and live testing

- Verified the remote HEAD and the SHA-256 of release/DS213_scope.hex against release/SHA256SUMS.txt. The checksum verifies the packaged file only.
- On Windows, the normal developer check stopped on the Linux-only fcntl import. With a temporary import stub that fails on ioctl, layout, 27 wire assertions, 11 screenshot-tool assertions and 2 mocked recovery tests passed. No repository source was patched for these checks.
- Used Python doubles for the timeout, offline write, reboot, missing-device exception and CSV checks. Timing figures are derived from the code. No live latency samples were collected.
- Windows detected MiniWare 8MB_Disk on E: over USB (0483:5720), online and healthy, with 2,048 logical sectors of 4,096 bytes each. Enumeration alone does not confirm the installed firmware or mailbox health. The public AGENTS.md prohibits agent operation of live hardware. No live commands, flash, or device self-test were run. The ARM compiler and a WSL distribution were unavailable, so the firmware findings are static. The review covered application, USB, host, integration and recovery paths. Vendor libraries, binary images and the bootloader were not independently audited.


## Revision 7 audit follow-up

The following results were reported from live testing on the real DS213 running
firmware revision 7, with successive host revisions. They supplement the original
static findings above; they do not imply that every original finding or hardware
mode has been independently revalidated.

- The live self-test completed **83 checks**. Ten consecutive channel-A scaling
  runs selected **0.5 V/div**, taking **2.3–2.5 seconds** each with a 20 kHz
  triangle input. The finer 0.2 V/div setting had exhibited gain collapse; the
  reported starting trace occupied about 5% of the screen, versus about 69% at
  0.5 V/div. The unplugged channel B retained its settings.
- Browser checks completed **46 checks plus 10 additional checks** across host
  revisions against firmware 7. Square/sine AUTO runs produced **68–78% physical
  screen fill**. The checks included real controls and response/readback evidence,
  rather than treating a synthetic screenshot as acquisition evidence.
- Numbered file tools used **977**: waveform save, duplicate refusal, waveform
  load, buffer save and CSV save. Copies obtained from the FAT filesystem were
  verified. These results concern those files, not full-media or arbitrary
  filesystem-fault coverage.
- MCP listed **42 tools** and completed **16 live calls**. Separately, **27
  offline pytest checks** completed; offline coverage does not establish physical
  acquisition accuracy.

Only a physical **×1 probe** was used. Software ×1/×10/×100 ratio selection and
scaled reporting were exercised, but physical ×10 and ×100 probe accuracy and
input protection were not verified. In this browser run, calibration, probe zero,
probe reset and reboot were tested by **cancelling their confirmation dialogs**;
those operations were not executed by these checks. External SPI and I²C decoding
remain unverified. Internal decoder vectors do not resolve that limitation.
