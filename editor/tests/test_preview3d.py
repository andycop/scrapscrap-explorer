# SPDX-License-Identifier: GPL-3.0-or-later
"""The 3D preview (editor/static/js/preview3d.js and preview3d/): the rules of its camera and its shapes, run under
Node on made-up ground, and what the page's files say. No browser, no game files, no base data.

  1. moving is level: W, A, S, D and the arrow keys never change the height moved at, however the view is pitched;
     the wheel does; turning the view changes only the view; over a hill the camera rides above the ground and the
     height moved at stays
  2. keeping the place: a view set up on a place has that place on its line of sight, from the south (north ahead, as
     on the 2D map) where the ground allows; the distances and the map scale going back keep their limits
  3. the shapes: the far ground's triangle count, the north arrow inside the base's ring and pointing north, a box's
     turn matching the 2D map's, and nothing in the snapshot changed by making them
  4. a building's own pieces (the answer of /api/base/pieces.bin read back, the pieces moved and turned with their
     building), and the small map (north up, east right)
  5. the page: the 2D / 3D button is one button and not on the top bar, the view's files are loaded, they never write
     to the level and read the server once (the pieces); the side column's panel and the one list of what is switched
     off in 3D

The Node part is skipped (and said so) where Node is not installed. Every number checked is the editor's own choice.

Run: python -I editor/tests/test_preview3d.py
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[1]
JS = EDITOR / "static" / "js"
fails = 0


def check(msg, ok, extra=None):
    global fails
    print(f"{'ok  ' if ok else 'FAIL'} {msg}" + ("" if ok or extra is None else f": {extra}"))
    fails += 0 if ok else 1


NODE_SCRIPT = r"""
import { Nav, CLEAR, MOVE, entryDistance, objectDistance, exitScale, ENTRY } from "./nav.mjs";
import { makeWorld, buildTerrain, buildPatch, buildGhost, buildPieces, parsePieces, pieceCorners, miniImage, miniAt, buildRiders, buildSel, buildNorth, boxV, roadMask, things, NORTH, RING_BAND, STEP, NEAR_PIECES } from "./scene.mjs";
const out = [], check = (name, ok, extra = "") => out.push([name, !!ok, String(extra)]);
const N = 600, x0 = -327, z0 = -337;
// made-up ground: flat at 10 m, one hill 40 m high at (100, 100), a ridge south of (-200, -200)
const H = new Float32Array(N * N);
for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
  const x = x0 + i + 0.5, z = z0 + j + 0.5;
  H[j * N + i] = 10 + 40 * Math.exp(-((x - 100) ** 2 + (z - 100) ** 2) / 800) + (Math.abs(x + 200) < 30 && z > -245 && z < -215 ? 60 : 0);
}
const pile = new Float32Array(N * N); pile[300 * N + 300] = 3;
const snap = { N, x0, z0, H, pile, road: roadMask([{ pts: [[0, 0], [1, 0], [2, 0]], hw: 3 }], N, x0, z0), base: { x: -12.9, z: -13.5, r: 20 }, spawn: { x: -12.9, z: -13.5, heading: 0 },
  objects: [{ id: "building:a", kind: "building", name: "Hut", x: 50, z: -40, yaw: 30, hx: 6, hz: 9, h: 7, riders: [0, 0, 1, 2], bx: 20, bz: 10, byaw: -60 },
    { id: "crane:a", kind: "crane", name: "Crane", x: -60, z: 20, yaw: 90, pad: { x: -70, z: 40 } },
    { id: "relic:a", kind: "relic", name: "Relic", x: 20, z: 60, yaw: 0, hx: 1.5, hz: 1.5, h: 3 }] };
const frozen = JSON.stringify(snap.objects) + JSON.stringify(snap.base) + H.reduce((a, v) => a + v, 0);
const w = makeWorld(snap);
const fly = (nav, code, secs = 2) => { nav.keys.add(code); for (let k = 0; k < secs * 60; k++) nav.step(1 / 60); nav.keys.delete(code); };

// 1. moving is level
let worst = 0, least = 1e9, turned = 0;
for (const pitch of [-60, -89, 0, 60]) for (const yaw of [37, 250, 143]) for (const code of ["KeyW", "KeyS", "KeyA", "KeyD", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"]) {
  const nav = new Nav(w); nav.setView({ x: -150, y: 70, z: 150, yaw, pitch });
  const a = nav.view(), plane = nav.plane; fly(nav, code); const b = nav.view();
  worst = Math.max(worst, Math.abs(b.y - a.y), Math.abs(nav.plane - plane)); least = Math.min(least, Math.hypot(b.x - a.x, b.z - a.z));
  turned = Math.max(turned, Math.abs(b.yaw - a.yaw), Math.abs(b.pitch - a.pitch));
}
check("W, A, S, D and the arrow keys, pitched 60 and 89 down, level and 60 up: the height never changes", worst === 0, worst);
check("and each of them moves the camera, without turning the view", least > 20 && turned === 0, `${least} m, ${turned} deg`);
{
  const nav = new Nav(w); nav.setView({ x: -150, y: 70, z: 150, yaw: 37, pitch: -60 }); fly(nav, "KeyW", 1);
  const v = nav.view(), bearing = Math.atan2(v.x + 150, v.z - 150) * 180 / Math.PI;
  check("W goes where the camera looks, flattened (bearing 37)", Math.abs(bearing - 37) < 1e-6, bearing);
  nav.mode = "map"; const a = nav.view(); fly(nav, "KeyW", 1); const b = nav.view();
  check("in map mode W goes north whatever the view", Math.abs(b.x - a.x) < 1e-9 && b.z > a.z + 10 && b.y === a.y);
}
{
  const nav = new Nav(w); nav.setView({ x: -150, y: 70, z: 150, yaw: 37, pitch: -60 });
  const a = nav.view(); nav.wheel(-100); for (let k = 0; k < 120; k++) nav.step(1 / 60); const up = nav.view();
  nav.wheel(100); nav.wheel(100); for (let k = 0; k < 120; k++) nav.step(1 / 60); const down = nav.view();
  check("the wheel raises (up) and lowers (down) the height moved at", up.y > a.y + 5 && down.y < a.y - 5 && nav.plane === down.y, `${a.y} ${up.y} ${down.y}`);
  check("and changes nothing else", up.x === a.x && up.z === a.z && up.yaw === a.yaw && up.pitch === a.pitch);
  for (let k = 0; k < 80; k++) nav.wheel(300); for (let k = 0; k < 240; k++) nav.step(1 / 60);
  check(`scrolled down to the stop: ${CLEAR} m over the ground`, Math.abs(nav.view().y - (10 + CLEAR)) < 1e-6, nav.view().y);
  const n1 = new Nav(w), n2 = new Nav(w);
  for (const n of [n1, n2]) n.setView({ x: -150, y: 70, z: 150, yaw: 0, pitch: 0 });
  for (let k = 0; k < 40; k++) n1.wheel(-3); n2.wheel(-120);
  check("the wheel goes by the amount scrolled, not the number of events", Math.abs(n1.goal - n2.goal) < 1e-9, `${n1.goal} ${n2.goal}`);
  check("a wheel event in lines counts 100 px to three lines, and no event over 300 px", Nav.wheelPixels({ deltaY: 3, deltaMode: 1 }) === 100 && Nav.wheelPixels({ deltaY: 5000, deltaMode: 0 }) === 300);
}
{
  const nav = new Nav(w); nav.setView({ x: -150, y: 70, z: 150, yaw: 37, pitch: -20 });
  const a = nav.view(), plane = nav.plane; nav.turn(120, -80); const b = nav.view();
  check("turning the view changes the view only", b.x === a.x && b.y === a.y && b.z === a.z && nav.plane === plane && b.yaw !== a.yaw && b.pitch !== a.pitch);
  for (const k of ["KeyQ", "KeyE", "Space"]) check(`${k} is one of the camera's keys`, MOVE[k] && MOVE[k][1] !== 0);
  const y0 = nav.view().y; fly(nav, "KeyE", 1); const y1 = nav.view().y; fly(nav, "KeyQ", 1);
  check("E raises and Q lowers the height moved at", y1 > y0 && nav.view().y < y1 && nav.plane === nav.view().y);
}
{
  const nav = new Nav(w); nav.setView({ x: 100, y: 20, z: 0, yaw: 0, pitch: -30 });
  const plane = nav.plane; let low = 1e9, top = 0;
  nav.keys.add("KeyW"); for (let k = 0; k < 600; k++) { nav.step(1 / 60); const v = nav.view(); low = Math.min(low, v.y - w.surface(v.x, v.z)); top = Math.max(top, v.y); } nav.keys.delete("KeyW");
  check("over a hill the camera rides above the ground and the height moved at stays", nav.plane === plane && low >= CLEAR - 1e-9 && top > 40 && Math.abs(nav.view().y - plane) < 1e-9, `${low} ${top} ${nav.view().y}`);
  nav.base = 40; nav.fast = false; const s = nav.speedNow(); nav.fast = true;
  check("Shift is 4 times the speed; - and = change it by a quarter, within 2 to 600", nav.speedNow() === 4 * s && (nav.setSpeed(1.25), nav.base === 50) && (nav.setSpeed(1e-9), nav.base === 2) && (nav.setSpeed(1e9), nav.base === 600));
}

// 2. keeping the place
const onSight = (nav, x, y, z) => { const { f } = nav.basis(), c = nav.cam, d = [x - c.x, y - c.y, z - c.z], t = d[0] * f[0] + d[1] * f[1] + d[2] * f[2]; return Math.hypot(d[0] - f[0] * t, d[1] - f[1] * t, d[2] - f[2] * t); };
{
  const nav = new Nav(w); nav.frame(-100, 50, 42);
  const t = nav.target(), v = nav.view();
  check("a view set up on a place: the place is on the line of sight, and is what the view looks at", onSight(nav, -100, 10, 50) < 1e-6 && t.x === -100 && t.z === 50 && t.from === "focus", JSON.stringify(t));
  check("from the south, north ahead, looking down", Math.abs(v.yaw) < 1e-9 && v.z < 50 && v.pitch < -10 && v.pitch > -45, JSON.stringify(v));
  nav.focus = null; const g = nav.target();
  check("the same from the picture alone: the line of sight meets the ground at the place", g.from === "ground" && Math.hypot(g.x + 100, g.z - 50) < 0.01, JSON.stringify(g));
  fly(nav, "KeyD", 1); const m = nav.target();
  check("after moving, what the view looks at has moved with it", m.from === "ground" && m.x > -100 + 5 && Math.abs(m.z - 50) < 0.5, JSON.stringify(m));
  nav.setView({ x: 0, y: 80, z: 0, yaw: 0, pitch: 30 }); const sky = nav.target();
  check("looking at the sky: the ground under the camera", sky.from === "camera" && sky.x === 0 && sky.z === 0);
  const n2 = new Nav(w); n2.frame(-200, -200, 42);       // a ridge stands south of this place
  check("where the ground hides the place from the south, the view stands on another side and still has it at the middle", onSight(n2, -200, w.surface(-200, -200), -200) < 1e-6 && Math.abs(n2.view().yaw) > 1 && n2.target().x === -200);
  check("opening distances: 0.4 of what the map showed, within 28 to 70 m", entryDistance(10) === ENTRY.min && entryDistance(100) === 40 && entryDistance(5000) === ENTRY.max && ENTRY.min === 28 && ENTRY.max === 70);
  check("an object is framed from 26 to 140 m", objectDistance(1, 1) === 26 && objectDistance(500, 500) === 140 && objectDistance(20, 10) === 44);
  check("going back, the map's scale shows about what the view showed", exitScale(1000, 40) === 10 && exitScale(1000, 5) === exitScale(1000, 28) && exitScale(1000, 900) === exitScale(1000, 70));
}

// 3. the shapes
{
  const t = buildTerrain(w, snap.base), G = Math.floor((N - 1 - 1) / STEP);
  check("the far ground: every third cell, two flat triangles a square, and the slab's sides", t.n / 3 === G * G * 2 + G * 8 && G === 199, t.n / 3);
  let bad = 0; for (let k = 0; k < t.n * 6; k++) if (!Number.isFinite(t.A[k])) bad++;
  check("every number of it is finite", bad === 0, bad);
  const p = buildPatch(w, snap.base, 0, 0);
  check("near the place looked at: every cell of a square, on the far ground's own lines", p.n > 0 && [0, 1, 2, 3].every((k) => Math.abs(((p.rect[k] - (k % 2 ? z0 : x0) - 1.5) / STEP) % 1) < 1e-6) && p.rect[2] - p.rect[0] === 96, JSON.stringify(p.rect));
  const edge = buildPatch(w, snap.base, x0 - 400, z0 - 400);
  check("off the map: no square, no error", edge.n === 0);
  const n = buildNorth(w, snap.base), far = Math.max(...n.verts.map((v) => Math.hypot(v[0] - snap.base.x, v[2] - snap.base.z)));
  check("the north arrow lies inside the base's ring", far < snap.base.r - RING_BAND && n.verts.length > 500, far);
  check("its tip is due north of the base (north is +z, up on the map), 0.5 m over the ground", Math.abs(n.tip[0] - snap.base.x) < 1e-9 && Math.abs(n.tip[2] - (snap.base.z + NORTH.tip)) < 1e-9 && Math.abs(n.tip[1] - 10.5) < 1e-6);
  check("its letters: N by the head, E east, S south, W west", n.marks.map((m) => m.text).join("") === "NESW" && n.marks[1].x > snap.base.x && n.marks[2].z < snap.base.z && n.marks[3].x < snap.base.x && n.marks[0].z > snap.base.z + 10);
  const v = boxV(0, 0, 0, 1, 5, 2, 90);
  check("a box turns as the 2D map turns a footprint: at yaw 90 its long side lies east-west", Math.abs(v[2][0] - 5) < 1e-9 && Math.abs(Math.abs(v[2][2]) - 1) < 1e-9, JSON.stringify(v[2]));
  const g = buildGhost(w, snap);
  check("boxes for the building, the crane with its pad, the relic, the base and the start; names for all but the start", g.hull.n === 24 && g.lines.n === (4 + 2 + 1 + 2) * 24 && g.buildings.length === 1 && g.buildings[0].hn === 24 && g.labels.length === 4 && g.labels.map((l) => l.text).join() === "Hut,Crane,Relic,Base", `${g.lines.n} ${g.labels.map((l) => l.text)}`);
  check("the scrap riding on a building: one outline a cell, on the box's top", buildRiders(w, snap).cells === 2);
  check("the selected thing's outline; nothing for an id that is not there", buildSel(w, snap, "crane:a").lines.n === 4 * 24 && buildSel(w, snap, "base").thing.kind === "base" && buildSel(w, snap, "nope").lines.n === 0);
  check("scrap piles lift the ground only while they are shown", w.surface(x0 + 300.5, z0 + 300.5) === 10 && (w.showPile = true, Math.abs(w.surface(x0 + 300.5, z0 + 300.5) - 13) < 1e-6) && w.bare(x0 + 300.5, z0 + 300.5) === 10 && w.has.pile);
  check("a road's cells are marked", snap.road && snap.road[(0 - z0 | 0) * N + (1 - x0 | 0)] === 1 && snap.road[10 * N + 10] === 0);
  check("making the shapes changes nothing in the snapshot", frozen === JSON.stringify(snap.objects) + JSON.stringify(snap.base) + H.reduce((a, v) => a + v, 0) && things(snap).length === 5);
}
// 4. a building's own pieces, and the small map
{
  // the answer of /api/base/pieces.bin, made here as server.py makes it: a length, a JSON head padded to four bytes, float32 x 3 and int16 x 9 a piece
  let head = JSON.stringify({ n: 2, buildings: { "building:a": [0, 2] } }); while ((4 + head.length) % 4) head += " ";
  const buf = new ArrayBuffer(4 + head.length + 2 * 30), dv = new DataView(buf);
  dv.setUint32(0, head.length, true); for (let i = 0; i < head.length; i++) dv.setUint8(4 + i, head.charCodeAt(i));
  // piece 0: 4 m east of the building's place and 2 m up, a box 2 x 1 x 6 m lying along north; piece 1: 3 m north, 5 m up
  [[4, 2, 0], [0, 5, 3]].forEach((c, i) => c.forEach((v, k) => dv.setFloat32(4 + head.length + (i * 3 + k) * 4, v, true)));
  [[1000, 0, 0, 0, 500, 0, 0, 0, 3000], [500, 0, 0, 0, 500, 0, 0, 0, 500]].forEach((a, i) => a.forEach((v, k) => dv.setInt16(4 + head.length + 24 + (i * 9 + k) * 2, v, true)));
  const P = parsePieces(buf);
  check("the pieces' answer reads back: how many, whose, where and how big", P.n === 2 && P.buildings["building:a"].join() === "0,2" && P.ctr[0] === 4 && P.ctr[5] === 3 && P.ax[8] === 3000 && P.ax.length === 18);
  let short = false; try { parsePieces(buf.slice(0, buf.byteLength - 8)); } catch (e) { short = true; }
  check("an answer cut short is refused", short);
  const c0 = pieceCorners(P, 0, 100, 20, 200, 0), mid = (c) => [0, 1, 2].map((k) => c.reduce((a, v) => a + v[k], 0) / 8), m0 = mid(c0);
  check("a building where the base data has it: its piece 4 m east, 2 m over the ground there, 6 m long north to south", Math.abs(m0[0] - 104) < 1e-6 && Math.abs(m0[1] - 22) < 1e-6 && Math.abs(m0[2] - 200) < 1e-6
    && Math.abs(Math.max(...c0.map((v) => v[2])) - Math.min(...c0.map((v) => v[2])) - 6) < 1e-6 && Math.abs(Math.max(...c0.map((v) => v[0])) - Math.min(...c0.map((v) => v[0])) - 2) < 1e-6);
  const c9 = pieceCorners(P, 0, 100, 20, 200, 90), m9 = mid(c9);
  check("turned 90 degrees with its building (as the 2D map turns a footprint): the piece is 4 m south now, and lies east to west", Math.abs(m9[0] - 100) < 1e-6 && Math.abs(m9[2] - 196) < 1e-6
    && Math.abs(Math.max(...c9.map((v) => v[0])) - Math.min(...c9.map((v) => v[0])) - 6) < 1e-6);
  const turned = boxV(100, 0, 200, 0.1, 0.1, 1, 90, 4)[0];          // the 2D map's own turn of a point 4 m ahead (north at yaw 0)
  const c1 = mid(pieceCorners(P, 1, 100, 0, 200, 90));
  check("the same turn as a footprint's: a piece 3 m north goes 3 m east at 90 degrees, where the map puts a point ahead of the building", Math.abs(c1[0] - 103) < 1e-6 && Math.abs(c1[2] - 200) < 1e-6 && turned[0] > 103.8);
  const g = buildGhost(w, snap), bp = buildPieces(w, snap, P, g.buildings), b = g.buildings[0];
  check("the building's pieces as outlines: twelve edges a piece, its part of them noted for the close view", bp.pieces === 2 && bp.lines.n === 2 * 24 && b.p0 === 0 && b.pn === 48 && NEAR_PIECES === 170);
  // the Hut stands at (50, -40) turned 30, the base data has it at (20, 10) turned -60: its pieces turn 90 with it
  const first = [bp.lines.a[0], bp.lines.a[1], bp.lines.a[2]], want = pieceCorners(P, 0, 50, w.bare(50, -40), -40, 90)[0];
  check("they stand where the building stands now, turned by as much as it was turned, on today's ground", first.every((v, k) => Math.abs(v - want[k]) < 1e-4) && Math.abs(w.bare(50, -40) - 10) < 0.01, JSON.stringify([first, want]));
  const none = buildPieces(w, snap, null, buildGhost(w, snap).buildings);
  check("without the pieces every building stays its one box", none.pieces === 0 && none.lines.n === 0);
  w.showPile = false;
  const S = 60, im = miniImage(w, S), px = (x, z) => { const [u, v] = miniAt(w, S, x, z), o = (Math.floor(v) * S + Math.floor(u)) * 4; return [im[o], im[o + 1], im[o + 2], im[o + 3]]; };
  const lum = (c) => c[0] + c[1] + c[2];
  check("the small map: one opaque pixel a place, the hill at (100, 100) paler than the flat ground", im.length === S * S * 4 && px(0, 0)[3] === 255 && lum(px(100, 100)) > lum(px(-100, -100)) + 60, JSON.stringify([px(100, 100), px(-100, -100)]));
  const [ux, uy] = miniAt(w, S, x0 + 300, z0 + 300), [nx, ny] = miniAt(w, S, x0 + 300, z0 + 500), [ex, ey] = miniAt(w, S, x0 + 500, z0 + 300);
  check("north is up on it and east is right: the middle of the level at its middle", ux === 30 && uy === 30 && nx === 30 && ny === 10 && ex === 50 && ey === 30);
  const ridge = px(-200, -230), mirror = px(-200, 230);
  check("the ridge in the south-west is drawn in the south-west, not mirrored", lum(ridge) > lum(mirror) + 60, JSON.stringify([ridge, mirror]));
  check("making them changes nothing in the snapshot", frozen === JSON.stringify(snap.objects) + JSON.stringify(snap.base) + H.reduce((a, v) => a + v, 0));
}
console.log(JSON.stringify(out));
"""

print("the camera and the shapes (Node)")
node = shutil.which("node")
if not node:
    print("SKIPPED: Node is not installed, so the camera's and the shapes' rules were not run")
else:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name in ("nav", "scene"):                     # ES modules, whatever Node's default for .js
            shutil.copyfile(JS / "preview3d" / f"{name}.js", work / f"{name}.mjs")
        (work / "run.mjs").write_text(NODE_SCRIPT, encoding="utf-8")
        p = subprocess.run([node, str(work / "run.mjs")], capture_output=True, text=True)
    if p.returncode != 0:
        check("the camera and shape modules run under Node", False, p.stderr.strip()[-600:])
    else:
        rows = json.loads(p.stdout.strip().splitlines()[-1])
        check("the Node run made its checks", len(rows) >= 30, len(rows))
        for name, ok, extra in rows:
            check(name, ok, extra)

print("the page")
page = (EDITOR / "static" / "index.html").read_text(encoding="utf-8")
bar = page[page.index('<header id="menubar">'): page.index("</header>")]
check("the page loads the view's script beside main.js and its style sheet",
      '<script type="module" src="/static/js/preview3d.js"></script>' in page and '/static/css/preview3d.css' in page
      and page.index("/static/js/main.js") < page.index("/static/js/preview3d.js"))
check("nothing of the 3D preview is on the top bar", "3D" not in bar and "p3d" not in bar)
main = (JS / "preview3d.js").read_text(encoding="utf-8")
parts = {n: (JS / "preview3d" / f"{n}.js").read_text(encoding="utf-8") for n in ("nav", "scene", "viewer", "panel")}
check("one button flips the view: it says 3D on the map and 2D in the view, with a name for each, and the view is labelled 3D preview",
      'to3: "3D", to3Name: "Switch to 3D preview"' in main and 'to2: "2D", to2Name: "Switch to the 2D map"' in main and 'tag: "3D preview"' in main
      and main.count('el("button"') == 1 and 'id: "p3d-switch"' in main and "onclick: () => { toggle(); }" in main
      and 'sw.setAttribute("aria-pressed", String(open));' in main and 'sw.textContent = open ? TEXT.to2 : TEXT.to3;' in main)
style = (EDITOR / "static" / "css" / "preview3d.css").read_text(encoding="utf-8")
rule = style[style.index("\n.p3d-switch {"): style.index("}", style.index("\n.p3d-switch {"))]
others = [r for r in re.findall(r"\.p3d-switch[^{]*\{[^}]*\}", style)[1:]]
check("the button has one fixed size, and no state of it changes its size, its place or its border",
      "width: 48px" in rule and "height: 30px" in rule and "box-sizing: border-box" in rule and len(others) >= 2
      and not any(re.search(r"width|height|padding|margin|border|font|right|bottom|display", r.split("{")[1]) for r in others), others)
check("no WebGL is said in the map's place, in the agreed words", "3D preview is not available here: ${why}." in main and "unavailable(why)" in main)
check("the view says it is the editor's own picture, and claims nothing of the game's", "The editor's own picture of this level's ground." in main)
everything = main + "".join(parts.values())
api_js = (JS / "api.js").read_text(encoding="utf-8")
check("the view's files read the server once, the buildings' pieces by GET, and never write to it or to the level",
      "fetch(" not in everything and re.findall(r"\bapi\.(\w+)\(", everything) == ["pieces"] and "api.js" not in "".join(parts.values())
      and 'pieces() { return fetch("/api/base/pieces.bin").then(' in api_js and not re.search(r"(?<![.\w])place\(", main.replace("state.js place()", ""))
      and not re.search(r"\bS\.[\w.\[\]]+\s*(=[^=]|\+=|-=)", everything) and "S.dirty" not in everything and "history.js" not in everything)
check("the camera and the shapes need no page (no document, no window in them)",
      all(w not in parts[n] for n in ("nav", "scene") for w in ("document.", "window.", "\nimport ")))
check("no library: the view's files import only the editor's own", all(
    line.split(" from ")[-1].strip().startswith('"./') for src in (main, parts["viewer"]) for line in src.splitlines() if line.startswith("import ")))
panel = parts["panel"]
check("the side column's panel is the view's own, made once: the small map, the readout, the switches and the controls from the one list of the view's words",
      "makePanel(el, TEXT," in main and "TEXT.switches.map(" in panel and "TEXT.keys.flatMap(" in panel and len(re.findall(r"TEXT\.keys\b", panel)) == 1 and not re.search(r"TEXT\.keys\b", main)
      and 'keys: [["Drag", "look"], ["W A S D / arrows", "move level"], ["Wheel", "height (Q E)"], ["Shift", "fast"], ["- =", "speed"], ["Esc / 2D button", "back to the map"]]' in main
      and all(f'key: "{k}"' in main for k in ("1", "X", "M", "R")))
check("the small map is a picture, not a control: nothing listens on it and the pointer passes through it",
      "pointer-events: none" in style[style.index(".p3d-mini {"): style.index("}", style.index(".p3d-mini {"))] and "addEventListener" not in panel and panel.count("onclick") == 1)
check("nothing is written over the view any more: the label, the readout and the key legend are the panel's",
      all(w not in main for w in ("p3d-tag", "p3d-read", "p3d-foot")) and all(w not in style for w in (".p3d-tag", ".p3d-read ", ".p3d-foot")))
off = re.search(r"export const OFF = (\[.*?\]);", main, re.S).group(1)
check("one list says what is switched off in 3D, one mechanism does it (inert and a mark) and one rule greys it",
      all(q in off for q in ('"#toolbar"', 'data-cmd=\"undo\"', 'data-cmd=\"redo\"', 'data-cmd=\"fit\"', '"#checks"', '"#side-help"', '"#side-tabs"', '"#options-body"', '"#objects-body"', '"#layers-btn"', '"#layers"', '"#status"'))
      and not any(q in off for q in ("save", "build", "mb-", "p3d-switch", "importworld", "exportworld"))
      and main.count('setAttribute("inert"') == 1 and main.count('removeAttribute("inert")') == 1 and '#app.p3d-on [data-p3d-off="grey"] { opacity: .32; }' in style
      and len(re.findall(r"opacity", style)) == 1, off)
check("a control that is switched off has no key: the Layers key asks its button",
      'if (btn.hasAttribute("inert")) return;' in (JS / "panels.js").read_text(encoding="utf-8"))
server = (EDITOR / "server.py").read_text(encoding="utf-8")
check("the server answers the pieces by GET only, from the base data", '@app.get("/api/base/pieces.bin")' in server and "B.struct_sel[k]" in server[server.index("def _pieces_blob"): server.index("def base_pieces")])
check("Ctrl+S still saves while the view is open, and Esc goes back", 'if (ctrl && e.key.toLowerCase() === "s") return;' in main and 'if (e.key === "Escape") { e.preventDefault(); close(); return; }' in main)

print(f"\n{'FAIL' if fails else 'PASS'}: {fails} failed")
sys.exit(1 if fails else 0)
