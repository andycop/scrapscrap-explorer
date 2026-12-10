// SPDX-License-Identifier: GPL-3.0-or-later
// Moving and rotating placeable objects, with undo.
import { N } from "./compose.js";
import { S, emit, place, normYaw } from "./state.js";
import { history, valueCmd } from "./history.js";
import { app, recompose, requestCompose, scheduleAnalysis, select } from "./app.js";
import { syncAddedCranes, CRANE_COST } from "./cranes.js";
import { footprintRadius } from "./analysis.js";

const clone = (v) => JSON.parse(JSON.stringify(v));

export function afterObjectChange(id, live = false) {
  const bo = S.base.objById.get(id);
  if (bo.kind === "building") live ? requestCompose() : recompose();     // foundations follow the building
  else scheduleAnalysis();
  emit("objects");
  app.view.request();
}

export function snapshot(id) { return clone(place(id)); }

export function commitPlacement(id, before, label) {
  const after = clone(place(id));
  if (JSON.stringify(before) === JSON.stringify(after)) return;
  const bo = S.base.objById.get(id);
  history.push(valueCmd(label || `Move ${bo.name}`, null, (v) => { S.level.objects[id] = v; afterObjectChange(id); }, before, after));
  afterObjectChange(id);
}

// Keep an object on the tile and out of the base radius. Returns the constrained position.
export function constrain(id, x, z) {
  const bo = S.base.objById.get(id), b = S.base.meta.base, { x0, z0 } = S.base;
  const r = bo.kind === "building" ? Math.min(bo.hx, bo.hz) : 0;
  const m = bo.kind === "building" ? Math.max(bo.hx, bo.hz) * 0.5 : 1;
  x = Math.min(Math.max(x, x0 + m), x0 + N - m); z = Math.min(Math.max(z, z0 + m), z0 + N - m);
  const dx = x - b.x, dz = z - b.z, d = Math.hypot(dx, dz), need = b.radius + r + 0.01;
  if (d < need) {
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
function afterCranesChanged() { scheduleAnalysis(); emit("objects"); app.view.request(); document.dispatchEvent(new CustomEvent("panel-refresh")); }

export function resetObject(id) {
  const before = snapshot(id), bo = S.base.objById.get(id);
  const p = { x: bo.x, z: bo.z, yaw: bo.yaw };
  if (bo.added) Object.assign(p, clone(place(id)), { x: bo.x, z: bo.z, yaw: bo.yaw });
  if (bo.kind === "building") p.pad = { enabled: false, margin: 2, feather: 6, height: null };
  S.level.objects[id] = p;
  commitPlacement(id, before, `Reset ${bo.name}`);
}

export { footprintRadius };
