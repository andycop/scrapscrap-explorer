// The pictures of the manual and the README (docs/img), taken again from the pages as they are now. Each picture is
// one recipe in the list below: which shipped example it opens, what is selected or open, the window's size and what
// is cut out. The file names are the ones the documents use, so retaking a picture changes no link.
//
// One headless browser; this checkout's editor on PORT with its own config, its own copies of the shipped examples and
// its own per-user folders, all in the run folder; the game folder is a stand-in (as for run.mjs, see README.md).
// Nothing is installed into any game folder and the game is never started: install, restore and start requests never
// reach the editor. The editor is not paired and never asks the level site: its check at start is off
// (SCRAPEDIT_NO_START_CHECK) and the page's requests that would make the editor ask the site are answered here. The
// only build is one build of the four-piles example, for the pictures of the build report, the Install window and the
// player page.
// Folder names in the pictures are stand-ins ("~/scrapscrap-explorer"), never the run's own.
//
// usage: node pictures.mjs --standin DIR --base-cache DIR [--only NAME,...] [--list] [--out DIR] [--port 8796] [--tmp DIR]
//   --standin, --base-cache: as for run.mjs (or SCRAPEDIT_STANDIN, SCRAPEDIT_BASE_CACHE)
//   --only: some pictures by name (the file name without its ending); --list: print the recipes and stop
//   --out: where the pictures go (default docs/img of this checkout)
// Prints one line per picture and ends with "PICTURES: N of M written".
import { require, chromium, CHROMIUM } from "./pw.mjs";
import { execFileSync, spawn } from "child_process";
const os = require("os"), fs = require("fs"), path = require("path");

const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d; };
const HERE = path.dirname(new URL(import.meta.url).pathname);
const REPO = path.resolve(HERE, "..", "..", "..");
const PY = process.env.SUITE_PY || [path.join(REPO, ".venv", "bin", "python"), path.join(REPO, ".venv", "Scripts", "python.exe")].find((p) => fs.existsSync(p)) || "python3";
const PORT = +arg("--port", 8796), BASE = `http://127.0.0.1:${PORT}`;
const R = path.resolve(arg("--tmp", path.join(os.tmpdir(), "scrapedit-manual-pictures")));
const OUT = path.resolve(arg("--out", path.join(REPO, "docs", "img")));
const STANDIN = arg("--standin", process.env.SCRAPEDIT_STANDIN || "");
const ONLY = arg("--only", "") ? arg("--only").split(",") : null;
const sh = (cmd, a, o = {}) => execFileSync(cmd, a, { encoding: "utf8", ...o });
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
const W = 1600, H = 950;                                  // the editor's window in every full picture
const WEBP = 0.85;                                        // quality of the .webp pictures

// ---------------------------------------------------------------- the run's editor
const procs = [];
let browser = null;
async function cleanup() {
  if (browser) await browser.close().catch(() => {});
  await Promise.all(procs.map((p) => new Promise((ok) => { if (p.exitCode !== null) return ok(); p.once("exit", ok); p.kill(); setTimeout(ok, 5000); })));
}
process.on("SIGINT", async () => { await cleanup(); process.exit(130); });
// whatever stops the run, its editor is stopped with it
for (const ev of ["uncaughtException", "unhandledRejection"]) process.on(ev, async (e) => { console.error(`FAIL the run stopped: ${e && e.stack ? e.stack : e}`); await cleanup(); process.exit(2); });
async function post(url, body) {
  const r = await fetch(BASE + url, { method: "POST", headers: { "Content-Type": "application/json", Origin: BASE, "Sec-Fetch-Site": "same-origin" }, body: JSON.stringify(body) });
  return [r.status, await r.text()];
}
const L = `${R}/levels`;
// a copy of one of the run's levels under another name, changed by fn (its level.json), without the first one's build;
// it is removed again when its picture is taken, so every picture finds the same levels
const copies = [];
function copyLevel(a, b, fn = () => {}) {
  copies.push(b);
  fs.cpSync(`${L}/${a}`, `${L}/${b}`, { recursive: true });
  for (const x of ["build", "build_input", "physics-cache", "prompts.json", "player.json"]) fs.rmSync(`${L}/${b}/${x}`, { recursive: true, force: true });
  const f = `${L}/${b}/level.json`, d = JSON.parse(fs.readFileSync(f, "utf8")); d.name = b; fn(d); fs.writeFileSync(f, JSON.stringify(d, null, 1));
}
async function startEditor() {
  if (!fs.existsSync(`${STANDIN}/game/SCRAPSCRAP/scrapscrap_Data/level2`) || fs.lstatSync(`${STANDIN}/game/SCRAPSCRAP/scrapscrap_Data/level2`).isSymbolicLink()) {
    console.error(`No stand-in game folder at ${STANDIN} (game/SCRAPSCRAP/scrapscrap_Data with level2 and sharedassets2.assets as copies, not links). Give one with --standin.`);
    process.exit(2);
  }
  if (PORT >= 8765 && PORT <= 8769) { console.error("ports 8765 to 8769 belong to the owner's editors"); process.exit(2); }
  const BASECACHE = arg("--base-cache", process.env.SCRAPEDIT_BASE_CACHE || "");
  if (!BASECACHE || !fs.existsSync(BASECACHE)) { console.error("Give --base-cache DIR (or SCRAPEDIT_BASE_CACHE): a folder holding the editor's base data, base-<build> (editor/data in a set-up editor). The run's editor does not do a first start."); process.exit(2); }
  if (await fetch(`${BASE}/api/setup`).then(() => true, () => false)) { console.error(`something already answers on port ${PORT}: stop it, or give another port with --port`); process.exit(2); }
  fs.rmSync(R, { recursive: true, force: true });
  for (const d of ["home", "cfg", "data", "cache", "local", "appdata", "levels", "base", "pairing", "shots"]) fs.mkdirSync(`${R}/${d}`, { recursive: true });
  fs.mkdirSync(OUT, { recursive: true });
  sh("cp", ["-a", `${BASECACHE}/.`, `${R}/base/`]);
  fs.writeFileSync(`${R}/config.json`, JSON.stringify({
    game_data_dir: `${STANDIN}/game/SCRAPSCRAP/scrapscrap_Data`, pristine_dir: `${STANDIN}/pristine`, levels_dir: L,
    base_cache_dir: `${R}/base/base-{build}`, tools_dir: `${REPO}/tools`, build_dirs_extra: [], install_log: `${R}/install_log.json`, port: PORT }, null, 1));
  const env = { ...process.env, HOME: `${R}/home`, XDG_CONFIG_HOME: `${R}/cfg`, XDG_DATA_HOME: `${R}/data`, XDG_CACHE_HOME: `${R}/cache`, LOCALAPPDATA: `${R}/local`, APPDATA: `${R}/appdata`,
    SCRAPEDIT_CONFIG: `${R}/config.json`, SCRAPEDIT_TOOLS_DIR: `${REPO}/tools`,
    SCRAPEDIT_PAIRING_DIR: `${R}/pairing`,              // an empty folder: the run's editor is not paired
    SCRAPEDIT_NO_GAME_START: "1",                       // it never asks Steam to start the game
    SCRAPEDIT_NO_START_CHECK: "1" };                    // and never asks the level site for the version check at start
  const log = `${R}/server.log`;
  const p = spawn(PY, ["-I", "editor/server.py", "--port", String(PORT), "--no-browser"], { cwd: REPO, env, stdio: ["ignore", fs.openSync(log, "w"), fs.openSync(log, "a")] });
  procs.push(p);
  for (let t0 = Date.now(); ;) {
    if (p.exitCode !== null) throw new Error(`the editor stopped; see ${log}`);
    let st = null;
    try { st = await (await fetch(`${BASE}/api/setup`)).json(); } catch (_) { /* not yet */ }
    if (st && !st.needed) break;
    if (st && !["running", "idle"].includes(st.state)) throw new Error(`the editor is not set up: ${st.title || st.state} ${st.message || ""}`);
    if (Date.now() - t0 > 600000) throw new Error("the editor did not start");
    await sleep(500);
  }
  // the shipped examples the recipes open, imported as the editor's Open window imports them
  for (const f of ["seven-cranes", "compass-test", "four-piles", "blank-map"]) {
    let [st, t] = await post("/api/examples/import", { file: `${f}.scrapworld` });
    for (let i = 0; st === 503 && i < 300; i++) { await sleep(2000); [st, t] = await post("/api/examples/import", { file: `${f}.scrapworld` }); }
    if (st !== 200) throw new Error(`importing ${f}: ${st} ${t.slice(0, 200)}`);
    const name = JSON.parse(t).name || f;
    if (name !== f) fs.renameSync(`${L}/${name}`, `${L}/${f}`);
  }
}

// The run's folders as an editor run from source in the home folder would show them.
const NAMES = () => [[`${STANDIN}/game/SCRAPSCRAP`, "~/.steam/steam/steamapps/common/SCRAPSCRAP"], [`${STANDIN}/pristine`, "~/scrapscrap-explorer/backup"], [L, "~/scrapscrap-explorer/levels"], [R, "~/scrapscrap-explorer"]];
const generic = (text) => NAMES().reduce((t, [a, b]) => t.split(a).join(b).split(JSON.stringify(a).slice(1, -1)).join(b), text);
// what must never be in a picture: the run's folders, this checkout, the home folder and the user's name
const PRIVATE = () => [R, STANDIN, REPO, os.homedir(), os.userInfo().username].filter((x) => x && x.length > 2);

// ---------------------------------------------------------------- one page per picture
// Answers given here in the editor's place. A recipe adds its own with page.route before it opens a page.
const json = (r, body, status = 200) => r.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
async function newPage({ width = W, height = H, saves = false, build = false, offer = false } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  // nothing is installed, restored or started; no build unless the recipe is the one that builds
  await page.route(/\/api\/(install|restore|game\/start)(\?|$)/, (r) => (r.request().method() === "GET" ? r.continue() : r.abort()));
  await page.route(/\/api\/levels\/[^/]+\/build$/, (r) => (build ? r.continue() : r.abort()));
  // nothing that makes the editor ask the level site: the player page's list of the site's levels is empty, and no
  // request of the Site, Share or Open from link windows is passed on
  // (a route added later is asked first)
  await page.route(/\/api\/(play\/site\/|site\/)/, (r) => (r.request().method() === "GET" && !/\/api\/play\/site\//.test(r.request().url()) ? r.continue() : r.abort()));
  await page.route(/\/api\/play\/site\/levels(\?|$)/, (r) => json(r, { ok: true, state: "ok", levels: [], next_cursor: null, visit_url: "" }));
  // the run's own folders never show: what the editor says about its folders is given the names of an editor run
  // from source in the home folder (NAMES)
  await page.route(/\/api\/(install\/status|levels\/[^/]+\/build(\/[a-z]+)?|build\/[a-z]+)(\?|$)/, async (r) => {
    if (r.request().method() !== "GET") return r.fallback();
    try {
      const a = await r.fetch();
      let body = generic(await a.text());
      if (h.status && /\/api\/install\/status/.test(r.request().url())) body = JSON.stringify({ ...JSON.parse(body), ...h.status });   // a recipe's own install status (the banners)
      await r.fulfill({ response: a, body });
    } catch (_) { /* the page was closed meanwhile */ }
  });
  // the offer to switch a level to the foundation "rest" (the examples the pictures open are on "original") is shown as
  // answered with Keep as it is, except in its own picture
  if (!offer) await page.route(/\/api\/levels\/[^/]+\/prompts(\?.*)?$/, (r) => (r.request().method() === "GET" ? json(r, { rest_offer: "declined" }) : r.fallback()));
  // saves are answered here, so a picture's changes stay in the page and the run's levels stay as imported
  if (!saves) await page.route(/\/api\/levels?\/.*/, (r) => (r.request().method() === "GET" ? r.fallback() : json(r, { ok: true })));
  // the page's save every 15 seconds is off, so "Unsaved changes" stays for the pictures that show it
  await page.addInitScript(() => { const si = window.setInterval; window.setInterval = (f, ms, ...a) => (ms === 15000 ? 0 : si(f, ms, ...a)); });
  const h = {
    page, ctx, status: null,
    wait: (ms) => page.waitForTimeout(ms),
    settle: () => page.evaluate(async () => { const a = await import("/static/js/app.js"); await a.whenSettled(30000); }),
    // the level to open is set in the page's storage first, so the editor's page loads once
    async open(level) {
      await page.goto(BASE + "/static/css/editor.css");
      await page.evaluate((n) => { localStorage.setItem("scrapedit.level", n); sessionStorage.clear(); }, level);
      await page.goto(BASE + "/editor");
      await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });
      await h.quiet();
    },
    // run an async function body in the page with S, s (state), a (app), o (objects), c (cranes), b (base), arg
    E: (body, a) => page.evaluate(async ([body, a]) => {
      const s = await import("/static/js/state.js"), app = await import("/static/js/app.js"), o = await import("/static/js/objects.js"), c = await import("/static/js/cranes.js"), b = await import("/static/js/base.js");
      return new Function("S", "s", "a", "o", "c", "b", "arg", `return (async () => { ${body} })()`)(s.S, s, app, o, c, b, a);
    }, [body, a]),
    // the view: the map point at the middle of the map's area, and pixels per metre
    view: (cx, cz, scale) => h.E("S.view.cx = arg[0]; S.view.cz = arg[1]; S.view.scale = arg[2]; a.app.view.request();", [cx, cz, scale]),
    // the mouse off the map and nothing focused; with (x, z), the mouse over that map point instead (the cursor readout)
    async quiet(at) {
      await h.settle(); await h.wait(600);
      await page.waitForFunction(() => { const t = document.getElementById("toast"); return !t || t.hidden || getComputedStyle(t).display === "none" || getComputedStyle(t).opacity === "0" || !t.textContent; }, null, { timeout: 15000 }).catch(() => {});
    await page.mouse.move(5, 300); await page.evaluate(() => document.activeElement?.blur());
      if (at) { const p = await h.toScreen(at[0], at[1]); await page.mouse.move(p.x, p.y, { steps: 3 }); }
      await h.wait(350);
    },
    toScreen: (x, z) => h.E("const v = document.getElementById('view').getBoundingClientRect(), p = a.app.view.toScreen(arg[0], arg[1]); return { x: v.left + p[0], y: v.top + p[1] };", [x, z]),
    id: (name) => h.E("return S.base.meta.objects.find((x) => x.name === arg).id;", name),
    key: async (k) => { await page.evaluate(() => document.activeElement?.blur()); await page.keyboard.press(k); await h.wait(250); },
    box: async (sel) => { const b = await page.locator(sel).first().boundingBox(); return { x: Math.round(b.x), y: Math.round(b.y), width: Math.round(b.width), height: Math.round(b.height) }; },
    close: () => ctx.close(),
  };
  return h;
}

// ---------------------------------------------------------------- writing a picture
// .png as the browser gives it; .webp made by the same browser from that picture (no other tool is needed)
let encoder = null;
async function write(page, file, clip) {
  const png = await page.screenshot({ type: "png", ...(clip ? { clip } : {}) });
  const dest = path.join(OUT, file);
  if (file.endsWith(".png")) { fs.writeFileSync(dest, png); return png.length; }
  if (!encoder) { encoder = await (await browser.newContext()).newPage(); await encoder.goto("about:blank"); }
  const b64 = await encoder.evaluate(async ([data, q]) => {
    const img = new Image(); img.src = "data:image/png;base64," + data; await img.decode();
    const c = document.createElement("canvas"); c.width = img.naturalWidth; c.height = img.naturalHeight;
    c.getContext("2d").drawImage(img, 0, 0);
    return c.toDataURL("image/webp", q).split(",")[1];
  }, [png.toString("base64"), WEBP]);
  const buf = Buffer.from(b64, "base64");
  fs.writeFileSync(dest, buf);
  return buf.length;
}

// ---------------------------------------------------------------- the recipes
// [file, what it shows and from which example, the recipe, the page's options]. A recipe returns the part to cut out,
// or nothing for the window as it is.
const SEVEN = "seven-cranes";       // the fullest shipped example: seven cranes, three roads, every kind of object, scrap
const RECIPES = [
  ["overview.webp", "seven-cranes as it opens, Select tool, the whole map", async (h) => {
    await h.open(SEVEN);
  }],
  ["statusbar.png", "seven-cranes, a building selected and the mouse over scrap: the status bar alone", async (h) => {
    await h.open(SEVEN);
    await h.E("a.select(arg, { center: false });", await h.id("Watching post 8"));
    await h.quiet([16.4, -111.9]);
    return h.box("#status");
  }],
  ["spawn.webp", "seven-cranes, close in on the base: its green circle and the player spawn's arrow, 700 x 500 round the base", async (h) => {
    await h.open(SEVEN);
    const at = await h.E("const p = s.baseAt(); return [p.x, p.z];");
    await h.view(at[0], at[1], 6);
    await h.quiet();
    const p = await h.toScreen(at[0], at[1]);
    return { x: Math.round(p.x) - 350, y: Math.round(p.y) - 250, width: 700, height: 500 };
  }],
  ["terrain.webp", "seven-cranes (its ground is generated, seed 4242), Landscape generator", async (h) => {
    await h.open(SEVEN);
    await h.key("t"); await h.quiet();
  }],
  ["sculpt.webp", "seven-cranes, Sculpt, the brush over the map", async (h) => {
    await h.open(SEVEN);
    await h.key("b"); await h.quiet([77, 13]);
  }],
  ["road.webp", "seven-cranes, Road spline, Road 1 selected with its profile", async (h) => {
    await h.open(SEVEN);
    await h.key("r");
    await h.page.locator("#options-body").getByText("Road 1", { exact: true }).first().click();
    await h.quiet();
  }],
  ["unplaced.webp", "blank-map with a building, a crane and a puzzle terminal placed near the base; the Objects list on Unplaced", async (h) => {
    await h.open("blank-map");
    const at = await h.E("const p = s.baseAt(); return [p.x, p.z];");
    for (const [name, dx, dz] of [["Slum hut 1", -30, 5], ["Crane", 35, 15], ["CableMatch", 8, -38]]) await h.E("await o.placeObject(arg[0], arg[1], arg[2]);", [await h.id(name), at[0] + dx, at[1] + dz]);
    await h.E("a.select(null);");
    await h.key("o");
    await h.quiet();
  }],
  ["base-move.webp", "seven-cranes with the base moved to the south end of the yard and selected: its panel, and the notes on the map", async (h) => {
    await h.open(SEVEN);
    const at = await h.E("const before = b.baseSnapshot(), p = s.baseAt(); b.setBase(p.x + 4, p.z - 168, p.lift); b.commitBase(before); a.select(s.BASE_ID, { center: false }); const q = s.baseAt(); return [q.x, q.z];");
    await h.view(at[0], at[1], 2.2);
    await h.quiet();
  }],
  ["building.webp", "seven-cranes with Watching post 8 moved and turned, selected: its pad options", async (h) => {
    await h.open(SEVEN);
    await moveBuilding(h);
    await h.quiet();
  }],
  ["held.webp", "the same moved building, Sculpt tool: the blue stripes of held ground", async (h) => {
    await h.open(SEVEN);
    await moveBuilding(h);
    await h.E("a.select(null);");
    await h.key("b"); await h.quiet();
  }],
  ["puzzles.webp", "seven-cranes, Puzzle terminals (key 2): the Objects list showing that kind", async (h) => {
    await h.open(SEVEN);
    await h.key("2"); await h.quiet();
  }],
  ["crane.webp", "seven-cranes, the crane by the base selected: reach ring, pad, where the pad can go, Feeds and Fed by, price", async (h) => {
    await h.open(SEVEN);
    await h.E("a.select('crane:Machine_Crane', { center: false });");
    await h.view(-20, 20, 3);
    await h.quiet();
  }],
  ["relays.webp", "seven-cranes with the Crane relays layer on, close in on the yard so the arrows show", async (h) => {
    await h.open(SEVEN);
    await h.key("l");
    await h.page.locator("#layers-body").getByText("Crane relays", { exact: true }).click();
    await h.key("l");
    await h.view(-45, 40, 3);
    await h.quiet();
  }],
  ["pour.webp", "seven-cranes, Scrap pourer, the mouse over a pile", async (h) => {
    await h.open(SEVEN);
    await h.key("p"); await h.quiet([16.4, -111.9]);
  }],
  ["measure.webp", "seven-cranes, Measure, a line dragged across the yard", async (h) => {
    await h.open(SEVEN);
    await h.key("m");
    const p = await h.toScreen(-110, -30), q = await h.toScreen(125, 35);
    await h.page.mouse.move(p.x, p.y); await h.page.mouse.down(); await h.page.mouse.move((p.x + q.x) / 2, (p.y + q.y) / 2, { steps: 4 }); await h.page.mouse.move(q.x, q.y, { steps: 4 }); await h.page.mouse.up();
    await h.quiet();
  }],
  ["validation.webp", "seven-cranes-check (a copy with Crane (1) put inside the base, its pad left behind): Validation with an error and a warning", async (h) => {
    copyLevel(SEVEN, "seven-cranes-check", (d) => { const c = d.objects["crane:Machine_Crane (1)"]; c.x = -12.0; c.z = -5.0; });
    await h.open("seven-cranes-check");
    await h.key("k"); await h.quiet();
  }],
  ["settings.webp", "seven-cranes-rest (a copy on the foundation \"rest\", the default of a new level): Level settings", async (h) => {
    copyLevel(SEVEN, "seven-cranes-rest", (d) => { d.settings.foundation = "rest"; });
    await h.open("seven-cranes-rest");
    await h.key(","); await h.quiet();
  }],
  ["preflight.png", "seven-cranes-check, Build pressed: the list of problems before a build, the window alone", async (h) => {
    copyLevel(SEVEN, "seven-cranes-check", (d) => { const c = d.objects["crane:Machine_Crane (1)"]; c.x = -12.0; c.z = -5.0; });
    await h.open("seven-cranes-check");
    await h.page.click('[data-cmd="build"]');
    return windowBox(h);
  }],
  ["build-report.png", "four-piles (the smallest shipped example: 200 pieces) built: the build report, the window alone", async (h) => {
    await built(h);
    return windowBox(h);
  }, { saves: true, build: true }],
  ["install.png", "four-piles built, Game menu, Install or restore original: the Install window alone", async (h) => {
    await built(h, true);
    await installWindow(h);
    return windowBox(h);
  }, { saves: true, build: true }],
  ["install-confirm.png", "the same, Install to game pressed: the question before an install (never answered)", async (h) => {
    await built(h, true);
    await installWindow(h);
    await h.page.locator("#modal-actions").getByText("Install to game", { exact: true }).click();
    await h.page.waitForFunction(() => /^Install .* into the game\?$/.test(document.getElementById("modal-title").textContent), null, { timeout: 15000 });
    return windowBox(h);
  }, { saves: true, build: true }],
  ["export-world.png", "compass-test (the shipped example with a painted physics area), Export: the Export world window alone", async (h) => {
    await h.open("compass-test");
    await h.page.click('[data-cmd="exportworld"]');
    return windowBox(h);
  }],
  ["import-world.webp", "any level open, Import with the shipped compass-test.scrapworld chosen: the Import world window alone", async (h) => {
    await h.open("four-piles");
    const [fc] = await Promise.all([h.page.waitForEvent("filechooser", { timeout: 10000 }), h.page.click('[data-cmd="importworld"]')]);
    await fc.setFiles(path.join(REPO, "levels", "examples", "compass-test.scrapworld"));
    await h.page.waitForFunction(() => document.getElementById("modal-title").textContent === "Import world" && !!document.querySelector("#modal-body img"), null, { timeout: 20000 });
    await h.wait(500);
    await h.page.evaluate(() => { getSelection().removeAllRanges(); document.activeElement?.blur(); document.getElementById("modal-body").scrollTop = 0; });
    return windowBox(h);
  }, { height: 1300 }],                                     // tall enough for the whole window: it is at most 80% of the page's height
  ["rest-offer.webp", "seven-cranes as it opens (it is on the foundation \"original\"): the bar that offers \"rest\", with the corner of the window it sits in", async (h) => {
    await h.open(SEVEN);
    await h.page.waitForSelector("#rest-offer", { timeout: 15000 });
    await h.quiet();
    const b = await h.box("#rest-offer");
    return { x: 0, y: b.y - 230, width: 820, height: b.height + 290 };
  }, { offer: true }],
  ["preview3d.webp", "seven-cranes, the crane by the base selected, then 3D, moved back and up to look down on the yard: the view and its panel", async (h) => {
    await h.open(SEVEN);
    await h.E("a.select('crane:Machine_Crane', { center: true });");
    await h.quiet();
    await h.page.click("#p3d-switch");
    await h.page.waitForFunction(() => window.__preview3d.isOpen(), null, { timeout: 30000 });
    await h.wait(2500);
    // back and up from where the view opens, then looking down at the yard
    const v = await h.box("#p3d");
    await h.page.mouse.move(v.x + v.width / 2, v.y + v.height / 2);
    for (let i = 0; i < 14; i++) { await h.page.mouse.wheel(0, -120); await h.wait(60); }
    await h.page.keyboard.down("s"); await h.wait(1500); await h.page.keyboard.up("s");
    await h.page.mouse.down(); await h.page.mouse.move(v.x + v.width / 2, v.y + v.height / 2 - 120, { steps: 8 }); await h.page.mouse.up();
    await h.wait(2500);
    await h.page.mouse.move(5, 300);
  }],
  ["site-window.png", "any level open, Site menu, Pair to the level site: the Site window of an editor that is not paired, alone", async (h) => {
    await h.open("four-piles");
    await h.page.click("#mb-site");
    await h.page.click('#m-site [data-cmd="site"]');
    await h.page.waitForSelector("#modal .site-box .kv", { timeout: 15000 });
    return windowBox(h);
  }],
  ["play-levels.webp", "the player page, PLAY A LEVEL, showing ON THIS PC: the shipped examples, four-piles built", async (h) => {
    await built(h, true);
    await h.page.goto(`${BASE}/play#/levels`);
    await h.page.waitForSelector(".list", { timeout: 30000 });
    await h.page.locator(".filters").getByText("ON THIS PC").click();
    await h.page.waitForLoadState("networkidle");
    await h.wait(1200);
  }, { saves: true, build: true }],
  ["play-level.webp", "the player page, four-piles (built): the level's page with PLAY and EDIT THIS LEVEL", async (h) => {
    await built(h, true);
    await h.page.goto(`${BASE}/play#/level/${encodeURIComponent("level:four-piles")}`);
    await h.page.waitForSelector(".actions.start", { timeout: 30000 });
    await h.page.waitForLoadState("networkidle");
    await h.wait(1200);
  }, { saves: true, build: true }],
  ["banner-ready.png", "any level open; the install status says the game was updated and can be set up for (given by the script): the banner alone", async (h) => {
    h.status = { ...UPDATED, update_ready: true };
    await h.open("four-piles");
    return h.box("#game-banner");
  }],
  ["banner-problem.png", "the same, with the game's files not Steam's own for the new version: the banner alone", async (h) => {
    // the reason as gamesetup.steam_verified words it
    h.status = { ...UPDATED, update_ready: false, update_problem: "The game's level2, sharedassets2.assets are not Steam's own files for this version (an editor level may be installed). Verify the game files in Steam (right-click the game, Properties, Installed Files, Verify integrity), then try again." };
    await h.open("four-piles");
    return h.box("#game-banner");
  }],
  ["before-we-start.png", "the first-start page before anything is copied (the editor's answer is given by the script, with stand-in folders)", async (h) => {
    await setupPage(h, { state: "waiting", plan: { game_dir: "~/.steam/steam/steamapps/common/SCRAPSCRAP", game_data_dir: "~/.steam/steam/steamapps/common/SCRAPSCRAP/scrapscrap_Data", copy_dir: "~/scrapscrap-explorer/backup", size: 947 << 20, free: 120 * 2 ** 30 } });
    await h.page.waitForFunction(() => !document.getElementById("before").classList.contains("hidden"));
    return setupBox(h);
  }, { width: 762, height: 1100 }],
  ["first-start.png", "the first-start page when the game folder was not found (the editor's answer is given by the script)", async (h) => {
    await setupPage(h, { game_data_dir: "", state: "problem", kind: "game_dir", title: "The game folder was not found", message: "The editor did not find SCRAPSCRAP in the usual Steam folders." });
    await h.page.waitForFunction(() => !document.getElementById("problem").classList.contains("hidden"));
    return setupBox(h);
  }, { width: 762, height: 1100 }],
];
// A game updated past the editor's original files, as the install status says it (the message of
// gamefiles.check_game_version; the page reads the two build numbers out of it and words the banner itself). The
// new build number is made up.
const UPDATED = { update_build: "99999999", game_update: "SCRAPSCRAP has been updated to Steam build 99999999: the editor's original files are from build 27323992, and the new game version no longer matches them. Levels built from them would break the updated game, so nothing was built, installed or restored. Use Set up for the new game version in the editor: it backs up and checks the new game files, then switches over." };
// the open window (the editor's dialog), without the dimmed page round it
async function windowBox(h) {
  await h.page.waitForSelector("#modal:not(.hidden) .modal-box", { timeout: 20000 });
  await h.wait(500);
  await h.page.mouse.move(5, 5);
  return h.box("#modal .modal-box");
}
// four-piles built once in the run, through the Build button; leaves the build report open (or closes it)
let isBuilt = false;
async function built(h, close = false) {
  await h.open("four-piles");
  if (!isBuilt) {
    await h.page.click('[data-cmd="build"]');
    await h.page.waitForFunction(() => /^Build finished/.test(document.getElementById("modal-title").textContent), null, { timeout: 900000 });
    if (!/^Build finished: /.test(await h.page.textContent("#modal-title"))) throw new Error("the build of four-piles had problems");
    isBuilt = true;
  } else if (!close) throw new Error("the build report is shown once, by the build itself: take build-report before the pictures that need the build");
  if (close && !(await h.page.evaluate(() => document.getElementById("modal").classList.contains("hidden")))) { await h.page.locator("#modal-actions").getByText("Close", { exact: true }).click(); await h.wait(300); }
}
async function installWindow(h) {
  await h.page.click("#mb-game");
  await h.page.click('#m-game [data-cmd="install"]');
  await h.page.waitForFunction(() => document.getElementById("modal-title").textContent === "Install into the game", null, { timeout: 15000 });
}
// the first-start page's box with the page's margin round it
async function setupBox(h) { const b = await h.box(".setup"); return { x: 0, y: Math.max(0, b.y - 29), width: 762, height: b.height + 58 }; }
// the first-start page with the editor's state given here (the run's editor is set up and would not show it)
async function setupPage(h, over) {
  const st = { state: "idle", kind: null, title: "", message: "", phase: "", done: 0, total: 0, offer: null, setup_build: null, plan: null,
    needed: true, game_data_dir: "~/.steam/steam/steamapps/common/SCRAPSCRAP/scrapscrap_Data", config_file: "~/scrapscrap-explorer/editor/config.json", backup_dir: "~/scrapscrap-explorer/backup", job: null, ...over };
  await h.page.route(/\/api\/setup$/, (r) => (r.request().method() === "GET" ? json(r, st) : r.abort()));
  await h.page.route(/\/api\/welcome(\?|$)/, (r) => json(r, { available: false }));
  await h.page.route(`${BASE}/`, (r) => r.fulfill({ status: 200, contentType: "text/html", body: fs.readFileSync(path.join(REPO, "editor", "static", "setup.html"), "utf8") }));
  await h.page.goto(`${BASE}/`);
  await h.wait(800);
}
// Watching post 8 moved 25 m and turned 30 degrees, selected, the map close in on it
async function moveBuilding(h) {
  const id = await h.id("Watching post 8");
  const at = await h.E("const id = arg, before = o.snapshot(id), p = s.place(id); o.setPosition(id, p.x - 6, p.z - 25); o.setYaw(id, (p.yaw || 0) + 30); o.commitPlacement(id, before, 'Move Watching post 8'); a.select(id, { center: false }); const q = s.place(id); return [q.x, q.z];", id);
  await h.view(at[0] + 8, at[1] + 12, 4);
}

// ---------------------------------------------------------------- run
async function main() {
  if (process.argv.includes("--list")) { for (const [f, what] of RECIPES) console.log(`${f}: ${what}`); return 0; }
  await startEditor();
  browser = await chromium.launch({ headless: true, executablePath: CHROMIUM });
  let done = 0, n = 0;
  for (const [file, what, recipe, opts] of RECIPES) {
    if (ONLY && !ONLY.includes(file.replace(/\.[a-z]+$/, ""))) continue;
    n++;
    const h = await newPage(opts || {});
    const errors = [];
    h.page.on("pageerror", (e) => errors.push(e.message));
    try {
      const clip = await recipe(h);
      const seen = await h.page.evaluate(() => document.body.innerText + " " + [...document.querySelectorAll("input, textarea")].map((x) => `${x.value} ${x.placeholder}`).join(" "));
      for (const x of PRIVATE()) if (seen.includes(x)) throw new Error(`the page shows "${x}", which must not be in a picture`);
      const bytes = await write(h.page, file, clip || undefined);
      const size = clip ? `${clip.width} x ${clip.height}` : `${h.page.viewportSize().width} x ${h.page.viewportSize().height}`;
      console.log(`${errors.length ? "FAIL" : "OK  "} ${file} ${size}, ${bytes} bytes: ${what}${errors.length ? ` (page errors: ${errors.slice(0, 2).join(" | ")})` : ""}`);
      if (!errors.length) done++;
    } catch (e) { console.log(`FAIL ${file}: ${String(e && e.message ? e.message : e).split("\n")[0]}`); }
    await h.close();
    for (const c of copies.splice(0)) fs.rmSync(`${L}/${c}`, { recursive: true, force: true });
  }
  await cleanup();
  console.log(`PICTURES: ${done} of ${n} written to ${OUT}`);
  return done === n ? 0 : 1;
}
main().then((c) => process.exit(c), async (e) => { console.error(`FAIL the run stopped: ${e && e.stack ? e.stack : e}`); await cleanup(); process.exit(2); });
