// SPDX-License-Identifier: GPL-3.0-or-later
// Physics brush: paint where the build lets the scrap it moved come to rest as solid bodies (the physics, level
// setting Physics). With nothing painted the physics takes every moved piece, as before. The area is one more grid of
// the level (physics.f32, 1 painted and 0 not; the server keeps no file while nothing is painted); the build takes the
// moved pieces whose middle is in a painted cell (editor/compose.py physics_area, tools/build_level.py) and only lowers
// the others onto what is under them, as with Physics off.
import { N } from "../compose.js";
import { S, fmt, PHYS_PAINTED } from "../state.js";
import { app } from "../app.js";
import { history, GridStroke } from "../history.js";
import { el, slider, seg, sub, details, help } from "../ui.js";
import { drawBrush } from "./sculpt.js";

export const phb = { mode: "paint", radius: 12 };
let stroke = null, last = null;
const refresh = () => document.dispatchEvent(new CustomEvent("panel-refresh"));
const COLOUR = { paint: "#38d9a9", erase: "#6fd3ff" };

// Paint or erase the cells whose middle is within the brush (a hard edge: a cell is in the area or not).
function dab(x, z) {
  const { x0, z0 } = S.base, R = phb.radius, A = S.phys, v = phb.mode === "paint" ? 1 : 0;
  const i0 = Math.max(0, Math.floor(x - R - x0)), i1 = Math.min(N - 1, Math.ceil(x + R - x0));
  const j0 = Math.max(0, Math.floor(z - R - z0)), j1 = Math.min(N - 1, Math.ceil(z + R - z0));
  if (i0 > i1 || j0 > j1) return;
  for (let j = j0; j <= j1; j++)
    for (let i = i0; i <= i1; i++)
      if (Math.hypot(x0 + i + 0.5 - x, z0 + j + 0.5 - z) < R) A[j * N + i] = v;
  stroke.touch(i0, i1, j0, j1);
  app.view.invalidate("physarea");
}

// Dabs along the way from a to b, close enough together that a quick drag leaves no gaps.
function along(a, b) {
  const d = Math.hypot(b.x - a.x, b.z - a.z), n = Math.max(1, Math.ceil(d / Math.max(0.5, phb.radius / 3)));
  for (let s = 1; s <= n; s++) dab(a.x + (b.x - a.x) * s / n, a.z + (b.z - a.z) * s / n);
}

function afterGrid() { app.view.invalidate("physarea"); refresh(); }

// The painted area in square metres (one cell is 1 m square) and the poured scrap in it, in pieces.
export function physicsAreaSummary() {
  let cells = 0, pieces = 0;
  const A = S.phys, P = S.pour;
  for (let k = 0; k < N * N; k++) if (A[k] >= PHYS_PAINTED) { cells++; pieces += P[k]; }
  return { cells, pieces };
}

function clearArea() {
  const st = new GridStroke("Clear the physics area", () => S.phys, afterGrid);
  st.touch(0, N - 1, 0, N - 1);
  S.phys.fill(0);
  const cmd = st.finish();
  if (cmd) history.push(cmd);
  afterGrid();
}

export default {
  id: "physics", label: "Physics brush", key: "h",
  icon: '<rect x="8.5" y="2.5" width="7" height="7" rx="1" transform="rotate(18 12 6)"/><path d="M12 11.5v4.5M9.6 13.8 12 16.2l2.4-2.4"/><path d="M3 21c2.6-2.6 5.6-3.8 9-3.8s6.4 1.2 9 3.8"/>',
  down(e) {
    if (e.button !== 0) return false;
    if (e.alt) { phb.mode = phb.mode === "paint" ? "erase" : "paint"; refresh(); }
    stroke = new GridStroke(phb.mode === "paint" ? "Paint physics area" : "Erase physics area", () => S.phys, afterGrid);
    last = { x: e.x, z: e.z };
    dab(e.x, e.z);
    return true;
  },
  move(e) {
    if (!stroke) return;
    const p = { x: e.x, z: e.z };
    along(last, p);
    last = p;
  },
  up() {
    if (!stroke) return;
    const cmd = stroke.finish(); stroke = null; last = null;
    if (cmd) history.push(cmd);
    afterGrid();
  },
  onKey(e) {
    if (e.key === "[" || e.key === "]") { phb.radius = Math.min(80, Math.max(1, phb.radius * (e.key === "]" ? 1.2 : 1 / 1.2))); refresh(); return true; }
    if (e.key.toLowerCase() === "x" && !e.ctrlKey && !stroke) { phb.mode = phb.mode === "paint" ? "erase" : "paint"; refresh(); return true; }
    return false;
  },
  keys() { return [["Drag", phb.mode === "paint" ? "paint the area" : "erase from the area"], ["X", "Paint or Erase"], ["Alt+click", "Paint or Erase"], ["[ / ]", "brush radius"]]; },
  draw(ctx, view) { drawBrush(ctx, view, phb.radius, 0, COLOUR[phb.mode]); },
  panel(body) {
    const off = S.level.settings.physics === false, { cells, pieces } = physicsAreaSummary();
    body.append(sub("Physics area"));
    if (off) body.append(el("div", { class: "hint warn" }, "The Physics setting of this level is off (Level settings), so the build lets no scrap come to rest as solid bodies, painted or not: it lowers every piece it moved straight down."));
    if (!cells) body.append(el("div", { class: "hint" }, "Nothing is painted, so the physics takes every piece the build moves, all over the map. Paint the piles you want to slump into heaps; the build then only lowers the pieces it moved elsewhere straight down onto what is under them, so stacks and towers there keep their shape."));
    else body.append(el("div", { class: "hint" }, "The build lets the pieces it moved whose middle is in the painted area come to rest as solid bodies, and only lowers the others straight down onto what is under them. Paint a whole pile: a pile cut by the edge slumps on one side only."));
    body.append(sub("Brush"));
    body.append(seg([["paint", "Paint", "Add the ground under the brush to the area"], ["erase", "Erase", "Take the ground under the brush out of the area"]], phb.mode, (v) => { phb.mode = v; refresh(); }));
    body.append(slider("Radius m", { min: 1, max: 80, step: 0.5, value: phb.radius, onInput: (v) => { phb.radius = v; } }));
    body.append(el("div", { class: "row" }, el("button", { class: "btn danger", disabled: !cells, onclick: clearArea, title: "Erase the whole area: the physics then takes every moved piece again" }, "Clear area")));
    if (cells) body.append(details("physics", "Details", (box) => box.append(el("div", { class: "kv" }, el("span", {}, "Painted"), el("span", {}, `${fmt.int(cells)} m2`),
      el("span", {}, "Scrap poured in it"), el("span", {}, `${fmt.int(pieces)} pieces`))), { status: "painted, scrap in it" }));
    help("physics", [
      "X switches between Paint and Erase, Alt+click too, [ and ] change the radius. The Physics area layer shows the area while this brush is off. The area is kept with the level on this computer: exported and shared files leave it out, so a copy opened from one builds with the physics all over the map.",
    ]);
  },
};
