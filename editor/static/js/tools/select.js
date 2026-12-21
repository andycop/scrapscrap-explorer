// SPDX-License-Identifier: GPL-3.0-or-later
// Select / move / rotate. The same tool, filtered to one kind, serves as the palette entry for each object kind.
import { S, place, isMoved, isUnplaced, KIND_INFO, OBJ_KINDS, fmt, BASE_ID, baseAt } from "../state.js";
import { basePanel, baseSnapshot, commitBase, dragBaseTo, nudgeBase, afterBaseChange } from "../base.js";
import { app, select, recompose } from "../app.js";
import { history } from "../history.js";
import { N } from "../compose.js";
import { snapshot, commitPlacement, setPosition, setYaw, setPad, addObject, deleteObject, placeObject, afterObjectChange } from "../objects.js";
import { showTargets, hit as hitTarget, hideTargets, lastOver } from "../droptarget.js";
import { removeObject, removeKind } from "../objmenu.js";
import { padOf, planPad, yawFor, newSaveId, nextCraneName, DEFAULT_SOURCE, REACH_MIN, REACH_MAX, PAD_LO, PAD_HI, MAX_ADDED_CRANES, addedCraneCount, craneLimitText } from "../cranes.js";
import { el, toast, help } from "../ui.js";
import { holdTab } from "../sidetabs.js";
import { kindButtons } from "../objectlist.js";

// "Add crane" arms the next click on the map; so does picking an entry of the Unplaced list (adding.place: its id)
export const adding = { crane: false, place: null };
export function armPlace(id) {
  adding.place = id; adding.crane = false;
  app.setCursor(id ? "crosshair" : "");
  if (id) toast(`Click the map to place ${S.base.objById.get(id).name} (Esc cancels)`, false, 4000);
  document.dispatchEvent(new CustomEvent("panel-refresh"));
}
export function armAddCrane(on = true) {
  if (on && addedCraneCount() >= MAX_ADDED_CRANES) { toast(craneLimitText(), true, 8000); on = false; }
  adding.crane = on;
  app.setCursor(on ? "crosshair" : "");
  if (on) toast("Click the map to place the new crane (Esc cancels)", false, 4000);
  document.dispatchEvent(new CustomEvent("panel-refresh"));
}
// A new crane at x, z: a default crane (cloned from DEFAULT_SOURCE) with its pad planned, or, with like (a crane's
// id), a copy of that crane's yaw, pad offset and price from the same source. One undo step; selects it. Returns its
// id, or null when the editor's limit on added cranes is reached (then nothing changes; the message goes to onRefuse,
// a toast without it).
export function addCraneAt(x, z, { like = null, onRefuse = null } = {}) {
  if (addedCraneCount() >= MAX_ADDED_CRANES) { if (onRefuse) onRefuse(craneLimitText()); else toast(craneLimitText(), true, 8000); return null; }
  const save_id = newSaveId(), id = `crane:added:${save_id}`;
  let placement;
  if (like) {
    const lb = S.base.objById.get(like), lp = place(like), lpad = padOf(like);
    const src = S.base.objById.get(lb.added ? lp.source : lb.id) || S.base.objById.get(DEFAULT_SOURCE);
    placement = { x: Math.round(x * 100) / 100, z: Math.round(z * 100) / 100, yaw: lp.yaw, pad: null, added: true, source: src.id, save_id, name: nextCraneName() };
    placement.pad = { x: Math.round((placement.x + lpad.x - lp.x) * 100) / 100, z: Math.round((placement.z + lpad.z - lp.z) * 100) / 100 };
    if (lp.cost) placement.cost = { ...lp.cost };
  } else {
    const src = S.base.objById.get(DEFAULT_SOURCE);
    let pad = planPad(x, z);
    if (!pad) {
      pad = { x: Math.round(x * 100) / 100, z: Math.round((z + 30) * 100) / 100 };
      toast("No ground within this crane's reach is at a height its drop-off pad can use, so the pad was left 30 m up the map. Move the crane to ground nearer the level of its surroundings.", true, 9000);
    }
    placement = { x: Math.round(x * 100) / 100, z: Math.round(z * 100) / 100, yaw: yawFor(src, x, z, pad), pad,
      added: true, source: src.id, save_id, name: nextCraneName() };
  }
  addObject(id, placement, like ? `Add ${placement.name} like ${S.base.objById.get(like).name}` : `Add ${placement.name}`);
  select(id);
  return id;
}

// "Make another like this": a copy of a crane (yaw, pad offset, price) beside it, 30 m to one side of the line from
// the tower to its pad where that side stays on the map and clear of the base.
export function makeAnother(id) {
  const p = place(id), pad = padOf(id), d = Math.hypot(pad.x - p.x, pad.z - p.z) || 1;
  const ux = (pad.x - p.x) / d, uz = (pad.z - p.z) / d, b = baseAt(), { x0, z0 } = S.base, M = N;
  const spots = [[-uz, ux], [uz, -ux], [-ux, -uz], [ux, uz]].map(([ax, az]) => [p.x + ax * 30, p.z + az * 30]);
  const ok = ([x, z]) => x > x0 + 2 && x < x0 + M - 2 && z > z0 + 2 && z < z0 + M - 2 && Math.hypot(x - b.x, z - b.z) > b.radius + 2
    && [x + pad.x - p.x, z + pad.z - p.z].every((v, k) => v > (k ? z0 : x0) + 1 && v < (k ? z0 : x0) + M - 1);
  const [x, z] = spots.find(ok) || spots[0];
  return addCraneAt(x, z, { like: id });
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
        showTargets(BASE_ID); hitTarget(e.cx, e.cy);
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
        showTargets(drag.id); hitTarget(e.cx, e.cy);       // off the map: the side column or the bin removes it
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
    up(e) {
      if (!drag) return;
      const over = drag.moved && e && e.type === "pointerup" ? lastOver() : { at: null, lit: false };
      hideTargets();
      if (drag.mode === "base") {
        if (over.at) {                         // dropped on the column or the bin: the base stays where it was
          if (drag.before === undefined) delete S.level.base; else S.level.base = JSON.parse(JSON.stringify(drag.before));
          afterBaseChange();
        } else commitBase(drag.before, "Move the base");
        drag = null; return;
      }
      if (drag.mode === "move" && over.lit && removeKind(drag.id)) {
        // dropped off the map: back where the drag started without a history step, then put away or deleted, so one
        // Ctrl+Z brings it back exactly as it was (position, pad, resting scrap)
        const id = drag.id;
        S.level.objects[id] = JSON.parse(JSON.stringify(drag.before));
        afterObjectChange(id);
        drag = null;
        removeObject(id);
        return;
      }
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
        return;
      }
      if (!kinds) {      // nothing selected: the list is in the Objects tab (objectlist.js)
        body.append(el("p", { class: "lead" }, "Click an object on the map to select it. Every object is listed under Objects (O)."));
        help("select", [
          "Click an object to select it, drag to move, drag the round handle to rotate (Shift snaps to 15 degrees). Q / E rotate, arrow keys nudge. Drag empty ground to pan. The base moves the same way (click its circle); it does not turn.",
          "The level uses the objects the game ships. Move them, or put them away with Put away (they wait in the Unplaced list under Objects and are left out of the level). The Cranes palette can also add cranes.",
        ]);
        return;
      }
      kindPanel(body, kinds[0]);
    },
  };
}

// A kind palette with nothing of its kind selected: the kind's objects are in the Objects tab (the palette opens it,
// filtered to the kind); here, a line and the kind's own buttons, its hints behind ?.
function kindPanel(body, kind) {
  body.append(el("p", { class: "lead" }, `Click a ${KIND_INFO[kind].one.toLowerCase()} on the map to select it. They are listed under Objects (O).`));
  kindButtons(body, kind);
  help(`kind-${kind}`, kindHints(kind));
}

// The hints today's kind palettes showed under their lists.
export function kindHints(kind) {
  if (kind === "crane") return [`Drag a crane to move it (its drop-off pad stays; hold Ctrl to move both), drag the pad (small ring) to move the drop-off. The ring is the crane's reach (${REACH_MIN} to ${REACH_MAX} m). A pad may be at most ${PAD_HI} m higher than the crane; lower is fine. Select a crane to see in green where its pad can go. Added cranes can be deleted (Delete key), the three originals cannot.`];
  if (kind === "puzzle" || kind === "relic") return [`Meant to be buried: cover is the estimated scrap pile height over it (want ${S.level.settings.cover_min} m).`];
  if (kind === "building") {
    const on = S.base.meta.objects.filter((o) => o.kind === "building" && !isUnplaced(o.id));
    return [`${fmt.int(on.reduce((a, o) => a + o.pieces, 0))} pieces of the placed buildings count toward the total but are not pourable. Moving a building gives it a pad that flattens the ground under it. L2 = from the baked Structures layer.`];
  }
  return [];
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
// Rows of the Objects tab's list (objectlist.js) carry an unplaced object's id under this type while dragged.
export const DRAG_TYPE = "application/x-scrapedit-object";
