// No status readout may move a control: the top bar's buttons and menu titles, and the items of its three menus, are
// at the same pixels whether the level is saved, has unsaved changes, is being saved or could not be saved, whatever
// undo and redo have to offer, and however many problems the count beside GAME lists. Measured at 1920, 1366 and 900 wide,
// with a short and a long level name. Saves reach the run's own editor and its own copy of the levels only.
// usage: node nomove-check.mjs OUTDIR [noshots]
import { start } from "../lib.mjs";
const OUT = process.argv[2] || "/tmp/nomove-out";
const h = await start(OUT, { width: 1920, height: 1080, allowSave: true });
const { page, check, wait, E } = h;
const PUZZLE = "puzzle:Puzzle_CableMatch";
const LEVELS = ["seven-cranes", "the-long-level-name-for-the-top-bar-test"];
const SIZES = [[1920, 1080], [1366, 768], [900, 600]];
const SHOTS = !process.argv.includes("noshots");
const MENUS = ["mb-level", "mb-site", "mb-game"];

// how a save is answered: "" as the server does, "fail" refused in the page, "hold" kept waiting until release()
let saveMode = "", held = [];
await page.route(/\/api\/levels\/[^/]+(\/grid\/\w+)?$/, async (r) => {
  if (r.request().method() !== "PUT" || !saveMode) return r.fallback();
  if (saveMode === "fail") return r.fulfill({ status: 500, contentType: "application/json", body: '{"error":"made up by the test"}' });
  await new Promise((ok) => held.push(ok));
  return r.fallback();
});
const release = () => { saveMode = ""; for (const ok of held) ok(); held = []; };

const blur = () => page.evaluate(() => document.activeElement && document.activeElement.blur());
const state = () => page.evaluate(() => {
  const e = document.getElementById("save-state"), q = (c) => document.querySelector(`[data-cmd="${c}"]`);
  return { text: e.textContent, dirty: e.classList.contains("dirty"), undo: !q("undo").disabled, redo: !q("redo").disabled, checks: document.getElementById("checks").innerText.replace(/\s+/g, " ").trim() };
});
// the rectangle of every control of the bar, to the pixel as the browser reports it
const barRects = () => page.evaluate(() => {
  const out = {};
  for (const b of document.querySelectorAll("#menubar > button, #menubar .bar > button")) {
    const r = b.getBoundingClientRect();
    out[b.id || b.dataset.cmd] = [r.left, r.top, r.width, r.height];
  }
  return out;
});
// and of every item of the three menus, each opened in turn
async function menuRects() {
  const out = {};
  for (const id of MENUS) {
    await page.click(`#${id}`); await wait(120);
    Object.assign(out, await page.evaluate((id) => {
      const m = document.getElementById(document.getElementById(id).dataset.menu), o = {};
      const mr = m.getBoundingClientRect();
      o[`${id} menu`] = [mr.left, mr.top, mr.width, mr.height];
      for (const x of m.querySelectorAll('[role="menuitem"]')) {
        if (x.hidden) continue;
        const r = x.getBoundingClientRect();
        o[`${id} > ${x.dataset.cmd || x.id || x.className}`] = [r.left, r.top, r.width, r.height];
      }
      return o;
    }, id));
    await page.keyboard.press("Escape"); await wait(80);
  }
  await blur(); await page.mouse.move(700, 500);
  return out;
}
const rects = async () => ({ ...(await barRects()), ...(await menuRects()) });
const diff = (a, b) => [...new Set([...Object.keys(a), ...Object.keys(b)])].filter((k) => JSON.stringify(a[k]) !== JSON.stringify(b[k]))
  .map((k) => `${k} ${JSON.stringify(a[k])} -> ${JSON.stringify(b[k])}`);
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
  const s = document.getElementById("save-state"), slot = s.parentElement.getBoundingClientRect(), sr = s.getBoundingClientRect(), n = document.getElementById("lvl-name");
  if (sr.right > slot.right + 0.5 || sr.left < slot.left - 0.5) bad.push("the saved state is wider than its place");
  const fit = bar.querySelector('[data-cmd="fit"]').getBoundingClientRect(), after = [...bar.querySelectorAll(":scope > button")].map((b) => b.getBoundingClientRect().left);
  if (slot.left < fit.right || slot.right > Math.min(...after)) bad.push("the saved state is not between Fit and the free space");
  if (sr.height > 0 && (sr.top < br.top || sr.bottom > br.bottom || sr.height > 24)) bad.push("the saved state wraps");
  return { bad, free: Math.round(bar.querySelector(".grow").getBoundingClientRect().width), name: Math.round(n.getBoundingClientRect().width), nameCut: n.scrollWidth > n.clientWidth };
});

for (const [w, hh] of SIZES) {
  await h.size(w, hh);
  for (const level of LEVELS) {
    const tag = `${w} wide, ${level.length > 20 ? "long name" : "short name"}`;
    await h.open(level);
    await E("a.setTool('select'); a.select(arg)", PUZZLE); await wait(300); await blur();
    const stages = [];
    const take = async (name) => { stages.push({ name, st: await state(), r: await rects(), lay: await layout() }); };

    if (SHOTS) await page.screenshot({ path: `${OUT}/bar-saved-${w}-${level.length > 20 ? "long" : "short"}.png`, clip: { x: 0, y: 0, width: w, height: 60 } });
    await take("saved");
    await page.keyboard.press("ArrowRight"); await wait(350);
    await take("a change made");
    if (SHOTS) await page.screenshot({ path: `${OUT}/bar-unsaved-${w}-${level.length > 20 ? "long" : "short"}.png`, clip: { x: 0, y: 0, width: w, height: 60 } });
    await page.keyboard.press("Control+z"); await wait(350);
    await take("the change undone");
    await page.keyboard.press("Control+Shift+z"); await wait(350);
    await take("the change redone");
    // more and fewer problems in the count beside GAME
    const issues0 = await E("return S.derived.issues.length");
    await E(`const keep = S.derived.issues; S.derived.issues = [...keep, ...Array.from({ length: 12 }, (_, i) => ({ level: i < 5 ? "error" : i < 9 ? "warning" : "info", what: "made up", why: "by the test" }))];
      a.app.updateStatus(); S.derived.issues = keep;`);
    await wait(150);
    await take("12 more problems counted");
    await E("S.derived.issues = []; a.app.updateStatus(); S.derived.issues = arg === 0 ? [] : S.derived.issues;", issues0); await wait(150);
    await take("no problems counted");
    await E("a.app.updateStatus()"); await wait(100);
    // a save that is refused
    saveMode = "fail";
    await page.keyboard.press("Control+s"); await wait(700);
    await take("save failed");
    // a save under way
    saveMode = "hold";
    await page.keyboard.press("Control+s"); await wait(500);
    await take("saving");
    release(); await wait(1200);
    await take("saved again");
    // back as it was, for the next size: undo the move and save
    await page.keyboard.press("Control+z"); await wait(300);
    await page.keyboard.press("Control+s"); await wait(1200);
    await take("undone and saved");

    const by = (n) => stages.find((s) => s.name === n).st;
    check(`${tag}: the stages are what they are named`, by("saved").text === "Saved" && !by("saved").undo && by("a change made").text === "Unsaved changes" && by("a change made").undo && !by("a change made").redo
      && by("the change undone").redo && !by("the change undone").undo && by("save failed").text === "Unsaved changes" && by("saving").text === "Unsaved changes" && by("saved again").text === "Saved"
      && by("12 more problems counted").checks !== by("no problems counted").checks && /^no problems$/i.test(by("no problems counted").checks),
      stages.map((s) => `${s.name}: "${s.st.text}" undo ${s.st.undo ? "on" : "off"} redo ${s.st.redo ? "on" : "off"} [${s.st.checks}]`).join("; "));
    const base = stages[0];
    // the count beside GAME is itself a control whose words change: it grows to the left into free space, so its own
    // left edge and width are left out, and everything else must stay
    const own = (r) => { const o = { ...r }; delete o.checks; return o; };
    for (const s of stages.slice(1)) {
      const d = diff(own(base.r), own(s.r));
      check(`${tag}: ${s.name}: every bar button, menu title and menu item where it was when saved (${Object.keys(own(s.r)).length} rectangles)`, d.length === 0 && Object.keys(own(s.r)).length >= 20, d.slice(0, 6).join("; "));
    }
    const u = (s) => `undo x ${s.r.undo[0]} w ${s.r.undo[2]}, redo x ${s.r.redo[0]} w ${s.r.redo[2]}`;
    check(`${tag}: undo and redo are the same size on and off`, stages.every((s) => JSON.stringify([s.r.undo, s.r.redo]) === JSON.stringify([base.r.undo, base.r.redo])), `saved: ${u(base)}; unsaved: ${u(stages[1])}`);
    const right = (s) => s.r.checks[0] + s.r.checks[2];
    check(`${tag}: the problem count keeps its right edge and its height`, stages.every((s) => right(s) === right(base) && s.r.checks[1] === base.r.checks[1] && s.r.checks[3] === base.r.checks[3]), stages.map((s) => right(s)).join(" "));
    const bad = stages.flatMap((s) => s.lay.bad.map((b) => `${s.name}: ${b}`));
    check(`${tag}: nothing off the bar, wrapped, cut or overlapping in any state`, bad.length === 0, bad.slice(0, 6).join("; ") || `free space ${stages.map((s) => s.lay.free).join(" ")} px, name ${base.lay.name} px${base.lay.nameCut ? " (cut with ...)" : ""}`);
    check(`${tag}: the level name keeps its width in every state`, stages.every((s) => s.lay.name === base.lay.name), stages.map((s) => s.lay.name).join(" "));
  }
}
// the refused save is the test's own doing: its 500 and the save's rejection are expected, anything else is not
const expected = h.errors.filter((e) => /status of 500|made up by the test/.test(e)).length;
check("the refused saves show as errors of the page (so the save failed stage was a real refusal)", expected > 0, `${expected} of ${h.errors.length}`);
for (let i = h.errors.length - 1; i >= 0; i--) if (/status of 500|made up by the test/.test(h.errors[i])) h.errors.splice(i, 1);
await h.size(1920, 1080);
await h.finish(`${OUT}/nomove-checks.txt`);
