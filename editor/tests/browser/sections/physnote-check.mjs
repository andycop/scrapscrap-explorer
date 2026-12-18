// A build without physics, as the page shows it: the Build window's line before the build ("This build will run
// without physics.") with How to fix this, which moves nothing in the window when it opens; the report's "Built
// without physics" with what it means and the next step; and the first set-up page's screen for a cause the user can
// fix, with Try again and Continue without physics.
// How the causes are made: the run's editor has its engines, so its answers are replaced in the browser. GET
// /api/physics, the build request and its progress, and the set-up page's /api/setup are answered here; the texts in
// those answers are the real ones, taken from tools/physics_check.py (asked as the packaged app on Windows without
// the game's library, and for an unknown library). No build runs and nothing reaches the server but page loads.
// usage: node physnote-check.mjs OUTDIR [noshots]
import { start, BASE } from "../lib.mjs";
import { execFileSync } from "child_process";
import path from "path";
const OUT = process.argv[2] || "/tmp/physnote-out";
const SHOTS = !process.argv.includes("noshots");
const REPO = process.env.SUITE_REPO || path.resolve(path.dirname(new URL(import.meta.url).pathname), "..", "..", "..", "..");
const PY = process.env.SUITE_PY || "python3";
const LEVEL = "four-piles";
const SIZES = [[1920, 1080], [1366, 768]];

// the real answers of tools/physics_check.py for three cases
const ask = `
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import box3d as B3, physics_check as PC, build_level as BL
none = Path(tempfile.mkdtemp()) / "scrapscrap_Data"; none.mkdir()
no_mj = ModuleNotFoundError("No module named 'mujoco'")
keys = ("available", "engine", "cause", "user_fixable", "why", "step", "detail")
out = {}
fix = PC.check(none, env="", system="win32", frozen=True, mujoco_error=no_mj)
(none / "Plugins" / "x86_64").mkdir(parents=True); (none / "Plugins" / "x86_64" / "box3d.dll").write_bytes(b"x")
def unknown(path):
    raise B3.Unusable("Box3D 0.9.0: this editor knows Box3D 0.1 and 0.2")
B3.probe = unknown
author = PC.check(none, env="", system="win32", frozen=True, mujoco_error=no_mj)
B3.probe = lambda path: (0, 1, 0)
ok = PC.check(none, env="", system="win32", frozen=True, mujoco_error=no_mj)
for name, av in (("fix", fix), ("author", author), ("ok", ok)):
    out[name] = {k: av[k] for k in keys}
    if not av["available"]:
        w = BL.physics_not_run_warning(av)
        out[name + "_warning"], out[name + "_built"] = w, PC.without_physics([w], frozen=True, mujoco="missing")
print(json.dumps(out))`;
const A = JSON.parse(execFileSync(PY, ["-I", "-c", ask, path.join(REPO, "tools")], { encoding: "utf8" }).trim().split("\n").pop());

const h = await start(OUT, { width: 1920, height: 1080 });
const { page, check, wait } = h;
check("the answers are the real texts: a cause the user can fix, one only the author can, and an engine",
  A.fix.cause === "library-missing" && A.fix.user_fixable === true && A.author.cause === "library-unknown" && A.author.user_fixable === false && A.ok.available === true,
  JSON.stringify([A.fix.cause, A.author.cause, A.ok.engine]));

// what the server answers, per step of the test
let physics = A.ok, physicsAsked = 0, buildAnswer = null, releaseBuild = null;
await page.route(/\/api\/physics(\?|$)/, (r) => { physicsAsked++; return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(physics) }); });
await page.route(/\/api\/build\/progress/, (r) => r.fulfill({ status: 200, contentType: "application/json",
  body: JSON.stringify({ running: true, level: LEVEL, elapsed: 3, estimate: 60, remaining: 50, fraction: 0.2, basis: "pieces", planned: 60, step: "Pouring the scrap", line: "", early: false }) }));
await page.route(/\/api\/levels\/[^/]+\/build$/, async (r) => {
  if (r.request().method() !== "POST") return r.fallback();
  await new Promise((ok) => { releaseBuild = ok; });
  return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(buildAnswer) });
});
const built = (np, warning) => ({ ok: true, connected: true, built: true, fails: [], warnings: warning ? [warning] : [], without_physics: np || null,
  written: "levels/four-piles/build", files: ["level2", "sharedassets2.assets", "stats.json"], preview: false, summary: { seconds: 41 },
  report: { level: LEVEL } });

// the rectangle of everything in the Build window that can be pressed or read, but the fix's own text
const rects = () => page.evaluate(() => {
  const out = {}, box = document.querySelector(".modal-box"), body = document.getElementById("modal-body");
  const put = (k, e) => { if (e) { const r = e.getBoundingClientRect(); out[k] = [r.left, r.top, r.width, r.height].map((v) => Math.round(v * 100) / 100); } };
  put("window", box);
  for (const [k, sel] of [["tag", ".wtag"], ["name", "h1"], ["bar", ".segs"], ["step", ".step"], ["left", ".left"], ["line", ".physnote p.warn, p.physnote"],
    ["how", ".physnote .how"], ["stays", ".waitpanel > p:not(.hint):not(.physnote)"], ["more", "details.more summary"]]) put(k, body.querySelector(sel));
  return out;
});
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const startBuild = async () => {
  await page.evaluate(() => document.querySelector('[data-cmd="build"]').click());
  await page.waitForSelector(".build-progress", { timeout: 20000 });
};
const windowText = () => page.evaluate(() => document.getElementById("modal-body").innerText.replace(/\s+/g, " "));
const endBuild = async (answer) => { buildAnswer = answer; for (let i = 0; i < 100 && !releaseBuild; i++) await wait(100); releaseBuild(); releaseBuild = null; await page.waitForSelector(".build-report", { timeout: 20000 }); await wait(300); };
const closeReport = async () => { await page.evaluate(() => [...document.querySelectorAll("#modal-actions button")].find((b) => b.textContent === "Close").click()); await wait(300); };

await h.open(LEVEL);
for (const [w, hh] of SIZES) {
  await h.size(w, hh);
  const tag = `${w}`;
  // -- an engine: no line, and the plain success
  physics = A.ok; physicsAsked = 0;
  await startBuild();
  check(`${tag}: with an engine the Build window has no line about physics, and the server was asked`,
    physicsAsked === 1 && !(await page.$(".physnote")) && !/without physics/.test(await windowText()), `asked ${physicsAsked}`);
  await endBuild(built(null));
  check(`${tag}: and its report is the plain success`, /Built, all checks passed/i.test(await windowText()));
  await closeReport();

  // -- a cause the user can fix
  physics = A.fix; physicsAsked = 0;
  await startBuild();
  const first = await rects();
  const txt0 = await windowText();
  check(`${tag}: no engine: the line is in the Build window from the moment it opens`,
    physicsAsked === 1 && txt0.includes("This build will run without physics.") && txt0.includes("How to fix this") && !!first.how, txt0.slice(0, 160));
  const hidden = await page.evaluate(() => getComputedStyle(document.querySelector(".physfix")).visibility);
  check(`${tag}: the fix is not shown until asked for, and its room is kept`, hidden === "hidden" && (await page.evaluate(() => document.querySelector(".physfix").getBoundingClientRect().height)) > 10);
  await wait(1800);                                       // the window follows the build meanwhile
  check(`${tag}: nothing moved while the build went on`, same(first, await rects()));
  await page.click(".physnote .how");
  await wait(200);
  const open = await rects();
  const fixText = await page.evaluate(() => { const e = document.querySelector(".physfix"); return getComputedStyle(e).visibility === "visible" ? e.innerText : ""; });
  check(`${tag}: How to fix this shows the cause and its next step in the window`,
    fixText === `${A.fix.why} ${A.fix.step} Then build again.` && /Verify integrity of game files/.test(fixText) && !/pip/.test(fixText), fixText);
  check(`${tag}: and no control of the window moved by a pixel when it opened`, same(first, open), JSON.stringify([first, open]));
  check(`${tag}: the fix lies inside the window, under its line and over nothing else`, await page.evaluate(() => {
    const f = document.querySelector(".physfix").getBoundingClientRect(), b = document.querySelector(".modal-box").getBoundingClientRect();
    const l = document.querySelector(".physnote p.warn").getBoundingClientRect(), s = document.querySelector(".waitpanel > p:not(.hint):not(.physnote)").getBoundingClientRect();
    return f.left >= b.left && f.right <= b.right && f.top >= l.bottom - 1 && f.bottom <= s.top + 1;
  }));
  if (SHOTS) await h.shot(`build-window-note-${tag}`);
  await page.click(".physnote .how");
  await wait(150);
  check(`${tag}: closing it again moves nothing either`, same(first, await rects()));
  await page.click(".physnote .how");
  await endBuild(built(A.fix_built, A.fix_warning));
  const rep = await windowText();
  check(`${tag}: the report's heading is Built without physics, never the plain success`,
    /Built without physics/i.test(rep) && !/all checks passed/i.test(rep) && /BUILT, WITHOUT PHYSICS:/.test(rep), rep.slice(0, 200));
  check(`${tag}: it says what that means in one sentence, that the level can be installed, and the next step`,
    rep.includes("The scrap was only lowered straight down, so piles keep their poured shape. The level can still be installed.")
    && rep.includes(`${A.fix.why} ${A.fix.step} Then build again.`), rep.slice(0, 500));
  check(`${tag}: the heading is amber`, await page.evaluate(() => {
    const e = document.querySelector(".build-report .lead .step"), c = getComputedStyle(e).color, probe = document.createElement("span");
    probe.className = "warn"; document.body.append(probe); const want = getComputedStyle(probe).color; probe.remove();
    return e.classList.contains("warn") && c === want;
  }));
  check(`${tag}: the builder's line is under More detail, and not a second time under Worth a look`,
    await page.evaluate((wn) => { const d = document.querySelector(".physnote.after details.more"); return !!d && !d.open && d.querySelector("pre").textContent === wn && !/Worth a look/.test(document.getElementById("modal-body").innerText); }, A.fix_warning));
  check(`${tag}: Install to game is still offered`, await page.evaluate(() => [...document.querySelectorAll("#modal-actions button")].some((b) => b.textContent === "Install to game")));
  if (SHOTS) await h.shot(`built-without-physics-${tag}`);
  await closeReport();

  // -- a cause only the author can fix: one calm line, nothing to open
  physics = A.author;
  await startBuild();
  const t = await windowText();
  check(`${tag}: a cause only the author can fix: the one line with its next step, and nothing to open`,
    t.includes("This build will run without physics. Look for a newer version of the editor.") && !(await page.$(".physnote .how")) && !(await page.$(".physfix")), t.slice(0, 200));
  if (SHOTS) await h.shot(`build-window-author-only-${tag}`);
  await endBuild(built(A.author_built, A.author_warning));
  const rep2 = await windowText();
  check(`${tag}: its report: Built without physics, with that step and no Then build again`,
    /Built without physics/i.test(rep2) && rep2.includes(`${A.author.why} ${A.author.step}`) && !rep2.includes("Then build again"), rep2.slice(0, 300));
  await closeReport();
}

// ---------------------------------------------------------------- the first set-up page
// The page is the server's own (GET /welcome serves it); it is shown at / with a set-up that runs and then ends.
const setupHtml = await (await fetch(`${BASE}/welcome`)).text();
let setupState = "running";
const st = (over) => ({ state: "idle", kind: null, title: "", message: "", phase: "", done: 0, total: 0, offer: null, setup_build: null, plan: null,
  needed: true, game_data_dir: "SCRAPSCRAP/scrapscrap_Data", config_file: "config.json", backup_dir: "backup", job: null, ...over });
const sp = await h.ctx.newPage();
const errs = [];
sp.on("pageerror", (e) => errs.push(e.message));
let physicsSetup = A.fix, asked = 0;
await sp.route(/\/api\/physics(\?|$)/, (r) => { asked++; return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(physicsSetup) }); });
await sp.route(/\/api\/setup$/, (r) => r.fulfill({ status: 200, contentType: "application/json",
  body: JSON.stringify(setupState === "waiting" ? st({ state: "waiting", plan: { game_dir: "C:\\Program Files (x86)\\Steam\\steamapps\\common\\SCRAPSCRAP", game_data_dir: "C:\\Program Files (x86)\\Steam\\steamapps\\common\\SCRAPSCRAP\\scrapscrap_Data", copy_dir: "C:\\Users\\you\\AppData\\Local\\SCRAPSCRAP Levels", size: 250 << 20, free: 90 << 30 } })
    : setupState === "running" ? st({ state: "running", phase: "Checking the game files", done: 1, total: 4 }) : st({ state: "ok", needed: false })) }));
await sp.route(/\/api\/welcome(\?|$)/, (r) => r.fulfill({ status: 200, contentType: "application/json", body: '{"available":false}' }));
await sp.route(`${BASE}/`, (r) => r.fulfill({ status: 200, contentType: "text/html", body: setupHtml }));
const vis = (id) => sp.evaluate((i) => !document.getElementById(i).classList.contains("hidden"), id);
const moreText = () => sp.evaluate(() => document.getElementById("mtext").textContent);
for (const [w, hh] of SIZES) {
  await sp.setViewportSize({ width: w, height: hh });
  setupState = "waiting"; physicsSetup = A.fix; asked = 0;
  await sp.goto(`${BASE}/`);
  await sp.waitForFunction(() => !document.getElementById("before").classList.contains("hidden"));
  check(`set-up ${w}: before the start button, the plan says that the physics is checked too`,
    (await sp.evaluate(() => document.getElementById("before").innerText)).includes("The editor will also check that it can use physics") && asked === 0);
  setupState = "running";
  await sp.waitForFunction(() => !document.getElementById("running").classList.contains("hidden"), null, { timeout: 10000 });
  setupState = "done";
  await sp.waitForFunction(() => !document.getElementById("physics").classList.contains("hidden"), null, { timeout: 10000 });
  const body = await sp.evaluate(() => document.getElementById("physics").innerText.replace(/\s+/g, " "));
  check(`set-up ${w}: a cause the user can fix is shown in the same page, with its next step`,
    body.includes("The editor is set up, but it cannot use physics yet") && body.includes(A.fix.why) && body.includes(`${A.fix.step} Then press Try again.`)
    && !(await vis("ready")) && sp.url() === `${BASE}/`, body.slice(0, 300));
  check(`set-up ${w}: with Try again and Continue without physics, and the technical reasons under More detail only`,
    /try again/i.test(await sp.evaluate(() => document.getElementById("phretry").textContent)) && /continue without physics/i.test(await sp.evaluate(() => document.getElementById("phskip").textContent)) && !body.includes(A.fix.detail) && (await moreText()).includes(A.fix.detail)
    && !(await sp.evaluate(() => document.getElementById("more").open)));
  if (SHOTS) await sp.screenshot({ path: `${OUT}/setup-physics-not-available-${w}.png` });
  const n = asked;
  await sp.click("#phretry");
  await sp.waitForFunction(() => document.getElementById("perr").textContent !== "", null, { timeout: 10000 });
  check(`set-up ${w}: Try again asks again; still not available stays on the screen and says so there`,
    asked === n + 1 && (await vis("physics")) && (await sp.evaluate(() => document.getElementById("perr").textContent)) === "Checked again: the editor still cannot use physics.");
  physicsSetup = A.ok;
  await sp.click("#phretry");
  await sp.waitForFunction(() => !document.getElementById("ready").classList.contains("hidden"), null, { timeout: 10000 });
  check(`set-up ${w}: fixed: Try again goes on to Ready, which says nothing of physics but one line under More detail`,
    !(await vis("physics")) && !/physics/i.test(await sp.evaluate(() => document.getElementById("ready").innerText))
    && (await moreText()) === "Physics: ready (Box3D 0.1.0)" && (await sp.evaluate(() => document.getElementById("perr").textContent)) === "");
  // Continue without physics
  setupState = "running"; physicsSetup = A.fix;
  await sp.goto(`${BASE}/`);
  await sp.waitForFunction(() => !document.getElementById("running").classList.contains("hidden"));
  setupState = "done";
  await sp.waitForFunction(() => !document.getElementById("physics").classList.contains("hidden"), null, { timeout: 10000 });
  await sp.click("#phskip");
  await sp.waitForFunction(() => !document.getElementById("ready").classList.contains("hidden"), null, { timeout: 10000 });
  check(`set-up ${w}: Continue without physics goes on to Ready`, (await vis("ready")) && !(await vis("physics")) && (await moreText()).startsWith("Physics: not available."));
  // only the author can fix it, and a check that does not answer: nothing on the main page
  for (const [what, answer, want] of [["a cause only the author can fix", A.author, "Physics: not available. "], ["a check that does not answer", null, "Physics: could not be checked."]]) {
    setupState = "running"; physicsSetup = answer;
    if (!answer) { await sp.unroute(/\/api\/physics(\?|$)/); await sp.route(/\/api\/physics(\?|$)/, (r) => r.fulfill({ status: 500, contentType: "application/json", body: '{"error":"made up by the test"}' })); }
    await sp.goto(`${BASE}/`);
    await sp.waitForFunction(() => !document.getElementById("running").classList.contains("hidden"));
    setupState = "done";
    await sp.waitForFunction(() => !document.getElementById("ready").classList.contains("hidden"), null, { timeout: 10000 });
    check(`set-up ${w}: ${what}: straight to Ready, nothing about it on the main page, a line under More detail`,
      !(await vis("physics")) && !/physics/i.test(await sp.evaluate(() => document.getElementById("ready").innerText)) && (await moreText()).startsWith(want), await moreText());
    if (!answer) { await sp.unroute(/\/api\/physics(\?|$)/); await sp.route(/\/api\/physics(\?|$)/, (r) => { asked++; return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(physicsSetup) }); }); }
  }
}
check("the set-up page raised no errors", errs.length === 0, errs.slice(0, 3).join(" || "));
await sp.close();
await h.finish(`${OUT}/results.txt`);
