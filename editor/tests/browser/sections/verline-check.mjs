// The version line (static/js/versionline.js): which editor this is and what the check for a new version found.
//  1. On the player page's menu and in its OPTIONS, in every state the editor's server can give, at 1920, 1366 and
//     900 wide (900 x 600 is the least size of the app's window): the words, the link's address, the line in sight in
//     a place of its own (not on the top bar, not among the menu's items), and BACK, the PLAY | EDIT switch, the
//     menu's items and everything else on the screen at the same pixels in every state.
//  2. A check at start that is still asking when the page loads: the editor's version alone, then the answer in the
//     same place without a reload; the page asks the editor's server at most six more times and then no more.
//  3. In the editor: the top bar's buttons at the same pixels in every state; a dot on SITE and the line as the SITE
//     menu's first item only when a newer editor exists; the site window's line with the same words.
// The states are made up here (the status of the run's editor with version_line replaced); the fast tier's
// test_site_routes.py holds which state the server gives when. No site is asked.
// usage: node verline-check.mjs OUTDIR [noshots]
import { start, BASE } from "../lib.mjs";
const OUT = process.argv[2] || "/tmp/verline-out";
const SHOTS = !process.argv.includes("noshots");
const SIZES = [[1920, 1080], [1366, 768], [900, 600]];
const DL = "http://127.0.0.1:9/editor";
const OLD_MSG = "This editor is too old for the level site. Update it to use the site.";

const h = await start(OUT, { width: 1366, height: 768 });
const { page, check, wait } = h;
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

const V = "1.5.0";
const line = (state, more = {}) => ({ state, editor_version: V, latest_version: "", message: "", download_page_url: "", retry_at_start: true, ...more });
const STATES = [
  ["checking", line("checking"), `Editor ${V}`, null],
  ["current", line("current"), `Editor ${V}: up to date.`, null],
  ["update", line("update", { latest_version: "1.6.0", download_page_url: DL }), `Editor 1.6.0 is available (you have ${V}). Get it from the site`, DL],
  ["too_old", line("too_old", { latest_version: "1.6.0", message: OLD_MSG, download_page_url: DL }), `${OLD_MSG} Get it from the site`, DL],
  ["off", line("off", { retry_at_start: false }), `Editor ${V}. The check for a new version at start is switched off. You can switch it on in the editor, in the Site menu's window for the level site.`, null],
  ["no_answer", line("no_answer"), `Editor ${V}. The level site did not answer the check for a new version. The editor asks again the next time it starts.`, null],
  ["no_answer (no check at the next start)", line("no_answer", { retry_at_start: false }), `Editor ${V}. The level site did not answer the check for a new version.`, null],
  ["not_sent", line("not_sent", { message: "The site address is not one this editor uses." }), `Editor ${V}. The check for a new version was not sent. The site address is not one this editor uses.`, null],
  ["not_checked", line("not_checked"), `Editor ${V}. No check for a new version has been made since the editor started.`, null],
];
const fake = { line: STATES[0][1], asked: 0 };
await page.route(/\/api\/site\/status/, async (r) => {
  fake.asked++;
  const real = await (await r.fetch()).json();
  const tooOld = fake.line.state === "too_old";
  return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ...real, editor_version: V, too_old: tooOld, version_line: fake.line }) });
});

const rects = (sels) => page.evaluate((sels) => {
  const out = {};
  for (const s of sels) [...document.querySelectorAll(s)].forEach((e, i) => { const r = e.getBoundingClientRect(); out[`${s} ${i}`] = [r.left, r.top, r.width, r.height].map((v) => Math.round(v * 100) / 100); });
  return out;
}, sels);
const read = (sel) => page.evaluate((sel) => {
  const e = document.querySelector(sel); if (!e) return null;
  const r = e.getBoundingClientRect(), a = e.querySelector("a"), bar = document.querySelector("#bar, #menubar").getBoundingClientRect();
  return { text: e.textContent.replace(/\s+/g, " ").trim(), href: a ? a.getAttribute("href") : null, blank: a ? a.target === "_blank" && /noopener/.test(a.rel) : null, live: e.getAttribute("aria-live"),
    tag: e.tagName, state: e.dataset.state, rect: [r.left, r.top, r.width, r.height].map((v) => Math.round(v * 100) / 100), inSight: r.height > 0 && r.top >= bar.bottom && r.bottom <= innerHeight + 0.5 && r.left >= 0 && r.right <= innerWidth + 0.5,
    fits: e.scrollHeight <= e.clientHeight + 1, inBar: !!e.closest("#bar"), inMenu: !!e.closest(".menu, .actions"), color: getComputedStyle(e).color };
}, sel);
const playAt = async (hsh, sel) => { await page.evaluate((x) => { location.hash = x; }, hsh); await page.waitForSelector(sel, { timeout: 30000 }); };
const lineIs = (sel, state) => page.waitForFunction(([sel, state]) => document.querySelector(sel)?.dataset.state === state, [sel, state], { timeout: 15000 }).then(() => true, () => false);

// ---------------------------------------------------------------- 1. the player page
await page.goto(`${BASE}/play`);
await page.waitForSelector(".menu", { timeout: 30000 });
const HOME = ["#back", ".modeswitch", ".modeswitch a", ".menu > *", ".home", ".foot", ".foot > *", ".verline"];
const OPTS = ["#back", ".modeswitch", ".modeswitch a", ".opts", ".opts .fact", ".opts .big", ".verline", ".head"];
for (const [w, hh] of SIZES) {
  await h.size(w, hh);
  for (const [screen, hsh, sel, SEL] of [["menu", "#/", ".menu", HOME], ["OPTIONS", "#/options", ".opts", OPTS]]) {
    let first = null, colours = {};
    for (const [name, vl, text, href] of STATES) {
      fake.line = vl;
      await playAt("#/levels", ".list"); await playAt(hsh, sel);
      const ok = await lineIs(".verline", vl.state);
      // the line under the menu that says what the game holds comes and goes by itself: wait until it has settled
      if (screen === "menu") await page.waitForFunction(() => !document.querySelector(".nowline.loading"), null, { timeout: 30000 });
      await wait(150);
      const l = await read(".verline"), r = await rects(SEL);
      check(`player ${screen}, ${w} wide, ${name}: the line says "${text}"`, ok && l.text === text, JSON.stringify(l && l.text));
      check(`player ${screen}, ${w} wide, ${name}: ${href ? "its link is a real link to the site's download page, opened outside the page" : "no link"}`, href ? l.href === href && l.blank === true : l.href === null, JSON.stringify(l));
      check(`player ${screen}, ${w} wide, ${name}: the line is text a screen reader is told of, whole and in sight, in a place of its own`, l.tag === "P" && l.live === "polite" && l.inSight && l.fits && !l.inBar && !l.inMenu, JSON.stringify(l));
      colours[vl.state] = l.color;
      if (!first) first = r;
      else check(`player ${screen}, ${w} wide, ${name}: BACK, the switch, ${screen === "menu" ? "the menu's items" : "the options' rows"} and the line's own place are at the same pixels as with the check still asking`, same(r, first),
        JSON.stringify(Object.keys(first).filter((k) => !same(first[k], r[k])).map((k) => [k, first[k], r[k]])));
      if (SHOTS && w === 1366 && ["current", "update", "off"].includes(name)) await h.shot(`player-${screen.toLowerCase()}-${name}-${w}`);
    }
    check(`player ${screen}, ${w} wide: only a newer editor and an editor too old for the site stand out; every other state has one quiet colour`,
      new Set(["checking", "current", "off", "no_answer", "not_sent", "not_checked"].map((k) => colours[k])).size === 1 && colours.update !== colours.current && colours.too_old !== colours.current && colours.too_old !== colours.update, JSON.stringify(colours));
  }
}

// ---------------------------------------------------------------- 2. a late answer
await h.size(1366, 768);
await page.clock.install();
fake.line = STATES[0][1];
await page.goto(`${BASE}/play`);
await page.waitForSelector(".menu", { timeout: 30000 });
await lineIs(".verline", "checking");
await page.waitForFunction(() => !document.querySelector(".nowline.loading"), null, { timeout: 30000 });
const before = await rects(HOME), l0 = await read(".verline");
check("a check still asking when the page loads: the editor's version alone, no claim", l0.text === `Editor ${V}`, l0.text);
let n0 = fake.asked;
await page.clock.runFor(1500); await wait(300);
check("  the page asks the editor's server again after a second", fake.asked === n0 + 1, `${fake.asked - n0}`);
fake.line = STATES[1][1];
await page.clock.runFor(2500);
const came = await lineIs(".verline", "current");
const l1 = await read(".verline");
check("  the answer arrives: the line says so in place, without a reload", came && l1.text === `Editor ${V}: up to date.`, l1.text);
check("  and nothing moved", same(await rects(HOME), before));
n0 = fake.asked;
await page.clock.runFor(300000); await wait(300);
check("  after the answer the page asks no more (five minutes on)", fake.asked === n0, `${fake.asked - n0}`);
fake.line = STATES[0][1];
await page.goto(`${BASE}/play`);
await page.waitForSelector(".menu", { timeout: 30000 });
await lineIs(".verline", "checking");
n0 = fake.asked;
for (let i = 0; i < 20; i++) { await page.clock.runFor(5000); await wait(40); }
const tries = fake.asked - n0;
for (let i = 0; i < 20; i++) { await page.clock.runFor(30000); await wait(20); }
check("a check that never ends: six more questions to the editor's server in the first minute or so, then none (ten minutes on)", tries === 6 && fake.asked - n0 === 6, `${tries}, then ${fake.asked - n0 - tries}`);
check("  and the line still claims nothing", (await read(".verline")).text === `Editor ${V}`);

// ---------------------------------------------------------------- 3. the editor
fake.line = STATES[0][1];
await h.open("four-piles");
const barRects = () => rects(["#menubar > button", "#menubar .bar > button", "#menubar .modeswitch", "#menubar .levelname", "#menubar .save-slot", "#menubar .caret"]);
const repaint = async (vl) => { fake.line = vl; await page.evaluate(async () => { const s = await import("/static/js/site.js"); await s.siteMenuItem(); }); await wait(120); };
const marker = () => page.evaluate(() => {
  const b = document.getElementById("mb-site"), d = b.querySelector(".upd-dot"), r = d.getBoundingClientRect(), br = b.getBoundingClientRect();
  return { shown: getComputedStyle(d).display !== "none" && r.width > 0, inside: r.left >= br.left && r.right <= br.right && r.top >= br.top && r.bottom <= br.bottom, say: b.querySelector(".upd-say").textContent, name: b.textContent.replace(/\s+/g, " ").trim() };
});
for (const [w, hh] of SIZES) {
  await h.size(w, hh);
  let first = null;
  for (const [name, vl, text, href] of STATES) {
    await repaint(vl);
    const newer = vl.state === "update" || vl.state === "too_old";
    const r = await barRects(), m = await marker();
    if (!first) { first = r; check(`editor, ${w} wide: nothing of the top bar is off the window`, Object.values(r).every((q) => q[0] >= 0 && q[0] + q[2] <= w + 0.5), JSON.stringify(r)); }
    else check(`editor, ${w} wide, ${name}: every button of the top bar is at the same pixels as with the check still asking`, same(r, first), JSON.stringify(Object.keys(first).filter((k) => !same(first[k], r[k])).map((k) => [k, first[k], r[k]])));
    check(`editor, ${w} wide, ${name}: ${newer ? "a dot on SITE, inside the button, and words for a screen reader" : "no dot on SITE"}`, newer ? m.shown && m.inside && /newer editor is available/.test(m.say) : !m.shown && m.say === "" && m.name.startsWith("Site"), JSON.stringify(m));
    await page.focus("#mb-site"); await page.keyboard.press("Enter"); await wait(150);   // by the keyboard: the focus goes to the first item
    const menu = await page.evaluate(() => {
      const items = [...document.querySelectorAll('#m-site [role="menuitem"]')].filter((x) => !x.hidden && x.getClientRects().length), a = document.getElementById("site-update"), mr = document.getElementById("m-site").getBoundingClientRect();
      return { first: items[0].id || items[0].dataset.cmd, n: items.length, text: a.textContent, href: a.getAttribute("href"), tag: a.tagName, blank: a.target === "_blank", focus: document.activeElement.id || document.activeElement.dataset.cmd,
        sep: !document.getElementById("site-update-sep").hidden, inWin: mr.left >= 0 && mr.right <= innerWidth && mr.bottom <= innerHeight };
    });
    check(`editor, ${w} wide, ${name}: ${newer ? "the line is the SITE menu's first item, a link to the download page" : "the SITE menu is as it was, the site window's item first"}`,
      newer ? menu.first === "site-update" && menu.n === 3 && menu.text === text && menu.href === href && menu.tag === "A" && menu.blank && menu.sep && menu.inWin && menu.focus === "site-update"
        : menu.first === "site" && menu.n === 2 && menu.href === null && !menu.sep && menu.focus === "site", JSON.stringify(menu));
    if (SHOTS && w === 1366 && name === "update") await h.shot(`editor-site-menu-${name}-${w}`);
    // the site window: the same words
    await page.click('#m-site [data-cmd="site"]');
    await page.waitForSelector("#modal .site-box .verline", { timeout: 15000 });
    await lineIs("#modal .site-box .verline", vl.state);
    const l = await read("#modal .site-box .verline");
    const note = await page.evaluate(() => [...document.querySelectorAll("#modal .site-box p.hint")].some((p) => /features are off in this editor until you update it/.test(p.textContent)));
    check(`editor, ${w} wide, ${name}: the site window's line says the same, "${text}"`, l.text === text && l.href === href && (href ? l.blank : true) && l.live === "polite" && l.fits, JSON.stringify(l));
    check(`editor, ${w} wide, ${name}: ${vl.state === "too_old" ? "with" : "without"} the note that the site's features are off`, note === (vl.state === "too_old"));
    if (SHOTS && w === 1366 && ["current", "update"].includes(name)) await h.shot(`editor-site-window-${name}-${w}`);
    await page.keyboard.press("Escape"); await page.waitForSelector("#modal.hidden", { state: "attached", timeout: 8000 }).catch(() => {});
    await wait(200);
  }
}

await h.finish(`${OUT}/verline-check.txt`);
