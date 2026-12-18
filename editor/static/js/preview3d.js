// SPDX-License-Identifier: GPL-3.0-or-later
// The 3D preview: the open level as the page has it now (the composed ground with unsaved edits, what is placed, the
// base and its north arrow), flown over in place of the 2D map. A preview, and looking only: nothing can be selected,
// moved or changed in it, and it reads the level without writing to it. It is the editor's own picture of the
// editor's own ground data, not a picture of how the game draws anything.
//
// The page loads this file beside main.js; it adds nothing to the other scripts. The 2D | 3D switch at the map's bottom
// right (or D to open, Esc to go back) switches between the map and the view, and the place is kept: 3D opens close in on what was at the middle of the
// map, or on the selected object; going back centres the map, zoomed in, on what the view was looking at.
import { N, ROAD_DEFAULTS } from "./compose.js";
import { S, on, baseAt, startAt, isUnplaced, riderCells, ridersReleased } from "./state.js";
import { app } from "./app.js";
import { menuOpen } from "./menu.js";
import { closePicker } from "./picker.js";
import { el } from "./ui.js";
import { Viewer, webglMissing } from "./preview3d/viewer.js";
import { roadMask, MARK_H } from "./preview3d/scene.js";
import { exitScale } from "./preview3d/nav.js";

export const TEXT = {
  group: "Map view",
  two: "2D", twoName: "2D map", twoTitle: "2D map: where the level is edited (Esc)",
  three: "3D", threeName: "3D preview", threeTitle: "3D preview: fly over this level's ground. Looking only, nothing is changed there (D)",
  name: "3D preview",
  tag: "3D preview",
  what: "The editor's own picture of this level's ground. Looking only: nothing is selected or changed here.",
  missing: (why) => `3D preview is not available here: ${why}.`,
  keys: [["Drag", "look"], ["W A S D / arrows", "move level"], ["Wheel", "height (Q E)"], ["Shift", "fast"], ["- =", "speed"], ["M", "W = north"],
    ["R", "reset"], ["1", "scrap piles"], ["X", "scrap on buildings"], ["Esc", "back to the map"]],
};

let viewer = null, shell = null, b2 = null, b3 = null, note = null, read = null, say = null, noteTimer = 0, reloadTimer = 0, entry = null;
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
    if (bo.kind === "building") Object.assign(o, { hx: bo.hx, hz: bo.hz, h: bo.top || 3, riders: ridersReleased(p) ? null : riderCells(bo.id) });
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
  document.getElementById("toolbar").toggleAttribute("inert", open);   // the editing tools: dimmed, and not to be reached
  shell.hidden = !open;
  b2.setAttribute("aria-pressed", String(!open)); b3.setAttribute("aria-pressed", String(open));
}
export function open() {
  if (viewer || !S.level || !S.terrain) return false;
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
  mark(true);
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

function status(i) {
  const n = (v) => (Number.isFinite(v) ? v.toFixed(0) : "-");
  read.textContent = `x ${n(i.x)}  z ${n(i.z)}   ${Number.isFinite(i.above) ? `${n(i.above)} m above the ground` : "off the map"}   looking ${String(i.heading).padStart(3, "0")} ${i.point}`
    + `   ${n(i.speed)} m/s${i.fast ? " (Shift)" : ""}${i.mode === "map" ? "   keys: W north, D east" : ""}`;
  say.textContent = i.note || "";
}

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
// An object chosen in the side column while the view is open: the view goes to it.
function selected() {
  if (!viewer) return;
  if (viewer.select(S.selection || null)) viewer.frameThing(S.selection);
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
  b2 = el("button", { type: "button", "aria-pressed": "true", "aria-label": TEXT.twoName, title: TEXT.twoTitle, "aria-keyshortcuts": "Escape", onclick: () => { close(); } }, TEXT.two);
  b3 = el("button", { type: "button", "aria-pressed": "false", "aria-label": TEXT.threeName, title: TEXT.threeTitle, "aria-keyshortcuts": "D", onclick: () => { open(); } }, TEXT.three);
  const sw = el("div", { id: "p3d-switch", class: "p3d-switch", role: "group", "aria-label": TEXT.group }, b2, b3);
  read = el("div", { class: "p3d-read", "aria-hidden": "true" });
  say = el("div", { class: "p3d-say", role: "status" });
  shell = el("section", { id: "p3d", class: "p3d", "aria-label": TEXT.name, hidden: true },
    el("div", { class: "p3d-tag" }, el("b", {}, TEXT.tag), el("span", {}, TEXT.what)),
    read,
    el("div", { class: "p3d-foot" }, say, el("div", { class: "p3d-keys" }, ...TEXT.keys.map(([k, what]) => el("span", {}, el("b", {}, k), " " + what)))));
  note = el("div", { id: "p3d-note", class: "p3d-note", role: "status", hidden: true, title: "Click to close", onclick: () => { note.hidden = true; } });
  vp.append(shell, note, sw);
  window.addEventListener("keydown", keydown, true);
  window.addEventListener("keyup", keyup, true);
  on("height", reload); on("objects", reload); on("history", reload);
  on("selection", selected);
  window.__preview3d = { open, close, toggle, isOpen, snapshot, TEXT, get viewer() { return viewer; }, get entry() { return entry; } };   // for scripted checks
}
setup();
