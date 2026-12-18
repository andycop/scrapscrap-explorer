// The merge of the 1.5 line (world file format 3) into the refresh: the Export window's format 3 line for a level with
// a painted physics area (and not without one), export then import keeps the area, the Import window's Physics area
// row, and the Share window (against an address nothing answers, and against the editor tests' fake site with a
// source.json naming the member's own level: "New version of" chosen by default). Writes reach the suite's server
// (its own copy of the levels); Share runs on a second editor on SUITE_OLD's port with its own pairing folder, never
// the real site. Nothing is uploaded: Share is never pressed.
// usage: node t15-check.mjs OUTDIR [noshots]
import { start, fs, BASE } from "../lib.mjs";
import { spawn, execFileSync } from "child_process";
import path from "path";
const OUT = process.argv[2] || "/tmp/t15-out";
const SHOTS = !process.argv.includes("noshots");
const R = process.env.SUITE_TMP, REPO = process.env.SUITE_REPO, PY = process.env.SUITE_PY;
const HERE = path.dirname(new URL(import.meta.url).pathname);
const h = await start(OUT, { width: 1920, height: 1080, allowSave: true });
const { page, check, wait, E } = h;
const title = () => page.evaluate(() => document.getElementById("modal-title")?.textContent || "");
const modalOpen = () => page.evaluate(() => { const m = document.getElementById("modal"); return !!m && !m.classList.contains("hidden"); });
const modalText = () => page.evaluate(() => document.querySelector("#modal .modal-box")?.innerText || document.getElementById("modal")?.innerText || "");
const press = (t) => page.click(`#modal-actions button:text-is("${t}")`);
const physCells = () => E("let n = 0, hsh = 0; if (S.phys) for (let k = 0; k < S.phys.length; k++) if (S.phys[k] >= s.PHYS_PAINTED) { n++; hsh = (hsh * 31 + k) % 1000000007; } return [n, hsh];");
async function exportFile(level, file) {
  const r = await fetch(`${BASE}/api/levels/${level}/world`, { method: "POST", headers: { "Content-Type": "application/json", Origin: BASE, "Sec-Fetch-Site": "same-origin" }, body: JSON.stringify({ author: "" }) });
  if (!r.ok) throw new Error(`export ${level}: ${r.status} ${await r.text()}`);
  fs.writeFileSync(file, Buffer.from(await r.arrayBuffer()));
  return file;
}

// =================================================================== 1. the Export window's format 3 line
const F3 = "cannot open the file";
for (const [level, painted] of [["compass-test", true], ["seven-cranes", false]]) {
  await h.open(level);
  const [cells] = await physCells();
  page.evaluate(() => window.__editor.commands.exportworld());
  await page.waitForFunction(() => document.getElementById("modal-title")?.textContent === "Export world", null, { timeout: 15000 });
  const t = await modalText();
  check(`export window, ${level} (${cells} m2 painted): the format 3 line ${painted ? "shown" : "not shown"}`, (cells > 0) === painted && t.includes(F3) === painted, t.slice(0, 300));
  if (painted) {
    const warn = await page.evaluate((f) => [...document.querySelectorAll("#modal .warn")].some((p) => p.textContent.includes(f)), F3);
    check("  the line is a warning (keeps its words, styled as one)", warn);
    check("  and the window says the painted physics area goes into the file", /the painted physics area/.test(t));
    if (SHOTS) await h.shot("01-export-format3");
  }
  await press("Cancel"); await wait(300);
  check(`  Cancel closes it, nothing exported`, !(await modalOpen()));
}

// =================================================================== 2. export then import keeps the area
await h.open("compass-test");
const [cells0, hash0] = await physCells();
const painted = await exportFile("compass-test", `${R}/t15-compass.scrapworld`);
const plain = await exportFile("seven-cranes", `${R}/t15-seven.scrapworld`);
const info = await page.evaluate(async (b64) => { const buf = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)).buffer; const r = await fetch("/api/world/inspect", { method: "POST", body: buf, headers: { "Content-Type": "application/octet-stream" } }); return r.json(); }, fs.readFileSync(painted).toString("base64"));
const fmtOf = (file) => JSON.parse(execFileSync(PY, ["-I", "-c", "import json, sys, zipfile; print(json.loads(zipfile.ZipFile(sys.argv[1]).read('world.json'))['format'])", file], { encoding: "utf8" }));
const f3 = fmtOf(painted), f2 = fmtOf(plain);
check("export of a painted level: world format 3, and the file states the area (physics_m2 = painted cells)", f3 === 3 && info.counts.physics_m2 === cells0, JSON.stringify({ format: f3, m2: info.counts?.physics_m2, cells0 }));
check("  export of a level with nothing painted: an older format, as before", f2 < 3, String(f2));

// the Import window, through Import world and the file chooser
async function importVia(file) {
  const [fc] = await Promise.all([page.waitForEvent("filechooser", { timeout: 10000 }), page.evaluate(() => { window.__editor.commands.importworld(); })]);
  await fc.setFiles(file);
  await page.waitForFunction(() => document.getElementById("modal-title")?.textContent === "Import world", null, { timeout: 30000 });
  await wait(300);
  return page.evaluate(() => { const kv = document.querySelector("#modal .kv"); const c = kv ? [...kv.children].map((x) => x.textContent) : []; const i = c.indexOf("Physics area"); return { row: i >= 0 ? c[i + 1] : null, keys: c.filter((_, k) => k % 2 === 0) }; });
}
const imp = await importVia(painted);
check("import window: a Physics area row with the painted square metres", imp.row === `${cells0.toLocaleString()} m2 painted`, JSON.stringify(imp));
if (SHOTS) await h.shot("02-import-physics-row");
await page.fill("#modal input[type=text]", "compass-roundtrip");
await press("Import");
await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return s.S.name === "compass-roundtrip"; }, null, { timeout: 60000 });
await h.settle(); await wait(500);
const [cells1, hash1] = await physCells();
check("export then import: the imported level has the same painted area, cell for cell", cells1 === cells0 && hash1 === hash0 && cells1 > 0, JSON.stringify([cells0, cells1, hash0, hash1]));
check("  and the area is saved in the imported level's folder (physics.f32)", fs.existsSync(`${R}/levels/compass-roundtrip/physics.f32`));
const imp2 = await importVia(plain);
check("import window, a level with no painted area: no Physics area row", imp2.row === null && imp2.keys.includes("Roads"), JSON.stringify(imp2));
await press("Cancel"); await wait(300);
check("  Cancel closes it", !(await modalOpen()));

// =================================================================== 3. the Share window on a second editor
const PORT2 = +new URL(process.env.SUITE_OLD || "http://127.0.0.1:8795").port;
const procs = [];
const env = (pairing) => ({ ...process.env, HOME: `${R}/home`, XDG_CONFIG_HOME: `${R}/cfg`, XDG_DATA_HOME: `${R}/data`, XDG_CACHE_HOME: `${R}/cache`, LOCALAPPDATA: `${R}/local`, APPDATA: `${R}/appdata`, SCRAPEDIT_PAIRING_DIR: pairing });
async function editor2(siteUrl, pairing, tag) {
  const cfg = JSON.parse(fs.readFileSync(`${R}/config.json`, "utf8"));
  Object.assign(cfg, { site_url: siteUrl, port: PORT2, install_log: `${R}/install_log-t15.json` });
  fs.writeFileSync(`${R}/config-t15-${tag}.json`, JSON.stringify(cfg, null, 1));
  const p = spawn(PY, ["-I", "editor/server.py", "--port", String(PORT2), "--no-browser"], { cwd: REPO, env: { ...env(pairing), SCRAPEDIT_CONFIG: `${R}/config-t15-${tag}.json` }, stdio: ["ignore", fs.openSync(`${R}/server-t15-${tag}.log`, "w"), fs.openSync(`${R}/server-t15-${tag}.log`, "a")] });
  procs.push(p);
  for (let i = 0; i < 600; i++) { try { if ((await fetch(`http://127.0.0.1:${PORT2}/editor`)).ok) return p; } catch (_) { /* not yet */ } await wait(250); }
  throw new Error(`the second editor (${tag}) did not start`);
}
const stop = (p) => new Promise((ok) => { if (!p || p.exitCode !== null) return ok(); p.once("exit", ok); p.kill(); setTimeout(ok, 5000); });
async function openOn(port, level) {
  const b = `http://127.0.0.1:${port}`;
  await page.goto(b + "/editor");
  await page.evaluate((n) => { localStorage.setItem("scrapedit.level", n); sessionStorage.clear(); }, level);
  await page.goto(b + "/editor");
  await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });
  await h.settle(); await wait(600);
}
async function shareOpen() {
  page.evaluate(() => { window.__editor.commands.share(); });
  await page.waitForFunction(() => /^Share/i.test(document.getElementById("modal-title")?.textContent || ""), null, { timeout: 15000 });
  // wait until the window has left "Getting the level ready"
  await page.waitForFunction(() => { const b = document.querySelector("#modal .share-box"); return b && !/Getting the level ready/.test(b.innerText); }, null, { timeout: 60000 }).catch(() => {});
  await wait(300);
}
try {
  // a. paired with an address nothing answers: the window opens and says so inside it
  fs.mkdirSync(`${R}/pairing-dead`, { recursive: true });
  const dead = "http://127.0.0.1:9";
  await new Promise((ok, no) => { const p = spawn(PY, ["-I", path.join(HERE, "fakesite-run.py"), REPO, `${R}/pairing-dead`, "pair", dead], { stdio: "inherit" }); p.on("exit", (c) => c === 0 ? ok() : no(new Error(`pairing exit ${c}`))); });
  let e2 = await editor2(dead, `${R}/pairing-dead`, "dead");
  const errsBefore = h.errors.length;
  await openOn(PORT2, "seven-cranes");
  await shareOpen();
  const a = await page.evaluate(() => ({ err: document.querySelector("#modal .share-box .err:not([hidden])")?.textContent || "", buttons: [...document.querySelectorAll("#modal-actions button")].map((b) => b.textContent) }));
  check("share window, site not answering: it opens and says why inside the window", await modalOpen() && a.err.length > 0, JSON.stringify(a));
  check("  with a way to try again, and no Share button", a.buttons.some((t) => /try again/i.test(t)) && !a.buttons.some((t) => /^share$/i.test(t)), a.buttons.join(" | "));
  if (SHOTS) await h.shot("03-share-not-answering");
  await press("Close"); await wait(300);
  // the editor answers "not answering" with 502, which the browser logs as a failed request: expected here, only here
  const expected = h.errors.splice(errsBefore).filter((x) => !/status of 502/.test(x));
  h.errors.push(...expected);
  await stop(e2);

  // b. the fake site, and a level whose source.json names the member's own level there
  fs.mkdirSync(`${R}/pairing-fake`, { recursive: true });
  const fake = spawn(PY, ["-I", path.join(HERE, "fakesite-run.py"), REPO, `${R}/pairing-fake`, "site"], { stdio: ["ignore", "pipe", "inherit"] });
  procs.push(fake);
  const origin = await new Promise((ok, no) => { let b = ""; fake.stdout.on("data", (d) => { b += d; const m = b.match(/^(http:\/\/127\.0\.0\.1:\d+)\n/); if (m) ok(m[1]); }); fake.on("exit", (c) => no(new Error(`fake site exit ${c}`))); });
  fs.cpSync(`${R}/levels/seven-cranes`, `${R}/levels/seven-cranes-shared`, { recursive: true });
  fs.writeFileSync(`${R}/levels/seven-cranes-shared/source.json`, JSON.stringify({ site_url: origin, slug: "seven-cranes", number: 2, content_hash: "a".repeat(64), file_sha256: "b".repeat(64), imported_at: "2026-12-15T10:00:00Z", local_fingerprint: "c".repeat(64) }));
  e2 = await editor2(origin, `${R}/pairing-fake`, "fake");
  for (const [level, offered] of [["seven-cranes-shared", true], ["seven-cranes", false]]) {
    await openOn(PORT2, level);
    await shareOpen();
    const s = await page.evaluate(() => { const r = (v) => document.querySelector(`#modal input[name="share-as"][value="${v}"]`); return { neu: r("new") ? r("new").checked : null, upd: r("update") ? r("update").checked : null, label: r("update")?.parentElement.textContent.trim() || "", err: document.querySelector("#modal .err:not([hidden])")?.textContent || "", buttons: [...document.querySelectorAll("#modal-actions button")].map((b) => b.textContent) }; });
    if (offered) {
      check("share window, own level on the site (source.json): New version of <title> offered and chosen by default", s.upd === true && s.neu === false && s.label === "New version of Seven cranes on the site", JSON.stringify(s));
      check("  New level can still be picked", s.neu === false && await page.evaluate(() => { const n = document.querySelector('#modal input[name="share-as"][value="new"]'); n.click(); return n.checked && !document.querySelector('#modal input[value="update"]').checked; }));
      if (SHOTS) { await page.evaluate(() => document.querySelector('#modal input[value="update"]').click()); await h.shot("04-share-new-version"); }
    } else {
      check("share window, a level with no source.json: New level only, chosen", s.neu === true && s.upd === null && s.err === "", JSON.stringify(s));
    }
    await press("Close"); await wait(300);
    check(`  Close closes it (${level})`, !(await modalOpen()));
  }
} finally {
  await Promise.all(procs.map(stop));
}
await h.finish(`${OUT}/results.txt`);
