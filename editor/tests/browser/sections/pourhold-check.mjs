// The brushes that act while the button is held (tools/pour.js, tools/sculpt.js, tools/stream.js), on a blank map.
// Scrap pourer: a press held without moving pours Rate pieces for every second held, also at five frames a second
// and past what the ground under the brush takes under the height cap (the scrap goes to the ground around it, no
// cell above the cap); the panel's count follows while the button is down and no control of the panel moves; the map
// is drawn at most once a frame; a quick click pours 1/60 s worth; nothing runs after release, Escape, the window
// losing focus or being hidden, a tool change, the 3D preview opening, or while the pointer is off the map; each
// press is one undo step; pouring past the map's own pieces goes on without a message; ground that is full all round
// says so once. Erase keeps erasing while held. Sculpt (Raise) keeps raising while held and stops in the same ways.
// The Physics brush paints nothing more while held still.
// Nothing is saved: the level's saves are answered by lib.mjs.
// usage: node pourhold-check.mjs OUTDIR [noshots]   (without noshots: held-still.png, the pile of the first press)
import { start } from "../lib.mjs";
const OUT = process.argv[2] || "pourhold-out";
const h = await start(OUT, { width: 1366, height: 768 });
const { page, check, wait, E } = h;
// every animation frame asked for is counted; slow > 0 holds each one back that many milliseconds (a slow machine)
await page.addInitScript(() => {
  const raf = window.requestAnimationFrame.bind(window);
  window.__raf = 0; window.__slow = 0;
  window.requestAnimationFrame = (f) => { window.__raf++; return window.__slow ? setTimeout(() => raf(f), window.__slow) : raf(f); };
  const caf = window.cancelAnimationFrame.bind(window);
  window.cancelAnimationFrame = (id) => { clearTimeout(id); caf(id); };
});
await h.open("blank-map");
await page.evaluate(async () => {
  const a = await import("/static/js/app.js"), v = a.app.view, draw = v.draw.bind(v);
  window.__draws = 0; v.draw = (...x) => { window.__draws++; return draw(...x); };
  const c = v.canvas; window.__press = {};
  c.addEventListener("pointerdown", () => { window.__press.down = performance.now(); }, true);
  c.addEventListener("pointerup", () => { window.__press.up = performance.now(); }, true);
});
const J = (body, arg) => page.evaluate(async ([body, arg]) => {
  const s = await import("/static/js/state.js"), a = await import("/static/js/app.js"), hi = await import("/static/js/history.js");
  const pour = await import("/static/js/tools/pour.js"), sc = await import("/static/js/tools/sculpt.js");
  return new Function("S", "s", "a", "history", "pb", "brush", "arg", `return (async () => { ${body} })()`)(s.S, s, a, hi.history, pour.pb, sc.brush, arg);
}, [body, arg]);
const sum = () => J("let t = 0; for (const v of S.pour) t += v; return t;");
const near = (a, b, tol) => Math.abs(a - b) <= tol * Math.abs(b);
const big = () => page.evaluate(() => document.querySelector("#options-body .big").firstChild.textContent);
const rects = () => page.evaluate(() => [...document.querySelectorAll("#options-body button, #options-body input, #options-body .big, #options-body .meter, #options-body .kv, #toolbar button")]
  .map((x) => { const r = x.getBoundingClientRect(); return [r.x, r.y, r.width, r.height].join(","); }).join(" "));
// no brush runs: for half a second the level's grid stays as it is and no loop asks for animation frames (a brush's
// loop asks for one every frame, about thirty in that time; two are allowed for the map drawn once more after the
// analysis of the last edit). frames false: the 3D preview is open and draws by itself.
async function quiet(grid = "pour", frames = true) {
  const a = await J(`let t = 0; for (const v of S.${grid}) t += Math.abs(v); return t;`), r0 = await page.evaluate(() => window.__raf);
  await wait(500);
  const b = await J(`let t = 0; for (const v of S.${grid}) t += Math.abs(v); return t;`), r1 = await page.evaluate(() => window.__raf);
  return { ok: a === b && (!frames || r1 - r0 <= 2), why: `${a} -> ${b}, ${r1 - r0} frames asked for` };
}
const undoLabel = () => J("return history.peekUndo() || null;");
const undo = async () => { await page.keyboard.press("Control+z"); await wait(250); };
const tool = async (k) => { await page.keyboard.press(k); await wait(300); };
const RATE = 2500;

await page.mouse.move(600, 300); await tool("p");
check("the Scrap pourer is on, on a map with nothing poured, Rate 2,500", (await J("return S.tool")) === "pour" && (await sum()) === 0 && (await J("return pb.rate")) === RATE);
const idle = await quiet();
check("before any press nothing runs (no animation frame asked for)", idle.ok, idle.why);
check("the status bar says Hold or drag", await page.evaluate(() => /Hold or drag\s*pour scrap/.test(document.getElementById("st-keys").textContent.replace(/\s+/g, " "))),
  await page.evaluate(() => document.getElementById("st-keys").textContent.replace(/\s+/g, " ").slice(0, 80)));

// ---- a press held still
const r0 = await rects(), big0 = await big();
await page.mouse.move(700, 250); await page.evaluate(() => { window.__draws = 0; window.__raf = 0; });
await page.mouse.down();
const seen = [], shown = [];
let moved = false;
for (let i = 0; i < 6; i++) { await wait(500); seen.push(await sum()); shown.push(await big()); if ((await rects()) !== r0) moved = true; }
const draws = await page.evaluate(() => [window.__draws, window.__raf]);
await page.mouse.up(); await wait(300);
const total = await sum(), held = await page.evaluate(() => (window.__press.up - window.__press.down) / 1000);
check("held still, the poured amount goes up all the time", seen.every((v, i) => v > (i ? seen[i - 1] : 0) + 500), seen.map(Math.round).join(" "));
check("it is Rate pieces for every second held (within 3%)", near(total, RATE * held, 0.03), `${Math.round(total)} pieces in ${held.toFixed(2)} s`);
check("that is more than the ground under the brush takes under the height cap, and no cell is above the cap",
  total > 4000 && await J("const cap = S.level.pour.height_cap / S.level.settings.pile_volume_per_piece; let m = 0; for (const v of S.pour) if (v > m) m = v; return m <= cap * 1.00001;"));
check("the panel's count follows while the button is down", new Set(shown).size >= 5 && shown[0] !== big0, `${big0} | ${shown.join(" | ")}`);
check("no control of the panel or the toolbar moves or changes size while it does", !moved);
check("after release the panel shows the total and the controls are where they were", (await big()).replace(/\D/g, "") === String(Math.round(total)) && (await rects()) === r0, await big());
check("the map is drawn at most once a frame while held", draws[0] <= draws[1] + 1, `${draws[0]} draws, ${draws[1]} frames asked for`);
let q = await quiet();
check("after release nothing runs", q.ok, q.why);
if (!process.argv.includes("noshots")) await h.shot("held-still");
check("the press is one undo step", (await undoLabel()) === "Pour scrap");
await undo();
check("one undo takes all of it back", (await sum()) === 0 && (await undoLabel()) === null, String(await sum()));

// ---- a quick click
await page.mouse.click(700, 250); await wait(200);
const click = await sum();
check("a quick click pours something: about 1/60 s worth and more only for the time it was down", click >= RATE / 60 * 0.97 && click < RATE * 0.3, click.toFixed(1));
await undo();

// ---- a slow machine: five frames a second
await page.evaluate(() => { window.__slow = 200; });
await page.mouse.move(700, 250); await page.mouse.down(); await wait(2000); await page.mouse.up(); await wait(300);
const slow = await sum(), heldSlow = await page.evaluate(() => (window.__press.up - window.__press.down) / 1000);
await page.evaluate(() => { window.__slow = 0; });
check("at five frames a second the same press pours the same: Rate pieces a second (within 3%)", near(slow, RATE * heldSlow, 0.03), `${Math.round(slow)} pieces in ${heldSlow.toFixed(2)} s`);
await undo();

// ---- what ends a press while the button is still down
async function ends(name, how, after, frames = true) {
  await page.mouse.move(700, 250); await page.mouse.down(); await wait(400);
  const before = await sum();
  await how(); await wait(150);
  const at = await sum(), qq = await quiet("pour", frames);
  check(`${name}: the pour stops though the button is still down, and nothing runs`, at > before - 1e-6 && at > 0 && qq.ok, qq.why);
  await page.mouse.up(); await wait(200);
  const q2 = await quiet("pour", frames);
  check(`${name}: releasing the button afterwards adds nothing`, (await sum()) === at && q2.ok, q2.why);
  if (after) await after();
  check(`${name}: what was poured is one undo step`, (await undoLabel()) === "Pour scrap");
  await undo();
  check(`${name}: and one undo takes it back`, (await sum()) === 0 && (await undoLabel()) === null);
}
await ends("Escape", () => page.keyboard.press("Escape"));
await ends("the window losing focus", () => page.evaluate(() => { window.dispatchEvent(new Event("blur")); }));
await ends("the window hidden", () => page.evaluate(() => {
  Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
  document.dispatchEvent(new Event("visibilitychange"));
}), () => page.evaluate(() => { delete document.hidden; }));
await ends("a tool change (B)", () => page.keyboard.press("b"), async () => {
  check("  the tool changed to Sculpt", (await J("return S.tool")) === "sculpt"); await tool("p");
});
await ends("the 3D preview opening (D)", () => page.keyboard.press("d"), async () => {
  check("  the 3D preview opened", await page.evaluate(() => !!(window.__preview3d && window.__preview3d.isOpen())));
  await page.keyboard.press("Escape"); await wait(600);
  check("  and closed again, the Scrap pourer still on", (await J("return S.tool")) === "pour" && !(await page.evaluate(() => window.__preview3d.isOpen())));
  const q3 = await quiet();
  check("  with nothing running on the map", q3.ok, q3.why);
}, false);

// ---- the pointer off the map: nothing runs; back on it the pour goes on; still one undo step
await page.mouse.move(700, 250); await page.mouse.down(); await wait(400);
await page.mouse.move(1200, 600, { steps: 4 }); await wait(150);
const off = await sum(); q = await quiet("pour");
check("the pointer off the map with the button down: the pour stops and nothing runs", off > 0 && q.ok, q.why);
await page.mouse.move(700, 450, { steps: 4 }); await wait(600);
const back = await sum();
check("back on the map it pours again", back > off + 500, `${Math.round(off)} -> ${Math.round(back)}`);
await page.mouse.move(1200, 600, { steps: 4 }); await wait(150);
await page.mouse.up(); await wait(200); q = await quiet();
check("released off the map: nothing runs, and the whole press is one undo step", q.ok && (await undoLabel()) === "Pour scrap", q.why);
await undo();
check("one undo takes it back", (await sum()) === 0 && (await undoLabel()) === null);

// ---- past the map's own pieces: the pour goes on, the panel says how many are above, no message
const toast = () => page.evaluate(() => { const t = document.getElementById("toast"); return t.className.includes("show") ? t.textContent : ""; });
const budget = await J("return s.economy().budget;");
await J("const N = 600; for (let j = 500; j < 580; j++) for (let i = 20; i < 580; i++) S.pour[j * N + i] = arg / (80 * 560); s.recountPour(); a.scheduleAnalysis({ pour: true });", budget - 1500);
await page.evaluate(() => document.dispatchEvent(new CustomEvent("panel-refresh"))); await wait(1500);
const rb = await rects();
await page.mouse.move(700, 250); await page.mouse.down(); await wait(1500);
const kv = await page.evaluate(() => document.querySelector("#options-body .kv").textContent), said = await toast(), movedOver = (await rects()) !== rb;
await page.mouse.up(); await wait(300);
const over = (await sum()) - budget;
check("a held pour goes on past the map's own pieces (the existing rule: pouring more is allowed)", over > 1000, `${Math.round(over)} above`);
check("the panel says how many are above the map's while the button is down, without a message and without moving a control", /^Above the map's[\d,]+$/.test(kv) && said === "" && !movedOver, `${kv} | ${said}`);
check("after release the panel's line about pouring more than the map has is there, as before", await page.evaluate(() => /Pouring more adds copies/.test(document.getElementById("options-body").textContent)));
await undo();
await J("S.pour.fill(0); s.recountPour(); a.scheduleAnalysis({ pour: true });"); await wait(300);

// ---- ground full to the height cap all round: said once, nothing added
await J("const cap = S.level.pour.height_cap / S.level.settings.pile_volume_per_piece; S.pour.fill(cap); s.recountPour();");
const full = await sum();
await page.mouse.move(600, 380); await page.mouse.down(); await wait(700);
const fullSaid = await toast();
await page.mouse.up(); await wait(200);
check("where the ground is full to the height cap all round, nothing is added and the press is no undo step", (await sum()) === full && (await undoLabel()) === null);
check("and it is said once, with what to do", /^No room left under the height cap around here\. Raise Height cap, or pour somewhere else\.$/.test(fullSaid), fullSaid);
await J("S.pour.fill(0); s.recountPour(); a.scheduleAnalysis({ pour: true });"); await wait(300);

// ---- Erase keeps erasing while held still
await J("const N = 600; for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) S.pour[j * N + i] = 5; s.recountPour();");
const e0 = await sum();
await page.keyboard.press("x"); await wait(200);
await page.mouse.move(600, 380); await page.mouse.down();
const es = [];
for (let i = 0; i < 3; i++) { await wait(200); es.push(e0 - await sum()); }
await page.mouse.up(); await wait(200);
check("Erase, held still, keeps taking pieces away", es[0] > 0 && es[1] > es[0] + 50 && es[2] > es[1] + 50, es.map(Math.round).join(" "));
check("as one undo step", (await undoLabel()) === "Erase scrap"); await undo();
check("which one undo takes back", (await sum()) === e0);
await page.keyboard.press("x"); await page.keyboard.press("x"); await wait(200);          // Move, then Pour again
await J("S.pour.fill(0); s.recountPour(); a.scheduleAnalysis({ pour: true });");

// ---- Sculpt (Raise): acts while held still, as before; stops in the same ways
await tool("b");
const peak = () => J("let m = 0; for (const v of S.sculpt) if (v > m) m = v; return m;");
check("Sculpt is on, Raise, nothing sculpted", (await J("return S.tool + ' ' + brush.mode")) === "sculpt raise" && (await peak()) === 0);
await page.mouse.move(380, 200); await page.mouse.down();
const ps = [];
for (let i = 0; i < 3; i++) { await wait(400); ps.push(await peak()); }
await page.keyboard.press("Escape"); await wait(300);
const pe = await peak(); q = await quiet("sculpt");
check("Sculpt, held still, keeps raising the ground", ps[0] > 0 && ps[1] > ps[0] && ps[2] > ps[1], ps.map((v) => v.toFixed(2)).join(" "));
check("Escape ends the press though the button is still down, and nothing runs", pe >= ps[2] && q.ok, q.why);
await page.mouse.up(); await wait(300);
check("it is one undo step", (await undoLabel()) === "Sculpt raise"); await undo();
check("which one undo takes back", (await peak()) === 0 && (await undoLabel()) === null);
await page.mouse.move(380, 200); await page.mouse.down(); await wait(400);
await page.keyboard.press("p"); await wait(300); q = await quiet("sculpt");
check("a tool change ends a Sculpt press too, and nothing runs", (await J("return S.tool")) === "pour" && (await peak()) > 0 && q.ok, q.why);
await page.mouse.up(); await wait(300);
check("as one undo step, and the release pours nothing", (await undoLabel()) === "Sculpt raise" && (await sum()) === 0); await undo();
await h.settle();

// ---- the Physics brush paints an area: held still, nothing more happens
await tool("h");
const painted = () => J("let n = 0; for (const v of S.phys) if (v >= 0.5) n++; return n;");
await page.mouse.move(600, 380); await page.mouse.down(); await wait(150);
const p1 = await painted(); q = await quiet("phys");
await page.mouse.up(); await wait(200);
check("Physics brush: a press paints under the brush, and held still it paints nothing more and runs nothing", p1 > 0 && q.ok && (await painted()) === p1, `${p1} cells, ${q.why}`);
await undo();
check("its press is one undo step", (await painted()) === 0);

await h.finish(`${OUT}/results.txt`);
