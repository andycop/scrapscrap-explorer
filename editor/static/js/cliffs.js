// SPDX-License-Identifier: GPL-3.0-or-later
// The Cliffs layer: the original map's cliff lines (base meta "cliffs"), coloured by what the level's last build did
// with each one (build stats "cliffs": kept, moved with the ground, or removed; builds made before cliffs were
// removed sank them instead, "sunk"). Hovering a line shows what
// it is; clicking pins that note until the next click on the map.
import { S } from "./state.js";
import { api } from "./api.js";
import { el } from "./ui.js";

export const CLIFF_STYLE = {
  none: { color: "#d7a6ff", label: "cliff line of the original map" },
  kept: { color: "#6fdc8c", label: "kept" },
  moved_with_ground: { color: "#8fc3ff", label: "moved with the ground" },
  removed: { color: "#ff6fae", label: "removed", dash: [6, 4] },
  sunk: { color: "#ff6fae", label: "sunk out of sight (an older build)", dash: [6, 4] },
};

// what the last build did with each cliff: null until known, then { built_at, up_to_date, rows: Map name -> row | null }
export const cliffState = { build: null, gen: 0, hover: null, pinned: null };

let prepared = null;             // per cliff: bounding box and the nearest point to the spawn point
function prep() {
  if (prepared && prepared.meta === S.base.meta) return prepared.list;
  const sp = S.base.meta.spawn || { x: S.base.meta.base.x, z: S.base.meta.base.z };
  const list = (S.base.meta.cliffs || []).map((c) => {
    let x0 = Infinity, x1 = -Infinity, z0 = Infinity, z1 = -Infinity;
    for (const [x, z] of c.points) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (z < z0) z0 = z; if (z > z1) z1 = z; }
    const near = nearestOn(c, sp.x, sp.z);
    return { c, box: [x0, x1, z0, z1], near };
  });
  prepared = { meta: S.base.meta, list };
  return list;
}

function segs(c, fn) {
  const p = c.points, n = p.length;
  for (let k = 0; k + 1 < n; k++) fn(p[k], p[k + 1]);
  if (c.closed && n > 2) fn(p[n - 1], p[0]);
}
function nearestOn(c, x, z) {
  let best = { d: Infinity, x: 0, z: 0 };
  segs(c, (a, b) => {
    const dx = b[0] - a[0], dz = b[1] - a[1], L = dx * dx + dz * dz;
    const t = L > 0 ? Math.max(0, Math.min(1, ((x - a[0]) * dx + (z - a[1]) * dz) / L)) : 0;
    const px = a[0] + t * dx, pz = a[1] + t * dz, d = Math.hypot(x - px, z - pz);
    if (d < best.d) best = { d, x: px, z: pz };
  });
  return best;
}

export function cliffAction(c) {
  const b = cliffState.build;
  if (!b || !b.rows) return "none";
  const r = b.rows.get(c.name);
  return r && CLIFF_STYLE[r.action] ? r.action : "none";
}

export async function loadCliffBuild(name, view) {
  let r = null;
  try { r = await api.buildCliffs(name); } catch (_) { /* no record: the lines show uncoloured */ }
  if (name !== S.name) return;
  cliffState.build = r ? { built_at: r.built_at, up_to_date: r.up_to_date, rows: r.cliffs ? new Map(r.cliffs.map((x) => [x.name, x])) : null } : null;
  cliffState.gen++;
  if (view) view.request();
}

// ---- drawing (called with the view; the full set goes into the cached layer under the roads)
function path(view, c) {
  const ctx = view.ctx;
  ctx.beginPath();
  c.points.forEach(([x, z], k) => { const [sx, sy] = view.toScreen(x, z); if (k) ctx.lineTo(sx, sy); else ctx.moveTo(sx, sy); });
  if (c.closed) ctx.closePath();
}
function onScreen(view, box) {
  const [ax, ay] = view.toScreen(box[0], box[3]), [bx, by] = view.toScreen(box[1], box[2]);
  return bx > -10 && by > -10 && ax < view.w + 10 && ay < view.h + 10;
}

export function drawCliffs(view) {
  const ctx = view.ctx;
  ctx.save(); ctx.globalAlpha = view.layers.cliffs.opacity; ctx.lineJoin = "round"; ctx.lineCap = "round";
  for (const { c, box } of prep()) {
    if (!onScreen(view, box)) continue;
    const st = CLIFF_STYLE[cliffAction(c)];
    path(view, c);
    ctx.setLineDash([]); ctx.strokeStyle = "rgba(0,0,0,0.6)"; ctx.lineWidth = 3.5; ctx.stroke();
    ctx.setLineDash(st.dash || []); ctx.strokeStyle = st.color; ctx.lineWidth = 1.8; ctx.stroke();
  }
  ctx.restore();
}

// the hovered or pinned cliff, drawn live on top, with its note placed next to it
export function drawCliffFocus(view) {
  const f = cliffState.pinned || cliffState.hover, tip = tipEl();
  if (!f || !view.layers.cliffs.on) { tip.hidden = true; return; }
  const ctx = view.ctx, st = CLIFF_STYLE[cliffAction(f.c)];
  ctx.save(); ctx.lineJoin = "round"; ctx.lineCap = "round";
  path(view, f.c);
  ctx.strokeStyle = "rgba(0,0,0,0.75)"; ctx.lineWidth = 6; ctx.stroke();
  ctx.setLineDash(st.dash || []); ctx.strokeStyle = st.color; ctx.lineWidth = 3.2; ctx.stroke();
  ctx.restore();
  const [sx, sy] = view.toScreen(f.x, f.z);
  if (tip.dataset.name !== f.c.name || tip.dataset.gen !== String(cliffState.gen)) {
    tip.replaceChildren(...describe(f.c).map((t, k) => el("div", k ? {} : { class: "t" }, t)));
    tip.dataset.name = f.c.name; tip.dataset.gen = String(cliffState.gen);
  }
  tip.hidden = false;
  const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = `${Math.max(4, Math.min(view.w - w - 4, sx + 14))}px`;
  tip.style.top = `${Math.max(4, Math.min(view.h - h - 4, sy + 14))}px`;
}

function tipEl() {
  let t = document.getElementById("cliff-tip");
  if (!t) {
    t = el("div", { id: "cliff-tip", class: "cliff-tip" });
    t.hidden = true;
    document.getElementById("hud").parentElement.append(t);
  }
  return t;
}

const DIRS = ["up", "up and right", "right", "down and right", "down", "down and left", "left", "up and left"];
export function describe(c) {
  const near = prep().find((q) => q.c === c).near, sp = S.base.meta.spawn || S.base.meta.base;
  const ang = Math.atan2(near.x - sp.x, near.z - sp.z);           // 0 = +z = up on the map
  const dir = DIRS[((Math.round(ang / (Math.PI / 4)) % 8) + 8) % 8];
  const lines = [c.name,
    `${Math.round(near.d)} m from the spawn point (its nearest part), ${dir} on the map`,
    `about ${Math.max(0, Math.round(c.top - c.bottom))} m high and ${Math.round(c.length)} m long${c.closed ? ", a closed loop" : ""}`];
  const b = cliffState.build;
  if (!b || !b.built_at) lines.push("Not built yet: build the level to see whether it keeps this cliff.");
  else if (!b.rows) lines.push("The last build did not record its cliffs: build again to see what it does with this one.");
  else {
    const r = b.rows.get(c.name), a = r && r.action;
    lines.push(a === "kept" ? "Last build: kept where it was."
      : a === "moved_with_ground" ? `Last build: moved with the ground (${r.dy > 0 ? "up" : "down"} ${Math.abs(r.dy).toFixed(1)} m).`
        : a === "removed" ? "Last build: removed, because the ground here changed."
        : a === "sunk" ? "Last build: sunk out of sight, because the ground here changed (an older build; a new build removes it)."
          : "Last build: no record for this cliff.");
    if (!b.up_to_date) lines.push("The level has changed since that build.");
  }
  return lines;
}

// the cliff under a screen point, within a few pixels of its line, or null
export function hitCliff(view, sx, sy) {
  if (!view.layers.cliffs.on || !S.base.meta.cliffs) return null;
  const [x, z] = view.toWorld(sx, sy), tol = 7 / S.view.scale;
  let best = null;
  for (const { c, box } of prep()) {
    if (x < box[0] - tol || x > box[1] + tol || z < box[2] - tol || z > box[3] + tol) continue;
    const n = nearestOn(c, x, z);
    if (n.d <= tol && (!best || n.d < best.d)) best = { c, x: n.x, z: n.z, d: n.d };
  }
  return best;
}

// the legend under the layer's row in the Layers panel
export function cliffLegend() {
  const b = cliffState.build, cl = S.base.meta.cliffs || [];
  const item = (key, n) => el("div", { class: "lg" }, el("span", { class: "sw" + (CLIFF_STYLE[key].dash ? " dash" : ""), style: `--c:${CLIFF_STYLE[key].color}` }),
    `${CLIFF_STYLE[key].label}${n === undefined ? "" : ` (${n})`}`);
  const box = el("div", { class: "cliff-legend" });
  if (!b || !b.rows) {
    box.append(item("none"), el("div", { class: "hint" }, !b || !b.built_at
      ? "Build the level to see which cliffs it keeps."
      : "The last build did not record its cliffs: build again to see which it keeps."));
  } else {
    const count = { kept: 0, moved_with_ground: 0, removed: 0, sunk: 0, none: 0 };
    for (const c of cl) count[cliffAction(c)]++;
    for (const k of ["kept", "moved_with_ground", "removed"]) box.append(item(k, count[k]));
    if (count.sunk) box.append(item("sunk", count.sunk));
    if (count.none) box.append(item("none", count.none));
    box.append(el("div", { class: "hint" }, `From the last build${b.up_to_date ? "" : " (the level has changed since)"}. Hover over a line for details.`));
  }
  return box;
}
