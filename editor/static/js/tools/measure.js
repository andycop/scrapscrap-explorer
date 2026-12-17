// SPDX-License-Identifier: GPL-3.0-or-later
// Measure: distance, height difference and grade between two points, plus the steepest stretch along the line.
import { bilinear } from "../compose.js";
import { S } from "../state.js";
import { app } from "../app.js";
import { el, sub, details, help } from "../ui.js";

let a = null, b = null, dragging = false;
const refresh = () => document.dispatchEvent(new CustomEvent("panel-refresh"));

function stats() {
  if (!a || !b) return null;
  const { x0, z0 } = S.base, H = S.H;
  const ha = bilinear(H, x0, z0, a[0], a[1]), hb = bilinear(H, x0, z0, b[0], b[1]);
  const d = Math.hypot(b[0] - a[0], b[1] - a[1]), n = Math.max(2, Math.ceil(d));
  let maxg = 0, up = 0, down = 0, prev = ha, walk = true;
  const tmax = Math.tan((+S.level.settings.max_walk_slope || 45) * Math.PI / 180);
  const hs = [ha];
  for (let k = 1; k <= n; k++) {
    const t = k / n, h = bilinear(H, x0, z0, a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t);
    const g = Math.abs(h - prev) / (d / n);
    if (g > maxg) maxg = g; if (g > tmax) walk = false;
    if (h > prev) up += h - prev; else down += prev - h;
    prev = h; hs.push(h);
  }
  return { ha, hb, d, d3: Math.hypot(d, hb - ha), dh: hb - ha, grade: d > 0 ? (hb - ha) / d : 0, maxg, up, down, walk, hs };
}

export default {
  id: "measure", label: "Measure", key: "m",
  icon: '<path d="M3 17 L17 3 L21 7 L7 21 Z"/><path d="M7 13l2 2M10 10l2 2M13 7l2 2"/>',
  down(e) {
    if (e.button !== 0) return false;
    a = [e.x, e.z]; b = [e.x, e.z]; dragging = true; refresh(); return true;
  },
  move(e) { if (dragging) { b = [e.x, e.z]; app.view.request(); app.throttledPanel(); } },
  up() { dragging = false; refresh(); },
  onKey(e) { if (e.key === "Escape") { a = b = null; app.view.request(); refresh(); return true; } return false; },
  keys() { return [["Drag", "measure"], ["Esc", "clear"]]; },
  draw(ctx, view) {
    if (!a || !b) return;
    const [ax, ay] = view.toScreen(a[0], a[1]), [bx, by] = view.toScreen(b[0], b[1]);
    ctx.strokeStyle = "#4fd1c5"; ctx.lineWidth = 2; ctx.setLineDash([6, 4]);
    ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke(); ctx.setLineDash([]);
    for (const [x, y] of [[ax, ay], [bx, by]]) { ctx.beginPath(); ctx.arc(x, y, 4, 0, 7); ctx.fillStyle = "#4fd1c5"; ctx.fill(); }
    const s = stats(); if (!s || s.d < 0.5) return;
    const txt = `${s.d.toFixed(1)} m   dh ${s.dh >= 0 ? "+" : ""}${s.dh.toFixed(1)} m   ${(s.grade * 100).toFixed(1)}%`;
    ctx.font = "600 11px ui-monospace, monospace";
    const w = ctx.measureText(txt).width + 12, mx = (ax + bx) / 2, my = (ay + by) / 2 - 16;
    ctx.fillStyle = "rgba(13,14,15,0.85)"; ctx.fillRect(mx - w / 2, my - 10, w, 20);
    ctx.fillStyle = "#4fd1c5"; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(txt, mx, my);
  },
  panel(body) {
    help("measure", ["Drag on the map to measure. Esc clears."]);
    const s = stats();
    if (!s) return;
    body.append(sub("Measurement"));
    body.append(el("div", { class: "kv" },
      el("span", {}, "Distance"), el("span", {}, `${s.d.toFixed(1)} m (3D ${s.d3.toFixed(1)} m)`),
      el("span", {}, "Height diff"), el("span", {}, `${s.dh >= 0 ? "+" : ""}${s.dh.toFixed(2)} m`),
      el("span", {}, "Average grade"), el("span", {}, `${(s.grade * 100).toFixed(1)}% (${(Math.atan(Math.abs(s.grade)) * 180 / Math.PI).toFixed(1)} deg)`),
      el("span", {}, "Steepest metre"), el("span", { class: s.walk ? "" : "warn" }, `${(s.maxg * 100).toFixed(0)}% (${(Math.atan(s.maxg) * 180 / Math.PI).toFixed(0)} deg)`),
      el("span", {}, "Climb / descent"), el("span", {}, `+${s.up.toFixed(1)} / -${s.down.toFixed(1)} m`),
      el("span", {}, "Walkable line"), el("span", { class: s.walk ? "ok" : "warn" }, s.walk ? "yes" : `no, steeper than ${S.level.settings.max_walk_slope} deg`)));
    body.append(details("measure", "Details", (box) => box.append(el("div", { class: "kv" },
      el("span", {}, "From"), el("span", {}, `${a[0].toFixed(1)}, ${a[1].toFixed(1)}  (${s.ha.toFixed(1)} m)`),
      el("span", {}, "To"), el("span", {}, `${b[0].toFixed(1)}, ${b[1].toFixed(1)}  (${s.hb.toFixed(1)} m)`))), { status: "ends of the line" }));
  },
};
