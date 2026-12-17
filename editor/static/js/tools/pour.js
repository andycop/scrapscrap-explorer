// SPDX-License-Identifier: GPL-3.0-or-later
// Scrap pourer: paint an amount of loose pieces onto the map. The budget is every loose piece the game ships (pouring
// more is allowed: the build adds copies of the map's own pieces);
// the exact placement of pieces happens at build time, the editor shows an estimated pile.
import { N } from "../compose.js";
import { S, economy, fmt, recountPour, startAt } from "../state.js";
import { app, scheduleAnalysis, runAnalysis } from "../app.js";
import { history, GridStroke, valueCmd } from "../history.js";
import { el, slider, seg, sub, toast, details, help } from "../ui.js";
import { computePileRect } from "../analysis.js";
import { brushWeight, drawBrush } from "./sculpt.js";

export const pb = { mode: "pour", radius: 10, rate: 2500, falloff: 0.5 };
let stroke = null, last = null, raf = 0, t0 = 0, strokeDelta = 0, strokePts = 0, statusAt = 0;
const refresh = () => document.dispatchEvent(new CustomEvent("panel-refresh"));

function vol() { return +S.level.settings.pile_volume_per_piece || 0.85; }
function capPieces() { return (+S.level.pour.height_cap || 8) / vol(); }

function dab(x, z, dt) {
  const { x0, z0 } = S.base, R = pb.radius, P = S.pour;
  const i0 = Math.max(0, Math.floor(x - R - x0)), i1 = Math.min(N - 1, Math.ceil(x + R - x0));
  const j0 = Math.max(0, Math.floor(z - R - z0)), j1 = Math.min(N - 1, Math.ceil(z + R - z0));
  if (i0 > i1 || j0 > j1) return;
  const cells = [], ws = [];
  let sw = 0;
  for (let j = j0; j <= j1; j++)
    for (let i = i0; i <= i1; i++) {
      const cx = x0 + i + 0.5, cz = z0 + j + 0.5;
      const w = brushWeight(Math.hypot(cx - x, cz - z), R, pb.falloff);
      if (w <= 0) continue;
      cells.push(j * N + i); ws.push(w); sw += w;
    }
  if (!sw) return;
  const amount = pb.rate * dt;
  let delta = 0;
  if (pb.mode === "pour") {
    const cap = capPieces();
    const add = cells.map((k, n) => Math.max(0, Math.min(amount * ws[n] / sw, cap - P[k])));     // no ceiling on the total
    const tot = add.reduce((a, v) => a + v, 0), f = 1;
    cells.forEach((k, n) => { P[k] += add[n] * f; }); delta = tot * f;
  } else {
    cells.forEach((k, n) => { const v = Math.min(amount * ws[n] / sw, P[k]); P[k] -= v; delta -= v; });
  }
  S.pourSum += delta; strokeDelta += delta; strokePts++;
  S.pourTick = (S.pourTick || 0) + 1;     // a pile estimate computed before this is out of date
  stroke.touch(i0, i1, j0, j1);
  const st = S.level.settings;
  computePileRect(P, vol(), +st.pile_blur || 1.5, S.derived.pile, S.derived.tmp, i0, i1, j0, j1);
  app.view.invalidate("scrap");
}

// ---- move: press grabs the scrap under the brush, release lays it down under the brush; Shift while dragging keeps
// picking up along the way. The total is conserved (what cannot be laid down under the height cap spreads outward,
// and as a last resort goes back where it came from).
let carry = 0, taken = null;        // pieces in hand; cell -> pieces taken this stroke (float64)

function brushCells(x, z, R) {
  const { x0, z0 } = S.base, out = [];
  const i0 = Math.max(0, Math.floor(x - R - x0)), i1 = Math.min(N - 1, Math.ceil(x + R - x0));
  const j0 = Math.max(0, Math.floor(z - R - z0)), j1 = Math.min(N - 1, Math.ceil(z + R - z0));
  for (let j = j0; j <= j1; j++)
    for (let i = i0; i <= i1; i++) {
      const cx = x0 + i + 0.5, cz = z0 + j + 0.5;
      const w = brushWeight(Math.hypot(cx - x, cz - z), R, pb.falloff);
      if (w <= 0) continue;
      out.push([j * N + i, w]);
    }
  return { cells: out, rect: [i0, i1, j0, j1] };
}

function touchRect(r) {
  if (r[0] > r[1] || r[2] > r[3]) return;
  stroke.touch(...r);
  const st = S.level.settings;
  computePileRect(S.pour, vol(), +st.pile_blur || 1.5, S.derived.pile, S.derived.tmp, ...r);
  S.pourTick = (S.pourTick || 0) + 1;
  app.view.invalidate("scrap");
}

// take up to `amount` pieces (Infinity: everything, weighted by the brush falloff) from under the brush
function pickUp(x, z, amount) {
  const P = S.pour, { cells, rect } = brushCells(x, z, pb.radius);
  let avail = 0;
  for (const [k, w] of cells) avail += P[k] * w;
  if (avail <= 0) return;
  const f = Math.min(1, amount / avail);
  let got = 0;
  for (const [k, w] of cells) {
    const old = P[k];
    P[k] = Math.max(0, old - old * w * f);
    const d = old - P[k];                    // exact difference of the stored float32 values
    if (d > 0) { got += d; taken.set(k, (taken.get(k) || 0) + d); }
  }
  carry += got; S.pourSum -= got; S.pourCarry = carry;
  touchRect(rect);
  app.throttledPanel();
}

// lay `amount` pieces down under the brush at (x, z); returns what could not be placed
function layDown(x, z, amount) {
  const P = S.pour, cap = capPieces();
  let rem = amount, R = pb.radius;
  for (let grow = 0; grow < 6 && rem > 1e-9; grow++, R = R * 1.5 + 2) {
    const { cells, rect } = brushCells(x, z, R);
    for (let it = 0; it < 30 && rem > 1e-9; it++) {
      let sw = 0;
      for (const [k, w] of cells) if (P[k] < cap) sw += w;
      if (sw <= 0) break;
      let placed = 0;
      for (const [k, w] of cells) {
        if (P[k] >= cap) continue;
        const old = P[k];
        P[k] = Math.min(cap, old + rem * w / sw);
        placed += P[k] - old;
      }
      rem -= placed;
      if (placed <= 1e-9) break;
    }
    touchRect(rect);
  }
  return rem;
}

function finishMove(x, z) {
  let left = layDown(x, z, carry);
  if (left > 1e-9) {                        // no room anywhere near: the rest goes back where it was taken
    const P = S.pour, tot = [...taken.values()].reduce((a, v) => a + v, 0);
    let i0 = N, i1 = -1, j0 = N, j1 = -1;
    for (const [k, v] of taken) {
      const old = P[k]; P[k] = old + left * v / tot;
      const i = k % N, j = (k - i) / N; i0 = Math.min(i0, i); i1 = Math.max(i1, i); j0 = Math.min(j0, j); j1 = Math.max(j1, j);
    }
    touchRect([i0, i1, j0, j1]);
    toast("Not everything fit under the height cap there; the rest went back where it came from", false, 4000);
  }
  const moved = carry;
  carry = 0; taken = null; S.pourCarry = 0;
  recountPour();                            // exact total from the grid (float32 rounding is below a millionth of a piece)
  return moved;
}

function loop(ts) {
  if (!stroke) return;
  const dt = Math.min(0.05, (ts - t0) / 1000); t0 = ts;
  if (last && dt > 0) {
    if (pb.mode !== "move") dab(last.x, last.z, dt);
    else if (last.shift) pickUp(last.x, last.z, pb.rate * dt);
  }
  if (ts - statusAt > 100) { statusAt = ts; app.updateStatus(); }     // status bar text, ten times a second
  raf = requestAnimationFrame(loop);
}

function afterGrid() { scheduleAnalysis({ pour: true }); app.view.invalidate("scrap"); refresh(); }

function wholeGridCmd(label, fn) {
  const st = new GridStroke(label, () => S.pour, afterGrid);
  st.touch(0, N - 1, 0, N - 1);
  fn();
  const cmd = st.finish();
  if (cmd) history.push(cmd);
  afterGrid();
  runAnalysis();
}

// Take away the pieces placed beyond the budget, evenly in proportion to every cell's scrap (one undo step).
export function trimExcess() {
  runAnalysis();
  const P = S.pour, over = -economy().remaining;
  if (over <= 0.5) { toast("Nothing to trim"); return; }
  let sum = 0;
  for (let k = 0; k < N * N; k++) sum += P[k];
  if (sum <= over) return;
  const f = (sum - over) / sum;
  wholeGridCmd("Trim the extra scrap", () => { for (let k = 0; k < N * N; k++) P[k] *= f; });
  toast("Extra scrap trimmed");
}

// Spread the unplaced remainder: proportionally over the existing piles (respecting the height cap), or, with no
// piles, evenly over walkable ground. It leaves the player's start clear (SPAWN_CLEAR m around the spawn point), so an
// automatic spread never buries it; the brushes pour anywhere.
export const SPAWN_CLEAR = 3;
export const spawnPoint = () => startAt();
export function distributeRemainder() {
  runAnalysis();
  const P = S.pour, cap = capPieces(), b = spawnPoint(), { x0, z0 } = S.base, D = S.derived;
  const maxSlope = +S.level.settings.max_walk_slope || 45;
  let rem = economy().remaining;
  if (rem <= 0.5) { toast("Nothing left to distribute"); return; }
  const allowed = new Uint8Array(N * N);
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
    const k = j * N + i;
    if (Math.hypot(x0 + i + 0.5 - b.x, z0 + j + 0.5 - b.z) < SPAWN_CLEAR) continue;
    allowed[k] = 1;
  }
  wholeGridCmd("Distribute remainder", () => {
    for (let pass = 0; pass < 2 && rem > 0.5; pass++) {
      for (let it = 0; it < 40 && rem > 0.5; it++) {
        let sw = 0;
        for (let k = 0; k < N * N; k++) {
          if (!allowed[k] || P[k] >= cap) continue;
          if (pass === 0) { if (P[k] > 0) sw += P[k]; }
          else if (D.reach[k] && D.slope[k] <= maxSlope) sw += 1;
        }
        if (sw <= 0) break;
        let placed = 0;
        for (let k = 0; k < N * N; k++) {
          if (!allowed[k] || P[k] >= cap) continue;
          let w;
          if (pass === 0) { if (P[k] <= 0) continue; w = P[k]; }
          else { if (!(D.reach[k] && D.slope[k] <= maxSlope)) continue; w = 1; }
          const add = Math.min(rem * w / sw, cap - P[k]);
          P[k] += add; placed += add;
        }
        rem -= placed;
        if (placed < 1e-3) break;
      }
    }
  });
  const left = economy().remaining;
  toast(left > 0.5 ? `Distributed; ${fmt.int(left)} pieces still do not fit under the height cap` : "Remainder distributed");
}

export default {
  id: "pour", label: "Scrap pourer", key: "p",
  icon: '<path d="M5 4h9l-2 5H7z"/><path d="M9 9v3"/><path d="M3 20c2-4 5-6 9-6s7 2 9 6z"/><circle cx="9" cy="13.5" r=".6"/>',
  down(e) {
    if (e.button !== 0) return false;
    if (e.alt) { pb.mode = pb.mode === "pour" ? "erase" : "pour"; refresh(); }
    stroke = new GridStroke({ pour: "Pour scrap", erase: "Erase scrap", move: "Move scrap" }[pb.mode], () => S.pour, afterGrid);
    strokeDelta = 0; strokePts = 0;
    last = { x: e.x, z: e.z, shift: e.shift };
    t0 = performance.now();
    if (pb.mode === "move") {
      carry = 0; taken = new Map();
      pickUp(e.x, e.z, Infinity);
      if (carry <= 0) toast("No scrap under the brush to move", false, 2000);
    } else dab(e.x, e.z, 1 / 60);
    raf = requestAnimationFrame(loop);
    return true;
  },
  move(e) { if (stroke) last = { x: e.x, z: e.z, shift: e.shift }; },
  up(e) {
    if (!stroke) return;
    cancelAnimationFrame(raf);
    if (pb.mode === "move" && taken) { strokeDelta = finishMove(last ? last.x : e.x, last ? last.z : e.z); strokePts = 1; }
    const cmd = stroke.finish(); stroke = null; last = null;
    if (cmd) {
      const log = S.level.pour.strokes ||= [];
      const entry = { mode: pb.mode, radius: pb.radius, rate: pb.rate, dabs: strokePts, pieces: Math.round(strokeDelta) };
      log.push(entry); if (log.length > 500) log.shift();
      const undo = cmd.undo, redo = cmd.redo;
      cmd.undo = () => { undo(); const i = log.lastIndexOf(entry); if (i >= 0) log.splice(i, 1); };
      cmd.redo = () => { redo(); log.push(entry); };
      history.push(cmd);
    }
    afterGrid();
  },
  onKey(e) {
    if (e.key === "[" || e.key === "]") { pb.radius = Math.min(80, Math.max(1, pb.radius * (e.key === "]" ? 1.2 : 1 / 1.2))); refresh(); return true; }
    if (e.key.toLowerCase() === "x" && !e.ctrlKey && !stroke) { pb.mode = { pour: "erase", erase: "move", move: "pour" }[pb.mode]; refresh(); return true; }
    return false;
  },
  keys() {
    return [["Drag", { pour: "pour scrap", erase: "erase scrap", move: "pick up, release to lay it down" }[pb.mode]],
      ...(pb.mode === "move" ? [["Shift+drag", "keep picking up"]] : []), ["X", "Pour, Erase, Move"], ["Alt+click", "Pour or Erase"], ["[ / ]", "brush radius"]];
  },
  draw(ctx, view) {
    drawBrush(ctx, view, pb.radius, pb.falloff, { pour: "#ff9a3d", erase: "#6fd3ff", move: "#7dff9b" }[pb.mode]);
    if (pb.mode === "move" && S.cursor && (carry > 0 || stroke)) {
      const [sx, sy] = view.toScreen(S.cursor.x, S.cursor.z), t = `carrying ${fmt.int(carry)} pcs`;
      ctx.font = "600 12px Inter, system-ui, sans-serif"; ctx.lineWidth = 3; ctx.strokeStyle = "rgba(0,0,0,0.85)"; ctx.fillStyle = "#7dff9b";
      const y = sy - pb.radius * S.view.scale - 10;
      ctx.strokeText(t, sx + 10, y); ctx.fillText(t, sx + 10, y);
    }
  },
  panel(body) {
    const e = economy();
    const pct = 100 * (e.budget - e.remaining) / e.budget;
    body.append(sub("Loose scrap poured", `the map has ${fmt.int(e.budget)}`));
    body.append(el("div", { class: "big" }, `${fmt.int(e.budget - e.remaining)}`, el("span", { class: "hint" }, ` / ${fmt.int(e.budget)}`)));
    body.append(el("div", { class: "meter" }, el("div", { style: `width:${Math.min(100, pct)}%` })));
    body.append(el("div", { class: "kv" },
      ...(e.remaining < -0.5 ? [el("span", {}, "Above the map's"), el("span", {}, fmt.int(-e.remaining))] : [el("span", {}, "Remaining"), el("span", {}, fmt.int(e.remaining))])));
    body.append(sub("Brush"));
    if (e.remaining <= 0.5 && pb.mode === "pour") body.append(el("div", { class: "hint" }, `Every one of the map's ${fmt.int(e.budget)} loose pieces is poured. Pouring more adds copies of the map's own pieces when the level is built.`));
    body.append(seg([["pour", "Pour", "Add pieces from the budget"], ["erase", "Erase", "Take pieces away (back into the budget)"], ["move", "Move", "Pick up the scrap under the brush and lay it down where you release"]], pb.mode, (v) => { pb.mode = v; refresh(); }));
    if (pb.mode === "move" && carry > 0) body.append(el("div", { class: "hint" }, el("b", {}, `Carrying ${fmt.int(carry)} pieces.`)));
    body.append(slider("Radius m", { min: 1, max: 80, step: 0.5, value: pb.radius, onInput: (v) => { pb.radius = v; } }));
    body.append(slider("Rate pcs/s", { min: 50, max: 20000, step: 50, value: pb.rate, onInput: (v) => { pb.rate = v; } }));
    body.append(slider("Falloff", { min: 0, max: 1, step: 0.01, value: pb.falloff, onInput: (v) => { pb.falloff = v; } }));
    const capRow = slider("Height cap m", {
      min: 1, max: 40, step: 0.5, value: S.level.pour.height_cap, get: () => S.level.pour.height_cap,
      onInput: (v) => { S.level.pour.height_cap = v; },
      onCommit: (v, before) => history.push(valueCmd("Pour height cap", null, (x) => { S.level.pour.height_cap = x; refresh(); }, before, v)),
    });
    body.append(capRow);
    body.append(sub("Actions"));
    body.append(el("div", { class: "row" },
      el("button", { class: "btn primary", onclick: distributeRemainder, title: "Spread the pieces not poured yet over the existing piles, or over walkable ground if there are none" }, "Distribute remainder"),
      el("button", { class: "btn", onclick: () => wholeGridCmd("Reset scrap to original", () => S.pour.set(S.base.scrap0)) }, "Original scrap"),
      el("button", { class: "btn danger", onclick: () => wholeGridCmd("Clear all scrap", () => S.pour.fill(0)) }, "Clear all")));
    body.append(details("pour", "Details", (box) => {
      let peak = 0, covered = 0;
      if (S.derived.pile) for (let k = 0; k < N * N; k++) { const v = S.derived.pile[k]; if (v > peak) peak = v; if (v > 0.3) covered++; }
      box.append(el("div", { class: "kv" },
        el("span", {}, "Not pourable"), el("span", {}, `${fmt.int(e.buildingPieces + e.safePieces)} (placed buildings and safes)`),
        el("span", {}, "Tallest pile"), el("span", {}, `${peak.toFixed(1)} m (est.)`),
        el("span", {}, "Area covered"), el("span", {}, `${fmt.int(covered)} m2`),
        el("span", {}, "Strokes logged"), el("span", {}, String((S.level.pour.strokes || []).length))));
    }, { status: "not pourable, piles, strokes" }));
    help("pour", [
      pb.mode === "move" ? "Press to pick up the scrap under the brush, drag, and release to lay it down there. Hold Shift while dragging to keep picking up along the way. The total does not change." : null,
      `Pile height is estimated from ${vol().toFixed(2)} m3 per piece (calibrated on the original piles, see settings), spread over ${S.level.settings.pile_blur} m. Scrap can be poured anywhere, the base included; Validation notes scrap at the player's start. X cycles Pour, Erase and Move, Alt+click switches between Pour and Erase, [ and ] change the radius.`,
    ]);
  },
};
