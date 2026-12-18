// SPDX-License-Identifier: GPL-3.0-or-later
// Moving and rotating placeable objects, with undo.
import { N } from "./compose.js";
import { S, emit, place, normYaw, isUnplaced, riderGrid, recountPour, economy, RIDERS_KEY, RIDERS_RELEASED, ridersReleased, baseAt } from "./state.js";
import { el, modal } from "./ui.js";
import { history, valueCmd } from "./history.js";
import { app, recompose, requestCompose, scheduleAnalysis, select } from "./app.js";
import { syncAddedCranes, CRANE_COST, padOf } from "./cranes.js";
import { footprintRadius } from "./analysis.js";

const clone = (v) => JSON.parse(JSON.stringify(v));

// With the experimental foundation "rest" a crane has a pad under its foot (compose.js cranePads): the ground follows it.
const craneHasPad = (bo) => bo.kind === "crane" && S.level.settings.foundation === "rest";

export function afterObjectChange(id, live = false) {
  const bo = S.base.objById.get(id);
  if (S.selection === id && isUnplaced(id)) select(null);                 // put away (or undone back to unplaced)
  if (bo.kind === "building" || craneHasPad(bo)) live ? requestCompose() : recompose();     // foundations follow the building
  else scheduleAnalysis();
  emit("objects");
  app.view.request();
}

export function snapshot(id) { return clone(place(id)); }

export function commitPlacement(id, before, label) {
  const bo = S.base.objById.get(id);
  const changes = bo.kind === "building" ? followRiders(id, before) : [];
  const after = clone(place(id));
  if (JSON.stringify(before) === JSON.stringify(after)) return;
  if (changes.length) { objectAndScrap(id, label || `Move ${bo.name}`, before, changes); return; }
  history.push(valueCmd(label || `Move ${bo.name}`, null, (v) => { S.level.objects[id] = v; afterObjectChange(id); }, before, after));
  afterObjectChange(id);
}

// Where an object may go: anywhere on the editor's map (held at its edge, where the map's picture and data end),
// except that a crane keeps out of the base radius (a crane rule). A value that is not a number keeps the current
// position. Returns the constrained position.
export function constrain(id, x, z) {
  const bo = S.base.objById.get(id), b = baseAt(), p = place(id), { x0, z0 } = S.base;
  if (!Number.isFinite(x)) x = p.x;
  if (!Number.isFinite(z)) z = p.z;
  const r = bo.kind === "building" ? Math.min(bo.hx, bo.hz) : 0;
  const m = bo.kind === "building" ? Math.max(bo.hx, bo.hz) * 0.5 : 1;
  x = Math.min(Math.max(x, x0 + m), x0 + N - m); z = Math.min(Math.max(z, z0 + m), z0 + N - m);
  const dx = x - b.x, dz = z - b.z, d = Math.hypot(dx, dz), need = b.radius + r + 0.01;
  if (bo.kind === "crane" && d < need) {                // only cranes keep out of the base (a crane rule)
    const ux = d > 1e-6 ? dx / d : 1, uz = d > 1e-6 ? dz / d : 0;
    x = b.x + ux * need; z = b.z + uz * need;
  }
  return [x, z];
}

export function setPosition(id, x, z, live) {
  const p = place(id);
  [p.x, p.z] = constrain(id, x, z);
  const bo = S.base.objById.get(id);
  if (bo.kind === "building") {          // a moved building carries its pad
    p.pad ||= { enabled: false, margin: 2, feather: 6, height: null };
    if (!p.pad.enabled) p.pad.enabled = true;
  }
  afterObjectChange(id, live);
}

export function setYaw(id, yaw, live) {
  const p = place(id);
  p.yaw = Math.round(normYaw(yaw) * 1000) / 1000;
  const bo = S.base.objById.get(id);
  if (bo.kind === "building") { p.pad ||= { enabled: false, margin: 2, feather: 6, height: null }; p.pad.enabled = true; }
  afterObjectChange(id, live);
}

// A crane's drop-off pad, in world x, z (stays put when the tower moves).
// A crane's unlock price (whole power cells 0 to 9,999 and RAM 0 to 99). Stored only when it differs from the
// default, so an untouched crane stays untouched.
export function setCraneCost(id, power, ram) {
  const p = place(id), int = (v, hi) => Math.min(hi, Math.max(0, Math.round(+v || 0)));
  const c = { power: int(power, 9999), ram: int(ram, 99) };
  if (c.power === CRANE_COST.power && c.ram === CRANE_COST.ram) delete p.cost; else p.cost = c;
  afterObjectChange(id);
}

export function setPad(id, x, z, live) {
  const { x0, z0 } = S.base;
  const p = place(id);
  p.pad = { x: Math.round(Math.min(Math.max(x, x0 + 0.5), x0 + N - 0.5) * 100) / 100, z: Math.round(Math.min(Math.max(z, z0 + 0.5), z0 + N - 0.5) * 100) / 100 };
  // back within 1 cm of a shipped pad: drop the field, so the builder keeps that crane exactly as shipped
  const bo = S.base.objById.get(id);
  if (!bo.added && Math.hypot(p.pad.x - bo.pad.x, p.pad.z - bo.pad.z) < 0.01) delete p.pad;
  afterObjectChange(id, live);
}

// Add a crane (cloning an original) or delete an added one, with undo.
export function addObject(id, placement, label) {
  const put = () => { S.level.objects[id] = clone(placement); syncAddedCranes(); afterObjectChange(id); };
  const del = () => { delete S.level.objects[id]; syncAddedCranes(); if (S.selection === id) select(null); afterCranesChanged(); };
  history.push({ label, undo: del, redo: put });
  put();
}
export function deleteObject(id) {
  const keep = clone(S.level.objects[id]), name = S.base.objById.get(id).name;
  const put = () => { S.level.objects[id] = clone(keep); syncAddedCranes(); afterObjectChange(id); };
  const del = () => { delete S.level.objects[id]; syncAddedCranes(); if (S.selection === id) select(null); afterCranesChanged(); };
  history.push({ label: `Delete ${name}`, undo: put, redo: del });
  del();
}
function afterCranesChanged() { S.level.settings.foundation === "rest" ? recompose() : scheduleAnalysis(); emit("objects"); app.view.request(); document.dispatchEvent(new CustomEvent("panel-refresh")); }

// ---- the loose scrap resting on a building
// Its pieces, or null when the server does not count them (then nothing below touches the scrap grid).
export function riderPieces(id) {
  const g = riderGrid(id);
  if (!g) return null;
  let n = 0; for (let q = 1; q < g.length; q += 2) n += g[q];
  return n;
}
// The scrap grid cells that count them with the building at a pose ({x, z, yaw}; the shipped pose when absent):
// [[k, pieces], ...]. Each shipped cell centre moves with the building the way the builder moves its pieces (turn
// about the shipped position, then shift); a cell that would land off the map stays where it was shipped.
const posed = (p) => p && !p.unplaced && !ridersReleased(p);           // a placed building whose scrap rides on it
function riderSpots(id, pose = null) {
  const g = riderGrid(id), bo = S.base.objById.get(id), { x0, z0 } = S.base, m = new Map();
  if (!g) return [];
  const a = pose ? (pose.yaw - bo.yaw) * Math.PI / 180 : 0, c = Math.cos(a), s = Math.sin(a);
  const tx = pose ? pose.x - bo.x : 0, tz = pose ? pose.z - bo.z : 0;
  for (let q = 0; q < g.length; q += 2) {
    let k = g[q];
    if (!(k >= 0 && k < N * N && g[q + 1] > 0)) continue;
    if (pose) {
      const dx = x0 + (k % N) + 0.5 - bo.x, dz = z0 + Math.floor(k / N) + 0.5 - bo.z;
      const i = Math.floor(bo.x + c * dx + s * dz + tx - x0), j = Math.floor(bo.z - s * dx + c * dz + tz - z0);
      if (i >= 0 && i < N && j >= 0 && j < N) k = j * N + i;
    }
    m.set(k, (m.get(k) || 0) + g[q + 1]);
  }
  return [...m];
}
// Where a placement's rider counts sit in the grid (riders_at; absent: the shipped pose).
const ridersAt = (p) => p.riders_at || null;
// Record that the counts sit under the building as it stands now (dropped back at the shipped pose).
function layRiders(id) {
  const p = place(id), bo = S.base.objById.get(id);
  if (Math.abs(p.x - bo.x) < 1e-3 && Math.abs(p.z - bo.z) < 1e-3 && Math.abs(normYaw(p.yaw - bo.yaw)) < 1e-3) delete p.riders_at;
  else p.riders_at = { x: p.x, z: p.z, yaw: p.yaw };
  return p.riders_at || null;
}
// Grid changes that take a subtraction (clamped at what is there) and an addition: [[k, delta], ...].
function gridMove(take, add) {
  const d = new Map();
  for (const [k, v] of take) d.set(k, -Math.min(v, S.pour[k]));
  for (const [k, v] of add) d.set(k, (d.get(k) || 0) + v);
  return [...d].filter(([, v]) => v !== 0);
}
// After a pose change of a building that carries its scrap: move the counts from where they were laid to under
// the building now and record riders_at in the placement. Returns the grid changes (not applied yet).
function followRiders(id, before) {
  const p = place(id);
  if (!riderGrid(id) || !posed(before) || !posed(p)) return [];
  if (before.x === p.x && before.z === p.z && before.yaw === p.yaw) return [];     // a pad edit: the counts stay
  const from = ridersAt(before);
  delete p.riders_at;
  const to = layRiders(id);
  if (JSON.stringify(from) === JSON.stringify(to)) return [];
  return gridMove(riderSpots(id, from), riderSpots(id, to));
}
// Scrap grid changes as a list [[k, delta], ...], applied or reversed.
function applyGrid(changes, sign) {
  for (const [k, d] of changes) S.pour[k] = Math.max(0, S.pour[k] + sign * d);
  recountPour(); S.pourTick = (S.pourTick || 0) + 1;
  scheduleAnalysis({ pour: true });
  app.view.invalidate("scrap");
}
// One undo step for an object change that also moves scrap in or out of the grid.
function objectAndScrap(id, label, before, changes) {
  const after = clone(place(id));
  const set = (v, sign) => { S.level.objects[id] = clone(v); if (changes.length) applyGrid(changes, sign); afterObjectChange(id); };
  history.push({ label, undo: () => set(before, -1), redo: () => set(after, 1) });
  if (changes.length) applyGrid(changes, 1);
  afterObjectChange(id);
}

// Put an object away: it leaves the map (the build leaves it out of the level) and waits in the Unplaced list,
// keeping its place. Added cranes are deleted instead. A building's resting scrap goes back into the pour budget,
// so Remaining goes up (only when the server counts it).
export function putAway(id) {
  const bo = S.base.objById.get(id);
  if (!bo || bo.added || isUnplaced(id)) return;
  const before = snapshot(id), p = place(id);
  const changes = bo.kind === "building" && !ridersReleased(p) ? gridMove(riderSpots(id, ridersAt(p)), []) : [];
  p.unplaced = true;
  delete p[RIDERS_KEY];
  delete p.riders_at;
  objectAndScrap(id, `Put away ${bo.name}`, before, changes);
  document.dispatchEvent(new CustomEvent("panel-refresh"));
}

// Place an unplaced object again: at x, z (a crane keeps its drop-off pad at the same offset), or where it was when
// x is null. One undo step. Selects it. A building comes back with its resting scrap when enough is still unpoured;
// otherwise the user chooses to place it without its scrap, or not at all.
export async function placeObject(id, x = null, z = null) {
  const bo = S.base.objById.get(id);
  if (!bo || !isUnplaced(id)) return;
  let loose = false;
  const need = bo.kind === "building" ? riderPieces(id) : null;
  if (need) {
    const left = Math.max(0, Math.floor(economy().remaining));
    if (left < need) {
      const body = el("div", { class: "install-box" },
        el("p", {}, `${bo.name} carries ${need.toLocaleString("en-US")} pieces of loose scrap, but only ${left.toLocaleString("en-US")} are not poured yet, ${(need - left).toLocaleString("en-US")} short.`),
        el("p", { class: "hint" }, "Without its scrap the building stands bare, and those pieces stay where the scrap pourer has them. Erase some scrap first to bring it back with its scrap."));
      const v = await modal(`Place ${bo.name}`, body, [["Cancel", null], ["Place it without its scrap", "bare", true]]);
      if (v !== "bare" || !isUnplaced(id)) return;
      loose = true;
    }
  }
  const before = snapshot(id), p = place(id);
  delete p.unplaced;
  if (loose) p[RIDERS_KEY] = RIDERS_RELEASED;
  if (x != null) {
    const pd = bo.kind === "crane" ? (p.pad || bo.pad) : null, ox = p.x, oz = p.z;
    setPosition(id, x, z);
    if (pd) setPad(id, pd.x + p.x - ox, pd.z + p.z - oz);
  }
  delete p.riders_at;
  const changes = need && !loose ? riderSpots(id, layRiders(id)) : [];
  objectAndScrap(id, `Place ${bo.name}${loose ? " without its scrap" : ""}`, before, changes);
  select(id);
}

// Move a placed object to x, z as a drag move does, in one undo step: a building takes its pad and its resting scrap
// with it; a crane keeps its drop-off pad at the same offset (as placing one does). The picker's "move here".
export function moveObject(id, x, z) {
  const bo = S.base.objById.get(id);
  if (!bo || isUnplaced(id)) return;
  const before = snapshot(id), p = place(id), ox = p.x, oz = p.z;
  const pd = bo.kind === "crane" ? { ...padOf(id) } : null;
  setPosition(id, x, z);
  if (pd) setPad(id, pd.x + p.x - ox, pd.z + p.z - oz);
  commitPlacement(id, before, `Move ${bo.name}`);
}

export function resetObject(id) {
  const before = snapshot(id), bo = S.base.objById.get(id);
  const p = { x: bo.x, z: bo.z, yaw: bo.yaw };
  if (bo.added) Object.assign(p, clone(place(id)), { x: bo.x, z: bo.z, yaw: bo.yaw });
  if (bo.kind === "building") p.pad = { enabled: false, margin: 2, feather: 6, height: null };
  if (ridersReleased(before)) p[RIDERS_KEY] = RIDERS_RELEASED;      // standing bare stays so: its scrap is poured elsewhere
  S.level.objects[id] = p;
  commitPlacement(id, before, `Reset ${bo.name}`);
}

export { footprintRadius };
