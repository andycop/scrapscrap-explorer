// SPDX-License-Identifier: GPL-3.0-or-later
// Showing problems: one-click fixes, the clickable problem row (validation panel, build report, pre-flight, install
// dialog), and the build's own checks turned into plain words.
import { S, place, startAt, BASE_ID } from "./state.js";
import { app, select, setTool, recompose, runAnalysis } from "./app.js";
import { history } from "./history.js";
import { snapshot, commitPlacement, setPad, resetObject } from "./objects.js";
import { planPad, clearSweep, padHeightProblem, padDistanceProblem, padFarLimit, padOf, padLift, PAD_LO, PAD_HI, PAD_FAR } from "./cranes.js";
import { issue, plural } from "./issues.js";
import { resetSculptArea } from "./sculptcheck.js";
import { moveBuildingAway, objName } from "./clash.js";
import { el, toast } from "./ui.js";

const refresh = () => document.dispatchEvent(new CustomEvent("panel-refresh"));

// ---------------------------------------------------------------- one-click fixes
export function planPadFix(id) {
  const bo = S.base.objById.get(id), p = place(id);
  const q = planPad(p.x, p.z, bo.lift, padLift(bo));
  if (!q) {
    toast(`${bo.name}: all ground within its reach is more than ${PAD_HI} m higher than the crane, so no drop-off pad there would work. Move the crane higher, to ground nearer the level of its surroundings.`, true, 10000);
    return false;
  }
  const before = snapshot(id);
  setPad(id, q.x, q.z); commitPlacement(id, before, `Plan the pad of ${bo.name}`);
  toast(`${bo.name}: drop-off pad placed ${Math.hypot(q.x - p.x, q.z - p.z).toFixed(0)} m from the crane`);
  return true;
}

export const FIXES = {
  "plan-pad": { label: "Plan pad", title: "Put the drop-off pad on a good spot within the crane's reach (one undo step)", run: (x) => planPadFix(x.id) },
  "clear-sweep": { label: "Clear sweep", title: "Lower the ground that rises into the load's path (one undo step)",
    run: async (x) => {
      const r = await clearSweep(x.id), name = S.base.objById.get(x.id).name;
      if (r.left) toast(`${name}: lowered the ground in the load's path, but ${r.left.toLocaleString("en-US")} m2 next to or under buildings stays: buildings keep the ground they stand on. ` +
        "Move the crane to higher ground, or move those buildings.", true, 10000);
      else if (r.lowered) toast(`${name}: the load's path is clear now.`, false, 4000);
    } },
  "move-building": { label: "Move building out of the way", title: "Shift the building to the nearest free spot, same heading (one undo step)",
    run: async (x) => {
      const d = await moveBuildingAway(x.building);
      if (d == null) toast(`${objName(x.building)}: no free spot within 80 m. Move it by hand, or move the other object instead.`, true, 8000);
      else { select(x.building); toast(`${objName(x.building)} moved ${d.toFixed(0)} m to the nearest free spot. Undo (Ctrl+Z) puts it back.`, false, 6000); }
    } },
  "reset-sculpt": { label: "Reset sculpting here", title: "Remove the sculpting in this area, fading out at its edge (one undo step)",
    run: async (x) => {
      const n = await resetSculptArea(x);
      toast(n ? `Removed the sculpting on ${n.toLocaleString("en-US")} m2 here. Undo (Ctrl+Z) brings it back.` : "Nothing to reset here any more.", false, 5000);
    } },
  distribute: { label: "Distribute", title: "Spread the scrap not poured yet over the existing piles (one undo step)",
    run: async () => (await import("./tools/pour.js")).distributeRemainder() },
  trim: { label: "Trim", title: "Take the extra scrap away evenly everywhere (one undo step)", run: async () => (await import("./tools/pour.js")).trimExcess() },
  "pad-one": { label: "Add pad", title: "Flatten the ground under this building (one undo step)", run: async (x) => (await import("./tools/select.js")).padOne(x.id) },
  "pad-all": { label: "Pad all", title: "Give every building a flat pad (one undo step)", run: async () => (await import("./tools/select.js")).padAll(true) },
  reset: { label: "Put back", title: "Return it to its place in the original map (one undo step)", run: (x) => resetObject(x.id) },
  "foundation-original": { label: "Use original", title: "Set the foundation to original in Level settings (one undo step)", run: () => setFoundationOriginal() },
};

function setFoundationOriginal() {
  const st = S.level.settings, before = st.foundation;
  const apply = (v) => { S.level.settings.foundation = v; app.updateStatus(); refresh(); };
  history.push({ label: "Foundation: original", undo: () => apply(before), redo: () => apply("original") });
  apply("original");
}

// ---------------------------------------------------------------- going to a problem
export function goTo(x) {
  if (x.id && S.base.objById.has(x.id)) {
    const kind = S.base.objById.get(x.id).kind;
    if (S.tool !== `kind-${kind}` && S.tool !== "select") setTool(`kind-${kind}`);
    select(x.id, { center: true });
    if (x.x !== undefined && (x.x !== place(x.id).x || x.z !== place(x.id).z)) app.view.centerOn(x.x, x.z, 2.5);
  } else if (x.id === BASE_ID) {
    if (S.tool !== "select") setTool("select");
    select(BASE_ID, { center: true, zoom: 2 });
  } else {
    if (x.tool && app.tools[x.tool] && S.tool !== x.tool) setTool(x.tool);
    if (x.x !== undefined) app.view.centerOn(x.x, x.z, 2);
  }
}

// One problem as a clickable row: what (bold), why and what to do, and the fix button.
// opts.before(): called before going to the problem or fixing it (a dialog closes itself there).
// opts.goButton: the row itself is not a link, so a click on its text does nothing; a "Show on map" button goes there.
// opts.noDetail: leave the "Technical detail" line out (Validation lists those in its closed Details section).
export function issueRow(x, opts = {}) {
  const fix = x.fix && FIXES[x.fix];
  const go = () => { opts.before && opts.before(); goTo(x); };
  const canGo = x.id || x.x !== undefined || x.tool;
  const rowGo = canGo && !opts.goButton;
  const row = el("div", { class: `issue ${x.level}` + (rowGo ? "" : " static"), onclick: rowGo ? go : null },
    el("span", { class: "ic" }),
    el("div", { class: "txt" }, el("div", { class: "what" }, x.what),
      x.why ? el("div", { class: "why" }, x.why) : null,
      x.todo ? el("div", { class: "todo" }, x.todo) : null,
      x.detail && !opts.noDetail ? el("div", { class: "detail" }, `Technical detail: ${x.detail}`) : null,
      canGo && opts.goButton ? el("button", { class: "btn go", onclick: (e) => { e.stopPropagation(); go(); } }, "Show on map") : null),
    fix ? el("button", { class: "btn", title: fix.title, onclick: async (e) => {
      e.stopPropagation(); opts.before && opts.before();
      if (x.id && S.base.objById.has(x.id)) goTo(x);
      await fix.run(x);
      runAnalysis(); refresh();
    } }, fix.label) : null);
  return row;
}

export function issueList(list, opts = {}) {
  return el("div", { class: "list issues" }, ...list.map((x) => opts.compact ? compactRow(x, opts) : issueRow(x, opts)));
}

// A compact problem row (an object panel): one line, the level dot and the editor's "what" sentence without the
// object's name (the panel heading names it), cut to fit. A click opens the full row in place, word for word, with
// its fix button; open rows stay open through the panel's redraws (by object and problem, for the session).
const openRows = new Set();
const rowKey = (x) => `${x.id || ""}|${x.fix || ""}|${x.why || x.what}`;
function compactRow(x, opts) {
  const key = rowKey(x), open = openRows.has(key);
  const name = opts.name || "", short = name && x.what.startsWith(`${name}: `) ? x.what.slice(name.length + 2) : x.what;
  const lvl = { error: "Error", warning: "Warning", info: "Note" }[x.level] || "";
  const line = el("button", { type: "button", class: "iline", "aria-expanded": String(open), title: open ? "Fold this problem" : x.what,
    "data-fkey": `issue:${key}`, onclick: (e) => { e.stopPropagation(); if (openRows.has(key)) openRows.delete(key); else openRows.add(key); refresh(); } },
  el("span", { class: "ic", role: "img", "aria-label": lvl }), el("span", { class: "iwhat" }, short), el("span", { class: "iarrow", "aria-hidden": "true" }, open ? "▾" : "▸"));
  return el("div", { class: `issue-c ${x.level}` + (open ? " open" : "") }, line, open ? issueRow(x, opts) : null);
}

// ---------------------------------------------------------------- the build's own checks, in plain words
// Crane names in the built files ("Machine_Crane (2)") to the editor's objects.
export function craneIndex(summary = {}) {
  const byGame = new Map();
  for (const o of S.base.meta.objects) if (o.kind === "crane" && !o.added) byGame.set(o.id.replace(/^crane:/, ""), o);
  for (const row of (summary.objects || {}).rows || []) {
    const m = /^added as (.+? \(\d+\))/.exec(row.placed || "");    // "added as Machine_Crane (3) (Crane 4)"
    if (m && S.base.objById.has(row.id)) byGame.set(m[1], S.base.objById.get(row.id));
  }
  return byGame;
}

const PHYSICS_FAILED = /^physics: failed/;
const AUTHOR = "If it happens again, report it to the author with the technical detail below.";

// Known builder messages (by their stable start) to plain words. n = the first number in the message.
// Steam updated the game past the editor's original files: the builder and installer refuse, and the editor shows a
// banner. One explanation for all three places.
export const GAME_UPDATED = /^SCRAPSCRAP has been updated/;
// The banner's state (main.js sets it from the install status): update_ready means the game's files check out as
// Steam's own for the new version, so the banner offers "Set up for the new game version"; otherwise update_problem
// says why not and what to do.
let updateReady = false, updateProblem = null;
export const setUpdateState = (st) => { updateReady = !!(st && st.update_ready); updateProblem = (st && st.update_problem) || null; };
export function gameUpdateParts(msg) {
  const now = /Steam build (\d+)/.exec(msg || ""), old = /from build (\d+)/.exec(msg || "");
  return [`SCRAPSCRAP has been updated${now ? ` to Steam build ${now[1]}` : ""}, and the editor is not set up for that game version yet.`,
    `The editor's copy of the original game files is from ${old ? `build ${old[1]}` : "an older build"}. Levels built from it would break the updated game, so Build, Install and Restore are switched off; nothing in the game was changed.`,
    updateReady
      ? "Keep editing and saving your levels as usual: they are safe. Click Set up for the new game version in the red banner over the map; building and installing then work again."
      : updateProblem
        ? `Keep editing and saving your levels as usual: they are safe. ${updateProblem}`
        : "Keep editing and saving your levels as usual: they are safe. Let Steam verify the game files (right-click the game, Properties, Installed Files, Verify integrity), then reload this page."];
}
export const gameUpdateIssue = (msg) => issue("error", ...gameUpdateParts(msg), { blocks: true });

const BUILD_TEXT = [
  [GAME_UPDATED, (m, level, raw) => gameUpdateIssue(raw)],
  [/^this level was made for Steam build (\d+); the game is now build (\d+)/, (m) => issue("error", `This level was made for another game version (Steam build ${m[1]}); the game is now Steam build ${m[2]}.`,
    "Building it as it is could leave out or misplace what the update changed, so nothing was built.",
    "Open the level again (or reload the page): the editor asks whether to continue with it on the new version or make a copy. Then build again.")],
  [/^the level's files cannot be read/, () => issue("error", "The level's saved files cannot be read.",
    "One of them is incomplete, for example because saving was cut short. Nothing was built.", "Reload the page, check the level, save it, and build again.")],
  [/^the builder (could not start|stopped with an error)/, () => issue("error", "The last build stopped because of a fault in the builder.",
    "This is not caused by a mistake in your level. Nothing was written, so there is no new build to install.", `Build again. ${AUTHOR}`)],
  [/^crane .+?: price (reads back as|is not valid)/, () => issue("error", "A crane's unlock price was not written correctly into the game files.",
    "The crane could cost something other than what you set.", `Check the price in the crane's panel (whole numbers, power cells 0 to 9,999, RAM 0 to 99), then build again. ${AUTHOR}`)],
  [/^the editor's base data does not match these game files/, () => issue("error", "The editor's copy of the original map does not match the game files.",
    "The game was probably updated or verified since the editor read it, so the build would not fit the game.",
    "Open Level settings, click Re-export base data (about 15 seconds), then build again.")],
  [/^the sculpting changes the ground by up to (\S+) m/, (m) => issue("error", `The saved level has sculpting that changes the ground by up to ${m[1]} m, more than an older version of the editor allowed.`,
    "Values like this come from an older editor whose brushes ran away under roads, pads and buildings; built, they would show as spikes and pits. Nothing was written.",
    "Open the level in the editor (it limits the sculpting on load), click Reset sculpting here on each sculpting entry in Validation (K), save, and build again.")],
  [/^the build was interrupted/, () => issue("error", "The last build was interrupted: the editor was closed or restarted while it ran.",
    "The build did not finish, so it cannot be installed. The game was not changed.", "Build the level again.")],
  [/^there is no record that this build finished/, () => issue("error", "This build may be incomplete.",
    "The editor has no record that it finished and passed its checks, so it will not install it.", "Build the level again.")],
  [/^the last build did not finish/, () => issue("error", "The last build did not finish.",
    "It was interrupted, so there is no usable build.", "Build the level again.")],
  [/^([\d,]+) loose scrap pieces, ([\d,]+) more than the game's ([\d,]+)/, (m, level, raw) => issue("info",
    `${m[1]} loose scrap pieces, ${m[2]} more than the game's ${m[3]}.`,
    "The build added copies of the map's own pieces for the difference. How a level with more scrap than the game was made with plays and runs is for you to find out." +
    (/Big heaps/.test(raw) ? " Big heaps slow the game while they are being disturbed, more so on slower computers." : ""),
    "", { tool: "pour", note: true })],
  [/^the pour grid holds ([\d,.]+) pieces but the map has ([\d,]+)/, (m) => {
    const have = Math.round(+m[1].replace(/,/g, "")), want = +m[2].replace(/,/g, ""), d = Math.abs(have - want);
    return issue("error", have > want ? `${plural(d, "scrap piece")} too many are placed.` : `${plural(d, "scrap piece")} are not placed yet.`,
      "The game's amount of scrap is fixed, so nothing was built.",
      have > want ? "Erase some scrap, or use Trim in Validation, until Remaining shows 0. Then build again."
        : "Pour them, or use Distribute in Validation, until Remaining shows 0. Then build again.",
      { fix: have > want ? "trim" : "distribute", tool: "pour", blocks: true });
  }],
  [/^under terrain: (\d+) poured pieces/, (m, level) => soft(level, issue("error", `${plural(+m[1], "scrap piece")} would end up partly inside the ground.`,
    "Pieces stuck in the ground can fall through the world or jump out when the game starts.",
    "Smooth the ground where that scrap lies, or move the scrap to gentler ground, then build again.", { tool: "pour" }))],
  [/^region: (\d+) poured pieces/, (m, level) => soft(level, issue("error", `${plural(+m[1], "scrap piece")} landed outside the area you painted.`,
    "There was not enough room for them where you poured.", "Spread that scrap over a slightly larger area or pour it a little lower, then build again.", { tool: "pour" }))],
  [/^floating: (\d+) poured pieces/, (m, level) => soft(level, issue("error", `${plural(+m[1], "scrap piece")} would rest well above the ground.`,
    "They hang in the air until the player comes near, then fall.", "Pour that scrap a little thinner or lower, then build again.", { tool: "pour" }))],
  [/^This build did not use the game file index/, (m, level, raw) => issue("info",
    "This build was made the slower way, without the game file index.",
    "The quick way of reading the big game file ran into a problem, so the editor threw that attempt away and built the level again the way earlier versions did. The build is complete and checked as usual; it only needed more memory and time.",
    "Nothing to do. If it happens on every build, report it to the author with the technical detail below.", { detail: raw, note: true })],
  // the physics and the settle (tools/build_level.py, the settle step): what the build did instead, in plain words
  [/^physics: MuJoCo is not installed/, (m, level, raw) => issue(level, "The scrap was only lowered, without the physics.",
    "Neither physics engine could be used: not Box3D, the physics library the game ships (the technical detail says why), nor MuJoCo, which is not installed in the editor's Python. So the scrap the build moved was lowered straight down onto what is under it: piles keep their poured shape, and stacks and pieces on slopes may not be stable.",
    "Close the editor and run in its folder .venv\\Scripts\\pip install -r requirements.txt (Windows) or .venv/bin/pip install -r requirements.txt (Linux, Mac), then start it again and build again. MuJoCo has no ready-built package for Windows on Arm or Macs with an Intel processor: there, switch Physics off in Level settings.",
    { tool: "settings", detail: raw })],
  [/^physics: MuJoCo is installed but would not load/, (m, level, raw) => issue(level, "The scrap was only lowered, without the physics.",
    "Neither physics engine could be used: not Box3D, the physics library the game ships (the technical detail says why), nor MuJoCo, which is installed but would not load. So the scrap the build moved was lowered straight down onto what is under it.",
    `Close the editor and run in its folder .venv\\Scripts\\pip install --force-reinstall -r requirements.txt (Windows) or .venv/bin/pip install --force-reinstall -r requirements.txt (Linux, Mac), then start it again and build again. ${AUTHOR}`,
    { detail: raw })],
  [PHYSICS_FAILED, (m, level, raw) => issue(level, "The physics stopped with an error, so the scrap was only lowered.",
    "The scrap the build moved was lowered straight down onto what is under it instead: piles keep their poured shape, and stacks and pieces on slopes may not be stable.",
    `Build again. If it fails again, report it to the author with the technical detail below and the editor's log: in the app, the file app.log in the logs folder of its data folder (on Windows: %LOCALAPPDATA%\\SCRAPSCRAP Levels\\logs); run from source, what its terminal shows.`, { detail: raw })],
  [/^settle: the pieces' meshes cannot be read/, (m, level, raw) => issue(level, "The scrap was left where the pour put it.",
    "The editor could not read the pieces' shapes from the game files, so the scrap the build moved did not come to rest: some of it may have air under it or lie partly in the ground.",
    `Build again. ${AUTHOR}`, { detail: raw })],
  [/^obstacles: a moved piece reaches ([\d.]+) m into/, (m, level, raw) => soft("warning", issue("warning",
    `A scrap piece came to rest ${(+m[1]).toFixed(2)} m inside the base, a crane, a puzzle terminal or a relic.`,
    "The physics holds them solid, but one piece ended up partly inside one of them.",
    "Have a look there in the game. If it matters, pour a little less scrap right next to it, then build again.", { tool: "pour", detail: raw }))],
  [/^floating: (\d+) pieces still hang more than ([\d.]+) m and (\d+) more only hold each other up/, (m, level, raw) => soft("warning", issue("warning",
    `${plural(+m[1], "scrap piece")} still ${+m[1] === 1 ? "has" : "have"} more than ${Math.round(+m[2] * 100)} cm of air under ${+m[1] === 1 ? "it" : "them"} after the build let the scrap come to rest` +
      (+m[3] ? `, and ${+m[3]} more only hold each other up.` : "."),
    "The build lowers every piece it moved onto what is under it, by the piece's shape; these it could not bring down.",
    "Have a look in the game. If they show, pour that scrap a little thinner or lower, then build again.", { tool: "pour", detail: raw }))],
  [/^obstacles: (\d+) poured pieces/, (m, level) => soft(level, issue("error", `${plural(+m[1], "scrap piece")} overlap a building or object.`,
    "When the game starts they are pushed out and can be thrown around.", "Erase or move scrap away from buildings and objects, then build again.", { tool: "pour" }))],
  [/^(surface|conform) foundation: a building piece reaches ([\d.]+) m into the ground/, (m, level) => soft(level, issue("error",
    `With the "${m[1]}" foundation a building would be pushed ${(+m[2]).toFixed(1)} m into the ground.`,
    "Buildings set into the ground like this can break apart in the game.", 'Use the "original" foundation (Level settings), then build again.',
    { fix: "foundation-original", tool: "settings" }))],
  [/^unknown foundation mode/, () => issue("error", "The level's foundation setting is not one the editor knows.",
    "The builder does not know how to set buildings on the ground.", 'Choose "original" in Level settings, then build again.', { fix: "foundation-original", tool: "settings" })],
  [/^the editor's terrain and the build's differ by up to ([\d.]+) m \(at x (-?\d+), z (-?\d+)\)/, (m, lvl) => issue(lvl,
    `The built ground differs from what the editor shows by up to ${(+m[1]).toFixed(1)} m in one place.`,
    "Things there may not sit exactly where you placed them.", lvl === "error" ? `Build again. ${AUTHOR}` : "Have a look there in the game; usually it does not matter.",
    { x: +m[2], z: +m[3] })],
  [/^added crane (crane:added:[0-9a-f]+): unknown source crane/, (m) => issue("error", `${nameOf(m[1])} could not be built.`,
    "It refers to a crane the map does not have, so the level file may be damaged or from another version.", "Delete that crane and add it again.", { id: m[1] })],
  [/^added crane (crane:added:\S+): the level has no valid save_id/, (m) => issue("error", `${nameOf(m[1])} could not be built.`,
    "Its entry in the level file is damaged.", "Delete that crane and add it again.", { id: m[1] })],
  [/^added cranes: /, () => issue("error", "Adding the new cranes to the game files went wrong.",
    "The game may misbehave or not load this level.", `Do not install this build. Build again. ${AUTHOR}`)],
  // builds made before the build named the buildings (now one note each, noContactIssues): the count only
  [/^(\d+) placed buildings have no piece touching the ground/, (m) => soft("warning", issue("warning", `${plural(+m[1], "building")} ${+m[1] === 1 ? "does" : "do"} not touch the ground.`,
    "They may float a little in the game. This build did not record which.", "Build again: the build then names each one and shows where it is.", { tool: "kind-building" }))],
  [/^(\d+) untouched buildings had their ground changed/, (m) => soft("warning", issue("warning",
    `${plural(+m[1], "building")} on ground you did not change ${+m[1] === 1 ? "stands" : "stand"} so close to another building that its foundation changed the ground under ${+m[1] === 1 ? "it" : "them"}.`,
    "They may sit a little high or low.", "Usually fine. If one looks wrong in the game, move the two a little apart or give it a pad.", { tool: "kind-building" }))],
  [/^(\d+) poured pieces found no free spot/, (m) => soft("warning", issue("warning", `${plural(+m[1], "scrap piece")} had no free spot and ${+m[1] === 1 ? "was" : "were"} put on top of a building or object.`,
    "They lie on a roof instead of on the ground.", "Usually harmless. Pour a little less scrap right next to buildings if you mind.", { tool: "pour" }))],
  [/^([\d,]+) poured scrap pieces? lies? within ([\d.]+) m of the player's start/, (m) => soft("warning", issue("warning",
    `${m[1]} poured scrap ${m[1] === "1" ? "piece lies" : "pieces lie"} within ${m[2]} m of the player's start.`,
    "The player may start inside scrap. How that plays is for you to find out.", "Nothing to do unless you want a clear start: erase the scrap at the green arrow.",
    { x: startAt().x, z: startAt().z, tool: "pour" }))],
  [/^(\S+) is seated at the editor's embedding limit: ([\d.]+) m of its ([\d.]+) m height into the ground at x (-?[\d.]+), z (-?[\d.]+)/, (m) => {
    const o = S.base.objById.get(m[1]), name = o ? o.name : m[1];
    return issue("warning", `${name} stands on ground too steep to set it in fully: it is ${(+m[2]).toFixed(2)} m into the ground on the uphill side, and its downhill side stands clear of the ground.`,
      `The editor sets an object only so deep that part of it stays above the ground: at least two thirds of a puzzle terminal's height (${(+m[3]).toFixed(1)} m here), at least a tenth of a safe's or relic's. By the editor's model of its shape, its downhill side then has air under it.`,
      "Move it to flatter ground, or flatten the ground under it, then build again.",
      o ? { id: m[1], x: +m[4], z: +m[5] } : { x: +m[4], z: +m[5] });
  }],
  [/^(\S+) reaches deeper into the ground than the editor's embedding limit: ([\d.]+) m of its ([\d.]+) m height at x (-?[\d.]+), z (-?[\d.]+)/, (m) => {
    const o = S.base.objById.get(m[1]), name = o ? o.name : m[1];
    return issue("warning", `${name} stands against ground so steep that part of it is ${(+m[2]).toFixed(2)} m into the ground.`,
      `That is deeper than the editor's limit for it (its height is ${(+m[3]).toFixed(1)} m): by the editor's model of its shape, the ground beside it rises over its side.`,
      "Move it away from the steep ground, or flatten the ground there, then build again.",
      o ? { id: m[1], x: +m[4], z: +m[5] } : { x: +m[4], z: +m[5] });
  }],
  [/^preview image not written/, () => issue("warning", "The preview picture could not be made.", "Only the picture is missing, the build itself is fine.", "Nothing to do.")],
];

function nameOf(id) { const o = S.base.objById.get(id); return o ? o.name : "An added crane"; }

// A build check about how pieces lie or look: reported as a warning (or below) it is a note, never counted or blocking.
function soft(level, x) {
  if (level === "error") return x;
  x.level = "info"; x.note = true;
  if (x.todo) { x.todo = x.todo.replace(/,? then build again\.$/, " if it matters."); x.msg = [x.what, x.why, x.todo].filter(Boolean).join(" "); }
  return x;
}

// The crane problems of a build, from the crane table in its stats (heights as written into the game files).
function craneBuildIssues(summary, level) {
  const out = [], idx = craneIndex(summary);
  for (const c of summary.cranes || []) {
    const o = idx.get(c.name), name = o ? o.name : c.name.replace("Machine_", ""), at = o ? { id: o.id, x: padOf(o.id).x, z: padOf(o.id).z } : {};
    if (level === "error") {
      const h = padHeightProblem(name, c.pad_rel_height);
      if (h) out.push(issue("error", h.what, h.why, h.todo, { ...at, fix: o ? "plan-pad" : undefined, blocks: true }));
    } else {
      const d = padDistanceProblem(name, c.pad_distance, false, padFarLimit(o));
      if (d && d.level !== "info") out.push(issue("warning", d.what, d.why, d.todo, { ...at, fix: o ? "plan-pad" : undefined }));
    }
  }
  return out;
}

// Buildings whose pieces end up under the built ground (build stats "buried_buildings", worst first): one warning
// each, which goes to the building when clicked. Builds made before the editor recorded them have none.
function buriedIssues(list) {
  return (Array.isArray(list) ? list : []).filter((e) => e && e.id).map((e) => {
    const bo = S.base.objById.get(e.id), name = bo ? bo.name : e.name || "A building";
    const nb = e.neighbour && S.base.objById.get(e.neighbour), nbName = nb ? nb.name : e.neighbour_name;
    const p = bo ? place(e.id) : { x: e.x, z: e.z };
    return issue("warning", `${name}: ${e.buried} of its ${e.pieces} pieces end up under the ground (up to ${(+e.deepest_m).toFixed(1)} m)${nbName ? `, next to ${nbName}` : ""}.`,
      "The build works, but those parts of the building are hidden in the ground.",
      nbName ? `It stands so close to ${nbName} that the ground ${nbName} keeps reaches under part of it: move the two a little apart, or have a look in the game.`
        : "Move it to flatter ground or give it a pad, or have a look in the game.",
      bo ? { id: e.id, x: p.x, z: p.z } : { x: e.x, z: e.z });
  });
}

// Buildings with no piece touching the built ground (build stats "no_contact_buildings", highest first): one note
// each, which goes to the building when clicked. Builds made before the editor recorded them give only a count.
function noContactIssues(list) {
  return (Array.isArray(list) ? list : []).filter((e) => e && e.id).map((e) => {
    const bo = S.base.objById.get(e.id), name = bo ? bo.name : e.name || "A building";
    const nb = e.neighbour && S.base.objById.get(e.neighbour), nbName = nb ? nb.name : e.neighbour_name;
    const p = bo ? place(e.id) : { x: e.x, z: e.z }, gap = (+e.gap_m).toFixed(2);
    return issue("warning", `${name} does not touch the ground: its lowest piece is ${gap} m above it.`,
      e.on_map === false ? "It stands the same way on the game's own map." : "It may float a little in the game.",
      e.on_map === false ? "Nothing to do unless it looks wrong in the game."
        : nbName ? `It stands so close to ${nbName} that the ground ${nbName} keeps reaches under part of it: move the two a little apart, or have a look in the game.`
          : "Move it to flatter ground, or have a look in the game.",
      bo ? { id: e.id, x: p.x, z: p.z } : { x: e.x, z: e.z });
  });
}

// True when the build's physics step stopped with an error (the builder's "physics: failed" warning,
// tools/build_level.py physics_failed_warning): the build is usable, but its result is not shown as a plain success.
export const physicsFailed = (warnings) => (warnings || []).some((w) => PHYSICS_FAILED.test(w));

// r: the build result ({ fails, warnings, summary }). Returns { fails: [issue], warnings: [issue] }.
export function explainBuild(r) {
  const s = r.summary || {}, res = { fails: [], warnings: [], notes: [] };
  const buried = buriedIssues(s.buried_buildings);
  const namedText = new Set([...(s.buried_buildings || []), ...(s.no_contact_buildings || [])].map((e) => e && e.text));
  res.notes.push(...buried.map((x) => soft("warning", x)));        // how a building sits: a note
  res.notes.push(...noContactIssues(s.no_contact_buildings).map((x) => soft("warning", x)));
  for (const [list, level, key] of [[r.fails || [], "error", "fails"], [r.warnings || [], "warning", "warnings"]]) {
    let craneDone = false;
    for (const raw of list) {
      if (level === "warning" && namedText.has(raw)) continue;    // listed above, one per building with a jump to it
      if (/^crane .+?: pad is /.test(raw)) {                 // crane pad rules: from the crane table, once
        if (!craneDone && (s.cranes || []).length) { res[key].push(...craneBuildIssues(s, level)); craneDone = true; continue; }
        if (craneDone) continue;
        const m = /^crane (.+?): pad is (-?[\d.+]+) m (?:from|above) the tower foot/.exec(raw);
        if (m) {
          const o = craneIndex(s).get(m[1]), name = o ? o.name : m[1].replace("Machine_", ""), h = padHeightProblem(name, parseFloat(m[2]));
          if (h) { res[key].push(issue("error", h.what, h.why, h.todo, o ? { id: o.id, fix: "plan-pad", blocks: true } : { blocks: true })); continue; }
          if (parseFloat(m[2]) < 0) {                       // an older build failed a low pad; that is allowed now
            res[key].push(issue("error", `${name}: this build was made under an older rule that did not allow a drop-off pad this low.`,
              "A pad lower than its crane is fine now: the load falls the rest of the way.", "Build the level again.", { detail: raw, ...(o ? { id: o.id } : {}) }));
            continue;
          }
        }
        const d = /^crane (.+?): pad is (?:inside the minimum reach \()?([\d.]+) m/.exec(raw);
        if (d) {
          const o = craneIndex(s).get(d[1]), name = o ? o.name : d[1].replace("Machine_", ""), p = padDistanceProblem(name, parseFloat(d[2]), false, padFarLimit(o));
          if (p) { res[key].push(issue(level, p.what, p.why, p.todo, o ? { id: o.id, fix: "plan-pad" } : {})); continue; }
        }
      }
      const known = BUILD_TEXT.find(([re]) => re.test(raw));
      if (known) { const x = known[1](known[0].exec(raw), level, raw); x.level = x.note ? "info" : level; res[x.note ? "notes" : key].push(x); continue; }
      res[key].push(issue(level, level === "error" ? "The build did not pass one of its own safety checks." : "The build noticed something unusual.",
        level === "error" ? "The built files may not work in the game." : "It may not matter in the game.",
        level === "error" ? `Do not install this build. Build again. ${AUTHOR}` : "Have a look in the game.", { detail: raw }));
    }
  }
  return res;
}

// Short label for a list of problems: "2 problems will make this build fail"
export function preflightTitle(errors) {
  const blocking = errors.filter((x) => x.blocks).length;
  if (blocking) return `${plural(blocking, "problem")} will make this build fail`;
  return `${plural(errors.length, "problem")} will cause trouble in the game`;
}

export { PAD_LO, PAD_HI, PAD_FAR };

// ---------------------------------------------------------------- install, restore and import messages
const STEAM_VERIFY = "Let Steam verify the game files (right-click the game, Properties, Installed Files, Verify integrity)";
const INSTALL_TEXT = [
  [GAME_UPDATED, (m, raw) => gameUpdateParts(raw)],
  [/^This build was made for Steam build (\d+)[^,]*, but the game and its backup are Steam build (\d+)/, (m) => [
    `This build was made for another game version (Steam build ${m[1]}); the game is now Steam build ${m[2]}.`,
    "Installing it could break the game, so nothing was changed.", "Click Build to build the level again, then Install."]],
  [/does not match its SHA256SUMS|backup is damaged/, () => ["The backup of the original game files is damaged.", "The editor cannot use it to restore the game, so it changed nothing.",
    `${STEAM_VERIFY}, move the backup folder away, then restart the editor so it makes a new backup.`]],
  [/backup file .* is missing|does not list/, () => ["The backup of the original game files is incomplete.", "The editor cannot use it to restore the game, so it changed nothing.",
    `${STEAM_VERIFY}, move the backup folder away, then restart the editor so it makes a new backup.`]],
  [/holds game files but no SHA256SUMS/, () => ["The backup folder holds files the editor did not make.", "It cannot trust them as the original game files.",
    "Move that folder away, then restart the editor so it makes a new backup."]],
  [/holds the original files of the .* build, but the game folder/, () => ["The backup belongs to a different version of the game.", "Levels built from it would not work in this game, so nothing was changed.",
    "Use a separate backup folder for each game installation (see the README)."]],
  [/There is no backup of the original game files yet/, () => ["There is no backup of the original game files yet.", "The editor only changes the game once it has a verified backup.",
    "Restart the editor; it makes the backup on its first start."]],
  [/does not exist\. Set game_data_dir/, () => ["The game folder was not found.", "The editor needs it to install levels.",
    "Click Install again: the editor asks for the game's folder."]],
  [/is missing\. Verify the game files in Steam/, () => ["A game file is missing.", "The game installation is incomplete.", `${STEAM_VERIFY}, then try again.`]],
  [/not the shipped originals/, () => ["The game files are not the original ones, and there is no backup to restore them from.", "The editor only backs up untouched game files.",
    `${STEAM_VERIFY}, then try again.`]],
  [/Not enough free disk space/, () => ["There is not enough free disk space next to the game.", "Installing needs room for a full copy of the level, about 0.9 GB.",
    "Free some space on that drive, then try again."]],
  [/changed while it was copied|gave a different hash/, () => ["A file changed while it was being copied.", "The copy could not be trusted, so the game was left unchanged.",
    "Try again. If it happens again, check the drive for errors."]],
  [/game was started during the copy/, () => ["The game was started during the install.", "The game files were left unchanged.", "Close the game, then try again."]],
  [/does not match .* after copying/, () => ["The installed files did not check out after copying.", "The game may not work correctly now.",
    `Click Restore original, or ${STEAM_VERIFY.charAt(0).toLowerCase() + STEAM_VERIFY.slice(1)}.`]],
  [/game is running/i, () => ["The game is running.", "Installing or restoring would change files the game is using.", "Close the game completely, then try again."]],
  [/cannot be installed:/, () => ["This build has problems, so it cannot be installed.", "Installing it would put a level into the game that does not work properly.",
    "Click Build, fix the problems the build report lists (click one to go to it), then build again."]],
  [/^This build was made for Steam build/, (m, raw) => ["This build was made for another version of the game.", raw,
    "Open the level again and choose Continue (or Make a copy) when it asks about the game version, then build it again."]],
  [/older than the saved level/, () => ["The build is older than the level.", "Only a build made from the level as it is saved now can be installed.", "Use Build and install."]],
  [/made by an older version of the editor/, () => ["The build was made by an older version of the editor.",
    "The editor now builds some levels differently (for example, buildings share foundations with close neighbours, a building's foundation no longer raises or lowers the ground its neighbours stand on, generated ground is smoother, and loose scrap is placed differently), so a new build can differ.", "Use Build and install."]],
  [/did not finish|no record that this build finished/, () => ["The last build did not finish.", "There is no usable build to install.", "Build the level again."]],
  [/Build the level first|has no build yet/, () => ["This level has not been built yet.", "Only a built level can be installed.", "Click Build first."]],
  [/already running/, () => ["Another install or restore is still running.", "Only one runs at a time.", "Wait for it to finish, then try again."]],
];

// A message from the installer (or the install checks) as a problem. action: "install" or "restore".
export function explainInstall(msg, action = "install") {
  const known = INSTALL_TEXT.find(([re]) => re.test(msg));
  if (known) { const [what, why, todo] = known[1](known[0].exec(msg), msg); return issue("error", what, why, todo, { detail: /^(The game is running|This level|This build was made for another|SCRAPSCRAP has been updated)/.test(what) ? null : msg }); }
  return issue("error", `The ${action} could not be finished.`, "The game files were checked before and after, so the game is either unchanged or fully installed.",
    `Try again. If it happens again, report it to the author with the technical detail below.`, { detail: msg });
}

export function explainImport(msg) {
  return issue("error", "This world file could not be imported.", "It is damaged, incomplete, or not a world file made by this editor.",
    "Ask whoever made it for a new copy.", { detail: msg });
}
