# Code map

One row per support script in this repo.

| Path | What it does |
|---|---|
| `tools/checks/dev_checks.py` | Run the repo layout check and device-free host tests in one command. |
| `tools/checks/test_factory_payloads.py` | Mocked, device-free checks that missing recovery payloads stop before device access. |
| `tools/checks/host_build.py` | Shared helper: compile firmware sources as a PC library for the tests below. |
| `tools/checks/test_serial_view.py` | Run the firmware's UART slicer and decode history (`SerialView.c`) on the PC: rates, phases, bursts, wrong baud, scroll-back. |
| `tools/checks/test_user_files.py` | Run the firmware's `WAVEn.TXT` and `LOGO.BMP` readers (`UserFiles.c`) on the PC, including damaged files. |
| `tools/checks/test_shelf.py` | Run the quick shelf and settings pages (`Shelf.c`, `Settings.c`) with the real plot and header code on a simulated LCD: card values, scrolling, live trace, repaint, closing, remote guards. |
| `tools/checks/render_shelf.py` | Draw the shelf, generator and settings pages to PNG with the firmware's own code, in normal and large text. Needs Pillow. |
| `tools/checks/shelf_host.c`, `tools/checks/shelf_host.h` | The simulated LCD and stand-in hardware (LCD, capture chip, USB disk) for the shelf and view tests. |
| `tools/checks/gen_stub.h` | Generator stand-in for the shelf and layout tests. |
| `tools/checks/test_views.py` | Run the analysis views (`Views.c`) with the real capture, drawing and key code: results of synthetic signals, reasons for no result, limits, trend CSV, exact restore in every layout, no needless redraw. |
| `tools/checks/render_views.py` | Draw every analysis view to PNG with the firmware's own code, in normal and large text. Needs Pillow. |
| `tools/checks/render_layouts.py` | Draw every main-screen layout on the PC with the firmware's own `Draw.c`, `Menu.c` and `Layout.c`, save PNGs and print the drawing cost. `--compare REV` checks that the classic screen still matches a git revision. |
| `tools/checks/layout_host.c` | Stand-in LCD and capture chip that `render_layouts.py` compiles with the firmware. |
| `tools/checks/test_layouts.py` | Check every layout: no overlapping cells, no leftovers after a switch or message, selection visible, waveform inside its plot, old settings still load. |
| `tools/checks/test_analysis.py` | Run the firmware's analysis engine (`Analysis.c`: spectrum, persistence, XY, meter, decoders and the rest) on the PC with synthetic data. |
| `tools/checks/test_gen.py` | Run the generator sums (`GenMath.c`) and modes (`GenX.c`) on the PC: frequencies, limits, refusals, what is written to the registers, OUT off at start. |
| `tools/checks/gen_host.c` | Register and BIOS stand-ins that `test_gen.py` builds `GenX.c` against. |
| `tools/checks/nano_fixture/nano_fixture.ino` | Arduino Nano (ATmega328P) deterministic UART/SPI/I²C source fixture for decoder loopback checks; idle after reset. |
| `tools/checks/nano_loopback.py` | Serial-arms the Nano fixture, runs headless DS213 decoder cases, verifies expected bytes, restores settings, and disarms in `finally`. |
| `tools/screenshots/generate_public_gui_screenshot.py` | Generate a synthetic GUI screenshot for the README using only demo data. |
| `tools/screenshots/gui_panel_shots.py` | Pictures of the browser scope's generator, analysis, frequency response and backup panels, synthetic data only. |
| `tools/screenshots/test_generate_public_gui_screenshot.py` | Device-free regressions for screenshot host/port guards and render readiness. |
| `tools/checks/test_boot_logo.py` | Run the firmware's boot picture writer (`BootLogo.c`) on the PC: it must touch only its own flash pages, also when it is cut off. |
| `tools/checks/boot_logo_host.h` | Stand-in flash that `test_boot_logo.py` builds `BootLogo.c` against. |
| `tools/checks/test_backup.py` | Run the firmware's backup and restore code (`Backup.c`, `BackupFmt.c`) on the PC against a disk in RAM, with a power cut at every write. |
| `tools/checks/backup_host.c`, `tools/checks/backup_host.h` | That RAM disk and stand-in chip. |
| `tools/checks/test_flash_usb.py` | Run `flash_usb.py`'s backup, install and restore against a fake scope. |
| `tools/checks/test_web_installer.py` | The web installer: logic with node, demo flow in a headless browser; skips what is missing. |
| `tools/checks/web_installer_test.js` | The node checks it runs: HEX validator, backup verifier, copy, disk checks, and the write against a pretend bootloader. |
| `tools/screenshots/feature_shots.py` | Draw the feature pictures in `docs/screenshots/` with the firmware's own code: views, decoder, generator modes, themes, menus. Pictures from a real scope, which it leaves alone: `classic`, `bench-meter`, `full-sweep`, `channel-ledger`, `shelf`, `trigger`, `decoder`, `generator`, `spectrum`, `device`, `lcd`, `scope_reconstructed`, `waveform_plot`. |
| `tools/screenshots/web_installer_shots.py` | Headless pictures of the installer demo: wide, narrow and phone width. |
| `tools/web_installer/build_site.py` | Make the web folder from the page and `release/DS213_scope.hex`. |
| `tools/web_installer/index.html`, `tools/web_installer/style.css`, `tools/web_installer/app.js` | The installer page. |
| `tools/web_installer/core.js` | Its checks and file work, without page code. |
| `tools/web_installer/fake.js` | In-memory disks that follow the real bootloader's rules, and made-up data, for the demo and tests. |
| `tools/usb_files/make_usb_files.py` | Make `LOGO.BMP` from any picture, or `WAVEn.TXT` from a CSV file or a built-in shape, for the scope's USB disk. |
| `tools/usb_files/make_ai_files.py` | Make `DS213AI.MD` (from the `ds213-control` skill) and `DS213PC.ZIP` for the scope's USB disk. |
| `tools/usb_files/test_usb_files.py` | Device-free check that those files load in the firmware's own readers. |

The firmware-on-PC tests need a host C compiler (gcc or clang) and skip themselves without one.
