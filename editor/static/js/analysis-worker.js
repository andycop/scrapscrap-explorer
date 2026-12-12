// SPDX-License-Identifier: GPL-3.0-or-later
// Background thread for the heavy analysis grids (slope, pile estimate, reachability, contours), so the map keeps
// drawing while they are computed after an edit. Validation (computeIssues) stays on the main thread.
import { N } from "./compose.js";
import { S } from "./state.js";
import { computeSlope, computeReach, gaussianBlur, computePile, computeContours } from "./analysis.js";

let H0 = null, shipped = null;

self.onmessage = (e) => {
  const m = e.data;
  if (m.type === "base") {               // the parts of the base data the kernels read
    S.base = { meta: { base: m.base }, x0: m.x0, z0: m.z0 };     // base: the level's centre
    shipped = m.shipped;
    if (m.H0) H0 = m.H0;
    return;
  }
  const out = { job: m.job }, transfer = [];
  const tmp = new Float64Array(N * N);
  out.slope = computeSlope(m.H, new Float32Array(N * N)); transfer.push(out.slope.buffer);
  if (m.pour) { out.pile = computePile(m.pour, m.vol, m.blur, new Float32Array(N * N), tmp); transfer.push(out.pile.buffer); }
  const surface = gaussianBlur(m.H, 1, new Float64Array(N * N), tmp);
  out.reach = computeReach(surface, m.maxSlope, new Uint8Array(N * N)); transfer.push(out.reach.buffer);
  if (m.reach0) {                        // the original map, for comparison (once per walk slope)
    const s0 = gaussianBlur(H0, 1, new Float64Array(N * N), tmp);
    out.reach0 = computeReach(s0, m.maxSlope, new Uint8Array(N * N), shipped);   // from where the game has the base transfer.push(out.reach0.buffer);
  }
  out.contours = computeContours(m.H, 2, 5); transfer.push(out.contours.minor.buffer, out.contours.major.buffer);
  self.postMessage(out, transfer);
};
