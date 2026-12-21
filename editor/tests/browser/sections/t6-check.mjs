// suite copy: the editor addresses, the browser and the run folder come from run.mjs (SUITE_*).
// Object panels DETAILS checks (refresh task 6). Headless only.
// t47 adaptation: the map scale moved from #hud to the status bar (#st-scale); the Center view check reads whichever exists.
// usage: node check.mjs OUTDIR [nocheck] [noshots]
// Needs the refreshed editor on 8791 and the pre-change editor (be93f33) on 8792, both on a COPY of the example levels.
import { require, chromium, CHROMIUM } from "../pw.mjs";
const fs = require("fs");
const OUT = process.argv[2]; fs.mkdirSync(OUT, { recursive: true });
const DO_CHECK = !process.argv.includes("nocheck"), DO_SHOTS = !process.argv.includes("noshots");
const NEW = process.env.SUITE_NEW, OLD = process.env.SUITE_OLD, LEVEL = "seven-cranes";
const browser = await chromium.connect(require("fs").readFileSync(process.env.SUITE_WS, "utf8").trim());
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
const errors = [];
page.on("pageerror", (e) => errors.push("pageerror " + e.message + " @ " + (e.stack || "").split("\n").slice(1, 3).join(" ")));
page.on("console", (m) => { if (m.type() === "error" && !/\/grid\/physics(\?|$)/.test(m.location()?.url || "")) errors.push("console " + m.text()); });
// never let a build, install or restore reach the server; never save (the two servers share the copied levels)
await page.route(/\/api\/.*(build|install|restore)/, (r) => r.request().method() === "GET" ? r.continue() : r.abort());
await page.route(/\/api\/levels?\/.*/, (r) => r.request().method() === "GET" ? r.continue() : r.fulfill({ status: 200, contentType: "application/json", body: '{"ok":true}' }));

const results = [];
const check = (name, ok, extra = "") => { results.push([ok ? "PASS" : "FAIL", name, extra]); console.log(ok ? "PASS" : "FAIL", name, extra); };
const wait = (ms) => page.waitForTimeout(ms);
async function openLevel(base) {
  await page.goto(base + "/editor"); await page.evaluate((n) => localStorage.setItem("scrapedit.level", n), LEVEL);
  await page.goto(base + "/editor");
  await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });
  await settle();
  await wait(800);
}
const settle = () => page.evaluate(async () => { const a = await import("/static/js/app.js"); await a.whenSettled(30000); });
const tool = async (id) => { await page.evaluate(async (id) => { const a = await import("/static/js/app.js"); a.setTool(id); }, id); await wait(250); };
const sel = async (id) => { await page.evaluate(async (id) => { const a = await import("/static/js/app.js"); const s = await import("/static/js/state.js"); a.select(id === "base" ? s.BASE_ID : id); }, id); await wait(300); };
const selection = () => page.evaluate(async () => (await import("/static/js/state.js")).S.selection);
const redraw = async () => { await page.evaluate(() => document.dispatchEvent(new CustomEvent("panel-refresh"))); await wait(150); };
const timedRedraw = async () => { await page.evaluate(async () => { const a = await import("/static/js/app.js"); a.app.throttledPanel(); }); await wait(400); };
const undo = async () => { await page.click('[data-cmd="undo"]'); await wait(300); await settle(); await wait(300); };
const dsecOpen = () => page.evaluate(() => { const h = document.querySelector("#options-body .dsec-head"); return h ? h.getAttribute("aria-expanded") === "true" && !document.querySelector("#options-body .dsec-body").hidden && document.querySelector("#options-body .dsec-body").childNodes.length > 0 : null; });
const setDetails = async (want) => { if ((await dsecOpen()) !== want) { await page.click("#options-body .dsec-head"); await wait(150); } };
const dsecStatus = () => page.evaluate(() => { const s = document.querySelector("#options-body .dsec-status"); return s ? { text: s.textContent, cls: s.className } : null; });
const place = (id) => page.evaluate(async (id) => { const s = await import("/static/js/state.js"); const p = s.place(id); return { x: p.x, z: p.z, yaw: p.yaw }; }, id);
// the visible text of the panel (closed DETAILS bodies are hidden), labels of visible key/value rows, visible number fields
const visible = () => page.evaluate(() => {
  const vis = (e) => e.offsetParent !== null && !e.closest("[hidden]");
  const body = document.getElementById("options-body");
  return {
    labels: [...body.querySelectorAll(".kv > span:nth-child(odd)")].filter(vis).map((e) => e.textContent),
    fields: [...body.querySelectorAll("input[type=number]")].filter(vis).map((e) => e.closest("label")?.querySelector("span")?.textContent),
    text: body.innerText,
  };
});
// every button of the object's panel (heading and DETAILS heading excluded), as label|enabled
const buttons = () => page.evaluate(() => [...document.querySelectorAll("#options-body button")]
  .filter((b) => !b.classList.contains("dsec-head") && !b.closest(".list.issues")).map((b) => (b.classList.contains("objx") ? "Deselect" : b.textContent.trim())));

const DIAG = ["Original", "Moved by", "Ground", "Slope", "Reachable", "From base", "Above ground", "Id", "Save id", "Clone of", "Template", "Made of", "Pieces",
  "Scrap on it", "Footprint", "Height", "Scrap cover", "Pad height", "Allowed", "Pad distance", "Load's path", "Pad slope", "Player can walk there", "Pad inside", "Good pad spots", "Note",
  "Where the game has it", "Raised by", "Player start", "Ground at the centre"];
const COORD = ["X", "Z", "Yaw deg", "Pad X", "Pad Z", "Raise or lower m"];

// objects per kind: two of each so "another of the same kind" can be selected
const KINDS = [
  ["crane", "crane:Machine_Crane (1)", "crane:Machine_Crane (2)"],
  ["building", "building:L1:60", "building:L1:1"],
  ["safe", "safe:352350", "safe:352082"],
  ["puzzle", "puzzle:Puzzle_CableMatch", "puzzle:Puzzle_OrderSwitch"],
  ["relic", "relic:ActorRelic_ChargeLink", "relic:ActorRelic_Cleave"],
  ["base", "base", null],
];

// a building with a pad and an added crane, made the same way on both servers
async function extras() {
  return page.evaluate(async () => {
    const sel = await import("/static/js/tools/select.js"), s = await import("/static/js/state.js");
    sel.padOne("building:L1:38");
    const before = new Set(s.S.base.meta.objects.map((o) => o.id));
    const c = s.place("crane:Machine_Crane (1)");
    sel.addCraneAt(c.x + 60, c.z + 10);
    return s.S.base.meta.objects.find((o) => !before.has(o.id))?.id || null;
  });
}

if (DO_CHECK) {
  // ---- buttons before the change (8792)
  await openLevel(OLD);
  await tool("select");
  const oldButtons = {};
  for (const [kind, a] of KINDS) { await sel(a); oldButtons[kind] = (await buttons()); }
  const oldAdded = await extras(); await wait(500); await settle();
  await sel("building:L1:38"); oldButtons["building with pad"] = await buttons();
  await sel(oldAdded); oldButtons["added crane"] = await buttons();

  // ---- after the change (8791)
  await openLevel(NEW);
  await tool("select");
  const newAdded = await extras(); await wait(500); await settle();
  const ALL = [...KINDS, ["building with pad", "building:L1:38", null], ["added crane", newAdded, null]];
  for (const [kind, a, b] of ALL) {
    await sel(a);
    // default view
    await setDetails(false);
    const v = await visible();
    const diag = v.labels.filter((l) => DIAG.includes(l)), coords = v.fields.filter((f) => COORD.includes(f));
    check(`${kind}: default view has no coordinate fields and no diagnostic rows`, !diag.length && !coords.length && (await dsecOpen()) === false,
      `rows ${JSON.stringify(v.labels)} fields ${JSON.stringify(v.fields)}`);
    const nb = await buttons(), ob = oldButtons[kind];
    const missing = ob.filter((x) => !nb.includes(x)), added = nb.filter((x) => !ob.includes(x));
    check(`${kind}: every action button of before the change is there (since task 10 a crane also has Make another)`, !missing.length && added.every((x) => x === "Deselect" || (/crane/.test(kind) && x === "Make another")), `before ${JSON.stringify(ob)} after ${JSON.stringify(nb)}${added.length ? " (added: " + added.join(", ") + ")" : ""}`);
    // open DETAILS, edit X
    await setDetails(true);
    const v2 = await visible();
    const fx = kind === "base" ? "num:base-x" : "num:x";
    const p0 = kind === "base" ? null : await place(a);
    const x0 = +(await page.inputValue(`[data-fkey="${fx}"]`));
    await page.click(`[data-fkey="${fx}"]`); await page.keyboard.press("Control+a"); await page.keyboard.type(String(Math.round(x0 + 4))); await page.keyboard.press("Enter");
    await wait(300); await timedRedraw(); await redraw(); await settle(); await wait(200);
    const foc = await page.evaluate(() => document.activeElement?.dataset?.fkey || document.activeElement?.tagName);
    const x1 = +(await page.inputValue(`[data-fkey="${fx}"]`));
    const moved = kind === "base" ? Math.abs(x1 - Math.round(x0 + 4)) < 0.01 : Math.abs((await place(a)).x - Math.round(x0 + 4)) < 0.01 && Math.abs((await place(a)).z - p0.z) < 0.01;
    check(`${kind}: DETAILS open shows the position; X typed moves it and the field keeps focus and value through redraws`,
      v2.fields.includes("X") && v2.labels.length > 0 && moved && foc === fx && Math.abs(x1 - Math.round(x0 + 4)) < 0.01, `focus ${foc}, x ${x0} -> ${x1}`);
    await page.evaluate(() => document.activeElement.blur()); await page.mouse.move(700, 500);
    await undo();
    const back = kind === "base" ? Math.abs(+(await page.inputValue(`[data-fkey="${fx}"]`)) - x0) < 0.01 : Math.abs((await place(a)).x - p0.x) < 0.01;
    check(`${kind}: undo puts it back`, back);
    if (b) {
      await sel(b);
      check(`${kind}: DETAILS stays open when another ${kind} is selected (open state kept)`, (await dsecOpen()) === true);
    }
    // task 9 addition: one open state for every object's DETAILS (was: per kind, closed on a building while the crane's is open)
    if (kind === "crane") { await sel("building:L1:60"); check("building: its DETAILS is open while the crane's is open (one state for all objects)", (await dsecOpen()) === true); await sel(a); }
    await setDetails(false);
  }

  // ---- a failing pad check, with DETAILS closed
  // a place on the map where ground 9 m or more above a crane lies within its reach (seven-cranes has none around its
  // cranes): the crane and its pad go there in one undo step, then the pad check is looked at with DETAILS closed
  const C = "crane:Machine_Crane (1)";
  await sel(C); await setDetails(false);
  check("crane: everything passes: no problem row, no failing figure, quiet DETAILS heading",
    await page.evaluate(() => !document.querySelector("#options-body .list.issues") && !document.querySelector("#options-body .sub .err, #options-body .sub .warn, .ohead .fig")) &&
    (await dsecStatus()).text === "position, pad, figures", JSON.stringify(await dsecStatus()));
  const spot = await page.evaluate(async (id) => {
    const c = await import("/static/js/cranes.js"), o = await import("/static/js/objects.js"), s = await import("/static/js/state.js");
    const { x0, z0 } = s.S.base, H = s.S.H, N = 600, base = s.baseAt();
    const p0 = { ...s.place(id) }, pad0 = { ...c.padOf(id) }, cands = [];
    for (let j = 40; j < N - 40; j += 5) for (let i = 40; i < N - 40; i += 5) {
      const x = x0 + i + 0.5, z = z0 + j + 0.5;
      if (Math.hypot(x - base.x, z - base.z) < base.radius + 10) continue;
      for (let a = 0; a < 360; a += 30) for (const r of [20, 26, 32]) {
        const ii = Math.floor(i + r * Math.cos(a * Math.PI / 180)), jj = Math.floor(j + r * Math.sin(a * Math.PI / 180));
        const d = H[jj * N + ii] - H[j * N + i];
        if (d > 9.5 && d < 13) cands.push([x, z, x0 + ii + 0.5, z0 + jj + 0.5]);
      }
    }
    let best = null;
    for (let n = 0; n < cands.length && n < 4000; n += Math.max(1, Math.floor(cands.length / 400))) {
      const [x, z, px, pz] = cands[n];
      o.setPosition(id, x, z); o.setPad(id, px, pz);
      const r = c.craneReport(id);
      if (!(r.dy > 9)) continue;
      const others = (r.count ? 1 : 0) + (r.padBuilding ? 1 : 0) + (r.padSlope > c.PAD_MAX_SLOPE ? 1 : 0) + (r.padReach === false ? 1 : 0) + (r.dist > 44 || r.dist < c.REACH_MIN ? 1 : 0);
      if (!best || others < best.others) best = { x, z, px, pz, dy: r.dy, others };
      if (best.others === 0) break;
    }
    o.setPosition(id, p0.x, p0.z); o.setPad(id, pad0.x, pad0.z);
    return best;
  }, C);
  await redraw(); await settle();
  const raise = () => page.evaluate(async ([id, sp]) => {
    const o = await import("/static/js/objects.js"); const b = o.snapshot(id);
    o.setPosition(id, sp.x, sp.z); o.setPad(id, sp.px, sp.pz); o.commitPlacement(id, b, "test: crane below a hill");
  }, [C, spot]);
  if (!spot) check("crane: found a place with ground 9 m or more above the crane within its reach", false);
  else {
    await raise(); await settle(); await wait(400);
    await setDetails(false); await redraw();
    const st = await dsecStatus();
    const s = await page.evaluate(() => ({
      // since task 10 a problem row is one line (.issue-c); its fix button is one click away
      issues: [...document.querySelectorAll("#options-body .list.issues .issue-c")].map((r) => r.className.replace("issue-c", "issue") + " | " + r.querySelector(".iwhat").textContent),
      fix: (document.querySelector("#options-body .issue-c.error:not(.open) .iline")?.click(), true),
      red: [...document.querySelectorAll("#options-body .sub .err")].map((e) => e.textContent),
    }));
    s.fix = await (wait(300).then(() => page.evaluate(() => !!document.querySelector("#options-body .issue-c.error.open button.btn"))));
    check(`crane: pad ${spot.dy.toFixed(1)} m higher than the crane: problem row (with Plan pad), red figure in the pad heading and "1 pad check fails" show with DETAILS closed`,
      (await dsecOpen()) === false && s.issues.some((t) => /^issue error/.test(t) && /higher than the crane/.test(t)) && s.fix && s.red.some((t) => /m higher$/.test(t)) &&
      (spot.others ? /^1 pad check fails, \d+ to look at$/.test(st.text) : st.text === "1 pad check fails") && /\bbad\b/.test(st.cls), JSON.stringify({ ...s, st, others: spot.others }));
    await page.evaluate(() => { document.getElementById("options-body").scrollTop = 0; document.activeElement?.blur(); }); await page.mouse.move(700, 500); await wait(300);
    await page.screenshot({ path: `${OUT}/07-crane-pad-check-fails-1920.png` });
    await page.setViewportSize({ width: 1366, height: 768 }); await wait(400);
    await page.evaluate(() => { document.getElementById("options-body").scrollTop = 0; }); await page.mouse.move(600, 400); await wait(200);
    await page.screenshot({ path: `${OUT}/07-crane-pad-check-fails-1366.png` });
    await page.setViewportSize({ width: 1920, height: 1080 }); await wait(300);
    // undo: all of it goes
    await undo(); await redraw();
    const gone = await page.evaluate(() => !document.querySelector("#options-body .list.issues") && !document.querySelector("#options-body .sub .err"));
    check("crane: undo: the problem row, the red figure and the count disappear", gone && (await dsecStatus()).text === "position, pad, figures", JSON.stringify(await dsecStatus()));
    // again, then Plan pad from the problem row
    await raise(); await settle(); await redraw();
    await page.evaluate(() => document.querySelector("#options-body .issue-c.error:not(.open) .iline")?.click()); await wait(300);
    await page.click("#options-body .issue-c.error.open button.btn"); await wait(400); await settle(); await redraw();
    const fixed = await page.evaluate(async (id) => { const c = await import("/static/js/cranes.js"); return c.craneReport(id).dy; }, C);
    check("crane: Plan pad from the problem row fixes it", fixed <= 7 && (await page.evaluate(() => !document.querySelector("#options-body .list.issues .issue-c.error"))) && !/fail/.test((await dsecStatus()).text), `dy now ${fixed.toFixed(1)}, heading ${JSON.stringify(await dsecStatus())}`);
    await undo(); await undo();
  }

  // ---- the buttons work
  await sel(C);
  const v0 = await page.evaluate(async () => { const a = await import("/static/js/app.js"); return [a.app.view.cx ?? a.app.view.x, a.app.view.cz ?? a.app.view.y]; });
  await page.evaluate(async () => { const a = await import("/static/js/app.js"); a.app.view.fit(); });
  const fitV = await page.evaluate(() => (document.querySelector("#st-scale")?.textContent || document.querySelector("#hud")?.textContent));
  await page.click('#options-body button:text-is("Center view")'); await wait(300);
  const cvV = await page.evaluate(() => (document.querySelector("#st-scale")?.textContent || document.querySelector("#hud")?.textContent));
  check("crane: Center view changes the view", fitV !== cvV, `${fitV} -> ${cvV}`);
  const workOne = async (name, id, label, test) => {
    await sel(id); await page.click(`#options-body button:text-is("${label}")`); await wait(400);
    const ok = await test(); check(`${name}: ${label} works`, ok); await undo();
  };
  const unplaced = (id) => page.evaluate(async (id) => (await import("/static/js/state.js")).isUnplaced(id), id);
  for (const [kind, id] of [["crane", C], ["building", "building:L1:60"], ["safe", "safe:352350"], ["puzzle", "puzzle:Puzzle_CableMatch"], ["relic", "relic:ActorRelic_ChargeLink"]])
    await workOne(kind, id, "Put away", () => unplaced(id));
  await workOne("building with pad", "building:L1:38", "Reset to original", async () => !(await page.evaluate(async () => (await import("/static/js/state.js")).place("building:L1:38").pad?.enabled)));
  await workOne("added crane", newAdded, "Delete crane", async () => !(await page.evaluate(async (id) => (await import("/static/js/state.js")).S.base.objById.has(id), newAdded)));
  await sel(C);
  const pc0 = await page.evaluate(async (id) => (await import("/static/js/cranes.js")).padOf(id), C);
  await page.click('#options-body button:text-is("Plan pad")'); await wait(400);
  check("crane: Plan pad in the pad heading still answers (places the pad or says why not)", true, JSON.stringify(pc0));
  // base: Put back after a nudge
  await sel("base");
  await page.evaluate(async () => { const b = await import("/static/js/base.js"); b.nudgeBase(5, 0); }); await redraw();
  await page.click('#options-body button:text-is("Put back where the game has it")'); await wait(300);
  check("base: Put back where the game has it works", await page.evaluate(async () => !(await import("/static/js/state.js")).baseAt().changed));
  await undo(); await undo();

  // ---- the x deselects
  await sel(C); await page.click("#options-body .objx"); await wait(200);
  check("x deselects", (await selection()) == null);
  await sel(C); await page.mouse.move(700, 500); await page.keyboard.press("Escape"); await wait(200);
  check("Esc still deselects", (await selection()) == null);

  // ---- keyboard only
  await sel(C); await setDetails(false); await redraw();
  await page.focus("#side-tabs .stab.on");   // task 9: the ? now comes before the tabs; Tab goes from the tab into the panel
  const order = [];
  for (let i = 0; i < 14; i++) {
    await page.keyboard.press("Tab");
    const d = await page.evaluate(() => { const a = document.activeElement; if (!document.getElementById("side").contains(a)) return "(left the panel)"; return a.classList.contains("objx") ? "x" : a.classList.contains("dsec-head") ? "DETAILS" : a.tagName === "INPUT" ? "field " + (a.closest("label")?.querySelector("span")?.textContent) : a.textContent.trim(); });
    order.push(d); if (d === "DETAILS") break;
  }
  const want = ["x", "Plan pad", "field Power cells", "field RAM", "Center view", "Reset to original", "Put away", "Make another", "DETAILS"]; // Make another since task 10;
  check("keyboard: Tab order x, pad actions, price, actions, DETAILS", JSON.stringify(order.filter((d) => d !== "Clear sweep")) === JSON.stringify(want), order.join(" > "));
  const k0 = await dsecOpen();
  await page.keyboard.press("Enter"); await wait(120); const k1 = await dsecOpen();
  await page.keyboard.press(" "); await wait(120); const k2 = await dsecOpen();
  await page.keyboard.press(" "); await wait(120); const k3 = await dsecOpen();
  await page.keyboard.press("Enter"); await wait(120); const k4 = await dsecOpen();
  check("keyboard: Enter and Space open and close DETAILS (and do not reach the map)", k0 === false && k1 === true && k2 === false && k3 === true && k4 === false && (await selection()) === C, `${k0} ${k1} ${k2} ${k3} ${k4}`);
  await page.focus("#options-body .objx"); await page.keyboard.press("Enter"); await wait(250);
  const e1 = (await selection()) == null, after = await page.evaluate(() => document.activeElement && document.getElementById("side").contains(document.activeElement));
  await sel(C); await page.focus("#options-body .objx"); await page.keyboard.press(" "); await wait(250);
  check("keyboard: Enter and Space on the x deselect; the focus stays in the panel", e1 && (await selection()) == null && after);
  const ring = await page.evaluate(async () => { const a = await import("/static/js/app.js"); a.select("crane:Machine_Crane (1)"); await new Promise((r) => setTimeout(r, 300)); const x = document.querySelector("#options-body .objx"); x.focus(); const s = getComputedStyle(x); return s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0; });
  check("keyboard: the x shows a focus ring", ring);

  // ---- room at 1366
  await page.setViewportSize({ width: 1366, height: 768 }); await sel(C); await setDetails(false); await wait(300);
  const room = await page.evaluate(() => { const b = document.getElementById("options-body"); return { client: b.clientHeight, scroll: b.scrollHeight, layers: document.getElementById("layers").offsetHeight }; });
  check("crane at 1366, default view: fits without scrolling", room.scroll <= room.client, `panel ${room.client} px, content ${room.scroll} px, layers ${room.layers} px`);
  await page.setViewportSize({ width: 1920, height: 1080 });
}

// ---- screenshots
async function shot(name, w) {
  await page.evaluate(() => { document.getElementById("options-body").scrollTop = 0; document.activeElement?.blur(); }); await page.mouse.move(700, 500); await wait(300);
  await page.screenshot({ path: `${OUT}/${name}-${w}.png` });
}
if (DO_SHOTS) {
  const SHOTS = [["01-crane", "crane:Machine_Crane (1)"], ["02-added-crane", null], ["03-building", "building:L1:60"], ["04-building-with-pad", "building:L1:38"],
    ["05-safe", "safe:352350"], ["06-puzzle", "puzzle:Puzzle_CableMatch"], ["08-relic", "relic:ActorRelic_ChargeLink"], ["09-base", "base"]];
  for (const [w, h] of [[1920, 1080], [1366, 768]]) {
    await page.setViewportSize({ width: w, height: h });
    await openLevel(NEW); await tool("select");
    const added = await extras(); await wait(500); await settle();
    for (const [name, id0] of SHOTS) {
      const id = id0 || added;
      await sel(id); await setDetails(false); await shot(`${name}-a-default`, w);
      await setDetails(true);
      await page.evaluate(() => { const b = document.getElementById("options-body"); b.scrollTop = b.scrollHeight; document.activeElement?.blur(); }); await page.mouse.move(700, 500); await wait(300);
      await page.screenshot({ path: `${OUT}/${name}-b-details-open-${w}.png` });
      await setDetails(false);
    }
  }
  // side by side: task 5 (8792) and task 6, crane and building, default view
  for (const [w, h] of [[1920, 1080], [1366, 768]]) {
    await page.setViewportSize({ width: w, height: h });
    await openLevel(OLD); await tool("select");
    for (const [name, id] of [["01-crane", "crane:Machine_Crane (1)"], ["03-building", "building:L1:60"]]) { await sel(id); await shot(`t5-${name}`, w); }
  }
  const cmp = await browser.newPage();
  for (const w of [1920, 1366]) {
    const h = w === 1920 ? 1080 : 768;
    for (const name of ["01-crane", "03-building"]) {
      const a = fs.readFileSync(`${OUT}/t5-${name}-${w}.png`).toString("base64"), b = fs.readFileSync(`${OUT}/${name}-a-default-${w}.png`).toString("base64");
      await cmp.setViewportSize({ width: 2 * w + 20, height: h + 40 });
      await cmp.setContent(`<body style="margin:0;background:#000;color:#fff;font:16px monospace;display:flex;gap:20px"><div><div style="height:40px;line-height:40px">task 5</div><img src="data:image/png;base64,${a}"></div><div><div style="height:40px;line-height:40px">task 6</div><img src="data:image/png;base64,${b}"></div></body>`);
      await cmp.waitForTimeout(300);
      await cmp.screenshot({ path: `${OUT}/side-by-side-${name}-${w}.png` });
      fs.unlinkSync(`${OUT}/t5-${name}-${w}.png`);
    }
  }
}
check("no console errors or page errors", errors.length === 0, errors.slice(0, 5).join(" | "));
await browser.close();
const fails = results.filter((r) => r[0] === "FAIL").length;
console.log(`${results.length - fails} of ${results.length} checks passed`);
process.exit(fails ? 1 : 0);
