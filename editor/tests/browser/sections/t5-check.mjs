// suite copy: the editor addresses, the browser and the run folder come from run.mjs (SUITE_*).
// Panel frame checks (refresh task 5). Headless only.
// usage: node check.mjs OUTDIR [nocheck] [noshots]
// Needs the refreshed editor on 8791 and, for the hint comparison, the pre-change editor on 8792 (same levels).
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
// never let a build, install or restore reach the server
await page.route(/\/api\/.*(build|install|restore)/, (r) => r.request().method() === "GET" ? r.continue() : r.abort());

const results = [];
const check = (name, ok, extra = "") => { results.push([ok ? "PASS" : "FAIL", name, extra]); console.log(ok ? "PASS" : "FAIL", name, extra); };
const wait = (ms) => page.waitForTimeout(ms);
async function openLevel(base) {
  await page.goto(base + "/editor"); await page.evaluate((n) => localStorage.setItem("scrapedit.level", n), LEVEL);
  await page.goto(base + "/editor");
  await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });
  await page.evaluate(async () => { const a = await import("/static/js/app.js"); await a.whenSettled(30000); });
  await wait(1000);
}
const tool = async (id) => { await page.evaluate(async (id) => { const a = await import("/static/js/app.js"); a.setTool(id); }, id); await wait(250); };
const sel = async (id) => { await page.evaluate(async (id) => { const a = await import("/static/js/app.js"); a.select(id); }, id); await wait(250); };
const redraw = async () => { await page.evaluate(() => document.dispatchEvent(new CustomEvent("panel-refresh"))); await wait(150); };
const timedRedraw = async () => { await page.evaluate(async () => { const a = await import("/static/js/app.js"); a.app.throttledPanel(); }); await wait(400); };
const mode = async (label) => { await page.click(`#options-body .seg button:text-is("${label}")`); await wait(250); };
const selRoad = async (i) => { await page.evaluate(async (i) => { const a = await import("/static/js/app.js"); a.app.view.selRoad = i; a.app.view.selPoint = -1; document.dispatchEvent(new CustomEvent("panel-refresh")); }, i); await wait(250); };
async function measureDrag() {
  const box = await page.locator("#view").boundingBox();
  const x0 = box.x + box.width * 0.42, y0 = box.y + box.height * 0.45;
  await page.mouse.move(x0, y0); await page.mouse.down(); await page.mouse.move(x0 + 120, y0 + 60, { steps: 8 }); await page.mouse.up(); await wait(300);
}
const visibleHints = () => page.evaluate(() => [...document.querySelectorAll("#options-body .hint")].filter((h) => h.offsetParent !== null).map((h) => h.textContent));
const helpParas = () => page.evaluate(() => [...document.querySelectorAll("#options-body .helptext p")].map((p) => p.textContent));
const dsecOpen = () => page.evaluate(() => { const h = document.querySelector("#options-body .dsec-head"); return h ? h.getAttribute("aria-expanded") === "true" && !document.querySelector("#options-body .dsec-body").hidden && document.querySelector("#options-body .dsec-body").childNodes.length > 0 : null; });
const helpOpen = () => page.evaluate(() => { const b = document.querySelector("#options-title .help-btn"); return b ? b.getAttribute("aria-expanded") === "true" && !document.querySelector("#options-body .helptext").hidden : null; });

// the panels and states whose hint text is compared
const STATES = [
  // task 9: "select (nothing selected)" left out: its lists and their hints moved to the Objects tab (checked by t9/check.mjs)
  ["landscape", async () => { await tool("terrain"); }],
  ["sculpt raise", async () => { await tool("sculpt"); await mode("Raise"); }],
  ["sculpt flatten", async () => { await tool("sculpt"); await mode("Flatten"); }],
  ["sculpt erase", async () => { await tool("sculpt"); await mode("Erase"); }],
  ["road", async () => { await tool("road"); await selRoad(-1); }],
  ["road selected", async () => { await tool("road"); await selRoad(0); }],
  ["measure", async () => { await tool("measure"); }],
  ["pour", async () => { await tool("pour"); await mode("Pour"); }],
  ["pour move", async () => { await tool("pour"); await mode("Move"); }],
];

if (DO_CHECK) {
  // 1. hint text before and after
  const before = {};
  await openLevel(OLD);
  for (const [name, fn] of STATES) { await fn(); before[name] = await visibleHints(); }
  await page.evaluate(async () => { const a = await import("/static/js/app.js"); a.setTool("sculpt"); }); await mode("Raise"); await tool("pour"); await mode("Pour");
  await openLevel(NEW);
  let allSame = true; const diffs = [];
  for (const [name, fn] of STATES) {
    await fn();
    const vis = await visibleHints();
    const btn = await page.$("#options-title .help-btn");
    if (btn && !(await helpOpen())) await btn.click();
    const hp = await helpParas();
    const after = [...vis, ...hp];
    const missing = before[name].filter((t) => !after.includes(t)), added = after.filter((t) => !before[name].includes(t));
    if (missing.length || added.length) { allSame = false; diffs.push({ name, missing, added }); }
    if (btn && (await helpOpen())) await page.click("#options-title .help-btn");
  }
  check("hint text identical to before (visible hints plus ? text, per panel state)", allSame, diffs.length ? JSON.stringify(diffs) : `${STATES.length} states`);
  await mode("Pour");

  // 2. DETAILS stays open through redraws, tool switches and selection changes
  await tool("pour");
  check("pour: DETAILS closed by default", (await dsecOpen()) === false);
  await page.click("#options-body .dsec-head");
  check("pour: DETAILS opens with its four figures", (await dsecOpen()) === true && (await page.textContent("#options-body .dsec-body")).includes("Strokes logged"));
  await redraw(); check("pour: DETAILS still open after a forced redraw", (await dsecOpen()) === true);
  await timedRedraw(); check("pour: DETAILS still open after the timed refresh", (await dsecOpen()) === true);
  await tool("sculpt"); check("sculpt: its own DETAILS is closed (state per panel)", (await dsecOpen()) === false);
  await tool("pour"); check("pour: DETAILS still open after switching tool and back", (await dsecOpen()) === true);
  // task 9: Select's DETAILS (counts per kind) is in the Objects tab now
  const dsecOpenObj = () => page.evaluate(() => { const h = document.querySelector("#objects-body .dsec-head"); return h ? h.getAttribute("aria-expanded") === "true" && !document.querySelector("#objects-body .dsec-body").hidden : null; });
  await tool("select"); await sel(null); await page.click("#tab-objects"); await wait(150);
  await page.click("#objects-body .dsec-head");
  await sel("crane:Machine_Crane"); await sel(null); await page.click("#tab-objects"); await wait(150);
  check("select: DETAILS still open after selecting a crane and deselecting", (await dsecOpenObj()) === true);
  await page.click("#objects-body .dsec-head"); check("select: DETAILS closes on a second click", (await dsecOpenObj()) === false);
  await page.click("#tab-tool"); await wait(150);

  // 3. scroll position kept through a redraw (small window, where the panel scrolls)
  await page.setViewportSize({ width: 1366, height: 768 });
  await tool("pour"); await wait(200);
  const sc = await page.evaluate(() => { const b = document.getElementById("options-body"); b.scrollTop = b.scrollHeight; return b.scrollTop; });
  await redraw(); const sc2 = await page.evaluate(() => document.getElementById("options-body").scrollTop);
  check("pour at 1366: scroll position kept through a redraw", sc > 0 && Math.abs(sc - sc2) < 2, `${sc} -> ${sc2}`);
  await page.setViewportSize({ width: 1920, height: 1080 });

  // 4. ? opens and closes; Esc closes; kept per panel
  await tool("pour");
  check("pour: ? closed by default", (await helpOpen()) === false);
  await page.click("#options-title .help-btn"); check("?: opens on click", (await helpOpen()) === true);
  await redraw(); check("?: still open after a redraw", (await helpOpen()) === true);
  await tool("sculpt"); check("?: closed on another panel (per panel)", (await helpOpen()) === false);
  await tool("pour"); check("?: still open after switching tool and back", (await helpOpen()) === true);
  await page.click("#options-title .help-btn"); check("?: closes on a second click", (await helpOpen()) === false);
  await page.click("#options-title .help-btn"); await page.mouse.move(700, 500);
  const toolBefore = await page.evaluate(async () => (await import("/static/js/state.js")).S.tool);
  await page.keyboard.press("Escape"); await wait(150);
  const toolAfter = await page.evaluate(async () => (await import("/static/js/state.js")).S.tool);
  check("?: Esc closes it", (await helpOpen()) === false && toolBefore === toolAfter);

  // 5. keyboard only
  await tool("pour"); await redraw();
  await page.focus("#options-title .help-btn");
  let reached = false;
  for (let i = 0; i < 40; i++) { await page.keyboard.press("Tab"); if (await page.evaluate(() => document.activeElement?.classList.contains("dsec-head"))) { reached = true; break; } }
  const was = await dsecOpen();
  await page.keyboard.press("Enter"); await wait(100); const e1 = await dsecOpen();
  await page.keyboard.press("Enter"); await wait(100); const e2 = await dsecOpen();
  await page.keyboard.press(" "); await wait(100); const s1 = await dsecOpen();
  const toolStill = await page.evaluate(async () => (await import("/static/js/state.js")).S.tool);
  check("keyboard: Tab reaches the DETAILS heading; Enter toggles twice; Space toggles", reached && e1 === !was && e2 === was && s1 === !was && toolStill === "pour", `start ${was} enter ${e1} enter ${e2} space ${s1}`);
  const ring = await page.evaluate(() => { const s = getComputedStyle(document.activeElement); return s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0 ? `${s.outlineWidth} ${s.outlineStyle} ${s.outlineColor}` : ""; });
  check("keyboard: visible focus ring on the heading", !!ring, ring);
  await timedRedraw(); await redraw();
  check("keyboard: the heading keeps the focus through redraws", await page.evaluate(() => document.activeElement?.classList.contains("dsec-head")));
  const aria = await page.evaluate(() => { const h = document.activeElement; return h.tagName + " aria-expanded=" + h.getAttribute("aria-expanded") + " controls=" + h.getAttribute("aria-controls") + " " + !!document.getElementById(h.getAttribute("aria-controls")); });
  check("keyboard: heading is a button with aria-expanded and aria-controls", /^BUTTON aria-expanded=(true|false) controls=dsec-\S+ true$/.test(aria), aria);
  await page.focus("#options-title .help-btn"); await page.keyboard.press("Enter"); await wait(100); const h1 = await helpOpen();
  await page.keyboard.press("Escape"); await wait(100); const h2 = await helpOpen();
  check("keyboard: Enter on ? opens the help, Esc closes it", h1 === true && h2 === false);
  if (s1) { await page.click("#options-body .dsec-head"); }

  // 6. a text field keeps focus and value while typing through timed redraws
  await tool("road"); await selRoad(0);
  const name0 = await page.inputValue('#options-body input[type="text"]');
  await page.click('#options-body input[type="text"]'); await page.keyboard.press("End");
  for (const ch of "-abc") { await page.keyboard.type(ch); await timedRedraw(); await page.evaluate(async () => { const s = await import("/static/js/state.js"); s.emit("analysis"); }).catch(() => {}); await wait(200); }
  const st = await page.evaluate(() => ({ tag: document.activeElement.tagName, type: document.activeElement.type, v: document.activeElement.value }));
  check("road name field keeps focus and value while typing through timed redraws", st.tag === "INPUT" && st.v === name0 + "-abc", JSON.stringify(st));
  await page.keyboard.press("Control+a"); await page.keyboard.type(name0); await page.evaluate(() => document.activeElement.blur()); await wait(200);
}

// 7. screenshots
const PANELS = [
  ["01-sculpt", async () => { await tool("sculpt"); await mode("Raise"); }],
  ["02-landscape", async () => { await tool("terrain"); }],
  ["03-road", async () => { await tool("road"); await selRoad(0); }],
  ["04-measure", async () => { await tool("measure"); await measureDrag(); }],
  ["05-scrap-pourer", async () => { await tool("pour"); await mode("Pour"); }],
  ["06-select-nothing-selected", async () => { await tool("select"); await sel(null); }],
];
async function setOpen(selector, want, isOpen) { if ((await isOpen()) !== null && (await isOpen()) !== want) { await page.click(selector); await wait(150); } }
if (DO_SHOTS) {
  for (const [w, h] of [[1920, 1080], [1366, 768]]) {
    await page.setViewportSize({ width: w, height: h });
    await openLevel(NEW);
    for (const [name, fn] of PANELS) {
      await fn();
      await setOpen("#options-title .help-btn", false, helpOpen); await setOpen("#options-body .dsec-head", false, dsecOpen);
      await page.evaluate(() => { document.getElementById("options-body").scrollTop = 0; document.activeElement?.blur(); }); await page.mouse.move(700, 500); await wait(300);
      await page.screenshot({ path: `${OUT}/${name}-a-default-${w}.png` });
      if ((await dsecOpen()) !== null) {
        await page.click("#options-body .dsec-head"); await page.mouse.move(700, 500);
        await page.evaluate(() => { const b = document.getElementById("options-body"); b.scrollTop = b.scrollHeight; document.activeElement?.blur(); }); await wait(300);
        await page.screenshot({ path: `${OUT}/${name}-b-details-open-${w}.png` });
        await page.click("#options-body .dsec-head");
      }
      if ((await helpOpen()) !== null) {
        await page.click("#options-title .help-btn"); await page.mouse.move(700, 500);
        await page.evaluate(() => { document.getElementById("options-body").scrollTop = 0; document.activeElement?.blur(); }); await wait(300);
        await page.screenshot({ path: `${OUT}/${name}-c-help-open-${w}.png` });
        await page.click("#options-title .help-btn");
      }
    }
  }
  // side by side: task 1 and task 5, scrap pourer
  const cmp = await browser.newPage();
  const T1 = process.env.SUITE_T1 || "";          // task 1's screenshots, for a side-by-side picture (shots only)
  for (const w of T1 && fs.existsSync(T1) ? [1920, 1366] : []) {
    const h = w === 1920 ? 1080 : 768;
    const a = fs.readFileSync(`${T1}/03-scrap-pourer-${w}.png`).toString("base64"), b = fs.readFileSync(`${OUT}/05-scrap-pourer-a-default-${w}.png`).toString("base64");
    await cmp.setViewportSize({ width: 2 * w + 20, height: h + 40 });
    await cmp.setContent(`<body style="margin:0;background:#000;color:#fff;font:16px monospace;display:flex;gap:20px"><div><div style="height:40px;line-height:40px">task 1</div><img src="data:image/png;base64,${a}"></div><div><div style="height:40px;line-height:40px">task 5</div><img src="data:image/png;base64,${b}"></div></body>`);
    await cmp.waitForTimeout(300);
    await cmp.screenshot({ path: `${OUT}/side-by-side-05-scrap-pourer-${w}.png` });
  }
}
check("no console errors or page errors", errors.length === 0, errors.slice(0, 5).join(" | "));
await browser.close();
const fails = results.filter((r) => r[0] === "FAIL").length;
console.log(`${results.length - fails} of ${results.length} checks passed`);
process.exit(fails ? 1 : 0);
