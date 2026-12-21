// The 3D preview (editor/static/js/preview3d.js): the one 2D / 3D button at the map's bottom right, keeping the place
// between the map and the view, the camera's keys, and that nothing is changed in 3D. No save reaches the server
// (the page's saves are answered here), no build, no install.
// 1. The switch: one button, in the map's bottom right corner above where the drag-to-remove bin shows, never over
//    the bin, for every object; the top bar holds nothing of it. A click anywhere on it flips the view; it names the
//    view the click goes to (3D on the map, 2D in the view). Switching to 3D and back leaves every control of the top
//    bar, the tool strip, the side column, the footer and the button itself at the same pixels, at 1920, 1366 and
//    900 wide.
// 2. Opening: with nothing selected the view looks at what was at the middle of the map; with an object (or the base)
//    selected, at that object. Each is at the middle of the picture.
// 3. Going back (the switch, or Esc): the map is centred on what the view was looking at, never zoomed out.
// 4. W, A, S, D and the arrow keys with the view pitched down do not change the height; the wheel does; a drag only
//    turns the view.
// 5. Nothing is edited in 3D: the level's state is the same after clicks, drags, wheels and every editing key. The
//    same keys do change it on the map (so the comparison would notice). Ctrl+S still saves. A change to the level
//    while 3D is open shows in the view.
// 6. Without WebGL: the words "3D preview is not available here: ..." in the map's place, the map stays, nothing moves.
// 7. Opening takes well under 2 seconds (software rendering).
// 8. The side column in 3D: the view's own panel in the place of the map's tabs (heading, whose picture it is, the
//    small map, the readout, the switches with their keys, the controls), nothing written over the view itself; the
//    column's own panels come back exactly as they were (tab, scroll, open help). The ? never shows the map's hints
//    in 3D. The switches do what their keys do and show it. The small map is north up, follows the camera and is
//    not a control. At 900 wide the panel is there and scrolls to its controls.
// 9. What only works on the map is switched off in 3D (preview3d.js OFF): greyed where it shows, never clicked, never
//    reached by Tab, and back as it was on the map. What works in 3D stays live.
// 10. Buildings near the camera are drawn from their own pieces (one read of /api/base/pieces.bin), far ones as one
//    box; the pieces stand inside their building's footprint.
// usage: node p3d-check.mjs OUTDIR [noshots]
import { start, BASE } from "../lib.mjs";
const OUT = process.argv[2] || "/tmp/p3d-out";
const SHOTS = !process.argv.includes("noshots");
const h = await start(OUT, { width: 1920, height: 1080 });
const { page, check, wait, E } = h;
const LEVEL = "seven-cranes", PUZZLE = "puzzle:Puzzle_CableMatch", CRANE = "crane:Machine_Crane";
const SIZES = [[1920, 1080], [1366, 768], [900, 600]];
const SWITCH = "#p3d-switch", TWO = SWITCH, THREE = SWITCH;      // one button: the same click goes either way
const swState = () => page.evaluate(() => { const b = document.getElementById("p3d-switch"), r = b.getBoundingClientRect(); return { text: b.textContent, name: b.getAttribute("aria-label"), title: b.title, pressed: b.getAttribute("aria-pressed"), rect: [r.left, r.top, r.width, r.height] }; });
const writes = [], pieceGets = [];
page.on("request", (r) => { if (/\/api\/base\/pieces\.bin/.test(r.url())) pieceGets.push(r.method()); });
page.on("request", (r) => { if (r.method() !== "GET" && /\/api\/levels\//.test(r.url())) writes.push(`${r.method()} ${new URL(r.url()).pathname}`); });

const P = (body, arg) => page.evaluate(([body, arg]) => new Function("p3", "arg", body)(window.__preview3d, arg), [body, arg]);
const isOpen = () => P("return p3.isOpen()");
const blur = async () => { await page.evaluate(() => document.activeElement && document.activeElement.blur()); };
const frames = (n = 3) => page.evaluate((n) => new Promise((ok) => { const f = () => (n-- > 0 ? requestAnimationFrame(f) : ok()); f(); }), n);
const vp = () => page.evaluate(() => { const r = document.getElementById("viewport").getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; });
const cam = () => P("const n = p3.viewer.nav; return { ...n.cam, plane: n.plane, goal: n.goal, ground: n.world.surface(n.cam.x, n.cam.z) }");
const toMap = async () => { if (await isOpen()) { await page.keyboard.press("Escape"); await wait(150); } };
// the level's whole editable state, and what the editor has selected and switched on
const state = () => E(`const sum = (A) => { let s = 0; if (A) for (let k = 0; k < A.length; k++) s += A[k] * ((k % 97) + 1); return s; };
  const ed = window.__editor;
  return JSON.stringify([S.level, sum(S.sculpt), sum(S.pour), sum(S.phys), S.selection, S.tool, S.dirty, S.view, ed.history.canUndo, ed.history.canRedo, ed.history.peekUndo() || "", S.name]);`);
const noView = (st) => JSON.stringify(JSON.parse(st).filter((_, k) => k !== 7));   // the same without the map's place, which going back sets
// every control outside the map, and the switch: its rectangle to the pixel
const rects = () => page.evaluate(() => {
  const out = {}, put = (name, e) => { const r = e.getBoundingClientRect(); out[name] = [r.left, r.top, r.width, r.height]; };
  for (const b of document.querySelectorAll("#menubar > button, #menubar .bar > button")) put("bar " + (b.id || b.dataset.cmd), b);
  for (const e of document.querySelectorAll("#menubar .brand, #menubar .levelname, #menubar .save-slot")) put("bar " + e.className, e);
  document.querySelectorAll("#toolbar .tool").forEach((b) => put("tool " + b.dataset.tool, b));
  document.querySelectorAll("#side-tabs > *").forEach((b, i) => put("tab " + i, b));
  document.querySelectorAll("#options-body button, #options-body input, #options-body select").forEach((b, i) => put("panel " + i, b));
  for (const id of ["side", "options", "status", "toolbar", "menubar", "viewport", "p3d-switch", "side-help"]) put("#" + id, document.getElementById(id));
  return out;
});
const diff = (a, b) => [...new Set([...Object.keys(a), ...Object.keys(b)])].filter((k) => JSON.stringify(a[k]) !== JSON.stringify(b[k])).map((k) => `${k} ${JSON.stringify(a[k])} -> ${JSON.stringify(b[k])}`);

// =================================================================== 1. the switch, and nothing moves
for (const [w, hh] of SIZES) {
  await h.size(w, hh);
  await h.open(LEVEL);
  await page.waitForFunction(() => !!window.__editor.S.derived.pile, null, { timeout: 30000 });
  await E("a.setTool('select'); a.select(arg)", PUZZLE); await wait(300); await blur(); await page.mouse.move(5, 300);
  const sw = await page.evaluate(() => {
    const g = document.getElementById("p3d-switch"), r = g.getBoundingClientRect(), v = document.getElementById("viewport").getBoundingClientRect();
    return { tag: g.tagName, type: g.type, kids: g.children.length, buttons: document.querySelectorAll("#viewport > .p3d-switch, #p3d-switch button").length, inMap: g.parentElement.id === "viewport", right: v.right - r.right, bottom: v.bottom - r.bottom, w: r.width, h: r.height,
      text: g.textContent, name: g.getAttribute("aria-label"), title: g.title, pressed: g.getAttribute("aria-pressed"),
      onBar: !!document.querySelector("#menubar #p3d-switch, #menubar [id^=p3d]") || /3D/.test(document.getElementById("menubar").textContent) };
  });
  if (w === 1920) {
    check("the switch is one button, with nothing inside it to aim at", sw.tag === "BUTTON" && sw.type === "button" && sw.kids === 0 && sw.buttons === 1, JSON.stringify(sw));
    check("on the map it says 3D, is named Switch to 3D preview with a hover label, and is not pressed", sw.text === "3D" && sw.name === "Switch to 3D preview" && /^Switch to 3D preview/.test(sw.title) && sw.pressed === "false", JSON.stringify(sw));
    check("nothing of it is on the top bar", !sw.onBar);
  }
  check(`${w} wide: the switch is in the map's bottom right corner, 16 px from the right edge`, sw.inMap && sw.right === 16 && sw.bottom > 80 && sw.bottom < 130 && sw.w === 48 && sw.h === 30, JSON.stringify(sw));
  // the bin of a drag: where it was before this feature (right 16, bottom 16), and never under the switch
  const bins = await page.evaluate(async () => {
    const d = await import("/static/js/droptarget.js"), s = await import("/static/js/state.js"), v = document.getElementById("viewport").getBoundingClientRect();
    const q = document.getElementById("p3d-switch").getBoundingClientRect(); let n = 0, worst = 1e9, off = 0, tall = 0;
    for (const id of [...s.S.base.meta.objects.map((o) => o.id), "base"]) {
      d.showTargets(id); const r = document.querySelector(".droptarget.bin").getBoundingClientRect(); d.hideTargets(); n++;
      if (Math.abs(v.right - r.right - 16) > 0.01 || Math.abs(v.bottom - r.bottom - 16) > 0.01) off++;
      worst = Math.min(worst, r.top - q.bottom); tall = Math.max(tall, r.height);
    }
    return { n, worst, off, tall };
  });
  check(`${w} wide: dragging any of the ${bins.n} objects or the base, the bin is where it always was and the switch is clear above it`, bins.off === 0 && bins.worst >= 2 && bins.n > 100, JSON.stringify(bins));

  const r0 = await rects();
  // a click anywhere on it flips the view, there and back: its left edge, its middle, its right edge
  const q0 = await swState(), flips = [];
  for (const fx of [0.08, 0.5, 0.92]) for (const want of [true, false]) {
    await page.mouse.click(q0.rect[0] + q0.rect[2] * fx, q0.rect[1] + q0.rect[3] / 2); await frames(); await wait(120);
    const q = await swState();
    flips.push((await isOpen()) === want && q.pressed === String(want) && q.text === (want ? "2D" : "3D") && q.name === (want ? "Switch to the 2D map" : "Switch to 3D preview") && q.title.startsWith(q.name) && JSON.stringify(q.rect) === JSON.stringify(q0.rect));
  }
  check(`${w} wide: a click on the button's left edge, middle or right edge flips the view, there and back, and the button stays ${q0.rect[2]} by ${q0.rect[3]} px at the same pixels, saying 2D in the view and 3D on the map`, flips.length === 6 && flips.every(Boolean), JSON.stringify(flips));
  await page.mouse.move(5, 300);
  await page.click(THREE); await frames(); await wait(250); await page.mouse.move(5, 300);
  const open = await isOpen(), r1 = await rects();
  const inside = await page.evaluate(() => {
    const v = document.getElementById("viewport").getBoundingClientRect(), s = document.getElementById("p3d").getBoundingClientRect(), c = document.querySelector("#p3d .p3d-gl").getBoundingClientRect();
    const q = document.getElementById("p3d-switch").getBoundingClientRect(), hit = document.elementFromPoint(q.left + q.width * 0.75, q.top + q.height / 2);
    const pn = document.getElementById("p3d-panel"), pr = pn.getBoundingClientRect(), op = document.getElementById("options").getBoundingClientRect(), ti = document.getElementById("options-title").getBoundingClientRect();
    const head = document.querySelector(".p3d-head .stab-t"), hr = head.getBoundingClientRect(), help = document.getElementById("side-help").getBoundingClientRect();
    const under = [...document.querySelectorAll("#options-body, #objects-body")].filter((e) => !e.hidden).map((e) => { const r = e.getBoundingClientRect(), t = document.elementFromPoint(r.left + r.width / 2, r.top + 30); return !!t && !!t.closest("#p3d-panel"); });
    return { same: [s.left - v.left, s.top - v.top, s.width - v.width, s.height - v.height, c.width - v.width, c.height - v.height].every((d) => Math.abs(d) < 0.01),
      overView: [...document.getElementById("p3d").children].map((e) => e.tagName + "." + e.className).join(" "), viewText: document.getElementById("p3d").textContent,
      panelIn: Math.abs(pr.left - op.left) < 0.01 && Math.abs(pr.right - op.right) < 0.01 && Math.abs(pr.bottom - op.bottom) < 0.01 && Math.abs(pr.top - ti.bottom) < 0.01, covers: under,
      tag: head.textContent, tagUpper: getComputedStyle(head).textTransform, tagIn: hr.left >= ti.left && hr.right < help.left && hr.top >= ti.top && hr.bottom <= ti.bottom && hr.width > 40,
      tabsHidden: getComputedStyle(document.getElementById("side-tabs")).visibility, what: pn.querySelector(".lead").textContent, keys: pn.querySelector(".p3d-keys").innerText.replace(/\s+/g, " "),
      sws: [...pn.querySelectorAll(".p3d-sw")].map((b) => b.textContent + "|" + b.getAttribute("aria-pressed")).join(" "), mini: pn.querySelector("canvas.p3d-mini").getBoundingClientRect().width,
      read: pn.querySelector(".p3d-readout").innerText.replace(/\s+/g, " "), sel: pn.querySelector(".p3d-sel").hidden ? null : pn.querySelector(".p3d-sel").innerText.replace(/\s+/g, " "),
      switchOnTop: !!hit && !!hit.closest("#p3d-switch"), pressed: document.getElementById("p3d-switch").getAttribute("aria-pressed") + " " + document.getElementById("p3d-switch").textContent };
  });
  check(`${w} wide: 3D opens in the map's own rectangle, with nothing written over the picture but the object names`, open && inside.same && inside.overView === "CANVAS.p3d-gl CANVAS.p3d-over" && inside.viewText === "", JSON.stringify([inside.overView, inside.viewText]));
  check(`${w} wide: the side column shows the view's panel over its own panels, from under the heading to the column's foot, headed 3D PREVIEW where the tabs' names were`, inside.panelIn && inside.covers.length === 1 && inside.covers[0]
    && inside.tag === "3D preview" && inside.tagUpper === "uppercase" && inside.tagIn && inside.tabsHidden === "hidden", JSON.stringify(inside));
  check(`${w} wide: the panel holds the small map, the readout, the four switches with their keys (all off) and the controls`, inside.mini === 180 && /^Position x -?\d+, z -?\d+ Height \d+ m above the ground Looking \d{3} [NESW]{1,2} Speed \d+ m\/s$/.test(inside.read)
    && inside.sel === "Selected CableMatch" && inside.sws === "Scrap piles1|false Riding scrapX|false W = northM|false Reset viewR|null"
    && inside.keys === "Drag look W A S D / arrows move level Wheel height (Q E) Shift fast - = speed Esc / 2D button back to the map", JSON.stringify(inside));
  if (w === 1920) check("it says whose picture it is", inside.what === "The editor's own picture of this level's ground. Looking only: nothing is selected or changed here.", inside.what);
  check(`${w} wide: in 3D the button is pressed, says 2D and can still be clicked`, inside.pressed === "true 2D" && inside.switchOnTop);
  let d = diff(r0, r1);
  check(`${w} wide: opening 3D moves no control (${Object.keys(r1).length} rectangles: top bar, tool strip, side column, footer, the switch)`, d.length === 0 && Object.keys(r1).length > 40, d.slice(0, 5).join("; "));
  if (SHOTS) await h.shot(`p3d-open-${w}`);
  await page.click(TWO); await wait(250); await page.mouse.move(5, 300);
  d = diff(r0, await rects());
  check(`${w} wide: going back moves no control`, !(await isOpen()) && d.length === 0, d.slice(0, 5).join("; "));
  if (SHOTS) await h.shot(`p3d-map-${w}`);
  await E("a.select(null)");
}
await h.size(1920, 1080);
await h.open(LEVEL);

// =================================================================== 2. opening keeps the place
const atMiddle = (x, z) => P(`const v = p3.viewer, [sx, sy, ok] = v.project(arg[0], v.world.bare(arg[0], arg[1]), arg[1]); return { dx: sx - v.w / 2, dy: sy - v.h / 2, ok }`, [x, z]);
for (const [name, cx, cz, scale] of [["the map fitted", null, null, null], ["a place east of the base, zoomed in", 62.4, 41.7, 6], ["a place in the south-west, zoomed out a little", -180.2, -150.6, 2.2]]) {
  if (cx !== null) await E("S.view.cx = arg[0]; S.view.cz = arg[1]; S.view.scale = arg[2]; a.app.view.request();", [cx, cz, scale]);
  await E("a.select(null)");
  const v0 = await E("return { ...S.view }");
  await page.click(THREE); await frames();
  const t = await P("return p3.entry.target"), m = await atMiddle(v0.cx, v0.cz), c = await cam();
  check(`nothing selected, ${name}: the view looks at what was at the middle of the map`, t.x === v0.cx && t.z === v0.cz, `${JSON.stringify(t)} for ${v0.cx}, ${v0.cz}`);
  check(`${name}: that place is at the middle of the picture, in front of the camera, seen from above`, m.ok && Math.abs(m.dx) < 1.5 && Math.abs(m.dy) < 1.5 && c.pitch < -5 && c.y > c.ground + 1.4, JSON.stringify([m, c.pitch]));
  const back = Math.hypot(c.x - t.x, c.z - t.z);
  check(`${name}: close in (the camera stands 28 to 70 m back from the place)`, back <= 70.01 && back >= 27.99, back);
  await page.keyboard.press("Escape"); await wait(150);
  const v1 = await E("return { ...S.view }");
  check(`${name}: straight back, the map is centred on the same place and not zoomed out`, !(await isOpen()) && Math.abs(v1.cx - v0.cx) < 1e-6 && Math.abs(v1.cz - v0.cz) < 1e-6 && v1.scale >= v0.scale, JSON.stringify([v0, v1]));
}
const BUILDING = await E("return S.base.meta.objects.find((o) => o.kind === 'building' && !s.isUnplaced(o.id)).id");
for (const id of [PUZZLE, CRANE, BUILDING, "base"]) {
  await E("S.view.cx = 150; S.view.cz = 120; S.view.scale = 3; a.select(arg);", id);
  const at = await E("const p = arg === 'base' ? s.baseAt() : (S.level.objects[arg] || S.base.objById.get(arg)); return { x: p.x, z: p.z }", id);
  await page.click(THREE); await frames();
  const t = await P("return p3.entry.target"), m = await atMiddle(at.x, at.z), sel = await P("return p3.viewer.selected");
  check(`${id} selected: the view looks at the object, not at the middle of the map`, t.x === at.x && t.z === at.z && Math.hypot(t.x - 150, t.z - 120) > 20, `${JSON.stringify(t)} for ${JSON.stringify(at)}`);
  check(`${id}: it is at the middle of the picture and outlined`, m.ok && Math.abs(m.dx) < 1.5 && Math.abs(m.dy) < 1.5 && sel === id, JSON.stringify(m));
  await page.keyboard.press("Escape"); await wait(150);
  const v1 = await E("return { ...S.view, sel: S.selection }");
  check(`${id}: straight back, the map is centred on the object, which is still selected`, Math.abs(v1.cx - at.x) < 1e-6 && Math.abs(v1.cz - at.z) < 1e-6 && v1.scale >= 3 && v1.sel === id, JSON.stringify(v1));
}

// =================================================================== 3 and 4. the camera's keys; going back after flying
await E("a.select(null); S.view.cx = -60; S.view.cz = 40; S.view.scale = 1.2; a.app.view.request();");
const scale0 = 1.2;
await page.click(THREE); await frames();
const box = await vp(), mx = box.x + box.w / 2, my = box.y + box.h / 2;
// a drag only turns the view
let a = await cam();
await page.mouse.move(mx, my); await page.mouse.down(); await page.mouse.move(mx + 90, my + 140, { steps: 6 }); await page.mouse.up(); await frames();
let b = await cam();
check("a drag turns the view and moves nothing", b.x === a.x && b.y === a.y && b.z === a.z && b.plane === a.plane && b.yaw !== a.yaw && b.pitch !== a.pitch, JSON.stringify([a, b]));
// pitched well down, high enough that no ground is in the way
for (let k = 0; k < 6; k++) { await page.mouse.wheel(0, -300); await wait(30); }
await wait(700); await frames();
await P("p3.viewer.nav.cam.pitch = -62; p3.viewer.dirty = true"); await frames();
a = await cam();
check("the wheel (up) raised the camera", a.y > b.y + 20 && a.plane === a.y, `${b.y} -> ${a.y}`);
for (const key of ["w", "a", "s", "d", "ArrowUp", "ArrowLeft", "ArrowDown", "ArrowRight"]) {
  const c0 = await cam();
  await page.keyboard.down(key); await wait(350); await page.keyboard.up(key); await frames();
  const c1 = await cam(), moved = Math.hypot(c1.x - c0.x, c1.z - c0.z);
  check(`${key.length === 1 ? key.toUpperCase() : key} with the view pitched ${Math.round(-c0.pitch)} degrees down: moves, and the height does not change`, moved > 2 && c1.y === c0.y && c1.plane === c0.plane && c1.pitch === c0.pitch && c1.yaw === c0.yaw, `moved ${moved.toFixed(1)} m, height ${c0.y} -> ${c1.y}`);
}
{
  const c0 = await cam();
  await page.keyboard.down("Shift"); await page.keyboard.down("w"); await wait(300); await page.keyboard.up("w"); await page.keyboard.up("Shift"); await frames();
  const c1 = await cam();
  check("Shift and W: faster, the height still does not change", Math.hypot(c1.x - c0.x, c1.z - c0.z) > 20 && c1.y === c0.y, Math.hypot(c1.x - c0.x, c1.z - c0.z));
  await page.mouse.move(mx, my); await page.mouse.wheel(0, 240); await wait(700); await frames();
  const c2 = await cam();
  check("the wheel (down) lowers the camera and moves it nowhere else", c2.y < c1.y - 5 && c2.x === c1.x && c2.z === c1.z && c2.yaw === c1.yaw && c2.pitch === c1.pitch, `${c1.y} -> ${c2.y}`);
  await page.keyboard.down("e"); await wait(250); await page.keyboard.up("e"); await frames();
  const c3 = await cam();
  await page.keyboard.down("q"); await wait(250); await page.keyboard.up("q"); await frames();
  const c4 = await cam();
  check("E raises and Q lowers", c3.y > c2.y && c4.y < c3.y && c4.x === c2.x && c4.z === c2.z, `${c2.y} ${c3.y} ${c4.y}`);
  const s0 = await P("return p3.viewer.nav.base"); await page.keyboard.press("Equal"); const s1 = await P("return p3.viewer.nav.base"); await page.keyboard.press("Minus"); await page.keyboard.press("Minus"); const s2 = await P("return p3.viewer.nav.base");
  check("= and - set the speed", s1 > s0 && s2 < s0, `${s0} ${s1} ${s2}`);
  const pile0 = await P("return p3.viewer.world.showPile"); await page.keyboard.press("1"); await frames(); const pile1 = await P("return { on: p3.viewer.world.showPile, has: p3.viewer.world.has.pile, tool: window.__editor.S.tool }");
  check("1 shows the scrap piles (and is not the Buildings tool's key here)", !pile0 && pile1.on && pile1.has && pile1.tool === "select", JSON.stringify(pile1));
  await page.keyboard.press("x"); await frames(); const rid = await P("return { on: p3.viewer.show.riders, cells: p3.viewer.riderCells }");
  check("X shows the scrap riding on buildings", rid.on && rid.cells > 100, JSON.stringify(rid));
  if (SHOTS) await h.shot("p3d-piles-riders");
  await page.keyboard.press("1"); await page.keyboard.press("x"); await frames();
}
const looked = await P("return p3.viewer.nav.target()");
await page.click(TWO); await wait(200);
{
  const v = await E("return { ...S.view, w: a.app.view.w }");
  check("back on the map after flying: centred on what the view was looking at", looked.from === "ground" && Math.abs(v.cx - looked.x) < 1e-6 && Math.abs(v.cz - looked.z) < 1e-6 && Math.hypot(v.cx + 60, v.cz - 40) > 20, JSON.stringify([looked, v]));
  check("and zoomed in, never out", v.scale > scale0 && v.scale <= 60, v.scale);
}
await page.keyboard.press("d"); await frames();
check("D on the map opens 3D; Esc goes back", await isOpen());
{
  const c0 = await cam(); await wait(300); await frames(); const c1 = await cam();
  check("the D that opened it does not move the camera", c0.x === c1.x && c0.z === c1.z);
}
await page.keyboard.press("Escape"); await wait(150);
check("Esc in 3D goes back to the map", !(await isOpen()));

// =================================================================== 5. nothing is edited in 3D
await E("a.setTool('select'); a.select(arg); S.view.scale = 3;", PUZZLE); await wait(200);
const EDIT_KEYS = ["ArrowRight", "ArrowUp", "Shift+ArrowLeft", "Control+ArrowDown", "q", "e", "Delete", "Backspace", "v", "1", "2", "3", "4", "5", "t", "b", "r", "p", "h", "m", "k", ",", "f", "o", "l", "x", "[", "]", "Enter", " ",
  "Control+z", "Control+y", "Control+Shift+z", "Shift+F10", "ContextMenu"];
{
  // the same keys on the map do change the level, so the comparison below would notice an edit
  const s0 = await state();
  await page.keyboard.press("ArrowRight"); await wait(200);
  const s1 = await state();
  await page.keyboard.press("Control+z"); await wait(200);
  check("on the map, an arrow key moves the selected object (the state compared below does change with an edit)", s0 !== s1 && JSON.parse(s1)[6] === true);
  await E("window.__editor.history.clear(); S.dirty = false; a.setTool('select'); a.select(arg);", PUZZLE); await wait(200);
}
const before = await state(), w0 = writes.length;
await page.click(THREE); await frames();
const dim = await page.evaluate(() => { const t = document.getElementById("toolbar"); return { inert: t.hasAttribute("inert"), opacity: +getComputedStyle(t).opacity, on: document.getElementById("app").classList.contains("p3d-on") }; });
check("in 3D the tool strip is dimmed and cannot be used", dim.inert && dim.opacity < 0.5 && dim.on, JSON.stringify(dim));
// the pointer over everything that is switched off, and Ctrl+Z, Ctrl+Y with the pointer there
for (const q of ['[data-cmd="undo"]', '[data-cmd="redo"]', '[data-cmd="fit"]', "#checks", "#side-help", '#toolbar [data-tool="sculpt"]', '#toolbar [data-tool="terrain"]']) {
  const r = await page.evaluate((q) => { const b = document.querySelector(q).getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; }, q);
  await page.mouse.click(r[0], r[1]); await page.mouse.dblclick(r[0], r[1]);
}
await page.mouse.click(60 - 34, 120).catch(() => {});      // a tool of the strip: nothing happens
for (const [dx, dy] of [[0, 0], [-200, -120], [180, 90], [-300, 160], [40, -200], [260, -40]]) {
  await page.mouse.click(mx + dx, my + dy); await page.mouse.dblclick(mx + dx, my + dy); await page.mouse.click(mx + dx, my + dy, { button: "right" }); await page.mouse.click(mx + dx, my + dy, { button: "middle" });
  await page.mouse.click(mx + dx, my + dy, { modifiers: ["Shift"] }); await page.mouse.click(mx + dx, my + dy, { modifiers: ["Control"] });
}
for (const button of ["left", "right", "middle"]) for (const [x1, y1, x2, y2] of [[-250, -150, 200, 120], [100, 100, -180, -60], [0, 0, 300, 0]]) {
  await page.mouse.move(mx + x1, my + y1); await page.mouse.down({ button }); await page.mouse.move(mx + x2, my + y2, { steps: 5 }); await page.mouse.up({ button });
}
for (const k of EDIT_KEYS) { await page.keyboard.press(k); await wait(15); }
for (let k = 0; k < 5; k++) { await page.mouse.move(mx, my); await page.mouse.wheel(0, k % 2 ? 200 : -260); }
await page.keyboard.type("wasdqe hello 12345 xzcv"); await wait(300); await frames();
const menus = await page.evaluate(() => !!document.querySelector(".ctx-menu, .dd-menu:not([hidden]), .picker") || !document.getElementById("modal").classList.contains("hidden"));
check("the storm opened no menu, no picker and no window", !menus && (await isOpen()));
const after = await state();
check(`after clicks, double clicks, right and middle clicks, drags with each button, wheels and ${EDIT_KEYS.length} editing keys in 3D: the level, the selection, the tool, the map's place and undo are exactly as before`, after === before && JSON.parse(after)[6] === false, after === before ? "" : `${before.slice(-160)} -> ${after.slice(-160)}`);
check("and nothing was sent to the server to be saved", writes.length === w0, writes.slice(w0).join(", "));
await page.keyboard.press("Escape"); await wait(150);
// a change to the level while 3D is open shows in the view; Ctrl+S still saves
await E("a.setTool('select'); a.select(arg)", PUZZLE); await wait(150);
await page.keyboard.press("Shift+ArrowRight"); await wait(250);                    // on the map: the terminal 10 m east
const moved = await E("return S.level.objects[arg].x", PUZZLE);
await page.click(THREE); await frames();
const seen1 = await P("return p3.viewer.snap.objects.find((o) => o.id === arg).x", PUZZLE);
const w1 = writes.length;
await page.keyboard.press("Control+s"); await wait(900);
check("Ctrl+S in 3D saves the level", writes.length > w1 && (await E("return S.dirty")) === false && (await isOpen()), writes.slice(w1).join(", "));
{
  // there is something to undo now: the greyed Undo button and Ctrl+Z do nothing in 3D
  const u = await page.evaluate(() => { const b = document.querySelector('[data-cmd="undo"]'), r = b.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2, disabled: b.disabled, inert: b.hasAttribute("inert"), opacity: +getComputedStyle(b).opacity }; });
  await page.mouse.click(u.x, u.y); await page.keyboard.press("Control+z"); await wait(300);
  check("with something to undo, the Undo button is greyed in 3D, and a click on it or Ctrl+Z changes nothing", !u.disabled && u.inert && u.opacity < 0.5 && (await E("return S.level.objects[arg].x", PUZZLE)) === moved, JSON.stringify(u));
}
await E("window.__editor.history.undo()"); await wait(900); await frames();
const seen2 = await P("return p3.viewer.snap.objects.find((o) => o.id === arg).x", PUZZLE), undone = await E("return S.level.objects[arg].x", PUZZLE);
check("the level changed under the open view (an undo made by script): the view shows the level as it is now", seen1 === moved && undone !== moved && seen2 === undone && (await isOpen()), `${seen1} ${moved} -> ${seen2} ${undone}`);
await page.keyboard.press("Escape"); await wait(150);
await E("window.__editor.history.clear(); S.dirty = false;");

// =================================================================== 8. the side column in 3D
await h.size(1366, 768);
await E("a.setTool('select'); a.select(null); a.app.view.fit();"); await wait(300); await blur();
const helpNow = () => page.evaluate(() => { const b = document.querySelector("#side-help .help-btn"), t = document.querySelector("#options-body .helptext"), r = t && t.getBoundingClientRect(), hit = r && r.width ? document.elementFromPoint(r.left + r.width / 2, r.top + 8) : null;
  const br = b.getBoundingClientRect(), bhit = document.elementFromPoint(br.left + br.width / 2, br.top + br.height / 2);
  return { on: b.classList.contains("on"), expanded: b.getAttribute("aria-expanded"), text: t ? t.textContent : "", seen: !!hit && !!hit.closest(".helptext"), reach: !!bhit && !!bhit.closest(".help-btn"), inert: !!b.closest("[inert]"), opacity: +getComputedStyle(b.closest("#side-help")).opacity, at: [br.left, br.top] }; });
const SELECT_HELP = /^Click an object to select it, drag to move/, VIEW_WORDS = /Drag look|move level|height \(Q E\)|back to the map/;
const helpAt = async () => { const q = await helpNow(); return [q.at[0] + 12, q.at[1] + 12]; };
{
  let q = await helpNow();
  if (q.on) { await page.mouse.click(...(await helpAt())); q = await helpNow(); }
  check("on the map the ? is live and its help is shut", !q.on && !q.inert && q.opacity === 1 && q.reach, JSON.stringify(q));
  await page.mouse.click(...(await helpAt())); const open2 = await helpNow();
  check("on the map the ? opens the Select tool's help, the map's hints", open2.on && open2.seen && SELECT_HELP.test(open2.text) && !VIEW_WORDS.test(open2.text), JSON.stringify(open2));
  // the column as it is now: the Objects tab is left for later; here the tool's tab with its help open, scrolled
  const col = () => page.evaluate(() => { const b = document.getElementById("options-body"), o = document.getElementById("objects-body"); return JSON.stringify({ tabs: [...document.querySelectorAll("#side-tabs .stab")].map((t) => t.textContent + "|" + t.getAttribute("aria-selected") + "|" + t.tabIndex),
    body: b.innerHTML, hidden: [b.hidden, o.hidden], scroll: [b.scrollTop, o.scrollTop], help: document.getElementById("side-help").innerHTML, title: getComputedStyle(document.getElementById("side-tabs")).visibility }); });
  const col0 = await col(), r0 = await rects();
  await page.click(THREE); await frames(); await wait(200); await page.mouse.move(5, 300);
  const in3 = await helpNow(), words = await page.evaluate(() => { const p = document.getElementById("p3d-panel"), o = document.getElementById("options").getBoundingClientRect(); let seen = "";
    for (let y = o.top + 4; y < o.bottom; y += 6) for (let x = o.left + 6; x < o.right; x += 40) { const e = document.elementFromPoint(x, y); if (e && e.closest("#options-body, #objects-body")) seen += "map "; }
    return { panel: p.innerText.replace(/\s+/g, " "), seen, shown: !p.hidden }; });
  check("in 3D the map's hints are not to be seen: the open help lies under the view's panel, and nothing of the map's panels shows through", !in3.seen && words.seen === "" && words.shown && !SELECT_HELP.test(words.panel), JSON.stringify([in3, words.seen]));
  check("in 3D the ? is greyed and switched off: the view's controls are in the panel, always open", in3.inert && in3.opacity < 0.5 && VIEW_WORDS.test(words.panel) && /Looking only: nothing is selected or changed here\./.test(words.panel), JSON.stringify(in3));
  await page.mouse.click(...(await helpAt())); await page.mouse.click(...(await helpAt())); await page.mouse.click(...(await helpAt()));
  const still = await helpNow();
  check("clicks on the ? in 3D change nothing", still.on === in3.on && still.expanded === in3.expanded && still.text === in3.text && (await isOpen()));
  let d = diff(r0, await rects());
  check("with the help open, going to 3D moves no control", d.length === 0, d.slice(0, 4).join("; "));

  // the switches: a click does what the key does, and the button shows it
  const sw = () => page.evaluate(() => Object.fromEntries([...document.querySelectorAll("#p3d-panel .p3d-sw")].map((b) => { const r = b.getBoundingClientRect(); return [b.dataset.sw, { on: b.getAttribute("aria-pressed"), rect: [r.left, r.top, r.width, r.height], reach: (() => { const e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return !!e && !!e.closest(".p3d-sw"); })() }]; })));
  const vw = () => P("const v = p3.viewer; return { pile: v.world.showPile, riders: v.show.riders, mode: v.nav.mode, cam: { ...v.nav.cam } }");
  const s0 = await sw(), v0 = await vw(), moves = [];
  for (const [id, key, get] of [["pile", "1", (v) => v.pile], ["riders", "x", (v) => v.riders], ["north", "m", (v) => v.mode === "map"]]) {
    await page.click(`#p3d-panel .p3d-sw[data-sw="${id}"]`); await frames(); const a1 = await sw(), b1 = await vw();
    await page.keyboard.press(key); await frames(); const a2 = await sw(), b2 = await vw();
    await page.keyboard.press(key); await frames(); const a3 = await sw();
    await page.click(`#p3d-panel .p3d-sw[data-sw="${id}"]`); await frames(); const a4 = await sw(), b4 = await vw();
    check(`the ${id} switch: a click turns it on and its key turns it off again, the button showing which, the same size on and off`, s0[id].on === "false" && s0[id].reach && a1[id].on === "true" && get(b1) && a2[id].on === "false" && !get(b2) && a3[id].on === "true" && a4[id].on === "false" && !get(b4)
      && [a1, a2, a3, a4].every((a) => JSON.stringify(Object.values(a).map((q) => q.rect)) === JSON.stringify(Object.values(s0).map((q) => q.rect))), JSON.stringify([s0[id], a1[id], a2[id], a3[id], a4[id]]));
    moves.push(a1, a2);
  }
  await page.keyboard.down("w"); await wait(300); await page.keyboard.up("w"); await page.mouse.move(mx, my); await page.mouse.wheel(0, -300); await wait(600); await frames();
  const far = await vw();
  await page.click('#p3d-panel .p3d-sw[data-sw="reset"]'); await frames(); const home = await vw();
  check("Reset view: the camera is back where the view opened (W still works with a switch focused)", Math.hypot(far.cam.x - v0.cam.x, far.cam.z - v0.cam.z) > 3 && far.cam.y > v0.cam.y + 3 && Math.abs(home.cam.x - v0.cam.x) < 1e-6 && Math.abs(home.cam.y - v0.cam.y) < 1e-6 && Math.abs(home.cam.z - v0.cam.z) < 1e-6, JSON.stringify([v0.cam, far.cam, home.cam]));
  await blur();

  // the readout and the small map follow the camera; north is up, east is right; the small map is not a control
  const mini = async () => { await frames(); return page.evaluate(() => { const p = window.__preview3d.panel, c = p.mini, r = c.getBoundingClientRect(), g = c.getContext("2d"), k = c.width / 180, px = (x, y) => [...g.getImageData(Math.round(x * k), Math.round(y * k), 1, 1).data];
    return { cam: p.cam, rect: [r.left, r.top, r.width, r.height], dot: px(p.cam.x, p.cam.y), corner: px(3, 3), events: getComputedStyle(c).pointerEvents, read: document.querySelector("#p3d-panel .p3d-readout").innerText.replace(/\s+/g, " ") }; }); };
  const place = async (x, z, yaw) => { await P("const n = p3.viewer.nav; n.setView({ x: arg[0], y: n.world.surface(arg[0], arg[1]) + 60, z: arg[1], yaw: arg[2], pitch: -30 }); p3.viewer.dirty = true;", [x, z, yaw]); return mini(); };
  const geo = await E("return { x0: S.base.x0, z0: S.base.z0 }");
  const mC = await place(geo.x0 + 300, geo.z0 + 300, 0), mN = await place(geo.x0 + 300, geo.z0 + 500, 0), mE = await place(geo.x0 + 500, geo.z0 + 300, 90), mSW = await place(geo.x0 + 150, geo.z0 + 120, 217);
  const near = (a, b) => Math.abs(a - b) < 0.6;
  check("the small map is the whole level, north up and east right: the camera at the middle, 200 m north, 200 m east and in the south-west is drawn there", near(mC.cam.x, 90) && near(mC.cam.y, 90) && near(mN.cam.x, 90) && near(mN.cam.y, 30) && near(mE.cam.x, 150) && near(mE.cam.y, 90) && near(mSW.cam.x, 45) && near(mSW.cam.y, 144),
    JSON.stringify([mC.cam, mN.cam, mE.cam, mSW.cam]));
  check("the camera's dot is drawn on it (teal), over the ground's picture", mSW.dot[0] < 140 && mSW.dot[1] > 170 && mSW.dot[2] > 160 && mSW.corner[3] === 255 && !(mSW.corner[1] > 170 && mSW.corner[0] < 140), JSON.stringify([mSW.dot, mSW.corner]));
  check("the readout says where the camera is and where it looks", new RegExp(`^Position x ${Math.round(geo.x0 + 150)}, z ${Math.round(geo.z0 + 120)} Height 60 m above the ground Looking 217 SW Speed \\d+ m/s$`).test(mSW.read), mSW.read);
  const st0 = await state(), c0 = await cam();
  for (const [fx, fy] of [[0.5, 0.5], [0.2, 0.2], [0.8, 0.7]]) { const x = mSW.rect[0] + mSW.rect[2] * fx, y = mSW.rect[1] + mSW.rect[3] * fy; await page.mouse.click(x, y); await page.mouse.dblclick(x, y); await page.mouse.move(x, y); await page.mouse.down(); await page.mouse.move(x + 30, y + 20, { steps: 3 }); await page.mouse.up(); }
  await frames(); const c1 = await cam();
  check("the small map is not a control: clicks and drags on it move nothing and change nothing", mSW.events === "none" && JSON.stringify(c0) === JSON.stringify(c1) && (await state()) === st0 && (await isOpen()));
  if (SHOTS) await h.shot("p3d-panel-1366");

  await page.keyboard.press("Escape"); await wait(250); await page.mouse.move(5, 300);
  const back = await helpNow(), col1 = await col();
  check("back on the map the column is exactly as it was: the same tab, the same panel, its help still open with the map's hints, the ? live", col1 === col0 && back.on && back.seen && SELECT_HELP.test(back.text) && !back.inert && back.opacity === 1 && back.reach && (await page.evaluate(() => document.getElementById("p3d-panel").hidden && document.querySelector(".p3d-head").hidden)), JSON.stringify(back));
  d = diff(r0, await rects());
  check("and no control moved", d.length === 0, d.slice(0, 4).join("; "));
  await page.mouse.click(...(await helpAt())); const shut = await helpNow();
  check("the ? shuts the help again", !shut.on && !shut.seen);

  // the Objects tab, scrolled down, a section of it as it is: 3D and back
  await page.click("#tab-objects"); await wait(300);
  await page.evaluate(() => { const o = document.getElementById("objects-body"); o.scrollTop = 260; }); await wait(100); await blur();
  const colA = await col(), topA = await page.evaluate(() => document.getElementById("objects-body").scrollTop);
  await page.click(THREE); await frames(); await wait(300);
  const nosel = await page.evaluate(() => document.querySelector("#p3d-panel .p3d-sel").hidden);
  await page.click(TWO); await wait(300);
  check("the Objects tab scrolled down, then 3D and back: the same tab at the same scroll, its list untouched; with nothing selected the panel has no Selected line", topA > 100 && (await col()) === colA && nosel, String(topA));
  await page.click("#tab-tool"); await wait(200);
}
// 900 wide: the column is as wide as ever, the panel in it, its controls reached by scrolling the panel
{
  await h.size(900, 600); await wait(200);
  await page.click(THREE); await frames(); await wait(200);
  const n = await page.evaluate(() => { const p = document.getElementById("p3d-panel"), r = p.getBoundingClientRect(), k = p.querySelector(".p3d-keys"), vis = (e) => { const q = e.getBoundingClientRect(); return q.top >= r.top && q.bottom <= r.bottom + 0.5; };
    const before = { map: vis(p.querySelector(".p3d-mini")), sws: [...p.querySelectorAll(".p3d-sw")].every(vis), keys: vis(k) };
    p.scrollTop = p.scrollHeight; const after = { keys: vis(k) };
    const out = { w: r.width, h: r.height, inWindow: r.right <= innerWidth && r.bottom <= innerHeight, scrolls: p.scrollHeight > p.clientHeight, overflow: getComputedStyle(p).overflowY, before, after, view: document.getElementById("viewport").getBoundingClientRect().width };
    p.scrollTop = 0; return out; });
  check("900 wide: the panel fills the side column, the small map and the switches in sight, and the controls list is reached by scrolling the panel", n.w >= 300 && n.inWindow && n.before.map && n.before.sws && (n.before.keys || (n.scrolls && n.overflow === "auto" && n.after.keys)) && n.view > 400, JSON.stringify(n));
  if (SHOTS) await h.shot("p3d-panel-900");
  await page.click(TWO); await wait(200);
  await h.size(1366, 768); await wait(200);
}

// =================================================================== 9. what only works on the map is off in 3D
{
  await E("a.setTool('select'); a.select(arg); a.app.view.fit();", PUZZLE); await wait(300);
  await page.keyboard.press("ArrowRight"); await wait(250); await blur();       // something to undo: Undo is live on the map
  await h.settle(); await wait(900);
  const OFF = await P("return p3.OFF");
  const offNow = (OFF) => page.evaluate((OFF) => OFF.map(([q, how]) => { const all = [...document.querySelectorAll(q)]; return { q, how, n: all.length, inert: all.every((e) => e.hasAttribute("inert")), mark: all.map((e) => e.getAttribute("data-p3d-off")).join(","),
    opacity: all.map((e) => +getComputedStyle(e).opacity).join(","), disabled: all.map((e) => !!e.disabled).join(","), rect: all.map((e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].join(" "); }).join(","),
    shows: all.map((e) => { const r = e.getBoundingClientRect(); if (!r.width || !r.height) return "none"; const t = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return t && (t === e || e.contains(t)) ? "seen" : "covered"; }).join(",") }; }), OFF);
  const LIVE = ["#mb-level", '#menubar [data-cmd="save"]', '#menubar [data-cmd="importworld"]', '#menubar [data-cmd="exportworld"]', "#mb-site", "#mb-game", '#menubar [data-cmd="build"]', "#p3d-switch"];
  const liveNow = () => page.evaluate((LIVE) => LIVE.map((q) => { const e = document.querySelector(q), r = e.getBoundingClientRect(), t = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return { q, ok: !e.closest("[inert]") && !e.closest("[data-p3d-off]") && +getComputedStyle(e).opacity === 1 && !!t && (t === e || e.contains(t)), disabled: !!e.disabled, rect: [r.left, r.top, r.width, r.height].join(" ") }; }), LIVE);
  // every Tab stop of the page, in order
  const tabStops = async () => { await blur(); const out = []; for (let k = 0; k < 90; k++) { await page.keyboard.press("Tab"); const t = await page.evaluate(() => { const a = document.activeElement; if (!a || a === document.body) return null; return { id: a.id || a.dataset.cmd || a.dataset.tool || a.dataset.sw || a.dataset.tab || a.className, off: !!a.closest("[data-p3d-off], #toolbar, #options-body, #objects-body, #side-tabs, #side-help, #layers, #status") || ["undo", "redo", "fit"].includes(a.dataset.cmd) || a.id === "checks" || a.id === "layers-btn" }; });
    if (!t) continue; if (out.length && out[0].id === t.id) break; out.push(t); } await blur(); return out; };
  await page.evaluate(async () => { const a = await import("/static/js/app.js"); a.app.setLayersOpen(true); }); await wait(150);   // the Layers drawer open on the map
  const a0 = await offNow(OFF), l0 = await liveNow(), t0 = await tabStops(), r0 = await rects(), st0 = await state();
  check("on the map nothing is switched off: none of them inert or greyed, and Tab reaches the tools, Undo, Fit and the side column", a0.every((a) => a.n >= 1 && !a.inert && /^(,)*$/.test(a.mark) && a.opacity.split(",").every((o) => o === "1")) && t0.filter((t) => t.off).length >= 15 && l0.every((l) => l.ok),
    JSON.stringify([a0.filter((a) => a.inert || !a.n).map((a) => a.q), t0.filter((t) => t.off).length]));
  await page.click(THREE); await frames(); await wait(250); await page.mouse.move(5, 300);
  const a1 = await offNow(OFF), l1 = await liveNow(), t1 = await tabStops(), r1 = await rects();
  for (const a of a1) {
    const grey = a.how === "grey";
    check(`in 3D ${a.q} is switched off: inert, ${grey ? "greyed (opacity 0.32) where it was" : "under the view or its panel"}`, a.n >= 1 && a.inert && a.mark.split(",").every((m) => m === a.how)
      && (grey ? a.opacity.split(",").every((o) => Math.abs(+o - 0.32) < 0.001) && a.shows.split(",").every((x) => x !== "seen") : a.shows.split(",").every((x) => x !== "seen")) && a.rect === a0.find((b) => b.q === a.q).rect && a.disabled === a0.find((b) => b.q === a.q).disabled, JSON.stringify(a));
  }
  check(`in 3D Tab reaches none of them (${t1.length} stops: ${t1.map((t) => t.id).join(", ")})`, t1.length >= 8 && t1.every((t) => !t.off) && ["mb-level", "save", "build", "p3d-switch", "pile", "riders", "north", "reset"].every((id) => t1.some((t) => t.id === id)), JSON.stringify(t1.filter((t) => t.off)));
  check("what works in 3D stays live and in sight: the Level, Site and Game menus, Save, Import, Export, Build, the 2D / 3D button", l1.every((l) => l.ok) && JSON.stringify(l1) === JSON.stringify(l0), JSON.stringify(l1.filter((l) => !l.ok)));
  // a pointer on each greyed control, and the keys of the map's tools, undo and Fit
  for (const a of a1.filter((a) => a.how === "grey")) for (const r of a.rect.split(",")) { const [x, y, w2, h2] = r.split(" ").map(Number); await page.mouse.click(x + w2 / 2, y + h2 / 2); }
  for (const k of ["Control+z", "Control+y", "f", "k", "l", "o", "b", "t", "Delete"]) await page.keyboard.press(k);
  await wait(300);
  const quiet = await page.evaluate(() => !document.querySelector(".ctx-menu, .dd-menu:not([hidden]), .picker") && document.getElementById("modal").classList.contains("hidden") && !document.getElementById("layers").hidden);
  check("clicks on every greyed control and the map's keys (undo, redo, Fit, Validation, Layers, Objects, tools, Delete) do nothing in 3D: the Layers drawer stays open under the view", (await state()) === st0 && quiet && (await isOpen()), JSON.stringify([quiet, await page.evaluate(() => document.getElementById("layers").hidden)]));
  // a menu still opens in 3D, and closes
  await page.click("#mb-level"); await wait(150);
  const menu = await page.evaluate(() => !document.getElementById("m-level").hidden && [...document.querySelectorAll("#m-level [role=menuitem]:not([hidden])")].every((b) => !b.closest("[inert]")));
  await page.keyboard.press("Escape"); await wait(150);
  check("the Level menu opens in 3D with its items live, and Esc shuts the menu, not the view", menu && (await page.evaluate(() => document.getElementById("m-level").hidden)) && (await isOpen()));
  let d = diff(r0, r1);
  check(`switching them off moves, resizes and hides nothing (${Object.keys(r1).length} rectangles)`, d.length === 0, d.slice(0, 4).join("; "));
  if (SHOTS) await h.shot("p3d-controls-greyed-1366");
  await page.click(TWO); await wait(250); await page.mouse.move(5, 300);
  await h.settle(); await wait(900);
  const a2 = await offNow(OFF), l2 = await liveNow(), t2 = await tabStops();
  check("back on the map every one of them is as it was: not inert, not greyed, the same Tab stops, Undo live again, the level untouched", JSON.stringify(a2) === JSON.stringify(a0) && JSON.stringify(l2) === JSON.stringify(l0) && JSON.stringify(t2) === JSON.stringify(t0) && noView(await state()) === noView(st0)
    && (await page.evaluate(() => document.querySelectorAll("[data-p3d-off]").length === 0 && !document.querySelector('[data-cmd="undo"]').disabled)), JSON.stringify([a2.filter((a, k) => JSON.stringify(a) !== JSON.stringify(a0[k])), a0.filter((a, k) => JSON.stringify(a) !== JSON.stringify(a2[k])), JSON.stringify(l2) === JSON.stringify(l0), t0.map((t) => t.id).join(" "), t2.map((t) => t.id).join(" ")]));
  d = diff(r0, await rects());
  check("and nothing moved", d.length === 0, d.slice(0, 4).join("; "));
  await page.click('[data-cmd="undo"]'); await wait(300);
  check("Undo works again on the map", (await E("return window.__editor.history.canUndo")) === false);
  await page.evaluate(async () => { const a = await import("/static/js/app.js"); a.app.setLayersOpen(false); });
  await E("window.__editor.history.clear(); S.dirty = false;");
}

// =================================================================== 10. buildings near the camera, piece by piece
{
  const B = await E("const o = S.base.meta.objects.filter((o) => o.kind === 'building' && !s.isUnplaced(o.id)).sort((a, b) => b.pieces - a.pieces)[0]; return { id: o.id, name: o.name, pieces: o.pieces }");
  await E("a.setTool('select'); a.select(arg);", B.id); await wait(250);
  const g0 = pieceGets.length;
  await page.click(THREE); await frames();
  await page.waitForFunction(() => window.__preview3d.viewer && window.__preview3d.viewer.pieceCount > 0, null, { timeout: 15000 }).catch(() => {});
  await frames();
  const near = await P(`const v = p3.viewer, P = p3.pieces, i = v.info(), b = v.buildings.find((b) => b.id === arg), o = v.snap.objects.find((o) => o.id === arg);
    // every piece's middle against its building's footprint box (the box the far view draws), in the building's own frame
    let out = 0, n = 0, low = 1e9, high = -1e9;
    for (const q of v.snap.objects) { const r = q.kind === "building" && P.buildings[q.id]; if (!r) continue; const c = Math.cos(q.yaw * Math.PI / 180), s = Math.sin(q.yaw * Math.PI / 180), t = (q.yaw - q.byaw) * Math.PI / 180, ct = Math.cos(t), st = Math.sin(t);
      for (let k = r[0]; k < r[0] + r[1]; k++) { const e = P.ctr[k * 3], u = P.ctr[k * 3 + 1], nn = P.ctr[k * 3 + 2], dx = ct * e + st * nn, dz = -st * e + ct * nn, lx = c * dx - s * dz, lz = s * dx + c * dz; n++;
        if (Math.abs(lx) > q.hx + 0.5 || Math.abs(lz) > q.hz + 0.5) out++; low = Math.min(low, u); high = Math.max(high, u - q.h); } }
    return { near: i.near, pieces: i.pieces, lines: i.lines, bytes: P.bytes, ms: P.ms, all: P.n, buildings: Object.keys(P.buildings).length, own: b.pn / 24, box: b.hn / 2, placed: v.buildings.length, withPieces: v.buildings.filter((b) => b.pn).length, n, out, low, high, piecesMs: v.piecesMs };`, B.id);
  check(`the buildings' pieces come from the editor in one read (GET /api/base/pieces.bin, ${near.bytes} bytes, ${Math.round(near.ms)} ms; made into lines in ${Math.round(near.piecesMs)} ms)`, pieceGets.length - g0 <= 1 && pieceGets.length >= 1 && pieceGets.every((m) => m === "GET") && near.bytes > 1000 && near.all === near.pieces, JSON.stringify(pieceGets));
  check(`close to ${B.name}, it is drawn from its own pieces (${near.own} boxes in the place of 1), as are the other buildings within 170 m (${near.near} of ${near.placed})`, near.near >= 1 && near.own > 20 && near.box === 12 && near.withPieces === near.placed && near.lines > 1000, JSON.stringify(near));
  check(`every piece stands inside its building's footprint (${near.n} pieces of ${near.buildings} buildings), none more than 5 m under the ground at the building's place`, near.n === near.all && near.out === 0 && near.low > -5 && near.high < 3, JSON.stringify([near.out, near.low, near.high]));
  const fr = () => P("const v = p3.viewer, gl = v.gl, px = new Uint8Array(4), t = []; for (let k = 0; k < 9; k++) { const t0 = performance.now(); v.draw(); gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); t.push(performance.now() - t0); } t.sort((a, b) => a - b); return { ms: t[4], lines: v.segs, near: v.near };");
  const f1 = await fr();
  if (SHOTS) await h.shot("p3d-detail-near-building");
  // the same view with the pieces taken away: every building its one box
  await P("p3.viewer.setPieces(null)"); const f0 = await fr(); await P("p3.viewer.setPieces(p3.pieces)");
  // far off and high: no building is near, all are boxes
  await P("const n = p3.viewer.nav; n.setView({ x: n.world.x0 + 300, y: n.world.hmax + 900, z: n.world.z0 + 300, yaw: 0, pitch: -89 }); p3.viewer.dirty = true;"); await frames();
  const f2 = await fr();
  check("from far off every building is its one box again", f2.near === 0 && f2.lines < f1.lines && f1.near >= 1, JSON.stringify([f1, f2]));
  console.log("PIECES " + JSON.stringify({ bytes: near.bytes, fetch_ms: Math.round(near.ms), build_ms: Math.round(near.piecesMs), pieces: near.all, buildings: near.buildings, near_frame_ms: +f1.ms.toFixed(1), near_lines: f1.lines, near_buildings: f1.near, same_view_boxes_frame_ms: +f0.ms.toFixed(1), boxes_lines: f0.lines, far_frame_ms: +f2.ms.toFixed(1) }));
  // a second opening asks for nothing more
  await page.keyboard.press("Escape"); await wait(150);
  const g1 = pieceGets.length; await page.click(THREE); await frames();
  const again = await P("return p3.viewer.pieceCount");
  check("a second opening reads nothing more and has the pieces at once", pieceGets.length === g1 && again === near.all);
  await page.keyboard.press("Escape"); await wait(150);
  await E("a.select(null)");
}

// =================================================================== 7. how long opening takes; the picture is not empty
const times = [];
for (const level of [LEVEL, "compass-test"]) {
  await h.open(level);
  for (let k = 0; k < 3; k++) {
    await page.click(THREE); await frames();
    const r = await P(`const v = p3.viewer, gl = v.gl, n = 24, px = new Uint8Array(4), seen = new Set(); v.draw();
      for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) { gl.readPixels(Math.floor((i + 0.5) * gl.canvas.width / n), Math.floor((j + 0.5) * gl.canvas.height / n), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); seen.add(px[0] >> 3 << 10 | px[1] >> 3 << 5 | px[2] >> 3); }
      return { ms: p3.entry.ms, colours: seen.size, tris: v.tris, frame: v.frameMs, lost: gl.isContextLost(), canvases: document.querySelectorAll("canvas.p3d-gl").length };`);
    times.push([level, k, r]);
    await page.keyboard.press("Escape"); await wait(120);
  }
}
const slow = Math.max(...times.map((t) => t[2].ms.total));
check(`opening 3D takes well under 2 seconds here (worst of ${times.length} openings of two levels)`, slow < 1000, times.map(([l, k, r]) => `${l} #${k + 1}: ${r.ms.total.toFixed(0)} ms`).join(", "));
check("each opening draws a picture of many colours and tens of thousands of triangles", times.every((t) => t[2].colours > 12 && t[2].tris > 50000 && !t[2].lost && t[2].canvases === 1), times.map((t) => `${t[2].colours} colours, ${t[2].tris} triangles`).join("; "));
const left = await page.evaluate(() => ({ canvases: document.querySelectorAll("canvas.p3d-gl, canvas.p3d-over").length, hidden: document.getElementById("p3d").hidden, viewer: window.__preview3d.viewer }));
check("leaving 3D takes its canvases out of the page and drops the view", left.canvases === 0 && left.hidden && left.viewer === null, JSON.stringify(left));
console.log("TIMES " + JSON.stringify(times.map(([l, k, r]) => ({ level: l, n: k + 1, ...Object.fromEntries(Object.entries(r.ms).map(([a, b]) => [a, Math.round(b * 10) / 10])), frame_ms: Math.round(r.frame * 10) / 10 }))));

// =================================================================== 6. without WebGL
{
  const ctx2 = await h.browser.newContext({ viewport: { width: 1366, height: 768 } }), p2 = await ctx2.newPage(), errs = [];
  p2.on("pageerror", (e) => errs.push(e.message)); p2.on("console", (m) => { if (m.type() === "error" && !/404/.test(m.text())) errs.push(m.text()); });
  await p2.route(/\/api\/levels?\/.*/, (r) => r.request().method() === "GET" ? r.continue() : r.fulfill({ status: 200, contentType: "application/json", body: '{"ok":true}' }));
  await p2.addInitScript(() => { const real = HTMLCanvasElement.prototype.getContext; HTMLCanvasElement.prototype.getContext = function (kind, ...rest) { return /webgl/i.test(kind) ? null : real.call(this, kind, ...rest); }; });
  await p2.goto(BASE + "/editor"); await p2.evaluate((n) => localStorage.setItem("scrapedit.level", n), LEVEL); await p2.goto(BASE + "/editor");
  await p2.waitForFunction(() => window.__editor && window.__editor.isSettled(), null, { timeout: 60000 }); await p2.waitForTimeout(600);
  const snap = () => p2.evaluate(() => { const o = {}; for (const b of document.querySelectorAll("#menubar button, #toolbar .tool, #p3d-switch, #layers-btn")) { const r = b.getBoundingClientRect(); if (r.width) o[b.id || b.dataset.cmd || b.dataset.tool || b.textContent] = [r.left, r.top, r.width, r.height]; } return o; });
  const r0 = await snap(), v0 = await p2.evaluate(() => JSON.stringify(window.__editor.S.view));
  await p2.click(THREE); await p2.waitForTimeout(300);
  const got = await p2.evaluate(() => { const n = document.getElementById("p3d-note"), r = n.getBoundingClientRect(), v = document.getElementById("viewport").getBoundingClientRect();
    return { text: n.textContent, shown: !n.hidden && r.width > 0, inMap: r.left >= v.left && r.right <= v.right && r.top >= v.top && r.bottom <= v.bottom, role: n.getAttribute("role"), open: window.__preview3d.isOpen(), shell: document.getElementById("p3d").hidden,
      pressed: document.getElementById("p3d-switch").getAttribute("aria-pressed") + " " + document.getElementById("p3d-switch").textContent, inert: document.querySelectorAll("[inert], [data-p3d-off]").length > 0 || !document.getElementById("p3d-panel").hidden, view: JSON.stringify(window.__editor.S.view) }; });
  check("without WebGL, 3D says so in the map's place", got.shown && got.inMap && got.role === "status" && /^3D preview is not available here: .+\.$/.test(got.text), JSON.stringify(got));
  check("and the map stays: the button still says 3D and is not pressed, the tools usable, the map's place unchanged, no control moved, no error", !got.open && got.shell && got.pressed === "false 3D" && !got.inert && got.view === v0 && diff(r0, await snap()).length === 0 && errs.length === 0, errs.join(" | ") || JSON.stringify(got));
  if (SHOTS) await p2.screenshot({ path: `${OUT}/p3d-no-webgl-1366.png` });
  await p2.keyboard.press("d"); await p2.waitForTimeout(200);
  await p2.keyboard.press("b"); await p2.waitForTimeout(200);
  const still = await p2.evaluate(() => ({ tool: window.__editor.S.tool, open: window.__preview3d.isOpen() }));
  check("the editor goes on working after it (B switches to Sculpt)", still.tool === "sculpt" && !still.open, JSON.stringify(still));
  await ctx2.close();
}
await h.finish(`${OUT}/p3d-checks.txt`);
