// SPDX-License-Identifier: GPL-3.0-or-later
// Moving the base: its place on the map and how far it is raised or lowered (level.json "base": {x, z, lift}). The
// base moves with the Select tool like a building (drag, arrow keys, the inspector), with undo. Its flat ground (the
// plateau) goes with it; the old place becomes ordinary ground. It does not turn.
import { S, emit, baseAt, baseLimits, startAt, BASE_ID, BASE_SAME_M } from "./state.js";
import { history } from "./history.js";
import { app, recompose, requestCompose } from "./app.js";
import { el, sub, numberField } from "./ui.js";

const clone = (v) => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)));
const clamp = (v, [lo, hi]) => Math.min(Math.max(v, lo), hi);
const refresh = () => document.dispatchEvent(new CustomEvent("panel-refresh"));

export function afterBaseChange(live = false) {
  live ? requestCompose() : recompose();
  emit("objects");
  app.view.request();
}

// Put the base at (x, z) with this lift, held within where it may go (the edge of the map, the heights the game can
// store) without a word: that is where the map ends. A value that is not a number keeps the current one. Stored only
// when it differs from where the game has it (the field is removed otherwise).
export function setBase(x, z, lift, live = false) {
  const b = S.base.meta.base, cur = baseAt(), L = baseLimits();
  if (!Number.isFinite(x)) x = cur.x;
  if (!Number.isFinite(z)) z = cur.z;
  if (!Number.isFinite(lift)) lift = cur.lift;
  x = clamp(x, L.x); z = clamp(z, L.z); lift = Math.round(clamp(lift, L.lift) * 100) / 100;
  if (lift < L.lift[0]) lift += 0.01; else if (lift > L.lift[1]) lift -= 0.01;       // rounding kept inside
  if (Math.abs(x - b.x) <= BASE_SAME_M) x = b.x;
  if (Math.abs(z - b.z) <= BASE_SAME_M) z = b.z;
  if (x === b.x && z === b.z && Math.abs(lift) <= BASE_SAME_M) delete S.level.base;
  else S.level.base = { x, z, lift };
  afterBaseChange(live);
}

export const baseSnapshot = () => clone(S.level.base);

// One undo step from the base as it was (a snapshot) to as it is now. Nothing when it did not change.
export function commitBase(before, label = "Move the base") {
  const after = baseSnapshot();
  if (JSON.stringify(before ?? null) === JSON.stringify(after ?? null)) return;
  const put = (v) => { if (v === undefined) delete S.level.base; else S.level.base = clone(v); afterBaseChange(); };
  history.push({ label, undo: () => put(before), redo: () => put(after) });
  afterBaseChange();
}

// Move by whole metres from where the drag started; the plateau is then a cell-exact copy of the shipped one.
export function dragBaseTo(x, z, start) {
  const b = S.base.meta.base;
  setBase(b.x + Math.round(x - b.x), b.z + Math.round(z - b.z), start.lift, true);
}

export function nudgeBase(dx, dz) {
  const before = baseSnapshot(), a = baseAt();
  setBase(a.x + dx, a.z + dz, a.lift);
  commitBase(before, "Nudge the base");
}

export function putBaseBack() {
  const before = baseSnapshot();
  delete S.level.base;
  commitBase(before, "Put the base back where the game has it");
}

// A short description for summaries: null when the base is where the game has it.
export function baseChangeText(a = baseAt()) {
  if (!a.changed) return null;
  const parts = [];
  if (a.moved) parts.push(`moved ${Math.hypot(a.dx, a.dz).toFixed(0)} m`);
  if (a.lift) parts.push(`${a.lift > 0 ? "raised" : "lowered"} ${Math.abs(a.lift).toFixed(1)} m`);
  return parts.join(", ");
}

// ---------------------------------------------------------------- the inspector
// Keeps the keyboard focus on the field that was edited when the panel is drawn again after the change.
function keepFocus(name) {
  setTimeout(() => {
    const box = document.getElementById("options-body");
    if (box && box.contains(document.activeElement) && document.activeElement !== box) return;
    const f = document.querySelector(`[data-base-field="${name}"]`);
    if (f) f.focus();
  }, 0);
}

export function basePanel(body) {
  const a = baseAt(), b = S.base.meta.base, L = baseLimits(), sp = startAt();
  body.append(el("div", { style: "display:flex;align-items:center;gap:8px;margin-bottom:6px" },
    el("span", { style: "width:10px;height:10px;border-radius:2px;background:#78ff8c" }),
    el("b", { style: "font-size:14px" }, "Base"),
    el("span", { class: "hint", style: "margin:0" }, "where the player starts"),
    a.changed ? el("span", { class: "tag moved", style: "margin-left:auto;font:10px var(--mono);color:var(--sel)" }, a.moved ? "MOVED" : a.lift > 0 ? "RAISED" : "LOWERED") : null));
  const edit = (name, fn) => (v) => {
    const before = baseSnapshot();
    fn(v);
    commitBase(before, name === "lift" ? "Raise or lower the base" : "Move the base");
    refresh(); keepFocus(name);
  };
  const field = (label, name, value, fn, attrs = {}) => {
    const f = numberField(label, value, edit(name, fn), attrs);
    f.input.dataset.baseField = name;
    return f;
  };
  body.append(field("X", "x", a.x.toFixed(2), (v) => setBase(v, a.z, a.lift), { min: L.x[0].toFixed(2), max: L.x[1].toFixed(2) }));
  body.append(field("Z", "z", a.z.toFixed(2), (v) => setBase(a.x, v, a.lift), { min: L.z[0].toFixed(2), max: L.z[1].toFixed(2) }));
  body.append(field("Raise or lower m", "lift", a.lift.toFixed(2), (v) => setBase(a.x, a.z, v), { min: L.lift[0].toFixed(2), max: L.lift[1].toFixed(2), step: 0.5 }));
  const kv = el("div", { class: "kv" });
  const row = (k, v) => kv.append(el("span", {}, k), el("span", {}, v));
  row("Where the game has it", `${b.x.toFixed(1)}, ${b.z.toFixed(1)}`);
  row("Moved by", a.moved ? `${Math.hypot(a.dx, a.dz).toFixed(1)} m` : "not moved");
  row("Raised by", a.lift ? `${a.lift.toFixed(2)} m` : "not raised or lowered");
  row("Player start", `${sp.x.toFixed(1)}, ${sp.z.toFixed(1)}`);
  if (S.H) {
    const { x0, z0 } = S.base, i = Math.floor(a.x - x0), j = Math.floor(a.z - z0);
    if (i >= 0 && j >= 0 && i < 600 && j < 600) row("Ground at the centre", `${S.H[j * 600 + i].toFixed(1)} m`);
  }
  body.append(kv);
  body.append(el("div", { class: "row" },
    el("button", { class: "btn", disabled: a.changed ? null : true, title: "Move the base back to where the game has it, at its own height (one undo step)", onclick: () => { putBaseBack(); refresh(); } },
      "Put back where the game has it")));
  body.append(sub("Moving the base"));
  body.append(el("div", { class: "hint" },
    `Drag the base to move it, or use the arrow keys (Shift moves 10 m). Its flat ground goes with it, and the old place becomes ordinary ground. ` +
    `The player starts at the base, so the start moves with it. The base stays on the map: its centre keeps ${L.r} m from the edge ` +
    `(x ${L.x[0].toFixed(1)} to ${L.x[1].toFixed(1)}, z ${L.z[0].toFixed(1)} to ${L.z[1].toFixed(1)}). It does not turn.`));
}

export { BASE_ID };
