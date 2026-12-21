// The Tab ring of the editor's windows (ui.js modal, tabStops): in every window the editor opens, each stop of the ring
// can take the focus and is in sight (nothing hidden that keeps its room, nothing disabled, inert, with tabindex -1 or
// without size), and Tab and Shift+Tab go round the window's own controls, reach each of them and never leave the
// window for a control of the editor behind it. The windows: New level, Open level, Save as, Clear the map, Export
// world, Install into the game (with its Details shut and open), The level site in an editor that is not paired, Share
// as it shows when its question to the editor is not answered, the Build window on the map and in the 3D preview (where the map's own controls are inert), a build report
// and the window of a build that did not finish. Also one made-up window that holds every kind of thing the ring has
// to leave out, beside two it has to keep.
// How: the build, its progress and the site's changing routes are answered here, so no build runs and nothing goes to
// a site; install and restore requests are refused (lib.mjs). Nothing is saved.
// usage: node ring-check.mjs OUTDIR
import { start, ringCheck } from "../lib.mjs";
const OUT = process.argv[2] || "/tmp/ring-out";
const LEVEL = "four-piles";
const json = (r, body, status = 200) => r.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
const P = { running: true, level: LEVEL, elapsed: 20, estimate: 140, remaining: 120, fraction: 0.15, basis: "last build", planned: 140, step: "Pouring the scrap", line: "", early: false, cancelling: false };
const IDLE = { running: false, level: null, elapsed: 0, estimate: null, remaining: null, fraction: null, basis: null, planned: null, step: "", line: "", early: false, cancelling: false, last: null };
const BUILT = { ok: true, connected: true, built: true, fails: [], warnings: [], without_physics: null, written: "levels/four-piles/build",
  files: ["level2", "sharedassets2.assets", "stats.json"], preview: false, summary: { seconds: 41 }, report: { level: LEVEL } };

const h = await start(OUT, { width: 1366, height: 768 });
const { page, check, wait } = h;
const S = { prog: IDLE, answer: null, status: 200, release: null, sitePosts: 0 };
await page.route(/\/api\/build\/progress/, (r) => json(r, S.prog));
await page.route(/\/api\/build\/cancel$/, (r) => json(r, { cancelling: false, level: null }));
await page.route(/\/api\/levels\/[^/]+\/build$/, async (r) => {
  if (r.request().method() !== "POST") return r.fallback();
  await new Promise((ok) => { S.release = ok; });
  S.release = null;
  return json(r, S.answer, S.status);
});
await page.route(/\/api\/levels\/[^/]+$/, (r) => (r.request().method() !== "PUT" ? r.fallback() : json(r, { ok: true, modified: new Date().toISOString() })));
await page.route(/\/api\/site\//, (r) => (r.request().method() === "GET" ? r.fallback() : (S.sitePosts++, json(r, { error: "the check sends nothing to a site" }, 503))));
const end = async (answer, status = 200) => {
  for (let i = 0; i < 100 && !S.release; i++) await wait(100);
  S.answer = answer; S.status = status; S.prog = IDLE;
  if (S.release) S.release();
};

const title = () => page.evaluate(() => (document.getElementById("modal").classList.contains("hidden") ? null : document.getElementById("modal-title").textContent));
const opened = async (re) => { await page.waitForFunction((src) => { const m = document.getElementById("modal"); return !m.classList.contains("hidden") && new RegExp(src).test(document.getElementById("modal-title").textContent); }, re.source, { timeout: 20000 }); await wait(400); };
const cmd = (c) => page.evaluate((c) => document.querySelector(`[data-cmd="${c}"]`).click(), c);
const shut = async () => { await page.evaluate(async () => { (await import("/static/js/ui.js")).closeModal(); }); await wait(250); };

await h.open(LEVEL);

// ---------------------------------------------------------------- what the ring leaves out, on a made-up window
const made = await page.evaluate(async () => {
  const ui = await import("/static/js/ui.js"), el = ui.el;
  const body = el("div", {},
    el("button", { id: "r-first", type: "button" }, "first"),
    el("p", { style: "visibility:hidden" }, el("button", { id: "r-vis", type: "button" }, "hidden, room kept")),
    el("p", { style: "display:none" }, el("button", { id: "r-none", type: "button" }, "not shown")),
    el("p", { inert: true }, el("button", { id: "r-inert", type: "button" }, "inert")),
    el("button", { id: "r-dis", type: "button", disabled: true }, "disabled"),
    el("button", { id: "r-minus", type: "button", tabindex: "-1" }, "tabindex -1"),
    el("button", { id: "r-zero", type: "button", style: "width:0;height:0;padding:0;border:0;overflow:hidden" }, ""),
    el("input", { id: "r-hid", type: "hidden", value: "x" }),
    el("details", {}, el("summary", { id: "r-sum" }, "more"), el("button", { id: "r-shut", type: "button" }, "inside closed details")),
    el("fieldset", { disabled: true }, el("button", { id: "r-field", type: "button" }, "in a disabled group")),
    el("span", { id: "r-span", tabindex: "0" }, "a stop that is no button"));
  ui.modal("A made-up window", body, [["Close", null, true]]);
  return ui.tabStops(document.querySelector("#modal .modal-box")).map((x) => x.id || x.textContent);
});
check("the ring keeps what can take the focus and leaves out what is hidden with its room kept, not shown, inert, disabled, tabindex -1, without size, a hidden input, inside closed details or a disabled group",
  JSON.stringify(made) === JSON.stringify(["r-first", "r-sum", "r-span", "Close"]), JSON.stringify(made));
// (the control without size stays in the page: the browser's own Tab would stop at it, the window's does not)
await ringCheck(page, check, "made-up window");
// from something of the window that is no stop of the ring, Tab goes to the nearest stop on that side
const from = async (id, shift) => page.evaluate(([id, shift]) => {
  document.getElementById(id).focus();
  const at = document.activeElement.id;
  const e = new KeyboardEvent("keydown", { key: "Tab", shiftKey: shift, bubbles: true, cancelable: true });
  document.activeElement.dispatchEvent(e);
  return [at, document.activeElement.id || document.activeElement.textContent, e.defaultPrevented];
}, [id, shift]);
const off = [await from("r-minus", false), await from("r-minus", true), await from("r-zero", false), await from("r-zero", true)];
check("  from a control of the window that is no stop (tabindex -1, without size), Tab goes to the next stop after it and Shift+Tab to the one before it",
  JSON.stringify(off) === JSON.stringify([["r-minus", "r-sum", true], ["r-minus", "r-first", true], ["r-zero", "r-sum", true], ["r-zero", "r-first", true]]), JSON.stringify(off));
const keysLeft = await page.evaluate(() => {
  const got = [];
  for (const o of [{ ctrlKey: true }, { metaKey: true }]) { const e = new KeyboardEvent("keydown", { key: "Tab", bubbles: true, cancelable: true, ...o }); document.activeElement.dispatchEvent(e); got.push(e.defaultPrevented); }
  return got;
});
check("  Tab with Ctrl or the Command key is not the window's (the browser's or the system's own)", JSON.stringify(keysLeft) === JSON.stringify([false, false]), JSON.stringify(keysLeft));
await page.evaluate(() => { document.querySelector("#modal details").open = true; });
const made2 = await page.evaluate(async () => (await import("/static/js/ui.js")).tabStops(document.querySelector("#modal .modal-box")).map((x) => x.id || x.textContent));
check("  with its details open, the button inside is a stop too", JSON.stringify(made2) === JSON.stringify(["r-first", "r-sum", "r-shut", "r-span", "Close"]), JSON.stringify(made2));
await ringCheck(page, check, "made-up window, details open");
await shut();

// fields that take text, a list and radio buttons: Tab leaves each for the next stop, and a group of radio buttons is
// one stop
const fields = await page.evaluate(async () => {
  const ui = await import("/static/js/ui.js"), el = ui.el;
  const body = el("div", {},
    el("input", { id: "f-text", type: "text", value: "some words" }),
    el("select", { id: "f-sel" }, el("option", {}, "one"), el("option", {}, "two")),
    el("textarea", { id: "f-area" }, "a line"),
    el("label", {}, el("input", { id: "f-r1", type: "radio", name: "f-r", value: "1" }), "first"),
    el("label", {}, el("input", { id: "f-r2", type: "radio", name: "f-r", value: "2", checked: true }), "second"),
    el("input", { id: "f-box", type: "checkbox" }));
  ui.modal("A made-up window of fields", body, [["Cancel", null], ["OK", "ok", true]], { check: () => "stays open" });
  await new Promise((ok) => setTimeout(ok, 50));
  return [document.activeElement.id];
});
check("  a window of fields opens with the focus in its first field", fields[0] === "f-text", JSON.stringify(fields));
const fr = await ringCheck(page, check, "made-up window of fields");
check("  its ring: the text field, the list, the text area, the chosen radio button, the tick box, Cancel, OK",
  JSON.stringify(fr.Tab.map((w) => w.replace(/\[.*$/, ""))) === JSON.stringify(["input#f-text", "select#f-sel", "textarea#f-area", "input#f-r2", "input#f-box", "button", "button", "input#f-text"]), JSON.stringify(fr.Tab));
const sel = await page.evaluate(() => {
  document.querySelector("#modal .modal-box").focus();
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", bubbles: true, cancelable: true }));
  const a = document.activeElement;
  return [a.id, a.selectionStart, a.selectionEnd, a.value.length];
});
check("  Tab into a text field selects its text, as the browser's own Tab does", sel[0] === "f-text" && sel[1] === 0 && sel[2] === sel[3] && sel[3] > 0, JSON.stringify(sel));
await shut();

// ---------------------------------------------------------------- the editor's own windows
const rings = {};
const windowOf = async (label, open, re, extra = null) => {
  try {
    await open();
    await opened(re);
    if (extra) await extra();
    rings[label] = (await ringCheck(page, check, label)).ring;
  } catch (e) { check(`${label}: the window opened and was checked`, false, String(e && e.message).slice(0, 200)); }
  await shut();
  if (await title()) { await shut(); }
};
await windowOf("New level", () => cmd("new"), /level/i);
await windowOf("Open level", () => cmd("open"), /^Open level/);
await windowOf("Save as", () => cmd("saveas"), /./);
await windowOf("Clear the map", () => cmd("clearmap"), /^Clear the map/);
await windowOf("Export world", () => cmd("exportworld"), /^Export world/);
await windowOf("Install into the game", () => cmd("install"), /^Install into the game/);
await windowOf("Install into the game, Details open", () => cmd("install"), /^Install into the game/, async () => { await page.click("#modal-body .dsec-head"); await wait(200); });
await page.evaluate(() => { const b = document.querySelector("#modal-body .dsec-head"); if (b) b.click(); });   // (shut again for later sections)
await windowOf("Share", () => cmd("share"), /^Share /);
await windowOf("The level site", () => cmd("site"), /level site/i);
console.log("SITE POSTS (answered here, none reached a site)", S.sitePosts);

// the Build window on the map and in the 3D preview, then a report
S.prog = P;
await windowOf("Build window", () => cmd("build"), /^Building /);
await end({ ok: false, error: "made up: the build was stopped for the check" }, 500);
await opened(/^The build did not finish/);
rings.failed = (await ringCheck(page, check, "The build did not finish")).ring;
await shut();
h.errors.length = 0;                                    // (the browser's own line for the made-up failed build)

await page.click("#p3d-switch");
await page.waitForFunction(() => document.getElementById("app").classList.contains("p3d-on"), null, { timeout: 30000 });
await wait(500);
S.prog = P;
await page.evaluate(() => document.querySelector('#menubar [data-cmd="build"]').click());
await opened(/^Building /);
const inertBehind = await page.evaluate(() => document.querySelectorAll("[data-p3d-off][inert]").length);
rings.build3d = (await ringCheck(page, check, "Build window in the 3D preview")).ring;
check("Build window in the 3D preview: the map's own controls are inert behind it, and the window's stops are the same as on the map",
  inertBehind > 0 && JSON.stringify(rings.build3d) === JSON.stringify(rings["Build window"]), JSON.stringify([inertBehind, rings.build3d, rings["Build window"]]));
await end(BUILT);
await opened(/^Build finished/);
rings.report = (await ringCheck(page, check, "Build report")).ring;
check("Build report: Close, Restore original and Install to game are among its stops", ["Close", "Restore original", "Install to game"].every((t) => rings.report.some((w) => w.includes(t))), JSON.stringify(rings.report));
await shut();
console.log("RINGS", JSON.stringify(rings));
await h.finish(`${OUT}/results.txt`);
