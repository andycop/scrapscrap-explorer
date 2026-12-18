// SPDX-License-Identifier: GPL-3.0-or-later
// Browser mirror of editor/compose.py for live preview. compose.py is the source of truth; keep the two in step.
// Grids are 600 x 600, row-major [z][x], cell (j, i) centred at x = x0 + i + 0.5, z = z0 + j + 0.5.

export const N = 600;
export const ROAD_DEFAULTS = { width: 6, falloff: 6, max_grade: 12, smooth: 8 };
export const PAD_DEFAULTS = { enabled: false, margin: 2, feather: 6, height: null };
export const BASE_SAME_M = 1e-6;          // compose.py BASE_SAME_M: a base offset or lift this small counts as none
export const BASE_FEATHER_RANGE = [2, 40];     // compose.py BASE_FEATHER_RANGE: the base's own blend width (level.base.feather)
export const REST_BASE_GUARD = 2;         // compose.py REST_BASE_GUARD: with "rest", a pad has its full effect from here outside the plateau

// The outer radius of the blend round the base's plateau (compose.py base_outer): the base data's, or the plateau's
// inner radius plus the level's own feather (level.base.feather, when it is a number).
export function baseOuter(b, level) {
  const f = level && level.base && typeof level.base === "object" ? level.base.feather : null;
  return typeof f === "number" && Number.isFinite(f) && !(Math.abs(f - (b.plateau_outer - b.plateau_inner)) <= BASE_SAME_M) ? b.plateau_inner + f : b.plateau_outer;
}

export function sstep(a, b, v) {
  let t = (v - a) / Math.max(b - a, 1e-9);
  t = t < 0 ? 0 : t > 1 ? 1 : t;
  return t * t * (3 - 2 * t);
}

export function bilinear(A, x0, z0, x, z) {
  let fx = x - x0 - 0.5, fz = z - z0 - 0.5;
  fx = Math.min(Math.max(fx, 0), N - 1.001); fz = Math.min(Math.max(fz, 0), N - 1.001);
  const i = Math.floor(fx), j = Math.floor(fz), u = fx - i, v = fz - j, k = j * N + i;
  return A[k] * (1 - u) * (1 - v) + A[k + 1] * u * (1 - v) + A[k + N] * (1 - u) * v + A[k + N + 1] * u * v;
}

// ---------------------------------------------------------------- roads

function catmull(p0, p1, p2, p3, t) {
  const t2 = t * t, t3 = t2 * t;
  return 0.5 * (2 * p1 + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3);
}

export function roadSamples(points) {
  const n = points.length, out = [];
  for (let k = 0; k < n - 1; k++) {
    const p0 = points[Math.max(k - 1, 0)], p1 = points[k], p2 = points[k + 1], p3 = points[Math.min(k + 2, n - 1)];
    const m = Math.max(1, Math.ceil(Math.hypot(p2[0] - p1[0], p2[1] - p1[1])));
    for (let i = 0; i < m; i++) {
      const t = i / m;
      out.push([catmull(p0[0], p1[0], p2[0], p3[0], t), catmull(p0[1], p1[1], p2[1], p3[1], t)]);
    }
  }
  out.push([points[n - 1][0], points[n - 1][1]]);
  return out;
}

export function roadProfile(S, H, x0, z0, maxGrade, smooth) {
  const n = S.length, s = new Float64Array(n), h = new Float64Array(n);
  for (let k = 1; k < n; k++) s[k] = s[k - 1] + Math.hypot(S[k][0] - S[k - 1][0], S[k][1] - S[k - 1][1]);
  for (let k = 0; k < n; k++) h[k] = bilinear(H, x0, z0, S[k][0], S[k][1]);
  const g = Math.max(maxGrade, 0.1) / 100, sig = Math.max(smooth, 0.5);
  const hs = new Float64Array(n), p = new Float64Array(n);
  for (let a = 0; a < n; a++) {
    let sw = 0, sh = 0;
    for (let b = 0; b < n; b++) {
      const d = (s[a] - s[b]) / sig;
      if (d > 8 || d < -8) continue;           // exp(-32) is below double resolution of the sum
      const w = Math.exp(-0.5 * d * d); sw += w; sh += w * h[b];
    }
    hs[a] = sh / sw;
  }
  for (let a = 0; a < n; a++) {
    let up = Infinity, lo = -Infinity;
    for (let b = 0; b < n; b++) {
      const ds = Math.abs(s[a] - s[b]);
      const u = hs[b] + g * ds, l = hs[b] - g * ds;
      if (u < up) up = u; if (l > lo) lo = l;
    }
    p[a] = (up + lo) / 2;
  }
  return { s, h, p };
}

// Cells a road touches, with the nearest sample segment k, the position t along it and the blend weight w.
// This depends only on the road's shape, so it is cached by shape; the heights come from the profile each time.
function roadGeometry(S, hw, fo, x0, z0, scratch) {
  const R = hw + fo + 1, best = scratch.best, seg = scratch.seg, tt = scratch.target, touched = scratch.touched;
  let nt = 0;
  for (let k = 0; k < S.length - 1; k++) {
    const ax = S[k][0], az = S[k][1], bx = S[k + 1][0], bz = S[k + 1][1];
    const i0 = Math.max(0, Math.floor(Math.min(ax, bx) - R - x0)), i1 = Math.min(N - 1, Math.ceil(Math.max(ax, bx) + R - x0));
    const j0 = Math.max(0, Math.floor(Math.min(az, bz) - R - z0)), j1 = Math.min(N - 1, Math.ceil(Math.max(az, bz) + R - z0));
    const ex = bx - ax, ez = bz - az, L2 = ex * ex + ez * ez;
    for (let j = j0; j <= j1; j++) {
      const cz = z0 + j + 0.5;
      for (let i = i0; i <= i1; i++) {
        const cx = x0 + i + 0.5;
        let t = L2 > 1e-12 ? ((cx - ax) * ex + (cz - az) * ez) / L2 : 0;
        t = t < 0 ? 0 : t > 1 ? 1 : t;
        const d = Math.hypot(cx - (ax + t * ex), cz - (az + t * ez));
        const c = j * N + i;
        if (best[c] === Infinity) touched[nt++] = c;
        if (d < best[c]) { best[c] = d; seg[c] = k; tt[c] = t; }
      }
    }
  }
  const cells = [], segs = [], ts = [], ws = [];
  for (let q = 0; q < nt; q++) {
    const c = touched[q], d = best[c];
    if (d < hw + fo) { cells.push(c); segs.push(seg[c]); ts.push(tt[c]); ws.push(1 - sstep(hw, hw + fo, d)); }
    best[c] = Infinity;
  }
  return { cells: Int32Array.from(cells), segs: Int32Array.from(segs), ts: Float64Array.from(ts), ws: Float64Array.from(ws) };
}

function cachedGeometry(scratch, key, make) {
  const C = scratch.geo;
  let g = C.get(key);
  if (!g) { g = make(); C.set(key, g); if (C.size > 16) C.delete(C.keys().next().value); }
  return g;
}

export function applyRoad(H, road, x0, z0, scratch, infl = null) {
  const r = Object.assign({}, ROAD_DEFAULTS, road);
  const pts = road.points || [];
  if (pts.length < 2) return null;
  const hw = Math.max(r.width, 0.5) / 2, fo = Math.max(r.falloff, 0.5);
  const key = JSON.stringify([pts, hw, fo, x0, z0]);
  const geo = cachedGeometry(scratch, key, () => { const S = roadSamples(pts); return { S, ...roadGeometry(S, hw, fo, x0, z0, scratch) }; });
  const S = geo.S;
  // the profile only changes when the ground under the samples (or the grade settings) changed
  const pk = `${key}|${r.max_grade}|${r.smooth}`;
  let prof = scratch.prof.get(pk);
  const h = new Float64Array(S.length);
  for (let k = 0; k < S.length; k++) h[k] = bilinear(H, x0, z0, S[k][0], S[k][1]);
  if (!prof || prof.h.length !== h.length || prof.h.some((v, k) => v !== h[k])) {
    prof = roadProfile(S, H, x0, z0, r.max_grade, r.smooth);
    scratch.prof.set(pk, prof);
    if (scratch.prof.size > 16) scratch.prof.delete(scratch.prof.keys().next().value);
  }
  const p = prof.p, { cells, segs, ts, ws } = geo;
  for (let q = 0; q < cells.length; q++) {
    const c = cells[q], k = segs[q], t = ts[q];
    H[c] += (p[k] + t * (p[k + 1] - p[k]) - H[c]) * ws[q];
    if (infl) infl[c] *= 1 - ws[q];
  }
  return { S, ...prof };
}

// ---------------------------------------------------------------- pads

export function padCells(x0, z0, x, z, yaw, hx, hz, margin, feather) {
  const R = Math.hypot(hx, hz) + margin + feather + 1;
  return {
    i0: Math.max(0, Math.floor(x - R - x0)), i1: Math.min(N - 1, Math.ceil(x + R - x0)),
    j0: Math.max(0, Math.floor(z - R - z0)), j1: Math.min(N - 1, Math.ceil(z + R - z0)),
  };
}

// guard (the foundation "rest" only; compose.py base_yield): { x, z, r0, r1 }, the base's centre and the ring over
// which a pad takes effect: none of it within r0 of the centre, all of it from r1.
export function applyPad(H, x0, z0, x, z, yaw, hx, hz, margin, feather, height, infl = null, guard = null) {
  margin = Math.max(margin, 0); feather = Math.max(feather, 0.5);
  const { i0, i1, j0, j1 } = padCells(x0, z0, x, z, yaw, hx, hz, margin, feather);
  if (i0 > i1 || j0 > j1) return null;
  const c = Math.cos(yaw * Math.PI / 180), s = Math.sin(yaw * Math.PI / 180);
  const W = i1 - i0 + 1, D = new Float64Array(W * (j1 - j0 + 1));
  const inside = [];
  for (let j = j0; j <= j1; j++) {
    const dz = z0 + j + 0.5 - z;
    for (let i = i0; i <= i1; i++) {
      const dx = x0 + i + 0.5 - x;
      const lx = c * dx - s * dz, lz = s * dx + c * dz;
      const d = Math.hypot(Math.max(Math.abs(lx) - hx, 0), Math.max(Math.abs(lz) - hz, 0));
      D[(j - j0) * W + (i - i0)] = d;
      if (d <= 0) inside.push(H[j * N + i]);
    }
  }
  let ph;
  if (height != null) ph = height;
  else if (inside.length) {
    inside.sort((a, b) => a - b);
    const m = inside.length >> 1;
    ph = inside.length % 2 ? inside[m] : (inside[m - 1] + inside[m]) / 2;
  } else ph = bilinear(H, x0, z0, x, z);
  for (let j = j0; j <= j1; j++)
    for (let i = i0; i <= i1; i++) {
      let w = 1 - sstep(margin, margin + feather, D[(j - j0) * W + (i - i0)]);
      if (guard && w > 0) w *= sstep(guard.r0, guard.r1, Math.hypot(x0 + i + 0.5 - guard.x, z0 + j + 0.5 - guard.z));
      if (w > 0) { const k = j * N + i; H[k] += (ph - H[k]) * w; if (infl) infl[k] *= 1 - w; }
    }
  return ph;
}

// ---------------------------------------------------------------- crane pads (foundation "rest" only)
// compose.py CRANE_FOOT, CRANE_PAD, crane_places, crane_foot and apply_crane_pads are the reference: the outline of a
// crane's foot in the crane's own frame, and the pad the editor makes under it with the experimental foundation
// "rest" (the figures of the pad are the editor's own choice).
export const CRANE_FOOT = { cx: 0.214, cz: 1.138, hx: 2.805, hz: 3.428 };
export const CRANE_PAD = { margin: 2, feather: 6 };

// The cranes a level puts in the game as [{ id, x, z, yaw }]: the shipped ones that are not unplaced, then the added.
export function cranePlaces(level, base) {
  const objs = level.objects || {}, out = [], byId = new Map(base.meta.objects.map((o) => [o.id, o]));
  for (const bo of base.meta.objects) {
    if (bo.kind !== "crane" || bo.added) continue;     // (the page lists added cranes in the base objects as well)
    const place = objs[bo.id] || {};
    if (place.unplaced === true) continue;
    out.push({ id: bo.id, x: +(place.x ?? bo.x), z: +(place.z ?? bo.z), yaw: +(place.yaw ?? bo.yaw) });
  }
  for (const [id, spec] of Object.entries(objs)) {
    if (!spec || typeof spec !== "object" || !spec.added || spec.unplaced === true || (byId.has(id) && !byId.get(id).added)) continue;
    const src = byId.get(spec.source || "crane:Machine_Crane");
    const yaw = spec.yaw ?? (src && src.kind === "crane" ? src.yaw : null);
    if (typeof spec.x !== "number" || typeof spec.z !== "number" || typeof yaw !== "number") continue;
    out.push({ id, x: spec.x, z: spec.z, yaw });
  }
  return out;
}

export function craneFoot(x, z, yaw) {
  const c = Math.cos(yaw * Math.PI / 180), s = Math.sin(yaw * Math.PI / 180);
  return [x + c * CRANE_FOOT.cx + s * CRANE_FOOT.cz, z - s * CRANE_FOOT.cx + c * CRANE_FOOT.cz];
}

// ---------------------------------------------------------------- composition

// terrain: stage 1 grid from the server (original or generated + edge blend). Returns {H, roads, pads, cranePads}.
// infl (optional, filled here): how much each cell's ground follows the sculpt layer, 1 = fully, 0 = not at all
// (a road, pad or the base plateau wins there). The sculpt brushes scale their effect by it.
// inflB (optional, needs infl): the same for pads and the base plateau alone (the ground buildings and the base hold).
export function composeHeightmap(ctx) {
  const { base, terrain, sculpt, level, out, scratch, infl = null } = ctx, inflB = infl ? (ctx.inflB || new Float32Array(N * N)) : null;
  const g = base.meta.grid, x0 = g.x0, z0 = g.z0;
  const H = out;
  for (let k = 0; k < N * N; k++) H[k] = terrain[k] + sculpt[k];
  if (infl) { infl.fill(1); inflB.fill(1); }
  const roads = [];
  for (const road of level.roads || []) roads.push(applyRoad(H, road, x0, z0, scratch, infl));
  // the base plateau, at the level's base (level.base {x, z, lift, feather}; compose.py base_place is the reference):
  // the shipped plateau's ground carried to the new centre and raised by lift; nothing is restored at the old place
  const b = base.meta.base, H0 = base.H0, lb = level.base;
  let dx = 0, dz = 0, lift = 0;
  if (lb && typeof lb === "object") {
    dx = +lb.x - b.x; dz = +lb.z - b.z; lift = lb.lift == null ? 0 : +lb.lift;
    if (!(Math.abs(dx) > BASE_SAME_M)) dx = 0;
    if (!(Math.abs(dz) > BASE_SAME_M)) dz = 0;
    if (!(Math.abs(lift) > BASE_SAME_M)) lift = 0;
  }
  const cx = dx === 0 ? b.x : +lb.x, cz = dz === 0 ? b.z : +lb.z, moved = dx !== 0 || dz !== 0, outer = baseOuter(b, level);
  const layBase = () => {
    const R = outer + 1;
    const i0 = Math.max(0, Math.floor(cx - R - x0)), i1 = Math.min(N - 1, Math.ceil(cx + R - x0));
    const j0 = Math.max(0, Math.floor(cz - R - z0)), j1 = Math.min(N - 1, Math.ceil(cz + R - z0));
    for (let j = j0; j <= j1; j++)
      for (let i = i0; i <= i1; i++) {
        const xc = x0 + i + 0.5, zc = z0 + j + 0.5;
        const d = Math.hypot(xc - cx, zc - cz);
        const k = j * N + i;
        const keep = sstep(b.plateau_inner, outer, d);
        let target = moved ? bilinear(H0, x0, z0, xc - dx, zc - dz) : H0[k];
        if (lift !== 0) target += lift;
        H[k] += (target - H[k]) * (1 - keep);
        if (inflB) inflB[k] *= keep;
      }
  };
  // With the foundation "rest" the base comes first and the pads are made on the ground with its blend in it, so a
  // pad in the blend stays level; the plateau itself yields to no pad (guard). Any other foundation: pads, then base.
  const rest = (level.settings || {}).foundation === "rest";
  const guard = rest ? { x: cx, z: cz, r0: b.plateau_inner, r1: b.plateau_inner + REST_BASE_GUARD } : null;
  if (rest) layBase();
  const pads = {};
  const objs = level.objects || {};
  for (const bo of base.meta.objects) {
    if (bo.kind !== "building") continue;
    const place = objs[bo.id] || {};
    const pad = Object.assign({}, PAD_DEFAULTS, place.pad || {});
    if (!pad.enabled || place.unplaced === true) continue;      // an unplaced building has no pad (compose.py)
    const x = place.x ?? bo.x, z = place.z ?? bo.z, yaw = place.yaw ?? bo.yaw;
    pads[bo.id] = applyPad(H, x0, z0, x, z, yaw, bo.hx, bo.hz, pad.margin, pad.feather, pad.height, inflB, guard);
  }
  const cranePads = {};                    // foundation "rest" only: a pad under each placed crane's foot
  if (rest)
    for (const cr of cranePlaces(level, base)) {
      const [fx, fz] = craneFoot(cr.x, cr.z, cr.yaw);
      const ph = applyPad(H, x0, z0, fx, fz, cr.yaw, CRANE_FOOT.hx, CRANE_FOOT.hz, CRANE_PAD.margin, CRANE_PAD.feather, null, inflB, guard);
      if (ph != null) cranePads[cr.id] = ph;
    }
  if (!rest) layBase();
  if (infl) for (let k = 0; k < N * N; k++) infl[k] *= inflB[k];
  const [lo, hi] = base.meta.height_storable || [-140, 559];
  for (let k = 0; k < N * N; k++) { const v = H[k]; if (v < lo + 0.01) H[k] = lo + 0.01; else if (v > hi - 0.01) H[k] = hi - 0.01; }
  return { H, roads, pads, cranePads };
}

// ---------------------------------------------------------------- sane sculpt values
// The sculpt layer may move the ground anywhere the game's height field can store (base meta height_storable, the
// int16 range of the file, 1 cm inside as compose clamps it), and no further. Every tool that writes the layer goes
// through sculptClamp.
export function storable(base) { const [a, b] = base.meta.height_storable || [-140, 559]; return [a + 0.01, b - 0.01]; }
export function sculptRange(base, t) {
  const [lo, hi] = storable(base);
  return [Math.min(0, lo - t), Math.max(0, hi - t)];
}
export function sculptClamp(base, terrain, D, k) {
  const v = D[k];
  if (!(v === v)) { D[k] = 0; return; }                  // NaN
  const [lo, hi] = sculptRange(base, terrain[k]);
  if (v < lo) D[k] = lo; else if (v > hi) D[k] = hi;
}
// Clamp the whole layer; returns how many cells changed.
export function sculptClampAll(base, terrain, D) {
  let n = 0;
  for (let k = 0; k < D.length; k++) { const v = D[k]; sculptClamp(base, terrain, D, k); if (D[k] !== v) n++; }
  return n;
}

export function makeScratch() {
  const best = new Float64Array(N * N).fill(Infinity);
  return { best, target: new Float64Array(N * N), seg: new Int32Array(N * N), touched: new Int32Array(N * N), geo: new Map(), prof: new Map() };
}
