// suite copy: the editor addresses, the browser and the run folder come from run.mjs (SUITE_*).
// Side column tabs checks (refresh task 9). Headless only, one browser.
// usage: node check.mjs OUTDIR [nocheck] [noshots]
// Needs the refreshed editor on 8791 and the pre-change editor (9822742) on 8792, each on its own COPY of the example
// levels (blank-map, seven-cranes). Never builds, installs or saves: POSTs to build, install and restore are aborted
// and writes to levels are answered without reaching the server.
import { require, chromium, CHROMIUM } from "../pw.mjs";
const fs = require("fs");
const OUT = process.argv[2]; fs.mkdirSync(OUT, { recursive: true });
const DO_CHECK = !process.argv.includes("nocheck"), DO_SHOTS = !process.argv.includes("noshots");
const NEW = process.env.SUITE_NEW, OLD = process.env.SUITE_OLD, CRANE = "crane:Machine_Crane (1)";
const browser = await chromium.connect(require("fs").readFileSync(process.env.SUITE_WS, "utf8").trim());
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
let errors = [];
page.on("pageerror", (e) => errors.push("pageerror " + e.message));
page.on("console", (m) => { if (m.type() === "error" && !/\/grid\/physics(\?|$)/.test(m.location()?.url || "")) errors.push("console " + m.text() + " " + (m.location()?.url || "")); });
await page.route(/\/api\/.*(build|install|restore)/, (r) => r.request().method() === "GET" ? r.continue() : r.abort());
await page.route(/\/api\/levels?\/.*/, (r) => r.request().method() === "GET" ? r.continue() : r.fulfill({ status: 200, contentType: "application/json", body: '{"ok":true}' }));

const results = [];
const check = (name, ok, extra = "") => { results.push([ok ? "PASS" : "FAIL", name, extra]); console.log(ok ? "PASS" : "FAIL", name, extra); };
const wait = (ms) => page.waitForTimeout(ms);
const settle = () => page.evaluate(async () => { const a = await import("/static/js/app.js"); await a.whenSettled(30000); });
async function openLevel(base, level, fresh = true) {
  if (fresh) { await page.goto(base + "/editor"); await page.evaluate((n) => { localStorage.setItem("scrapedit.level", n); sessionStorage.clear(); }, level); }
  await page.goto(base + "/editor");
  await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });
  await settle(); await wait(1200);
}
const tool = async (id) => { await page.evaluate(async (id) => { const a = await import("/static/js/app.js"); a.setTool(id); }, id); await wait(250); };
const sel = async (id) => { await page.evaluate(async (id) => { const a = await import("/static/js/app.js"); a.select(id); }, id); await wait(300); };
const S = (expr) => page.evaluate(async (expr) => { const s = await import("/static/js/state.js"); return new Function("S", "s", `return (${expr})`)(s.S, s); }, expr);
const redraw = async () => { await page.evaluate(() => document.dispatchEvent(new CustomEvent("panel-refresh"))); await wait(150); };
const offMap = async () => { await page.mouse.move(5, 300); await page.evaluate(() => document.activeElement?.blur()); };
const tabState = () => page.evaluate(() => {
  const t = [...document.querySelectorAll("#side-tabs [role=tab]")];
  return { names: t.map((b) => b.textContent), on: t.filter((b) => b.getAttribute("aria-selected") === "true").map((b) => b.dataset.tab).join(),
    shown: [...document.querySelectorAll("#side [role=tabpanel]")].filter((p) => !p.hidden && p.offsetHeight > 0).map((p) => p.id).join() };
});
const onTab = async () => (await tabState()).on;
const screenOf = (x, z) => page.evaluate(async ([x, z]) => { const a = await import("/static/js/app.js"); const r = document.getElementById("view").getBoundingClientRect(); const [sx, sy] = a.app.view.toScreen(x, z); return [r.left + sx, r.top + sy]; }, [x, z]);
const worldAt = (sx, sy) => page.evaluate(async ([sx, sy]) => { const a = await import("/static/js/app.js"); const r = document.getElementById("view").getBoundingClientRect(); return a.app.view.toWorld(sx - r.left, sy - r.top); }, [sx, sy]);
const mapPoint = async (fx, fy) => { const r = await page.evaluate(() => { const b = document.getElementById("view").getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; }); return [r[0] + r[2] * fx, r[1] + r[3] * fy]; };
const KNOWN = (e) => /status of 404/.test(e);   // known: a level with nothing painted answers 404 for its physics grid
const sizes = [[1920, 1080], [1366, 768]];

// ---- what the lists offered: unplaced rows per kind, placed rows per kind, the counts
// before: Select with nothing selected (unplaced, counts) and the palettes 1-5 (placed rows); now: the Objects tab
async function listsOld() {
  await tool("select"); await sel(null);
  const un = await page.evaluate(() => [...document.querySelectorAll("#options-body details.unplaced .it[data-id]")].map((r) => r.dataset.id).sort());
  await page.click('#options-body .dsec-head'); await wait(150);
  const kv = await page.evaluate(() => document.querySelector("#options-body .dsec-body .kv")?.textContent);
  const placed = [];
  for (const k of ["building", "puzzle", "relic", "crane", "safe"]) {
    await tool(`kind-${k}`);
    placed.push(...await page.evaluate(() => [...document.querySelectorAll("#options-body > .list .it")].map((r) => r.firstChild.textContent.replace(/^● /, "").replace(/\s+L2$/, "").trim())));
  }
  await tool("select");
  return { un, kv, placed: placed.sort() };
}
// since task 10 the list is objectlist.js: views UNPLACED / PLACED / ALL, kind filters, groups of .ol-row
const olView = async (v) => { await page.click(`#objects-body .ol-seg button[data-fkey="olv:${v}"]`); await wait(200);
  await page.evaluate(() => { for (const b of document.querySelectorAll("#objects-body .ol-gh[aria-expanded=false]")) b.click(); }); await wait(200);
  await page.evaluate(() => { for (const b of document.querySelectorAll("#objects-body .ol-gh[aria-expanded=false]")) b.click(); }); await wait(150); };
const rowName = (r) => r.querySelector(".ol-nm").textContent.trim();
async function listsNew() {
  await tool("select"); await sel(null); await page.click("#tab-objects"); await wait(200);
  if (await page.evaluate(() => !document.querySelector('#objects-body .ol-k.all.on'))) { await page.click('#objects-body .ol-k.all'); await wait(150); }
  await olView("unplaced");
  const un = await page.evaluate(() => [...document.querySelectorAll("#objects-body .ol-row[data-id]")].map((r) => r.dataset.id).sort());
  await olView("placed");
  const placed = await page.evaluate(() => [...document.querySelectorAll("#objects-body .ol-row[data-id]")].map((r) => r.querySelector(".ol-nm").textContent.trim()).sort());
  const det = await page.evaluate(() => document.querySelector("#objects-body .dsec").classList.contains("open"));
  if (!det) { await page.click('#objects-body .dsec-head'); await wait(150); }
  const kv = await page.evaluate(() => document.querySelector("#objects-body .dsec-body .kv")?.textContent);
  await olView("all");
  const icons = await page.evaluate(() => [...document.querySelectorAll("#objects-body .ol-row")].every((r) => r.querySelector("svg.kicon")));
  const iconMatch = await page.evaluate(() => {     // each row's glyph is the palette's glyph of that kind, in the palette dot's colour
    const pal = {}; for (const b of document.querySelectorAll("#toolbar .tool[data-tool^=kind-]")) pal[b.dataset.tool.slice(5)] = { g: b.querySelector("svg").innerHTML, c: getComputedStyle(b.querySelector(".dot")).backgroundColor };
    return [...document.querySelectorAll("#objects-body .ol-grp[data-kind]")].every((d) => [...d.querySelectorAll(".ol-row svg.kicon")].every((s) => s.innerHTML === pal[d.dataset.kind].g && getComputedStyle(s).color === pal[d.dataset.kind].c));
  });
  return { un, kv, placed, icons, iconMatch };
}
const segN = (v) => page.evaluate((v) => document.querySelector(`#objects-body .ol-seg button[data-fkey="olv:${v}"] b`)?.textContent ?? null, v);
// counted over every kind (the view's counts follow the kind filter since task 10)
const allKinds = async () => { if (await page.evaluate(() => !!document.querySelector("#objects-body .ol-k.all") && !document.querySelector("#objects-body .ol-k.all.on"))) { await page.click("#objects-body .ol-k.all"); await wait(150); } };
const unCount = async () => { await allKinds(); return segN("unplaced"); }, plCount = async () => { await allKinds(); return segN("placed"); };
// the list showing one kind: its unplaced rows (or, placed = true, its placed rows), the group open
const openKind = async (kind, placed = false) => {
  await page.click(`#objects-body .ol-seg button[data-fkey="olv:${placed ? "placed" : "unplaced"}"]`); await wait(150);
  await page.evaluate((k) => { const on = [...document.querySelectorAll("#objects-body .ol-k.on[data-kind]")].map((b) => b.dataset.kind);
    for (const b of document.querySelectorAll("#objects-body .ol-k.on[data-kind]")) if (b.dataset.kind !== k) b.click(); }, kind); await wait(150);
  if (await page.evaluate((k) => !document.querySelector(`#objects-body .ol-k.on[data-kind=${k}]`), kind)) { await page.click(`#objects-body .ol-k[data-kind=${kind}]`); await wait(150); }
  await page.evaluate((k) => { const b = document.querySelector(`#objects-body .ol-grp[data-kind=${k}] .ol-gh[aria-expanded=false]`); if (b) b.click(); }, kind); await wait(150);
};
const unRow = (k) => `#objects-body .ol-grp[data-kind=${k}] .ol-row.away[data-id]`;
// an HTML5 drag of a list row onto the map, with the browser's own drag and drop; mid: called while the drag is held
async function dragRow(selector, fx, fy, mid) {
  const box = await page.locator(selector).boundingBox();
  const [tx, ty] = await mapPoint(fx, fy);
  await page.mouse.move(box.x + 30, box.y + box.height / 2); await page.mouse.down();
  await page.mouse.move(box.x + 60, box.y + box.height / 2, { steps: 3 });
  await page.mouse.move(tx, ty, { steps: 12 }); await wait(150);
  const m = mid ? await mid() : null;
  await page.mouse.up(); await wait(500);
  return { m, to: await worldAt(tx, ty) };
}

if (DO_CHECK) {
  // ---- every row and figure of the old lists is in OBJECTS
  for (const lv of ["blank-map", "seven-cranes"]) {
    await openLevel(OLD, lv); const o = await listsOld();
    errors = [];
    await openLevel(NEW, lv); const n = await listsNew();
    check(`${lv}: every unplaced row of the old Select panel is in OBJECTS`, JSON.stringify(o.un) === JSON.stringify(n.un), `${o.un.length} before, ${n.un.length} now`);
    check(`${lv}: every placed row of the old palettes 1-5 is in OBJECTS`, JSON.stringify(o.placed) === JSON.stringify(n.placed), `${o.placed.length} before, ${n.placed.length} now`);
    check(`${lv}: the counts per kind and the base line are the same`, !!o.kv && o.kv === n.kv, n.kv);
    check(`${lv}: each row carries the palette's glyph in the palette's colour`, n.icons && n.iconMatch);
  }

  // ---- placing from OBJECTS on the blank map (the level is not saved: writes are answered by the script)
  await openLevel(NEW, "blank-map"); await tool("select"); await page.keyboard.press("o"); await wait(200);
  const u0 = await unCount(), p0 = await plCount();
  await openKind("puzzle");
  const pz = await page.evaluate(() => document.querySelector("#objects-body .ol-grp[data-kind=puzzle] .ol-row.away[data-id]").dataset.id);
  const d1 = await dragRow(`#objects-body .ol-row[data-id="${pz}"]`, 0.4, 0.4, async () => ({ tab: await onTab(), shown: (await tabState()).shown }));
  const at = await S(`s.isUnplaced(${JSON.stringify(pz)}) ? null : s.place(${JSON.stringify(pz)})`);
  check("drag an unplaced row onto the map: placed at the drop point", !!at && Math.hypot(at.x - d1.to[0], at.z - d1.to[1]) < 2, at ? `${at.x.toFixed(1)},${at.z.toFixed(1)} vs ${d1.to[0].toFixed(1)},${d1.to[1].toFixed(1)}` : "not placed");
  check("the tab stays on OBJECTS during the drag and after the drop", d1.m.tab === "objects" && d1.m.shown === "objects-body" && (await onTab()) === "objects", JSON.stringify(d1.m));
  const u1 = await unCount(), p1 = await plCount();
  check("the counts update after the drop", +u1 === +u0 - 1 && +p1 === +p0 + 1, `unplaced ${u0}->${u1}, placed ${p0}->${p1}`);
  // click, then click the map
  await openKind("relic");
  const rl = await page.evaluate(() => document.querySelector("#objects-body .ol-grp[data-kind=relic] .ol-row.away[data-id]").dataset.id);
  await page.click(`#objects-body .ol-row[data-id="${rl}"]`); await wait(200);
  const armed = await page.evaluate(async () => (await import("/static/js/tools/select.js")).adding.place);
  const placingBox = await page.evaluate(() => !!document.querySelector("#objects-body .placing"));
  const [cx, cy] = await mapPoint(0.6, 0.45); const cw = await worldAt(cx, cy);
  await page.mouse.click(cx, cy); await wait(400);
  const at2 = await S(`s.isUnplaced(${JSON.stringify(rl)}) ? null : s.place(${JSON.stringify(rl)})`);
  check("click a row, then the map: placed there; the tab stays on OBJECTS", armed === rl && placingBox && !!at2 && Math.hypot(at2.x - cw[0], at2.z - cw[1]) < 2 && (await onTab()) === "objects", `armed ${armed}, box ${placingBox}, tab ${await onTab()}`);
  // Place where it was
  await openKind("safe");
  const sf = await page.evaluate(() => document.querySelector("#objects-body .ol-grp[data-kind=safe] .ol-row.away[data-id]").dataset.id);
  const was = await S(`({ x: s.place(${JSON.stringify(sf)}).x, z: s.place(${JSON.stringify(sf)}).z })`);
  await page.click(`#objects-body .ol-row[data-id="${sf}"]`); await wait(200);
  await page.click('#objects-body .placing button:has-text("Place where it was")'); await wait(400);
  const at3 = await S(`s.isUnplaced(${JSON.stringify(sf)}) ? null : s.place(${JSON.stringify(sf)})`);
  check("\"Place where it was\" from OBJECTS: placed at its stored spot, tab stays", !!at3 && at3.x === was.x && at3.z === was.z && (await onTab()) === "objects", at3 ? `${at3.x},${at3.z}` : "not placed");
  // click-then-click with another tool in hand: the select tool is taken first, the tab stays
  await tool("sculpt"); await page.click("#tab-objects"); await wait(150); await openKind("relic");
  const rl2 = await page.evaluate(() => document.querySelector("#objects-body .ol-grp[data-kind=relic] .ol-row.away[data-id]").dataset.id);
  await page.click(`#objects-body .ol-row[data-id="${rl2}"]`); await wait(200);
  const tl = await S("S.tool");
  const [qx, qy] = await mapPoint(0.3, 0.6); await page.mouse.click(qx, qy); await wait(400);
  check("with the Sculpt brush in hand, a row click takes the select tool and the next map click places (tab stays)", tl === "select" && !(await S(`s.isUnplaced(${JSON.stringify(rl2)})`)) && (await onTab()) === "objects", `tool ${tl}`);
  // clicking a placed row selects it and shows its panel in the first tab
  await sel(null); await page.click("#tab-objects"); await openKind("puzzle", true);
  await page.click(`#objects-body .ol-row[data-id="${pz}"]`); await wait(400);
  const ts = await tabState();
  check("clicking a placed row selects it on the map and shows the first tab, named after its kind", (await S("S.selection")) === pz && ts.on === "tool" && /Puzzle terminal/i.test(ts.names[0]) && await page.evaluate(() => !!document.querySelector("#options-body .ohead")), JSON.stringify(ts));
  // put it away again from its panel
  await page.click('#options-body button:has-text("Put away")'); await wait(400);
  await page.click("#tab-objects"); await wait(200);
  const u4 = await unCount(); await openKind("puzzle");
  check("Put away from its panel: it is back in OBJECTS' unplaced list and the counts follow", (await S(`s.isUnplaced(${JSON.stringify(pz)})`)) && +u4 === +u1 - 3 + 1 && await page.evaluate((id) => !!document.querySelector(`#objects-body .ol-row.away[data-id="${id}"]`), pz), `unplaced ${u4}`);

  // ---- point 4
  await openLevel(NEW, "seven-cranes"); await tool("select"); await sel(null);
  await page.click("#tab-objects"); await wait(150);
  await olView("all");
  await page.click("#objects-body .dsec-head"); await wait(100);
  await page.evaluate(() => { document.getElementById("objects-body").scrollTop = 400; });
  const sc0 = await page.evaluate(() => document.getElementById("objects-body").scrollTop);
  await redraw(); await page.evaluate(async () => (await import("/static/js/app.js")).app.throttledPanel()); await wait(400);
  await page.evaluate(async () => { const a = await import("/static/js/app.js"); a.runAnalysis(); }); await settle(); await wait(500);
  const r4 = await page.evaluate(() => ({ tab: document.querySelector("#side-tabs [aria-selected=true]").dataset.tab, scroll: document.getElementById("objects-body").scrollTop,
    det: document.querySelector("#objects-body .dsec").classList.contains("open"), grp: document.querySelector("#objects-body .ol-grp[data-kind=building] .ol-gh").getAttribute("aria-expanded") === "true" }));
  check("redraws (panel-refresh, the timer, an analysis) keep the tab, its scroll, the open DETAILS and the open group", r4.tab === "objects" && sc0 > 0 && Math.abs(r4.scroll - sc0) < 2 && r4.det && r4.grp, JSON.stringify(r4) + ` scroll before ${sc0}`);
  // the first tab's scroll survives a visit to OBJECTS
  await tool("settings"); await page.evaluate(() => { document.getElementById("options-body").scrollTop = 120; });
  const fs0 = await page.evaluate(() => document.getElementById("options-body").scrollTop);
  await page.click("#tab-objects"); await wait(150); await page.click("#tab-tool"); await wait(150);
  const fs1 = await page.evaluate(() => document.getElementById("options-body").scrollTop);
  const os1 = await page.evaluate(() => document.getElementById("objects-body").scrollTop);
  check("each tab keeps its own scroll position across a switch", fs0 > 0 && Math.abs(fs1 - fs0) < 2, `first tab ${fs0} -> ${fs1}`);
  await tool("select"); await page.click("#tab-objects"); await wait(150);
  const os2 = await page.evaluate(() => document.getElementById("objects-body").scrollTop);
  check("OBJECTS' scroll survives a visit to the first tab", os2 > 0 && Math.abs(os2 - r4.scroll) < 2, `${r4.scroll} -> ${os2} (${os1})`);
  await page.keyboard.press("Escape"); await wait(150);
  const afterEsc = await onTab();
  await openLevel(NEW, "seven-cranes", false);
  check("which tab shows is remembered (Esc with nothing selected, and a reload in the same session)", afterEsc === "objects" && (await onTab()) === "objects", `${afterEsc}, after reload ${await onTab()}`);
  // selecting on the map shows the first tab
  const cp = await S(`s.place(${JSON.stringify(CRANE)})`);
  await page.evaluate(async ([x, z]) => { const s = await import("/static/js/state.js"), a = await import("/static/js/app.js"); s.S.view.cx = x; s.S.view.cz = z; a.app.view.request(); }, [cp.x, cp.z]); await wait(400);
  const [kx, ky] = await screenOf(cp.x, cp.z); await page.mouse.click(kx, ky); await wait(400);
  const ms = await tabState();
  check("clicking an object on the map shows the first tab with its panel", (await S("S.selection")) === CRANE && ms.on === "tool" && ms.names[0] === "Crane", JSON.stringify(ms));
  await page.keyboard.press("Escape"); await wait(100);
  // tool keys show the first tab; keys 1 to 5 as before (their palette, its list and its Unplaced section)
  const keyRes = [];
  for (const [k, id] of [["b", "sculpt"], ["v", "select"], ["1", "kind-building"], ["2", "kind-puzzle"], ["3", "kind-relic"], ["4", "kind-crane"], ["5", "kind-safe"], ["h", "physics"], ["m", "measure"]]) {
    await page.click("#tab-objects"); await page.evaluate(() => document.activeElement.blur()); await wait(100);
    await page.keyboard.press(k); await wait(250);
    keyRes.push([k, await S("S.tool") === id, await onTab()]);
  }
  check("every tool key (B V 1-5 H M tried) takes its tool; B V H M show the first tab, 1-5 the list filtered to the kind (since task 10)", keyRes.every((r) => r[1] && r[2] === (/^[1-5]$/.test(r[0]) ? "objects" : "tool")), JSON.stringify(keyRes));
  // (dropped: "keys 1 and 4 show their palette as before"; since task 10 the palettes open the list, see ../dropped.txt)
  await page.keyboard.press("v"); await wait(200);
  // key O
  await page.evaluate(() => document.activeElement.blur()); await page.keyboard.press("o"); await wait(200);
  const oOk = await onTab();
  const typedO = await page.evaluate(() => { const i = document.createElement("input"); i.id = "tmpinp"; document.body.append(i); i.focus(); return true; });
  await page.click("#tab-tool"); await page.focus("#tmpinp"); await page.keyboard.press("o"); await wait(150);
  const oTyped = await onTab(); await page.evaluate(() => document.getElementById("tmpinp").remove());
  check("key O shows OBJECTS; typed into a text field it does not", oOk === "objects" && typedO && oTyped === "tool", `${oOk}, typed: ${oTyped}`);

  // ---- point 5: keyboard and screen readers
  const aria = await page.evaluate(() => {
    const tl = document.querySelector("[role=tablist]"), tabs = [...tl.querySelectorAll("[role=tab]")];
    return tabs.length === 2 && tabs.every((t) => { const p = document.getElementById(t.getAttribute("aria-controls")); return p && p.getAttribute("role") === "tabpanel" && p.getAttribute("aria-labelledby") === t.id && t.hasAttribute("aria-selected"); })
      && tabs.filter((t) => t.getAttribute("aria-selected") === "true").length === 1 && tabs.filter((t) => t.tabIndex === 0).length === 1;
  });
  check("role tablist / tab / tabpanel, aria-controls and aria-labelledby paired, one tab aria-selected and in the Tab order", aria);
  await page.click("#tab-tool"); await page.focus("#tab-tool");
  await page.keyboard.press("ArrowRight"); await wait(150);
  const k1 = await page.evaluate(() => [document.activeElement.id, document.querySelector("#side-tabs [aria-selected=true]").id]);
  await page.keyboard.press("ArrowRight"); await wait(150);
  const k2 = await page.evaluate(() => [document.activeElement.id, document.querySelector("#side-tabs [aria-selected=true]").id]);
  await page.keyboard.press("ArrowLeft"); await wait(150);
  const k3 = await page.evaluate(() => [document.activeElement.id, document.querySelector("#side-tabs [aria-selected=true]").id]);
  check("Left and Right move between the tabs (wrapping) and show the one reached", k1.join() === "tab-objects,tab-objects" && k2.join() === "tab-tool,tab-tool" && k3.join() === "tab-objects,tab-objects", JSON.stringify([k1, k2, k3]));
  // arrows on a tab do not nudge a selected object
  await sel(CRANE); await page.focus("#tab-tool"); const c0 = await S(`s.place(${JSON.stringify(CRANE)}).x`);
  await page.keyboard.press("ArrowRight"); await page.keyboard.press("ArrowLeft"); await wait(200);
  check("arrows on a tab do not move the selected object", c0 === await S(`s.place(${JSON.stringify(CRANE)}).x`));
  await sel(null); await page.click("#tab-objects"); await page.focus("#tab-objects");
  await page.keyboard.press("Tab"); const t1 = await page.evaluate(() => { const a = document.activeElement; return document.getElementById("objects-body").contains(a) && a.id !== "objects-body" ? "in panel: " + a.tagName : a.id || a.className; });
  await page.focus("#tab-tool"); await page.keyboard.press("Enter"); await sel(CRANE); await page.focus("#tab-tool");
  await page.keyboard.press("Tab"); const t2 = await page.evaluate(() => { const a = document.activeElement; return document.getElementById("options-body").contains(a) ? "in panel: " + (a.className || a.tagName) : a.id || a.className; });
  await sel(null);
  check("Tab goes from the tab to the first control of its panel (OBJECTS; a crane's panel)", /in panel/.test(t1) && /in panel: objx/.test(t2), `${t1}; ${t2}`);
  await page.focus("#tab-objects");
  const ring = await page.evaluate(() => { const s = document.querySelector("#tab-objects .stab-t"), cs = getComputedStyle(s); return [cs.outlineStyle, cs.outlineWidth, cs.outlineColor]; });
  await page.keyboard.press("ArrowLeft"); await page.keyboard.press("ArrowRight");
  const ring2 = await page.evaluate(() => { const s = document.querySelector("#tab-objects .stab-t"), cs = getComputedStyle(s); return [cs.outlineStyle, cs.outlineWidth, cs.outlineColor]; });
  check("a visible focus ring on the focused tab (keyboard focus)", ring2[0] === "solid" && parseFloat(ring2[1]) >= 2, JSON.stringify(ring2));
  if (DO_SHOTS) { await page.screenshot({ path: `${OUT}/10-tab-focus-ring-1920.png`, clip: { x: 1580, y: 40, width: 340, height: 60 } }); }

  // ---- the owner's addition: one DETAILS open state for every selected object, kept apart from the tool panels'
  await openLevel(NEW, "seven-cranes"); await tool("select");
  const firstOf = (k) => S(`S.base.meta.objects.find((o) => o.kind === "${k}" && !s.isUnplaced(o.id)).id`);
  const ids = { building: await firstOf("building"), safe: await firstOf("safe"), puzzle: await firstOf("puzzle"), relic: await firstOf("relic"), base: await S("s.BASE_ID") };
  const detOpen = () => page.evaluate(() => { const h = document.querySelector("#options-body .dsec-head"); return h ? h.getAttribute("aria-expanded") === "true" : null; });
  await sel(CRANE); if (!(await detOpen())) await page.click("#options-body .dsec-head"); await wait(150);
  const seen = [];
  for (const k of ["building", "safe", "puzzle", "relic", "base"]) { await sel(ids[k]); seen.push([k, await detOpen()]); }
  check("DETAILS opened on a crane stays open on a building, a safe, a puzzle, a relic and the base", seen.every((x) => x[1] === true), JSON.stringify(seen));
  await sel(ids.relic); await page.click("#options-body .dsec-head"); await wait(150);
  await sel(CRANE); const cl = await detOpen();
  await sel("crane:Machine_Crane (2)"); const cl2 = await detOpen();
  check("closed on the relic: closed on a crane (shipped and another)", cl === false && cl2 === false, `${cl}, ${cl2}`);
  await page.click("#options-body .dsec-head"); await wait(100);
  await sel(null); await sel(ids.building); const a1 = await detOpen();
  await tool("sculpt"); const sculptOpen = await detOpen(); await tool("select"); await sel(ids.safe); const a2 = await detOpen();
  await page.click("#tab-objects"); await wait(100); await page.click("#tab-tool"); await wait(100); const a3 = await detOpen();
  check("open state kept through deselect and select, a tool switch and a tab switch; Sculpt's own DETAILS stays closed", a1 && a2 && a3 && sculptOpen === false, JSON.stringify([a1, sculptOpen, a2, a3]));
  await page.setViewportSize({ width: 1366, height: 768 }); await sel(CRANE); await wait(200);
  const jumps = [];
  for (const id of ["crane:Machine_Crane (2)", ids.building, CRANE]) {
    const before = await page.evaluate(() => { const b = document.getElementById("options-body"); b.scrollTop = 150; return b.scrollTop; });
    await sel(id);
    jumps.push(await page.evaluate((bf) => { const b = document.getElementById("options-body"); return [bf, b.scrollTop, b.scrollHeight - b.clientHeight]; }, before));
  }
  check("with DETAILS open the scroll position does not jump when the selection changes (kept, or at the end of a shorter panel)", jumps.every(([bf, now, max]) => Math.abs(now - Math.min(bf, max)) < 2), JSON.stringify(jumps));
  await page.click("#options-body .dsec-head"); await page.setViewportSize({ width: 1920, height: 1080 }); await wait(200);

  // ---- point 6: the crane's default view at 1366, and with a failing pad check
  await openLevel(NEW, "seven-cranes"); await page.setViewportSize({ width: 1366, height: 768 }); await tool("select"); await sel(CRANE); await wait(300);
  const room = () => page.evaluate(() => { const b = document.getElementById("options-body"); const last = [...b.children].pop(); return { client: b.clientHeight, scroll: b.scrollHeight, left: b.getBoundingClientRect().bottom - last.getBoundingClientRect().bottom, strip: document.getElementById("options-title").offsetHeight }; });
  const r1 = await room();
  check("crane at 1366, default view: fits without scrolling", r1.scroll <= r1.client, `strip ${r1.strip} px; panel ${r1.client} px, content ${r1.scroll} px, ${Math.round(r1.left)} px left under it`);
  const spot = await page.evaluate(async (id) => {      // as tasks 6 and 8: a pad more than 9 m higher than the crane
    const c = await import("/static/js/cranes.js"), o = await import("/static/js/objects.js"), s = await import("/static/js/state.js");
    const { x0, z0 } = s.S.base, H = s.S.H, N = 600, base = s.baseAt();
    const p0 = { ...s.place(id) }, pad0 = { ...c.padOf(id) }, cands = [];
    for (let j = 40; j < N - 40; j += 5) for (let i = 40; i < N - 40; i += 5) {
      const x = x0 + i + 0.5, z = z0 + j + 0.5;
      if (Math.hypot(x - base.x, z - base.z) < base.radius + 10) continue;
      for (let a = 0; a < 360; a += 30) for (const r of [20, 26, 32]) {
        const ii = Math.floor(i + r * Math.cos(a * Math.PI / 180)), jj = Math.floor(j + r * Math.sin(a * Math.PI / 180));
        const d = H[jj * N + ii] - H[j * N + i];
        if (d > 9.5 && d < 13) cands.push([x, z, x0 + ii + 0.5, z0 + jj + 0.5]);
      }
    }
    let best = null;
    for (let n = 0; n < cands.length; n += Math.max(1, Math.floor(cands.length / 3000))) {
      const [x, z, px, pz] = cands[n];
      o.setPosition(id, x, z); o.setPad(id, px, pz);
      const r = c.craneReport(id);
      if (!(r.dy > 9)) continue;
      const others = (r.count ? 1 : 0) + (r.padBuilding ? 1 : 0) + (r.padSlope > c.PAD_MAX_SLOPE ? 1 : 0) + (r.padReach === false ? 1 : 0) + (r.dist > 44 || r.dist < c.REACH_MIN ? 1 : 0);
      if (!best || others < best.others) best = { x, z, px, pz, dy: r.dy, others };
      if (best.others === 0) break;
    }
    o.setPosition(id, p0.x, p0.z); o.setPad(id, pad0.x, pad0.z);
    if (best) { const b = o.snapshot(id); o.setPosition(id, best.x, best.z); o.setPad(id, best.px, best.pz); o.commitPlacement(id, b, "test: crane below a hill"); }
    return best;
  }, CRANE);
  await settle(); await redraw(); await wait(300);
  const r2 = await room();
  const failing = await page.evaluate(() => document.querySelector("#options-body .dsec-status")?.textContent);
  console.log("INFO crane at 1366 with a failing pad check (known too tall, not solved here):", `${failing}; panel ${r2.client} px, content ${r2.scroll} px, ${Math.round(r2.left)} px left`);
  results.push(["INFO", "failing pad check at 1366", `${failing}; panel ${r2.client} px, content ${r2.scroll} px, ${Math.round(r2.left)} px left; other checks at that spot ${spot && spot.others}`]);
  await page.setViewportSize({ width: 1920, height: 1080 }); await wait(300);

  check("no new console or page errors (the known 404 for a level's empty physics grid aside)", errors.filter((e) => !KNOWN(e)).length === 0, errors.filter((e) => !KNOWN(e)).slice(0, 4).join(" | "));
}

if (DO_SHOTS) {
  for (const [w, h] of sizes) {
    await page.setViewportSize({ width: w, height: h });
    await openLevel(NEW, "seven-cranes"); await tool("select"); await sel(null); await offMap();
    await page.screenshot({ path: `${OUT}/01-select-first-tab-nothing-selected-${w}.png` });
    await page.click("#tab-objects"); await openKind("building", true); await openKind("crane", true); await offMap(); await wait(200);
    await page.screenshot({ path: `${OUT}/03-objects-seven-cranes-${w}.png` });
    await sel(CRANE); await offMap(); await page.screenshot({ path: `${OUT}/05-crane-selected-${w}.png` });
    await page.keyboard.press("Escape"); await tool("sculpt"); await offMap(); await page.screenshot({ path: `${OUT}/06-brush-tool-${w}.png` });
    await tool("select"); await page.click("#tab-objects"); await offMap(); await wait(200);
    await page.screenshot({ path: `${OUT}/09-after-whole-screen-${w}.png` });
    await openLevel(NEW, "blank-map"); await tool("select"); await page.click("#tab-objects"); await openKind("building"); await openKind("puzzle"); await offMap(); await wait(200);
    await page.screenshot({ path: `${OUT}/02-objects-blank-map-${w}.png` });
    await dragRow('#objects-body .ol-grp[data-kind=puzzle] .ol-row.away[data-id] >> nth=0', 0.45, 0.4, () => page.screenshot({ path: `${OUT}/04-drag-in-progress-${w}.png` }));
    await openLevel(OLD, "seven-cranes"); await tool("select"); await sel(null); await offMap();
    await page.screenshot({ path: `${OUT}/09-before-whole-screen-${w}.png` });
  }
  const cmp = await browser.newPage();
  for (const [w, h] of sizes) {
    const a = fs.readFileSync(`${OUT}/09-before-whole-screen-${w}.png`).toString("base64"), b = fs.readFileSync(`${OUT}/09-after-whole-screen-${w}.png`).toString("base64");
    await cmp.setViewportSize({ width: 2 * w + 20, height: h + 40 });
    await cmp.setContent(`<body style="margin:0;background:#000;color:#fff;font:16px monospace;display:flex;gap:20px"><div><div style="height:40px;line-height:40px">before (9822742, Select with nothing selected)</div><img src="data:image/png;base64,${a}"></div><div><div style="height:40px;line-height:40px">after (task 9, OBJECTS tab)</div><img src="data:image/png;base64,${b}"></div></body>`);
    await cmp.waitForTimeout(300);
    await cmp.screenshot({ path: `${OUT}/side-by-side-${w}.png` });
    fs.unlinkSync(`${OUT}/09-before-whole-screen-${w}.png`); fs.unlinkSync(`${OUT}/09-after-whole-screen-${w}.png`);
  }
}
await browser.close();
const real = results.filter((r) => r[0] !== "INFO"), fails = real.filter((r) => r[0] === "FAIL").length;
if (DO_CHECK) { console.log(`${real.length - fails} of ${real.length} checks passed`); fs.writeFileSync(`${OUT}/results.txt`, results.map((r) => r.join(" ")).join("\n") + `\n${real.length - fails} of ${real.length} checks passed\n`); }
process.exit(fails ? 1 : 0);
