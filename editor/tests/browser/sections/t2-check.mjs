// suite copy: the editor addresses, the browser and the run folder come from run.mjs (SUITE_*).
// Top bar menus and the one problem count (refresh tasks 2 and 3). Headless only, one browser.
// usage: node check.mjs OUTDIR [nocheck] [noshots]
// Needs the refreshed editor on 8791 and the pre-change editor (a7cd197, task 6) on 8792, each on its own COPY of the
// example levels, holding seven-cranes, compass-test, clear-test (a copy of compass-test, for Clear map and Undo clear),
// err-level (seven-cranes with a crane inside the base: one error) and the-long-level-name-for-the-top-bar-test (40
// characters: err-level with a second crane's pad out of reach: one error, one warning, notes). Never builds or installs:
// POSTs to build, install and restore are aborted, and their windows are only opened and cancelled.
import { require, chromium, CHROMIUM } from "../pw.mjs";
const fs = require("fs");
const OUT = process.argv[2]; fs.mkdirSync(OUT, { recursive: true });
const DO_CHECK = !process.argv.includes("nocheck"), DO_SHOTS = !process.argv.includes("noshots");
const NEW = process.env.SUITE_NEW, OLD = process.env.SUITE_OLD;
const LONG = "the-long-level-name-for-the-top-bar-test";
const PRE_INDEX = `${process.env.SUITE_OLD_DIR}/editor/static/index.html`;
const browser = await chromium.connect(require("fs").readFileSync(process.env.SUITE_WS, "utf8").trim());
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
const errors = { [NEW]: [], [OLD]: [] }, expected = [];
let cur = NEW;
page.on("pageerror", (e) => errors[cur].push("pageerror " + e.message));
page.on("console", (m) => { if (m.type() === "error" && !/\/grid\/physics(\?|$)/.test(m.location()?.url || "")) errors[cur].push("console " + m.text()); });
page.on("dialog", (d) => d.accept().catch(() => {}));
await page.route(/\/api\/.*(build|install|restore)/, (r) => r.request().method() === "GET" ? r.continue() : r.abort());

const results = [];
const check = (name, ok, extra = "") => { results.push([ok ? "PASS" : "FAIL", name, extra]); console.log(ok ? "PASS" : "FAIL", name, extra); };
const wait = (ms) => page.waitForTimeout(ms);
const settle = () => page.evaluate(async () => { const a = await import("/static/js/app.js"); await a.whenSettled(30000); });
async function openLevel(base, name) {
  cur = base;
  await page.goto(base + "/editor"); await page.evaluate((n) => localStorage.setItem("scrapedit.level", n), name);
  await page.goto(base + "/editor");
  await page.waitForFunction(async (n) => { const s = await import("/static/js/state.js"); return s.S.level && s.S.name === n; }, name, { timeout: 90000 });
  await settle(); await wait(900);
}
const S = (expr) => page.evaluate(`(async () => { const s = await import("/static/js/state.js"); const a = await import("/static/js/app.js"); const S = s.S, app = a.app; return ${expr}; })()`);
const modalTitle = () => page.evaluate(() => { const m = document.getElementById("modal"); return m.classList.contains("hidden") ? null : document.getElementById("modal-title").textContent; });
async function waitModal(ms = 8000) { const t0 = Date.now(); while (Date.now() - t0 < ms) { const t = await modalTitle(); if (t) return t; await wait(100); } return null; }
async function closeAnyModal() {
  for (let i = 0; i < 3 && await modalTitle(); i++) { await page.keyboard.press("Escape"); await wait(250); }
  if (await modalTitle()) await page.evaluate(async () => (await import("/static/js/ui.js")).closeModal());
  await wait(150);
}
const toastText = () => page.evaluate(() => document.getElementById("toast").textContent);
const blur = () => page.evaluate(() => document.activeElement && document.activeElement.blur && document.activeElement.blur());
const menuOf = (cmd) => page.evaluate((c) => { const b = document.querySelector(`[data-cmd="${c}"]`); const m = b && b.closest(".dd-menu"); return m ? m.id : null; }, cmd);
const openMenus = () => page.evaluate(() => [...document.querySelectorAll(".dd-menu")].filter((m) => !m.hidden).map((m) => m.id));
const focusInfo = () => page.evaluate(() => { const a = document.activeElement; return { id: a.id, cmd: a.dataset && a.dataset.cmd, text: (a.childNodes[0] && a.childNodes[0].textContent || "").trim(), menu: a.closest(".dd-menu") ? a.closest(".dd-menu").id : null }; });

// press a command the way a user reaches it: on the old page its button; on the new page its menu, then the item
async function act(base, cmd) {
  const sel = cmd.startsWith("#") || cmd.startsWith("a.") ? cmd : `[data-cmd="${cmd}"]`;
  if (base === NEW) {
    const m = await page.evaluate((s) => { const e = document.querySelector(s); const d = e && e.closest(".dd-menu"); return d ? d.id : null; }, sel);
    if (m) { await page.click(`#menubar [data-menu="${m}"]`); await wait(150); }
  }
  await page.click(sel);
}

// ---------------------------------------------------------------- every data-cmd of the old page, same effect on both
const PRE_CMDS = [...fs.readFileSync(PRE_INDEX, "utf8").matchAll(/data-cmd="([a-z]+)"/g)].map((m) => m[1]);
async function effect(base, cmd) {
  if (cmd === "importworld") {
    const fc = page.waitForEvent("filechooser", { timeout: 5000 }).then(() => "file chooser").catch(() => "none");
    await act(base, cmd); return await fc;
  }
  if (cmd === "save") { await act(base, cmd); await wait(1500); return (await toastText()).replace(/^Saved .*/, "Saved <level>"); }
  if (cmd === "fit") {
    await S("(S.view.scale *= 3, S.view.cx += 50, app.view.request(), 1)"); await wait(150);
    await act(base, cmd); await wait(150);
    const got = await S("[S.view.scale, S.view.cx, S.view.cz]");
    await S("(app.view.fit(), 1)");
    const want = await S("[S.view.scale, S.view.cx, S.view.cz]");
    return JSON.stringify(got) === JSON.stringify(want) ? "view fitted" : `not fitted ${got} vs ${want}`;
  }
  if (cmd === "undo" || cmd === "redo") {
    await S('(app.tools && 1)');
    await page.evaluate(async () => { const a = await import("/static/js/app.js"); a.setTool("select"); a.select("puzzle:Puzzle_CableMatch"); });
    await wait(200); await blur();
    const x0 = await S('s.place("puzzle:Puzzle_CableMatch").x');
    await page.keyboard.press("ArrowRight"); await wait(400);
    const x1 = await S('s.place("puzzle:Puzzle_CableMatch").x');
    await act(base, "undo"); await wait(400);
    const x2 = await S('s.place("puzzle:Puzzle_CableMatch").x');
    let x3 = null;
    if (cmd === "redo") { await act(base, "redo"); await wait(400); x3 = await S('s.place("puzzle:Puzzle_CableMatch").x'); await act(base, "undo"); await wait(300); }
    await page.evaluate(async () => (await import("/static/js/app.js")).select(null));
    return cmd === "undo" ? `moved ${(x1 - x0).toFixed(1)}, undo back ${Math.abs(x2 - x0) < 1e-6}` : `redo moved again ${Math.abs(x3 - x1) < 1e-6}`;
  }
  if (cmd === "undoclear") return null;      // separately, on clear-test
  const nErr = errors[base].length;
  await act(base, cmd);
  const t = await waitModal();
  await closeAnyModal();
  // the scratch copy is not paired with the level site, so Share's first request is refused with 409 on both pages;
  // the browser logs that as a failed resource, which is expected here
  if (cmd === "share") { const extra = errors[base].splice(nErr); expected.push(...extra.filter((x) => /409/.test(x)).map((x) => `${base === NEW ? "new" : "old"}: ${x}`)); errors[base].push(...extra.filter((x) => !/409/.test(x))); }
  return t ? `window "${t}"` : "no window";
}
async function undoClearFlow(base) {
  await openLevel(base, "clear-test");
  const hiddenBefore = await page.evaluate(() => document.querySelector('[data-cmd="undoclear"]').hidden);
  await act(base, "clearmap"); await waitModal();
  await page.click('#modal-actions button:has-text("Clear the map")');
  await page.waitForFunction(() => /^Cleared/.test(document.getElementById("toast").textContent), null, { timeout: 30000 });
  await page.waitForFunction(() => !document.querySelector('[data-cmd="undoclear"]').hidden, null, { timeout: 10000 }).catch(() => {});
  if (base === NEW) await page.keyboard.press("Escape");
  const shownAfter = await page.evaluate(() => !document.querySelector('[data-cmd="undoclear"]').hidden);
  await act(base, "undoclear");
  const t = await waitModal();
  await page.click('#modal-actions button:has-text("Undo clear")');
  await page.waitForFunction(() => /is back as it was/.test(document.getElementById("toast").textContent), null, { timeout: 30000 }).catch(() => {});
  const back = /is back as it was/.test(await toastText());
  await page.waitForFunction(() => document.querySelector('[data-cmd="undoclear"]').hidden, null, { timeout: 10000 }).catch(() => {});
  const hiddenAgain = await page.evaluate(() => document.querySelector('[data-cmd="undoclear"]').hidden);
  return `hidden before ${hiddenBefore}, shown after clear ${shownAfter}, window "${t}", restored ${back}, hidden again ${hiddenAgain}`;
}
// the other things the old bar did: the game readout opens the install window, the status counter opens Validation,
// the player page link
async function extraEffect(base, what) {
  if (what === "game readout") {
    await act(base, "#game-state"); const t = await waitModal(); await closeAnyModal(); return `window "${t}"`;
  }
  if (what === "problem count") {
    await page.evaluate(async () => (await import("/static/js/app.js")).setTool("select")); await wait(150);
    await page.click(base === NEW ? "#checks" : "#st-issues"); await wait(300);
    return `tool ${await S("S.tool")}`;
  }
  if (what === "player page link") {
    const link = base === NEW ? '#mode-slot a[data-mode="play"]' : "a.playlink";   // the PLAY | EDIT switch took the Game menu's link's place
    const href = await page.evaluate((s) => document.querySelector(s).getAttribute("href"), link);
    await act(base, link); await page.waitForURL(/\/play/, { timeout: 10000 }).catch(() => {});
    const u = new URL(page.url()).pathname;
    return `href ${href}, went to ${u}`;
  }
}

// ---------------------------------------------------------------- keyboard shortcuts of the manual's key list
const TOOL_KEYS = [["v", /^Select/], ["1", /Building/], ["2", /Puzzle/], ["3", /Relic/], ["4", /Crane/], ["5", /Safe/], ["t", /Landscape/], ["b", /Sculpt/],
  ["r", /Road/], ["p", /pour/i], ["m", /Measure/], ["k", /Validation/], [",", /Level settings/]];
async function shortcuts(base) {
  const out = {};
  for (const [k] of TOOL_KEYS) { await blur(); await page.keyboard.press(k); await wait(150); out[k] = await S("app.tools[S.tool].label"); }
  await page.keyboard.press("v"); await wait(100);
  await S("(S.view.scale *= 3, app.view.request(), 1)"); await blur(); await page.keyboard.press("f"); await wait(150);
  const sc = await S("S.view.scale"); await S("(app.view.fit(), 1)"); out.f = Math.abs(sc - await S("S.view.scale")) < 1e-9 ? "fits" : "no";
  await page.evaluate(async () => { const a = await import("/static/js/app.js"); a.select("puzzle:Puzzle_CableMatch"); }); await wait(150); await blur();
  const x0 = await S('s.place("puzzle:Puzzle_CableMatch").x');
  await page.keyboard.press("ArrowRight"); await wait(300);
  await page.keyboard.press("Control+z"); await wait(300); const xa = await S('s.place("puzzle:Puzzle_CableMatch").x');
  await page.keyboard.press("Control+Shift+z"); await wait(300); const xb = await S('s.place("puzzle:Puzzle_CableMatch").x');
  await page.keyboard.press("Control+z"); await wait(300);
  await page.keyboard.press("Control+y"); await wait(300); const xc = await S('s.place("puzzle:Puzzle_CableMatch").x');
  out["ctrl+z"] = Math.abs(xa - x0) < 1e-6; out["ctrl+shift+z"] = Math.abs(xb - x0 - 1) < 0.01; out["ctrl+y"] = Math.abs(xc - x0 - 1) < 0.01;
  await page.keyboard.press("Control+z"); await wait(300);
  await page.keyboard.press("Escape"); await wait(200); out.esc = (await S("S.selection")) === null;
  await page.keyboard.down(" "); await wait(80); out.space = await page.evaluate(() => document.getElementById("view").classList.contains("grab")); await page.keyboard.up(" ");
  await S("(S.dirty = true, 1)"); await page.keyboard.press("Control+s"); await wait(1500); out["ctrl+s"] = /^Saved /.test(await toastText());
  return out;
}

// ---------------------------------------------------------------- bar layout
const barLayout = () => page.evaluate(() => {
  const bar = document.getElementById("menubar"), vw = window.innerWidth, bad = [];
  const kids = [];
  const walk = (e) => { for (const c of e.children) { if (c.classList.contains("dd-menu") || c.classList.contains("grow") || c.classList.contains("sep")) continue; if (c.classList.contains("bar") || c.classList.contains("levelname")) walk(c); else kids.push(c); } };
  walk(bar);
  const rs = kids.filter((k) => k.getClientRects().length).map((k) => ({ k, r: k.getBoundingClientRect(), name: k.id || k.dataset.cmd || k.className }));
  rs.sort((a, b) => a.r.left - b.r.left);
  for (let i = 0; i < rs.length; i++) {
    const { k, r, name } = rs[i];
    if (r.right > vw + 0.5 || r.left < -0.5) bad.push(`${name} outside the window`);
    if (k.scrollWidth > k.clientWidth + 1) bad.push(`${name} cut (${k.scrollWidth} > ${k.clientWidth})`);
    if (r.top < 0 || r.bottom > bar.getBoundingClientRect().bottom + 0.5) bad.push(`${name} taller than the bar`);
    if (i && r.left < rs[i - 1].r.right - 0.5) bad.push(`${name} overlaps ${rs[i - 1].name}`);
  }
  return { bad, order: rs.map((x) => x.name).join(" "), free: Math.round(document.querySelector("#menubar .grow").getBoundingClientRect().width) };
});

// the count and the rows Validation lists
async function countVsValidation() {
  const c = await page.evaluate(() => { const e = document.getElementById("checks"); return { text: e.innerText.replace(/\s+/g, " ").trim(), n: +e.dataset.count, cls: e.className, err: !!e.querySelector(".c-err") }; });
  await page.click("#checks"); await wait(400);
  const tool = await S("S.tool");
  const rows = await page.evaluate(() => document.querySelectorAll("#options-body .list.issues .issue .txt").length);
  const fromText = (c.text.match(/\d+/g) || []).map(Number).reduce((a, b) => a + b, 0);
  return { ...c, tool, rows, fromText, list: await S("S.derived.issues.length") };
}

const shot = async (name, h = 120, opts = {}) => {
  if (!DO_SHOTS) return;
  const w = page.viewportSize().width;
  await page.mouse.move(w / 2, 600);
  await page.screenshot({ path: `${OUT}/${name}-${w}.png`, clip: { x: 0, y: 0, width: w, height: h }, ...opts });
};
const sizes = [[1920, 1080], [1366, 768]];

if (DO_CHECK) {
  // ---- commands
  check("pre-change page has data-cmd buttons", PRE_CMDS.length >= 10, PRE_CMDS.join(" "));
  const eff = { [OLD]: {}, [NEW]: {} };
  for (const base of [OLD, NEW]) {
    await openLevel(base, "seven-cranes");
    for (const c of PRE_CMDS) if (!["build", "undoclear"].includes(c)) { eff[base][c] = await effect(base, c); await closeAnyModal(); }
    for (const x of ["game readout", "problem count"]) eff[base][x] = await extraEffect(base, x);
    await openLevel(base, "err-level");
    eff[base].build = await effect(base, "build");
    eff[base].undoclear = await undoClearFlow(base);
    await openLevel(base, "seven-cranes");
    eff[base]["player page link"] = await extraEffect(base, "player page link");
  }
  for (const c of Object.keys(eff[OLD])) {
    const where = c === "undoclear" || PRE_CMDS.includes(c) ? (await (async () => { cur = NEW; return ""; })()) : "";
    check(`same effect: ${c}`, eff[OLD][c] === eff[NEW][c] && !/no window|none|null|not fitted|false/.test(String(eff[NEW][c])), `old: ${eff[OLD][c]} | new: ${eff[NEW][c]}${where}`);
  }
  await openLevel(NEW, "seven-cranes");
  const placement = await page.evaluate((cmds) => cmds.map((c) => { const b = document.querySelector(`[data-cmd="${c}"]`); return `${c}:${b.closest(".dd-menu") ? b.closest(".dd-menu").id : "bar"}`; }), PRE_CMDS);
  check("every old data-cmd button still exists once", (await page.evaluate((cmds) => cmds.every((c) => document.querySelectorAll(`[data-cmd="${c}"]`).length === 1), PRE_CMDS)), placement.join(" "));

  // ---- shortcuts, both pages
  const keys = {};
  for (const base of [OLD, NEW]) { await openLevel(base, "seven-cranes"); keys[base] = await shortcuts(base); }
  for (const [k, re] of TOOL_KEYS) check(`key ${k} opens ${re}`, re.test(keys[NEW][k]) && keys[NEW][k] === keys[OLD][k], `new: ${keys[NEW][k]} old: ${keys[OLD][k]}`);
  for (const k of ["f", "ctrl+z", "ctrl+shift+z", "ctrl+y", "esc", "space", "ctrl+s"]) check(`key ${k}`, keys[NEW][k] === keys[OLD][k] && keys[NEW][k] !== false && keys[NEW][k] !== "no", `new: ${keys[NEW][k]} old: ${keys[OLD][k]}`);

  // ---- menus by mouse and keyboard
  await openLevel(NEW, "seven-cranes");
  const MENUS = [["mb-level", "m-level"], ["mb-site", "m-site"], ["mb-game", "m-game"]];
  for (const [b, m] of MENUS) {
    const aria = await page.evaluate(([b, m]) => { const B = document.getElementById(b), M = document.getElementById(m);
      return B.getAttribute("aria-haspopup") === "menu" && B.getAttribute("aria-expanded") === "false" && M.getAttribute("role") === "menu" && [...M.querySelectorAll("button, a")].every((x) => x.getAttribute("role") === "menuitem"); }, [b, m]);
    check(`${m}: aria-haspopup, aria-expanded, role menu and menuitem`, aria);
    await page.click(`#${b}`); await wait(150);
    let om = await openMenus();
    check(`${m}: opens by mouse, alone`, om.length === 1 && om[0] === m && await page.evaluate((b) => document.getElementById(b).getAttribute("aria-expanded") === "true", b), om.join(","));
    await page.mouse.click(700, 500); await wait(150);
    check(`${m}: a click outside closes it`, (await openMenus()).length === 0 && await page.evaluate((b) => document.getElementById(b).getAttribute("aria-expanded") === "false", b));
    for (const key of ["Enter", " ", "ArrowDown"]) {
      await page.focus(`#${b}`); await page.keyboard.press(key); await wait(150);
      const f1 = await focusInfo(); om = await openMenus();
      const first = await page.evaluate((m) => [...document.getElementById(m).querySelectorAll('[role="menuitem"]')].find((x) => !x.hidden).textContent.trim().slice(0, 30), m);
      await page.keyboard.press("ArrowDown"); await wait(80); const f2 = await focusInfo();
      await page.keyboard.press("ArrowUp"); await wait(80); const f3 = await focusInfo();
      await page.keyboard.press("Escape"); await wait(120); const f4 = await focusInfo();
      check(`${m}: "${key === " " ? "Space" : key}" opens at the first item; Down, Up move; Esc closes, focus back on the button`,
        om.length === 1 && om[0] === m && f1.menu === m && f2.menu === m && (f2.text !== f1.text || m === "m-site" ? true : false) && f3.text === f1.text && (await openMenus()).length === 0 && f4.id === b,
        `first "${first}" focus ${f1.text} -> ${f2.text} -> ${f3.text}; after Esc ${f4.id}`);
    }
    await page.focus(`#${b}`); await page.keyboard.press("ArrowUp"); await wait(120);
    const last = await page.evaluate((m) => { const it = [...document.getElementById(m).querySelectorAll('[role="menuitem"]')].filter((x) => !x.hidden); return it[it.length - 1] === document.activeElement; }, m);
    await page.keyboard.press("Escape"); await wait(100);
    check(`${m}: Up on the button opens at the last item`, last);
  }
  // Left and Right
  await page.focus("#mb-level"); await page.keyboard.press("Enter"); await wait(120);
  const seq = [];
  for (const k of ["ArrowRight", "ArrowRight", "ArrowRight", "ArrowLeft"]) { await page.keyboard.press(k); await wait(120); seq.push(`${(await openMenus()).join(",")}/${(await focusInfo()).menu}`); }
  await page.keyboard.press("Escape"); await wait(100);
  check("Right and Left move between LEVEL, SITE and GAME (wrapping), focus inside", seq.join(" ") === "m-site/m-site m-game/m-game m-level/m-level m-game/m-game", seq.join(" "));
  check("Esc after Left/Right returns focus to that menu's button", (await focusInfo()).id === "mb-game");
  // letters
  await page.focus("#mb-level"); await page.keyboard.press("Enter"); await wait(120);
  const toolBefore = await S("S.tool"), lt = [];
  for (const k of ["e", "i", "c", "n", "o", "s", "k"]) { await page.keyboard.press(k); await wait(80); lt.push(`${k}:${(await focusInfo()).text}`); }
  const toolAfter = await S("S.tool");
  check("typing a letter jumps to the next item starting with it; other letters do nothing", lt.join(" ") === "e:New level i:New level c:Clear map n:New level o:Open s:Save as k:Save as", lt.join(" "));
  check("letters typed in a menu do not reach the editor's shortcuts", toolBefore === toolAfter && (await openMenus()).length === 1, `${toolBefore} -> ${toolAfter}`);
  await page.keyboard.press("o"); await page.keyboard.press("Enter"); await wait(150);
  const tEnter = await waitModal(5000);
  check("Enter chooses the focused item (Open)", tEnter === "Open level" && (await openMenus()).length === 0, `${tEnter}`);
  await closeAnyModal();
  await page.focus("#mb-site"); await page.keyboard.press(" "); await wait(100); await page.keyboard.press("Tab"); await wait(100);
  check("Tab closes the menu", (await openMenus()).length === 0);
  // one at a time, and pointing at another menu button while one is open
  await page.click("#mb-level"); await wait(100); await page.click("#mb-game"); await wait(100);
  check("only one menu open at a time", (await openMenus()).join(",") === "m-game");
  await page.hover("#mb-site"); await wait(150);
  check("pointing at another menu button with a menu open switches to it", (await openMenus()).join(",") === "m-site");
  await wait(500); await page.click("#mb-site"); await wait(100);
  check("clicking the open menu's button closes it", (await openMenus()).length === 0);
  // full game readout in the menu and as a tooltip
  const gr = await page.evaluate(() => ({ title: document.getElementById("mb-game").title, text: document.querySelector("#game-state b").textContent, line: document.querySelector("#game-state span").textContent }));
  check("GAME: readout in full in the menu and in the button's tooltip", /^Game: /.test(gr.text) && gr.title.startsWith(gr.text), `menu "${gr.text} / ${gr.line}", tooltip "${gr.title}"`);
  // saved state
  const sv = await page.evaluate(() => ({ t: document.getElementById("save-state").textContent, title: document.getElementById("save-state").title }));
  check("Saved after Fit, the time as its tooltip", sv.t === "Saved" && /^Saved \d\d:\d\d:\d\d$/.test(sv.title), JSON.stringify(sv));
  await page.evaluate(async () => { const a = await import("/static/js/app.js"); a.setTool("select"); a.select("puzzle:Puzzle_CableMatch"); }); await blur();
  await page.keyboard.press("ArrowRight"); await wait(300);
  const us = await page.evaluate(() => { const e = document.getElementById("save-state"); return { t: e.textContent, dirty: e.classList.contains("dirty"), color: getComputedStyle(e).color, weight: getComputedStyle(e).fontWeight }; });
  check("Unsaved changes shows in amber, bold, with a dot", us.t === "Unsaved changes" && us.dirty && us.weight === "700", JSON.stringify(us));
  await page.keyboard.press("Control+z"); await wait(300); await page.keyboard.press("Escape");

  // ---- disabled items: the game updated past the editor's files (status answer changed in the browser only)
  const upd = async (r) => { const res = await r.fetch(); const j = await res.json(); j.game_update = "SCRAPSCRAP has been updated to Steam build 99999999 from build 27323992"; await r.fulfill({ response: res, json: j }); };
  const dis = {};
  for (const base of [OLD, NEW]) {
    await openLevel(base, "seven-cranes");
    await page.route(/\/api\/install\/status/, upd);
    await page.evaluate(() => window.dispatchEvent(new Event("focus"))); await wait(1200);
    const st = await page.evaluate(() => ({ build: document.querySelector('[data-cmd="build"]').classList.contains("off"), install: document.querySelector('[data-cmd="install"]').classList.contains("off"), banner: !document.getElementById("game-banner").hidden }));
    if (base === NEW) {
      await page.click("#mb-game"); await wait(150);
      dis.item = await page.evaluate(() => { const b = document.querySelector('[data-cmd="install"]'); return { aria: b.getAttribute("aria-disabled"), reason: (b.querySelector(".dd-reason") || {}).textContent, title: b.title, color: getComputedStyle(b).color }; });
      if (DO_SHOTS) for (const [w, h] of sizes) { await page.setViewportSize({ width: w, height: h }); await wait(400); if (!(await openMenus()).length) await page.click("#mb-game"); await wait(150); await page.screenshot({ path: `${OUT}/05-disabled-install-${w}.png`, clip: { x: 0, y: 0, width: w, height: 330 } }); }
      await page.setViewportSize({ width: 1920, height: 1080 }); await wait(400);
      if (!(await openMenus()).length) { await page.click("#mb-game"); await wait(150); }
      await page.click('[data-cmd="install"]', { force: true });     // aria-disabled: Playwright would wait for it to be enabled
    } else await page.click('[data-cmd="install"]');
    const t = await waitModal();
    const body = await page.evaluate(() => document.getElementById("modal-body").innerText.split("\n")[0]);
    dis[base] = { ...st, window: t, first: body };
    await closeAnyModal();
    await page.unroute(/\/api\/install\/status/, upd);
    await page.evaluate(() => window.dispatchEvent(new Event("focus"))); await wait(1200);
    dis[base].after = await page.evaluate(() => document.querySelector('[data-cmd="install"]').classList.contains("off"));
  }
  const gp = await page.evaluate(async () => (await import("/static/js/problems.js")).gameUpdateParts("SCRAPSCRAP has been updated to Steam build 99999999 from build 27323992")[0]);
  check("disabled: Build and Install off, the banner shows (as before)", dis[NEW].build && dis[NEW].install && dis[NEW].banner && dis[OLD].build && dis[OLD].install && dis[OLD].banner);
  check("disabled: Install shows as disabled in the GAME menu with the reason", dis.item.aria === "true" && dis.item.reason === gp && dis.item.title === gp, JSON.stringify(dis.item));
  check("disabled: choosing it gives the same window and reason as before", dis[NEW].window === dis[OLD].window && dis[NEW].first === dis[OLD].first && dis[NEW].first.length > 0, `old "${dis[OLD].window}: ${dis[OLD].first.slice(0, 60)}" new "${dis[NEW].window}: ${dis[NEW].first.slice(0, 60)}"`);
  await page.click("#mb-game"); await wait(150);
  const re = await page.evaluate(() => document.querySelector('[data-cmd="install"]').getAttribute("aria-disabled"));
  await page.keyboard.press("Escape");
  check("disabled: back to normal once the game is set up again", !dis[NEW].after && re === null, `aria ${re}`);
  // a menu built from a list, disabled item with a reason: the right-click menus' use (not wired to anything yet)
  const cm = await page.evaluate(async () => {
    const m = await import("/static/js/menu.js"); let ran = 0;
    const el = m.contextMenu([{ label: "Center view", key: "C", action: () => ran++ }, "-", { label: "Delete crane", disabled: true, reason: "The base cannot be removed" }], 300, 300);
    const items = [...el.querySelectorAll('[role="menuitem"]')];
    items[1].click();
    const stillOpen = document.body.contains(el) && !el.hidden;
    const r = { key: items[0].querySelector(".dd-key").textContent, reason: items[1].querySelector(".dd-reason").textContent, aria: items[1].getAttribute("aria-disabled"), stillOpen, focus: document.activeElement === items[0] };
    items[0].click(); r.ran = ran; r.removed = !document.body.contains(el);
    return r;
  });
  check("menu.js at a point: key hint, disabled item with reason does nothing, an item runs and the menu goes", cm.key === "C" && cm.reason && cm.aria === "true" && cm.stillOpen && cm.focus && cm.ran === 1 && cm.removed, JSON.stringify(cm));

  // ---- the count equals Validation's rows
  for (const [lv, kind] of [["seven-cranes", "notes only"], ["err-level", "with an error"]]) {
    await openLevel(NEW, lv);
    const r = await countVsValidation();
    check(`count ${kind} (${lv}) equals Validation's rows, click opens Validation`, r.n === r.rows && r.fromText === r.rows && r.list === r.rows && r.tool === "validate" && (kind === "notes only" ? !r.err && /note/i.test(r.text) : r.err && /err/.test(r.cls)), `"${r.text}" rows ${r.rows}`);
  }
  // no level of the examples has nothing at all to list (every one has unplaced or not poured notes), so: an empty list
  await page.evaluate(async () => { const s = await import("/static/js/state.js"); const a = await import("/static/js/app.js"); s.S.derived.issues = []; a.app.updateStatus(); s.emit("panel-refresh"); });
  await wait(300);
  const r0 = await countVsValidation();
  check("count with nothing listed (empty list set in the page) reads NO PROBLEMS, Validation lists no rows", r0.n === 0 && r0.rows === 0 && /no problems/i.test(r0.text) && /ok/.test(r0.cls), `"${r0.text}"`);
  const old0 = await (async () => { await openLevel(OLD, "seven-cranes"); return page.evaluate(() => document.getElementById("st-issues").innerText.replace(/\s+/g, " ")); })();
  check("(before: the status bar said this for seven-cranes, leaving out its notes)", true, `"${old0}"`);
  // Build tooltip and status bar
  await openLevel(NEW, "err-level");
  const bt = await page.evaluate(() => ({ title: document.querySelector('[data-cmd="build"]').title, badge: getComputedStyle(document.querySelector('[data-cmd="build"]'), "::after").content, status: document.getElementById("status").innerText.trim(), settings: null }));
  check("Build: no badge, tooltip about errors kept", /error to fix first/.test(bt.title) && (bt.badge === "none" || bt.badge === "normal"), `${bt.title} / ::after ${bt.badge}`);
  check("status bar: money lines and counter gone", !/This level has|Buying everything|errors/.test(bt.status), `"${bt.status}"`);
  await page.evaluate(async () => (await import("/static/js/app.js")).setTool("settings")); await wait(300);
  const econ = await page.evaluate(() => document.getElementById("options-body").innerText);
  check("Level settings, Economy: the status bar tooltip's lines are there word for word", /Power cells: the level's scrap makes about/.test(econ) && /RAM: the \d+ placed puzzle terminals give/.test(econ) && /Floppies: the \d+ placed puzzle terminals/.test(econ) && /Scrap pieces: [\d,]+ in this level \(the game's map has [\d,]+\); [\d,]+ loose pieces are not poured\./.test(econ));

  // ---- layout at both sizes, with a 40-character name, unsaved changes and a count of three kinds
  for (const [w, h] of sizes) {
    await page.setViewportSize({ width: w, height: h }); await wait(300);
    await openLevel(NEW, "seven-cranes");
    let L = await barLayout(); check(`${w}: nothing on the bar cut off or overlapping (seven-cranes)`, !L.bad.length, `${L.bad.join("; ")} free ${L.free}px`);
    await openLevel(NEW, LONG);
    await page.evaluate(async () => { const a = await import("/static/js/app.js"); a.setTool("select"); a.select("puzzle:Puzzle_CableMatch"); }); await blur();
    await page.keyboard.press("ArrowRight"); await wait(300); await page.keyboard.press("Escape"); await wait(200);
    L = await barLayout();
    const txt = await page.evaluate(() => [document.getElementById("lvl-name").textContent, document.getElementById("save-state").textContent, document.getElementById("checks").innerText.replace(/\s+/g, " ")]);
    check(`${w}: nothing cut off or overlapping with a 40-character name, Unsaved changes and three kinds counted`, !L.bad.length, `${txt.join(" | ")}; ${L.bad.join("; ")} free ${L.free}px`);
    await page.keyboard.press("Control+z"); await wait(300);
    for (const [b] of MENUS) {
      await page.click(`#${b}`); await wait(120);
      const box = await page.evaluate(() => { const m = [...document.querySelectorAll(".dd-menu")].find((x) => !x.hidden); const r = m.getBoundingClientRect(); return { r: r.right, b: r.bottom, cut: [...m.querySelectorAll('[role="menuitem"]')].some((x) => x.scrollWidth > x.clientWidth + 1) }; });
      check(`${w}: ${b} menu inside the window, no item cut`, box.r <= w && box.b <= h && !box.cut, JSON.stringify(box));
      await page.keyboard.press("Escape");
    }
  }
  await page.setViewportSize({ width: 1920, height: 1080 });
}

// ---------------------------------------------------------------- screenshots
if (DO_SHOTS) {
  for (const [w, h] of sizes) {
    await page.setViewportSize({ width: w, height: h });
    await openLevel(NEW, "seven-cranes");
    await shot("01-bar-at-rest");
    await page.screenshot({ path: `${OUT}/01b-window-${w}.png` });
    for (const [b, n] of [["mb-level", "02-menu-level"], ["mb-site", "03-menu-site"], ["mb-game", "04-menu-game"]]) {
      await page.focus(`#${b}`); await page.keyboard.press("Enter"); await wait(150);
      if (b === "mb-level") await page.keyboard.press("ArrowDown");
      await page.screenshot({ path: `${OUT}/${n}-${w}.png`, clip: { x: 0, y: 0, width: w, height: 330 } });
      await page.keyboard.press("Escape"); await wait(100);
    }
    await shot("08-count-notes");
    await page.evaluate(async () => { const a = await import("/static/js/app.js"); a.setTool("select"); a.select("puzzle:Puzzle_CableMatch"); }); await blur();
    await page.keyboard.press("ArrowRight"); await wait(300); await page.keyboard.press("Escape");
    await shot("06-unsaved");
    await page.keyboard.press("Control+z"); await wait(300); await page.keyboard.press("Control+s"); await wait(1500);
    await page.evaluate(async () => { const s = await import("/static/js/state.js"); const a = await import("/static/js/app.js"); s.S.derived.issues = []; a.app.updateStatus(); });
    await shot("07-count-none");
    await openLevel(NEW, "err-level"); await shot("09-count-error");
    await page.hover("#checks"); await wait(900);
    await openLevel(NEW, LONG);
    await page.evaluate(async () => { const a = await import("/static/js/app.js"); a.setTool("select"); a.select("puzzle:Puzzle_CableMatch"); }); await blur();
    await page.keyboard.press("ArrowRight"); await wait(300); await page.keyboard.press("Escape");
    await shot("10-long-name-unsaved-three-kinds");
    await page.keyboard.press("Control+z"); await wait(300);
    // side by side: task 6 (above) and this task (below), the bar and the top of the window
    await openLevel(OLD, "seven-cranes"); const a = await page.screenshot({ clip: { x: 0, y: 0, width: w, height: 90 } });
    await openLevel(NEW, "seven-cranes"); const b2 = await page.screenshot({ clip: { x: 0, y: 0, width: w, height: 90 } });
    const p2 = await browser.newPage({ viewport: { width: w, height: 230 } });
    await p2.setContent(`<body style="margin:0;background:#000;color:#fff;font:13px monospace"><div style="padding:4px 8px">task 6 (a7cd197)</div><img src="data:image/png;base64,${a.toString("base64")}" style="display:block"><div style="padding:4px 8px">tasks 2 and 3</div><img src="data:image/png;base64,${b2.toString("base64")}" style="display:block"></body>`);
    await p2.screenshot({ path: `${OUT}/side-by-side-bar-${w}.png`, fullPage: true }); await p2.close();
  }
}

for (const base of [OLD, NEW]) check(`no console errors (${base === NEW ? "new" : "old"} page)`, errors[base].length === 0, errors[base].slice(0, 6).join(" || "));
if (expected.length) check("(expected, not counted: Share on an unpaired copy)", true, expected.join(" || "));
fs.writeFileSync(`${OUT}/results.txt`, results.map((r) => r.join("  ")).join("\n") + "\n");
console.log(`${results.filter((r) => r[0] === "PASS").length} passed, ${results.filter((r) => r[0] === "FAIL").length} failed`);
await browser.close();
