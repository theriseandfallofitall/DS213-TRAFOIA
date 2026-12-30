#!/usr/bin/env python3
"""Developer checks for this repo.

Runs the layout check (working tree) and the device-free host tests. This script does not
flash hardware or run the live self-test. Up to four tests run at the same time; every
test runs even if another one fails, and each one's output is printed in one piece.

Usage:
    python3 tools/checks/dev_checks.py
"""
import concurrent.futures
import os
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(REPO_ROOT, os.pardir, os.pardir))


# Longest first. The firmware-on-PC tests skip themselves without a host C compiler, the
# web page test without node or a browser.
TESTS = (
    "tools/checks/test_views.py",
    "tools/checks/test_shelf.py",
    "tools/checks/test_layouts.py",
    "tools/checks/test_gen.py",
    "DS213-TRAFOIA/host/test_bode.py",
    "tools/checks/test_web_installer.py",
    "tools/checks/test_analysis.py",
    "tools/checks/test_backup.py",
    "tools/checks/test_boot_logo.py",
    "DS213-TRAFOIA/host/test_wire.py",
    "DS213-TRAFOIA/host/test_transport.py",
    "DS213-TRAFOIA/host/test_gui.py",
    "DS213-TRAFOIA/host/test_gui_generator.py",
    "DS213-TRAFOIA/host/test_gui_views.py",
    "DS213-TRAFOIA/host/test_gui_response.py",
    "DS213-TRAFOIA/host/test_gui_backup.py",
    "DS213-TRAFOIA/host/test_mcp.py",
    "tools/checks/test_serial_view.py",
    "tools/checks/test_user_files.py",
    "tools/checks/test_flash_usb.py",
    "tools/usb_files/test_usb_files.py",
    "tools/screenshots/test_generate_public_gui_screenshot.py",
    "tools/checks/test_factory_payloads.py",
)


def run(script: str) -> tuple[str, int, bytes]:
    proc = subprocess.run([sys.executable, script], cwd=REPO_ROOT, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return script, proc.returncode, proc.stdout


def show(result: tuple[str, int, bytes]) -> int:
    script, code, output = result
    print(f"+ {script}: {'ok' if code == 0 else f'FAILED ({code})'}", flush=True)
    sys.stdout.buffer.write(output)
    sys.stdout.buffer.flush()
    return code


def main() -> int:
    if show(run(".githooks/layout_check.py")):
        return 1
    with concurrent.futures.ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        jobs = [pool.submit(run, script) for script in TESTS]
        failed = [job.result()[0] for job in concurrent.futures.as_completed(jobs) if show(job.result())]
    print(f"{len(TESTS) - len(failed)} of {len(TESTS)} tests passed" + "".join(f"\nFAILED {s}" for s in failed))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
