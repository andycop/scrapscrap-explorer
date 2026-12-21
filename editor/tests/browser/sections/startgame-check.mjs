// The next steps shown once a level is in the game (static/js/startgame.js), at the end of every route that puts one
// there: the first-start page's "Try a level now", the player page's PLAY and its page of the level that is in the
// game, and the editor's Install window. Each must show the line that the level is in the game in place of the game's
// own map, the two steps, and the Start SCRAPSCRAP button, which asks the editor (POST /api/game/start) and nothing
// else, only when it is clicked; what comes back is said in the block's own line, and neither the button nor anything
// under the block moves, whatever that line says.
// Nothing is installed and nothing is started: the install (status, start, job) and the start request are answered
// here in the browser and never reach the run's editor, which also runs with SCRAPEDIT_NO_GAME_START.
// usage: node startgame-check.mjs OUTDIR [noshots]
import { start, BASE } from "../lib.mjs";
const OUT = process.argv[2] || "/tmp/startgame-out";
const SHOTS = !process.argv.includes("noshots");
const LEVEL = "four-piles", WELCOME = "compass-test";

const h = await start(OUT, { width: 1366, height: 768 });
const { page, check, wait } = h;
const json = (r, body, status = 200) => r.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

// ---------------------------------------------------------------- the stand-in install and start
const fake = { job: null, polls: 0, running: false, answer: { ok: true, state: "asked", detail: "" }, status: 200, starts: [], installs: [], installed: null };
await page.route(/\/api\/install\/status/, async (r) => {
  const real = await (await r.fetch()).json();
  const level = new URL(r.request().url()).searchParams.get("level");
  real.running = fake.running;
  real.job = fake.job;
  if (fake.installed) real.installed = { kind: "build", level: fake.installed, label: `level ${fake.installed}`, stale: false };
  if (level) real.build = { ...(real.build || {}), exists: true, built: true, installable: true, up_to_date: true, other_game_version: false, fails: [], warnings: [],
    built_at: "2026-12-19T10:00:00", folder: `levels/${level}/build`, summary: {} };
  return json(r, real);
});
await page.route(/\/api\/install$/, (r) => {
  if (r.request().method() !== "POST") return r.fallback();
  const level = JSON.parse(r.request().postData() || "{}").level;
  fake.installs.push(level); fake.polls = 0;
  fake.job = { kind: "install", state: "running", phase: "Copying level2", done: 1, total: 10, label: `level ${level}`, message: "" };
  return json(r, { ok: true, job: fake.job });
});
await page.route(/\/api\/install\/job/, (r) => {
  if (fake.job && fake.job.state === "running" && ++fake.polls >= 2) {
    fake.job = { ...fake.job, state: "done", phase: "Done", done: 10, message: `Installed ${fake.job.label}. Start a new game to play it.` };
    fake.installed = fake.job.label.slice(6);
  }
  return json(r, { job: fake.job });
});
await page.route(/\/api\/game\/start/, (r) => {
  fake.starts.push({ method: r.request().method(), body: r.request().postData(), url: new URL(r.request().url()).search });
  return fake.status === 200 ? json(r, fake.answer) : json(r, { ok: false, error: "the server stopped" }, fake.status);
});
await page.route(/\/api\/play\/start/, (r) => json(r, { ok: true, played: null, removed: [], kept: [], skipped: null }));
await page.route(/\/api\/welcome(\?|$)/, (r) => json(r, { available: true, file: `${WELCOME}.scrapworld`, name: WELCOME, level: WELCOME, build: null, preview: null }));
// a steam: address must never be asked of the browser by the page itself
const schemes = [];
page.on("request", (q) => { if (/^steam:/i.test(q.url())) schemes.push(q.url()); });
page.on("framenavigated", (f) => { if (/^steam:/i.test(f.url())) schemes.push(f.url()); });
const reset = () => { fake.job = null; fake.polls = 0; fake.running = false; fake.installed = null; fake.starts.length = 0; fake.installs.length = 0; fake.status = 200; fake.answer = { ok: true, state: "asked", detail: "" }; };

// ---------------------------------------------------------------- what is read off the page
// the block's parts, and the rectangle of every button and link the user can see (the block's own and the page's)
const read = () => page.evaluate(() => {
  const vis = (e) => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none"; };
  const box = [...document.querySelectorAll(".nextsteps")].find(vis);
  if (!box) return null;
  const rect = (e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map((v) => Math.round(v * 100) / 100); };
  const controls = {};
  [...document.querySelectorAll("button, a[href], summary")].filter(vis).forEach((e, i) => { controls[`${i} ${e.textContent.trim().slice(0, 30)}`] = rect(e); });
  const btn = box.querySelector(".ns-start"), note = box.querySelector(".ns-note");
  return { head: box.querySelector(".ns-head").textContent, steps: [...box.querySelectorAll("ol.ns-steps > li")].map((li) => li.textContent.replace(/\s+/g, " ").trim()),
    button: btn.textContent, buttonRect: rect(btn), primary: /primary/.test(btn.className), inStep1: !!btn.closest("li") && btn.closest("li") === box.querySelector("ol.ns-steps > li"),
    note: note.textContent, state: note.dataset.state || "", err: note.classList.contains("err"), noteRect: rect(note), noteFits: note.scrollHeight <= note.clientHeight + 1,
    blockRect: rect(box), controls, inWindow: (() => { const r = btn.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && r.top >= 0; })() };
});
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const press = async () => { await page.evaluate(() => [...document.querySelectorAll(".nextsteps .ns-start")].find((b) => b.getBoundingClientRect().width > 0).click()); await wait(350); };
let T = null;

// One route's end, once its block is on the page. what: the first word(s) of its line; restore: the page's words on
// putting the original game back, which must still be there.
async function block(name, what, restore, shot) {
  T = T || await page.evaluate(async () => (await import("/static/js/startgame.js")).TEXT);
  const b0 = await read();
  check(`${name}: the next steps are shown`, !!b0);
  if (!b0) return;
  check(`${name}: the line says the level is in the game in place of the game's own map`, b0.head === `${what} is now in SCRAPSCRAP, in place of the game's own map. To play it:`, b0.head);
  check(`${name}: step 1 has the Start SCRAPSCRAP button beside it, step 2 is to start a new game`,
    b0.steps.length === 2 && /^Start the game\. ?Start SCRAPSCRAP$/i.test(b0.steps[0]) && b0.steps[1] === "In the game, start a new game." && b0.inStep1, JSON.stringify(b0.steps));
  check(`${name}: the button is the primary one, the only primary one of its page or window, and in view`,
    b0.primary && b0.inWindow && /^start scrapscrap$/i.test(b0.button) && (await page.evaluate(() => [...(document.querySelector("#modal:not(.hidden) .modal-box") || document).querySelectorAll("button.primary, a.primary")].filter((e) => e.getBoundingClientRect().width > 0 && getComputedStyle(e).visibility !== "hidden").length)) === 1, b0.button);
  check(`${name}: before any click the line says what the button will do, and nothing was asked to start`, b0.note === T.before && fake.starts.length === 0, b0.note);
  check(`${name}: putting the original game back is still explained`, (await page.evaluate(() => document.body.innerText.replace(/\s+/g, " "))).includes(restore));
  if (SHOTS && shot) await h.shot(`${shot}-1-before`);
  await press();
  const b1 = await read();
  check(`${name}: one click sends one request to the editor, a POST with an empty object and no address`,
    fake.starts.length === 1 && fake.starts[0].method === "POST" && fake.starts[0].body === "{}" && fake.starts[0].url === "", JSON.stringify(fake.starts));
  check(`${name}: the line then says "Asked Steam to start the game."`, b1.note === "Asked Steam to start the game." && b1.state === "asked" && !b1.err, b1.note);
  check(`${name}: the button did not move or change size, and neither did any other control`, same(b0.buttonRect, b1.buttonRect) && same(b0.controls, b1.controls) && same(b0.blockRect, b1.blockRect));
  if (SHOTS && shot) await h.shot(`${shot}-2-asked`);
  for (const [state, err] of [["running", false], ["no_steam", true], ["failed", true], ["busy", true], ["off", true]]) {
    fake.answer = { ok: false, state, detail: "a technical line" };
    await press();
    const b = await read();
    check(`${name}: answer ${state}: said in the block's line${err ? ", as an error with what to do" : ""}, nothing moved`,
      b.note === T[state] && b.err === err && b.noteFits && same(b0.buttonRect, b.buttonRect) && same(b0.controls, b.controls) && same(b0.blockRect, b.blockRect)
      && (!err || state === "busy" || b.note.includes("Start SCRAPSCRAP from Steam yourself")), `${b.note} fits ${b.noteFits}`);
    if (SHOTS && shot && (state === "running" || state === "no_steam")) await h.shot(`${shot}-3-${state}`);
  }
  fake.status = 500;
  await press();
  const b5 = await read();
  check(`${name}: the editor not answering is said in the same line, and nothing moved`, b5.note === T.server && b5.err && b5.noteFits && same(b0.controls, b5.controls), b5.note);
  fake.status = 200;
  check(`${name}: the page asked the browser for no steam: address`, schemes.length === 0, schemes.join(" "));
}

// ---------------------------------------------------------------- 1. the first-start page: Try a level now
reset();
await page.goto(`${BASE}/welcome`);
await page.waitForSelector("#try:not(.hidden)", { timeout: 30000 });
check("first start: nothing is asked to start while the offer is shown", fake.starts.length === 0);
await page.click("#try");
await page.waitForSelector("#tdone:not(.hidden)", { timeout: 30000 });
await wait(400);
check("first start: the welcome level went through the install route", same(fake.installs, [WELCOME]));
await block("first start", "The welcome level", "To put the original game back later", "first-start");
check("the two lines about the running game and Steam say what to do",
  T.asked === "Asked Steam to start the game." && /already running/.test(T.running) && /start a new game there/.test(T.running) && /Start SCRAPSCRAP from Steam yourself/.test(T.no_steam));
// a reload comes back to the same end
fake.starts.length = 0;
await page.reload();
await page.waitForSelector("#tdone:not(.hidden)", { timeout: 30000 });
await wait(400);
const again = await read();
check("first start: after a reload the block is there again, once, and nothing was started", !!again && again.note === T.before && fake.starts.length === 0
  && (await page.evaluate(() => document.querySelectorAll(".nextsteps").length)) === 1);
// the game already runs when the block comes up: said without a click, nothing started
fake.running = true;
await page.reload();
await page.waitForSelector("#tdone:not(.hidden)", { timeout: 30000 });
await page.waitForFunction(() => document.querySelector(".nextsteps .ns-note").dataset.state === "running", null, { timeout: 10000 }).catch(() => {});
const run = await read();
check("first start: with the game already running the line says so at once, with the same rectangles, and nothing was started",
  run.note === T.running && fake.starts.length === 0 && same(run.buttonRect, again.buttonRect) && same(run.controls, again.controls), run.note);
if (SHOTS) await h.shot("first-start-4-already-running");

// ---------------------------------------------------------------- 2. the player page: PLAY
reset();
await page.goto(`${BASE}/play#/level/${encodeURIComponent(`level:${LEVEL}`)}`);
await page.waitForSelector(".actions .primary", { timeout: 30000 });
check("player page: the level's page before PLAY has no Start button", !(await read()) && fake.starts.length === 0);
await page.click(".actions .primary");
await page.waitForSelector(".nextsteps", { timeout: 30000 });
await wait(400);
check("player page: the level went through the install route", same(fake.installs, [LEVEL]));
check("player page: the done screen keeps its heading and its two choices",
  await page.evaluate(() => /THE LEVEL IS IN THE GAME/.test(document.body.innerText) && /TRY MORE LEVELS/.test(document.body.innerText) && /EDIT THIS LEVEL/.test(document.body.innerText)));
await block("player page", "The level", "The editor can always put the original game back: OPTIONS, then PUT THE ORIGINAL GAME BACK.", "player-done");

// ---------------------------------------------------------------- 3. the player page: the page of the level in the game
fake.starts.length = 0; fake.answer = { ok: true, state: "asked", detail: "" };
await page.route(/\/api\/play\/levels\/[^/]+$/, async (r) => { const l = await (await r.fetch()).json(); l.status = "in_game"; return json(r, l); });
await page.goto(`${BASE}/play#/levels`);
await page.goto(`${BASE}/play#/level/${encodeURIComponent(`level:${LEVEL}`)}`);
await page.waitForSelector(".nextsteps", { timeout: 30000 });
await wait(400);
await block("player page, level in the game", "This level", "The editor can always put the original game back: OPTIONS, then PUT THE ORIGINAL GAME BACK.", "player-level");
await page.unroute(/\/api\/play\/levels\/[^/]+$/);

// ---------------------------------------------------------------- 4. the editor: Install to game
reset();
await h.open(LEVEL);
await h.size(1366, 768);
await page.evaluate(() => document.querySelector('[data-cmd="install"]').click());
await page.waitForFunction(() => [...document.querySelectorAll("#modal-actions button")].some((b) => b.textContent === "Install to game"), null, { timeout: 20000 });
check("editor: the Install window has no Start button before the install", !(await read()));
await page.evaluate(() => [...document.querySelectorAll("#modal-actions button")].find((b) => b.textContent === "Install to game").click());
await page.waitForFunction(() => [...document.querySelectorAll("#modal-actions button")].some((b) => b.textContent === "Install"), null, { timeout: 20000 });
await page.evaluate(() => [...document.querySelectorAll("#modal-actions button")].find((b) => b.textContent === "Install").click());
await page.waitForSelector("#modal-body .nextsteps", { timeout: 30000 });
await wait(400);
check("editor: the level went through the install route, and the window that follows is titled for it",
  same(fake.installs, [LEVEL]) && (await page.evaluate(() => document.getElementById("modal-title").textContent)) === "The level is in the game");
await page.evaluate(() => { for (const t of document.querySelectorAll(".toast")) t.remove(); });
await block("editor", `Level ${LEVEL}`, "To put the original game back later: Game menu, Install or restore original, then Restore original.", "editor-install");
check("editor: the window is still open after every answer, with Close", await page.evaluate(() => !document.getElementById("modal").classList.contains("hidden")
  && [...document.querySelectorAll("#modal-actions button")].some((b) => b.textContent === "Close")));
await page.evaluate(() => [...document.querySelectorAll("#modal-actions button")].find((b) => b.textContent === "Close").click());

// the answers with status 500 above were this script's own
for (let i = h.errors.length - 1; i >= 0; i--) if (/status of 500/.test(h.errors[i])) h.errors.splice(i, 1);
await h.finish(`${OUT}/results.txt`);
