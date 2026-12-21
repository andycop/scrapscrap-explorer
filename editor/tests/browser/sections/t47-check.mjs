// suite copy: the editor addresses, the browser and the run folder come from run.mjs (SUITE_*).
// Refresh tasks 4 (the status bar shows the tool's keys) and 7 (Validation, Level settings, build window, report and
// Install window in the refreshed frame). Headless only, one browser instance for the whole run.
// usage: node check.mjs OUTDIR [keys] [validate] [settings] [build] [shots] (no section named: all)
// Needs the refreshed editor on 8791 and the pre-change editor (0daa947) on 8792, both on the SAME scratch copy of the
// example levels (four-piles, seven-cranes, err-level, compass-test, the-long-level-name-for-the-top-bar-test) and a
// stand-in game folder whose level2 and sharedassets2.assets are copies (Install writes only there). Writes to levels
// are answered in the page without reaching the server, except in "settings" (on settings-test, a copy) and "build"
// (four-piles, four-piles-paint and four-piles-fail, copies). At most three builds, all of four-piles copies.
import { require, chromium, CHROMIUM } from "../pw.mjs";
const fs = require("fs");
const OUT = process.argv[2]; fs.mkdirSync(OUT, { recursive: true });
const want = process.argv.slice(3), on = (s) => !want.length || want.includes(s);
const NEW = process.env.SUITE_NEW, OLD = process.env.SUITE_OLD;
const T = process.env.SUITE_TMP;
const browser = await chromium.connect(require("fs").readFileSync(process.env.SUITE_WS, "utf8").trim());
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
const errors = { [NEW]: [], [OLD]: [] };
let cur = NEW, writes = false;
page.on("pageerror", (e) => errors[cur].push("pageerror " + e.message));
page.on("console", (m) => { if (m.type() === "error" && !/\/grid\/physics(\?|$)/.test(m.location()?.url || "")) errors[cur].push("console " + m.text()); });
await page.route(/\/api\/levels?\/.*/, (r) => (r.request().method() === "GET" || writes) ? r.continue() : r.fulfill({ status: 200, contentType: "application/json", body: '{"ok":true}' }));
let blockBuild = true;
await page.route(/\/api\/.*(build|install|restore)$/, (r) => (r.request().method() === "GET" || (!blockBuild && /\/build$/.test(r.request().url()))) ? r.continue() : r.abort());

const results = [];
const check = (name, ok, extra = "") => { results.push([ok ? "PASS" : "FAIL", name, extra]); console.log(ok ? "PASS" : "FAIL", name, typeof extra === "string" ? extra.slice(0, 400) : extra); };
const info = (name, extra = "") => { results.push(["INFO", name, extra]); console.log("INFO", name, extra); };
const wait = (ms) => page.waitForTimeout(ms);
const settle = () => page.evaluate(async () => { const a = await import("/static/js/app.js"); await a.whenSettled(30000); });
async function openLevel(base, level) {
  cur = base;
  await page.goto(base + "/editor"); await page.evaluate((n) => { localStorage.setItem("scrapedit.level", n); sessionStorage.clear(); }, level);
  await page.goto(base + "/editor");
  await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });
  await settle(); await wait(1000);
}
const E = (body, arg) => page.evaluate(new Function("arg", `return (async () => { const a = await import("/static/js/app.js"); const st = await import("/static/js/state.js"); const S = st.S; ${body} })()`), arg);
const tool = async (id) => { await E("a.setTool(arg)", id); await wait(250); };
const sel = async (id) => { await E("a.select(arg)", id); await wait(250); };
const blur = () => page.evaluate(() => document.activeElement && document.activeElement.blur());
const screenOf = (x, z) => E("const r = document.getElementById('view').getBoundingClientRect(); const [sx, sy] = a.app.view.toScreen(arg[0], arg[1]); return [r.left + sx, r.top + sy];", [x, z]);
const keysNow = () => page.evaluate(() => [...document.querySelectorAll("#st-keys .k:not(.more)")].map((k) => ({ k: k.querySelector("b").textContent, what: k.textContent.slice(k.querySelector("b").textContent.length + 1), map: k.classList.contains("map"), hidden: k.hidden })));
const ownKeys = async () => (await keysNow()).filter((x) => !x.map).map((x) => x.k);
const mapKeys = async () => (await keysNow()).filter((x) => x.map).map((x) => x.k);
const modalTitle = () => page.evaluate(() => document.getElementById("modal").classList.contains("hidden") ? null : document.getElementById("modal-title").textContent);
const undo = async () => { await blur(); await page.keyboard.press("Control+z"); await wait(250); };
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);
async function drag(from, to, opts = {}) {
  if (opts.mods) for (const m of opts.mods) await page.keyboard.down(m);
  await page.mouse.move(from[0], from[1]); await page.mouse.down({ button: opts.button || "left" });
  const n = opts.steps || 8;
  for (let i = 1; i <= n; i++) { await page.mouse.move(from[0] + (to[0] - from[0]) * i / n, from[1] + (to[1] - from[1]) * i / n); await wait(opts.slow || 20); }
  if (opts.hold) await wait(opts.hold);
  await page.mouse.up({ button: opts.button || "left" });
  if (opts.mods) for (const m of opts.mods) await page.keyboard.up(m);
  await wait(250);
}
async function click(pt, mods = []) { for (const m of mods) await page.keyboard.down(m); await page.mouse.click(pt[0], pt[1]); for (const m of mods) await page.keyboard.up(m); await wait(250); }
const sizes = [[1920, 1080], [1366, 768]];
async function shot(name, w) { await page.screenshot({ path: `${OUT}/${name}-${w}.png` }); }

// ===================================================================== keys (task 4)
if (on("keys")) {
  await openLevel(NEW, "seven-cranes");
  const C = "crane:Machine_Crane (1)";
  const ids = await E(`const o = S.base.meta.objects.filter((o) => !st.isUnplaced(o.id));
    return { building: o.find((x) => x.kind === "building").id, added: o.find((x) => x.added)?.id, puzzle: o.find((x) => x.kind === "puzzle").id };`);
  const P = (id) => E("const p = st.place(arg); return [p.x, p.z, p.yaw];", id);
  const pad = (id) => E("const c = await import('/static/js/cranes.js'); const p = c.padOf(arg); return [p.x, p.z];", id);
  const lineSigs = new Map();
  const record = async (state) => { lineSigs.set(state, JSON.stringify(await keysNow())); };
  // a quiet spot on the map: empty ground near the middle of the view
  const emptyAt = async () => E(`const r = document.getElementById('view').getBoundingClientRect();
    for (let i = 0; i < 400; i++) { const sx = r.width * (0.2 + 0.6 * Math.random()), sy = r.height * (0.2 + 0.6 * Math.random());
      const [x, z] = a.app.view.toWorld(sx, sy); if (x < S.base.x0 + 20 || z < S.base.z0 + 20 || x > S.base.x0 + 580 || z > S.base.z0 + 580) continue;
      const seg = (p, q) => { const dx = q[0] - p[0], dz = q[1] - p[1], L = dx * dx + dz * dz || 1, t = Math.max(0, Math.min(1, ((x - p[0]) * dx + (z - p[1]) * dz) / L)); return Math.hypot(x - p[0] - t * dx, z - p[1] - t * dz); };
      const nearRoad = (S.level.roads || []).some((rd) => rd.points.some((p, k) => k && seg(rd.points[k - 1], p) < 20));   // (suite: away from roads, and nothing over the map there)
      const top = document.elementFromPoint(r.left + sx, r.top + sy);
      if (!nearRoad && top && top.id === 'view' && !a.app.view.hitObject(sx, sy) && !a.app.view.hitPad(sx, sy)) return [r.left + sx, r.top + sy]; } return null;`);
  await page.mouse.move(960, 500);

  // -- Select, nothing selected
  await tool("select"); await sel(null); await blur();
  let k = await ownKeys(); await record("select/none");
  check("Select, nothing selected: keys line = Click, Drag, Drag a pad, Shift+drag (select.js down/move: click selects, drag moves, a crane's pad drags, Shift rounds)",
    eq(k, ["Click", "Drag", "Drag a pad", "Shift+drag"]), k.join(" | "));
  check("  map keys follow, dimmer: Right-drag, Wheel, F", eq(await mapKeys(), ["Right-drag", "Wheel", "F"]) && await page.evaluate(() => { const a = document.querySelector("#st-keys .k:not(.map) b"), b = document.querySelector("#st-keys .k.map b"); return getComputedStyle(a).color !== getComputedStyle(b).color; }));
  let b0 = await P(ids.building);
  await click(await screenOf(b0[0], b0[1]));
  check("  Click selects", (await E("return S.selection")) === ids.building);
  await sel(null);
  await drag(await screenOf(b0[0], b0[1]), await screenOf(b0[0] + 12.3, b0[1] + 7.1));
  let b1 = await P(ids.building);
  check("  Drag moves (and selects)", Math.hypot(b1[0] - b0[0] - 12.3, b1[1] - b0[1] - 7.1) < 1.5, `${b0} -> ${b1}`); await undo();
  await sel(null);
  b0 = await P(ids.building);
  await drag(await screenOf(b0[0], b0[1]), await screenOf(b0[0] + 9.37, b0[1] + 4.61), { mods: ["Shift"] });
  b1 = await P(ids.building);
  check("  Shift+drag moves by whole metres", Number.isInteger(+b1[0].toFixed(6)) && Number.isInteger(+b1[1].toFixed(6)), `${b1}`); await undo();
  await sel(null);
  let p0 = await pad(C);
  await drag(await screenOf(p0[0], p0[1]), await screenOf(p0[0] + 6, p0[1] - 4));
  let p1 = await pad(C);
  check("  Drag a pad moves that crane's drop-off pad", Math.hypot(p1[0] - p0[0] - 6, p1[1] - p0[1] + 4) < 1.5, `${p0} -> ${p1}`); await undo();

  // -- a building selected
  await sel(ids.building); await blur();
  k = await ownKeys(); await record("select/building");
  check("Select, a building selected: Drag, Q / E, Arrows, Esc, Drag the handle, Drag a pad, Shift+drag (onKey: q/e, arrows; Esc deselects)",
    eq(k, ["Drag", "Q / E", "Arrows", "Esc", "Drag the handle", "Drag a pad", "Shift+drag"]), k.join(" | "));
  b0 = await P(ids.building);
  await page.keyboard.press("e"); await wait(200); let y1 = (await P(ids.building))[2];
  await page.keyboard.press("Shift+Q"); await wait(200); let y2 = (await P(ids.building))[2];
  const ang = (a, b) => ((a - b + 540) % 360) - 180;
  check("  Q / E rotate 15 degrees, Shift 1 degree", Math.abs(ang(y1, b0[2]) - 15) < 0.01 && Math.abs(ang(y2, y1) + 1) < 0.01, `${b0[2]} -> ${y1} -> ${y2}`);
  await undo(); await undo();
  await page.keyboard.press("ArrowRight"); await wait(200); let a1 = await P(ids.building);
  await page.keyboard.press("Shift+ArrowUp"); await wait(200); let a2 = await P(ids.building);
  check("  Arrows nudge 1 m, Shift 10 m", Math.abs(a1[0] - b0[0] - 1) < 0.01 && Math.abs(a2[1] - a1[1] - 10) < 0.01, `${b0} -> ${a1} -> ${a2}`);
  await undo(); await undo();
  const hp = await E("const r = document.getElementById('view').getBoundingClientRect(); const h = a.app.view.handlePos(arg); return [r.left + h[0], r.top + h[1]];", ids.building);
  b0 = await P(ids.building);
  const cen = await screenOf(b0[0], b0[1]);
  await drag(hp, [cen[0] + (cen[1] - hp[1]), cen[1] + (hp[0] - cen[0])]);   // a quarter turn round the centre
  let h1 = await P(ids.building);
  check("  Drag the handle rotates", Math.abs(ang(h1[2], b0[2])) > 30 && Math.hypot(h1[0] - b0[0], h1[1] - b0[1]) < 0.01, `${b0[2]} -> ${h1[2]}`); await undo();
  await drag(hp, [cen[0] + (cen[1] - hp[1]) + 3, cen[1] + (hp[0] - cen[0]) + 2], { mods: ["Shift"] });
  h1 = await P(ids.building);
  check("  Shift+drag on the handle snaps to 15 degrees", Math.abs(h1[2] / 15 - Math.round(h1[2] / 15)) < 1e-6, `${h1[2]}`); await undo();
  await page.keyboard.press("Escape"); await wait(200);
  check("  Esc deselects", (await E("return S.selection")) === null);
  await record("select/none-again");

  // -- a crane selected (shipped), then an added crane
  await sel(C); await blur();
  k = await ownKeys(); await record("select/crane");
  check("Select, a shipped crane: adds Drag the pad, Ctrl+drag, Ctrl+Arrows; no Delete (onKey: Delete only for added cranes)",
    eq(k, ["Drag", "Q / E", "Arrows", "Esc", "Drag the handle", "Drag the pad", "Ctrl+drag", "Ctrl+Arrows", "Shift+drag"]), k.join(" | "));
  b0 = await P(C); p0 = await pad(C);
  await drag(await screenOf(b0[0], b0[1]), await screenOf(b0[0] + 8, b0[1] + 5), { mods: ["Control"] });
  b1 = await P(C); p1 = await pad(C);
  check("  Ctrl+drag moves the crane with its pad", Math.hypot(b1[0] - b0[0] - 8, b1[1] - b0[1] - 5) < 1.5 && Math.hypot(p1[0] - p0[0] - (b1[0] - b0[0]), p1[1] - p0[1] - (b1[1] - b0[1])) < 0.05, `crane ${b0}->${b1} pad ${p0}->${p1}`); await undo();
  await drag(await screenOf(b0[0], b0[1]), await screenOf(b0[0] + 8, b0[1] + 5));
  p1 = await pad(C);
  check("  a plain Drag leaves the pad where it is", Math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < 0.05); await undo();
  await page.keyboard.press("Control+ArrowLeft"); await wait(200);
  b1 = await P(C); p1 = await pad(C);
  check("  Ctrl+Arrows nudge it with its pad", Math.abs(b1[0] - b0[0] + 1) < 0.01 && Math.abs(p1[0] - p0[0] + 1) < 0.01, `${b1} ${p1}`); await undo();
  await drag(await screenOf(p0[0], p0[1]), await screenOf(p0[0] - 5, p0[1] + 3));
  p1 = await pad(C);
  check("  Drag the pad moves the drop-off pad", Math.hypot(p1[0] - p0[0] + 5, p1[1] - p0[1] - 3) < 1.5); await undo();
  if (ids.added) {
    await sel(ids.added); await blur();
    k = await ownKeys(); await record("select/added");
    check("Select, an added crane: Delete listed (delete the crane)", eq(k, ["Drag", "Q / E", "Arrows", "Esc", "Drag the handle", "Delete", "Drag the pad", "Ctrl+drag", "Ctrl+Arrows", "Shift+drag"]), k.join(" | "));
    await page.keyboard.press("Delete"); await wait(300);
    check("  Delete deletes it", await E("return !S.level.objects[arg] || !!S.level.objects[arg].unplaced || !S.base.objById.has(arg)", ids.added)); await undo();
  } else info("no added crane in seven-cranes");
  // -- the base
  await sel("base"); await blur();
  k = await ownKeys(); await record("select/base");
  check("Select, the base: Drag, Arrows, Esc (base: whole metres, it does not turn)", eq(k, ["Drag", "Arrows", "Esc"]), k.join(" | "));
  const bs0 = await E("const b = st.baseAt(); return [b.x, b.z];");
  await page.keyboard.press("ArrowDown"); await wait(200); await page.keyboard.press("Shift+ArrowRight"); await wait(300);
  const bs1 = await E("const b = st.baseAt(); return [b.x, b.z];");
  check("  Arrows nudge the base 1 m, Shift 10 m", Math.abs(bs1[1] - bs0[1] + 1) < 0.01 && Math.abs(bs1[0] - bs0[0] - 10) < 0.01, `${bs0} -> ${bs1}`); await undo(); await undo();
  await drag(await screenOf(bs0[0], bs0[1]), await screenOf(bs0[0] + 6.4, bs0[1] + 3.2));
  const bs2 = await E("const b = st.baseAt(); return [b.x, b.z];");
  check("  Drag moves the base", Math.hypot(bs2[0] - bs0[0], bs2[1] - bs0[1]) > 3, `${bs0} -> ${bs2}`); await undo();
  await page.keyboard.press("Escape"); await wait(200);
  check("  Esc deselects the base", (await E("return S.selection")) === null);
  // -- placing an unplaced object (armed), and Add crane (armed)
  await E("const o = await import('/static/js/objects.js'); o.putAway(arg);", ids.puzzle); await wait(300);
  await E("const s = await import('/static/js/tools/select.js'); s.armPlace(arg);", ids.puzzle); await wait(300);
  k = await ownKeys(); await record("select/placing");
  check("Select, an unplaced object armed: Click, Esc", eq(k, ["Click", "Esc"]), k.join(" | "));
  await page.keyboard.press("Escape"); await wait(200);
  check("  Esc cancels the placing", await E("const s = await import('/static/js/tools/select.js'); return s.adding.place === null;"));
  await E("const s = await import('/static/js/tools/select.js'); s.armPlace(arg);", ids.puzzle); await wait(200);
  let spot = await emptyAt();
  await click(spot);
  check("  Click places it there", await E("return !st.isUnplaced(arg)", ids.puzzle)); await undo(); await undo();
  await tool("kind-crane"); await E("const s = await import('/static/js/tools/select.js'); s.armAddCrane(true);"); await wait(300);
  k = await ownKeys(); await record("cranes/adding");
  check("Cranes palette, Add crane armed: Click, Esc", eq(k, ["Click", "Esc"]), k.join(" | "));
  const nCr = await E("return S.base.meta.objects.filter((o) => o.kind === 'crane' && !st.isUnplaced(o.id)).length");
  spot = await emptyAt(); await click(spot);
  check("  Click places a new crane", (await E("return S.base.meta.objects.filter((o) => o.kind === 'crane' && !st.isUnplaced(o.id)).length")) === nCr + 1); await undo();
  await E("const s = await import('/static/js/tools/select.js'); s.armAddCrane(true);"); await wait(200);
  await page.keyboard.press("Escape"); await wait(200);
  check("  Esc cancels Add crane", await E("const s = await import('/static/js/tools/select.js'); return !s.adding.crane;"));
  await sel(null); await blur();
  k = await ownKeys(); await record("cranes/none");
  check("Cranes palette, nothing selected: Click, Drag, Drag a pad, Shift+drag", eq(k, ["Click", "Drag", "Drag a pad", "Shift+drag"]), k.join(" | "));
  await tool("kind-building"); await blur();
  k = await ownKeys(); await record("buildings/none");
  check("Buildings palette, nothing selected: Click, Drag, Shift+drag (no pads: the palette does not hit cranes)", eq(k, ["Click", "Drag", "Shift+drag"]), k.join(" | "));

  // -- Sculpt
  await tool("sculpt"); await blur();
  k = await ownKeys(); await record("sculpt/raise");
  check("Sculpt: Drag, Alt+click, [ / ] (sculpt.js down: alt picks the flatten height; onKey: [ ])", eq(k, ["Drag", "Alt+click", "[ / ]"]) && (await keysNow())[0].what === "raise the ground", JSON.stringify(await keysNow()));
  spot = await emptyAt();
  const sum = (g) => E(`let s = 0; for (const v of S.${g}) s += Math.abs(v); return s;`);
  const s0 = await sum("sculpt");
  await drag(spot, [spot[0] + 30, spot[1] + 10], { hold: 200 });
  check("  Drag sculpts", (await sum("sculpt")) > s0); await undo();
  await click(spot, ["Alt"]);
  check("  Alt+click picks the flatten height", await E("const m = await import('/static/js/tools/sculpt.js'); return m.brush.flat != null;"));
  let r0 = await E("const m = await import('/static/js/tools/sculpt.js'); return m.brush.radius;");
  await page.keyboard.press("]"); await wait(150); let r1 = await E("const m = await import('/static/js/tools/sculpt.js'); return m.brush.radius;");
  await page.keyboard.press("["); await wait(150); let r2 = await E("const m = await import('/static/js/tools/sculpt.js'); return m.brush.radius;");
  check("  [ and ] change the radius", r1 > r0 && Math.abs(r2 - r0) < 1e-9, `${r0} ${r1} ${r2}`);
  await E("const m = await import('/static/js/tools/sculpt.js'); m.brush.mode = 'flatten'; m.brush.flat = null; document.dispatchEvent(new CustomEvent('panel-refresh'));"); await wait(200);
  await record("sculpt/flatten");
  check("  the line follows the brush's mode", (await keysNow())[0].what === "flatten");
  await E("const m = await import('/static/js/tools/sculpt.js'); m.brush.mode = 'raise'; document.dispatchEvent(new CustomEvent('panel-refresh'));");

  // -- Road
  await tool("road"); await E("a.app.view.selRoad = -1; a.app.view.selPoint = -1; document.dispatchEvent(new CustomEvent('panel-refresh'));"); await wait(200); await blur();
  k = await ownKeys(); await record("road/none");
  check("Road, no road selected: Click, Click a road", eq(k, ["Click", "Click a road"]), k.join(" | "));
  const nR = await E("return S.level.roads.length");
  const rp = await E("const r = S.level.roads[0]; const k = Math.floor(r.points.length / 2); return r.points[k];");
  await click(await screenOf(rp[0], rp[1]));
  check("  Click a road selects it", (await E("return a.app.view.selRoad")) === 0);
  k = await ownKeys(); await record("road/selected");
  check("Road, a road selected: Click, Drag a point, Shift+click, Alt+click a point, Delete, Enter / Esc, Click a road (road.js down/onKey)",
    eq(k, ["Click", "Drag a point", "Shift+click", "Alt+click a point", "Delete", "Enter / Esc", "Click a road"]), k.join(" | "));
  const np = () => E("return S.level.roads[a.app.view.selRoad]?.points.length ?? -1");
  let n0 = await np();
  spot = await emptyAt(); await click(spot);
  check("  Click adds a point", (await np()) === n0 + 1); await undo();
  await E("a.app.view.selRoad = 0; a.app.view.selPoint = -1; document.dispatchEvent(new CustomEvent('panel-refresh'));"); await wait(150);
  n0 = await np();
  const mid = await E("const p = S.level.roads[0].points; return [(p[0][0] + p[1][0]) / 2 + 1, (p[0][1] + p[1][1]) / 2 + 1];");
  const sp = await screenOf(mid[0], mid[1]);
  await click(sp, ["Shift"]);
  const ins = await E("return a.app.view.selPoint");
  check("  Shift+click inserts a point on the nearest segment (not at an end)", (await np()) === n0 + 1 && ins > 0 && ins < n0, `point ${ins} of ${n0 + 1}`);
  const pt = await E("return S.level.roads[a.app.view.selRoad].points[a.app.view.selPoint].slice()");
  const pts = await screenOf(pt[0], pt[1]);
  await drag(pts, [pts[0] + 25, pts[1] + 15]);
  const pt2 = await E("return S.level.roads[a.app.view.selRoad].points[arg].slice()", ins);
  check("  Drag a point moves it", Math.hypot(pt2[0] - pt[0], pt2[1] - pt[1]) > 2, `${pt} -> ${pt2}`); await undo();
  const nb = await np();
  await click(await screenOf(pt[0], pt[1]), ["Alt"]);
  check("  Alt+click a point removes it", (await np()) === nb - 1, `${nb} -> ${await np()}`); await undo();
  await E("a.app.view.selRoad = 0; a.app.view.selPoint = 1; document.dispatchEvent(new CustomEvent('panel-refresh'));"); await wait(150);
  check("  with a point selected, Delete says remove the point", (await keysNow()).find((x) => x.k === "Delete").what === "remove the point");
  n0 = await np(); await page.keyboard.press("Delete"); await wait(200);
  check("  Delete removes the point", (await np()) === n0 - 1); await undo();
  await E("a.app.view.selRoad = 0; a.app.view.selPoint = -1; document.dispatchEvent(new CustomEvent('panel-refresh'));"); await wait(150);
  check("  with no point selected, Delete says delete the road", (await keysNow()).find((x) => x.k === "Delete").what === "delete the road");
  await page.keyboard.press("Delete"); await wait(200);
  check("  Delete deletes the road", (await E("return S.level.roads.length")) === nR - 1); await undo();
  await E("a.app.view.selRoad = 0; document.dispatchEvent(new CustomEvent('panel-refresh'));"); await wait(150);
  await page.keyboard.press("Enter"); await wait(200);
  const fin1 = await E("return a.app.view.selRoad");
  await E("a.app.view.selRoad = 0; document.dispatchEvent(new CustomEvent('panel-refresh'));"); await wait(150);
  await page.keyboard.press("Escape"); await wait(200);
  check("  Enter and Esc finish the road", fin1 === -1 && (await E("return a.app.view.selRoad")) === -1);
  if (nR > 1) {
    await E("a.app.view.selRoad = 0; document.dispatchEvent(new CustomEvent('panel-refresh'));"); await wait(150);
    const rq = await E("const r = S.level.roads[1]; const k = Math.floor(r.points.length / 2); return r.points[k];");
    await click(await screenOf(rq[0], rq[1]));
    check("  Click a road (another) selects it", (await E("return a.app.view.selRoad")) === 1);
  }
  spot = await emptyAt();
  await E("a.app.view.selRoad = -1; a.app.view.selPoint = -1; document.dispatchEvent(new CustomEvent('panel-refresh'));"); await wait(150);
  await click(spot);
  check("  with no road selected, Click starts a new road", (await E("return S.level.roads.length")) === nR + 1); await undo();
  await E("a.app.view.selRoad = -1; a.app.view.selPoint = -1;");

  // -- Scrap pourer
  await tool("pour"); await blur();
  const mode = () => E("const m = await import('/static/js/tools/pour.js'); return m.pb.mode;");
  k = await ownKeys(); await record("pour/pour");
  check("Scrap pourer (Pour): Hold or drag, X, Alt+click, [ / ] (pour.js down/onKey)", eq(k, ["Hold or drag", "X", "Alt+click", "[ / ]"]) && (await keysNow())[0].what === "pour scrap", k.join(" | "));
  spot = await emptyAt();
  const ps0 = await E("let s = 0; for (const v of S.pour) s += v; return s;");
  await drag(spot, [spot[0] + 20, spot[1]], { hold: 250 });
  check("  Drag pours", (await E("let s = 0; for (const v of S.pour) s += v; return s;")) > ps0 + 1); await undo();
  await page.keyboard.press("x"); await wait(150); const m1 = await mode(); await record("pour/erase");
  await page.keyboard.press("x"); await wait(150); const m2 = await mode(); await record("pour/move");
  k = await ownKeys();
  check("  X cycles Pour, Erase, Move; in Move the line adds Shift+drag", m1 === "erase" && m2 === "move" && eq(k, ["Drag", "Shift+drag", "X", "Alt+click", "[ / ]"]), `${m1} ${m2} ${k.join(" | ")}`);
  const heap = await E("let best = 0, k = -1; for (let i = 0; i < S.pour.length; i++) if (S.pour[i] > best) { best = S.pour[i]; k = i; } return [S.base.x0 + (k % 600) + 0.5, S.base.z0 + Math.floor(k / 600) + 0.5, best];");
  const hs = await screenOf(heap[0], heap[1]);
  const at = (x, z) => E("const i = Math.floor(arg[0] - S.base.x0), j = Math.floor(arg[1] - S.base.z0); return S.pour[j * 600 + i];", [x, z]);
  const before = await at(heap[0], heap[1]);
  await drag(hs, [hs[0] + 120, hs[1] + 40], { hold: 100 });
  check("  Move: Drag picks the scrap up and lays it down where released", (await at(heap[0], heap[1])) < before, `${before} -> ${await at(heap[0], heap[1])}`); await undo();
  await drag(hs, [hs[0] + 120, hs[1] + 40], { mods: ["Shift"], hold: 300, slow: 60 });
  check("  Move: Shift+drag keeps picking up along the way (a stroke)", await E("return S.level.pour.strokes?.at(-1)?.mode === 'move'")); await undo();
  await page.keyboard.press("x"); await wait(150);
  await E("const m = await import('/static/js/tools/pour.js'); m.pb.mode = 'pour';");
  await page.mouse.move(spot[0], spot[1]); await page.keyboard.down("Alt"); await page.mouse.down(); await wait(80); await page.mouse.up(); await page.keyboard.up("Alt"); await wait(200);
  check("  Alt+click switches Pour and Erase", (await mode()) === "erase"); await undo();
  await E("const m = await import('/static/js/tools/pour.js'); m.pb.mode = 'pour'; document.dispatchEvent(new CustomEvent('panel-refresh'));");
  r0 = await E("const m = await import('/static/js/tools/pour.js'); return m.pb.radius;");
  await page.keyboard.press("]"); await wait(150); r1 = await E("const m = await import('/static/js/tools/pour.js'); return m.pb.radius;");
  check("  [ and ] change the radius", r1 > r0); await page.keyboard.press("["); await wait(100);

  // -- Physics brush
  await tool("physics"); await blur();
  k = await ownKeys(); await record("physics/paint");
  check("Physics brush: Drag, X, Alt+click, [ / ] (physics.js down/onKey)", eq(k, ["Drag", "X", "Alt+click", "[ / ]"]) && (await keysNow())[0].what === "paint the area", k.join(" | "));
  const painted = () => E("let n = 0; for (const v of S.phys) if (v >= 0.5) n++; return n;");
  const pn0 = await painted(); spot = await emptyAt();
  await drag(spot, [spot[0] + 40, spot[1]]);
  check("  Drag paints the area", (await painted()) > pn0); await undo();
  const pm = () => E("const m = await import('/static/js/tools/physics.js'); return m.phb.mode;");
  await page.keyboard.press("x"); await wait(150); const pm1 = await pm(); await record("physics/erase");
  check("  X switches Paint and Erase; the line follows", pm1 === "erase" && (await keysNow())[0].what === "erase from the area");
  await page.keyboard.press("x"); await wait(150);
  await page.mouse.move(spot[0], spot[1]); await page.keyboard.down("Alt"); await page.mouse.down(); await wait(60); await page.mouse.up(); await page.keyboard.up("Alt"); await wait(200);
  check("  Alt+click switches Paint and Erase", (await pm()) === "erase"); await undo();
  await E("const m = await import('/static/js/tools/physics.js'); m.phb.mode = 'paint'; document.dispatchEvent(new CustomEvent('panel-refresh'));");
  r0 = await E("const m = await import('/static/js/tools/physics.js'); return m.phb.radius;");
  await page.keyboard.press("["); await wait(150); r1 = await E("const m = await import('/static/js/tools/physics.js'); return m.phb.radius;");
  check("  [ and ] change the radius", r1 < r0); await page.keyboard.press("]"); await wait(100);

  // -- Measure
  await tool("measure"); await blur();
  k = await ownKeys(); await record("measure");
  check("Measure: Drag, Esc (measure.js down/onKey)", eq(k, ["Drag", "Esc"]), k.join(" | "));
  spot = await emptyAt();
  await drag(spot, [spot[0] + 80, spot[1] + 30]);
  const hasM = () => page.evaluate(() => /Measurement/i.test(document.getElementById("options-body").innerText));
  const m1v = await hasM(); await page.keyboard.press("Escape"); await wait(200);
  check("  Drag measures, Esc clears", m1v && !(await hasM()));

  // -- tools without keys of their own
  for (const id of ["terrain", "validate", "settings"]) {
    await tool(id); await blur(); await record(id);
    const own = await ownKeys(), map = await mapKeys();
    check(`${id}: no keys of its own (down returns false, no onKey); the map's Drag, Wheel, F`, own.length === 0 && eq(map, ["Drag", "Wheel", "F"]), `${own} | ${map}`);
  }
  // -- the map's keys work
  await tool("terrain");
  const view = () => E("return [S.view.cx, S.view.cz, S.view.scale];");
  let v0 = await view(); await drag([900, 500], [1000, 560]);
  let v1 = await view();
  check("map: Drag pans (a tool without keys)", Math.hypot(v1[0] - v0[0], v1[1] - v0[1]) > 1);
  await tool("select"); await sel(null); v0 = await view();
  spot = await emptyAt(); await drag(spot, [spot[0] - 80, spot[1] - 40], { button: "right" }); v1 = await view();
  check("map: Right-drag pans (a tool with keys)", Math.hypot(v1[0] - v0[0], v1[1] - v0[1]) > 1);
  await page.mouse.move(900, 500); await page.mouse.wheel(0, -300); await wait(300); const v2 = await view();
  check("map: Wheel zooms", v2[2] > v1[2]);
  await page.keyboard.press("f"); await wait(300); const v3 = await view();
  check("map: F fits", v3[2] < v2[2]);

  // -- the line changes with tool and selection
  // the same line only where the tool does the same: Select and the Cranes palette with nothing selected, and the three
  // tools without keys of their own
  const same = [], ok = new Set(["select/none~select/none-again", "select/none~cranes/none", "select/none-again~cranes/none", "terrain~validate", "terrain~settings", "validate~settings"]);
  const st = [...lineSigs.keys()];
  for (let i = 0; i < st.length; i++) for (let j = i + 1; j < st.length; j++) if (lineSigs.get(st[i]) === lineSigs.get(st[j])) same.push(`${st[i]}~${st[j]}`);
  check("the line changes with the tool and with the selection: over the states visited, two are alike only where the tool does the same", same.every((x) => ok.has(x)), `${st.length} states; alike: ${same.join(", ")}`);
  check("  ... and the line came back the same for the same state", lineSigs.get("select/none") === lineSigs.get("select/none-again"));

  // -- 1366: the cursor readout and the scale never give way
  for (const [w, h] of sizes) {
    await page.setViewportSize({ width: w, height: h }); await wait(400);
    await tool("select"); await sel(C); await blur();
    const heapS = await screenOf(heap[0], heap[1]);
    await page.mouse.move(heapS[0], heapS[1]); await wait(400);
    const lay = await page.evaluate(() => {
      const c = document.getElementById("st-cursor"), s = document.getElementById("st-scale"), k = document.getElementById("st-keys");
      const rc = c.getBoundingClientRect(), rs = s.getBoundingClientRect(), rk = k.getBoundingClientRect();
      const vis = [...k.querySelectorAll(".k")].filter((x) => !x.hidden);
      const lastR = vis.length ? Math.max(...vis.map((x) => x.getBoundingClientRect().right)) : 0;
      return { cursor: c.textContent, cursorFull: c.scrollWidth <= c.clientWidth + 1, cursorIn: rc.left >= rk.right - 1 && rs.right <= innerWidth + 1, keysClipped: lastR > rk.right + 1,
        shown: vis.map((x) => x.textContent), cut: k.dataset.cut, title: k.title.split("\n").length };
    });
    check(`${w}: a crane selected, cursor over a pile: the cursor readout and scale are whole and in view; no key item is clipped`, lay.cursorFull && lay.cursorIn && !lay.keysClipped && /pile/.test(lay.cursor), JSON.stringify(lay));
    if (w === 1366) info("1366: what gives way", `the last ${lay.cut} items (map keys first, then the tool's from the end), counted by "+N more"; all ${lay.title} in the tooltip. Shown: ${lay.shown.join(" · ")}`);
  }
  await page.setViewportSize({ width: 1920, height: 1080 });
}

// ===================================================================== Validation (task 7)
async function validationRows() {
  return page.evaluate(() => [...document.querySelectorAll("#options-body .list.issues .issue")].map((r) => ({ cls: r.className, what: r.querySelector(".what")?.textContent || r.textContent, fix: r.querySelector(":scope > button")?.textContent || null, detail: !!r.querySelector(".detail") })));
}
if (on("validate")) {
  for (const level of ["err-level", "the-long-level-name-for-the-top-bar-test"]) {
    const rec = {};
    for (const base of [OLD, NEW]) {
      await openLevel(base, level); await tool("validate");
      const rows = await validationRows();
      const jumps = [], fixes = [];
      for (let i = 0; i < rows.length; i++) {
        await tool("validate"); await wait(150);
        await E("S.view.cx = 0; S.view.cz = 0; S.view.scale = 1; a.app.view.request();");
        await page.evaluate((i) => document.querySelectorAll("#options-body .list.issues .issue")[i].querySelector(".what").click(), i); await wait(300);
        jumps.push(await E("return [S.tool, S.selection, Math.round(S.view.cx), Math.round(S.view.cz), +S.view.scale.toFixed(2)]"));
      }
      for (let i = 0; i < rows.length; i++) {
        if (!rows[i].fix) continue;
        await openLevel(base, level); await tool("validate");
        const r = (await validationRows())[i];
        if (r.what !== rows[i].what) { fixes.push(["moved", r.what]); continue; }
        await page.evaluate((i) => document.querySelectorAll("#options-body .list.issues .issue")[i].querySelector(":scope > button").click(), i); await wait(600); await settle(); await wait(300);
        await tool("validate");
        fixes.push([rows[i].what, (await validationRows()).map((x) => x.what).sort()]);
      }
      rec[base] = { rows, jumps, fixes };
    }
    const o = rec[OLD], n = rec[NEW];
    check(`Validation ${level}: the same problem rows, same wording, same order, same fix buttons (${n.rows.length} rows)`, eq(o.rows.map((r) => [r.cls, r.what, r.fix]), n.rows.map((r) => [r.cls, r.what, r.fix])));
    check(`Validation ${level}: every row jumps as before (tool, selection, view)`, eq(o.jumps, n.jumps), JSON.stringify(n.jumps.filter((j, i) => !eq(j, o.jumps[i]))));
    check(`Validation ${level}: every fix button fixes as before (${n.fixes.length} fixes, the list after each the same)`, n.fixes.length > 0 && eq(o.fixes, n.fixes), JSON.stringify(n.fixes.map((f) => f[0])));
  }
  // the panel's own parts
  await openLevel(NEW, "err-level"); await tool("validate");
  const parts = await page.evaluate(() => ({ help: !!document.querySelector("#side-help .help-btn"), hint: [...document.querySelectorAll("#options-body > .hint")].map((h) => h.textContent),
    layersBtn: !![...document.querySelectorAll("#options-body button")].find((b) => /^Layers/.test(b.textContent)), firstBelowCounts: document.querySelector("#options-body > .counts + .list.issues") !== null }));
  await page.click("#side-help .help-btn"); await wait(200);
  const helpText = await page.evaluate(() => document.querySelector("#options-body .helptext")?.textContent || "");
  check("Validation: the explainer is behind ?, word for word; the list follows the counts; the Layers button stays", parts.help && !parts.hint.some((t) => /^Live checks/.test(t)) && /^Live checks of the level\. Errors \(red\)/.test(helpText) && parts.layersBtn && parts.firstBelowCounts, JSON.stringify(parts));
  await page.click("#side-help .help-btn"); await wait(150);
  // a problem with a technical line (as a build's problem has): the line moves to Details
  await E(`const is = await import('/static/js/issues.js'); S.derived.issues = [...S.derived.issues, is.issue("warning", "A test problem with a technical line", "Why.", "What to do.", { detail: "raw builder text 123" })]; document.dispatchEvent(new CustomEvent('panel-refresh'));`); await wait(300);
  const tech = await page.evaluate(() => ({ inRow: !!document.querySelector("#options-body .list.issues .detail"), dsec: document.querySelector("#options-body .dsec .dsec-head")?.textContent, open: document.querySelector("#options-body .dsec")?.classList.contains("open") }));
  await page.click("#options-body .dsec-head"); await wait(200);
  const techIn = await page.evaluate(() => document.querySelector("#options-body .dsec-body")?.textContent || "");
  check("Validation: a technical line leaves its row for the closed Details section, word for word", !tech.inRow && tech.open === false && /1 technical line/.test(tech.dsec || "") && /Technical detail: raw builder text 123/.test(techIn), JSON.stringify(tech));
  await page.click("#options-body .dsec-head"); await wait(100);
}

// ===================================================================== Level settings (task 7)
if (on("settings")) {
  writes = true;
  await openLevel(NEW, "settings-test"); await tool("settings");
  const visible = await page.evaluate(() => document.getElementById("options-body").innerText);
  check("Level settings default: Created, Saved, Cubes per cell, m3 per piece, Spread, Base data and Re-export are not in view",
    !/Created|Cubes per cell|m3 per piece|Spread m|Exported|Base as shipped|Re-export/.test(visible) && /Foundation/.test(visible) && /Physics/.test(visible) && /Max walk slope/.test(visible) && /Power cells: the level's scrap makes about/.test(visible), visible.slice(0, 120));
  await page.click("#options-body .dsec-head"); await wait(300);
  const inDet = await page.evaluate(() => document.querySelector("#options-body .dsec-body").textContent);
  check("  Details holds Created, Saved, Cubes per cell, Pile estimate, Base data and Re-export base data", ["Created", "Saved", "Cubes per cell", "m3 per piece", "Spread m", "Exported", "Base as shipped", "Re-export base data"].every((t) => inDet.includes(t)), inDet.replace(/\n/g, " | ").slice(0, 300));
  // the closed Foundation list shows each of its names whole at every size: its text box (client width less padding and
  // a 24 px drop arrow) against the longest name measured in the list's own font
  const cut = [];
  for (const [w, hh] of [[1920, 1080], [1366, 768], [1280, 752], [900, 600]]) {
    await page.setViewportSize({ width: w, height: hh }); await wait(300);
    const m = await page.evaluate(() => {
      const x = [...document.querySelectorAll("#options-body select")].find((q) => [...q.options].some((o) => o.value === "conform"));
      const cs = getComputedStyle(x), ctx = document.createElement("canvas").getContext("2d");
      ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
      return { room: x.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - 24, widest: Math.max(...[...x.options].map((o) => Math.ceil(ctx.measureText(o.textContent).width))) };
    });
    cut.push(`${w}: ${m.room} for ${m.widest}`); if (m.room < m.widest) cut.push("CUT");
  }
  await page.setViewportSize({ width: 1920, height: 1080 }); await wait(300);
  check("  the closed Foundation list has room for its longest name at 1920, 1366, 1280x752 and 900 wide", !cut.includes("CUT"), cut.join("; "));
  // every field saves and reloads
  const setField = async (label, value) => page.evaluate(([label, value]) => {
    const l = [...document.querySelectorAll("#options-body label.field")].find((x) => x.firstChild.textContent === label);
    const i = l.querySelector("input, select"); i.value = value; i.dispatchEvent(new Event("change", { bubbles: true }));
  }, [label, value]);
  await page.evaluate(() => { const t = document.querySelector("#options-body textarea"); t.value = "notes from the t47 check"; t.dispatchEvent(new Event("change")); }); await wait(150);
  const vals = [["Foundation", "conform", "foundation", "conform"], ["Physics", "off", "physics", false], ["Max walk slope", "41", "max_walk_slope", 41], ["Cover wanted m", "1.5", "cover_min", 1.5],
    ["Cubes per cell", "4", "cubes_per_cell", 4], ["m3 per piece", "0.9", "pile_volume_per_piece", 0.9], ["Spread m", "2.5", "pile_blur", 2.5]];
  for (const [label, v] of vals) { await setField(label, v); await wait(250); }
  await E("await window.__editor.save(true);"); await wait(800);
  await openLevel(NEW, "settings-test");
  const st = await E("return S.level.settings");
  const bad = vals.filter(([, , k, v]) => st[k] !== v);
  check("every Level settings field saves and reloads (notes, foundation, physics, max walk slope, cover, cubes per cell, m3 per piece, spread)", !bad.length && st.notes === "notes from the t47 check", JSON.stringify(bad.map((b) => [b[2], st[b[2]]])));
  await tool("settings");
  const open = await page.evaluate(() => document.querySelector("#options-body .dsec").classList.contains("open"));
  if (!open) await page.click("#options-body .dsec-head");
  await page.click('#options-body button:text-is("Re-export base data")'); await wait(400);
  const t = await modalTitle();
  check("Re-export base data is reachable in Details and opens its question as today (cancelled here)", t === "Re-export base data");
  await page.click('#modal-actions button:text-is("Cancel")'); await wait(200);
  check("  Details stays open through a redraw (open state for the session)", await page.evaluate(() => document.querySelector("#options-body .dsec").classList.contains("open")));
  writes = false;
}

// ===================================================================== builds, report, Install (task 7)
const reportPairs = () => page.evaluate(() => {
  const body = document.getElementById("modal-body");
  const kv = [...body.querySelectorAll(".kv")].flatMap((k) => { const c = [...k.children]; const out = []; for (let i = 0; i + 1 < c.length; i += 2) out.push([c[i].textContent, c[i + 1].textContent, c[i + 1].className || ""]); return out; });
  const cranes = [...body.querySelectorAll(".crane-table tr")].map((r) => r.textContent);
  const issues = [...body.querySelectorAll(".issue")].map((r) => r.className + "|" + r.querySelector(".what").textContent + "|" + (r.querySelector(".detail")?.textContent || ""));
  return { kv, cranes, issues, img: !!body.querySelector("img[src*='preview.png']") };
});
async function openReportDetails() { await page.evaluate(() => { const h = document.querySelector("#modal-body .dsec-head"); if (h && h.getAttribute("aria-expanded") !== "true") h.click(); }); await wait(250); }
async function closeReportDetails() { await page.evaluate(() => { const h = document.querySelector("#modal-body .dsec-head"); if (h && h.getAttribute("aria-expanded") === "true") h.click(); }); await wait(200); }
async function runRealBuild(level, prep, label) {
  writes = true; blockBuild = false;
  await openLevel(NEW, level);
  if (prep) await prep();
  let resp = null; const seen = [], serverF = [];
  const onResp = async (r) => {
    try {
      if (/\/api\/levels\/[^/]+\/build$/.test(r.url()) && r.request().method() === "POST") resp = await r.json();
      if (/\/api\/build\/progress/.test(r.url())) { const j = await r.json(); if (j.running) serverF.push([Date.now(), j.fraction, j.step]); }
    } catch (_) { /* a body that is gone */ }
  };
  page.on("response", onResp);
  page.evaluate(() => window.__editor.commands.build()).catch(() => {});
  const t0 = Date.now(); let midShots = 0, title = null;
  while (Date.now() - t0 < 600000) {
    title = await modalTitle();
    if (title && /^Build finished/.test(title)) break;
    if (title && /^The build|^Stopped/.test(title)) break;
    if (title && !/^Building/.test(title)) { const b = await page.$('#modal-actions button:text-is("Build anyway"), #modal-actions button:text-is("Build")'); if (b) await b.click(); }
    if (title && /^Building/.test(title)) {
      const s = await page.evaluate(() => ({ step: document.querySelector(".waitpanel .step")?.textContent, now: Number(document.querySelector(".waitpanel .segs")?.getAttribute("aria-valuenow")), left: document.querySelector(".waitpanel .left")?.textContent }));
      seen.push([Date.now(), s.step, s.now, s.left]);
      if (label && midShots < 2 && serverF.length >= 3 && s.now > 0) {
        const [w, h] = sizes[midShots];
        await page.setViewportSize({ width: w, height: h }); await wait(300);
        await shot(`${label}-build-window-mid`, w); midShots++;
        if (midShots === 1) { await page.click(".waitpanel details.more summary"); await wait(200); await shot(`${label}-build-window-more-detail`, w); await page.click(".waitpanel details.more summary"); }
      }
    }
    await wait(400);
  }
  page.off("response", onResp);
  await page.setViewportSize({ width: 1920, height: 1080 }); await wait(300);
  blockBuild = true; writes = false;
  return { resp, seen, serverF, title, secs: Math.round((Date.now() - t0) / 1000) };
}
function windowChecks(name, b) {
  const steps = [...new Set(b.seen.map((x) => x[1]))];
  const lastSample = b.seen.length ? b.seen.at(-1)[0] : 0;    // (a step the page got after the last sample: not sampled)
  const serverSteps = [...new Set(b.serverF.filter((x) => x[0] < lastSample).map((x) => x[2]))];
  check(`${name}: the build window showed each step the server reported (${steps.length} steps), in capitals, plus Saving the level first`,
    serverSteps.filter((s) => s && s !== "Finished").every((s) => steps.includes(s)) && steps[0] === "Saving the level", `${steps.join(" > ")}; not seen: ${serverSteps.filter((x) => !steps.includes(x)).join(", ") || "none"}`);
  let mono = true, ahead = 0;
  for (let i = 1; i < b.seen.length; i++) if (b.seen[i][2] < b.seen[i - 1][2]) mono = false;
  for (const [t, , now] of b.seen) { const sv = b.serverF.filter((x) => x[0] <= t + 50).at(-1); if (sv && sv[1] != null && now > Math.round(100 * sv[1]) + 1) ahead++; }
  check(`${name}: the segments never went back and never ran ahead of the server's share done`, mono && ahead === 0, `${b.seen.length} samples, ${ahead} ahead; last ${JSON.stringify(b.seen.at(-1))}`);
}
async function compareReport(name, r, level) {
  // the new report: everything in view plus Details opened, against the old report of the same build result
  await openLevel(NEW, level);
  page.evaluate((r) => window.__editor.commands.showReport(r), r).catch(() => {}); await wait(800);
  await closeReportDetails();
  const def = await reportPairs();
  await openReportDetails();
  const all = await reportPairs();
  const viewOnly = await page.evaluate(() => { const b = document.getElementById("modal-body"); const d = b.querySelector(".dsec"); return [...b.querySelectorAll(".issue")].every((x) => !d.contains(x)); });
  await page.click('#modal-actions button:text-is("Close")').catch(() => {}); await wait(300);
  await openLevel(OLD, level);
  page.evaluate((r) => window.__editor.commands.showReport(r), r).catch(() => {}); await wait(800);
  const old = await reportPairs();
  await page.click('#modal-actions button:text-is("Close")').catch(() => {}); await wait(300);
  cur = NEW;
  // the Foundation row names the foundation as the page does now (foundationnames.js); the earlier report showed the stored word
  const FNAME = { rest: "Improved foundation", original: "Original foundation", surface: "Flat pad foundation", conform: "Fitted foundation" };
  for (const p of old.kv) if (p[0] === "Foundation") p[1] = p[1].replace(/^(\w+)(?= \()/, (w) => FNAME[w] || w);
  const key = (p) => p[0] + " = " + p[1];
  const missing = old.kv.filter((p) => !all.kv.some((q) => key(q) === key(p) && q[2] === p[2]));
  check(`${name}: the report shows every row the old report showed, same label, value and colour (${old.kv.length} rows)`, !missing.length && all.kv.length === old.kv.length, JSON.stringify(missing));
  check(`${name}: the same problems, warnings and notes (with their technical lines), all in view outside Details`, eq(old.issues.sort(), all.issues.sort()) && eq(def.issues.sort(), all.issues.sort()) && viewOnly, `${old.issues.length} rows`);
  check(`${name}: the cranes table and the preview picture are still shown`, eq(old.cranes, all.cranes) && old.img === all.img);
  const marked = def.kv.filter((p) => /err|warn/.test(p[2]));
  const markedAll = all.kv.filter((p) => /err|warn/.test(p[2]) && p[0] !== "Result");
  check(`${name}: every row the editor marks red or amber is in view with Details closed`, markedAll.every((p) => def.kv.some((q) => key(q) === key(p))), JSON.stringify(markedAll.map(key)));
  info(`${name}: rows in view / in Details`, `${def.kv.map((p) => p[0]).join(", ")} || ${all.kv.filter((p) => !def.kv.some((q) => key(q) === key(p))).map((p) => p[0]).join(", ")}`);
  return { def, all, old, marked };
}
if (on("build")) {
  const saved = (n) => `${T}/build-${n}.json`;
  // 1. plain
  let b1 = fs.existsSync(saved("plain")) ? JSON.parse(fs.readFileSync(saved("plain"))) : null;
  if (!b1) { b1 = await runRealBuild("four-piles", null, "06"); fs.writeFileSync(saved("plain"), JSON.stringify(b1)); }
  check("build 1 (four-piles, plain) finished", /^Build finished/.test(b1.title || "") && b1.resp && b1.resp.ok, `${b1.title} in ${b1.secs} s`);
  if (b1.seen.length) windowChecks("build 1", b1);
  if (b1.resp) await compareReport("build 1 report", b1.resp, "four-piles");
  // 2. a painted physics area
  let b2 = fs.existsSync(saved("paint")) ? JSON.parse(fs.readFileSync(saved("paint"))) : null;
  if (!b2) {
    b2 = await runRealBuild("four-piles-paint", async () => {
      await tool("physics");
      const pile = await E("let best = 0, k = -1; for (let i = 0; i < S.pour.length; i++) if (S.pour[i] > best) { best = S.pour[i]; k = i; } return [S.base.x0 + (k % 600) + 0.5, S.base.z0 + Math.floor(k / 600) + 0.5];");
      await E("a.app.view.centerOn(arg[0], arg[1], 4);", pile); await wait(400);
      const s = await screenOf(pile[0], pile[1]);
      await drag([s[0] - 30, s[1]], [s[0] + 30, s[1]]);
      await E("await window.__editor.save(true);"); await wait(800);
    }, null);
    fs.writeFileSync(saved("paint"), JSON.stringify(b2));
  }
  check("build 2 (four-piles with a painted physics area) finished", /^Build finished/.test(b2.title || "") && b2.resp && b2.resp.ok, `${b2.title} in ${b2.secs} s`);
  if (b2.seen.length) windowChecks("build 2", b2);
  if (b2.resp) {
    const c = await compareReport("build 2 report", b2.resp, "four-piles-paint");
    const phys = c.all.kv.filter((p) => p[0] === "Physics").map((p) => p[1]).join(" / ");
    check("build 2 report: the physics row with the painted area (and reused tiles, when any) is shown (in Details)", /painted physics area/.test(phys), phys);
  }
  // 3. a build the builder fails: a crane whose pad is far higher than the crane (the editor's preflight: Build anyway)
  let b3 = fs.existsSync(saved("fail")) ? JSON.parse(fs.readFileSync(saved("fail"))) : null;
  if (!b3) {
    b3 = await runRealBuild("four-piles-fail", async () => {
      const C = "crane:Machine_Crane (1)";
      await E(`const o = await import('/static/js/objects.js'); const b = st.baseAt(); o.placeObject(arg, b.x + 60, b.z + 10);`, C); await wait(600);
      await E(`const c = await import('/static/js/cranes.js'); const o = await import('/static/js/objects.js'); const comp = await import('/static/js/compose.js');
        const p = st.place(arg), pad = { x: p.x + 25, z: p.z }; o.setPad(arg, pad.x, pad.z);
        const i0 = Math.floor(pad.x - S.base.x0), j0 = Math.floor(pad.z - S.base.z0);
        for (let j = j0 - 6; j <= j0 + 6; j++) for (let i = i0 - 6; i <= i0 + 6; i++) S.sculpt[j * 600 + i] += 14;
        a.recompose(); S.dirty = true;`, C); await wait(1500); await settle();
      await E("await window.__editor.save(true);"); await wait(800);
    }, null);
    fs.writeFileSync(saved("fail"), JSON.stringify(b3));
  }
  check("build 3 (four-piles with a crane pad 14 m up) ends with problems", /^Build finished, with problems/.test(b3.title || "") && b3.resp && b3.resp.built === false, `${b3.title} in ${b3.secs} s`);
  if (b3.resp) {
    await openLevel(NEW, "four-piles-fail");
    const c = await compareReport("build 3 report", b3.resp, "four-piles-fail");
    check("build 3: its error shows without opening anything (a red problem row and a red heading, Details closed)", c.def.issues.some((x) => /issue error/.test(x)), JSON.stringify(c.def.issues.slice(0, 2)));
  }
  // a build that does not finish (the request cut off in the page; no build is started)
  await openLevel(NEW, "four-piles");
  blockBuild = true;
  page.evaluate(() => window.__editor.commands.build()).catch(() => {});
  await page.waitForFunction(() => /^The build/.test(document.getElementById("modal-title").textContent) && !document.getElementById("modal").classList.contains("hidden"), null, { timeout: 30000 }).catch(() => {});
  const fail = await page.evaluate(() => ({ title: document.getElementById("modal-title").textContent, text: document.getElementById("modal-body").innerText, open: document.querySelector("#modal-body details")?.open }));
  check("a build that did not finish: the reason and what to do in view, More detail closed", /did not finish/.test(fail.title) && /Reason: /.test(fail.text) && /What to do: /.test(fail.text) && fail.open === false, fail.text.slice(0, 160));
  for (const [w, h] of sizes) { await page.setViewportSize({ width: w, height: h }); await wait(300); await shot("11-build-did-not-finish", w); }
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.click('#modal-actions button:text-is("Close")'); await wait(300);

  // the Install window: fields against the old window
  const installKv = async () => { page.evaluate(() => window.__editor.commands.install()).catch(() => {}); await page.waitForFunction(() => /^Install into/.test(document.getElementById("modal-title").textContent), null, { timeout: 15000 });
    await wait(300); const d = await reportPairs(); return d.kv; };
  await openLevel(OLD, "four-piles"); const oldInst = await installKv(); await page.click('#modal-actions button:text-is("Cancel")'); await wait(200);
  await openLevel(NEW, "four-piles"); const newDef = await installKv();
  for (const [w, h] of sizes) { await page.setViewportSize({ width: w, height: h }); await wait(300); await shot("12-install-window", w); }
  await openReportDetails();
  for (const [w, h] of sizes) { await page.setViewportSize({ width: w, height: h }); await wait(300); await shot("12-install-window-details", w); }
  await page.setViewportSize({ width: 1920, height: 1080 });
  const newAll = await reportPairs();
  const k2 = (p) => p[0] + " = " + p[1];
  check("Install window: every field of the old window is there (Game folder, Installed now in full, Game, Build of, Backup)", oldInst.every((p) => newAll.kv.some((q) => k2(q) === k2(p))), JSON.stringify(oldInst.filter((p) => !newAll.kv.some((q) => k2(q) === k2(p)))));
  check("  game folder path, backup folder and the full Installed now line are in Details; Game and Build of in view", !newDef.some((p) => /^(Game folder|Backup of originals)$/.test(p[0])) && newDef.some((p) => p[0] === "Installed now" && !/\d{4}-\d\d-\d\d/.test(p[1])) && newDef.some((p) => p[0] === "Game") && newDef.some((p) => /^Build of/.test(p[0])), JSON.stringify(newDef));
  // (the suite does not install, not even into the stand-in: the Install window is only opened and cancelled; the two
  // checks of installing and restoring are dropped, see ../dropped.txt)
  await page.click('#modal-actions button:text-is("Cancel")').catch(() => {}); await wait(200);
  blockBuild = true;
}

// ===================================================================== screenshots
if (on("shots")) {
  for (const [w, h] of sizes) {
    await page.setViewportSize({ width: w, height: h }); await wait(300);
    await openLevel(NEW, "seven-cranes");
    const heap = await E("let best = 0, k = -1; for (let i = 0; i < S.pour.length; i++) if (S.pour[i] > best) { best = S.pour[i]; k = i; } return [S.base.x0 + (k % 600) + 0.5, S.base.z0 + Math.floor(k / 600) + 0.5];");
    const hover = async () => { const s = await screenOf(heap[0], heap[1]); await page.mouse.move(s[0], s[1]); await wait(300); };
    for (const [n, id, prep] of [["01-status-select", "select", null], ["02-status-sculpt", "sculpt", null], ["03-status-road", "road", "a.app.view.selRoad = 0; a.app.view.selPoint = 1; document.dispatchEvent(new CustomEvent('panel-refresh'));"],
      ["04-status-pour", "pour", null], ["05-status-measure", "measure", null], ["06-status-crane-selected", "select", "a.select('crane:Machine_Crane (1)');"]]) {
      await tool(id); if (prep) await E(prep); await wait(300); await blur(); await hover();
      await shot(n, w);
    }
    await page.keyboard.press("Escape");
    await openLevel(NEW, "four-piles"); await tool("validate"); await shot("07-validation-notes-only", w);
    await openLevel(NEW, "err-level"); await tool("validate"); await shot("08-validation-with-error", w);
    await openLevel(NEW, "seven-cranes"); await tool("settings"); await shot("09-level-settings", w);
    await page.click("#options-body .dsec-head"); await wait(200);
    await page.evaluate(() => document.querySelector("#options-body .dsec").scrollIntoView()); await wait(200); await shot("09-level-settings-details-open", w);
    await page.click("#options-body .dsec-head"); await wait(100);
    await openLevel(OLD, "seven-cranes"); await tool("settings"); await shot("before-level-settings", w); cur = NEW;
    for (const [n, lv] of [["plain", "four-piles"], ["paint", "four-piles-paint"], ["fail", "four-piles-fail"]]) {
      const f = `${T}/build-${n}.json`; if (!fs.existsSync(f)) continue;
      const r = JSON.parse(fs.readFileSync(f)).resp; if (!r) continue;
      await openLevel(NEW, lv);
      page.evaluate((r) => window.__editor.commands.showReport(r), r).catch(() => {}); await wait(900);
      await closeReportDetails(); await shot(`10-report-${n}`, w);
      await openReportDetails(); await page.evaluate(() => document.querySelector("#modal-body .dsec").scrollIntoView()); await wait(200); await shot(`10-report-${n}-details-open`, w);
      await closeReportDetails();
      await page.click('#modal-actions button:text-is("Close")').catch(() => {}); await wait(200);
      if (n !== "paint") {
        await openLevel(OLD, lv); page.evaluate((r) => window.__editor.commands.showReport(r), r).catch(() => {}); await wait(900);
        await shot(`before-report-${n}`, w); await page.click('#modal-actions button:text-is("Close")').catch(() => {}); cur = NEW;
      }
    }
  }
  await page.setViewportSize({ width: 1920, height: 1080 });
}

// ===================================================================== console
const KNOWN = (e) => /status of 404/.test(e);
const newErr = errors[NEW].filter((e) => !KNOWN(e)), oldErr = errors[OLD].filter((e) => !KNOWN(e));
check("no new console or page errors (the known 404 for a level's empty physics grid aside; the build cut off on purpose aside)",
  newErr.filter((e) => !/ERR_FAILED|Failed to fetch/.test(e)).length === 0, JSON.stringify(newErr.slice(0, 5)) + " old: " + JSON.stringify(oldErr.slice(0, 3)));

const pass = results.filter((r) => r[0] === "PASS").length, fail = results.filter((r) => r[0] === "FAIL").length;
fs.writeFileSync(`${OUT}/results-${want.join("-") || "all"}.txt`, results.map((r) => r.join(" ")).join("\n") + `\n${pass} of ${pass + fail} checks passed\n`);
console.log(`${pass} of ${pass + fail} checks passed`);
await browser.close();
