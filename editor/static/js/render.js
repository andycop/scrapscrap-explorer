// SPDX-License-Identifier: GPL-3.0-or-later
// Map view: pan / zoom transform, raster layers rebuilt on change (only the changed rectangle), and the heavy
// vector layers (contours, buildings, markers, labels) cached in screen-sized canvases. While the view moves the
// caches are blitted with the new transform; they are redrawn once the view settles or their content changes.
// The selected object, roads and tool overlays are drawn live every frame.
//
// Canvas cost notes (measured on a 4K screen at scale 2): stroking many segments wider than one device pixel is
// very slow in Chrome (Skia's general stroker, about 0.5 s for the contours), while device-pixel hairlines are
// roughly ten times cheaper. Contours and building piece outlines are therefore drawn as hairlines.
import { N, CRANE_FOOT, CRANE_PAD, craneFoot } from "./compose.js";
import { S, place, isMoved, isUnplaced, riderCells, KIND_INFO, BASE_ID, baseAt, startAt, baseKey, PHYS_PAINTED } from "./state.js";
import { liveClashes } from "./clash.js";
import { drawCliffs, drawCliffFocus, cliffState } from "./cliffs.js";
import { padOf, craneGeom, sweepCells, padMask, craneRelays, NO_PICKUP, REACH_MIN, REACH_MAX, PAD_LO, PAD_HI } from "./cranes.js";

// group: the heading a layer sits under in the Layers drawer (LAYER_GROUPS, in that order)
export const LAYERS = [
  { id: "hillshade", label: "Hillshade", on: true, opacity: 0.85, sw: "#9a958c", group: "ground" },
  { id: "tint", label: "Height tint", on: true, opacity: 1, sw: "#c2a676", group: "ground" },
  { id: "contours", label: "Contours", on: true, opacity: 0.35, sw: "#e6e0d4", group: "ground" },
  { id: "slope", label: "Slope", on: false, opacity: 0.6, sw: "#ff6b3d", group: "checks" },
  { id: "reach", label: "Reachability", on: false, opacity: 0.55, sw: "#9b59ff", group: "checks" },
  { id: "held", label: "Held ground", title: "Ground a building or the base keeps: sculpting and roads have no effect there. Always shown while the Sculpt or Road tool is on.", on: false, opacity: 0.7, sw: "#5aa0ff", group: "checks" },
  { id: "scrap", label: "Scrap density", on: true, opacity: 0.8, sw: "#d9762b", group: "checks" },
  { id: "physarea", label: "Physics area", title: "Where the build lets the scrap it moved come to rest as solid bodies, painted with the Physics brush. With nothing painted, that is everywhere (with the level's Physics setting on). Always shown while the Physics brush is on.", on: false, opacity: 0.7, sw: "#38d9a9", group: "checks" },
  { id: "ghost", label: "Original map ghost", on: false, opacity: 0.6, sw: "#6fd3ff", group: "checks" },
  { id: "cliffs", label: "Cliffs", title: "The cliffs of the original map. Cliffs do not follow new ground: where the ground changed, a build removes them. After a build the lines show what it did with each one.", on: false, opacity: 1, sw: "#d7a6ff", group: "checks" },
  { id: "roads", label: "Roads", on: true, opacity: 1, sw: "#f2e9dc", group: "map" },
  { id: "building", label: "Buildings and pads", on: true, opacity: 1, sw: KIND_INFO.building.color, group: "map" },
  { id: "puzzle", label: "Puzzles", on: true, opacity: 1, sw: KIND_INFO.puzzle.color, group: "map" },
  { id: "relic", label: "Relics", on: true, opacity: 1, sw: KIND_INFO.relic.color, group: "map" },
  { id: "crane", label: "Cranes", on: true, opacity: 1, sw: KIND_INFO.crane.color, group: "map" },
  { id: "relays", label: "Crane relays", on: false, opacity: 0.9, sw: "#4fd1c5", group: "map" },
  { id: "safe", label: "Safes", on: true, opacity: 1, sw: KIND_INFO.safe.color, group: "map" },
  { id: "spawn", label: "Player spawn", on: true, opacity: 1, sw: "#78ff8c", group: "map" },
  { id: "grid", label: "Grid (50 m)", on: false, opacity: 0.4, sw: "#7a7a7a", group: "ground" },
  { id: "labels", label: "Labels", on: true, opacity: 0.9, sw: "#ffffff", group: "map" },
];
export const LAYER_GROUPS = [["ground", "Ground"], ["checks", "Checks"], ["map", "On the map"]];

const TINT = [[-60, [44, 48, 62]], [-35, [70, 66, 70]], [-20, [104, 90, 72]], [-5, [140, 118, 86]], [15, [178, 152, 108]], [40, [214, 194, 150]], [80, [236, 226, 204]], [130, [248, 246, 240]]];
function tintAt(h, out) {
  if (h <= TINT[0][0]) { out[0] = TINT[0][1][0]; out[1] = TINT[0][1][1]; out[2] = TINT[0][1][2]; return; }
  for (let k = 1; k < TINT.length; k++) {
    if (h <= TINT[k][0]) {
      const [ha, ca] = TINT[k - 1], [hb, cb] = TINT[k], t = (h - ha) / (hb - ha);
      out[0] = ca[0] + (cb[0] - ca[0]) * t; out[1] = ca[1] + (cb[1] - ca[1]) * t; out[2] = ca[2] + (cb[2] - ca[2]) * t; return;
    }
  }
  const c = TINT[TINT.length - 1][1]; out[0] = c[0]; out[1] = c[1]; out[2] = c[2];
}

const LUT_LO = -80, LUT_N = 2400;

const SETTLE_MS = 140;
const RASTERS = ["slope", "reach", "scrap", "physarea", "held", "ghost"];   // the raster layers over the terrain, bottom first           // redraw the vector caches this long after the view stops moving

function offscreen() {
  const c = document.createElement("canvas"); c.width = N; c.height = N;
  const ctx = c.getContext("2d");
  return { c, ctx, img: ctx.createImageData(N, N) };
}
function layerCanvas() {
  const c = document.createElement("canvas");
  return { c, ctx: c.getContext("2d"), sig: null, view: null };
}

// Bounding box of the cells where A differs from its copy B (and copy the changed cells into B).
// Returns [i0, i1, j0, j1] or null.
function diffRect(A, B) {
  let i0 = N, i1 = -1, j0 = N, j1 = -1;
  for (let j = 0; j < N; j++) {
    const o = j * N;
    let a = -1, b = -1;
    for (let i = 0; i < N; i++) if (A[o + i] !== B[o + i]) { if (a < 0) a = i; b = i; }
    if (a < 0) continue;
    if (j < j0) j0 = j; j1 = j;
    if (a < i0) i0 = a; if (b > i1) i1 = b;
    for (let i = a; i <= b; i++) B[o + i] = A[o + i];
  }
  return i1 < 0 ? null : [i0, i1, j0, j1];
}

export class View {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.layers = Object.fromEntries(LAYERS.map((l) => [l.id, { on: l.on, opacity: l.opacity }]));
    this.ras = { terrain: offscreen(), slope: offscreen(), reach: offscreen(), held: offscreen(), scrap: offscreen(), physarea: offscreen(), ghost: offscreen() };
    this.rasAll = offscreen();                   // the raster layers merged, drawn to the screen in one pass
    this.stale = { terrain: true, slope: true, reach: true, held: true, scrap: true, physarea: true, ghost: true };
    this.prev = { terrain: null, scrap: null };   // copies of the data each raster was last built from
    this.cache = { under: layerCanvas(), roads: layerCanvas(), over: layerCanvas(), merged: layerCanvas() };
    this.stats = {};                             // cache redraw counts, for scripted checks
    this.gen = { contours: 0, issues: 0, cover: 0 };
    this.seen = { contours: null, issues: null, cover: null };
    this.lastView = "";
    this.viewChangedAt = 0;
    this.settleTimer = null;
    this.skip = null; this.only = null;          // object filter while drawing the cached and live object layers
    this.overlay = null;          // tool overlay draw function
    this.issueById = new Map();
    this.pending = false;
    new ResizeObserver(() => this.resize()).observe(canvas);
    this.resize();
  }

  resize() {
    const r = this.canvas.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
    this.w = r.width; this.h = r.height; this.dpr = dpr;
    const W = Math.max(1, Math.round(r.width * dpr)), H = Math.max(1, Math.round(r.height * dpr));
    this.canvas.width = W; this.canvas.height = H;
    for (const C of Object.values(this.cache)) { C.c.width = W; C.c.height = H; C.sig = null; C.view = null; }
    this.request();
  }

  // ---- transform
  toScreen(x, z) { const v = S.view; return [(x - v.cx) * v.scale + this.w / 2, this.h / 2 - (z - v.cz) * v.scale]; }
  toWorld(sx, sy) { const v = S.view; return [(sx - this.w / 2) / v.scale + v.cx, v.cz - (sy - this.h / 2) / v.scale]; }
  fit() {
    const { x0, z0 } = S.base;
    S.view.cx = x0 + N / 2; S.view.cz = z0 + N / 2;
    S.view.scale = Math.min(this.w, this.h) / (N * 1.04);
    this.request();
  }
  zoomAt(sx, sy, factor) {
    const [wx, wz] = this.toWorld(sx, sy);
    const v = S.view;
    v.scale = Math.min(Math.max(v.scale * factor, 0.3), 60);
    v.cx = wx - (sx - this.w / 2) / v.scale; v.cz = wz + (sy - this.h / 2) / v.scale;
    this.request();
  }
  centerOn(x, z, scale) { S.view.cx = x; S.view.cz = z; if (scale) S.view.scale = Math.max(S.view.scale, scale); this.request(); }

  invalidate(...names) { for (const n of names) this.stale[n] = true; this.request(); }
  request() {
    if (this.pending) return;
    this.pending = true;
    requestAnimationFrame(() => { this.pending = false; this.draw(); });
  }

  // ---- raster layers
  buildTerrain() {
    const H = S.H, { img, ctx } = this.ras.terrain, d = img.data, L = this.layers;
    const hs = L.hillshade.on ? L.hillshade.opacity : 0, tn = L.tint.on ? L.tint.opacity : 0;
    let lx = -0.5, ly = 0.7, lz = 0.5; const ln = Math.hypot(lx, ly, lz); lx /= ln; ly /= ln; lz /= ln;
    // colour lookup per 0.1 m, tint opacity folded in
    if (!this.lut || this.lutTn !== tn) {
      this.lut = new Float32Array(LUT_N * 3); const col = [0, 0, 0];
      for (let q = 0; q < LUT_N; q++) {
        tintAt(LUT_LO + q / 10, col);
        for (let c = 0; c < 3; c++) this.lut[q * 3 + c] = 128 + (col[c] - 128) * tn;
      }
      this.lutTn = tn;
    }
    // only the cells whose height changed since the last build (plus one for the shading gradient)
    let i0 = 0, i1 = N - 1, j0 = 0, j1 = N - 1;
    const params = `${hs},${tn}`;
    if (this.prev.terrain && this.terrainParams === params) {
      const d = diffRect(H, this.prev.terrain);
      if (!d) return;
      i0 = Math.max(0, d[0] - 1); i1 = Math.min(N - 1, d[1] + 1); j0 = Math.max(0, d[2] - 1); j1 = Math.min(N - 1, d[3] + 1);
    } else { this.prev.terrain = Float64Array.from(H); this.terrainParams = params; }
    const lut = this.lut, ex = 1.6, a = 1 + hs * (0.3 - 1), b = hs * 0.85;
    for (let j = j0; j <= j1; j++) {
      const ja = j > 0 ? j - 1 : j, jb = j < N - 1 ? j + 1 : j, r = N - 1 - j, fz = ex / (jb - ja);
      for (let i = i0; i <= i1; i++) {
        const ia = i > 0 ? i - 1 : i, ib = i < N - 1 ? i + 1 : i, k = j * N + i;
        const gx = ex * (H[k - i + ib] - H[k - i + ia]) / (ib - ia), gz = fz * (H[jb * N + i] - H[ja * N + i]);
        let lit = (-gx * lx + ly - gz * lz) / Math.sqrt(gx * gx + 1 + gz * gz); if (lit < 0) lit = 0;
        const shade = a + b * lit;
        let q = ((H[k] - LUT_LO) * 10) | 0; q = q < 0 ? 0 : q >= LUT_N ? LUT_N - 1 : q;
        const o = (r * N + i) * 4, l = q * 3;
        d[o] = lut[l] * shade; d[o + 1] = lut[l + 1] * shade; d[o + 2] = lut[l + 2] * shade; d[o + 3] = 255;
      }
    }
    ctx.putImageData(img, 0, 0, i0, N - 1 - j1, i1 - i0 + 1, j1 - j0 + 1);
  }

  buildSlope() {
    const A = S.derived.slope, { img, ctx } = this.ras.slope, d = img.data;
    const max = +S.level.settings.max_walk_slope || 45;
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const v = A[j * N + i], o = ((N - 1 - j) * N + i) * 4;
      if (v < 15) { d[o + 3] = 0; continue; }
      if (v > max) { d[o] = 235; d[o + 1] = 52; d[o + 2] = 40; d[o + 3] = 230; continue; }
      const t = (v - 15) / (max - 15);
      d[o] = 240; d[o + 1] = 210 - 120 * t; d[o + 2] = 60; d[o + 3] = 60 + 140 * t;
    }
    ctx.putImageData(img, 0, 0);
  }

  buildReach() {
    const A = S.derived.reach, { img, ctx } = this.ras.reach, d = img.data;
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const o = ((N - 1 - j) * N + i) * 4;
      if (A[j * N + i]) { d[o + 3] = 0; continue; }
      const hatch = ((i + j) & 7) < 3;
      d[o] = 150; d[o + 1] = 70; d[o + 2] = 255; d[o + 3] = hatch ? 230 : 120;
    }
    ctx.putImageData(img, 0, 0);
  }

  // Ground a building (its pad or foundation) or the base holds: sculpting and roads have no effect there.
  // Blue, with diagonal stripes, as strong as the hold.
  buildHeld() {
    const A = S.held, { img, ctx } = this.ras.held, d = img.data;
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const v = A[j * N + i], o = ((N - 1 - j) * N + i) * 4;
      if (v < 0.05) { d[o + 3] = 0; continue; }
      const stripe = ((i - j) & 7) < 3;
      d[o] = 70; d[o + 1] = 140; d[o + 2] = 255; d[o + 3] = Math.round(v * (stripe ? 210 : 90));
    }
    ctx.putImageData(img, 0, 0);
  }
  heldShown() { return this.layers.held.on || S.tool === "sculpt" || S.tool === "road"; }

  buildScrap() {
    const P = S.derived.pile, { img, ctx } = this.ras.scrap, d = img.data;
    let i0 = 0, i1 = N - 1, j0 = 0, j1 = N - 1;
    if (this.prev.scrap) {
      const r = diffRect(P, this.prev.scrap);
      if (!r) return;
      [i0, i1, j0, j1] = r;
    } else this.prev.scrap = Float32Array.from(P);
    for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
      const v = P[j * N + i], o = ((N - 1 - j) * N + i) * 4;
      if (v < 0.05) { d[o + 3] = 0; continue; }
      const t = Math.min(v / 10, 1);
      d[o] = 150 + 105 * t; d[o + 1] = 62 + 120 * t * t; d[o + 2] = 30 + 40 * t * t;
      d[o + 3] = Math.min(255, 40 + 215 * Math.min(v / 2.5, 1));
    }
    ctx.putImageData(img, 0, 0, i0, N - 1 - j1, i1 - i0 + 1, j1 - j0 + 1);
  }

  // The physics area (the Physics brush): a light green-teal wash with a solid edge.
  buildPhysArea() {
    const A = S.phys, { img, ctx } = this.ras.physarea, d = img.data, P = PHYS_PAINTED;
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const k = j * N + i, o = ((N - 1 - j) * N + i) * 4;
      if (!(A[k] >= P)) { d[o + 3] = 0; continue; }
      const edge = (i > 0 && !(A[k - 1] >= P)) || (i < N - 1 && !(A[k + 1] >= P)) || (j > 0 && !(A[k - N] >= P)) || (j < N - 1 && !(A[k + N] >= P));
      d[o] = 56; d[o + 1] = 217; d[o + 2] = 169; d[o + 3] = edge ? 255 : 80;
    }
    ctx.putImageData(img, 0, 0);
  }
  physShown() { return this.layers.physarea.on || S.tool === "physics"; }

  buildGhost() {
    const A = S.base.scrap0, { img, ctx } = this.ras.ghost, d = img.data;
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const k = j * N + i, o = ((N - 1 - j) * N + i) * 4, v = A[k];
      if (v <= 0) { d[o + 3] = 0; continue; }
      const edge = (i > 0 && A[k - 1] <= 0) || (i < N - 1 && A[k + 1] <= 0) || (j > 0 && A[k - N] <= 0) || (j < N - 1 && A[k + N] <= 0);
      d[o] = 110; d[o + 1] = 211; d[o + 2] = 255; d[o + 3] = edge ? 255 : Math.min(140, 20 + v * 10);
    }
    ctx.putImageData(img, 0, 0);
  }

  // ---- frame
  draw() {
    if (!S.base || !S.level) return;
    const ctx = this.ctx, L = this.layers, v = S.view, { x0, z0 } = S.base;
    let built = false;
    if (this.stale.terrain) { this.buildTerrain(); this.stale.terrain = false; built = true; }
    if (L.slope.on && this.stale.slope && S.derived.slope) { this.buildSlope(); this.stale.slope = false; built = true; }
    if (L.reach.on && this.stale.reach && S.derived.reach) { this.buildReach(); this.stale.reach = false; built = true; }
    const heldOn = this.heldShown();
    if (heldOn && this.stale.held && S.held) { this.buildHeld(); this.stale.held = false; built = true; }
    if (L.scrap.on && this.stale.scrap && S.derived.pile) { this.buildScrap(); this.stale.scrap = false; built = true; }
    const physOn = this.physShown();
    if (physOn && this.stale.physarea && S.phys) { this.buildPhysArea(); this.stale.physarea = false; built = true; }
    if (L.ghost.on && this.stale.ghost) { this.buildGhost(); this.stale.ghost = false; built = true; }
    // The full-screen passes per frame are what a 4K screen pays for (memory bandwidth), so the raster layers are
    // merged into one 600 x 600 image here (cheap, 1:1) and drawn to the screen with a single drawImage.
    if (built) this.rasVersion = (this.rasVersion || 0) + 1;
    const on = (id) => (id === "held" ? heldOn && !!S.held : id === "physarea" ? physOn && !!S.phys : L[id].on);
    const rsig = `${this.rasVersion}|${RASTERS.map((id) => (on(id) ? L[id].opacity : "-"))}`;
    if (rsig !== this.rasSig) {
      const g = this.rasAll.ctx;
      g.globalAlpha = 1; g.drawImage(this.ras.terrain.c, 0, 0);
      for (const id of RASTERS) {
        if (!on(id)) continue;
        g.globalAlpha = L[id].opacity; g.drawImage(this.ras[id].c, 0, 0);
      }
      g.globalAlpha = 1;
      this.rasSig = rsig;
    }

    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    // raster layers in world space: image pixel (col i, row r) covers x0 + i, z0 + N - 1 - r
    const [ox, oy] = this.toScreen(x0, z0 + N), side = N * v.scale;
    if (!(ox < -1 && oy < -1 && ox + side > this.w + 1 && oy + side > this.h + 1)) {     // background shows
      ctx.fillStyle = "#0d0e0f"; ctx.fillRect(0, 0, this.w, this.h);
    }
    ctx.save();
    ctx.translate(ox, oy); ctx.scale(v.scale, v.scale);
    ctx.imageSmoothingEnabled = v.scale < 6;
    ctx.drawImage(this.rasAll.c, 0, 0);
    ctx.restore();
    ctx.strokeStyle = "#3a3d42"; ctx.lineWidth = 1; ctx.strokeRect(ox, oy, side, side);

    // is the view moving? the caches are only redrawn once it has been still for SETTLE_MS
    const now = performance.now(), vk = `${v.cx},${v.cz},${v.scale},${this.w},${this.h}`;
    if (vk !== this.lastView) {
      this.lastView = vk; this.viewChangedAt = now;
      clearTimeout(this.settleTimer);
      this.settleTimer = setTimeout(() => this.request(), SETTLE_MS + 10);
    }
    const moving = now - this.viewChangedAt < SETTLE_MS;
    const D = S.derived;
    for (const k of ["contours", "issues", "cover"]) {
      const cur = k === "issues" ? this.issueById : D[k];
      if (cur !== this.seen[k]) { this.seen[k] = cur; this.gen[k]++; }
    }
    const lay = (id) => `${L[id].on ? 1 : 0}${L[id].opacity}`;

    // under the roads: contours, grid, the original cliff lines and the base
    // (the base is drawn live on top while it is selected, so dragging it does not redraw the cache)
    const parts = [], sel = S.selection, baseSel = sel === BASE_ID;
    parts.push(this.cached("under", `${this.gen.contours}|${lay("contours")}|${lay("grid")}|${lay("cliffs")}${cliffState.gen}|${baseSel ? "-" : baseKey()}`, moving, () => {
      if (L.contours.on && D.contours) this.drawContours();
      if (L.grid.on) this.drawGrid();
      if (L.cliffs.on) drawCliffs(this);
      if (!baseSel) this.drawBase();
    }));
    // roads have wide round-joined strokes, also slow to draw: cached, redrawn while a road is edited
    if (L.roads.on && (S.level.roads || []).length) {
      const rs = `${JSON.stringify(S.level.roads)}|${(S.roads || []).map((r) => (r ? this.objId(r.S) : 0))}|${this.selRoad}|${this.selPoint}|${this.showAllRoadPoints}|${lay("labels")}`;
      parts.push(this.cached("roads", rs, moving, () => { this.drawRoads(); if (L.labels.on) this.drawRoadLabels(); }));
    }
    // objects except the selected one (that one is drawn live on top, so dragging it does not redraw the cache)
    parts.push(this.cached("over", this.objectSig(sel), moving, () => { this.skip = sel; this.drawObjects(); this.skip = null; }));
    this.blitLayers(parts);
    if (baseSel) { this.drawBase(); if (L.spawn.on) this.drawSpawn(); }
    else if (sel) { this.only = sel; this.drawObjects(); this.only = null; }
    if (this.layers.relays.on) this.drawRelays();
    this.drawSelection();
    this.drawPickMarks();
    this.drawClashes();
    drawCliffFocus(this);
    if (this.overlay) { ctx.save(); this.overlay(ctx, this); ctx.restore(); }
    this.hud();
  }

  drawObjects() {
    const L = this.layers;
    if (L.ghost.on) this.drawGhostObjects();
    if (L.building.on) this.drawBuildings();
    if (L.crane.on) this.drawCraneReach();
    for (const kind of ["safe", "crane", "relic", "puzzle"]) if (L[kind].on) this.drawPoints(kind);
    if (L.spawn.on && !this.only && this.skip !== BASE_ID) this.drawSpawn();
    if (L.labels.on) this.drawLabels();
  }

  // Reach ring (annulus REACH_MIN..REACH_MAX) and the link to the drop-off pad: light for every crane, strong for
  // the selected one.
  drawCraneReach() {
    const ctx = this.ctx, col = KIND_INFO.crane.color, sc = S.view.scale;
    ctx.save(); ctx.globalAlpha = this.layers.crane.opacity;
    for (const bo of S.base.meta.objects) {
      if (bo.kind !== "crane" || !this.keep(bo.id)) continue;
      const p = place(bo.id), pad = padOf(bo.id), strong = this.only === bo.id;
      if (S.level.settings.foundation === "rest") {      // the pad under its foot (compose.js cranePads), drawn as a building's
        const [fx, fz] = craneFoot(p.x, p.z, p.yaw), m = CRANE_PAD.margin, f = CRANE_PAD.feather;
        this.rectPath(fx, fz, p.yaw, CRANE_FOOT.hx + m, CRANE_FOOT.hz + m);
        ctx.fillStyle = "rgba(205,184,154,0.16)"; ctx.fill();
        ctx.strokeStyle = "rgba(205,184,154,0.65)"; ctx.lineWidth = 1; ctx.setLineDash([5, 3]); ctx.stroke();
        this.rectPath(fx, fz, p.yaw, CRANE_FOOT.hx + m + f, CRANE_FOOT.hz + m + f);
        ctx.strokeStyle = "rgba(205,184,154,0.25)"; ctx.stroke(); ctx.setLineDash([]);
      }
      const [sx, sy] = this.toScreen(p.x, p.z), [px, py] = this.toScreen(pad.x, pad.z), R = REACH_MAX * sc;
      const dy = S.H ? craneGeom(bo.id).dy : 0, bad = dy > PAD_HI, padCol = bad ? "#ff4d4d" : col;
      if (!this.visible(p.x, p.z, Math.max(R, Math.hypot(px - sx, py - sy)) + 12)) continue;
      ctx.beginPath(); ctx.arc(sx, sy, R, 0, 7);
      if (REACH_MIN * sc > 2) { ctx.moveTo(sx + REACH_MIN * sc, sy); ctx.arc(sx, sy, REACH_MIN * sc, 0, 7, true); }
      if (strong) { ctx.fillStyle = "rgba(255,122,60,0.07)"; ctx.fill("evenodd"); }
      if (!strong) { ctx.strokeStyle = "rgba(0,0,0,0.45)"; ctx.lineWidth = 3; ctx.stroke(); }
      ctx.strokeStyle = strong ? col : "rgba(255,150,100,0.9)"; ctx.lineWidth = strong ? 1.5 : 1;
      if (!strong) ctx.setLineDash([6, 4]);
      ctx.stroke(); ctx.setLineDash([]);
      ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(px, py);
      ctx.strokeStyle = bad ? padCol : strong ? col : "rgba(255,122,60,0.7)"; ctx.lineWidth = strong || bad ? 2 : 1;
      if (bad) ctx.setLineDash([5, 3]);
      ctx.stroke(); ctx.setLineDash([]);
      const r = strong || bad ? 7 : 5;
      ctx.beginPath(); ctx.arc(px, py, r, 0, 7); ctx.fillStyle = bad ? "rgba(90,10,10,0.75)" : "rgba(12,12,12,0.55)"; ctx.fill();
      ctx.lineWidth = strong || bad ? 2.5 : 1.8; ctx.strokeStyle = padCol; ctx.stroke();
      if (bad) { ctx.beginPath(); ctx.moveTo(px - 3, py - 3); ctx.lineTo(px + 3, py + 3); ctx.moveTo(px + 3, py - 3); ctx.lineTo(px - 3, py + 3); ctx.lineWidth = 2; ctx.stroke(); }
      else { ctx.beginPath(); ctx.arc(px, py, 1.8, 0, 7); ctx.fillStyle = col; ctx.fill(); }
    }
    ctx.restore();
  }

  drawSpawn() {
    const sp = startAt();
    const ctx = this.ctx, [sx, sy] = this.toScreen(sp.x, sp.z), a = (sp.heading || 0) * Math.PI / 180;
    if (!this.visible(sp.x, sp.z, 40)) return;
    ctx.save(); ctx.globalAlpha = this.layers.spawn.opacity;
    ctx.translate(sx, sy); ctx.rotate(a); ctx.scale(1.4, 1.4);   // heading 0 = +z = up on the map
    ctx.beginPath(); ctx.moveTo(0, -13); ctx.lineTo(6, -2); ctx.lineTo(2, -3); ctx.lineTo(2, 5); ctx.lineTo(-2, 5); ctx.lineTo(-2, -3); ctx.lineTo(-6, -2); ctx.closePath();
    ctx.fillStyle = "#78ff8c"; ctx.fill(); ctx.strokeStyle = "#0c0c0c"; ctx.lineWidth = 1.2; ctx.stroke();
    ctx.scale(1 / 1.4, 1 / 1.4); ctx.rotate(-a);
    ctx.beginPath(); ctx.arc(0, 0, 2.2, 0, 7); ctx.fillStyle = "#0c0c0c"; ctx.fill();
    if (this.layers.labels.on) {
      ctx.font = "600 10px ui-monospace, monospace"; ctx.textBaseline = "middle"; ctx.lineWidth = 3; ctx.strokeStyle = "rgba(0,0,0,0.85)";
      ctx.fillStyle = "#78ff8c"; ctx.strokeText("SPAWN", 10, 2); ctx.fillText("SPAWN", 10, 2);
    }
    ctx.restore();
  }
  objId(o) {                                   // a stable number per object identity
    this.ids ||= new WeakMap();
    let n = this.ids.get(o);
    if (!n) { n = this.nextId = (this.nextId || 0) + 1; this.ids.set(o, n); }
    return n;
  }
  keep(id) { return !isUnplaced(id) && (this.only ? id === this.only : id !== this.skip); }   // unplaced: not drawn

  // everything the cached object layer depends on, apart from the view
  objectSig(sel) {
    const L = this.layers, parts = [sel || "", sel === BASE_ID ? "" : baseKey(), this.gen.issues, this.gen.cover, S.level.settings.cover_min, S.level.settings.foundation];
    for (const id of ["ghost", "building", "puzzle", "relic", "crane", "safe", "spawn", "labels"]) parts.push(L[id].on ? L[id].opacity : "-");
    const objs = S.level.objects;
    for (const id in objs) {
      if (id === sel) continue;
      const p = objs[id], pad = p.pad;
      parts.push(id, p.unplaced ? "u" : "", p.x, p.z, p.yaw, pad ? (pad.enabled === undefined ? `${pad.x}/${pad.z}` : `${pad.enabled}${pad.margin}/${pad.feather}`) : "");
    }
    return parts.join(",");
  }

  // Draw a layer through its screen-sized cache. The cache is redrawn when its signature changes or the view has
  // changed and is no longer moving; otherwise it is blitted, transformed from the view it was drawn at.
  cached(name, sig, moving, render) {
    const C = this.cache[name], v = S.view, ctx = this.ctx;
    const sameView = C.view && C.view.cx === v.cx && C.view.cz === v.cz && C.view.scale === v.scale;
    if (!C.view || ((C.sig !== sig || !sameView) && !moving)) {
      const main = this.ctx;
      this.ctx = C.ctx;
      C.ctx.setTransform(1, 0, 0, 1, 0, 0); C.ctx.clearRect(0, 0, C.c.width, C.c.height);
      C.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      C.ctx.save(); render(); C.ctx.restore();
      this.ctx = main;
      C.sig = sig; C.view = { cx: v.cx, cz: v.cz, scale: v.scale }; C.version = (C.version || 0) + 1;
      this.stats[name] = (this.stats[name] || 0) + 1;
    }
    return C;
  }

  // Draw the cached vector layers: merged into one canvas when they were drawn at the same view (one full-screen
  // pass per frame instead of three), each on its own otherwise.
  blitLayers(parts) {
    const V = parts[0].view, same = parts.every((C) => C.view.cx === V.cx && C.view.cz === V.cz && C.view.scale === V.scale);
    if (!same) { for (const C of parts) this.blit(C); return; }
    const M = this.cache.merged, key = parts.map((C) => `${C === this.cache.under ? "u" : C === this.cache.roads ? "r" : "o"}${C.version}`).join(",");
    if (M.sig !== key || !M.view || M.view.cx !== V.cx || M.view.cz !== V.cz || M.view.scale !== V.scale) {
      M.ctx.setTransform(1, 0, 0, 1, 0, 0); M.ctx.clearRect(0, 0, M.c.width, M.c.height);
      for (const C of parts) M.ctx.drawImage(C.c, 0, 0);
      M.sig = key; M.view = { ...V };
    }
    this.blit(M);
  }

  blit(C) {
    const v = S.view, ctx = this.ctx, k = v.scale / C.view.scale;
    if (k === 1 && C.view.cx === v.cx && C.view.cz === v.cz) { ctx.drawImage(C.c, 0, 0, this.w, this.h); return; }
    const dx = (this.w / 2) * (1 - k) + (C.view.cx - v.cx) * v.scale;
    const dy = (this.h / 2) * (1 - k) - (C.view.cz - v.cz) * v.scale;
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(C.c, dx, dy, this.w * k, this.h * k);
  }

  // is a screen-space circle around (x, z) with radius r (px) on screen?
  visible(x, z, r) {
    const [sx, sy] = this.toScreen(x, z);
    return sx > -r && sy > -r && sx < this.w + r && sy < this.h + r;
  }

  // the map's scale, dim at the right of the status bar; the corner of the map (#hud) only says what is loading
  hud() {
    const h = document.getElementById("hud"), s = document.getElementById("st-scale");
    if (s) s.textContent = S.view.scale >= 1 ? `${S.view.scale.toFixed(1)} px/m` : `${(1 / S.view.scale).toFixed(1)} m/px`;
    if (h && !h.dataset.busy) h.textContent = "";
  }

  drawContours() {
    const ctx = this.ctx, { minor, major } = S.derived.contours, v = S.view, a = this.layers.contours.opacity;
    const [vx0, vz1] = this.toWorld(0, 0), [vx1, vz0] = this.toWorld(this.w, this.h);
    const path = (arr) => {
      ctx.beginPath();
      for (let k = 0; k < arr.length; k += 4) {
        const x = arr[k], z = arr[k + 1];
        if (x < vx0 - 2 || x > vx1 + 2 || z < vz0 - 2 || z > vz1 + 2) continue;
        ctx.moveTo((x - v.cx) * v.scale + this.w / 2, this.h / 2 - (z - v.cz) * v.scale);
        ctx.lineTo((arr[k + 2] - v.cx) * v.scale + this.w / 2, this.h / 2 - (arr[k + 3] - v.cz) * v.scale);
      }
      ctx.stroke();
    };
    ctx.lineWidth = 1 / this.dpr;      // one device pixel: Skia's fast hairline path
    if (v.scale > 2) { ctx.strokeStyle = `rgba(20,18,14,${Math.min(1, a * 1.1)})`; path(minor); }
    ctx.strokeStyle = `rgba(16,14,10,${Math.min(1, a * 2.4)})`; path(major);
  }

  drawGrid() {
    const ctx = this.ctx, { x0, z0 } = S.base;
    ctx.save(); ctx.globalAlpha = this.layers.grid.opacity; ctx.strokeStyle = "#d0d0d0"; ctx.lineWidth = 1;
    ctx.font = "10px ui-monospace, monospace"; ctx.fillStyle = "#e0e0e0";
    ctx.beginPath();
    for (let x = Math.ceil(x0 / 50) * 50; x <= x0 + N; x += 50) { const [a, b] = this.toScreen(x, z0), [, c] = this.toScreen(x, z0 + N); ctx.moveTo(a, b); ctx.lineTo(a, c); }
    for (let z = Math.ceil(z0 / 50) * 50; z <= z0 + N; z += 50) { const [a, b] = this.toScreen(x0, z), [c] = this.toScreen(x0 + N, z); ctx.moveTo(a, b); ctx.lineTo(c, b); }
    ctx.stroke();
    for (let x = Math.ceil(x0 / 50) * 50; x <= x0 + N; x += 50) { const [a, b] = this.toScreen(x, z0 + N); ctx.fillText(String(x), a + 2, Math.max(b, 0) + 11); }
    for (let z = Math.ceil(z0 / 50) * 50; z <= z0 + N; z += 50) { const [a, b] = this.toScreen(x0, z); ctx.fillText(String(z), Math.max(a, 0) + 2, b - 2); }
    ctx.restore();
  }

  drawBase() {
    const ctx = this.ctx, b = baseAt(), [sx, sy] = this.toScreen(b.x, b.z), s = S.view.scale;
    ctx.save();
    ctx.beginPath(); ctx.arc(sx, sy, b.radius * s, 0, 7);
    ctx.fillStyle = "rgba(120,255,140,0.10)"; ctx.fill();
    ctx.strokeStyle = "rgba(120,255,140,0.85)"; ctx.lineWidth = 1.5; ctx.stroke();
    ctx.setLineDash([4, 4]); ctx.beginPath(); ctx.arc(sx, sy, b.plateau_outer * s, 0, 7);
    ctx.strokeStyle = "rgba(120,255,140,0.35)"; ctx.lineWidth = 1; ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = "#78ff8c"; ctx.font = "600 10px ui-monospace, monospace"; ctx.textAlign = "center";
    ctx.fillText("BASE", sx, sy - Math.min(b.radius * s * 0.6, 22));
    ctx.restore();
  }

  drawGhostObjects() {
    const ctx = this.ctx;
    ctx.save(); ctx.globalAlpha = this.layers.ghost.opacity;
    for (const bo of S.base.meta.objects) {
      if (!this.keep(bo.id) || bo.added) continue;
      if (bo.kind === "safe" && S.view.scale < 1.2) continue;
      const [sx, sy] = this.toScreen(bo.x, bo.z);
      ctx.strokeStyle = "#6fd3ff"; ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
      if (bo.kind === "building") this.rectPath(bo.x, bo.z, bo.yaw, bo.hx, bo.hz);
      else { ctx.beginPath(); ctx.arc(sx, sy, Math.max(4, bo.radius * S.view.scale), 0, 7); }
      ctx.stroke(); ctx.setLineDash([]);
      if (isMoved(bo.id)) {
        const p = place(bo.id), [px, py] = this.toScreen(p.x, p.z);
        ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(px, py); ctx.stroke();
      }
    }
    ctx.restore();
  }

  roadColor(i) { return i === this.selRoad ? "#ffe2a8" : "#f2e9dc"; }

  drawRoads() {
    const ctx = this.ctx, s = S.view.scale;
    (S.level.roads || []).forEach((road, ri) => {
      const info = S.roads[ri];
      const sel = ri === this.selRoad;
      if (info && info.S.length > 1) {
        const pts = info.S;
        const hw = (road.width || 6) / 2, fo = road.falloff || 6;
        ctx.lineJoin = "round"; ctx.lineCap = "round";
        const line = () => { ctx.beginPath(); pts.forEach(([x, z], k) => { const [a, b] = this.toScreen(x, z); k ? ctx.lineTo(a, b) : ctx.moveTo(a, b); }); };
        line(); ctx.strokeStyle = "rgba(242,233,220,0.10)"; ctx.lineWidth = Math.max(2, (hw + fo) * 2 * s); ctx.stroke();
        line(); ctx.strokeStyle = sel ? "rgba(255,210,140,0.45)" : "rgba(242,233,220,0.30)"; ctx.lineWidth = Math.max(2, hw * 2 * s); ctx.stroke();
        line(); ctx.strokeStyle = this.roadColor(ri); ctx.lineWidth = sel ? 1.8 : 1.2; ctx.setLineDash([6, 5]); ctx.stroke(); ctx.setLineDash([]);
      }
      if (sel || this.showAllRoadPoints) {
        road.points.forEach(([x, z], k) => {
          const [a, b] = this.toScreen(x, z);
          ctx.beginPath(); ctx.arc(a, b, k === this.selPoint && sel ? 6 : 4.5, 0, 7);
          ctx.fillStyle = k === this.selPoint && sel ? "#4fd1c5" : "#1a1307"; ctx.fill();
          ctx.strokeStyle = sel ? "#ffd28c" : "#f2e9dc"; ctx.lineWidth = 1.5; ctx.stroke();
        });
      }
    });
  }

  rectPath(x, z, yaw, hx, hz, append = false) {
    const c = Math.cos(yaw * Math.PI / 180), s = Math.sin(yaw * Math.PI / 180), ctx = this.ctx;
    if (!append) ctx.beginPath();
    [[-1, -1], [1, -1], [1, 1], [-1, 1]].forEach(([a, b], k) => {
      const lx = a * hx, lz = b * hz;
      const [sx, sy] = this.toScreen(x + c * lx + s * lz, z - s * lx + c * lz);
      k ? ctx.lineTo(sx, sy) : ctx.moveTo(sx, sy);
    });
    ctx.closePath();
  }

  drawBuildings() {
    const ctx = this.ctx, sc = S.view.scale, col = KIND_INFO.building.color;
    ctx.save(); ctx.globalAlpha = this.layers.building.opacity;
    for (const bo of S.base.meta.objects) {
      if (bo.kind !== "building" || !this.keep(bo.id)) continue;
      const p = place(bo.id), pad = p.pad || {};
      if (!this.visible(p.x, p.z, (Math.hypot(bo.hx, bo.hz) + 12) * sc + 10)) continue;
      if (pad.enabled) {
        const m = pad.margin ?? 2, f = pad.feather ?? 6;
        this.rectPath(p.x, p.z, p.yaw, bo.hx + m, bo.hz + m);
        ctx.fillStyle = "rgba(205,184,154,0.16)"; ctx.fill();
        ctx.strokeStyle = "rgba(205,184,154,0.65)"; ctx.lineWidth = 1; ctx.setLineDash([5, 3]); ctx.stroke();
        this.rectPath(p.x, p.z, p.yaw, bo.hx + m + f, bo.hz + m + f);
        ctx.strokeStyle = "rgba(205,184,154,0.25)"; ctx.stroke(); ctx.setLineDash([]);
      }
      if (sc > 1.6 && bo.outline) {        // piece outlines: one path per building, hairline stroke
        const c = Math.cos(p.yaw * Math.PI / 180), s = Math.sin(p.yaw * Math.PI / 180);
        ctx.fillStyle = "rgba(60,52,42,0.75)"; ctx.strokeStyle = col; ctx.lineWidth = 1 / this.dpr;
        ctx.beginPath();
        for (const [lx, lz, hx, hz, a] of bo.outline) {
          const wx = p.x + c * lx + s * lz, wz = p.z - s * lx + c * lz;
          this.rectPath(wx, wz, p.yaw + a, hx, hz, true);
        }
        ctx.fill(); ctx.stroke();
      }
      this.riderPath(bo, p);                // the scrap riding on it: part of the building, it moves with it
      ctx.fillStyle = "rgba(205,184,154,0.4)"; ctx.fill();
      this.rectPath(p.x, p.z, p.yaw, bo.hx, bo.hz);
      ctx.strokeStyle = col; ctx.lineWidth = 1.4;
      if (sc <= 1.6) { ctx.fillStyle = "rgba(205,184,154,0.35)"; ctx.fill(); }
      ctx.stroke();
      if (bo.layer === 2) { const [a, b] = this.toScreen(p.x, p.z); ctx.fillStyle = col; ctx.fillRect(a - 1.5, b - 1.5, 3, 3); }
      this.issueRing(bo.id, p.x, p.z, Math.max(bo.hx, bo.hz) * sc + 4);
    }
    ctx.restore();
  }

  issueRing(id, x, z, r) {
    const lv = this.issueById.get(id); if (!lv) return;
    const [a, b] = this.toScreen(x, z), ctx = this.ctx;
    ctx.beginPath(); ctx.arc(a + r * 0.72, b - r * 0.72, 3.5, 0, 7);
    ctx.fillStyle = lv === "error" ? "#ff5a4e" : "#f2c14e"; ctx.fill();
    ctx.strokeStyle = "#000"; ctx.lineWidth = 1; ctx.stroke();
  }

  drawPoints(kind) {
    const ctx = this.ctx, col = KIND_INFO[kind].color, sc = S.view.scale;
    if (kind === "safe" && sc < 0.8) return;
    ctx.save(); ctx.globalAlpha = this.layers[kind].opacity;
    for (const bo of S.base.meta.objects) {
      if (bo.kind !== kind || !this.keep(bo.id)) continue;
      const p = place(bo.id), [sx, sy] = this.toScreen(p.x, p.z);
      const r = Math.max(kind === "safe" ? 3.5 : 6, (bo.radius || 1) * sc);
      if (sx < -r - 20 || sy < -r - 20 || sx > this.w + r + 20 || sy > this.h + r + 20) continue;
      const yr = p.yaw * Math.PI / 180;
      ctx.lineWidth = 1.6; ctx.strokeStyle = "#0c0c0c"; ctx.fillStyle = col;
      ctx.beginPath();
      if (kind === "puzzle") ctx.arc(sx, sy, r, 0, 7);
      else if (kind === "relic") { ctx.moveTo(sx, sy - r * 1.2); ctx.lineTo(sx + r, sy); ctx.lineTo(sx, sy + r * 1.2); ctx.lineTo(sx - r, sy); ctx.closePath(); }
      else if (kind === "crane") { ctx.rect(sx - r * 0.7, sy - r * 0.7, r * 1.4, r * 1.4); }
      else ctx.rect(sx - r * 0.8, sy - r * 0.8, r * 1.6, r * 1.6);
      ctx.fill(); ctx.stroke();
      if (kind !== "safe" || sc > 3) {      // heading tick
        ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(sx + Math.sin(yr) * (r + (kind === "crane" ? 10 : 5)), sy - Math.cos(yr) * (r + (kind === "crane" ? 10 : 5)));
        ctx.strokeStyle = kind === "crane" ? col : "#0c0c0c"; ctx.lineWidth = kind === "crane" ? 2.5 : 1.5; ctx.stroke();
      }
      if (kind === "puzzle" || kind === "relic") {
        const cov = S.derived.cover[bo.id], cm = S.level.settings.cover_min, need = cm === null || cm === undefined || cm === "" || !Number.isFinite(+cm) ? 1 : +cm;
        if (cov !== undefined && cov < need) { ctx.beginPath(); ctx.arc(sx, sy, r + 3.5, 0, 7); ctx.setLineDash([2, 2]); ctx.strokeStyle = "#f2c14e"; ctx.lineWidth = 1.2; ctx.stroke(); ctx.setLineDash([]); }
      }
      this.issueRing(bo.id, p.x, p.z, r + 2);
    }
    ctx.restore();
  }

  drawLabels() {
    const ctx = this.ctx, sc = S.view.scale, L = this.layers;
    ctx.save(); ctx.globalAlpha = L.labels.opacity; ctx.font = "11px Inter, system-ui, sans-serif"; ctx.textBaseline = "middle";
    ctx.lineWidth = 3; ctx.strokeStyle = "rgba(0,0,0,0.85)";
    for (const bo of S.base.meta.objects) {
      if (!L[bo.kind].on || !this.keep(bo.id)) continue;
      if (bo.kind === "safe" && sc < 2.5) continue;
      if (bo.kind === "building" && sc < 3.5) continue;
      const p = place(bo.id), [sx, sy] = this.toScreen(p.x, p.z);
      if (sx < -50 || sy < -20 || sx > this.w + 50 || sy > this.h + 20) continue;
      const off = bo.kind === "building" ? Math.min(bo.hx, bo.hz) * sc * 0.2 : Math.max(7, (bo.radius || 1) * sc) + 4;
      ctx.fillStyle = KIND_INFO[bo.kind].color;
      ctx.strokeText(bo.name, sx + off, sy); ctx.fillText(bo.name, sx + off, sy);
    }
    ctx.restore();
  }

  drawRoadLabels() {
    const ctx = this.ctx;
    ctx.save(); ctx.globalAlpha = this.layers.labels.opacity; ctx.font = "11px Inter, system-ui, sans-serif"; ctx.textBaseline = "middle";
    ctx.lineWidth = 3; ctx.strokeStyle = "rgba(0,0,0,0.85)";
    (S.level.roads || []).forEach((road, ri) => {
      const pt = road.points[0]; if (!pt) return;
      const [sx, sy] = this.toScreen(pt[0], pt[1]);
      ctx.fillStyle = "#f2e9dc"; const t = road.name || `Road ${ri + 1}`;
      ctx.strokeText(t, sx + 8, sy - 10); ctx.fillText(t, sx + 8, sy - 10);
    });
    ctx.restore();
  }

  handlePos(id) {
    const bo = S.base.objById.get(id), p = place(id), sc = S.view.scale;
    const r = bo.kind === "building" ? Math.max(bo.hx, bo.hz) * sc + 22 : Math.max(8, (bo.radius || 1) * sc) + 22;
    const [sx, sy] = this.toScreen(p.x, p.z), a = p.yaw * Math.PI / 180;
    return [sx + Math.sin(a) * r, sy - Math.cos(a) * r, sx, sy];
  }

  // one path of 1 m squares, one per cell of scrap riding on a building
  riderPath(bo, p) {
    const r = riderCells(bo.id), ctx = this.ctx;
    ctx.beginPath();
    if (!r) return;
    const c = Math.cos(p.yaw * Math.PI / 180), s = Math.sin(p.yaw * Math.PI / 180);
    for (let q = 0; q < r.length; q += 2) this.rectPath(p.x + c * r[q] + s * r[q + 1], p.z - s * r[q] + c * r[q + 1], p.yaw, 0.5, 0.5, true);
  }

  // A building's real shape (pieces and the scrap riding on it), for the clash overlay.
  buildingShape(id, stroke, lw, fill, riders) {
    const bo = S.base.objById.get(id), p = place(id), ctx = this.ctx;
    const c = Math.cos(p.yaw * Math.PI / 180), s = Math.sin(p.yaw * Math.PI / 180);
    ctx.beginPath();
    for (const [lx, lz, hx, hz, a] of bo.outline || []) this.rectPath(p.x + c * lx + s * lz, p.z - s * lx + c * lz, p.yaw + a, hx, hz, true);
    if (fill) { ctx.fillStyle = fill; ctx.fill(); }
    ctx.strokeStyle = stroke; ctx.lineWidth = lw; ctx.stroke();
    this.riderPath(bo, p);
    ctx.fillStyle = riders; ctx.fill();
  }

  // While a crane, puzzle terminal, relic, safe or building is selected (or dragged), or the Road tool is on: the
  // buildings it runs into in amber with the reason, and for a crane every building near its tower, drawn whatever
  // the Buildings layer shows.
  drawClashes() {
    if (!S.base || !S.level) return;
    const live = liveClashes(this.selRoad ?? -1);
    if (!live.bad.size && !live.near.size) return;
    const ctx = this.ctx;
    ctx.save();
    for (const id of live.near) if (!live.bad.has(id)) this.buildingShape(id, "rgba(255,255,255,0.9)", 1.2, "rgba(255,255,255,0.12)", "rgba(255,255,255,0.22)");
    ctx.font = "600 12px Inter, system-ui, sans-serif"; ctx.textBaseline = "middle";
    for (const [id, why] of live.bad) {
      this.buildingShape(id, "#ffb020", 2, "rgba(255,176,32,0.22)", "rgba(255,176,32,0.18)");
      if (S.view.scale < 1.2 || live.quiet.has(id)) continue;   // labels only when readable, and only for the selected road
      const p = place(id), [sx, sy] = this.toScreen(p.x, p.z), w = ctx.measureText(why).width;
      ctx.fillStyle = "rgba(12,12,12,0.85)"; ctx.fillRect(sx - w / 2 - 5, sy - 10, w + 10, 20);
      ctx.fillStyle = "#ffb020"; ctx.fillText(why, sx - w / 2, sy);
    }
    ctx.restore();
  }

  // The picker's drop point (pickAt: {x, z}) and the object a picker row points at (hover: an id): where it is now,
  // ringed and dashed, with a line from the drop point. Set by picker.js.
  drawPickMarks() {
    const at = this.pickAt, id = this.hover, ctx = this.ctx;
    if (!at && !id) return;
    ctx.save();
    ctx.strokeStyle = "#f2b632"; ctx.lineWidth = 2;
    let ax, ay;
    if (at) {
      [ax, ay] = this.toScreen(at.x, at.z);
      ctx.beginPath(); ctx.arc(ax, ay, 9, 0, 7); ctx.moveTo(ax - 15, ay); ctx.lineTo(ax + 15, ay); ctx.moveTo(ax, ay - 15); ctx.lineTo(ax, ay + 15); ctx.stroke();
    }
    if (id && S.base.objById.has(id) && S.level.objects[id] && !S.level.objects[id].unplaced) {
      const bo = S.base.objById.get(id), p = place(id), [sx, sy] = this.toScreen(p.x, p.z);
      const r = Math.max(14, (bo.kind === "building" ? Math.max(bo.hx, bo.hz) : (bo.radius || 1)) * S.view.scale + 8);
      ctx.setLineDash([5, 4]);
      ctx.beginPath(); ctx.arc(sx, sy, r, 0, 7); ctx.stroke();
      if (at) { ctx.lineWidth = 1.5; ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(sx, sy); ctx.stroke(); }
    }
    ctx.restore();
  }

  drawSelection() {
    const id = S.selection; if (!id) return;
    if (id === BASE_ID) {                      // the base: its footprint (what must stay on the map), no turn handle
      const b = baseAt(), [sx, sy] = this.toScreen(b.x, b.z), ctx = this.ctx, r = (b.footprint_r ?? b.plateau_inner) * S.view.scale;
      ctx.save(); ctx.strokeStyle = "#4fd1c5"; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(sx, sy, Math.max(9, r), 0, 7); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(sx - 6, sy); ctx.lineTo(sx + 6, sy); ctx.moveTo(sx, sy - 6); ctx.lineTo(sx, sy + 6); ctx.stroke();
      ctx.restore();
      return;
    }
    const bo = S.base.objById.get(id), p = place(id), ctx = this.ctx, sc = S.view.scale;
    ctx.save();
    ctx.strokeStyle = "#4fd1c5"; ctx.lineWidth = 2;
    if (bo.kind === "building") this.rectPath(p.x, p.z, p.yaw, bo.hx + 0.6, bo.hz + 0.6);
    else { const [sx, sy] = this.toScreen(p.x, p.z); ctx.beginPath(); ctx.arc(sx, sy, Math.max(9, (bo.radius || 1) * sc + 4), 0, 7); }
    ctx.stroke();
    if (bo.kind === "crane" && this.layers.crane.on) { this.drawPadZone(id); this.drawSweepProblems(id); this.drawNoPickup(id); }
    const [hx, hy, sx, sy] = this.handlePos(id);
    ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(hx, hy); ctx.lineWidth = 1; ctx.stroke();
    ctx.beginPath(); ctx.arc(hx, hy, 5.5, 0, 7); ctx.fillStyle = "#0d0e0f"; ctx.fill(); ctx.lineWidth = 2; ctx.stroke();
    ctx.restore();
  }

  // the selected crane never picks up within NO_PICKUP m of its own pad: a dashed circle
  drawNoPickup(id) {
    const pad = padOf(id), [px, py] = this.toScreen(pad.x, pad.z), ctx = this.ctx;
    ctx.save(); ctx.beginPath(); ctx.arc(px, py, NO_PICKUP * S.view.scale, 0, 7);
    ctx.fillStyle = "rgba(79,209,197,0.08)"; ctx.fill();
    ctx.setLineDash([4, 4]); ctx.strokeStyle = "rgba(79,209,197,0.9)"; ctx.lineWidth = 1.5; ctx.stroke();
    ctx.restore();
  }

  // every crane that passes scrap on: an arrow from its pad to the crane that picks it up (amber when the pad is
  // too close to the receiving crane's own pad, so it will not pick up there)
  drawRelays() {
    const ctx = this.ctx;
    ctx.save(); ctx.globalAlpha = this.layers.relays.opacity; ctx.lineWidth = 2;
    for (const r of craneRelays()) {
      const a = padOf(r.from), b = place(r.to), [ax, ay] = this.toScreen(a.x, a.z), [bx, by] = this.toScreen(b.x, b.z);
      const col = r.close ? "#f5b942" : "#4fd1c5", ang = Math.atan2(by - ay, bx - ax), L = Math.hypot(bx - ax, by - ay), cut = Math.min(10, L / 3);
      const ex = bx - Math.cos(ang) * cut, ey = by - Math.sin(ang) * cut;
      ctx.strokeStyle = col; ctx.fillStyle = col; ctx.setLineDash(r.close ? [5, 4] : []);
      ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(ex, ey); ctx.stroke(); ctx.setLineDash([]);
      ctx.beginPath(); ctx.moveTo(ex, ey);
      ctx.lineTo(ex - Math.cos(ang - 0.45) * 10, ey - Math.sin(ang - 0.45) * 10); ctx.lineTo(ex - Math.cos(ang + 0.45) * 10, ey - Math.sin(ang + 0.45) * 10);
      ctx.closePath(); ctx.fill();
    }
    ctx.restore();
  }

  // where the selected crane's drop-off pad can go (within reach, usable height): green, from a cached image
  drawPadZone(id) {
    const m = padMask(id), { x0, z0 } = S.base, sc = S.view.scale, ctx = this.ctx;
    if (this.zoneKey !== m.key) {
      const w = m.ib - m.ia + 1, h = m.jb - m.ja + 1;
      const cv = this.zoneCanvas || (this.zoneCanvas = document.createElement("canvas"));
      cv.width = Math.max(1, w); cv.height = Math.max(1, h);
      const c2 = cv.getContext("2d"), img = c2.createImageData(cv.width, cv.height), d = img.data;
      for (let j = m.ja; j <= m.jb; j++)
        for (let i = m.ia; i <= m.ib; i++) {
          if (!m.M[j * 600 + i]) continue;
          const o = ((m.jb - j) * w + (i - m.ia)) * 4;
          d[o] = 70; d[o + 1] = 220; d[o + 2] = 110; d[o + 3] = 95;
        }
      c2.putImageData(img, 0, 0);
      this.zoneKey = m.key;
    }
    const [sx, sy] = this.toScreen(x0 + m.ia, z0 + m.jb + 1);
    ctx.save(); ctx.imageSmoothingEnabled = false;
    ctx.drawImage(this.zoneCanvas, sx, sy, (m.ib - m.ia + 1) * sc, (m.jb - m.ja + 1) * sc);
    ctx.restore();
  }

  // ground inside the selected crane's sweep that rises into the hanging cargo
  drawSweepProblems(id) {
    const g = craneGeom(id), { x0, z0 } = S.base, H = S.H, ctx = this.ctx, sc = S.view.scale;
    const key = `${id}|${g.x}|${g.z}|${g.padX}|${g.padZ}|${g.limit}|${S.composeGen || 0}`;
    if (this.sweepKey !== key) {
      const cells = [];
      sweepCells(g, (k, i, j) => { if (H[k] > g.limit) cells.push(i, j); });
      this.sweepCells = cells; this.sweepKey = key;
    }
    const c = this.sweepCells; if (!c.length) return;
    ctx.save(); ctx.beginPath();
    for (let n = 0; n < c.length; n += 2) {
      const [sx, sy] = this.toScreen(x0 + c[n], z0 + c[n + 1] + 1);
      ctx.rect(sx, sy, sc + 0.5, sc + 0.5);
    }
    ctx.fillStyle = "rgba(255,60,60,0.55)"; ctx.fill();
    ctx.restore();
  }

  hitPad(sx, sy) {
    if (!S.base || !S.level || !this.layers.crane.on) return null;   // nothing loaded yet: nothing to hit
    let best = null, bestD = 10;
    for (const bo of S.base.meta.objects) {
      if (bo.kind !== "crane" || isUnplaced(bo.id)) continue;
      const pad = padOf(bo.id), [px, py] = this.toScreen(pad.x, pad.z);
      const d = Math.hypot(px - sx, py - sy) - (bo.id === S.selection ? 2 : 0);
      if (d < bestD) { bestD = d; best = bo.id; }
    }
    return best;
  }

  // ---- hit testing
  hitObject(sx, sy, kinds) {
    if (!S.base || !S.level) return null;                          // nothing loaded yet: nothing to hit
    const sc = S.view.scale;
    let best = null, bestD = Infinity;
    const order = ["safe", "relic", "puzzle", "crane", "building"];
    for (const kind of order) {
      if (kinds && !kinds.includes(kind)) continue;
      if (!this.layers[kind].on) continue;
      for (const bo of S.base.meta.objects) {
        if (bo.kind !== kind || isUnplaced(bo.id)) continue;
        const p = place(bo.id);
        if (kind === "building") {
          const [wx, wz] = this.toWorld(sx, sy), c = Math.cos(p.yaw * Math.PI / 180), s = Math.sin(p.yaw * Math.PI / 180);
          const dx = wx - p.x, dz = wz - p.z, lx = c * dx - s * dz, lz = s * dx + c * dz;
          const pad = 3 / sc;
          if (Math.abs(lx) <= bo.hx + pad && Math.abs(lz) <= bo.hz + pad) {
            const d = 1000 + Math.hypot(lx, lz) * sc;   // points win over buildings
            if (d < bestD) { bestD = d; best = bo.id; }
          }
        } else {
          const [px, py] = this.toScreen(p.x, p.z);
          const r = Math.max(kind === "safe" ? 6 : 9, (bo.radius || 1) * sc + 3);
          const d = Math.hypot(px - sx, py - sy);
          if (d <= r && d < bestD) { bestD = d; best = bo.id; }
        }
      }
      if (best && bestD < 1000) return best;
    }
    if (best || kinds) return best;
    // the base (only with the plain Select tool), after everything else: its circle or its label
    const b = baseAt(), [bx, by] = this.toScreen(b.x, b.z), d = Math.hypot(bx - sx, by - sy);
    return d <= Math.max(12, b.radius * sc) ? BASE_ID : null;
  }
}
