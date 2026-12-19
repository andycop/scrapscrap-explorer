// "Saved" and "Unsaved changes" on the top bar (#116, and #100's undo line).
// A level that is opened and left alone stays "Saved": the large example for 35 seconds (two autosave ticks), again
// after a reload, and after a build whose report is closed (the small example); the page sends no save, and the
// level's files on disk are the same to the byte. A real change shows "Unsaved changes" at once, with what changed in
// the tooltip. Undo back to the level as saved reads "Saved" again, and sends no save; redo reads "Unsaved changes".
// The autosave (every 15 seconds) still saves a change, and after it the saved place is the new one: undo from there
// is a change, redo back is not. A save of changes that fails leaves the level unsaved, also after undoing them. An
// undo while a save is on its way leaves the level unsaved.
// Save as keeps the level's source.json (its link to a level on the site), also over a level that exists.
// Saves reach the run's own editor and its own copy of the levels only. The build's answers are made here (as in the
// cancel section), so no build runs.
// usage: node saved-check.mjs OUTDIR [noshots]
import crypto from "crypto";
import path from "path";
import { start, fs } from "../lib.mjs";
const OUT = process.argv[2] || "/tmp/saved-out";
const LEVELS = path.join(process.env.SUITE_TMP || "", "levels");
const BIG = "seven-cranes", SMALL = "compass-test", PUZZLE = "puzzle:Puzzle_CableMatch";
const PLACED = "puzzle:Puzzle_SimonSays";                // (an object the small example has on its map)
const json = (r, body, status = 200) => r.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const hashes = (name) => Object.fromEntries(fs.readdirSync(path.join(LEVELS, name)).sort().filter((f) => fs.statSync(path.join(LEVELS, name, f)).isFile())
  .map((f) => [f, crypto.createHash("sha256").update(fs.readFileSync(path.join(LEVELS, name, f))).digest("hex")]));

const h = await start(OUT, { width: 1920, height: 1080, allowSave: true });
const { page, check, wait, E } = h;
const sent = [];                                         // every request of the page that could change a level
page.on("request", (r) => { if (r.method() !== "GET" && /\/api\/levels\//.test(r.url())) sent.push(`${r.method()} ${new URL(r.url()).pathname}`); });
let saveMode = "", held = [];
await page.route(/\/api\/levels\/[^/]+(\/grid\/\w+)?$/, async (r) => {
  if (r.request().method() !== "PUT" || !saveMode) return r.fallback();
  if (saveMode === "fail") return r.fulfill({ status: 500, contentType: "application/json", body: '{"error":"made up by the test"}' });
  await new Promise((ok) => held.push(ok));
  return r.fallback();
});
const release = () => { saveMode = ""; for (const ok of held) ok(); held = []; };
const state = () => page.evaluate(async () => {
  const { S } = await import("/static/js/state.js");
  const e = document.getElementById("save-state"), q = (c) => document.querySelector(`[data-cmd="${c}"]`);
  return { text: e.textContent, dirty: S.dirty, tip: e.title, undo: q("undo").title, canUndo: !q("undo").disabled, canRedo: !q("redo").disabled };
});
const saved = (s) => s.text === "Saved" && !s.dirty;
const unsaved = (s) => s.text === "Unsaved changes" && s.dirty;
// S.dirty watched from now on: every time it goes from false to true, with what the page was doing
const watch = () => page.evaluate(async () => {
  const { S } = await import("/static/js/state.js");
  window.__marks = [];
  let v = S.dirty;
  Object.defineProperty(S, "dirty", { configurable: true, get: () => v, set: (x) => { if (x && !v) window.__marks.push(new Error().stack.split("\n").slice(2, 6).join(" | ")); v = x; } });
});
const marks = () => page.evaluate(() => window.__marks);

// ---------------------------------------------------------------- opened and left alone (#116)
const before = hashes(BIG);
await h.open(BIG);
await watch();
const o0 = await state();
check("the large example, just opened: Saved, nothing to undo", saved(o0) && !o0.canUndo && o0.undo === "Nothing to undo", JSON.stringify(o0));
await page.mouse.move(800, 500, { steps: 5 });           // the pointer over the map, as in a real window
await wait(35000);
const o1 = await state();
check("35 seconds later, untouched: still Saved, and nothing marked it as changed meanwhile", saved(o1) && (await marks()).length === 0, JSON.stringify([o1, await marks()]));
check("  the page sent nothing that changes the level, and its files are the same to the byte", sent.length === 0 && same(hashes(BIG), before), JSON.stringify(sent));
await page.reload();
await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });
await h.settle(); await watch();
await wait(20000);
const o2 = await state();
check("after a plain reload and 20 seconds: still Saved, nothing sent, the files the same", saved(o2) && (await marks()).length === 0 && sent.length === 0 && same(hashes(BIG), before), JSON.stringify([o2, sent]));

// ---------------------------------------------------------------- a real change, undo and redo (#100)
await E("a.setTool('select'); a.select(arg)", PUZZLE); await wait(300);
await page.evaluate(() => document.activeElement && document.activeElement.blur());
await page.keyboard.press("ArrowRight"); await wait(300);
const c1 = await state();
check("a real change: Unsaved changes at once, and the tooltip names the change", unsaved(c1) && c1.canUndo && /Last change: Nudge /.test(c1.tip) && /Save \(Ctrl\+S\)/.test(c1.tip), JSON.stringify(c1));
await page.keyboard.press("Control+z"); await wait(300);
const c2 = await state();
check("undone back to the level as saved: Saved, with redo to offer, and no save was sent", saved(c2) && !c2.canUndo && c2.canRedo && /^Saved /.test(c2.tip) && sent.length === 0, JSON.stringify([c2, sent]));
check("  and the files are still the same to the byte", same(hashes(BIG), before));
await page.keyboard.press("Control+Shift+z"); await wait(300);
const c3 = await state();
check("redone: Unsaved changes again", unsaved(c3), JSON.stringify(c3));
// the autosave takes it
await page.mouse.move(5, 300);
for (let i = 0; i < 40 && !saved(await state()); i++) await wait(500);
const c4 = await state(), after = hashes(BIG);
check("the autosave saves the change within its 15 seconds: Saved, the level's document sent and changed on disk",
  saved(c4) && sent.includes(`PUT /api/levels/${BIG}`) && after["level.json"] !== before["level.json"], JSON.stringify([c4, sent]));
await page.keyboard.press("Control+z"); await wait(300);
const c5 = await state();
check("undo after that save: the saved level is the changed one, so this is Unsaved changes", unsaved(c5) && /Last change: Undo Nudge /.test(c5.tip), JSON.stringify(c5));
await page.keyboard.press("Control+Shift+z"); await wait(300);
check("  and redo back to it: Saved", saved(await state()), JSON.stringify(await state()));
// two changes, one undone: not the saved level; both undone... it was saved after the first move, so one undo of two
await page.keyboard.press("ArrowRight"); await wait(250);
await page.keyboard.press("ArrowRight"); await wait(250);
await page.keyboard.press("Control+z"); await wait(250);
check("two more changes, one undone: Unsaved changes", unsaved(await state()), JSON.stringify(await state()));
await page.keyboard.press("Control+z"); await wait(250);
check("  both undone: Saved", saved(await state()), JSON.stringify(await state()));
// a save of changes that fails
await page.keyboard.press("ArrowRight"); await wait(250);
saveMode = "fail";
const nErr = h.errors.length;
await page.keyboard.press("Control+s"); await wait(700);
check("a save of a change that fails: Unsaved changes", unsaved(await state()), JSON.stringify(await state()));
await page.keyboard.press("Control+z"); await wait(250);
check("  and still after undoing the change: part of it may have been written, so the editor saves again", unsaved(await state()), JSON.stringify(await state()));
h.errors.splice(nErr);
saveMode = "";
await page.keyboard.press("Control+s"); await wait(1500);
check("  saved again: Saved", saved(await state()), JSON.stringify(await state()));
// an undo while a save is on its way
await page.keyboard.press("ArrowRight"); await wait(250);
saveMode = "hold";
await page.keyboard.press("Control+s"); await wait(400);
await page.keyboard.press("Control+z"); await wait(250);
release(); await wait(1500);
check("an undo while a save is on its way: the level is not what was sent, so Unsaved changes", unsaved(await state()), JSON.stringify(await state()));
await page.keyboard.press("Control+s"); await wait(1500);
check("  saved: Saved", saved(await state()), JSON.stringify(await state()));

// ---------------------------------------------------------------- after a build whose report is closed (#116)
const B = { prog: { running: false, level: null, quiet: null }, release: null };
await page.route(/\/api\/.*(install|restore)/, (r) => (r.request().method() === "GET" ? r.fallback() : r.abort()));
await page.route(/\/api\/build\/progress/, (r) => json(r, B.prog));
await page.route(/\/api\/levels\/[^/]+\/build$/, async (r) => {
  if (r.request().method() !== "POST") return r.fallback();
  await new Promise((ok) => { B.release = ok; });
  return json(r, { ok: true, connected: true, built: true, fails: [], warnings: [], without_physics: null, written: `levels/${SMALL}/build`,
    files: ["level2", "sharedassets2.assets", "stats.json"], preview: false, summary: { seconds: 41 }, report: { level: SMALL } });
});
await h.open(SMALL);
await watch();
const b0 = await state();
check("the small example, just opened: Saved", saved(b0), JSON.stringify(b0));
await page.evaluate(() => document.querySelector('[data-cmd="build"]').click());
await page.waitForSelector(".build-progress", { timeout: 20000 });
B.prog = { running: true, level: SMALL, elapsed: 5, estimate: 40, remaining: 35, fraction: 0.2, basis: "pieces", planned: 40, step: "Pouring the scrap", line: "", early: true, cancelling: false, quiet: 1 };
for (let i = 0; i < 100 && !B.release; i++) await wait(100);
await wait(2000);
B.prog = { running: false, level: null, quiet: null };
B.release();
await page.waitForFunction(() => !document.querySelector("#modal-body .build-progress") && [...document.querySelectorAll("#modal-actions button")].some((b) => b.textContent === "Close"), null, { timeout: 20000 });
await wait(500);
check("the build's report is open: Saved", saved(await state()), JSON.stringify(await state()));
await page.evaluate(() => [...document.querySelectorAll("#modal-actions button")].find((b) => b.textContent === "Close").click());
await wait(1000);
const b1 = await state();
check("the report closed: Saved", saved(b1) && (await marks()).length === 0, JSON.stringify([b1, await marks()]));
await wait(17000);
const b2 = await state();
check("  and 17 seconds later (an autosave tick): still Saved, nothing marked it as changed", saved(b2) && (await marks()).length === 0, JSON.stringify([b2, await marks()]));

// ---------------------------------------------------------------- Save as keeps the level's link to the site
// A level whose folder has a source.json (its link to a level on the site; here a made-up one, and no site is asked):
// Save as, with a change not yet saved, makes a copy that holds the change and the same source.json, while the level
// it was made from stays as it was saved. Save as over a level that exists replaces that level's source.json too.
const SRC = JSON.stringify({ site_url: "https://site.example", slug: "the-linked-level", number: 2, content_hash: "ab", local_fingerprint: "cd" });
const OTHER = JSON.stringify({ site_url: "https://site.example", slug: "another-level", number: 5, content_hash: "ef", local_fingerprint: "01" });
const file = (level, f) => path.join(LEVELS, level, f);
fs.writeFileSync(file(SMALL, "source.json"), SRC);
fs.writeFileSync(file("clear-test", "source.json"), OTHER);
await h.open(SMALL);
await E("a.setTool('select'); a.select(arg)", PLACED); await wait(300);
await page.evaluate(() => document.activeElement && document.activeElement.blur());
const orig = hashes(SMALL);
await page.keyboard.press("ArrowRight"); await wait(300);
const moved = await E("return S.level.objects[arg].x", PLACED);
const saveAs = async (name, replace = false) => {
  sent.length = 0;
  page.evaluate(() => { window.__editor.commands.saveas(); });
  await page.waitForSelector("#modal:not(.hidden) input[type=text]", { timeout: 10000 });
  await page.fill("#modal input[type=text]", name);
  await page.keyboard.press("Enter");
  if (replace) {
    await page.waitForFunction(() => [...document.querySelectorAll("#modal-actions button")].some((b) => b.textContent === "Replace"), null, { timeout: 10000 });
    await page.evaluate(() => [...document.querySelectorAll("#modal-actions button")].find((b) => b.textContent === "Replace").click());
  }
  await page.waitForFunction((n) => document.getElementById("lvl-name").textContent === n, name, { timeout: 15000 });
  await wait(500);
};
await saveAs("linked-copy");
const copyDoc = JSON.parse(fs.readFileSync(file("linked-copy", "level.json"), "utf8"));
check("Save as with a change not yet saved: the editor goes on with the copy, Saved, and the copy holds the change",
  saved(await state()) && copyDoc.name === "linked-copy" && copyDoc.objects[PLACED].x === moved, JSON.stringify([await state(), copyDoc.objects[PLACED]]));
check("  the copy keeps the level's source.json, byte for byte (its link to the level on the site)",
  fs.existsSync(file("linked-copy", "source.json")) && fs.readFileSync(file("linked-copy", "source.json"), "utf8") === SRC, JSON.stringify(fs.readdirSync(path.join(LEVELS, "linked-copy"))));
check("  the level it was made from stays as it was saved, to the byte", same(hashes(SMALL), orig));
check("  asked of the server as a copy first, then the page's own saves under the new name",
  sent[0] === `POST /api/levels/${SMALL}/copy` && sent.includes("PUT /api/levels/linked-copy") && !sent.some((x) => x.includes(`PUT /api/levels/${SMALL}`)), JSON.stringify(sent));
await saveAs("clear-test", true);
check("Save as over a level that exists (Replace): that level now has the copied level's source.json, not its own old one",
  fs.readFileSync(file("clear-test", "source.json"), "utf8") === SRC && JSON.parse(fs.readFileSync(file("clear-test", "level.json"), "utf8")).objects[PLACED].x === moved,
  fs.readFileSync(file("clear-test", "source.json"), "utf8"));
await h.open("four-piles");
await saveAs("plain-copy");
check("Save as of a level without a source.json: the copy has none", fs.existsSync(file("plain-copy", "level.json")) && !fs.existsSync(file("plain-copy", "source.json")));

await h.finish(`${OUT}/saved-checks.txt`);
