// SPDX-License-Identifier: GPL-3.0-or-later
// Drag a placed object off the map to remove it: onto the side column, or onto the bin at the map's bottom right,
// which shows only while an object is being dragged. Both name the action in words: PUT AWAY for the five fixed kinds,
// DELETE for an added crane (objmenu.js removeKind); dragging the base, the bin says it cannot be put away and never
// lights. Only the pointer itself counts, not the object's outline. select.js asks hit() on every move of a drag and
// does the removing on release (one undo step, no question: Ctrl+Z brings it back).
import { S, BASE_ID } from "./state.js";
import { removeKind } from "./objmenu.js";

const viewport = document.getElementById("viewport"), side = document.getElementById("side");
const TRAY = '<path d="M4 13h4l1.5 3h5L16 13h4v6H4z"/><path d="M12 4v8M8.5 8.5 12 12l3.5-3.5"/>';
const BIN = '<path d="M5 7h14M10 7V4.5h4V7M7 7l1 13h8l1-13M10.5 10.5v6M13.5 10.5v6"/>';
let st = null;          // { id, kind: "put away" | "delete" | null, bin, cover, hot: "side" | "bin" | null }

const icon = (k) => `<svg viewBox="0 0 24 24" aria-hidden="true">${k === "delete" ? BIN : TRAY}</svg>`;
function words(id, kind) {
  if (id === BASE_ID) return ["Stays on the map", "The base cannot be put away"];
  const name = S.base.objById.get(id).name;
  return kind === "delete" ? ["Delete", `${name} is deleted`] : ["Put away", `${name} goes back to Unplaced`];
}
function fill(box, id, kind, title) {
  const [t, line] = words(id, kind);
  box.innerHTML = kind ? icon(kind) : "";
  const tx = document.createElement("div"); tx.className = "dt-words";
  const b = document.createElement("b"); b.textContent = title ? (kind ? `Drop to ${t.toLowerCase()}` : t) : t;
  const s = document.createElement("span"); s.textContent = line;
  tx.append(b, s); box.append(tx);
}

// A drag of a placed object (or the base) has started moving.
export function showTargets(id) {
  if (st && st.id === id) return;
  hideTargets();
  const kind = removeKind(id);
  const bin = document.createElement("div");
  bin.className = "droptarget bin" + (kind ? "" : " cannot");
  bin.setAttribute("aria-hidden", "true");
  fill(bin, id, kind, false);
  viewport.append(bin);
  const cover = document.createElement("div");
  cover.className = "droptarget cover" + (kind ? "" : " cannot");
  cover.setAttribute("aria-hidden", "true");
  fill(cover, id, kind, true);
  side.append(cover);
  side.classList.add("drop-ready");
  st = { id, kind, bin, cover, hot: null };
}

// Where the pointer (window x, y) is: "side", "bin" or null; the target under it lights up when the object can go.
export function hit(x, y) {
  if (!st) return null;
  const inside = (e) => { const r = e.getBoundingClientRect(); return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom; };
  const at = inside(st.bin) ? "bin" : inside(side) ? "side" : null;
  const hot = st.kind ? at : null;
  if (hot !== st.hot) {
    st.hot = hot;
    st.bin.classList.toggle("hot", hot === "bin");
    side.classList.toggle("drop-hot", hot === "side");
  }
  side.classList.toggle("drop-over", at === "side");
  st.at = at;
  return hot;
}

export function hideTargets() {
  if (!st) return;
  st.bin.remove(); st.cover.remove();
  side.classList.remove("drop-ready", "drop-hot", "drop-over");
  st = null;
}

export const targetsShown = () => !!st;
// What the pointer was last over: the target that would take the object ("side", "bin"), or with lit false, a
// target that is under the pointer but does not take it (the base).
export const lastOver = () => (st ? { at: st.at || null, lit: !!st.hot } : { at: null, lit: false });
