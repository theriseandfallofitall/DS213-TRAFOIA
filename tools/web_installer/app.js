/* The page: one Install button, and the folded extras. The checks and file work are in core.js. */
(function () {
  "use strict";
  const DS = window.DS213, Fake = window.DS213Fake;
  const $ = (id) => document.getElementById(id);
  const demo = new URLSearchParams(location.search).has("demo");
  const able = demo || ("showDirectoryPicker" in window && window.isSecureContext && !!(window.crypto && crypto.subtle));
  const bench = demo ? Fake.bench() : null;
  const state = { firmware: null, factory: null, asked: null, scope: null, copy: null, busy: false,
    wait: 20000, fastest: demo ? Infinity : undefined };

  /* the demo and the tests swap these for in-memory folders */
  const pickers = demo
    ? { scope: async () => bench.scope, scopeToWrite: async () => bench.scope, dest: async () => bench.computer, dfu: async () => bench.update }
    : {
      scope: () => window.showDirectoryPicker({ id: "ds213-scope", mode: "read" }),
      dest: () => window.showDirectoryPicker({ id: "ds213-backup", mode: "readwrite" }),
      scopeToWrite: () => window.showDirectoryPicker({ id: "ds213-scope", mode: "readwrite" }),
      dfu: () => window.showDirectoryPicker({ id: "ds213-update", mode: "readwrite" }),
    };
  window.DS213App = { pickers, state, refresh };

  function say(id, text, kind) {
    const box = $(id);
    box.textContent = "";
    for (const line of [].concat(text)) {
      const p = document.createElement("p");
      p.textContent = line;
      box.appendChild(p);
    }
    box.className = kind || "";
  }
  function refresh() {
    $("install").disabled = $("verify").disabled = !able || state.busy || !state.firmware;
    $("factory").disabled = !able || state.busy || !state.factory;
    $("copy").disabled = !able || state.busy;
    $("ai").disabled = !able || state.busy || !window.DS213_AI;
    $("download").disabled = !state.firmware;
    $("own-file").disabled = state.busy;
  }
  /* run one job: no double clicks, a closed picker is not an error, the rest is shown */
  async function job(box, work) {
    if (state.busy) return;
    state.busy = true;
    refresh();
    try {
      await work();
    } catch (error) {
      if (error.name !== "AbortError") say(box, "Stopped: " + error.message, "bad");
    }
    state.busy = false;
    refresh();
  }

  async function useFirmware(bytes, name, version, expected) {
    try {
      const sum = await DS.sha256(bytes);
      if (expected && sum !== expected) throw new Error("its checksum does not match, do not use it.");
      state.firmware = { bytes, hex: DS.parseHex(bytes) };
      state.version = version;
      $("install").textContent = "Unlock the new features";
      $("install").title = `Installs ${version}`;
      say("firmware", [`Ready: ${name}`, `The button installs ${version}.`, `SHA-256: ${sum}`].concat(expected || demo ? [] :
        ["This is your own file. The page cannot tell whether it is for the DS213."]));
    } catch (error) {
      say("firmware", [`${name}: ${error.message}`].concat(state.firmware ?
        [`Not used. The button still installs ${state.version}.`] : []), "bad");
      if (!state.firmware) say("status", "There is no good firmware file. See Another firmware file below.", "bad");
    }
    refresh();
  }
  async function factory() {
    const f = window.DS213_FACTORY;
    try {
      const bytes = demo ? bench.hexBytes : Uint8Array.from(atob(f.base64), (c) => c.charCodeAt(0));
      if (!demo && (await DS.sha256(bytes)) !== f.sha256) throw new Error("checksum");
      DS.parseHex(bytes);
      state.factory = { bytes };
    } catch (error) {
      say("factory-status", "The factory firmware in this page is missing or damaged. Reload the page.", "bad");
    }
    refresh();
  }
  async function bundled() {
    if (demo) return useFirmware(bench.hexBytes, "demo firmware", "the demo");
    const f = window.DS213_FIRMWARE;
    if (!f) return say("status", "No firmware is built into this page. Choose one under Another firmware file.", "bad");
    const bytes = Uint8Array.from(atob(f.base64), (c) => c.charCodeAt(0));
    return useFirmware(bytes, `${f.name}, ${f.revision}`, f.revision.replace(/^DS213-TRAFOIA (?=\d)/, "revision "), f.sha256);
  }

  const install = (button, box, firmware) => $(button).addEventListener("click", () => job(box, async () => {
    say(box, "");
    const dir = await pickers.dfu();
    const files = state.copy ? state.copy.files : [];
    const disk = await DS.checkUpdateDisk(dir, files);
    if (!disk.ok)
      return say(box, `That is not the DFU disk. ${disk.why} Nothing was written.`, "bad");
    if (!disk.sure && state.asked !== button) {
      state.asked = button;
      return say(box, ["Is this the small DFU disk? It does not look like it. Nothing was written.",
        "If its name starts with DFU, press the button and pick it again. If not, start again at step 1."], "note");
    }
    state.asked = null;
    say(box, "Installing. Leave the scope plugged in.", "note");
    const result = await DS.writeFirmware(dir, firmware().bytes, files, state.wait, state.fastest);
    if (result === "rejected")
      say(box, "The scope refused the file. Open It did not work, under Help and more.", "bad");
    else if (result === "accepted")
      say(box, "Installed. Now switch the scope off and on.", "good");
    else
      say(box, ["The file is written, but it is not certain that the scope took it. Check the version when it starts.",
        "Did you pick the small disk (about 2 MB) named DFU? Then switch the scope off and on.",
        "If it was the scope's normal 8 MB disk, nothing is installed: start again at step 1."], "note");
  }));

  install("install", "status", () => state.firmware);
  install("factory", "factory-status", () => state.factory);

  /* a browser opens one picker for each press, so the copy takes two */
  $("copy").addEventListener("click", () => job("copy-status", async () => {
    if (!state.scope) {
      state.scope = await pickers.scope();
      $("copy").textContent = "Now pick a folder on this computer";
      say("copy-status", "Scope's disk picked. Press the button again and pick a folder on this computer.");
      return;
    }
    const dest = await pickers.dest(), source = state.scope;
    state.scope = null;
    $("copy").textContent = "Back up the scope's disk";
    const stamp = new Date().toISOString().replace(/\D/g, "").slice(0, 14);
    const copy = state.copy = await DS.backUp(source, dest, stamp, (text) => say("copy-status", text));
    const lines = [`Copied and checked ${copy.files.length} file(s) into ${copy.folderName}. Keep it private.`];
    if (copy.backupError) lines.push("Warning: BACKUP.BIN is not good. " + copy.backupError);
    else lines.push(copy.backup ? "BACKUP.BIN is complete, with your licence number in it." :
      "There is no BACKUP.BIN, so keep the photo of your licence number.");
    if (!copy.looksLikeScope) lines.push("Warning: this may not be the scope's disk. Check what you picked.");
    say("copy-status", lines, copy.backupError || !copy.looksLikeScope ? "note" : "good");
  }));

  $("ai").addEventListener("click", () => job("ai-status", async () => {
    say("ai-status", "Pick the scope's normal disk (8 MB).");
    const dir = await pickers.scopeToWrite();
    say("ai-status", "Writing. Leave the scope plugged in.", "note");
    const files = window.DS213_AI.map((f) => ({ name: f.name, bytes: Uint8Array.from(atob(f.base64), (c) => c.charCodeAt(0)) }));
    if (await DS.putFiles(dir, files))
      say("ai-status", `Done. Tell your AI assistant to read ${files[0].name} on the scope's disk.`, "good");
    else
      say("ai-status", [`${files.map((f) => f.name).join(" and ")} are in the folder you picked.`,
        "Check that it is the scope's disk: it holds no file that shows it."], "note");
  }));

  /* the gallery moves on by itself until someone takes over */
  const slides = $("slides"), still = matchMedia("(prefers-reduced-motion: reduce)");
  let playing = !still.matches, over = false;
  const slide = (by) => {
    const step = slides.children[1].offsetLeft - slides.children[0].offsetLeft, end = slides.scrollWidth - slides.clientWidth;
    let to = slides.scrollLeft + by * step;
    if (by > 0 && slides.scrollLeft >= end - 4) to = 0;
    if (by < 0 && slides.scrollLeft <= 4) to = end;
    slides.scrollTo({ left: to, behavior: still.matches ? "auto" : "smooth" });
  };
  const play = (on) => {
    playing = on;
    $("play").textContent = on ? "Pause" : "Play";
  };
  play(playing);
  $("play").addEventListener("click", () => play(!playing));
  $("next-slide").addEventListener("click", () => { play(false); slide(1); });
  $("back-slide").addEventListener("click", () => { play(false); slide(-1); });
  for (const kind of ["pointerdown", "wheel", "keydown"]) slides.addEventListener(kind, () => play(false), { passive: true });
  slides.addEventListener("focusin", () => play(false));
  slides.addEventListener("pointerenter", () => { over = true; });
  slides.addEventListener("pointerleave", () => { over = false; });
  setInterval(() => { if (playing && !over && !document.hidden) slide(1); }, 3500);

  $("verify").addEventListener("click", () => job("verify-status", async () => {
    const dir = await pickers.scope();
    const check = await DS.verifyInstall(dir, state.firmware.hex, state.copy && state.copy.backup);
    if (check.wrong)
      return say("verify-status", `${check.wrong} bytes differ. Either the install failed, or BACKUP.BIN is an old one: ` +
        "run Back up to USB disk again and replace it.", "bad");
    if (check.boot === false)
      return say("verify-status", "WARNING: the bootloader or licence differs from your first copy. Keep that copy. " +
        "Do not erase the chip.", "bad");
    say("verify-status", ["Every byte of the firmware is on the scope."].concat(check.boot ?
      ["Bootloader and licence number are unchanged."] : []), "good");
  }));

  $("own-file").addEventListener("change", (event) => {
    const file = event.target.files[0];
    if (file) job("firmware", async () => {
      say("status", "");
      await useFirmware(new Uint8Array(await file.arrayBuffer()), file.name, file.name);
    });
  });
  $("download").addEventListener("click", () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([state.firmware.bytes], { type: "application/octet-stream" }));
    link.download = DS.OUT_NAME;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });

  if (demo) {
    $("demo-banner").hidden = false;
    $("demo").textContent = "Leave the demo";
    $("demo").href = location.pathname;
  }
  refresh();
  if (able) factory();
  bundled().then(() => {
    if (!able) say("status", "This browser cannot install. Open this page in Chrome or Edge on a computer.", "bad");
  });
})();
