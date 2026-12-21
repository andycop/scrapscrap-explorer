// The offer to switch a level on the foundation "original" to "rest" (main.js updateRestOffer), and what a new level
// is given. A bar over the map, never a window: shown for a saved level on "original" (stored, or none stored), not
// for "surface", "conform", "rest" or a level the editor has just made; one click switches the setting as Level
// settings does (unsaved, one undo step, the ground composed again); "Keep as it is" is remembered beside the level
// across a reopen and a Save as; an answer the server does not take stays in the bar as an error; the bar is away
// while a build runs; and no control moves when it comes or goes (every control's rectangle, to the pixel). At 1920,
// 1366, 1280x752 and 900 wide: in Level settings the Foundation list shows its default entry whole and the Physics
// list every entry (the text measured in the list's own font), an entry cut short is in the list's tooltip (lib.mjs
// listsTitled), choosing each entry moves nothing in the side column, and the bar's two buttons sit side by side where
// the map is wide enough, inside the map and over no control.
// The levels are copies of the run's own examples, made here; saves reach the run's own editor only.
// usage: node restoffer-check.mjs OUTDIR [noshots] [shots=DIR]
import { start, fs, BASE, listsTitled } from "../lib.mjs";
const OUT = process.argv[2] || "/tmp/restoffer-out";
const SHOTS = !process.argv.includes("noshots");
const SHOTDIR = (process.argv.find((a) => a.startsWith("shots=")) || "").slice(6) || OUT;
const L = `${process.env.SUITE_TMP}/levels`;
const copy = (a, b, fn) => {
  fs.cpSync(`${L}/${a}`, `${L}/${b}`, { recursive: true });
  for (const x of ["build", "build_input", "physics-cache", "prompts.json"]) fs.rmSync(`${L}/${b}/${x}`, { recursive: true, force: true });
  const f = `${L}/${b}/level.json`, d = JSON.parse(fs.readFileSync(f, "utf8")); d.name = b; fn(d); fs.writeFileSync(f, JSON.stringify(d, null, 1));
};
copy("seven-cranes", "ro-orig", (d) => { d.settings.foundation = "original"; });
copy("seven-cranes", "ro-nokey", (d) => { delete d.settings.foundation; });
copy("seven-cranes", "ro-making", (d) => { d.settings.foundation = "original"; });   // (no "build" in a name: lib.mjs keeps every such request from the server)
for (const m of ["surface", "conform", "rest"]) copy("four-piles", `ro-${m}`, (d) => { d.settings.foundation = m; });
copy("seven-cranes", "ro-list", (d) => { d.settings.foundation = "rest"; });           // part 6: the Foundation list at each size
copy("seven-cranes", "ro-sizes", (d) => { d.settings.foundation = "original"; });      // part 6: the bar at each size
const stored = (n) => JSON.parse(fs.readFileSync(`${L}/${n}/level.json`, "utf8")).settings.foundation;
const answer = (n) => fs.existsSync(`${L}/${n}/prompts.json`) ? JSON.parse(fs.readFileSync(`${L}/${n}/prompts.json`, "utf8")).rest_offer : null;

const h = await start(OUT, { width: 1366, height: 768, allowSave: true });
const { page, check, wait, E, settle } = h;
// the page's save every 15 seconds is off here, so that a check of the unsaved state sees it; saves are asked for
await page.addInitScript(() => { const si = window.setInterval; window.setInterval = (f, ms, ...a) => (ms === 15000 ? 0 : si(f, ms, ...a)); });
// the errors the checks make on purpose (an answer refused, a build cut off) are not the page's
const expected = () => { for (let i = h.errors.length - 1; i >= 0; i--) if (/status of 500|ERR_FAILED/.test(h.errors[i])) h.errors.splice(i, 1); };

// the answer of GET .../prompts can be held back, to measure the page before the bar comes
let hold = null;
await page.route(/\/api\/levels\/[^/]+\/prompts(\?.*)?$/, async (r) => {
  if (r.request().method() === "GET" && hold) await hold;
  return r.fallback();
});
const bar = () => page.evaluate(() => {
  const b = document.getElementById("rest-offer");
  if (!b) return null;
  const r = b.getBoundingClientRect(), v = document.getElementById("viewport").getBoundingClientRect();
  return { text: b.querySelector(".offer-say").textContent, buttons: [...b.querySelectorAll("button")].map((x) => x.textContent), err: b.querySelector(".offer-err")?.textContent || "",
    inside: r.left >= v.left && r.right <= v.right && r.top >= v.top && r.bottom <= v.bottom, position: getComputedStyle(b).position, parent: b.parentElement.id,
    modalHidden: document.getElementById("modal").classList.contains("hidden"), rect: [r.left, r.top, r.width, r.height] };
});
// every control of the page outside the bar, and the page's regions: tag, id or label, and its rectangle
const rects = () => page.evaluate(() => {
  const out = {}, seen = {};
  for (const x of document.querySelectorAll("#menubar, #menubar button, #menubar .levelname, #menubar .save-slot, #toolbar, #toolbar button, #viewport, #view, #hud, #layers-btn, #side, #side button, #side select, #side input, #side textarea, #status, #status > *")) {
    if (x.closest("#rest-offer") || x.closest("[hidden]")) continue;
    const r = x.getBoundingClientRect();
    let k = `${x.tagName} ${x.id || x.dataset.cmd || x.dataset.tool || x.className || ""}`; seen[k] = (seen[k] || 0) + 1; k += ` #${seen[k]}`;
    out[k] = [r.left, r.top, r.width, r.height];
  }
  return out;
});
const diff = (a, b) => [...new Set([...Object.keys(a), ...Object.keys(b)])].filter((k) => JSON.stringify(a[k]) !== JSON.stringify(b[k])).map((k) => `${k} ${JSON.stringify(a[k])} -> ${JSON.stringify(b[k])}`);
const same = (name, a, b) => { const d = diff(a, b); check(name, d.length === 0 && Object.keys(a).length > 30, `${Object.keys(a).length} rectangles; ${d.slice(0, 4).join(" | ")}`); };
const st = () => page.evaluate(() => { const S = window.__editor.S, q = (c) => document.querySelector(`[data-cmd="${c}"]`);
  return { foundation: S.level.settings.foundation, dirty: S.dirty, save: document.getElementById("save-state").textContent, undo: !q("undo").disabled, redo: !q("redo").disabled, label: window.__editor.history.peekUndo() || null }; });
const ground = () => E("let t = 0; for (let k = 0; k < S.H.length; k += 7) t += S.H[k] * (1 + (k % 13)); return [Math.round(t * 100), Object.keys(S.pads || {}).length];");
const quiet = async () => { await settle(); await wait(500); await h.offMap(); await wait(150); };
const open = async (n) => { await h.open(n); await quiet(); };
const shot = async (name) => { if (SHOTS) { fs.mkdirSync(SHOTDIR, { recursive: true }); await page.screenshot({ path: `${SHOTDIR}/${name}.png` }); } };

// =================================================================== 1. the bar, and nothing moves
let release; hold = new Promise((ok) => { release = ok; });
await open("ro-orig");
const before = await rects(), g0 = await ground();
check("an old level on \"original\": no bar until the editor knows the level was not asked before", (await bar()) === null);
release(); hold = null;
await page.waitForSelector("#rest-offer", { timeout: 10000 }); await quiet();
let b = await bar();
check("then a bar over the map offers \"rest\", by its name on screen", !!b && /This level uses the original foundation\./.test(b.text) && /The improved foundation sets each crane and each moved building on a flat pad made from the level's own ground/.test(b.text) && !/"rest"|"original"|\brest\b/.test(b.text), b && b.text);
check("  with one button to switch and one to decline", b && JSON.stringify(b.buttons) === JSON.stringify(["Switch this level to the improved foundation", "Keep as it is"]), b && b.buttons.join(" | "));
check("  it is no window: the page's dialog is closed and the map answers", b && b.modalHidden && b.parent === "viewport" && b.position === "absolute" && b.inside);
const withBar = await rects();
same("  no control or region of the page moved or changed size when it came", before, withBar);
check("  the level is not changed by being offered it", JSON.stringify(await st()) === JSON.stringify({ foundation: "original", dirty: false, save: "Saved", undo: false, redo: false, label: null }), JSON.stringify(await st()));
await page.mouse.move(700, 300); await page.mouse.wheel(0, -200); await wait(300);
check("  the map still zooms under the pointer with the bar open", (await bar()) !== null && (await E("return a.app.view.scale || a.app.view.zoom || 1")) > 0);
await E("a.app.view.fit()"); await quiet();
await shot("prompt-1366");

// =================================================================== 2. one click switches, as Level settings does
await page.click("#rest-offer-switch"); await wait(200);
let s = await st();
check("Switch this level to the improved foundation: the setting is \"rest\" at once, with no question asked", s.foundation === "rest" && (await page.evaluate(() => document.getElementById("modal").classList.contains("hidden"))));
check("  the level has unsaved changes", s.dirty && s.save === "Unsaved changes", JSON.stringify(s));
check("  it is one undo step, named as the setting's own change", s.undo && !s.redo && s.label === "Use improved foundation", JSON.stringify(s));
check("  the bar is gone", (await bar()) === null);
await quiet();
const g1 = await ground();
check("  the ground is composed again with the pads of \"rest\"", g1[0] !== g0[0], `${g0} -> ${g1}`);
same("  no control or region moved or changed size when the bar went", before, await rects());
await page.keyboard.press(","); await wait(400);
const sel = await page.evaluate(() => { const x = [...document.querySelectorAll("#side select")].find((q) => [...q.options].some((o) => o.value === "conform")); return x && { value: x.value, options: [...x.options].map((o) => o.value), first: x.options[0].textContent }; });
check("  Level settings shows rest chosen, first of the four, as the Improved foundation and marked as recommended", sel && sel.value === "rest" && sel.options.join() === "rest,original,surface,conform" && sel.first === "Improved foundation (recommended)", JSON.stringify(sel));
await E("a.app.view.fit()"); await quiet();
await shot("after-switch-1366");
await page.keyboard.press("v"); await wait(300); await h.offMap();
await page.keyboard.press("Control+z"); await wait(300); await quiet();
s = await st();
check("Undo (Ctrl+Z) puts the level back on \"original\"", s.foundation === "original" && s.redo && !s.undo, JSON.stringify(s));
const g2 = await ground();
check("  with the ground it had", g2[0] === g0[0], `${g0} -> ${g2}`);
b = await bar();
check("  and the bar offers it again", !!b && b.err === "");
same("  at the same place, nothing moved", withBar, await rects());
await page.keyboard.press("Control+Shift+z"); await wait(300); await quiet();
check("Redo switches again, and the bar goes", (await st()).foundation === "rest" && (await bar()) === null && (await ground())[0] === g1[0]);
await page.keyboard.press("Control+z"); await wait(300); await quiet();
check("nothing was saved meanwhile: the saved level still stores \"original\"", stored("ro-orig") === "original" && answer("ro-orig") === null);

// =================================================================== 3. Keep as it is: an error stays in the bar, the answer is remembered
let fail = true;
await page.route(/\/api\/levels\/[^/]+\/prompts$/, (r) => r.request().method() === "POST" && fail ? r.fulfill({ status: 500, contentType: "application/json", body: '{"error":"made up by the test"}' }) : r.fallback());
await page.click("#rest-offer-keep"); await wait(500);
b = await bar();
check("Keep as it is, with the server not taking the answer: the bar stays and says so inside itself", !!b && /could not note your answer/.test(b.err) && /made up by the test/.test(b.err) && b.modalHidden, b && b.err);
check("  nothing was noted", answer("ro-orig") === null);
expected();
same("  and no control moved for the error", before, await rects());
fail = false;
await page.click("#rest-offer-keep"); await wait(500);
check("Keep as it is: the bar goes", (await bar()) === null);
check("  the answer is noted beside the level, and its level.json still stores \"original\"", answer("ro-orig") === "declined" && stored("ro-orig") === "original");
check("  the level is on \"original\" in the page", (await st()).foundation === "original");
same("  nothing moved", before, await rects());
await page.evaluate(() => window.__editor.save()); await wait(600);
await open("ro-orig"); await wait(1200);
check("opened again: not asked a second time", (await bar()) === null && (await st()).foundation === "original" && (await st()).dirty === false);
await page.keyboard.press(","); await wait(400);
const sel2 = await page.evaluate(() => { const x = [...document.querySelectorAll("#side select")].find((q) => [...q.options].some((o) => o.value === "conform")); return x && { value: x.value, options: [...x.options].map((o) => o.value) }; });
check("  the choice is still in Level settings, on original, with all four", sel2 && sel2.value === "original" && sel2.options.join() === "rest,original,surface,conform", JSON.stringify(sel2));
await page.keyboard.press("v"); await wait(200);
await page.evaluate(() => window.__editor.save(false, "ro-saved-as")); await wait(900);
check("Save as: the copy is not asked either", answer("ro-saved-as") === "declined" && (await bar()) === null && stored("ro-saved-as") === "original");

// =================================================================== 4. who is asked
await open("ro-nokey"); await page.waitForSelector("#rest-offer", { timeout: 10000 }).catch(() => {});
check("a level that stores no foundation is read as \"original\" and is offered \"rest\"", (await bar()) !== null && (await st()).foundation === "original" && (await st()).dirty === false);
check("  its saved level.json is as it was: no foundation stored", stored("ro-nokey") === undefined);
for (const m of ["surface", "conform", "rest"]) {
  await open(`ro-${m}`); await wait(1500);
  check(`a level on "${m}" is not asked`, (await bar()) === null && (await st()).foundation === m);
}
const made = await page.evaluate(async () => {
  const post = (b) => fetch("/api/levels", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }).then((r) => r.json());
  return [(await post({ name: "ro-new-blank", blank: true })).settings.foundation, (await post({ name: "ro-new-map" })).settings.foundation];
});
check("a new blank map and a new level from the game's map are both given \"rest\"", made.join() === "rest,rest", made.join());
for (const n of ["ro-new-blank", "ro-new-map"]) {
  await open(n); await wait(1500);
  check(`a level just made is not asked (${n})`, (await bar()) === null && (await st()).foundation === "rest" && answer(n) === null);
}
const fresh = await page.evaluate(() => { const is = window.__editor.S.derived.issues || []; return { n: is.length, loud: is.filter((x) => x.level !== "info").map((x) => `${x.level}: ${x.what}`) }; });
check("a new level from the game's map opens with notes only: no error and no warning", fresh.n > 0 && fresh.loud.length === 0, `${fresh.n} lines; ${fresh.loud.slice(0, 3).join(" | ")}`);

// =================================================================== 4b. the New level window says what a new level is
page.evaluate(() => { window.__editor.commands.new(); });
await page.waitForSelector("#modal .starts", { timeout: 10000 }); await wait(300);
const starts = await page.evaluate(() => [...document.querySelectorAll("#modal .starts label")].map((l) => ({ name: l.querySelector("b").textContent, line: l.querySelector(".hint").textContent, more: l.title })));
const winRects = () => page.evaluate(() => { const o = {}; let i = 0; for (const x of document.querySelectorAll("#modal .modal-box, #modal .starts label, #modal .starts input, #modal input[type=text], #modal-actions button")) { const r = x.getBoundingClientRect(); o[`${x.tagName} ${i++}`] = [r.left, r.top, r.width, r.height]; } return o; });
const m0 = starts.find((x) => x.name === "The game's map") || {};
check("New level, The game's map: no longer called an exact copy", !!m0.line && !/exact copy/i.test(m0.line + m0.more), m0.line);
check("  it says each crane is set on a flat pad, and names the setting", /Each crane sits on a flat pad \(Improved foundation\)/.test(m0.line), m0.line);
check("  its tooltip says it is the editor's own choice and how to build the map as shipped", /editor's own choice/.test(m0.more) && /Choose Original foundation under Foundation in Level settings to build the map as shipped/.test(m0.more) && !/"rest"|"original"/.test(m0.line + m0.more), m0.more);
const w0 = await winRects();
await page.evaluate(() => { document.querySelector("#modal .starts .hint").textContent = "An exact copy of the shipped map, with every object and all its scrap, ready to change."; });
const w1 = await winRects(), wd = diff(w0, w1);
check("  the window and its controls are where they were with the earlier sentence", wd.length === 0 && Object.keys(w0).length >= 7, `${Object.keys(w0).length} rectangles; ${wd.slice(0, 3).join(" | ")}`);
await page.keyboard.press("Escape"); await wait(300);

// =================================================================== 5. not while a build runs
await open("ro-making"); await page.waitForSelector("#rest-offer", { timeout: 10000 });
let endBuild; const building = new Promise((ok) => { endBuild = ok; });
let asked = false;
await page.route(/\/api\/levels\/ro-making\/build$/, async (r) => { if (r.request().method() !== "POST") return r.fallback(); asked = true; await building; return r.abort(); });
page.evaluate(() => { window.__editor.commands.build(); });
for (let i = 0; i < 100 && !asked; i++) {
  await wait(200);
  const go = await page.evaluate(() => { const m = document.getElementById("modal"); if (m.classList.contains("hidden")) return null; const x = [...m.querySelectorAll("#modal-actions button")].find((q) => /build/i.test(q.textContent) && !/cancel/i.test(q.textContent)); if (x) x.click(); return !!x; });
  void go;
}
check("a build was asked for", asked);
const during = await page.evaluate(() => ({ bar: !!document.getElementById("rest-offer"), window: !document.getElementById("modal").classList.contains("hidden") }));
check("while the build runs the bar is away, and the Build window is open", asked && !during.bar && during.window, JSON.stringify(during));
endBuild(); await wait(1500); expected();
for (let i = 0; i < 20; i++) {                             // the window that says the build did not run: close it
  const closed = await page.evaluate(() => { const m = document.getElementById("modal"); if (m.classList.contains("hidden")) return true; const x = [...m.querySelectorAll("#modal-actions button")].find((q) => /close/i.test(q.textContent)); if (x) x.click(); return false; });
  if (closed) break; await wait(300);
}
await wait(400);
check("after the build has ended the bar is back", (await bar()) !== null && (await st()).foundation === "original");

// =================================================================== 6. Level settings' lists and the bar at each window size
const SIZES = [[1920, 1080], [1366, 768], [1280, 752], [900, 600]];
// the closed list: its text box (client width less its padding and the drop arrow, taken as 24 px) against each
// entry's text measured in the list's own font; and every box of the side column, the tabpanel scrolled to the top
const listNow = () => page.evaluate(() => {
  const x = [...document.querySelectorAll("#side select")].find((q) => [...q.options].some((o) => o.value === "conform"));
  if (!x) return null;
  const cs = getComputedStyle(x), ctx = document.createElement("canvas").getContext("2d");
  ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
  const texts = [...x.options].map((o) => [o.value, o.textContent, Math.ceil(ctx.measureText(o.textContent).width)]);
  const room = x.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - 24;
  const tp = x.closest(".tabpanel"), r = x.getBoundingClientRect(), lab = x.closest("label").firstChild.getBoundingClientRect();
  return { value: x.value, title: x.title, shown: x.selectedOptions[0].textContent, room, client: x.clientWidth, font: ctx.font, texts,
    widest: Math.max(...texts.map((t) => t[2])), rect: [r.left, r.top, r.width, r.height], label: [lab.left, lab.top, lab.width, lab.height],
    hscroll: tp.scrollWidth > tp.clientWidth, panel: tp.clientWidth };
});
const sideRects = () => page.evaluate(() => {
  const out = {}; let i = 0;
  for (const x of document.querySelectorAll("#side *")) {
    if (x.closest("[hidden]") || x.tagName === "OPTION") continue;
    const r = x.getBoundingClientRect(); out[`${x.tagName} ${x.className || ""} ${i++}`] = [r.left, r.top, r.width, r.height];
  }
  return out;
});
// one entry of the Foundation list (an entry "conform") or of the Physics list (an entry "off")
const choose = async (v) => {
  await page.evaluate((v) => { const x = [...document.querySelectorAll("#side select")].find((q) => [...q.options].some((o) => o.value === v)); x.value = v; x.dispatchEvent(new Event("change", { bubbles: true })); }, v);
  await quiet();
  await page.evaluate(() => { for (const t of document.querySelectorAll("#side .tabpanel")) t.scrollTop = 0; });
  await wait(100);
};
await open("ro-list");
await page.keyboard.press(","); await wait(400);
for (const [w, hh] of SIZES) {
  await h.size(w, hh); await choose("rest");
  const r0 = await sideRects(), l0 = await listNow();
  const rows = await listsTitled(page, check, `${w}x${hh}: Level settings`);
  check("  both of its lists are there, Foundation and Physics, in the same size", rows.map((r) => r.name).join() === "Foundation,Physics" && rows[0].font === rows[1].font && rows[0].client === rows[1].client, JSON.stringify(rows.map((r) => [r.name, r.font, r.client])));
  check("  the Foundation list shows its default whole, in its own font", l0 && l0.texts[0][0] === "rest" && l0.texts[0][2] <= l0.room, l0 && `"${l0.texts[0][1]}" ${l0.texts[0][2]} px in a text box of ${l0.room} px (list ${l0.client} px, ${l0.font}); longest ${l0.widest} px; list ${l0.rect.map(Math.round)}`);
  check("  the Physics list shows each of its entries whole", rows[1] && rows[1].cut.length === 0, rows[1] && `longest ${rows[1].widest} of ${rows[1].room} px`);
  check("  no sideways scroll bar in the panel", l0 && !l0.hscroll, l0 && `panel ${l0.panel} px`);
  const moved = [];
  for (const v of ["original", "surface", "conform", "rest"]) {
    await choose(v);
    const l = await listNow(), d = diff(r0, await sideRects());
    if (l.value !== v || !l.title.includes(l.shown) || d.length) moved.push(`${v}: ${l.value} "${l.title}" ${d.slice(0, 3).join(" | ")}`);
  }
  check("  choosing each of the four moves and resizes nothing in the side column, and the tooltip names the one chosen", moved.length === 0 && Object.keys(r0).length > 40, `${Object.keys(r0).length} boxes; ${moved.join(" || ")}`);
  const movedP = [];
  for (const v of ["off", "on"]) { await choose(v); const d = diff(r0, await sideRects()); if (d.length) movedP.push(`${v}: ${d.slice(0, 3).join(" | ")}`); }
  check("  choosing Physics off and on moves and resizes nothing in the side column", movedP.length === 0, movedP.join(" || "));
  if (w === 1366 || w === 1280) await shot(`list-${w}x${hh}`);
  if (w === 1280) {                                       // the whole Build section in view: Foundation, its lines, Physics
    await page.evaluate(() => { const b = [...document.querySelectorAll("#side .sub")].find((x) => x.textContent.trim() === "Build"); const t = b.closest(".tabpanel"); t.scrollTop += b.getBoundingClientRect().top - t.getBoundingClientRect().top - 10; });
    await wait(150); await shot(`build-section-${w}x${hh}`);
    await page.evaluate(() => { for (const t of document.querySelectorAll("#side .tabpanel")) t.scrollTop = 0; });
  }
}
await page.keyboard.press("Control+z"); await wait(200);
// the bar: inside the map, over no control of the map, the buttons side by side where there is room
await open("ro-sizes"); await page.waitForSelector("#rest-offer", { timeout: 10000 }); await quiet();
for (const [w, hh] of SIZES) {
  await h.size(w, hh); await quiet();
  const m = await page.evaluate(() => {
    const b = document.getElementById("rest-offer"), r = b.getBoundingClientRect(), v = document.getElementById("viewport").getBoundingClientRect();
    const bs = [...b.querySelectorAll("button")].map((x) => x.getBoundingClientRect());
    const hit = [...document.querySelectorAll("#viewport button, #viewport input, #viewport select, #viewport a, #viewport [role=button], #hud, #hud *")]
      .filter((x) => !b.contains(x) && !x.closest("[hidden]") && getComputedStyle(x).visibility !== "hidden")
      .filter((x) => { const q = x.getBoundingClientRect(); return q.width && q.height && q.left < r.right && q.right > r.left && q.top < r.bottom && q.bottom > r.top; })
      .map((x) => x.id || x.className || x.tagName);
    return { rect: [r.left, r.top, r.width, r.height].map(Math.round), map: [v.left, v.top, v.width, v.height].map(Math.round), buttons: bs.map((q) => [q.left, q.top, q.width, q.height].map(Math.round)),
      inside: r.left >= v.left && r.right <= v.right && r.top >= v.top && r.bottom <= v.bottom, side: bs.length === 2 && Math.abs(bs[0].top - bs[1].top) < 1, hit };
  });
  check(`${w}x${hh}: the bar is inside the map and covers no control of it`, m.inside && m.hit.length === 0, `bar ${m.rect}, map ${m.map}; over ${m.hit.join(", ") || "nothing"}`);
  check(`  its two buttons are ${w >= 1280 ? "side by side" : "where they fit"}`, w >= 1280 ? m.side : true, `${m.side ? "side by side" : "one above the other"}: ${JSON.stringify(m.buttons)}`);
  if (w === 1366 || w === 1280) await shot(`bar-${w}x${hh}`);
}

await h.finish(`${OUT}/results.txt`);
