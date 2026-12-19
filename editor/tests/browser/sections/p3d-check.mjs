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
//    same keys do change it on the map (so the comparison would notice). The tool strip is dimmed and inert. Ctrl+S
//    still saves. A change made from the top bar while 3D is open shows in the view.
// 6. Without WebGL: the words "3D preview is not available here: ..." in the map's place, the map stays, nothing moves.
// 7. Opening takes well under 2 seconds (software rendering).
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
const writes = [];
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
    const tag = document.querySelector(".p3d-tag b"), keys = document.querySelector(".p3d-keys"), tr = tag.getBoundingClientRect(), kr = keys.getBoundingClientRect(), q = document.getElementById("p3d-switch").getBoundingClientRect();
    const hit = document.elementFromPoint(q.left + q.width * 0.75, q.top + q.height / 2);
    return { same: [s.left - v.left, s.top - v.top, s.width - v.width, s.height - v.height, c.width - v.width, c.height - v.height].every((d) => Math.abs(d) < 0.01), tag: tag.textContent, tagUpper: getComputedStyle(tag).textTransform,
      tagIn: tr.left >= v.left && tr.right <= v.right && tr.top >= v.top && tr.width > 40, keys: keys.textContent, keysIn: kr.left >= v.left && kr.right <= v.right + 0.5 && kr.bottom <= v.bottom + 0.5 && kr.height > 10,
      keysClear: kr.right < q.left || kr.top > q.bottom || kr.bottom < q.top, switchOnTop: !!hit && !!hit.closest("#p3d-switch"),
      pressed: document.getElementById("p3d-switch").getAttribute("aria-pressed") + " " + document.getElementById("p3d-switch").textContent, what: document.querySelector(".p3d-tag span").textContent };
  });
  check(`${w} wide: 3D opens in the map's own rectangle`, open && inside.same);
  check(`${w} wide: it is labelled 3D PREVIEW, with its key legend, both inside the view and clear of the switch`, inside.tag === "3D preview" && inside.tagUpper === "uppercase" && inside.tagIn && inside.keysIn && inside.keysClear
    && /W A S D \/ arrows move level/.test(inside.keys) && /Wheel height/.test(inside.keys) && /1 scrap piles/.test(inside.keys) && /X scrap on buildings/.test(inside.keys) && /Esc back to the map/.test(inside.keys), JSON.stringify(inside));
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
// what is selected in the side column while 3D is open: the view goes to it (the side column still works)
{
  await E("a.select(arg)", CRANE); await frames();
  const t = await P("return p3.viewer.nav.target()"), at = await E("const p = S.level.objects[arg] || S.base.objById.get(arg); return { x: p.x, z: p.z }", CRANE);
  check("an object chosen in the side column while 3D is open: the view goes to it", t.x === at.x && t.z === at.z && (await P("return p3.viewer.selected")) === CRANE);
  if (SHOTS) await h.shot("p3d-selected-crane");
}
await page.keyboard.press("Escape"); await wait(150);
// a change from the top bar while 3D is open shows in the view; Ctrl+S still saves
await E("a.setTool('select'); a.select(arg)", PUZZLE); await wait(150);
await page.keyboard.press("Shift+ArrowRight"); await wait(250);                    // on the map: the terminal 10 m east
const moved = await E("return S.level.objects[arg].x", PUZZLE);
await page.click(THREE); await frames();
const seen1 = await P("return p3.viewer.snap.objects.find((o) => o.id === arg).x", PUZZLE);
const w1 = writes.length;
await page.keyboard.press("Control+s"); await wait(900);
check("Ctrl+S in 3D saves the level", writes.length > w1 && (await E("return S.dirty")) === false && (await isOpen()), writes.slice(w1).join(", "));
await page.click('[data-cmd="undo"]'); await wait(900); await frames();
const seen2 = await P("return p3.viewer.snap.objects.find((o) => o.id === arg).x", PUZZLE), undone = await E("return S.level.objects[arg].x", PUZZLE);
check("Undo on the top bar while 3D is open: the view shows the level as it is now", seen1 === moved && undone !== moved && seen2 === undone && (await isOpen()), `${seen1} ${moved} -> ${seen2} ${undone}`);
await page.keyboard.press("Escape"); await wait(150);
await E("window.__editor.history.clear(); S.dirty = false;");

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
      pressed: document.getElementById("p3d-switch").getAttribute("aria-pressed") + " " + document.getElementById("p3d-switch").textContent, inert: document.getElementById("toolbar").hasAttribute("inert"), view: JSON.stringify(window.__editor.S.view) }; });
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
