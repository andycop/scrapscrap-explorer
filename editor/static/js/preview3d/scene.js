// SPDX-License-Identifier: GPL-3.0-or-later
// The 3D preview's shapes, made from a snapshot of the open level as the page has it. No page, no drawing: arrays of
// numbers in, arrays of numbers out. It is the editor's own picture of the editor's own ground data: flat facets in
// height bands, boxes for what is placed. Sizes of markers, colours and distances are the editor's choices.
//
// A snapshot (preview3d.js makes it):
//   { N, x0, z0, H: Float32Array N*N (the composed ground, cell (j, i) centred at x0 + i + 0.5, z0 + j + 0.5),
//     pile: Float32Array N*N or null (the editor's pile estimate, m), road: Uint8Array N*N or null,
//     base: { x, z, r }, spawn: { x, z, heading },
//     objects: [{ id, kind, name, x, z, yaw, hx, hz, h, pad: { x, z } | null, riders: [lx, lz, ...] | null,
//                 bx, bz, byaw (a building: where the base data has it, which its pieces are counted from) }] }

export const KIND_COLOR = { building: "#cdb89a", puzzle: "#5ac8ff", relic: "#ffd23f", crane: "#ff7a3c", safe: "#e07bff", base: "#f2b632", spawn: "#78ff8c" };
export const hex = (h) => [parseInt(h.slice(1, 3), 16) / 255, parseInt(h.slice(3, 5), 16) / 255, parseInt(h.slice(5, 7), 16) / 255];
const mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
const C = { road: hex("#f2e9dc"), scrap: hex("#d9762b"), ring: hex("#f2b632"), skirt: hex("#2e251d") };
// the ground's colours: the level's own height range in sixteen flat bands of the editor's dust colours
const DUST = [[0, hex("#3a2d24")], [0.3, hex("#5e4732")], [0.55, hex("#7d6145")], [0.8, hex("#b9a37e")], [1, hex("#e6dcc6")]];
const BANDS = 16;
function ramp(R, v) {
  if (v <= R[0][0]) return R[0][1];
  for (let k = 1; k < R.length; k++) if (v <= R[k][0]) return mix(R[k - 1][1], R[k][1], (v - R[k - 1][0]) / (R[k][0] - R[k - 1][0]));
  return R[R.length - 1][1];
}
const PALETTE = Array.from({ length: BANDS + 1 }, (_, k) => ramp(DUST, k / BANDS));
const LIGHT = (() => { const v = [-0.5, 0.75, 0.45], l = Math.hypot(...v); return v.map((a) => a / l); })();   // from the north-west, above
const shade = (nx, ny, nz) => 0.42 + 0.68 * Math.max(0, nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2]);

// marker sizes: the editor has no height for these, so the view shows a block of a fixed size
export const MARK_H = { puzzle: 3.0, relic: 3.0, safe: 1.6, base: 10.0, spawn: 2.0, pad: 0.4, pin: 14 };
// a crane's mast, jib and counter-jib lengths (the game's crane settings, register F-101); the thickness of the
// boxes and the way the jib points (along the crane's heading) are the editor's
export const CRANE = { mast: 18, jib: 40, counter: 6.5 };
export const STEP = 3;             // the far ground: every third cell
export const PATCH_HALF = 48;      // every cell within this many metres of the place looked at
export const RING_BAND = 1.2;      // half width of the base ring's band on the ground (m)

// ---------------------------------------------------------------- the ground as numbers
export function makeWorld(snap) {
  const { N, x0, z0, H } = snap;
  const w = { N, n: N, x0, z0, H, pile: snap.pile || null, showPile: false, road: snap.road || null };
  let lo = Infinity, hi = -Infinity, rlo = Infinity, rhi = -Infinity;
  const m = 37;                    // the colours' range leaves out the map's rim, so a far edge does not flatten them
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
    const h = H[j * N + i];
    if (h < lo) lo = h; if (h > hi) hi = h;
    if (i >= m && j >= m && i < N - m && j < N - m) { if (h < rlo) rlo = h; if (h > rhi) rhi = h; }
  }
  w.hmin = lo; w.hmax = hi; w.range = [rlo, Math.max(rhi, rlo + 1)];
  const at = (A, x, z) => {
    const fx = Math.min(Math.max(x - x0 - 0.5, 0), N - 1.001), fz = Math.min(Math.max(z - z0 - 0.5, 0), N - 1.001);
    const i = Math.floor(fx), j = Math.floor(fz), u = fx - i, v = fz - j, k = j * N + i;
    return A[k] * (1 - u) * (1 - v) + A[k + 1] * u * (1 - v) + A[k + N] * (1 - u) * v + A[k + N + 1] * u * v;
  };
  w.bare = (x, z) => at(H, x, z);                                           // the ground without scrap
  w.surface = (x, z) => at(H, x, z) + (w.showPile && w.pile ? at(w.pile, x, z) : 0);   // what the camera flies over
  w.inTile = (x, z) => x >= x0 + 0.5 && z >= z0 + 0.5 && x <= x0 + N - 0.5 && z <= z0 + N - 0.5;
  w.has = { pile: !!w.pile && w.pile.some((v) => v > 0.25) };
  return w;
}

// The cells a road covers: roads = [{ pts: [[x, z], ...] (points about a metre apart along it), hw: half width }]
export function roadMask(roads, N, x0, z0) {
  const M = new Uint8Array(N * N); let any = false;
  for (const r of roads || []) for (const [px, pz] of r.pts) {
    const i0 = Math.max(0, Math.floor(px - r.hw - x0) - 1), i1 = Math.min(N - 1, Math.floor(px + r.hw - x0) + 1);
    const j0 = Math.max(0, Math.floor(pz - r.hw - z0) - 1), j1 = Math.min(N - 1, Math.floor(pz + r.hw - z0) + 1);
    for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) if (Math.hypot(x0 + i + 0.5 - px, z0 + j + 0.5 - pz) <= r.hw) { M[j * N + i] = 1; any = true; }
  }
  return any ? M : null;
}

// One flat facet (p, q, r as indices into the scratch P) into A at o: position and colour per corner.
// h: its mean bare height, ph: mean pile height, road: on a road.
const P = new Float64Array(12);
function facet(A, o, w, base, ia, ib, ic, h, ph, road) {
  const ax = P[ib] - P[ia], ay = P[ib + 1] - P[ia + 1], az = P[ib + 2] - P[ia + 2], bx = P[ic] - P[ia], by = P[ic + 1] - P[ia + 1], bz = P[ic + 2] - P[ia + 2];
  let nx = ay * bz - az * by, ny = az * bx - ax * bz, nz = ax * by - ay * bx;
  const l = Math.hypot(nx, ny, nz) || 1; if (ny < 0) { nx = -nx; ny = -ny; nz = -nz; }
  const t = (h - w.range[0]) / (w.range[1] - w.range[0]);
  let c = PALETTE[Math.round(Math.min(Math.max(t, 0), 1) * BANDS)];
  if (road) c = mix(c, C.road, 0.45);
  if (w.showPile && ph > 0.25) c = mix(c, C.scrap, Math.min(0.9, 0.5 + ph / 10));
  const cx = (P[ia] + P[ib] + P[ic]) / 3, cz = (P[ia + 2] + P[ib + 2] + P[ic + 2]) / 3;
  if (Math.abs(Math.hypot(cx - base.x, cz - base.z) - base.r) < RING_BAND) c = mix(c, C.ring, 0.7);
  const sh = shade(nx / l, ny / l, nz / l), r = c[0] * sh, g = c[1] * sh, b = c[2] * sh;
  for (const i of [ia, ib, ic]) { A[o++] = P[i]; A[o++] = P[i + 1]; A[o++] = P[i + 2]; A[o++] = r; A[o++] = g; A[o++] = b; }
  return o;
}
function wall(A, o, ax, az, ha, bx, bz, hb, floorA, floorB, sh) {
  const r = C.skirt[0] * sh, g = C.skirt[1] * sh, b = C.skirt[2] * sh;
  for (const [x, y, z] of [[ax, ha, az], [bx, hb, bz], [bx, floorB, bz], [ax, ha, az], [bx, floorB, bz], [ax, floorA, az]]) { A[o++] = x; A[o++] = y; A[o++] = z; A[o++] = r; A[o++] = g; A[o++] = b; }
  return o;
}
// a square of the grid from cell i0, j0 to i1, j1, every `s`-th cell, as flat facets, with walls `drop` m down (or
// to `floor`) at its edges
function grid(w, base, i0, j0, i1, j1, s, floor, drop) {
  const N = w.N, H = w.H, pl = w.pile, sp = w.showPile && pl, road = w.road;
  const nx = (i1 - i0) / s, nz = (j1 - j0) / s, A = new Float32Array((nx * nz * 2 + (nx + nz) * 4) * 18);
  const X = (i) => w.x0 + i + 0.5, Z = (j) => w.z0 + j + 0.5;
  const hp = (i, j) => H[j * N + i] + (sp ? pl[j * N + i] : 0);
  let o = 0;
  for (let j = j0; j < j1; j += s) for (let i = i0; i < i1; i += s) {
    const k00 = j * N + i, k10 = k00 + s, k01 = k00 + s * N, k11 = k01 + s;
    const b00 = H[k00], b10 = H[k10], b01 = H[k01], b11 = H[k11];
    const q00 = pl ? pl[k00] : 0, q10 = pl ? pl[k10] : 0, q01 = pl ? pl[k01] : 0, q11 = pl ? pl[k11] : 0, a = sp ? 1 : 0;
    P[0] = X(i); P[1] = b00 + a * q00; P[2] = Z(j); P[3] = X(i + s); P[4] = b10 + a * q10; P[5] = Z(j);
    P[6] = X(i + s); P[7] = b11 + a * q11; P[8] = Z(j + s); P[9] = X(i); P[10] = b01 + a * q01; P[11] = Z(j + s);
    let rd = false;
    if (road) for (let v = 0; v < s && !rd; v++) for (let u = 0; u < s; u++) if (road[k00 + v * N + u]) { rd = true; break; }
    o = facet(A, o, w, base, 0, 3, 6, (b00 + b10 + b11) / 3, (q00 + q10 + q11) / 3, rd);
    o = facet(A, o, w, base, 0, 6, 9, (b00 + b11 + b01) / 3, (q00 + q11 + q01) / 3, rd);
  }
  const fl = (h) => (floor != null ? floor : h - drop);
  for (let i = i0; i < i1; i += s) {
    o = wall(A, o, X(i), Z(j0), hp(i, j0), X(i + s), Z(j0), hp(i + s, j0), fl(hp(i, j0)), fl(hp(i + s, j0)), 0.7);
    o = wall(A, o, X(i), Z(j1), hp(i, j1), X(i + s), Z(j1), hp(i + s, j1), fl(hp(i, j1)), fl(hp(i + s, j1)), 1.1);
  }
  for (let j = j0; j < j1; j += s) {
    o = wall(A, o, X(i0), Z(j), hp(i0, j), X(i0), Z(j + s), hp(i0, j + s), fl(hp(i0, j)), fl(hp(i0, j + s)), 1.0);
    o = wall(A, o, X(i1), Z(j), hp(i1, j), X(i1), Z(j + s), hp(i1, j + s), fl(hp(i1, j)), fl(hp(i1, j + s)), 0.8);
  }
  return { A, n: o / 6, rect: [X(i0), Z(j0), X(i1), Z(j1)] };
}
const FIRST = Math.floor(STEP / 2);                   // the far ground takes the middle cell of each block of cells
// The whole map, every STEP-th cell, as a slab (its sides go down, so the map reads as a block).
export function buildTerrain(w, base) {
  const last = FIRST + Math.floor((w.N - 1 - FIRST) / STEP) * STEP;
  return grid(w, base, FIRST, FIRST, last, last, STEP, w.hmin - 25, 0);
}
// Every cell in a square round (cx, cz), its edges on the far ground's own lines. The far ground is not drawn there.
export function buildPatch(w, base, cx, cz, half = PATCH_HALF) {
  const last = FIRST + Math.floor((w.N - 1 - FIRST) / STEP) * STEP;
  const snap = (v) => Math.min(last, Math.max(FIRST, FIRST + Math.round((v - FIRST) / STEP) * STEP));
  const ci = cx - w.x0 - 0.5, cj = cz - w.z0 - 0.5;
  const i0 = snap(ci - half), i1 = snap(ci + half), j0 = snap(cj - half), j1 = snap(cj + half);
  if (i1 <= i0 || j1 <= j0) return { A: new Float32Array(0), n: 0, rect: [0, 0, 0, 0] };
  return grid(w, base, i0, j0, i1, j1, 1, null, 2.5);
}

// ---------------------------------------------------------------- boxes
// One vertex: position, colour and alpha, kind (0 a faint fill, 1 an outline, 3 an outline that also shows, fainter,
// through what hides it).
export class Buf {
  constructor(n = 4096) { this.a = new Float32Array(n * 8); this.n = 0; }
  v(p, c, al, k) {
    if ((this.n + 1) * 8 > this.a.length) { const b = new Float32Array(this.a.length * 2); b.set(this.a); this.a = b; }
    const o = this.n * 8, a = this.a; a[o] = p[0]; a[o + 1] = p[1]; a[o + 2] = p[2]; a[o + 3] = c[0]; a[o + 4] = c[1]; a[o + 5] = c[2]; a[o + 6] = al; a[o + 7] = k; this.n++;
  }
  seg(p, q, c, al, k) { this.v(p, c, al, k); this.v(q, c, al, k); }
  tri(p, q, r, c, al) { this.v(p, c, al, 0); this.v(q, c, al, 0); this.v(r, c, al, 0); }
  quad(p, q, r, t, c, al) { this.tri(p, q, r, c, al); this.tri(p, r, t, c, al); }
  data() { return this.a.subarray(0, this.n * 8); }
}
const BOX_EDGES = [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]];
const FILL_A = 0.13, EDGE_A = 0.95;
// A box standing on y0, h tall, half sizes hx (local x) and hz (local z, the heading), turned by yaw as the 2D map
// turns a footprint (render.js rectPath): local z points north at yaw 0 and turns clockwise seen from above.
export function boxV(x, y0, z, hx, hz, h, yaw, lz0 = 0) {
  const c = Math.cos(yaw * Math.PI / 180), sn = Math.sin(yaw * Math.PI / 180);
  const W = (lx, lz, y) => [x + c * lx + sn * (lz + lz0), y, z - sn * lx + c * (lz + lz0)];
  return [W(-hx, -hz, y0), W(hx, -hz, y0), W(hx, hz, y0), W(-hx, hz, y0), W(-hx, -hz, y0 + h), W(hx, -hz, y0 + h), W(hx, hz, y0 + h), W(-hx, hz, y0 + h)];
}
function ghostBox(F, Ln, v, col, fa = FILL_A, ea = EDGE_A, kind = 1) {
  if (F) for (const [a, b, d, e] of [[4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7], [0, 3, 2, 1]]) F.quad(v[a], v[b], v[d], v[e], col, fa);
  for (const [a, b] of BOX_EDGES) Ln.seg(v[a], v[b], col, ea, kind);
}
// The boxes that stand for one thing, as lists of corners: [corners, fill alpha, edge alpha]. A building is one box
// over its footprint, from the lowest ground under its corners to its top; a crane is its mast and jib with its
// drop-off pad; the rest are markers of a fixed height over the kind's own footprint.
export function shapeOf(w, o) {
  const y = w.bare(o.x, o.z), pin = (p) => [boxV(p.x, w.bare(p.x, p.z), p.z, 0.2, 0.2, MARK_H.pin, 0), 0.25, 0.5];
  if (o.kind === "building") {
    let y0 = y;
    for (const p of boxV(o.x, 0, o.z, o.hx, o.hz, 0, o.yaw).slice(0, 4)) y0 = Math.min(y0, w.bare(p[0], p[2]));
    return [[boxV(o.x, y0, o.z, o.hx, o.hz, y + o.h - y0, o.yaw), FILL_A, EDGE_A]];
  }
  if (o.kind === "crane") {
    const half = (CRANE.jib + CRANE.counter) / 2;
    const out = [[boxV(o.x, y, o.z, 1, 1, CRANE.mast, o.yaw), FILL_A, EDGE_A], [boxV(o.x, y + CRANE.mast - 0.6, o.z, 0.6, half, 1.2, o.yaw, CRANE.jib - half), FILL_A, EDGE_A]];
    if (o.pad) out.push([boxV(o.pad.x, w.bare(o.pad.x, o.pad.z), o.pad.z, 2, 2, MARK_H.pad, o.yaw), FILL_A, EDGE_A], pin(o.pad));
    return out;
  }
  if (o.kind === "base") return [[boxV(o.x, y, o.z, 1.5, 1.5, MARK_H.base, 0), FILL_A, EDGE_A]];
  if (o.kind === "spawn") return [[boxV(o.x, y, o.z, 0.4, 0.4, MARK_H.spawn, o.yaw), FILL_A, EDGE_A], [boxV(o.x, y + 0.8, o.z, 0.15, 1.2, 0.3, o.yaw, 1.2), FILL_A, EDGE_A]];
  return [[boxV(o.x, y, o.z, o.hx, o.hz, o.h, o.yaw), FILL_A, EDGE_A], pin(o)];
}
// everything the view shows besides the ground: the placed objects, the base and the start
export function things(snap) {
  const b = snap.base, sp = snap.spawn;
  return [...snap.objects, { id: "base", kind: "base", name: "Base", x: b.x, z: b.z, yaw: 0, hx: 1.5, hz: 1.5, h: MARK_H.base },
    { id: "spawn", kind: "spawn", name: "Player start", x: sp.x, z: sp.z, yaw: sp.heading || 0, hx: 0.4, hz: 0.4, h: MARK_H.spawn }];
}
// fill: the faint faces; lines: the outlines of everything but the buildings; hull: the buildings' outlines, one box
// each; buildings: [{ id, x, y, z (the middle of its box), h0, hn (its part of hull) }]; labels: where each name goes
export function buildGhost(w, snap) {
  const F = new Buf(), Ln = new Buf(1 << 13), Hl = new Buf(1 << 12), labels = [], buildings = [];
  for (const o of things(snap)) {
    const col = hex(KIND_COLOR[o.kind]), isB = o.kind === "building", h0 = Hl.n;
    for (const [v, fa, ea] of shapeOf(w, o)) ghostBox(F, isB ? Hl : Ln, v, col, fa, ea);
    if (isB) buildings.push({ id: o.id, x: o.x, y: w.bare(o.x, o.z) + o.h / 2, z: o.z, h0, hn: Hl.n - h0, p0: 0, pn: 0 });
    if (o.kind === "spawn") continue;
    const top = isB ? o.h + 2 : o.kind === "crane" ? CRANE.mast + 3 : o.kind === "base" ? MARK_H.base + 2 : MARK_H.pin + 1;
    labels.push({ x: o.x, y: w.bare(o.x, o.z) + top, z: o.z, text: o.name, color: KIND_COLOR[o.kind],
      far: isB ? 110 : o.kind === "crane" ? 500 : o.kind === "base" ? 900 : o.kind === "safe" ? 120 : 300 });
  }
  return { fill: F, lines: Ln, hull: Hl, buildings, labels };
}

// ---------------------------------------------------------------- a building's own pieces, for the close view
// A building nearer the camera than this (m, to the middle of its box) is drawn piece by piece, a farther one as
// its one box: the editor's choice, for speed.
export const NEAR_PIECES = 170;
// What /api/base/pieces.bin answers (server.py base_pieces), read into arrays: { n, buildings: { id: [first, count] },
// ctr: Float32Array n*3 (east, up, north of the building's place in the base data), ax: Int16Array n*9 (mm) }
export function parsePieces(buf) {
  const dv = new DataView(buf), L = dv.getUint32(0, true);
  let txt = ""; const bytes = new Uint8Array(buf, 4, L); for (let i = 0; i < L; i++) txt += String.fromCharCode(bytes[i]);
  const head = JSON.parse(txt), n = head.n | 0, o = 4 + L;
  if (buf.byteLength < o + n * 30) throw new Error("the building pieces came short");
  return { n, buildings: head.buildings || {}, ctr: new Float32Array(buf.slice(o, o + n * 12)), ax: new Int16Array(buf.slice(o + n * 12, o + n * 30)) };
}
// The eight corners of piece i of a building standing at (x, y0, z), turned by `turn` degrees from where the base
// data has it (as the 2D map turns a footprint: clockwise seen from above).
export function pieceCorners(P, i, x, y0, z, turn) {
  const c = Math.cos(turn * Math.PI / 180), s = Math.sin(turn * Math.PI / 180), q = i * 9, a = P.ax, out = [];
  const e = P.ctr[i * 3], u = P.ctr[i * 3 + 1], n = P.ctr[i * 3 + 2];
  const cx = x + c * e + s * n, cy = y0 + u, cz = z - s * e + c * n;
  for (let k = 0; k < 8; k++) {
    const s0 = k & 4 ? 1 : -1, s1 = k & 2 ? 1 : -1, s2 = k & 1 ? 1 : -1;
    const de = (s0 * a[q] + s1 * a[q + 1] + s2 * a[q + 2]) / 1000, du = (s0 * a[q + 3] + s1 * a[q + 4] + s2 * a[q + 5]) / 1000, dn = (s0 * a[q + 6] + s1 * a[q + 7] + s2 * a[q + 8]) / 1000;
    out.push([cx + c * de + s * dn, cy + du, cz - s * de + c * dn]);
  }
  return out;
}
// The outlines of every placed building's structure pieces. A building keeps its pieces as the base data has them,
// moved and turned with it, and as high over today's ground at its place as they were over the shipped ground
// there: the editor's choice for this picture, not the build's own placing. Fills in p0, pn of each entry of
// `buildings` (buildGhost) that has pieces; one without stays a box at any distance.
export function buildPieces(w, snap, P, buildings) {
  const Ln = new Buf(P ? Math.max(4096, P.n * 24) : 16), by = new Map(buildings.map((b) => [b.id, b]));
  let pieces = 0;
  if (P) for (const o of snap.objects) {
    const r = o.kind === "building" && P.buildings[o.id], b = by.get(o.id);
    if (!r || !b || o.bx == null) continue;
    const col = hex(KIND_COLOR.building), y0 = w.bare(o.x, o.z), turn = o.yaw - o.byaw;
    b.p0 = Ln.n;
    for (let i = r[0]; i < r[0] + r[1]; i++) {
      const v = pieceCorners(P, i, o.x, y0, o.z, turn);
      for (let k = 0; k < 8; k++) for (const bit of [1, 2, 4]) if (!(k & bit)) Ln.seg(v[k], v[k | bit], col, EDGE_A, 1);
    }
    b.pn = Ln.n - b.p0; pieces += r[1];
  }
  return { lines: Ln, pieces };
}

// ---------------------------------------------------------------- the small map
// The whole level from straight above, north up, east right, as a picture of size x size pixels (RGBA bytes, row 0
// the north edge): the ground's own colours and shading, roads, and the scrap piles while they are shown.
export function miniImage(w, size = 200) {
  const N = w.N, H = w.H, out = new Uint8ClampedArray(size * size * 4), sp = w.showPile && w.pile, st = N / size;
  for (let r = 0; r < size; r++) for (let q = 0; q < size; q++) {
    const i = Math.min(N - 2, Math.max(1, Math.floor((q + 0.5) * st))), j = Math.min(N - 2, Math.max(1, Math.floor((size - r - 0.5) * st))), k = j * N + i;
    const h = H[k], t = (h - w.range[0]) / (w.range[1] - w.range[0]);
    let c = PALETTE[Math.round(Math.min(Math.max(t, 0), 1) * BANDS)];
    if (w.road && w.road[k]) c = mix(c, C.road, 0.45);
    if (sp && sp[k] > 0.25) c = mix(c, C.scrap, 0.6);
    const hx = H[k + 1] - H[k - 1], hz = H[k + N] - H[k - N], l = Math.hypot(hx, 2, hz), sh = shade(-hx / l, 2 / l, -hz / l), o = (r * size + q) * 4;
    out[o] = c[0] * sh * 255; out[o + 1] = c[1] * sh * 255; out[o + 2] = c[2] * sh * 255; out[o + 3] = 255;
  }
  return out;
}
// where a place of the level is on that picture, in pixels from its top left
export const miniAt = (w, size, x, z) => [(x - w.x0) / w.N * size, size - (z - w.z0) / w.N * size];

// The loose scrap riding on the placed buildings: the editor knows which 1 m cells of a building carry scrap, not
// how high each piece sits, so each cell is a low outline on the top of the building's box.
export function buildRiders(w, snap) {
  const Ln = new Buf(1 << 14);
  let cells = 0;
  for (const o of snap.objects) {
    if (o.kind !== "building" || !o.riders) continue;
    const c = Math.cos(o.yaw * Math.PI / 180), s = Math.sin(o.yaw * Math.PI / 180), y = w.bare(o.x, o.z) + o.h, r = o.riders;
    for (let q = 0; q < r.length; q += 2) {
      ghostBox(null, Ln, boxV(o.x + c * r[q] + s * r[q + 1], y, o.z - s * r[q] + c * r[q + 1], 0.5, 0.5, 0.5, o.yaw), C.scrap, 0, 0.45);
      cells++;
    }
  }
  return { lines: Ln, cells };
}
// the white outline of the selected thing, which also shows through what hides it
export function buildSel(w, snap, id) {
  const Ln = new Buf(256), o = id && things(snap).find((t) => t.id === id);
  if (o) for (const [v] of shapeOf(w, o)) ghostBox(null, Ln, v, [1, 1, 1], 0, 0.9, 3);
  return { lines: Ln, thing: o || null };
}

// The north arrow at the base: flat, laid 0.5 m over the ground, all of it inside the base's ring: from 3 m to
// 17.5 m north of the base's centre (north is +z, up on the 2D map). Short bars for east, south and west. Its outline
// shows through the ground and the boxes. verts: every corner drawn, for the checks.
export const NORTH = { r0: 3, neck: 11.5, tip: 17.5, shaft: 1, head: 3.2, tick: [15, 18], up: 0.5, color: hex("#f2b632") };
export function buildNorth(w, base) {
  const F = new Buf(2048), Ln = new Buf(1024), col = NORTH.color;
  const at = (dx, dz, t, u) => { const x = base.x + dx * t + dz * u, z = base.z + dz * t - dx * u; return [x, w.surface(x, z) + NORTH.up, z]; };
  const flat = (dx, dz, prof, fa, la) => {            // prof: [distance from the base, half width] along the way (dx, dz)
    const rows = prof.map(([d, hw]) => [-1, -0.5, 0, 0.5, 1].map((k) => at(dx, dz, d, k * hw)));
    for (let i = 0; i + 1 < rows.length; i++) {
      for (let k = 0; k < 4; k++) F.quad(rows[i][k], rows[i][k + 1], rows[i + 1][k + 1], rows[i + 1][k], col, fa);
      Ln.seg(rows[i][0], rows[i + 1][0], col, la, 3); Ln.seg(rows[i][4], rows[i + 1][4], col, la, 3);
    }
    for (let k = 0; k < 4; k++) Ln.seg(rows[0][k], rows[0][k + 1], col, la, 3);
  };
  const arrow = [];
  for (let d = NORTH.r0; d < NORTH.neck; d += 0.6) arrow.push([d, NORTH.shaft]);
  arrow.push([NORTH.neck, NORTH.shaft]);
  for (let d = NORTH.neck; d < NORTH.tip; d += 0.5) arrow.push([d, NORTH.head * (NORTH.tip - d) / (NORTH.tip - NORTH.neck)]);
  arrow.push([NORTH.tip, 0]);
  flat(0, 1, arrow, 0.9, 1);
  const tick = []; for (let d = NORTH.tick[0]; d <= NORTH.tick[1] + 0.01; d += 0.6) tick.push([d, 0.5]);
  for (const [dx, dz] of [[1, 0], [0, -1], [-1, 0]]) flat(dx, dz, tick, 0.4, 0.55);
  const verts = [];
  for (const B of [F, Ln]) for (let i = 0; i < B.n; i++) verts.push([B.a[i * 8], B.a[i * 8 + 1], B.a[i * 8 + 2]]);
  const lab = (dx, dz, d, u, text, big) => { const p = at(dx, dz, d, u); return { x: p[0], y: p[1] + (big ? 3 : 1.5), z: p[2], text, big }; };
  // the N beside the arrow's head, east of it; E, S and W inside their bars
  const marks = [lab(0, 1, 15.5, 5, "N", true), lab(1, 0, 12.5, 0, "E", false), lab(0, -1, 12.5, 0, "S", false), lab(-1, 0, 12.5, 0, "W", false)];
  return { fill: F, lines: Ln, marks, verts, tip: at(0, 1, NORTH.tip, 0) };
}
