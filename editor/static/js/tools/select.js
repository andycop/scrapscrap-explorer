// SPDX-License-Identifier: GPL-3.0-or-later
// Select / move / rotate. The same tool, filtered to one kind, serves as the palette entry for each object kind.
import { S, place, isMoved, isUnplaced, KIND_INFO, OBJ_KINDS, fmt, BASE_ID, baseAt } from "../state.js";
import { basePanel, baseSnapshot, commitBase, dragBaseTo, nudgeBase } from "../base.js";
import { app, select, recompose } from "../app.js";
import { history } from "../history.js";
import { snapshot, commitPlacement, setPosition, setYaw, setPad, addObject, deleteObject, placeObject } from "../objects.js";
import { padOf, planPad, yawFor, newSaveId, nextCraneName, DEFAULT_SOURCE, REACH_MIN, REACH_MAX, PAD_LO, PAD_HI } from "../cranes.js";
import { el, sub, toast, help } from "../ui.js";
import { kindIcon } from "../icons.js";
import { holdTab } from "../sidetabs.js";

// "Add crane" arms the next click on the map; so does picking an entry of the Unplaced list (adding.place: its id)
export const adding = { crane: false, place: null };
export function armPlace(id) {
  adding.place = id; adding.crane = false;
  app.setCursor(id ? "crosshair" : "");
  if (id) toast(`Click the map to place ${S.base.objById.get(id).name} (Esc cancels)`, false, 4000);
  document.dispatchEvent(new CustomEvent("panel-refresh"));
}
export function armAddCrane(on = true) {
  adding.crane = on;
  app.setCursor(on ? "crosshair" : "");
  if (on) toast("Click the map to place the new crane (Esc cancels)", false, 4000);
  document.dispatchEvent(new CustomEvent("panel-refresh"));
}
export function addCraneAt(x, z) {
  const src = S.base.objById.get(DEFAULT_SOURCE), save_id = newSaveId(), id = `crane:added:${save_id}`;
  let pad = planPad(x, z);
  if (!pad) {
    pad = { x: Math.round(x * 100) / 100, z: Math.round((z + 30) * 100) / 100 };
    toast("No ground within this crane's reach is at a height its drop-off pad can use, so the pad was left 30 m up the map. Move the crane to ground nearer the level of its surroundings.", true, 9000);
  }
  const placement = { x: Math.round(x * 100) / 100, z: Math.round(z * 100) / 100, yaw: yawFor(src, x, z, pad), pad,
    added: true, source: src.id, save_id, name: nextCraneName() };
  addObject(id, placement, `Add ${placement.name}`);
  select(id);
  return id;
}
import { objectPanel } from "../panels.js";

export function makeSelectTool({ id, label, key, icon, kinds }) {
  let drag = null;   // { mode: "move" | "rotate", id, before, dx, dz }
  return {
    id, label, key, icon, kinds,
    color: kinds ? KIND_INFO[kinds[0]].color : null,
    deactivate() { if (adding.crane) armAddCrane(false); if (adding.place) armPlace(null); },
    activate() {
      if (kinds && S.selection && (S.selection === BASE_ID || !kinds.includes(S.base.objById.get(S.selection).kind))) select(null);
    },
    down(e) {
      if (e.button !== 0) return false;
      if (adding.place) {
        const pid = adding.place;
        armPlace(null);
        holdTab(() => placeObject(pid, e.x, e.z));     // placing from the Objects tab keeps that tab in view
        return true;
      }
      if (adding.crane && (!kinds || kinds.includes("crane"))) {
        armAddCrane(false);
        addCraneAt(e.x, e.z);
        return true;
      }
      if (S.selection && S.selection !== BASE_ID) {
        const [hx, hy] = app.view.handlePos(S.selection);
        if (Math.hypot(e.sx - hx, e.sy - hy) < 9) {
          drag = { mode: "rotate", id: S.selection, before: snapshot(S.selection) };
          return true;
        }
      }
      const padHit = (!kinds || kinds.includes("crane")) && app.view.hitPad(e.sx, e.sy);
      if (padHit) {
        if (padHit !== S.selection) select(padHit);
        const pd = padOf(padHit);
        drag = { mode: "pad", id: padHit, before: snapshot(padHit), dx: pd.x - e.x, dz: pd.z - e.z, moved: false, ox: pd.x, oz: pd.z };
        return true;
      }
      const hit = app.view.hitObject(e.sx, e.sy, kinds);
      if (!hit) { if (S.selection) select(null); return false; }
      if (hit !== S.selection) select(hit);
      if (hit === BASE_ID) {                   // the base: moved by whole metres, it does not turn
        const a = baseAt();
        drag = { mode: "base", id: hit, before: baseSnapshot(), start: a, dx: a.x - e.x, dz: a.z - e.z, moved: false };
        return true;
      }
      const p = place(hit), bo = S.base.objById.get(hit);
      drag = { mode: "move", id: hit, before: snapshot(hit), dx: p.x - e.x, dz: p.z - e.z, moved: false,
        pad0: bo.kind === "crane" ? { ...padOf(hit) } : null };
      return true;
    },
    move(e) {
      if (!drag) {
        if (adding.crane || adding.place) { app.setCursor("crosshair"); return; }
        if ((!kinds || kinds.includes("crane")) && app.view.hitPad(e.sx, e.sy)) { app.setCursor("move"); return; }
        const hit = app.view.hitObject(e.sx, e.sy, kinds);
        let onHandle = false;
        if (S.selection && S.selection !== BASE_ID) { const [hx, hy] = app.view.handlePos(S.selection); onHandle = Math.hypot(e.sx - hx, e.sy - hy) < 9; }
        app.setCursor(onHandle ? "pointer" : hit ? "move" : "");
        return;
      }
      if (drag.mode === "base") {
        if (!drag.moved && Math.hypot(e.x + drag.dx - drag.start.x, e.z + drag.dz - drag.start.z) * S.view.scale < 3) return;
        drag.moved = true;
        dragBaseTo(e.x + drag.dx, e.z + drag.dz, drag.start);
      } else if (drag.mode === "pad") {
        if (!drag.moved && Math.hypot(e.x + drag.dx - drag.ox, e.z + drag.dz - drag.oz) * S.view.scale < 3) return;
        drag.moved = true;
        let x = e.x + drag.dx, z = e.z + drag.dz;
        if (e.shift) { x = Math.round(x); z = Math.round(z); }
        setPad(drag.id, x, z, true);
      } else if (drag.mode === "move") {
        if (!drag.moved && Math.hypot(e.x + drag.dx - drag.before.x, e.z + drag.dz - drag.before.z) * S.view.scale < 3) return;
        drag.moved = true;
        let x = e.x + drag.dx, z = e.z + drag.dz;
        if (e.shift) { x = Math.round(x); z = Math.round(z); }
        setPosition(drag.id, x, z, true);
        if (drag.pad0) {                     // a crane's pad stays where it is, unless Ctrl moves both
          const p = place(drag.id);
          if (e.ctrl) setPad(drag.id, drag.pad0.x + p.x - drag.before.x, drag.pad0.z + p.z - drag.before.z, true);
          else if (drag.before.pad) p.pad = { ...drag.before.pad };
          else delete p.pad;
        }
      } else {
        const p = place(drag.id);
        let yaw = Math.atan2(e.x - p.x, e.z - p.z) * 180 / Math.PI;
        if (e.shift) yaw = Math.round(yaw / 15) * 15;
        setYaw(drag.id, yaw, true);
      }
    },
    up() {
      if (!drag) return;
      if (drag.mode === "base") { commitBase(drag.before, "Move the base"); drag = null; return; }
      const bo = S.base.objById.get(drag.id);
      commitPlacement(drag.id, drag.before, `${{ move: "Move", rotate: "Rotate", pad: "Move the pad of" }[drag.mode]} ${bo.name}`);
      drag = null;
    },
    onKey(e) {
      if (e.key === "Escape" && adding.crane) { armAddCrane(false); return true; }
      if (e.key === "Escape" && adding.place) { armPlace(null); return true; }
      if (!S.selection) return false;
      if (S.selection === BASE_ID) {
        if (!e.key.startsWith("Arrow")) return false;
        const st = e.shiftKey ? 10 : 1, d = { ArrowLeft: [-st, 0], ArrowRight: [st, 0], ArrowUp: [0, st], ArrowDown: [0, -st] }[e.key];
        nudgeBase(d[0], d[1]);
        return true;
      }
      const k = e.key.toLowerCase();
      if ((e.key === "Delete" || e.key === "Backspace") && S.base.objById.get(S.selection).added) { deleteObject(S.selection); return true; }
      if (k === "q" || k === "e") {
        const before = snapshot(S.selection), step = e.shiftKey ? 1 : 15;
        setYaw(S.selection, place(S.selection).yaw + (k === "e" ? step : -step));
        commitPlacement(S.selection, before, `Rotate ${S.base.objById.get(S.selection).name}`);
        return true;
      }
      if (e.key.startsWith("Arrow")) {
        const before = snapshot(S.selection), p = place(S.selection), st = e.shiftKey ? 10 : 1;
        const d = { ArrowLeft: [-st, 0], ArrowRight: [st, 0], ArrowUp: [0, st], ArrowDown: [0, -st] }[e.key];
        const pd = S.base.objById.get(S.selection).kind === "crane" && e.ctrlKey ? padOf(S.selection) : null;
        setPosition(S.selection, p.x + d[0], p.z + d[1]);
        if (pd) setPad(S.selection, pd.x + d[0], pd.z + d[1]);
        commitPlacement(S.selection, before, `Nudge ${S.base.objById.get(S.selection).name}`);
        return true;
      }
      return false;
    },
    // what the tool does with the keys and the mouse now (the status bar), by what is armed and what is selected
    keys() {
      const crane = !kinds || kinds.includes("crane"), id = S.selection;
      if (adding.place) return [["Click", "place it here"], ["Esc", "cancel"]];
      if (adding.crane && crane) return [["Click", "place the new crane"], ["Esc", "cancel"]];
      if (id === BASE_ID) return [["Drag", "move the base"], ["Arrows", "nudge 1 m (Shift 10 m)"], ["Esc", "deselect"]];
      const pad = crane ? [["Drag a pad", "move a crane's drop-off pad"]] : [];
      if (!id) return [["Click", "select"], ["Drag", "move"], ...pad, ["Shift+drag", "whole metres"]];
      const bo = S.base.objById.get(id);
      return [["Drag", "move"], ["Q / E", "rotate 15° (Shift 1°)"], ["Arrows", "nudge 1 m (Shift 10 m)"], ["Esc", "deselect"], ["Drag the handle", "rotate"],
        ...(bo.added ? [["Delete", "delete the crane"]] : []),
        ...(bo.kind === "crane" ? [["Drag the pad", "move the drop-off pad"], ["Ctrl+drag", "move with its pad"], ["Ctrl+Arrows", "nudge with its pad"]] : []),
        ...pad.filter(() => bo.kind !== "crane"), ["Shift+drag", "whole metres, 15° on the handle"]];
    },
    panel(body) {
      if (S.selection === BASE_ID && !kinds) { basePanel(body); return; }
      if (S.selection && S.selection !== BASE_ID && (!kinds || kinds.includes(S.base.objById.get(S.selection).kind))) {
        objectPanel(body, S.selection);
        if (!kinds) return;
      }
      if (!kinds) {      // nothing selected: the lists are in the Objects tab (objectstab.js)
        body.append(el("p", { class: "lead" }, "Click an object on the map to select it. Every object, placed or unplaced, is listed under Objects (O)."));
        help("select", [
          "Click an object to select it, drag to move, drag the round handle to rotate (Shift snaps to 15 degrees). Q / E rotate, arrow keys nudge. Drag empty ground to pan. The base moves the same way (click its circle); it does not turn.",
          "The level uses the objects the game ships. Move them, or put them away with Put away (they wait in the Unplaced list under Objects and are left out of the level). The Cranes palette can also add cranes.",
        ]);
        return;
      }
      listPanel(body, kinds[0]);
    },
  };
}

function listPanel(body, kind) {
  const every = S.base.meta.objects.filter((o) => o.kind === kind), all = every.filter((o) => !isUnplaced(o.id));
  const moved = all.filter((o) => isMoved(o.id)).length;
  const issues = issueLevels();
  const added = all.filter((o) => o.added).length;
  body.append(sub(`${KIND_INFO[kind].label}`, `${all.length} / ${every.length} placed, ${moved} moved` + (added ? `, ${added} added` : "")));
  if (kind === "crane") {
    body.append(el("div", { class: "row" },
      el("button", { class: "btn" + (adding.crane ? " on" : ""), title: "Then click the map: a new crane with its pad planned toward the base", onclick: () => armAddCrane(!adding.crane) }, adding.crane ? "Click the map..." : "Add crane")));
    body.append(el("div", { class: "hint" }, `Drag a crane to move it (its drop-off pad stays; hold Ctrl to move both), drag the pad (small ring) to move the drop-off. The ring is the crane's reach (${REACH_MIN} to ${REACH_MAX} m). A pad may be at most ${PAD_HI} m higher than the crane; lower is fine. Select a crane to see in green where its pad can go. Added cranes can be deleted (Delete key), the three originals cannot.`));
  }
  if (kind === "puzzle" || kind === "relic")
    body.append(el("div", { class: "hint" }, `Meant to be buried: cover is the estimated scrap pile height over it (want ${S.level.settings.cover_min} m).`));
  const list = el("div", { class: "list" });
  for (const o of all) list.append(placedRow(o, issues, () => select(o.id, { center: true })));
  body.append(list);
  unplacedSection(body, kind);
  if (kind === "building") body.append(el("div", { class: "row" },
    el("button", { class: "btn", title: "Give every building a flattened pad (one undo step)", onclick: () => padAll(true) }, "Pad all"),
    el("button", { class: "btn", title: "Remove the pads of buildings that have not been moved", onclick: () => padAll(false) }, "Unpad unmoved")));
  if (kind === "building") body.append(el("div", { class: "hint" }, `${fmt.int(all.reduce((a, o) => a + o.pieces, 0))} pieces of the placed buildings count toward the total but are not pourable. Moving a building gives it a pad that flattens the ground under it. L2 = from the baked Structures layer.`));
}

// Each object's worst problem (error or warning), by id, for the dot in front of its name.
export function issueLevels() {
  const issues = new Map();
  for (const is of S.derived.issues) if (is.id && is.level !== "info") issues.set(is.id, issues.get(is.id) === "error" ? "error" : is.level);
  return issues;
}
// A placed object's row: problem dot, name, L2, ADDED or MOVED, pieces or cover. icon: the kind's glyph in front.
export function placedRow(o, issues, onclick, icon = false) {
  const cov = S.derived.cover[o.id], lv = issues.get(o.id);
  const metaTxt = o.kind === "building" ? `${o.pieces} pcs` : cov !== undefined ? `cover ${cov.toFixed(1)} m` : "";
  return el("div", { class: "it" + (o.id === S.selection ? " sel" : ""), "data-id": o.id, onclick },
    el("div", { class: icon ? "nmc" : null }, icon ? kindIcon(o.kind) : null, el("span", { class: lv === "error" ? "err" : lv === "warning" ? "warn" : "" }, lv ? "● " : ""), o.name,
      o.layer === 2 ? el("span", { class: "meta" }, "  L2") : null),
    el("div", {}, o.added ? el("span", { class: "tag moved" }, "added") : isMoved(o.id) ? el("span", { class: "tag moved" }, "moved") : null, " ", el("span", { class: "meta" }, metaTxt)));
}

// Switch on the pad of one building (one undo step).
export function padOne(id) {
  const before = snapshot(id), p = place(id);
  p.pad = Object.assign({ margin: 2, feather: 6, height: null }, p.pad || {}, { enabled: true });
  commitPlacement(id, before, `Add a pad to ${S.base.objById.get(id).name}`);
  recompose();
  document.dispatchEvent(new CustomEvent("panel-refresh"));
}

export function padAll(on) {
  const ids = S.base.meta.objects.filter((o) => o.kind === "building" && !isUnplaced(o.id) && (on || !isMoved(o.id))).map((o) => o.id);
  const before = Object.fromEntries(ids.map((id) => [id, JSON.parse(JSON.stringify(place(id)))]));
  for (const id of ids) { const p = place(id); p.pad = Object.assign({ margin: 2, feather: 6, height: null }, p.pad || {}, { enabled: on }); }
  const after = Object.fromEntries(ids.map((id) => [id, JSON.parse(JSON.stringify(place(id)))]));
  const apply = (snap) => { for (const id of ids) S.level.objects[id] = JSON.parse(JSON.stringify(snap[id])); recompose(); document.dispatchEvent(new CustomEvent("panel-refresh")); };
  history.push({ label: on ? "Pad all buildings" : "Unpad unmoved buildings", undo: () => apply(before), redo: () => apply(after) });
  apply(after);
}

// ---------------------------------------------------------------- unplaced objects
// The objects put away (left out of the level), grouped by kind with counts. Click one, then click the map to place
// it; or drag it onto the map. Which groups are open is kept while the panel redraws.
const openKinds = new Set();
export const DRAG_TYPE = "application/x-scrapedit-object";
// hints, optional: an array that takes the section's general hint instead of the panel (for a panel's ? help).
// acts, optional: { arm(id), placeHere(id) } in place of armPlace and "Place where it was" (the Objects tab's own).
export function unplacedSection(body, only = null, hints = null, acts = null) {
  const arm = acts ? acts.arm : armPlace, placeHere = acts ? acts.placeHere : (id) => { armPlace(null); holdTab(() => placeObject(id)); };
  const kinds = only ? [only] : OBJ_KINDS;
  const away = S.base.meta.objects.filter((o) => kinds.includes(o.kind) && isUnplaced(o.id));
  body.append(sub("Unplaced", away.length ? `${away.length}` : "none"));
  if (!away.length) {
    body.append(el("div", { class: "hint" }, `Nothing is unplaced${only ? ` among the ${KIND_INFO[only].label.toLowerCase()}` : ""}. Select an object and click Put away to take it off the map; it then waits here.`));
    return;
  }
  if (adding.place && kinds.includes(S.base.objById.get(adding.place).kind)) {
    const id = adding.place;
    body.append(el("div", { class: "placing" }, el("div", {}, `Click the map to place ${S.base.objById.get(id).name}.`),
      el("div", { class: "row" },
        el("button", { class: "btn", title: "Place it where it stood before it was put away", onclick: () => placeHere(id) }, "Place where it was"),
        el("button", { class: "btn", onclick: () => armPlace(null) }, "Cancel"))));
  }
  const general = "Unplaced objects are not on the map and are left out of the level. Click one, then click the map to place it, or drag it onto the map.";
  if (hints) hints.push(general); else body.append(el("div", { class: "hint" }, general));
  for (const kind of kinds) {
    const list = away.filter((o) => o.kind === kind);
    if (!list.length) continue;
    const det = el("details", { class: "unplaced", "data-kind": kind });
    det.open = !!only || openKinds.has(kind) || (adding.place && S.base.objById.get(adding.place).kind === kind);
    det.addEventListener("toggle", () => { if (det.open) openKinds.add(kind); else openKinds.delete(kind); });
    det.append(el("summary", {}, kindIcon(kind), KIND_INFO[kind].label, el("span", { class: "meta" }, String(list.length))));
    const box = el("div", { class: "list" });
    for (const o of list) {
      const it = el("div", { class: "it" + (o.id === adding.place ? " sel" : ""), draggable: "true", title: "Click, then click the map to place it; or drag it onto the map",
        "data-id": o.id, onclick: () => arm(adding.place === o.id ? null : o.id) },
        el("div", { class: "nmc" }, kindIcon(kind), o.name, o.layer === 2 ? el("span", { class: "meta" }, "  L2") : null),
        el("span", { class: "meta" }, kind === "building" ? `${o.pieces} pcs` : ""));
      it.addEventListener("dragstart", (ev) => { ev.dataTransfer.setData(DRAG_TYPE, o.id); ev.dataTransfer.effectAllowed = "move"; });
      box.append(it);
    }
    det.append(box);
    body.append(det);
  }
}
