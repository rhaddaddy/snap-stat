/* ============ SnapVault without the file picker (Dec 1) ============
   Three ways the two SnapVault exports (decks & collections .json, match history .csv) come in by themselves:
   1. Android: SnapVault opens in a window inside the app (SnapVaultActivity). Each export you tap there arrives through the
      phone's waiting list wrapped as {snapstatSv, name, text}; they're gathered and imported together when you come back.
   2. Computer (Chrome/Edge): pick the folder your exports are saved in once; new ones are imported while SNAP Stat is open.
   3. Computer: drop the files anywhere on the page.
   Everything goes through the same importer as Sync now (svBothRun), so nothing is added twice. */
const SVA = { buf: [], timer: 0, dir: null, saved: null, status: "off", tick: 0, busy: false, booted: false, last: "" };
const svaNative = () => natCan("openSnapVault");
const svaPc = () => !NATIVE && typeof window !== "undefined" && typeof window.showDirectoryPicker === "function";

/* ---------- One importer for files that arrive by themselves ---------- */
async function svaImport(files, from) {
  const json = [], csv = [], bad = [];
  for (const f of Array.from(files || [])) {
    if (f.size > 8e6) { bad.push(`${f.name} is too big`); continue; }
    try { const txt = await f.text(), k = svKindOf(txt); if (k === "json") json.push({ f, txt }); else if (k === "csv") csv.push({ f, txt }); else bad.push(`${f.name} isn't a SnapVault file`); }
    catch (e) { bad.push(`${f.name}: ${errText(e)}`); }
  }
  if (!json.length && !csv.length) { if (from !== "folder") toast(bad[0] || "No SnapVault file found"); return false; }
  SVA.last = from;
  try { if (sheetFn) closeSheet(); svBothRun(json, csv, bad); } catch (e) { errNote("bringing in SnapVault files", e); return false; }
  return true;
}

/* ---------- 1. Android: files caught in the SnapVault window ---------- */
function svaFlush() {
  SVA.timer = 0; const fs = SVA.buf.splice(0); if (!fs.length) return;
  if (!dataReady()) { SVA.buf.push(...fs); whenDataReady(svaFlush); return; }
  svaImport(fs, "window");
}
const _svQuickSync48 = svQuickSync;
svQuickSync = function (text) {
  const t = String(text || "");
  if (t.includes('"snapstatSv"')) {
    let j = null; try { j = JSON.parse(t); } catch { /* not ours */ }
    if (j && j.snapstatSv && typeof j.text === "string") {
      const csv = j.kind === "csv";
      SVA.buf.push(new File([j.text], String(j.name || (csv ? "snapvault-matches.csv" : "snapvault-data.json")).slice(0, 80), { type: csv ? "text/csv" : "application/json" }));
      clearTimeout(SVA.timer); SVA.timer = setTimeout(svaFlush, 1200); return;
    }
  }
  return _svQuickSync48(text);
};

/* ---------- 2. Computer: watch a folder ---------- */
const svaLsKey = () => "snapstat.svWatch" + (SLOT ? "." + SLOT : "");
function svaState() { try { const j = JSON.parse(localStorage.getItem(svaLsKey()) || "{}"); return { on: !!j.on, folder: String(j.folder || ""), seen: Array.isArray(j.seen) ? j.seen.map(String) : [] }; } catch { return { on: false, folder: "", seen: [] }; } }
function svaSave(st) { try { localStorage.setItem(svaLsKey(), JSON.stringify({ on: !!st.on, folder: st.folder, seen: st.seen.slice(-80) })); } catch { /* storage full or blocked */ } }
function svaIdb(mode, fn) {
  return new Promise((res) => {
    try {
      const rq = indexedDB.open("snapstat-svwatch", 1);
      rq.onupgradeneeded = () => { try { rq.result.createObjectStore("h"); } catch { /* exists */ } };
      rq.onerror = () => res(null);
      rq.onsuccess = () => { try { const db = rq.result, tx = db.transaction("h", mode), r = fn(tx.objectStore("h")); tx.oncomplete = () => { res(r && "result" in r ? r.result : true); db.close(); }; tx.onerror = tx.onabort = () => { res(null); db.close(); }; } catch { res(null); } };
    } catch { res(null); }
  });
}
const svaIdbKey = () => "dir" + (SLOT ? "." + SLOT : "");
const svaRedraw = () => { if (!sheetFn && (ui.tab === "home" || ui.tab === "settings")) refreshView(); };
const svaIsExport = (name) => /snapvault/i.test(name) && /\.(json|csv)$/i.test(name);

async function svaScan() {
  if (SVA.busy || !SVA.dir || SVA.status !== "on" || document.hidden || sheetFn || !dataReady()) return; // never over a sheet you have open
  SVA.busy = true;
  try {
    const st = svaState(), fresh = [];
    for await (const [name, h] of SVA.dir.entries()) {
      if (h.kind !== "file" || !svaIsExport(name)) continue;
      const f = await h.getFile(), key = `${name}|${f.size}|${f.lastModified}`;
      if (st.seen.includes(key) || !f.size || Date.now() - f.lastModified < 1500) continue; // still being written
      fresh.push({ f, key });
    }
    if (fresh.length) {
      fresh.sort((a, b) => a.f.lastModified - b.f.lastModified);
      const take = fresh.slice(-20);
      fresh.forEach((x) => st.seen.push(x.key)); svaSave(st);
      await svaImport(take.map((x) => x.f), "folder");
    }
  } catch (e) {
    // Chrome took the permission back, or the folder was moved or renamed
    SVA.status = "paused"; clearInterval(SVA.tick); svaRedraw();
  } finally { SVA.busy = false; }
}
function svaStart(dir) {
  SVA.dir = dir; SVA.saved = dir; SVA.status = "on";
  const st = svaState(); st.on = true; st.folder = String(dir.name || "folder").slice(0, 40); svaSave(st);
  clearInterval(SVA.tick); SVA.tick = setInterval(svaScan, 5000); svaScan(); svaRedraw();
}
async function svaBoot() {
  if (SVA.booted || !svaPc()) return; SVA.booted = true;
  if (!svaState().on) return;
  const h = await svaIdb("readonly", (s) => s.get(svaIdbKey())); if (!h || typeof h.queryPermission !== "function") return;
  SVA.saved = h;
  let p = "prompt"; try { p = await h.queryPermission({ mode: "read" }); } catch { /* old browser */ }
  if (p === "granted") svaStart(h); else { SVA.status = "paused"; svaRedraw(); }
}
if (svaPc()) { whenDataReady(() => setTimeout(svaBoot, 400)); document.addEventListener("visibilitychange", () => { if (!document.hidden) svaScan(); }); }

/* ---------- 3. Computer: drop the files anywhere ---------- */
if (!NATIVE && typeof document !== "undefined") {
  const hasFiles = (e) => !!(e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files"));
  const inField = (e) => !!(e.target && e.target.closest && e.target.closest("input,textarea,[contenteditable]"));
  document.addEventListener("dragover", (e) => { if (hasFiles(e) && !inField(e)) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; } });
  document.addEventListener("drop", (e) => {
    if (!hasFiles(e) || inField(e)) return;
    e.preventDefault();
    const fs = Array.from(e.dataTransfer.files || []).filter((f) => /\.(json|csv|txt)$/i.test(f.name));
    if (!fs.length) return;
    if (!dataReady()) { toast("SNAP Stat is still loading. Drop the files again in a moment."); return; }
    svaImport(fs, "drop").catch((err) => errNote("reading dropped files", err));
  });
}

/* ---------- The SnapVault sync panel gets the automatic way for this device ---------- */
function svaRow() {
  if (NATIVE) {
    if (svaNative()) return "";
    return `<p class="small muted">Update the Android app (the pop-up on Home) to get your files straight from SnapVault, with no file picker.</p>`;
  }
  if (!svaPc()) return "";
  const st = svaState(), folder = esc(st.folder || "your folder");
  if (SVA.status === "on") return `<div class="row between small"><span>Watching <b>${folder}</b>: new SnapVault exports saved there come in by themselves.</span><button class="btn sm ghost" data-a="svaStop">Stop</button></div>`;
  if (SVA.status === "paused" && st.on) return `<div class="row between small"><span>Chrome needs your OK to keep watching <b>${folder}</b>.</span><span class="row nowrap"><button class="btn sm snap" data-a="svaResume">Resume watching</button><button class="btn sm ghost" data-a="svaStop">Stop</button></span></div>`;
  return `<div class="row between small"><span><b>On this computer:</b> pick the folder your SnapVault exports are saved in, and new ones come in by themselves while SNAP Stat is open. Or just drop the two files anywhere on this page.</span><button class="btn sm" data-a="svaWatch">Watch a folder</button></div>`;
}
const _svSyncPanel48 = svSyncPanel;
svSyncPanel = function () {
  let h = _svSyncPanel48();
  if (svaNative()) {
    h = h.replace(/<p class="small muted">In SnapVault, export[\s\S]*?<\/p>/, `<p class="small muted">Tap <b>Get it from SnapVault</b> and sign in (only the first time). Tap SnapVault's two export buttons, <b>decks &amp; collections</b> and <b>match history</b>, then <b>Done</b>. SNAP Stat catches both files and brings everything in. No file picker.</p>`)
      .replace(/<a class="btn" href="https:\/\/www\.snapvault\.app\/"[^>]*>[^<]*<\/a><label class="btn snap">Sync now/, `<button class="btn snap" data-a="svaOpen">Get it from SnapVault</button><label class="btn">Pick files instead`);
  }
  const row = svaRow();
  return row ? h.replace(/<\/div><\/section>\s*$/, `${row}</div></section>`) : h;
};

Object.assign(A, {
  svaOpen: () => { if (natTry("openSnapVault")) toast("Sign in, tap SnapVault's export buttons, then Done."); },
  svaWatch: async () => {
    if (!svaPc()) { toast("This needs Chrome or Edge on a computer."); return; }
    let dir; try { dir = await window.showDirectoryPicker({ id: "snapstat-sv", mode: "read", startIn: "downloads" }); }
    catch (e) { if (!e || e.name !== "AbortError") toast("Chrome couldn't open that folder. Make a folder inside Downloads (call it SnapVault), save your exports there and pick it."); return; }
    await svaIdb("readwrite", (s) => s.put(dir, svaIdbKey()));
    svaStart(dir); toast(`Watching ${dir.name || "that folder"} for SnapVault exports`);
  },
  svaResume: async () => {
    const h = SVA.saved || await svaIdb("readonly", (s) => s.get(svaIdbKey())); if (!h) { A.svaWatch(); return; }
    let p = "denied"; try { p = await h.requestPermission({ mode: "read" }); } catch { /* refused */ }
    if (p === "granted") { svaStart(h); toast("Watching again"); } else toast("Chrome didn't allow it. Tap Watch a folder to pick it again.");
  },
  svaStop: () => { clearInterval(SVA.tick); SVA.dir = null; SVA.saved = null; SVA.status = "off"; const st = svaState(); st.on = false; svaSave(st); svaIdb("readwrite", (s) => s.delete(svaIdbKey())); render(); toast("Stopped watching the folder"); },
});
// The same thing in Settings › Import & backup, so it's findable from both places
EXT.settingsData.unshift(function svaSettingsPanel() {
  if (svaNative()) return `<section class="sec"><h2>SnapVault, without picking files</h2><div class="panel stack small">
    <p>Opens SnapVault inside SNAP Stat. Sign in (only the first time), tap its two export buttons, <b>decks &amp; collections</b> and <b>match history</b>, then <b>Done</b>. Both files come in together.</p>
    <div class="row"><button class="btn snap" data-a="svaOpen">Get it from SnapVault</button></div></div></section>`;
  const row = svaRow(); if (!row) return "";
  return `<section class="sec"><h2>SnapVault, without picking files</h2><div class="panel stack small">${row}</div></section>`;
});
EXT.search.push((q) => (/snapvault|automatic|folder|export/i.test(q) ? [{ label: "SnapVault, without picking files", sub: "Settings › Import & backup", route: "settings/data" }] : []));
