// SPDX-License-Identifier: GPL-3.0-or-later
// The Objects tab of the side column. For now it holds the lists the Select tool showed with nothing selected, moved
// as they were: the unplaced objects by kind (drag a row onto the map, or click it and then the map), each kind's
// placed objects, and the counts per kind. objectsPanel is the tab's only entry point (sidetabs.js calls it through
// main.js renderPanel): a single filtered list replaces its body without touching the tab strip.
import { S, isMoved, isUnplaced, KIND_INFO, OBJ_KINDS } from "./state.js";
import { select, setTool } from "./app.js";
import { placeObject } from "./objects.js";
import { baseChangeText } from "./base.js";
import { el, sub, details, help } from "./ui.js";
import { kindIcon } from "./icons.js";
import { holdTab, showFirst } from "./sidetabs.js";
import { armPlace, unplacedSection, placedRow, issueLevels } from "./tools/select.js";

// The select tools serve these lists: clicking the map places or selects only with one of them in hand. A palette
// for another kind still places (its click on the map places first), but shows only its own kind when selecting.
const toSelect = (kind, forPlacing) => {
  if (S.tool === "select" || S.tool === `kind-${kind}` || (forPlacing && S.tool.startsWith("kind-"))) return;
  holdTab(() => setTool("select"));
};

const acts = {
  arm(id) {                         // click, then click the map: armed with a select tool, the tab stays in view
    if (id) toSelect(S.base.objById.get(id).kind, true);
    armPlace(id);
  },
  placeHere(id) { armPlace(null); holdTab(() => placeObject(id)); },
};

// A placed object's row: select it on the map and show its panel in the first tab.
function pick(o) {
  toSelect(o.kind, false);
  select(o.id, { center: true });
  showFirst();
}

const openPlaced = new Set();       // which kinds' placed lists are open, kept while the panel redraws

export function objectsPanel(body) {
  const hints = [];
  unplacedSection(body, null, hints, acts);
  placedSection(body);
  const g = el("div", { class: "kv" });
  for (const kind of OBJ_KINDS) {
    const all = S.base.meta.objects.filter((o) => o.kind === kind), on = all.filter((o) => !isUnplaced(o.id));
    const moved = on.filter((o) => isMoved(o.id)).length, away = all.length - on.length;
    g.append(el("span", {}, KIND_INFO[kind].label), el("span", {}, `${on.length} placed${away ? `, ${away} unplaced` : ""}, ${moved} moved`));
  }
  g.append(el("span", {}, "Base"), el("span", {}, baseChangeText() || "where the game has it"));
  body.append(details("objects", "Details", (box) => box.append(sub("Objects"), g), { status: "counts per kind" }));
  help("objects", [
    ...hints,
    "Placed objects are listed by kind: click one to select it on the map and show its panel.",
  ]);
}

function placedSection(body) {
  const on = S.base.meta.objects.filter((o) => !isUnplaced(o.id));
  body.append(sub("Placed", on.length ? `${on.length}` : "none"));
  if (!on.length) { body.append(el("div", { class: "hint" }, "Nothing is placed yet.")); return; }
  const issues = issueLevels();
  for (const kind of OBJ_KINDS) {
    const all = S.base.meta.objects.filter((o) => o.kind === kind), list = all.filter((o) => !isUnplaced(o.id));
    if (!list.length) continue;
    const det = el("details", { class: "unplaced placed", "data-kind": kind });
    det.open = openPlaced.has(kind);
    det.addEventListener("toggle", () => { if (det.open) openPlaced.add(kind); else openPlaced.delete(kind); });
    det.append(el("summary", {}, kindIcon(kind), KIND_INFO[kind].label, el("span", { class: "meta" }, `${list.length} / ${all.length}`)));
    const box = el("div", { class: "list" });
    for (const o of list) box.append(placedRow(o, issues, () => pick(o), true));
    det.append(box);
    body.append(det);
  }
}
