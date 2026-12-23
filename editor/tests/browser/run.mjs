// The editor's browser checks (an opt-in tier: editor/tests/browser/README.md). One headless browser, reused by every
// section; this checkout's editor on PORT with its own config, its own copy of the example levels and per-user folders
// under the run folder; for the sections that compare with the editor before a refresh task, that commit (git archive
// into the run folder) on PORT + 1. Nothing is installed into any game folder: install and restore requests are
// refused in every section, and the game folder is a stand-in (level2 and sharedassets2.assets copies, the rest may be
// links). Builds: only copies of the four-piles example.
// usage: node run.mjs --standin DIR [--shots] [--only NAME,...] [--t47 keys,validate,settings,build] [--port 8792]
//                     [--tmp DIR] [--out DIR] [--base-cache DIR]
//   --standin: a folder holding game/SCRAPSCRAP/scrapscrap_Data and pristine/ (or SCRAPEDIT_STANDIN)
//   --base-cache: a base data cache of an earlier run to copy in (spares the first start reading the game's files)
// Prints each check and ends with one line: "SUITE: N of M checks passed". results.txt in --out.
import { require, chromium, CHROMIUM } from "./pw.mjs";
import { execFileSync, spawn } from "child_process";
const os = require("os");
const fs = require("fs"), path = require("path");

const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d; };
const HERE = path.dirname(new URL(import.meta.url).pathname);
const REPO = path.resolve(HERE, "..", "..", "..");
const PY = process.env.SUITE_PY || [path.join(REPO, ".venv", "bin", "python"), path.join(REPO, ".venv", "Scripts", "python.exe")].find((p) => fs.existsSync(p)) || "python3";
const PORT = +arg("--port", 8792), OLDPORT = PORT + 1;
const R = path.resolve(arg("--tmp", path.join(os.tmpdir(), "scrapedit-browser-tests")));
const OUT = path.resolve(arg("--out", path.join(REPO, "out", "browser-tests")));
const STANDIN = arg("--standin", process.env.SCRAPEDIT_STANDIN || "");
const SHOTS = process.argv.includes("--shots");
const ONLY = arg("--only", "") ? arg("--only").split(",") : null;
const sh = (cmd, a, o = {}) => execFileSync(cmd, a, { encoding: "utf8", ...o });

// ---------------------------------------------------------------- sections
// name, script (sections/), old commit for its comparisons (null: none), arguments
const SECTIONS = [
  ["t2", "t2-check.mjs", "a7cd197", []],
  ["t5", "t5-check.mjs", "960e449", []],
  ["t6", "t6-check.mjs", "be93f33", []],
  ["t8", "t8-check.mjs", "046c946", []],
  ["t9", "t9-check.mjs", "9822742", []],
  ["merge-brush", "merge-brush-check.mjs", null, []],
  ["t47", "t47-check.mjs", "0daa947", arg("--t47", "keys,validate,settings,build").split(",")],
  ["t10", "t10-check.mjs", null, []],
  ["t13", "t13-check.mjs", null, []],
  ["t15", "t15-check.mjs", null, []],
  ["nomove", "nomove-check.mjs", null, []],
  ["physnote", "physnote-check.mjs", null, []],
  ["fb102", "fb102-check.mjs", null, []],
  ["p3d", "p3d-check.mjs", null, []],
  ["restoffer", "restoffer-check.mjs", null, []],
  ["startgame", "startgame-check.mjs", null, []],
  ["nav", "nav-check.mjs", null, []],
  ["cancel", "cancel-check.mjs", null, []],
  ["ring", "ring-check.mjs", null, []],
  ["waitline", "waitline-check.mjs", null, []],
  ["saved", "saved-check.mjs", null, []],
  ["verline", "verline-check.mjs", null, []],
  ["pourhold", "pourhold-check.mjs", null, []],
  ["cuts", "cuts-check.mjs", null, []],
  ["dropid", "dropid-check.mjs", null, []],
];

if (!fs.existsSync(`${STANDIN}/game/SCRAPSCRAP/scrapscrap_Data/level2`) || fs.lstatSync(`${STANDIN}/game/SCRAPSCRAP/scrapscrap_Data/level2`).isSymbolicLink()) {
  console.error(`No stand-in game folder at ${STANDIN} (game/SCRAPSCRAP/scrapscrap_Data with level2 and sharedassets2.assets as copies, not links). Give one with --standin.`);
  process.exit(2);
}
for (const p of [PORT, OLDPORT]) if (p === 8765 || p === 8767) { console.error("ports 8765 and 8767 belong to the owner's editors"); process.exit(2); }

fs.rmSync(R, { recursive: true, force: true });
for (const d of ["home", "cfg", "data", "cache", "local", "appdata", "levels", "levels-old", "pristine-levels", "old", "base"]) fs.mkdirSync(`${R}/${d}`, { recursive: true });
fs.mkdirSync(OUT, { recursive: true });
const ENV = { ...process.env, HOME: `${R}/home`, XDG_CONFIG_HOME: `${R}/cfg`, XDG_DATA_HOME: `${R}/data`, XDG_CACHE_HOME: `${R}/cache`, LOCALAPPDATA: `${R}/local`, APPDATA: `${R}/appdata`,
  SCRAPEDIT_NO_GAME_START: "1",                         // the run's editors never ask Steam to start the game
  SCRAPEDIT_NO_START_CHECK: "1" };                      // and never ask the level site for the version check at start
// the base data cache of an earlier run spares the first start minutes of reading the game's files
const BASECACHE = arg("--base-cache", process.env.SCRAPEDIT_BASE_CACHE || "");
if (!BASECACHE || !fs.existsSync(BASECACHE)) { console.error("Give --base-cache DIR (or SCRAPEDIT_BASE_CACHE): a folder holding the editor's base data, base-<build> (editor/data in a set-up editor). The run's editor does not do a first start."); process.exit(2); }
if (BASECACHE && fs.existsSync(BASECACHE)) { const b = BASECACHE; sh("cp", ["-a", `${b}/.`, `${R}/base/`]); }
const config = (file, levels, install) => fs.writeFileSync(file, JSON.stringify({
  game_data_dir: `${STANDIN}/game/SCRAPSCRAP/scrapscrap_Data`, pristine_dir: `${STANDIN}/pristine`, levels_dir: levels,
  base_cache_dir: `${R}/base/base-{build}`, tools_dir: `${REPO}/tools`, build_dirs_extra: [], install_log: install, port: PORT }, null, 1));
config(`${R}/config.json`, `${R}/levels`, `${R}/install_log.json`);
config(`${R}/config-old.json`, `${R}/levels`, `${R}/install_log-old.json`);   // the same levels (and builds) as the new editor; the sections keep writes from the server

const procs = [];
function server(dir, cfg, port, log) {
  const p = spawn(PY, ["-I", "editor/server.py", "--port", String(port), "--no-browser"], { cwd: dir, env: { ...ENV, SCRAPEDIT_CONFIG: cfg }, stdio: ["ignore", fs.openSync(log, "w"), fs.openSync(log, "a")] });
  procs.push(p);
  return p;
}
async function up(port, ms = 600000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) { if (procs.some((p) => p.exitCode !== null && p.spawnargs.includes(String(port)))) throw new Error(`the editor on ${port} stopped; see its server log in the run folder`); try { const r = await fetch(`http://127.0.0.1:${port}/editor`); if (r.ok) return true; } catch (_) { /* not yet */ } await new Promise((r) => setTimeout(r, 500)); }
  throw new Error(`the editor on ${port} did not start`);
}
// the first start (with the base data given: the check of the stand-in's backup) takes some seconds after the editor
// answers: its levels can be imported only then
async function setUp(port, ms = 600000) {
  const t0 = Date.now();
  for (;;) {
    let st = null;
    try { st = await (await fetch(`http://127.0.0.1:${port}/api/setup`)).json(); } catch (_) { /* not yet */ }
    if (st && !st.needed) return;
    if (st && !["running", "idle"].includes(st.state)) throw new Error(`the editor on ${port} is not set up: ${st.title || st.state} ${st.message || ""}`);
    if (Date.now() - t0 > ms) throw new Error(`the editor on ${port} did not finish its first start`);
    await new Promise((r) => setTimeout(r, 500));
  }
}
const stop = (p) => new Promise((ok) => { if (!p || p.exitCode !== null) return ok(); p.once("exit", ok); p.kill(); setTimeout(ok, 5000); });
let browserSrv = null;
async function cleanup() { await Promise.all(procs.map(stop)); if (browserSrv) await browserSrv.close().catch(() => {}); }
process.on("SIGINT", async () => { await cleanup(); process.exit(130); });

// ---------------------------------------------------------------- the levels the sections use
async function post(port, url, body) {
  const r = await fetch(`http://127.0.0.1:${port}${url}`, { method: "POST", headers: { "Content-Type": "application/json", Origin: `http://127.0.0.1:${port}`, "Sec-Fetch-Site": "same-origin" }, body: JSON.stringify(body) });
  return [r.status, await r.text()];
}
async function fixtures() {
  for (const f of ["seven-cranes", "compass-test", "four-piles", "blank-map"]) {
    let [st, t] = await post(PORT, "/api/examples/import", { file: `${f}.scrapworld` });
    for (let i = 0; st === 503 && i < 300; i++) {        // the editor still checks the stand-in's original files
      await new Promise((ok) => setTimeout(ok, 2000));
      [st, t] = await post(PORT, "/api/examples/import", { file: `${f}.scrapworld` });
    }
    if (st !== 200) throw new Error(`importing ${f}: ${st} ${t.slice(0, 200)}`);
    const name = JSON.parse(t).name || f;
    if (name !== f) fs.renameSync(`${R}/levels/${name}`, `${R}/levels/${f}`);
  }
  const L = `${R}/levels`, copy = (a, b) => sh("cp", ["-a", `${L}/${a}`, `${L}/${b}`]);
  const edit = (n, fn) => { const f = `${L}/${n}/level.json`, d = JSON.parse(fs.readFileSync(f, "utf8")); fn(d); fs.writeFileSync(f, JSON.stringify(d, null, 1)); };
  copy("compass-test", "clear-test");
  copy("seven-cranes", "err-level");                                  // a crane inside the base: one error
  edit("err-level", (d) => { const c = d.objects["crane:Machine_Crane (1)"]; c.x = -12.0; c.z = -5.0; });
  copy("err-level", "the-long-level-name-for-the-top-bar-test");      // and a second crane's pad out of reach
  edit("the-long-level-name-for-the-top-bar-test", (d) => { const c = d.objects["crane:Machine_Crane (2)"]; c.pad = { x: c.x + 70, z: c.z }; });
  copy("seven-cranes", "settings-test");
  copy("four-piles", "four-piles-paint"); copy("four-piles", "four-piles-fail");
  copy("blank-map", "blank-a"); copy("blank-map", "blank-b");
  copy("seven-cranes", "many-cranes");                                // 33 added cranes: over the editor's limit of 32
  edit("many-cranes", (d) => {
    const added = Object.entries(d.objects).filter(([k]) => k.startsWith("crane:added:")), t = added[0][1];
    for (let i = added.length; i < 33; i++) {
      const sid = i.toString(16).padStart(4, "0") + "5a17e".repeat(6).slice(0, 28);
      d.objects[`crane:added:${sid}`] = { ...t, save_id: sid, x: t.x + (i % 6) * 25 - 60, z: t.z + Math.floor(i / 6) * 25 - 60, pad: { x: t.x + (i % 6) * 25 - 60, z: t.z + Math.floor(i / 6) * 25 - 30 }, name: `Crane (${i + 3})` };
    }
  });
  sh("cp", ["-a", `${L}/.`, `${R}/pristine-levels/`]);
}
const freshLevels = () => {
  for (const d of [`${R}/levels`, `${R}/levels-old`]) { fs.rmSync(d, { recursive: true, force: true }); sh("cp", ["-a", `${R}/pristine-levels`, d]); }
};

// ---------------------------------------------------------------- run
async function main() {
const t0 = Date.now();
server(REPO, `${R}/config.json`, PORT, `${R}/server.log`);
await up(PORT);
await setUp(PORT);
await fixtures();
browserSrv = await chromium.launchServer({ headless: true, executablePath: CHROMIUM });
fs.writeFileSync(`${R}/ws.txt`, browserSrv.wsEndpoint());

const all = [], per = [];
for (const [name, script, old, args] of SECTIONS) {
  if (ONLY && !ONLY.includes(name)) continue;
  freshLevels();
  let oldProc = null, oldDir = "";
  if (old) {
    oldDir = `${R}/old/${old}`;
    if (!fs.existsSync(oldDir)) { fs.mkdirSync(oldDir, { recursive: true }); sh("sh", ["-c", `git -C ${REPO} archive ${old} editor scrapworld tools levels | tar -x -C ${oldDir}`]); }
    oldProc = server(oldDir, `${R}/config-old.json`, OLDPORT, `${R}/server-old-${name}.log`);
    await up(OLDPORT);
  }
  const out = `${OUT}/${name}`; fs.mkdirSync(out, { recursive: true });
  const env = { ...process.env, SUITE_NEW: `http://127.0.0.1:${PORT}`, SUITE_OLD: `http://127.0.0.1:${OLDPORT}`, SUITE_WS: `${R}/ws.txt`, SUITE_TMP: R, SUITE_OLD_DIR: oldDir, SUITE_REPO: REPO, SUITE_PY: PY };
  const a = [path.join(HERE, "sections", script), out, ...args, ...(SHOTS ? (name === "t47" ? ["shots"] : []) : ["noshots"])];
  console.log(`\n=== ${name}${old ? ` (compared with ${old})` : ""}`);
  const lines = await new Promise((ok) => {
    const p = spawn("node", a, { env, stdio: ["ignore", "pipe", "pipe"] }), got = [];
    let buf = "";
    const take = (s) => { buf += s; let i; while ((i = buf.indexOf("\n")) >= 0) { const l = buf.slice(0, i); buf = buf.slice(i + 1); got.push(l); process.stdout.write(l + "\n"); } };
    p.stdout.on("data", (d) => take(d.toString())); p.stderr.on("data", (d) => take(d.toString()));
    p.on("exit", (code) => { if (buf) got.push(buf); ok({ got, code }); });
  });
  const res = lines.got.filter((l) => /^(PASS|FAIL) /.test(l));
  if (lines.code !== 0 && !lines.got.some((l) => /\d+ of \d+ checks passed/.test(l))) res.push(`FAIL ${name}: the section stopped (exit ${lines.code}) ${lines.got.slice(-3).join(" | ").slice(0, 300)}`);
  all.push(...res.map((l) => `${l.slice(0, 4)} [${name}] ${l.slice(5)}`));
  per.push([name, res.filter((l) => l.startsWith("PASS")).length, res.length]);
  if (oldProc) await stop(oldProc);
}
await cleanup();

const pass = all.filter((l) => l.startsWith("PASS")).length;
const summary = per.map(([n, p, t]) => `${n}: ${p} of ${t}`).join(", ");
const txt = `${all.join("\n")}\n\n${summary}\nSUITE: ${pass} of ${all.length} checks passed (${Math.round((Date.now() - t0) / 1000)} s)\n`;
fs.writeFileSync(`${OUT}/results.txt`, txt);
console.log(`\n${summary}\nSUITE: ${pass} of ${all.length} checks passed`);
process.exit(pass === all.length ? 0 : 1);
}
main().catch(async (e) => { console.error(`FAIL the run stopped: ${e && e.stack ? e.stack : e}`); await cleanup(); process.exit(2); });
