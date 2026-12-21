// suite copy: the editor addresses, the browser and the run folder come from run.mjs (SUITE_*).
// Layers drawer checks (refresh task 8). Headless only, one browser.
// usage: node check.mjs OUTDIR [nocheck] [noshots]
// Needs the refreshed editor on 8791 and the pre-change editor (046c946) on 8792, each on its own COPY of the example
// levels (seven-cranes). Never builds, installs or saves: POSTs to build, install and restore are aborted and writes
// to levels are answered without reaching the server.
import { require, chromium, CHROMIUM } from "../pw.mjs";
const fs = require("fs");
const OUT = process.argv[2]; fs.mkdirSync(OUT, { recursive: true });
const DO_CHECK = !process.argv.includes("nocheck"), DO_SHOTS = !process.argv.includes("noshots");
const NEW = process.env.SUITE_NEW, OLD = process.env.SUITE_OLD, LEVEL = "seven-cranes", CRANE = "crane:Machine_Crane (1)";
const browser = await chromium.connect(require("fs").readFileSync(process.env.SUITE_WS, "utf8").trim());
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
let errors = [];
page.on("pageerror", (e) => errors.push("pageerror " + e.message));
page.on("console", (m) => { if (m.type() === "error" && !/\/grid\/physics(\?|$)/.test(m.location()?.url || "")) errors.push("console " + m.text() + " " + (m.location()?.url || "")); });
await page.route(/\/api\/.*(build|install|restore)/, (r) => r.request().method() === "GET" ? r.continue() : r.abort());
await page.route(/\/api\/levels?\/.*/, (r) => r.request().method() === "GET" ? r.continue() : r.fulfill({ status: 200, contentType: "application/json", body: '{"ok":true}' }));

const results = [];
const check = (name, ok, extra = "") => { results.push([ok ? "PASS" : "FAIL", name, extra]); console.log(ok ? "PASS" : "FAIL", name, extra); };
const wait = (ms) => page.waitForTimeout(ms);
const settle = () => page.evaluate(async () => { const a = await import("/static/js/app.js"); await a.whenSettled(30000); });
async function openLevel(base, fresh = true) {
  if (fresh) { await page.goto(base + "/editor"); await page.evaluate((n) => { localStorage.setItem("scrapedit.level", n); sessionStorage.clear(); }, LEVEL); }
  await page.goto(base + "/editor");
  await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });
  await settle(); await wait(1200);
}
const tool = async (id) => { await page.evaluate(async (id) => { const a = await import("/static/js/app.js"); a.setTool(id); }, id); await wait(250); };
const sel = async (id) => { await page.evaluate(async (id) => { const a = await import("/static/js/app.js"); a.select(id); }, id); await wait(300); };
const selection = () => page.evaluate(async () => (await import("/static/js/state.js")).S.selection);
const redraw = async () => { await page.evaluate(() => document.dispatchEvent(new CustomEvent("panel-refresh"))); await wait(150); };
const isOpen = () => page.evaluate(() => !document.getElementById("layers").hidden && document.getElementById("layers").offsetHeight > 0 && document.getElementById("layers-btn").getAttribute("aria-expanded") === "true");
const offMap = () => page.mouse.move(5, 300);   // over the tool palette, so no hover on the map
// a hash of the map canvas's pixels, after it has had time to redraw
const canvasHash = async () => {
  await wait(450);
  return page.evaluate(() => {
    const c = document.getElementById("view"), d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    let h = 0x811c9dc5; for (let i = 0; i < d.length; i += 4) h = Math.imul(h ^ (d[i] | (d[i + 1] << 8) | (d[i + 2] << 16)), 16777619);
    return h >>> 0;
  });
};
const layerOn = (id) => page.evaluate(async (id) => (await import("/static/js/app.js")).app.view.layers[id].on, id);
const view = () => page.evaluate(async () => { const s = await import("/static/js/state.js"); return { cx: s.S.view.cx, cz: s.S.view.cz, scale: s.S.view.scale }; });
const screenOf = (x, z) => page.evaluate(async ([x, z]) => { const a = await import("/static/js/app.js"); const r = document.getElementById("view").getBoundingClientRect(); const [sx, sy] = a.app.view.toScreen(x, z); return [r.left + sx, r.top + sy]; }, [x, z]);
const placeOf = (id) => page.evaluate(async (id) => { const s = await import("/static/js/state.js"); const p = s.place(id); return { x: p.x, z: p.z }; }, id);
const shot = async (name, w) => { await page.evaluate(() => { if (document.activeElement?.id === "layers-btn") document.activeElement.blur(); }); await page.screenshot({ path: `${OUT}/${name}-${w}.png` }); };
const sizes = [[1920, 1080], [1366, 768]];
const KNOWN = (e) => /status of 404/.test(e);   // known: a level with nothing painted answers 404 for its physics grid

// For each layer: does switching it (or moving its slider) change the canvas? Measured the same way on both editors,
// so a layer that draws nothing on this level (both say no change) is not counted as broken.
async function layerEffects(base) {
  await openLevel(base); await tool("measure"); await offMap();
  if (base === NEW) { await page.click("#layers-btn"); await wait(200); }
  const ids = await page.evaluate(() => [...document.querySelectorAll("#layers-body .layer input[type=checkbox]")].map((c) => c.id.slice(3)));
  const labels = await page.evaluate(() => [...document.querySelectorAll("#layers-body .layer label")].map((l) => l.textContent.trim()));
  const out = {};
  for (const id of ids) {
    await offMap();
    const h0 = await canvasHash(), h0b = await canvasHash();
    await page.click(`#ly-${id}`); await offMap();
    const h1 = await canvasHash();
    const toggled = h1 !== h0 && h0 === h0b;
    // the slider, with the layer on: hover the row (the new drawer shows the slider on hover) and press a key on it
    if (!(await layerOn(id))) { await page.click(`#ly-${id}`); await offMap(); }
    const s0 = await canvasHash();
    const before = await page.evaluate((id) => document.querySelector(`#ly-${id}`).closest(".layer").querySelector("input[type=range]").value, id);
    await page.evaluate((id) => { const r = document.querySelector(`#ly-${id}`).closest(".layer").querySelector("input[type=range]"); r.value = Math.max(0, +r.value - 0.3); r.dispatchEvent(new Event("input", { bubbles: true })); }, id);
    await offMap();
    const s1 = await canvasHash();
    await page.evaluate(([id, v]) => { const r = document.querySelector(`#ly-${id}`).closest(".layer").querySelector("input[type=range]"); r.value = v; r.dispatchEvent(new Event("input", { bubbles: true })); }, [id, before]);
    // back to the starting state
    const startOn = await page.evaluate(async (id) => (await import("/static/js/render.js")).LAYERS.find((l) => l.id === id).on, id);
    if ((await layerOn(id)) !== startOn) await page.click(`#ly-${id}`);
    out[id] = { toggled, slider: s1 !== s0 };
  }
  return { ids, labels, out };
}

if (DO_CHECK) {
  // ---- every layer, toggle and slider, against the pre-change panel
  const oldE = await layerEffects(OLD);
  errors = [];
  const newE = await layerEffects(NEW);
  check("every layer of the pre-change panel is in the drawer (same ids and names)", oldE.ids.length === newE.ids.length && oldE.ids.every((id, i) => newE.ids.includes(id) && newE.labels.includes(oldE.labels[i])),
    `${oldE.ids.length} before, ${newE.ids.length} now; physarea ${newE.ids.includes("physarea")}`);
  const badT = newE.ids.filter((id) => newE.out[id].toggled !== oldE.out[id].toggled), noT = newE.ids.filter((id) => !newE.out[id].toggled);
  check("switching each layer changes the canvas as before", badT.length === 0, `differ: [${badT}]; no change on this level, before and now: [${noT}]`);
  const badS = newE.ids.filter((id) => newE.out[id].slider !== oldE.out[id].slider), noS = newE.ids.filter((id) => !newE.out[id].slider);
  check("each opacity slider changes the canvas as before", badS.length === 0, `differ: [${badS}]; no change, before and now: [${noS}]`);
  const groups = await page.evaluate(() => [...document.querySelectorAll("#layers-body > *")].map((e) => e.classList.contains("lgrp") ? "#" + e.textContent : e.dataset.layer).filter(Boolean).join(" "));
  check("three headings, Physics area under Checks", /^#Ground .* #Checks .*physarea.* #On the map /.test(groups) && (groups.match(/#/g) || []).length === 3, groups);

  // ---- open and close
  await openLevel(NEW); await tool("select"); await offMap();
  check("closed by default", !(await isOpen()));
  await page.click("#layers-btn"); await wait(150); const b1 = await isOpen();
  await page.click("#layers-btn"); await wait(150); const b2 = await isOpen();
  check("the LAYERS button opens and closes it", b1 && !b2);
  await page.keyboard.press("l"); await wait(150); const k1 = await isOpen();
  await page.keyboard.press("L"); await wait(150); const k2 = await isOpen();
  check("key L opens and closes it", k1 && !k2);
  await page.keyboard.press("l"); await wait(100); await page.keyboard.press("Escape"); await wait(150);
  check("Esc closes it (nothing selected)", !(await isOpen()));
  await page.evaluate(() => document.activeElement.blur());
  await page.keyboard.press("l"); await sel(CRANE); await page.keyboard.press("Escape"); await wait(150);
  const escSel = { sel: await selection(), open: await isOpen() };
  await page.keyboard.press("Escape"); await wait(150);
  check("with an object selected, Esc deselects first and a second Esc closes it", escSel.sel === null && escSel.open && !(await isOpen()), JSON.stringify(escSel));
  await page.keyboard.press("l"); await wait(100); await page.focus("#ly-slope"); await page.keyboard.press("Escape"); await wait(150);
  check("Esc in the drawer closes it and gives the focus to the button", !(await isOpen()) && await page.evaluate(() => document.activeElement.id === "layers-btn"));
  // L typed into a text field does not toggle it
  await page.keyboard.press("l"); await wait(100);
  await tool("settings"); await wait(300);
  const typed = await page.evaluate(() => { const t = document.querySelector("#options-body textarea, #options-body input[type=text]"); if (!t) return null; t.focus(); return true; });
  if (typed) { await page.keyboard.press("l"); await wait(100); }
  check("L typed into a text field does not close it", typed === null || (await isOpen()), `field found: ${typed}`);
  await page.evaluate(() => document.activeElement.blur()); await tool("select");

  // ---- open state kept
  const st0 = await isOpen();
  await redraw(); const st1 = await isOpen();
  await tool("pour"); await tool("measure"); await tool("select"); const st2 = await isOpen();
  await openLevel(NEW, false); const st3 = await isOpen();
  await page.click("#layers-btn"); await wait(100); await openLevel(NEW, false); const st4 = await isOpen();
  check("open state kept through a panel redraw, tool switches and a level reload; closed stays closed", st0 && st1 && st2 && st3 && !st4, JSON.stringify([st0, st1, st2, st3, st4]));
  await page.click("#layers-btn"); await wait(150);

  // ---- the map while it is open
  const dr = await page.evaluate(() => { const r = document.getElementById("layers").getBoundingClientRect(); return { left: r.left, top: r.top, bottom: r.bottom }; });
  const vr = await page.evaluate(() => { const r = document.getElementById("view").getBoundingClientRect(); return { left: r.left, top: r.top, right: r.right, bottom: r.bottom }; });
  const cp = await placeOf(CRANE);
  let [sx, sy] = await screenOf(cp.x, cp.z);
  const inDrawer = (x, y) => x >= dr.left && y >= dr.top && y <= dr.bottom;
  if (inDrawer(sx, sy)) { // centre the crane on the left half of the map
    await page.evaluate(async ([x, z]) => { const s = await import("/static/js/state.js"), a = await import("/static/js/app.js"); s.S.view.cx = x + 150 / s.S.view.scale; s.S.view.cz = z; a.app.view.request(); }, [cp.x, cp.z]);
    await wait(400); [sx, sy] = await screenOf(cp.x, cp.z);
  }
  await page.mouse.click(sx, sy); await wait(300);
  check("open: a click on the map outside it selects an object", (await selection()) === CRANE && (await isOpen()), `${await selection()}`);
  await page.mouse.move(sx, sy); await page.mouse.down(); await page.mouse.move(sx + 30, sy + 10, { steps: 5 }); await page.mouse.up(); await wait(300);
  const cp2 = await placeOf(CRANE);
  check("open: a drag on the map moves the object", Math.hypot(cp2.x - cp.x, cp2.z - cp.z) > 5 && (await isOpen()), `${(cp2.x - cp.x).toFixed(1)}, ${(cp2.z - cp.z).toFixed(1)}`);
  await page.click('[data-cmd="undo"]'); await wait(300); await page.keyboard.press("Escape"); await wait(100);
  const v0 = await view();
  await page.mouse.move(vr.left + 200, vr.top + 300); await page.mouse.wheel(0, -300); await wait(300);
  const v1 = await view();
  check("open: wheel over the map zooms", v1.scale > v0.scale * 1.2 && (await isOpen()), `${v0.scale.toFixed(2)} -> ${v1.scale.toFixed(2)}`);
  await page.mouse.move(vr.left + 200, vr.top + 300); await page.mouse.down({ button: "right" }); await page.mouse.move(vr.left + 300, vr.top + 360, { steps: 5 }); await page.mouse.up({ button: "right" }); await wait(200);
  const v2 = await view();
  check("open: right-drag on the map pans", Math.abs(v2.cx - v1.cx) > 10 && (await isOpen()), `cx ${v1.cx.toFixed(0)} -> ${v2.cx.toFixed(0)}`);
  // wheel over the drawer scrolls the drawer and does not zoom the map
  await page.setViewportSize({ width: 1366, height: 600 }); await wait(300);
  const dbox = await page.evaluate(() => { const r = document.getElementById("layers").getBoundingClientRect(); return [r.left + 100, r.top + 100]; });
  const z0 = (await view()).scale; await page.mouse.move(dbox[0], dbox[1]); await page.mouse.wheel(0, 200); await wait(300);
  const dscroll = await page.evaluate(() => document.getElementById("layers").scrollTop);
  check("wheel over the drawer scrolls it (map not zoomed); at 600 px high it scrolls inside itself", (await view()).scale === z0 && dscroll > 0, `scrollTop ${dscroll}`);
  await page.setViewportSize({ width: 1920, height: 1080 }); await wait(300);
  await openLevel(NEW, false);

  // ---- keyboard only
  await page.evaluate(() => document.activeElement.blur()); if (await isOpen()) await page.click("#layers-btn");
  await page.evaluate(() => { document.activeElement.blur(); document.body.focus(); });
  let tabs = 0; for (; tabs < 80; tabs++) { await page.keyboard.press("Tab"); if (await page.evaluate(() => document.activeElement.id === "layers-btn")) break; }
  const reached = await page.evaluate(() => document.activeElement.id === "layers-btn");
  await page.keyboard.press("Enter"); await wait(150); const kOpen = await isOpen();
  await page.keyboard.press("Tab"); const f1 = await page.evaluate(() => document.activeElement.id);
  await page.keyboard.press("Tab"); const f2 = await page.evaluate(() => document.activeElement.id);
  const sliderShown = await page.evaluate(() => getComputedStyle(document.activeElement).opacity);
  await page.keyboard.press("Tab"); const f3 = await page.evaluate(() => document.activeElement.id);
  const on0 = await layerOn("tint"); await page.keyboard.press("Space"); await wait(200); const on1 = await layerOn("tint");
  await page.keyboard.press("Space"); await wait(100);
  await page.keyboard.press("Tab"); const op0 = await page.evaluate(async () => (await import("/static/js/app.js")).app.view.layers.tint.opacity);
  await page.keyboard.press("ArrowLeft"); await page.keyboard.press("ArrowLeft"); await wait(100);
  const op1 = await page.evaluate(async () => (await import("/static/js/app.js")).app.view.layers.tint.opacity);
  check("keyboard only: Tab reaches LAYERS, Enter opens, Tab moves through rows, Space toggles, arrows move a slider (shown while focused)",
    reached && kOpen && f1 === "ly-hillshade" && f2 === "lyo-hillshade" && sliderShown === "1" && f3 === "ly-tint" && on0 !== on1 && op1 < op0,
    `${tabs + 1} tabs; ${f1}, ${f2} (opacity ${sliderShown}), ${f3}; tint ${on0}->${on1}; opacity ${op0}->${op1}`);
  await page.keyboard.press("ArrowRight"); await page.keyboard.press("ArrowRight");
  await page.keyboard.press("l"); await wait(100);
  check("keyboard: L in the drawer closes it and the focus goes to the button", !(await isOpen()) && await page.evaluate(() => document.activeElement.id === "layers-btn"));
  // the slider is hidden at rest and shows on hover
  await page.keyboard.press("Enter"); await page.evaluate(() => document.activeElement.blur()); await offMap();
  const rest = await page.evaluate(() => getComputedStyle(document.getElementById("lyo-scrap")).opacity);
  await page.hover('.layer[data-layer="scrap"] label'); await wait(100);
  const hov = await page.evaluate(() => getComputedStyle(document.getElementById("lyo-scrap")).opacity);
  const offRow = await page.evaluate(() => { const r = document.querySelector('.layer[data-layer="slope"]'); return r.classList.contains("off") && getComputedStyle(r.querySelector("label")).color; });
  check("a row's slider is hidden at rest and shown on hover; an off layer's name is dimmed", rest === "0" && hov === "1" && !!offRow, `rest ${rest}, hover ${hov}, off colour ${offRow}`);
  await offMap();

  // ---- Validation's replacement button
  await page.click("#layers-btn"); await wait(100);
  await tool("validate"); await wait(300);
  const vbtn = await page.evaluate(() => [...document.querySelectorAll("#options-body button")].map((b) => b.textContent));
  const gone = !vbtn.some((t) => /^(Slope heatmap|Reachability|Scrap)$/.test(t));
  await page.click('#options-body button:has-text("Layers: slope")'); await wait(200);
  check("Validation: the three layer buttons are gone; its Layers button opens the drawer with the focus on Slope", gone && (await isOpen()) && await page.evaluate(() => document.activeElement.id === "ly-slope"), JSON.stringify(vbtn.slice(0, 4)));

  // ---- nothing on the map is covered
  await page.evaluate(async () => { const u = await import("/static/js/ui.js"); u.toast("A test toast that says something of about this length", false, 8000); });
  for (const banner of [false, true]) {
  await page.evaluate((on) => { const b = document.getElementById("game-banner"); b.hidden = !on; b.textContent = "Test banner: a long line of text that fills the banner across most of the map's width, as the game update banner does when it shows."; }, banner);
  for (const [w, h] of sizes) {
    await page.setViewportSize({ width: w, height: h }); await wait(400);
    const cov = await page.evaluate(() => {
      const R = (id) => document.getElementById(id).getBoundingClientRect(), d = R("layers"), b = R("layers-btn");
      const hit = (r) => [d, b].some((q) => !(q.right <= r.left || q.left >= r.right || q.bottom <= r.top || q.top >= r.bottom));
      const vp = R("viewport");
      return { hud: hit(R("hud")), banner: hit(R("game-banner")), toast: hit(R("toast")) && getComputedStyle(document.getElementById("toast")).zIndex <= getComputedStyle(document.getElementById("layers")).zIndex,
        cursor: hit(R("st-cursor")), inside: d.bottom <= vp.bottom && d.top >= vp.top, fits: document.getElementById("layers").scrollHeight <= document.getElementById("layers").clientHeight };
    });
    const scrolls = await page.evaluate(() => getComputedStyle(document.getElementById("layers")).overflowY === "auto");
    check(`${w}${banner ? ", game banner showing" : ""}: the drawer covers neither the scale, the game banner, the toast nor the cursor read-out; inside the map; ${banner ? "scrolls inside itself" : "all rows without scrolling"}`,
      !cov.hud && !cov.banner && !cov.toast && !cov.cursor && cov.inside && (banner ? scrolls : cov.fits), JSON.stringify(cov));
    if (DO_SHOTS) await shot(banner ? "09-banner-and-toast" : "09-toast", w);
  }
  }
  await page.evaluate(() => { document.getElementById("game-banner").hidden = true; });
  await page.setViewportSize({ width: 1920, height: 1080 });

  // ---- the crane's panel at 1366
  await openLevel(NEW); await page.setViewportSize({ width: 1366, height: 768 }); await tool("select"); await sel(CRANE); await wait(300);
  const room = () => page.evaluate(() => { const b = document.getElementById("options-body"); const last = [...b.children].pop(); return { client: b.clientHeight, scroll: b.scrollHeight, left: b.getBoundingClientRect().bottom - last.getBoundingClientRect().bottom }; });
  const r1 = await room();
  check("crane at 1366, default view: fits without scrolling", r1.scroll <= r1.client, `panel ${r1.client} px, content ${r1.scroll} px, ${Math.round(r1.left)} px left under it`);
  if (DO_SHOTS) { await offMap(); await page.screenshot({ path: `${OUT}/06-crane-default-1366.png` }); }
  const spot = await page.evaluate(async (id) => {      // as task 6: a pad more than 9 m higher than the crane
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
    for (let n = 0; n < cands.length; n += Math.max(1, Math.floor(cands.length / 3000))) {
      const [x, z, px, pz] = cands[n];
      o.setPosition(id, x, z); o.setPad(id, px, pz);
      const r = c.craneReport(id);
      if (!(r.dy > 9)) continue;
      const others = (r.count ? 1 : 0) + (r.padBuilding ? 1 : 0) + (r.padSlope > c.PAD_MAX_SLOPE ? 1 : 0) + (r.padReach === false ? 1 : 0) + (r.dist > 44 || r.dist < c.REACH_MIN ? 1 : 0);
      if (!best || others < best.others) best = { x, z, px, pz, dy: r.dy, others };
      if (best.others === 0) break;
    }
    o.setPosition(id, p0.x, p0.z); o.setPad(id, pad0.x, pad0.z);
    if (best) { const b = o.snapshot(id); o.setPosition(id, best.x, best.z); o.setPad(id, best.px, best.pz); o.commitPlacement(id, b, "test: crane below a hill"); }
    return best;
  }, CRANE);
  await settle(); await redraw(); await wait(300);
  const r2 = await room();
  const failing = await page.evaluate(() => document.querySelector("#options-body .dsec-status")?.textContent);
  check("crane at 1366 with a failing pad check: fits without scrolling", !!spot && /fail/.test(failing || "") && r2.scroll <= r2.client, `other checks at that spot: ${spot && spot.others}; ${failing}; panel ${r2.client} px, content ${r2.scroll} px, ${Math.round(r2.left)} px left`);
  if (DO_SHOTS) { await offMap(); await page.screenshot({ path: `${OUT}/07-crane-pad-check-fails-1366.png` }); }
  await page.setViewportSize({ width: 1920, height: 1080 }); await wait(300);
  if (DO_SHOTS) { await offMap(); await page.screenshot({ path: `${OUT}/07-crane-pad-check-fails-1920.png` }); }

  check("no new console or page errors (the known 404 for a level's empty physics grid aside)", errors.filter((e) => !KNOWN(e)).length === 0, errors.filter((e) => !KNOWN(e)).slice(0, 4).join(" | "));
}

if (DO_SHOTS) {
  for (const [w, h] of sizes) {
    await page.setViewportSize({ width: w, height: h });
    await openLevel(NEW); await tool("select"); await offMap();
    await shot("01-drawer-closed", w);
    await page.click("#layers-btn"); await offMap(); await wait(300); await shot("02-drawer-open", w);
    await page.hover('.layer[data-layer="scrap"] label'); await wait(200); await shot("03-row-hovered-slider", w);
    await page.click("#ly-labels"); await page.hover('.layer[data-layer="crane"] label'); await wait(500); await shot("04-layer-off-labels", w);
    await page.click("#ly-labels"); await offMap();
    await sel(CRANE); await page.click("#layers-btn"); await offMap(); await wait(300); await shot("05-crane-selected-drawer-closed", w);
    await page.keyboard.press("Escape");
    await tool("validate"); await wait(400); await shot("08-validation", w);
    await tool("select"); await offMap(); await shot("10-after-whole-screen", w);
    await openLevel(OLD); await tool("select"); await offMap(); await shot("10-before-whole-screen", w);
  }
  const cmp = await browser.newPage();
  for (const [w, h] of sizes) {
    const a = fs.readFileSync(`${OUT}/10-before-whole-screen-${w}.png`).toString("base64"), b = fs.readFileSync(`${OUT}/10-after-whole-screen-${w}.png`).toString("base64");
    await cmp.setViewportSize({ width: 2 * w + 20, height: h + 40 });
    await cmp.setContent(`<body style="margin:0;background:#000;color:#fff;font:16px monospace;display:flex;gap:20px"><div><div style="height:40px;line-height:40px">before (046c946)</div><img src="data:image/png;base64,${a}"></div><div><div style="height:40px;line-height:40px">after (task 8, drawer closed)</div><img src="data:image/png;base64,${b}"></div></body>`);
    await cmp.waitForTimeout(300);
    await cmp.screenshot({ path: `${OUT}/side-by-side-${w}.png` });
    fs.unlinkSync(`${OUT}/10-before-whole-screen-${w}.png`); fs.unlinkSync(`${OUT}/10-after-whole-screen-${w}.png`);
  }
}
await browser.close();
const fails = results.filter((r) => r[0] === "FAIL").length;
if (DO_CHECK) console.log(`${results.length - fails} of ${results.length} checks passed`);
process.exit(fails ? 1 : 0);
