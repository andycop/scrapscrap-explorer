// SPDX-License-Identifier: GPL-3.0-or-later
// The 3D preview: the open level as the page has it now (the composed ground with unsaved edits, what is placed, the
// base and its north arrow), flown over in place of the 2D map. A preview, and looking only: nothing can be selected,
// moved or changed in it, and it reads the level without writing to it. It is the editor's own picture of the
// editor's own ground data, not a picture of how the game draws anything.
//
// The page loads this file beside main.js; it adds nothing to the other scripts. One button at the map's bottom
// right (or D to open, Esc to go back) flips between the map and the view, a click anywhere on it, and the place is
// kept: 3D opens close in on what was at the middle of the map, or on the selected object; going back centres the
// map, zoomed in, on what the view was looking at.
//
// While the view shows, the side column shows the view's own panel (preview3d/panel.js) in the place of the map's
// tabs, which stay as they are underneath and come back untouched; and every control of the page that only works on
// the map (OFF, below) is switched off: greyed where it can be seen, and out of reach of the pointer and the keys.
import { N, ROAD_DEFAULTS } from "./compose.js";
import { S, on, baseAt, startAt, isUnplaced, riderCells, ridersReleased } from "./state.js";
import { app, stopStroke } from "./app.js";
import { menuOpen } from "./menu.js";
import { closePicker } from "./picker.js";
import { api } from "./api.js";
import { el } from "./ui.js";
import { Viewer, webglMissing } from "./preview3d/viewer.js";
import { roadMask, parsePieces, things, MARK_H } from "./preview3d/scene.js";
import { makePanel } from "./preview3d/panel.js";
import { exitScale } from "./preview3d/nav.js";

export const TEXT = {
  // the one button: it names the view a click goes to
  to3: "3D", to3Name: "Switch to 3D preview", to3Title: "Switch to 3D preview (D)",
  to2: "2D", to2Name: "Switch to the 2D map", to2Title: "Switch to the 2D map (Esc)",
  name: "3D preview",
  tag: "3D preview",
  what: "The editor's own picture of this level's ground. Looking only: nothing is selected or changed here.",
  missing: (why) => `3D preview is not available here: ${why}.`,
  miniName: "A small map of the level, north up, with where the camera is and where it looks",
  read: { sel: "Selected", pos: "Position", above: "Height", look: "Looking", speed: "Speed" },
  // the view's switches: buttons of the panel, each with its key (state: it is on or off)
  switchesTitle: "View",
  switches: [{ id: "pile", key: "1", label: "Scrap piles", title: "Show the scrap piles (the editor's estimate)", state: true },
    { id: "riders", key: "X", label: "Riding scrap", title: "Show the scrap riding on buildings", state: true },
    { id: "north", key: "M", label: "W = north", title: "W goes north and D east, as on the map, whatever the view", state: true },
    { id: "reset", key: "R", label: "Reset view", title: "Back to the view as it opened" }],
  // the view's other controls: the one list of them
  keysTitle: "Controls",
  keys: [["Drag", "look"], ["W A S D / arrows", "move level"], ["Wheel", "height (Q E)"], ["Shift", "fast"], ["- =", "speed"], ["Esc / 2D button", "back to the map"]],
};

// What the page switches off while the view shows: each control (or group) that only works on the map. "grey": it
// stays in sight, dimmed; "under": the view or its panel covers it. All of them become inert: no click, no Tab stop,
// no key. Everything else of the page keeps working (the menus, Save, Import and Export, Build, the 2D / 3D button).
export const OFF = [["#toolbar", "grey"], ['#menubar [data-cmd="undo"]', "grey"], ['#menubar [data-cmd="redo"]', "grey"], ['#menubar [data-cmd="fit"]', "grey"],
  ["#checks", "grey"], ["#side-help", "grey"], ["#side-tabs", "under"], ["#options-body", "under"], ["#objects-body", "under"],
  ["#view", "under"], ["#layers-btn", "under"], ["#layers", "under"], ["#status", "under"]];

let viewer = null, shell = null, sw = null, note = null, panel = null, noteTimer = 0, reloadTimer = 0, entry = null, pieces = null, piecesAsked = null, switched = [];
export const isOpen = () => !!viewer;

// ---------------------------------------------------------------- the level as it is now, for the view
// Only reads. (state.js place() would add a placement to the level for an object that has none, so it is not used.)
export function snapshot() {
  const lv = S.level, x0 = S.base.x0, z0 = S.base.z0, objects = [];
  for (const bo of S.base.meta.objects) {
    if (isUnplaced(bo.id)) continue;
    const p = lv.objects[bo.id] || bo;
    const o = { id: bo.id, kind: bo.kind, name: p.name || bo.name || bo.id, x: +(p.x ?? bo.x), z: +(p.z ?? bo.z), yaw: +(p.yaw ?? bo.yaw ?? 0) };
    if (![o.x, o.z, o.yaw].every(Number.isFinite)) continue;
    if (bo.kind === "building") Object.assign(o, { hx: bo.hx, hz: bo.hz, h: bo.top || 3, riders: ridersReleased(p) ? null : riderCells(bo.id), bx: +bo.x, bz: +bo.z, byaw: +(bo.yaw ?? 0) });
    else if (bo.kind === "crane") { const pad = p.pad || bo.pad; o.pad = pad && Number.isFinite(+pad.x) && Number.isFinite(+pad.z) ? { x: +pad.x, z: +pad.z } : null; }
    else Object.assign(o, { hx: bo.radius || 1, hz: bo.radius || 1, h: MARK_H[bo.kind] || 2 });
    objects.push(o);
  }
  const roads = [];
  (lv.roads || []).forEach((r, k) => { const c = S.roads[k]; if (c && c.S) roads.push({ pts: c.S, hw: Math.max(r.width ?? ROAD_DEFAULTS.width, 0.5) / 2 }); });
  const b = baseAt(), sp = startAt(), pile = S.derived.pile;
  return { N, x0, z0, H: Float32Array.from(S.H), pile: pile ? Float32Array.from(pile) : null, road: roadMask(roads, N, x0, z0),
    base: { x: b.x, z: b.z, r: b.radius }, spawn: sp, objects, name: S.name };
}

// ---------------------------------------------------------------- in and out
function unavailable(why) {
  note.textContent = TEXT.missing(String(why).replace(/\.$/, ""));
  note.hidden = false;
  clearTimeout(noteTimer); noteTimer = setTimeout(() => { note.hidden = true; }, 12000);
}
function mark(open) {
  document.getElementById("app").classList.toggle("p3d-on", open);
  // the map's own controls: off while the view shows, and exactly as they were when the map is back
  if (open) {
    for (const [q, how] of OFF) for (const e of document.querySelectorAll(q)) {
      if (e.hasAttribute("data-p3d-off")) continue;
      switched.push([e, e.hasAttribute("inert")]);
      e.setAttribute("inert", ""); e.setAttribute("data-p3d-off", how);
    }
  } else {
    for (const [e, was] of switched) { if (!was) e.removeAttribute("inert"); e.removeAttribute("data-p3d-off"); }
    switched = [];
  }
  shell.hidden = !open;
  panel.box.style.top = document.getElementById("options-title").offsetHeight + "px";
  panel.box.hidden = panel.head.hidden = !open;
  if (open) panel.box.scrollTop = 0; else panel.forget();
  sw.setAttribute("aria-pressed", String(open));
  sw.setAttribute("aria-label", open ? TEXT.to2Name : TEXT.to3Name);
  sw.title = open ? TEXT.to2Title : TEXT.to3Title;
  sw.textContent = open ? TEXT.to2 : TEXT.to3;
}
// The buildings' own pieces, for the close view: one read of the base data (GET /api/base/pieces.bin), asked for the
// first time the view opens and kept for the page's life. Until it is here, and if it never comes, every building
// is its one box.
function wantPieces() {
  if (pieces) { viewer.setPieces(pieces); return; }
  if (piecesAsked) return;
  const t0 = performance.now();
  piecesAsked = api.pieces().then((buf) => {
    pieces = parsePieces(buf); pieces.bytes = buf.byteLength; pieces.ms = performance.now() - t0;
    if (viewer) viewer.setPieces(pieces);
  }).catch(() => { piecesAsked = null; });
}
export function open() {
  if (viewer || !S.level || !S.terrain) return false;
  stopStroke();                                         // a brush still held on the map ends its press
  const t0 = performance.now(), why = webglMissing();
  if (why) { unavailable(why); return false; }
  const t1 = performance.now();
  note.hidden = true;
  closePicker();
  shell.hidden = false;                                 // so the picture has its size when it is made
  let t2 = t1, t3 = t1;
  try {
    viewer = new Viewer(shell, { status, lost: (w) => { close(); unavailable(w); } });
    t2 = performance.now();
    const snap = snapshot();
    t3 = performance.now();
    viewer.load(snap);
  } catch (e) {
    if (viewer) viewer.dispose();
    viewer = null; shell.hidden = true;
    unavailable(e.message || e);
    return false;
  }
  const v = S.view, sel = S.selection;
  entry = { cx: v.cx, cz: v.cz, scale: v.scale, selection: sel || null, target: null };
  if (!(sel && viewer.select(sel) && viewer.frameThing(sel))) viewer.frameAt(v.cx, v.cz, app.view.w / v.scale);
  entry.target = viewer.nav.target();
  const st = viewer.selected && things(viewer.snap).find((t) => t.id === viewer.selected);
  panel.selected(st ? st.name : "");
  mark(true);
  wantPieces();
  if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();
  const t4 = performance.now();
  viewer.resize(); viewer.dirty = false; viewer.draw();   // the first picture now, not a frame later
  viewer.gl.finish();
  viewer.start();
  // how long opening took, in milliseconds: the WebGL check, the context and shaders, reading the level, the shapes, the first picture
  entry.ms = { check: t1 - t0, context: t2 - t1, snapshot: t3 - t2, ...viewer.timing, firstPicture: performance.now() - t4, total: performance.now() - t0 };
  return true;
}
export function close() {
  if (!viewer) return null;
  const t = viewer.nav.target(), { x0, z0 } = S.base;
  clearTimeout(reloadTimer);
  viewer.dispose(); viewer = null;
  mark(false);
  const x = Math.min(Math.max(t.x, x0), x0 + N), z = Math.min(Math.max(t.z, z0), z0 + N);
  app.view.centerOn(x, z, exitScale(app.view.w, t.dist));   // centerOn never zooms the map out
  return { x, z, from: t.from };
}
export const toggle = () => (viewer ? (close(), false) : open());

function status(i) { panel.update(i, viewer); }

// The level changed under an open view (the side column and the bar still work): show it as it is now, the camera
// staying where it is.
function reload() {
  if (!viewer) return;
  clearTimeout(reloadTimer);
  reloadTimer = setTimeout(() => {
    if (!viewer || !S.level) return;
    viewer.selected = S.selection || null;
    try { viewer.load(snapshot(), true); } catch (e) { close(); unavailable(e.message || e); }
  }, 250);
}
// ---------------------------------------------------------------- keys
// While the view is open the keyboard is the camera's. The editor's own shortcuts (tools, undo, delete, moving the
// selection) do not run; Ctrl+S still saves. Fields of the side column, an open window and an open menu keep their keys.
const elsewhere = (e) => /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName || "") || e.target.isContentEditable
  || !!document.querySelector(".modal:not(.hidden)") || menuOpen();
function keydown(e) {
  if (elsewhere(e)) return;
  const ctrl = e.ctrlKey || e.metaKey;
  if (!viewer) {                                        // on the map: D opens the view
    if (e.code === "KeyD" && !ctrl && !e.altKey && !e.shiftKey && !e.repeat && S.level) { e.preventDefault(); e.stopImmediatePropagation(); open(); }
    return;
  }
  if (ctrl && e.key.toLowerCase() === "s") return;
  if (e.key === "Tab" || (/^F\d+$/.test(e.key) && !e.shiftKey)) return;      // Shift+F10 is the editor's menu key
  if (e.key === "Enter" && e.target.closest && e.target.closest("button, a, summary, [role=menuitem], [role=tab]")) return;
  e.stopImmediatePropagation();
  if (ctrl || e.altKey) return;
  if (e.key === "Escape") { e.preventDefault(); close(); return; }
  if (viewer.keydown(e)) e.preventDefault();
}
function keyup(e) { if (viewer) viewer.keyup(e); }

// ---------------------------------------------------------------- set-up
function setup() {
  const vp = document.getElementById("viewport");
  if (!vp) return;
  sw = el("button", { id: "p3d-switch", class: "p3d-switch", type: "button", "aria-pressed": "false", "aria-label": TEXT.to3Name, title: TEXT.to3Title, "aria-keyshortcuts": "D Escape", onclick: () => { toggle(); } }, TEXT.to3);
  shell = el("section", { id: "p3d", class: "p3d", "aria-label": TEXT.name, hidden: true });
  // the view's panel, in the side column: its switches do what their keys do
  const act = (fn) => () => { if (viewer) { fn(viewer); viewer.status(); } };
  panel = makePanel(el, TEXT, { pile: act((v) => v.togglePile()), riders: act((v) => v.toggleRiders()), north: act((v) => v.toggleMode()), reset: act((v) => v.reset()) });
  document.getElementById("options-title").append(panel.head);
  document.getElementById("options").append(panel.box);
  note = el("div", { id: "p3d-note", class: "p3d-note", role: "status", hidden: true, title: "Click to close", onclick: () => { note.hidden = true; } });
  vp.append(shell, note, sw);
  window.addEventListener("keydown", keydown, true);
  window.addEventListener("keyup", keyup, true);
  on("height", reload); on("objects", reload); on("history", reload);
  window.__preview3d = { open, close, toggle, isOpen, snapshot, TEXT, OFF, get panel() { return panel; }, get pieces() { return pieces; }, get viewer() { return viewer; }, get entry() { return entry; } };   // for scripted checks
}
setup();
