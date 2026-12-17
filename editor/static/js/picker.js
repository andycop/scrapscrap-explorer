// SPDX-License-Identifier: GPL-3.0-or-later
// Placing by kind: a kind button of the Objects list dragged onto the map (or Shift+Enter on it: the middle of the
// view) opens a picker at the drop point, inside the map, listing that kind's unplaced objects; choosing one places
// it there. With exactly one left there is no picker: it is placed at once. For cranes the picker also offers New
// crane (Add crane, at the drop point) and, with a crane selected, a new crane like it, both within the editor's
// limit on added cranes. Nothing changes until a row is chosen; Esc, the x or a click elsewhere closes it.
import { S, isUnplaced, KIND_INFO } from "./state.js";
import { app } from "./app.js";
import { placeObject } from "./objects.js";
import { el } from "./ui.js";
import { kindIcon } from "./icons.js";
import { holdTab } from "./sidetabs.js";
import { addCraneAt, armPlace, armAddCrane, adding } from "./tools/select.js";
import { MAX_ADDED_CRANES, addedCraneCount } from "./cranes.js";
import { listHooks } from "./objectlist.js";

export const KIND_DRAG = "application/x-scrapedit-kind";    // its data: a kind, or "crane:new" (the New crane row)
const NEW_CRANE = "crane:new";
const viewport = document.getElementById("viewport");

// pk: the open picker { kind, x, z, sx, sy, box, filter, msg, back (the fkey of what had the keyboard focus) }
let pk = null;
export const pickerState = () => pk && { kind: pk.kind, x: pk.x, z: pk.z, msg: pk.msg, filter: pk.filter };

const awayOf = (kind) => S.base.meta.objects.filter((o) => o.kind === kind && isUnplaced(o.id));
const craneSelected = () => {
  const id = S.selection, o = id && S.base.objById.get(id);
  return o && o.kind === "crane" && !isUnplaced(id) ? id : null;
};
const redrawList = () => document.dispatchEvent(new CustomEvent("panel-refresh"));

// Place an unplaced object at x, z: the picker closes first, so placeObject's own dialog (a building short of scrap)
// stands alone. The Objects tab stays in view.
function placeAt(id, x, z) {
  closePicker();
  armPlace(null);
  holdTab(() => placeObject(id, x, z));
}

// A drop of a kind (or of the New crane row) at world x, z; back: the fkey to give the keyboard focus on closing.
export function dropKind(kind, x, z, back = null) {
  if (!S.level) return;
  if (kind === NEW_CRANE) { closePicker(); holdTab(() => addCraneAt(x, z)); return; }
  if (!KIND_INFO[kind]) return;
  const away = awayOf(kind);
  if (kind !== "crane" && away.length === 1 && !hasPlacedSection()) { placeAt(away[0].id, x, z); return; }
  openPicker(kind, x, z, back);
}

// The keyboard's way: the picker at the middle of the map view.
export const dropKindAtCentre = (kind, back) => dropKind(kind, S.view.cx, S.view.cz, back);

function openPicker(kind, x, z, back) {
  closePicker();
  const [sx, sy] = app.view.toScreen(x, z);
  pk = { kind, x, z, sx, sy, filter: "", msg: null, back, box: null };
  app.view.pickAt = { x, z };
  app.view.request();
  document.addEventListener("pointerdown", outside, true);
  draw(true);
}

export function closePicker() {
  if (!pk) return;
  const back = pk.back;
  pk.box && pk.box.remove();
  pk = null;
  app.view.pickAt = null; app.view.hover = null;
  app.view.request();
  document.removeEventListener("pointerdown", outside, true);
  if (back) {
    const f = document.querySelector(`[data-fkey="${back}"]`);
    if (f) f.focus({ preventScroll: true });
  }
}
function outside(e) { if (pk && pk.box && !pk.box.contains(e.target)) closePicker(); }

// ---------------------------------------------------------------- drawing
function row(attrs, kind, name, meta, onclick) {
  const b = el("button", Object.assign({ type: "button", class: "pk-row" }, attrs), kindIcon(kind), el("span", { class: "pk-nm" }, name), meta ? el("span", { class: "pk-meta" }, meta) : null);
  b.addEventListener("click", onclick);
  return b;
}
const sec = (title, right, id) => el("div", { class: "pk-sec", id }, el("span", {}, title), right != null ? el("span", {}, right) : null);
const nameOk = (o) => !pk.filter || o.name.toLowerCase().includes(pk.filter.toLowerCase());

// A building's figures the editor has: its footprint and its pieces.
const buildingMeta = (o) => `${(2 * o.hx).toFixed(0)} x ${(2 * o.hz).toFixed(0)} m, ${o.pieces} pcs`;

function draw(first = false) {
  const { kind } = pk, info = KIND_INFO[kind];
  const old = pk.box;
  const box = el("div", { class: "picker", role: "dialog", "aria-label": `Place ${info.one.toLowerCase()}`, "data-kind": kind });
  box.addEventListener("keydown", keys);
  box.append(el("div", { class: "pk-top" }, el("span", { class: "tag" }, `/ Place ${/^[aeiou]/i.test(info.one) ? "an" : "a"} ${info.one}:`),
    el("button", { type: "button", class: "pk-x", title: "Close (Esc); nothing changes", "aria-label": "Close", "data-pk": "x", onclick: () => closePicker() }, "×")));
  let filter = null;
  if (kind === "building") {
    filter = el("input", { type: "search", class: "pk-filter", placeholder: `Filter ${awayOf(kind).length} unplaced`, "aria-label": "Filter the buildings by name", "data-pk": "filter", spellcheck: "false" });
    filter.value = pk.filter;
    filter.addEventListener("input", () => { pk.filter = filter.value; fill(); });   // the rows only: the field keeps its caret
    box.append(filter);
  }
  box.append(el("div", { class: "pk-body" }), el("div", { class: "pk-msg", role: "alert", hidden: true }));
  if (old) old.replaceWith(box); else viewport.append(box);
  pk.box = box;
  fill();
  if (first) (filter || box.querySelector(".pk-row:not([disabled])") || box.querySelector(".pk-x")).focus({ preventScroll: true });
}

// The sections and rows (again after a filter change, a refusal or a fold), keeping the row that had the focus.
function fill() {
  const { kind, box } = pk, info = KIND_INFO[kind];
  const a = document.activeElement, focusKey = a && box.contains(a) && a.classList.contains("pk-row") ? a.dataset.pk : null;
  const body = box.querySelector(".pk-body"), scroll = body.scrollTop;
  body.replaceChildren();
  const away = awayOf(kind), shown = away.filter(nameOk);
  body.append(sec("Unplaced", away.length ? (shown.length === away.length ? `${away.length} left` : `${shown.length} of ${away.length}`) : "none", "pk-sec-away"));
  for (const o of shown) body.append(row({ "data-pk": `o:${o.id}`, "data-id": o.id, title: `Place ${o.name} here` }, kind, o.name, kind === "building" ? buildingMeta(o) : null, () => placeAt(o.id, pk.x, pk.z)));
  if (!away.length) body.append(el("div", { class: "pk-none" }, `Every ${info.one.toLowerCase()} is placed.`));
  if (kind === "crane") craneSection(body);
  placedSection(body);
  const msg = box.querySelector(".pk-msg");
  msg.hidden = !pk.msg; msg.textContent = pk.msg || "";
  body.scrollTop = scroll;
  place(box);
  const f = focusKey && body.querySelector(`[data-pk="${CSS.escape(focusKey)}"]`);
  if (f) f.focus({ preventScroll: true });
}

// Cranes: New crane (Add crane at the drop point) and a new crane like the selected one, with the count against the
// editor's limit. At the limit the rows are off and say why.
function craneSection(body) {
  const n = addedCraneCount(), full = n >= MAX_ADDED_CRANES, like = craneSelected();
  body.append(sec("Add", `${n} of ${MAX_ADDED_CRANES} added`, "pk-sec-add"));
  const refuse = (msg) => { pk.msg = msg; fill(); };
  const add = (opts) => {
    const at = { x: pk.x, z: pk.z };
    if (addedCraneCount() >= MAX_ADDED_CRANES) { refuse(limitMsg()); return; }
    closePicker();
    holdTab(() => addCraneAt(at.x, at.z, opts));
  };
  body.append(row({ "data-pk": "new", disabled: full, title: full ? limitMsg() : "A new crane here, with its drop-off pad planned" }, "crane", "New crane", full ? "limit reached" : "pad planned", () => add({ onRefuse: refuse })));
  if (like) {
    const nm = S.base.objById.get(like).name;
    body.append(row({ "data-pk": "like", disabled: full, title: full ? limitMsg() : `A new crane here with ${nm}'s yaw, pad offset and price` }, "crane", `Like ${nm}`, full ? "limit reached" : "yaw, pad, price", () => add({ like, onRefuse: refuse })));
  }
  if (full) body.append(el("div", { class: "pk-none" }, `${MAX_ADDED_CRANES} of ${MAX_ADDED_CRANES} added cranes: the editor's limit. Delete an added crane to add another.`));
}
const limitMsg = () => `The editor allows at most ${MAX_ADDED_CRANES} added cranes. Delete an added crane to add another.`;

// The already placed section (task 12) plugs in here.
function hasPlacedSection() { return false; }
function placedSection() { }

// Inside the map, beside the drop point; above or to the left of it where there is no room.
function place(box) {
  const W = viewport.clientWidth, H = viewport.clientHeight;
  box.style.maxHeight = `${Math.max(160, H - 16)}px`;
  const w = box.offsetWidth, h = box.offsetHeight;
  let left = pk.sx + 18, top = pk.sy - 24;
  if (left + w > W - 8) left = pk.sx - 18 - w;
  if (top + h > H - 8) top = H - 8 - h;
  box.style.left = `${Math.max(8, Math.min(left, W - 8 - w))}px`;
  box.style.top = `${Math.max(8, top)}px`;
}
// The map moved or zoomed under the open picker: it follows its drop point.
export function followView() {
  if (!pk) return;
  [pk.sx, pk.sy] = app.view.toScreen(pk.x, pk.z);
  place(pk.box);
}

// Up and Down move between the rows (and the filter); Esc closes. The editor's own keys do not see them.
function keys(e) {
  if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closePicker(); return; }
  if (e.ctrlKey || e.metaKey) return;          // Ctrl+Z and friends still work
  e.stopPropagation();
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  const stops = [...pk.box.querySelectorAll(".pk-filter, .pk-row:not([disabled])")];
  const i = stops.indexOf(document.activeElement);
  const to = stops[e.key === "ArrowDown" ? Math.min(stops.length - 1, i + 1) : Math.max(0, i - 1)];
  if (to) { e.preventDefault(); to.focus(); to.scrollIntoView({ block: "nearest" }); }
}

// ---------------------------------------------------------------- the list's side: kind buttons and New crane
listHooks.kindButton = (b, kind) => {
  b.draggable = true;
  b.title += `; drag it onto the map to place one there (Shift+Enter: in the middle of the view)`;
  b.addEventListener("dragstart", (ev) => { ev.dataTransfer.setData(KIND_DRAG, kind); ev.dataTransfer.effectAllowed = "copyMove"; });
  b.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && ev.shiftKey) { ev.preventDefault(); ev.stopPropagation(); dropKindAtCentre(kind, b.dataset.fkey); }
  });
};
// The cranes group ends with New crane: drag it onto the map, or click it and then the map (Add crane).
listHooks.groupExtra = (kind, view) => {
  if (kind !== "crane" || view === "placed") return null;
  const n = addedCraneCount(), full = n >= MAX_ADDED_CRANES;
  const r = el("div", { class: "ol-row newcrane" + (full ? " off" : "") + (adding.crane ? " sel" : ""), role: "button", tabindex: "0", "aria-disabled": String(full), "data-fkey": "olr:newcrane",
    title: full ? limitMsg() : "New crane: drag it onto the map, or click it and then the map" },
  full ? null : el("span", { class: "ol-grip", "aria-hidden": "true" }, "⋮⋮"), kindIcon("crane"), el("span", { class: "ol-nm" }, full ? "New crane: limit reached" : "New crane"),
  el("span", { class: "ol-small" }, `${n} of ${MAX_ADDED_CRANES}`));
  const act = () => { if (!full) armAddCrane(!adding.crane); else redrawList(); };
  r.addEventListener("click", act);
  r.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); act(); } });
  if (!full) {
    r.draggable = true;
    r.addEventListener("dragstart", (ev) => { ev.dataTransfer.setData(KIND_DRAG, NEW_CRANE); ev.dataTransfer.effectAllowed = "copy"; });
  }
  return r;
};

