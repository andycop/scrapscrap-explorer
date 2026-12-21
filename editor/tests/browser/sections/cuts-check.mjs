// Text cut short, across the editor's page and the player page, at 1920, 1366, 1280x752 and 900 wide. Every closed
// list (select) shown in each view is measured with each of its entries chosen in turn (the entry's text in the list's
// own font against the closed box), and where the box cuts the chosen entry short the list's tooltip must give it in
// full (static/js/listtitle.js; lib.mjs listsTitled). A table of the lists with their worst case is printed. Text
// that a box clips (an ellipsis or a hidden overflow) is listed as INFO for each view, so a person can tell the
// intended shortening from a fault.
// The views: every tool's panel, every side tab, the details of one object of each kind and of the base, the Layers
// drawer, the windows New level, Open, Save as, Export, Install, Site and Share, and the player page's menu, its list
// of levels and OPTIONS. Nothing is saved, installed or sent: saves are answered in the page (lib.mjs), install and
// restore requests never reach the editor, and the level site's requests are answered or refused in the page.
// usage: node cuts-check.mjs OUTDIR [noshots]
import { start, fs, BASE, listsTitled, cutText } from "../lib.mjs";
const OUT = process.argv[2] || "/tmp/cuts-out";
const SIZES = [[1920, 1080], [1366, 768], [1280, 752], [900, 600]];
const h = await start(OUT, { width: 1920, height: 1080 });
const { page, check, wait, E } = h;
const json = (r, body, status = 200) => r.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
// the level site is never asked: what the page would ask it is refused, its list of levels is empty
await page.route(/\/api\/(play\/site\/|site\/)/, (r) => (r.request().method() === "GET" && !/\/api\/play\/site\//.test(r.request().url()) ? r.continue() : r.abort()));
await page.route(/\/api\/play\/site\/levels(\?|$)/, (r) => json(r, { ok: true, state: "ok", levels: [], next_cursor: null, visit_url: "" }));
// the offer to switch the example to the improved foundation is answered, so it does not sit over the map
await page.route(/\/api\/levels\/[^/]+\/prompts(\?.*)?$/, (r) => (r.request().method() === "GET" ? json(r, { rest_offer: "declined" }) : r.fallback()));
await page.addInitScript(() => { const si = window.setInterval; window.setInterval = (f, ms, ...a) => (ms === 15000 ? 0 : si(f, ms, ...a)); });

const table = new Map();        // list name -> { worst: [widest, room, size, text], sizes, cut: entry -> [sizes cut, sizes with the tooltip] }
const clipped = new Map();      // "what | text" -> sizes and views
const quiet = async () => { await h.settle(); await wait(300); await h.offMap(); await wait(100); };
async function look(view, size) {
  const rows = await listsTitled(page, check, `${size} ${view}`);
  for (const r of rows) {
    const k = `${view}: ${r.name}`, t = table.get(k) || { worst: null, sizes: [], cut: new Map() };
    if (!t.worst || r.widest - r.room > t.worst[0] - t.worst[1]) t.worst = [r.widest, r.room, size, r.text];
    t.sizes.push(size);
    for (const [e, ok] of r.titled || []) { const c = t.cut.get(e) || [[], []]; c[0].push(size); if (ok) c[1].push(size); t.cut.set(e, c); }
    table.set(k, t);
  }
  for (const c of await cutText(page)) {
    const k = `${c.what} | ${c.text}`, t = clipped.get(k) || { views: new Set(), sizes: new Set(), box: c.box, need: c.need };
    t.views.add(view); t.sizes.add(size); clipped.set(k, t);
  }
}
const modalOpen = () => page.evaluate(() => !document.getElementById("modal").classList.contains("hidden"));
async function closeModal() {
  for (let i = 0; i < 10 && await modalOpen(); i++) {
    await page.keyboard.press("Escape"); await wait(250);
    if (await modalOpen()) await page.evaluate(() => { const b = [...document.querySelectorAll("#modal-actions button")].find((x) => /^(cancel|close|not now)$/i.test(x.textContent.trim())); if (b) b.click(); });
    await wait(250);
  }
}
async function windowView(cmd, view, size) {
  page.evaluate((c) => { window.__editor.commands[c](); }, cmd).catch(() => {});
  for (let i = 0; i < 40 && !(await modalOpen()); i++) await wait(200);
  await wait(800);
  if (await modalOpen()) await look(`window ${view}`, size);
  else check(`${size} window ${view}: it opened`, false);
  await closeModal();
}

await h.open("seven-cranes"); await quiet();
const tools = await page.evaluate(() => [...document.querySelectorAll("#toolbar button[data-tool]")].map((b) => b.dataset.tool));
const objs = await E(`const seen = {}; for (const o of S.base.meta.objects) if (!seen[o.kind] && !s.isUnplaced(o.id)) seen[o.kind] = o.id; return seen;`);
for (const [w, hh] of SIZES) {
  const size = `${w}x${hh}`;
  await h.size(w, hh); await quiet();
  await look("map, nothing selected", size);
  for (const t of tools) {
    await E("a.select(null); a.setTool(arg);", t); await quiet();
    const tabs = await page.evaluate(() => document.querySelectorAll("#side .stab").length);
    for (let i = 0; i < tabs; i++) {
      await page.evaluate((i) => document.querySelectorAll("#side .stab")[i].click(), i); await wait(250);
      const name = await page.evaluate((i) => document.querySelectorAll("#side .stab")[i].textContent.trim(), i);
      await look(`tool ${t}, tab ${name}`, size);
    }
  }
  await E("a.setTool('select');"); await quiet();
  for (const [kind, id] of [...Object.entries(objs), ["base", "base"]]) {
    await E("a.select(arg);", id); await quiet();
    await page.evaluate(() => document.querySelector("#side .stab")?.click()); await wait(200);
    await look(`details of a ${kind}`, size);
  }
  await E("a.select(null);"); await quiet();
  await E("a.app.setLayersOpen(true);"); await wait(300);
  await look("Layers drawer", size);
  await E("a.app.setLayersOpen(false);"); await wait(200);
  for (const [cmd, view] of [["new", "New level"], ["open", "Open"], ["saveas", "Save as"], ["exportworld", "Export"], ["install", "Install"], ["site", "Site"], ["share", "Share"]]) await windowView(cmd, view, size);
}
// the player page
for (const [w, hh] of SIZES) {
  const size = `${w}x${hh}`;
  await h.size(w, hh);
  for (const [hash, sel, view] of [["", ".menu", "player menu"], ["#/levels", ".list", "player list of levels"], ["#/options", ".opts", "player OPTIONS"]]) {
    await page.goto(`${BASE}/play${hash}`); await page.waitForSelector(sel, { timeout: 20000 }).catch(() => {}); await wait(700);
    await look(view, size);
  }
}

// the rule itself (static/js/listtitle.js), on lists made here on each page: one too narrow for its longer entry, one
// as narrow with a tooltip of its own, one wide; each with its longer entry chosen; then the narrow one made wide
async function rule(where) {
  await h.size(1920, 1080);
  const m = await page.evaluate(async () => {
    const frames = () => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok)));
    const mk = (w, title) => { const x = document.createElement("select"); x.style.cssText = `position: fixed; left: 0; top: 0; width: ${w}`; if (title) x.title = title;
      for (const t of ["Short", "A much longer entry that does not fit a narrow box"]) x.append(new Option(t)); document.body.append(x); return x; };
    const a = mk("120px"), b = mk("120px", "What this list is for"), c = mk("90vw");
    await frames();
    const t0 = [a, b, c].map((x) => x.getAttribute("title"));
    for (const x of [a, b, c]) { x.selectedIndex = 1; x.dispatchEvent(new Event("change", { bubbles: true })); }
    await frames();
    const t1 = [a, b, c].map((x) => x.getAttribute("title"));
    a.style.width = "90vw"; window.dispatchEvent(new Event("resize")); await frames();
    const t2 = a.getAttribute("title");
    for (const x of [a, b, c]) x.remove();
    return { t0, t1, t2 };
  });
  const L = "A much longer entry that does not fit a narrow box";
  check(`${where}: a list made later whose chosen entry fits has no tooltip from the rule; one with its own keeps it`, JSON.stringify(m.t0) === JSON.stringify([null, "What this list is for", null]), JSON.stringify(m.t0));
  check(`${where}: the longer entry chosen: the narrow list's tooltip gives it in full, the one with its own tooltip gives it above its own, the wide one has none`,
    JSON.stringify(m.t1) === JSON.stringify([L, `${L}\nWhat this list is for`, null]), JSON.stringify(m.t1));
  check(`${where}: the narrow list made wide (the window resized): its tooltip goes`, m.t2 === null, JSON.stringify(m.t2));
}
await rule("player page");
await h.open("seven-cranes"); await quiet();
await rule("editor's page");

console.log("\nLISTS (view: list, worst case: longest entry px / text room px, at)");
for (const [k, t] of table) {
  console.log(`LIST ${k}: ${t.worst[0]} / ${t.worst[1]} at ${t.worst[2]} ("${t.worst[3]}"); seen at ${[...new Set(t.sizes)].join(", ")}`);
  for (const [e, [cut, ok]] of t.cut) console.log(`LIST   cut: "${e}" at ${cut.join(", ")}; tooltip with it at ${ok.join(", ") || "none"}`);
}
console.log(`\nCLIPPED TEXT (${clipped.size})`);
for (const [k, t] of clipped) console.log(`INFO clipped: ${k} (box ${t.box}, text ${t.need}) at ${[...t.sizes].join(", ")}; in ${[...t.views].slice(0, 4).join(", ")}${t.views.size > 4 ? ` and ${t.views.size - 4} more` : ""}`);
check("lists found in the views", table.size > 0, `${table.size}`);
for (let i = h.errors.length - 1; i >= 0; i--) if (/ERR_FAILED/.test(h.errors[i])) h.errors.splice(i, 1);   // the level site's requests refused above
await h.finish(`${OUT}/results.txt`);
