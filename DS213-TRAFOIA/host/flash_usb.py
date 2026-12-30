#!/usr/bin/env python3
"""Back up and flash the DS213 over USB on Windows, and check the result.

    python DS213-TRAFOIA/host/flash_usb.py [firmware.hex]      default: the last build
    python DS213-TRAFOIA/host/flash_usb.py --backup-only
    python DS213-TRAFOIA/host/flash_usb.py --restore <backup folder>

0. Makes a backup in recovery/device-backup/<date-time>/ (--backup-dir names another
   folder, --no-backup skips it): the 512 KB of chip flash, an image of the 8 MB USB
   disk, checksums and a README.txt. The flash can only be read from a scope that runs
   this project's firmware; for a factory scope the disk is backed up first and the chip
   is read after the install.
1. Asks the running firmware to restart in DFU mode (revision 8 with the bootloader it
   knows). Otherwise it waits for you: power off, hold Pause, power on.
2. Writes the hex to the DFU disk.
3. Waits for the scope. After step 1 it restarts by itself about 26 s after entering DFU
   mode; after a button entry, power-cycle it.
4. Reads the flash back and compares every byte.

If a write is ever cut short, enter DFU mode with the Pause button and run this again.

--restore flashes the application area from that backup's flash image and puts its settings
back. It never writes the bootloader, the FPGA image or the logo, and it writes the disk
image back only with --restore-disk.
"""
import argparse
import ctypes
import datetime
import hashlib
import os
import shutil
import string
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "recovery")]

import backup_format as fmt  # noqa: E402
import windows_disk  # noqa: E402
from ds213ctl import BACKUP_CODES, DeviceBusyError, Scope, UnsupportedCommand  # noqa: E402

WRITE_BEFORE_S = 8            # the restart can come 17 s after entry at the earliest
BACKUPS = HERE.parents[1] / "recovery" / "device-backup"
RSP_AT = 2044 * fmt.SECTOR    # where our firmware answers on the disk


def load_hex(path):
    """{address: byte} of an Intel HEX file; the DFU writer checks the records."""
    image, base = {}, 0
    for line in Path(path).read_text(encoding="ascii").split():
        rec = bytes.fromhex(line[1:])
        address, kind, body = rec[1] << 8 | rec[2], rec[3], rec[4:-1]
        if kind == 4:
            base = int.from_bytes(body, "big") << 16
        elif kind == 2:
            base = int.from_bytes(body, "big") << 4
        elif kind == 0:
            image.update((base + address + i, b) for i, b in enumerate(body))
    return image


def dfu_drive():
    k = ctypes.windll.kernel32
    name = ctypes.create_unicode_buffer(64)
    for letter in string.ascii_uppercase:
        root = letter + ":\\"
        if (k.GetLogicalDrives() >> (ord(letter) - 65) & 1 and k.GetDriveTypeW(root) == 2
                and k.GetVolumeInformationW(root, name, 64, None, None, None, None, 0)
                and name.value.upper().startswith("DFU")):
            return letter + ":"
    return None


def refresh_disks():
    """Make Windows read the removable disks again. After a restart without unplugging it
    can keep showing the old disk (IOCTL_DISK_UPDATE_PROPERTIES)."""
    k = ctypes.WinDLL("kernel32")
    k.CreateFileW.restype = ctypes.c_void_p
    done = ctypes.c_uint32()
    for letter in string.ascii_uppercase:
        if not (k.GetLogicalDrives() >> (ord(letter) - 65) & 1 and k.GetDriveTypeW(letter + ":\\") == 2):
            continue
        volume = ctypes.create_unicode_buffer(64)
        if k.GetVolumeInformationW(letter + ":\\", volume, 64, None, None, None, None, 0) \
                and volume.value and not volume.value.upper().startswith("DFU"):
            continue                                   # a named disk that is not the scope
        handle = k.CreateFileW(f"\\\\.\\{letter}:", 0xC0000000, 3, None, 3, 0, None)
        if handle not in (None, ctypes.c_void_p(-1).value):
            k.DeviceIoControl(ctypes.c_void_p(handle), 0x70140, None, 0, None, 0, ctypes.byref(done), None)
            k.CloseHandle(ctypes.c_void_p(handle))


def restart_usb_entry():
    """Now and then Windows lists the restarted scope with "cannot start" (code 10).
    Restarting its entry cures that, but needs an administrator; replugging does too."""
    script = ("Get-PnpDevice -PresentOnly | ? { $_.InstanceId -like 'USB\\VID_0483&PID_5720\\*' -and "
              "$_.Status -eq 'Error' } | % { pnputil /restart-device $_.InstanceId }")
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                              capture_output=True, text=True, timeout=30)
        return "successfully" in done.stdout
    except (OSError, subprocess.TimeoutExpired):
        return False


def scope_back(seconds):
    """Wait for the scope; help Windows once when it is late."""
    find = lambda: None if dfu_drive() else open_scope()
    try:
        return wait_for("the scope", find, 40)
    except SystemExit:
        if restart_usb_entry():
            print("Windows had not started the scope's USB entry; restarted it", flush=True)
        else:
            print("Still waiting. If the scope shows its normal screen, unplug and replug the USB cable.", flush=True)
        return wait_for("the scope", find, seconds)


def wait_for(what, probe, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = probe()
        if found:
            return found
        refresh_disks()
        time.sleep(0.3)
    raise SystemExit(f"{what} did not appear within {seconds} s")


def open_scope():
    try:
        scope = Scope(None)
    except (OSError, ValueError):
        return None
    try:
        scope.ping()
        return scope
    except (OSError, ValueError, TimeoutError):
        scope.close()
        return None


# ---------------------------------------------------------------- backup
def scope_disk():
    found = windows_disk.find_candidates()
    if len(found) != 1:
        raise SystemExit("plug in exactly one DS213, switched on and showing its normal screen"
                         f" (found {len(found)})")
    return found[0]


def twice(read, what):
    """Read two times and compare; one more try if something changed in between."""
    for _ in range(2):
        first = read()
        if read() == first:
            return first
    raise SystemExit(f"backup failed: two reads of the {what} differ. Nothing was written to the scope.")


def read_whole_chip(scope):
    step = 0x10000
    parts = []
    for at in range(0, fmt.FLASH_SIZE, step):
        parts.append(scope.read_flash(fmt.FLASH + at, step))
        print(".", end="", flush=True)
    print(flush=True)
    return b"".join(parts)


def read_chip(length=fmt.FLASH_SIZE):
    """The chip's flash from a running scope; None when its firmware cannot do that."""
    try:
        scope = Scope(None)
    except DeviceBusyError as error:
        raise SystemExit(f"{error}. Nothing was written to the scope.")
    except (OSError, ValueError):
        return None
    try:
        if length == fmt.FLASH_SIZE:
            print("reading the chip twice ", end="", flush=True)
            return twice(lambda: read_whole_chip(scope), "chip")
        return scope.read_flash(fmt.FLASH, length)
    except UnsupportedCommand:
        return None
    except (OSError, ValueError, TimeoutError) as error:
        raise SystemExit(f"backup failed: {error}. Nothing was written to the scope.")
    finally:
        scope.close()


def save(folder, name, data):
    """Write a file of the backup and read it back."""
    path = folder / name
    path.write_bytes(data)
    if path.read_bytes() != data:
        raise SystemExit(f"backup failed: {path} does not read back. Nothing was written to the scope.")


def write_sums(folder):
    names = sorted(p.name for p in folder.iterdir() if p.name in ("flash.bin", "disk.img", "settings.bin",
                                                                  "README.txt", "flash-after-install.bin"))
    (folder / "SHA256SUMS.txt").write_text(
        "".join(f"{hashlib.sha256((folder / n).read_bytes()).hexdigest()}  {n}\n" for n in names),
        encoding="ascii", newline="\n")


def licence_line(flash):
    return f"LICENCE: {fmt.licence(flash):08X} (hex), the 32-bit word at chip address 0x080000FC\n"


def readme(flash, settings):
    text = ["Backup of one DS213 oscilloscope. It is private to that device: do not publish it.\n",
            "disk.img      the whole 8 MB USB disk: your files, and in one reserved sector the\n"
            "              settings of this project's firmware. Factory settings and calibration\n"
            "              are the <serial>.PRM file on it.\n"]
    if flash:
        text.append("flash.bin     the whole 512 KB chip flash: bootloader, application, FPGA image, logo.\n")
        if settings:
            text.append("settings.bin  the 4096-byte settings sector (also inside disk.img).\n")
        text.append("\n" + licence_line(flash)
                    + "Keep this number. Only a chip erase or a bootloader write over SWD can lose it.\n")
    else:
        text.append("\nNOT IN THIS BACKUP: the chip flash (bootloader, factory application, FPGA image,\n"
                    "logo, licence number). The scope's firmware could not be read before the install.\n"
                    "Write down the serial and licence numbers the scope shows when it starts.\n")
    text.append("\nRestore (from the repository folder):\n"
                "  python DS213-TRAFOIA/host/flash_usb.py --restore <this folder>\n"
                "      puts back the application from flash.bin and the settings. Needs flash.bin.\n"
                "  add --restore-disk to write disk.img back over the disk. Every file on it is replaced.\n"
                "A factory application is not restored this way: flash the maker's .hex, then copy your\n"
                "<serial>.PRM file back. This project's firmware deletes that file when it starts.\n"
                "Bootloader, FPGA image and logo can only be written over SWD. Never do a full chip\n"
                "erase without a full flash.bin of this scope.\n")
    return "".join(text).encode("ascii")


def new_backup_folder(name=None):
    folder = Path(name) if name else BACKUPS / datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    if folder.exists() and any(folder.iterdir()):
        if name:
            raise SystemExit(f"{folder} is not empty: name an empty folder for the backup")
        folder = folder.with_name(folder.name + f"-{time.monotonic_ns() % 100000}")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def back_up(folder):
    """Write a backup of the running scope into folder. Returns the flash image or None."""
    disk_path = scope_disk()
    flash = read_chip()
    if flash is not None and fmt.licence(flash) is None:
        raise SystemExit("STOP: the chip read holds no licence number at 0x080000FC, so this backup would not "
                         "be complete.\nNothing was written to the scope.")
    print("reading the USB disk twice, about 5 minutes each time", flush=True)
    disk = twice(lambda: windows_disk.read_image(disk_path), "USB disk")
    if len(disk) != fmt.DISK_SIZE:
        raise SystemExit(f"backup failed: the disk read gave {len(disk)} bytes")
    if flash is None and disk[RSP_AT:RSP_AT + 8] == b"DS213RSP":
        scope = None
        try:
            scope = Scope(None)
            scope.read_flash(fmt.FLASH, 256)
        except UnsupportedCommand:
            pass                      # an older revision of this firmware
        except (OSError, ValueError, TimeoutError) as error:
            raise SystemExit(f"backup failed: the scope runs this firmware but does not answer ({error}). "
                             "Close other programs that use it. Nothing was written to the scope.")
        finally:
            if scope:
                scope.close()
    settings = disk[fmt.SETTINGS_LBA * fmt.SECTOR:(fmt.SETTINGS_LBA + 1) * fmt.SECTOR]
    keep = flash is not None and fmt.settings_ok(settings)
    save(folder, "disk.img", disk)
    if flash is not None:
        save(folder, "flash.bin", flash)
    if keep:
        save(folder, "settings.bin", settings)
    save(folder, "README.txt", readme(flash, keep))
    write_sums(folder)
    print(f"backup in {folder}")
    if flash is None:
        print("NOT BACKED UP: the chip flash (bootloader, factory application, FPGA image, logo, licence "
              "number).\nThis firmware cannot be read out. Write down the serial and licence numbers shown "
              "at start-up.\nThe chip is read after the install.")
    else:
        print("licence number present, written to the backup's README.txt")
        if fmt.boot_crc(flash) != fmt.BOOT_CRC:
            print("Note: this bootloader is not the one this project knows. --restore will refuse this image.")
    return flash


def after_install(scope, folder, before):
    """Compare bootloader and licence with the backup, or make the first copy of them."""
    if before is not None:
        same = scope.read_flash(fmt.FLASH, fmt.BOOT_SIZE) == before[:fmt.BOOT_SIZE]
        print("bootloader and licence unchanged" if same else
              "!!! WARNING: the bootloader or licence differs from the backup. Keep the backup and do not "
              "erase the chip !!!")
        return same
    if folder is None:
        return True
    print("reading the chip into the backup ", end="", flush=True)
    flash = read_whole_chip(scope)
    if flash != read_whole_chip(scope) or fmt.licence(flash) is None:
        print("!!! WARNING: the chip did not read cleanly, or holds no licence number. Nothing was saved. !!!")
        return False
    save(folder, "flash-after-install.bin", flash)
    with open(folder / "README.txt", "ab") as out:
        out.write(("\nflash-after-install.bin  the chip after the install: the original bootloader, FPGA image "
                   "and logo,\nwith this project's application.\n" + licence_line(flash)).encode("ascii"))
    write_sums(folder)
    print("licence number present, written to the backup's README.txt")
    return True


# ---------------------------------------------------------------- restore
def check_folder(folder):
    """The backup's files must still be what they were."""
    sums = folder / "SHA256SUMS.txt"
    if not sums.is_file():
        raise SystemExit(f"{folder} is not a backup folder (no SHA256SUMS.txt)")
    names = []
    for line in sums.read_text(encoding="ascii").splitlines():
        digest, name = line.split("  ", 1)
        if not (folder / name).is_file() or hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
            raise SystemExit(f"refusing: {name} in {folder} is missing or changed since the backup")
        names.append(name)
    return names


def restorable(folder, names):
    """The flash image of a backup that may be restored, or None when it has none."""
    if "flash.bin" not in names:
        return None
    flash = (folder / "flash.bin").read_bytes()
    if len(flash) != fmt.FLASH_SIZE:
        raise SystemExit(f"refusing flash.bin: {len(flash)} bytes, expected {fmt.FLASH_SIZE}")
    if fmt.boot_crc(flash) != fmt.BOOT_CRC:
        raise SystemExit("refusing flash.bin: its bootloader checksum is not the known one")
    if fmt.licence(flash) is None:
        raise SystemExit("refusing flash.bin: it holds no licence number")
    return flash


def put_settings(folder, flash):
    path = folder / "settings.bin"
    if not path.is_file() or not fmt.settings_ok(path.read_bytes()):
        print("this backup holds no usable settings; the settings in the scope stay as they are")
        return 0
    scope = open_scope()
    if not scope:
        print("settings NOT restored: the scope does not answer")
        return 1
    drive = scope.dev[-2:] + "\\"
    scope.close()
    target = Path(drive) / "BACKUP.BIN"
    old = target.stat().st_size if target.is_file() else 0
    if shutil.disk_usage(drive).free + old < fmt.FILE_SIZE:
        print("settings NOT restored: the scope's disk needs 520 KB free. Delete something there and try again")
        return 1
    if old:
        kept = folder / time.strftime("BACKUP-from-scope-%Y%m%d-%H%M%S.BIN")
        kept.write_bytes(target.read_bytes())
        print(f"the BACKUP.BIN that was on the scope is now {kept}")
    with open(target, "wb") as out:
        out.write(fmt.make(flash, path.read_bytes()))
        out.flush()
        os.fsync(out.fileno())
    scope = open_scope()
    if not scope:
        print("settings NOT restored: the scope does not answer")
        return 1
    try:
        code = scope.restore_settings()
        if code:
            print(f"settings NOT restored: {BACKUP_CODES[code]}")
            return 1
        try:
            scope.reboot()
        except TimeoutError as error:
            print(f"settings restored, but the restart failed: {error}\nSwitch the scope off and on to use them.")
            return 1
        print("settings restored; the scope restarts")
    except UnsupportedCommand:
        print("settings not written back: this firmware cannot do it. They stay as they are now.")
        return 0
    finally:
        scope.close()
    time.sleep(2)                                      # let it go before looking for it again
    scope_back(60).close()
    return 0


def tail_marked(disk):
    """The firmware shows the unused clusters 2037-2042 as bad, whatever the disk holds."""
    disk = bytearray(disk)
    for fat in (0x1000, 0x2000):
        for c in range(2037, 2043):
            at, shift = fat + c + c // 2, (c & 1) * 4
            word = disk[at] | disk[at + 1] << 8
            if not word >> shift & 0xFFF:
                word |= 0xFF7 << shift
                disk[at], disk[at + 1] = word & 0xFF, word >> 8
    return bytes(disk)


def put_disk(folder, names):
    if "disk.img" not in names:
        raise SystemExit("this backup holds no disk image")
    data = (folder / "disk.img").read_bytes()
    if len(data) != fmt.DISK_SIZE:
        raise SystemExit("refusing disk.img: wrong size")
    path = scope_disk()
    print("writing the disk image; do not unplug", flush=True)
    windows_disk.write_image(path, data, fmt.SETTINGS_LBA)
    end = fmt.SETTINGS_LBA * fmt.SECTOR
    if tail_marked(windows_disk.read_image(path)[:end]) != tail_marked(data[:end]):
        print("MISMATCH: the disk does not read back as written")
        return 1
    print("disk restored; unplug and replug the USB cable")
    return 0


def restore(a):
    folder = Path(a.restore)
    names = check_folder(folder)
    flash = restorable(folder, names)
    if flash is None and not a.restore_disk:
        raise SystemExit("this backup holds no application from before an install (the scope could not be read "
                         "then).\nFor a factory scope flash the maker's .hex; to put the files back add "
                         "--restore-disk.")
    hexfile = None
    if flash is not None:
        try:
            data = fmt.app_hex(flash)
        except ValueError as error:
            raise SystemExit(f"refusing flash.bin: {error}")
        hexfile = folder / "restore-app.hex"
        hexfile.write_bytes(data)
    if dfu_drive() and not a.no_backup:
        raise SystemExit("the scope is in update mode, where no backup is possible. Power-cycle it, or add "
                         "--no-backup.")
    new = None if a.no_backup else new_backup_folder(a.backup_dir)
    before = back_up(new) if new else None
    status = 0
    if hexfile:
        chip = before if before is not None else (None if dfu_drive() else read_chip(fmt.BOOT_SIZE))
        if chip is not None and chip[:fmt.BOOT_SIZE] != flash[:fmt.BOOT_SIZE]:
            raise SystemExit("refusing: the bootloader and licence in this backup are not this scope's. "
                             "Nothing was written.")
        status = install(hexfile, a.button, new, before)
        if not status:
            status = put_settings(folder, flash)
    if a.restore_disk and not status:
        status = put_disk(folder, names)
    return status


# ---------------------------------------------------------------- install
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("hexfile", nargs="?", default=HERE.parent / "build/DS213_GCC.hex")
    ap.add_argument("--button", action="store_true", help="do not try the software entry")
    ap.add_argument("--backup-dir", help="empty folder for the backup")
    ap.add_argument("--no-backup", action="store_true", help="flash without a backup")
    ap.add_argument("--backup-only", action="store_true", help="make the backup and stop")
    ap.add_argument("--restore", metavar="FOLDER", help="put back what a backup folder holds")
    ap.add_argument("--no-ai-files", action="store_true",
                    help="do not put the AI guide (DS213AI.MD, DS213PC.ZIP) on the scope's disk")
    ap.add_argument("--restore-disk", action="store_true", help="with --restore: overwrite the disk too")
    a = ap.parse_args(argv)
    if a.restore_disk and not a.restore:
        ap.error("--restore-disk needs --restore")
    if a.backup_only and (a.no_backup or a.restore):
        ap.error("--backup-only goes on its own")
    if sys.platform != "win32":
        raise SystemExit("Windows only. On Linux: ds213ctl.py dfu, then recovery/dfuload (docs/INSTALL.md).")
    if hasattr(ctypes, "windll"):
        ctypes.windll.kernel32.SetErrorMode(1)         # no "insert a disk" boxes
    if a.restore:
        return restore(a)
    if a.backup_only:
        back_up(new_backup_folder(a.backup_dir))
        return 0
    from dfu_write_windows import validate_hex
    try:
        validate_hex(Path(a.hexfile).read_bytes())     # before anything is touched
    except (OSError, RuntimeError) as error:
        raise SystemExit(f"{a.hexfile}: {error}")
    folder = before = None
    if not a.no_backup:
        if dfu_drive():
            raise SystemExit("the scope is in update mode, where no backup is possible. Power-cycle it, or add "
                             "--no-backup.")
        folder = new_backup_folder(a.backup_dir)
        before = back_up(folder)
    failed = install(a.hexfile, a.button, folder, before)
    if not failed and not a.no_ai_files:
        put_ai_files()
    return failed


def put_ai_files():
    """The guide for AI assistants, on the scope's own disk. The install stands without it."""
    try:
        sys.path.insert(0, str(HERE.parents[1] / "tools" / "usb_files"))
        import make_ai_files
        disk = scope_disk()                            # \\.\E:
        print("on the scope's disk for AI assistants:", ", ".join(make_ai_files.put(Path(disk[-2:] + "\\"))))
    except (OSError, SystemExit, ImportError) as error:
        print(f"the AI guide was not written ({error}). Later: python tools/usb_files/make_ai_files.py <scope disk>")


def install(hexfile, button, folder=None, before=None):
    from dfu_write_windows import write_dfu
    image = load_hex(hexfile)

    entered = None
    if not dfu_drive() and not button:
        scope = open_scope()
        if scope:
            sys.stdout.flush()
            try:
                print("DFU mode requested:", scope.enter_dfu())
                entered = time.monotonic()
            except (OSError, ValueError, TimeoutError) as error:
                print(f"no software entry ({error})")
            scope.close()
    if entered is None and not dfu_drive():
        print("Power the scope off, hold Pause, power it on.", flush=True)
    if entered:
        time.sleep(1.5)                                # let the scope restart first
    drive = wait_for("the DFU disk", dfu_drive, 25 if entered else 3000)
    if entered and time.monotonic() - entered > WRITE_BEFORE_S:
        raise SystemExit("the DFU disk came too late to write safely; the scope restarts by itself")
    time.sleep(0 if entered else 1.5)
    start = time.monotonic()
    while True:
        try:
            write_dfu(drive, Path(hexfile))
            break
        except PermissionError as error:               # another program has the new disk open; nothing written yet
            late = time.monotonic() - (entered or start) > WRITE_BEFORE_S
            if late:
                raise SystemExit(f"nothing was written: {error}")
            time.sleep(0.3)
    print(f"written in {time.monotonic() - start:.1f} s"
          + (f", {time.monotonic() - entered:.1f} s after the request" if entered else ""))
    if not entered:
        print("Power-cycle the scope now, no buttons.", flush=True)

    scope = scope_back(120 if entered else 600)
    try:
        print(scope.version())
        low, high = min(image) & ~255, (max(image) | 255) + 1
        flash = scope.read_flash(low, high - low)
        unchanged = after_install(scope, folder, before)
    except ValueError as error:
        raise SystemExit(f"flashed; this firmware cannot be read back ({error})")
    finally:
        scope.close()
    wrong = sum(flash[address - low] != byte for address, byte in image.items())
    print("VERIFIED" if not wrong else "MISMATCH", f"{len(image)} bytes, {wrong} differ")
    return 1 if wrong or not unchanged else 0


if __name__ == "__main__":
    sys.exit(main())
