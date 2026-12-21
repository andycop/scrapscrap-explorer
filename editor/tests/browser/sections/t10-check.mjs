// Checks of refresh tasks 10, 11, 12 and the compact problem rows (item 0). Headless only, one browser for the whole
// run (browser.mjs; this script connects to it). The refreshed editor on 8792 with its own copy of the example
// levels (blank-map, seven-cranes, and blank-a / blank-b, two copies of blank-map for the save comparison). Never
// builds or installs; writes reach the server only for blank-a and blank-b.
// usage: node check.mjs OUTDIR [noshots]
import { start, fs, RAISE_PAD } from "../lib.mjs";
const OUT = process.argv[2] || "out/browser-tests/t10";
const SHOTS = !process.argv.includes("noshots");
const h = await start(OUT, { width: 1920, height: 1080, allowSave: true });
const { page, check, wait, E, settle } = h;
// writes only for the two comparison copies
await page.unroute(/\/api\/levels?\/.*/).catch(() => {});
await page.route(/\/api\/levels?\/.*/, (r) => (r.request().method() === "GET" || /blank-[ab]\b/.test(r.request().url())) ? r.continue() : r.fulfill({ status: 200, contentType: "application/json", body: '{"ok":true}' }));

const SIZES = [[1920, 1080], [1366, 768]];
async function shots(name, prep) {
  if (!SHOTS) return;
  for (const [w, hh] of SIZES) { await h.size(w, hh); if (prep) await prep(w); await wait(250); await h.shot(`${name}-${w}`); }
  await h.size(1920, 1080);
}
const pushes = () => page.evaluate(() => { const hi = window.__editor.history; if (hi.__n === undefined) { hi.__n = 0; const p = hi.push.bind(hi); hi.push = (c) => { hi.__n++; return p(c); }; } return hi.__n; });
const undo = async () => { await page.keyboard.press("Control+z"); await wait(400); await settle(); };
const listRows = () => page.evaluate(() => [...document.querySelectorAll("#objects-body .ol-row[data-id]")].map((r) => r.dataset.id));
const seg = () => page.evaluate(() => Object.fromEntries([...document.querySelectorAll("#objects-body .ol-seg button")].map((b) => [b.textContent.split(" ")[0].toLowerCase(), { n: +b.querySelector("b").textContent, on: b.classList.contains("on") }])));
const kindsOn = () => page.evaluate(() => [...document.querySelectorAll("#objects-body .ol-k.on")].map((b) => b.dataset.kind || "all"));
const groups = () => page.evaluate(() => [...document.querySelectorAll("#objects-body .ol-grp")].map((g) => g.dataset.kind));
const tabOn = () => page.evaluate(() => document.querySelector("#side-tabs .stab.on").dataset.tab);
const picker = () => page.evaluate(() => { const p = document.querySelector(".picker"); return p && { kind: p.dataset.kind, text: p.innerText, away: [...p.querySelectorAll('.pk-row[data-pk^="o:"]')].map((r) => r.dataset.id), placed: [...p.querySelectorAll('.pk-row[data-pk^="m:"]')].map((r) => r.dataset.id), msg: p.querySelector(".pk-msg:not([hidden])")?.textContent || null, focus: document.activeElement?.dataset?.pk || null, box: p.getBoundingClientRect().toJSON(), map: document.getElementById("viewport").getBoundingClientRect().toJSON() }; });
const openAll = async () => page.evaluate(() => { for (const b of document.querySelectorAll('#objects-body .ol-gh[aria-expanded="false"]')) b.click(); });
async function mapXY(fx, fy) { const c = await page.locator("#view").boundingBox(); return [c.x + c.width * fx, c.y + c.height * fy]; }
const worldAt = (sx, sy) => page.evaluate(async ([sx, sy]) => { const a = await import("/static/js/app.js"); const r = document.getElementById("view").getBoundingClientRect(); return a.app.view.toWorld(sx - r.left, sy - r.top); }, [sx, sy]);
async function dragTo(sel, fx, fy) {
  await page.locator(sel).first().scrollIntoViewIfNeeded(); await wait(100);
  const box = await page.locator(sel).first().boundingBox(), [tx, ty] = await mapXY(fx, fy);
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2); await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 20, box.y + 4, { steps: 3 });
  await page.mouse.move(tx, ty, { steps: 12 }); await wait(100);
  await page.mouse.up(); await wait(500);
  return worldAt(tx, ty);
}
const dropAt = (kind, x, z) => page.evaluate(async ([k, x, z]) => { const p = await import("/static/js/picker.js"); p.dropKind(k, x, z, null); }, [kind, x, z]);
const placeOf = (id) => E("return S.level.objects[arg] && S.base.objById.has(arg) ? JSON.parse(JSON.stringify(s.place(arg))) : null", id);
const padOfId = (id) => E("return { ...c.padOf(arg) }", id);
// the scrap grid, each cell to 0.01 piece (a cell's float32 count can come back a rounding step off after a move and
// its undo, as it does after a drag move and its undo; the sum is kept)
const pourHash = () => E("let h = 0; for (let k = 0; k < S.pour.length; k++) { const v = Math.round(S.pour[k] * 100); if (v) h = (h * 31 + k * 7 + v) % 1000000007; } return h;");
const near = (a, b, t = 0.05) => Math.abs(a - b) < t;

// ======================================================================= item 0: compact problem rows
await h.size(1366, 768);
await h.open("seven-cranes");
const C1 = "crane:Machine_Crane (1)";
const spot = await E(RAISE_PAD, C1);
await settle(); await E("a.setTool('select'); a.select(null); a.select(arg);", C1); await wait(1200); await h.offMap();
const m0 = await page.evaluate(() => { const b = document.getElementById("options-body"); return { panel: b.clientHeight, content: b.scrollHeight, rows: [...b.querySelectorAll(".issue-c")].map((r) => ({ line: r.querySelector(".iwhat").textContent, open: r.classList.contains("open"), full: r.querySelector(".iline").title })), dsec: b.querySelector(".dsec-status")?.textContent } ; });
check("item 0: a crane with a failing pad check fits 1366 x 768 without scrolling, DETAILS closed", spot && m0.content <= m0.panel, `panel ${m0.panel}, content ${m0.content}, rows ${m0.rows.length}`);
check("item 0: each problem is one closed line, the object's name left out", m0.rows.length >= 1 && m0.rows.every((r) => !r.open && !r.line.startsWith("Crane (1)")), JSON.stringify(m0.rows.map((r) => r.line)));
check("item 0: the failing check stays in view with DETAILS closed (row and the heading's count)", /fail/.test(m0.dsec || "") && m0.rows.some((r) => /higher than the crane/.test(r.line)), m0.dsec);
const fullWhat = await E("return S.derived.issues.filter((x) => x.id === arg && x.level !== 'info').map((x) => [x.what, x.why, x.todo])", C1);
if (SHOTS) await h.shot("14-problem-rows-closed-1366");
await page.click("#options-body .issue-c .iline"); await wait(300);
const opened = await page.evaluate(() => { const r = document.querySelector("#options-body .issue-c.open .issue"); return r && { what: r.querySelector(".what").textContent, why: r.querySelector(".why")?.textContent, todo: r.querySelector(".todo")?.textContent, fix: r.querySelector(":scope > button")?.textContent }; });
check("item 0: one click opens the editor's full wording unchanged, with its fix button", opened && fullWhat.some(([w, y, t]) => w === opened.what && y === opened.why && t === opened.todo) && /plan pad/i.test(opened.fix || ""), JSON.stringify(opened));
await h.redraw(); await E("a.runAnalysis && a.runAnalysis()"); await wait(500);
check("item 0: an open row stays open through redraws", await page.evaluate(() => !!document.querySelector("#options-body .issue-c.open")));
if (SHOTS) await h.shot("14-problem-rows-one-open-1366");
await page.click("#options-body .issue-c.open .issue > button"); await wait(600); await settle(); await wait(300);
check("item 0: the fix button in the opened row fixes it (Plan pad)", await E("return !S.derived.issues.some((x) => x.id === arg && x.level === 'error')", C1));
await page.keyboard.press("Control+z"); await wait(300); await page.keyboard.press("Control+z"); await wait(300);

// ======================================================================= task 10: the list
await h.size(1920, 1080);
await h.open("blank-map");
await page.keyboard.press("o"); await wait(300);
let sg = await seg();
const total = await E("return S.base.meta.objects.filter((o) => s.OBJ_KINDS.includes(o.kind)).length");
check("list: on a blank map it opens on UNPLACED with every object, the base not listed", sg.unplaced.on && sg.unplaced.n === total && sg.placed.n === 0 && !(await listRows()).some((id) => /base/.test(id)), JSON.stringify(sg));
await shots("01-list-start-unplaced");
// place four by dragging rows and one by click-then-click; the list empties as they go
const placedIds = [];
for (const [k, fx, fy] of [["puzzle", 0.4, 0.4], ["relic", 0.55, 0.42], ["safe", 0.45, 0.58], ["crane", 0.62, 0.62]]) {
  await openAll();
  const id = await page.evaluate((k) => document.querySelector(`#objects-body .ol-grp[data-kind=${k}] .ol-row.away[data-id]`).dataset.id, k);
  const before = (await seg()).unplaced.n;
  const at = await dragTo(`#objects-body .ol-row[data-id="${id}"]`, fx, fy);
  const p = await placeOf(id), after = await seg();
  check(`list: drag a ${k} row onto the map: placed at the drop point, gone from UNPLACED`, p && !p.unplaced && Math.hypot(p.x - at[0], p.z - at[1]) < 2 && after.unplaced.n === before - 1 && !(await listRows()).includes(id), `${after.unplaced.n} left`);
  placedIds.push(id);
}
await openAll();
const bid = await page.evaluate(() => document.querySelector("#objects-body .ol-grp[data-kind=building] .ol-row.away[data-id]").dataset.id);
await page.click(`#objects-body .ol-row[data-id="${bid}"]`); await wait(200);
const armed = await page.evaluate(() => ({ box: !!document.querySelector("#objects-body .placing"), btns: [...document.querySelectorAll("#objects-body .placing button")].map((b) => b.textContent) }));
check("list: clicking an unplaced row arms it, with Place where it was, Middle of the view and Cancel", armed.box && armed.btns.join("|") === "Place where it was|Middle of the view|Cancel", armed.btns.join("|"));
{ const [x, y] = await mapXY(0.5, 0.3); await page.mouse.click(x, y); await wait(600); }
check("list: ... then a click on the map places it", !(await placeOf(bid)).unplaced && (await tabOn()) === "objects");
placedIds.push(bid);
await openAll();
const kb = await page.evaluate(() => document.querySelector("#objects-body .ol-grp[data-kind=relic] .ol-row.away[data-id]").dataset.id);
await page.focus(`#objects-body .ol-row[data-id="${kb}"]`); await page.keyboard.press("Enter"); await wait(200);
await page.click('#objects-body .placing button:has-text("Middle of the view")'); await wait(600);
const kbp = await placeOf(kb), vc = await E("return [S.view.cx, S.view.cz]");
check("list: keyboard route: Enter on a row, then Middle of the view places it there", !kbp.unplaced && Math.hypot(kbp.x - vc[0], kbp.z - vc[1]) < 2);
placedIds.push(kb);
await openAll();
const kb2 = await page.evaluate(() => document.querySelector("#objects-body .ol-grp[data-kind=relic] .ol-row.away[data-id]").dataset.id);
await page.focus(`#objects-body .ol-row[data-id="${kb2}"]`); await page.keyboard.press("Enter"); await wait(200);
await page.click('#objects-body .placing button:has-text("Place where it was")'); await wait(600);
const kb2p = await placeOf(kb2), kb2o = await E("const b = S.base.objById.get(arg); return [b.x, b.z]", kb2);
check("list: Place where it was is kept", !kb2p.unplaced && near(kb2p.x, kb2o[0], 0.5) && near(kb2p.z, kb2o[1], 0.5));
placedIds.push(kb2);
sg = await seg();
check("list: UNPLACED and PLACED counts follow (7 placed)", sg.placed.n === 7 && sg.unplaced.n === total - 7, JSON.stringify(sg));
await E("a.select(null)"); await wait(200);
await shots("02-list-midway");
// views
await page.click('#objects-body .ol-seg button[data-fkey="olv:placed"]'); await wait(250); await openAll();
let rows = await listRows();
check("filter PLACED: exactly the placed objects", rows.length === 7 && placedIds.every((id) => rows.includes(id)), rows.length);
await shots("03-list-placed", async () => { await openAll(); });
await page.click('#objects-body .ol-seg button[data-fkey="olv:all"]'); await wait(250); await openAll();
rows = await listRows();
check("filter ALL: every object, unplaced rows marked (dashed, grip, 'unplaced')", rows.length === total && await page.evaluate(() => [...document.querySelectorAll("#objects-body .ol-row.away")].every((r) => r.querySelector(".ol-grip") && /unplaced/.test(r.textContent))), rows.length);
await page.click('#objects-body .ol-seg button[data-fkey="olv:unplaced"]'); await wait(250);
// kinds
await page.click('#objects-body .ol-k[data-kind=relic]'); await wait(200);
check("kind filter: one kind on shows only that kind", JSON.stringify(await groups()) === '["relic"]' && JSON.stringify(await kindsOn()) === '["relic"]');
await page.click('#objects-body .ol-k[data-kind=safe]'); await wait(200);
check("kind filter: a second kind adds to it", JSON.stringify(await groups()) === '["relic","safe"]');
await shots("04-list-two-kinds");
await page.click('#objects-body .ol-k[data-kind=relic]'); await wait(200);
check("kind filter: clicking an on kind turns it off", JSON.stringify(await groups()) === '["safe"]');
await page.click('#objects-body .ol-k.all'); await wait(200);
check("kind filter: ALL shows every kind again", (await groups()).length === 5 && JSON.stringify(await kindsOn()) === '["all"]');
const kc = await page.evaluate(() => Object.fromEntries([...document.querySelectorAll("#objects-body .ol-k[data-kind]")].map((b) => [b.dataset.kind, +b.querySelector("span").textContent])));
const kcWant = await E("const r = {}; for (const k of s.OBJ_KINDS) r[k] = S.base.meta.objects.filter((o) => o.kind === k && s.isUnplaced(o.id)).length; return r;");
check("kind buttons count the kind's objects in the view", JSON.stringify(kc) === JSON.stringify(kcWant), JSON.stringify(kc));
// name filter
await page.click("#objects-body .ol-filter"); await page.keyboard.type("slum", { delay: 40 }); await wait(300);
rows = await listRows();
const slumWant = await E("return S.base.meta.objects.filter((o) => s.OBJ_KINDS.includes(o.kind) && s.isUnplaced(o.id) && /slum/i.test(o.name)).length");
check("name filter: typing keeps the caret and filters by name", (await page.evaluate(() => document.querySelector(".ol-filter").value)) === "slum" && rows.length === slumWant && slumWant > 0, `${rows.length} of ${slumWant}`);
await shots("05-list-name-filter");
// redraw keeps filter, scroll and the open picker
await page.keyboard.press("Escape"); await wait(150); await page.evaluate(() => document.activeElement.blur());
await page.evaluate(() => { const b = document.getElementById("objects-body"); b.scrollTop = 400; }); await wait(100);
const sc0 = await page.evaluate(() => document.getElementById("objects-body").scrollTop);
check("name filter: Esc clears it", (await page.evaluate(() => document.querySelector(".ol-filter").value)) === "");
await page.fill("#objects-body .ol-filter", "hut"); await page.evaluate(() => document.activeElement.blur()); await wait(200);
await page.evaluate(() => { document.getElementById("objects-body").scrollTop = 300; }); await wait(50);
const st0 = await page.evaluate(() => ({ sc: document.getElementById("objects-body").scrollTop, f: document.querySelector(".ol-filter").value }));
await h.redraw(); await E("a.runAnalysis && a.runAnalysis()"); await settle(); await wait(400);
const st1 = await page.evaluate(() => ({ sc: document.getElementById("objects-body").scrollTop, f: document.querySelector(".ol-filter").value }));
check("redraws (a panel refresh, an analysis) keep the name filter and the scroll position", st0.f === st1.f && st0.sc === st1.sc && st0.sc > 0, `${JSON.stringify(st0)} -> ${JSON.stringify(st1)} (first scroll ${sc0})`);
const nodeKept = await page.evaluate(async () => { const r = document.querySelector("#objects-body .ol-row"); r.__mark = 1; const a = await import("/static/js/app.js"); a.app.throttledPanel(); await new Promise((f) => setTimeout(f, 300)); return document.querySelector("#objects-body .ol-row").__mark === 1; });
check("an analysis refresh that changes nothing in the list leaves the list's DOM as it is", nodeKept);
await page.fill("#objects-body .ol-filter", ""); await page.evaluate(() => document.activeElement.blur()); await wait(200);
// keys 1-5
await E("a.setTool('select')"); await page.evaluate(() => document.activeElement.blur());
const keyRes = [];
for (const [key, kind] of [["1", "building"], ["2", "puzzle"], ["3", "relic"], ["4", "crane"], ["5", "safe"]]) {
  await page.mouse.move(600, 400); await page.keyboard.press(key); await wait(300);
  keyRes.push({ key, tool: await E("return S.tool"), tab: await tabOn(), kinds: (await kindsOn()).join(), grp: (await groups()).join() });
}
check("keys 1 to 5 choose their palette and open the list filtered to that kind", keyRes.every((r, i) => r.tool === `kind-${["building", "puzzle", "relic", "crane", "safe"][i]}` && r.tab === "objects" && r.kinds === ["building", "puzzle", "relic", "crane", "safe"][i]), JSON.stringify(keyRes));
await page.keyboard.press("4"); await wait(300);
const k4 = await page.evaluate(() => ({ newcrane: !!document.querySelector("#objects-body .ol-row.newcrane") }));
await page.keyboard.press("1"); await wait(300);
const k1 = await page.evaluate(() => [...document.querySelectorAll("#objects-body button")].map((b) => b.textContent).filter((t) => /pad all|unpad/i.test(t)));
check("the kind's own buttons show with only that kind: New crane row (4), Pad all and Unpad unmoved (1)", k4.newcrane && k1.length === 2, JSON.stringify([k4, k1]));
await shots("06-list-key-1-buildings");
await page.keyboard.press("v"); await wait(200);
check("V still gives Select, O the Objects tab", (await E("return S.tool")) === "select" && (await page.keyboard.press("o"), await wait(200), await tabOn()) === "objects");
await page.click('#objects-body .ol-k.all'); await wait(200);
// clicking a placed row selects its object
await page.click('#objects-body .ol-seg button[data-fkey="olv:placed"]'); await wait(200); await openAll();
await page.click(`#objects-body .ol-row[data-id="${placedIds[0]}"]`); await wait(400);
check("clicking a placed row selects the object and shows its panel", (await E("return S.selection")) === placedIds[0] && (await tabOn()) === "tool");
await page.keyboard.press("Escape"); await page.keyboard.press("o"); await wait(200);
await page.click('#objects-body .ol-seg button[data-fkey="olv:unplaced"]'); await wait(200);

// ======================================================================= task 11: kind drag and the picker
// many unplaced (puzzles)
const pz0 = await E("return S.base.meta.objects.filter((o) => o.kind === 'puzzle' && s.isUnplaced(o.id)).map((o) => o.id)");
const at1 = await dragTo('#objects-body .ol-k[data-kind=puzzle]', 0.35, 0.3);
let pk = await picker();
check("picker: a kind icon dropped on the map opens the picker with that kind's unplaced objects", pk && pk.kind === "puzzle" && JSON.stringify(pk.away.sort()) === JSON.stringify([...pz0].sort()), pk && pk.away.length);
check("picker: it sits inside the map", pk && pk.box.left >= pk.map.left && pk.box.right <= pk.map.right && pk.box.top >= pk.map.top && pk.box.bottom <= pk.map.bottom, JSON.stringify(pk && [pk.box, pk.map]));
check("picker: nothing changes until a row is chosen", JSON.stringify(await E("return S.base.meta.objects.filter((o) => o.kind === 'puzzle' && s.isUnplaced(o.id)).map((o) => o.id)")) === JSON.stringify(pz0));
// a panel redraw and an analysis keep the picker
await h.redraw(); await E("a.runAnalysis && a.runAnalysis()"); await settle(); await wait(300);
check("picker: panel redraws and analyses leave it open", !!(await picker()));
await shots("07-picker-puzzles", async () => { await page.evaluate(async () => { const p = await import("/static/js/picker.js"); p.followView(); }); });
let n0 = await pushes();
await page.keyboard.press("ArrowDown"); await page.keyboard.press("Enter"); await wait(600);
const chosen = pz0[1];
let cp = await placeOf(chosen);
check("picker: Up/Down and Enter choose a row; it is placed at the drop point, one undo step", !cp.unplaced && Math.hypot(cp.x - at1[0], cp.z - at1[1]) < 2 && (await pushes()) - n0 === 1 && !(await picker()), JSON.stringify(cp));
await undo();
check("picker: one Ctrl+Z puts it back to unplaced", (await placeOf(chosen)).unplaced === true);
// Esc and a click elsewhere close it
await dropAt("puzzle", at1[0], at1[1]); await wait(200); await page.keyboard.press("Escape"); await wait(200);
check("picker: Esc closes it", !(await picker()));
await dropAt("puzzle", at1[0], at1[1]); await wait(200); await page.mouse.click(...(await mapXY(0.9, 0.9))); await wait(200);
check("picker: a click elsewhere closes it, nothing placed", !(await picker()) && JSON.stringify(await E("return S.base.meta.objects.filter((o) => o.kind === 'puzzle' && s.isUnplaced(o.id)).map((o) => o.id)")) === JSON.stringify(pz0));
// keyboard: Shift+Enter on a kind button opens it at the middle of the view
await page.focus('#objects-body .ol-k[data-kind=relic]'); await page.keyboard.press("Shift+Enter"); await wait(300);
pk = await picker();
check("picker: Shift+Enter on a kind button opens it at the middle of the view (the keyboard's drag)", pk && pk.kind === "relic" && /^o:/.test(pk.focus || ""), JSON.stringify(pk && pk.focus));
await page.keyboard.press("Escape"); await wait(200);
check("picker: Esc gives the focus back to the kind button", await page.evaluate(() => document.activeElement?.dataset?.kind === "relic"));
// exactly one left: no picker
const relicsAway = await E("return S.base.meta.objects.filter((o) => o.kind === 'relic' && s.isUnplaced(o.id)).map((o) => o.id)");
await E("for (const id of arg.slice(1)) { delete S.level.objects[id].unplaced; } s.S.level.objects; document.dispatchEvent(new CustomEvent('panel-refresh'));", relicsAway); await wait(300);
n0 = await pushes();
const at2 = await dragTo('#objects-body .ol-k[data-kind=relic]', 0.3, 0.6);
cp = await placeOf(relicsAway[0]);
check("picker: with exactly one left there is no picker, it is placed at the drop point (one undo step)", !(await picker()) && !cp.unplaced && Math.hypot(cp.x - at2[0], cp.z - at2[1]) < 2 && (await pushes()) - n0 === 1);
// none left: the picker opens on the placed ones
await dropAt("relic", at2[0] + 40, at2[1]); await wait(300);
pk = await picker();
check("picker: with none unplaced it opens on ALREADY PLACED", pk && pk.away.length === 0 && pk.placed.length === 18 && /every relic is placed/i.test(pk.text) && /^m:/.test(pk.focus || ""), pk && pk.focus);
await page.hover('.pk-row[data-pk^="m:"] >> nth=3'); await wait(200);
const hov = await page.evaluate(async () => { const a = await import("/static/js/app.js"); return a.app.view.hover; });
check("picker: hovering a placed row marks that object on the map", hov === pk.placed[3], hov);
await shots("08-picker-all-placed-hover", async () => { await page.evaluate(async () => { const p = await import("/static/js/picker.js"); p.followView(); }); await page.hover('.pk-row[data-pk^="m:"] >> nth=3'); });
await page.keyboard.press("Escape"); await wait(200);
check("picker: closing it clears the mark", await page.evaluate(async () => { const a = await import("/static/js/app.js"); return !a.app.view.hover && !a.app.view.pickAt; }));
// buildings: filter focused, footprint and pieces from the editor's own figures
await dragTo('#objects-body .ol-k[data-kind=building]', 0.6, 0.35);
pk = await picker();
check("picker, buildings: opens with its name filter focused", pk && pk.kind === "building" && pk.focus === "filter");
await page.keyboard.type("hut", { delay: 30 }); await wait(250);
const bRows = await page.evaluate(() => [...document.querySelectorAll('.picker .pk-row[data-pk^="o:"]')].map((r) => [r.dataset.id, r.querySelector(".pk-meta").textContent]));
const bWant = await E("return arg.map(([id]) => { const o = S.base.objById.get(id); return `${(2 * o.hx).toFixed(0)} x ${(2 * o.hz).toFixed(0)} m, ${o.pieces} pcs`; })", bRows);
check("picker, buildings: the filter narrows the rows; each shows its footprint and pieces as the editor has them", bRows.length > 0 && bRows.every(([id], i) => bRows[i][1] === bWant[i]) && (await page.evaluate(() => document.querySelector(".pk-filter").value)) === "hut", `${bRows.length} rows`);
check("picker, buildings: the placed ones start folded while any is unplaced", await page.evaluate(() => document.querySelector(".picker #pk-sec-placed")?.getAttribute("aria-expanded") === "false"));
await shots("09-picker-buildings", async () => { await page.evaluate(async () => { const p = await import("/static/js/picker.js"); p.followView(); }); });
// the picker closes before the short-of-scrap dialog
const rider = await E("const o = await import('/static/js/objects.js'); return S.base.meta.objects.filter((b) => b.kind === 'building' && s.isUnplaced(b.id) && (o.riderPieces(b.id) || 0) > 0).map((b) => b.id)[0] || null");
if (rider) {
  await page.keyboard.press("Escape");
  const keep = await E("const b = S.level.pour.budget; S.level.pour.budget = s.economy().remaining < 0 ? b : (b ?? S.base.meta.economy.loose_pieces) - s.economy().remaining; return b;");
  await dropAt("building", at1[0], at1[1] - 40); await wait(300);
  await page.fill(".pk-filter", await E("return S.base.objById.get(arg).name", rider)); await wait(200);
  await page.click(`.picker .pk-row[data-id="${rider}"]`); await wait(500);
  const st = await page.evaluate(() => ({ picker: !!document.querySelector(".picker"), modal: !document.getElementById("modal").classList.contains("hidden"), title: document.getElementById("modal").innerText.slice(0, 80) }));
  check("picker: a building short of scrap: the picker is closed before the dialog appears", !st.picker && st.modal, JSON.stringify(st));
  await page.click('#modal button:has-text("Cancel")').catch(() => {}); await wait(300);
  await E("S.level.pour.budget = arg; if (arg === undefined) delete S.level.pour.budget;", keep);
} else check("picker: a building short of scrap (no building with resting scrap on this level)", false);
// cranes: New crane and the limit
await page.keyboard.press("Escape");
await page.keyboard.press("4"); await wait(300);
const added0 = await E("return c.addedCraneCount()");
await dropAt("crane", at1[0] + 60, at1[1] + 30); await wait(300);
pk = await picker();
check("picker, cranes: unplaced shipped cranes plus New crane with the count against the editor's limit", pk && pk.kind === "crane" && /New crane/.test(pk.text) && new RegExp(`${added0} of 32 added`).test(pk.text), pk && pk.text.replace(/\n/g, " | "));
await shots("10-picker-cranes-new-crane", async () => { await page.evaluate(async () => { const p = await import("/static/js/picker.js"); p.followView(); }); });
n0 = await pushes();
await page.click('.picker .pk-row[data-pk=new]'); await wait(500);
const nc = await E("return S.selection");
const ncp = await placeOf(nc);
check("New crane: an added crane at the drop point, pad planned, selected, one undo step", /^crane:added:/.test(nc) && near(ncp.x, at1[0] + 60, 0.02) && near(ncp.z, at1[1] + 30, 0.02) && ncp.pad && (await pushes()) - n0 === 1 && (await E("return c.addedCraneCount()")) === added0 + 1);
await undo();
check("New crane: one Ctrl+Z removes it", (await E("return c.addedCraneCount()")) === added0 && !(await placeOf(nc)));
// up to the limit
await E(`const sel = await import('/static/js/tools/select.js'); const b = s.baseAt(); let k = 0;
  while (c.addedCraneCount() < 31) { const q = k * 0.45; sel.addCraneAt(b.x + Math.cos(q) * (110 + k * 4), b.z + Math.sin(q) * (110 + k * 4)); k++; } a.select(null);`);
await settle();
await dropAt("crane", at1[0] + 60, at1[1] + 30); await wait(300);
check("New crane: at 31 of 32 it is still offered", await page.evaluate(() => !document.querySelector('.picker .pk-row[data-pk=new]').disabled) && /31 of 32 added/.test((await picker()).text));
await E("const sel = await import('/static/js/tools/select.js'); sel.addCraneAt(S.view.cx + 5, S.view.cz + 5); a.select(null);");   // the 32nd, added while the picker is open
await page.evaluate(async () => { const p = await import("/static/js/picker.js"); p.followView(); });
const n32 = await pushes();
await page.click('.picker .pk-row[data-pk=new]'); await wait(400);
pk = await picker();
check("at the limit a refused New crane says so inside the open picker, which stays open; nothing added", pk && /editor allows at most 32 added cranes/i.test(pk.msg || "") && (await E("return c.addedCraneCount()")) === 32 && (await pushes()) === n32, pk && pk.msg);
await page.keyboard.press("Escape");
await dropAt("crane", at1[0] + 60, at1[1] + 30); await wait(300);
pk = await picker();
check("at the limit the picker shows New crane off with the editor's limit in words", await page.evaluate(() => document.querySelector('.picker .pk-row[data-pk=new]').disabled) && /32 of 32 added cranes: the editor's limit/.test(pk.text), pk.text.replace(/\n/g, " | "));
await shots("11-picker-cranes-at-limit", async () => { await page.evaluate(async () => { const p = await import("/static/js/picker.js"); p.followView(); }); });
await page.keyboard.press("Escape"); await page.keyboard.press("o"); await wait(300);
const listLimit = await page.evaluate(() => { const r = document.querySelector("#objects-body .ol-row.newcrane"); return r && { off: r.classList.contains("off"), drag: r.draggable, text: r.textContent }; });
check("at the limit the list's New crane row is off (not draggable) and says the limit is reached", listLimit && listLimit.off && !listLimit.drag && /limit reached/.test(listLimit.text), JSON.stringify(listLimit));
await page.click("#objects-body .ol-row.newcrane", { force: true }); await wait(200);
check("at the limit clicking New crane arms nothing", !(await E("const t = await import('/static/js/tools/select.js'); return t.adding.crane")));
await E("a.select('crane:Machine_Crane'); "); await wait(400);
const nA = await pushes();
await page.click('#options-body button[data-fkey="btn:another"]'); await wait(400);
check("at the limit Make another adds nothing and says it is the editor's limit", (await E("return c.addedCraneCount()")) === 32 && (await pushes()) === nA && /editor allows at most 32/.test(await page.evaluate(() => document.getElementById("toast").textContent)));
// back under the limit: undo the bulk adds
for (let k = 0; k < 40 && (await E("return c.addedCraneCount()")) > added0; k++) await E("window.__editor.history.undo()");
await settle();
// Make another like this
const src = "crane:Machine_Crane";
await E("const o = await import('/static/js/objects.js'); const b = o.snapshot(arg); o.setCraneCost(arg, 123, 4); o.commitPlacement(arg, b, 'test price'); a.select(arg);", src); await wait(400);
const sp = await E("const p = s.place(arg), d = c.padOf(arg); return { yaw: p.yaw, off: [d.x - p.x, d.z - p.z], cost: c.craneCost(arg) }", src);
n0 = await pushes();
await page.click('#options-body button[data-fkey="btn:another"]'); await wait(500);
const mid = await E("return S.selection");
const mp2 = await page.evaluate(async ([id, src]) => { const s = await import("/static/js/state.js"), c = await import("/static/js/cranes.js"); const p = s.place(id), d = c.padOf(id), q = s.place(src); return { yaw: p.yaw, off: [d.x - p.x, d.z - p.z], cost: c.craneCost(id), source: p.source, dist: Math.hypot(p.x - q.x, p.z - q.z) }; }, [mid, src]);
check("Make another: a new added crane beside it with the same yaw, pad offset and price, one undo step", /^crane:added:/.test(mid) && mp2.yaw === sp.yaw && near(mp2.off[0], sp.off[0], 0.02) && near(mp2.off[1], sp.off[1], 0.02) && mp2.cost.power === 123 && mp2.cost.ram === 4 && mp2.source === src && mp2.dist > 20 && mp2.dist < 40 && (await pushes()) - n0 === 1, JSON.stringify({ sp, mp2 }));
await shots("12-crane-make-another", async () => { await E("a.select(arg)", src); await page.mouse.move(5, 300); });
await undo();
check("Make another: one Ctrl+Z removes it", !(await placeOf(mid)));
await E("a.select(arg)", src); await wait(300);
await dropAt("crane", at1[0] - 60, at1[1] - 40); await wait(300);
const likeRow = await page.evaluate(() => document.querySelector('.picker .pk-row[data-pk=like]')?.textContent);
await page.click('.picker .pk-row[data-pk=like]'); await wait(400);
const lid = await E("return S.selection");
const lp = await page.evaluate(async ([id]) => { const s = await import("/static/js/state.js"), c = await import("/static/js/cranes.js"); const p = s.place(id), d = c.padOf(id); return { x: p.x, z: p.z, yaw: p.yaw, off: [d.x - p.x, d.z - p.z], cost: c.craneCost(id) }; }, [lid]);
check("picker with a crane selected: 'Like Crane' adds one like it at the drop point", /Like Crane/.test(likeRow || "") && near(lp.x, at1[0] - 60, 0.02) && lp.yaw === sp.yaw && near(lp.off[0], sp.off[0], 0.02) && lp.cost.power === 123, JSON.stringify(lp));
await undo(); await undo();      // the copy and the test price

// ======================================================================= task 12: move here, every kind
await h.open("seven-cranes");
await page.keyboard.press("o"); await wait(300);
const kinds = ["building", "puzzle", "relic", "crane", "safe"];
const bRider = await E("const o = await import('/static/js/objects.js'); return S.base.meta.objects.filter((b) => b.kind === 'building' && !s.isUnplaced(b.id) && (o.riderPieces(b.id) || 0) > 0).map((b) => b.id)[0] || null");
for (const kind of kinds) {
  const id = kind === "building" && bRider ? bRider : await E("return S.base.meta.objects.find((o) => o.kind === arg && !s.isUnplaced(o.id) && !o.added).id", kind);
  const p0 = await placeOf(id), pad0 = kind === "crane" ? await padOfId(id) : null, h0 = await pourHash();
  const to = [p0.x + 37, p0.z - 29];
  await dropAt(kind, to[0], to[1]); await wait(300);
  if (kind === "building") await page.fill(".pk-filter", await E("return S.base.objById.get(arg).name", id));
  if (await page.evaluate(() => document.querySelector('.picker #pk-sec-placed')?.getAttribute("aria-expanded") === "false")) { await page.click(".picker #pk-sec-placed"); await wait(150); }
  n0 = await pushes();
  await page.click(`.picker .pk-row[data-pk="m:${id}"]`); await wait(600); await settle();
  const p1 = await placeOf(id), pad1 = kind === "crane" ? await padOfId(id) : null, h1 = await pourHash();
  const moved = near(p1.x, to[0], 0.6) && near(p1.z, to[1], 0.6) && p1.yaw === p0.yaw;
  const padOk = kind !== "crane" || (near(pad1.x - p1.x, pad0.x - p0.x, 0.02) && near(pad1.z - p1.z, pad0.z - p0.z, 0.02));
  const scrapOk = kind !== "building" || !bRider || h1 !== h0;
  check(`move here, ${kind}: moved to the drop point as one undo step${kind === "crane" ? ", pad offset kept" : ""}${kind === "building" ? ", its pad on and its resting scrap along" : ""}`,
    moved && padOk && scrapOk && (await pushes()) - n0 === 1 && (kind !== "building" || p1.pad?.enabled) && (await E("return S.selection")) === id, JSON.stringify({ p0, p1, pad0, pad1, h0, h1 }));
  await undo();
  const p2 = await placeOf(id), pad2 = kind === "crane" ? await padOfId(id) : null, h2 = await pourHash();
  check(`move here, ${kind}: one Ctrl+Z restores position${kind === "crane" ? ", pad" : ""}${kind === "building" ? ", pad and resting scrap" : ""}`,
    JSON.stringify(p2) === JSON.stringify(p0) && (kind !== "crane" || JSON.stringify(pad2) === JSON.stringify(pad0)) && h2 === h0, JSON.stringify({ p0, p2, h0, h2 }));
}
// placing via the picker, every kind: one undo step each
for (const kind of kinds) {
  const id = await E("return S.base.meta.objects.find((o) => o.kind === arg && !s.isUnplaced(o.id) && !o.added && (o.kind !== 'building' || !(S.base.riders || {})[o.id])).id", kind);
  await E("const o = await import('/static/js/objects.js'); o.putAway(arg)", id); await settle();
}
const awayNow = await E("const r = {}; for (const k of s.OBJ_KINDS) r[k] = S.base.meta.objects.filter((o) => o.kind === k && s.isUnplaced(o.id)).map((o) => o.id); return r;");
for (const kind of kinds) {
  const ids = awayNow[kind]; if (!ids.length) continue;
  const p0 = await placeOf(ids[0]), to = [p0.x - 25, p0.z + 33];
  n0 = await pushes();
  await dropAt(kind, to[0], to[1]); await wait(300);
  if (await picker()) { if (kind === "building") await page.fill(".pk-filter", await E("return S.base.objById.get(arg).name", ids[0])); await page.click(`.picker .pk-row[data-pk="o:${ids[0]}"]`); }
  await wait(600); await settle();
  const p1 = await placeOf(ids[0]);
  check(`place from the picker, ${kind}: at the drop point, one undo step`, !p1.unplaced && near(p1.x, to[0], 0.6) && near(p1.z, to[1], 0.6) && (await pushes()) - n0 === 1, JSON.stringify({ p0, p1, to, n: (await pushes()) - n0, ids }));
  await undo();
  check(`place from the picker, ${kind}: one Ctrl+Z puts it away again`, JSON.stringify(await placeOf(ids[0])) === JSON.stringify(p0));
}
await shots("13-list-seven-cranes-unplaced");

// ======================================================================= save and reload: the new ways give the old ways' level
// blank-a: the new routes (picker place, picker move, picker New crane); blank-b: the old routes (row drop =
// placeObject at the point, a drag move = setPosition and the pad moved with it (Ctrl) then commit, Add crane = addCraneAt).
const steps = [["puzzle", 0], ["relic", 0], ["building", 3], ["safe", 2]];
const P = (i) => [-40 + i * 23.5, 35 - i * 17.25];
async function runNew() {
  await h.open("blank-a"); await page.keyboard.press("o"); await wait(200);
  for (let i = 0; i < steps.length; i++) {
    const [kind, k] = steps[i], id = await E("return S.base.meta.objects.filter((o) => o.kind === arg[0] && s.isUnplaced(o.id))[arg[1]].id", [kind, k]);
    await dropAt(kind, ...P(i)); await wait(250);
    if (await picker()) { if (kind === "building") await page.fill(".pk-filter", await E("return S.base.objById.get(arg).name", id)); await page.click(`.picker .pk-row[data-pk="o:${id}"]`); }
    await wait(500); await settle();
  }
  // move the puzzle placed first, by the picker's move here
  const first = await E("return S.base.meta.objects.find((o) => o.kind === 'puzzle' && !s.isUnplaced(o.id)).id");
  await dropAt("puzzle", 60, 70); await wait(250); await page.click(`.picker .pk-row[data-pk="m:${first}"]`); await wait(500);
  const bld = await E("return S.base.meta.objects.find((o) => o.kind === 'building' && !s.isUnplaced(o.id)).id");
  await dropAt("building", -70, -50); await wait(250); await page.fill(".pk-filter", await E("return S.base.objById.get(arg).name", bld));
  if (await page.evaluate(() => document.querySelector('.picker #pk-sec-placed')?.getAttribute("aria-expanded") === "false")) await page.click(".picker #pk-sec-placed");
  await page.click(`.picker .pk-row[data-pk="m:${bld}"]`); await wait(500);
  await dropAt("crane", 90, -80); await wait(250); await page.click('.picker .pk-row[data-pk=new]'); await wait(500);
  const cr = await E("return S.base.meta.objects.find((o) => o.kind === 'crane' && !o.added).id");
  await dropAt("crane", -100, 90); await wait(250); await page.click(`.picker .pk-row[data-pk="m:${cr}"]`).catch(async () => {
    await page.click(`.picker .pk-row[data-pk="o:${cr}"]`); }); await wait(500); await settle();
  await page.keyboard.press("Control+s"); await wait(1500);
}
async function runOld() {
  await h.open("blank-b");
  await E(`const o = await import('/static/js/objects.js'), sel = await import('/static/js/tools/select.js');
    const steps = arg; const P = (i) => [-40 + i * 23.5, 35 - i * 17.25];
    for (let i = 0; i < steps.length; i++) { const id = S.base.meta.objects.filter((b) => b.kind === steps[i][0] && s.isUnplaced(b.id))[steps[i][1]].id; await o.placeObject(id, ...P(i)); }
    const drag = (id, x, z) => { const b = o.snapshot(id), p = s.place(id), bo = S.base.objById.get(id), pd = bo.kind === 'crane' ? { ...c.padOf(id) } : null, ox = p.x, oz = p.z;
      o.setPosition(id, x, z, true); if (pd) o.setPad(id, pd.x + p.x - ox, pd.z + p.z - oz, true); o.commitPlacement(id, b, 'Move ' + bo.name); };
    drag(S.base.meta.objects.find((b) => b.kind === 'puzzle' && !s.isUnplaced(b.id)).id, 60, 70);
    drag(S.base.meta.objects.find((b) => b.kind === 'building' && !s.isUnplaced(b.id)).id, -70, -50);
    sel.addCraneAt(90, -80);
    const cr = S.base.meta.objects.find((b) => b.kind === 'crane' && !b.added).id;
    if (s.isUnplaced(cr)) await o.placeObject(cr, -100, 90); else drag(cr, -100, 90);`, steps);
  await settle();
  await page.keyboard.press("Control+s"); await wait(1500);
}
const LV = process.env.SUITE_TMP ? `${process.env.SUITE_TMP}/levels` : "levels";
for (const n of ["blank-a", "blank-b"]) { fs.rmSync(`${LV}/${n}`, { recursive: true, force: true }); fs.cpSync(process.env.SUITE_TMP ? `${process.env.SUITE_TMP}/pristine-levels/blank-map` : `${LV}/../levels-pristine/blank-map`, `${LV}/${n}`, { recursive: true }); }
await runNew(); await runOld();
const norm = (n) => {
  const j = JSON.parse(fs.readFileSync(`${LV}/${n}/level.json`, "utf8"));
  const objs = {};
  for (const [k, v] of Object.entries(j.objects || {})) { const w = { ...v }; if (w.added) { delete w.save_id; objs[`added:${w.name}`] = w; } else objs[k] = w; }
  for (const key of ["name", "created", "saved", "modified", "updated"]) delete j[key];
  if (j.settings) for (const key of ["created", "saved"]) delete j.settings[key];
  j.objects = objs;
  return j;
};
const A = norm("blank-a"), B = norm("blank-b");
const diff = Object.keys({ ...A, ...B }).filter((k) => JSON.stringify(A[k]) !== JSON.stringify(B[k]));
const placedA = Object.values(A.objects).filter((v) => !v.unplaced).length;
check("save and reload: the level made with the list and picker is the level made the old way (level.json, added cranes' random ids aside)", diff.length === 0 && placedA >= 6, diff.length ? diff.join(",") + " " + JSON.stringify(diff.map((k) => [A[k], B[k]])).slice(0, 600) : `${placedA} objects placed in both`);
await h.open("blank-a"); await page.keyboard.press("o"); await wait(300);
const reload = await E("return { placed: S.base.meta.objects.filter((o) => s.OBJ_KINDS.includes(o.kind) && !s.isUnplaced(o.id)).length, added: c.addedCraneCount() }");
check("save and reload: blank-a reopens with what was placed, and the list shows it", reload.placed === placedA && reload.added === 1 && (await seg()).placed.n === placedA, JSON.stringify(reload));

await h.finish(`${OUT}/results.txt`);
