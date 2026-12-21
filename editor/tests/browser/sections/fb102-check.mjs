// The top bar's Import and Export, the SITE menu's first item, and the pairing window's code.
// Saves reach the run's own editor and its own copy of the levels only (each change is undone before it is saved).
// 1. Import and Export are buttons of the bar (words; a glyph with the words as its name in a window 1100 px wide or
//    less), not items of the LEVEL menu, and each still opens its window. Nothing of the bar moves between saved and
//    unsaved, and nothing is off the bar, wrapped, cut or overlapping at 1920, 1366 and 900 wide, with a short and a
//    long level name and with many problems counted.
// 2. The SITE menu's first item reads "Pair to the level site" in an editor that is not paired and "The level site" in
//    one that is.
// 3. In the pairing window a selection of the code is still there after 5 seconds of the countdown; Copy puts the code
//    on the clipboard and "Copied" moves nothing; without the browser's clipboard the older copy command is used; a
//    copy that fails says so inside the window.
// The pairing runs on a second editor on SUITE_OLD's port, against the editor tests' fake site (fakesite-run.py
// "code": it gives a code and never allows it) or paired with an address nothing answers; never the real site.
// usage: node fb102-check.mjs OUTDIR [noshots]
import { start, fs, BASE, ringCheck } from "../lib.mjs";
import { spawn } from "child_process";
import path from "path";
const OUT = process.argv[2] || "/tmp/fb102-out";
const SHOTS = !process.argv.includes("noshots");
const R = process.env.SUITE_TMP, REPO = process.env.SUITE_REPO, PY = process.env.SUITE_PY;
const HERE = path.dirname(new URL(import.meta.url).pathname);
const h = await start(OUT, { width: 1920, height: 1080, allowSave: true });
const { page, check, wait, E } = h;
const LONG = "the-long-level-name-for-the-top-bar-test", PUZZLE = "puzzle:Puzzle_CableMatch";
const SIZES = [[1920, 1080], [1366, 768], [900, 600]];
const title = () => page.evaluate(() => document.getElementById("modal-title")?.textContent || "");
const modalOpen = () => page.evaluate(() => { const m = document.getElementById("modal"); return !!m && !m.classList.contains("hidden"); });
const press = (t) => page.click(`#modal-actions button:text-is("${t}")`);
const blur = async () => { await page.evaluate(() => document.activeElement && document.activeElement.blur()); await page.mouse.move(600, 400); };
const clip = (w) => ({ x: 0, y: 0, width: w, height: 60 });

// =================================================================== 1. the bar
const barRects = () => page.evaluate(() => {
  const out = {};
  for (const b of document.querySelectorAll("#menubar > button, #menubar .bar > button")) { const r = b.getBoundingClientRect(); out[b.id || b.dataset.cmd] = [r.left, r.top, r.width, r.height]; }
  return out;
});
const layout = () => page.evaluate(() => {
  const bar = document.getElementById("menubar"), br = bar.getBoundingClientRect(), bad = [];
  const kids = [...bar.querySelectorAll(":scope > button, .bar > button, .levelname, .brand, .save-slot")].map((k) => ({ k, r: k.getBoundingClientRect(), name: k.id || k.dataset.cmd || k.className }));
  kids.sort((a, b) => a.r.left - b.r.left);
  kids.forEach(({ k, r, name }, i) => {
    if (r.left < -0.5 || r.right > window.innerWidth + 0.5) bad.push(`${name} outside the window`);
    if (r.top < br.top - 0.5 || r.bottom > br.bottom + 0.5) bad.push(`${name} outside the bar (wrapped)`);
    if (i && r.left < kids[i - 1].r.right - 0.5) bad.push(`${name} overlaps ${kids[i - 1].name}`);
    if (k.tagName === "BUTTON" && k.scrollWidth > k.clientWidth + 1) bad.push(`${name} cut`);
  });
  if (bar.scrollWidth > bar.clientWidth) bad.push("the bar is wider than the window");
  return { bad, order: kids.map((x) => x.name).join(" "), name: Math.round(document.getElementById("lvl-name").getBoundingClientRect().width), checks: document.getElementById("checks").innerText.replace(/\s+/g, " ").trim() };
});
const world = () => page.evaluate(() => ["importworld", "exportworld"].map((c) => {
  const b = document.querySelector(`#menubar .bar > button[data-cmd="${c}"]`);
  if (!b) return null;
  const vis = (x) => !!x && x.getClientRects().length > 0 && x.getBoundingClientRect().width > 0;
  return { label: vis(b.querySelector(".wlabel")) ? b.querySelector(".wlabel").textContent : "", glyph: vis(b.querySelector(".wicon")), name: b.getAttribute("aria-label"), title: b.title, glyphHidden: b.querySelector(".wicon").getAttribute("aria-hidden") };
}));
const diff = (a, b) => [...new Set([...Object.keys(a), ...Object.keys(b)])].filter((k) => JSON.stringify(a[k]) !== JSON.stringify(b[k])).map((k) => `${k} ${JSON.stringify(a[k])} -> ${JSON.stringify(b[k])}`);

await h.open("seven-cranes");
const where = await page.evaluate(() => ({
  bar: [...document.querySelectorAll("#menubar .bar > *")].map((b) => b.id || b.dataset.cmd || b.className),
  inMenus: [...document.querySelectorAll('.dd-menu [data-cmd="importworld"], .dd-menu [data-cmd="exportworld"]')].length,
  all: document.querySelectorAll('[data-cmd="importworld"], [data-cmd="exportworld"]').length,
}));
check("Import and Export are buttons of the bar, after Save and before Site", where.bar.join(" ") === "mb-level save importworld exportworld mb-site sep undo redo fit", where.bar.join(" "));
check("  and are in no menu (one control each)", where.inMenus === 0 && where.all === 2, JSON.stringify(where));
await page.click("#mb-level"); await wait(150);
const levelItems = await page.evaluate(() => [...document.querySelectorAll('#m-level [role="menuitem"]')].filter((x) => !x.hidden).map((x) => x.textContent.trim()));
check("the Level menu lists New level, Open, Save as, Clear map", levelItems.join(" | ") === "New level | Open | Save as | Clear map", levelItems.join(" | "));
if (SHOTS) for (const [w, hh] of SIZES) { await h.size(w, hh); await page.keyboard.press("Escape"); await page.click("#mb-level"); await wait(150); await page.screenshot({ path: `${OUT}/level-menu-${w}.png`, clip: { x: 0, y: 0, width: Math.min(w, 900), height: 260 } }); }
await page.keyboard.press("Escape"); await h.size(1920, 1080); await blur();

// both still open their windows
await page.click('#menubar .bar > button[data-cmd="exportworld"]');
await page.waitForFunction(() => document.getElementById("modal-title")?.textContent === "Export world", null, { timeout: 15000 }).catch(() => {});
check("Export in the bar opens the Export world window", await title() === "Export world" && await modalOpen(), await title());
await press("Cancel"); await wait(300);
const worldFile = `${R}/fb102-seven-cranes.scrapworld`;
{
  const r = await fetch(`${BASE}/api/levels/seven-cranes/world`, { method: "POST", headers: { "Content-Type": "application/json", Origin: BASE, "Sec-Fetch-Site": "same-origin" }, body: JSON.stringify({ author: "" }) });
  if (!r.ok) throw new Error(`export: ${r.status} ${await r.text()}`);
  fs.writeFileSync(worldFile, Buffer.from(await r.arrayBuffer()));
}
const [fc] = await Promise.all([page.waitForEvent("filechooser", { timeout: 10000 }).catch(() => null), page.click('#menubar .bar > button[data-cmd="importworld"]')]);
check("Import in the bar asks for a file", !!fc);
if (fc) {
  await fc.setFiles(worldFile);
  await page.waitForFunction(() => document.getElementById("modal-title")?.textContent === "Import world", null, { timeout: 30000 }).catch(() => {});
  check("  and the Import world window opens for the file chosen", await title() === "Import world" && await modalOpen(), await title());
  await press("Cancel"); await wait(300);
}
check("  both windows closed again with Cancel", !(await modalOpen()));

for (const level of ["seven-cranes", LONG]) {
  await h.open(level);
  const nm = level === LONG ? "long" : "short";
  for (const [w, hh] of SIZES) {
    const tag = `${w} wide, ${nm} name`;
    await h.size(w, hh);
    await E("a.setTool('select'); a.select(arg)", PUZZLE); await wait(300); await blur();
    const saved = { r: await barRects(), lay: await layout(), text: await page.evaluate(() => document.getElementById("save-state").textContent) };
    if (SHOTS) await page.screenshot({ path: `${OUT}/bar-${w}-${nm}.png`, clip: clip(w) });
    await page.keyboard.press("ArrowRight"); await wait(350);
    const unsaved = { r: await barRects(), lay: await layout(), text: await page.evaluate(() => document.getElementById("save-state").textContent) };
    if (SHOTS) await page.screenshot({ path: `${OUT}/bar-${w}-${nm}-unsaved.png`, clip: clip(w) });
    // as many problems as the count can hold words for: errors, warnings and notes in two figures each
    await E(`const keep = S.derived.issues; S.derived.issues = [...keep.filter((x) => x.level !== "info"), ...Array.from({ length: 48 }, (_, i) => ({ level: i < 12 ? "error" : i < 24 ? "warning" : "info", what: "made up", why: "by the test" }))];
      a.app.updateStatus(); S.derived.issues = keep;`);
    await wait(150);
    const many = { lay: await layout() };
    if (SHOTS) await page.screenshot({ path: `${OUT}/bar-${w}-${nm}-many-problems.png`, clip: clip(w) });
    await E("a.app.updateStatus()");
    await page.keyboard.press("Control+z"); await wait(350);
    await page.keyboard.press("Control+s"); await wait(1200);     // the level as it was, into the run's own copy of the levels
    const again = { r: await barRects(), text: await page.evaluate(() => document.getElementById("save-state").textContent) };
    check(`${tag}: saved, then a change made, then undone and saved`, saved.text === "Saved" && unsaved.text === "Unsaved changes" && again.text === "Saved", `${saved.text} | ${unsaved.text} | ${again.text}`);
    const d = [...diff(saved.r, unsaved.r), ...diff(saved.r, again.r)];
    check(`${tag}: every bar button where it was, saved and unsaved (${Object.keys(saved.r).length} rectangles)`, d.length === 0 && Object.keys(saved.r).length === 11, d.slice(0, 5).join("; "));
    const bad = [...saved.lay.bad.map((b) => `saved: ${b}`), ...unsaved.lay.bad.map((b) => `unsaved: ${b}`), ...many.lay.bad.map((b) => `many problems: ${b}`)];
    check(`${tag}: nothing off the bar, wrapped, cut or overlapping, also with errors, warnings and notes counted in two figures each`, bad.length === 0 && many.lay.name >= 60 && /\d\d errors . \d\d warnings . \d\d notes/i.test(many.lay.checks),
      bad.slice(0, 5).join("; ") || `${many.lay.checks}; the name has ${saved.lay.name} px, ${many.lay.name} px with those counted`);
    const wd = await world();
    if (w > 1100) check(`${tag}: Import and Export show their words`, wd.every((x) => x && !x.glyph) && wd.map((x) => x.label).join(" ") === "Import Export", JSON.stringify(wd));
    else check(`${tag}: Import and Export show a glyph, with their words as the name and the tooltip`, wd.every((x) => x && x.glyph && !x.label && x.glyphHidden === "true") && wd[0].name === "Import world" && wd[1].name === "Export world"
      && wd[0].title.startsWith("Import world: ") && wd[1].title.startsWith("Export world: "), JSON.stringify(wd));
  }
}
await h.size(1920, 1080);

// =================================================================== 2 and 3. the SITE menu and the pairing window, on a second editor
const PORT2 = +new URL(process.env.SUITE_OLD || "http://127.0.0.1:8795").port, B2 = `http://127.0.0.1:${PORT2}`;
const procs = [];
const env = (pairing) => ({ ...process.env, HOME: `${R}/home`, XDG_CONFIG_HOME: `${R}/cfg`, XDG_DATA_HOME: `${R}/data`, XDG_CACHE_HOME: `${R}/cache`, LOCALAPPDATA: `${R}/local`, APPDATA: `${R}/appdata`, SCRAPEDIT_PAIRING_DIR: pairing });
async function editor2(siteUrl, pairing, tag) {
  const cfg = JSON.parse(fs.readFileSync(`${R}/config.json`, "utf8"));
  Object.assign(cfg, { site_url: siteUrl, port: PORT2, install_log: `${R}/install_log-fb102.json` });
  fs.writeFileSync(`${R}/config-fb102-${tag}.json`, JSON.stringify(cfg, null, 1));
  const log = `${R}/server-fb102-${tag}.log`;
  const p = spawn(PY, ["-I", "editor/server.py", "--port", String(PORT2), "--no-browser"], { cwd: REPO, env: { ...env(pairing), SCRAPEDIT_CONFIG: `${R}/config-fb102-${tag}.json` }, stdio: ["ignore", fs.openSync(log, "w"), fs.openSync(log, "a")] });
  procs.push(p);
  for (let i = 0; i < 600; i++) { try { if ((await fetch(`${B2}/editor`)).ok) return p; } catch (_) { /* not yet */ } await wait(250); }
  throw new Error(`the second editor (${tag}) did not start`);
}
const stop = (p) => new Promise((ok) => { if (!p || p.exitCode !== null) return ok(); p.once("exit", ok); p.kill(); setTimeout(ok, 5000); });
async function openOn(level) {
  await page.goto(B2 + "/editor");
  await page.evaluate((n) => { localStorage.setItem("scrapedit.level", n); sessionStorage.clear(); }, level);
  await page.goto(B2 + "/editor");
  await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });
  await h.settle(); await wait(600);
}
// The SITE menu's own items. Its item for a newer editor (the version line, shown only when the site named one) is the
// verline section's: here the status the page reads never names a newer editor, whatever the stand-in site said.
await page.route(/\/api\/site\/status/, async (r) => {
  const real = await (await r.fetch()).json();
  return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ...real, version_line: { ...real.version_line, state: "not_checked" } }) });
});
const siteMenu = async () => {
  await page.click("#mb-site"); await wait(150);
  const r = await page.evaluate(() => { const m = document.getElementById("m-site").getBoundingClientRect(); return { items: [...document.querySelectorAll('#m-site [role="menuitem"]')].filter((x) => !x.hidden).map((x) => { const q = x.getBoundingClientRect(); return [x.textContent.trim(), q.left, q.top, q.width, q.height]; }), menu: [m.left, m.top, m.width, m.height] }; });
  return r;
};
const fakeRun = (...a) => spawn(PY, ["-I", path.join(HERE, "fakesite-run.py"), REPO, ...a], { stdio: ["ignore", "pipe", "inherit"] });

try {
  // a. paired (with an address nothing answers; opening the menu makes no site call)
  fs.mkdirSync(`${R}/fb102-paired`, { recursive: true });
  await new Promise((ok, no) => { const p = fakeRun(`${R}/fb102-paired`, "pair", "http://127.0.0.1:9"); p.on("exit", (c) => c === 0 ? ok() : no(new Error(`pairing exit ${c}`))); });
  let e2 = await editor2("http://127.0.0.1:9", `${R}/fb102-paired`, "paired");
  await openOn("seven-cranes");
  const paired = await siteMenu();
  check("site menu, an editor that is paired: the first item reads The level site", paired.items.map((x) => x[0]).join(" | ") === "The level site | Share this level", paired.items.map((x) => x[0]).join(" | "));
  if (SHOTS) await page.screenshot({ path: `${OUT}/site-menu-paired.png`, clip: { x: 0, y: 0, width: 900, height: 200 } });
  await page.keyboard.press("Escape");
  await page.goto("about:blank");                               // so the page asks nothing of an editor that has stopped
  await stop(e2);

  // b. not paired, with the fake site that gives a code and never allows it
  fs.mkdirSync(`${R}/fb102-code`, { recursive: true });
  const fake = fakeRun(`${R}/fb102-code`, "code");
  procs.push(fake);
  const origin = await new Promise((ok, no) => { let b = ""; fake.stdout.on("data", (d) => { b += d; const m = b.match(/^(http:\/\/127\.0\.0\.1:\d+)\n/); if (m) ok(m[1]); }); fake.on("exit", (c) => no(new Error(`fake site exit ${c}`))); });
  e2 = await editor2(origin, `${R}/fb102-code`, "code");
  await h.ctx.grantPermissions(["clipboard-read", "clipboard-write"], { origin: B2 });
  await openOn("seven-cranes");
  const unpaired = await siteMenu();
  check("site menu, an editor that is not paired: the first item reads Pair to the level site", unpaired.items.map((x) => x[0]).join(" | ") === "Pair to the level site | Share this level", unpaired.items.map((x) => x[0]).join(" | "));
  check("  the menu and its items are the same size and place in both states", JSON.stringify(unpaired.menu) === JSON.stringify(paired.menu) && JSON.stringify(unpaired.items.map((x) => x.slice(1))) === JSON.stringify(paired.items.map((x) => x.slice(1))), `${JSON.stringify(paired.menu)} -> ${JSON.stringify(unpaired.menu)}`);
  if (SHOTS) await page.screenshot({ path: `${OUT}/site-menu-not-paired.png`, clip: { x: 0, y: 0, width: 900, height: 200 } });
  await page.click('#m-site [data-cmd="site"]');
  await page.waitForFunction(() => document.getElementById("modal-title")?.textContent === "The level site" && !!document.querySelector("#modal .site-pair button"), null, { timeout: 15000 });
  check("  it opens the site window, which offers to pair", await page.evaluate(() => document.querySelector("#modal .site-pair button").textContent) === "Pair with the site");
  await page.click("#modal .site-pair button");
  await page.waitForSelector("#modal .site-code", { timeout: 15000 });
  await wait(300);

  const info = () => page.evaluate(() => {
    const q = (s) => document.querySelector(`#modal ${s}`);
    const code = q(".site-code");
    return { code: code.textContent, sel: String(getSelection()), same: code.__mark === true, left: q(".site-left").textContent, copied: q(".site-copied").textContent,
      news: [...document.querySelectorAll("#modal .site-news > *")].map((x) => [x.className, x.getAttribute("role"), x.textContent]), open: !document.getElementById("modal").classList.contains("hidden") };
  });
  // every element of the window but the place Copied shows in: tag, class, words and rectangle
  const rects = () => page.evaluate(() => [...document.querySelectorAll("#modal .modal-box, #modal .modal-box *")].filter((x) => !x.classList.contains("site-copied") && !x.classList.contains("site-left"))
    .map((x) => { const r = x.getBoundingClientRect(); return `${x.tagName}.${x.className} ${[r.left, r.top, r.width, r.height].join(",")}`; }));
  const secs = (t) => { const [m, s] = t.split(":").map(Number); return m * 60 + s; };

  const before = await info();
  check("pairing window: the code shows, with the time left", /^[A-Z0-9]{4}-[A-Z0-9]{4}$/.test(before.code) && /^\d+:\d\d$/.test(before.left), JSON.stringify(before));
  const btn = await page.evaluate(() => { const b = document.querySelector("#modal .site-code-row button"), c = document.querySelector("#modal .site-code").getBoundingClientRect(), r = b.getBoundingClientRect();
    return { text: b.textContent, name: b.getAttribute("aria-label"), title: b.title, beside: r.left >= c.right && r.left - c.right < 40 && r.top < c.bottom && r.bottom > c.top }; });
  check("  Copy is beside the code, with a name for screen readers and a tooltip", btn.text === "Copy" && btn.name === "Copy the pairing code" && btn.title.length > 0 && btn.beside, JSON.stringify(btn));
  if (SHOTS) for (const [w, hh] of SIZES) { await h.size(w, hh); await page.mouse.move(5, 5); await h.shot(`pairing-window-${w}`); }
  if (SHOTS) await h.size(1920, 1080);
  // select the code with one click and keep it selected through five ticks of the countdown
  await page.evaluate(() => { document.querySelector("#modal .site-code").__mark = true; });
  await page.click("#modal .site-code"); await page.mouse.move(5, 5);
  const s0 = await info();
  check("  one click on the code selects all of it", s0.sel === s0.code, JSON.stringify(s0.sel));
  if (SHOTS) await h.shot("pairing-window-code-selected");
  await wait(5300);
  const s1 = await info();
  check("  5 seconds later the countdown has gone on", secs(s0.left) - secs(s1.left) >= 4, `${s0.left} -> ${s1.left}`);
  check("  and the code is still selected, in the same element", s1.sel === s1.code && s1.code === s0.code && s1.same, JSON.stringify(s1));
  // Copy
  await page.evaluate(() => { getSelection().removeAllRanges(); return navigator.clipboard.writeText("not the code"); });
  const r0 = await rects();
  await page.click("#modal .site-code-row button"); await wait(250);
  const c1 = await info(), r1 = await rects(), clip1 = await page.evaluate(() => navigator.clipboard.readText());
  check("  Copy puts the code on the clipboard", clip1 === c1.code, clip1);
  check("  and says Copied beside it", c1.copied === "Copied" && await page.evaluate(() => { const e = document.querySelector("#modal .site-copied"), b = document.querySelector("#modal .site-code-row button").getBoundingClientRect(), r = e.getBoundingClientRect(); return e.getAttribute("role") === "status" && r.left >= b.right && r.width > 0; }), c1.copied);
  check(`  nothing in the window moved when Copied showed (${r1.length} elements)`, JSON.stringify(r0) === JSON.stringify(r1) && r1.length > 20, r0.filter((x, i) => x !== r1[i]).slice(0, 4).join("; "));
  if (SHOTS) for (const [w, hh] of SIZES) { await h.size(w, hh); await page.click("#modal .site-code-row button"); await page.mouse.move(5, 5); await wait(150); await h.shot(`pairing-window-copied-${w}`); }
  if (SHOTS) { await h.size(1920, 1080); await page.click("#modal .site-code-row button"); await wait(100); }
  await wait(4400);
  const c2 = await info(), r2 = await rects();
  check("  Copied goes after a few seconds, and nothing moved then either", c2.copied === "" && JSON.stringify(r0) === JSON.stringify(r2), c2.copied);
  // without the browser's clipboard (as a page that is not allowed it): the older copy command
  await page.evaluate(() => { window.__clip = navigator.clipboard; Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true }); return window.__clip.writeText("not the code"); });
  await page.click("#modal .site-code-row button"); await wait(250);
  const c3 = await info(), clip3 = await page.evaluate(() => window.__clip.readText());
  check("  without navigator.clipboard, Copy still puts the code on the clipboard and says Copied", clip3 === c3.code && c3.copied === "Copied" && c3.news.length === 0, JSON.stringify([clip3, c3.copied, c3.news]));
  // the browser's clipboard refuses: the older copy command again
  await page.evaluate(() => { Object.defineProperty(navigator, "clipboard", { value: { writeText: () => Promise.reject(new Error("refused by the test")) }, configurable: true }); return window.__clip.writeText("not the code"); });
  await page.click("#modal .site-code-row button"); await wait(250);
  const clip4 = await page.evaluate(() => window.__clip.readText());
  check("  when navigator.clipboard refuses, the same", clip4 === c3.code && (await info()).copied === "Copied", clip4);
  // neither way works: said inside the window, which stays open with the code selected
  await page.evaluate(() => { document.execCommand = () => false; });
  await page.click("#modal .site-code-row button"); await wait(250);
  const c5 = await info();
  check("  a copy that fails says so inside the window, which stays open with the code selected", c5.open && c5.copied === "" && c5.news.length === 1 && c5.news[0][0] === "err" && c5.news[0][1] === "alert" && /not copied/.test(c5.news[0][2]) && c5.sel === c5.code, JSON.stringify(c5));
  if (SHOTS) { await page.mouse.move(5, 5); await h.shot("pairing-window-copy-failed"); }
  await wait(2200);
  const c6 = await info();
  check("  and that line stays through the countdown's ticks, the code still selected", c6.news.length === 1 && c6.sel === c6.code && c6.same && secs(c5.left) - secs(c6.left) >= 1, JSON.stringify(c6));
  await page.evaluate(() => { delete document.execCommand; Object.defineProperty(navigator, "clipboard", { value: window.__clip, configurable: true }); });
  await page.click("#modal .site-code-row button"); await wait(250);
  const c7 = await info();
  check("  a copy that works again takes the line away", c7.copied === "Copied" && c7.news.length === 0 && await page.evaluate(() => navigator.clipboard.readText()) === c7.code, JSON.stringify(c7));
  // the keys in the pairing window, while its code shows: round its own controls, never to the editor behind it
  const ring = await ringCheck(page, check, "  the pairing window, its code showing");
  check("  Copy and Stop pairing are among the window's Tab stops", ["Copy", "Stop pairing"].every((t) => ring.ring.some((w) => w.includes(t))), JSON.stringify(ring.ring));
  await page.click('#modal .site-actions button:text-is("Stop pairing")'); await wait(600);
  const end = await page.evaluate(() => ({ code: !!document.querySelector("#modal .site-code"), text: document.querySelector("#modal .site-pair").innerText }));
  check("  Stop pairing takes the code away and offers to pair again", !end.code && /Pairing stopped/.test(end.text) && /Pair with the site/i.test(end.text), end.text.replace(/\s+/g, " "));
  await press("Close"); await wait(300);
  check("  Close closes the window", !(await modalOpen()));
  await page.goto("about:blank");
} finally {
  await Promise.all(procs.map(stop));
}
await h.finish(`${OUT}/results.txt`);
