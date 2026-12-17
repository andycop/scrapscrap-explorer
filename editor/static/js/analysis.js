// SPDX-License-Identifier: GPL-3.0-or-later
// Derived grids and validation: slope, reachability from the base, estimated scrap piles, contours, issues.
import { N, bilinear } from "./compose.js";
import { S, place, isMoved, isUnplaced, placedObjects, KIND_INFO, OBJ_KINDS, economy, fmt, baseAt, startAt } from "./state.js";
import { craneIssues } from "./cranes.js";
import { sculptIssues } from "./sculptcheck.js";
import { clashIssues } from "./clash.js";
import { issue, plural, metres } from "./issues.js";

export function computeSlope(H, out) {
  for (let j = 0; j < N; j++) {
    const ja = j > 0 ? j - 1 : j, jb = j < N - 1 ? j + 1 : j;
    for (let i = 0; i < N; i++) {
      const ia = i > 0 ? i - 1 : i, ib = i < N - 1 ? i + 1 : i;
      const gx = (H[j * N + ib] - H[j * N + ia]) / (ib - ia);
      const gz = (H[jb * N + i] - H[ja * N + i]) / (jb - ja);
      out[j * N + i] = Math.atan(Math.sqrt(gx * gx + gz * gz)) * 57.29577951308232;
    }
  }
  return out;
}

// Flood fill over the terrain from the base: a step between neighbouring cells is walkable when its grade is
// within the maximum walkable slope. Pass the ground plus pile heights to let piles count as walkable.
// from: where the flood starts ({x, z}), the level's base by default.
export function computeReach(H, maxSlopeDeg, out, from = null) {
  out.fill(0);
  const b = from || baseAt(), { x0, z0 } = S.base;
  const start = Math.floor(b.z - z0) * N + Math.floor(b.x - x0);
  const t = Math.tan(maxSlopeDeg * Math.PI / 180), td = t * Math.SQRT2;
  const q = new Int32Array(N * N); let qh = 0, qt = 0;
  q[qt++] = start; out[start] = 1;
  const DI = [1, -1, 0, 0, 1, 1, -1, -1], DJ = [0, 0, 1, -1, 1, -1, 1, -1];
  while (qh < qt) {
    const c = q[qh++], i = c % N, j = (c - i) / N, h = H[c];
    for (let d = 0; d < 8; d++) {
      const ii = i + DI[d], jj = j + DJ[d];
      if (ii < 0 || jj < 0 || ii >= N || jj >= N) continue;
      const n = jj * N + ii;
      if (out[n]) continue;
      if (Math.abs(H[n] - h) <= (d < 4 ? t : td)) { out[n] = 1; q[qt++] = n; }
    }
  }
  return out;
}

// Separable gaussian blur of a grid (sigma in cells = metres).
export function gaussianBlur(src, sigma, out, tmp) {
  const r = Math.max(1, Math.ceil(sigma * 3)), K = new Float64Array(2 * r + 1);
  let ks = 0;
  for (let k = -r; k <= r; k++) { K[k + r] = Math.exp(-0.5 * (k / sigma) ** 2); ks += K[k + r]; }
  for (let j = 0; j < N; j++)
    for (let i = 0; i < N; i++) {
      let s = 0, w = 0;
      for (let k = -r; k <= r; k++) { const ii = i + k; if (ii >= 0 && ii < N) { s += src[j * N + ii] * K[k + r]; w += K[k + r]; } }
      tmp[j * N + i] = s / w;
    }
  for (let j = 0; j < N; j++)
    for (let i = 0; i < N; i++) {
      let s = 0, w = 0;
      for (let k = -r; k <= r; k++) { const jj = j + k; if (jj >= 0 && jj < N) { s += tmp[jj * N + i] * K[k + r]; w += K[k + r]; } }
      out[j * N + i] = s / w;
    }
  return out;
}

// Estimated pile height: pieces per cell times bulk volume per piece, spread with a gaussian of sigma metres.
export function computePile(pour, volPerPiece, sigma, out, tmp) {
  const r = Math.max(1, Math.ceil(sigma * 3)), K = new Float64Array(2 * r + 1);
  let ks = 0;
  for (let k = -r; k <= r; k++) { K[k + r] = Math.exp(-0.5 * (k / sigma) ** 2); ks += K[k + r]; }
  for (let k = 0; k < K.length; k++) K[k] /= ks;
  for (let j = 0; j < N; j++) {
    const row = j * N;
    for (let i = 0; i < N; i++) {
      let s = 0;
      for (let k = -r; k <= r; k++) { const ii = i + k; if (ii >= 0 && ii < N) s += pour[row + ii] * K[k + r]; }
      tmp[row + i] = s;
    }
  }
  for (let j = 0; j < N; j++)
    for (let i = 0; i < N; i++) {
      let s = 0;
      for (let k = -r; k <= r; k++) { const jj = j + k; if (jj >= 0 && jj < N) s += tmp[jj * N + i] * K[k + r]; }
      out[j * N + i] = s * volPerPiece;
    }
  return out;
}

// Recompute the pile estimate inside a cell rectangle only (used while pouring).
export function computePileRect(pour, volPerPiece, sigma, out, tmp, i0, i1, j0, j1) {
  const r = Math.max(1, Math.ceil(sigma * 3)), K = new Float64Array(2 * r + 1);
  let ks = 0;
  for (let k = -r; k <= r; k++) { K[k + r] = Math.exp(-0.5 * (k / sigma) ** 2); ks += K[k + r]; }
  for (let k = 0; k < K.length; k++) K[k] /= ks;
  const a0 = Math.max(0, i0 - r), a1 = Math.min(N - 1, i1 + r), b0 = Math.max(0, j0 - r), b1 = Math.min(N - 1, j1 + r);
  for (let j = Math.max(0, b0 - r); j <= Math.min(N - 1, b1 + r); j++)
    for (let i = a0; i <= a1; i++) {
      let s = 0;
      for (let k = -r; k <= r; k++) { const ii = i + k; if (ii >= 0 && ii < N) s += pour[j * N + ii] * K[k + r]; }
      tmp[j * N + i] = s;
    }
  for (let j = b0; j <= b1; j++)
    for (let i = a0; i <= a1; i++) {
      let s = 0;
      for (let k = -r; k <= r; k++) { const jj = j + k; if (jj >= 0 && jj < N) s += tmp[jj * N + i] * K[k + r]; }
      out[j * N + i] = s * volPerPiece;
    }
}

// Marching squares over cell centres. Returns { minor: Float32Array, major: Float32Array } of x1,z1,x2,z2.
export function computeContours(H, interval, majorEvery) {
  const { x0, z0 } = S.base;
  const minor = [], major = [];
  for (let j = 0; j < N - 1; j++) {
    for (let i = 0; i < N - 1; i++) {
      const k = j * N + i;
      const a = H[k], b = H[k + 1], c = H[k + N + 1], d = H[k + N];
      const lo = Math.min(a, b, c, d), hi = Math.max(a, b, c, d);
      let lv = Math.ceil(lo / interval) * interval;
      for (; lv < hi; lv += interval) {
        const pts = [];
        const X = x0 + i + 0.5, Z = z0 + j + 0.5;
        if ((a < lv) !== (b < lv)) pts.push(X + (lv - a) / (b - a), Z);
        if ((b < lv) !== (c < lv)) pts.push(X + 1, Z + (lv - b) / (c - b));
        if ((d < lv) !== (c < lv)) pts.push(X + (lv - d) / (c - d), Z + 1);
        if ((a < lv) !== (d < lv)) pts.push(X, Z + (lv - a) / (d - a));
        const isMajor = Math.abs(lv / (interval * majorEvery) - Math.round(lv / (interval * majorEvery))) < 1e-6;
        const arr = isMajor ? major : minor;
        if (pts.length >= 4) arr.push(pts[0], pts[1], pts[2], pts[3]);
        if (pts.length === 8) arr.push(pts[4], pts[5], pts[6], pts[7]);
      }
    }
  }
  return { minor: new Float32Array(minor), major: new Float32Array(major) };
}

export function maxAround(A, x, z, r) {
  const { x0, z0 } = S.base;
  let m = 0;
  for (let j = Math.floor(z - r - z0); j <= Math.floor(z + r - z0); j++)
    for (let i = Math.floor(x - r - x0); i <= Math.floor(x + r - x0); i++) {
      if (i < 0 || j < 0 || i >= N || j >= N) continue;
      if (Math.hypot(x0 + i + 0.5 - x, z0 + j + 0.5 - z) > r + 0.5) continue;
      m = Math.max(m, A[j * N + i]);
    }
  return m;
}

export function objectReport(id) {
  const bo = S.base.objById.get(id), p = place(id), D = S.derived, { x0, z0 } = S.base;
  const out = { ground: bilinear(S.H, x0, z0, p.x, p.z) };
  const i = Math.floor(p.x - x0), j = Math.floor(p.z - z0);
  const inside = i >= 0 && j >= 0 && i < N && j < N;
  out.inside = inside;
  if (inside && D.slope) out.slope = D.slope[j * N + i];
  if (inside && D.reach) out.reach = !!D.reach[j * N + i];
  if (D.pile && (bo.kind === "puzzle" || bo.kind === "relic")) out.cover = maxAround(D.pile, p.x, p.z, 2.5);
  const b = baseAt();
  out.baseDist = Math.hypot(p.x - b.x, p.z - b.z);
  return out;
}

export function footprintRadius(bo) {
  return bo.kind === "building" ? Math.hypot(bo.hx, bo.hz) : bo.radius || 1;
}

// Validation: a list of issues (issues.js: level, what, why, todo, id, x, z, fix, blocks), errors first.
export function computeIssues() {
  const issues = [];
  const st = S.level.settings, D = S.derived, b = baseAt();
  const maxSlope = +st.max_walk_slope || 45, coverMin = Number.isFinite(+st.cover_min) && st.cover_min !== null && st.cover_min !== "" ? +st.cover_min : 1;
  const generated = S.level.terrain.mode === "generated";
  D.cover = {};
  let noPad = 0;
  for (const bo of S.base.meta.objects) {
    if (isUnplaced(bo.id)) continue;                     // left out of the game: nothing to check
    const p = place(bo.id), r = objectReport(bo.id), name = label(bo);
    const at = { id: bo.id, x: p.x, z: p.z };
    const add = (level, what, why, todo, extra = {}) => issues.push(issue(level, `${name} ${what}`, why, todo, { ...at, ...extra }));
    const putBack = bo.added ? undefined : "reset";
    if (!r.inside) continue;                             // off the map (moves are held at its edge): nothing to check
    const reachR = bo.kind === "building" ? Math.min(bo.hx, bo.hz) : 0;
    if (r.baseDist < b.radius + reachR) {
      if (bo.kind === "crane")                           // cranes keep out of the base (a crane rule)
        add("error", `stands inside the base (${r.baseDist.toFixed(0)} m from its centre).`, "The base area has to stay clear for the player.",
          "Move it outside the green circle" + (putBack ? ", or click Put back." : "."), { fix: putBack });
      else
        add("info", `stands inside the base (${r.baseDist.toFixed(0)} m from its centre).`, "The original map keeps the base clear. How it plays with something there is for you to find out.",
          "Nothing to do unless you want it elsewhere" + (putBack ? ": Put back returns it to its original place." : "."), { fix: putBack });
    }
    if (r.cover !== undefined) {
      D.cover[bo.id] = r.cover;
      if (r.cover < coverMin)
        add("info", `is not buried: about ${r.cover.toFixed(1)} m of scrap covers it, ${coverMin} m is set in Level settings.`,
          "Puzzle terminals and relics are meant to be dug out, so one in plain sight is found too easily.",
          "Pour more scrap over it with the Scrap pourer (P).");
    }
    const what = KIND_INFO[bo.kind].one.toLowerCase();
    const soft = bo.kind === "crane" ? "warning" : "info";   // crane checks stay as they were (crane rules)
    if (bo.kind !== "building") {
      if (!r.reach) {
        const j0 = Math.floor(bo.z - S.base.z0), i0 = Math.floor(bo.x - S.base.x0);
        const wasUnreachable = D.reach0 && !D.reach0[j0 * N + i0] && !isMoved(bo.id);
        if (wasUnreachable)
          add(soft, "stands on ground that cannot be walked to from the base, as in the original map.",
            "The player probably gets there by climbing, as in the original.", "Nothing to do unless you want an easier way up.");
        else
          add(soft, "stands on ground the player cannot walk to from the base.",
            `Without a walkable way there the player may never reach this ${what}.`,
            "Move it to ground connected to the base, or make a way up with the Sculpt brush or a road." + (putBack ? " Put back returns it to its original place." : ""),
            { fix: putBack });
      }
      else if (r.slope > maxSlope)
        add(soft, `stands on steep ground (${r.slope.toFixed(0)} degrees).`,
          "On a slope this steep part of it hangs in the air or sinks into the ground.",
          "Move it to flatter ground, or flatten the ground under it with the Sculpt brush (Flatten).");
    } else {
      const pad = p.pad || {};
      if (!pad.enabled && isMoved(bo.id))
        add("info", "was moved but has no pad.", "Without a flat pad under it, it may float above the ground or sink into it.",
          "Click Add pad to flatten the ground under it.", { fix: "pad-one" });
      else if (!pad.enabled && generated) noPad++;
      if (!r.reach)
        add("info", "stands on ground that cannot be walked to from the base.", "The player cannot get to it.",
          "Fine if you meant it. Otherwise move it, or make a way up with the Sculpt brush or a road.");
    }
  }
  // overlaps: only pairs involving a moved object (the shipped map places some safes inside huts on purpose)
  const boxes = placedObjects().map((bo) => {
    const p = place(bo.id), hx = bo.kind === "building" ? bo.hx : bo.radius || 1, hz = bo.kind === "building" ? bo.hz : bo.radius || 1;
    return { bo, x: p.x, z: p.z, yaw: bo.kind === "building" ? p.yaw : 0, hx, hz, moved: isMoved(bo.id) };
  });
  for (let a = 0; a < boxes.length; a++) {
    if (!boxes[a].moved) continue;
    for (let c = 0; c < boxes.length; c++) {
      if (c === a || (boxes[c].moved && c < a)) continue;
      const A = boxes[a], B = boxes[c];
      if (A.bo.kind === "building" || B.bo.kind === "building") continue;   // buildings: clash.js, by their real outline
      if (Math.hypot(A.x - B.x, A.z - B.z) > Math.hypot(A.hx, A.hz) + Math.hypot(B.hx, B.hz)) continue;
      if (obbOverlap(A, B))
        issues.push(issue("info", `${label(A.bo)} overlaps ${label(B.bo, true)}.`, "Overlapping things push into each other in the game, and pieces can be thrown around.",
          "Move one of them apart.", { x: A.x, z: A.z, id: A.bo.id }));
    }
  }
  if (noPad)
    issues.push(issue("info", `${plural(noPad, "building")} on the generated terrain ${noPad === 1 ? "has" : "have"} no pad.`,
      "They keep their original height, so on the new ground they may float or sink.", "Click Pad all to give every building a flat pad.",
      { fix: "pad-all", tool: "kind-building" }));
  const e = economy();
  if (e.remaining > 0.5)
    issues.push(issue("info", `${plural(Math.round(e.remaining), "loose scrap piece")} of the map's ${fmt.int(e.budget)} ${Math.round(e.remaining) === 1 ? "is" : "are"} not poured.`,
      "The build places the scrap that is poured and leaves the rest out of the level.",
      "Nothing to do unless you want them in the level: pour them, or click Distribute to spread them over the existing piles.", { fix: "distribute", tool: "pour" }));
  const away = S.base.meta.objects.filter((bo) => isUnplaced(bo.id));
  if (away.length) {
    const parts = OBJ_KINDS.map((k) => [k, away.filter((bo) => bo.kind === k).length]).filter(([, n]) => n)
      .map(([k, n]) => plural(n, KIND_INFO[k].one.toLowerCase()));
    issues.push(issue("info", `${plural(away.length, "object")} ${away.length === 1 ? "is" : "are"} unplaced (${parts.join(", ")}).`,
      "Unplaced objects are left out of the level when it is built.", "Nothing to do unless you want them in the level: place them from the Unplaced list under Objects (O).",
      { tool: "select" }));
  }
  if (e.remaining < -0.5)
    issues.push(issue("info", `${fmt.int(e.budget - e.remaining)} loose scrap pieces are poured, ${fmt.int(-e.remaining)} more than the game's ${fmt.int(e.budget)}.`,
      "The build adds copies of the map's own pieces for the difference. Big heaps slow the game while they are being disturbed, more so on slower computers.",
      "Nothing to do unless you want fewer: erase some, or click Trim to take the difference away evenly.", { fix: "trim", tool: "pour" }));
  // scrap on unreachable or steep ground
  if (D.reach && D.slope) {
    const sp = startAt();
    let unreach = 0, steep = 0, atSpawn = 0, ux = 0, uz = 0, sx = 0, sz = 0, umax = 0, smax = 0;
    const { x0, z0 } = S.base, P = S.pour;
    for (let j = 0; j < N; j++)
      for (let i = 0; i < N; i++) {
        const k = j * N + i, v = P[k];
        if (v <= 0) continue;
        if (!D.reach[k]) { unreach += v; if (v > umax) { umax = v; ux = x0 + i + 0.5; uz = z0 + j + 0.5; } }
        else if (D.slope[k] > maxSlope) { steep += v; if (v > smax) { smax = v; sx = x0 + i + 0.5; sz = z0 + j + 0.5; } }
        if (Math.hypot(x0 + i + 0.5 - sp.x, z0 + j + 0.5 - sp.z) < 3) atSpawn += v;
      }
    const u0 = D.unreach0 || 0;
    if (unreach >= 1)
      issues.push(issue("info",
        `${fmt.int(unreach)} pieces of scrap lie on ground the player cannot walk to (the original map has ${fmt.int(u0)}).`,
        "Scrap out of reach cannot be collected, so the player has less to work with.",
        "Move that scrap to walkable ground with the Scrap pourer's Move mode. The Reachability layer shows where the player can walk.",
        { x: ux, z: uz, tool: "pour" }));
    if (steep >= 1)
      issues.push(issue("info", `${fmt.int(steep)} pieces of scrap lie on ground steeper than ${maxSlope} degrees.`,
        "Scrap on steep slopes slides down when the game starts, so it ends up lower than painted.",
        "Fine in most places. Move it to flatter ground where its exact place matters.", { x: sx, z: sz, tool: "pour" }));
    if (atSpawn >= 1)
      issues.push(issue("info", `${fmt.int(atSpawn)} pieces of scrap lie within 3 m of the player's start.`,
        "The player may start inside scrap. How that plays is for you to find out.",
        "Nothing to do unless you want a clear start: erase the scrap at the green arrow.", { x: sp.x, z: sp.z, tool: "pour" }));
  }
  // a moved base near the game's outer wall (it stands at x and z = -300 and 300: 27 m inside the map's left edge and
  // 37 m inside its bottom edge; the other two are beyond the map)
  { const a = baseAt(), W = 300, r = a.plateau_inner;
    const past = Math.max(-W - (a.x - r), a.x + r - W, -W - (a.z - r), a.z + r - W);
    if (a.moved && past > 0.5)
      issues.push(issue("info", `The base's flat ground reaches ${metres(past)} past the game's outer wall.`,
        "The game has a wall around its world, 27 m inside the left edge of the map and 37 m inside the bottom edge. The player starts at the base, and what lies past the wall may be out of reach.",
        "Nothing to do unless that matters to you: move the base further from the edge.", { id: "base", x: a.x, z: a.z, tool: "select" }));
  }
  // roads: the composed ground along each road should respect its grade
  (S.level.roads || []).forEach((road, ri) => {
    const info = S.roads[ri]; if (!info) return;
    const { S: pts, s } = info, { x0, z0 } = S.base;
    let worst = 0, wx = 0, wz = 0;
    for (let a = 0, b2 = 0; a < pts.length; a++) {
      while (b2 < pts.length - 1 && s[b2] - s[a] < 4) b2++;
      if (s[b2] - s[a] < 3) break;
      const g = Math.abs(bilinear(S.H, x0, z0, pts[b2][0], pts[b2][1]) - bilinear(S.H, x0, z0, pts[a][0], pts[a][1])) / (s[b2] - s[a]) * 100;
      if (g > worst) { worst = g; wx = pts[a][0]; wz = pts[a][1]; }
    }
    if (worst > (road.max_grade ?? 12) * 1.15 + 1)
      issues.push(issue("info", `${road.name || "Road " + (ri + 1)} is much steeper in one place than you set (${worst.toFixed(0)}% instead of at most ${road.max_grade ?? 12}%).`,
        "A building pad or the base flattens the ground across the road there, so the road is broken at that spot.",
        "Move the road or the building so they do not cross.", { x: wx, z: wz, tool: "road" }));
  });
  craneIssues(issues);
  sculptIssues(issues);
  clashIssues(issues);
  const rank = { error: 0, warning: 1, info: 2 };
  issues.sort((a, b2) => rank[a.level] - rank[b2.level]);
  return issues;
}

// "Puzzle terminal X", but "Crane (1)" rather than "Crane Crane (1)"
function label(bo, lower = false) {
  const one = lower ? KIND_INFO[bo.kind].one.toLowerCase() : KIND_INFO[bo.kind].one;
  return bo.name.toLowerCase().startsWith(KIND_INFO[bo.kind].one.toLowerCase()) ? bo.name : `${one} ${bo.name}`;
}

// separating axis test for two rectangles {x, z, yaw, hx, hz} (yaw in degrees, tools/ss.py convention)
function obbOverlap(A, B) {
  const ax = (o) => { const c = Math.cos(o.yaw * Math.PI / 180), s = Math.sin(o.yaw * Math.PI / 180); return [[c, -s], [s, c]]; };
  const axesA = ax(A), axesB = ax(B), dx = B.x - A.x, dz = B.z - A.z;
  for (const [ux, uz] of [...axesA, ...axesB]) {
    const ra = A.hx * Math.abs(axesA[0][0] * ux + axesA[0][1] * uz) + A.hz * Math.abs(axesA[1][0] * ux + axesA[1][1] * uz);
    const rb = B.hx * Math.abs(axesB[0][0] * ux + axesB[0][1] * uz) + B.hz * Math.abs(axesB[1][0] * ux + axesB[1][1] * uz);
    if (Math.abs(dx * ux + dz * uz) > ra + rb) return false;
  }
  return true;
}
