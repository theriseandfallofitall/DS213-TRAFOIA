#!/usr/bin/env python3
"""Run the DS213 decoder against the deterministic Arduino Nano fixture.

The fixture is controlled over a separate USB serial port (COM9 by default).
It must be wired D2->A, D3->B, D4->C, D5->D, and GND->GND. No external
UART/SPI/I2C peripherals are used. The I2C fixture is push-pull and is safe only
on isolated test leads. Every mode is disarmed in finally after a valid handshake.
"""
from __future__ import annotations

import argparse
import sys
import time

try:
    import serial
except ImportError as exc:  # pragma: no cover - depends on host environment
    raise SystemExit("pyserial is required: python -m pip install pyserial") from exc

HERE = __import__("os").path.dirname(__file__)
sys.path.insert(0, __import__("os").path.join(HERE, "..", "..", "DS213-TRAFOIA", "host"))
from ds213ctl import Scope  # noqa: E402


CASES = {
    "U": ("UART", "9600", "A", b"DS213"),
    "S": ("SPI", 9600, "A", bytes((0xA5, 0x5A))),
    "I": ("I2C", 9600, "A", bytes((0xA0, 0x39))),
}


def contains(data: bytes, expected: bytes) -> bool:
    return expected in data


def fixture_handshake(fixture, timeout=2.0) -> None:
    """Require the intended sketch before any DS213 acquisition is attempted."""
    fixture.reset_input_buffer()
    fixture.write(b"?\n")
    fixture.flush()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        line = fixture.readline().decode("ascii", "replace").strip()
        if line == "NANO_FIXTURE 1":
            return
    raise RuntimeError("Nano did not identify as NANO_FIXTURE 1; refusing to run")


def run(args) -> int:
    fixture = None
    scope = None
    saved = {}
    saved_positions = {}
    failures = 0
    outcome = 1
    handshake_ok = False
    restore_failed = False
    try:
        fixture = serial.Serial(args.port, 115200, timeout=0.2, write_timeout=1)
        # Opening a Nano resets it; explicitly leave it quiet before touching the scope.
        time.sleep(args.reset_wait)
        fixture.reset_input_buffer()
        fixture_handshake(fixture)
        handshake_ok = True
        fixture.write(b"Q\n")
        fixture.flush()
        scope = Scope(args.dev)
        saved = {item: scope.get(item) for item in ("TIM", "RNA", "RNB", "CPA", "CPB")}
        saved_positions = {ch: scope.get_position(ch) for ch in ("A", "B")}
        # Keep analog inputs predictable while the decoder thresholds CH A/B.
        scope.set("TIM", 12)
        scope.set("RNA", 6)  # 1 V/div
        scope.set("RNB", 6)
        scope.set("CPA", 1)  # DC
        scope.set("CPB", 1)
        scope.position("A", 40)
        scope.position("B", 40)
        for code in args.cases:
            protocol, baud, source, expected = CASES[code]
            fixture.write((code + "\n").encode("ascii"))
            fixture.flush()
            time.sleep(args.arm_wait)
            found = None
            for attempt in range(args.attempts):
                result = scope.decode(protocol, baud, source, timeout=args.decode_timeout)
                payload = bytes(result["bytes"])
                if contains(payload, expected):
                    found = payload
                    break
            if found is None:
                print(f"FAIL {protocol}: expected {expected.hex(' ')}", file=sys.stderr)
                failures += 1
            else:
                print(f"PASS {protocol}: {found.hex(' ')}")
            fixture.write(b"Q\n")
            fixture.flush()
            time.sleep(args.disarm_wait)
        outcome = 1 if failures else 0
    except (OSError, RuntimeError, ValueError, TimeoutError) as exc:
        print(f"FAIL fixture loopback: {exc}", file=sys.stderr)
        return 1
    finally:
        if fixture is not None and handshake_ok:
            try:
                fixture.write(b"Q\n")
                fixture.flush()
                time.sleep(0.05)
            except (OSError, serial.SerialException):
                pass
        if scope is not None:
            for item, value in saved.items():
                try:
                    scope.set(item, value)
                except Exception as exc:
                    restore_failed = True
                    print(f"FAIL restore {item}: {exc}", file=sys.stderr)
            for ch, value in saved_positions.items():
                try:
                    scope.position(ch, value)
                except Exception as exc:
                    restore_failed = True
                    print(f"FAIL restore YN {ch}: {exc}", file=sys.stderr)
            scope.close()
        if fixture is not None:
            fixture.close()
    if restore_failed:
        outcome = 1
    return outcome


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM9", help="Nano serial port (default COM9)")
    parser.add_argument("--dev", help="verified DS213 disk path (optional)")
    parser.add_argument("--cases", default="USI", help="fixture modes to run, e.g. U or USI")
    parser.add_argument("--attempts", type=int, default=3, help="decode attempts per mode")
    parser.add_argument("--reset-wait", type=float, default=2.0, help="Nano reset settle time")
    parser.add_argument("--arm-wait", type=float, default=0.1, help="settle time after arming")
    parser.add_argument("--disarm-wait", type=float, default=0.05, help="quiet gap between modes")
    parser.add_argument("--decode-timeout", type=float, default=10.0)
    args = parser.parse_args()
    args.cases = list(args.cases.upper())
    if not args.cases or any(case not in CASES for case in args.cases):
        parser.error("--cases must contain only U, S, and I")
    if args.attempts < 1:
        parser.error("--attempts must be positive")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
