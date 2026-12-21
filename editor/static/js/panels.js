// SPDX-License-Identifier: GPL-3.0-or-later
// Right-hand panels (object info, validation, level settings, layers) and the status bar.
import { S, place, isMoved, KIND_INFO, economy, fmt, angDiff, ECON, YIELD, ridersReleased, baseAt, BASE_ID } from "./state.js";
import { app, select, scheduleAnalysis, runAnalysis, recompose, isSettled } from "./app.js";
import { history, valueCmd } from "./history.js";
import { objectReport } from "./analysis.js";
import { snapshot, commitPlacement, setPosition, setYaw, setPad, resetObject, deleteObject, setCraneCost, putAway, riderPieces } from "./objects.js";
import { craneReport, craneRelays, craneCost, CRANE_COST, NO_PICKUP, padOf, padFall, PAD_LO, PAD_HI, PAD_FAR, REACH_MIN, REACH_MAX, PAD_MAX_SLOPE, padMask, padFarLimit, MAX_ADDED_CRANES, addedCraneCount, craneLimitText } from "./cranes.js";
import { makeAnother } from "./tools/select.js";
import { FIXES, planPadFix, issueRow, issueList } from "./problems.js";
import { metres } from "./issues.js";
import { el, sub, numberField, toast, modal, details, help, objectHead } from "./ui.js";
import { LAYERS, LAYER_GROUPS } from "./render.js";
import { cliffState, cliffLegend } from "./cliffs.js";
import { api } from "./api.js";
import { FOUNDATION_NAMES, FOUNDATION_ORDER, foundationListName, foundationStep } from "./foundationnames.js";

const clone = (v) => JSON.parse(JSON.stringify(v));
const refresh = () => document.dispatchEvent(new CustomEvent("panel-refresh"));

// One change of a level setting, as one undo step (Level settings, and the offer to switch a level's foundation).
export function setSetting(label, k, v, after) {
  const st = S.level.settings, before = clone(st); st[k] = v;
  history.push(valueCmd(label, null, (x) => { S.level.settings = x; after && after(); app.updateStatus(); refresh(); }, before, clone(st)));
  after && after(); app.updateStatus(); refresh();
}
export const setFoundation = (v) => setSetting(foundationStep(v), "foundation", v, recompose);

// ---------------------------------------------------------------- object info
// The default view holds what a maker decides or acts on; the position, the drop-off pad's fields and checks and the
// figures sit in one closed DETAILS section (open state per kind, for the session). A check the editor flags (the
// object's problems, a figure it marks red or amber) shows in the default view too, so DETAILS never hides it.
export function objectPanel(body, id) {
  const bo = S.base.objById.get(id), p = place(id), r = objectReport(id);
  const k = KIND_INFO[bo.kind];
  const awayBad = bo.kind === "crane" && r.baseDist < baseAt().radius;       // the "From base" row in red
  body.append(objectHead({ color: k.color, name: bo.name, kind: k.one + (bo.layer === 2 ? " (Structures layer)" : ""),
    fig: awayBad ? [`${r.baseDist.toFixed(0)} m from base`, "err"] : null, tag: isMoved(id) ? "MOVED" : null, onClose: () => select(null) }));
  const mine = (S.derived.issues || []).filter((x) => x.id === id && x.level !== "info");
  if (mine.length) body.append(issueList(mine, { compact: true, name: bo.name }));
  const edit = (label, fn) => (v) => { const before = snapshot(id); fn(v); commitPlacement(id, before, label); refresh(); };
  const fails = awayBad ? [{ where: "position", cls: "err" }] : [];
  let crane = null;
  if (bo.kind === "crane") { crane = cranePanel(body, id, edit); fails.push(...crane.fails); }

  if (bo.kind === "building") {
    const pad = p.pad ||= { enabled: false, margin: 2, feather: 6, height: null };
    body.append(sub("Pad", S.pads[id] != null ? `at ${S.pads[id].toFixed(2)} m` : "off"));
    const padEdit = (label, fn) => { const before = snapshot(id); fn(); commitPlacement(id, before, label); recompose(); refresh(); };
    const cb = el("input", { type: "checkbox", checked: pad.enabled });
    cb.addEventListener("change", () => padEdit(cb.checked ? "Enable pad" : "Disable pad", () => { pad.enabled = cb.checked; }));
    body.append(el("label", { class: "field" }, el("span", {}, "Flatten pad"), el("div", { class: "ctl" }, cb, el("span", { class: "hint", style: "margin:0" }, "follows the building"))));
    body.append(numberField("Margin m", pad.margin, (v) => padEdit("Pad margin", () => { pad.margin = Math.max(0, v); }), { min: 0, "data-fkey": "num:margin" }));
    body.append(numberField("Feather m", pad.feather, (v) => padEdit("Pad feather", () => { pad.feather = Math.max(0.5, v); }), { min: 0.5, "data-fkey": "num:feather" }));
    const hIn = numberField("Height m", pad.height ?? "", (v) => padEdit("Pad height", () => { pad.height = v; }), { "data-fkey": "num:padheight" });
    hIn.input.placeholder = "auto (median ground)";
    hIn.querySelector(".ctl").append(el("button", { class: "btn", onclick: () => padEdit("Pad height auto", () => { pad.height = null; }) }, "Auto"));
    body.append(hIn);
  }
  body.append(el("div", { class: "row" },
    el("button", { class: "btn", onclick: () => app.view.centerOn(p.x, p.z, 3) }, "Center view"),
    bo.added ? el("button", { class: "btn", title: "Delete this added crane (Delete key)", onclick: () => deleteObject(id) }, "Delete crane")
      : el("button", { class: "btn", disabled: !isMoved(id) && !(p.pad && p.pad.enabled), onclick: () => { resetObject(id); refresh(); } }, "Reset to original"),
    bo.added ? null : el("button", { class: "btn", title: putAwayHint(bo), onclick: () => putAway(id) }, "Put away"),
    bo.kind === "crane" ? el("button", { class: "btn", "data-fkey": "btn:another", title: addedCraneCount() >= MAX_ADDED_CRANES ? craneLimitText()
      : `Make another like this: a new crane beside this one with its yaw, pad offset and price (${addedCraneCount()} of the ${MAX_ADDED_CRANES} added cranes the editor allows)`,
    onclick: () => makeAnother(id) }, "Make another") : null));
  help(`obj-${bo.kind}`, [...(crane ? crane.hints : []), bo.added ? null : putAwayHint(bo)]);

  // one open state for every selected object's DETAILS (and the base's): opened on one, it stays open for the next
  body.append(details("object", "Details", (box) => {
    box.append(sub("Position"));
    box.append(el("div", { class: "fields" },
      numberField("X", p.x.toFixed(2), edit(`Move ${bo.name}`, (v) => setPosition(id, v, p.z)), { "data-fkey": "num:x" }),
      numberField("Z", p.z.toFixed(2), edit(`Move ${bo.name}`, (v) => setPosition(id, p.x, v)), { "data-fkey": "num:z" }),
      numberField("Yaw deg", p.yaw.toFixed(1), edit(`Rotate ${bo.name}`, (v) => setYaw(id, v)), { "data-fkey": "num:yaw" })));
    const kv = el("div", { class: "kv" });
    const row = (a, b, cls) => kv.append(el("span", {}, a), el("span", { class: cls || "" }, b));
    row("Original", `${bo.x.toFixed(1)}, ${bo.z.toFixed(1)}, ${bo.yaw.toFixed(0)} deg`);
    row("Moved by", `${Math.hypot(p.x - bo.x, p.z - bo.z).toFixed(1)} m, ${angDiff(p.yaw, bo.yaw).toFixed(0)} deg`);
    row("Ground", `${r.ground.toFixed(1)} m`);
    if (r.slope !== undefined) row("Slope", `${r.slope.toFixed(0)} deg`);
    if (r.reach !== undefined) row("Reachable", r.reach ? "yes" : "no");
    row("From base", `${r.baseDist.toFixed(0)} m`, awayBad ? "err" : "");
    if (bo.lift !== undefined) row("Above ground", `${bo.lift.toFixed(1)} m (kept)`);
    box.append(kv);
    if (crane) crane.padDetails(box);
    box.append(sub("Figures"));
    const fv = el("div", { class: "kv" });
    const fig = (a, b) => fv.append(el("span", {}, a), el("span", {}, b));
    if (r.cover !== undefined) fig("Scrap cover", `${r.cover.toFixed(1)} m est.` + (bo.orig_cover !== undefined ? ` (orig ${bo.orig_cover.toFixed(1)} m)` : ""));
    if (bo.kind === "building") {
      fig("Pieces", `${bo.pieces} (scrap ${bo.scrap})`);
      if (riderPieces(id)) fig("Scrap on it", ridersReleased(p) ? "none: placed without its scrap" : `${fmt.int(riderPieces(id))} loose pieces`);
      fig("Footprint", `${(bo.hx * 2).toFixed(1)} x ${(bo.hz * 2).toFixed(1)} m`);
      fig("Height", `${bo.top.toFixed(1)} m`);
      fig("Made of", bo.templates.slice(0, 3).map(([n, c]) => `${n.replace("SD_", "")} ${c}`).join(", "));
    }
    if (bo.kind === "safe") fig("Template", bo.template);
    if (bo.added) { fig("Clone of", S.base.objById.get(bo.source)?.name || bo.source); fig("Save id", p.save_id); }
    fig("Id", id);
    box.append(fv);
  }, failStatus(fails, crane ? "position, pad, figures" : "position, figures")));
}

// The closed DETAILS heading: what it holds, or how many of the checks inside it the editor flags (red: fails; amber:
// the editor's warnings, "to look at").
function failStatus(fails, quiet) {
  if (!fails.length) return { status: quiet };
  const nf = fails.filter((f) => f.cls === "err").length, nw = fails.length - nf;
  const what = fails.every((f) => f.where === "pad") ? "pad check" : fails.every((f) => f.where === "position") ? "position check" : "check";
  const n = (c) => `${c} ${what}${c === 1 ? "" : "s"}`;
  const status = nf ? `${n(nf)} fail${nf === 1 ? "s" : ""}` + (nw ? `, ${nw} to look at` : "") : `${n(nw)} to look at`;
  return { status, bad: nf ? true : "warn" };
}

// What Put away does, per kind, in plain numbers.
function putAwayHint(bo) {
  const what = {
    building: `its ${bo.pieces} pieces are left out of the level` + (riderPieces(bo.id) && !ridersReleased(place(bo.id))
      ? `, and the ${fmt.int(riderPieces(bo.id))} pieces of loose scrap resting on it go back to the pour budget (Remaining goes up by that many)` : ""),
    puzzle: `it is left out of the level, with the ${YIELD.puzzleRam} RAM and ${YIELD.puzzleFloppies} floppies it gives`,
    safe: `it is left out of the level, with the ${YIELD.safeFloppies} floppies and ${bo.scrap ?? 2} scrap it gives`,
    relic: "it is left out of the level",
    crane: "it is left out of the level, and its unlock price no longer counts",
  }[bo.kind];
  return `Put away takes it off the map: ${what}. It waits in the Unplaced list under Objects (O) and can be placed again; Undo brings it straight back.`;
}

// The crane's part of the default view (drop-off pad summary and actions, passing scrap, price). Returns the pad's
// fields and checks for DETAILS (padDetails), the checks the editor flags there (fails) and the hint paragraphs.
function cranePanel(body, id, edit) {
  const r = craneReport(id), pad = padOf(id), bo = S.base.objById.get(id), name = bo.name;
  const m = padMask(id);
  // the pad checks, with the same conditions and colours as their rows below
  const badH = r.dy > PAD_HI;
  const badD = r.dist > padFarLimit(bo) || r.dist < REACH_MIN;
  const checks = [
    badH && ["err"],
    badD && ["warn"],
    r.count && ["warn", "ground in the way"],
    r.padSlope !== undefined && r.padSlope > PAD_MAX_SLOPE && ["warn", `pad slope ${r.padSlope.toFixed(0)} degrees`],
    r.padReach === false && ["warn", "player cannot walk there"],
    r.padBuilding && ["warn", `inside ${r.padBuilding.name}`],
    !m.n && ["err", "no good pad spots"],
  ].filter(Boolean);
  const height = Math.abs(r.dy) < 0.05 ? "level with the crane" : `${metres(r.dy, r.dy > 0 ? PAD_HI : -PAD_LO)} ${r.dy > 0 ? "higher" : "lower"}`;
  const parts = [[`${r.dist.toFixed(1)} m away`, badD ? "warn" : ""], [height, badH ? "err" : ""], ...checks.filter((c) => c[1]).map(([cls, t]) => [t, cls])];
  body.append(sub("Drop-off pad", parts.flatMap(([t, cls], i) => [i ? ", " : null, cls ? el("span", { class: cls }, t) : t])));
  body.append(el("div", { class: "row" },
    el("button", { class: "btn", title: FIXES["plan-pad"].title, onclick: () => { planPadFix(id); refresh(); } }, "Plan pad"),
    el("button", { class: "btn", disabled: !r.count, title: FIXES["clear-sweep"].title, onclick: async () => { await FIXES["clear-sweep"].run({ id }); refresh(); } }, "Clear sweep")));
  // relays: which cranes pick up what this one drops, and the other way round
  const rel = craneRelays(), nm = (x) => S.base.objById.get(x).name;
  const feeds = rel.filter((r) => r.from === id), fedBy = rel.filter((r) => r.to === id);
  body.append(sub("Passing scrap on"));
  const kr = el("div", { class: "kv" });
  kr.append(el("span", {}, "Feeds"), el("span", { class: feeds.some((r) => r.close) ? "warn" : "" },
    feeds.length ? feeds.map((r) => nm(r.to) + (r.close ? ` (too close to its pad, it will not pick up there)` : "")).join(", ") : "no other crane"));
  kr.append(el("span", {}, "Fed by"), el("span", {}, fedBy.length ? fedBy.map((r) => nm(r.from) + (r.close ? " (too close to this crane's pad)" : "")).join(", ") : "no other crane"));
  body.append(kr);
  // price
  const cost = craneCost(id);
  body.append(sub("Price to unlock"));
  body.append(el("div", { class: "fields two" },
    numberField("Power cells", cost.power, edit(`Change the price of ${name}`, (v) => setCraneCost(id, v, craneCost(id).ram)), { min: 0, max: 9999, step: 1, "data-fkey": "num:power" }),
    numberField("RAM", cost.ram, edit(`Change the price of ${name}`, (v) => setCraneCost(id, craneCost(id).power, v)), { min: 0, max: 99, step: 1, "data-fkey": "num:ram" })));

  const padDetails = (box) => {
    box.append(sub("Drop-off pad"));
    box.append(el("div", { class: "fields two" },
      numberField("Pad X", pad.x.toFixed(2), edit(`Move the pad of ${name}`, (v) => setPad(id, v, padOf(id).z)), { "data-fkey": "num:padx" }),
      numberField("Pad Z", pad.z.toFixed(2), edit(`Move the pad of ${name}`, (v) => setPad(id, padOf(id).x, v)), { "data-fkey": "num:padz" })));
    const kv = el("div", { class: "kv" });
    const row = (a, b, cls) => kv.append(el("span", {}, a), el("span", { class: cls || "" }, b));
    row("Pad height", Math.abs(r.dy) < 0.05 ? "level with the crane" : `${metres(r.dy, r.dy > 0 ? PAD_HI : -PAD_LO)} ${r.dy > 0 ? "higher" : "lower"} than the crane`, badH ? "err" : "ok");
    row("Allowed", `at most ${PAD_HI} m higher; any lower is fine`);
    if (padFall(r.dy)) row("Note", `the load is released about ${metres(padFall(r.dy))} above the pad and falls`);
    row("Pad distance", `${r.dist.toFixed(1)} m (the arm reaches ${REACH_MIN} to ${REACH_MAX} m)`, badD ? "warn" : "ok");
    row("Load's path", r.count ? `ground in the way over ${r.count} m2, up to ${metres(r.worst)} too high` : "clear", r.count ? "warn" : "ok");
    if (r.padSlope !== undefined) row("Pad slope", `${r.padSlope.toFixed(0)} degrees`, r.padSlope > PAD_MAX_SLOPE ? "warn" : "ok");
    if (r.padReach !== undefined) row("Player can walk there", r.padReach ? "yes" : "no", r.padReach ? "ok" : "warn");
    if (r.padBuilding) row("Pad inside", r.padBuilding.name, "warn");
    row("Good pad spots", m.n ? `${m.n.toLocaleString("en-US")} m2 within reach (green on the map)` : "none: all ground in reach is too high", m.n ? "ok" : "err");
    box.append(kv);
  };
  const hints = [
    `Green on the map: where this crane's drop-off pad can go (within reach, and at most ${PAD_HI} m higher than the crane). ` +
      "The crane carries its load at a fixed height, straight through hills; red cells are ground that rises into that path.",
    `An automated crane picks up dense scrap anywhere within its reach, but never within ${NO_PICKUP} m of its own pad (the dashed circle on the map). ` +
      "A pad inside another crane's reach lets that crane carry the scrap on.",
    `The shipped cranes cost ${CRANE_COST.power} power cells and ${CRANE_COST.ram} RAM. ` +
      (cost.power === 0 && cost.ram === 0 ? "This crane costs nothing, so it starts unlocked." : "A price of 0 and 0 means the crane starts unlocked."),
  ];
  return { padDetails, fails: checks.map(([cls]) => ({ where: "pad", cls })), hints };
}

// ---------------------------------------------------------------- validation
export const validateTool = {
  id: "validate", label: "Validation", key: "k",
  icon: '<path d="M12 3 L21 19 H3 Z"/><path d="M12 10v4M12 16.5v.5"/>',
  down() { return false; },
  panel(body) {
    // the list is the panel: the explainer behind ?, a technical line of a problem in the closed Details at the end
    const is = S.derived.issues, ne = is.filter((x) => x.level === "error").length, ni = is.filter((x) => x.level === "info").length, nw = is.length - ne - ni;
    help("validate", ["Live checks of the level. Errors (red) would break the build or the game files, or concern a crane; warnings (amber) are crane checks that deserve a look; notes (blue) say how something may look or play, and never stop a build. Click a problem to go to it; a button under it, where there is one, fixes it in one step."]);
    if (!isSettled()) body.append(el("div", { class: "hint warn" }, "Updating after your last change: these checks may still change in a moment."));
    body.append(el("div", { class: "row counts" },
      el("span", { class: ne ? "err" : "ok", style: "font-weight:600" }, `${ne} error${ne === 1 ? "" : "s"}`),
      el("span", { class: nw ? "warn" : "ok", style: "font-weight:600" }, `${nw} warning${nw === 1 ? "" : "s"}`),
      ni ? el("span", { class: "info", style: "font-weight:600" }, `${ni} note${ni === 1 ? "" : "s"}`) : null));
    if (is.length) body.append(issueList(is, { noDetail: true }));
    else body.append(el("div", { class: "list issues" }, el("div", { class: "issue" }, el("span"), el("span", { class: "ok" }, "No problems found"))));
    // the Slope, Reachability and Scrap density layers are switched in the Layers drawer; this opens it at Slope
    body.append(el("div", { class: "row" }, el("button", { class: "btn", title: "Slope, Reachability and Scrap density are switched on and off in the Layers drawer (L)", onclick: () => app.setLayersOpen(true, "slope") }, "Layers: slope, reachability, scrap")));
    const tech = is.filter((x) => x.detail);
    if (tech.length) body.append(details("validate", "Details", (box) => {
      for (const x of tech) box.append(el("div", { class: "techline" }, el("div", { class: "what" }, x.what), el("div", { class: "detail" }, `Technical detail: ${x.detail}`)));
    }, { status: `${tech.length} technical line${tech.length === 1 ? "" : "s"}` }));
  },
};

// ---------------------------------------------------------------- settings
export const settingsTool = {
  id: "settings", label: "Level settings", key: ",",
  icon: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"/>',
  down() { return false; },
  panel(body) {
    const st = S.level.settings;
    const set = setSetting;
    // what a maker sets stays in view; the dates, the base data, the editor's own estimates and Re-export base data
    // sit in the closed Details section at the end
    body.append(el("div", { class: "kv" }, el("span", {}, "Level"), el("span", {}, S.name)));
    body.append(el("div", { class: "hint" }, "Save as makes a copy under a new name."));
    const notes = el("textarea", {}, st.notes || "");
    notes.addEventListener("keydown", (e) => e.stopPropagation());
    notes.addEventListener("change", () => set("Edit notes", "notes", notes.value));
    body.append(sub("Notes"), notes);
    body.append(sub("Build"));
    // the names come from foundationnames.js; "rest" is first, as the editor's default for new levels (compose.py
    // NEW_LEVEL_FOUNDATION); a level that stores no foundation is one on "original" (main.js normalize, foundations.py UNSET)
    const fsel = el("select", { title: foundationListName(st.foundation || "original") }, ...FOUNDATION_ORDER
      .map((v) => el("option", { value: v, ...((st.foundation || "original") === v ? { selected: "" } : {}) }, foundationListName(v))));
    fsel.addEventListener("change", () => setFoundation(fsel.value));
    // the label above and the list across the panel's width, so the default's name shows whole at every window size; a
    // longer one cut short by the closed list is in its tooltip (and in the lines under it)
    body.append(el("label", { class: "field stack" }, el("span", {}, "Foundation"), el("div", { class: "ctl" }, fsel)));
    // one sentence for each, all four always shown: the text does not change with the choice, so nothing under it moves
    body.append(el("div", { class: "hint" }, "How buildings and cranes meet the ground. A level keeps its choice until you change it here."));
    body.append(el("div", { class: "hint foundation-does" }, ...FOUNDATION_ORDER.map((v) => el("div", {}, el("b", {}, foundationListName(v).replace(/ foundation/, "")), `: ${FOUNDATION_NAMES[v].does}`))));
    // laid out as Foundation, and short entries that show whole: the hint under it says what each does
    const psel = el("select", {}, ...[["on", "On: pieces settle"], ["off", "Off: lowered straight down"]]
      .map(([v, t]) => el("option", { value: v, ...((st.physics === false ? "off" : "on") === v ? { selected: "" } : {}) }, t)));
    psel.addEventListener("change", () => set("Physical settle", "physics", psel.value === "on"));
    body.append(el("label", { class: "field stack" }, el("span", {}, "Physics"), el("div", { class: "ctl" }, psel)));
    body.append(el("div", { class: "hint" }, "On: poured piles slump into heaps, stacks topple and pieces on slopes tip over or slide (on Box3D, the physics library the game ships, else on MuJoCo; about 14 s of processor time per 1,000 moved pieces on Box3D, 31 s on MuJoCo). Off: pieces are only lowered onto what is under them. With the Physics brush (H) you can keep the physics to the areas you paint."));
    body.append(sub("Economy"));
    const e = economy(), kvE = el("div", { class: "kv" });
    for (const [key, label] of [["power", "Power cells"], ["ram", "RAM"], ["floppies", "Floppies"]]) {
      const b = e[key];
      kvE.append(el("span", {}, label), el("span", {}, `${fmt.int(b.have)} in this level, ${fmt.int(b.need)} to buy everything`));
    }
    kvE.append(el("span", {}, "Relics"), el("span", {}, `${fmt.int(e.relics)} in this level`));
    body.append(kvE);
    body.append(el("div", { class: "hint" }, CURRENCY.power(e)), el("div", { class: "hint" }, CURRENCY.ram(e)), el("div", { class: "hint" }, CURRENCY.floppies(e)));
    body.append(el("div", { class: "hint" }, `Scrap pieces: ${fmt.int(e.pieces)} in this level (the game's map has ${fmt.int(e.total)}); ${fmt.int(Math.max(0, e.remaining))} loose pieces are not poured.`));
    body.append(el("div", { class: "hint" }, "Cranes cost power cells and RAM to unlock (set the price in each crane's panel). These are numbers only: a level may hold less or more than buying everything costs."));
    body.append(sub("Validation"));
    body.append(numberField("Max walk slope", st.max_walk_slope, (v) => set("Max walkable slope", "max_walk_slope", v, () => { app.view.invalidate("slope"); runAnalysis(); }), { min: 5, max: 80, "data-fkey": "num:maxslope" }));
    body.append(numberField("Cover wanted m", st.cover_min, (v) => set("Wanted cover", "cover_min", v, runAnalysis), { min: 0, "data-fkey": "num:cover" }));

    body.append(details("settings", "Details", (box) => {
      box.append(sub("Level"));
      box.append(el("div", { class: "kv" }, el("span", {}, "Created"), el("span", {}, S.level.created || "-"), el("span", {}, "Saved"), el("span", {}, S.level.modified || "-")));
      box.append(sub("Economy"));
      box.append(numberField("Cubes per cell", st.cubes_per_cell, (v) => set("Cubes per power cell", "cubes_per_cell", Math.max(0.1, v)), { min: 0.1, step: 0.5, "data-fkey": "num:cpc" }));
      box.append(el("div", { class: "hint" }, "Only changes the numbers shown here; it does not change the game, which uses 3."));
      box.append(sub("Pile estimate"));
      box.append(numberField("m3 per piece", st.pile_volume_per_piece, (v) => set("Pile volume per piece", "pile_volume_per_piece", Math.max(0.05, v), () => scheduleAnalysis({ pour: true, now: true })), { min: 0.05, step: 0.05, "data-fkey": "num:pilevol" }));
      box.append(numberField("Spread m", st.pile_blur, (v) => set("Pile spread", "pile_blur", Math.min(10, Math.max(0.5, v)), () => scheduleAnalysis({ pour: true, now: true })), { min: 0.5, max: 10, step: 0.5, "data-fkey": "num:pileblur" }));
      box.append(el("div", { class: "hint" }, `Calibrated on the original map: ${S.base.meta.calibration.pile_volume_per_piece_m3} m3 per piece (measured pile height x area / pieces).`));
      box.append(sub("Base data"));
      const m = S.base.meta;
      box.append(el("div", { class: "kv" }, el("span", {}, "Exported"), el("span", {}, m.exported),
        el("span", {}, "Base as shipped"), el("span", {}, `${m.base.x.toFixed(1)}, ${m.base.z.toFixed(1)}, keep-out ${m.base.radius} m`),
        el("span", {}, "Pieces"), el("span", {}, `${fmt.int(m.economy.total_pieces)} (${m.economy.layer_pieces.map(fmt.int).join(" + ")})`)));
      box.append(el("div", { class: "row" }, el("button", { class: "btn", onclick: async () => {
        const ok = await modal("Re-export base data", el("div", {}, "Reads the original map from the game files again (about 15 seconds) and reloads the editor. Unsaved changes are saved first."), [["Cancel", null], ["Re-export", "ok", true]]);
        if (!ok) return;
        await app.save();
        toast("Re-exporting base data...", false, 20000);
        try { await api.reexport(); location.reload(); } catch (e) { toast(`Reading the original map again failed (${e.message}). The editor keeps using what it has; check its terminal.`, true, 9000); }
      } }, "Re-export base data")));
    }, { status: "dates, estimates, base data" }));
  },
};

// ---------------------------------------------------------------- layers
// The Layers drawer over the map: the rows under three headings (LAYER_GROUPS). A row's opacity slider shows while the
// row is hovered or holds the keyboard focus, and while it is dragged.
export function layersPanel(root) {
  const a = document.activeElement, focusId = a && root.contains(a) ? a.id : null;
  root.replaceChildren();
  const v = app.view;
  for (const [g, title] of LAYER_GROUPS) {
    root.append(el("div", { class: "lgrp", role: "heading", "aria-level": "3" }, title));
    for (const L of LAYERS.filter((x) => x.group === g)) {
      const st = v.layers[L.id];
      const cb = el("input", { type: "checkbox", checked: st.on, id: `ly-${L.id}` });
      const op = el("input", { type: "range", min: 0, max: 1, step: 0.05, value: st.opacity, id: `lyo-${L.id}`, title: "Opacity", "aria-label": `${L.label} opacity` });
      const row = el("div", { class: "layer" + (st.on ? "" : " off"), "data-layer": L.id }, cb, el("label", { for: `ly-${L.id}`, title: L.title || "" }, el("span", { class: "sw", style: `background:${L.sw}` }), L.label), op);
      cb.addEventListener("change", () => {
        st.on = cb.checked; row.classList.toggle("off", !st.on);
        if (L.id === "cliffs") { cliffState.hover = cliffState.pinned = null; layersPanel(root); }
        if (L.id === "hillshade" || L.id === "tint") v.invalidate("terrain"); else v.invalidate(L.id);
        if (!st.on && S.selection && S.selection !== BASE_ID && S.base.objById.get(S.selection).kind === L.id) select(null);
      });
      op.addEventListener("input", () => {
        st.opacity = +op.value;
        if (L.id === "hillshade" || L.id === "tint") v.invalidate("terrain"); else v.request();
      });
      op.addEventListener("pointerdown", () => {     // the slider stays shown while dragged off its row
        row.classList.add("drag");
        const end = () => { row.classList.remove("drag"); window.removeEventListener("pointerup", end, true); window.removeEventListener("pointercancel", end, true); };
        window.addEventListener("pointerup", end, true); window.addEventListener("pointercancel", end, true);
      });
      root.append(row);
      if (L.id === "cliffs" && st.on) root.append(cliffLegend());
    }
  }
  if (focusId) document.getElementById(focusId)?.focus({ preventScroll: true });
}

// Open and close the drawer: the LAYERS button, key L, Esc. It stays open while the maker works on the map (a click on
// the map does not close it) and its open state is kept for the session (sessionStorage, so also through a reload).
const LAYERS_OPEN = "scrapedit.layersOpen";
export function setupLayersDrawer() {
  const btn = document.getElementById("layers-btn"), box = document.getElementById("layers"), vp = document.getElementById("viewport");
  const set = (open, focus = null) => {
    box.hidden = !open;
    btn.setAttribute("aria-expanded", String(open)); btn.classList.toggle("open", open);
    try { sessionStorage.setItem(LAYERS_OPEN, open ? "1" : "0"); } catch (_) { /* storage off: kept for this page only */ }
    if (open) place();
    if (open && focus) (document.getElementById(`ly-${focus}`) || box.querySelector("input"))?.focus();
    if (!open && focus === "button") btn.focus();
  };
  // below the game banner or the report bar when one is showing at the top of the map
  const place = () => {
    let top = 10;
    const r0 = vp.getBoundingClientRect();
    for (const b of vp.querySelectorAll(":scope > .game-banner, :scope > .report-bar")) {
      if (b.hidden || !b.offsetParent) continue;
      const r = b.getBoundingClientRect();
      if (r.right > r0.right - 340) top = Math.max(top, r.bottom - r0.top + 8);
    }
    vp.style.setProperty("--layers-top", `${Math.round(top)}px`);
  };
  const ro = new ResizeObserver(place);
  ro.observe(vp);
  const watch = () => { for (const b of vp.querySelectorAll(":scope > .game-banner, :scope > .report-bar")) ro.observe(b); place(); };
  new MutationObserver(watch).observe(vp, { childList: true });
  new MutationObserver(place).observe(document.getElementById("game-banner"), { attributes: true, attributeFilter: ["hidden"] });
  watch();
  app.layersOpen = () => !box.hidden;
  app.setLayersOpen = set;
  btn.addEventListener("click", () => set(box.hidden));
  let was = null;
  try { was = sessionStorage.getItem(LAYERS_OPEN); } catch (_) { /* closed */ }
  set(was === "1");
  window.addEventListener("keydown", (e) => {
    if (!S.level || e.ctrlKey || e.metaKey || e.altKey) return;
    if (!document.getElementById("modal").classList.contains("hidden") || e.target.closest?.('[role="menu"]')) return;
    if (btn.hasAttribute("inert")) return;             // the button is switched off (the 3D preview is showing): so is its key
    const inside = box.contains(e.target) || e.target === btn;
    if (e.key === "Escape" && !box.hidden && inside) { e.preventDefault(); e.stopPropagation(); set(false, "button"); return; }
    if ((e.key === "l" || e.key === "L") && !e.repeat) {
      if (!inside && (/INPUT|TEXTAREA|SELECT/.test(e.target.tagName) || e.target.isContentEditable)) return;   // typing
      e.preventDefault(); e.stopPropagation();
      set(box.hidden, inside ? "button" : null);
    }
  }, true);
}

// ---------------------------------------------------------------- the three currencies, in plain words
export const CURRENCY = {
  power: (e) => `Power cells: the level's scrap makes about ${fmt.int(e.cells)} (10 scrap make a cube, ${e.cpc} cubes make a cell). ` +
    `Buying every player upgrade costs ${fmt.int(ECON.upgradeCells)} (${fmt.int(ECON.megaCells)} of them the four mega unlocks), ` +
    `and unlocking the placed cranes ${fmt.int(e.cranePower)} more.`,
  ram: (e) => `RAM: the ${e.puzzles} placed puzzle terminals give ${e.ram.have} (${YIELD.puzzleRam} each). Every PC level costs ${ECON.upgradeRam} in all, and unlocking the placed cranes ${e.craneRam} more.`,
  floppies: (e) => `Floppies: the ${e.puzzles} placed puzzle terminals (${YIELD.puzzleFloppies} each) and ${e.safes} placed safes (${YIELD.safeFloppies} each) give ${e.floppies.have}. ` +
    `Every robot and machine upgrade costs ${ECON.upgradeFloppies} in all.`,
};

// ---------------------------------------------------------------- the problem count on the top bar
// One count beside Build of what Validation lists: errors, warnings and notes, the kinds that are zero left out, so it
// never disagrees with the list. Counted as Validation counts them (anything not an error or a note is a warning).
export function updateStatus() {
  if (!S.level) return;
  const is = S.derived.issues || [];
  const ne = is.filter((x) => x.level === "error").length, ni = is.filter((x) => x.level === "info").length, nw = is.length - ne - ni;
  const nb = is.filter((x) => x.level === "error" && x.blocks).length;
  const n = (k, one, many) => `${k} ${k === 1 ? one : many}`;
  const c = document.getElementById("checks");
  if (c) {
    // number and word apart: a narrow window shows only the numbers when there is more than one kind (editor.css)
    const parts = [], part = (cls, k, one, many) => parts.push(el("span", { class: cls }, String(k), el("span", { class: "c-word" }, k === 1 ? ` ${one}` : ` ${many}`)));
    if (ne) part("c-err", ne, "error", "errors");
    if (nw) part("c-warn", nw, "warning", "warnings");
    if (ni) part("c-note", ni, "note", "notes");
    const worst = ne ? "err" : nw ? "warn" : ni ? "note" : "ok";
    const kids = [el("span", { class: `cdot ${worst}` })];
    if (!parts.length) kids.push(el("span", { class: "c-ok" }, "No problems"));
    parts.forEach((p, i) => { if (i) kids.push(el("span", { class: "c-sep" }, "\u00b7")); kids.push(p); });
    c.replaceChildren(...kids);
    c.className = `checks ${worst}${parts.length > 1 ? " many" : ""}`;
    c.dataset.count = is.length;
    const said = [ne ? `${n(ne, "error", "errors")} to fix first${nb ? ` (${nb} will make the build fail)` : ""}` : null, nw ? n(nw, "warning", "warnings") : null, ni ? n(ni, "note", "notes") : null].filter(Boolean);
    c.title = `${said.length ? `Validation lists ${said.join(", ")}.` : "Validation lists no problems."} Click to open Validation (K).`;
  }
  const bb = document.querySelector('[data-cmd="build"]');
  if (bb) bb.title = ne ? `${ne} error${ne === 1 ? "" : "s"} to fix first${nb ? ` (${nb} will make the build fail)` : ""}. Click to see them.` : "Save and build the level";
}

// ---------------------------------------------------------------- the status bar: the current tool's keys
// Each tool lists the keys and mouse actions it handles now (tool.keys(): [key, what] pairs, most used first); the map's
// own (pan, zoom, fit) follow, dimmer. When the bar is too narrow, items go from the end (the map's first), and "+N"
// says how many; the whole line is in the tooltip. The cursor readout and the scale at the right never give way.
let keysSig = null;
export function updateKeys() {
  const box = document.getElementById("st-keys");
  if (!box) return;
  const t = S.level && app.tools[S.tool];
  const own = t && t.keys ? t.keys() : [];
  const map = t ? [[own.length ? "Right-drag" : "Drag", "pan"], ["Wheel", "zoom"], ["F", "fit"]] : [];
  const sig = JSON.stringify([own, map]);
  if (sig !== keysSig) {
    keysSig = sig;
    const item = ([k, what], cls) => el("span", { class: "k" + (cls ? ` ${cls}` : "") }, el("b", {}, k), " ", what);
    box.replaceChildren(...own.map((x) => item(x)), ...map.map((x, i) => item(x, i ? "map" : "map first")), el("span", { class: "k more", hidden: true }));
    box.dataset.tool = t ? t.id : "";
    box.title = [...own, ...map].map(([k, what]) => `${k}: ${what}`).join("\n");
  }
  fitKeys();
}
export function fitKeys() {
  const box = document.getElementById("st-keys");
  if (!box || !box.firstChild) return;
  const items = [...box.querySelectorAll(".k:not(.more)")], more = box.querySelector(".k.more");
  for (const x of items) x.hidden = false;
  more.hidden = true;
  let n = items.length, cut = 0;
  while (n > 0 && box.scrollWidth > box.clientWidth + 1) {
    items[--n].hidden = true; cut++;
    const ownCut = items.slice(n).filter((x) => !x.classList.contains("map")).length;
    more.hidden = !ownCut;
    more.textContent = `+${ownCut} more`;
  }
  box.dataset.cut = String(cut);
}

export function updateCursor() {
  const c = S.cursor, el2 = document.getElementById("st-cursor");
  if (!c || !S.base || !S.level) { el2.textContent = ""; return; }
  const { x0, z0 } = S.base, i = Math.floor(c.x - x0), j = Math.floor(c.z - z0);
  if (i < 0 || j < 0 || i >= 600 || j >= 600) { el2.textContent = `x ${c.x.toFixed(1)}  z ${c.z.toFixed(1)}  (off tile)`; return; }
  const k = j * 600 + i, D = S.derived;
  const h = S.H[k], parts = [`x ${c.x.toFixed(1)}`, `z ${c.z.toFixed(1)}`, `h ${h.toFixed(2)} m`];
  if (D.slope) parts.push(`${D.slope[k].toFixed(0)} deg`);
  if (D.pile && D.pile[k] > 0.05) parts.push(`pile ${D.pile[k].toFixed(1)} m`);
  if (S.pour[k] > 0) parts.push(`${S.pour[k].toFixed(1)} pcs`);
  el2.textContent = parts.join("   ");
}
