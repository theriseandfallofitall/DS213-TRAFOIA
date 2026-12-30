#!/usr/bin/env python3
"""MCP server exposing the DS213 *scope* firmware to LLMs.

This targets the working **scope** firmware line: the Miniware OEM scope built
from source + an added command/response control channel over a reserved USB-disk sector.

It wraps the `Scope` class from `ds213ctl.py`, which talks to the live device over its
USB mass-storage disk by reading/writing a reserved sector (no special RPC, no extra USB
descriptor). That means the host needs **read/write access to the scope block device**
(typically /dev/sdb): install the udev rule `host/99-ds213.rules`, or run with sudo.

The device is a single shared resource accessed via raw block I/O, so each tool below
constructs a *fresh* `Scope()` per call and does not hold the device open between calls.
The no-device / permission-denied case is reported as an error payload rather than crashing.

Tools (each constructs a fresh Scope() and reports errors as a payload):
  scope_device_settings   -- display/sound/standby preferences and PC-link status
  scope_probe_ratio       -- x1/x10/x100 attenuation, preserving AC/DC
  scope_scale_channel     -- firmware scaling with actual span and outcome
  scope_cursors           -- read/set all voltage and time cursors
  scope_settings_page/navigation -- safe on-device settings navigation
  scope_file_action       -- numbered file tools with existing-file protection
  scope_decoder_selftest  -- deterministic UART/SPI/I2C decoder vectors
  scope_get_position/trigger -- all four channels, including C/D
  scope_battery           -- available firmware battery state
  scope_ping              -- liveness check (expects "PONG")
  scope_status            -- compact firmware, settings, trigger and trace health
  scope_configure         -- validate and apply a safe group of named settings
  scope_observe           -- both channels' measurements and optional downsampled traces
  scope_text_size         -- get/set display text size (FONT 0|1)
  scope_theme             -- get/set the screen colours
  scope_layout            -- get/set the main-screen layout
  scope_view              -- open, close or read an analysis view (spectrum, meter, decoders...)
  scope_user_wave         -- load WAVE0-9.TXT from the USB disk into the generator
  scope_generator         -- OUT on / off and the extra generator modes (any frequency, burst, UART, ...)
  scope_probe_status/noise -- per-range probe offset and measured noise
  scope_probe_toggle/reset -- enable/disable or clear a channel's probe trim
  scope_probe_zero        -- confirmed shorted-input zero/noise pass (one shot)
  scope_list_items        -- dump ITEMS / VALUES / META so the LLM knows what it can drive
  scope_get               -- read one menu item (by name, e.g. "TIM", or index)
  scope_set               -- set one menu item (accepts value names too, e.g. TIM=1mS;
                             CPA/CPB "AC10"/"DC10" engage the x10 probe)
  scope_measure           -- a channel's on-screen auto-measurements (Vpp/Frq/Duty/...)
  scope_autoscale         -- put a channel's trace on-screen so measurements are valid
  scope_set_position      -- vertical position Yn[ch] (side-array knob, not a menu item)
  scope_set_trigger       -- trigger level Vt[ch] + select that channel as the source
  scope_capture           -- one on-screen waveform track (360 px samples) + stats
  scope_capture_all       -- all 4 tracks in ONE round-trip (CAPA firmware)
  scope_screenshot        -- device-faithful PNG rebuilt from trace+menu+measurements
  scope_device_screenshot -- TRUE LCD-GRAM screenshot (SROW firmware; slow ~7 s)
  scope_decode            -- headless UART/SPI/I2C protocol decode over USB (DDEC firmware;
                             trigger-aligned + auto-timebase; device must be off the modal)
  scope_autoset           -- one-button AUTO SET: auto V/div + time/div + centre + trigger
  scope_zero              -- zero all traces + cursors to screen centre
  scope_reboot            -- warm-reboot the app (RST; into APP, not DFU)
  scope_decode_log        -- last protocol decode as a text log (DLOG firmware)
  scope_term_buffer       -- decode shell-terminal text over USB (TBUF firmware)
  scope_get_diff/set_diff -- read/trim a per-range zero-offset coeff (GDIF/SDIF firmware)

A typical LLM flow on an unknown signal: scope_list_items -> scope_autoscale("A")
-> scope_measure("A"). For a x10 probe, scope_set("CPA","AC10") first.

Run:  python3 DS213-TRAFOIA/host/mcp_factory.py
"""

from __future__ import annotations

import os
import sys
import threading
from contextlib import contextmanager
from typing import Literal, Union

# Allow importing ds213ctl.py from this same directory regardless of cwd.
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from ds213ctl import (Scope, ITEMS, VALUES, ITEM_META, meas_value,
                      DeviceBusyError, UnsupportedCommand, probe_factor, vdiv_label,
                      ANALOG_OUT, GEN_NOTICE)  # noqa: E402

from mcp.server.fastmcp import FastMCP  # noqa: E402

mcp = FastMCP("ds213_factory")

# Raw block I/O to one shared device -> serialize all access.
_device_lock = threading.Lock()


@contextmanager
def device():
    """Serialized, fresh `Scope` per call.

    Raises a typed OSError/ValueError (no device / wrong disk / no rw permission) or other exceptions,
    which callers convert to an error payload via `_err`.
    """
    with _device_lock:
        scope = Scope()
        try:
            yield scope
        finally:
            scope.close()


def _err(exc: Exception) -> dict:
    """Uniform error payload. Adds a hint for the common permission failure."""
    msg = str(exc) or exc.__class__.__name__
    out = {"ok": False, "error": msg}
    if isinstance(exc, PermissionError) or "Permission" in msg:
        out["hint"] = ("Run the MCP client as Administrator and close other scope clients."
                       if os.name == "nt" else "Grant read/write access using host/99-ds213.rules.")
    elif isinstance(exc, DeviceBusyError):
        out["hint"] = "close the browser GUI and any other DS213 client, then retry"
    elif isinstance(exc, UnsupportedCommand):
        out["hint"] = "flash the current DS213-TRAFOIA firmware, then reconnect the scope"
    elif isinstance(exc, TimeoutError):
        out["hint"] = "check that PC Link is enabled and the USB disk is responding; retry after reconnect"
    return out


def _resolve_value(item: str, value: Union[str, int]) -> int:
    """Map a value name (e.g. '1mS' for TIM) to its index, like ds213ctl's CLI does."""
    names = VALUES.get(item.upper())
    sval = str(value)
    if names and not sval.lstrip("-").isdigit():
        up = [n.upper() for n in names]
        if sval.upper() not in up:
            raise ValueError(f"unknown value {value!r} for {item} "
                             f"(valid: {', '.join(names)})")
        return up.index(sval.upper())
    return int(value)


# ----------------------------------------------------------------------------- tools

@mcp.tool()
def scope_ping() -> dict:
    """Liveness check: round-trips PING -> PONG over the control channel."""
    try:
        with device() as s:
            return {"ok": True, "response": s.ping()}
    except Exception as exc:  # noqa: BLE001 - report any device/permission failure
        return _err(exc)


def _measurement_warnings(meas: dict) -> list[str]:
    if any(meas.get(k) and meas[k] != "----" and meas_value(meas[k]) is None
           for k in ("Vmin", "Vmax")):
        return ["Voltage out of range. Increase volts/div or use scope_autoscale before relying on these measurements."]
    return []


def _frame_summary(frame: dict) -> dict:
    out = {}
    for name, samples in frame["tracks"].items():
        valid = [v for v in samples if v != 255 and 0 <= v <= 200]
        out[name] = {"samples": len(samples), "valid": len(valid),
                     "min_px": min(valid) if valid else None,
                     "max_px": max(valid) if valid else None,
                     "flat": not valid or min(valid) == max(valid),
                     "span_px": max(valid)-min(valid) if valid else None,
                     "fill_percent": (max(valid)-min(valid))/2 if valid else None,
                     "clipped": bool(valid) and (min(valid) <= 0 or max(valid) >= 200)}
    return out


def _scales(menu: dict) -> dict:
    scales = {"timebase": VALUES["TIM"][menu["TIM"]]}
    for channel, item in (("A", "RNA"), ("B", "RNB")):
        coupling, rng = menu["CP"+channel], menu[item]
        scales[channel] = {"v_per_div": vdiv_label(rng, coupling),
                           "probe_factor": probe_factor(coupling), "range_index": rng,
                           "coupling": VALUES["CP"+channel][coupling]}
    return scales


def _read_only_retry(operation):
    """Run one read-only operation, retrying exactly once after TimeoutError."""
    try:
        with device() as scope:
            return operation(scope), False
    except TimeoutError:
        with device() as scope:
            return operation(scope), True


@mcp.tool()
def scope_status() -> dict:
    """First tool for a new device: verify firmware, then return compact live settings and trace health."""
    def read(scope):
        version = scope.version()
        frame = scope.capture_frame()
        extra = {name: scope.get(name) for name in ("OUT", "FRQ", "RUN", "TRG", "SYN", "T3S", "T4S")
                 if name not in frame["menu"]}
        trigger = {}
        for ch in ("A", "B"):
            level, source = frame.get("trigger", {}).get(ch) or scope.get_trigger(ch)
            trigger[ch] = {"level": level,
                           "active_source": ("ABCD"[source] if 0 <= source <= 3 else source)}
        return version, frame, extra, trigger
    try:
        (version, frame, extra, trigger), retried = _read_only_retry(read)
        menu = frame["menu"] | extra
        labels = {item: (VALUES[item][value] if item in VALUES and 0 <= value < len(VALUES[item]) else value)
                  for item, value in menu.items()}
        if labels.get("OUT") == "SWEEP":
            labels["FRQ"] = f"sweep speed {menu['FRQ'] + 1}/20"
        return {"ok": True, "firmware": version,
                "settings": labels, "scales": _scales(menu),
                "positions_px": frame["ypos"],
                "trigger": trigger,
                "visible": {"A": menu.get("CPA") != VALUES["CPA"].index("HIDE"),
                            "B": menu.get("CPB") != VALUES["CPB"].index("HIDE"),
                            "TRK3": bool(menu.get("T3S")), "TRK4": bool(menu.get("T4S"))},
                "tracks": _frame_summary(frame), "retried": retried}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_configure(settings: dict[str, Union[str, int]]) -> dict:
    """Apply named, prevalidated menu settings in one session; returns effective values and partial results."""
    allowed = set(VALUES) - {"BTY"}
    resolved = {}
    try:
        for raw_item, raw_value in settings.items():
            item = str(raw_item).upper()
            if item not in allowed:
                raise ValueError(f"{item} is not a writable named setting")
            resolved[item] = _resolve_value(item, raw_value)
            lo, hi, _kind = ITEM_META[item]
            if not lo <= resolved[item] <= hi:
                raise ValueError(f"{item} value index {resolved[item]} is outside {lo}..{hi}")
        out_index = resolved.get("OUT")
        frq_index = resolved.get("FRQ")
        if out_index in ANALOG_OUT and frq_index is not None and frq_index > 10:
            raise ValueError("analog OUT supports FRQ indices 0..10; requested pair is invalid")
        with device() as s:
            current_out, current_frq = (s.get("OUT"), s.get("FRQ")) if (
                out_index is not None or frq_index is not None) else (None, None)
            target_out = out_index if out_index is not None else current_out
            target_frq = frq_index if frq_index is not None else current_frq
            analog = target_out in ANALOG_OUT
            if analog and target_frq > 10:
                if frq_index is not None:
                    raise ValueError("analog OUT supports FRQ indices 0..10; requested pair is invalid")
                target_frq = 10
                resolved["FRQ"] = target_frq
            effective = {}
            # Lower FRQ before switching into analog mode; switch OUT first before
            # raising FRQ into the digital-only region.
            # SYN before TIM: leaving SLOW gives back the time base it had borrowed.
            order = sorted((k for k in resolved if k not in ("OUT", "FRQ")), key=lambda k: k != "SYN")
            if analog and target_out != current_out:
                if target_frq < current_frq:
                    order += ["FRQ"]
                order += ["OUT"]
                if target_frq != current_frq and "FRQ" not in order:
                    order += ["FRQ"]
            else:
                if "OUT" in resolved:
                    order += ["OUT"]
                if "FRQ" in resolved:
                    order += ["FRQ"]
            if "FRQ" in resolved and "FRQ" not in order:
                order.append("FRQ")
            for item in order:
                response = s.set(item, resolved[item])
                effective[item] = int(response.split()[-1])
        return {"ok": True, "effective": {k: (VALUES[k][v] if k in VALUES else v)
                                             for k, v in effective.items()},
                "requested": settings}
    except Exception as exc:  # noqa: BLE001
        return {**_err(exc), "partial": locals().get("effective", {})}


@mcp.tool()
def scope_observe(include_waveform: bool = False, max_points: int = 120) -> dict:
    """Read both channels' structured measurements and a coherent frame; raw traces are optional and downsampled."""
    if not 1 <= int(max_points) <= 360:
        return _err(ValueError("max_points must be in 1..360"))
    def read(scope):
        return scope.capture_frame(), {ch: scope.measure(ch) for ch in ("A", "B")}
    try:
        (frame, measured), retried = _read_only_retry(read)
        measurements = {}
        for ch, vals in measured.items():
            measurements[ch] = {key: {"display": text, "value_si": meas_value(text)}
                                for key, text in vals.items()}
        result = {"ok": True, "measurements": measurements,
                  "warnings": {ch: _measurement_warnings(vals) for ch, vals in measured.items()},
                  "visible": {ch: bool(frame["menu"]["CP" + ch]) for ch in ("A", "B")},
                  "scales": _scales(frame["menu"]),
                  "positions_px": frame["ypos"], "tracks": _frame_summary(frame),
                  "retried": retried}
        if include_waveform:
            stride = max(1, (360 + int(max_points) - 1) // int(max_points))
            result["waveform"] = {name: values[::stride] for name, values in frame["tracks"].items()}
        return result
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_text_size(size: int | None = None) -> dict:
    """Read or set the LCD text size. Use 0 for compact or 1 for large."""
    try:
        with device() as s:
            value = s.text_size(size)
        return {"ok": True, "size": value}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_theme(name: Literal["classic", "sunlight", "blue-amber"] | None = None) -> dict:
    """Read the scope's screen colours, or set them. Saved on the device."""
    try:
        with device() as s:
            return {"ok": True, "theme": s.theme(name)}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_layout(name: Literal["classic", "bench-meter", "full-sweep", "channel-ledger"] | None = None) -> dict:
    """Read the layout of the scope's main screen, or set it. Saved on the device."""
    try:
        with device() as s:
            return {"ok": True, "layout": s.layout(name)}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_view(name: Literal["none", "spectrum", "xy", "meter", "persist", "trend", "limits", "pulses",
                             "rc-time"] | None = None,
               ch: Literal["A", "B", "C", "D"] | None = None, time_div: str | None = None) -> dict:
    """Open an analysis view on the scope's screen and read its result; "none" closes it.

    With no name, read the view that is open. ch and time_div (e.g. "1mS") work for the views
    with those fields; C and D only for pulses. "-----" means no result: see note. The scope's
    own settings are left alone and return when the view closes. Saving the trend log stays
    a key press on the scope. Spectrum has no alias filter: check the peak at a second time_div."""
    try:
        with device() as s:
            return {"ok": True, **s.view(name, ch, time_div)}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_user_wave(number: int | None = None) -> dict:
    """Load WAVE<number>.TXT (0-9) from the scope's USB disk, or report the loaded file.

    The file is plain text: numbers for one cycle, any scale. Play it with
    scope_configure({"OUT": "USER", "FRQ": "1KHz"}). Analog output, 20 kHz at most.
    """
    try:
        with device() as s:
            result = s.user_wave(number)
        return {**result, **({} if result["ok"] else {"error": f"{result['file']}: {result['state']}"})}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_generator(
    mode: Literal["ON", "OFF", "FIRE", "SQR", "SINE", "TRI", "SAW", "USER", "NOISE", "DC", "SERVO", "PULSE",
                  "BURST", "SWEEP", "AM", "FM", "TRACE", "UART", "IR"] | None = None,
    params: dict[str, Union[int, str]] | None = None,
    text: str | None = None,
    confirm: bool = False,
) -> dict:
    """Switch the scope's OUT socket on or off, or start an extra generator mode. No mode = report it.

    OUT is off at every start. ON plays the OUT / FRQ menu settings, and so does scope_set on OUT or FRQ.
    Parameters by mode, whole numbers, [..] = optional:
    SQR freq [duty] | SINE, TRI, SAW, USER, NOISE freq [amplitude offset] | DC offset | SERVO pulse |
    PULSE width | BURST freq count [duty] | SWEEP freq stop time [log amplitude offset] |
    AM freq mod [depth ..] | FM freq mod deviation [..] | TRACE channel [rate ..] |
    UART [baud gap] + text | IR address command [repeat].
    Units: Hz, percent, mV (amplitude is peak to peak, offset is the middle), us for pulse and width,
    ms for time and gap. Square to 8 MHz, analog to 50 kHz. FIRE repeats PULSE, BURST, UART or IR.
    UART gap 0 sends once. SERVO can move a motor: ask the user, then pass confirm=true.
    OUT is 0-3 V, into inputs only: never short it or connect it to a driven line.
    The reply gives the values really sent.
    """
    try:
        with device() as s:
            result = s.generator(mode, params, text, confirm)
        return {"ok": True, **result, **({"warning": GEN_NOTICE} if result["output_on"] else {})}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_probe_status(ch: Union[str, int], rng: Union[str, int]) -> dict:
    """Read probe calibration enable, offset ticks, and peak-to-peak ADC noise for one channel/range."""
    try:
        with device() as s:
            status = s.probe_get(ch, rng)
        status["range_label"] = VALUES["RNA"][status["range"]]
        status["offset_unit"] = "DAC correction ticks"
        status["noise_unit"] = "ADC counts peak-to-peak"
        return {"ok": True, **status}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_probe_noise(ch: Union[str, int], rng: Union[str, int]) -> dict:
    """Read the measured peak-to-peak input noise in ADC counts for one channel/range."""
    try:
        with device() as s:
            status = s.probe_get(ch, rng)
        return {"ok": True, "channel": status["channel"], "range": status["range"],
                "noise_pp_adc_counts": status["noise_pp_adc_counts"],
                "unit": "ADC counts peak-to-peak"}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_probe_toggle(ch: Union[str, int], enabled: bool) -> dict:
    """Enable or disable the probe correction for channel A or B."""
    try:
        with device() as s:
            response = s.probe_toggle(ch, enabled)
        return {"ok": True, "channel": ch, "enabled": bool(enabled), "response": response}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_probe_reset(ch: Union[str, int]) -> dict:
    """Reset one channel's probe offset/noise calibration state."""
    try:
        with device() as s:
            response = s.probe_reset(ch)
        return {"ok": True, "channel": ch, "response": response}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_probe_zero(ch: Union[str, int], shorted_confirmed: bool) -> dict:
    """Run one bounded zero/noise pass after confirming a physically shorted input.

    The result includes ``partial`` and ``skipped_ranges`` when the hardware cannot
    zero one or more voltage ranges (for example the 10 mV/20 mV limits on some units).
    """
    if shorted_confirmed is not True:
        return _err(ValueError("confirm shorted input before probe zero; no command was sent"))
    try:
        with device() as s:
            result = s.probe_zero(ch, shorted_confirmed=True)
        return {"ok": True, **result, "unit": "ADC counts peak-to-peak"}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_calibrate() -> dict:
    """Run the scope's zero-offset auto-calibration (the factory Correction() routine).

    Recomputes the per-range vertical offset (Diff[]) and slope (Slope[]) coefficients
    so the trace baseline no longer jumps when the V/div range is changed. Use this when
    a channel's zero level drifts across V/div settings with no signal applied.

    BLOCKING on the device (~15 s; the scope shows "Correction...."). Leave the inputs
    open or grounded first -- the routine assumes no applied signal. Needs the CAL
    firmware; older builds answer "ERR cmd".
    """
    try:
        with device() as s:
            response = s.calibrate()
        fields = response.split()
        partial = fields[:3] == ["OK", "CAL", "PARTIAL"]
        if fields != ["OK", "CAL"] and not (partial and len(fields) == 5):
            raise ValueError(f"calibration failed or malformed response: {response}")
        masks = {"A": int(fields[3]), "B": int(fields[4])} if partial else {"A": 0, "B": 0}
        skipped = {ch: [VALUES["RNA"][i] for i in range(10) if mask & (1 << i)]
                   for ch, mask in masks.items()}
        return {"ok": fields[:2] == ["OK", "CAL"], "response": response,
                "partial": partial, "skipped_ranges": skipped,
                "warning": "Calibration is partial; listed ranges retain their prior coefficients." if partial else None}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_get(item: str) -> dict:
    """Read one scope menu item.

    `item` is a name from ITEMS (e.g. "TIM" for timebase, "OUT" for generator output)
    or a numeric index. Returns the raw integer value, plus the human label when the
    item has named values (see scope_list_items / VALUES).
    """
    try:
        with device() as s:
            val = s.get(item)
        out = {"ok": True, "item": item, "value": val}
        names = VALUES.get(str(item).upper())
        if names and 0 <= val < len(names):
            out["label"] = names[val]
        return out
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_set(item: str, value: Union[str, int]) -> dict:
    """Set one scope menu item.

    `item` is a name from ITEMS (or an index). `value` may be a raw integer or, for
    items with named values (e.g. TIM, SYN, OUT, RUN -- see VALUES), the value *name*
    such as "1mS" or "SINE". Returns the device's response text.

    Probe attenuation lives on the coupling item: CPA/CPB take "HIDE"/"DC"/"AC" (x1)
    "DC10"/"AC10" (x10), and "DC100"/"AC100" (x100 probe). At x10 the device shows the true input -- its V/div
    label and every measurement (incl. scope_measure) scale x10; the analog calibration
    is unchanged.
    """
    try:
        item_name = str(item)
        resolved = _resolve_value(item_name, value)
        with device() as s:
            resp = s.set(item, resolved)
        effective = int(resp.split()[-1]) if isinstance(resp, str) and resp.split() else resolved
        return {"ok": True, "item": item, "value": effective, "response": resp}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_capture(trk: int = 0) -> dict:
    """Capture one on-screen waveform track and return the samples + simple stats.

    `trk` selects the track: 0=CH_A, 1=CH_B, 2=TRCK3, 3=TRCK4. Returns 360 ints, each
    an on-screen Y-pixel value 0..200 (255 = no data for that column). Stats cover only
    the valid (non-255) samples: min, max, and `non_flat` (True if the trace varies).
    """
    try:
        with device() as s:
            samples = s.capture(trk)
        valid = [v for v in samples if v != 255]
        if valid:
            vmin, vmax = min(valid), max(valid)
            stats = {"min": vmin, "max": vmax, "non_flat": vmin != vmax,
                     "valid_count": len(valid)}
        else:
            stats = {"min": None, "max": None, "non_flat": False, "valid_count": 0}
        return {"ok": True, "trk": trk, "samples": samples, "stats": stats}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_capture_all() -> dict:
    """Capture ALL FOUR on-screen tracks in one round-trip (~4x faster than four
    scope_capture calls) -- the efficient way to grab the whole screen.

    Returns {"CHA":[...],"CHB":[...],"TRK3":[...],"TRK4":[...]}, each 360 ints (on-screen
    Y-pixel 0..200, 255 = no data), plus per-track stats (min/max/non_flat/valid_count).
    Needs the CAPA firmware; older firmware errors here -- fall back to scope_capture.
    """
    try:
        with device() as s:
            tracks = s.capture_all()
        stats = {}
        for nm, samples in tracks.items():
            valid = [v for v in samples if v != 255]
            stats[nm] = ({"min": min(valid), "max": max(valid),
                          "non_flat": min(valid) != max(valid), "valid_count": len(valid)}
                         if valid else
                         {"min": None, "max": None, "non_flat": False, "valid_count": 0})
        return {"ok": True, "tracks": tracks, "stats": stats}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_measure(ch: Union[str, int] = 0) -> dict:
    """Read a channel's on-screen auto-measurements (the scope's own numbers).

    `ch` is 0/"A" (Channel A) or 1/"B" (Channel B). Returns the measurements the
    device computes and displays: Vpp, Vmax, Vmin, Vavg, Vrms (voltages) and Frq,
    Cyc (cycle), Duty, TwH, TwL (timing). Each is a display string like "2.04V" /
    "19.9KHz" / "49%"; "----" means no measurable signal. `values_si` gives the same
    measurements as numbers in SI base units (volts / hertz / seconds / percent) for
    easy comparison. Missing or overloaded readings have null numeric values.
    """
    try:
        with device() as s:
            meas = s.measure(ch)
        return {"ok": True, "ch": ch, "measurements": meas,
                "warnings": _measurement_warnings(meas),
                "values_si": {k: meas_value(v) for k, v in meas.items()}}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_autoscale(ch: Union[str, int] = 0, coupling: str = "KEEP") -> dict:
    """Scale one analog channel; KEEP retains AC/DC and x1/x10/x100 attenuation.

    Explicit AC/DC changes coupling while retaining probe ratio. Failed/no-signal
    scaling returns ok=false; older firmware needs updating. Includes measured
    screen fill from one subsequent coherent frame, without changing timebase.
    """
    try:
        with device() as s:
            rng = s.autoscale(ch, coupling=coupling)
            frame = s.capture_frame()
        channel = "AB"[Scope._probe_channel(ch)]
        track = "CH"+channel
        return {"ok": True, "ch": channel, "range": rng,
                "coupling": VALUES["CP"+channel][frame["menu"]["CP"+channel]],
                "scale": _scales(frame["menu"])[channel],
                "trace": _frame_summary(frame).get(track, {})}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_set_position(ch: Union[str, int], val: int) -> dict:
    """Set a track's vertical position Yn[ch] (5..195 px). ch: A/B/C/D or 0..3.

    This knob lives in the firmware's Yn[] array, not a menu item, so it is not
    reachable via scope_set -- it is how you move a trace up/down on-screen, e.g. to
    centre a DC-coupled square so its top and bottom are both visible (and therefore
    measurable). Pixels are bottom-origin: larger values place the trace higher.
    """
    try:
        with device() as s:
            resp = s.position(ch, val)
            actual = s.get_position(ch)
        return {"ok": True, "ch": ch, "val": actual, "response": resp}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_set_trigger(ch: Union[str, int], val: int) -> dict:
    """Set a track's trigger level Vt[ch] (0..255). ch: A/B/C/D or 0..3.

    Also a side-array knob (not a menu item). Pair with scope_set("TRG", ...) for the
    edge/pulse type and scope_set("SYN", "NORM"/"AUTO") for the sync mode to get a
    stable, locked waveform display.
    """
    try:
        with device() as s:
            resp = s.trigger_level(ch, val)
            actual = s.get_trigger(ch)[0]
        return {"ok": True, "ch": ch, "val": actual, "response": resp}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_screenshot(path: str = "ds213_screenshot.png") -> dict:
    """Render a device-faithful PNG of the current scope view and save it to `path`.

    The DS213 has no readable framebuffer, so this rebuilds the view from readable
    data: the on-screen pixel traces of every enabled track (exactly what the device
    draws), the live menu state, and the per-channel auto-measurements. Useful as a
    visual validation artifact. Returns the path, image size and what was captured.
    """
    try:
        import screenshot as shot  # local module, PIL-only
        with device() as s:
            snap = s.snapshot()
        size = shot.render(snap, path)
        return {"ok": True, "path": path, "size": list(size),
                "tracks": list(snap["tracks"]), "measured": list(snap["meas"]),
                "settings": snap["labels"]}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_device_screenshot(path: str = "ds213_device_screen.png") -> dict:
    """Grab a TRUE screenshot of the physical LCD (graticule, traces, menu text, the
    lot) by reading the panel's GRAM back over USB, and save it to `path`.

    Unlike scope_screenshot (which rebuilds the view from trace+menu data), this is the
    actual framebuffer. It is slow (~7 s; many small USB round-trips) and needs the SROW
    firmware -- older firmware errors here, in which case use scope_screenshot.
    """
    try:
        import screenshot as shot  # local module, PIL-only
        with device() as s:
            rows = s.device_screen()
        if not rows:
            return {"ok": False, "error": "no GRAM rows (needs SROW firmware / live LCD)"}
        size = shot.save_device_png(rows, path)
        return {"ok": True, "path": path, "size": list(size)}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_list_items() -> dict:
    """List the controllable surface: ITEMS (name->index), VALUES (named choices),
    and META (per-item min/max and kind: "enum" uses VALUES, "num" is a raw integer).

    Use this to discover what scope_get / scope_set can drive and which value names are
    accepted (e.g. TIM accepts "1mS", OUT accepts "SINE"/"SQR", CPA/CPB accept
    "DC"/"AC" and "DC10"/"AC10" for a x10 probe).
    """
    meta = {k: {"min": lo, "max": hi, "kind": kind}
            for k, (lo, hi, kind) in ITEM_META.items()}
    return {"ok": True, "items": ITEMS, "values": VALUES, "meta": meta}


@mcp.tool()
def scope_decode(protocol: str = "UART", baud: str = "9600",
                 source: str = "A", repeat: int = 1) -> dict:
    """Run the on-device protocol decoder HEADLESSLY over USB and return the bytes.

    Same trigger-aligned + auto-timebase engine as the front-panel decode screen
    (hold K3), but driven remotely so no button presses are needed -- lets you "jump
    into" the decoder, pick a protocol/rate, and read the decoded traffic.

    protocol: "UART" | "SPI" | "I2C".
    baud:     a standard UART rate "9600" (default)/"19200"/"38400"/"57600"/
              "115200", or "AUTO" (scan + lock by framing). AUTO only frames
              reliably up to 19200 at the fixed UART timebase, so prefer naming the
              rate when you know it. Ignored for SPI/I2C.
    source:   UART line "A"|"B"|"C"|"D" (A/B are analog inputs thresholded to logic;
              C/D are native digital). Default "A".
    repeat:   number of fresh captures to take (default 1); each is one acquisition.

    Wiring: drive the UART TX into the chosen input (default CH A), common ground.
    The decoder auto-sets coupling-independent logic thresholds and the capture
    timebase for the rate, so you do NOT need to set the scope time/div by hand.

    Returns {ok, captures:[{baud, hex, ascii, text, bytes}]}. An empty capture
    (n=0) means the window landed in an idle gap -- just take more (raise repeat).

    IMPORTANT: the device must be on the NORMAL scope screen. While the on-device
    decode screen (hold K3) is open this is refused; leave it with a K2 hold. Needs the DDEC firmware.
    """
    try:
        with device() as s:
            caps = [s.decode(protocol, baud, source) for _ in range(max(1, repeat))]
            return {"ok": True, "captures": caps}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_autoset() -> dict:
    """Run the scope's one-button AUTO SET (the on-device routine, same as a front-panel
    Run/K1 long-press) and let the firmware frame the signal for you.

    It finds the live channel(s), picks the FINEST V/div whose full swing still fits
    on-screen without clipping, centres each trace vertically (moves it down/up so no
    edge is cut off), auto-picks the timebase so a few cycles are visible, and arms a
    mid-trace rising trigger on the strongest channel. Use this as the first move on an
    unknown signal instead of hand-tuning RNA/RNB/TIM/position/trigger.

    BLOCKING on the device (a few seconds; the scope shows "AUTO..."). Needs the AUTO
    firmware; older builds answer "ERR cmd". Returns the raw "OK AUTO" reply.
    """
    try:
        with device() as s:
            return {"ok": True, "response": s.autoset()}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_zero() -> dict:
    """Zero the display: move all four traces and the V/T cursors back to screen centre
    (the front-panel Menu/K2 long-press). A clean baseline to start from. Needs the ZERO
    firmware. Returns "OK ZERO".
    """
    try:
        with device() as s:
            return {"ok": True, "response": s.zero()}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_reboot() -> dict:
    """Warm-reboot the scope app (RST -> NVIC system reset). Persists settings first and
    reboots into the APP (NOT DFU -- the bootloader gates DFU on a physical button at
    power-on, so DFU cannot be entered from software). Fire-and-forget: the device resets
    before replying, so call scope_ping after ~3 s to confirm it is back.
    """
    try:
        with device() as s:
            return {"ok": True, "response": s.reboot()}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_decode_log() -> dict:
    """Fetch the LAST on-device protocol decode (UART/SPI/I2C) as a text log.

    Run a decode first -- either the front-panel decoder (hold K3) or scope_decode -- then
    this pulls the kept byte store back as a formatted text log (header + ASCII line +
    tagged hex line). The device has no filesystem, so the log rides the control channel
    and you save it host-side. Needs the DLOG firmware. Returns {ok, log}.
    """
    try:
        with device() as s:
            return {"ok": True, "log": s.decode_log()}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_term_buffer() -> dict:
    """Fetch the decode SHELL terminal's accumulated text (the green console) over USB.

    It persists after the on-device decode modal exits, so this returns exactly what the
    terminal displayed -- the decoded lines + spacing -- without a pixel screenshot. Run
    the decoder in shell view first. Needs the TBUF firmware. Returns {ok, text}.
    """
    try:
        with device() as s:
            return {"ok": True, "text": s.term_buffer()}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_get_diff(ch: Union[str, int], rng: int) -> dict:
    """Read Diff[ch][range], a channel's per-range zero-offset calibration coefficient.

    ch: A/B/C/D or 0..3. rng: 0..9 (10mV,20mV,50mV,0.1V,0.2V,0.5V,1V,2V,5V,10V). Diagnostic
    for baseline-drift issues -- pair with scope_calibrate (auto) or scope_set_diff (manual
    trim). Needs the GDIF firmware. Returns {ok, ch, range, diff}.
    """
    try:
        with device() as s:
            return {"ok": True, "ch": ch, "range": rng, "diff": s.get_diff(ch, rng)}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_set_diff(ch: Union[str, int], rng: int, val: int) -> dict:
    """Set Diff[ch][range]=val (0..1023) and apply it live -- a manual per-range baseline
    offset trim with more authority than the on-device CAL knob.

    ch: A/B/C/D or 0..3. rng: 0..9 (10mV..10V). Use when one V/div range's zero sits off
    centre with no signal applied; prefer scope_calibrate to recompute all ranges at once.
    Persist with a device menu save / AutoSave. Needs the SDIF firmware. Returns the reply.
    """
    try:
        with device() as s:
            return {"ok": True, "ch": ch, "range": rng, "val": val,
                    "response": s.set_diff(ch, rng, val)}
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@mcp.tool()
def scope_device_settings(backlight: int | None = None, volume: int | None = None,
                          standby: int | None = None) -> dict:
    """Read/set backlight10..100%, volume0..100%, standby0..60min (0 disables).

    Returns effective values, text size and PC-link status. PC link cannot be
    disabled remotely, preserving access to the control channel.
    """
    try:
        with device() as s:
            result = s.device_settings(backlight=backlight, volume=volume, standby=standby)
        return {"ok": True, **result}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def scope_probe_ratio(ch: Union[str, int], ratio: Literal[1, 10, 100] | None = None) -> dict:
    """Read/set probe attenuation while preserving AC/DC. Set physical probe too.

    Hidden inputs stay hidden; restore the channel before setting its ratio.
    Attenuation scales labels/measurements and does not change input ratings.
    """
    try:
        channel = Scope._probe_channel(ch)
        item = "CPA" if channel == 0 else "CPB"
        with device() as s:
            value = s.get(item)
            if ratio is not None:
                if ratio not in (1, 10, 100):
                    raise ValueError("ratio must be 1, 10 or 100")
                if value == 0:
                    raise ValueError("channel is hidden; restore it before setting probe ratio")
                value = (1 if value & 1 else 2)+{1: 0, 10: 2, 100: 4}[ratio]
                response = s.set(item, value)
                value = int(response.split()[-1])
        return {"ok": True, "ch": "AB"[channel], "ratio": probe_factor(value),
                "coupling": VALUES[item][value], "visible": value != 0}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def scope_volts_per_division(ch: Union[str, int] = "A") -> dict:
    """Read effective voltage scale including x1/x10/x100 probe attenuation."""
    try:
        with device() as s:
            result = s.volts_per_division(ch)
        return {"ok": True, "ch": ch, **result}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def scope_scale_channel(ch: Union[str, int] = "A") -> dict:
    """Firmware scale of one visible analog channel; retain coupling/trigger/timebase.

    Returns actual outcome, effective V/div, vertical position and peak span/fill.
    No signal, clipping, cancellation, timeout or hidden input yields ok=false.
    """
    try:
        channel = Scope._probe_channel(ch)
        with device() as s:
            result = s.scale_channel(channel)
            if result["status"] != "ok":
                return {"ok": False, **result, "fill_percent": result["span"]/2,
                        "error": f"Scaling failed: {result['status']}"}
            coupling = s.get("CPA" if channel == 0 else "CPB")
        return {"ok": True, **result, "range": vdiv_label(result["range_index"], coupling),
                "probe_factor": probe_factor(coupling), "fill_percent": result["span"]/2}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def scope_cursors(v1: int | None = None, v2: int | None = None,
                  t1: int | None = None, t2: int | None = None) -> dict:
    """Read/set V cursors2..198 bottom-origin pixels and T cursors2..358 columns.

    Omitted values stay unchanged. This controls the cursors, not trigger level.
    """
    try:
        with device() as s:
            result = s.cursors(v1=v1, v2=v2, t1=t1, t2=t2)
        return {"ok": True, "positions_px": result}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def scope_settings_page(page: int = 1) -> dict:
    """Show settings0=scope,1=Home,2=Channels,3=Math,4=Generator,5=Tools,
    6=Device,7=Help,8=Probe,9=Quick shelf. Showing a page does not activate its operations.
    """
    try:
        with device() as s:
            result = s.settings_page(page)
        return {"ok": True, "page": result}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def scope_settings_navigate(action: Literal["UP", "DOWN", "SELECT", "BACK", "PLUS", "MINUS"]) -> dict:
    """Guarded settings navigation. Physical-only tools, generator/probe actions,
    PC-link toggles and confirmations remain guarded. ACK may mean no change.
    """
    try:
        with device() as s:
            response = s.settings_navigate(action)
        return {"ok": True, "response": response, "action": action,
                "note": "Acknowledged; physical-only operations remain guarded."}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def scope_file_action(action: Literal["SAVE_WAVE", "LOAD_WAVE", "SAVE_BUFFER", "SAVE_CSV"],
                      number: int) -> dict:
    """Run a numbered device file tool0..999, always protecting existing files.

    SAVE_WAVE/LOAD_WAVE use TRACKnnn.DAT; SAVE_BUFFER/SAVE_CSV use SGNALnnn.BUF/CSV.
    Requires exclusively locked Windows volume or verified unmounted Linux disk.
    Existing filenames and filesystem errors return ok=false; choose a new number.
    """
    try:
        with device() as s:
            result = s.file_action(action, number, overwrite=False)
        ok = result["status"] == "ok"
        return {"ok": ok, **result, **({} if ok else {"error": result["error_name"]})}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def scope_decoder_selftest() -> dict:
    """Run deterministic UART/SPI/I2C decoder vectors; no input wiring required.

    This verifies decoder logic, not external signals or hardware acquisition.
    """
    try:
        with device() as s:
            mask = s.decode_selftest()
        return {"ok": mask == 7, "mask": mask,
                "passed": {"UART": bool(mask & 1), "SPI": bool(mask & 2), "I2C": bool(mask & 4)}}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def scope_get_position(ch: Union[str, int]) -> dict:
    """Read A/B/C/D track position in bottom-origin scope pixels (0..3 accepted)."""
    try:
        with device() as s:
            value = s.get_position(ch)
        return {"ok": True, "ch": ch, "position_px": value}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def scope_get_trigger(ch: Union[str, int]) -> dict:
    """Read A/B/C/D trigger threshold and the single active trigger source."""
    try:
        with device() as s:
            level, source = s.get_trigger(ch)
        return {"ok": True, "ch": ch, "level_px": level, "active_source": "ABCD"[source]}
    except Exception as exc:
        return _err(exc)


@mcp.tool()
def scope_battery() -> dict:
    """Read firmware battery state0..4 (coarse indicator, not a voltage/percentage)."""
    try:
        with device() as s:
            value = s.get("BTY")
        return {"ok": True, "state_index": value, "maximum_state_index": 4}
    except Exception as exc:
        return _err(exc)


if __name__ == "__main__":
    mcp.run()
