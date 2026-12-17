// SPDX-License-Identifier: GPL-3.0-or-later
// Right-click menus for objects: on the map (a right press that moves less than 4 px; a right drag still pans) and
// on the rows of the Objects list; the ContextMenu key or Shift+F10 opens the menu of the focused row, else of the
// selection. The items only call what the object's panel and the list already do. The remove item is named after
// what the editor really does for the kind: PUT AWAY for the five fixed kinds (the object waits in the Unplaced list),
// DELETE for an added crane. The base has no remove item.
import { S, place, isMoved, isUnplaced, BASE_ID, baseAt } from "./state.js";
import { app, select, recompose } from "./app.js";
import { snapshot, commitPlacement, resetObject, deleteObject, putAway, placeObject } from "./objects.js";
import { craneReport, MAX_ADDED_CRANES, addedCraneCount, craneLimitText } from "./cranes.js";
import { FIXES, planPadFix } from "./problems.js";
import { putBaseBack } from "./base.js";
import { contextMenu, closeMenu } from "./menu.js";
import { holdTab, showFirst } from "./sidetabs.js";
import { makeAnother, armPlace } from "./tools/select.js";

const refresh = () => document.dispatchEvent(new CustomEvent("panel-refresh"));

// What removing does for this object: "put away", "delete" or null (the base, or already unplaced).
export function removeKind(id) {
  if (!id || id === BASE_ID) return null;
  const bo = S.base.objById.get(id);
  if (!bo || isUnplaced(id)) return null;
  return bo.added ? "delete" : "put away";
}
// Remove it as its kind allows (one undo step each). Returns what was done, or null.
export function removeObject(id) {
  const k = removeKind(id);
  if (k === "delete") deleteObject(id);
  else if (k === "put away") putAway(id);
  return k;
}

function flattenPad(id, on) {
  const before = snapshot(id), p = place(id);
  p.pad = Object.assign({ enabled: false, margin: 2, feather: 6, height: null }, p.pad || {}, { enabled: on });
  commitPlacement(id, before, on ? "Enable pad" : "Disable pad");
  recompose(); refresh();
}

// The items of an object's menu (menu.js buildMenu's list), with a heading line naming it.
export function objectMenuItems(id) {
  if (id === BASE_ID) {
    const a = baseAt();
    return [{ head: "Base", color: "#78ff8c" },
      ...(S.selection !== BASE_ID ? [{ label: "Select", action: () => select(BASE_ID) }] : []),
      { label: "Center view", action: () => app.view.centerOn(a.x, a.z, 2) },
      { label: "Put back where the game has it", disabled: !a.changed, reason: "It is where the game has it", action: () => { putBaseBack(); refresh(); } }];
  }
  const bo = S.base.objById.get(id), p = place(id), kind = bo.kind;
  const head = { head: bo.name, kind, tag: bo.added ? "added" : null };
  if (isUnplaced(id)) {
    const at = (x, z) => holdTab(() => placeObject(id, x, z));
    return [head,
      { label: "Place where it was", action: () => { armPlace(null); at(null, null); } },
      { label: "Place in the middle of the view", action: () => { armPlace(null); at(S.view.cx, S.view.cz); } }];
  }
  const items = [head];
  if (S.selection !== id) items.push({ label: "Select", action: () => { select(id); showFirst(); } });
  items.push({ label: "Center view", action: () => app.view.centerOn(p.x, p.z, 3) });
  if (!bo.added) items.push({ label: "Reset to original", disabled: !isMoved(id) && !(p.pad && p.pad.enabled), reason: "It is where the game has it",
    action: () => { resetObject(id); refresh(); } });
  if (kind === "building") {
    const on = !!(p.pad && p.pad.enabled);
    items.push({ label: "Flatten pad", key: on ? "on" : "off", checked: on, action: () => flattenPad(id, !on) });
  }
  if (kind === "crane") {
    const r = craneReport(id), full = addedCraneCount() >= MAX_ADDED_CRANES;
    items.push({ label: "Plan pad", title: FIXES["plan-pad"].title, action: () => { planPadFix(id); refresh(); } });
    items.push({ label: "Clear sweep", title: FIXES["clear-sweep"].title, disabled: !r.count, reason: "No ground is in the load's path",
      action: async () => { await FIXES["clear-sweep"].run({ id }); refresh(); } });
    items.push({ label: "Make another like this", disabled: full, reason: full ? craneLimitText() : "", title: `A new crane beside this one with its yaw, pad offset and price (${addedCraneCount()} of the ${MAX_ADDED_CRANES} added cranes the editor allows)`,
      action: () => makeAnother(id) });
  }
  items.push("-");
  if (bo.added) items.push({ label: "Delete crane", key: "Delete", cls: "remove", title: "Added cranes are deleted, not put away; Ctrl+Z brings it back", action: () => deleteObject(id) });
  else items.push({ label: "Put away", key: "back to Unplaced", cls: "remove", title: "Off the map, into the Unplaced list; Ctrl+Z brings it back", action: () => putAway(id) });
  return items;
}

// back: an element, or the data-fkey of one, that gets the keyboard focus back when the menu closes without an
// action having moved it elsewhere.
let openedAt = -1e9;
export const openedJustNow = () => performance.now() - openedAt < 800;
export function openObjectMenu(id, x, y, back = null) {
  if (!S.level || !id || (id !== BASE_ID && !S.base.objById.has(id))) return null;
  closeMenu(false);
  const m = contextMenu(objectMenuItems(id), x, y, {
    onClose: () => {
      setTimeout(() => {
        const a = document.activeElement;
        if (a && a !== document.body && document.contains(a)) return;     // an action moved the focus (a window, a field)
        const f = typeof back === "string" ? document.querySelector(`[data-fkey="${CSS.escape(back)}"]`) : back;
        if (f && document.contains(f)) f.focus({ preventScroll: true });
      }, 0);
    },
  });
  openedAt = performance.now();
  m.classList.add("objmenu");
  m.dataset.id = id;
  m.setAttribute("aria-label", id === BASE_ID ? "Base" : S.base.objById.get(id).name);
  return m;
}

// The selection's menu by the keyboard: beside the object on the map.
export function openSelectionMenu() {
  const id = S.selection;
  if (!id) return false;
  const r = document.getElementById("view").getBoundingClientRect();
  const p = id === BASE_ID ? baseAt() : place(id);
  let [sx, sy] = app.view.toScreen(p.x, p.z);
  sx = Math.min(Math.max(sx, 8), r.width - 8); sy = Math.min(Math.max(sy, 8), r.height - 8);
  return !!openObjectMenu(id, r.left + sx + 12, r.top + sy + 12, null);
}
