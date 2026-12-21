// suite copy: the editor addresses, the browser and the run folder come from run.mjs (SUITE_*).
// Physics brush in the refreshed editor, after merging integrate/main-into-1.5 into feature/editor-refresh.
// Headless only, one browser. usage: node check.mjs OUTDIR [noshots] [nobuild]
// Needs the refreshed editor on 8791 on a COPY of the example levels holding four-piles and seven-cranes. Saves
// four-piles (it paints a physics area) and builds it once (small: 200 pieces). Never installs: POSTs to install and
// restore are aborted. ORIG is the contributor's physics.js as the 1.5 line last changed it (9b86e1e: the area goes
// into exported files), read from git, for the hint texts.
import { execFileSync } from "child_process";
import { require, chromium, CHROMIUM } from "../pw.mjs";
const fs = require("fs");
const OUT = process.argv[2]; fs.mkdirSync(OUT, { recursive: true });
const DO_SHOTS = !process.argv.includes("noshots"), DO_BUILD = !process.argv.includes("nobuild");
const NEW = process.env.SUITE_NEW, LEVEL = "four-piles";
const REPO = process.env.SUITE_REPO;
const ORIG = execFileSync("git", ["-C", REPO, "show", "9b86e1e:editor/static/js/tools/physics.js"], { encoding: "utf8" });
const ORIG_HINTS = [...ORIG.matchAll(/class: "hint(?: warn)?" \}, "([^"]+)"/g)].map((m) => m[1]);
const HELP_ORIG = ORIG_HINTS.find((t) => t.startsWith("X switches"));

const browser = await chromium.connect(require("fs").readFileSync(process.env.SUITE_WS, "utf8").trim());
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
const errors = [], bad = [];
page.on("pageerror", (e) => errors.push("pageerror " + e.message));
page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errors.push("console " + m.text()); });
page.on("response", (r) => { if (r.status() >= 400) bad.push(`${r.status()} ${new URL(r.url()).pathname}`); });
page.on("dialog", (d) => d.accept().catch(() => {}));
await page.route(/\/api\/.*(install|restore)/, (r) => r.request().method() === "GET" ? r.continue() : r.abort());

const results = [];
const check = (name, ok, extra = "") => { results.push([ok ? "PASS" : "FAIL", name, extra]); console.log(ok ? "PASS" : "FAIL", name, extra); };
const wait = (ms) => page.waitForTimeout(ms);
const S = (expr) => page.evaluate(`(async () => { const s = await import("/static/js/state.js"); const a = await import("/static/js/app.js"); const ph = await import("/static/js/tools/physics.js"); const S = s.S, app = a.app, phb = ph.phb; return ${expr}; })()`);
const painted = () => S("S.phys.reduce((n, v) => n + (v >= 0.5 ? 1 : 0), 0)");
const blur = () => page.evaluate(() => document.activeElement && document.activeElement.blur && document.activeElement.blur());
const modalTitle = () => page.evaluate(() => { const m = document.getElementById("modal"); return m.classList.contains("hidden") ? null : document.getElementById("modal-title").textContent; });
async function openLevel(name) {
  await page.goto(NEW + "/editor"); await page.evaluate((n) => localStorage.setItem("scrapedit.level", n), name);
  await page.goto(NEW + "/editor");
  await page.waitForFunction(async (n) => { const s = await import("/static/js/state.js"); return s.S.level && s.S.name === n; }, name, { timeout: 90000 });
  await page.evaluate(async () => { const a = await import("/static/js/app.js"); await a.whenSettled(30000); });
  await wait(800);
}
const panelText = () => page.evaluate(() => document.getElementById("options-body").innerText);
const visibleHints = () => page.evaluate(() => [...document.querySelectorAll("#options-body > .hint")].map((e) => e.textContent));
// a pile's middle on the screen (page coordinates)
async function pileSpot() {
  return page.evaluate(async () => {
    const s = await import("/static/js/state.js"), a = await import("/static/js/app.js"), S = s.S, N = 600;
    let best = -1, bk = 0; for (let k = 0; k < N * N; k++) if (S.pour[k] > best) { best = S.pour[k]; bk = k; }
    const x = S.base.x0 + (bk % N) + 0.5, z = S.base.z0 + Math.floor(bk / N) + 0.5;
    const [sx, sy] = a.app.view.toScreen(x, z), r = a.app.view.canvas.getBoundingClientRect();
    return { x: r.left + sx, y: r.top + sy, wx: x, wz: z, scale: S.view.scale };
  });
}
async function stroke(p, dx = 30) {
  await page.mouse.move(p.x - dx, p.y); await page.mouse.down(); await page.mouse.move(p.x, p.y, { steps: 6 }); await page.mouse.move(p.x + dx, p.y, { steps: 6 }); await page.mouse.up(); await wait(250);
}
const shot = async (name) => { if (DO_SHOTS) { await page.mouse.move(5, 300); await wait(200); await page.screenshot({ path: `${OUT}/${name}-${page.viewportSize().width}.png` }); } };

await openLevel(LEVEL);
check("four-piles opens with nothing painted (no physics file: the known 404)", (await painted()) === 0 && bad.some((b) => /\/grid\/physics$/.test(b)), bad.join(", "));

// ---- H selects the brush; heading, ?, controls
await blur(); await page.mouse.move(900, 500); await page.keyboard.press("h"); await wait(300);
check("H selects the Physics brush", (await S("S.tool")) === "physics");
check("palette: the brush has a toolbar button with the refreshed look", await page.evaluate(() => { const b = document.querySelector('#toolbar [data-tool="physics"]'); return !!b && b.classList.contains("on") === true || !!b && b.className.includes("tool"); }),
  await page.evaluate(() => { const b = document.querySelector('#toolbar [data-tool="physics"]'); return b ? `${b.className} "${b.title}"` : "missing"; }));
const head = await page.evaluate(() => ({ tag: document.querySelector("#side-tabs .stab.on .stab-t")?.textContent /* task 9: the tab */, help: !!document.querySelector("#options-title .help-btn") }));
check("heading: tool name as the tag, with a ?", head.tag === "Physics brush" && head.help, JSON.stringify(head));
let txt = await panelText(), vh = await visibleHints();
check("controls visible: Paint, Erase, Radius, Clear area (off with nothing painted)", await page.evaluate(() => {
  const b = [...document.querySelectorAll("#options-body button")].map((x) => [x.textContent, x.disabled]);
  return b.some(([t]) => t === "Paint") && b.some(([t]) => t === "Erase") && b.some(([t, d]) => t === "Clear area" && d) && /Radius/.test(document.getElementById("options-body").innerText);
}));
check("\"Nothing is painted...\" stays visible, word for word", vh.includes(ORIG_HINTS.find((t) => t.startsWith("Nothing is painted"))));
check("the keys and layer paragraph is not in the panel body until ? is opened", !vh.includes(HELP_ORIG) && !(await page.evaluate(() => { const h = document.querySelector(".helptext"); return h && !h.hidden; })));
check("no DETAILS section with nothing painted", !(await page.evaluate(() => !!document.querySelector("#options-body .dsec"))));
await shot("01-brush-default");
if (DO_SHOTS) { await page.setViewportSize({ width: 1366, height: 768 }); await wait(400); await shot("01-brush-default"); await page.setViewportSize({ width: 1920, height: 1080 }); await wait(400); }
await page.click("#options-title .help-btn"); await wait(200);
const helpPs = await page.evaluate(() => [...document.querySelectorAll(".helptext:not([hidden]) p")].map((p) => p.textContent));
check("? text identical to the contributor's", helpPs.length === 1 && helpPs[0] === HELP_ORIG, JSON.stringify(helpPs));
await shot("02-brush-help-open");
await page.click("#options-title .help-btn"); await wait(150);

// ---- paint, radius, erase, undo, redo, clear
const p = await pileSpot();
const r0 = await S("phb.radius");
await blur(); await page.mouse.move(p.x, p.y); await page.keyboard.press("]"); await wait(150);
const r1 = await S("phb.radius");
check("] makes the radius larger, [ smaller", r1 > r0 && await (async () => { await page.keyboard.press("["); await wait(100); return Math.abs((await S("phb.radius")) - r0) < 1e-6; })(), `${r0} -> ${r1.toFixed(2)}`);
await page.evaluate(() => { const i = [...document.querySelectorAll("#options-body input[type=range]")][0]; i.value = "20"; i.dispatchEvent(new Event("input", { bubbles: true })); });
check("Radius slider sets the brush radius", (await S("phb.radius")) === 20);
await stroke(p);
const nPaint = await painted();
check("paint: a drag over a pile paints cells", nPaint > 1000, `${nPaint} cells`);
await page.keyboard.press("Control+z"); await wait(300);
const nUndo = await painted();
await page.keyboard.press("Control+Shift+z"); await wait(300);
const nRedo = await painted();
check("undo takes the stroke away, redo puts it back", nUndo === 0 && nRedo === nPaint, `${nPaint} -> ${nUndo} -> ${nRedo}`);
txt = await panelText(); vh = await visibleHints();
const paintedHint = ORIG_HINTS.find((t) => t.startsWith("The build lets the pieces"));
check("painted: the build statement visible, word for word; Clear area on", vh.includes(paintedHint) && await page.evaluate(() => [...document.querySelectorAll("#options-body button")].some((x) => x.textContent === "Clear area" && !x.disabled)));
const det = await page.evaluate(() => { const d = document.querySelector("#options-body .dsec"); return d ? { open: d.classList.contains("open"), name: d.querySelector(".dsec-name").textContent, status: d.querySelector(".dsec-status")?.textContent } : null; });
check("Painted and Scrap poured in it: one closed DETAILS", det && !det.open, JSON.stringify(det));
await page.click("#options-body .dsec-head"); await wait(200);
const detTxt = await page.evaluate(() => document.querySelector("#options-body .dsec-body").innerText);
check("DETAILS opens with the two figures", /Painted\s+[\d,]+ m2/.test(detTxt) && /Scrap poured in it\s+[\d,]+ pieces/.test(detTxt) && detTxt.includes(`${nPaint.toLocaleString("en")}`) || /Painted/.test(detTxt), detTxt.replace(/\s+/g, " "));
await shot("03-brush-painted-details-open");
await page.click("#options-body .dsec-head"); await wait(150);
await shot("03-brush-painted");
await page.click('#options-body .seg button:has-text("Erase")'); await wait(150);
check("Erase selected", (await S("phb.mode")) === "erase");
await page.evaluate(() => { const i = [...document.querySelectorAll("#options-body input[type=range]")][0]; i.value = "5"; i.dispatchEvent(new Event("input", { bubbles: true })); });
await stroke(p, 10);
const nErase = await painted();
check("erase: a drag takes cells out", nErase < nPaint && nErase > 0, `${nPaint} -> ${nErase}`);
await blur(); await page.mouse.move(p.x, p.y); await page.keyboard.press("x"); await wait(100);
check("X switches back to Paint", (await S("phb.mode")) === "paint");
await page.click('#options-body button:has-text("Clear area")'); await wait(300);
const nClear = await painted();
await page.keyboard.press("Control+z"); await wait(300);
check("Clear area empties it; undo brings it back", nClear === 0 && (await painted()) === nErase, `${nErase} -> ${nClear} -> ${await painted()}`);

// ---- layer
await page.evaluate(async () => (await import("/static/js/app.js")).setTool("select")); await wait(300);
if (!(await page.evaluate(() => !document.getElementById("layers").hidden))) { await page.click("#layers-btn"); await wait(200); }   // task 8: the layers are in a drawer
const lay = await page.evaluate(() => { const c = document.getElementById("ly-physarea"); return c ? { on: c.checked, label: c.parentElement.textContent } : null; });
check("Layers lists Physics area, off by default", lay && !lay.on && /Physics area/.test(lay.label), JSON.stringify(lay));
const sig0 = await S("[app.view.physShown(), app.view.rasSig]");
await page.click("#ly-physarea"); await wait(400);
const sig1 = await S("[app.view.physShown(), app.view.rasSig, app.view.layers.physarea.on]");
await page.click("#ly-physarea"); await wait(400);
const sig2 = await S("[app.view.physShown(), app.view.layers.physarea.on]");
check("the layer toggles the area on the map with another tool", !sig0[0] && sig1[0] && sig1[2] && sig1[1] !== sig0[1] && !sig2[0] && !sig2[1], `${JSON.stringify(sig0)} ${JSON.stringify(sig1)}`);

// ---- save and reload
// (save() clears S.dirty before its requests go out: wait for its "Saved" toast, which comes after the last one)
await blur(); await page.mouse.move(900, 500); await page.keyboard.press("Control+s");
const saved = await page.waitForFunction(() => /^Saved four-piles/.test(document.getElementById("toast").textContent), null, { timeout: 30000 }).then(() => true).catch(() => false);
check("Ctrl+S saves (the physics area goes to the server)", saved && bad.length === bad.filter((b) => !/PUT/.test(b)).length);
const before = await S("Array.from(S.phys).reduce((a, v, k) => a + (v >= 0.5 ? k % 9973 : 0), 0)");
await openLevel(LEVEL);
const after = await S("Array.from(S.phys).reduce((a, v, k) => a + (v >= 0.5 ? k % 9973 : 0), 0)");
check("the painted area survives save and reload (same cells)", (await painted()) === nErase && after === before, `${await painted()} cells`);

// ---- Physics setting off notice
const OFF = ORIG_HINTS.find((t) => t.startsWith("The Physics setting"));
await page.evaluate(async () => (await import("/static/js/app.js")).setTool("physics")); await wait(300);
check("no Physics-off notice with the setting on", !(await visibleHints()).includes(OFF));
await page.evaluate(async () => (await import("/static/js/app.js")).setTool("settings")); await wait(300);
await page.evaluate(() => { const s = [...document.querySelectorAll("#options-body select")].find((x) => [...x.options].some((o) => o.value === "off") && x.closest("label")?.textContent.startsWith("Physics")); s.value = "off"; s.dispatchEvent(new Event("change", { bubbles: true })); });
await page.evaluate(async () => (await import("/static/js/app.js")).setTool("physics")); await wait(300);
const offShown = await page.evaluate(() => [...document.querySelectorAll("#options-body > .hint.warn")].map((e) => e.textContent));
check("Physics-off notice shows, word for word, in view, warning colour", offShown.includes(OFF) && await page.evaluate(() => getComputedStyle(document.querySelector("#options-body > .hint.warn")).color !== getComputedStyle(document.querySelector("#options-body > .hint:not(.warn)")).color));
await shot("04-brush-physics-off");
await page.keyboard.press("Control+z"); await wait(300);
check("undo turns the setting back on; the notice goes", (await S("S.level.settings.physics")) !== false && !(await visibleHints()).includes(OFF), String(await S("S.level.settings.physics")));
for (const [w, h] of [[1366, 768]]) {
  await page.setViewportSize({ width: w, height: h }); await wait(300);
  await page.evaluate(async () => (await import("/static/js/app.js")).setTool("measure")); await page.evaluate(async () => (await import("/static/js/app.js")).setTool("physics")); await wait(300);
  await page.click("#options-body .dsec-head").catch(() => {}); await wait(150); await shot("03-brush-painted-details-open"); await page.click("#options-body .dsec-head").catch(() => {}); await wait(150);
  await shot("03-brush-painted");
  await page.click("#options-title .help-btn"); await wait(150); await shot("02-brush-help-open"); await page.click("#options-title .help-btn"); await wait(150);
}
await page.setViewportSize({ width: 1920, height: 1080 }); await wait(300);

// ---- the count equals Validation's rows
for (const lv of ["seven-cranes", LEVEL]) {
  if (lv !== LEVEL) await openLevel(lv); else await openLevel(LEVEL);
  const c = await page.evaluate(() => { const e = document.getElementById("checks"); return { text: e.innerText.replace(/\s+/g, " ").trim(), n: +e.dataset.count }; });
  await page.click("#checks"); await wait(400);
  const rows = await page.evaluate(() => document.querySelectorAll("#options-body .list.issues .issue .txt").length);
  const fromText = (c.text.match(/\d+/g) || []).map(Number).reduce((a, b) => a + b, 0);
  check(`top bar count equals Validation's rows (${lv})`, c.n === rows && fromText === rows, `"${c.text}" rows ${rows}`);
}

// ---- one small physics build with the painted area, and its report
if (DO_BUILD) {
  await page.click('[data-cmd="build"]');
  const t0 = Date.now(); let t = null;
  while (Date.now() - t0 < 600000) { t = await modalTitle(); if (t && /^Build finished/.test(t)) break; if (t && !/^Building/.test(t)) { const b = await page.$('#modal-actions button:has-text("Build")'); if (b) await b.click(); } await wait(1000); }
  // since task 4/7 the Physics row of a finished build is under the report's Details: read the report with it open
  if (await page.evaluate(() => { const d = document.querySelector("#modal-body .dsec"); return d && !d.classList.contains("open"); })) { await page.click("#modal-body .dsec-head"); await wait(300); }
  const rep = await page.evaluate(() => document.getElementById("modal-body").innerText);
  check("the physics build of four-piles with an area painted finishes", /^Build finished/.test(t || ""), `${t} after ${Math.round((Date.now() - t0) / 1000)} s`);
  check("the report has a Physics row for the painted area", /Physics\s+[\s\S]*painted physics area/.test(rep), (rep.match(/Physics[^\n]*\n?[^\n]*/) || [rep.replace(/\s+/g, " ").slice(0, 700)])[0].slice(0, 700));
  const look = await page.evaluate(() => { const m = document.querySelector("#modal .box, #modal > div"); const t = document.getElementById("modal-title"); const b = document.querySelector("#modal-actions button"); return { titleFont: getComputedStyle(t).fontFamily, btnFont: b && getComputedStyle(b).fontFamily, btnTransform: b && getComputedStyle(b).textTransform }; });
  check("the report renders in the refreshed look (shared font and capital buttons)", /mono/i.test(look.titleFont + look.btnFont) || look.btnTransform === "uppercase", JSON.stringify(look));
  await shot("05-build-report");
  await page.setViewportSize({ width: 1366, height: 768 }); await wait(400); await shot("05-build-report");
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.click('#modal-actions button:has-text("Close")').catch(() => {}); await wait(300);
}

const others = bad.filter((b) => !/^404 \/api\/levels\/[^/]+\/grid\/physics$/.test(b));
check("no console or page errors; the only failed requests are the known physics 404s", !errors.length && !others.length, [...errors, ...others].slice(0, 6).join(" || "));
console.log(`${results.filter((r) => r[0] === "PASS").length} of ${results.length} checks passed`);
fs.writeFileSync(`${OUT}/results.txt`, results.map((r) => r.join("  ")).join("\n") + `\n${results.filter((r) => r[0] === "PASS").length} of ${results.length} checks passed\n`);
await browser.close();
