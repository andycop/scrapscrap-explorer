// Shared helpers of the task 10-12 checks: connect to the one headless browser (browser.mjs), open a level on the
// refreshed editor (port 8792, its own copy of the levels), run code in the page. Saves and builds never reach the
// server unless a script lets them (allowSave).
import { require, chromium, CHROMIUM } from "./pw.mjs";
export const fs = require("fs");
export const BASE = process.env.SUITE_NEW || "http://127.0.0.1:8792";
export const WS = process.env.SUITE_WS || "ws.txt";

export async function start(out, { width = 1920, height = 1080, allowSave = false, allowBuild = false } = {}) {
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.connect(fs.readFileSync(WS, "utf8").trim());
  const ctx = await browser.newContext({ viewport: { width, height } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push("pageerror " + e.message));
  page.on("console", (m) => { if (m.type() === "error" && !/404/.test(m.text())) errors.push("console " + m.text()); });
  await page.route(/\/api\/.*(build|install|restore)/, (r) => r.request().method() === "GET" || (allowBuild && /\/build$/.test(r.request().url())) ? r.continue() : r.abort());
  if (!allowSave) await page.route(/\/api\/levels?\/.*/, (r) => r.request().method() === "GET" ? r.continue() : r.fulfill({ status: 200, contentType: "application/json", body: '{"ok":true}' }));
  const results = [];
  const h = {
    browser, ctx, page, errors, results,
    check(name, ok, extra = "") { results.push([ok ? "PASS" : "FAIL", name, extra]); console.log(ok ? "PASS" : "FAIL", name, extra); },
    wait: (ms) => page.waitForTimeout(ms),
    settle: () => page.evaluate(async () => { const a = await import("/static/js/app.js"); await a.whenSettled(30000); }),
    async open(level) {
      // the level to open is set from a plain file of the editor's address (its storage), so the editor's page loads
      // once: loaded twice, its first load's requests are cut off by the second ("Failed to fetch")
      await page.goto(BASE + "/static/css/editor.css");
      await page.evaluate((n) => { localStorage.setItem("scrapedit.level", n); sessionStorage.clear(); }, level);
      await page.goto(BASE + "/editor");
      await page.waitForFunction(async () => { const s = await import("/static/js/state.js"); return !!s.S.level; }, null, { timeout: 60000 });
      await h.settle(); await h.wait(900);
    },
    // run an async function body in the page with S, s (state), a (app), o (objects), c (cranes), arg
    E: (body, arg) => page.evaluate(async ([body, arg]) => {
      const s = await import("/static/js/state.js"), a = await import("/static/js/app.js"), o = await import("/static/js/objects.js"), c = await import("/static/js/cranes.js");
      return new Function("S", "s", "a", "o", "c", "arg", `return (async () => { ${body} })()`)(s.S, s, a, o, c, arg);
    }, [body, arg]),
    redraw: async () => { await page.evaluate(() => document.dispatchEvent(new CustomEvent("panel-refresh"))); await page.waitForTimeout(150); },
    offMap: async () => { await page.mouse.move(5, 300); await page.evaluate(() => document.activeElement?.blur()); },
    shot: (name) => page.screenshot({ path: `${out}/${name}.png` }),
    async size(w, hh) { await page.setViewportSize({ width: w, height: hh }); await page.waitForTimeout(400); },
    async finish(file) {
      h.check("no console or page errors", errors.length === 0, errors.slice(0, 4).join(" || "));
      const n = results.filter((r) => r[0] === "PASS").length;
      const txt = results.map((r) => r.join(" ")).join("\n") + `\n${n} of ${results.length} checks passed\n`;
      if (file) fs.writeFileSync(file, txt);
      console.log(`${n} of ${results.length} checks passed`);
      await ctx.close(); await browser.close();
    },
  };
  return h;
}

// Crane (1) on ground with its pad more than 9 m higher (as tasks 6, 8, 47): returns the spot or null.
export const RAISE_PAD = `
  const id = arg, { x0, z0 } = S.base, H = S.H, N = 600, base = s.baseAt();
  const p0 = { ...s.place(id) }, pad0 = { ...c.padOf(id) }, cands = [];
  for (let j = 40; j < N - 40; j += 5) for (let i = 40; i < N - 40; i += 5) {
    const x = x0 + i + 0.5, z = z0 + j + 0.5;
    if (Math.hypot(x - base.x, z - base.z) < base.radius + 10) continue;
    for (let q = 0; q < 360; q += 30) for (const r of [20, 26, 32]) {
      const ii = Math.floor(i + r * Math.cos(q * Math.PI / 180)), jj = Math.floor(j + r * Math.sin(q * Math.PI / 180));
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
  return best;`;

// The open window's Tab ring (ui.js tabStops, modal): every stop of it can take the focus and is in sight (not hidden,
// disabled, inert, tabindex -1 or without size), and Tab and Shift+Tab, each pressed once more than the ring has stops
// from the window itself, stop at every control of the window in the page's order (backwards for Shift+Tab; of a
// group of radio buttons one stop, the chosen one) and come round again. No step is the browser's own: the window
// refuses the browser's step for every Tab (preventDefault, read after the key has gone through the page) and moves
// the focus itself, so the ring is the same in a browser whose own Tab passes over buttons and links. That is also
// tried with keys made up in the page, which no browser acts on at all. Each stop reached is marked for the style
// sheet (.tab-here), a button, link or summary among them shows an outline, and no stop changes its size.
// Leaves the focus in the window. Returns what it found.
export async function ringCheck(page, check, label) {
  await page.evaluate(() => {
    if (window.__tabKeys) return;
    window.__tabKeys = [];
    window.addEventListener("keydown", (e) => { if (e.key === "Tab") setTimeout(() => window.__tabKeys.push(e.defaultPrevented), 0); }, true);
  });
  const look = () => page.evaluate(async () => {
    const ui = await import("/static/js/ui.js");
    const box = document.querySelector("#modal .modal-box"), items = ui.tabStops(box), a = document.activeElement;
    const name = (x) => `${x.tagName.toLowerCase()}${x.id ? "#" + x.id : ""}[${(x.textContent || x.value || x.type || "").trim().replace(/\s+/g, " ").slice(0, 24)}]`;
    const bad = items.filter((x) => { const r = x.getBoundingClientRect();
      return getComputedStyle(x).visibility !== "visible" || x.disabled || x.closest("[inert]") || x.tabIndex < 0 || !(r.width > 0 && r.height > 0); });
    const radio = (x) => x.type === "radio" && x.name;
    const one = (x) => { const g = items.filter((y) => radio(y) && y.name === x.name && y.form === x.form); return g.find((y) => y.checked) || g[0]; };
    const order = items.map((x, i) => (!radio(x) || one(x) === x ? i : -1)).filter((i) => i >= 0);
    const cs = getComputedStyle(a), plain = /^(BUTTON|SUMMARY|A)$/.test(a.tagName);
    return { n: items.length, bad: bad.map(name), names: items.map(name), order, sizes: items.map((x) => `${x.offsetWidth}x${x.offsetHeight}`).join(" "),
      at: items.indexOf(a), inside: box.contains(a) && a !== box, what: name(a), marked: a.classList.contains("tab-here"),
      marks: box.querySelectorAll(".tab-here").length, plain, outline: cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) > 0 };
  });
  const madeUp = (shift) => page.evaluate((shift) => {
    const e = new KeyboardEvent("keydown", { key: "Tab", code: "Tab", shiftKey: shift, bubbles: true, cancelable: true });
    (document.activeElement || document.body).dispatchEvent(e);
  }, shift);
  const r0 = await look();
  check(`${label}: every stop of the window's Tab ring can take the focus and is in sight`, r0.n > 0 && r0.bad.length === 0, JSON.stringify(r0.bad.length ? r0.bad : r0.names));
  const out = { ring: r0.names };
  const n = r0.order.length;
  for (const key of ["Tab", "Shift+Tab", "made-up Tab", "made-up Shift+Tab"]) {
    const back = /Shift/.test(key), made = /^made-up/.test(key);
    await page.evaluate(() => { document.querySelector("#modal .modal-box").focus({ preventScroll: true }); window.__tabKeys.length = 0; });
    const seen = [];
    for (let i = 0; i < n + 1; i++) { if (made) await madeUp(back); else await page.keyboard.press(key); await page.waitForTimeout(60); seen.push(await look()); }
    const prevented = await page.evaluate(() => window.__tabKeys.slice());
    out[key] = seen.map((s) => s.what);
    const want = [...Array(n + 1).keys()].map((i) => r0.order[back ? (n - 1 - (i % n)) : i % n]);
    const trail = seen.map((s) => (s.inside ? "" : "OUTSIDE ") + s.what).join(" -> ");
    check(`${label}: ${key} never leaves the window and always lands on one of its controls`, seen.every((s) => s.inside && s.at >= 0), trail);
    check(`${label}: ${key} stops at every control of the window in order${back ? ", backwards," : ""} and comes round again`,
      n > 0 && JSON.stringify(seen.map((s) => s.at)) === JSON.stringify(want), `wanted ${JSON.stringify(want)}, got ${JSON.stringify(seen.map((s) => s.at))}: ${trail}`);
    check(`${label}: ${key}: every step is the window's own, the browser's step refused each time`,
      prevented.length === n + 1 && prevented.every((v) => v === true), JSON.stringify(prevented));
    check(`${label}: ${key}: the stop reached is marked as reached by Tab (and no other), a button, link or summary shows an outline, and no stop changed its size`,
      seen.every((s) => s.marked && s.marks === 1 && (!s.plain || s.outline) && s.sizes === r0.sizes),
      seen.map((s) => `${s.what}${s.marked ? "" : " NOT MARKED"}${s.marks === 1 ? "" : ` ${s.marks} MARKS`}${!s.plain || s.outline ? "" : " NO OUTLINE"}${s.sizes === r0.sizes ? "" : " SIZE"}`).join(" -> "));
  }
  return out;
}
