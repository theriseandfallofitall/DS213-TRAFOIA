/* In-memory folders that behave like File System Access handles, and made-up data for the
   demo and the tests. Nothing here is real: the licence number is invented. */
(function (root) {
  "use strict";
  const DS = typeof module !== "undefined" && module.exports ? require("./core.js") : root.DS213;
  const gone = (name) => Object.assign(new Error(`${name} not found`), { name: "NotFoundError" });

  class MemFile {
    constructor(name, bytes, dir) { this.kind = "file"; this.name = name; this.bytes = bytes; this.dir = dir; }
    async getFile() {
      const bytes = this.bytes.slice();
      return { name: this.name, size: bytes.length, arrayBuffer: async () => bytes.buffer };
    }
    async createWritable() {
      const parts = [];
      return {
        write: async (data) => parts.push(new Uint8Array(data).slice()),
        close: async () => {
          const all = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
          parts.reduce((at, p) => (all.set(p, at), at + p.length), 0);
          this.bytes = this.dir.spoil ? this.dir.spoil(all) : all;
          if (this.dir.closed) this.dir.closed(this);
        },
        abort: async () => {},
      };
    }
  }
  class MemDir {
    constructor(name, files = {}) {
      this.kind = "directory"; this.name = name; this.items = new Map();
      for (const [n, bytes] of Object.entries(files)) this.items.set(n, new MemFile(n, bytes, this));
    }
    async *entries() { yield* Array.from(this.items.entries()); }
    async getFileHandle(name, options = {}) {
      if (!this.items.has(name)) {
        if (!options.create) throw gone(name);
        this.items.set(name, new MemFile(name, new Uint8Array(0), this));
      }
      return this.items.get(name);
    }
    async getDirectoryHandle(name, options = {}) {
      if (!this.items.has(name)) {
        if (!options.create) throw gone(name);
        this.items.set(name, new MemDir(name));
      }
      return this.items.get(name);
    }
    async isSameEntry(other) { return other === this; }
    async resolve(other) {
      if (other === this) return [];
      for (const [name, item] of this.items) {
        if (item === other) return [name];
        if (item.kind === "directory") {
          const below = await item.resolve(other);
          if (below) return [name, ...below];
        }
      }
      return null;
    }
  }
  /* The update disk, with the real bootloader's habits: it ignores the first sectors of a file, reads the rest
     as records from the start of a sector, renames a .HEX to .RDY when there was no error (also when it
     ignored everything) and forgets the error. A browser writes a .HEX through a temporary file, which
     only makes it start over. */
  function updateDisk(onAccept = () => {}, skip = 8) {
    const dir = new MemDir("DFU_V3_73C0"), plain = dir.getFileHandle.bind(dir);
    let ending = "RDY", ended = false;
    const rename = (file) => {
      dir.items.delete(file.name);
      file.name = file.name.replace(/\.[^.]*$/, "." + ending);
      dir.items.set(file.name, file);
      ending = "RDY";
      ended = false;
    };
    dir.closed = (file) => {
      if (!file.name.startsWith("_")) return rename(file);
      if (ended || file.name === "_END.HEX") {           /* only a line feed may follow the end record */
        if (!ended || file.bytes[0] !== 10) ending = "ERR";
        return undefined;
      }
      const taken = file.bytes.subarray(skip * 512);
      if (!taken.length) return undefined;
      try {
        if (taken[0] !== 58) throw new Error("not a record");
        const hex = DS.parseHex(taken);
        ended = true;
        onAccept(hex);
      } catch (_) { ending = "ERR"; }
      return undefined;
    };
    dir.getFileHandle = async (name, options = {}) => {
      const fresh = !dir.items.has(name), file = await plain(name, options);
      if (fresh && /^[^_].*\.HEX$/i.test(name)) setTimeout(() => dir.items.has(name) && !file.bytes.length && rename(file), 20);
      return file;
    };
    return dir;
  }

  function record(address, kind, data) {
    const r = [data.length, address >> 8, address & 255, kind, ...data];
    r.push(-r.reduce((a, b) => a + b, 0) & 255);
    return ":" + r.map((b) => b.toString(16).padStart(2, "0")).join("").toUpperCase() + "\r\n";
  }
  function demoHex(fill = 0x22) {
    let out = record(0, 4, [0x08, 0x00]) + record(0x8000, 0, [0, 0xc0, 0, 0x20, 9, 0x80, 0, 8]);
    for (let at = 0x8010; at < 0x8400; at += 16) out += record(at, 0, new Array(16).fill(fill));
    return new TextEncoder().encode(out + record(0, 1, []));
  }
  const DEMO_LICENCE = 0x12345678;
  function demoFlash(hex, licence = DEMO_LICENCE) {
    const flash = new Uint8Array(DS.FLASH_SIZE).fill(0xff);
    for (let i = 0; i < DS.BOOT_SIZE; i++) flash[i] = i % 251;
    new DataView(flash.buffer).setUint32(DS.LICENCE_AT, licence, true);
    hex.used.forEach((u, i) => { if (u) flash[DS.APP - DS.FLASH + i] = hex.image[i]; });
    return flash;
  }
  function demoBackup(flash) {
    const data = new Uint8Array(DS.FILE_SIZE), view = new DataView(data.buffer);
    const at = DS.FILE_SIZE - DS.SECTOR, settings = data.subarray(DS.FLASH_SIZE, DS.FLASH_SIZE + DS.SECTOR);
    data.set(flash);
    settings[0] = 0x10;
    settings[511] = 0xf0;
    data.set(new TextEncoder().encode("DS213BAK"), at);
    [1, 8, DS.FLASH_SIZE, DS.SECTOR, DS.crc32(flash), DS.crc32(settings)]
      .forEach((v, i) => view.setUint32(at + 8 + 4 * i, v, true));
    view.setUint32(at + 32, DS.crc32(data.subarray(at, at + 32)), true);
    return data;
  }
  /* A whole pretend bench: the scope's disk, a folder on the computer and the update disk. */
  function bench() {
    const hexBytes = demoHex();
    const old = demoFlash(DS.parseHex(demoHex(0x11)));
    const scope = new MemDir("scope", {
      "BACKUP.BIN": demoBackup(old),
      "00000000.PRM": new TextEncoder().encode("demo settings"),
      "WAVE0.TXT": new TextEncoder().encode("0 1 0\r\n"),
    });
    const computer = new MemDir("Documents");
    const update = updateDisk((hex) => { scope.items.get("BACKUP.BIN").bytes = demoBackup(demoFlash(hex)); });
    return { scope, computer, update, hexBytes };
  }

  const api = { MemDir, MemFile, updateDisk, demoHex, demoFlash, demoBackup, bench, record, DEMO_LICENCE };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.DS213Fake = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
