// SPDX-License-Identifier: GPL-3.0-or-later
// Sculpt brush. Edits go into the sculpt delta layer, which is added on top of the generated terrain.
import { N, sstep, bilinear, sculptClamp } from "../compose.js";
import { S } from "../state.js";
import { requestCompose, recompose } from "../app.js";
import { history, GridStroke } from "../history.js";
import { el, slider, seg, sub, toast, details, help } from "../ui.js";
import { brushWeight } from "./stream.js";

export const brush = { mode: "raise", radius: 12, strength: 1.5, falloff: 0.6, flat: null, noiseScale: 8 };
let stroke = null, last = null, raf = 0, t0 = 0;

export { brushWeight };

function hash(i, j) {
  let h = (i * 374761393 + j * 668265263) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967295 * 2 - 1;
}
function vnoise(x, z, sc) {
  const fx = x / sc, fz = z / sc, i = Math.floor(fx), j = Math.floor(fz), u = sstep(0, 1, fx - i), v = sstep(0, 1, fz - j);
  return (hash(i, j) * (1 - u) + hash(i + 1, j) * u) * (1 - v) + (hash(i, j + 1) * (1 - u) + hash(i + 1, j + 1) * u) * v;
}

// One brush step. Flatten and smooth work on the ground as the sculpt layer makes it (terrain + layer, before roads,
// pads, the base plateau and foundations), so the layer converges instead of chasing ground it cannot move; every
// mode except Erase is scaled by how much the cell's ground follows the layer (S.infl, 0 where something else wins).
function dab(x, z, dt) {
  const { x0, z0 } = S.base, R = brush.radius, D = S.sculpt, T = S.terrain, inf = S.infl;
  const i0 = Math.max(0, Math.floor(x - R - x0)), i1 = Math.min(N - 1, Math.ceil(x + R - x0));
  const j0 = Math.max(0, Math.floor(z - R - z0)), j1 = Math.min(N - 1, Math.ceil(z + R - z0));
  stroke.touch(i0, i1, j0, j1);
  const m = brush.mode, str = brush.strength;
  const ks = Math.max(1, Math.round(R / 5));
  for (let j = j0; j <= j1; j++)
    for (let i = i0; i <= i1; i++) {
      const cx = x0 + i + 0.5, cz = z0 + j + 0.5;
      const w = brushWeight(Math.hypot(cx - x, cz - z), R, brush.falloff);
      if (w <= 0) continue;
      const k = j * N + i;
      if (m === "erase") { D[k] -= D[k] * Math.min(1, str * dt * w * 2); continue; }
      const f = inf ? inf[k] : 1;
      if (f < 0.02) continue;                             // the ground here does not follow the layer
      if (m === "raise") D[k] += str * dt * w * f;
      else if (m === "lower") D[k] -= str * dt * w * f;
      else if (m === "noise") D[k] += str * dt * w * f * vnoise(cx, cz, brush.noiseScale);
      else {
        let target;
        if (m === "flatten") target = brush.flat ?? stroke.flatAt;
        else {
          let s = 0, n = 0;
          for (let jj = Math.max(0, j - ks); jj <= Math.min(N - 1, j + ks); jj++)
            for (let ii = Math.max(0, i - ks); ii <= Math.min(N - 1, i + ks); ii++) { const q = jj * N + ii; s += T[q] + D[q]; n++; }
          target = s / n;
        }
        D[k] += (target - (T[k] + D[k])) * Math.min(1, str * dt * w * 2 * f);
      }
      sculptClamp(S.base, T, D, k);
    }
}

function loop(ts) {
  if (!stroke) return;
  const dt = Math.min(0.05, (ts - t0) / 1000); t0 = ts;
  if (last && dt > 0) { dab(last.x, last.z, dt); requestCompose(); }
  raf = requestAnimationFrame(loop);
}

export default {
  id: "sculpt", label: "Sculpt", key: "b",
  icon: '<path d="M4 20c3-1 4-3 5-6l7-9 3 3-9 7c-3 1-5 2-6 5z"/>',
  down(e) {
    if (e.button !== 0) return false;
    if (e.alt) {
      brush.flat = Math.round(bilinear(S.H, S.base.x0, S.base.z0, e.x, e.z) * 100) / 100;
      toast(`Flatten height picked: ${brush.flat.toFixed(2)} m`);
      document.dispatchEvent(new CustomEvent("panel-refresh"));
      return true;
    }
    stroke = new GridStroke(`Sculpt ${brush.mode}`, () => S.sculpt, recompose);
    stroke.flatAt = bilinear(S.H, S.base.x0, S.base.z0, e.x, e.z);
    last = { x: e.x, z: e.z };
    t0 = performance.now();
    dab(e.x, e.z, 1 / 60); requestCompose();
    raf = requestAnimationFrame(loop);
    return true;
  },
  move(e) { if (stroke) last = { x: e.x, z: e.z }; },
  // The press ends here although the button is still down (Escape, the window losing focus, a tool change, the 3D
  // preview opening): what was sculpted stays, as one undo step. True if there was a press to end.
  stop() {
    if (!stroke) return false;
    this.up();
    return true;
  },
  up() {
    if (!stroke) return;
    cancelAnimationFrame(raf);
    const cmd = stroke.finish(); stroke = null; last = null;
    if (cmd) history.push(cmd);
    recompose();
  },
  onKey(e) {
    if (e.key === "[" || e.key === "]") { brush.radius = Math.min(80, Math.max(1, brush.radius * (e.key === "]" ? 1.2 : 1 / 1.2))); document.dispatchEvent(new CustomEvent("panel-refresh")); return true; }
    return false;
  },
  keys() {
    const what = { raise: "raise the ground", lower: "lower the ground", smooth: "smooth", flatten: "flatten", noise: "add noise", erase: "erase the sculpting" }[brush.mode];
    return [["Drag", what], ["Alt+click", "pick the flatten height"], ["[ / ]", "brush radius"]];
  },
  draw(ctx, view) { drawBrush(ctx, view, brush.radius, brush.falloff, "#e8a33d"); },
  panel(body) {
    body.append(seg([["raise", "Raise"], ["lower", "Lower"], ["smooth", "Smooth"], ["flatten", "Flatten"], ["noise", "Noise"], ["erase", "Erase"]], brush.mode, (v) => { brush.mode = v; document.dispatchEvent(new CustomEvent("panel-refresh")); }));
    body.append(slider("Radius", { min: 1, max: 80, step: 0.5, value: brush.radius, onInput: (v) => { brush.radius = v; } }));
    body.append(slider(brush.mode === "raise" || brush.mode === "lower" || brush.mode === "noise" ? "Strength m/s" : "Strength", { min: 0.05, max: 10, step: 0.05, value: brush.strength, onInput: (v) => { brush.strength = v; } }));
    body.append(slider("Falloff", { min: 0, max: 1, step: 0.01, value: brush.falloff, onInput: (v) => { brush.falloff = v; } }));
    if (brush.mode === "flatten") {
      const inp = el("input", { type: "number", step: 0.1, value: brush.flat ?? "", placeholder: "height at stroke start" });
      inp.addEventListener("change", () => { brush.flat = inp.value === "" ? null : +inp.value; });
      inp.addEventListener("keydown", (e) => e.stopPropagation());
      body.append(el("label", { class: "field" }, el("span", {}, "Flatten to"), el("div", { class: "ctl" }, inp,
        el("button", { class: "btn", onclick: () => { brush.flat = null; inp.value = ""; } }, "Auto"))));
    }
    if (brush.mode === "noise") body.append(slider("Noise scale", { min: 2, max: 60, step: 1, value: brush.noiseScale, onInput: (v) => { brush.noiseScale = v; } }));
    body.append(sub("Sculpt layer"));
    let mn = 0, mx = 0; for (let k = 0; k < S.sculpt.length; k++) { const v = S.sculpt[k]; if (v < mn) mn = v; if (v > mx) mx = v; }
    body.append(el("div", { class: "row" }, el("button", { class: "btn danger", onclick: () => {
      const st = new GridStroke("Clear sculpt layer", () => S.sculpt, recompose);
      st.touch(0, N - 1, 0, N - 1); S.sculpt.fill(0);
      const cmd = st.finish(); if (cmd) history.push(cmd); recompose(); document.dispatchEvent(new CustomEvent("panel-refresh"));
    } }, "Clear sculpt layer")));
    body.append(details("sculpt", "Details", (box) => box.append(el("div", { class: "kv" }, el("span", {}, "Delta range"), el("span", {}, `${mn.toFixed(1)} .. ${mx.toFixed(1)} m`))), { status: "delta range" }));
    help("sculpt", [
      brush.mode === "flatten" ? "Alt+click picks the height under the cursor. Empty: the height where the stroke starts." : null,
      brush.mode === "erase" ? "Erase removes your sculpting under the brush: the ground goes back to the terrain without sculpting (roads, pads and foundations still apply)." : null,
      "[ and ] change the radius. Roads, pads, the base plateau and the ground under moved buildings are applied after sculpting and win where they overlap; the brush has no effect there. Sculpting can move the ground at most 120 m.",
    ]);
  },
};

export function drawBrush(ctx, view, R, falloff, color) {
  if (!S.cursor) return;
  const [sx, sy] = view.toScreen(S.cursor.x, S.cursor.z), s = S.view.scale;
  ctx.strokeStyle = color; ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.arc(sx, sy, R * s, 0, 7); ctx.stroke();
  ctx.setLineDash([3, 3]); ctx.globalAlpha = 0.6;
  ctx.beginPath(); ctx.arc(sx, sy, R * (1 - falloff) * s, 0, 7); ctx.stroke();
  ctx.setLineDash([]); ctx.globalAlpha = 1;
  ctx.beginPath(); ctx.arc(sx, sy, 1.5, 0, 7); ctx.fillStyle = color; ctx.fill();
}
