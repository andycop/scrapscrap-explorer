// Cancel build (#103), as the pages show it. The editor's Build window: Cancel build in its button row from the moment
// the window opens, in the same place to the pixel (and the window the same size) while the level is saved, the build
// starts, the step is short or two lines long and the time left changes, and while the build is being cancelled.
// Pressed, it asks the server once (POST /api/build/cancel with the level) and no question; the window says Cancelling
// the build, and Build cancelled in the same window when the build request answers cancelled, with Close only. Pressed
// while the level is being saved: the build is not started. A build that had finished before the cancel reached it:
// its report, a line in the report that says so (no toast), and no install.
// The keys: Tab and Shift+Tab from the open Build window reach Cancel build and More detail and never leave the window
// (the hidden Stop waiting line is no stop), and the same in the cancelled window.
// A cancel the server does not take: said in the window's own line (no toast), nothing moves, Cancel build can be
// pressed again. A cancelled build whose work folder could not be removed, or whose kept files could not be put back:
// said in the same window, which keeps its size, with where under More detail.
// The player page: CANCEL on the wait screen, in a fixed place, while the level is being built; CANCELLING...; the
// cancelled screen with TRY AGAIN, BACK in the bar live again; TRY AGAIN after a reload builds the level again (the page
// starts the run with PLAY's own first step); the screen for a build that had finished first; after a
// reload, a cancelled build said as cancelled although the level's build before it is ready and up to date (the
// server's progress answer says how the last build ended); what the server adds to a cancelled build, on the cancelled
// screen. The first-start page:
// its Cancel, in a fixed place, and the cancelled screen.
// How: as in physnote, the server's answers to the build, its progress, the cancel and the install status are made
// here, so no build runs and nothing is cancelled on the server. PLAY and Try a level now are never pressed: the wait
// screens are reached as a reload finds a build running (#/ready/<id>, /welcome). Install and restore requests are
// refused, and counted.
// usage: node cancel-check.mjs OUTDIR [noshots]
import { start, BASE, ringCheck } from "../lib.mjs";
const OUT = process.argv[2] || "/tmp/cancel-out";
const SHOTS = !process.argv.includes("noshots");
const LEVEL = "four-piles";
const SIZES = [[1920, 1080], [1366, 768]];
const json = (r, body, status = 200) => r.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// What the server answers: a build that runs (P), none (IDLE), a build cancelled, a build finished.
const P = (over = {}) => ({ running: true, level: LEVEL, elapsed: 20, estimate: 140, remaining: 120, fraction: 0.15, basis: "last build",
  planned: 140, step: "Pouring the scrap", line: "", early: false, cancelling: false, ...over });
const IDLE = { running: false, level: null, elapsed: 0, estimate: null, remaining: null, fraction: null, basis: null, planned: null, step: "",
  line: "", early: false, cancelling: false };
const CANCELLED = { ok: false, built: false, cancelled: true, fails: [], warnings: [], message: "The build was cancelled. The level's last build is as it was." };
const BUILT = { ok: true, connected: true, built: true, fails: [], warnings: [], without_physics: null, written: "levels/four-piles/build",
  files: ["level2", "sharedassets2.assets", "stats.json"], preview: false, summary: { seconds: 41 }, report: { level: LEVEL } };
// the steps a build goes through, as the server words them; the longest step the server makes, and a first guess
const STEPS = [
  P({ step: "Reading the level", early: true, remaining: 160, fraction: 0.02, basis: "pieces" }),
  P({ step: "Pouring the scrap", early: true, remaining: 150, fraction: 0.08 }),
  P({ step: "Physics: scrap coming to rest (1,234 of 1,234 areas, 1,234 reused from the last build)", remaining: 3725, fraction: 0.45,
    line: "physics pass 2 of 4: 45 tiles, 58,696 pieces, 3,241 pieces of earlier passes fell again, 132.0 s; 0 of the tiles reused\nand a second line\nand a third" }),
  P({ step: "Physics: scrap coming to rest (12 of 185 areas)", remaining: 61, fraction: 0.3 }),
  P({ step: "Writing the game files", remaining: 4, fraction: 0.97 }),
  P({ step: "Writing the game files", remaining: 0.5, fraction: 0.99 }),
];

// One page's stand-in server: progress, cancel, build, install status, play start; install and restore refused.
async function serve(pg) {
  const s = { prog: IDLE, cancels: [], builds: 0, answer: null, release: null, upToDate: false, installs: 0, finishedFirst: false, hold: null, saves: 0 };
  await pg.route(/\/api\/.*(install|restore)/, (r) => (r.request().method() === "GET" ? r.fallback() : (s.installs++, r.abort())));
  await pg.route(/\/api\/install\/status/, (r) => json(r, { running: false, build: { exists: true, installable: true, up_to_date: s.upToDate } }));
  await pg.route(/\/api\/build\/progress/, (r) => json(r, s.prog));
  await pg.route(/\/api\/build\/cancel$/, (r) => {
    if (r.request().method() !== "POST") return r.fallback();
    const b = JSON.parse(r.request().postData() || "{}");
    s.cancels.push(b);
    if (s.cancelFails) return json(r, { error: "the stand-in server refuses this cancel" }, 500);
    if (s.finishedFirst) s.prog = IDLE;                 // (as the server: its build had ended, so it builds nothing now)
    if (s.finishedFirst || !s.prog.running || b.level !== s.prog.level) return json(r, { cancelling: false, level: null });
    s.prog = { ...s.prog, cancelling: true, step: "Cancelling the build" };
    return json(r, { cancelling: true, level: b.level });
  });
  await pg.route(/\/api\/levels\/[^/]+\/build$/, async (r) => {
    if (r.request().method() !== "POST") return r.fallback();
    s.builds++;
    await new Promise((ok) => { s.release = ok; });
    s.release = null;
    return json(r, s.answer);
  });
  await pg.route(/\/api\/levels\/[^/]+$/, async (r) => {  // the level's save: held while s.hold is set
    if (r.request().method() !== "PUT") return r.fallback();
    s.saves++;
    if (s.hold) await s.hold;
    return json(r, { ok: true, modified: new Date().toISOString() });
  });
  await pg.route(/\/api\/play\/start$/, (r) => json(r, { ok: true }));
  s.end = async (answer, prog = IDLE) => {               // the build request answers, and the server builds no more
    for (let i = 0; i < 100 && !s.release; i++) await new Promise((ok) => setTimeout(ok, 100));
    s.answer = answer; s.prog = prog;
    if (s.release) s.release();
  };
  return s;
}
// In each page: the rectangle of a control ([left, top, width, height]); of a line of text only its top and height (its
// width follows its words, centred; a line that grows taller or moves down is what would move the controls); and the
// label a button shows (of a button with two labels in one place, .twolabel, the one not hidden).
const HELP = `
window.__r2 = (v) => Math.round(v * 100) / 100;
window.__box = (e) => { if (!e) return null; const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(__r2); };
window.__row = (e) => { if (!e) return null; const r = e.getBoundingClientRect(); return [r.top, r.height].map(__r2); };
window.__label = (b) => { const s = [...b.querySelectorAll("span")].find((x) => getComputedStyle(x).visibility === "visible"); return s ? s.textContent : b.textContent; };`;

const h = await start(OUT, { width: 1920, height: 1080 });
const { page, check, wait } = h;
await page.addInitScript(HELP);
const dialogs = [], failed = [];
page.on("dialog", (d) => { dialogs.push(d.message()); d.dismiss().catch(() => {}); });
page.on("requestfailed", (r) => failed.push(`${r.method()} ${r.url().replace(BASE, "")} (${(r.failure() || {}).errorText})`));
const S = await serve(page);

// ---------------------------------------------------------------- the editor's Build window
// the Build window, Cancel build and the window's other controls (rectangles), and its lines of text (top and height)
const rects = () => page.evaluate(() => {
  const out = {}, body = document.getElementById("modal-body");
  out.window = __box(document.querySelector(".modal-box"));
  out.cancel = __box([...document.querySelectorAll("#modal-actions button")].find((b) => /^Cancel/.test(b.textContent)));
  for (const [k, sel] of [["bar", ".segs"], ["stop", ".stop"], ["more", "details.more summary"]]) out[k] = __box(body.querySelector(sel));
  for (const [k, sel] of [["tag", ".wtag"], ["name", "h1"], ["step", ".step"], ["left", ".left"]]) out[k] = __row(body.querySelector(sel));
  return out;
});
const cancelBtn = () => page.evaluate(() => { const b = [...document.querySelectorAll("#modal-actions button")].find((x) => /^Cancel/.test(x.textContent)); return b ? { text: __label(b), disabled: b.disabled } : null; });
const stepText = () => page.evaluate(() => document.querySelector(".build-progress .step").textContent);
const leftText = () => page.evaluate(() => document.querySelector(".build-progress .left").textContent);
const buttons = () => page.evaluate(() => [...document.querySelectorAll("#modal-actions button")].map((b) => __label(b)));
const windowText = () => page.evaluate(() => document.getElementById("modal-body").innerText.replace(/\s+/g, " "));
const modalOpen = () => page.evaluate(() => !document.getElementById("modal").classList.contains("hidden"));
const startBuild = async () => {
  await page.evaluate(() => document.querySelector('[data-cmd="build"]').click());
  await page.waitForSelector(".build-progress", { timeout: 20000 });
};
const pressCancel = async () => {
  const b = await page.$$("#modal-actions button");
  for (const x of b) if (/^Cancel/.test(await x.textContent())) { await x.click(); break; }
  await wait(300);
};
const toastText = () => page.evaluate(() => { const t = document.getElementById("toast"); return t.classList.contains("show") ? t.textContent : ""; });
const noteText = () => page.evaluate(() => document.querySelector("#modal-body details.more .note").textContent);
const sayLine = () => page.evaluate(() => { const p = [...document.querySelectorAll("#modal-body > .waitpanel > p")].find((x) => !x.classList.contains("stop") && !x.classList.contains("physnote")); return { text: p.textContent, err: p.classList.contains("err"), role: p.getAttribute("role") }; });
const closeWindow = async () => { await page.evaluate(() => [...document.querySelectorAll("#modal-actions button")].find((b) => b.textContent === "Close").click()); await wait(300); };

await h.open(LEVEL);
for (const [w, hh] of SIZES) {
  await h.size(w, hh);
  const tag = `${w}`;

  // -- Cancel build while the build runs
  S.prog = STEPS[0]; S.cancels = []; S.builds = 0; S.installs = 0; dialogs.length = 0; S.finishedFirst = false;
  await startBuild();
  const r0 = await rects(), b0 = await cancelBtn();
  check(`${tag}: the Build window has Cancel build in its button row from the moment it opens, and nothing else to press`,
    !!r0.cancel && b0 && b0.text === "Cancel build" && !b0.disabled && same(await buttons(), ["Cancel build"]), JSON.stringify(await buttons()));
  // -- the keys in the open Build window
  const stopIdle = await page.evaluate(() => { const p = document.querySelector("#modal-body .stop"), b = p.querySelector("button");
    return { hidden: getComputedStyle(p).visibility === "hidden", inert: p.hasAttribute("inert"), disabled: b.disabled, focusable: (b.focus(), document.activeElement === b) }; });
  check(`${tag}: the Stop waiting line keeps its room but is no control while it is not offered (hidden, inert, its button disabled, cannot take the focus)`,
    stopIdle.hidden && stopIdle.inert && stopIdle.disabled && !stopIdle.focusable && r0.stop && r0.stop[3] > 0, JSON.stringify([stopIdle, r0.stop]));
  const keys = await ringCheck(page, check, `${tag}: Build window`);
  check(`${tag}: Tab reaches Cancel build and More detail, and so does Shift+Tab; Stop waiting is not among the stops`,
    ["Tab", "Shift+Tab"].every((k) => keys[k].some((w) => /^button\[Cancel build/.test(w)) && keys[k].some((w) => /^summary\[More detail/.test(w)))
    && keys.ring.length === 2 && !keys.ring.some((w) => /Stop waiting/.test(w)), JSON.stringify(keys));
  check(`${tag}: the keys asked for no cancel and moved nothing`, S.cancels.length === 0 && same(r0, await rects()), JSON.stringify(S.cancels));
  const moved = [];
  for (const p of STEPS) {
    S.prog = p; await wait(1700);
    const r = await rects();
    if (!same(r, r0)) moved.push([p.step, p.remaining, r]);
  }
  // -- a cancel the server does not take: said in the window, Cancel build can be pressed again
  S.cancelFails = true;
  const nErr = h.errors.length;
  await pressCancel(); await wait(400);
  const f1 = await sayLine(), fb = await cancelBtn();
  check(`${tag}: a cancel the server does not take is said in the window's own line, as an alert, and in no toast`,
    /^The build could not be cancelled and is still running\./.test(f1.text) && f1.err && f1.role === "alert" && (await toastText()) === ""
    && (await noteText()).includes("the stand-in server refuses this cancel"), JSON.stringify([f1, await toastText(), await noteText()]));
  check(`${tag}: nothing moved, and Cancel build can be pressed again (and has the focus)`,
    same(r0, await rects()) && fb.text === "Cancel build" && !fb.disabled && S.cancels.length === 1
    && await page.evaluate(() => /^Cancel build/.test(document.activeElement.textContent)), JSON.stringify([r0, await rects(), fb]));
  h.errors.splice(nErr);                                 // (the browser's own line for the refused request)
  S.cancelFails = false; S.cancels = [];
  await wait(1700);
  check(`${tag}: the window is back at the build's own step, and the build goes on`, (await stepText()) !== "Cancelling the build" && !!(await page.$(".build-progress")), await stepText());
  check(`${tag}: nothing in the window moved as the build went on (short and two-line steps, the time left, the first guess)`,
    moved.length === 0 && S.builds === 1, JSON.stringify([r0, moved.slice(0, 2)]));
  S.prog = STEPS[2]; await wait(1700);
  if (SHOTS) await h.shot(`build-window-cancel-${tag}`);
  await pressCancel();
  const r1 = await rects(), b1 = await cancelBtn();
  check(`${tag}: Cancel build asks the server once, for this level, and asks no question`,
    S.cancels.length === 1 && S.cancels[0].level === LEVEL && dialogs.length === 0 && !!(await page.$(".build-progress")), JSON.stringify(S.cancels));
  check(`${tag}: the window says Cancelling the build, the button Cancelling... and cannot be pressed again, and no time is left`,
    (await stepText()) === "Cancelling the build" && b1 && b1.text === "Cancelling..." && b1.disabled && (await leftText()).includes("none, the build is stopping"),
    JSON.stringify([await stepText(), b1, await leftText()]));
  check(`${tag}: and nothing moved when it was pressed`, same(r0, r1), JSON.stringify([r0, r1]));
  const s1 = await sayLine();
  check(`${tag}: pressed again after a cancel that was not taken: the line is the usual one again, More detail's line is empty`,
    !s1.err && s1.role === null && /stays open until the build has stopped/.test(s1.text) && (await noteText()).trim() === "", JSON.stringify([s1, await noteText()]));
  await wait(1700);                                     // the server says it is cancelling: nothing asked again
  check(`${tag}: while the server cancels, the window stays as it is and asks nothing more`,
    S.cancels.length === 1 && (await stepText()) === "Cancelling the build" && same(r0, await rects()));
  if (SHOTS) await h.shot(`build-window-cancelling-${tag}`);
  await S.end(CANCELLED);
  await page.waitForFunction(() => (document.querySelector(".modal-box .wtag") || {}).textContent === "/ CANCELLED:", null, { timeout: 10000 });
  await wait(300);
  const r2 = await rects(), txt = await windowText();
  check(`${tag}: Build cancelled is said in the same window, with Close only`,
    (await stepText()) === "Build cancelled" && txt.includes("The build was cancelled. The level's last build is as it was, and nothing was changed in the game.")
    && same(await buttons(), ["Close"]) && (await page.evaluate(() => document.getElementById("modal-title").textContent)) === `Build cancelled: ${LEVEL}`, txt.slice(0, 300));
  check(`${tag}: the window kept its place and size, and Close is where Cancel build was`,
    same(r0.window, r2.window) && await page.evaluate((c) => { const b = [...document.querySelectorAll("#modal-actions button")].find((x) => x.textContent === "Close").getBoundingClientRect();
      return Math.abs(b.top - c[1]) < 1 && b.left < c[0] + c[2] && b.right > c[0]; }, r0.cancel), JSON.stringify([r0.window, r2.window]));
  if (SHOTS) await h.shot(`build-window-cancelled-${tag}`);
  const ck = await ringCheck(page, check, `${tag}: cancelled window`);
  check(`${tag}: the cancelled window's stops are More detail and Close`, ck.ring.length === 2 && /^summary/.test(ck.ring[0]) && /^button\[Close/.test(ck.ring[1]), JSON.stringify(ck.ring));
  await closeWindow();
  check(`${tag}: Close: the editor is free again, with no report and nothing installed`,
    !(await modalOpen()) && !(await page.$(".report-bar")) && S.installs === 0 && dialogs.length === 0);

  // -- pressed while the level is being saved: the build is not started
  let free; S.hold = new Promise((ok) => { free = ok; }); S.saves = 0; S.builds = 0; S.cancels = []; S.prog = IDLE;
  await startBuild();
  await page.waitForFunction(() => document.querySelector(".build-progress .step").textContent === "Saving the level", null, { timeout: 10000 });
  const s0 = await rects();
  await pressCancel();
  check(`${tag}: pressed while the level is being saved: the window says Cancelling the build, nothing moves, and nothing is asked of the server yet`,
    S.saves === 1 && S.cancels.length === 0 && (await stepText()) === "Cancelling the build" && same(s0, await rects()), JSON.stringify([S.saves, S.cancels]));
  free(); S.hold = null;
  await page.waitForFunction(() => (document.querySelector(".modal-box .wtag") || {}).textContent === "/ CANCELLED:", null, { timeout: 10000 });
  const t2 = await windowText();
  check(`${tag}: and the build is not started: said in the window, with Close only`,
    S.builds === 0 && S.cancels.length === 0 && t2.includes("The build was cancelled before it started. Nothing was built, and nothing was changed in the game.")
    && same(await buttons(), ["Close"]), t2.slice(0, 300));
  await closeWindow();

  // -- cancelled, with something the editor could not tidy up: said in the same window, which keeps its size
  for (const [what, extra, want, detail] of [
    ["a work folder that could not be removed", { leftover: "levels/four-piles/build.partial" }, /a work folder was left behind: see More detail\.$/, /still there: levels\/four-piles\/build\.partial\. The next build of this level removes it/],
    ["the kept files not put back", { restore_problem: "The editor could not put back the files it keeps about the level's last build (another program may hold one open, or the disk is full), so it no longer knows whether that build can be installed. Build the level again before installing it." }, /could not tidy up fully: see More detail\.$/, /Build the level again before installing it\./]]) {
    S.prog = STEPS[2]; S.cancels = []; S.builds = 0; S.installs = 0;
    await startBuild();
    await wait(1700);
    const w0 = await rects();
    await pressCancel();
    await S.end({ ...CANCELLED, ...extra });
    await page.waitForFunction(() => (document.querySelector(".modal-box .wtag") || {}).textContent === "/ CANCELLED:", null, { timeout: 10000 });
    await wait(300);
    const w1 = await rects(), l1 = await sayLine();
    check(`${tag}: cancelled with ${what}: still Build cancelled, said in the window and in no toast, with the rest under More detail`,
      (await stepText()) === "Build cancelled" && want.test(l1.text) && detail.test(await noteText()) && (await toastText()) === "" && same(await buttons(), ["Close"]), JSON.stringify([l1, await noteText()]));
    check(`${tag}: cancelled with ${what}: the window kept its place and size, and its lines their places`,
      same(w0.window, w1.window) && same(w0.more, w1.more) && same(w0.stop, w1.stop) && same(w0.step, w1.step), JSON.stringify([w0, w1]));
    if (SHOTS) await h.shot(`build-window-cancelled-${extra.leftover ? "leftover" : "notrestored"}-${tag}`);
    await closeWindow();
    check(`${tag}: cancelled with ${what}: Close frees the editor, nothing installed`, !(await modalOpen()) && S.installs === 0);
  }

  // -- the build had finished before the cancel reached it
  S.finishedFirst = true; S.cancels = []; S.builds = 0; S.prog = STEPS[5];
  await startBuild();
  await wait(1700);
  await pressCancel();
  await S.end(BUILT);
  await page.waitForSelector(".build-report", { timeout: 20000 });
  await wait(300);
  const fline = await page.evaluate(() => (document.querySelector("#modal-body .build-report .finished-first") || {}).textContent || "");
  check(`${tag}: a build that had finished before the cancel reached it: its report, with a line in the report that says so (no toast), nothing installed`,
    S.cancels.length === 1 && /^The build had finished before it could be cancelled/.test(fline) && (await toastText()) === "" && /Built/i.test(await windowText()) && S.installs === 0, JSON.stringify([fline, await toastText()]));
  await closeWindow();
  S.finishedFirst = false;
}

// ---------------------------------------------------------------- the player page
const pp = await h.ctx.newPage();
await pp.addInitScript(HELP);
const perr = [];
pp.on("pageerror", (e) => perr.push(e.message));
pp.on("console", (m) => { if (m.type() === "error" && !/404/.test(m.text())) perr.push(m.text()); });
pp.on("dialog", (d) => { dialogs.push(d.message()); d.dismiss().catch(() => {}); });
const Q = await serve(pp);
const id = encodeURIComponent(`level:${LEVEL}`);
const prects = () => pp.evaluate(() => {
  const p = document.querySelector(".panel.waiting");
  if (!p) return null;
  const out = { panel: __box(p) };
  for (const [k, sel] of [["cancel", ".big.cancel"], ["bar", ".segs"], ["more", "details.more summary"]]) out[k] = __box(p.querySelector(sel));
  for (const [k, sel] of [["step", ".step"], ["left", ".left"]]) out[k] = __row(p.querySelector(sel));
  return out;
});
const pcancel = () => pp.evaluate(() => { const b = document.querySelector(".panel.waiting .big.cancel"); return b ? { text: __label(b), disabled: b.disabled, shown: getComputedStyle(b).visibility === "visible" } : null; });
const pstep = () => pp.evaluate(() => (document.querySelector(".panel.waiting .step") || {}).textContent);
const ptext = () => pp.evaluate(() => document.getElementById("screen").innerText.replace(/\s+/g, " "));
const pbuttons = () => pp.evaluate(() => [...document.querySelectorAll("#screen .panel .big")].map((b) => b.textContent));
// BACK, pinned in the bar: shown, live (not greyed as while a level is made ready) and where it goes
const pback = () => pp.evaluate(() => { const b = document.getElementById("back");
  return { shown: !b.classList.contains("none"), live: b.getAttribute("aria-disabled") !== "true", href: b.getAttribute("href") }; });
const cancelShown = () => pp.waitForFunction(() => { const b = document.querySelector(".panel.waiting .big.cancel"); return b && getComputedStyle(b).visibility === "visible"; }, null, { timeout: 20000 });
const reloadInto = async (prog) => {                    // the wait screen, as a reload finds a build of the level running
  Q.prog = prog;
  await pp.goto("about:blank");
  await pp.goto(`${BASE}/play#/ready/${id}`);
  await cancelShown();
  await pp.waitForTimeout(400);
};
for (const [w, hh] of SIZES) {
  await pp.setViewportSize({ width: w, height: hh });
  const tag = `player ${w}`;
  Q.cancels = []; Q.builds = 0; Q.installs = 0; Q.upToDate = false; dialogs.length = 0;
  await reloadInto(STEPS[1]);
  const q0 = await prects();
  const moved = [];
  for (const p of STEPS) {
    Q.prog = p; await pp.waitForTimeout(1300);
    const r = await prects();
    if (!same(r, q0)) moved.push([p.step, p.remaining, r]);
  }
  check(`${tag}: CANCEL is on the wait screen while the level is being built, and nothing on it moved as the build went on`,
    !!q0 && (await pcancel()).shown && moved.length === 0, JSON.stringify([q0, moved.slice(0, 2)]));
  if (SHOTS) await pp.screenshot({ path: `${OUT}/player-wait-cancel-${w}.png` });
  await pp.click(".panel.waiting .big.cancel");
  await pp.waitForTimeout(300);
  const c1 = await pcancel();
  check(`${tag}: CANCEL asks the server once, for this level, with no question; CANCELLING... and the step say so`,
    Q.cancels.length === 1 && Q.cancels[0].level === LEVEL && dialogs.length === 0 && c1.text === "CANCELLING..." && c1.disabled && (await pstep()) === "CANCELLING THE BUILD",
    JSON.stringify([Q.cancels, c1, await pstep()]));
  check(`${tag}: and nothing moved when it was pressed`, same(q0, await prects()), JSON.stringify([q0, await prects()]));
  await pp.waitForTimeout(1300);
  check(`${tag}: while the server cancels, the screen stays as it is and asks nothing more`, Q.cancels.length === 1 && (await pstep()) === "CANCELLING THE BUILD" && same(q0, await prects()));
  Q.prog = IDLE;                                        // the build has stopped: no build of the level, the last build as it was
  await pp.waitForFunction(() => document.getElementById("screen").innerText.includes("THE BUILD WAS CANCELLED"), null, { timeout: 15000 });
  const t1 = await ptext();
  // (BACK is live once the page has asked the editor again whether a build runs: at once, but not in the same instant)
  await pp.waitForFunction(() => document.getElementById("back").getAttribute("aria-disabled") !== "true", null, { timeout: 5000 }).catch(() => {});
  const b1 = await pback();
  check(`${tag}: THE BUILD WAS CANCELLED, in the screen's place, with TRY AGAIN, and BACK in the bar live again for the level; nothing put in the game`,
    t1.includes("/ CANCELLED:") && t1.includes("Nothing in the game was changed, and the level's last build is as it was.") && same(await pbuttons(), ["TRY AGAIN"])
    && b1.shown && b1.live && b1.href === `#/level/${id}` && Q.installs === 0 && pp.url().endsWith(`#/ready/${id}`), JSON.stringify([t1.slice(0, 300), b1]));
  if (SHOTS) await pp.screenshot({ path: `${OUT}/player-cancelled-${w}.png` });

  // TRY AGAIN after a reload: the run starts again with PLAY's first step and builds the level again
  Q.prog = STEPS[0]; Q.builds = 0; Q.cancels = [];
  await pp.click("#screen .panel .big.primary");
  await cancelShown();
  await pp.waitForTimeout(400);
  const t2 = await ptext();
  check(`${tag}: TRY AGAIN after a reload builds the level again (the run starts with PLAY's own first step)`,
    Q.builds === 1 && !/SOMETHING WENT WRONG|not a function/i.test(t2) && (await pcancel()).shown, t2.slice(0, 300));
  await pp.click(".panel.waiting .big.cancel");
  await pp.waitForTimeout(300);
  await Q.end(CANCELLED);
  await pp.waitForFunction(() => document.getElementById("screen").innerText.includes("THE BUILD WAS CANCELLED"), null, { timeout: 15000 });
  check(`${tag}: cancelled again, its build request answering cancelled: the same screen, nothing put in the game`, Q.cancels.length === 1 && Q.installs === 0);

  // after a reload, a rebuild of a level whose build before it is ready and up to date, cancelled: the server says the
  // last build was cancelled, and the screen says cancelled (not that the build had finished)
  Q.cancels = []; Q.upToDate = true; Q.installs = 0;
  await reloadInto(STEPS[2]);
  await pp.click(".panel.waiting .big.cancel");
  await pp.waitForTimeout(1300);
  Q.prog = { ...IDLE, last: { level: LEVEL, cancelled: true } };
  await pp.waitForFunction(() => /THE BUILD (WAS CANCELLED|HAD FINISHED)/.test(document.getElementById("screen").innerText), null, { timeout: 15000 });
  const t5 = await ptext();
  check(`${tag}: after a reload, a cancelled rebuild of a level with an up-to-date build says THE BUILD WAS CANCELLED, not that it had finished; nothing put in the game`,
    t5.includes("THE BUILD WAS CANCELLED") && !t5.includes("THE BUILD HAD FINISHED") && same(await pbuttons(), ["TRY AGAIN"]) && Q.cancels.length === 1 && Q.installs === 0, t5.slice(0, 300));
  // the same reload, but a build of another level ended last: not taken for this level's
  Q.cancels = [];
  await reloadInto(STEPS[5]);
  await pp.click(".panel.waiting .big.cancel");
  Q.prog = { ...IDLE, last: { level: "another-level", cancelled: true } };
  await pp.waitForFunction(() => /THE BUILD (WAS CANCELLED|HAD FINISHED)/.test(document.getElementById("screen").innerText), null, { timeout: 15000 });
  check(`${tag}: what the server says of another level's build is not taken for this one`, (await ptext()).includes("THE BUILD HAD FINISHED"), (await ptext()).slice(0, 200));
  Q.upToDate = false;

  // a cancelled build whose work folder could not be removed: the cancelled screen says where it is
  Q.prog = STEPS[0]; Q.builds = 0; Q.cancels = [];
  await pp.click("#screen .panel .big.primary");
  await cancelShown();
  await pp.waitForTimeout(400);
  await pp.click(".panel.waiting .big.cancel");
  await pp.waitForTimeout(300);
  await Q.end({ ...CANCELLED, leftover: "levels/four-piles/build.partial" });
  await pp.waitForFunction(() => document.getElementById("screen").innerText.includes("THE BUILD WAS CANCELLED"), null, { timeout: 15000 });
  const t6 = await ptext();
  check(`${tag}: a cancelled build whose work folder could not be removed: the cancelled screen says so and where`,
    t6.includes("could not be removed and is still there: levels/four-piles/build.partial") && same(await pbuttons(), ["TRY AGAIN"]) && Q.installs === 0, t6.slice(0, 400));

  // the build had finished before the cancel reached it: the level is built, and not put in the game
  Q.cancels = []; Q.upToDate = false;
  await reloadInto(STEPS[5]);
  Q.finishedFirst = true; Q.upToDate = true;            // it has just finished: built, up to date, and no build runs
  await pp.click(".panel.waiting .big.cancel");
  await pp.waitForFunction(() => document.getElementById("screen").innerText.includes("THE BUILD HAD FINISHED"), null, { timeout: 15000 });
  const t3 = await ptext();
  await pp.waitForFunction(() => document.getElementById("back").getAttribute("aria-disabled") !== "true", null, { timeout: 5000 }).catch(() => {});
  check(`${tag}: a build that had finished first: THE BUILD HAD FINISHED, it was not put in the game, TRY AGAIN puts it in`,
    t3.includes("it was not put in the game: nothing in the game was changed. Press TRY AGAIN to put it in the game.") && same(await pbuttons(), ["TRY AGAIN"]) && (await pback()).live && Q.installs === 0,
    t3.slice(0, 300));
  if (SHOTS) await pp.screenshot({ path: `${OUT}/player-finished-first-${w}.png` });
  Q.finishedFirst = false; Q.upToDate = false;
  await pp.click("#back");
  await pp.waitForFunction((i) => location.hash === `#/level/${i}`, id, { timeout: 10000 });
  check(`${tag}: BACK, in the bar, goes to the level's page`, pp.url().endsWith(`#/level/${id}`) && Q.installs === 0);
}
check("the player page raised no errors and asked no question", perr.length === 0 && dialogs.length === 0, perr.slice(0, 3).join(" || "));
await pp.close();

// ---------------------------------------------------------------- the first-start page
const wp = await h.ctx.newPage();
await wp.addInitScript(HELP);
const werr = [];
wp.on("pageerror", (e) => werr.push(e.message));
wp.on("dialog", (d) => { dialogs.push(d.message()); d.dismiss().catch(() => {}); });
const W = await serve(wp);
await wp.route(/\/api\/setup$/, (r) => json(r, { state: "ok", needed: false, kind: null, title: "", message: "", phase: "", done: 0, total: 0, offer: null,
  setup_build: null, plan: null, game_data_dir: "SCRAPSCRAP/scrapscrap_Data", config_file: "config.json", backup_dir: "backup", job: null }));
await wp.route(/\/api\/welcome(\?|$)/, (r) => json(r, { available: true, level: LEVEL, file: `${LEVEL}.scrapworld`, preview: null }));
const wbox = () => wp.evaluate(() => __box(document.getElementById("tcancel")));
for (const [w, hh] of SIZES) {
  await wp.setViewportSize({ width: w, height: hh });
  W.cancels = []; W.installs = 0; W.prog = STEPS[1];
  await wp.goto("about:blank");
  await wp.goto(`${BASE}/welcome`);
  await wp.waitForFunction(() => !document.getElementById("trying").classList.contains("hidden") && getComputedStyle(document.getElementById("tcancel")).visibility === "visible", null, { timeout: 20000 });
  const k0 = await wbox(), kmoved = [];
  for (const p of STEPS) { W.prog = p; await wp.waitForTimeout(1300); const k = await wbox(); if (!same(k, k0)) kmoved.push([p.step, k]); }
  check(`set-up ${w}: Cancel is on the screen while the welcome level is being built, and it did not move as the build went on`,
    kmoved.length === 0, JSON.stringify([k0, kmoved.slice(0, 2)]));
  await wp.click("#tcancel");
  await wp.waitForTimeout(300);
  check(`set-up ${w}: Cancel asks the server once, for the welcome level, with no question, and says so in place`,
    W.cancels.length === 1 && W.cancels[0].level === LEVEL && dialogs.length === 0 && (await wp.evaluate(() => [__label(document.getElementById("tcancel")), document.getElementById("tcancel").disabled, document.getElementById("tphase").textContent]).then((a) => a[0] === "Cancelling..." && a[1] && /cancelling the build/.test(a[2])))
    && same(k0, await wbox()), JSON.stringify(W.cancels));
  W.prog = IDLE;
  await wp.waitForFunction(() => !document.getElementById("tproblem").classList.contains("hidden"), null, { timeout: 15000 });
  const tt = await wp.evaluate(() => [document.getElementById("tptitle").textContent, document.getElementById("tptitle").classList.contains("err"), document.getElementById("tpmsg").textContent]);
  check(`set-up ${w}: The build was cancelled, not shown as an error, with Try again; nothing put in the game`,
    tt[0] === "The build was cancelled" && !tt[1] && tt[2].startsWith("Nothing in the game was changed.") && W.installs === 0, JSON.stringify(tt));
  if (SHOTS) await wp.screenshot({ path: `${OUT}/setup-cancelled-${w}.png` });
}
check("the first-start page raised no errors", werr.length === 0, werr.slice(0, 3).join(" || "));
check("no request of the editor page failed", failed.length === 0, failed.slice(0, 4).join(" || "));
await wp.close();
await h.finish(`${OUT}/results.txt`);
