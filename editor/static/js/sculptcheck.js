// SPDX-License-Identifier: GPL-3.0-or-later
// Validation of the sculpt layer: sculpting at its limit, large sculpting hidden under a road, pad or the base
// plateau (it shows as spikes or pits where that cover ends or moves), and sculpted cliffs. One problem per area,
// clickable, with a one-click "Reset sculpting here" (resetSculptArea).
import { N, sstep, sculptRange } from "./compose.js";
import { S } from "./state.js";
import { issue } from "./issues.js";

const TILE = 16, NT = Math.ceil(N / TILE);
const HIDDEN = 40, AT_LIMIT = 30, CLIFF = 15;          // metres
const LIMIT = 1, HIDE = 2, STEEP = 4;

// Kind flags of one cell (0 when it is fine).
function cellFlags(k, i, j) {
  const D = S.sculpt, H = S.H, T = S.terrain, inf = S.infl, d = D[k], a = Math.abs(d);
  let f = 0;
  if (a > AT_LIMIT) {
    const [lo, hi] = sculptRange(S.base, T[k]);
    if (d <= lo + 0.5 || d >= hi - 0.5) f |= LIMIT;
  }
  if (a > HIDDEN && inf && inf[k] < 0.02) f |= HIDE;
  for (const q of [i + 1 < N ? k + 1 : -1, j + 1 < N ? k + N : -1]) {
    if (q < 0 || (a < 3 && Math.abs(D[q]) < 3)) continue;
    const jh = Math.abs(H[k] - H[q]);
    if (jh > CLIFF && jh > Math.abs(T[k] - T[q]) + 8) f |= STEEP;
  }
  return f;
}

export function sculptIssues(issues) {
  if (!S.sculpt || !S.terrain || !S.H) return;
  const D = S.sculpt, H = S.H, T = S.terrain;
  const tile = new Map();                              // tile index -> {kinds, worst, x, z, jump, depth}
  const { x0, z0 } = S.base;
  for (let j = 0; j < N; j++)
    for (let i = 0; i < N; i++) {
      const k = j * N + i;
      if (Math.abs(D[k]) < 3) {
        // a cliff needs sculpting on at least one side, checked from that side or its left/up neighbour
        if (!((i + 1 < N && Math.abs(D[k + 1]) >= 3) || (j + 1 < N && Math.abs(D[k + N]) >= 3))) continue;
      }
      const f = cellFlags(k, i, j);
      if (!f) continue;
      const t = ((j / TILE) | 0) * NT + ((i / TILE) | 0);
      let r = tile.get(t);
      if (!r) tile.set(t, r = { kinds: 0, depth: 0, jump: 0, x: 0, z: 0, score: -1 });
      r.kinds |= f;
      const a = Math.abs(D[k]);
      const jh = Math.max(i + 1 < N ? Math.abs(H[k] - H[k + 1]) : 0, j + 1 < N ? Math.abs(H[k] - H[k + N]) : 0);
      if (a > r.depth) r.depth = a;
      if (f & STEEP && jh > r.jump) r.jump = jh;
      const score = a + jh;
      if (score > r.score) { r.score = score; r.x = x0 + i + 0.5; r.z = z0 + j + 0.5; }
    }
  if (!tile.size) return;
  // areas: tiles that touch (8 neighbours) belong together
  const seen = new Set(), areas = [];
  for (const t0 of tile.keys()) {
    if (seen.has(t0)) continue;
    const stack = [t0], a = { tiles: [], kinds: 0, depth: 0, jump: 0, x: 0, z: 0, score: -1 };
    seen.add(t0);
    while (stack.length) {
      const t = stack.pop(), r = tile.get(t), ti = t % NT, tj = (t / NT) | 0;
      a.tiles.push(t); a.kinds |= r.kinds; a.depth = Math.max(a.depth, r.depth); a.jump = Math.max(a.jump, r.jump);
      if (r.score > a.score) { a.score = r.score; a.x = r.x; a.z = r.z; }
      for (let dj = -1; dj <= 1; dj++)
        for (let di = -1; di <= 1; di++) {
          const ni = ti + di, nj = tj + dj, n = nj * NT + ni;
          if (ni < 0 || nj < 0 || ni >= NT || nj >= NT || seen.has(n) || !tile.has(n)) continue;
          seen.add(n); stack.push(n);
        }
    }
    areas.push(a);
  }
  areas.sort((p, q) => q.score - p.score);
  const SHOW = 6;
  areas.slice(0, SHOW).forEach((a, n) => {
    const more = n === SHOW - 1 && areas.length > SHOW ? ` There are ${areas.length - SHOW} more areas like this; fix this one and the next shows.` : "";
    const fix = { x: a.x, z: a.z, tool: "sculpt", fix: "reset-sculpt", tiles: a.tiles };
    if (a.kinds & (LIMIT | HIDE))
      issues.push(issue("error",
        `The sculpting here changes the ground by up to ${a.depth.toFixed(0)} m${a.kinds & LIMIT ? ", as far as the editor lets sculpting go there" : ""}${a.kinds & HIDE ? ", mostly under a road, pad or the base plateau" : ""}.`,
        "Values this large usually come from a brush held where a road, pad, building or the base holds the ground. They show as spikes and pits wherever that cover ends, or after something moves.",
        `Click Reset sculpting here to remove the sculpting in this area, or paint over it with the Sculpt tool's Erase mode.${more}`, fix));
    else
      issues.push(issue("warning",
        `The sculpted ground has a ${a.jump.toFixed(0)} m step between neighbouring metres here.`,
        "The game stretches its ground over such a step as a wall the player cannot climb, which is rarely what you want.",
        `Smooth it with the Sculpt tool, or click Reset sculpting here to remove the sculpting in this area.${more}`, fix));
  });
}

// Remove the sculpting in an area found by sculptIssues: zero within 4 m of every problem cell in its tiles,
// fading back to the sculpting as it was over the next 8 m. Returns the number of cells changed.
export async function resetSculptArea(x) {
  const { history, GridStroke } = await import("./history.js");
  const { recompose } = await import("./app.js");
  const tiles = x.tiles || [((((x.z - S.base.z0) / TILE) | 0) * NT) + (((x.x - S.base.x0) / TILE) | 0)];
  const M = 12;
  let i0 = N, i1 = -1, j0 = N, j1 = -1;
  for (const t of tiles) {
    const ti = t % NT, tj = (t / NT) | 0;
    i0 = Math.min(i0, ti * TILE); i1 = Math.max(i1, Math.min(N - 1, ti * TILE + TILE - 1));
    j0 = Math.min(j0, tj * TILE); j1 = Math.max(j1, Math.min(N - 1, tj * TILE + TILE - 1));
  }
  const tset = new Set(tiles);
  const bi0 = Math.max(0, i0 - M), bi1 = Math.min(N - 1, i1 + M), bj0 = Math.max(0, j0 - M), bj1 = Math.min(N - 1, j1 + M);
  const W = bi1 - bi0 + 1, Hh = bj1 - bj0 + 1, dist = new Float32Array(W * Hh).fill(1e9);
  let bad = 0;
  for (let j = j0; j <= j1; j++)
    for (let i = i0; i <= i1; i++) {
      if (!tset.has(((j / TILE) | 0) * NT + ((i / TILE) | 0))) continue;
      const k = j * N + i;
      if (cellFlags(k, i, j) || Math.abs(S.sculpt[k]) > HIDDEN) { dist[(j - bj0) * W + (i - bi0)] = 0; bad++; }
    }
  if (!bad) return 0;
  // two-pass chamfer distance (1, 1.414) in metres
  const R2 = Math.SQRT2;
  for (let j = 0; j < Hh; j++)
    for (let i = 0; i < W; i++) {
      const p = j * W + i; let d = dist[p];
      if (i > 0) d = Math.min(d, dist[p - 1] + 1);
      if (j > 0) { d = Math.min(d, dist[p - W] + 1); if (i > 0) d = Math.min(d, dist[p - W - 1] + R2); if (i < W - 1) d = Math.min(d, dist[p - W + 1] + R2); }
      dist[p] = d;
    }
  for (let j = Hh - 1; j >= 0; j--)
    for (let i = W - 1; i >= 0; i--) {
      const p = j * W + i; let d = dist[p];
      if (i < W - 1) d = Math.min(d, dist[p + 1] + 1);
      if (j < Hh - 1) { d = Math.min(d, dist[p + W] + 1); if (i < W - 1) d = Math.min(d, dist[p + W + 1] + R2); if (i > 0) d = Math.min(d, dist[p + W - 1] + R2); }
      dist[p] = d;
    }
  const st = new GridStroke("Reset sculpting here", () => S.sculpt, recompose);
  st.touch(bi0, bi1, bj0, bj1);
  let n = 0;
  for (let j = bj0; j <= bj1; j++)
    for (let i = bi0; i <= bi1; i++) {
      const k = j * N + i, w = sstep(4, M, dist[(j - bj0) * W + (i - bi0)]);
      if (w < 1 && S.sculpt[k] !== 0) { S.sculpt[k] *= w; n++; }
    }
  const cmd = st.finish(); if (cmd) history.push(cmd);
  recompose();
  return n;
}
