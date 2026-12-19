// SPDX-License-Identifier: GPL-3.0-or-later
// The 3D preview's picture: hand-written WebGL 1, no library. It draws a snapshot of the level (scene.js) from a
// camera (nav.js) into a canvas it makes inside the element it is given, and turns the pointer and the wheel into
// camera moves. Looking only: nothing here reads a click as a choice, and nothing writes to the level.
import { Nav, MOVE, FOV, SPEED, entryDistance, objectDistance } from "./nav.js";
import { makeWorld, buildTerrain, buildPatch, buildGhost, buildPieces, buildRiders, buildSel, buildNorth, things, PATCH_HALF, MARK_H, CRANE, NEAR_PIECES } from "./scene.js";

const VS = `attribute vec3 aP; attribute vec3 aC; uniform mat4 uM; uniform vec3 uCam; varying vec3 vC; varying float vD; varying vec2 vW;
void main() { vC = aC; vD = distance(aP, uCam); vW = aP.xz; gl_Position = uM * vec4(aP, 1.0); }`;
const FS = `#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec3 vC; varying float vD; varying vec2 vW; uniform vec3 uFog; uniform float uFogD; uniform vec4 uCut;
void main() {
  if (uCut.z > uCut.x && vW.x > uCut.x && vW.x < uCut.z && vW.y > uCut.y && vW.y < uCut.w) discard;
  float f = uFogD > 0.0 ? 1.0 - exp(-(vD * vD) / (uFogD * uFogD)) : 0.0;
  gl_FragColor = vec4(mix(vC, uFog, f * 0.92), 1.0);
}`;
// Boxes and outlines. Pass 0 draws what is in view; pass 1 draws, of what something hides, only the outlines of
// kind 3 (the north arrow, the selected thing), fainter.
const G_VS = `attribute vec3 aP; attribute vec4 aC; attribute float aK; uniform mat4 uM; uniform vec3 uCam;
varying vec4 vC; varying float vK; varying float vD;
void main() { vC = aC; vK = aK; vD = distance(aP, uCam); gl_Position = uM * vec4(aP, 1.0); }`;
const G_FS = `precision mediump float;
varying vec4 vC; varying float vK; varying float vD; uniform float uPass;
void main() {
  if (vK < 0.5) { if (uPass > 0.5) discard; gl_FragColor = vC; return; }
  vec4 c = vC;
  if (uPass > 0.5) { if (vK < 2.5) discard; c.a *= 0.45; }
  c.a *= mix(1.0, 0.45, smoothstep(160.0, 600.0, vD));
  gl_FragColor = c;
}`;
const SKY_VS = `attribute vec2 aP; varying vec2 vP; void main() { vP = aP; gl_Position = vec4(aP, 0.9999, 1.0); }`;
const SKY_FS = `precision mediump float; varying vec2 vP; uniform float uPitch; uniform float uHalf;
void main() {
  float e = uPitch + vP.y * uHalf;                         // rough elevation of this pixel's line of sight, radians
  vec3 hor = vec3(0.765, 0.816, 0.800), mid = vec3(0.498, 0.639, 0.769), top = vec3(0.235, 0.416, 0.620);
  vec3 d1 = vec3(0.490, 0.380, 0.271), d2 = vec3(0.275, 0.208, 0.165);
  vec3 c = e >= 0.0 ? mix(mix(hor, mid, clamp(e / 0.35, 0.0, 1.0)), top, clamp((e - 0.35) / 0.8, 0.0, 1.0))
                    : mix(mix(hor, d1, clamp(-e / 0.12, 0.0, 1.0)), d2, clamp((-e - 0.12) / 0.7, 0.0, 1.0));
  gl_FragColor = vec4(floor(c * 24.0 + 0.5) / 24.0, 1.0);  // a few flat bands, like the ground
}`;

export const PIXEL = 2;            // one picture pixel covers this many screen pixels (the flat, blocky look; and speed)
const COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];

// One canvas and one WebGL context for the life of the page, made the first time the view opens and used again each
// time: making and dropping a context per visit is slow in a software renderer (dropping one took seconds in a
// headless browser) and browsers allow only a few. Leaving the view frees what is big, the buffers; the context stays.
let kept = null;
function context() {
  if (kept && !kept.gl.isContextLost()) return kept;
  kept = null;
  const cv = Object.assign(document.createElement("canvas"), { className: "p3d-gl" });
  let gl = null;
  try { gl = cv.getContext("webgl", { antialias: false, alpha: false }); } catch (_) { /* counts as none */ }
  if (gl) kept = { cv, gl };
  return kept;
}
// Why this window cannot show the view, or null when it can.
export const webglMissing = () => (context() ? null : "this window cannot draw WebGL");

export class Viewer {
  // box: the element the picture fills. hooks: { status(info), lost(why) }
  constructor(box, hooks = {}) {
    this.box = box; this.hooks = hooks; this.timing = {};
    const c = context();
    if (!c) throw new Error("this window cannot draw WebGL");
    this.cv = c.cv; this.gl = c.gl;
    this.over = Object.assign(document.createElement("canvas"), { className: "p3d-over" });
    box.prepend(this.cv, this.over);
    this.bufs = [];
    this.prog = this.program(VS, FS, ["aP", "aC"], ["uM", "uCam", "uFog", "uFogD", "uCut"]);
    this.gp = this.program(G_VS, G_FS, ["aP", "aC", "aK"], ["uM", "uCam", "uPass"]);
    this.sky = this.program(SKY_VS, SKY_FS, ["aP"], ["uPitch", "uHalf"]);
    this.sky.buf = this.buffer(new Float32Array([-1, -1, 3, -1, -1, 3]));
    this.m = { terrain: null, patch: null, fill: null, lines: null, hull: null, pieces: null, riders: null, sel: null, northF: null, northL: null };
    this.buildings = []; this.pieceData = null; this.pieceCount = 0; this.near = 0; this.groundRev = 0;
    this.patch = { on: false, cx: 1e9, cz: 1e9, rect: null };
    this.show = { riders: false };
    this.dirty = true; this.frameMs = 0; this.frames = 0; this.last = 0; this.alive = true; this.note = "";
    this.listen();
    this.ro = new ResizeObserver(() => this.resize()); this.ro.observe(box);
    this.resize();
  }

  program(vs, fs, attribs, uniforms) {
    const gl = this.gl, p = gl.createProgram(), sh = [];
    attribs.forEach((n, i) => gl.bindAttribLocation(p, i, n));
    for (const [t, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
      const s = gl.createShader(t); gl.shaderSource(s, src); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) || "a shader did not compile");
      gl.attachShader(p, s); sh.push(s);
    }
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) || "a shader program did not link");
    const out = { p, sh };
    for (const u of uniforms) out[u] = gl.getUniformLocation(p, u);
    (this.progs ||= []).push(out);
    return out;
  }
  buffer(data, into = null) {
    const gl = this.gl, b = into || { buf: gl.createBuffer(), n: 0 };
    if (!into) this.bufs.push(b);
    gl.bindBuffer(gl.ARRAY_BUFFER, b.buf); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    return b;
  }
  put(name, data, n) { this.m[name] = this.buffer(data, this.m[name]); this.m[name].n = n; }

  // ---- the level
  // Take a snapshot of the level (scene.js). keep: leave the camera where it is (the level changed under an open view).
  load(snap, keep = false) {
    const t0 = performance.now(), was = this.world;
    this.snap = snap;
    this.world = makeWorld(snap);
    this.world.showPile = !!(was && was.showPile && this.world.has.pile);
    if (!this.nav) this.nav = new Nav(this.world); else this.nav.world = this.world;
    const t1 = performance.now();
    this.ground();
    const t2 = performance.now();
    const g = buildGhost(this.world, snap);
    this.put("fill", g.fill.data(), g.fill.n); this.put("lines", g.lines.data(), g.lines.n); this.put("hull", g.hull.data(), g.hull.n);
    this.labels = g.labels; this.buildings = g.buildings; this.pieces();
    this.ridersBuilt = false; if (this.show.riders) this.riders();
    this.select(this.selected || null);
    if (keep) { this.nav.keepAbove(); this.nav.groundRef(); }
    this.timing = { world: t1 - t0, ground: t2 - t1, boxes: performance.now() - t2, triangles: this.m.terrain.n / 3 };
    this.dirty = true;
  }
  ground() {
    const w = this.world, t = buildTerrain(w, this.snap.base);
    this.put("terrain", t.A.subarray(0, t.n * 6), t.n);
    const n = this.north = buildNorth(w, this.snap.base);
    this.put("northF", n.fill.data(), n.fill.n); this.put("northL", n.lines.data(), n.lines.n);
    this.patch.on = false; this.dirty = true; this.groundRev++;
  }
  // The buildings' own pieces (scene.js parsePieces), when the page has them: a building near the camera is then
  // drawn piece by piece. Without them every building stays its one box.
  setPieces(data) { this.pieceData = data || null; if (this.snap) { this.pieces(); this.dirty = true; } }
  pieces() {
    for (const b of this.buildings) { b.p0 = 0; b.pn = 0; }
    const t0 = performance.now(), p = buildPieces(this.world, this.snap, this.pieceData, this.buildings);
    this.put("pieces", p.lines.data(), p.lines.n); this.pieceCount = p.pieces; this.piecesMs = performance.now() - t0;
  }
  riders() {
    const r = buildRiders(this.world, this.snap);
    this.put("riders", r.lines.data(), r.lines.n); this.ridersBuilt = true; this.riderCells = r.cells;
  }
  select(id) {
    const s = buildSel(this.world, this.snap, id);
    this.selected = s.thing ? id : null;
    this.put("sel", s.lines.data(), s.lines.n); this.dirty = true;
    return s.thing;
  }

  // ---- where the camera goes
  // Close in on a place of the map (span: how many metres across the 2D map showed), the place at the picture's middle.
  frameAt(x, z, span) {
    const w = this.world, cx = Math.min(Math.max(x, w.x0 + 1), w.x0 + w.N - 1), cz = Math.min(Math.max(z, w.z0 + 1), w.z0 + w.N - 1);
    this.nav.frame(cx, cz, entryDistance(span), 0);
    this.home = this.nav.view(); this.homeFocus = this.nav.focus; this.dirty = true;
  }
  // The same on a thing (an object, the base): far enough back to see the whole of it, its own place at the middle.
  frameThing(id) {
    const o = things(this.snap).find((t) => t.id === id);
    if (!o) return false;
    const h = o.kind === "crane" ? CRANE.mast : o.kind === "building" || o.kind === "base" ? o.h : MARK_H.pin;
    this.nav.frame(o.x, o.z, objectDistance(o.kind === "crane" ? 8 : Math.hypot(o.hx, o.hz), h), 0);
    this.home = this.nav.view(); this.homeFocus = this.nav.focus; this.dirty = true;
    return true;
  }
  reset() { if (this.home) { this.nav.setView(this.home); this.nav.focus = this.homeFocus; this.dirty = true; } }

  // ---- what the keys do. Returns whether the key was the view's.
  keydown(e) {
    const nav = this.nav;
    nav.fast = e.shiftKey;
    if (MOVE[e.code]) { if (!e.repeat) nav.keys.add(e.code); return true; }   // a key still held from before the view opened does not move it
    if (e.key === "Shift") { this.dirty = true; return true; }
    if (e.repeat && ["KeyM", "Digit1", "KeyX", "KeyR"].includes(e.code)) return true;
    if (e.code === "KeyM") { this.toggleMode(); return true; }
    if (e.code === "Minus" || e.code === "NumpadSubtract") { nav.setSpeed(1 / SPEED.key); this.dirty = true; return true; }
    if (e.code === "Equal" || e.code === "NumpadAdd") { nav.setSpeed(SPEED.key); this.dirty = true; return true; }
    if (e.code === "Digit1" || e.code === "Numpad1") { this.togglePile(); return true; }
    if (e.code === "KeyX") { this.toggleRiders(); return true; }
    if (e.code === "KeyR") { this.reset(); return true; }
    return false;
  }
  keyup(e) { this.nav.keys.delete(e.code); if (this.nav.fast !== e.shiftKey) { this.nav.fast = e.shiftKey; this.dirty = true; } }
  releaseKeys() { this.nav.keys.clear(); this.nav.fast = false; }
  toggleMode() { this.nav.mode = this.nav.mode === "map" ? "heading" : "map"; this.dirty = true; }
  togglePile() {
    const w = this.world;
    if (!w.has.pile) { this.say(w.pile ? "No scrap piles in this level" : "The scrap piles are still being worked out"); return; }
    w.showPile = !w.showPile; this.ground(); this.nav.keepAbove(); this.nav.groundRef();
    this.say(w.showPile ? "Scrap piles shown (the editor's estimate)" : "Scrap piles hidden");
  }
  toggleRiders() {
    if (!this.snap.objects.some((o) => o.riders && o.riders.length)) { this.say("No scrap riding on buildings in this level"); return; }
    this.show.riders = !this.show.riders;
    if (this.show.riders && !this.ridersBuilt) this.riders();
    this.say(this.show.riders ? "Scrap riding on buildings shown" : "Scrap riding on buildings hidden"); this.dirty = true;
  }
  say(text) { this.note = text; clearTimeout(this.noteT); this.noteT = setTimeout(() => { this.note = ""; this.status(); }, 4000); this.status(); }

  // ---- the pointer: a drag turns the view (right button or Alt: round the place looked at); the wheel raises and lowers
  listen() {
    const cv = this.cv; let drag = null;
    this.on = [];
    const on = (t, type, fn, opt) => { t.addEventListener(type, fn, opt); this.on.push([t, type, fn, opt]); };
    on(cv, "contextmenu", (e) => e.preventDefault());
    on(cv, "pointerdown", (e) => {
      cv.setPointerCapture(e.pointerId); cv.classList.add("drag");
      if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();
      const orbit = e.button === 2 || e.altKey, hit = orbit ? this.nav.centreHit() : null;
      drag = { x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY, far: false, pivot: hit ? { p: hit, dist: hit[3] } : null };
    });
    on(cv, "pointermove", (e) => {
      if (!drag) return;
      if (!drag.far && Math.hypot(e.clientX - drag.x0, e.clientY - drag.y0) < 4) return;
      drag.far = true;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y; drag.x = e.clientX; drag.y = e.clientY;
      this.nav.turn(dx, dy, drag.pivot); this.dirty = true;
    });
    const end = () => { drag = null; cv.classList.remove("drag"); };
    on(cv, "pointerup", end); on(cv, "pointercancel", end);
    on(cv, "wheel", (e) => { e.preventDefault(); const dy = Nav.wheelPixels(e); if (dy) { this.nav.wheel(dy); this.dirty = true; } }, { passive: false });
    on(cv, "webglcontextlost", (e) => { e.preventDefault(); if (this.alive && this.hooks.lost) this.hooks.lost("the window lost its WebGL picture"); });
    on(window, "blur", () => this.nav && this.releaseKeys());
  }

  start() {
    const loop = (t) => {
      if (!this.alive) return;
      const dt = Math.min(0.1, (t - this.last) / 1000 || 0); this.last = t;
      if (this.nav.step(dt)) this.dirty = true;
      if (this.dirty) { this.dirty = false; this.draw(); }
      this.raf = requestAnimationFrame(loop);
    };
    this.raf = requestAnimationFrame(loop);
  }

  resize() {
    if (!this.alive) return;
    const cw = this.box.clientWidth, ch = this.box.clientHeight, cv = this.cv, ov = this.over, d = window.devicePixelRatio || 1;
    const w = Math.max(2, Math.round(cw / PIXEL)), h = Math.max(2, Math.round(ch / PIXEL));
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    if (ov.width !== Math.round(cw * d) || ov.height !== Math.round(ch * d)) { ov.width = Math.round(cw * d); ov.height = Math.round(ch * d); }
    this.w = cw; this.h = ch; this.dirty = true;
  }
  // a point of the world in the picture, in CSS pixels from the picture's top left: [x, y, in front of the camera]
  project(x, y, z, M = this.nav.matrix(this.cv.width / this.cv.height)) {
    const cx = M[0] * x + M[4] * y + M[8] * z + M[12], cy = M[1] * x + M[5] * y + M[9] * z + M[13], cw = M[3] * x + M[7] * y + M[11] * z + M[15];
    return [(cx / cw * 0.5 + 0.5) * this.w, (0.5 - cy / cw * 0.5) * this.h, cw > 0];
  }

  draw() {
    const gl = this.gl, nav = this.nav, cam = nav.cam, w = this.world, m = this.m, t0 = performance.now();
    if (!this.snap || gl.isContextLost()) return;
    // every cell near the place looked at
    const hit = nav.centreHit(140), want = hit ? [hit[0], hit[2]] : [cam.x, cam.z];
    if (!this.patch.on || Math.hypot(want[0] - this.patch.cx, want[1] - this.patch.cz) > 14) {
      const p = buildPatch(w, this.snap.base, want[0], want[1], PATCH_HALF);
      this.put("patch", p.A.subarray(0, p.n * 6), p.n);
      this.patch = { on: true, cx: want[0], cz: want[1], rect: p.n ? p.rect : null };
    }
    gl.viewport(0, 0, gl.canvas.width, gl.canvas.height);
    gl.clearColor(0.082, 0.078, 0.075, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.useProgram(this.sky.p); gl.disable(gl.DEPTH_TEST);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.sky.buf.buf); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0); gl.disableVertexAttribArray(1);
    gl.uniform1f(this.sky.uPitch, cam.pitch * Math.PI / 180); gl.uniform1f(this.sky.uHalf, FOV / 2);
    gl.drawArrays(gl.TRIANGLES, 0, 3);

    gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LESS); gl.useProgram(this.prog.p);
    const M = nav.matrix(gl.canvas.width / gl.canvas.height), P = this.prog;
    gl.uniformMatrix4fv(P.uM, false, M); gl.uniform3f(P.uCam, cam.x, cam.y, cam.z); gl.uniform3f(P.uFog, 0.765, 0.816, 0.800);
    const alt = cam.y - (w.inTile(cam.x, cam.z) ? w.surface(cam.x, cam.z) : w.hmin);
    gl.uniform1f(P.uFogD, Math.max(650, alt * 3.2));
    let tris = 0;
    for (const [b, cut] of [[m.terrain, this.patch.rect], [m.patch, null]]) {
      if (!b || !b.n) continue;
      gl.uniform4fv(P.uCut, cut || [0, 0, 0, 0]);
      gl.bindBuffer(gl.ARRAY_BUFFER, b.buf);
      gl.enableVertexAttribArray(0); gl.enableVertexAttribArray(1);
      gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 24, 0); gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 24, 12);
      gl.drawArrays(gl.TRIANGLES, 0, b.n); tris += b.n / 3;
    }
    let segs = 0;
    const G = this.gp;
    gl.useProgram(G.p); gl.uniformMatrix4fv(G.uM, false, M); gl.uniform3f(G.uCam, cam.x, cam.y, cam.z);
    gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false); gl.enableVertexAttribArray(2);
    // a building near the camera piece by piece, a far one (or one without pieces) as its box: runs of each buffer
    const near = [], far = [], run = (L, a, n) => { const t = L[L.length - 1]; if (t && t[0] + t[1] === a) t[1] += n; else L.push([a, n]); };
    let nearN = 0;
    for (const b of this.buildings) {
      if (b.pn && Math.hypot(b.x - cam.x, b.y - cam.y, b.z - cam.z) < NEAR_PIECES) { run(near, b.p0, b.pn); nearN++; } else run(far, b.h0, b.hn);
    }
    this.near = nearN;
    const list = [[m.northF, gl.TRIANGLES], [m.northL, gl.LINES], [m.fill, gl.TRIANGLES], [m.lines, gl.LINES], [m.hull, gl.LINES, far], [m.pieces, gl.LINES, near],
      [this.show.riders ? m.riders : null, gl.LINES], [m.sel, gl.LINES]];
    for (const pass of [0, 1]) {
      gl.depthFunc(pass ? gl.GREATER : gl.LEQUAL); gl.uniform1f(G.uPass, pass);
      for (const [b, mode, runs] of list) {
        if (!b || !b.n || (pass && mode === gl.TRIANGLES) || (pass && runs)) continue;     // kind 1 outlines draw nothing in pass 1
        gl.bindBuffer(gl.ARRAY_BUFFER, b.buf);
        gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 32, 0); gl.vertexAttribPointer(1, 4, gl.FLOAT, false, 32, 12); gl.vertexAttribPointer(2, 1, gl.FLOAT, false, 32, 28);
        for (const [a, n] of runs || [[0, b.n]]) {
          gl.drawArrays(mode, a, n);
          if (!pass) { if (mode === gl.TRIANGLES) tris += n / 3; else segs += n / 2; }
        }
      }
    }
    gl.depthFunc(gl.LESS); gl.depthMask(true); gl.disable(gl.BLEND); gl.disableVertexAttribArray(2);
    this.names(M);
    this.tris = tris; this.segs = segs; this.frames++;
    const ms = performance.now() - t0; this.frameMs = this.frameMs ? this.frameMs * 0.9 + ms * 0.1 : ms;
    this.status();
  }
  // names of what is placed, and the letters of the north arrow: upright on the screen, drawn over the picture
  names(M) {
    const ov = this.over, g = ov.getContext("2d"), d = window.devicePixelRatio || 1, cam = this.nav.cam, w = this.world;
    const font = getComputedStyle(this.box).fontFamily;
    g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, this.w, this.h);
    g.font = "11px " + font; g.textBaseline = "middle"; g.textAlign = "left"; g.lineWidth = 3; g.strokeStyle = "rgba(0,0,0,.85)";
    for (const o of this.labels || []) {
      if (Math.hypot(o.x - cam.x, o.z - cam.z, o.y - cam.y) > o.far) continue;
      let hidden = false;                              // not through a hill (boxes do not hide names)
      for (let k = 1; k < 16 && !hidden; k++) {
        const u = k / 16, x = cam.x + (o.x - cam.x) * u, z = cam.z + (o.z - cam.z) * u, y = cam.y + (o.y - cam.y) * u;
        if (w.inTile(x, z) && y < w.surface(x, z) - 0.5) hidden = true;
      }
      if (hidden) continue;
      const [sx, sy, ok] = this.project(o.x, o.y, o.z, M);
      if (!ok || sx < 0 || sy < 8 || sx > this.w - 40 || sy > this.h - 8) continue;
      g.fillStyle = o.color; g.strokeText(o.text, sx + 5, sy); g.fillText(o.text, sx + 5, sy);
    }
    g.textAlign = "center"; g.strokeStyle = "rgba(0,0,0,.9)";
    for (const mk of this.north.marks) {
      const [sx, sy, ok] = this.project(mk.x, mk.y, mk.z, M); if (!ok) continue;
      g.font = (mk.big ? "bold 22px " : "bold 12px ") + font; g.lineWidth = mk.big ? 5 : 3;
      g.fillStyle = mk.big ? "#f2b632" : "rgba(242,182,50,.75)"; g.strokeText(mk.text, sx, sy); g.fillText(mk.text, sx, sy);
    }
  }
  info() {
    const nav = this.nav, cam = nav.cam, w = this.world, on = w.inTile(cam.x, cam.z), g = on ? w.surface(cam.x, cam.z) : NaN;
    const hd = ((cam.yaw % 360) + 360) % 360;
    return { x: cam.x, z: cam.z, ground: g, above: on ? cam.y - g : NaN, heading: Math.round(hd) % 360, point: COMPASS[Math.round(hd / 45) % 8],
      speed: nav.speedNow(), fast: nav.fast, mode: nav.mode, pile: w.showPile, riders: this.show.riders, note: this.note,
      selected: this.selected || null, near: this.near, pieces: this.pieceCount, triangles: this.tris || 0, lines: this.segs || 0, frameMs: this.frameMs, size: [this.cv.width, this.cv.height] };
  }
  status() { if (this.alive && this.hooks.status && this.nav) this.hooks.status(this.info()); }

  // Let go of everything but the page's one WebGL context: the frame loop, the listeners, the buffers and programs.
  dispose() {
    if (!this.alive) return;
    this.alive = false;
    cancelAnimationFrame(this.raf); clearTimeout(this.noteT); this.ro.disconnect();
    for (const [t, type, fn, opt] of this.on) t.removeEventListener(type, fn, opt);
    const gl = this.gl;
    try {
      for (const b of this.bufs) gl.deleteBuffer(b.buf);
      for (const p of this.progs) { for (const s of p.sh) gl.deleteShader(s); gl.deleteProgram(p.p); }
    } catch (_) { /* a context already lost has nothing left to free */ }
    this.cv.classList.remove("drag"); this.cv.width = this.cv.height = 1; this.cv.remove(); this.over.remove();
    this.snap = this.world = this.labels = this.north = null; this.buildings = []; this.m = {}; this.bufs = []; this.progs = [];
  }
}
