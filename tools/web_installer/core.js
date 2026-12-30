/* DS213 installer: the checks and the file work. No page code here, so node can test it.
   Folders are File System Access API handles (or the fakes in fake.js). */
(function (root) {
  "use strict";
  const FLASH = 0x08000000, FLASH_SIZE = 0x80000, APP = 0x08008000, APP_END = 0x08040000;
  const SECTOR = 4096, FILE_SIZE = FLASH_SIZE + 2 * SECTOR, BOOT_SIZE = 0x8000, LICENCE_AT = 0xfc;
  const DFU_DISK = 2 * 1024 * 1024, HEX_AT = 0xf000, OUT_NAME = "DS213.HEX";
  const SKIP = ["system volume information", "$recycle.bin", ".trashes", ".spotlight-v100", ".fseventsd", "._.trashes", ".temporaryitems"];

  const CRC = new Uint32Array(256).map((_, n) => {
    for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1;
    return n >>> 0;
  });
  function crc32(bytes) {
    let c = 0xffffffff;
    for (let i = 0; i < bytes.length; i++) c = CRC[(c ^ bytes[i]) & 255] ^ (c >>> 8);
    return (c ^ 0xffffffff) >>> 0;
  }
  async function sha256(bytes) {
    const sum = await root.crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(sum), (b) => b.toString(16).padStart(2, "0")).join("");
  }
  const le32 = (b, at) => (b[at] | (b[at + 1] << 8) | (b[at + 2] << 16) | (b[at + 3] << 24)) >>> 0;
  const hex8 = (n) => n.toString(16).toUpperCase().padStart(8, "0");
  const same = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);

  /* ---- Intel HEX: the rules of validate_hex() in recovery/dfu_write_windows.py ---- */
  function parseHex(bytes) {
    if (!bytes.length) throw new Error("The file is empty.");
    if (HEX_AT + bytes.length > DFU_DISK) throw new Error("The file is too large for the update disk.");
    let text = "";
    for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    const image = new Uint8Array(APP_END - APP).fill(0xff), used = new Uint8Array(APP_END - APP);
    let upper = 0, eof = false, count = 0;
    const lines = text.split(/\r\n|\r|\n/);
    for (let n = 0; n < lines.length; n++) {
      const line = lines[n], fail = (why) => { throw new Error(`Line ${n + 1}: ${why}.`); };
      if (!line) continue;
      if (!/^:(?:[0-9a-fA-F]{2})+$/.test(line)) fail("not an Intel HEX record");
      const r = [];
      for (let i = 1; i < line.length; i += 2) r.push(parseInt(line.substr(i, 2), 16));
      if (r.length < 5 || r.length !== r[0] + 5 || r.reduce((a, b) => a + b, 0) & 255) fail("wrong length or checksum");
      const size = r[0], address = (r[1] << 8) | r[2], kind = r[3], body = r.slice(4, 4 + size);
      if (kind === 0) {
        if (eof) fail("data after the end record");
        if (address + size > 0x10000) fail("record crosses a 64 KB boundary");
        const start = upper + address;
        if (size && (start < APP || start + size > APP_END)) fail("data outside the DS213 application area");
        body.forEach((b, i) => { image[start - APP + i] = b; used[start - APP + i] = 1; });
        count += size;
      } else if (kind === 1) {
        if (size || address) fail("bad end record");
        eof = true;
      } else if (kind === 2 || kind === 4) {
        if (size !== 2 || address) fail("bad address record");
        upper = ((body[0] << 8) | body[1]) * (kind === 2 ? 16 : 65536);
      } else if (kind === 3 || kind === 5) {
        if (size !== 4) fail("bad start address record");
      } else fail(`unsupported record type ${kind}`);
    }
    if (!eof) throw new Error("The file has no end record. It may be cut short.");
    if (!count) throw new Error("The file holds no firmware.");
    for (let page = 0; page < used.length; page += 2048)       /* the bootloader erases a page at its first address */
      if (!used[page] && used.subarray(page, page + 2048).includes(1))
        throw new Error("The firmware does not begin at the start of a page, so the scope would not erase it first.");
    return { count, image, used };
  }

  /* ---- BACKUP.BIN (Program/APP/BackupFmt.h) ---- */
  function licenceOf(flash) {
    if (flash.length < LICENCE_AT + 4) return null;
    const v = le32(flash, LICENCE_AT);
    return v === 0 || v === 0xffffffff ? null : v;
  }
  function checkBackup(data) {
    if (data.length !== FILE_SIZE) throw new Error(`Wrong size: ${data.length} bytes, expected ${FILE_SIZE}.`);
    const flash = data.subarray(0, FLASH_SIZE), settings = data.subarray(FLASH_SIZE, FLASH_SIZE + SECTOR);
    const tail = data.subarray(FILE_SIZE - SECTOR);
    if (String.fromCharCode(...tail.subarray(0, 8)) !== "DS213BAK" || le32(tail, 32) !== crc32(tail.subarray(0, 32)))
      throw new Error("Not a DS213 backup, or its last block is damaged.");
    if (le32(tail, 8) !== 1 || le32(tail, 16) !== FLASH_SIZE || le32(tail, 20) !== SECTOR)
      throw new Error("Unknown backup format.");
    if (crc32(flash) !== le32(tail, 24)) throw new Error("The program copy is damaged (checksum).");
    if (crc32(settings) !== le32(tail, 28)) throw new Error("The settings copy is damaged (checksum).");
    const licence = licenceOf(flash);
    if (licence === null) throw new Error("The backup holds no licence number.");
    return { firmware: le32(tail, 12), flash, settings, licence };
  }
  /* How many bytes of the firmware file differ from the flash read in a backup. */
  function compareApp(flash, hex) {
    let wrong = 0;
    for (let i = 0; i < hex.used.length; i++) if (hex.used[i] && flash[APP - FLASH + i] !== hex.image[i]) wrong++;
    return wrong;
  }

  /* ---- folders ---- */
  const read = async (handle) => new Uint8Array(await (await handle.getFile()).arrayBuffer());
  async function write(dir, name, bytes) {
    const handle = await dir.getFileHandle(name, { create: true });
    const out = await handle.createWritable();
    try {
      await out.write(bytes);
      await out.close();
    } catch (error) {
      try { await out.abort(); } catch (_) { /* already gone */ }
      throw error;
    }
    return handle;
  }
  async function listFiles(dir, prefix = "") {
    const found = [];
    for await (const [name, handle] of dir.entries()) {
      if (SKIP.includes(name.toLowerCase()) || name.toLowerCase().endsWith(".crswap")) continue;
      if (handle.kind === "directory") found.push(...(await listFiles(handle, `${prefix}${name}/`)));
      else found.push({ path: prefix + name, name, handle });
    }
    return found;
  }

  /* Copy every file of the scope's disk into a new folder inside `dest`, and read each copy back. */
  async function backUp(source, dest, stamp, report = () => {}) {
    if ((await source.isSameEntry(dest)) || (await source.resolve(dest)) !== null)
      throw new Error("Pick a folder on your computer, not on the scope.");
    const files = await listFiles(source);
    if (files.some((f) => /^DS213.*\.(HEX|RDY|ERR)$/i.test(f.name)))
      throw new Error("This looks like the update disk. Pick the scope's normal disk.");
    const folderName = `ds213-backup-${stamp}`;
    const folder = await dest.getDirectoryHandle(folderName, { create: true });
    const done = [];
    let backup = null, backupError = null;
    for (const file of files) {
      report(`Copying ${file.path}`);
      const bytes = await read(file.handle), sum = await sha256(bytes);
      const parts = file.path.split("/");
      let into = folder;
      for (const part of parts.slice(0, -1)) into = await into.getDirectoryHandle(part, { create: true });
      const copy = await write(into, file.name, bytes);
      if ((await sha256(await read(copy))) !== sum)
        throw new Error(`The copy of ${file.path} does not match. The backup is not complete.`);
      done.push({ path: file.path, size: bytes.length, sum });
      if (file.path.toUpperCase() === "BACKUP.BIN") {
        try { backup = checkBackup(bytes); } catch (error) { backupError = error.message; }
      }
    }
    const note = ["Copy of the files on one DS213 scope disk. Keep it private: do not publish it.", ""];
    if (backup)
      note.push("BACKUP.BIN holds the whole chip and the settings. Its checksums were correct.",
        `LICENCE: ${hex8(backup.licence)} (hex), the 32-bit word at chip address 0x080000FC`);
    else note.push("No good BACKUP.BIN: this copy does not hold the scope's program or licence number.",
      "Write down the serial and licence numbers the scope shows when it starts.");
    note.push("", "Never do a full chip erase over SWD without a full backup of this chip.", "");
    await write(folder, "README.ds213.txt", new TextEncoder().encode(note.join("\r\n")));
    await write(folder, "SHA256SUMS.ds213.txt",
      new TextEncoder().encode(done.map((f) => `${f.sum}  ${f.path}\n`).join("")));
    const hasSettings = files.some((f) => /\.PRM$/i.test(f.name));
    return { folderName, files: done, backup, backupError, looksLikeScope: hasSettings || !!backup };
  }

  /* Is the picked folder the update (DFU) disk? A browser cannot read a disk's name, so this
     refuses anything that holds what the scope's normal disk holds, a named folder (a Windows drive
     has no name here, other systems give the disk's own) and a disk that already took a file. */
  const SCOPE_FILE = /^(BACKUP\.BIN|DS213AI\.MD|DS213PC\.ZIP|(LOGO|BOOT)\.BMP|WAVE\d\.TXT|IMAGE\d*\.BMP|SGNAL\d*\.(BUF|CSV)|TRACK\d*\.DAT|.*\.PRM|.*\.BAK)$/i;
  async function checkUpdateDisk(dir, backedUp = []) {
    const copied = new Set(backedUp.map((f) => f.path.toUpperCase()));
    const others = [];
    let marked = false;
    for await (const [name, handle] of dir.entries()) {
      if (name === "._.Trashes") marked = true;
      if (SKIP.includes(name.toLowerCase())) continue;
      if (handle.kind === "directory")
        return { ok: false, why: `It holds a folder (${name}). The update disk has none.` };
      if (/\.(RDY|ERR|NOT)$/i.test(name))
        return { ok: false, why: `It already took a file (${name}). Switch the scope off and start again at step 1.` };
      if (/\.(HEX|CRSWAP)$/i.test(name)) continue;
      if (SCOPE_FILE.test(name) || copied.has(name.toUpperCase()))
        return { ok: false, why: `It holds ${name}. This is the scope's normal disk, or a copy of it.` };
      others.push(name);
    }
    if (others.length > 4) return { ok: false, why: "It holds many files. The update disk does not." };
    const label = dir.name.replace(/[\\/]/g, "");
    if (label && !/^[a-z]:?$/i.test(label) && !/^DFU/i.test(label))
      return { ok: false, why: `It is a folder or disk named ${label}.` };
    /* the scope's own DFU disk (V3.73C) carries these; the normal disk of an updated scope can be empty */
    return { ok: true, others, sure: /^DFU/i.test(label) || marked };
  }

  /* The bootloader (V3.73C, read from its code and proven on a scope) programs each 512-byte sector as it
     arrives. It ignores the start of the disk and the first 4 KB behind what was there before, without an
     error, so a file can lose its head or be ignored whole. Harmless records in whole sectors go first:
     whatever is ignored is ignored from those. Nothing may follow the end record. */
  const FILLER = (":020000040800F2\r\n".repeat(19) + ":0400000508000000EF\r\n".repeat(9)).repeat(32);
  function updateFile(bytes) {
    const lines = new TextDecoder().decode(bytes).toUpperCase().split(/\s+/).filter(Boolean);
    const end = lines.findIndex((l) => l.slice(7, 9) === "01");
    return new TextEncoder().encode(FILLER + lines.slice(0, end + 1).join("\r\n") + "\r\n");
  }
  /* The scope renames DS213.HEX: .RDY means no error so far, .ERR an error, .NOT a wrong address. The disk drops out for a moment
     when it does, so a failed look only means "look again". */
  async function updateResult(dir, wait = 20000) {
    for (const until = Date.now() + wait; ;) {
      try {
        for await (const [name] of dir.entries()) {
          if (/^DS213\.(ERR|NOT)$/i.test(name)) return "rejected";
          if (/^DS213\.RDY$/i.test(name)) return "accepted";
        }
      } catch (_) { /* gone for now */ }
      if (Date.now() >= until) return "unknown";
      await new Promise((next) => setTimeout(next, 250));
    }
  }
  /* The firmware goes in a file whose name starts with _ : the bootloader leaves such names alone, also the
     browser's temporary copy, so nothing interrupts the data. Then one sector that starts with a line feed: the
     bootloader takes that only right behind the end record, so a firmware that is not there yet is an error.
     An empty DS213.HEX then asks for the result.
     Programming takes about 55 bytes per ms; much faster means the data did not reach the chip. */
  async function writeFirmware(dir, bytes, backedUp, wait = 20000, fastest = 150) {
    const disk = await checkUpdateDisk(dir, backedUp);
    if (!disk.ok) throw new Error(disk.why);
    parseHex(bytes);
    const data = updateFile(bytes), start = Date.now();
    await write(dir, "_" + OUT_NAME, data);
    const tooFast = Date.now() - start < data.length / fastest;
    try {
      await write(dir, "_END.HEX", new Uint8Array(512).fill(10));
      await dir.getFileHandle(OUT_NAME, { create: true });
    } catch (_) { /* the disk drops out as soon as it sees the name */ }
    const result = await updateResult(dir, wait);
    return result === "accepted" && tooFast ? "unknown" : result;
  }

  /* Small files for the scope's normal disk. Says whether the folder looks like that disk: a new one can be empty. */
  async function putFiles(dir, files) {
    if (/^DFU/i.test(dir.name)) throw new Error("That is the DFU disk. Switch the scope off and on, then pick its normal disk.");
    let known = false;
    for await (const [name] of dir.entries()) {
      known = known || SCOPE_FILE.test(name);
      if (/^_?DS213\.(HEX|RDY|ERR|NOT)$/i.test(name) || name === "._.Trashes")
        throw new Error("This looks like the DFU disk. Switch the scope off and on, then pick its normal disk.");
    }
    for (const f of files) {
      const copy = await write(dir, f.name, f.bytes);
      if (!same(await read(copy), f.bytes)) throw new Error(`${f.name} does not read back as written. Try again.`);
    }
    return known;
  }

  /* After the install: BACKUP.BIN made by the new firmware shows what is in the chip. */
  async function verifyInstall(source, hex, before) {
    let bytes;
    try {
      bytes = await read(await source.getFileHandle("BACKUP.BIN"));
    } catch (_) {
      throw new Error("No BACKUP.BIN here. On the scope, run Back up to USB disk and wait until the disk is back.");
    }
    const after = checkBackup(bytes);
    return {
      wrong: compareApp(after.flash, hex),
      boot: before ? same(after.flash.subarray(0, BOOT_SIZE), before.flash.subarray(0, BOOT_SIZE)) : null,
      licence: after.licence,
    };
  }

  const api = { FLASH, FLASH_SIZE, APP, APP_END, SECTOR, FILE_SIZE, BOOT_SIZE, LICENCE_AT, OUT_NAME,
    crc32, sha256, hex8, parseHex, licenceOf, checkBackup, compareApp, listFiles, backUp,
    checkUpdateDisk, updateFile, writeFirmware, updateResult, putFiles, verifyInstall, read, write };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.DS213 = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
