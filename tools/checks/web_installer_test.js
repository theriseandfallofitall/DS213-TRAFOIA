/* Checks of the web installer's logic on in-memory folders. Run: node this-file [hex file]. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const DS = require("../web_installer/core.js");
const Fake = require("../web_installer/fake.js");

const bytes = (text) => new TextEncoder().encode(text);
const rec = (address, kind, data = []) => Fake.record(address, kind, data);
const upper = rec(0, 4, [8, 0]), end = rec(0, 1);
const tests = [];
const test = (name, run) => tests.push({ name, run });

test("hex: a good file is read", () => {
  const hex = DS.parseHex(bytes(upper + rec(0x8000, 0, [1, 2, 3]) + end));
  assert.equal(hex.count, 3);
  assert.deepEqual(Array.from(hex.image.subarray(0, 4)), [1, 2, 3, 255]);
});
test("hex: bad files are refused", () => {
  const good = upper + rec(0x8000, 0, [1, 2]) + end;
  const bad = {
    empty: "", text: "hello\r\n", checksum: good.replace("0102", "0103"), "no end": upper + rec(0x8000, 0, [1]),
    "no data": upper + end, "after end": good + rec(0x8002, 0, [1]),
    bootloader: upper + rec(0, 0, [1]) + end, below: upper + rec(0x7fff, 0, [1, 2]) + end,
    above: rec(0, 4, [8, 4]) + rec(0, 0, [1]) + end, "no upper address": rec(0x8000, 0, [1]) + end,
    "64k": rec(0, 4, [8, 0]) + rec(0xffff, 0, [1, 2]) + end, type: upper + rec(0, 6) + end + rec(0x8000, 0, [1]),
    "end with data": upper + rec(0x8000, 0, [1]) + rec(0, 1, [1]), "short upper": rec(0, 4, [8]) + end,
    "odd": ":000000001FF\r\n",
  };
  for (const [name, text] of Object.entries(bad)) assert.throws(() => DS.parseHex(bytes(text)), Error, name);
});

test("backup: checked like the firmware writes it", () => {
  const flash = Fake.demoFlash(DS.parseHex(Fake.demoHex()));
  const data = Fake.demoBackup(flash);
  const parsed = DS.checkBackup(data);
  assert.equal(parsed.licence, 0x12345678);
  assert.equal(parsed.firmware, 8);
  for (const at of [5000, DS.FLASH_SIZE + 3, DS.FILE_SIZE - DS.SECTOR, DS.FILE_SIZE - DS.SECTOR + 24]) {
    const broken = data.slice();
    broken[at] ^= 1;
    assert.throws(() => DS.checkBackup(broken));
  }
  assert.throws(() => DS.checkBackup(data.subarray(1)), /size/);
  for (const none of [0, 0xffffffff])
    assert.throws(() => DS.checkBackup(Fake.demoBackup(Fake.demoFlash(DS.parseHex(Fake.demoHex()), none))), /licence/);
});

test("copy: every file is copied, read back and listed with its checksum", async () => {
  const b = Fake.bench();
  const copy = await DS.backUp(b.scope, b.computer, "1");
  assert.equal(copy.files.length, 3);
  assert.equal(copy.backup.licence, 0x12345678);
  assert.ok(copy.looksLikeScope);
  const folder = await b.computer.getDirectoryHandle("ds213-backup-1");
  const text = async (name) => new TextDecoder().decode(await DS.read(await folder.getFileHandle(name)));
  assert.match(await text("README.ds213.txt"), /LICENCE: 12345678 \(hex\).*0x080000FC/);
  const prm = copy.files.find((f) => f.path === "00000000.PRM");
  assert.ok((await text("SHA256SUMS.ds213.txt")).includes(`${prm.sum}  00000000.PRM`));
  assert.equal(await text("00000000.PRM"), "demo settings");
});
test("copy: a copy that differs stops it", async () => {
  const b = Fake.bench();
  const make = b.computer.getDirectoryHandle.bind(b.computer);
  b.computer.getDirectoryHandle = async (...args) => {
    const dir = await make(...args);
    dir.spoil = (data) => data.subarray(1);
    return dir;
  };
  await assert.rejects(DS.backUp(b.scope, b.computer, "1"), /does not match/);
});
test("copy: not onto the scope, not from the update disk", async () => {
  const b = Fake.bench();
  await assert.rejects(DS.backUp(b.scope, b.scope, "1"), /not on the scope/);
  await assert.rejects(DS.backUp(new Fake.MemDir("x", { "DS213.RDY": bytes("") }), b.computer, "1"), /update disk/);
});

test("update disk: the normal disk and folders are refused", async () => {
  const b = Fake.bench();
  const copy = await DS.backUp(b.scope, b.computer, "1");
  for (const dir of [b.scope, b.computer, new Fake.MemDir("a", { "00000000.PRM": bytes("") }),
    new Fake.MemDir("b", { "IMAGE001.BMP": bytes("") })])
    assert.equal((await DS.checkUpdateDisk(dir, copy.files)).ok, false);
  await assert.rejects(DS.writeFirmware(b.scope, b.hexBytes, copy.files), /normal disk/);
  assert.equal(b.scope.items.has("DS213.HEX"), false);
  assert.equal((await DS.checkUpdateDisk(Fake.updateDisk(), copy.files)).ok, true);
});
test("update disk: named folders, the pictures and an already used disk are refused", async () => {
  for (const dir of [new Fake.MemDir("Documents"), new Fake.MemDir("", { "BOOT.BMP": bytes("") }),
    new Fake.MemDir("", { "DS213.RDY": bytes("") }), new Fake.MemDir("DFU V3", { "DS213.ERR": bytes("") })]) {
    await assert.rejects(DS.writeFirmware(dir, Fake.demoHex(), [], 0));
    assert.equal(dir.items.has("DS213.HEX"), false);
  }
  for (const name of ["", "\\", "E:\\", "DFU V3_73_C"])
    assert.equal((await DS.checkUpdateDisk(new Fake.MemDir(name))).ok, true, name);
});
test("update disk: recognised by its name or its own marker files", async () => {
  const sure = async (dir) => (await DS.checkUpdateDisk(dir)).sure;
  assert.equal(await sure(new Fake.MemDir("", { "._.Trashes": bytes("") })), true);
  assert.equal(await sure(new Fake.MemDir("DFU_V3_73C0")), true);
  assert.equal(await sure(new Fake.MemDir("")), false);
  assert.equal(await sure(new Fake.MemDir("", { "NOTES.TXT": bytes("") })), false);
});
const send = (disk, hex, wait = 3000) => DS.writeFirmware(disk, hex, [], wait, Infinity);
test("write: a disk that says nothing is not a success, a late answer is, also after a drop-out", async () => {
  const quiet = new Fake.MemDir("");
  assert.equal(await send(quiet, Fake.demoHex(), 0), "unknown");
  const late = new Fake.MemDir(""), entries = late.entries.bind(late);
  let back = 0;
  late.entries = async function* () {
    if (late.items.has("DS213.HEX") && !back) back = Date.now() + 600;
    if (back && Date.now() < back) throw new Error("the disk is gone");
    if (back) late.items.set("DS213.RDY", late.items.get("DS213.HEX"));
    yield* entries();
  };
  assert.equal(await send(late, Fake.demoHex()), "accepted");
});
test("write: the file is checked first and the scope's answer is read", async () => {
  const disk = Fake.updateDisk();
  await assert.rejects(send(disk, bytes("nonsense")));
  assert.equal(disk.items.size, 0);
  assert.equal(await send(disk, Fake.demoHex()), "accepted");
  const spoiled = Fake.updateDisk();
  spoiled.spoil = (data) => { data[17000] ^= 1; return data; };
  assert.equal(await send(spoiled, Fake.demoHex()), "rejected");
});
test("write: whatever the scope ignores at the start, the whole firmware arrives", async () => {
  const want = DS.parseHex(Fake.demoHex());
  for (const skip of [0, 1, 8, 16, 32]) {
    let got = null;
    assert.equal(await send(Fake.updateDisk((hex) => { got = hex; }, skip), Fake.demoHex()), "accepted");
    assert.deepEqual(Buffer.from(got.image), Buffer.from(want.image), `skip ${skip}`);
    assert.deepEqual(Buffer.from(got.used), Buffer.from(want.used), `skip ${skip}`);
  }
});
test("write: the plain file the old page wrote is accepted by the scope but not installed", async () => {
  let got = null;
  const disk = Fake.updateDisk((hex) => { got = hex; });
  await DS.write(disk, "DS213.HEX", Fake.demoHex());
  assert.equal(await DS.updateResult(disk, 0), "accepted");
  assert.equal(got, null);
});
test("write: an end marker without the whole firmware before it is refused, so is .NOT", async () => {
  const lazy = Fake.updateDisk(), closed = lazy.closed;
  lazy.closed = (file) => (file.name === "_DS213.HEX" ? undefined : closed(file));    /* still in the computer */
  assert.equal(await send(lazy, Fake.demoHex()), "rejected");
  const not = new Fake.MemDir("", { "DS213.NOT": bytes("") });
  assert.equal(await DS.updateResult(not, 0), "rejected");
  assert.equal((await DS.checkUpdateDisk(not)).ok, false);
});
test("write: accepted, but far too fast to be programmed, is not a success", async () => {
  assert.equal(await DS.writeFirmware(Fake.updateDisk(), Fake.demoHex(), [], 3000, 0.01), "unknown");
});
test("write: filler in whole sectors, then the file unchanged; loose files are put in order", () => {
  const release = new Uint8Array(fs.readFileSync(path.join(__dirname, "../../release/DS213_scope.hex")));
  const out = DS.updateFile(release), filler = out.length - release.length;
  assert.equal(filler, 16384);
  assert.deepEqual(Buffer.from(out.subarray(filler)), Buffer.from(release));
  for (let at = 0; at < filler; at += 512) {
    const lines = Buffer.from(out.subarray(at, at + 512)).toString().split("\r\n");
    assert.equal(lines.pop(), "");
    for (const line of lines) {
      assert.match(line, /^:0[24]00000[45]/);
      assert.equal(Buffer.from(line.slice(1), "hex").reduce((a, v) => a + v, 0) & 255, 0);
    }
  }
  const text = Buffer.from(Fake.demoHex()).toString();
  assert.deepEqual(DS.updateFile(bytes(text.toLowerCase().replace(/\r/g, "") + "\n\n")), DS.updateFile(bytes(text)));
  assert.throws(() => DS.parseHex(bytes(upper + rec(0x8010, 0, [1, 2]) + end)), /start of a page/);
});

test("after the install: firmware, bootloader and licence are compared", async () => {
  const b = Fake.bench();
  const copy = await DS.backUp(b.scope, b.computer, "1");
  const hex = DS.parseHex(b.hexBytes);
  assert.ok((await DS.verifyInstall(b.scope, hex, copy.backup)).wrong > 0);
  assert.equal(await DS.writeFirmware(b.update, b.hexBytes, copy.files, 3000, Infinity), "accepted");
  assert.deepEqual(await DS.verifyInstall(b.scope, hex, copy.backup), { wrong: 0, boot: true, licence: 0x12345678 });
  const other = DS.checkBackup(Fake.demoBackup(Fake.demoFlash(hex, 0x11111111)));
  assert.equal((await DS.verifyInstall(b.scope, hex, other)).boot, false);
  await assert.rejects(DS.verifyInstall(new Fake.MemDir("x"), hex, null), /No BACKUP.BIN/);
});

test("the AI files go on the scope's normal disk only", async () => {
  const b = Fake.bench(), files = [{ name: "DS213AI.MD", bytes: new Uint8Array([1, 2]) }];
  assert.equal(await DS.putFiles(b.scope, files), true);
  assert.equal(await DS.putFiles(new Fake.MemDir("Documents"), files), false);
  assert.deepEqual([...b.scope.items.get("DS213AI.MD").bytes], [1, 2]);
  await assert.rejects(DS.putFiles(b.update, files), /DFU disk/);
  await assert.rejects(DS.putFiles(new Fake.MemDir("", { "DS213.RDY": new Uint8Array(0) }), files), /DFU disk/);
  assert.equal((await DS.checkUpdateDisk(new Fake.MemDir("", { "DS213AI.MD": new Uint8Array(1) }))).ok, false);
  const bad = new Fake.MemDir("");
  bad.spoil = (all) => all.fill(0);
  await assert.rejects(DS.putFiles(bad, files), /does not read back/);
});

test("the release firmware passes the page's own check", () => {
  const file = process.argv[2] || path.join(__dirname, "../../release/DS213_scope.hex");
  assert.ok(DS.parseHex(new Uint8Array(fs.readFileSync(file))).count > 1000);
});

(async () => {
  let failed = 0;
  for (const t of tests) {
    try {
      await t.run();
    } catch (error) {
      failed++;
      console.log("FAIL", t.name, "\n", error);
    }
  }
  console.log(`${tests.length - failed} of ${tests.length} web installer checks passed`);
  process.exit(failed ? 1 : 0);
})();
