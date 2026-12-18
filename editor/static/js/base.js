// SPDX-License-Identifier: GPL-3.0-or-later
// Moving the base: its place on the map, how far it is raised or lowered, and how wide its ground blends into the
// level's (level.json "base": {x, z, lift, feather}). The
// base moves with the Select tool like a building (drag, arrow keys, the inspector), with undo. Its flat ground (the
// plateau) goes with it; the old place becomes ordinary ground. It does not turn.
import { S, emit, baseAt, baseLimits, startAt, BASE_ID, BASE_SAME_M } from "./state.js";
import { BASE_FEATHER_RANGE } from "./compose.js";
import { history } from "./history.js";
import { app, select, recompose, requestCompose } from "./app.js";
import { el, sub, numberField, details, help, objectHead } from "./ui.js";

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
// when it differs from where the game has it (the field is removed otherwise). The base's own Feather stays as it is.
export function setBase(x, z, lift, live = false) {
  storeBase(x, z, lift, baseAt().ownFeather ? baseAt().feather : null, live);
}

// The width of the blend round the base's flat ground, in metres; null (or the game data's own width): as the game
// data has it, and nothing is stored. The caller checks the range (BASE_FEATHER_RANGE).
export function setBaseFeather(feather) {
  const a = baseAt(), b = S.base.meta.base;
  if (feather != null && Math.abs(feather - (b.plateau_outer - b.plateau_inner)) <= BASE_SAME_M) feather = null;
  storeBase(a.x, a.z, a.lift, feather, false);
}

function storeBase(x, z, lift, feather, live) {
  const b = S.base.meta.base, cur = baseAt(), L = baseLimits();
  if (!Number.isFinite(x)) x = cur.x;
  if (!Number.isFinite(z)) z = cur.z;
  if (!Number.isFinite(lift)) lift = cur.lift;
  x = clamp(x, L.x); z = clamp(z, L.z); lift = Math.round(clamp(lift, L.lift) * 100) / 100;
  if (lift < L.lift[0]) lift += 0.01; else if (lift > L.lift[1]) lift -= 0.01;       // rounding kept inside
  if (Math.abs(x - b.x) <= BASE_SAME_M) x = b.x;
  if (Math.abs(z - b.z) <= BASE_SAME_M) z = b.z;
  if (x === b.x && z === b.z && Math.abs(lift) <= BASE_SAME_M && feather == null) delete S.level.base;
  else S.level.base = feather == null ? { x, z, lift } : { x, z, lift, feather };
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
  const before = baseSnapshot(), b = S.base.meta.base;
  setBase(b.x, b.z, 0);                                  // (its Feather is not part of where it is: it stays)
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

// The texts under the base's Feather field (the range is the editor's own choice).
export const FEATHER_NOTE = (own) => `How far the base's flat ground blends into the ground round it: ${BASE_FEATHER_RANGE[0]} to ${BASE_FEATHER_RANGE[1]} m. The game's own map has ${own} m.`;
export const FEATHER_BAD = `Not changed: Feather must be a number from ${BASE_FEATHER_RANGE[0]} to ${BASE_FEATHER_RANGE[1]} m.`;

export function basePanel(body) {
  const a = baseAt(), b = S.base.meta.base, L = baseLimits(), sp = startAt();
  body.append(objectHead({ color: "#78ff8c", name: "Base", kind: "where the player starts",
    tag: a.changed ? (a.moved ? "MOVED" : a.lift > 0 ? "RAISED" : "LOWERED") : null, onClose: () => select(null) }));
  const edit = (name, fn) => (v) => {
    const before = baseSnapshot();
    fn(v);
    commitBase(before, name === "lift" ? "Raise or lower the base" : name === "feather" ? "Base feather" : "Move the base");
    refresh(); keepFocus(name);
  };
  const field = (label, name, value, fn, attrs = {}) => {
    const f = numberField(label, value, edit(name, fn), { ...attrs, "data-fkey": `num:base-${name}` });
    f.input.dataset.baseField = name;
    return f;
  };
  body.append(el("div", { class: "row" },
    el("button", { class: "btn", disabled: a.changed ? null : true, title: "Move the base back to where the game has it, at its own height (one undo step)", onclick: () => { putBaseBack(); refresh(); } },
      "Put back where the game has it")));
  help("obj-base", [
    `Drag the base to move it, or use the arrow keys (Shift moves 10 m). Its flat ground goes with it, and the old place becomes ordinary ground. ` +
    `The player starts at the base, so the start moves with it. The base stays on the map: its centre keeps ${L.r} m from the edge ` +
    `(x ${L.x[0].toFixed(1)} to ${L.x[1].toFixed(1)}, z ${L.z[0].toFixed(1)} to ${L.z[1].toFixed(1)}). It does not turn.`]);
  body.append(details("object", "Details", (box) => {
    box.append(sub("Position"));
    box.append(el("div", { class: "fields two" },
      field("X", "x", a.x.toFixed(2), (v) => setBase(v, a.z, a.lift), { min: L.x[0].toFixed(2), max: L.x[1].toFixed(2) }),
      field("Z", "z", a.z.toFixed(2), (v) => setBase(a.x, v, a.lift), { min: L.z[0].toFixed(2), max: L.z[1].toFixed(2) })));
    box.append(field("Raise or lower m", "lift", a.lift.toFixed(2), (v) => setBase(a.x, a.z, v), { min: L.lift[0].toFixed(2), max: L.lift[1].toFixed(2), step: 0.5 }));
    // Feather: how wide the base's flat ground blends into the level's. A value outside the editor's range is not
    // taken: the line under the field says so (the same line, so nothing moves), and the field keeps the focus.
    box.append(sub("Ground"));
    const [fLo, fHi] = BASE_FEATHER_RANGE, own = b.plateau_outer - b.plateau_inner;
    const fNote = el("div", { class: "hint", "data-base-feather-note": "", "aria-live": "polite" }, FEATHER_NOTE(own));
    const taken = edit("feather", setBaseFeather);
    const fField = numberField("Feather m", +a.feather.toFixed(2), (v) => {
      if (v < fLo || v > fHi) {                          // refused: said here, the value stays in the field to correct
        fNote.style.minHeight = fNote.offsetHeight + "px";
        fNote.textContent = FEATHER_BAD; fNote.classList.add("bad"); fField.input.setAttribute("aria-invalid", "true");
        return;
      }
      taken(v);
    }, { min: fLo, max: fHi, step: 1, "data-fkey": "num:base-feather" });
    fField.input.dataset.baseField = "feather";
    box.append(fField, fNote);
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
    box.append(kv);
  }, { status: "position" }));
}

export { BASE_ID };
