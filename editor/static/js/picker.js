// SPDX-License-Identifier: GPL-3.0-or-later
// Placing by kind: a kind button of the Objects list dragged onto the map (or Shift+Enter on it: the middle of the
// view) opens a picker at the drop point, inside the map, listing that kind's unplaced objects; choosing one places
// it there. With exactly one left there is no picker: it is placed at once. For cranes the picker also offers New
// crane (Add crane, at the drop point) and, with a crane selected, a new crane like it, both within the editor's
// limit on added cranes. ALREADY PLACED lists the placed ones: choosing one moves it to the drop point. Nothing
// changes until a row is chosen; Esc, the x or a click elsewhere closes it.
import { S, place as placeOf, isUnplaced, KIND_INFO } from "./state.js";
import { app, select } from "./app.js";
import { placeObject, moveObject } from "./objects.js";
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
  if (kind !== "crane" && away.length === 1) { placeAt(away[0].id, x, z); return; }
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
  if (first) (filter || box.querySelector(".pk-row:not([disabled])") || box.querySelector(".pk-sec.fold") || box.querySelector(".pk-x")).focus({ preventScroll: true });
}

// The sections and rows (again after a filter change, a refusal or a fold), keeping the row that had the focus.
function fill() {
  const { kind, box } = pk, info = KIND_INFO[kind];
  const a = document.activeElement, focusKey = a && box.contains(a) && a.dataset.pk && a.dataset.pk !== "filter" ? a.dataset.pk : null;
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

// ALREADY PLACED: choosing one moves it to the drop point (one undo step, as a drag move); hovering or focusing a row
// marks where that object is now on the map, with a line from the drop point. Folded for buildings while any is
// unplaced; open when everything of the kind is placed.
const ARROWS = ["→", "↗", "↑", "↖", "←", "↙", "↓", "↘"];       // the map's own directions (up is up the map)
function whereNow(o) {
  const p = placeOf(o.id), dx = p.x - pk.x, dz = p.z - pk.z, d = Math.hypot(dx, dz);
  if (d < 1) return "here";
  return `${ARROWS[((Math.round(Math.atan2(dz, dx) / (Math.PI / 4)) % 8) + 8) % 8]} ${d.toFixed(0)} m`;
}
function placedSection(body) {
  const { kind } = pk, away = awayOf(kind);
  const on = S.base.meta.objects.filter((o) => o.kind === kind && !isUnplaced(o.id)), shown = on.filter(nameOk);
  if (!on.length) return;
  if (pk.foldPlaced === undefined) pk.foldPlaced = kind === "building" && away.length > 0;
  const open = !pk.foldPlaced, n = shown.length === on.length ? `${on.length}` : `${shown.length} of ${on.length}`;
  const head = el("button", { type: "button", class: "pk-sec fold", "aria-expanded": String(open), "data-pk": "fold", id: "pk-sec-placed",
    title: open ? "Fold the placed ones" : "Show the placed ones: choosing one moves it here", onclick: () => { pk.foldPlaced = open; fill(); } },
  el("span", {}, `${open ? "▾" : "▸"} Already placed`), el("span", {}, open ? `${n}, move here` : n));
  body.append(head);
  if (!open) return;
  for (const o of shown) {
    const r = row({ "data-pk": `m:${o.id}`, "data-id": o.id, title: `Move ${o.name} here (now ${whereNow(o)} from here); one Ctrl+Z puts it back` }, kind, o.name, whereNow(o), () => moveHere(o.id));
    r.append(el("span", { class: "pk-act", "aria-hidden": "true" }, "Move here"));
    const mark = (on) => { app.view.hover = on ? o.id : null; app.view.request(); if (on) clearOf(o.id); };
    r.addEventListener("mouseenter", () => mark(true)); r.addEventListener("mouseleave", () => mark(false));
    r.addEventListener("focus", () => mark(true)); r.addEventListener("blur", () => mark(false));
    body.append(r);
  }
}
function moveHere(id) {
  const at = { x: pk.x, z: pk.z };
  closePicker();
  holdTab(() => { moveObject(id, at.x, at.z); select(id); });
}

// Inside the map, beside the drop point; above or to the left of it where there is no room. After a move aside
// (clearOf), at that offset from the drop point.
function place(box) {
  const W = viewport.clientWidth, H = viewport.clientHeight;
  box.style.maxHeight = `${Math.max(160, H - 16)}px`;
  const w = box.offsetWidth, h = box.offsetHeight;
  let left = pk.sx + 18, top = pk.sy - 24;
  if (pk.off) { left = pk.sx + pk.off[0]; top = pk.sy + pk.off[1]; }
  else {
    if (left + w > W - 8) left = pk.sx - 18 - w;
    if (top + h > H - 8) top = H - 8 - h;
  }
  box.style.left = `${Math.max(8, Math.min(left, W - 8 - w))}px`;
  box.style.top = `${Math.max(8, Math.min(top, H - 8 - h))}px`;
}

// A placed row pointed at (hovered or focused): when the picker covers the object's ring on the map (a small map, as
// at 1366 x 768), the picker moves aside to a spot that leaves the ring and the drop point in view, preferring the
// spot that covers the fewest other objects of the kind and is nearest to where it was. It stays there (it does not
// jump back), so the row under the pointer does not flicker. Where no spot clears the ring, it stays put.
function clearOf(id) {
  if (!pk || !pk.box) return;
  const box = pk.box, W = viewport.clientWidth, H = viewport.clientHeight, w = box.offsetWidth, h = box.offsetHeight;
  const ring = (oid) => {
    const bo = S.base.objById.get(oid), p = placeOf(oid), [x, y] = app.view.toScreen(p.x, p.z);
    return [x, y, Math.max(14, (bo.kind === "building" ? Math.max(bo.hx, bo.hz) : (bo.radius || 1)) * S.view.scale + 8) + 4];
  };
  const covers = (l, t, [x, y, r]) => x + r > l && x - r < l + w && y + r > t && y - r < t + h;
  const cur = [parseFloat(box.style.left) || 0, parseFloat(box.style.top) || 0];
  const target = ring(id), drop = [pk.sx, pk.sy, 16];
  if (!covers(cur[0], cur[1], target)) return;
  const clampL = (l) => Math.max(8, Math.min(l, W - 8 - w)), clampT = (t) => Math.max(8, Math.min(t, H - 8 - h));
  const lefts = [pk.sx + 18, pk.sx - 18 - w, 8, W - 8 - w, target[0] + target[2] + 8, target[0] - target[2] - 8 - w];
  const tops = [pk.sy - 24, 8, H - 8 - h, target[1] + target[2] + 8, target[1] - target[2] - 8 - h, pk.sy + 24, pk.sy - 24 - h];
  const others = S.base.meta.objects.filter((o) => o.kind === pk.kind && o.id !== id && !isUnplaced(o.id)).map((o) => ring(o.id));
  let best = null;
  for (const l0 of lefts) for (const t0 of tops) {
    const l = clampL(l0), t = clampT(t0);
    if (covers(l, t, target) || covers(l, t, drop)) continue;
    const score = others.filter((r) => covers(l, t, r)).length * 1e4 + Math.hypot(l - cur[0], t - cur[1]);
    if (!best || score < best.score) best = { l, t, score };
  }
  if (!best) return;
  pk.off = [best.l - pk.sx, best.t - pk.sy];
  place(box);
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
  const stops = [...pk.box.querySelectorAll(".pk-filter, .pk-row:not([disabled]), .pk-sec.fold")];
  const i = stops.indexOf(document.activeElement);
  const to = stops[e.key === "ArrowDown" ? Math.min(stops.length - 1, i + 1) : Math.max(0, i - 1)];
  if (to) { e.preventDefault(); to.focus(); to.scrollIntoView({ block: "nearest" }); }
}

// ---------------------------------------------------------------- the list's side: kind buttons and New crane
listHooks.kindButton = (b, kind) => {
  b.draggable = true;
  b.title += `; drag it onto the map to ${awayOf(kind).length ? "place" : "move"} one there (Shift+Enter: in the middle of the view)`;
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

