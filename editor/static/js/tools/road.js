// SPDX-License-Identifier: GPL-3.0-or-later
// Road splines: haul roads and ramps. Each road grades the ground along it to a smooth, grade-limited profile.
import { S } from "../state.js";
import { app, recompose, requestCompose } from "../app.js";
import { history, valueCmd } from "../history.js";
import { el, slider, sub, help } from "../ui.js";
import { ROAD_DEFAULTS } from "../compose.js";

const clone = (v) => JSON.parse(JSON.stringify(v));
let drag = null;   // { before, ri, k }
const refresh = () => document.dispatchEvent(new CustomEvent("panel-refresh"));

function roadsCmd(label, before) {
  const after = clone(S.level.roads);
  if (JSON.stringify(before) === JSON.stringify(after)) return;
  history.push(valueCmd(label, null, (v) => {
    S.level.roads = v;
    if (app.view.selRoad >= v.length) { app.view.selRoad = -1; app.view.selPoint = -1; }
    recompose(); refresh();
  }, before, after));
}

function hitPoint(e, ri) {
  const road = S.level.roads[ri]; if (!road) return -1;
  let best = -1, bd = 9;
  road.points.forEach(([x, z], k) => { const [a, b] = app.view.toScreen(x, z), d = Math.hypot(a - e.sx, b - e.sy); if (d < bd) { bd = d; best = k; } });
  return best;
}

function hitRoad(e) {
  let best = -1, bd = 8;
  S.roads.forEach((info, ri) => {
    if (!info) return;
    for (const [x, z] of info.S) { const [a, b] = app.view.toScreen(x, z), d = Math.hypot(a - e.sx, b - e.sy); if (d < bd) { bd = d; best = ri; } }
  });
  return best;
}

function nearestSegment(road, x, z) {
  let best = 0, bd = Infinity;
  for (let k = 0; k < road.points.length - 1; k++) {
    const [ax, az] = road.points[k], [bx, bz] = road.points[k + 1];
    const ex = bx - ax, ez = bz - az, L2 = ex * ex + ez * ez || 1;
    const t = Math.min(1, Math.max(0, ((x - ax) * ex + (z - az) * ez) / L2));
    const d = Math.hypot(x - ax - t * ex, z - az - t * ez);
    if (d < bd) { bd = d; best = k; }
  }
  return best;
}

export default {
  id: "road", label: "Road spline", key: "r",
  icon: '<path d="M7 21 C8 14 16 12 15 3"/><path d="M3 21 C4 13 12 10 11 3" stroke-dasharray="2 2.5"/><path d="M11 21 C12 15 20 13 19 3"/>',
  activate() { app.view.selRoad ??= -1; app.view.selPoint ??= -1; },
  deactivate() { app.view.selPoint = -1; },
  down(e) {
    if (e.button !== 0) return false;
    const v = app.view, roads = S.level.roads;
    const before = clone(roads);
    if (v.selRoad >= 0) {
      const k = hitPoint(e, v.selRoad);
      if (k >= 0) {
        if (e.alt) { roads[v.selRoad].points.splice(k, 1); v.selPoint = -1; recompose(); roadsCmd("Delete road point", before); refresh(); return true; }
        v.selPoint = k; drag = { before, ri: v.selRoad, k }; return true;
      }
    }
    const other = hitRoad(e);
    if (other >= 0 && other !== v.selRoad && !e.shift) { v.selRoad = other; v.selPoint = -1; refresh(); v.request(); return true; }
    if (v.selRoad < 0) {
      roads.push(Object.assign({ id: `road-${Date.now().toString(36)}`, name: `Road ${roads.length + 1}` }, ROAD_DEFAULTS, { points: [] }));
      v.selRoad = roads.length - 1;
    }
    const road = roads[v.selRoad];
    let k;
    e = Object.assign({}, e, { x: Math.round(e.x * 100) / 100, z: Math.round(e.z * 100) / 100 });
    if (e.shift && road.points.length >= 2) { k = nearestSegment(road, e.x, e.z) + 1; road.points.splice(k, 0, [e.x, e.z]); }
    else if (v.selPoint === 0 && road.points.length >= 2) { road.points.unshift([e.x, e.z]); k = 0; }
    else { road.points.push([e.x, e.z]); k = road.points.length - 1; }
    v.selPoint = k;
    drag = { before, ri: v.selRoad, k, added: true };
    recompose(); refresh();
    return true;
  },
  move(e) {
    if (!drag) {
      const v = app.view;
      app.setCursor(v.selRoad >= 0 && hitPoint(e, v.selRoad) >= 0 ? "move" : hitRoad(e) >= 0 ? "pointer" : "");
      return;
    }
    const p = S.level.roads[drag.ri].points[drag.k];
    p[0] = Math.round(e.x * 100) / 100; p[1] = Math.round(e.z * 100) / 100;
    requestCompose();
  },
  up() {
    if (!drag) return;
    const d = drag; drag = null;
    recompose();
    roadsCmd(d.added ? "Add road point" : "Move road point", d.before);
    refresh();
  },
  onKey(e) {
    const v = app.view, roads = S.level.roads;
    if ((e.key === "Delete" || e.key === "Backspace") && v.selRoad >= 0) {
      const before = clone(roads);
      if (v.selPoint >= 0) { roads[v.selRoad].points.splice(v.selPoint, 1); v.selPoint = Math.min(v.selPoint, roads[v.selRoad].points.length - 1); }
      else { roads.splice(v.selRoad, 1); v.selRoad = -1; }
      recompose(); roadsCmd(v.selPoint >= 0 ? "Delete road point" : "Delete road", before); refresh();
      return true;
    }
    if (e.key === "Enter" || e.key === "Escape") { v.selRoad = -1; v.selPoint = -1; v.request(); refresh(); return true; }
    return false;
  },
  keys() {
    const v = app.view;
    if (!(v.selRoad >= 0)) return [["Click", "start a new road"], ["Click a road", "select it"]];
    return [["Click", "add a point"], ["Drag a point", "move it"], ["Shift+click", "insert a point"], ["Alt+click a point", "remove it"],
      ["Delete", v.selPoint >= 0 ? "remove the point" : "delete the road"], ["Enter / Esc", "finish the road"], ["Click a road", "select it"]];
  },
  draw() {},
  panel(body) {
    const v = app.view, roads = S.level.roads;
    help("road", ["Click to add points to the selected road (a new road if none is selected). Drag points to adjust, Shift+click inserts on the nearest segment, Alt+click or Delete removes a point. Enter finishes the road."]);
    body.append(sub("Roads", `${roads.length}`));
    const list = el("div", { class: "list" });
    roads.forEach((r, ri) => {
      const info = S.roads[ri], len = info ? info.s[info.s.length - 1] : 0;
      list.append(el("div", { class: "it" + (ri === v.selRoad ? " sel" : ""), onclick: () => { v.selRoad = ri; v.selPoint = -1; v.request(); refresh(); } },
        el("div", {}, r.name || `Road ${ri + 1}`), el("div", { class: "meta" }, `${r.points.length} pts, ${len.toFixed(0)} m`)));
    });
    if (!roads.length) list.append(el("div", { class: "it" }, el("span", { class: "meta" }, "No roads yet"), el("span")));
    body.append(list);
    body.append(el("div", { class: "row" }, el("button", { class: "btn", onclick: () => { v.selRoad = -1; v.selPoint = -1; refresh(); } }, "New road")));
    const road = roads[v.selRoad];
    if (!road) return;
    body.append(sub(road.name || "Road"));
    const nameIn = el("input", { type: "text", value: road.name || "" });
    nameIn.addEventListener("keydown", (e) => e.stopPropagation());
    nameIn.addEventListener("change", () => { const before = clone(roads); road.name = nameIn.value; roadsCmd("Rename road", before); v.request(); });
    body.append(el("label", { class: "field" }, el("span", {}, "Name"), el("div", { class: "ctl" }, nameIn)));
    const param = (k, label, min, max, step) => slider(label, {
      min, max, step, value: road[k] ?? ROAD_DEFAULTS[k], get: () => clone(roads),
      onInput: (val) => { road[k] = val; requestCompose(); },
      onCommit: (val, before) => { road[k] = val; recompose(); roadsCmd(`Road ${label.toLowerCase()}`, before); },
    });
    body.append(param("width", "Width m", 2, 30, 0.5), param("falloff", "Edge falloff m", 0.5, 40, 0.5),
      param("max_grade", "Max grade %", 1, 40, 0.5), param("smooth", "Smoothing m", 1, 40, 0.5));
    const info = S.roads[v.selRoad];
    if (info) {
      const cv = el("canvas", { class: "profile" });
      body.append(sub("Profile"), cv);
      requestAnimationFrame(() => drawProfile(cv, info, road));
      let mg = 0; for (let k = 1; k < info.p.length; k++) mg = Math.max(mg, Math.abs(info.p[k] - info.p[k - 1]) / Math.max(1e-6, info.s[k] - info.s[k - 1]));
      body.append(el("div", { class: "kv" },
        el("span", {}, "Length"), el("span", {}, `${info.s[info.s.length - 1].toFixed(0)} m`),
        el("span", {}, "Rise"), el("span", {}, `${(info.p[info.p.length - 1] - info.p[0]).toFixed(1)} m`),
        el("span", {}, "Steepest graded"), el("span", {}, `${(mg * 100).toFixed(1)}%`)));
    }
    body.append(el("div", { class: "row" }, el("button", { class: "btn danger", onclick: () => {
      const before = clone(roads); roads.splice(v.selRoad, 1); v.selRoad = -1; v.selPoint = -1; recompose(); roadsCmd("Delete road", before); refresh();
    } }, "Delete road")));
  },
};

function drawProfile(cv, info, road) {
  const r = cv.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
  cv.width = r.width * dpr; cv.height = r.height * dpr;
  const ctx = cv.getContext("2d"); ctx.scale(dpr, dpr);
  const W = r.width, Hh = r.height, { s, h, p } = info, L = s[s.length - 1] || 1;
  let lo = Infinity, hi = -Infinity;
  for (let k = 0; k < h.length; k++) { lo = Math.min(lo, h[k], p[k]); hi = Math.max(hi, h[k], p[k]); }
  if (hi - lo < 4) { const m = (hi + lo) / 2; lo = m - 2; hi = m + 2; }
  const X = (v) => 4 + (v / L) * (W - 8), Y = (v) => Hh - 12 - ((v - lo) / (hi - lo)) * (Hh - 22);
  ctx.strokeStyle = "rgba(255,255,255,0.08)"; ctx.beginPath(); for (let k = 0; k <= 4; k++) { const y = 10 + k * (Hh - 22) / 4; ctx.moveTo(0, y); ctx.lineTo(W, y); } ctx.stroke();
  const line = (a, col, w) => { ctx.beginPath(); for (let k = 0; k < a.length; k++) { k ? ctx.lineTo(X(s[k]), Y(a[k])) : ctx.moveTo(X(s[k]), Y(a[k])); } ctx.strokeStyle = col; ctx.lineWidth = w; ctx.stroke(); };
  line(h, "#8c8a85", 1); line(p, "#e8a33d", 2);
  ctx.fillStyle = "#8c8a85"; ctx.font = "10px ui-monospace, monospace";
  ctx.fillText(`${hi.toFixed(0)} m`, 4, 10); ctx.fillText(`${lo.toFixed(0)} m`, 4, Hh - 2);
  ctx.fillStyle = "#e8a33d"; ctx.fillText(`graded, max ${road.max_grade}%`, W - 120, Hh - 2);
}
