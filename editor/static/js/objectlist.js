// SPDX-License-Identifier: GPL-3.0-or-later
// The Objects tab of the side column: one list of the objects of the five kinds (the base is not listed: it cannot be
// put away), with a name filter, UNPLACED / PLACED / ALL and a toggle per kind. It shows UNPLACED while anything is
// unplaced, so the list empties as the objects are placed, unless the maker chose a view.
// An unplaced row is placed by dragging it onto the map, or by clicking it and then the map ("Place where it was" and
// "Middle of the view" while it is armed, the keyboard's way); a placed row selects its object.
// main.js renderPanel draws the tab again on events; what the maker set (filter, view, kinds, folded groups) lives
// here, and objectsSame() lets an analysis refresh that changed nothing in the list leave the list as it is.
import { S, isMoved, isUnplaced, KIND_INFO, OBJ_KINDS } from "./state.js";
import { select, setTool } from "./app.js";
import { placeObject } from "./objects.js";
import { baseChangeText } from "./base.js";
import { el, sub, details, help } from "./ui.js";
import { kindIcon } from "./icons.js";
import { holdTab, showFirst, showTab } from "./sidetabs.js";
import { adding, armPlace, armAddCrane, padAll, DRAG_TYPE, kindHints } from "./tools/select.js";
import { openObjectMenu, openedJustNow } from "./objmenu.js";

// view: null (UNPLACED while anything is unplaced, else ALL) or the maker's choice; kinds: empty = every kind
export const list = { view: null, kinds: new Set(), filter: "", fold: {} };
let filterInput = null, lastKey = null;

// The palettes 1 to 5 (and the keys): the list filtered to that kind.
export function showKind(kind) {
  list.kinds = new Set([kind]);
  lastKey = null;
  showTab("objects");
}

// The select tools serve these lists: clicking the map places or selects only with one of them in hand. A palette
// for another kind still places (its click on the map places first), but shows only its own kind when selecting.
const toSelect = (kind, forPlacing) => {
  if (S.tool === "select" || S.tool === `kind-${kind}` || (forPlacing && S.tool.startsWith("kind-"))) return;
  holdTab(() => setTool("select"));
};
function arm(id) {                    // click, then click the map: armed with a select tool, the tab stays in view
  if (id) toSelect(S.base.objById.get(id).kind, true);
  armPlace(id);
}
const placeAt = (id, x, z) => { armPlace(null); holdTab(() => placeObject(id, x, z)); };
// A placed object's row: select it on the map and show its panel in the first tab.
function pick(o) {
  toSelect(o.kind, false);
  select(o.id, { center: true });
  showFirst();
}

// Each object's worst problem (error or warning), by id, for the mark in front of its name.
export function issueLevels() {
  const issues = new Map();
  for (const is of S.derived.issues || []) if (is.id && is.level !== "info") issues.set(is.id, issues.get(is.id) === "error" ? "error" : is.level);
  return issues;
}

const objectsOf = () => S.base.meta.objects.filter((o) => OBJ_KINDS.includes(o.kind));
export const anyUnplaced = () => objectsOf().some((o) => isUnplaced(o.id));
export const currentView = () => list.view || (anyUnplaced() ? "unplaced" : "all");
const inView = (o, view) => view === "all" || (view === "unplaced") === isUnplaced(o.id);
const nameOk = (o) => !list.filter || o.name.toLowerCase().includes(list.filter.toLowerCase());
const kindOk = (o) => !list.kinds.size || list.kinds.has(o.kind);

// What the list shows depends on these only; an analysis refresh with the same key leaves the list alone.
function key() {
  const lv = issueLevels();
  return JSON.stringify([currentView(), [...list.kinds], list.filter, list.fold, adding.place, adding.crane, S.selection, S.tool,
    objectsOf().map((o) => `${o.id}${isUnplaced(o.id) ? "u" : ""}${lv.get(o.id) || ""}${isMoved(o.id) ? "m" : ""}`).join(",")]);
}
export const objectsSame = () => key() === lastKey;

export function objectsPanel(body) {
  lastKey = key();
  const view = currentView(), all = objectsOf(), lv = issueLevels();
  const head = el("div", { class: "ol-head" });
  head.append(filterBox());
  // UNPLACED / PLACED / ALL, counted with the name and kind filters
  const n = (v) => all.filter((o) => inView(o, v) && nameOk(o) && kindOk(o)).length;
  const seg = el("div", { class: "ol-seg", role: "group", "aria-label": "Which objects" });
  for (const [v, label, tip] of [["unplaced", "Unplaced", "Objects not on the map (left out of the level)"], ["placed", "Placed", "Objects on the map"], ["all", "All", "Every object"]])
    seg.append(el("button", { type: "button", class: view === v ? "on" : null, "aria-pressed": String(view === v), title: tip, "data-fkey": `olv:${v}`,
      onclick: () => { list.view = v; redraw(); } }, `${label} `, el("b", {}, String(n(v)))));
  head.append(seg);
  // ALL plus one toggle per kind with its count (in the view, with the name filter)
  const kf = el("div", { class: "ol-kinds", role: "group", "aria-label": "Kinds" });
  kf.append(el("button", { type: "button", class: "ol-k all" + (list.kinds.size ? "" : " on"), "aria-pressed": String(!list.kinds.size), title: "Every kind", "data-fkey": "olk:all",
    onclick: () => { list.kinds.clear(); redraw(); } }, "All"));
  for (const kind of OBJ_KINDS) {
    const c = all.filter((o) => o.kind === kind && inView(o, view) && nameOk(o)).length, on = list.kinds.has(kind);
    const b = el("button", { type: "button", class: "ol-k" + (on ? " on" : "") + (c ? "" : " none"), "aria-pressed": String(on), "data-kind": kind, "data-fkey": `olk:${kind}`,
      title: `${KIND_INFO[kind].label}: ${c}. Click to show or hide them`, "aria-label": `${KIND_INFO[kind].label}, ${c}`,
      onclick: () => { if (on) list.kinds.delete(kind); else list.kinds.add(kind); redraw(); } }, kindIcon(kind), el("span", {}, String(c)));
    kindButton(b, kind);
    kf.append(b);
  }
  head.append(kf);
  body.append(head);
  armedBox(body);

  // the rows, grouped by kind
  const kinds = OBJ_KINDS.filter((k) => !list.kinds.size || list.kinds.has(k));
  let shown = 0;
  for (const kind of kinds) {
    const rows = all.filter((o) => o.kind === kind && inView(o, view) && nameOk(o));
    const extra = groupExtra(kind, view);
    if (!rows.length && !extra) continue;
    shown += rows.length;
    const open = list.fold[kind] ?? (kinds.length === 1 || !!list.filter || rows.length <= 20 || (!!adding.place && S.base.objById.get(adding.place).kind === kind));
    const g = el("div", { class: "ol-grp", "data-kind": kind });
    const gid = `olg-${kind}`;
    g.append(el("button", { type: "button", class: "ol-gh", "aria-expanded": String(open), "aria-controls": gid, "data-fkey": `olg:${kind}`,
      onclick: () => { list.fold[kind] = !open; redraw(); } },
    el("span", { class: "ol-mark", "aria-hidden": "true" }, open ? "-" : "+"), kindIcon(kind), el("span", { class: "ol-gn" }, KIND_INFO[kind].label), el("span", { class: "ol-n" }, String(rows.length))));
    if (open) {
      const box = el("div", { class: "ol-rows", id: gid });
      for (const o of rows) box.append(row(o, view, lv));
      if (extra) box.append(extra);
      g.append(box);
    }
    body.append(g);
  }
  if (!shown && !body.querySelector(".ol-grp")) body.append(el("p", { class: "ol-empty" },
    list.filter || list.kinds.size ? "Nothing here matches." : view === "unplaced" ? "Everything is placed." : view === "placed" ? "Nothing is placed yet." : "No objects."));

  // a kind's own buttons when only that kind shows
  if (list.kinds.size === 1) kindButtons(body, [...list.kinds][0], true);
  const g = el("div", { class: "kv" });
  for (const kind of OBJ_KINDS) {
    const of = all.filter((o) => o.kind === kind), on = of.filter((o) => !isUnplaced(o.id));
    const moved = on.filter((o) => isMoved(o.id)).length, away = of.length - on.length;
    g.append(el("span", {}, KIND_INFO[kind].label), el("span", {}, `${on.length} placed${away ? `, ${away} unplaced` : ""}, ${moved} moved`));
  }
  g.append(el("span", {}, "Base"), el("span", {}, baseChangeText() || "where the game has it"));
  body.append(details("objects", "Details", (box) => box.append(sub("Objects"), g), { status: "counts per kind" }));
  help("objects", [
    "Unplaced objects are not on the map and are left out of the level. Drag one onto the map, or click it and then the map. Placed objects leave the Unplaced list.",
    "Placed objects: click one to select it on the map and show its panel. The kind buttons show or hide a kind; keys 1 to 5 show one kind.",
    ...(list.kinds.size === 1 ? kindHints([...list.kinds][0]) : []),
  ]);
}

const redraw = () => document.dispatchEvent(new CustomEvent("panel-refresh"));

// The name filter keeps its element (and so its caret) through redraws.
function filterBox() {
  if (!filterInput) {
    filterInput = el("input", { type: "search", class: "ol-filter", placeholder: "Filter by name", "aria-label": "Filter the objects by name", "data-fkey": "olfilter", spellcheck: "false" });
    filterInput.addEventListener("input", () => { list.filter = filterInput.value; redraw(); });
    filterInput.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.stopPropagation(); if (filterInput.value) { filterInput.value = ""; list.filter = ""; redraw(); } else filterInput.blur(); }
    });
  }
  if (filterInput.value !== list.filter) filterInput.value = list.filter;
  return filterInput;
}

// Hooks for the kind buttons and the crane group, filled in by the picker (tasks 11, 12).
export const listHooks = { kindButton: null, groupExtra: null };
function kindButton(b, kind) { if (listHooks.kindButton) listHooks.kindButton(b, kind); }
function groupExtra(kind, view) { return listHooks.groupExtra ? listHooks.groupExtra(kind, view) : null; }

// One object's row. Unplaced: a grip, drag it onto the map or click it, then the map. Placed: click to select.
function row(o, view, lv) {
  const away = isUnplaced(o.id), level = lv.get(o.id);
  const cov = S.derived.cover && S.derived.cover[o.id];
  const fig = o.kind === "building" ? `${o.pieces} pcs` : cov !== undefined ? `cover ${cov.toFixed(1)} m` : "";
  const what = away ? "Unplaced: drag it onto the map, or click it and then the map" : "Click to select it on the map";
  const r = el("div", { class: "ol-row" + (away ? " away" : "") + (o.id === S.selection || o.id === adding.place ? " sel" : ""), role: "button", tabindex: "0", "data-id": o.id,
    title: `${o.name}${fig ? ` (${fig})` : ""}. ${what}${level ? `. ${level === "error" ? "Has an error" : "Has a warning"}` : ""}`,
    "aria-label": `${o.name}${away ? ", unplaced" : ""}${o.added ? ", added" : ""}${level ? `, ${level}` : ""}`, "data-fkey": `olr:${o.id}` },
  away ? el("span", { class: "ol-grip", "aria-hidden": "true" }, "⋮⋮") : null,
  kindIcon(o.kind),
  el("span", { class: "ol-nm" }, o.name),
  level ? el("span", { class: `ol-dot ${level}`, "aria-hidden": "true" }, level === "error" ? "●" : "▲") : null,
  o.added ? el("span", { class: "ol-tag" }, "added") : null,
  away && view === "all" ? el("span", { class: "ol-small" }, "unplaced") : null);
  const act = () => { if (away) arm(adding.place === o.id ? null : o.id); else pick(o); };
  r.addEventListener("click", act);
  r.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); act(); }
    else if (e.key === "ContextMenu" || (e.key === "F10" && e.shiftKey)) { const b = r.getBoundingClientRect(); openObjectMenu(o.id, b.left + 24, b.bottom, r.dataset.fkey); }
  });
  // its menu (right-click; the keys above): the row's object, the same items as on the map
  r.addEventListener("contextmenu", (e) => {
    e.preventDefault();
    if (!openedJustNow()) openObjectMenu(o.id, e.clientX + 2, e.clientY + 2, r.dataset.fkey);
  });
  if (away) {
    r.draggable = true;
    r.addEventListener("dragstart", (ev) => { ev.dataTransfer.setData(DRAG_TYPE, o.id); ev.dataTransfer.effectAllowed = "move"; });
  }
  return r;
}

// While an unplaced object is armed (or a new crane): what the next click on the map does, and the keyboard's ways.
function armedBox(body) {
  if (adding.place) {
    const id = adding.place, bo = S.base.objById.get(id);
    body.append(el("div", { class: "placing" }, el("div", {}, `Click the map to place ${bo.name}.`),
      el("div", { class: "row" },
        el("button", { class: "btn", title: "Place it where it stood before it was put away", onclick: () => placeAt(id, null, null) }, "Place where it was"),
        el("button", { class: "btn", title: "Place it in the middle of the map view (then the arrow keys nudge it)", onclick: () => placeAt(id, S.view.cx, S.view.cz) }, "Middle of the view"),
        el("button", { class: "btn", onclick: () => armPlace(null) }, "Cancel"))));
  } else if (adding.crane) {
    body.append(el("div", { class: "placing" }, el("div", {}, "Click the map to place the new crane."),
      el("div", { class: "row" }, el("button", { class: "btn", onclick: () => armAddCrane(false) }, "Cancel"))));
  }
}

// The buttons of one kind, shown when only that kind is in the list (as its palette showed them).
// inList: the list's cranes group has its own New crane row instead of Add crane.
export function kindButtons(body, kind, inList = false) {
  if (kind === "crane" && !(inList && listHooks.groupExtra))
    body.append(el("div", { class: "row" },
      el("button", { class: "btn" + (adding.crane ? " on" : ""), title: "Then click the map: a new crane with its pad planned toward the base", onclick: () => armAddCrane(!adding.crane) }, adding.crane ? "Click the map..." : "Add crane")));
  if (kind === "building") body.append(el("div", { class: "row" },
    el("button", { class: "btn", title: "Give every building a flattened pad (one undo step)", onclick: () => padAll(true) }, "Pad all"),
    el("button", { class: "btn", title: "Remove the pads of buildings that have not been moved", onclick: () => padAll(false) }, "Unpad unmoved")));
}

