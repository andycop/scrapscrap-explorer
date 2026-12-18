// SPDX-License-Identifier: GPL-3.0-or-later
// The 3D preview's camera and how it moves. No page, no drawing: plain numbers, so the rules can be checked on their own.
// World: x east, y up, z north. yaw in degrees clockwise from north, pitch in degrees, up positive.
//
// Moving is always level, on a plane at the height nav.plane. W, A, S, D and the arrow keys never change that height,
// however steeply the view points up or down; the wheel (and Q, E, Space) raises and lowers the plane; turning the
// view changes only the view. The camera stands on the plane, or CLEAR metres over the ground where the ground is
// higher than the plane, and comes back down to the plane after. Every number here is the editor's own choice.

export const CLEAR = 1.5;          // never lower than this over the ground under the camera (m)
export const WHEEL = 0.0013;       // each 100 px of scroll multiplies the height above the ground by e^0.13
export const FAST = 4;             // Shift
export const CEILING = 1500;       // never higher than this over the highest ground (m)
export const FOV = 50 * Math.PI / 180, NEAR = 0.5, FAR = 4000;
export const SPEED = { start: 40, min: 2, max: 600, key: 1.25 };

export const MOVE = { KeyW: [0, 0, 1], ArrowUp: [0, 0, 1], KeyS: [0, 0, -1], ArrowDown: [0, 0, -1], KeyA: [-1, 0, 0], ArrowLeft: [-1, 0, 0],
  KeyD: [1, 0, 0], ArrowRight: [1, 0, 0], KeyE: [0, 1, 0], Space: [0, 1, 0], KeyQ: [0, -1, 0] };

// world: { surface(x, z), inTile(x, z), hmax, x0, z0, n } (the ground the camera flies over)
export class Nav {
  constructor(world) {
    this.world = world;
    this.cam = { x: 0, y: 0, z: 0, yaw: 0, pitch: 0 };
    this.mode = "heading";          // "heading": W goes where the camera looks, flattened; "map": W north, D east
    this.plane = 0; this.goal = 0;  // the plane moved on, and where the wheel is easing it to
    this.base = SPEED.start;        // the speed before the height and Shift factors (m/s)
    this.fast = false;
    this.g = 0;                     // the last ground flown over (kept while off the map)
    this.keys = new Set();
    this.focus = null;              // { x, z, dist }: what a view was set up to look at; any move or turn drops it
  }

  basis() {
    const a = this.cam.yaw * Math.PI / 180, p = this.cam.pitch * Math.PI / 180, sa = Math.sin(a), ca = Math.cos(a), sp = Math.sin(p), cp = Math.cos(p);
    return { f: [sa * cp, sp, ca * cp], r: [ca, 0, -sa], u: [-sa * sp, cp, -ca * sp] };
  }
  // the view-projection matrix, column-major, for a picture aspect (width / height)
  matrix(aspect) {
    const { f, r, u } = this.basis(), c = [this.cam.x, this.cam.y, this.cam.z], dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    const V = [[...r, -dot(r, c)], [...u, -dot(u, c)], [-f[0], -f[1], -f[2], dot(f, c)], [0, 0, 0, 1]];
    const t = 1 / Math.tan(FOV / 2);
    const P = [[t / aspect, 0, 0, 0], [0, t, 0, 0], [0, 0, (FAR + NEAR) / (NEAR - FAR), 2 * FAR * NEAR / (NEAR - FAR)], [0, 0, -1, 0]];
    const M = new Float32Array(16);
    for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { let v = 0; for (let k = 0; k < 4; k++) v += P[i][k] * V[k][j]; M[j * 4 + i] = v; }
    return M;
  }

  // [where W goes, where D goes] as (east, north): never any up or down in it
  moveAxes() {
    if (this.mode === "map") return [[0, 1], [1, 0]];
    const a = this.cam.yaw * Math.PI / 180;
    return [[Math.sin(a), Math.cos(a)], [Math.cos(a), -Math.sin(a)]];
  }
  groundRef() { const c = this.cam; if (this.world.inTile(c.x, c.z)) this.g = this.world.surface(c.x, c.z); return this.g; }
  clampAlt(y) { return Math.min(Math.max(y, this.groundRef() + CLEAR), this.world.hmax + CEILING); }
  // faster when high, so that high flight covers ground: 0.6 times under 18 m, 1 at 50 m, 4 times from 800 m
  speedNow() { const h = Math.max(0, this.cam.y - this.g); return this.base * Math.min(4, Math.max(0.6, Math.sqrt(h / 50))) * (this.fast ? FAST : 1); }
  setSpeed(k) { this.base = Math.min(SPEED.max, Math.max(SPEED.min, this.base * k)); }

  // dy in pixels of scroll; up (negative) raises. The same total scroll gives the same height, however many events
  // bring it.
  wheel(dy) {
    const g = this.groundRef(), h = Math.max(this.goal - g, CLEAR);
    this.goal = this.clampAlt(g + h * Math.exp(-dy * WHEEL));
    this.focus = null;
  }
  // a wheel event's scroll in pixels: lines count 100 px to three, no one event counts over 300 px
  static wheelPixels(e) {
    const dy = e.deltaY * (e.deltaMode === 1 ? 100 / 3 : e.deltaMode === 2 ? 300 : 1);
    return Math.min(300, Math.max(-300, dy));
  }

  // Turn the view by a pointer drag of (dx, dy) pixels. With a pivot ({ p: [x, y, z], dist }) the camera goes round
  // that point instead and the plane takes the camera's new height.
  turn(dx, dy, pivot = null) {
    const c = this.cam;
    c.yaw -= dx * 0.22;
    c.pitch = Math.min(89.9, Math.max(-89.9, c.pitch + dy * 0.22));
    if (pivot) {
      const { f } = this.basis();
      c.x = pivot.p[0] - f[0] * pivot.dist; c.y = pivot.p[1] - f[1] * pivot.dist; c.z = pivot.p[2] - f[2] * pivot.dist;
      this.keepAbove(); this.plane = this.goal = c.y;
    }
    this.focus = null;
  }

  // One frame of dt seconds. Returns whether anything moved.
  step(dt) {
    const c = this.cam, w = this.world;
    let mx = 0, my = 0, mz = 0, moved = false;
    for (const k of this.keys) if (MOVE[k]) { mx += MOVE[k][0]; my += MOVE[k][1]; mz += MOVE[k][2]; }
    if (this.goal !== this.plane) {                      // the wheel's change, eased
      this.plane += (this.goal - this.plane) * (1 - Math.exp(-dt * 12));
      if (Math.abs(this.goal - this.plane) < 0.004) this.plane = this.goal;
      moved = true;
    }
    if (mx || my || mz) {
      this.groundRef();
      const [fw, rt] = this.moveAxes(), d = this.speedNow() * dt, m = 500;
      c.x += (fw[0] * mz + rt[0] * mx) * d; c.z += (fw[1] * mz + rt[1] * mx) * d;
      c.x = Math.min(Math.max(c.x, w.x0 - m), w.x0 + w.n + m); c.z = Math.min(Math.max(c.z, w.z0 - m), w.z0 + w.n + m);
      if (my) { const y = this.clampAlt(Math.max(this.goal, this.groundRef() + CLEAR) + my * d * 0.6); this.plane += y - this.goal; this.goal = y; }
      this.focus = null;
      moved = true;
    }
    if (moved) c.y = Math.max(this.plane, this.groundRef() + CLEAR);
    return moved;
  }

  keepAbove() { const c = this.cam; if (this.world.inTile(c.x, c.z)) c.y = Math.max(c.y, this.world.surface(c.x, c.z) + CLEAR); }
  setView(v) { Object.assign(this.cam, v); this.keepAbove(); this.plane = this.goal = this.cam.y; this.groundRef(); this.focus = null; }
  view() { return { ...this.cam }; }
  lookAt(px, py, pz, tx, ty, tz) {
    const dx = tx - px, dy = ty - py, dz = tz - pz;
    this.setView({ x: px, y: py, z: pz, yaw: Math.atan2(dx, dz) * 180 / Math.PI, pitch: Math.atan2(dy, Math.hypot(dx, dz)) * 180 / Math.PI });
  }

  // Stand off from the place (x, z) and look at it, the place at the middle of the picture: `dist` metres back and
  // half of that up. From the south, looking north as the 2D map does; where the ground hides the place from there,
  // from higher up (to about 60 degrees down), still from the south; only if that fails too, from the side, of 16,
  // with the clearest line of sight. `up`: aim this far above the ground.
  frame(x, z, dist, up = 0) {
    const w = this.world, g = w.surface(x, z), ty = g + up;
    const from = (k, rise = 0.5) => {
      const a = k * Math.PI / 8, px = x + Math.sin(a) * dist, pz = z + Math.cos(a) * dist;
      if (!w.inTile(px, pz)) return null;
      const py = Math.max(w.surface(px, pz) + 6, g + dist * rise);
      let clear = 1e9;
      for (let u = 0.04; u < 0.9; u += 0.04) clear = Math.min(clear, py + (ty - py) * u - w.surface(px + (x - px) * u, pz + (z - pz) * u));
      return [px, pz, py, Math.min(clear, 12) - Math.abs(py - (g + dist * rise)) * 0.2, clear];
    };
    let best = null;
    for (const rise of [0.5, 0.8, 1.2, 1.7]) { best = from(8, rise); if (best && best[4] >= 0.5) break; }   // 8 of 16: standing south of the place
    if (!best || best[4] < 0.5) { best = null; for (let k = 0; k < 16; k++) { const c = from(k); if (c && (!best || c[3] > best[3])) best = c; } }
    if (!best) best = [x, z - dist, g + dist * 0.5];
    this.lookAt(best[0], best[2], best[1], x, ty, z);
    this.focus = { x, z, dist: Math.hypot(best[0] - x, best[2] - ty, best[1] - z) };
  }

  // Where the line of sight meets the ground: [x, y, z, distance], or null (the sky, or beyond the map).
  centreHit(maxd = 2500) {
    const { f } = this.basis(), c = this.cam, w = this.world;
    const under = (d) => { const x = c.x + f[0] * d, z = c.z + f[2] * d; return w.inTile(x, z) && c.y + f[1] * d <= w.surface(x, z); };
    let d0 = 0;
    for (let d = 1; d < maxd; d += d < 300 ? 1 : 4) {
      if (under(d)) {
        let a = d0, b = d;
        for (let k = 0; k < 24; k++) { const m = (a + b) / 2; if (under(m)) b = m; else a = m; }
        const x = c.x + f[0] * b, z = c.z + f[2] * b;
        return [x, w.surface(x, z), z, b];
      }
      d0 = d;
    }
    return null;
  }
  // What the view is looking at, for going back to the 2D map: what a view was set up to look at while nothing has
  // moved since; else where the line of sight meets the ground; else (the sky) the ground under the camera.
  target() {
    if (this.focus) return { x: this.focus.x, z: this.focus.z, dist: this.focus.dist, from: "focus" };
    const h = this.centreHit();
    if (h) return { x: h[0], z: h[2], dist: h[3], from: "ground" };
    return { x: this.cam.x, z: this.cam.z, dist: Math.max(CLEAR, this.cam.y - this.g), from: "camera" };
  }
}

// ---- keeping the place between the 2D map and the 3D view (the editor's own choices)
// Opening 3D: how far the camera stands from the place at the middle of the map, by how much of the map showed
// (span: metres across the map's window), never far: the 3D view opens close in.
export const ENTRY = { k: 0.4, min: 28, max: 70 };
export const entryDistance = (span) => Math.min(ENTRY.max, Math.max(ENTRY.min, ENTRY.k * span));
// With an object selected: far enough back to see the whole of it (r: its footprint's reach, h: its height).
export const objectDistance = (r, h) => Math.min(140, Math.max(26, 1.6 * r + 1.2 * h));
// Going back: the map's scale (pixels a metre) that shows about what the 3D view showed, for a window `width` pixels
// wide. The caller never zooms the map out with it.
export const exitScale = (width, dist) => width * ENTRY.k / Math.min(ENTRY.max, Math.max(ENTRY.min, dist));
