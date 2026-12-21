// SPDX-License-Identifier: GPL-3.0-or-later
// Editor core: composition and analysis scheduling, terrain fetching, selection and tool switching.
import { N, composeHeightmap, makeScratch } from "./compose.js";
import { S, emit, recountPour, baseAt, baseKey, BASE_ID } from "./state.js";
import { api } from "./api.js";
import { computeSlope, computeReach, computePile, computeContours, computeIssues, gaussianBlur } from "./analysis.js";

export const app = {
  view: null,
  tools: {},
  toolOrder: [],
};

const scratch = makeScratch();
let composeQueued = false;

// The terrain shown and analysed is the server's exact composition (editor/compose.py: the ground the build writes,
// with the foundations under placed buildings). While editing, the quick browser composition (compose.js) plus the
// last known difference to the exact one stands in; the exact result replaces it once the edit settles.
const Hquick = new Float64Array(N * N);
let exactF = null, exactLevel = null, exactTimer = null, exactPlaces = null;
// How much the exact ground follows the ground before foundations (server), 0 where a foundation holds it.
let followF = null;
const inflQ = new Float32Array(N * N);              // the same from roads, pads and the base plateau (quick)
const inflB = new Float32Array(N * N);              // pads and the base plateau alone
// S.infl: how much the ground follows the sculpting; S.held: how much a building (pad or foundation) or the base
// holds it, for the map tint
const setInfl = () => {
  S.held ||= new Float32Array(N * N);
  for (let k = 0; k < N * N; k++) { const f = followF ? followF[k] : 1; S.infl[k] = inflQ[k] * f; S.held[k] = 1 - inflB[k] * f; }
};
// Building placements the exact difference was computed for. The difference holds the foundations under placed
// buildings, so where a building has moved since, it no longer applies: drop it there (old and new spot).
const buildingPlaces = () => {
  const m = new Map();
  for (const bo of S.base.meta.objects) if (bo.kind === "building") { const p = S.level.objects[bo.id]; if (p) m.set(bo.id, JSON.stringify([p.x, p.z, p.yaw, p.pad, p.unplaced === true])); }
  return m;
};
// The same for the base: where it has moved since (or been raised or lowered), drop the difference at its old and new
// place (the plateau and its blend).
let exactBase = null;
function dropStaleBase() {
  const now = baseAt(), was = exactBase;
  if (!exactF || !was || (was.x === now.x && was.z === now.z && was.lift === now.lift && was.plateau_outer === now.plateau_outer)) return;
  const { x0, z0 } = S.base, R = Math.max(now.plateau_outer, was.plateau_outer) + 2;
  for (const at of [was, now]) {
    const i0 = Math.max(0, Math.floor(at.x - R - x0)), i1 = Math.min(N - 1, Math.ceil(at.x + R - x0));
    const j0 = Math.max(0, Math.floor(at.z - R - z0)), j1 = Math.min(N - 1, Math.ceil(at.z + R - z0));
    for (let j = j0; j <= j1; j++) { exactF.fill(0, j * N + i0, j * N + i1 + 1); if (followF) followF.fill(1, j * N + i0, j * N + i1 + 1); }
  }
  exactBase = now;
}
function dropStaleFoundations() {
  dropStaleBase();
  if (!exactF || !exactPlaces) return;
  const now = buildingPlaces(), { x0, z0 } = S.base;
  for (const [id, sig] of now) {
    const was = exactPlaces.get(id);
    if (was === sig) continue;
    const bo = S.base.objById.get(id), R = Math.hypot(bo.hx, bo.hz) + 12;
    for (const at of [was && JSON.parse(was), JSON.parse(sig)]) {
      if (!at) continue;
      const i0 = Math.max(0, Math.floor(at[0] - R - x0)), i1 = Math.min(N - 1, Math.ceil(at[0] + R - x0));
      const j0 = Math.max(0, Math.floor(at[1] - R - z0)), j1 = Math.min(N - 1, Math.ceil(at[1] + R - z0));
      for (let j = j0; j <= j1; j++) { exactF.fill(0, j * N + i0, j * N + i1 + 1); if (followF) followF.fill(1, j * N + i0, j * N + i1 + 1); }
    }
  }
  exactPlaces = now;
}
export function recompose() {
  if (!S.terrain) return;
  S.infl ||= new Float32Array(N * N); S.inflQ = inflQ;
  const r = composeHeightmap({ base: S.base, terrain: S.terrain, sculpt: S.sculpt, level: S.level, out: Hquick, scratch, infl: inflQ, inflB });
  S.roads = r.roads; S.pads = r.pads;
  if (exactLevel !== S.level) { exactF = null; followF = null; exactLevel = S.level; }
  dropStaleFoundations();
  setInfl();
  if (exactF) for (let k = 0; k < N * N; k++) S.H[k] = Hquick[k] + exactF[k];
  else S.H.set(Hquick);
  S.composeGen = (S.composeGen || 0) + 1;
  S.exact = false;
  app.view.invalidate("terrain", "held");
  scheduleAnalysis();
  emit("height");
  scheduleExact();
}

function scheduleExact() {
  clearTimeout(exactTimer);
  const gen = S.composeGen;
  exactTimer = setTimeout(async () => {
    if (gen !== S.composeGen || !S.level) return;
    let E;
    const places = buildingPlaces(), base = baseAt();
    try { E = await api.composeExact(S.sculpt, S.level); } catch (err) { console.warn("exact terrain failed", err.message); return; }
    if (gen !== S.composeGen) return;                    // edited meanwhile: a newer request follows
    exactF ||= new Float64Array(N * N);
    for (let k = 0; k < N * N; k++) { exactF[k] = E[k] - Hquick[k]; S.H[k] = E[k]; }
    if (E.length >= 2 * N * N) { followF = E.slice(N * N, 2 * N * N); setInfl(); }
    exactPlaces = places; exactBase = base;
    S.exact = true;
    app.view.invalidate("terrain", "held");
    scheduleAnalysis();
    emit("height");
  }, 300);
}

// coalesce many edits in one frame (strokes, drags)
export function requestCompose() {
  if (composeQueued) return;
  composeQueued = true;
  requestAnimationFrame(() => { composeQueued = false; recompose(); });
}

let analysisTimer = null, pourStale = true, analysisJob = 0, analysedJob = -1;

// Settled: the ground shown is the exact one (the ground the build writes) and the analysis (validation, slope,
// reach) has been computed from it. Between an edit and that moment the editor shows an approximation.
export function isSettled() { return !!S.level && S.exact !== false && analysedJob === analysisJob && !composeQueued; }
export function whenSettled(timeout = 10000) {
  return new Promise((resolve) => {
    const t0 = performance.now();
    const tick = () => (isSettled() ? resolve(true) : performance.now() - t0 > timeout ? resolve(false) : setTimeout(tick, 40));
    tick();
  });
}
// Debounced analysis after edits. The grids are computed in a worker thread so frames keep coming meanwhile; a
// newer edit supersedes a run in progress (its result is dropped). Without workers it runs here in short steps.
export function scheduleAnalysis(opts = {}) {
  if (opts.pour) pourStale = true;
  clearTimeout(analysisTimer);
  analysisJob++;
  analysisTimer = setTimeout(() => (worker() ? postAnalysis() : runAnalysisInSteps()), opts.now ? 0 : 160);
}

let W = null, wFailed = false, sentBase = null, sentBaseKey = "", pourTickAtPost = 0;
function worker() {
  if (W || wFailed) return W;
  try {
    W = new Worker(new URL("./analysis-worker.js", import.meta.url), { type: "module" });
    W.onmessage = (e) => onAnalysis(e.data);
    W.onerror = (e) => { console.warn("analysis worker failed, analysing on the main thread", e.message); wFailed = true; W = null; scheduleAnalysis({ now: true }); };
  } catch (err) { wFailed = true; W = null; }
  return W;
}

function postAnalysis() {
  if (!S.level || !S.terrain) return;
  const bk = baseKey();
  if (sentBase !== S.base || sentBaseKey !== bk) {         // the level's base centre (the flood starts there)
    const a = baseAt();
    W.postMessage({ type: "base", base: Object.assign({}, S.base.meta.base, { x: a.x, z: a.z, plateau_outer: a.plateau_outer }), shipped: S.base.meta.base, x0: S.base.x0, z0: S.base.z0, H0: sentBase === S.base ? null : S.base.H0 });
    sentBase = S.base; sentBaseKey = bk;
  }
  const st = S.level.settings, maxSlope = +st.max_walk_slope || 45, H = Float64Array.from(S.H);
  const msg = { job: analysisJob, H, maxSlope, reach0: !D.reach0 || D.reach0Slope !== maxSlope, vol: +st.pile_volume_per_piece || 0.85, blur: +st.pile_blur || 1.5 };
  const transfer = [H.buffer];
  if (pourStale) { recountPour(); msg.pour = Float32Array.from(S.pour); transfer.push(msg.pour.buffer); pourTickAtPost = S.pourTick || 0; }
  W.postMessage(msg, transfer);
}

function onAnalysis(r) {
  if (r.job !== analysisJob || !S.level) return;          // an edit came after it was posted
  const st = S.level.settings, maxSlope = +st.max_walk_slope || 45;
  D.slope = r.slope; D.reach = r.reach; D.contours = r.contours;
  if (r.pile && (S.pourTick || 0) === pourTickAtPost) { D.pile = r.pile; pourStale = false; app.view.invalidate("scrap"); }
  if (r.reach0) {
    D.reach0 = r.reach0; D.reach0Slope = maxSlope;
    let u = 0; for (let k = 0; k < N * N; k++) if (!D.reach0[k]) u += S.base.scrap0[k];
    D.unreach0 = u;
  }
  D.tmp ||= new Float64Array(N * N); D.surface ||= new Float64Array(N * N);
  finishAnalysis();
}

function finishAnalysis() {
  analysedJob = analysisJob;
  D.issues = computeIssues();
  app.view.issueById = new Map();
  for (const is of D.issues) if (is.id && is.level !== "info" && app.view.issueById.get(is.id) !== "error") app.view.issueById.set(is.id, is.level);
  app.view.invalidate("slope", "reach");
  emit("analysis");
}

async function runAnalysisInSteps() {
  const job = ++analysisJob;
  for (const step of analysisSteps()) {
    if (job !== analysisJob) return;
    step();
    await new Promise((r) => setTimeout(r, 0));
  }
}

const D = S.derived;
// All at once, for callers that need the results straight away (level load, settings changes).
export function runAnalysis() {
  clearTimeout(analysisTimer);
  analysisJob++;
  for (const step of analysisSteps()) step();
}

function analysisSteps() {
  if (!S.level || !S.terrain) return [];
  const st = S.level.settings, maxSlope = +st.max_walk_slope || 45;
  return [
    () => {
      D.slope ||= new Float32Array(N * N); D.reach ||= new Uint8Array(N * N);
      D.pile ||= new Float32Array(N * N); D.tmp ||= new Float64Array(N * N);
      D.surface ||= new Float64Array(N * N);
      computeSlope(S.H, D.slope);
    },
    () => {
      if (!pourStale) return;
      recountPour();
      computePile(S.pour, +st.pile_volume_per_piece || 0.85, +st.pile_blur || 1.5, D.pile, D.tmp);
      pourStale = false;
      app.view.invalidate("scrap");
    },
    // reachability walks the ground smoothed over about a metre (the player's footprint, not single cells)
    () => gaussianBlur(S.H, 1, D.surface, D.tmp),
    () => computeReach(D.surface, maxSlope, D.reach),
    () => {
      if (D.reach0 && D.reach0Slope === maxSlope) return;       // the original map, for comparison
      D.reach0 ||= new Uint8Array(N * N);
      const s0 = new Float64Array(N * N);
      gaussianBlur(S.base.H0, 1, s0, D.tmp);
      computeReach(s0, maxSlope, D.reach0, S.base.meta.base); D.reach0Slope = maxSlope;
      let u = 0; for (let k = 0; k < N * N; k++) if (!D.reach0[k]) u += S.base.scrap0[k];
      D.unreach0 = u;
    },
    () => { D.contours = computeContours(S.H, 2, 5); },
    finishAnalysis,
  ];
}

// ---- terrain stage 1 (from the server, cached by parameters)
const terrainCache = new Map();
let wantedKey = "";
export function terrainKey(t) {
  return t.mode !== "generated" ? "original" : JSON.stringify(["seed", "mean", "broad", "rolling", "detail", "micro", "ridge", "edge_keep", "edge_blend"].map((k) => +t[k]));
}
export async function updateTerrain() {
  const t = S.level.terrain, key = terrainKey(t);
  wantedKey = key;
  if (key === "original") { S.terrain = S.base.H0; S.terrainKey = key; recompose(); return; }
  let G = terrainCache.get(key);
  if (!G) {
    emit("busy", "Generating terrain");
    const f = await api.generate(t);
    G = Float64Array.from(f);
    terrainCache.set(key, G);
    if (terrainCache.size > 24) terrainCache.delete(terrainCache.keys().next().value);
    emit("busy", null);
  }
  if (wantedKey !== key) return;      // a newer request superseded this one
  S.terrain = G; S.terrainKey = key;
  recompose();
}

export function select(id, opts = {}) {
  S.selection = id;
  emit("selection");
  if (id && opts.center) {
    const p = id === BASE_ID ? baseAt() : S.level.objects[id];
    app.view.centerOn(p.x, p.z, opts.zoom || 2.5);
  }
  app.view.request();
}

// End a brush's press that is still going (a brush that acts while the button is held has stop()). True if one was.
export function stopStroke() {
  const t = app.tools && app.tools[S.tool];
  return !!(t && t.stop && t.stop());
}

export function setTool(id) {
  const prev = app.tools[S.tool];
  if (prev && prev.stop) prev.stop();
  if (prev && prev.deactivate) prev.deactivate();
  S.tool = id;
  const t = app.tools[id];
  app.view.overlay = t.draw ? t.draw.bind(t) : null;
  if (t.activate) t.activate();
  emit("tool");
  app.view.request();
}
