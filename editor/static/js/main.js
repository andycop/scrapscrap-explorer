// SPDX-License-Identifier: GPL-3.0-or-later
// Bootstrap: load base data and a level, build the UI, route input to the active tool, save and autosave.
import { N, sculptClampAll, storable } from "./compose.js";
import { S, on, emit, fmt, BASE_ID, KIND_INFO, PHYS_PAINTED } from "./state.js";
import { api } from "./api.js";
import { nextSteps } from "./startgame.js";
import { modeSwitch } from "./modeswitch.js";
import { history, markDirty } from "./history.js";
import { app, setTool, stopStroke, select, updateTerrain, runAnalysis, scheduleAnalysis, isSettled, whenSettled, recompose } from "./app.js";
import { View } from "./render.js";
import { issueList, explainBuild, preflightTitle, goTo, explainInstall, explainImport, craneIndex, gameUpdateParts, gameUpdateIssue, setUpdateState } from "./problems.js";
import { metres } from "./issues.js";
import { issue } from "./issues.js";
import { el, toast, modal, prompt, closeModal, panelHead, details } from "./ui.js";
import { countdown } from "./countdown.js";
import { menuBar } from "./menu.js";
import { siteWindow, siteMenuItem } from "./site.js";
import { shareWindow } from "./siteshare.js";
import { siteSection, siteRows, siteOpenRequest, siteOpenPage } from "./siteopen.js";
import { cliffState, hitCliff, loadCliffBuild } from "./cliffs.js";
import { foundationName, theFoundation } from "./foundationnames.js";
import { watchListTitles } from "./listtitle.js";
import { layersPanel, setupLayersDrawer, updateStatus, updateCursor, updateKeys, fitKeys, validateTool, settingsTool, setFoundation } from "./panels.js";
import { makeSelectTool, DRAG_TYPE, armPlace } from "./tools/select.js";
import { ICON } from "./icons.js";
import { setupTabs, currentTab, showTab, showFirst, holdTab, restoreScroll, mark as markTabs } from "./sidetabs.js";
import { objectsPanel, objectsSame, showKind } from "./objectlist.js";
import { placeObject } from "./objects.js";
import { KIND_DRAG, dropKind, closePicker, followView, pickerState } from "./picker.js";
import { openObjectMenu, openSelectionMenu, openedJustNow } from "./objmenu.js";
import { menuOpen } from "./menu.js";
import { syncAddedCranes, overLimitIssue, farPads, padFarLimit, PAD_HI, REACH_MIN } from "./cranes.js";
import terrainTool from "./tools/terrain.js";
import sculptTool from "./tools/sculpt.js";
import roadTool from "./tools/road.js";
import pourTool from "./tools/pour.js";
import physicsTool from "./tools/physics.js";
import measureTool from "./tools/measure.js";

const TOOLS = [
  [Object.assign(makeSelectTool({ id: "select", label: "Select / move / rotate", key: "v", icon: ICON.select }), { tab: "Select" })],
  ["building", "puzzle", "relic", "crane", "safe"].map((k, n) => makeSelectTool({
    id: `kind-${k}`, label: { building: "Buildings", puzzle: "Puzzle terminals", relic: "Relics", crane: "Cranes", safe: "Safes" }[k],
    key: String(n + 1), icon: ICON[k], kinds: [k] })),
  [terrainTool, sculptTool, roadTool, pourTool, physicsTool],
  [measureTool, validateTool, settingsTool],
];

const canvas = document.getElementById("view");
app.view = new View(canvas);
for (const grp of TOOLS) for (const t of grp) { app.tools[t.id] = t; app.toolOrder.push(t.id); }

// ---------------------------------------------------------------- toolbar
function buildToolbar() {
  const bar = document.getElementById("toolbar");
  bar.replaceChildren();
  bar.setAttribute("aria-label", "Tools");
  TOOLS.forEach((grp, gi) => {
    if (gi) bar.append(el("div", { class: "grp" }));
    for (const t of grp) {
      const b = el("button", { class: "tool", "data-tool": t.id, title: `${t.label} (${t.key === "," ? "," : t.key.toUpperCase()})`, "aria-label": t.label,
        "aria-keyshortcuts": t.key === "," ? "Comma" : t.key.toUpperCase(), "aria-pressed": "false", onclick: () => setTool(t.id) });
      b.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${t.icon}</svg><span class="key" aria-hidden="true">${t.key.toUpperCase()}</span>`;
      if (t.color) b.append(el("span", { class: "dot", style: `background:${t.color}` }));
      bar.append(b);
    }
  });
}
function markTool() { for (const b of document.querySelectorAll(".tool")) { b.classList.toggle("active", b.dataset.tool === S.tool); b.setAttribute("aria-pressed", String(b.dataset.tool === S.tool)); } }

// ---------------------------------------------------------------- side column: tabs and panels
// The first tab shows the tool's panel (named after the tool, or the selected object's kind), Objects the object lists.
// Only the tab that shows is drawn; each panel keeps its own scroll position (sidetabs.js).
const optBody = document.getElementById("options-body"), optTitle = document.getElementById("options-title");
const helpSlot = document.getElementById("side-help");
function firstTabName() {
  const t = app.tools[S.tool], id = S.selection;
  if (!t || !S.base) return "Tool";
  if (id === BASE_ID && S.tool === "select") return "Base";
  const o = id && id !== BASE_ID && S.base.objById.get(id);
  if (o && (S.tool === "select" || (t.kinds || []).includes(o.kind))) return KIND_INFO[o.kind].one;
  return t.tab || t.label;
}
setupTabs(document.getElementById("side-tabs"), [
  { id: "tool", label: firstTabName, body: optBody, render: (body) => app.tools[S.tool].panel(body) },
  { id: "objects", label: () => "Objects", body: document.getElementById("objects-body"), render: objectsPanel, same: objectsSame },
], () => renderPanel(true, true));
function renderPanel(force = false, shown = false) {
  if (!S.level) return;
  updateKeys();                                        // the status bar: what the tool does with keys and mouse now
  const tab = currentTab(), body = tab.body;
  if (!force && !shown && tab.same && tab.same()) return;   // an analysis refresh that changes nothing the tab shows
  if (!force && body.contains(document.activeElement) && document.activeElement !== body && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
  const scroll = body.scrollTop;
  const a = document.activeElement, fkey = a && a.dataset && a.dataset.fkey && (body.contains(a) || optTitle.contains(a)) ? a.dataset.fkey : null;
  body.replaceChildren();
  tab.render(body);
  panelHead(helpSlot, body);
  markTabs();
  if (shown) restoreScroll(tab); else body.scrollTop = scroll;
  if (fkey) {     // the heading or ? that had the keyboard focus keeps it through the redraw
    const f = [...optTitle.querySelectorAll("[data-fkey]"), ...body.querySelectorAll("[data-fkey]")].find((x) => x.dataset.fkey === fkey);
    if (f) f.focus({ preventScroll: true });
  }
}
let panelTimer = null;
app.throttledPanel = () => { if (panelTimer) return; panelTimer = setTimeout(() => { panelTimer = null; renderPanel(); }, 120); };
app.renderLayers = () => layersPanel(document.getElementById("layers-body"));
setupLayersDrawer();
watchListTitles();                                      // a closed list that cuts its chosen entry short gives it in its tooltip
app.updateStatus = updateStatus;
new ResizeObserver(fitKeys).observe(document.getElementById("st-keys"));   // also when the cursor readout grows
app.setCursor = (c) => { c = c || ""; if (canvas.className !== c) canvas.className = c; };

document.addEventListener("panel-refresh", () => renderPanel(true));
on("tool", () => {                       // a new tool shows its panel; a kind palette (1 to 5) the list of its kind
  markTool();
  closePicker();
  const k = app.tools[S.tool].kinds;
  if (k) showKind(k[0]); else showFirst();
  renderPanel(true);
});
on("selection", () => { if (S.selection) showFirst(); renderPanel(true); });   // and so does an object selected
on("objects", () => app.throttledPanel());
on("history", () => { updateUndoButtons(); renderPanel(true); });
on("analysis", () => { updateStatus(); app.throttledPanel(); app.view.request(); });
on("dirty", updateSaveState);
on("busy", (msg) => { const h = document.getElementById("hud"); if (msg) { h.dataset.busy = "1"; h.textContent = `${msg}...`; } else { delete h.dataset.busy; app.view.hud(); } });
on("height", () => cursorSoon());


// ---------------------------------------------------------------- input
let pan = null, spaceDown = false, pointerDown = false, downAt = null;
// the Cliffs layer: hovering a cliff line shows its note, a click pins it (a click elsewhere unpins it)
function hoverCliff(ev) {
  const h = app.view.layers.cliffs.on ? hitCliff(app.view, ev.sx, ev.sy) : null, was = cliffState.hover;
  if ((h && h.c) !== (was && was.c)) { cliffState.hover = h; app.view.request(); }
}
function pinCliff(ev) {
  const h = app.view.layers.cliffs.on ? hitCliff(app.view, ev.sx, ev.sy) : null;
  if (h || cliffState.pinned) { cliffState.pinned = h; app.view.request(); }
}
// the cursor readout is DOM text, updated at most once per frame and never redraws the map
let cursorQueued = false;
function cursorSoon() {
  if (cursorQueued) return;
  cursorQueued = true;
  requestAnimationFrame(() => { cursorQueued = false; updateCursor(); });
}
function evt(e) {
  const r = canvas.getBoundingClientRect(), sx = e.clientX - r.left, sy = e.clientY - r.top;
  const [x, z] = app.view.toWorld(sx, sy);
  return { sx, sy, x, z, button: e.button, shift: e.shiftKey, alt: e.altKey, ctrl: e.ctrlKey || e.metaKey, cx: e.clientX, cy: e.clientY, type: e.type };
}
canvas.addEventListener("contextmenu", (e) => e.preventDefault());
canvas.addEventListener("pointerdown", (e) => {
  canvas.setPointerCapture(e.pointerId);
  pointerDown = true;
  const ev = evt(e);
  downAt = { sx: ev.sx, sy: ev.sy };
  if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();
  if (e.button === 1 || e.button === 2 || spaceDown || !app.tools[S.tool].down(ev)) {
    pan = { sx: ev.sx, sy: ev.sy, cx: S.view.cx, cz: S.view.cz, right: e.button === 2 };
    canvas.classList.add("grabbing");
  }
});
canvas.addEventListener("pointermove", (e) => {
  const ev = evt(e);
  S.cursor = { x: ev.x, z: ev.z };
  cursorSoon();
  if (pan) {
    S.view.cx = pan.cx - (ev.sx - pan.sx) / S.view.scale; S.view.cz = pan.cz + (ev.sy - pan.sy) / S.view.scale;
    app.view.request(); return;
  }
  app.tools[S.tool].move && app.tools[S.tool].move(ev);
  if (app.tools[S.tool].draw) app.view.request();
  if (!pointerDown) hoverCliff(ev);
});
const endPointer = (e) => {
  pointerDown = false;
  if (pan) {
    const ev = evt(e), still = e.type === "pointerup" && downAt && Math.hypot(ev.sx - downAt.sx, ev.sy - downAt.sy) < 4;
    if (still && pan.right) {                          // a right press that did not move: the menu of the object under it
      S.view.cx = pan.cx; S.view.cz = pan.cz; app.view.request();
      pan = null; canvas.classList.remove("grabbing");
      mapMenu(e, ev);
      return;
    }
    pan = null; canvas.classList.remove("grabbing");
    if (still) pinCliff(ev);                           // a click on the map that no tool used: pin or unpin a cliff note
    return;
  }
  app.tools[S.tool].up && app.tools[S.tool].up(evt(e));
};
canvas.addEventListener("pointerup", endPointer);
// The right-click menu on the map: with a select tool (Select or a kind palette), for the object (or crane pad, or the
// base) under the pointer; it selects that object first. Nothing under the pointer: no menu.
function mapMenu(e, ev) {
  const t = app.tools[S.tool];
  if (!S.level || !("kinds" in t) || building) return;
  const kinds = t.kinds;
  const id = ((!kinds || kinds.includes("crane")) && app.view.hitPad(ev.sx, ev.sy)) || app.view.hitObject(ev.sx, ev.sy, kinds);
  if (!id) return;
  if (S.selection !== id) select(id);
  openObjectMenu(id, e.clientX + 2, e.clientY + 2, null);
}
canvas.addEventListener("pointercancel", endPointer);
// A brush that acts while the button is held (Scrap pourer, Sculpt) stops when the window loses the focus or is hidden,
// and on Escape (below); a tool change and the 3D preview stop it too (app.js setTool, preview3d.js open).
window.addEventListener("blur", () => { stopStroke(); });
document.addEventListener("visibilitychange", () => { if (document.hidden) stopStroke(); });
canvas.addEventListener("pointerleave", () => { S.cursor = null; cursorSoon(); if (cliffState.hover) { cliffState.hover = null; app.view.request(); } if (app.tools[S.tool].draw) app.view.request(); });
canvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  const r = canvas.getBoundingClientRect();
  const d = e.deltaMode === 1 ? e.deltaY * 30 : e.deltaY;
  app.view.zoomAt(e.clientX - r.left, e.clientY - r.top, Math.exp(-d * 0.0015));
  followView();
}, { passive: false });

// an entry of the Unplaced list dragged onto the map: place it there
// a kind button (or the New crane row) dropped on the map: the picker at the drop point (picker.js)
canvas.addEventListener("dragover", (e) => {
  const ty = e.dataTransfer ? [...e.dataTransfer.types] : [];
  if (ty.includes(DRAG_TYPE)) { e.preventDefault(); e.dataTransfer.dropEffect = "move"; }
  else if (ty.includes(KIND_DRAG)) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; }
});
canvas.addEventListener("drop", (e) => {
  const kind = e.dataTransfer && e.dataTransfer.getData(KIND_DRAG);
  if (kind && S.level) { e.preventDefault(); e.stopPropagation(); const ev = evt(e); armPlace(null); dropKind(kind, ev.x, ev.z); return; }
  // The dragged text can come from any page or program, so it is used only when it names an object this level
  // holds itself: never a name the level's objects merely inherit (such as "__proto__").
  const id = e.dataTransfer && e.dataTransfer.getData(DRAG_TYPE);
  if (!id || !S.level || !S.base.objById.has(id) || !Object.prototype.hasOwnProperty.call(S.level.objects, id)) return;
  e.preventDefault(); e.stopPropagation();
  const ev = evt(e);
  armPlace(null);
  holdTab(() => placeObject(id, ev.x, ev.z));      // the tab it was dragged from stays in view
});

document.addEventListener("keydown", (e) => {
  if (!S.level || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
  const ctrl = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
  if (e.key === "Escape" && stopStroke()) { e.preventDefault(); return; }   // a held brush first: its press ends, what it did stays
  if (ctrl && k === "z") { e.preventDefault(); doUndo(e.shiftKey ? "redo" : "undo"); return; }
  if (ctrl && k === "y") { e.preventDefault(); doUndo("redo"); return; }
  if (ctrl && k === "s") { e.preventDefault(); save(true); return; }
  if (ctrl && !e.key.startsWith("Arrow")) return;   // Ctrl+arrows: move a crane with its pad
  if ((e.key === "ContextMenu" || (e.key === "F10" && e.shiftKey)) && !menuOpen()) {   // the selection's menu (a list row opens its own)
    e.preventDefault(); keyMenuAt = performance.now();
    if (!e.target.closest || !e.target.closest(".ol-row[data-id]")) openSelectionMenu();
    return;
  }
  if (e.key === " ") { spaceDown = true; canvas.classList.add("grab"); e.preventDefault(); return; }
  const t = app.tools[S.tool];
  if (t.onKey && t.onKey(e)) { e.preventDefault(); return; }
  if (k === "f") { app.view.fit(); return; }
  if (k === "o" && !e.repeat) { showTab("objects"); return; }
  if (e.key === "Escape" && pickerState()) { closePicker(); return; }   // an open picker first
  if (e.key === "Escape") {    // a pinned cliff note and the selection go first; with neither, Esc closes the Layers drawer
    const had = cliffState.pinned || S.selection;
    if (cliffState.pinned) { cliffState.pinned = null; app.view.request(); }
    if (S.selection) select(null);
    if (!had && app.layersOpen()) app.setLayersOpen(false);
    return;
  }
  for (const id of app.toolOrder) if (app.tools[id].key === k) { setTool(id); return; }
});
// the browser's own menu does not follow the ContextMenu key or Shift+F10 the editor has just used
let keyMenuAt = -1e9;
document.addEventListener("contextmenu", (e) => { if (performance.now() - keyMenuAt < 800 || openedJustNow()) e.preventDefault(); });
document.addEventListener("keyup", (e) => { if (e.key === " ") { spaceDown = false; canvas.classList.remove("grab"); } });

// tools declare their shortcut letter in .key and may handle keys in .onKey

// ---------------------------------------------------------------- level load / save
function normalize(doc) {
  // a level that stores no foundation is on "original" (foundations.py UNSET), never the default of new levels
  doc.settings = Object.assign({ notes: "", foundation: "original", cubes_per_cell: 3, max_walk_slope: 45, cover_min: 1, pile_volume_per_piece: S.base.meta.calibration.pile_volume_per_piece_m3, pile_blur: 1.5 }, doc.settings || {});
  doc.terrain = Object.assign({ mode: "original", seed: 1, mean: -24, broad: 7.5, rolling: 2, detail: 0.5, micro: 0.08, ridge: 1.8, edge_keep: 40, edge_blend: 100 }, doc.terrain || {});
  doc.roads ||= []; doc.objects ||= {};
  doc.pour = Object.assign({ file: "pour.f32", height_cap: 8, budget: S.base.meta.economy.loose_pieces, strokes: [] }, doc.pour || {});
  return doc;
}

// A level can hold sculpting beyond the heights the game's files can store, or values that are not numbers. Limit it
// to what the files can store on load and say so.
function limitSculpt() {
  let worst = 0;
  for (let k = 0; k < S.sculpt.length; k++) { const a = Math.abs(S.sculpt[k]); if (a > worst || a !== a) worst = a !== a ? Infinity : a; }
  const n = sculptClampAll(S.base, S.terrain, S.sculpt);
  if (!n) return;
  recompose();
  markDirty("the editor limited the level's sculpting when it opened");
  toast(`This level had sculpting that changed the ground by up to ${Number.isFinite(worst) ? worst.toFixed(0) : "an invalid number of"} m on ${n.toLocaleString("en-US")} m2. ` +
    `The game's files store ground from ${storable(S.base)[0].toFixed(0)} m to ${storable(S.base)[1].toFixed(0)} m, so the editor has limited it to that; save to keep that. Validation (K) shows the areas, with Reset sculpting here.`, true, 15000);
}

// A level made for another game version (Steam build): when nothing in it needs changing, one question, Continue
// (relabelled at the next save) or Make a copy instead; when the move loses something, a copy for the new version is
// the only way on and the original stays as it is. Off until levels record their game version (level_game_field).
async function checkLevelGame(name) {
  let m, st;
  try { [m, st] = await Promise.all([api.migration(name), api.installStatus()]); } catch (_) { return; }
  if (!st.level_game_field || m.same || !m.current || S.name !== name) return;
  const from = m.level.steam_build, to = m.current.steam_build, older = +from < +to;
  const was = older ? "the previous game version" : "another game version";
  const items = (m.report.items || []).map((x) => issue(x.level || "warning", x.what, x.why || "", x.todo || ""));
  const copyName = async () => {
    let want = null;
    await prompt("Make a copy for the new game version", `Name of the copy (made for Steam build ${to}; ${name} stays as it is). Spaces become dashes.`, `${name}-${to}`, async (text) => {
      const n = levelName(text), bad = nameError(n);
      if (bad) return bad;
      try { await api.migrate(name, n); } catch (e) { return `The copy could not be made (${e.message}). ${name} was not changed. Try another name.`; }
      want = n;
      return null;
    });
    if (!want) return;
    await loadLevel(want);
    toast(`${want} is a copy of ${name} for Steam build ${to}. ${name} is unchanged.`, false, 7000);
  };
  if (m.report.ok && m.report.clean) {
    const body = el("div", { class: "install-box" },
      el("p", {}, `This level was made for ${was} (Steam build ${from}). Nothing in it needs changing. Continue with it on the new version (Steam build ${to})?`),
      el("p", { class: "hint" }, `Continue marks it as made for build ${to} when you next save it; close without saving to leave it as it was. Make a copy instead keeps ${name} as it is and opens a copy for the new version.`));
    if (items.length) body.append(issueList(items));
    const v = await modal("Made for an earlier game version", body, [["Make a copy instead", "copy"], ["Continue", "go", true]]);
    if (S.name !== name) return;
    if (v === "copy") return copyName();
    if (v === "go") { S.level.game = { ...m.current }; markDirty("Continue: the level is marked as made for the current game version"); toast(`${name} will be saved as made for Steam build ${to}.`, false, 5000); }
    return;
  }
  const body = el("div", { class: "install-box" },
    el("p", { class: "err" }, m.report.ok
      ? `This level was made for ${was} (Steam build ${from}), and moving it to the new version (Steam build ${to}) changes or loses what is listed below. The editor makes a copy for the new version and keeps ${name} as it is.`
      : `This level was made for ${was} (Steam build ${from}) and cannot be moved to the new version (Steam build ${to}), for the reasons below. You can still look at it and edit it, but it cannot be built for the game as it is now.`),
    issueList(items));
  const v = await modal("Made for another game version", body, m.report.ok ? [["Not now", null], ["Make a copy", "copy", true]] : [["Close", null, true]]);
  if (v === "copy" && S.name === name) return copyName();
}

async function loadLevel(name) {
  hideReportBar();
  closePicker();
  emit("busy", `Loading ${name}`);
  const [doc, sculpt, pour, phys] = await Promise.all([api.level(name), api.grid(name, "sculpt").catch(() => new Float32Array(N * N)), api.grid(name, "pour"),
    api.grid(name, "physics").catch(() => new Float32Array(N * N))]);   // no physics area saved (no content): nothing painted
  S.name = name; S.level = normalize(doc); S.sculpt = sculpt; S.pour = pour;
  S.phys = phys.length === N * N ? phys : new Float32Array(N * N);
  if (phys.length && phys.length !== N * N) toast(`The physics area of ${name} could not be read, so it starts empty. Paint it again with the Physics brush (H) and save.`, true, 9000);
  syncAddedCranes();
  S.selection = null; app.view.selRoad = -1; app.view.selPoint = -1;
  S.dirty = false; S.dirtyWhy = null; S.savedAt = doc.modified;
  localStorage.setItem("scrapedit.level", name);
  history.clear();                                      // (and the empty undo stack is the level as saved)
  document.getElementById("lvl-name").textContent = name;
  updateSaveState();
  await updateTerrain();
  limitSculpt();
  checkLevelGame(name);                                 // not awaited: the level is usable while the question is open
  refreshUndoClear();
  cliffState.pinned = cliffState.hover = null;
  loadCliffBuild(name, app.view).then(() => app.renderLayers());
  scheduleAnalysis({ pour: true });                     // a new scrap grid: count it and estimate its piles again
  runAnalysis();
  app.view.invalidate("terrain", "scrap", "physarea", "ghost", "slope", "reach");
  emit("busy", null);
  renderPanel(true);
  const over = overLimitIssue();
  if (over) toast(`${over.what} ${over.why}`, true, 12000);
  const far = farPads();
  if (far.length) toast(`${far.map((c) => `${c.name}: its drop-off pad is ${c.dist.toFixed(0)} m away`).join("; ")}, out of the crane's reach. Open Validation (K) and click Plan pad.`, true, 9000);
  loadRestOffer(name);                                  // not awaited: the offer comes when the server has answered
}

// ---------------------------------------------------------------- the offer to switch a level to "rest"
// A level on the foundation "original" (stored, or none stored: normalize) is offered "rest" once: a bar over the
// map, never a window, with one button that changes the setting exactly as Level settings does (one undo step) and
// one that keeps the level as it is, which the server remembers beside the level (prompts.json, copied with it; not
// part of level.json, so no build, world file or other reader sees it). Not offered: any other foundation (so no new
// level, which starts with "rest"), and while a build, an install or a restore runs. The bar lies over the map and
// under every window; nothing is laid out around it, so no control moves when it comes or goes.
const restOffer = { name: null, asked: undefined, el: null, error: "", busy: false };   // asked: undefined until the server has said
async function loadRestOffer(name) {
  Object.assign(restOffer, { name, asked: undefined, error: "", busy: false });
  updateRestOffer();
  let asked;
  try { asked = (await api.prompts(name)).rest_offer || null; } catch (_) { return; }   // not known: not offered this time
  if (restOffer.name !== name) return;
  restOffer.asked = asked;
  updateRestOffer();
}
function updateRestOffer() {
  const show = !!S.level && restOffer.name === S.name && restOffer.asked === null && S.level.settings.foundation === "original"
    && !building && !jobRunning && !setupRunning;
  if (!show) { if (restOffer.el) { restOffer.el.remove(); restOffer.el = null; } return; }
  const name = S.name;
  const err = restOffer.error ? el("div", { class: "offer-err", role: "alert" }, restOffer.error) : null;
  const bar = el("div", { class: "offer-bar", id: "rest-offer", role: "region", "aria-label": "Foundation of this level" },
    el("div", { class: "offer-say" }, `This level uses ${theFoundation("original")}. ${theFoundation("rest").replace(/^t/, "T")} sets each crane and each moved building on a flat pad made from the level's own ground.`),
    err,
    el("div", { class: "offer-acts" },
      el("button", { class: "btn primary", id: "rest-offer-switch", title: `Sets Foundation to ${foundationName("rest")} in Level settings. Undo (Ctrl+Z) puts it back.`, ...(restOffer.busy ? { disabled: "" } : {}), onclick: () => {
        if (S.name !== name) return;
        try { setFoundation("rest"); }
        catch (e) { restOffer.error = `The level was not switched (${e.message}). You can set Foundation in Level settings instead.`; updateRestOffer(); return; }
        toast(`${name} now uses ${theFoundation("rest")}. Undo (Ctrl+Z) puts it back.`, false, 6000);
      } }, `Switch this level to ${theFoundation("rest")}`),
      el("button", { class: "btn", id: "rest-offer-keep", title: "The level stays as it is and the editor does not ask again. Foundation stays in Level settings.", ...(restOffer.busy ? { disabled: "" } : {}), onclick: async () => {
        restOffer.busy = true; restOffer.error = ""; updateRestOffer();
        try { await api.declineRestOffer(name); if (restOffer.name === name) restOffer.asked = "declined"; }
        catch (e) { if (restOffer.name === name) restOffer.error = `The editor could not note your answer (${e.message}), so it will ask again. Check that the editor still runs in its terminal, then press Keep as it is again.`; }
        restOffer.busy = false; updateRestOffer();
      } }, "Keep as it is")));
  if (restOffer.el) restOffer.el.replaceWith(bar); else document.getElementById("viewport").append(bar);
  restOffer.el = bar;
}
on("history", updateRestOffer);                          // the setting changed (here, in Level settings, by undo or redo)
document.addEventListener("panel-refresh", updateRestOffer);

let saving = null;
async function save(announce = false, asName = null) {
  if (!S.level) return;
  while (saving) await saving;
  const name = asName || S.name;
  const run = (async () => {
    // The level as it is now is what this save sends. Until the server has it, no place in the undo stack counts as
    // the saved level (an undo meanwhile marks the level as changed); once it has, the place the save started at does,
    // so undoing back to it later reads "Saved". A save of changes that fails may have written part of them: then
    // none does.
    const wasDirty = S.dirty, wasWhy = S.dirtyWhy, place = history.place;
    S.dirty = false; S.dirtyWhy = null;
    history.unsaved();
    try {
      // Save as: first a copy of the saved level under the new name, which takes along what the editor keeps beside
      // the level (source.json, its link to the level on the site, so the copy is offered "New version of" it as
      // this level is; over a level that exists, in place of that level's own). Then the level as it is here.
      if (asName && asName !== S.name) await api.copy(S.name, asName, true);
      await api.putGrid(name, "sculpt", S.sculpt);
      await api.putGrid(name, "pour", S.pour);
      await api.putGrid(name, "physics", S.phys);      // (nothing painted: the server keeps no file)
      const r = await api.putLevel(name, Object.assign({}, S.level, { name }));
      S.level.modified = r.modified; S.savedAt = r.modified;
      if (!S.dirty) history.saved(place);                // (changed again meanwhile: what was sent may be a mix)
      if (asName && restOffer.asked) api.declineRestOffer(asName).catch(() => {});   // the copy is not asked again either
      if (asName) { restOffer.name = asName; S.name = asName; S.level.name = asName; localStorage.setItem("scrapedit.level", asName); document.getElementById("lvl-name").textContent = asName; refreshUndoClear(); }
      if (announce) toast(`Saved ${name}`);
    } catch (err) {
      if (!wasDirty && !S.dirty) history.saved(place);   // nothing had changed: what was sent is the level as saved
      else if (!S.dirty) S.dirtyWhy = wasWhy;
      S.dirty = S.dirty || wasDirty;
      // a refusal of what the level holds (the server says why, in plain words) is not a connection problem
      if (err.status === 400) toast(`Not saved: ${err.message} Your changes are still in the editor; change that, then save again.`, true, 12000);
      else toast(`Saving failed (${err.message}). Your changes are still in the editor. Check that it still runs in its terminal, then press Save again.`, true, 9000);
      throw err;
    } finally { updateSaveState(); }
  })();
  saving = run;
  try { await run; } finally { saving = null; }
}
app.save = save;

// after Fit on the top bar: "Saved" with the time of the last save as its tooltip, or "Unsaved changes"
// (the longest of its words: index.html holds them again, unseen, to keep a place of that width, so nothing moves)
function updateSaveState() {
  const e = document.getElementById("save-state"), n = document.getElementById("lvl-name");
  // "Unsaved changes"; its second word is not shown in a window 1500 wide or less (editor.css, .sv-more), where the
  // bar needs the room for the PLAY | EDIT switch (the tooltip says it in full)
  if (S.dirty) e.replaceChildren("Unsaved", el("span", { class: "sv-more" }, " changes")); else e.textContent = S.savedAt ? "Saved" : "";
  // (the tooltip also names what last changed the level, so "Unsaved changes" is never without its reason)
  e.title = S.dirty ? `Not saved yet${S.savedAt ? ` (last saved ${S.savedAt.slice(11, 19)})` : ""}.${S.dirtyWhy ? ` Last change: ${S.dirtyWhy}.` : ""} Save (Ctrl+S); the editor also saves every 15 seconds.` : S.savedAt ? `Saved ${S.savedAt.slice(11, 19)}` : "";
  e.classList.toggle("dirty", S.dirty);
  n.title = S.name || "";
}

setInterval(() => { if (S.dirty && !pointerDown && !saving) save().catch(() => {}); }, 15000);
// The PLAY | EDIT switch: going to the player page saves unsaved changes first, as opening another level does; if the
// save fails, save() says why and the editor stays. The level reopens when the user comes back.
document.getElementById("mode-slot").append(modeSwitch("edit", { leave: async () => { if (S.dirty) await save(); return true; } }));
window.addEventListener("beforeunload", (e) => { if (S.dirty) { e.preventDefault(); e.returnValue = ""; } });

function doUndo(which) {
  const label = which === "undo" ? history.undo() : history.redo();
  if (label) toast(`${which === "undo" ? "Undid" : "Redid"}: ${label}`, false, 1400);
}
function updateUndoButtons() {
  const u = document.querySelector('[data-cmd="undo"]'), r = document.querySelector('[data-cmd="redo"]');
  u.disabled = !history.canUndo; r.disabled = !history.canRedo;
  u.title = history.canUndo ? `Undo ${history.peekUndo()} (Ctrl+Z)` : "Nothing to undo";
  r.title = history.canRedo ? `Redo ${history.peekRedo()} (Ctrl+Shift+Z)` : "Nothing to redo";
}

const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;
// Every level name typed in the page goes through these two: the ends trimmed and each run of spaces made one "-",
// then the server's rule (NAME_RE). nameError gives the message to show inside the window, or null.
const levelName = (text) => String(text ?? "").trim().replace(/\s+/g, "-");
// The names Windows keeps for devices: the editor's own rule (the server's too) is that no level gets one on any system.
const DEVICE_RE = /^(con|prn|aux|nul|com[0-9]|lpt[0-9])$/i;
const nameError = (name) => (!NAME_RE.test(name) ? "Level names use letters, digits, - and _"
  : DEVICE_RE.test(name) ? `${name} is a name Windows keeps for a device. Choose another name.` : null);
async function askName(title, value) {
  let name = null;
  await prompt(title, "Letters, digits, - and _. Spaces become dashes.", value, (text) => { const n = levelName(text), bad = nameError(n); if (!bad) name = n; return bad; });
  return name;
}

// The two ways to start a new level: two lines each in the window (a longer text would move its controls), and more
// as the choice's tooltip. A new level starts with the foundation "rest" (compose.py NEW_LEVEL_FOUNDATION, the
// editor's own choice), so the game's map is not the shipped map to the bit: each crane stands on a pad.
const STARTS = [
  ["map", "The game's map", `The game's map with its objects and scrap. Each crane sits on a flat pad (${foundationName("rest")}).`,
    `Starts from the game's map, with its buildings, cranes and scrap where the game has them. The editor sets each crane on a flat pad made from the ground under it, and each building too once you turn its Pad on: that is ${theFoundation("rest")}, the editor's own choice for a new level. Choose ${foundationName("original")} under Foundation in Level settings to build the map as shipped.`],
  ["blank", "Blank map", "Plain ground with nothing placed and no scrap poured; every object waits in the Unplaced list.",
    `Starts from plain ground. The level has ${theFoundation("rest")}, the editor's own choice for a new level; you can change it in Level settings.`],
];
function startChoice(value = "map") {
  const box = el("div", { class: "starts" });
  for (const [v, title, line, more] of STARTS)
    box.append(el("label", { title: more }, el("input", { type: "radio", name: "start", value: v, checked: v === value }), el("b", {}, title), el("div", { class: "hint" }, line)));
  box.value = () => box.querySelector("input:checked").value;
  return box;
}
// Name and start of a new level. create({ name, blank }) makes it while the window is open: if the name is refused,
// or create fails, the window stays open and says why. Returns { name, blank } once made, or a button value from
// extra (or null).
async function newLevelDialog(title, value, intro, extra, create) {
  const inp = el("input", { type: "text", value }), starts = startChoice();
  const body = el("div", {}, ...(intro || []), el("div", { class: "hint" }, "Start from"), starts, el("div", { class: "hint" }, "Name of the level (letters, digits, - and _; spaces become dashes)"), inp);
  let made = null;
  const v = await modal(title, body, [...(extra || [["Cancel", null]]), ["Create level", "ok", true]], { input: inp, check: async (v) => {
    if (v !== "ok") return null;
    const r = { name: levelName(inp.value), blank: starts.value() === "blank" }, bad = nameError(r.name);
    if (bad) return bad;
    try { await create(r); } catch (e) { return `Could not create the level: ${e.message}`; }
    made = r;
    return null;
  } });
  return v === "ok" ? made : v;
}
const createdText = (name, blank) => blank
  ? `Created ${name}, a blank map. Shape the landscape first; every object waits in the Unplaced list under Objects (O).` : `Created ${name}`;

// Clear map: the saved level becomes a blank map on the server (one saved change, kept for Undo clear).
async function refreshUndoClear() {
  const b = document.querySelector('[data-cmd="undoclear"]'), name = S.name;
  if (!b || !name) return;
  let info = null;
  try { info = await api.clearUndoInfo(name); } catch (_) { /* older server or no level: nothing to offer */ }
  if (S.name !== name) return;
  b.hidden = !(info && info.available);
  b.dataset.cleared = (info && info.cleared) || "";
}
const levelBusy = (e, what) => (e.status === 409 ? `Wait for the build of this level to finish, then ${what} again.` : `Try again. If it keeps failing, check that the editor still runs in its terminal.`);

const commands = {
  async new() {
    const r = await newLevelDialog("New level", `level-${new Date().toISOString().slice(0, 10)}`, null, null, async (r) => {
      if (S.dirty) await save();
      await api.newLevel(r.name, r.blank);
    });
    if (!r || typeof r !== "object") return;
    await loadLevel(r.name); app.view.fit(); toast(createdText(r.name, r.blank), false, r.blank ? 7000 : 2600);
  },
  async clearmap() {
    if (!S.level) return;
    const name = S.name, e = S.base.meta.economy;
    const body = el("div", { class: "install-box" },
      el("p", {}, `Clear map turns ${name} into a blank map:`),
      el("ul", {},
        el("li", {}, "the ground becomes plain and flat at the height of the base (blending back into the hills at the map's edge), with no sculpting and no roads;"),
        el("li", {}, "every building, crane, puzzle terminal, relic and safe is put away in the Unplaced list, keeping its place, so you can place it again;"),
        el("li", {}, "added cranes are deleted;"),
        el("li", {}, `all scrap is taken off the map: the ${fmt.int(e.loose_pieces)} loose pieces wait to be poured;`),
        el("li", {}, "the physics area painted with the Physics brush is cleared;"),
        el("li", {}, "every cliff is removed.")),
      el("p", {}, "Your notes and level settings stay. Unsaved changes are saved first."),
      el("p", {}, el("b", {}, "Undo clear"), " (next to Clear map) puts the level back as it was until you clear it again. Ctrl+Z cannot undo a clear."));
    if (await modal(`Clear the map of ${name}?`, body, [["Cancel", null, true], ["Clear the map", "ok"]]) !== "ok") return;
    try { if (S.dirty) await save(); } catch (_) { return; }          // save says why it failed
    try { await api.clearMap(name); }
    catch (err) { return errorBox("Clear map", issue("error", `The map could not be cleared (${err.message}).`, `${name} was not changed.`, levelBusy(err, "clear it"))); }
    await loadLevel(name);
    toast(`Cleared ${name}. Shape the landscape first; every object waits in the Unplaced list under Objects (O). Undo clear puts it back as it was.`, false, 8000);
  },
  async undoclear() {
    if (!S.level) return;
    const name = S.name, when_ = document.querySelector('[data-cmd="undoclear"]').dataset.cleared;
    const body = el("div", { class: "install-box" },
      el("p", {}, `Undo clear puts ${name} back as it was before Clear map${when_ ? ` (as saved ${when(when_)})` : ""}.`),
      el("p", {}, "Everything you changed since the clear is replaced."));
    if (await modal(`Undo the clear of ${name}?`, body, [["Cancel", null], ["Undo clear", "ok", true]]) !== "ok") return;
    while (saving) await saving;
    const wasDirty = S.dirty;
    S.dirty = false;                                     // the edits since the clear are replaced: no autosave meanwhile
    try { await api.undoClear(name); }
    catch (err) { S.dirty = wasDirty; updateSaveState(); refreshUndoClear(); return errorBox("Undo clear", issue("error", `The clear could not be undone (${err.message}).`, `${name} was not changed.`, levelBusy(err, "undo the clear"))); }
    await loadLevel(name);
    toast(`${name} is back as it was before the clear.`, false, 5000);
  },
  async open() {
    const [levels, examples] = await Promise.all([api.levels(), api.examples().catch(() => [])]);
    const list = el("div", { class: "list" });
    let chosen = null, example = null, fetched = null;
    for (const l of levels) list.append(el("div", { class: "it" + (l.name === S.name ? " sel" : ""), onclick: () => { chosen = l.name; document.getElementById("modal").done("ok"); } },
      el("div", {}, l.name, l.notes ? el("div", { class: "meta" }, l.notes) : null), el("span", { class: "meta" }, (l.modified || "").replace("T", " "))));
    const body = el("div", {}, list, examplesSection(examples, (e) => { example = e; document.getElementById("modal").done("ok"); }),
      siteSection(S.level ? S.name : null, (got) => { fetched = got; document.getElementById("modal").done("ok"); }, async () => { if (S.dirty) await save(); }));
    const r = await modal("Open level", body, [["Cancel", null]]);
    if (r && fetched) await importWindow(fetched, (n) => api.siteImport(fetched.id, n), true, fetched.site);
    else if (r && example) await openExample(example);
    else if (r && chosen) { if (S.dirty) await save(); await loadLevel(chosen); }
  },
  save() { return save(true); },
  async saveas() {
    const name = await askName("Save as", `${S.name}-copy`);
    if (!name) return;
    const exists = (await api.levels()).some((l) => l.name === name);
    if (exists && !(await modal("Overwrite?", el("div", {}, `A level named ${name} exists. Replace it?`), [["Cancel", null], ["Replace", "ok", true]]))) return;
    await save(true, name);
    hideReportBar();                                     // its report is of the build under the old name
  },
  undo() { doUndo("undo"); },
  redo() { doUndo("redo"); },
  fit() { app.view.fit(); },
  async build() {
    if (gameUpdated("Build")) return;
    if (!(await preflight())) return;
    const r = await runBuild();
    if (r) await afterBuild(() => this.showReport(r));
  },
  async showReport(r) {
    hideReportBar();
    let toMap = false;                                   // Show on map (or a fix) closed it: a bar brings it back
    const buttons = [["Close", null, !r.built], ["Restore original", "restore"]];
    if (r.built) buttons.push(["Install to game", "install", true]);
    const name = builtLevel(r);
    const v = await modal(r.built ? `Build finished: ${name}` : `Build finished, with problems: ${name}`, buildReport(r, () => { toMap = true; }), buttons, { locked: true, cls: "wait report" });
    if (toMap) return reportBar(r);
    if (v === "install") await installFlow();
    if (v === "restore") await restoreFlow();
  },
  install() { return installDialog(); },
  exportworld() { return exportWorld(); },
  importworld() { return pickWorld(); },
  site() { return siteWindow(); },
  // "site": Open the Site window was pressed in the Share window (not paired); the Share window closed first
  async share() { if (S.level && await shareWindow(S.name, async () => { if (S.dirty) await save(); }) === "site") return siteWindow(); },
};

// ---------------------------------------------------------------- build, install into the game, restore
// Before building: list the errors (the same clickable problems as Validation) and let the user decide.
async function preflight() {
  if (!isSettled()) {                                  // just after an edit: list the problems of the exact ground, not the estimate
    toast("Checking the level after your last change...", false, 3000);
    await whenSettled(15000);
  }
  runAnalysis();
  const errs = (S.derived.issues || []).filter((x) => x.level === "error");
  if (!errs.length) return true;
  const close = () => document.getElementById("modal").done("go");
  const blocking = errs.filter((x) => x.blocks).length;
  const body = el("div", { class: "install-box" },
    el("p", {}, blocking ? `The build will fail until ${blocking === 1 ? "this problem is" : "these problems are"} fixed. Click a problem to go to it, or use its button to fix it.`
      : "The level can be built, but these problems will show in the game. Click a problem to go to it, or use its button to fix it."),
    issueList(errs, { before: close }));
  const v = await modal(preflightTitle(errs), body, [["Cancel", null], ["Go to first problem", "first"], [blocking ? "Build anyway" : "Build", "build", !blocking]]);
  if (v === "first") goTo(errs[0]);
  return v === "build";
}

let building = false;
let buildWin = null;                                   // the build window while it shows (buildWindow)
// Levels whose last build attempt did not finish in this session: Install is not offered for them until a build
// succeeds (the server's record says the same; this also covers a server that did not answer).
const failedBuilds = new Set();

// Why a build request failed, in plain words: [reason, what to do, technical detail].
function buildFailure(e) {
  const d = e.data || {};
  if (d.crashed || /^builder crashed: /.test(e.message))
    return ["The builder stopped with an internal fault. This is not caused by a mistake in your level, and the previous build of this level is unchanged.",
      "Try again. If it keeps happening, report it to the author with the details below.", [d.message, e.message.replace(/^builder crashed: /, "")].filter(Boolean).join("\n")];
  if (e.status === 409 && /already being built/.test(e.message)) return ["This level is already being built (perhaps from another browser tab).", "Wait for that build to finish; its result shows in the Install window.", e.message];
  if (e.status === 409 && /already running/.test(e.message)) return ["Another level is being built; only one build runs at a time.", "Wait for it to finish, then build again.", e.message];
  if (e.gaveUp === "lost") return ["The editor's server is no longer building this level, but it never sent the result (it may have been restarted).",
    "Check that the editor still runs in its terminal (start it again if not), reload this page, then build again.", e.message];
  if (e.gaveUp === "stopped") return ["You stopped waiting for the build.",
    "If the editor's server is still building, the build goes on there, and the Install window shows it once it has finished. If the editor's terminal shows nothing happening, restart the editor, then build again.", e.message];
  if (e.status) return ["The editor server reported an error.", "Build again. If it keeps happening, report it to the author with the details below.", `${e.status}: ${e.message}`];
  if (e.elapsed > 2000) return ["The editor's server stopped or restarted while building, so the build was cut off.",
    "Check that the editor runs in its terminal (start it again if not), reload this page, then build again.", e.message];
  return ["The editor server could not be reached; it may have stopped.", "Check that the editor still runs in its terminal (start it again if not), reload this page, then build again.", e.message];
}

// A duration in round figures: "a few seconds", "about 40 s", "about 9 min 30 s", "about 12 min".
function aboutDuration(s) {
  if (!(s >= 0)) return "...";
  if (s < 10) return "a few seconds";
  if (s < 60) return `about ${Math.round(s / 5) * 5} s`;
  if (s < 600) { const t = Math.round(s / 10) * 10, mi = Math.floor(t / 60), se = t % 60; return `about ${mi} min${se ? ` ${se} s` : ""}`; }
  return `about ${Math.round(s / 60)} min`;
}
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

// The build window: it opens when a build starts and stays until the build's report (or the install, or the reason it
// failed) replaces it. It cannot be closed meanwhile: its one button is Cancel build, and a click outside it shakes it.
// It shows the estimate, the time left and what the build is doing, as the server reports them (api.buildProgress); the
// time left counts down between its answers (countdown.js: a small rise stops the count rather than showing).
// There is no time limit (a build's physics can take many minutes). ctl stops the wait for the build request when the
// server says it no longer builds this level, or when the user presses Stop waiting.
// The line over More detail (waitLine) says what the window knows when a wait is long, worked out again every quarter
// of a second from the server's last answer, so it goes as soon as its reason does:
//   - the server has not answered for a minute: said, with for how long, and Stop waiting offered. The line says what
//     Stop waiting does (it closes the window and does not stop the build) before it is pressed;
//   - the server answers and the build runs, but the build has reported nothing for a minute (the answer's quiet): the
//     build is in a long step and still running, with since when. Nothing to press: the build is known to run, and
//     Cancel build is there. The same when the build runs far past its estimate;
//   - the server answers but the build has reported nothing for ten minutes (the editor's choice): said, with Cancel
//     build named first and Stop waiting offered;
//   - saving the level first has taken a minute: Stop waiting offered (the build is then not started).
// Cancel build asks no question (Build again brings back all a build had done, and the physics' saved results stay):
// the server stops the build at its next safe point and leaves the level's last build as it was, and this window says
// so in place (cancelled). Pressed while the level is still being saved, the build is not started. Nothing in the
// window moves as the build goes on, so Cancel build stays where it is: the step has room for two lines and the
// line with Stop waiting has its room (three lines and the button) from the start.
// Drawn as the player page's wait panel: the level's name, its picture (from its last build) when it has one, five
// segments that fill as the server reports the share done (never going back), the step in capitals and the time left;
// the estimate, the time it has run and the step in words under More detail.
const segments = () => el("div", { class: "segs", role: "progressbar", "aria-label": "How far the build is", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": "0" },
  ...[0, 1, 2, 3, 4].map(() => el("div", { class: "seg" }, el("i", { style: "transform:scaleX(0)" }))));
function fillSegments(segs, f) {
  segs.setAttribute("aria-valuenow", String(Math.round(f * 100)));
  [...segs.children].forEach((s, i) => { s.firstChild.style.transform = `scaleX(${Math.max(0, Math.min(1, f * 5 - i))})`; });
}
// The build window's colour: the player page's sky under dust that lifts with the share done (css .bscene). With
// reduced motion the dust steps with the segments instead of fading, and the clouds stand still.
const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const buildScene = (failed = false) => el("div", { class: "bscene" + (failed ? " failed" : ""), "aria-hidden": "true" },
  el("div", { class: "bs-sky" }), el("div", { class: "bs-clouds" }), el("div", { class: "bs-dust" }), el("div", { class: "bs-veil" }));
function sceneDust(scene, f) {
  const d = 1 - (reducedMotion() ? Math.floor(f * 5 + 1e-9) / 5 : f);
  scene.style.setProperty("--dust", Math.max(0, Math.min(1, d)).toFixed(4));
}
// The level's picture for the wait panel and the failure window: a placeholder, filled in when the level has one.
function levelPicture(name) {
  const box = el("div", { class: "thumb", role: "img", "aria-label": "No picture yet" });
  api.playLevel(name).then((l) => {
    if (!l || !l.picture) return;
    const img = el("img", { class: "thumb", alt: `${name}, from its last build`, src: `${l.picture}?t=${Date.now()}` });
    img.onload = () => box.replaceWith(img);
  }).catch(() => { /* no picture then */ });
  return box;
}
// A build that will run, or ran, without physics. np is the server's answer: before a build GET /api/physics (asked
// again for every build), after it the build's without_physics (also in the Install window's build state), each with
// the cause, whether the user can fix it, why and the next step (tools/physics_check.py).
const NO_PHYSICS_SOON = "This build will run without physics.";
const NO_PHYSICS_HEAD = "Built without physics";
const NO_PHYSICS_MEANS = "The scrap was only lowered straight down, so piles keep their poured shape. The level can still be installed.";
const noPhysicsStep = (np) => `${np.why} ${np.step}${np.user_fixable ? " Then build again." : ""}`;
// Before a build: the server's answer when the level's Physics is on and no engine can be used, else null. It never
// holds a build up: no answer within two seconds, or an error, shows no note (the build's report still says it).
async function physicsBefore() {
  if (((S.level || {}).settings || {}).physics === false) return null;
  const pc = new AbortController(), tm = setTimeout(() => pc.abort(), 2000);
  try { const p = await api.physics(pc.signal); return p && p.available === false ? p : null; }
  catch (_) { return null; }
  finally { clearTimeout(tm); }
}
// The Build window's line for it. It is part of the window from the moment it opens, and the room for How to fix
// this is kept from the start (shown or not), so nothing in the window moves when it is pressed. A cause only the
// author can fix gets the one line with its next step, and nothing to open.
function physicsNote(np) {
  if (!np) return null;
  if (!np.user_fixable) return el("p", { class: "physnote warn" }, `${NO_PHYSICS_SOON} ${np.step}`);
  const fix = el("p", { class: "physfix", id: "physfix" }, noPhysicsStep(np));
  const how = el("button", { class: "how", type: "button", "aria-expanded": "false", "aria-controls": "physfix", onclick: () => {
    const open = how.getAttribute("aria-expanded") !== "true";
    how.setAttribute("aria-expanded", String(open)); fix.classList.toggle("open", open);
  } }, "How to fix this");
  return el("div", { class: "physnote" }, el("p", { class: "warn" }, NO_PHYSICS_SOON, " ", how), fix);
}
// After a build: what it means and the next step, with the builder's own line under More detail.
function noPhysicsSay(np) {
  return el("div", { class: "physnote after" }, el("p", { class: "warn" }, NO_PHYSICS_MEANS), el("p", {}, noPhysicsStep(np)),
    np.detail ? el("details", { class: "more" }, el("summary", {}, "More detail"), el("pre", {}, np.detail)) : null);
}
// The Build window's line for a long wait: [what it says, whether Stop waiting is offered], or null when there is
// nothing to say. w: sentMs (null while the level is still being saved), runS (seconds since the window opened),
// silentS (seconds since the server last answered, null when its last request was answered), running (the server's
// last answer said it builds this level), quietS (seconds since the build's last sign of life, as of now), late (the
// build runs far past its estimate).
const SILENT_S = 60, QUIET_SAY_S = 60, QUIET_OFFER_S = 600;
const howLong = (s) => (s < 120 ? `${Math.max(1, Math.round(s))} seconds` : `${Math.floor(s / 60)} minutes`);
export function waitLine(w) {
  if (w.sentMs == null) return w.runS > 60 ? ["Saving the level has taken over a minute. Stop waiting gives up on the save: the build is not started, and your changes stay in the editor, marked as unsaved.", true] : null;
  if (w.silentS != null) return w.silentS > SILENT_S ? [`The editor's server has not answered for ${howLong(w.silentS)}. Stop waiting closes this window and does not stop the build: if it is still running, the Install window shows it once it has finished.`, true] : null;
  if (!w.running) return null;
  if (w.quietS > QUIET_OFFER_S) return [`The build has reported nothing for ${howLong(w.quietS)}, though the editor's server answers. It may be in a very long step. Cancel build stops it. Stop waiting closes this window and leaves the build running.`, true];
  if (w.quietS > QUIET_SAY_S) return [`The build is in a long step and is still running: it last reported ${howLong(w.quietS)} ago.${w.late ? " It is taking longer than estimated." : ""}`, false];
  if (w.late) return ["The build is taking longer than estimated. It is still running.", false];
  return null;
}
const NOT_CANCELLED = "The build could not be cancelled and is still running. Press Cancel build to try again; the reason is under More detail.";
const CANCELLING = "Cancelling the build";              // (the server's step once it has the cancel: server.CANCELLING)
function buildWindow(name, ctl, np = null) {
  const left = el("span", {}, "working it out"), est = el("span", {}, "worked out when the build starts");
  // The room for the line and its Stop waiting is kept from the start, so nothing moves when either shows. With
  // nothing to say (and again once the wait is over) the line is hidden and inert; while Stop waiting is not offered
  // its button is hidden and disabled: not a control, and no stop for Tab.
  const why = el("span", { class: "why" }, "\u00a0");
  const stopBtn = el("button", { class: "btn", type: "button", tabindex: "-1", disabled: true, onclick: () => { if (!stopBtn.disabled && !over) { reason = "stopped"; ctl.abort(); } } }, "Stop waiting");
  const stopRow = el("p", { class: "hint stop idle nooffer", inert: true, "aria-hidden": "true" }, why, stopBtn);
  const setStopRow = (line) => {
    const [text, offer] = line || ["\u00a0", false];
    if (why.textContent !== text) why.textContent = text;
    if (!offer && document.activeElement === stopBtn) cancelBtn.focus({ preventScroll: true });   // (the focus stays in the window)
    stopBtn.disabled = !offer; stopBtn.tabIndex = offer ? 0 : -1;
    stopRow.classList.toggle("nooffer", !offer);
    stopRow.classList.toggle("idle", !line);
    if (line) { stopRow.removeAttribute("inert"); stopRow.removeAttribute("aria-hidden"); }
    else { stopRow.setAttribute("inert", ""); stopRow.setAttribute("aria-hidden", "true"); }
  };
  const idleStop = () => setStopRow(null);
  const took = el("span", {}, "0:00"), step = el("span", {}, "Saving the level");
  const segs = segments(), big = el("div", { class: "step", "aria-live": "polite" }, step.textContent);
  const setStep = (t) => { step.textContent = t; big.textContent = t; };
  const scene = buildScene(), wtag = el("div", { class: "wtag" }, "/ BUILDING:");
  const STAYS = "This window stays open until the build has finished, and the editor cannot be used meanwhile.";
  const say = el("p", {}, STAYS);
  // What the window has to say beyond its lines (why a cancel was not taken, where a work folder was left): a line of
  // More detail that is there, empty, from the start.
  const note = el("p", { class: "hint note" }, "\u00a0");
  const sayNote = (t) => { note.textContent = t || "\u00a0"; };
  const cancelBtn = el("button", { class: "btn twolabel", type: "button", onclick: () => cancel() },
    el("span", {}, "Cancel build"), el("span", {}, "Cancelling..."));    // (one size for both labels: it does not move)
  const body = el("div", { class: "install-box build-progress waitpanel" },
    scene,
    wtag,
    el("h1", {}, name),
    el("div", { class: "lead" }, levelPicture(name), segs),
    big,
    el("div", { class: "left" }, "Time left: ", left),
    physicsNote(np),
    say,
    stopRow,
    el("details", { class: "more" }, el("summary", {}, "More detail"),
      el("p", {}, `The editor is building ${name}.`),
      el("div", { class: "kv" }, el("span", {}, "Estimated in all"), est, el("span", {}, "Running for"), took, el("span", {}, "Now"), step),
      el("p", { class: "hint" }, "Most of a large build is the physics: the poured scrap comes to rest on several processor cores at once, so the computer's fans may speed up."),
      note));
  modal(`Building ${name}`, body, [], { locked: true, cls: "wait scene", controls: [cancelBtn] });
  const t0 = performance.now();
  const count = countdown();                            // the time left between the server's answers
  let shown = 0, misses = 0, over = false, planned = null, polling = false, share = null;
  let seen = false, gone = 0, sentAt = null, failSince = null, reason = null, cancelAsked = false;
  let running = false, quiet = 0, quietAt = 0;          // the server's last answer: it builds this level; its quiet, and when
  let lastStep = step.textContent;                      // the build's own step, for when a cancel is not taken
  // Cancel build: asked of the server once the build request has gone out (before, the build is not started: runBuild),
  // and asked again by poll while the server builds this level without having it (the cancel came before the build).
  const cancel = async () => {
    if (over || cancelAsked) return;
    cancelAsked = true;
    cancelBtn.disabled = true; cancelBtn.classList.add("busy");
    setStep(CANCELLING);
    say.classList.remove("err"); say.removeAttribute("role"); sayNote("");
    say.textContent = "This window stays open until the build has stopped, and the editor cannot be used meanwhile.";
    if (sentAt == null) return;
    try { await api.buildCancel(name); }
    catch (e) {                                         // the server did not take it: Cancel build can be pressed again.
      if (over) return;                                 // Said in this window, in the line that was there (no toast)
      cancelAsked = false; cancelBtn.disabled = false; cancelBtn.classList.remove("busy");
      setStep(lastStep);
      say.textContent = NOT_CANCELLED; say.classList.add("err"); say.setAttribute("role", "alert");
      sayNote(`The cancel was not taken: ${e.message}`);
      const at = document.activeElement;                // the focus back on the button it was pressed with, unless
      if (!at || at === document.body || at === cancelBtn || !body.contains(at)) cancelBtn.focus({ preventScroll: true });   // it has gone to More detail
    }
  };
  const show = () => {
    const now = performance.now(), t = (now - t0) / 1000;
    took.textContent = clock(t);
    if (!over) setStopRow(waitLine({ sentMs: sentAt, runS: t, silentS: failSince != null ? (now - failSince) / 1000 : null, running,
      quietS: quiet + (now - quietAt) / 1000, late: planned != null && t > Math.max(2 * planned, planned + 600) }));
    if (cancelAsked) { left.textContent = "none, the build is stopping"; return; }
    const r = count.left;
    if (r == null) { if (misses > 2) left.textContent = "not known (the editor's server does not say)"; return; }
    left.textContent = r < 1 ? "finishing" : aboutDuration(r);
    // the segments never go back when the estimate grows: the server's share done, else the time run over the whole
    shown = Math.max(shown, share != null ? share : t / (t + r));
    fillSegments(segs, Math.min(shown, 0.995));
    sceneDust(scene, Math.min(shown, 0.995));
  };
  const poll = async () => {
    if (polling || over) return;                        // one request at a time, each given up after 10 s
    polling = true;
    const pc = new AbortController(), tm = setTimeout(() => pc.abort(), 10000);
    try {
      const p = await api.buildProgress(pc.signal);
      misses = 0; failSince = null;                      // (the line about a server that does not answer goes at once)
      if (over) return;
      running = !!p.running && p.level === name;
      if (running) { quiet = +p.quiet || 0; quietAt = performance.now(); }
      setTimeout(show, 0);                               // after this answer is taken in
      if (!p.running || p.level !== name) {             // the server builds nothing, or another level: after it was
        // seen building this one, or a minute after the request went out, four answers in a row end the wait
        if ((seen || (sentAt != null && performance.now() - sentAt > 60000)) && ++gone >= 4) { reason = "lost"; ctl.abort(); }
        return;
      }
      seen = true; gone = 0;
      if (cancelAsked) {                                 // the step stays Cancelling the build
        if (!p.cancelling && sentAt != null) api.buildCancel(name).catch(() => { /* asked again at the next poll */ });
        return;
      }
      if (p.step) setStep(lastStep = p.step);
      if (p.fraction != null) share = p.fraction;
      if (p.planned != null) planned = p.planned;        // the plan (made again once the build knows what it moves)
      if (p.estimate != null) {                          // the plan, followed as the build goes
        est.textContent = aboutDuration(p.estimate) + ({ "last build": " (from this level's last build)", moved: " (from the scrap this build moves)",
          pieces: " (a first guess, from the scrap to pour)" }[p.basis] || "");
      }
      count.take(p.remaining);                           // a small rise stops the count, a big one is taken (countdown.js)
    } catch (_) { misses++; if (failSince == null) failSince = performance.now(); }
    finally { clearTimeout(tm); polling = false; }
  };
  const ticker = setInterval(show, 250), poller = setInterval(poll, 1500);
  poll();
  const win = {
    body,
    get reason() { return reason; },                     // why the wait was stopped: "lost", "stopped" or null
    get cancelAsked() { return cancelAsked; },           // Cancel build was pressed
    started() {
      if (over) return;
      sentAt = performance.now();
      lastStep = "Starting the build";
      if (!cancelAsked) setStep(lastStep);
    },
    stop(ok) {
      if (over) return;
      over = true;
      idleStop();
      cancelBtn.disabled = true;
      clearInterval(ticker); clearInterval(poller);
      if (ok) { show(); setStep("Finished"); left.textContent = "none"; big.classList.add("ok"); fillSegments(segs, 1); sceneDust(scene, 1); }
      else scene.classList.add("failed");                // the colour stops: grey, under all its dust
    },
    // The build stopped on Cancel build (started: its request answered cancelled), or Cancel build came while the
    // level was being saved (not started): said in this window, in place, until Close.
    // r: the build request's answer. restore_problem: the files the editor keeps about the last build could not be put
    // back (the server's own sentence); leftover: where the build's work folder still is. Both are said here, the
    // longer part in More detail's line, so the window keeps its size.
    cancelled(started, r = null) {
      win.stop(false);
      wtag.textContent = "/ CANCELLED:";
      setStep("Build cancelled");
      left.textContent = "none";
      const trouble = r && r.restore_problem, leftover = r && r.leftover;
      say.classList.remove("err"); say.removeAttribute("role");
      say.textContent = !started ? "The build was cancelled before it started. Nothing was built, and nothing was changed in the game."
        : trouble ? "The build was cancelled and nothing was changed in the game, but the editor could not tidy up fully: see More detail."
        : leftover ? "The build was cancelled. The level's last build is as it was, but a work folder was left behind: see More detail."
        : "The build was cancelled. The level's last build is as it was, and nothing was changed in the game.";
      sayNote([trouble, leftover ? `The build's work folder could not be removed and is still there: ${leftover}. The next build of this level removes it, or you can delete it.` : null].filter(Boolean).join(" "));
      if (trouble || leftover) say.classList.add("warn");
      return modal(`Build cancelled: ${name}`, body, [["Close", null, true]], { locked: true, cls: "wait scene" });
    },
  };
  buildWin = win;
  return win;
}
// After a build that went on to the install: close the build window if nothing replaced it (the install stopped
// before it showed anything).
function dropBuildWindow(win) {
  const m = document.getElementById("modal");
  if (win && !m.classList.contains("hidden") && document.getElementById("modal-body").contains(win.body)) closeModal();
}
// What follows a build (the report, the install) replaces the build window. If it fails before it shows anything,
// the window closes and a message says so, instead of staying open with nothing to press.
async function afterBuild(next) {
  const win = buildWin;                                  // the window of the build that has just ended
  try { await next(); }
  catch (e) { dropBuildWindow(win); toast(`Something went wrong after the build: ${e.message}`, true, 8000); }
  finally { dropBuildWindow(win); }
}
// The level a build result is of (the open level can differ by then).
const builtLevel = (r) => (r && r.report && r.report.level) || S.name;

// After Show on map in a build report: a bar over the map brings the same report back. It goes when it is closed,
// when the report opens again, when another build starts, when another level is opened or when the level is saved
// under another name.
let reportBarEl = null;
function hideReportBar() {
  if (reportBarEl) { reportBarEl.remove(); reportBarEl = null; }
}
function reportBar(r) {
  hideReportBar();
  const name = builtLevel(r), banner = document.getElementById("game-banner");
  reportBarEl = el("div", { class: "report-bar" },
    el("span", {}, r.built ? `Build of ${name} finished` : `Build of ${name} finished, with problems`),
    el("button", { class: "btn primary", onclick: () => {
      hideReportBar();
      if (S.name === name) commands.showReport(r);
      else toast(`That report is of the build of ${name}; the open level is ${S.name}.`, true, 6000);
    } }, "Back to the build report"),
    el("button", { class: "btn", title: "Close this bar", onclick: hideReportBar }, "\u00d7"));
  if (banner && !banner.hidden) reportBarEl.style.top = `${banner.offsetTop + banner.offsetHeight + 8}px`;   // under the game banner
  document.getElementById("viewport").append(reportBarEl);
}

async function runBuild() {
  if (building) { toast("A build is already running", true); return null; }
  building = true;
  updateRestOffer();
  hideReportBar();
  const name = S.name, ctl = new AbortController();
  const win = buildWindow(name, ctl, await physicsBefore());
  try {
    failedBuilds.add(name);                              // until this build is known to have finished
    // the level is saved first; Stop waiting also ends that wait (the build is then not started)
    const stop = new Promise((_, no) => ctl.signal.addEventListener("abort", () => no(Object.assign(new Error("stopped waiting while the level was being saved"), { aborted: true })), { once: true }));
    try { await Promise.race([save(), stop]); }
    catch (e) {
      if (!e.aborted) throw Object.assign(e, { saveFailed: true });
      markDirty("a save that was stopped before the editor's server confirmed it");   // it may not have reached the server
      throw Object.assign(e, { gaveUp: win.reason, notStarted: true });
    }
    if (win.cancelAsked) {                               // Cancel build while the level was being saved: not started
      failedBuilds.delete(name);
      await win.cancelled(false);
      return null;
    }
    win.started();
    const t0 = performance.now();
    const r = await api.build(name, ctl.signal).catch((e) => { throw Object.assign(e, { elapsed: performance.now() - t0, gaveUp: e.aborted ? win.reason : null }); });
    if (r && r.cancelled) {                              // stopped: the level's last build and its record are as they were
      failedBuilds.delete(name);
      await win.cancelled(true, r);
      return null;
    }
    if (!r || r.ok === false) throw Object.assign(new Error((r && (r.error || r.message)) || "the build gave no result"), { data: r || {} });
    failedBuilds.delete(name);
    win.stop(true);
    loadCliffBuild(name, app.view).then(() => app.renderLayers());
    if (win.cancelAsked) r.cancelAsked = true;           // it finished before the cancel reached it: its report says
    // so in a line of its own (buildReport), and no install follows
    return r;                                            // the window stays until the report or the install replaces it
  } catch (e) {
    win.stop(false);
    const stopped = e.gaveUp === "stopped", notStarted = !!e.notStarted;
    if (stopped) failedBuilds.delete(name);              // the server's record says whether it finished (or was not started)
    const [reason, todo, detail] = e.saveFailed
      ? ["The level could not be saved, so it was not built.", "Check that the editor still runs in its terminal, press Save, then build again.", e.message]
      : notStarted ? ["You stopped waiting while the level was being saved, so the build was not started.",
        "Check that the editor still runs in its terminal (start it again if not), then build again. Your changes are still in the editor, marked as unsaved.", e.message]
      : buildFailure(e);
    // the wait panel's look; the reason and what to do in view, the raw message under More detail
    await modal(notStarted ? "The build was not started" : stopped ? "Stopped waiting for the build" : "The build did not finish", el("div", { class: "install-box build-failed waitpanel" },
      buildScene(true),                                  // grey, under all its dust: nothing reads as nearly done
      el("div", { class: "wtag" }, notStarted ? "/ NOT STARTED:" : stopped ? "/ STOPPED WAITING:" : "/ NOT BUILT:"),
      el("h1", {}, name),
      el("p", { class: "err step-say" }, el("b", {}, notStarted ? "The build was not started. Nothing was changed in the game." : stopped ? "The editor stopped waiting for the build. Nothing was changed in the game." : "The build did not finish. Nothing was changed in the game.")),
      el("p", { class: "say" }, el("b", {}, "Reason: "), reason),
      el("p", { class: "say" }, el("b", {}, "What to do: "), todo),
      el("p", { class: "hint" }, notStarted ? "The level's last build, if it has one, is unchanged." : stopped ? "The Install window shows whether the build finished." : "Install is not offered for this level until a build finishes."),
      detail ? el("details", { class: "more" }, el("summary", {}, "More detail"), el("pre", {}, detail)) : null), [["Close", null, true]], { locked: true, cls: "wait scene" });
    return null;
  }
  finally { win.stop(false); building = false; updateRestOffer(); refreshGameState(); }
}

const kv = (...rows) => el("div", { class: "kv" }, ...rows.flatMap(([k, v, cls]) => [el("span", {}, k), el("span", cls ? { class: cls } : {}, v)]));
const FILES = () => el("ul", { class: "files" }, el("li", {}, "level2"), el("li", {}, "sharedassets2.assets"));
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const when = (t) => (t ? t.replace("T", " ").slice(0, 16) : "unknown time");
function buildState(b) {
  if (b && b.state === "building") return ["a build is running now", "warn"];
  if (b && b.interrupted) return ["the last build was interrupted (the editor was closed or restarted); build again", "err"];
  if (b && (b.crashed || failedBuilds.has(S.name))) return ["the last build did not finish; build again", "err"];
  if (!b || !b.exists) return ["no build yet", "warn"];
  if (b.other_game_version) return [`built ${when(b.built_at)} for another version of the game; build it again`, "err"];
  const checks = b.built === true ? "checks passed" : b.built === false ? `${plural(b.fails.length, "problem")} to fix` : "checks unknown";
  const noPhys = b.built === true && !!b.without_physics;    // usable, but never shown as a plain success
  const text = `built ${when(b.built_at)}${b.older_rule ? " by an older version of the editor" : ""}, ${b.up_to_date && !S.dirty ? "up to date" : "older than the level"}, ${checks}${noPhys ? ", built without physics" : ""}`;
  return [text, b.up_to_date && !S.dirty && b.built !== false && !noPhys ? "ok" : "warn"];
}
// A problem in a dialog: x is an issue (what, why, what to do) or a plain message from the installer.
async function errorBox(title, x) {
  if (typeof x === "string") x = explainInstall(x, title === "Restore" ? "restore" : "install");
  await modal(title, el("div", { class: "install-box" }, issueList([x])), [["Close", "ok", true]]);
}

// overview: what the game has, this level's build, and the actions
async function installDialog() {
  let st;
  try { st = await api.installStatus(S.name); } catch (e) { toast(`The editor server does not answer (${e.message}). Check that it still runs in its terminal.`, true, 8000); return; }
  showGameUpdate(st);
  if (gameUpdated("Install into the game")) return;
  const b = st.build || {}, fresh = b.exists && b.up_to_date && !S.dirty && !failedBuilds.has(S.name), blocked = fresh && b.installable !== true;
  // in view: what the game has, whether it runs, this level's build; the folders and the full "installed" line in the
  // closed Details section (a game folder that is not found stays in view)
  const folder = ["Game folder", st.game_dir + (st.game_platform ? ` (${{ windows: "Windows", linux: "Linux" }[st.game_platform] || st.game_platform} version)` : ""), st.game_dir_ok ? "" : "err"];
  const installedCls = st.installed.kind === "original" ? "" : st.installed.kind === "build" ? "ok" : "warn";
  const body = el("div", { class: "install-box" }, kv(
    ...(st.game_dir_ok ? [] : [folder]),
    ["Installed now", installedShort(st.installed), installedCls],
    ["Game", st.running ? "running (close it before installing)" : "not running", st.running ? "err" : ""],
    [`Build of ${S.name}`, ...buildState(b)]));
  body.append(details("install", "Details", (box) => box.append(kv(
    ...(st.game_dir_ok ? [folder] : []),
    ["Installed now", st.installed.label, installedCls],
    ["Backup of originals", st.backup.exists ? `${st.backup.folder}${st.backup.build ? ` (${st.backup.build})` : ""}` : `not taken yet (made in ${st.backup.folder} on the first install)`])),
  { status: "folders, backup" }));
  if (S.dirty) body.append(el("p", { class: "hint warn" }, "The level has unsaved changes; Build and install saves and builds first."));
  if (blocked && b.other_game_version) body.append(el("p", { class: "err" }, b.other_game_reason || "This build was made for another version of the game. Build the level again."));
  else if (blocked) {
    const ex = explainBuild({ fails: b.fails, warnings: [], summary: b.summary || {} });
    body.append(el("p", { class: "err" }, `This build cannot be installed: it has ${plural(ex.fails.length, "problem")}. Fix ${ex.fails.length === 1 ? "it" : "them"} (click one to go to it), then build again.`),
      issueList(ex.fails, { before: () => document.getElementById("modal").done(null) }));
  }
  const buttons = [["Cancel", null]];
  if (st.installed.kind !== "original") buttons.push(["Restore original", "restore"]);
  buttons.push(fresh && !blocked ? ["Install to game", "install", true] : ["Build and install", "build", true]);
  const v = await modal("Install into the game", body, buttons);
  if (v === "restore") return restoreFlow();
  if (v === "install") return installFlow();
  if (v === "build") {
    if (!(await preflight())) return;
    const r = await runBuild();
    if (r && r.built && !r.cancelAsked) return afterBuild(installFlow);
    if (r) return afterBuild(() => commands.showReport(r));   // problems (or Cancel build pressed): the report, no install
  }
}

async function installFlow() {
  let st;
  try { st = await api.installStatus(S.name); } catch (e) { toast(`The editor server does not answer (${e.message}). Check that it still runs in its terminal.`, true, 8000); return; }
  const b = st.build || {};
  showGameUpdate(st);
  if (gameUpdated("Install")) return;
  if (!st.game_dir_ok) return askGameFolder("Install", st.game_dir, "The editor needs it to install levels.");
  if (st.running) return errorBox("Install", "The game is running.");
  if (!b.exists) return errorBox("Install", issue("error", `${S.name} has not been built yet.`, "Only a built level can be installed.", "Click Build first, or use Build and install."));
  if (failedBuilds.has(S.name) || !b.up_to_date || S.dirty)
    return errorBox("Install", issue("error", failedBuilds.has(S.name) ? "The last build of this level did not finish."
      : !b.up_to_date && b.older_rule && !S.dirty && b.older_note == null ? "The build was made by an older version of the editor, which built some things differently." : "The build is older than the level.",
      "Only a build that finished for the level as it is saved now can be installed.", "Use Build and install."));
  if (b.other_game_version)
    return errorBox("Install", issue("error", "This build was made for another version of the game.", b.other_game_reason || "Installing it would break the game as it is now.",
      "Open the level again and choose Continue (or Make a copy) when it asks about the game version, then build it again."));
  if (b.installable !== true) {
    const ex = explainBuild({ fails: b.fails, warnings: [], summary: b.summary || {} });
    return modal("Install", el("div", { class: "install-box" },
      el("p", { class: "err" }, `This build cannot be installed: it has ${plural(ex.fails.length, "problem")}. Fix ${ex.fails.length === 1 ? "it" : "them"} (click one to go to it), then build again.`),
      issueList(ex.fails, { before: () => document.getElementById("modal").done(null) })), [["Close", null, true]]);
  }
  const body = el("div", { class: "install-box" },
    el("p", {}, `This overwrites two files in the game folder ${st.game_dir}:`), FILES(),
    el("p", {}, `with the build of level ${S.name} made ${when(b.built_at)} (${b.folder}). The game has now: ${st.installed.label}.`));
  const nw = b.built === true ? explainBuild({ fails: [], warnings: b.warnings || [], summary: b.summary || {}, without_physics: b.without_physics }).warnings.length : 0;   // notes are not warnings
  const others = nw ? ` (${plural(nw, "warning")})` : "";
  if (b.built === true && b.without_physics) body.append(el("p", { class: "warn" }, el("b", {}, `${NO_PHYSICS_HEAD}${others}. `), `${NO_PHYSICS_MEANS} ${noPhysicsStep(b.without_physics)}`));
  else if (b.built === true) body.append(el("p", { class: "ok" }, `All build checks passed${others}.`));
  else body.append(el("p", { class: "warn" }, "The results of this build's checks are not known (it was made before the editor recorded them)."));
  if (b.older_note) body.append(el("p", { class: "info" }, `Note: ${b.older_note}`));
  body.append(el("p", {}, st.backup.exists
    ? `The original files stay in ${st.backup.folder}; Restore original puts them back.`
    : `First the original files are copied to ${st.backup.folder} and checked, so Restore original can put them back.`));
  body.append(el("p", {}, el("b", {}, "Start a new game after installing."), " Saves made on another map do not match it."));
  if (await modal(`Install ${S.name} into the game?`, body, [["Cancel", null], ["Install", "ok", true]]) !== "ok") return;
  await runJob(`Installing ${S.name}`, () => api.install(S.name));
}

// The game folder is missing: ask for it here (stored by the server), never send the user to a config file.
// The editor runs on this computer, so the browser's system is the game's system (as on the first start page).
const SYS = (() => { const p = ((navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || navigator.userAgent || "").toLowerCase();
  return /mac/.test(p) ? "mac" : /win/.test(p) ? "win" : "linux"; })();
const GAME_FOLDER = {
  win: { inside: "the scrapscrap_Data folder inside it", example: "C:\\Program Files (x86)\\Steam\\steamapps\\common\\SCRAPSCRAP" },
  linux: { inside: "the scrapscrap_Data folder inside it", example: "~/.local/share/Steam/steamapps/common/SCRAPSCRAP" },
  mac: { inside: "scrapscrap.app inside it", example: "~/Library/Application Support/Steam/steamapps/common/SCRAPSCRAP" },
}[SYS];
async function askGameFolder(title, was, why) {
  const inp = el("input", { type: "text", value: "", placeholder: `for example ${GAME_FOLDER.example}` });
  const err = el("p", { class: "err" });
  const body = el("div", { class: "install-box" }, issueList([issue("error", `The game folder was not found (${was}).`, why,
    `Enter the game's folder (SCRAPSCRAP, or ${GAME_FOLDER.inside}) and click Use this folder. In Steam: right-click the game, Manage, Browse local files shows it.`)]), inp, err);
  inp.addEventListener("keydown", (e) => e.stopPropagation());
  for (;;) {
    if ((await modal(title, body, [["Cancel", null], ["Use this folder", "ok", true]])) !== "ok") return;
    try { await api.json("/api/setup", { method: "POST", body: JSON.stringify({ game_data_dir: inp.value }), headers: { "Content-Type": "application/json" } }); }
    catch (e) { err.textContent = e.message; continue; }
    toast("Game folder saved. The editor checks the game files now.", false, 5000);
    refreshGameState();
    return;
  }
}

async function restoreFlow() {
  let st;
  try { st = await api.installStatus(); } catch (e) { toast(`The editor server does not answer (${e.message}). Check that it still runs in its terminal.`, true, 8000); return; }
  showGameUpdate(st);
  if (gameUpdated("Restore")) return;
  if (!st.game_dir_ok) return askGameFolder("Restore", st.game_dir, "The editor needs it to restore the original files.");
  if (st.running) return errorBox("Restore", "The game is running.");
  if (!st.backup.exists) return errorBox("Restore", issue("error", "There is no backup of the original game files to restore from.", "The editor makes one on its first start, and none was found.",
    "Let Steam verify the game files instead (right-click the game, Properties, Installed Files, Verify integrity); that also puts the originals back."));
  const body = el("div", { class: "install-box" },
    el("p", {}, `This overwrites two files in the game folder ${st.game_dir}:`), FILES(),
    el("p", {}, `with the original files from ${st.backup.folder} (checked against their SHA256SUMS first). The game has now: ${st.installed.label}.`),
    el("p", {}, el("b", {}, "Start a new game after restoring."), " Saves made on an edited map do not match the original."));
  if (await modal("Restore the original game files?", body, [["Cancel", null], ["Restore", "ok", true]]) !== "ok") return;
  await runJob("Restoring the original files", () => api.restore());
}

// start an install or restore on the server and follow its progress
let jobRunning = false;                                 // an install or a restore runs (its window can be hidden meanwhile)
async function runJob(title, start) {
  try { await start(); } catch (e) { refreshGameState(); return errorBox(title, e.message); }
  jobRunning = true; updateRestOffer();
  try { return await followJob(title); } finally { jobRunning = false; updateRestOffer(); }
}
async function followJob(title) {
  const bar = el("div", { style: "width:0%" }), phase = el("div", { class: "hint" }, "Starting");
  const body = el("div", { class: "install-box" }, phase, el("div", { class: "meter" }, bar),
    el("div", { class: "hint" }, "This runs in the background, you can hide this and keep editing. Do not start the game until it is done."));
  modal(title, body, [["Hide", null]]);
  let j = null;
  for (;;) {
    await new Promise((r) => setTimeout(r, 300));
    try { j = (await api.installJob()).job; } catch (_) { continue; }
    if (!j) break;
    phase.textContent = `${j.phase}...`;
    bar.style.width = `${Math.min(99, (100 * j.done) / Math.max(1, j.total)).toFixed(1)}%`;
    if (j.state !== "running") break;
  }
  const shown = document.getElementById("modal-body").contains(body) && !document.getElementById("modal").classList.contains("hidden");
  if (shown) document.getElementById("modal").done(null);
  refreshGameState();
  if (!j) return;
  if (j.state === "done") {
    toast(j.message, false, 6000);
    // an install ends with the next steps and the Start SCRAPSCRAP button (startgame.js); a restore with its message
    const into = j.kind === "install" && /^level /.test(j.label || "");
    if (shown) await modal(into ? "The level is in the game" : title, el("div", { class: "install-box" },
      into ? nextSteps({ what: `Level ${j.label.slice(6)}` }) : el("p", { class: "ok" }, j.message),
      into ? el("p", { class: "hint" }, "To put the original game back later: Game menu, Install or restore original, then Restore original.") : null), [["Close", "ok", !into]]);
  }
  else await errorBox(title, j.message);
}

// What the game has installed, in a few words ("original files", "four-piles (older build)"); its label says it in full.
const installedShort = (i) => ({ original: "original files", build: i.level ? `${i.level}${i.stale ? " (older build)" : ""}` : (i.folder || "a build"), unknown: "modified (unknown)", missing: "not found", busy: "installing..." }[i.kind] || i.kind);
// what the game has installed now: the dot and tooltip of the GAME menu's button, and the menu's first line in full
async function refreshGameState() {
  const e = document.getElementById("game-state"), btn = document.getElementById("mb-game"), dot = document.getElementById("game-dot");
  try {
    const st = await api.installStatus(), i = st.installed;
    const short = installedShort(i);
    const text = `Game: ${short}${st.running ? ", running" : ""}`, title = `Installed in the game: ${i.label}${st.running ? " (the game is running)" : ""}.`;
    e.className = `game-state ${i.kind}`;
    e.replaceChildren(el("b", {}, text), el("span", {}, `${title} Click for install and restore.`));
    e.title = `${title} Click for install and restore.`;
    e.hidden = false;
    dot.className = `gdot ${i.kind}`;
    btn.title = `${text}. ${title} Click for install and restore.`;
    showGameUpdate(st);
  } catch (_) { e.replaceChildren(); e.hidden = true; dot.className = "gdot"; btn.title = "Install and restore"; }
}
// Steam updated the game past the editor's original files: a banner over the map, and Build, Install and Restore
// explain why they are off instead of starting.
// When the server has checked the updated game's files against Steam's own (update_ready), one button sets the editor
// up for the new version; if that check failed (update_problem), the banner says why and what to do by hand.
function showGameUpdate(st) {
  const msg = (st && st.game_update) || null;
  S.gameUpdate = msg;
  setUpdateState(st);
  const b = document.getElementById("game-banner");
  b.hidden = !msg;
  const reason = msg ? gameUpdateParts(msg)[0] : "";        // shown under Install in the GAME menu, which looks disabled
  for (const c of ["build", "install"]) {
    const x = document.querySelector(`[data-cmd="${c}"]`);
    x.classList.toggle("off", !!msg);
    if (msg) x.dataset.reason = reason; else delete x.dataset.reason;
  }
  if (!msg || setupRunning) return;
  if (st.update_ready) {
    const nb = st.update_build ? ` (Steam build ${st.update_build})` : "";
    b.replaceChildren(el("b", {}, `SCRAPSCRAP has been updated${nb}.`), " ",
      "Building, installing and restoring are off until the editor is set up for the new version: it backs up the new original files and reads the map from them again. Your levels are kept. ",
      el("button", { class: "btn primary", onclick: () => setupForNewGame() }, "Set up for the new game version"));
    return;
  }
  const [what, why, todo] = gameUpdateParts(msg);
  b.replaceChildren(el("b", {}, what), " ", why, " ", el("span", { class: "todo" }, todo));
}

let setupRunning = false;
async function setupForNewGame() {
  if (setupRunning) return;
  if (S.dirty) { try { await save(); } catch (e) { return errorBox("Set up for the new game version", issue("error", `Your level could not be saved first (${e.message}).`, "The editor reloads after setting up, so it saves first.", "Save the level, then try again.")); } }
  setupRunning = true;
  const line = el("p", {}, "Starting..."), bar = el("progress", { max: 1, value: 0, style: "width:100%" }), log = el("pre", { class: "setup-log" });
  const body = el("div", { class: "install-box" }, line, bar, log);
  modal("Setting up for the new game version", body, []);
  const close = () => document.getElementById("modal").done?.(null);
  try {
    await api.gameSetup();
    for (;;) {
      await new Promise((r) => setTimeout(r, 700));
      const { job: j } = await api.gameSetupJob();
      if (!j) continue;
      line.textContent = j.message || j.step || "Working...";
      if (j.steps) { bar.max = j.steps; bar.value = j.step_no ?? j.done ?? 0; }
      if (j.log) log.textContent = (Array.isArray(j.log) ? j.log : String(j.log).split("\n")).slice(-8).join("\n");
      if (j.state === "done") { line.textContent = "Done. The editor reloads with the new game version."; await new Promise((r) => setTimeout(r, 1200)); location.reload(); return; }
      if (j.state === "failed") {
        close(); setupRunning = false;
        return errorBox("Set up for the new game version", issue("error", `Setting up stopped: ${j.problem || "a check failed"}.`,
          "Nothing in the game was changed, and the editor keeps working with the previous setup.", j.todo || "Try again. If it stops at the same step, report it with the details below.", { detail: j.log ? (Array.isArray(j.log) ? j.log.join("\n") : j.log) : null }));
      }
    }
  } catch (e) {
    close(); setupRunning = false;
    return errorBox("Set up for the new game version", issue("error", `Setting up could not start (${e.message}).`, "Nothing was changed.", "Try again in a moment."));
  }
}
const gameUpdated = (title) => (S.gameUpdate ? (errorBox(title, gameUpdateIssue(S.gameUpdate)), true) : false);
document.getElementById("game-state").addEventListener("click", () => installDialog());
setInterval(refreshGameState, 30000);
window.addEventListener("focus", refreshGameState);
for (const b of document.querySelectorAll("[data-cmd]")) b.addEventListener("click", () => commands[b.dataset.cmd]());
menuBar(document.querySelectorAll("#menubar [data-menu]"));
document.getElementById("checks").addEventListener("click", () => setTool("validate"));

// ---------------------------------------------------------------- share: world files (.scrapworld, level source only)
// Author name: asked in the export dialog, remembered in this browser only (localStorage), optional.
const AUTHOR_KEY = "scrapedit.author", WORLD_MAX = 32 << 20;

async function exportWorld() {
  if (!S.level) return;
  const author = el("input", { type: "text", maxlength: 80, value: localStorage.getItem(AUTHOR_KEY) || "", placeholder: "optional" });
  const body = el("div", { class: "install-box" },
    el("p", {}, `Exports ${S.name} as ${S.name}.scrapworld: the level source only (layout, terrain edits, roads, scrap changes, the painted physics area, notes and a preview picture). No game files; whoever imports it builds it on their own machine.`),
    // a painted physics area makes the file world format 3 (editor/worldfile.py needs_format), which 1.4.2 and older refuse
    S.phys && S.phys.some((v) => v >= PHYS_PAINTED) ? el("p", { class: "warn" }, "This level has a painted physics area, so released editors up to 1.4.2 cannot open the file.") : null,
    el("div", { class: "hint" }, "Your name as the author (optional, remembered in this browser only)"), author);
  if ((await modal("Export world", body, [["Cancel", null], ["Export", "ok", true]])) !== "ok") return;
  const name = author.value.trim().slice(0, 80);
  localStorage.setItem(AUTHOR_KEY, name);
  try {
    if (S.dirty) await save();
    const blob = await api.exportWorld(S.name, name);
    const url = URL.createObjectURL(blob);
    const a = el("a", { href: url, download: `${S.name}.scrapworld` });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    toast(`Exported ${S.name}.scrapworld (${Math.ceil(blob.size / 1024)} KB)`, false, 4000);
  } catch (e) { toast(`Export failed (${e.message}). Save the level and try again.`, true, 8000); }
}

function pickWorld() {
  const inp = el("input", { type: "file", accept: ".scrapworld", style: "display:none" });
  inp.addEventListener("change", () => { const f = inp.files && inp.files[0]; inp.remove(); if (f) importWorld(f); });
  document.body.append(inp); inp.click();
}

// All text from the file goes into text nodes (el() children), never into HTML.
async function importWorld(file, open = true) {
  if (file.size > WORLD_MAX) { toast("That file is too large to be a world file", true, 6000); return null; }
  const buf = await file.arrayBuffer();
  let info;
  try { info = await api.inspectWorld(buf); } catch (e) { await errorBox("Import world", explainImport(e.message)); return null; }
  return importWindow(info, (name) => api.importWorld(buf, name), open);
}

// The import window for a checked world file (info as /api/world/inspect replies). send(name) imports it. site: the
// level site's description when the file came from the site (shown above the file's own lines). keys: modal's
// Enter options (the /site/open page passes enterAfter).
async function importWindow(info, send, open = true, site = null, keys = {}) {
  const w = info.world, c = info.counts;
  const nameIn = el("input", { type: "text", maxlength: 64, value: info.name });
  const body = el("div", { class: "install-box" },
    el("img", { src: info.preview, alt: "Preview of the world", style: "width:100%;max-width:420px;display:block;margin:0 auto 8px;border-radius:4px" }),
    site ? siteRows(site) : null,
    kv(["Name", w.name], ["Author", w.author || "(not given)"], ...(w.exported ? [["Exported", w.exported.replace("T", " ")]] : []),
      ["Scrap pieces", c.pieces.toLocaleString()], ["Added cranes", String(c.added_cranes)], ["Moved objects", String(c.moved_objects)], ...(c.unplaced_objects ? [["Unplaced objects", String(c.unplaced_objects)]] : []), ["Roads", String(c.roads)],
      ...(c.physics_m2 ? [["Physics area", `${c.physics_m2.toLocaleString()} m2 painted`]] : []),
      ...(c.base ? [["Base", [c.base.moved ? `moved ${Math.round(c.base.distance_m)} m` : null,
        c.base.lifted ? `${c.base.lift > 0 ? "raised" : "lowered"} ${Math.abs(c.base.lift).toFixed(1)} m` : null].filter(Boolean).join(", ")]] : [])),
    w.notes ? el("p", { style: "white-space:pre-wrap;max-height:120px;overflow:auto" }, w.notes) : null,
    ...info.warnings.map((m) => el("p", { class: "warn" }, m)),
    el("div", { class: "hint" }, "Import as level (an existing level is never replaced; a free name is used)"), nameIn);
  let r = null;
  const v = await modal("Import world", body, [["Cancel", null], ["Import", "ok", true]], { ...keys, input: nameIn, check: async () => {
    const want = levelName(nameIn.value), bad = want && nameError(want);
    if (bad) return bad;
    try { r = await send(want || info.name); } catch (e) { return `Not imported: ${e.message.replace(/^Not imported: /, "")}`; }
    return null;
  } });
  if (v !== "ok" || !r) return null;
  const more = (r.warnings || []).filter((m) => !info.warnings.includes(m));   // said after Import (source.json)
  if (more.length) toast(more.join(" "), true, 10000);
  if (!open) return r.name;
  try {
    if (S.dirty) await save();
    await loadLevel(r.name); app.view.fit();
    toast(`Imported as ${r.name}`, false, 4000);
    return r.name;
  } catch (e) { await errorBox("Import world", explainImport(e.message)); return null; }
}

// The example levels shipped with the editor (levels/examples), one click each: pick(example) is called by its Open
// button. An example imported before opens that level instead of importing it again.
// Each is listed by the name its level gets (blank-map, four-piles, seven-cranes, compass-test, scrap-scrap-welcome).
function examplesSection(examples, pick) {
  if (!examples.length) return null;
  const list = el("div", { class: "list examples" });
  for (const e of examples) {
    const title = e.name;
    list.append(el("div", { class: "it" },
      el("div", {}, title,
        e.description ? el("div", { class: "meta desc", title: e.description }, e.description) : null,
        e.already ? el("div", { class: "meta" }, `Already in your levels as ${e.already}`) : null),
      el("button", { type: "button", class: "btn", "aria-label": `Open ${title}`, onclick: () => pick(e) }, "Open")));
  }
  return el("div", {}, el("p", {}, el("b", {}, "Examples")), list);
}
// Open an example: the level made from it before, else import it as the Import world button does. Returns the level
// name (null if it could not be imported); with open false it is only imported.
async function openExample(e, open = true) {
  let name = e.already, note = null;
  if (!name) {
    let r;
    try { r = await api.importExample(e.file); } catch (err) { await errorBox("Import world", explainImport(err.message)); return null; }
    name = r.name;
    const warns = r.warnings || [];
    note = { text: (warns.length ? [`Imported as ${name}.`, ...warns] : [`Imported as ${name}`]).join(" "), warn: warns.length > 0 };
  }
  const say = () => { if (note) toast(note.text, note.warn, note.warn ? 12000 : 4000); };
  if (!open) { setTimeout(say, 500); return name; }
  if (S.dirty) await save();
  await loadLevel(name); app.view.fit();
  say();
  return name;
}

// No level yet (a fresh install, or every level folder removed): ask whether to make one or import a world file,
// until there is one. Returns its name.
function chooseFile() {
  return new Promise((resolve) => {
    const inp = el("input", { type: "file", accept: ".scrapworld", style: "display:none" });
    inp.addEventListener("change", () => { const f = inp.files && inp.files[0]; inp.remove(); resolve(f || null); });
    inp.addEventListener("cancel", () => { inp.remove(); resolve(null); });
    document.body.append(inp); inp.click();
  });
}
async function firstLevel() {
  emit("busy", null);
  const examples = await api.examples().catch(() => []);
  for (;;) {
    const intro = [el("p", {}, examples.length
      ? "There are no levels yet. Open one of the example levels, make a new level, or import a world file (.scrapworld) someone shared with you."
      : "There are no levels yet. Make one, or import a world file (.scrapworld) someone shared with you."),
    examplesSection(examples, (e) => document.getElementById("modal").done({ example: e }))];
    const r = await newLevelDialog("Welcome", "level-1", intro, [["Import world file", "import"]], (r) => api.newLevel(r.name, r.blank));
    if (r && r.example) {
      const name = await openExample(r.example, false);
      if (name) return name;
      continue;
    }
    if (r === "import") {
      const f = await chooseFile();
      if (f) { const name = await importWorld(f, false); if (name) return name; }
      continue;
    }
    if (!r || typeof r !== "object") continue;
    if (r.blank) setTimeout(() => toast(createdText(r.name, true), false, 7000), 500);
    return r.name;
  }
}

// drop a .scrapworld file anywhere on the window
window.addEventListener("dragover", (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) e.preventDefault(); });
window.addEventListener("drop", (e) => {
  const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
  if (!f) return;
  e.preventDefault();
  if (!S.level) return;                                 // no level yet: the welcome window has its own import button
  if (!document.getElementById("modal").classList.contains("hidden")) { toast("Close the open window first, then drop the file again", true); return; }
  if (!/\.scrapworld$/i.test(f.name)) { toast("Drop a .scrapworld file to import it", true); return; }
  importWorld(f);
});

// ---------------------------------------------------------------- build report
// The cranes as written into the build (stats.json "cranes"), in plain words. A pad more than 7 m higher than the
// crane fails the build; a lower pad is fine (release_fall: how far the load drops onto the pad).
function craneTable(rows, summary) {
  const names = craneIndex(summary);
  const tr = (cells) => el("tr", {}, ...cells.map((c) => (c && c.nodeType ? c : el("td", {}, c))));
  const t = el("table", { class: "crane-table" }, el("tr", {}, ...["Crane", "Drop-off pad", "Distance", "Load drops"].map((h) => el("th", {}, h))));
  for (const c of rows) {
    const o = names.get(c.name), name = o ? o.name : c.name.replace("Machine_", "");
    if (c.unplaced) { t.append(tr([name, el("td", { colspan: 3, class: "hint" }, "unplaced, left out of the level")])); continue; }
    const dy = c.pad_rel_height, bad = dy > PAD_HI, far = c.pad_distance > padFarLimit(o) || c.pad_distance < REACH_MIN;
    t.append(tr([name, el("td", { class: bad ? "err" : "" }, Math.abs(dy) < 0.05 ? "level with the crane" : `${metres(dy)} ${dy > 0 ? "higher" : "lower"}`),
      el("td", { class: far ? "warn" : "" }, `${c.pad_distance.toFixed(0)} m`), c.release_fall != null ? metres(c.release_fall) : ""]));
  }
  return el("div", {}, el("p", {}, el("b", {}, "Cranes"), el("span", { class: "hint", style: "margin-left:8px" }, `a pad may be at most ${PAD_HI} m higher than its crane; lower is fine`)), t);
}

const FINISHED_FIRST = "The build had finished before it could be cancelled, so this is its report. Nothing was put in the game.";
function buildReport(r, onLeave) {
  const s = r.summary || {}, n = (v) => (v === undefined || v === null ? "-" : Number(v).toLocaleString("en-US"));
  const pct = (v) => (v === undefined ? "-" : `${(100 * v).toFixed(1)}%`);
  // What a maker needs first: did it work and how long (the heading), the problems, warnings and notes, what was
  // changed or left out; the rest (the files, the checks of the build itself, the physics' tiles and processes, money
  // lines) goes into the closed Details section. A row the editor marks red or amber is always in view.
  const rows = [], MORE = new Set(["Result", "Time", "Folder", "Foundation", "Editor match", "Grid match", "This level has", "Buying everything", "Cliffs", "Checks"]);
  const row = (k, v, cls) => rows.push({ k, v, cls, more: MORE.has(k) && (k === "Result" || k === "Time" || !/err|warn/.test(cls || "")) });
  const rowMore = (k, v, cls) => rows.push({ k, v, cls, more: !/err|warn/.test(cls || "") });   // (Physics: tiles, processes)
  const noPhys = r.built && r.without_physics ? r.without_physics : null;   // usable, but never shown as a plain success
  row("Result", noPhys ? "built without physics: the scrap was only lowered" : r.built ? "built, all checks passed" : `${plural(explainBuild(r).fails.length, "problem")} found, see above`, noPhys ? "warn" : r.built ? "ok" : "err");
  row("Folder", r.written);
  if (s.unchanged) {
    row("Level", "unchanged from the original map");
    row("Files", Object.values(s.identical_to_pristine || {}).every(Boolean) ? "identical to the original game files" : "differ from the original game files", Object.values(s.identical_to_pristine || {}).every(Boolean) ? "ok" : "err");
  } else {
    const t = s.terrain || {}, b = s.buildings || {}, sc = s.scrap || {}, gf = s.grid_fidelity || {}, cl = (s.stay_put || {}).cliffs || {};
    row("Foundation", `${foundationName(s.foundation)} (${{ original: "holds in game", surface: "panel buildings collapse in game", conform: "experimental", rest: "pads from the level's own ground" }[s.foundation] || "untested"})`, s.foundation === "surface" ? "warn" : "");
    const pa = s.parity;
    if (pa) row("Editor match", `the built ground is within ${pa.max_m.toFixed(2)} m of what the editor shows`, pa.max_m > pa.fail_m ? "err" : pa.max_m > pa.warn_m ? "warn" : "ok");
    row("Terrain", t.changed ? `changed over ${n(Math.round(t.changed_area_m2))} m2, up to ${t.max_change_m.toFixed(1)} m` : "unchanged");
    const sh = b.shared_footings || [], shn = sh.reduce((a, g) => a + g.length, 0);
    const leftOut = (o) => /^(left out|not added)/.test(o.placed || ""), objRows = (s.objects || {}).rows || [];
    const bOut = objRows.filter((o) => leftOut(o) && /^building:/.test(o.id)).length;   // unplaced buildings count as untouched in the stats
    row("Buildings", `${n(b.placed_with_foundation)} placed${sh.length ? ` (${n(shn)} share ${n(sh.length)} foundations)` : ""}, ${n(b.followed_ground)} follow the ground, ` +
      `${n(Math.max(0, (b.untouched || 0) - bOut))} untouched${bOut ? `, ${n(bOut)} unplaced` : ""}`);
    row("Scrap", `${n(sc.kept_in_place)} kept, ${n(sc.poured)} poured, ${n(sc.riders_travelling)} ride on buildings`);
    if (sc.in_level != null && sc.difference_from_shipped) row("Loose scrap", `${n(sc.in_level)} pieces, ${n(Math.abs(sc.difference_from_shipped))} ${sc.difference_from_shipped > 0 ? "more" : "fewer"} than the game's ${n(sc.shipped_loose)}` +
      (sc.added ? ` (${n(sc.added)} copies added)` : ""));
    else if (sc.in_level == null && sc.left_out > 0) row("Loose scrap", `${n(sc.placed)} of the map's ${n(sc.available)} loose pieces placed, ${n(sc.left_out)} left out of the level`);
    row("Grid match", gf.measured === 0 ? "no poured scrap" : `${pct(1 - gf.misplaced_share_5m)} of pieces in the painted 5 m blocks`);
    const nOut = objRows.filter(leftOut).length;
    row("Objects", `${n(Math.max(0, ((s.objects || {}).changed || 0) - nOut))} placed in new positions`);
    const sb = s.base;                 // where the build put the base (and the player's start)
    if (sb && sb.changed) {
      const bt = sb.built || {}, d = sb.delta || [0, 0, 0], st = sb.start || {}, rb = sb.read_back;
      const parts = [];
      if (sb.moved) parts.push(`moved to ${bt.x.toFixed(1)}, ${bt.z.toFixed(1)} (${Math.hypot(d[0], d[2]).toFixed(0)} m from where the game has it)`);
      if (sb.lifted) parts.push(`${d[1] > 0 ? "raised" : "lowered"} ${Math.abs(d[1]).toFixed(1)} m`);
      if (st.x != null) parts.push(`the player starts at ${st.x.toFixed(1)}, ${st.z.toFixed(1)}` + (st.height_above_ground != null ? `, ${st.height_above_ground.toFixed(1)} m above the ground` : ""));
      row("Base", parts.join("; "), rb === "ok" || rb === undefined ? "ok" : "err");
    } else if (sb) row("Base", "where the game has it");
    const un = s.unplaced || {}, unParts = ["building", "crane", "puzzle", "relic", "safe"].filter((k) => un[k] > 0)
      .map((k) => `${n(un[k])} ${{ building: "building", crane: "crane", puzzle: "puzzle terminal", relic: "relic", safe: "safe" }[k]}${un[k] === 1 ? "" : "s"}`);
    if (unParts.length) row("Unplaced", `${unParts.join(", ")}, left out of the level`);
    const lc = s.level_contents, rs = lc && lc.resources;
    if (rs) {
      row("This level has", `RAM ${n(rs.ram.present)}, floppies ${n(rs.floppies.present)}, power cells ${n(Math.round(rs.power_cells.present))}, ` +
        `relics ${n(rs.relics.present)}, cranes ${n((lc.objects.crane.placed || 0) + (lc.objects.crane.added || 0))}, scrap pieces ${n(lc.scrap.pieces)}`);
      row("Buying everything", `power cells ${n(rs.power_cells.buy_everything)}, RAM ${n(rs.ram.buy_everything)}, floppies ${n(rs.floppies.buy_everything)}`);
    }
    row("Cliffs", `${n(cl.kept)} kept, ${n(cl.moved_with_ground)} moved, ` + (cl.removed != null || cl.sunk == null ? `${n(cl.removed)} removed` : `${n(cl.sunk)} sunk out of sight`));
    if (s.added_cranes) row("Added cranes", s.added_cranes.cranes.map((nm) => (craneIndex(s).get(nm) || {}).name || nm).join(", "), (s.added_cranes.checks_failed || []).length ? "err" : "ok");
    const ph = s.physics, parea = s.physics_area;
    if (parea && parea.moved_pieces && !parea.moved_pieces_in_area) row("Physics", `none of the ${n(parea.moved_pieces)} moved pieces was in the painted physics area (${n(parea.painted_m2)} m2), so they were only lowered onto what is under them`);
    if (ph && ph.pieces) rowMore("Physics", `${n(ph.pieces)} moved pieces ${parea ? `(those in the painted physics area, of ${n(parea.moved_pieces)} moved) ` : ""}came to rest as rigid bodies in ${n(ph.seconds)} s ` +
      (ph.engine ? `on ${ph.engine} ` : "") +
      `(${n(ph.tiles)} ${ph.tiles === 1 ? "tile" : "tiles"}${ph.tiles_reused ? `, ${n(ph.tiles_reused)} of them reused from the last build` : ""}, ${n(ph.processes)} ${ph.processes === 1 ? "process" : "processes"}); ` +
      `half moved less than ${ph.moved_sideways_m.p50.toFixed(1)} m sideways, ` +
      `the furthest ${ph.moved_sideways_m.max.toFixed(1)} m` + (ph.engine_note ? `. Not on Box3D: ${ph.engine_note}` : ""));
    const se = s.settle || {}, kn = se.kept_nearby || {};
    const hang = (se.hanging_after || 0) + (kn.hanging_after || 0) + (se.pieces_in_hanging_groups || 0);
    if (se.moved_pieces) row("Settled", `${n(se.lowered - (kn.lowered || 0))} of ${n(se.moved_pieces)} moved pieces lowered onto what is under them` +
      (se.lowered ? ` (up to ${se.max_drop_m.toFixed(1)} m)` : "") +
      (kn.lowered ? `, and ${n(kn.lowered)} left in place whose support moved away` : "") + (hang ? `, ${n(hang)} still hang` : ""), hang ? "warn" : "");
    row("Checks", `${n((s.under_terrain || {})["below_0.10"])} pieces under the ground, ${n(s.floating_replay)} floating, largest overlap ${(s.obstacle_overlap_max_m ?? 0).toFixed(2)} m`);
  }
  row("Time", `${n(s.seconds)} s`);
  const ex = explainBuild(r), close = () => { if (onLeave) onLeave(); document.getElementById("modal").done(null); };
  const kvOf = (list) => el("div", { class: "kv" }, ...list.flatMap((x) => [el("span", {}, x.k), el("span", x.cls ? { class: x.cls } : {}, x.v)]));
  const body = el("div", { class: "build-report waitpanel" });
  // the heading: did it work, and how long it took, beside the build's preview picture
  const pic = r.preview ? el("img", { class: "thumb", alt: "The built level from above", title: "Click to see it larger",
    src: `/api/levels/${encodeURIComponent(builtLevel(r))}/build/preview.png?t=${Date.now()}`, onclick: (e) => e.currentTarget.classList.toggle("large") }) : null;
  body.append(el("div", { class: "wtag" }, noPhys ? "/ BUILT, WITHOUT PHYSICS:" : r.built ? "/ BUILT:" : "/ BUILT, WITH PROBLEMS:"), el("h1", {}, builtLevel(r)),
    el("div", { class: "lead" }, pic, el("div", {},
      el("div", { class: "step " + (noPhys ? "warn" : r.built ? "ok" : "bad") }, noPhys ? NO_PHYSICS_HEAD : r.built ? "Built, all checks passed" : `${plural(ex.fails.length, "problem")} found`),
      s.seconds != null ? el("div", { class: "left" }, `in ${n(s.seconds)} s`) : null)));
  // problems first; a click on a problem's text does nothing here (the window stays); its Show on map button goes to
  // it, and a bar over the map then brings the report back (reportBar)
  // Cancel build was pressed, and the build had finished first: said here, in the report (the Build window is gone)
  if (r.cancelAsked) body.append(el("p", { class: "finished-first", role: "status" }, FINISHED_FIRST));
  if (noPhys) body.append(noPhysicsSay(noPhys));
  if (ex.fails.length) body.append(el("p", {}, el("b", { class: "err" }, ex.fails.length === 1 ? "Problem" : `${ex.fails.length} problems`),
    el("span", { class: "hint", style: "margin-left:8px" }, "fix these and build again")), issueList(ex.fails, { before: close, goButton: true }));
  if (ex.warnings.length) body.append(el("p", {}, el("b", { class: "warn" }, "Worth a look"),
    el("span", { class: "hint", style: "margin-left:8px" }, "the build works, but check these")), issueList(ex.warnings, { before: close, goButton: true }));
  if (ex.notes.length) body.append(el("p", {}, el("b", { class: "info" }, ex.notes.length === 1 ? "Note" : "Notes")), issueList(ex.notes, { before: close, goButton: true }));
  const main = rows.filter((x) => !x.more), more = rows.filter((x) => x.more);
  if (main.length) body.append(el("p", { class: "rhead" }, el("b", {}, "What the build did")), kvOf(main));
  // the cranes' table is in view when one of its figures is marked, else in Details
  const cranes = (s.cranes || []).length ? craneTable(s.cranes, s) : null, craneMarked = cranes && cranes.querySelector("td.err, td.warn");
  if (craneMarked) body.append(cranes);
  body.append(el("div", { class: "hint next" }, r.built ? "To play it: close the game, click Install to game, then start a new game. Restore original puts the shipped map back."
    : "A build with problems cannot be installed. Fix them, then build again."));
  body.append(details("build-report", "Details", (box) => {
    box.append(kvOf(more));
    if (cranes && !craneMarked) box.append(cranes);
  }, { status: "files, checks, physics" }));
  return body;
}

// ---------------------------------------------------------------- start
async function start() {
  emit("busy", "Loading base data");
  const [meta, h0, scrap0, riders] = await Promise.all([api.meta(), api.baseGrid("height"), api.baseGrid("scrap"),
    api.riders().catch((e) => { console.warn("scrap riding on buildings not available", e.message); return null; })]);
  S.base = { meta, H0: Float64Array.from(h0), scrap0, objById: new Map(meta.objects.map((o) => [o.id, o])), x0: meta.grid.x0, z0: meta.grid.z0, riders };
  buildToolbar();
  app.renderLayers();
  const siteReq = siteOpenRequest();                  // /site/open: ask before fetching; load no level before it is imported
  const opened = siteReq ? await siteOpenPage(siteReq, importWindow) : null;
  if (siteReq && !opened) return;                      // nothing imported: the page reopens as the editor
  let name = opened ? opened.name : null;
  if (opened) setTimeout(() => toast(opened.note || `Imported as ${name}`, false, opened.note ? 9000 : 4000), 500);
  if (!name) {
    const levels = await api.levels();
    const want = new URLSearchParams(location.search).get("level") || localStorage.getItem("scrapedit.level");
    name = levels.find((l) => l.name === want)?.name || levels[0]?.name;
  }
  if (!name) name = await firstLevel();
  if (name) await loadLevel(name);
  holdTab(() => setTool("select"));                    // the side column keeps the tab it showed before a reload
  app.view.fit();
  updateUndoButtons();
  window.__editor = { S, app, history, save, loadLevel, commands, isSettled };   // for scripted checks
  refreshGameState();
  siteMenuItem();
}
start().catch((e) => { console.error(e); toast(`The editor could not start (${e.message}). Reload the page; if it keeps failing, check the editor's terminal.`, true, 20000); });
