// SPDX-License-Identifier: GPL-3.0-or-later
// Shared editor state and a tiny event bus.
import { N, BASE_SAME_M, baseOuter } from "./compose.js";

export const S = {
  base: null,          // { meta, H0: Float64Array, scrap0: Float32Array, objById: Map, x0, z0 }
  name: null,          // level name
  level: null,         // level document (level.json)
  sculpt: null,        // Float32Array delta (m)
  pour: null,          // Float32Array pieces per cell
  phys: null,          // Float32Array physics area (the Physics brush): 1 painted, 0 not (PHYS_PAINTED)
  terrain: null,       // Float64Array stage 1 (original or generated, from the server)
  terrainKey: "",
  H: new Float64Array(N * N),   // composed heights
  roads: [],           // per road: { S, s, h, p } from the last composition
  pads: {},            // building id -> pad height
  pourSum: 0,
  derived: { slope: null, reach: null, pile: null, issues: [], contours: null, cover: {} },
  view: { cx: 0, cz: 0, scale: 1 },
  tool: "select",
  selection: null,     // object id
  cursor: null,        // { x, z }
  dirty: false,
  dirtyWhy: null,          // what last changed the level since it was saved (an undo step's name, or what the editor did), for the tooltip
  savedAt: null,
};

const handlers = {};
export function on(evt, fn) { (handlers[evt] ||= []).push(fn); }
export function emit(evt, arg) { for (const fn of handlers[evt] || []) fn(arg); }

export const OBJ_KINDS = ["building", "puzzle", "relic", "crane", "safe"];
export const KIND_INFO = {
  building: { label: "Buildings", one: "Building", color: "#cdb89a" },
  puzzle: { label: "Puzzles", one: "Puzzle terminal", color: "#5ac8ff" },
  relic: { label: "Relics", one: "Relic", color: "#ffd23f" },
  crane: { label: "Cranes", one: "Crane", color: "#ff7a3c" },
  safe: { label: "Safes", one: "Safe", color: "#e07bff" },
};

// A cell of the physics area (S.phys) counts as painted from this value up (editor/compose.py PHYSICS_PAINTED).
export const PHYS_PAINTED = 0.5;

export function cellOf(x, z) {
  const i = Math.floor(x - S.base.x0), j = Math.floor(z - S.base.z0);
  if (i < 0 || j < 0 || i >= N || j >= N) return -1;
  return j * N + i;
}

export function inTile(x, z) {
  const { x0, z0 } = S.base;
  return x >= x0 && x < x0 + N && z >= z0 && z < z0 + N;
}

export function place(id) {
  const bo = S.base.objById.get(id);
  const p = S.level.objects[id] || (S.level.objects[id] = { x: bo.x, z: bo.z, yaw: bo.yaw });
  return p;
}

export function isMoved(id) {
  const bo = S.base.objById.get(id), p = S.level.objects[id];
  if (!p) return false;
  if (bo.kind === "crane" && p.pad && bo.pad && Math.hypot(p.pad.x - bo.pad.x, p.pad.z - bo.pad.z) > 1e-3) return true;
  return Math.abs(p.x - bo.x) > 1e-3 || Math.abs(p.z - bo.z) > 1e-3 || Math.abs(angDiff(p.yaw, bo.yaw)) > 1e-3;
}

// ---------------------------------------------------------------- the base
// The level may move the base (level.json "base": {x, z, lift}; absent = where the game has it). baseAt() gives the
// base as this level has it: the shipped meta.base with its centre moved, plus dx, dz, lift, moved and changed, by
// the same rule as editor/compose.py (each offset within BASE_SAME_M of zero counts as zero). Everything that measures
// from the base or the start point goes through baseAt() and startAt(). (In the analysis worker there is no level:
// there meta.base already holds the level's centre.)
export const BASE_ID = "base";              // the base's id as a selection
export { BASE_SAME_M };
export function baseAt(level = S.level) {
  const b = S.base.meta.base, lb = level && level.base;
  let dx = 0, dz = 0, lift = 0;
  if (lb && typeof lb === "object") {
    dx = +lb.x - b.x; dz = +lb.z - b.z; lift = lb.lift == null ? 0 : +lb.lift;
    if (!(Math.abs(dx) > BASE_SAME_M)) dx = 0;          // also NaN: a malformed field counts as not moved here
    if (!(Math.abs(dz) > BASE_SAME_M)) dz = 0;
    if (!(Math.abs(lift) > BASE_SAME_M)) lift = 0;
  }
  const moved = dx !== 0 || dz !== 0, outer = baseOuter(b, level);
  // plateau_outer: where the blend round the plateau ends in this level (the level's own Feather, or the game data's);
  // feather: its width; ownFeather: the level sets it
  return Object.assign({}, b, { x: dx === 0 ? b.x : +lb.x, z: dz === 0 ? b.z : +lb.z, dx, dz, lift, moved, changed: moved || lift !== 0,
    plateau_outer: outer, feather: outer - b.plateau_inner, ownFeather: outer !== b.plateau_outer });
}
// Where the player starts in this level: the shipped start moved with the base, heading unchanged.
export function startAt(level = S.level) {
  const m = S.base.meta, sp = m.spawn || m.base, a = baseAt(level);
  return { x: sp.x + a.dx, z: sp.z + a.dz, heading: sp.heading || 0 };
}
// Where the base may go (base meta x_range, z_range, lift_range from the server; worked out the same way here when an
// older server does not send them): its centre keeps footprint_r from the map's edge, and its ground stays within
// the heights the game's files can store.
export function baseLimits() {
  if (S.base.baseLimits) return S.base.baseLimits;
  const b = S.base.meta.base, g = S.base.meta.grid, r = b.footprint_r ?? b.plateau_inner;
  let lift = b.lift_range;
  if (!lift) {
    const [lo, hi] = S.base.meta.height_storable || [-140, 559], H0 = S.base.H0;
    let mn = Infinity, mx = -Infinity;
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      if (Math.hypot(g.x0 + i + 0.5 - b.x, g.z0 + j + 0.5 - b.z) > b.plateau_inner) continue;
      const h = H0[j * N + i]; if (h < mn) mn = h; if (h > mx) mx = h;
    }
    lift = [lo + 0.01 - mn, hi - 0.01 - mx];
  }
  return (S.base.baseLimits = { r, x: b.x_range || [g.x0 + r, g.x0 + N - r], z: b.z_range || [g.z0 + r, g.z0 + N - r], lift });
}
// A short key of the level's base, for caches that depend on it.
export function baseKey(level = S.level) { const a = baseAt(level); return `${a.x},${a.z},${a.lift},${a.plateau_outer}`; }

export function angDiff(a, b) { return ((a - b + 540) % 360) - 180; }
export function normYaw(a) { return ((a + 180) % 360 + 360) % 360 - 180; }

// What it costs to buy everything in the game, and what the shipped map supplies. Power cells come from the scrap
// (10 scrap make a cube, cubes per cell from the level settings); RAM and floppies come from the puzzle terminals
// (2 RAM and 2 floppies each) and the safes (4 floppies each), whose numbers a level cannot change.
// Buying everything, before crane prices: docs/game-facts.md F-126 (the four mega unlocks: F-123). Kept equal to
// ECON in editor/economy.py by test_cleanmap.
export const ECON = { upgradeCells: 6405, megaCells: 4000, upgradeRam: 23, upgradeFloppies: 109, ramSupply: 28, floppySupply: 108 };
export const CRANE_COST = { power: 7, ram: 1 };     // unlock price of every shipped crane (power cells, RAM)

// An object left out of the game (the clean map): not drawn, not checked, not counted. It keeps its place, so
// placing it again without moving it puts it back where it was.
export function isUnplaced(id) {
  const p = S.level && S.level.objects[id];
  return !!p && p.unplaced === true;
}
// The loose scrap resting on a building (/api/base/riders?counts=1): { cells: [lx, lz, ...] its 1 m cells in the
// building's own frame, count: pieces, grid: [cell index, pieces, ...] the shipped scrap grid cells that count them }.
// (An older server sends only the flat cell list.) riderCells: the cells or null; riderGrid: the grid list or null.
export function riderCells(id) {
  const r = S.base && S.base.riders && S.base.riders[id];
  return !r ? null : Array.isArray(r) ? r : r.cells || null;
}
export function riderGrid(id) {
  const r = S.base && S.base.riders && S.base.riders[id];
  return r && !Array.isArray(r) && Array.isArray(r.grid) && r.count > 0 ? r.grid : null;
}
// A placed building standing bare: its resting scrap is loose scrap like any other (level.json objects[id].riders).
export const RIDERS_KEY = "riders", RIDERS_RELEASED = "released";
export const ridersReleased = (p) => !!p && p[RIDERS_KEY] === RIDERS_RELEASED;

export const placedObjects = () => S.base.meta.objects.filter((bo) => !isUnplaced(bo.id));

// The numbers of what this level holds (same rules as editor/economy.py): RAM and floppies from the placed puzzle
// terminals and safes, power cells from the placed scrap, building and safe pieces only where they are placed.
export const YIELD = { puzzleRam: 2, puzzleFloppies: 2, safeFloppies: 4 };
export function economy() {
  const e = S.base.meta.economy, st = S.level.settings;
  let cranePower = 0, craneRam = 0, cranes = 0, puzzles = 0, safes = 0, relics = 0;
  let buildingPieces = 0, buildingScrap = 0, safePieces = 0, safeScrap = 0;
  for (const bo of S.base.meta.objects) {
    const p = S.level.objects[bo.id];
    if (isUnplaced(bo.id)) continue;
    if (bo.kind === "crane") {
      if (!p) continue;
      cranes++; cranePower += p.cost?.power ?? CRANE_COST.power; craneRam += p.cost?.ram ?? CRANE_COST.ram;
    } else if (bo.kind === "puzzle") puzzles++;
    else if (bo.kind === "relic") relics++;
    else if (bo.kind === "safe") { safes++; safePieces += 1; safeScrap += bo.scrap ?? e.safe_scrap / Math.max(1, e.safe_pieces); }
    else if (bo.kind === "building") { buildingPieces += bo.pieces; buildingScrap += bo.scrap; }
  }
  const poured = S.pourSum + (S.pourCarry || 0);      // pieces carried by the move brush still count as placed
  const perLoose = e.loose_scrap / e.loose_pieces;
  const pieces = poured + buildingPieces + safePieces;
  const scrap = poured * perLoose + buildingScrap + safeScrap;
  const cubes = scrap / e.scrap_per_cube;
  const cpc = Math.max(0.1, +st.cubes_per_cell || 3);
  const cells = cubes / cpc;
  const ram = YIELD.puzzleRam * puzzles, floppies = YIELD.puzzleFloppies * puzzles + YIELD.safeFloppies * safes;
  return {
    pieces, total: e.total_pieces, scrap, cubes, cells, cpc, cranes, cranePower, craneRam, puzzles, safes, relics,
    buildingPieces, safePieces,
    power: { have: cells, need: ECON.upgradeCells + cranePower },
    ram: { have: ram, need: ECON.upgradeRam + craneRam },
    floppies: { have: floppies, need: ECON.upgradeFloppies },
    budget: S.level.pour.budget ?? e.loose_pieces,
    remaining: (S.level.pour.budget ?? e.loose_pieces) - poured,
  };
}

export function recountPour() {
  let s = 0; const P = S.pour;
  for (let k = 0; k < P.length; k++) s += P[k];
  S.pourSum = s;
}

export const fmt = {
  int: (v) => (Math.round(v) || 0).toLocaleString("en-US"),
  m: (v, d = 1) => `${v.toFixed(d)} m`,
  pct: (v, d = 0) => `${v.toFixed(d)}%`,
};
