// Navigation in pinned places (the PLAY | EDIT switch, the player page's BACK) and EDIT THIS LEVEL on every level's
// page.
//  1. The switch (static/js/modeswitch.js) is at the same pixels in the editor and on every screen of the player page,
//     at 1920, 1366 and 900 wide, with the page you are on marked; BACK is at the same pixels on every screen of the
//     player page (its place kept on the menu), and no screen has a BACK or HOME among its action buttons.
//  2. Clicking the other half goes to the other page; from the editor it saves unsaved changes first and stays when
//     the save fails; it comes back to the player screen and to the level that were open. While a build or install
//     runs, the other half and BACK are greyed and do nothing, with the reason as tooltip. In the 3D preview the
//     switch stays live. Escape does what BACK does.
//  3. A level's page offers PLAY and EDIT THIS LEVEL at the same pixels in every status; EDIT THIS LEVEL on a site
//     level that is not on this PC gets it first (no build, no install), says how it went in its own line, and a
//     failed download stays on the page with the reason and the same button to try again.
// Nothing is built, installed or fetched: the build, the install, the site and the edit copy are answered here.
// usage: node nav-check.mjs OUTDIR [noshots]
import { start, BASE } from "../lib.mjs";
const OUT = process.argv[2] || "/tmp/nav-out";
const SHOTS = !process.argv.includes("noshots");
const LEVEL = "four-piles";
const SIZES = [[1920, 1080], [1366, 768], [900, 700]];

const h = await start(OUT, { width: 1366, height: 768 });
const { page, check, wait } = h;
const json = (r, body, status = 200) => r.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// ---------------------------------------------------------------- what the editor's server is made to say
const fake = { building: false, job: null, jobDone: false, level: null, site: null, sitePlay: null, edits: [], sitePlays: [], imports: [], installs: 0, saveFails: false, saves: 0 };
await page.route(/\/api\/build\/progress/, (r) => json(r, fake.building ? { running: true, level: LEVEL, fraction: 0.3, step: "Pouring the scrap", line: "", elapsed: 5 } : { running: false }));
await page.route(/\/api\/install\/job/, (r) => {
  if (fake.job && fake.job.state === "running" && fake.jobDone) fake.job = { ...fake.job, state: "done", phase: "Done", done: 10, message: `Installed ${fake.job.label}. Start a new game to play it.` };
  return json(r, { job: fake.job });
});
await page.route(/\/api\/install$/, (r) => {
  if (r.request().method() !== "POST") return r.fallback();
  fake.installs++;
  fake.job = { kind: "install", state: "running", phase: "Copying level2", done: 1, total: 10, label: `level ${JSON.parse(r.request().postData()).level}`, message: "" };
  return json(r, { ok: true, job: fake.job });
});
await page.route(/\/api\/install\/status/, async (r) => {
  const real = await (await r.fetch()).json();
  const level = new URL(r.request().url()).searchParams.get("level");
  real.running = false; real.job = fake.job;
  if (level) real.build = { ...(real.build || {}), exists: true, built: true, installable: true, up_to_date: true, other_game_version: false, fails: [], warnings: [], built_at: "2026-12-19T10:00:00", folder: `levels/${level}/build`, summary: {} };
  return json(r, real);
});
await page.route(/\/api\/game\/start/, (r) => json(r, { ok: false, state: "off", detail: "" }));
await page.route(/\/api\/play\/start/, (r) => json(r, { ok: true, played: null, removed: [], kept: [], skipped: null }));
await page.route(/\/api\/play\/levels\/[^/?]+(\?|$)/, async (r) => {
  const l = await (await r.fetch()).json();
  return json(r, fake.level ? { ...l, ...fake.level } : l);
});
const SITE = { ok: true, state: "ok", id: "site:far-yard@3", kind: "site", slug: "far-yard", number: 3, name: "Far yard", maker: "a maker", status: "site", level: null, older_level: null,
  picture: null, size_bytes: 412345, world_format: 3, steam_build: "27323992", created_at: "2026-12-10T09:00:00Z", published_at: "2026-12-10T09:00:00Z", page_url: "http://127.0.0.1:9/levels/far-yard",
  content_hash: "0".repeat(64), readable: true, other_build: false, build: null, build_seconds: null, keep: 3, in_game: { level: null }, fetched: false, newer_on_site: false };
await page.route(/\/api\/play\/site\/levels\/[a-z0-9-]+\/\d+(\?|$)/, (r) => (fake.site && fake.site.gone ? json(r, { ok: false, state: "gone", message: "not there", download_page_url: "" }, 404) : json(r, { ...SITE, ...(fake.site || {}) })));
await page.route(/\/api\/play\/site\/levels(\?|$)/, (r) => json(r, { ok: true, state: "ok", levels: [], next_cursor: null, visit_url: "" }));
await page.route(/\/api\/play\/site\/play$/, async (r) => {
  fake.sitePlays.push(JSON.parse(r.request().postData()));
  await new Promise((ok) => setTimeout(ok, 700));
  const a = fake.sitePlay || { status: 200, body: { ok: true, name: "far-yard", reused: false } };
  return json(r, a.body, a.status);
});
await page.route(/\/api\/play\/import$/, (r) => { fake.imports.push(JSON.parse(r.request().postData())); return json(r, { ok: true, name: "blank-map" }); });
await page.route(/\/api\/play\/edit$/, (r) => {
  const level = JSON.parse(r.request().postData()).level;
  fake.edits.push(level);
  return json(r, level === LEVEL ? { ok: true, name: LEVEL, copied: false } : { ok: true, name: LEVEL, copied: true, from: level });   // the copy opens as a level the run has
});
// saves from the editor: counted, answered here (lib.mjs keeps them from the server), refused when asked
await page.route(/\/api\/levels\/[^/]+(\/grid\/[a-z]+)?$/, (r) => {
  if (r.request().method() !== "PUT") return r.fallback();
  fake.saves++;
  return fake.saveFails ? json(r, { ok: false, error: "the disk is full" }, 500) : json(r, { ok: true, modified: "2026-12-19T12:00:00" });
});

// ---------------------------------------------------------------- reading the page
const rect = (sel) => page.evaluate((s) => { const e = document.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map((v) => Math.round(v * 100) / 100); }, sel);
const sw = () => page.evaluate(() => {
  const n = document.querySelector(".modeswitch"); if (!n) return null;
  const r = n.getBoundingClientRect(), a = [...n.querySelectorAll("a")];
  const c = a.find((x) => x.getAttribute("aria-current") === "page"), o = a.find((x) => x !== c);
  const top = document.elementFromPoint(r.left + r.width * 0.75, r.top + r.height / 2), topL = document.elementFromPoint(r.left + r.width * 0.25, r.top + r.height / 2);
  return { rect: [r.left, r.top, r.width, r.height].map((v) => Math.round(v * 100) / 100), labels: a.map((x) => x.textContent), current: c ? c.textContent : null, count: document.querySelectorAll(".modeswitch").length,
    off: o.getAttribute("aria-disabled") === "true", title: o.title, reach: n.contains(top) && n.contains(topL), look: getComputedStyle(c).backgroundColor + getComputedStyle(o).color + getComputedStyle(n).font };
});
const back = () => page.evaluate(() => {
  const b = document.getElementById("back"), r = b.getBoundingClientRect();
  const inRows = [...document.querySelectorAll("#screen .actions a, #screen .actions button, #screen .panel button")].filter((e) => /\b(BACK|HOME)\b/.test(e.textContent) && !/PUT THE ORIGINAL GAME BACK|YES, PUT IT BACK/.test(e.textContent)).map((e) => e.textContent);
  return { rect: [r.left, r.top, r.width, r.height].map((v) => Math.round(v * 100) / 100), shown: getComputedStyle(b).visibility !== "hidden", off: b.getAttribute("aria-disabled") === "true", title: b.title, href: b.getAttribute("href"), inRows,
    barScroll: document.documentElement.scrollHeight > innerHeight + 1 || document.body.scrollHeight > innerHeight + 1 };
});
const hash = () => page.evaluate(() => location.hash);
const playAt = async (hsh, sel) => { await page.evaluate((x) => { location.hash = x; }, hsh); await page.waitForSelector(sel, { timeout: 30000 }); await wait(350); };
const levelId = encodeURIComponent(`level:${LEVEL}`);
const shot = async (name) => { if (SHOTS) await h.shot(name); };

// ---------------------------------------------------------------- 1. the same pixels everywhere
await page.goto(`${BASE}/play`);
await page.waitForSelector(".menu", { timeout: 30000 });
const editorRects = {}, playerLook = {};
for (const [w, hh] of SIZES) {
  await h.size(w, hh);
  const views = [];
  const take = async (name, wantBack, wantOff = false) => { const s = await sw(), b = await back(); views.push({ name, s, b, wantBack, wantOff }); };
  fake.level = null; fake.site = null; fake.job = null; fake.jobDone = false;
  await playAt("#/", ".menu"); await take("menu", false);
  if (w !== 1920) await shot(`player-menu-${w}`);
  await playAt("#/levels", ".list"); await take("levels list", true);
  if (w !== 1920) await shot(`player-levels-${w}`);
  await playAt(`#/level/${levelId}`, ".actions.start"); await take("a level", true);
  if (w !== 1920) await shot(`player-level-${w}`);
  await playAt("#/options", ".opts"); await take("options", true);
  if (w !== 1920) await shot(`player-options-${w}`);
  fake.site = { gone: true };
  await page.evaluate((x) => { location.hash = x; }, `#/level/${encodeURIComponent("site:far-yard@3")}`);
  await page.waitForFunction(() => /NOT ON THE SITE/.test(document.querySelector("#screen h1")?.textContent || ""), null, { timeout: 30000 });
  await take("a level the site no longer has", true);
  fake.site = null;
  // PLAY: the wait screen while the install runs, then the done screen
  await playAt(`#/level/${levelId}`, ".actions.start");
  await page.click(".actions.start .primary");
  await page.waitForSelector(".segs[role=progressbar]", { timeout: 30000 });
  await page.waitForFunction(() => document.getElementById("back").getAttribute("aria-disabled") === "true", null, { timeout: 8000 }).catch(() => {});
  await wait(300);
  await take("getting a level ready", true, true);
  if (w !== 1920) await shot(`player-wait-${w}`);
  const before = await hash();
  await page.click("#back", { force: true }); await page.keyboard.press("Escape");
  await page.evaluate(() => document.querySelector('.modeswitch a[data-mode="edit"]').click());
  await wait(300);
  check(`${w} wide: while a level is made ready, BACK, Escape and the switch do nothing`, (await hash()) === before && new URL(page.url()).pathname === "/play");
  fake.jobDone = true;
  await page.waitForSelector(".nextsteps", { timeout: 30000 });
  await page.waitForFunction(() => document.getElementById("back").getAttribute("aria-disabled") !== "true", null, { timeout: 8000 }).catch(() => {});
  await wait(300);
  await take("the level is in the game", true);
  if (w !== 1920) await shot(`player-done-${w}`);
  fake.job = null; fake.jobDone = false;
  // a stopped screen: the install is refused
  await playAt(`#/level/${levelId}`, ".actions.start");
  await page.route(/\/api\/install$/, (r) => json(r, { ok: false, error: "the backup could not be checked" }, 409), { times: 1 });
  await page.click(".actions.start .primary");
  await page.waitForFunction(() => /COULD NOT BE PUT IN THE GAME/.test(document.body.innerText), null, { timeout: 30000 });
  await page.waitForFunction(() => document.getElementById("back").getAttribute("aria-disabled") !== "true", null, { timeout: 8000 }).catch(() => {});
  await take("a stopped install", true);
  await page.keyboard.press("Escape"); await wait(300);
  check(`${w} wide: on a stopped screen Escape goes back to the level, as BACK does`, (await hash()) === `#/level/${levelId}`, await hash());

  const s0 = views[0].s, b0 = views[0].b;
  check(`${w} wide: the switch is at the same pixels on all ${views.length} screens of the player page, once, PLAY marked`,
    views.every((v) => same(v.s.rect, s0.rect) && v.s.count === 1 && v.s.current === "PLAY" && same(v.s.labels, ["PLAY", "EDIT"]) && v.s.reach), JSON.stringify(views.map((v) => [v.name, v.s.rect, v.s.reach])));
  check(`${w} wide: BACK is at the same pixels on all of them, at the top left, shown wherever there is somewhere to go back to and its place kept on the menu`,
    views.every((v) => same(v.b.rect, b0.rect) && v.b.shown === v.wantBack) && b0.rect[0] < 20 && b0.rect[1] < 20 && b0.rect[2] > 60, JSON.stringify(views.map((v) => [v.name, v.b.rect, v.b.shown])));
  check(`${w} wide: no screen has a BACK or HOME among its own buttons`, views.every((v) => v.b.inRows.length === 0), JSON.stringify(views.map((v) => v.b.inRows)));
  check(`${w} wide: BACK and the switch are greyed with the reason only while a level is made ready`,
    views.every((v) => v.b.off === v.wantOff && v.s.off === v.wantOff && (!v.wantOff || (/made ready/.test(v.b.title) && /made ready|being built|install/.test(v.s.title)))), JSON.stringify(views.map((v) => [v.name, v.b.off, v.s.off, v.b.title])));
  check(`${w} wide: the page itself never scrolls, so the bar cannot shift`, views.every((v) => !v.b.barScroll));
  playerLook[w] = s0;
}

// the editor, at the same sizes
await h.open(LEVEL);
for (const [w, hh] of SIZES) {
  await h.size(w, hh);
  const s = await sw();
  editorRects[w] = s;
  const bar = await page.evaluate(() => {
    const kids = [...document.querySelectorAll("#menubar > *:not(.dd-menu):not(.grow), #menubar .bar > *")].filter((e) => !e.classList.contains("bar") && e.getBoundingClientRect().width > 0 && getComputedStyle(e).visibility !== "hidden");
    const rs = kids.map((e) => { const r = e.getBoundingClientRect(); return { n: (e.id || e.dataset.cmd || e.className || e.tagName).toString().slice(0, 20), l: r.left, r: r.right, t: r.top, b: r.bottom, cut: e.scrollWidth > e.clientWidth + 1 && !e.classList.contains("levelname") && !e.classList.contains("save-slot") }; });
    const over = [];
    for (let i = 0; i < rs.length; i++) for (let j = i + 1; j < rs.length; j++) if (rs[i].l < rs[j].r - 0.5 && rs[j].l < rs[i].r - 0.5) over.push(`${rs[i].n}/${rs[j].n}`);
    return { off: rs.filter((x) => x.l < -0.5 || x.r > innerWidth + 0.5).map((x) => x.n), cut: rs.filter((x) => x.cut).map((x) => x.n), over, nameWidth: document.querySelector(".levelname").getBoundingClientRect().width,
      scroll: document.documentElement.scrollWidth > innerWidth };
  });
  check(`${w} wide: the editor's switch is at the same pixels as the player page's, with the same look, EDIT marked`,
    same(s.rect, playerLook[w].rect) && s.current === "EDIT" && same(s.labels, ["PLAY", "EDIT"]) && s.count === 1 && s.reach && !s.off, `editor ${JSON.stringify(s.rect)} player ${JSON.stringify(playerLook[w].rect)}`);
  check(`${w} wide: nothing on the editor's top bar is off the bar, cut or overlapping, and the level's name still shows`, bar.off.length === 0 && bar.cut.length === 0 && bar.over.length === 0 && bar.nameWidth >= 60 && !bar.scroll, JSON.stringify(bar));
  check(`${w} wide: the Game menu no longer has its own way to the player page`, await page.evaluate(() => !/Play levels/.test(document.getElementById("m-game").textContent)));
  if (w !== 1920) await shot(`editor-${w}`);
}
check("the two halves look the same on both pages (colours and font)", SIZES.every(([w]) => editorRects[w].look.replace(/EDIT|PLAY/g, "") === playerLook[w].look.replace(/EDIT|PLAY/g, "")), `${editorRects[1366].look} | ${playerLook[1366].look}`);
console.log(`RECTS switch ${SIZES.map(([w]) => `${w}: ${JSON.stringify(playerLook[w].rect)}`).join("  ")}`);

// ---------------------------------------------------------------- 2. switching
const dialogs = [];
page.on("dialog", (d) => { dialogs.push(d.type()); d.accept().catch(() => {}); });
await h.size(1366, 768);
// in the 3D preview the switch stays live
await page.click("#p3d-switch");
await page.waitForFunction(() => document.getElementById("p3d-switch").getAttribute("aria-pressed") === "true", null, { timeout: 30000 });
await wait(600);
const in3d = await sw();
check("editor, 3D preview: the switch is where it was, uncovered and live", same(in3d.rect, editorRects[1366].rect) && in3d.reach && !in3d.off, JSON.stringify(in3d.rect));
await shot("editor-3d-1366");
await page.click("#p3d-switch"); await wait(500);
// with unsaved changes and a save that fails: stays, says why, nothing lost
await h.E("(await import('/static/js/history.js')).markDirty();");
fake.saveFails = true; fake.saves = 0;
await page.evaluate(() => document.querySelector('.modeswitch a[data-mode="play"]').click());
await wait(1500);
const stay = await page.evaluate(async () => ({ path: location.pathname, dirty: (await import("/static/js/state.js")).S.dirty, toast: document.getElementById("toast").innerText }));
check("editor, unsaved changes and the save fails: the editor stays, says the save failed and keeps the changes", stay.path === "/editor" && stay.dirty === true && fake.saves > 0 && /Saving failed|Not saved/.test(stay.toast), JSON.stringify(stay));
await shot("editor-save-failed-1366");
for (let i = h.errors.length - 1; i >= 0; i--) if (/status of 500/.test(h.errors[i])) h.errors.splice(i, 1);
// while a build runs: greyed, inert, with the reason
fake.saveFails = false; fake.building = true;
await page.waitForFunction(() => document.querySelector('.modeswitch a[data-mode="play"]').getAttribute("aria-disabled") === "true", null, { timeout: 8000 }).catch(() => {});
const held = await sw();
await page.evaluate(() => document.querySelector('.modeswitch a[data-mode="play"]').click());
await wait(600);
check("editor, a build runs: the PLAY half is greyed with the reason, a click does nothing, and nothing moved",
  held.off && /being built/.test(held.title) && same(held.rect, editorRects[1366].rect) && new URL(page.url()).pathname === "/editor", JSON.stringify(held));
await shot("editor-building-1366");
fake.building = false;
await page.waitForFunction(() => document.querySelector('.modeswitch a[data-mode="play"]').getAttribute("aria-disabled") !== "true", null, { timeout: 8000 }).catch(() => {});
// with unsaved changes and a save that works: saved first, then the player page
await h.E("(await import('/static/js/history.js')).markDirty();");   // (the editor's own save every 15 seconds may have run meanwhile)
fake.saves = 0;
await page.evaluate(() => document.querySelector('.modeswitch a[data-mode="play"]').click());
await page.waitForURL(/\/play/, { timeout: 20000 });
await page.waitForSelector(".modeswitch", { timeout: 20000 });
check("editor, unsaved changes: the switch saves first, then opens the player page with no leave question", fake.saves >= 1 && dialogs.length === 0 && new URL(page.url()).pathname === "/play", `saves ${fake.saves} dialogs ${dialogs}`);
// the player page: to a level, over to the editor and back to that level's page
await playAt(`#/level/${levelId}`, ".actions.start");
await page.evaluate(() => document.querySelector('.modeswitch a[data-mode="play"]').click()); await wait(200);
check("player page: a click on the half you are on does nothing", (await hash()) === `#/level/${levelId}` && new URL(page.url()).pathname === "/play");
await page.evaluate(() => document.querySelector('.modeswitch a[data-mode="edit"]').click());
await page.waitForURL(/\/editor/, { timeout: 20000 });
await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });
await h.settle();
const reopened = await page.evaluate(async () => (await import("/static/js/state.js")).S.name);
check("player page: EDIT opens the editor on the level it had open", reopened === LEVEL, `${reopened} ${page.url()}`);
await page.evaluate(() => document.querySelector('.modeswitch a[data-mode="play"]').click());
await page.waitForURL(/\/play/, { timeout: 20000 });
await page.waitForSelector(".actions.start", { timeout: 20000 });
check("editor: PLAY comes back to the player screen that was open (the level's page)", (await hash()) === `#/level/${levelId}`, await hash());
// a build elsewhere: BACK and the switch grey on the player page too
fake.building = true;
await page.waitForFunction(() => document.getElementById("back").getAttribute("aria-disabled") === "true", null, { timeout: 8000 }).catch(() => {});
const pb = await back(), ps = await sw();
await page.click("#back", { force: true }); await wait(300);
check("player page, a build runs: BACK and the EDIT half are greyed with the reason and do nothing", pb.off && ps.off && /being built/.test(pb.title) && /being built/.test(ps.title) && (await hash()) === `#/level/${levelId}`);
fake.building = false;
await page.waitForFunction(() => document.getElementById("back").getAttribute("aria-disabled") !== "true", null, { timeout: 8000 }).catch(() => {});
await page.click("#back"); await wait(400);
check("player page: BACK on a level goes to the list, and BACK there to the menu", (await hash()) === "#/levels" && (await (async () => { await page.click("#back"); await wait(400); return hash(); })()) === "#/");
check("player page: the menu keeps PLAY A LEVEL, MAKE A LEVEL and OPTIONS, and OPTIONS has no second way to the editor",
  await (async () => { const m = await page.evaluate(() => [...document.querySelectorAll(".menu a")].map((a) => a.textContent)); await playAt("#/options", ".opts"); return same(m, ["PLAY A LEVEL", "MAKE A LEVEL", "OPTIONS"]) && !(await page.evaluate(() => /OPEN THE EDITOR/.test(document.body.innerText))); })());

// ---------------------------------------------------------------- 3. EDIT THIS LEVEL on every level's page
const siteId = encodeURIComponent("site:far-yard@3");
const buttons = () => page.evaluate(() => {
  const r = (e) => { const b = e.getBoundingClientRect(); return [b.left, b.top, b.width, b.height].map((v) => Math.round(v * 100) / 100); };
  const row = [...document.querySelectorAll(".actions.start > *")];
  const note = document.querySelector(".editnote");
  const seen = (e) => getComputedStyle(e).visibility !== "hidden";
  return { labels: row.map((e) => e.textContent), rects: row.map(r), seen: row.map(seen), primary: row.map((e) => e.classList.contains("primary")), back: r(document.getElementById("back")),
    note: note.textContent, noteCls: note.className, noteFits: note.scrollHeight <= note.clientHeight + 1, noteRect: r(note),
    others: [...document.querySelectorAll("#screen a[href], #screen button, #screen summary")].filter((e) => !e.closest(".actions.start") && e.getBoundingClientRect().width > 0).map((e) => `${e.textContent.trim().slice(0, 20)} ${r(e)}`) };
});
for (const [w, hh] of [[1366, 768], [900, 700]]) {
  await h.size(w, hh);
  const seenAt = [];
  for (const [name, patch, wantPlay, wantEdit, words] of [
    ["not built yet", { status: "not_built", fetched: false }, true, true, "EDIT THIS LEVEL opens it in the editor"],
    ["ready to play", { status: "ready", fetched: false }, true, true, "EDIT THIS LEVEL opens it in the editor"],
    ["in the game", { status: "in_game", fetched: false }, false, true, "EDIT THIS LEVEL opens it in the editor"],
    ["fetched for playing", { status: "ready", fetched: true }, true, true, "opens your own copy of it in the editor"]]) {
    fake.level = patch;
    await playAt("#/levels", ".list"); await playAt(`#/level/${levelId}`, ".actions.start");
    const b = await buttons();
    seenAt.push([name, b]);
    check(`${w} wide, on this PC, ${name}: PLAY ${wantPlay ? "is the primary button" : "is not offered, its place kept"}, EDIT THIS LEVEL is offered, and the line says what it will do`,
      same(b.labels, ["PLAY", "EDIT THIS LEVEL"]) && b.seen[0] === wantPlay && b.seen[1] === wantEdit && b.primary[0] && !b.primary[1] && b.note.includes(words) && b.noteFits, JSON.stringify([b.labels, b.seen, b.note]));
    if (name === "not built yet" || name === "in the game") await shot(`level-page-edit-${name.replace(/ /g, "-")}-${w}`);
  }
  fake.level = null;
  for (const [name, patch, wantPlay, wantEdit, words] of [
    ["on the site, not on this PC", {}, true, true, "downloads this level (403 KB) and opens your own copy in the editor. Nothing is put in the game."],
    ["on the site and on this PC", { level: LEVEL, status: "ready", fetched: true }, true, true, "opens your own copy of it in the editor"],
    ["a newer version on the site", { status: "newer", older_level: LEVEL }, true, true, "downloads this level"],
    ["made for another build of the game", { other_build: true }, true, true, "downloads this level"],
    ["in a format this editor does not read", { readable: false, world_format: 9 }, false, false, ""]]) {
    fake.site = patch;
    await playAt("#/levels", ".list"); await playAt(`#/level/${siteId}`, ".actions.start");
    const b = await buttons();
    seenAt.push([`site: ${name}`, b]);
    check(`${w} wide, ${name}: PLAY ${wantPlay ? "primary" : "not offered"}, EDIT THIS LEVEL ${wantEdit ? "offered" : "not offered"}, each in its place`,
      same(b.labels, ["PLAY", "EDIT THIS LEVEL"]) && b.seen[0] === wantPlay && b.seen[1] === wantEdit && b.note.includes(words) && b.noteFits, JSON.stringify([b.seen, b.note]));
    if (name === "made for another build of the game") check(`${w} wide: a level made for another build says so, for playing and editing`, await page.evaluate(() => /made for a different build of the game.*can still be played and edited/.test(document.querySelector(".say").innerText)));
    if (name === "in a format this editor does not read") check(`${w} wide: a level this editor cannot read says a newer editor may read it`, await page.evaluate(() => /A newer editor may read it/.test(document.querySelector(".say").innerText)));
    if (name === "on the site, not on this PC") await shot(`level-page-edit-site-${w}`);
  }
  const first = seenAt[0][1];
  check(`${w} wide: PLAY, EDIT THIS LEVEL and BACK are at the same pixels in all ${seenAt.length} statuses, on one row`,
    seenAt.every(([, b]) => same(b.rects, first.rects) && same(b.back, first.back)) && first.rects[0][1] === first.rects[1][1], JSON.stringify(seenAt.map(([n, b]) => [n, b.rects])));

  // EDIT THIS LEVEL on a site level that is not here: got first, then the copy opens
  fake.site = {}; fake.sitePlay = null; fake.sitePlays.length = 0; fake.edits.length = 0; fake.installs = 0;
  await playAt("#/levels", ".list"); await playAt(`#/level/${siteId}`, ".actions.start");
  const b0 = await buttons();
  await page.click(".actions.start .big:nth-child(2)");
  await wait(250);
  const during = await buttons();
  check(`${w} wide, site level: EDIT THIS LEVEL says it is getting the level, in its own line, and nothing moves`,
    /Getting the level from the site \(403 KB\)/.test(during.note) && same(during.rects, b0.rects) && same(during.others, b0.others) && same(during.noteRect, b0.noteRect), during.note);
  if (w === 1366) await shot("level-page-edit-site-getting-1366");
  await page.waitForURL(/\/editor\?level=/, { timeout: 20000 });
  check(`${w} wide, site level: it was fetched once with the play route, copied with the edit route, the editor opened on the copy, and nothing was built or installed`,
    same(fake.sitePlays, [{ slug: "far-yard", number: 3 }]) && same(fake.edits, ["far-yard"]) && fake.installs === 0 && new URL(page.url()).searchParams.get("level") === LEVEL, JSON.stringify([fake.sitePlays, fake.edits, page.url()]));
  await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });
  await page.goto(`${BASE}/play#/levels`); await page.waitForSelector(".list", { timeout: 20000 });

  // what can go wrong, each said in the line, on the page, with the same button to try again
  for (const [kind, status, want] of [["download", 502, /download from the site failed.*press EDIT THIS LEVEL again/], ["gone", 404, /does not have this version any more/],
    ["too_old", 426, /Get the newer editor from the site/], ["check", 422, /did not pass the editor's checks/], ["format", 422, /format this editor does not read/], ["hash", 502, /not the one the site describes.*Press EDIT THIS LEVEL again/]]) {
    fake.sitePlay = { status, body: { ok: false, error: `technical: ${kind}`, kind } }; fake.edits.length = 0;
    await playAt("#/levels", ".list"); await playAt(`#/level/${siteId}`, ".actions.start");
    const a0 = await buttons();
    await page.click(".actions.start .big:nth-child(2)");
    await page.waitForFunction(() => document.querySelector(".editnote").classList.contains("err"), null, { timeout: 10000 }).catch(() => {});
    const a = await buttons();
    check(`${w} wide, site level, ${kind}: said in the line on the page, nothing moved, no copy made, the button still there`,
      want.test(a.note) && /err/.test(a.noteCls) && a.noteFits && same(a.rects, a0.rects) && same(a.others, a0.others) && fake.edits.length === 0 && (await hash()) === `#/level/${siteId}`, a.note);
    if (kind === "download" && w === 1366) await shot("level-page-edit-site-failed-1366");
    if (kind === "download") {                           // and the same button tries again
      fake.sitePlay = null;
      await page.click(".actions.start .big:nth-child(2)");
      await page.waitForURL(/\/editor\?level=/, { timeout: 20000 });
      check(`${w} wide, site level: after a failed download the same button tries again and opens the editor`, same(fake.edits, ["far-yard"]));
      await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });
      await page.goto(`${BASE}/play#/levels`); await page.waitForSelector(".list", { timeout: 20000 });
    }
  }
  for (let i = h.errors.length - 1; i >= 0; i--) if (/status of (4|5)\d\d/.test(h.errors[i])) h.errors.splice(i, 1);
  fake.sitePlay = null; fake.site = null;
}
// a level of your own opens as it is; a shipped example that is not imported yet is imported first
fake.edits.length = 0;
await playAt(`#/level/${levelId}`, ".actions.start");
await page.click(".actions.start .big:nth-child(2)");
await page.waitForURL(/\/editor\?level=/, { timeout: 20000 });
check("a level on this PC: EDIT THIS LEVEL asks the edit route for it and opens the editor on what it names", same(fake.edits, [LEVEL]) && new URL(page.url()).searchParams.get("level") === LEVEL);
await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });
await page.route(/\/api\/play\/examples\/[^/?]+(\?|$)/, (r) => json(r, { id: "example:blank-map.scrapworld", kind: "example", file: "blank-map.scrapworld", name: "blank-map", level: null, maker: "", notes: "", pieces: 0, status: "not_built", picture: null, build: null, build_seconds: null, keep: 3, fetched: false }));
fake.edits.length = 0; fake.imports.length = 0;
await page.goto(`${BASE}/play#/level/${encodeURIComponent("example:blank-map.scrapworld")}`);
await page.waitForSelector(".actions.start", { timeout: 20000 });
const ex = await buttons();
await page.click(".actions.start .big:nth-child(2)");
await page.waitForURL(/\/editor\?level=/, { timeout: 20000 });
check("a shipped example not imported yet: PLAY and EDIT THIS LEVEL are offered, and EDIT imports it, then asks for the copy",
  same(ex.seen, [true, true]) && same(fake.imports, [{ file: "blank-map.scrapworld" }]) && same(fake.edits, ["blank-map"]), JSON.stringify([fake.imports, fake.edits]));
await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });

await h.finish(`${OUT}/results.txt`);
