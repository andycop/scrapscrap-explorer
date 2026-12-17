// SPDX-License-Identifier: GPL-3.0-or-later
// Cranes: the rules from tools/crane_rules.py (read from the game's CraneWork code and the shared 'Actor_Crane'
// settings asset), pad handling, added cranes, the sweep check and the pad planner.
//
// Per crane the game takes only the root transform (tower foot, yaw only), the DumpPad child's local offset and
// HomeFacing. All cranes share: mast 18 m, jib 40 m, min slide 3.2 m, cable 5 to 35 m, hang clearance 2 m.
// Level schema (level.json "objects"):
//   original crane: { x, z, yaw, pad?: { x, z } }            pad missing = the original DumpPad world position
//   added crane:    { x, z, yaw, pad: { x, z }, added: true, source: "<original crane id>", save_id: "<32 hex>", name }
import { N, bilinear, sculptClamp } from "./compose.js";
import { S, place, isMoved, isUnplaced, CRANE_COST, baseAt } from "./state.js";
export { CRANE_COST };
import { issue, metres } from "./issues.js";

export const CFG = { MastHeight: 18, JibLength: 40, MinSlide: 3.2, CableLength: 35, CableHigh: 5, HangClearance: 2 };
export const HANG = 4;                                                       // crane_rules.HANG_BUDGET
export const HEAD_MAX = CFG.MastHeight - Math.max(CFG.CableHigh, 0.4);       // 13 m above the tower foot (transit)
export const HEAD_MIN = CFG.MastHeight - Math.max(CFG.CableHigh, CFG.CableLength);   // 17 m below
export const PAD_LO = HEAD_MIN - CFG.HangClearance - HANG;                   // -23: below this the load is released at the lowest head and falls (allowed)
export const PAD_HI = HEAD_MAX - CFG.HangClearance - HANG;                   // +7
export const REACH_MIN = Math.max(CFG.MinSlide, 0.05), REACH_MAX = Math.max(CFG.JibLength, REACH_MIN);
export const PAD_FAR = 44;               // soft warning past this (the builder warns there too); shipped pads reach 44.1 m
export const PAD_OUT = 50;               // beyond this the pad is out of the crane's reach (left behind by a tower move?)
export const PAD_MAX_SLOPE = 30;         // degrees
export const TOWER_NEAR = 45, TOWER_SIMILAR = 8;   // towers this close and this level may swing their arms across
export const ROOT_LIFT = -0.34, PAD_LIFT = -0.04;  // added cranes (crane_rules.plan defaults)
export const DEFAULT_SOURCE = "crane:Machine_Crane";
// The editor's own limit on added cranes, a copy of MAX_ADDED_CRANES in scrapworld/src/scrapworld/core.py (which
// refuses a level with more); editor/tests/test_cranes.py keeps the two the same.
export const MAX_ADDED_CRANES = 32;
export const addedCraneCount = () => Object.values(S.level.objects || {}).filter((p) => p && p.added).length;
export const craneLimitText = () => `The editor allows at most ${MAX_ADDED_CRANES} added cranes, and this level has ${addedCraneCount()}. Delete an added crane to add another.`;
export const NO_PICKUP = 10;                       // an automated crane never picks up within this of its own pad

// A crane's unlock price: level.json objects[id].cost, present only when it differs from the default.
export function craneCost(id) {
  const c = place(id).cost || {};
  return { power: c.power ?? CRANE_COST.power, ram: c.ram ?? CRANE_COST.ram };
}
export const craneIds = () => S.base.meta.objects.filter((bo) => bo.kind === "crane" && S.level.objects[bo.id] && !isUnplaced(bo.id)).map((bo) => bo.id);

// Which crane feeds which: crane A feeds crane B when A's drop-off pad lies within B's reach, so B (automated)
// can pick A's pile up and carry it on. close: A's pad is within 10 m of B's own pad, where B never picks up.
export function craneRelays() {
  const ids = craneIds(), out = [];
  for (const a of ids) {
    const pa = padOf(a);
    for (const b of ids) {
      if (a === b) continue;
      const tb = place(b), d = Math.hypot(pa.x - tb.x, pa.z - tb.z);
      if (d < REACH_MIN || d > REACH_MAX) continue;
      const pb = padOf(b);
      out.push({ from: a, to: b, close: Math.hypot(pa.x - pb.x, pa.z - pb.z) < NO_PICKUP });
    }
  }
  return out;
}

const deg = 180 / Math.PI;
export const isCrane = (id) => { const bo = S.base.objById.get(id); return !!bo && bo.kind === "crane"; };

export function padOf(id) {
  const p = place(id), bo = S.base.objById.get(id);
  return p.pad ? p.pad : { x: bo.pad.x, z: bo.pad.z };
}
export function padLift(bo) {
  return bo.added || bo.pad.y == null ? PAD_LIFT : bo.pad.y - bo.pad.ground;
}

// The numbers that decide where scrap goes, from the composed ground H.
export function craneGeom(id, H = S.H) {
  const bo = S.base.objById.get(id), p = place(id), pad = padOf(id), { x0, z0 } = S.base;
  const foot = bilinear(H, x0, z0, p.x, p.z) + bo.lift;
  const padY = bilinear(H, x0, z0, pad.x, pad.z) + padLift(bo);
  const dist = Math.hypot(pad.x - p.x, pad.z - p.z);
  return { x: p.x, z: p.z, foot, padX: pad.x, padZ: pad.z, padY, dy: padY - foot, dist,
    transit: foot + HEAD_MAX, limit: foot + HEAD_MAX - HANG };
}

// Cells the carried load passes over: the reach annulus plus a 1.5 m band along tower to pad (for pads beyond the
// jib). Calls fn(k, i, j) for each.
export function sweepCells(g, fn) {
  const { x0, z0 } = S.base, R = Math.max(REACH_MAX, g.dist) + 2;
  const ux = g.dist > 1e-6 ? (g.padX - g.x) / g.dist : 0, uz = g.dist > 1e-6 ? (g.padZ - g.z) / g.dist : 0;
  const ia = Math.max(0, Math.floor(g.x - R - x0)), ib = Math.min(N - 1, Math.floor(g.x + R - x0));
  const ja = Math.max(0, Math.floor(g.z - R - z0)), jb = Math.min(N - 1, Math.floor(g.z + R - z0));
  for (let j = ja; j <= jb; j++) {
    const dz = z0 + j + 0.5 - g.z;
    for (let i = ia; i <= ib; i++) {
      const dx = x0 + i + 0.5 - g.x, d = Math.hypot(dx, dz);
      if (d < REACH_MIN) continue;
      if (d > REACH_MAX) {
        const t = dx * ux + dz * uz;
        if (t < 0 || t > g.dist || Math.abs(dx * uz - dz * ux) > 1.5) continue;
      }
      fn(j * N + i, i, j);
    }
  }
}

// Clearance of hanging cargo (transit height minus 4 m) over the swept ground.
export function sweep(g, H = S.H) {
  let worst = Infinity, wx = g.x, wz = g.z, count = 0;
  const { x0, z0 } = S.base;
  sweepCells(g, (k, i, j) => {
    const c = g.limit - H[k];
    if (c < worst) { worst = c; wx = x0 + i + 0.5; wz = z0 + j + 0.5; }
    if (c < 0) count++;
  });
  return { worst, wx, wz, count };
}

export function inBuilding(x, z) {
  for (const bo of S.base.meta.objects) {
    if (bo.kind !== "building" || isUnplaced(bo.id)) continue;
    const p = place(bo.id), a = p.yaw * Math.PI / 180, c = Math.cos(a), s = Math.sin(a);
    const dx = x - p.x, dz = z - p.z;
    if (Math.abs(c * dx - s * dz) <= bo.hx && Math.abs(s * dx + c * dz) <= bo.hz) return bo;
  }
  return null;
}

function cellAt(x, z) {
  const i = Math.floor(x - S.base.x0), j = Math.floor(z - S.base.z0);
  return i < 0 || j < 0 || i >= N || j >= N ? -1 : j * N + i;
}

// Full report for one crane (panel and validation).
export function craneReport(id) {
  const g = craneGeom(id), D = S.derived, k = cellAt(g.padX, g.padZ);
  const r = Object.assign(g, sweep(g));
  r.padSlope = k >= 0 && D.slope ? D.slope[k] : undefined;
  r.padReach = k >= 0 && D.reach ? !!D.reach[k] : undefined;
  r.padReach0 = k >= 0 && D.reach0 ? !!D.reach0[k] : undefined;
  r.padBuilding = inBuilding(g.padX, g.padZ);
  r.onTile = k >= 0;
  return r;
}

// Same check on the original ground, to tell shipped problems from new ones.
const origSweep = new Map();
export function originalSweepCount(id) {
  if (!origSweep.has(id)) {
    const bo = S.base.objById.get(id), H0 = S.base.H0, { x0, z0 } = S.base;
    const foot = bilinear(H0, x0, z0, bo.x, bo.z) + bo.lift, dist = Math.hypot(bo.pad.x - bo.x, bo.pad.z - bo.z);
    origSweep.set(id, sweep({ x: bo.x, z: bo.z, padX: bo.pad.x, padZ: bo.pad.z, dist, limit: foot + HEAD_MAX - HANG }, H0).count);
  }
  return origSweep.get(id);
}

// Cranes whose pad is out of reach of the tower (positions only, no terrain needed): [{ id, name, dist }]
export function farPads() {
  return S.base.meta.objects.filter((o) => o.kind === "crane" && !isUnplaced(o.id)).map((bo) => {
    const p = place(bo.id), pad = padOf(bo.id);
    return { id: bo.id, name: bo.name, dist: Math.hypot(pad.x - p.x, pad.z - p.z) };
  }).filter((c) => c.dist > PAD_OUT);
}

export function craneMoved(id) {
  const bo = S.base.objById.get(id), p = S.level.objects[id];
  if (!p) return false;
  const pad = p.pad || bo.pad;
  return Math.hypot(p.x - bo.x, p.z - bo.z) > 1e-3 || Math.hypot(pad.x - bo.pad.x, pad.z - bo.pad.z) > 1e-3;
}

// The pad height rule in words. Too high (more than 7 m above the crane's base) is an error: the load would be
// released inside the ground. Any lower pad is fine: below the crane's lowest reach it releases the load and the
// scrap falls the rest of the way (only a note in the crane panel, see padFallNote). Returns { level, what, why, todo } or null.
export function padHeightProblem(name, dy) {
  if (dy > PAD_HI)
    return { level: "error", what: `${name}: its drop-off pad is ${metres(dy, PAD_HI)} higher than the crane.`,
      why: `A crane can only lift its load ${PAD_HI} m above its own base, so the scrap would be dropped inside the hillside.`,
      todo: "Move the pad to lower ground, or move the crane higher. Plan pad finds a good spot for you." };
  return null;
}
// For a pad below the crane's lowest reach: how far the load falls (the normal release is about 2 m above the pad).
export const padFall = (dy) => (dy < PAD_LO ? PAD_LO - dy + 2 : 0);

// How far a crane's pad may be before the "a little farther than usual" warning: PAD_FAR, or for a shipped crane its
// own shipped tower-to-pad distance (plus 5 cm) where that is farther (Crane (1) ships at 44.1 m). The builder uses
// the same rule.
export function padFarLimit(bo) {
  if (!bo || bo.added || !bo.pad) return PAD_FAR;
  return Math.max(PAD_FAR, Math.hypot(bo.pad.x - bo.x, bo.pad.z - bo.z) + 0.05);
}

// The pad distance rule in words (null when fine). same: as in the original map. far: padFarLimit of the crane.
export function padDistanceProblem(name, dist, same = false, far = PAD_FAR) {
  if (dist > PAD_OUT)
    return { level: "warning", what: `${name}: its drop-off pad is ${dist.toFixed(0)} m away from the crane.`,
      why: `The crane's arm reaches ${REACH_MAX} m, so it cannot carry anything that far. The crane was probably moved away from its pad.`,
      todo: "Click Plan pad, or drag the pad back within reach (Ctrl+drag moves a crane together with its pad)." };
  if (dist > far)
    return { level: same ? "info" : "warning", what: `${name}: its drop-off pad is ${dist.toFixed(1)} m from the crane, a little farther than usual.`,
      why: same ? "The original map has it like this and it works." : `The crane's arm reaches ${REACH_MAX} m. The original pads sit up to ${far.toFixed(far > PAD_FAR ? 1 : 0)} m away and still work, farther is untested.`,
      todo: same ? "Nothing to do." : "Move the pad a little closer to be safe." };
  if (dist < REACH_MIN)
    return { level: "warning", what: `${name}: its drop-off pad is too close to the crane (${dist.toFixed(1)} m).`,
      why: `The crane cannot lower its load within ${REACH_MIN} m of itself.`,
      todo: "Move the pad farther out, or click Plan pad." };
  return null;
}

// A level can hold more added cranes than the editor's limit (made elsewhere, or by hand): the editor keeps every
// one of them and says so here, in the editor's own terms.
export function overLimitIssue() {
  const n = addedCraneCount();
  if (n <= MAX_ADDED_CRANES) return null;
  const extra = n - MAX_ADDED_CRANES;
  return issue("warning", `This level has ${n} added cranes, more than the editor's limit of ${MAX_ADDED_CRANES}.`,
    `The editor keeps all ${n}, but it adds no more, and Export world and Share this level refuse the level until it has ${MAX_ADDED_CRANES} or fewer.`,
    `Delete ${extra} added crane${extra === 1 ? "" : "s"} (select one and press Delete) to export or share it.`);
}

export function craneIssues(issues) {
  const over = overLimitIssue();
  if (over) issues.push(over);
  const cranes = S.base.meta.objects.filter((o) => o.kind === "crane" && !isUnplaced(o.id));
  const reps = new Map(cranes.map((bo) => [bo.id, craneReport(bo.id)]));
  for (const bo of cranes) {
    const r = reps.get(bo.id), name = bo.name, moved = craneMoved(bo.id) || !!bo.added;
    const at = { id: bo.id, x: r.padX, z: r.padZ };
    if (!r.onTile) {
      issues.push(issue("error", `${name}: its drop-off pad is off the map.`, "The pad has to be on the map to be built.",
        "Click Plan pad, or drag the pad back onto the map.", { ...at, fix: "plan-pad", blocks: true }));
      continue;
    }
    const h = padHeightProblem(name, r.dy);
    if (h) issues.push(issue("error", h.what, h.why, h.todo, { ...at, fix: "plan-pad", blocks: true }));
    const d = padDistanceProblem(name, r.dist, !moved, padFarLimit(bo));
    if (d) issues.push(issue(d.level, d.what, d.why, d.todo, { ...at, fix: d.level === "info" ? undefined : "plan-pad" }));
    if (r.count) {
      const same = !moved && r.count <= originalSweepCount(bo.id);
      issues.push(issue(same ? "info" : "warning",
        `${name}: the ground rises into the path its load travels (up to ${metres(r.worst)} too high, over ${r.count} m2).`,
        "The crane carries its load at a fixed height and straight through hills, so scrap would be dragged through the ground" +
          (same ? ". The original map has this too." : "."),
        same ? "Nothing to do, or click Clear sweep to lower that ground." : "Click Clear sweep to lower that ground, or move the crane to higher ground.",
        { id: bo.id, x: r.wx, z: r.wz, fix: "clear-sweep" }));
    }
    if (r.padBuilding) {
      const same = !moved && !isMoved(r.padBuilding.id);
      issues.push(issue(same ? "info" : "warning", `${name}: its drop-off pad is inside ${r.padBuilding.name}.`,
        "The scrap would be dropped into the building" + (same ? ". The original map has it like this." : "."),
        same ? "Nothing to do." : "Move the pad out of the building, or click Plan pad.", { ...at, fix: same ? undefined : "plan-pad" }));
    }
    if (r.padSlope !== undefined && r.padSlope > PAD_MAX_SLOPE)
      issues.push(issue("warning", `${name}: its drop-off pad is on steep ground (${r.padSlope.toFixed(0)} degrees).`,
        "Scrap dropped there slides away down the slope.", "Move the pad to flatter ground, or click Plan pad.", { ...at, fix: "plan-pad" }));
    if (r.padReach === false) {
      const same = !moved && r.padReach0 === false;
      issues.push(issue(same ? "info" : "warning", `${name}: its drop-off pad is on ground the player cannot walk to.`,
        "The player could not collect the scrap the crane drops there" + (same ? ", unless by climbing, as in the original map." : "."),
        same ? "Nothing to do." : "Move the pad to ground connected to the base, or click Plan pad.", { ...at, fix: same ? undefined : "plan-pad" }));
    }
  }
  for (let a = 0; a < cranes.length; a++)
    for (let b = a + 1; b < cranes.length; b++) {
      const A = reps.get(cranes[a].id), B = reps.get(cranes[b].id), d = Math.hypot(A.x - B.x, A.z - B.z);
      if (d < TOWER_NEAR && Math.abs(A.foot - B.foot) < TOWER_SIMILAR)
        issues.push(issue("info", `${cranes[a].name} and ${cranes[b].name} stand ${d.toFixed(0)} m apart at a similar height.`,
          "Their arms may swing through each other. This only looks odd, it does no harm.", "Move one of them if it bothers you.",
          { x: (A.x + B.x) / 2, z: (A.z + B.z) / 2, id: cranes[b].id }));
    }
  const nameOf = (id) => S.base.objById.get(id).name;
  for (const r of craneRelays()) {
    if (!r.close) continue;
    const p = padOf(r.from);
    issues.push(issue("info", `${nameOf(r.from)}: its drop-off pad is within ${NO_PICKUP} m of ${nameOf(r.to)}'s own pad.`,
      `A crane never picks up within ${NO_PICKUP} m of its own pad, so ${nameOf(r.to)} will not carry this scrap on.`,
      `To pass the scrap on, move the pad further from ${nameOf(r.to)}'s pad but keep it within ${nameOf(r.to)}'s reach. Otherwise nothing to do.`,
      { id: r.from, x: p.x, z: p.z }));
  }
}
const sgn = (v) => (v >= 0 ? "+" : "") + v.toFixed(1);
export { sgn };

// ---------------------------------------------------------------- added cranes
export function newSaveId() {
  const used = new Set(Object.values(S.level.objects).map((p) => p.save_id).filter(Boolean));
  for (;;) {
    const b = crypto.getRandomValues(new Uint8Array(16));
    const id = Array.from(b, (v) => v.toString(16).padStart(2, "0")).join("");
    if (!used.has(id)) return id;
  }
}

// Mirror the added cranes of the level into the base object list, so every object loop sees them.
export function syncAddedCranes() {
  const B = S.base;
  B.meta.objects = B.meta.objects.filter((o) => !o.added);
  for (const [id, o] of [...B.objById]) if (o.added) B.objById.delete(id);
  for (const [id, p] of Object.entries(S.level.objects || {})) {
    if (!p.added) continue;
    const src = B.objById.get(p.source) || B.objById.get(DEFAULT_SOURCE);
    if (!p.pad) p.pad = { x: p.x, z: p.z + 30 };
    const bo = Object.assign({}, src, { id, name: p.name || "Crane", added: true, source: src.id, scene_path: null,
      x: p.x, z: p.z, yaw: p.yaw, lift: ROOT_LIFT, pad: { x: p.pad.x, z: p.pad.z, y: null, ground: null, local: null } });
    B.meta.objects.push(bo); B.objById.set(id, bo);
  }
}

// "Crane (3)", "Crane (4)", ...: the builder names the clone's GameObject "Machine_Crane (N)" with the next free N
export function nextCraneName() {
  const names = new Set(S.base.meta.objects.map((o) => o.name));
  for (let k = 1; ; k++) if (!names.has(`Crane (${k})`)) return `Crane (${k})`;
}

// Cells where a pad for a crane standing at (x, z) could go: within reach (3.2 to 40 m) and at most 7 m higher than
// the crane's base (lower is fine). Calls fn(k, cx, cz, dist, dy) for each valid cell (cx, cz = cell centre).
function eachValidPadCell(x, z, liftRoot, padLiftM, fn) {
  const { x0, z0 } = S.base, H = S.H, foot = bilinear(H, x0, z0, x, z) + liftRoot;
  const ia = Math.max(0, Math.floor(x - REACH_MAX - x0)), ib = Math.min(N - 1, Math.floor(x + REACH_MAX - x0));
  const ja = Math.max(0, Math.floor(z - REACH_MAX - z0)), jb = Math.min(N - 1, Math.floor(z + REACH_MAX - z0));
  for (let j = ja; j <= jb; j++)
    for (let i = ia; i <= ib; i++) {
      const cx = x0 + i + 0.5, cz = z0 + j + 0.5, d = Math.hypot(cx - x, cz - z);
      if (d < REACH_MIN || d > REACH_MAX) continue;
      const dy = H[j * N + i] + padLiftM - foot;
      if (dy <= PAD_HI) fn(j * N + i, cx, cz, d, dy);
    }
  return { ia, ib, ja, jb };
}

// Choose a pad for a crane at (x, z). Every map cell within reach is tried, so a valid pad is found whenever one
// exists. Among the valid cells the planner prefers a margin from the height limits, walkable gentle ground outside
// buildings and the base, near the base and about 34 m out (like the shipped pads).
// Returns { x, z } or null when no ground within reach is at a usable height.
export function planPad(x, z, liftRoot = ROOT_LIFT, padLiftM = PAD_LIFT) {
  const b = baseAt(), D = S.derived;
  let best = null;
  eachValidPadCell(x, z, liftRoot, padLiftM, (k, cx, cz, dist, dy) => {
    const toBase = Math.hypot(cx - b.x, cz - b.z);
    let score = toBase * 0.5 + Math.abs(dist - 34) * 0.5;
    if (dy > PAD_HI - 1) score += 100;                  // keep a margin from the limit
    if (dy < PAD_LO) score += 20 + (PAD_LO - dy);       // allowed, but the load falls the rest of the way
    if (dist < REACH_MIN + 1) score += 100;
    if (toBase < b.radius) score += 400;
    if (D.reach && !D.reach[k]) score += 300;
    if (D.slope && D.slope[k] > PAD_MAX_SLOPE) score += 200;
    if (!best || score < best.score) best = { score, x: cx, z: cz, k };
  });
  if (best && inBuilding(best.x, best.z)) {            // buildings only for the finalists (costly per cell)
    let alt = null;
    eachValidPadCell(x, z, liftRoot, padLiftM, (k, cx, cz, dist, dy) => {
      if (alt && alt.d <= Math.hypot(cx - best.x, cz - best.z)) return;
      if ((D.reach && !D.reach[k]) || (D.slope && D.slope[k] > PAD_MAX_SLOPE) || dy > PAD_HI - 1) return;
      if (!inBuilding(cx, cz)) alt = { x: cx, z: cz, d: Math.hypot(cx - best.x, cz - best.z) };
    });
    if (alt) best = alt;
  }
  return best ? { x: round2(best.x), z: round2(best.z) } : null;
}

// Map cells where this crane's pad could go (see eachValidPadCell): a Uint8Array over the tile with its cell box.
// Cached per crane, crane position and ground.
let maskCache = null;
export function padMask(id) {
  const bo = S.base.objById.get(id), p = place(id);
  const key = `${id}|${p.x}|${p.z}|${S.composeGen}`;
  if (maskCache && maskCache.key === key) return maskCache;
  const M = new Uint8Array(N * N);
  let n = 0;
  const box = eachValidPadCell(p.x, p.z, bo.lift, padLift(bo), (k) => { M[k] = 1; n++; });
  maskCache = Object.assign({ key, M, n }, box);
  return maskCache;
}
const round2 = (v) => Math.round(v * 100) / 100;

// The crane's yaw that puts the pad at the same local bearing as on the crane it clones.
export function yawFor(sourceBo, x, z, pad) {
  const loc = sourceBo.pad.local || [0, 0, 1];
  const bearing = Math.atan2(pad.x - x, pad.z - z) * deg, localBearing = Math.atan2(loc[0], loc[2]) * deg;
  return Math.round(((bearing - localBearing + 540) % 360 - 180) * 1000) / 1000;
}

// Lower the sculpt layer wherever the swept ground rises into the cargo (to the safe carry height minus 0.5 m).
// One undo step. Roads, building pads and the base plateau still win over the sculpt layer. The ground the build
// writes (the exact composition from the server) does not follow the sculpt layer one to one, so after each pass
// this waits for it and lowers what still sticks out, up to three passes.
export async function clearSweep(id) {
  const { history, GridStroke } = await import("./history.js");
  const { recompose } = await import("./app.js");
  const st = new GridStroke(`Lower the ground in the path of ${S.base.objById.get(id).name}`, () => S.sculpt, recompose);
  const exactReady = async (gen) => {
    for (let t = 0; t < 60 && !(S.exact && S.composeGen === gen); t++) await new Promise((r) => setTimeout(r, 100));
    return S.exact && S.composeGen === gen;
  };
  let n = 0, prev = null;
  const bp = baseAt();
  for (let pass = 0; pass < 3; pass++) {
    const g = craneGeom(id), target = g.limit - 0.5 - 0.25 * pass, H = S.H, Sc = S.sculpt, seen = new Map();
    let m = 0;
    sweepCells(g, (k, i, j) => {
      if (H[k] <= (pass ? g.limit : target)) return;
      if (prev && !(prev.get(k) - H[k] > 0.05)) return;  // did not follow the last pass: held by something else
      // Pads, roads and building footings take their height from the ground around them, so lowering the sculpting
      // under them can still lower them: each cell is tried once and left alone in the next pass if it did not
      // follow. Only the base plateau never follows. Each pass lowers by at most the excess, so this stays bounded.
      if (Math.hypot(S.base.x0 + i + 0.5 - bp.x, S.base.z0 + j + 0.5 - bp.z) < bp.plateau_inner) return;
      seen.set(k, H[k]);
      Sc[k] -= H[k] - target; sculptClamp(S.base, S.terrain, Sc, k); m++;
      st.touch(i, i, j, j);
    });
    if (!m) break;
    n += m; prev = seen;
    recompose();
    if (!(await exactReady(S.composeGen))) break;
  }
  const cmd = st.finish();
  if (cmd) history.push(cmd);
  document.dispatchEvent(new CustomEvent("panel-refresh"));
  return { lowered: n, left: sweep(craneGeom(id)).count };
}
