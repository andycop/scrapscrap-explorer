// The Build window's line for a long wait (#115), as the page shows it (main.js waitLine).
// A server that stops answering: nothing for the first minute, then the line says so, for how long, and what Stop
// waiting does before it is pressed. The line goes as soon as the server answers again. A build the server knows is
// running but that has reported nothing for a minute: said as a long step, with since when, and Stop waiting is not
// offered (its button hidden, disabled, no stop for Tab). Ten minutes without a report: Cancel build named first, Stop
// waiting offered. A build far past its estimate that still reports: said, nothing to press. Saving the level for
// over a minute: Stop waiting offered, and the line says the build is then not started. Through all of it the
// window, Cancel build, More detail and the line itself stay at the same pixels. Stop waiting, pressed: the wait
// ends, no cancel is asked of the server, and the window says the build may go on.
// How: as in the cancel section, the server's answers to the build, its progress and the save are made here, so no
// build runs. The page's clock is the test's (it is moved on by the minute), so the section takes seconds.
// usage: node waitline-check.mjs OUTDIR [noshots]
import { start } from "../lib.mjs";
const OUT = process.argv[2] || "/tmp/waitline-out";
const SHOTS = !process.argv.includes("noshots");
const LEVEL = "four-piles";
const json = (r, body, status = 200) => r.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const P = (over = {}) => ({ running: true, level: LEVEL, elapsed: 20, estimate: 140, remaining: 120, fraction: 0.15, basis: "last build",
  planned: 140, step: "Pouring the scrap", line: "", early: false, cancelling: false, quiet: 1.5, ...over });
const IDLE = { running: false, level: null, elapsed: 0, estimate: null, remaining: null, fraction: null, basis: null, planned: null, step: "",
  line: "", early: false, cancelling: false, quiet: null };

const h = await start(OUT, { width: 1366, height: 768 });
const { page, check, wait } = h;
const S = { prog: IDLE, dead: false, cancels: 0, builds: 0, release: null, hold: null };
await page.route(/\/api\/.*(install|restore)/, (r) => (r.request().method() === "GET" ? r.fallback() : r.abort()));
await page.route(/\/api\/install\/status/, (r) => json(r, { running: false, build: { exists: true, installable: true, up_to_date: false } }));
await page.route(/\/api\/build\/progress/, (r) => (S.dead ? r.abort() : json(r, S.prog)));
await page.route(/\/api\/build\/cancel$/, (r) => { S.cancels++; return json(r, { cancelling: false, level: null }); });
await page.route(/\/api\/levels\/[^/]+\/build$/, async (r) => {
  if (r.request().method() !== "POST") return r.fallback();
  S.builds++;
  await new Promise((ok) => { S.release = ok; });
  return r.abort();                                      // (only reached when the page itself has given up)
});
await page.route(/\/api\/levels\/[^/]+$/, async (r) => {
  if (r.request().method() !== "PUT") return r.fallback();
  if (S.hold) await S.hold;
  return json(r, { ok: true, modified: new Date().toISOString() });
});

const look = () => page.evaluate(() => {
  const R = (e) => { if (!e) return null; const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map((v) => Math.round(v * 100) / 100); };
  const body = document.getElementById("modal-body"), row = body.querySelector(".stop"), b = row.querySelector("button");
  const cancel = [...document.querySelectorAll("#modal-actions button")].find((x) => /^Cancel/.test(x.textContent));
  return {
    text: row.querySelector(".why").textContent.trim(), shown: getComputedStyle(row).visibility === "visible", inert: row.hasAttribute("inert"),
    button: { shown: getComputedStyle(b).visibility === "visible", disabled: b.disabled, tab: b.tabIndex, label: b.textContent },
    fits: row.scrollHeight <= row.clientHeight + 1 && b.getBoundingClientRect().bottom <= row.getBoundingClientRect().bottom + 0.5,
    rects: { window: R(document.querySelector(".modal-box")), cancel: R(cancel), row: R(row), more: R(body.querySelector("details.more summary")), step: R(body.querySelector(".step")).filter((_, i) => i % 2) },   // (of the step its top and height: its width follows its words)
  };
});
const idle = (l) => !l.shown && l.inert && l.button.disabled && l.button.tab === -1;
const noOffer = (l) => l.shown && !l.inert && !l.button.shown && l.button.disabled && l.button.tab === -1;
const offer = (l) => l.shown && !l.inert && l.button.shown && !l.button.disabled && l.button.tab === 0 && l.button.label === "Stop waiting";
// the page's clock on by s seconds, in steps that let its timers (the poll, the quarter-second redraw) run
const pass = async (s) => { for (let left = s; left > 0; left -= 5) { await page.clock.runFor(Math.min(left, 5) * 1000); } await wait(60); };
const startBuild = async () => {
  await page.evaluate(() => document.querySelector('[data-cmd="build"]').click());
  await page.waitForSelector(".build-progress", { timeout: 20000 });
};
const closeWindow = async () => { await page.evaluate(() => [...document.querySelectorAll("#modal-actions button")].find((b) => b.textContent === "Close").click()); await wait(300); };

await page.clock.install();
await h.open(LEVEL);

// ---------------------------------------------------------------- the server stops answering, and answers again
S.prog = P(); S.dead = false;
await startBuild();
await pass(4);
const l0 = await look(), r0 = l0.rects;
check("a build that reports: the line keeps its room and shows nothing, and Stop waiting is no control", idle(l0) && r0.row[3] > 60, JSON.stringify(l0));
S.dead = true;
await pass(45);
const l1 = await look();
check("the server silent for 45 seconds: still nothing said", idle(l1) && same(l1.rects, r0), JSON.stringify(l1));
await pass(25);
const l2 = await look();
check("the server silent for over a minute: the line says so, with for how long",
  offer(l2) && /^The editor's server has not answered for \d+ seconds\. /.test(l2.text), JSON.stringify(l2));
check("  and says what Stop waiting does before it is pressed: it closes the window and does not stop the build",
  / Stop waiting closes this window and does not stop the build: if it is still running, the Install window shows it once it has finished\.$/.test(l2.text), l2.text);
check("  and nothing moved: the window, Cancel build, More detail and the line are where they were, and the words fit their room", same(l2.rects, r0) && l2.fits, JSON.stringify([r0, l2.rects, l2.fits]));
if (SHOTS) await h.shot("waitline-server-silent");
await pass(70);
const l2b = await look();
check("  and the time it names goes on (minutes after two)", /has not answered for 2 minutes\./.test(l2b.text) && same(l2b.rects, r0) && l2b.fits, l2b.text);
// the server answers again: the build was in a long step all the while
S.prog = P({ quiet: 150, step: "Pouring the scrap" }); S.dead = false;
await pass(2);
const l3 = await look();
check("the server answers again: the line about the server is gone within two seconds", !/has not answered/.test(l3.text), l3.text);
check("  the build is known to run, in a long step: said with since when, and Stop waiting is not offered",
  noOffer(l3) && /^The build is in a long step and is still running: it last reported 2 minutes ago\.$/.test(l3.text), JSON.stringify(l3));
check("  and nothing moved", same(l3.rects, r0) && l3.fits, JSON.stringify([r0, l3.rects]));
if (SHOTS) await h.shot("waitline-long-step");
const tabStops = await page.evaluate(async () => { const ui = await import("/static/js/ui.js"); return ui.tabStops(document.querySelector("#modal .modal-box")).map((x) => x.textContent.trim().slice(0, 20)); });
check("  Stop waiting is no stop for Tab while it is not offered", !tabStops.some((t) => /Stop waiting/.test(t)), JSON.stringify(tabStops));
S.prog = P({ quiet: 0.4, step: "Letting the scrap come to rest" });
await pass(2);
const l4 = await look();
check("the build reports again: the line shows nothing, and nothing moved", idle(l4) && same(l4.rects, r0), JSON.stringify(l4));

// ---------------------------------------------------------------- a build that reports nothing for ten minutes
S.prog = P({ quiet: 660 });
await pass(2);
const l5 = await look();
check("no report for ten minutes though the server answers: said, Cancel build named first, Stop waiting offered and explained",
  offer(l5) && /^The build has reported nothing for 11 minutes, though the editor's server answers\. It may be in a very long step\. Cancel build stops it\. Stop waiting closes this window and leaves the build running\.$/.test(l5.text)
  && same(l5.rects, r0) && l5.fits, JSON.stringify(l5));

// ---------------------------------------------------------------- far past its estimate, still reporting
S.prog = P({ quiet: 2 });
await pass(2);
check("(reporting again: nothing said)", idle(await look()));
for (let i = 0; i < 12; i++) { S.prog = P({ quiet: 2 }); await pass(60); }      // 12 more minutes: over planned + 10 minutes
const l6 = await look();
check("far past its estimate and still reporting: said as still running, with nothing to press",
  noOffer(l6) && l6.text === "The build is taking longer than estimated. It is still running." && same(l6.rects, r0), JSON.stringify(l6));
S.prog = P({ quiet: 90 });
await pass(2);
const l7 = await look();
check("  and in a long step as well: both said in the one line", noOffer(l7) && /^The build is in a long step and is still running: it last reported 9\d seconds ago\. It is taking longer than estimated\.$/.test(l7.text) && same(l7.rects, r0) && l7.fits, JSON.stringify(l7));

// ---------------------------------------------------------------- Stop waiting, pressed
S.dead = true;
await pass(70);
const l8 = await look();
check("(the server silent again: Stop waiting offered)", offer(l8) && /has not answered/.test(l8.text), l8.text);
const nErr = h.errors.length;
await page.evaluate(() => document.querySelector("#modal-body .stop button").click());
await pass(1);
await page.waitForFunction(() => (document.querySelector(".modal-box .wtag") || {}).textContent === "/ STOPPED WAITING:", null, { timeout: 10000 });
const after = await page.evaluate(() => document.getElementById("modal-body").innerText.replace(/\s+/g, " "));
check("Stop waiting ends the wait, asks the server for no cancel, and the window says the build may go on",
  S.cancels === 0 && S.builds === 1 && /You stopped waiting for the build\./.test(after) && /the build goes on there/.test(after), after.slice(0, 400));
h.errors.splice(nErr);                                   // (the browser's own lines for the requests the test left unanswered)
if (S.release) S.release();
await closeWindow();

// ---------------------------------------------------------------- saving the level takes over a minute
let free; S.hold = new Promise((ok) => { free = ok; }); S.dead = false; S.prog = IDLE; S.builds = 0;
await startBuild();
await pass(50);
const s0 = await look();
check("saving the level for 50 seconds: nothing said", idle(s0), JSON.stringify(s0));
await pass(15);
const s1 = await look();
check("saving for over a minute: Stop waiting offered, and the line says the build is then not started and the changes stay",
  offer(s1) && s1.text === "Saving the level has taken over a minute. Stop waiting gives up on the save: the build is not started, and your changes stay in the editor, marked as unsaved."
  && same(s1.rects, s0.rects) && s1.fits, JSON.stringify(s1));
free(); S.hold = null; S.prog = P();
await pass(3);
const s2 = await look();
check("the save comes through: the line is gone and the build starts", idle(s2) && S.builds === 1 && same(s2.rects, s0.rects), JSON.stringify([s2, S.builds]));
const nErr2 = h.errors.length;
S.prog = IDLE;
if (S.release) S.release();                              // the stand-in build request ends: the page says the build did not finish
await pass(8);
h.errors.splice(nErr2);

// ---------------------------------------------------------------- the words, for every case (main.js waitLine)
const words = await page.evaluate(async () => {
  const { waitLine } = await import("/static/js/main.js");
  const w = (o) => waitLine({ sentMs: 1, runS: 100, silentS: null, running: true, quietS: 0, late: false, ...o });
  return { none: w({}), notRunning: w({ running: false, quietS: 9999, late: true }), silentShort: w({ silentS: 59 }), silentWins: w({ silentS: 61, quietS: 9999, late: true }),
    saving: waitLine({ sentMs: null, runS: 30 }), quietEdge: w({ quietS: 60 }), quietJust: w({ quietS: 61 }) };
});
check("the line's rule: nothing while all is well, while the server builds another level, or under a minute; a silent server is said before anything about the build",
  words.none === null && words.notRunning === null && words.silentShort === null && words.saving === null && words.quietEdge === null
  && words.silentWins[1] === true && /has not answered/.test(words.silentWins[0]) && words.quietJust[1] === false, JSON.stringify(words));

// (the browser's own console lines for the progress requests the test left unanswered are not the page's errors)
for (let i = h.errors.length - 1; i >= 0; i--) if (/Failed to load resource: net::ERR_FAILED/.test(h.errors[i])) h.errors.splice(i, 1);
await h.finish(`${OUT}/waitline-checks.txt`);
