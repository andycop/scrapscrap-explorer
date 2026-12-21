// SPDX-License-Identifier: GPL-3.0-or-later
// What the brushes that act for as long as the button is held have in common, with nothing of the page in it (so it
// runs outside a browser too): the brush's weight over the grid, the time a press has been held, and laying an amount
// of pieces down under a height cap.
import { N, sstep } from "../compose.js";

// 1 inside the inner ring, falling to 0 at the radius.
export function brushWeight(d, R, falloff) {
  if (d >= R) return 0;
  const inner = R * (1 - falloff);
  return d <= inner ? 1 : 1 - sstep(inner, R, d);
}

// The cells whose middle is under a brush of radius R at (x, z), with their weights; (x0, z0) is the grid's corner.
export function brushCells(x, z, R, falloff, x0, z0) {
  const out = [];
  const i0 = Math.max(0, Math.floor(x - R - x0)), i1 = Math.min(N - 1, Math.ceil(x + R - x0));
  const j0 = Math.max(0, Math.floor(z - R - z0)), j1 = Math.min(N - 1, Math.ceil(z + R - z0));
  for (let j = j0; j <= j1; j++)
    for (let i = i0; i <= i1; i++) {
      const cx = x0 + i + 0.5, cz = z0 + j + 0.5;
      const w = brushWeight(Math.hypot(cx - x, cz - z), R, falloff);
      if (w <= 0) continue;
      out.push([j * N + i, w]);
    }
  return { cells: out, rect: [i0, i1, j0, j1] };
}

// Lay `amount` pieces down on the grid P under the brush at (x, z), no cell above `cap` pieces. Each cell gets its
// share by the brush's weight; what a full cell cannot take goes to the cells under the brush that still have room,
// and once all of those are full, to the ground around it: the brush is tried again five times, each time half as
// wide again plus 2 m. Stops when less than `tol` pieces are left. onRect(rect) is called for each radius tried.
// Returns what could not be placed.
export function layDown(P, cap, x, z, R, falloff, x0, z0, amount, tol, onRect) {
  let rem = amount;
  for (let grow = 0; grow < 6 && rem > tol; grow++, R = R * 1.5 + 2) {
    const { cells, rect } = brushCells(x, z, R, falloff, x0, z0);
    for (let it = 0; it < 30 && rem > tol; it++) {
      let sw = 0;
      for (const [k, w] of cells) if (P[k] < cap) sw += w;
      if (sw <= 0) break;
      let placed = 0;
      for (const [k, w] of cells) {
        if (P[k] >= cap) continue;
        const old = P[k];
        P[k] = Math.min(cap, old + rem * w / sw);
        placed += P[k] - old;                  // exact difference of the stored values
      }
      rem -= placed;
      if (placed <= 1e-9) break;
    }
    if (onRect) onRect(rect);
  }
  return rem;
}

// One step of a pour: `amount` pieces, and the pieces `owed` from the step before, laid down under the brush at
// (x, z), no cell above `cap`. Each cell gets its share by the brush's weight; what a full cell cannot take goes to the
// cells under the brush that still have room. Only when every cell under the brush is full does the rest go to the
// ground around it: the brush is tried again up to five times, each time half as wide again plus 2 m. What is left
// while there is still room (the grid holds 32-bit numbers, so a small share can round to nothing) is owed to the next
// step and never sent outward, so the total stays exact. full: no room within reach; what is left is dropped.
// Nothing is poured where the brush itself is off the grid. onRect(rect) is called for each radius that took pieces.
// Returns { placed, owed, full }.
const f32 = new Float32Array(1), i32 = new Int32Array(f32.buffer);
// The largest number a grid cell can hold that is not above v (v > 0): a cell at it is full.
function cellMax(v) {
  f32[0] = v;
  if (f32[0] > v) i32[0] -= 1;
  return f32[0];
}

export function pourStep(P, capPieces, x, z, R, falloff, x0, z0, amount, owed, onRect) {
  const want = amount + owed, tol = Math.max(1e-9, want * 1e-6), cap = cellMax(capPieces);
  let rem = want, full = false;
  for (let grow = 0; grow < 6 && rem > tol; grow++, R = R * 1.5 + 2) {
    const { cells, rect } = brushCells(x, z, R, falloff, x0, z0);
    if (!grow && !cells.length) return { placed: 0, owed, full: false };
    const before = rem;
    let room = true;
    for (let it = 0; it < 30 && rem > tol; it++) {
      let sw = 0;
      for (const [k, w] of cells) if (P[k] < cap) sw += w;
      if (sw <= 0) { room = false; break; }
      let placed = 0;
      for (const [k, w] of cells) {
        if (P[k] >= cap) continue;
        const old = P[k];
        P[k] = Math.min(cap, old + rem * w / sw);
        placed += P[k] - old;                  // exact difference of the stored values
      }
      rem -= placed;
      if (Math.abs(placed) <= 1e-9) break;
    }
    if (rem !== before && onRect) onRect(rect);
    if (room) break;
    full = grow === 5;
  }
  if (rem <= tol) full = false;
  return { placed: want - rem, owed: full ? 0 : rem, full };
}

// How long a press has been held, for a brush with a rate. A press counts as CLICK_S seconds at once, so a quick click
// does something; from then on take(now) gives the seconds since the time already acted for. A brush that acts for
// every second take() gives has acted for max(held time, CLICK_S) when the button is released, however many frames
// the machine drew in between. One gap counts as MAX_GAP_S at most (a page that stood still, not a slow frame).
// Times are in milliseconds (performance.now()).
export const CLICK_S = 1 / 60, MAX_GAP_S = 1;
export function heldClock(now) {
  let paid = now + CLICK_S * 1000, first = true, paused = false;
  return {
    take(t) {
      if (first) { first = false; return CLICK_S; }
      if (paused || t <= paid) return 0;
      const dt = Math.min((t - paid) / 1000, MAX_GAP_S);
      paid = t;
      return dt;
    },
    // The time between pause and resume is not acted for (the pointer off the map).
    pause(t) { if (!paused) { paused = true; paid = Math.max(paid, t); } },
    resume(t) { if (paused) { paused = false; paid = Math.max(paid, t); } },
    get paused() { return paused; },
  };
}
