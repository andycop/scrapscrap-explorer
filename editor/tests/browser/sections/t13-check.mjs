// Task 13's checks: right-click menus, drag off the map to remove (one undo step per kind), the picker moving aside at
// 1366, a level over the editor's crane limit, the build window's colour (a made-up progress: no build runs), and the
// keyboard / screen reader / 1366 pass. Writes reach the server for nothing (lib.mjs answers them in the page).
// usage: node t13-check.mjs OUTDIR [noshots]
import { start, fs } from "../lib.mjs";
const OUT = process.argv[2] || "/tmp/t13-out";
const SHOTS = !process.argv.includes("noshots");
const h = await start(OUT, { width: 1920, height: 1080 });
const { page, check, wait, E, settle } = h;
const SIZES = [[1920, 1080], [1366, 768]];
async function shots(name, prep) {
  if (!SHOTS) return;
  for (const [w, hh] of SIZES) { await h.size(w, hh); if (prep) await prep(w); await wait(250); await h.shot(`${name}-${w}`); }
  await h.size(1920, 1080);
}
const pushes = () => page.evaluate(() => { const hi = window.__editor.history; if (hi.__n === undefined) { hi.__n = 0; const p = hi.push.bind(hi); hi.push = (c) => { hi.__n++; return p(c); }; } return hi.__n; });
const pourHash = () => E("let h = 0; for (let k = 0; k < S.pour.length; k++) { const v = Math.round(S.pour[k] * 100); if (v) h = (h * 31 + k * 7 + v) % 1000000007; } return h;");
const placeJ = (id) => E("return S.level.objects[arg] ? JSON.stringify(S.level.objects[arg]) : null", id);
const menu = () => page.evaluate(() => { const m = document.querySelector(".dd-menu.objmenu:not([hidden])"); return m && { id: m.dataset.id, head: m.querySelector(".dd-head")?.textContent, items: [...m.querySelectorAll('[role^="menuitem"]')].map((x) => ({ t: x.childNodes[0].textContent, off: x.getAttribute("aria-disabled") === "true", key: x.querySelector(".dd-key")?.textContent || "" })), focus: document.activeElement.closest(".objmenu") ? document.activeElement.childNodes[0]?.textContent : null }; });
// the screen point of an object, with the view centred on it (so it is not under a panel)
const screenOf = (id) => E(`const p = id => id === "base" ? s.baseAt() : s.place(id); const q = p(arg); a.app.view.centerOn(q.x, q.z); a.app.view.draw && a.app.view.draw();
  const r = document.getElementById("view").getBoundingClientRect(); const [x, y] = a.app.view.toScreen(q.x, q.z); return [r.left + x, r.top + y];`, id);
async function rightClick(x, y, move = 1) { await page.mouse.move(x, y); await page.mouse.down({ button: "right" }); await page.mouse.move(x + move, y + move / 2); await page.mouse.up({ button: "right" }); await wait(350); }

// =================================================================== 1. right-click menus
await h.open("seven-cranes");
const ids = await E(`const pick = (k, f) => S.base.meta.objects.find((o) => o.kind === k && !s.isUnplaced(o.id) && (!f || f(o)));
  return { building: pick("building", (x) => o.riderPieces(x.id) > 0)?.id || pick("building").id, puzzle: pick("puzzle").id, relic: pick("relic").id, safe: pick("safe").id,
    crane: pick("crane", (x) => !x.added).id, added: pick("crane", (x) => x.added).id };`);
const KEY = { building: "1", puzzle: "2", relic: "3", crane: "4", safe: "5", added: "4" };
for (const [k, id] of Object.entries(ids)) {
  await page.keyboard.press(KEY[k]); await wait(250);              // the kind's palette: only that kind answers the pointer
  await E("a.select(null)"); await wait(150);
  const [x, y] = await screenOf(id); await wait(200);
  await rightClick(x, y);
  const m = await menu(), sel = await E("return S.selection");
  const names = m ? m.items.map((i) => i.t) : [];
  const remove = k === "added" ? "Delete crane" : "Put away";
  check(`menu on the map, ${k}: a still right press opens the menu of the object under it, and selects it`, m && m.id === id && sel === id, JSON.stringify(m && m.head));
  check(`menu, ${k}: the remove item says ${remove.toUpperCase()} as the editor does for it, last`, names.at(-1) === remove && !names.includes(k === "added" ? "Put away" : "Delete crane"), names.join(" | "));
  if (k === "building") check("menu, building: Center view, Reset to original, Flatten pad (a check item)", ["Center view", "Reset to original", "Flatten pad"].every((n) => names.includes(n)) && await page.evaluate(() => !!document.querySelector('.objmenu [role="menuitemcheckbox"][aria-checked]')), names.join(" | "));
  if (k === "crane" || k === "added") check(`menu, ${k}: Plan pad, Clear sweep, Make another like this`, ["Plan pad", "Clear sweep", "Make another like this"].every((n) => names.includes(n)), names.join(" | "));
  if (k === "added") check("menu, added crane: no Reset to original (as its panel)", !names.includes("Reset to original"));
  if (k === "building" && SHOTS) {   // a resize closes the menu: open it again for each size and after
    const again = async () => { if (!(await menu())) { const [x2, y2] = await screenOf(id); await wait(150); await rightClick(x2, y2); } };
    await shots("01-menu-building-map", again); await again();
  }
  await page.keyboard.press("Escape"); await wait(200);
  check(`menu, ${k}: Esc closes it and nothing else (the selection stays)`, !(await menu()) && await E("return S.selection") === id);
}
await page.keyboard.press("v"); await wait(200);
// right drag still pans; a right press on empty ground opens nothing
{
  await E("a.select(null)");
  const v0 = await E("return [S.view.cx, S.view.cz]"), c = await page.locator("#view").boundingBox();
  await page.mouse.move(c.x + 40, c.y + c.height - 40); await page.mouse.down({ button: "right" }); await page.mouse.move(c.x + 140, c.y + c.height - 90, { steps: 6 }); await page.mouse.up({ button: "right" }); await wait(300);
  const v1 = await E("return [S.view.cx, S.view.cz]");
  check("right drag still pans the map, and opens no menu", Math.hypot(v1[0] - v0[0], v1[1] - v0[1]) > 20 && !(await menu()), JSON.stringify([v0, v1]));
}
// the base: no remove item
{
  const [x, y] = await screenOf("base"); await rightClick(x, y);
  const m = await menu();
  check("menu, base: no remove item (no Put away, no Delete)", m && m.id === "base" && !m.items.some((i) => /Put away|Delete/.test(i.t)), JSON.stringify(m && m.items.map((i) => i.t)));
  await page.keyboard.press("Escape"); await wait(150);
}
// an item calls the existing action: Put away from the menu, one undo step
{
  const id = ids.puzzle; await E("a.select(null)"); const [x, y] = await screenOf(id); await page.keyboard.press("2"); await rightClick(x, y);
  const n0 = await pushes(), p0 = await placeJ(id);
  await page.click('.objmenu [role="menuitem"].remove'); await wait(400);
  const away = await E("return s.isUnplaced(arg)", id), n1 = await pushes();
  await page.keyboard.press("Control+z"); await wait(400);
  check("menu: Put away puts it away as one undo step; Ctrl+Z brings it back", away && n1 - n0 === 1 && (await placeJ(id)) === p0);
  await page.keyboard.press("v");
}
// the keyboard: Shift+F10 and the ContextMenu key open the selection's menu, focus on its first item; Esc gives it back
{
  await E("a.select(arg)", ids.crane); await wait(300); await h.offMap();
  await page.keyboard.press("Shift+F10"); await wait(300);
  const m = await menu();
  check("Shift+F10 opens the selection's menu with the focus on its first item", m && m.id === ids.crane && m.focus === m.items[0].t, JSON.stringify(m && [m.id, m.focus]));
  await page.keyboard.press("ArrowDown"); await wait(80);
  const f2 = await page.evaluate(() => document.activeElement.childNodes[0]?.textContent);
  check("  Down moves through the items", m && f2 === m.items[1].t, f2);
  await page.keyboard.press("Escape"); await wait(150);
  await page.keyboard.press("ContextMenu"); await wait(300);
  check("the ContextMenu key opens it too", (await menu())?.id === ids.crane);
  await page.keyboard.press("Escape"); await wait(150);
}
// a list row: right-click and the keys on the focused row; unplaced rows offer placing
{
  await page.keyboard.press("o"); await wait(300);
  await page.click('#objects-body .ol-seg button[data-fkey="olv:all"]'); await wait(300);
  await page.click('#objects-body .ol-k[data-kind="crane"]'); await wait(300);
  const row = page.locator(`#objects-body .ol-row[data-id="${ids.added}"]`);
  await row.click({ button: "right" }); await wait(300);
  let m = await menu();
  check("menu on a list row: the row's object, the same items (an added crane: Delete crane)", m && m.id === ids.added && m.items.at(-1).t === "Delete crane", JSON.stringify(m && m.items.map((i) => i.t)));
  if (SHOTS) await shots("02-menu-added-crane-list", async () => { if (!(await menu())) { await row.click({ button: "right" }); await wait(300); } });
  await page.keyboard.press("Escape"); await wait(200);
  check("  Esc gives the focus back to the row", await page.evaluate((id) => document.activeElement?.dataset?.id === id, ids.added));
  await page.keyboard.press("Shift+F10"); await wait(300);
  m = await menu();
  check("Shift+F10 on a focused row opens that row's menu", m && m.id === ids.added);
  await page.keyboard.press("Escape"); await wait(150);
  // an unplaced object's row
  await E("o.putAway(arg)", ids.safe); await wait(300);
  await page.click('#objects-body .ol-k[data-kind="crane"]'); await page.click('#objects-body .ol-k[data-kind="safe"]'); await wait(300);
  await page.locator(`#objects-body .ol-row[data-id="${ids.safe}"]`).click({ button: "right" }); await wait(300);
  m = await menu();
  check("menu on an unplaced row: Place where it was, Place in the middle of the view; no remove item", m && m.items.map((i) => i.t).join("|") === "Place where it was|Place in the middle of the view", JSON.stringify(m && m.items.map((i) => i.t)));
  await page.click('.objmenu [role="menuitem"]'); await wait(500);
  check("  Place where it was places it (one undo step, as the list's button)", !(await E("return s.isUnplaced(arg)", ids.safe)));
  await page.keyboard.press("Control+z"); await wait(300); await page.keyboard.press("Control+z"); await wait(300);
  await page.click('#objects-body .ol-k[data-kind="safe"]'); await wait(200);
}

// =================================================================== 2. drag off the map: one undo step per kind
await h.open("seven-cranes");
const centre = (sel) => page.evaluate((sel) => { const r = document.querySelector(sel).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }, sel);
for (const [k, id] of Object.entries(ids)) for (const where of ["side", "bin"]) {
  await page.keyboard.press(KEY[k]); await wait(200);
  await E("a.select(arg)", id); await wait(300);
  const [x, y] = await screenOf(id); await wait(250);
  const p0 = await placeJ(id), h0 = await pourHash(), n0 = await pushes();
  await page.mouse.move(x, y); await page.mouse.down(); await page.mouse.move(x + 30, y + 10, { steps: 4 });
  const bin = await page.evaluate(() => !!document.querySelector(".droptarget.bin"));
  const [tx, ty] = await centre(where === "side" ? "#side" : ".droptarget.bin");
  await page.mouse.move(tx, ty, { steps: 10 }); await wait(150);
  const lit = await page.evaluate(() => ({ bin: document.querySelector(".droptarget.bin").classList.contains("hot"), side: document.getElementById("side").classList.contains("drop-hot"),
    words: document.getElementById("side").classList.contains("drop-over") ? document.querySelector(".droptarget.cover").innerText : document.querySelector(".droptarget.bin").innerText }));
  const word = k === "added" ? "DELETE" : "PUT AWAY";
  if (SHOTS && k === "building" && where === "bin") await h.shot("03-drag-remove-bin-1920");
  if (SHOTS && k === "added" && where === "side") await h.shot("04-drag-remove-column-added-crane-1920");
  await page.mouse.up(); await wait(500); await settle();
  const gone = k === "added" ? (await placeJ(id)) === null : await E("return s.isUnplaced(arg)", id), n1 = await pushes();
  await page.keyboard.press("Control+z"); await wait(400); await settle();
  const p2 = await placeJ(id), h2 = await pourHash();
  check(`drop on the ${where === "side" ? "column" : "bin"}, ${k}: the bin shows during the drag, the target lights and says ${word} with the name`, bin && lit[where] && lit.words.includes(word) && lit.words.includes(await E("return S.base.objById.get(arg).name", id)), JSON.stringify(lit));
  check(`  ${k}: ${k === "added" ? "deleted" : "put away"}, exactly one undo step; one Ctrl+Z restores position, pad${k === "building" ? " and resting scrap" : ""}`, gone && n1 - n0 === 1 && p2 === p0 && h2 === h0, `steps ${n1 - n0}, same ${p2 === p0}, scrap ${h0 === h2}`);
}
await page.keyboard.press("v");
check("no bin when no drag is in progress", await page.evaluate(() => !document.querySelector(".droptarget.bin") && !document.getElementById("side").classList.contains("drop-ready")));
// a drop back on the map is an ordinary move; the base never goes
{
  const id = ids.relic; await page.keyboard.press("3"); await E("a.select(arg)", id); const [x, y] = await screenOf(id);
  await page.mouse.move(x, y); await page.mouse.down(); await page.mouse.move(x + 60, y + 40, { steps: 6 }); await page.mouse.up(); await wait(300);
  check("a drag that ends on the map moves it (no removal)", !(await E("return s.isUnplaced(arg)", id)));
  await page.keyboard.press("Control+z"); await wait(200); await page.keyboard.press("v");
  await E("a.select(null)");
  const [bx, by] = await screenOf("base"), b0 = await E("return JSON.stringify(S.level.base || null)"), n0 = await pushes();
  await page.mouse.move(bx, by); await page.mouse.down(); await page.mouse.move(bx + 30, by, { steps: 4 });
  const [tx, ty] = await centre(".droptarget.bin"); await page.mouse.move(tx, ty, { steps: 8 }); await wait(150);
  const binB = await page.evaluate(() => [document.querySelector(".droptarget.bin").className, document.querySelector(".droptarget.bin").innerText]);
  if (SHOTS) await h.shot("05-drag-base-bin-cannot-1920");
  await page.mouse.up(); await wait(300);
  check("dragging the base: the bin says it cannot be put away and does not light; dropped there the base stays where it was, no undo step", /cannot/.test(binB[0]) && !/hot/.test(binB[0]) && /cannot be put away/.test(binB[1]) && b0 === await E("return JSON.stringify(S.level.base || null)") && (await pushes()) === n0, JSON.stringify(binB));
}
if (SHOTS) {
  for (const [w, hh] of SIZES) {
    await h.size(w, hh); await page.keyboard.press("1"); const id = ids.building; await E("a.select(arg)", id); const [x, y] = await screenOf(id);
    await page.mouse.move(x, y); await page.mouse.down(); await page.mouse.move(x + 30, y + 10, { steps: 4 });
    for (const [n, sel] of [["03-drag-remove-bin", ".droptarget.bin"], ["04-drag-remove-column", "#side"]]) { const [tx, ty] = await centre(sel); await page.mouse.move(tx, ty, { steps: 6 }); await wait(150); await h.shot(`${n}-${w}`); }
    const c = await page.locator("#view").boundingBox(); await page.mouse.move(c.x + c.width / 2, c.y + c.height / 2, { steps: 6 }); await page.mouse.up(); await wait(300);
    await page.keyboard.press("Control+z"); await wait(300); await page.keyboard.press("v");
  }
  await h.size(1920, 1080);
}

// =================================================================== 3. the picker moves aside at 1366
await h.size(1366, 768);
await h.open("seven-cranes");
for (const kind of ["puzzle", "relic", "safe"]) {
  await E(`const b = s.baseAt(); a.app.view.fit && a.app.view.fit(); const p = await import("/static/js/picker.js"); p.dropKind(arg, b.x - 60, b.z + 20, null);`, kind); await wait(500);
  const rows = await page.evaluate(() => [...document.querySelectorAll('.picker .pk-row[data-pk^="m:"]')].map((r) => r.dataset.id));
  let covered = 0, dropCovered = 0;
  for (const id of rows) {
    const loc = page.locator(`.picker .pk-row[data-id="${id}"]`); await loc.scrollIntoViewIfNeeded().catch(() => {});
    await loc.hover().catch(() => {}); await wait(60);
    const r = await E(`const p = s.place(arg); const v = document.getElementById("view").getBoundingClientRect(); const [x, y] = a.app.view.toScreen(p.x, p.z); const b = document.querySelector(".picker").getBoundingClientRect();
      const st = (await import("/static/js/picker.js")).pickerState(); const [dx, dy] = a.app.view.toScreen(st.x, st.z);
      const inB = (X, Y) => X > b.left && X < b.right && Y > b.top && Y < b.bottom;
      return { cov: x > 0 && y > 0 && x < v.width && y < v.height && inB(v.left + x, v.top + y), drop: inB(v.left + dx, v.top + dy) };`, id);
    covered += r.cov ? 1 : 0; dropCovered += r.drop ? 1 : 0;
  }
  check(`1366: the ${kind} picker never covers the object a hovered ALREADY PLACED row points at, nor the drop point`, rows.length > 0 && covered === 0 && dropCovered === 0, `${rows.length} rows, covered ${covered}, drop covered ${dropCovered}`);
  if (kind === "puzzle" && SHOTS) await h.shot("06-picker-moved-aside-1366");
  await page.keyboard.press("Escape"); await wait(200);
}
await h.size(1920, 1080);

// =================================================================== 4. a level over the editor's crane limit
await h.open("many-cranes");
{
  const r = await E(`return { n: c.addedCraneCount(), listed: S.base.meta.objects.filter((o) => o.added).length, iss: S.derived.issues.filter((x) => /added cranes/.test(x.what)).map((x) => [x.level, x.what, x.why]) }`);
  const toast = await page.evaluate(() => document.getElementById("toast").innerText);
  check("a level with 33 added cranes keeps all 33 (none dropped on load)", r.n === 33 && r.listed === 33, JSON.stringify([r.n, r.listed]));
  check("  Validation warns it is over the editor's limit of 32, and what that stops", r.iss.length === 1 && r.iss[0][0] === "warning" && /editor's limit of 32/.test(r.iss[0][1]) && /Export world and Share/.test(r.iss[0][2]), JSON.stringify(r.iss));
  check("  the same words show when it opens", /more than the editor's limit of 32/.test(toast), toast.slice(0, 100));
  const refused = await E(`const sel = await import("/static/js/tools/select.js"); let msg = null; const id = sel.addCraneAt(S.base.x0 + 300, S.base.z0 + 300, { onRefuse: (m) => { msg = m; } }); return [id, msg, c.addedCraneCount()];`);
  check("  adding one more is refused in the editor's words; still 33", refused[0] === null && /editor allows at most 32/.test(refused[1]) && refused[2] === 33, JSON.stringify(refused));
  if (SHOTS) { await page.keyboard.press("k"); await wait(400); await shots("07-over-crane-limit-validation"); await page.keyboard.press("v"); }
}

// =================================================================== 5. the build window's colour (made-up progress, no build)
await h.open("four-piles");
const nErr = h.errors.length;
{
  let frac = 0, run = true, release = null;
  await page.route(/\/api\/build\/progress/, (r) => r.fulfill({ status: 200, contentType: "application/json",
    body: JSON.stringify(run ? { running: true, level: "four-piles", step: "Pouring the scrap", fraction: frac, remaining: 400 * (1 - frac), estimate: 400, planned: 400, basis: "last build" } : { running: false }) }));
  await page.unroute(/\/api\/.*(build|install|restore)/).catch(() => {});
  await page.route(/\/api\/.*(install|restore)/, (r) => r.request().method() === "GET" ? r.continue() : r.abort());
  await page.route(/\/api\/levels\/[^/]+\/build$/, (r) => new Promise((ok) => { release = () => { r.abort(); ok(); }; }));
  page.evaluate(() => window.__editor.commands.build()).catch(() => {});
  await page.waitForFunction(() => /^Building/.test(document.getElementById("modal-title").textContent), null, { timeout: 30000 });
  const dust = () => page.evaluate(() => +getComputedStyle(document.querySelector(".bscene")).getPropertyValue("--dust"));
  await wait(600); const d0 = await dust();
  frac = 0.5; await wait(2200); const d50 = await dust();
  frac = 0.3; await wait(2000); const d30 = await dust();
  check("build window: the dust lifts with the share done the build reports (all dust at 0, half at 50 %)", Math.abs(d0 - 1) < 0.02 && Math.abs(d50 - 0.5) < 0.05, JSON.stringify([d0, d50]));
  check("  and never comes back when the share reported falls (as the dashes)", d30 <= d50 + 1e-6, JSON.stringify([d50, d30]));
  const look = await page.evaluate(() => ({ box: document.querySelector("#modal .modal-box").className, anim: getComputedStyle(document.querySelector(".bscene .bs-clouds")).animationName, tr: getComputedStyle(document.querySelector(".bscene .bs-dust")).transitionDuration }));
  check("  the clouds drift (a long stage does not look frozen) and the dust fades, not flashes", look.anim === "bs-drift" && parseFloat(look.tr) >= 1, JSON.stringify(look));
  await page.emulateMedia({ reducedMotion: "reduce" }); frac = 0.62; await wait(2000);
  const rm = await page.evaluate(() => ({ anim: getComputedStyle(document.querySelector(".bscene .bs-clouds")).animationName, tr: getComputedStyle(document.querySelector(".bscene .bs-dust")).transitionDuration, d: +getComputedStyle(document.querySelector(".bscene")).getPropertyValue("--dust") }));
  check("  reduced motion: the clouds stand still and the dust steps with the segments (no fade)", rm.anim === "none" && parseFloat(rm.tr) === 0 && Math.abs(rm.d - 0.4) < 0.01, JSON.stringify(rm));
  await page.emulateMedia({ reducedMotion: "no-preference" });
  run = false; release();
  await page.waitForFunction(() => /^The build/.test(document.getElementById("modal-title").textContent), null, { timeout: 30000 });
  await wait(300);
  const failed = await page.evaluate(() => { const s = document.querySelector("#modal .bscene"); return s && { cls: s.className, filter: getComputedStyle(s).filter, dust: +getComputedStyle(s).getPropertyValue("--dust") }; });
  check("a failed build: the scene is grey under all its dust (nothing reads as nearly done)", failed && /failed/.test(failed.cls) && /grayscale/.test(failed.filter) && failed.dust === 1, JSON.stringify(failed));
  await page.click('#modal-actions button:text-is("Close")'); await wait(300);
  check("the build report and the install window are not given the scene (code: only the build, cancelled and failure windows add it)", await page.evaluate(async () => { const t = await (await fetch("/static/js/main.js")).text(); return (t.match(/cls: "wait scene"/g) || []).length === 3 && /cls: "wait report"/.test(t); }));
}

// the build request this section cut off in the page is the one console error it expects
h.errors.splice(nErr, h.errors.length - nErr, ...h.errors.slice(nErr).filter((e) => !/ERR_FAILED/.test(e)));

// =================================================================== 6. keyboard, screen reader, 1366
await h.size(1366, 768);
await h.open("seven-cranes");
const audit = () => page.evaluate(() => {
  const vis = (e) => e.getClientRects().length && getComputedStyle(e).visibility !== "hidden";
  const ctrls = [...document.querySelectorAll("button, [role=button], a[href], input, select, [role=menuitem], [role=menuitemcheckbox], [role=tab], summary, [tabindex='0']")].filter(vis);
  const textName = (e) => (e.textContent || "").replace(/[\s×▾▸▼↶↷⋮?+\-●▲]/g, "");
  return {
    noName: ctrls.filter((e) => !e.getAttribute("aria-label") && !e.getAttribute("aria-labelledby") && textName(e).length <= 1 && !e.labels?.length && !e.placeholder).map((e) => e.outerHTML.slice(0, 90)),
    over: document.documentElement.scrollWidth > document.documentElement.clientWidth,
    clipped: [...document.querySelectorAll("#menubar *, #side *, #toolbar *, .picker *, .dd-menu *, #modal *")].filter(vis).filter((e) => { const cs = getComputedStyle(e); return e.scrollWidth > e.clientWidth + 1 && /hidden|clip/.test(cs.overflowX) && cs.textOverflow !== "ellipsis" && e.clientWidth > 0; }).map((e) => `${e.tagName}.${e.className}`),
  };
});
const states = [["nothing selected", ""], ["crane", "a.select('crane:Machine_Crane (1)')"], ["building", `a.select('${ids.building}')`], ["base", "a.select('base')"],
  ["Objects", "a.select(null); document.getElementById('tab-objects').click()"], ["picker", `a.select(null); (await import('/static/js/picker.js')).dropKind('crane', S.view.cx, S.view.cz, null)`],
  ...["terrain", "sculpt", "road", "pour", "physics", "measure", "validate", "settings"].map((t) => [`tool ${t}`, `(await import('/static/js/picker.js')).closePicker(); a.setTool('${t}')`])];
for (const [n, js] of states) {
  if (js) await E(js); await wait(450);
  const r = await audit();
  check(`1366, ${n}: every control has an accessible name; no horizontal scroll; nothing clipped`, !r.noName.length && !r.over && !r.clipped.length, JSON.stringify(r).slice(0, 300));
}
await E("a.setTool('select')"); await wait(300);
check("tool buttons: the tool's name, its key and the current tool pressed", await page.evaluate(() => { const b = document.querySelector('.tool[data-tool="sculpt"]'), v = document.querySelector('.tool[data-tool="select"]'); return b.getAttribute("aria-label") === "Sculpt" && b.getAttribute("aria-keyshortcuts") === "B" && v.getAttribute("aria-pressed") === "true" && b.getAttribute("aria-pressed") === "false"; }));
check("tabs: role tab with aria-selected; disclosure buttons carry aria-expanded", await page.evaluate(() => [...document.querySelectorAll("[role=tab]")].every((t) => ["true", "false"].includes(t.getAttribute("aria-selected")))
  && ["#mb-level", "#layers-btn"].every((s) => document.querySelector(s).hasAttribute("aria-expanded"))));
// the focus order: top bar, tools, Layers, tabs, the panel
{
  await page.mouse.click(2, 2); await page.evaluate(() => document.activeElement.blur());
  const order = [];
  for (let i = 0; i < 30; i++) { await page.keyboard.press("Tab"); order.push(await page.evaluate(() => { const a = document.activeElement; return a.id || a.dataset.tool || a.dataset.cmd || a.className || a.tagName; })); }
  const at = (x) => order.indexOf(x);
  check("Tab order: top bar (Level, Save, ..., Build), then the tools, Layers, then the side column's tabs", at("mb-level") >= 0 && at("mb-level") < at("select") && at("select") < at("layers-btn") && at("layers-btn") < at("tab-tool"), order.join(" > "));
  const ring = await page.evaluate(() => { const b = document.querySelector('.tool[data-tool="sculpt"]'); b.focus(); const cs = getComputedStyle(b, null); return [cs.outlineStyle, cs.outlineWidth, document.querySelector(':focus-visible') === b]; });
  check("a visible focus ring on the dark surface (2 px yellow outline)", ring[0] === "solid" && parseFloat(ring[1]) >= 2, JSON.stringify(ring));
}
// Esc closes the innermost thing
{
  await E("a.select('crane:Machine_Crane (1)')"); await wait(300); await h.offMap();
  await page.keyboard.press("Shift+F10"); await wait(250); await page.keyboard.press("Escape"); await wait(150);
  const a1 = [!!(await menu()), await E("return S.selection")];
  await E(`(await import('/static/js/picker.js')).dropKind('puzzle', S.view.cx, S.view.cz, null)`); await wait(300); await page.keyboard.press("Escape"); await wait(150);
  const a2 = [await page.evaluate(() => !!document.querySelector(".picker")), await E("return S.selection")];
  await page.keyboard.press("Escape"); await wait(150);
  const a3 = await E("return S.selection");
  await page.click("#layers-btn"); await wait(200); await page.keyboard.press("Escape"); await wait(150);
  const a4 = await page.evaluate(() => document.getElementById("layers").hidden);
  await page.click("#mb-level"); await wait(150); await page.keyboard.press("Escape"); await wait(150);
  const a5 = await page.evaluate(() => [document.getElementById("m-level").hidden, document.activeElement.id]);
  check("Esc closes the innermost thing: menu, then picker, then the selection; the Layers drawer; a top bar menu (focus back on its button)",
    !a1[0] && a1[1] === "crane:Machine_Crane (1)" && !a2[0] && a2[1] === "crane:Machine_Crane (1)" && a3 === null && a4 && a5[0] && a5[1] === "mb-level", JSON.stringify([a1, a2, a3, a4, a5]));
}
check("colour is never the only signal: problem marks have shapes, the remove item has words, drop targets have words", await page.evaluate(async () => {
  const t = await (await fetch("/static/js/objectlist.js")).text(), d = await (await fetch("/static/js/droptarget.js")).text();
  return /"●" : "▲"/.test(t) && /Put away/.test(d) && /Delete/.test(d);
}));
await h.finish(`${OUT}/results.txt`);
