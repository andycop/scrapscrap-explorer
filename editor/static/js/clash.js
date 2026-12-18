// SPDX-License-Identifier: GPL-3.0-or-later
// Buildings in the way: a building's footprint is its structure pieces plus the loose scrap riding on it (both move
// with it, and it keeps its ground there). Checks crane towers, puzzle terminals, relics and safes, roads and other
// buildings against footprints, finds a free spot to move a building to, and lists the clashes for Validation and
// for the map while dragging or drawing.
import { N, ROAD_DEFAULTS } from "./compose.js";
import { S, place, isMoved, isUnplaced, riderCells, KIND_INFO, baseAt, BASE_ID } from "./state.js";
import { issue, metres } from "./issues.js";

export const CRANE_CLEAR = 2;                 // metres a crane tower should keep from a building
const PAD = 0.35;                             // cell centres this close to a piece count as covered
// The base plateau keeps its ground: a moved building's foundation reaches several metres past its pieces, so a moved
// building should stay outside the plateau (its blend zone included) or its foundation reshapes the plateau's edge.
const plateauClear = () => baseAt().plateau_outer;           // (with the level's own Feather of the base, when it has one)

const changed = (id) => { const bo = S.base.objById.get(id); return !!(bo && (bo.added || isMoved(id))); };
const buildings = () => S.base.meta.objects.filter((o) => o.kind === "building" && !isUnplaced(o.id));
// "Slum hut 1", "Crane (3)", "Puzzle terminal FlowConnect", "Safe Large 20"
export const objName = (id) => {
  const bo = S.base.objById.get(id), one = KIND_INFO[bo.kind].one;
  return bo.kind === "building" || bo.kind === "crane" || bo.name.toLowerCase().startsWith(one.toLowerCase()) ? bo.name : `${one} ${bo.name}`;
};

// ---------------------------------------------------------------- footprints

const fpCache = new Map();
// Grid cells (k = j * N + i) a building covers when placed at p (default: where it is now).
export function footprint(id, p = place(id)) {
  const key = `${id}|${p.x}|${p.z}|${p.yaw}`;
  let f = fpCache.get(key);
  if (f) return f;
  const bo = S.base.objById.get(id), { x0, z0 } = S.base, set = new Set();
  const a = p.yaw * Math.PI / 180, c = Math.cos(a), s = Math.sin(a);
  const add = (i, j) => { if (i >= 0 && j >= 0 && i < N && j < N) set.add(j * N + i); };
  for (const [lx, lz, hx, hz, pa] of bo.outline || [[0, 0, bo.hx, bo.hz, 0]]) {
    const wx = p.x + c * lx + s * lz, wz = p.z - s * lx + c * lz;
    const b = (p.yaw + pa) * Math.PI / 180, cb = Math.cos(b), sb = Math.sin(b), R = Math.hypot(hx, hz) + PAD;
    for (let j = Math.floor(wz - R - z0); j <= Math.ceil(wz + R - z0); j++)
      for (let i = Math.floor(wx - R - x0); i <= Math.ceil(wx + R - x0); i++) {
        const dx = x0 + i + 0.5 - wx, dz = z0 + j + 0.5 - wz;
        if (Math.abs(cb * dx - sb * dz) <= hx + PAD && Math.abs(sb * dx + cb * dz) <= hz + PAD) add(i, j);
      }
  }
  const r = riderCells(id);
  if (r) for (let q = 0; q < r.length; q += 2) {
    const wx = p.x + c * r[q] + s * r[q + 1], wz = p.z - s * r[q] + c * r[q + 1];
    add(Math.floor(wx - x0), Math.floor(wz - z0));
  }
  f = Int32Array.from(set);
  fpCache.set(key, f);
  if (fpCache.size > 400) fpCache.delete(fpCache.keys().next().value);
  return f;
}

// All building footprints on one grid: owner[k] = index into list + 1 (0: no building). Overlaps between two
// buildings are collected as they are found.
let gridSig = null, grid = null;
export function buildingGrid() {
  const list = buildings();
  const sig = list.map((bo) => { const p = place(bo.id); return `${bo.id},${p.x},${p.z},${p.yaw}`; }).join("|") + `|${!!S.base.riders}`;
  if (sig === gridSig) return grid;
  const owner = new Int16Array(N * N), pairs = new Map();
  list.forEach((bo, n) => {
    for (const k of footprint(bo.id)) {
      const o = owner[k];
      if (o && o !== n + 1) {
        const key = `${o - 1}|${n}`;
        const e = pairs.get(key) || { a: o - 1, b: n, cells: 0, k };
        e.cells++; pairs.set(key, e);
      } else owner[k] = n + 1;
    }
  });
  gridSig = sig; grid = { list, owner, pairs };
  return grid;
}

// Buildings within R m of a point: [{id, dist}] (dist from the point to the nearest covered cell, 0 when inside).
export function buildingsNear(x, z, R) {
  const { owner, list } = buildingGrid(), { x0, z0 } = S.base, best = new Map();
  for (let j = Math.max(0, Math.floor(z - R - z0)); j <= Math.min(N - 1, Math.floor(z + R - z0)); j++)
    for (let i = Math.max(0, Math.floor(x - R - x0)); i <= Math.min(N - 1, Math.floor(x + R - x0)); i++) {
      const o = owner[j * N + i];
      if (!o) continue;
      const d = Math.max(0, Math.hypot(x0 + i + 0.5 - x, z0 + j + 0.5 - z) - 0.5);
      if (d > R) continue;
      const id = list[o - 1].id;
      if (!best.has(id) || d < best.get(id)) best.set(id, d);
    }
  return [...best].map(([id, dist]) => ({ id, dist })).sort((a, b) => a.dist - b.dist);
}

// ---------------------------------------------------------------- roads

const corrCache = new Map();
// Cells of a road's corridor with their distance from the centre line: {cells, dist, hw, fo}.
export function roadCorridor(road, ri) {
  const info = S.roads && S.roads[ri];
  if (!info) return null;
  const r = Object.assign({}, ROAD_DEFAULTS, road), hw = Math.max(r.width, 0.5) / 2, fo = Math.max(r.falloff, 0.5);
  const key = JSON.stringify([road.points, hw, fo]);
  let c = corrCache.get(key);
  if (c) return c;
  const P = info.S, { x0, z0 } = S.base, R = hw + fo, best = new Map();
  for (let q = 0; q < P.length - 1; q++) {
    const [ax, az] = P[q], [bx, bz] = P[q + 1], ex = bx - ax, ez = bz - az, L2 = ex * ex + ez * ez;
    for (let j = Math.max(0, Math.floor(Math.min(az, bz) - R - z0)); j <= Math.min(N - 1, Math.ceil(Math.max(az, bz) + R - z0)); j++)
      for (let i = Math.max(0, Math.floor(Math.min(ax, bx) - R - x0)); i <= Math.min(N - 1, Math.ceil(Math.max(ax, bx) + R - x0)); i++) {
        const cx = x0 + i + 0.5, cz = z0 + j + 0.5;
        let t = L2 > 1e-12 ? ((cx - ax) * ex + (cz - az) * ez) / L2 : 0; t = t < 0 ? 0 : t > 1 ? 1 : t;
        const d = Math.hypot(cx - (ax + t * ex), cz - (az + t * ez)), k = j * N + i;
        if (d < R && !(best.get(k) <= d)) best.set(k, d);
      }
  }
  c = { cells: Int32Array.from(best.keys()), dist: Float32Array.from(best.values()), hw, fo };
  corrCache.set(key, c);
  if (corrCache.size > 24) corrCache.delete(corrCache.keys().next().value);
  return c;
}

// Buildings a road crosses: [{id, surface, shoulder, x, z}] (cell counts; x, z: the crossing cell nearest the centre).
export function roadClashes(road, ri) {
  const c = roadCorridor(road, ri);
  if (!c) return [];
  const { owner, list } = buildingGrid(), { x0, z0 } = S.base, by = new Map();
  for (let q = 0; q < c.cells.length; q++) {
    const k = c.cells[q], o = owner[k];
    if (!o) continue;
    const id = list[o - 1].id, d = c.dist[q];
    let e = by.get(id);
    if (!e) by.set(id, e = { id, surface: 0, shoulder: 0, d: Infinity, x: 0, z: 0 });
    if (d < c.hw) e.surface++; else e.shoulder++;
    if (d < e.d) { e.d = d; e.x = x0 + (k % N) + 0.5; e.z = z0 + Math.floor(k / N) + 0.5; }
  }
  return [...by.values()].filter((e) => e.surface >= 1 || e.shoulder >= 3);
}

// ---------------------------------------------------------------- clashes of one object (for the map)

// Everything the selected object (or road) runs into: {buildings: Set of building ids in conflict, near: ids to
// show}, used to draw the conflicts while dragging or drawing.
export function liveClashes(selRoad = -1) {
  // bad: building id -> short reason; quiet: buildings outlined without a label (roads other than the selected one)
  const out = { bad: new Map(), near: new Set(), quiet: new Set() };
  const sel = S.selection, bo = sel && S.base.objById.get(sel);
  if (bo && bo.kind === "crane") {
    const p = place(sel), R = bo.radius || 6;
    for (const n of buildingsNear(p.x, p.z, 45)) out.near.add(n.id);
    for (const n of buildingsNear(p.x, p.z, R + CRANE_CLEAR)) out.bad.set(n.id, n.dist < R ? `${objName(n.id)}: inside the crane's footing` : `${objName(n.id)}: ${metres(n.dist - R)} from the crane`);
  } else if (bo && bo.kind !== "building") {
    const p = place(sel), R = bo.radius || 1;
    for (const n of buildingsNear(p.x, p.z, R)) out.bad.set(n.id, `${objName(sel)} stands on ${objName(n.id)}`);
  } else if (sel === BASE_ID) {
    for (const { bo: n, dmin } of plateauClashes()) out.bad.set(n.id, `${objName(n.id)}: ${metres(plateauClear() - dmin)} inside the base's flat ground`);
  } else if (bo && bo.kind === "building") {
    const g = buildingGrid(), me = g.list.findIndex((o) => o.id === sel);
    for (const e of g.pairs.values()) {
      if (e.cells < 3) continue;
      if (e.a === me) out.bad.set(g.list[e.b].id, `${objName(g.list[e.b].id)}: overlaps ${objName(sel)}`);
      if (e.b === me) out.bad.set(g.list[e.a].id, `${objName(g.list[e.a].id)}: overlaps ${objName(sel)}`);
    }
  }
  const roads = S.level.roads || [];
  const ris = S.tool === "road" ? roads.map((_, i) => i) : [];
  for (const ri of ris) for (const e of roadClashes(roads[ri], ri)) {
    if (out.bad.has(e.id) && !out.quiet.has(e.id)) continue;
    out.bad.set(e.id, `${objName(e.id)}: in ${roads[ri].name || `Road ${ri + 1}`}`);
    if (ri === selRoad) out.quiet.delete(e.id); else out.quiet.add(e.id);
  }
  return out;
}

// Buildings reaching into the base plateau (its blend zone included), from the level's base: the moved ones, and once
// the base itself is moved, the unmoved ones it now reaches more than a metre further into than where the game has it
// (some of the game's own buildings stand in the blend zone). [{ bo, dmin: metres from the centre to its nearest part, kmin }]
export function plateauClashes() {
  const b = baseAt(), b0 = S.base.meta.base, R = plateauClear(), { x0, z0 } = S.base, out = [];
  for (const bo of buildings()) {
    const mine = changed(bo.id);
    if ((!b.moved && !mine) || Math.hypot(place(bo.id).x - b.x, place(bo.id).z - b.z) > R + 60) continue;
    let dmin = Infinity, kmin = -1, d0 = Infinity;
    for (const k of footprint(bo.id)) {
      const cx = x0 + (k % N) + 0.5, cz = z0 + ((k / N) | 0) + 0.5, d = Math.hypot(cx - b.x, cz - b.z);
      if (d < dmin) { dmin = d; kmin = k; }
      if (!mine) d0 = Math.min(d0, Math.hypot(cx - b0.x, cz - b0.z));
    }
    if (dmin < R && (mine || dmin < d0 - 1)) out.push({ bo, dmin, kmin });
  }
  return out;
}

// ---------------------------------------------------------------- validation

export function clashIssues(issues) {
  if (!S.base || !S.level) return;
  const g = buildingGrid(), seen = new Set();
  const fix = (bid, extra) => Object.assign({ fix: "move-building", building: bid }, extra);
  // crane towers, puzzle terminals, relics and safes on or next to buildings (only where something was moved or added:
  // the shipped map puts some safes inside huts on purpose)
  for (const bo of S.base.meta.objects) {
    if (bo.kind === "building" || isUnplaced(bo.id)) continue;
    const p = place(bo.id), crane = bo.kind === "crane", R = bo.radius || 1;
    for (const n of buildingsNear(p.x, p.z, crane ? R + CRANE_CLEAR : R)) {
      if (!changed(bo.id) && !changed(n.id)) continue;
      const key = `${bo.id}|${n.id}`; if (seen.has(key)) continue; seen.add(key);
      if (crane)
        issues.push(issue(n.dist < R ? "error" : "warning",
          n.dist < R ? `${objName(bo.id)} stands ${n.dist < 0.5 ? "inside" : `${metres(R - n.dist)} into`} ${objName(n.id)}.`
            : `${objName(bo.id)} stands ${metres(n.dist - R)} from ${objName(n.id)}; ${CRANE_CLEAR} m is the least it should keep.`,
          "A crane and a building in the same place push into each other when the level starts: pieces are thrown around and the crane can be knocked over or stop working.",
          "Move the crane to open ground, or click Move building out of the way to shift the building to the nearest free spot.",
          fix(n.id, { id: bo.id, x: p.x, z: p.z })));
      else
        issues.push(issue("info", `${objName(bo.id)} stands on ${objName(n.id)}.`,
          "Things that overlap a building push into it when the level starts and can be thrown around or end up inside it.",
          "Move it next to the building, or click Move building out of the way.", fix(n.id, { id: bo.id, x: p.x, z: p.z })));
    }
  }
  // roads through buildings
  (S.level.roads || []).forEach((road, ri) => {
    const name = road.name || `Road ${ri + 1}`;
    for (const e of roadClashes(road, ri))
      issues.push(issue("info",
        e.surface ? `${name} runs through ${objName(e.id)}.` : `The shoulder of ${name} runs into ${objName(e.id)}.`,
        "Buildings keep their own ground and win over roads, so the road is interrupted there: it steps up or down to the building's ground.",
        "Move the road around the building, or click Move building out of the way.",
        fix(e.id, { id: e.id, x: e.x, z: e.z, tool: "road", road: ri })));
  });
  // moved buildings that reach into the base plateau
  // (when the base itself is moved, every building is checked against its new place)
  for (const { bo, dmin, kmin } of plateauClashes()) {
    const R = plateauClear(), { x0, z0 } = S.base, at = fix(bo.id, { id: bo.id, x: x0 + (kmin % N) + 0.5, z: z0 + ((kmin / N) | 0) + 0.5 });
    if (!baseAt().moved)
      issues.push(issue("info", `${objName(bo.id)} reaches ${metres(R - dmin)} into the base plateau.`,
        "The ground a moved building brings with it reaches several metres past its outline, so here it would reshape the edge of the base plateau, which the base needs as it is.",
        `Move it a little further from the base (its nearest part at least ${R} m from the base centre), or click Move building out of the way.`, at));
    else
      issues.push(issue("info", `${objName(bo.id)} stands ${metres(R - dmin)} inside the base's flat ground.`,
        "The base levels the ground around it, so the ground under this building changes, and the building and the base can push into each other when the level starts.",
        `Move the base or the building apart (the building's nearest part at least ${R} m from the base centre), or click Move building out of the way.`, at));
  }
  // buildings on each other, after a move
  for (const e of g.pairs.values()) {
    const A = g.list[e.a], B = g.list[e.b];
    if (e.cells < 3 || (!changed(A.id) && !changed(B.id))) continue;
    const mover = changed(B.id) ? B : A, other = mover === A ? B : A;
    issues.push(issue("info", `${objName(mover.id)} overlaps ${objName(other.id)}.`,
      "Overlapping buildings push into each other when the level starts, and pieces can be thrown around.",
      `Move one of them apart, or click Move building out of the way to shift ${objName(mover.id)}.`,
      fix(mover.id, { id: mover.id, x: S.base.x0 + (e.k % N) + 0.5, z: S.base.z0 + Math.floor(e.k / N) + 0.5 })));
  }
}

// ---------------------------------------------------------------- moving a building out of the way

// The nearest spot (same heading) where a building touches no other building, road corridor, crane tower (with its
// clearance), crane pad, puzzle terminal, relic or safe, and stays on the map and out of the base. [x, z] or null.
export function freeSpot(bid, maxR = 80) {
  const { x0, z0 } = S.base, blocked = new Uint8Array(N * N), b = baseAt();
  const block = (x, z, r) => {
    for (let j = Math.max(0, Math.floor(z - r - z0)); j <= Math.min(N - 1, Math.floor(z + r - z0)); j++)
      for (let i = Math.max(0, Math.floor(x - r - x0)); i <= Math.min(N - 1, Math.floor(x + r - x0)); i++)
        if (Math.hypot(x0 + i + 0.5 - x, z0 + j + 0.5 - z) <= r + 0.5) blocked[j * N + i] = 1;
  };
  const E = 4;
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) if (i < E || j < E || i >= N - E || j >= N - E) blocked[j * N + i] = 1;
  block(b.x, b.z, Math.max(b.radius + 2, plateauClear()));
  const { owner, list } = buildingGrid(), me = list.findIndex((o) => o.id === bid) + 1;
  for (let k = 0; k < N * N; k++) if (owner[k] && owner[k] !== me) {      // other buildings, with 1 m to spare
    blocked[k] = 1; const i = k % N, j = (k / N) | 0;
    if (i > 0) blocked[k - 1] = 1; if (i < N - 1) blocked[k + 1] = 1; if (j > 0) blocked[k - N] = 1; if (j < N - 1) blocked[k + N] = 1;
  }
  (S.level.roads || []).forEach((road, ri) => { const c = roadCorridor(road, ri); if (c) for (const k of c.cells) blocked[k] = 1; });
  for (const bo of S.base.meta.objects) {
    if (bo.kind === "building" || isUnplaced(bo.id)) continue;
    const p = place(bo.id);
    if (bo.kind === "crane") {
      block(p.x, p.z, (bo.radius || 6) + CRANE_CLEAR);
      const pad = p.pad || bo.pad; if (pad) block(pad.x, pad.z, 4);
    } else block(p.x, p.z, (bo.radius || 1) + 1);
  }
  const F = footprint(bid), off = [];
  for (let dj = -maxR; dj <= maxR; dj++) for (let di = -maxR; di <= maxR; di++) { const d = Math.hypot(di, dj); if (d <= maxR) off.push([d, di, dj]); }
  off.sort((p, q) => p[0] - q[0]);
  const fi = Array.from(F, (k) => k % N), fj = Array.from(F, (k) => (k / N) | 0);
  for (const [, di, dj] of off) {
    let ok = true;
    for (let q = 0; q < fi.length && ok; q++) {
      const i = fi[q] + di, j = fj[q] + dj;
      if (i < 0 || j < 0 || i >= N || j >= N || blocked[j * N + i]) ok = false;
    }
    if (ok) { const p = place(bid); return [p.x + di, p.z + dj]; }
  }
  return null;
}

// Shift a building to freeSpot, one undo step. Returns the distance moved, or null when there is no free spot.
export async function moveBuildingAway(bid) {
  const O = await import("./objects.js");
  const at = freeSpot(bid);
  if (!at) return null;
  const p = place(bid), from = [p.x, p.z], before = O.snapshot(bid);
  O.setPosition(bid, at[0], at[1]);
  O.commitPlacement(bid, before, `Move ${S.base.objById.get(bid).name} out of the way`);
  return Math.hypot(at[0] - from[0], at[1] - from[1]);
}
