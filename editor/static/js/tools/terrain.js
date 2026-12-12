// SPDX-License-Identifier: GPL-3.0-or-later
// Landscape generator: seeded band-limited noise hills (generated on the server), blended into the original
// towards the tile edge. The base plateau is always kept.
import { S } from "../state.js";
import { updateTerrain, recompose } from "../app.js";
import { history, valueCmd } from "../history.js";
import { el, slider, seg, sub } from "../ui.js";

const clone = (v) => JSON.parse(JSON.stringify(v));
const PARAMS = [
  ["mean", "Mean height", -60, 20, 0.5, "m"],
  ["broad", "Broad hills", 0, 25, 0.1, "m, 270 m waves"],
  ["rolling", "Rolling hills", 0, 10, 0.1, "m, 115 m waves"],
  ["detail", "Detail", 0, 4, 0.05, "m, 48 m waves"],
  ["micro", "Micro", 0, 1, 0.01, "m, 12 m waves"],
  ["ridge", "Ridges", 0, 8, 0.1, "m on high ground"],
  ["edge_keep", "Edge kept", 0, 150, 1, "m of original at the tile edge"],
  ["edge_blend", "Edge blend", 5, 250, 1, "m blend into the original"],
];

function commit(label, before) {
  const after = clone(S.level.terrain);
  if (JSON.stringify(before) === JSON.stringify(after)) return;
  history.push(valueCmd(label, null, (v) => { S.level.terrain = v; updateTerrain(); document.dispatchEvent(new CustomEvent("panel-refresh")); }, before, after));
}

export default {
  id: "terrain", label: "Landscape generator", key: "t",
  icon: '<path d="M2 19 L8 9 L12 14 L15 10 L22 19 Z"/><circle cx="17" cy="5" r="2"/>',
  down() { return false; },
  panel(body) {
    const t = S.level.terrain;
    body.append(el("div", { class: "hint" }, "Seeded random terrain from a few parameters, generated on the server with the same noise as the build tools. The base plateau is always kept and feathered into the new ground; the tile edge blends back to the original."));
    body.append(seg([["original", "Original"], ["generated", "Generated"]], t.mode, (v) => {
      const before = clone(t); t.mode = v; updateTerrain(); commit(v === "generated" ? "Use generated terrain" : "Use original terrain", before);
      document.dispatchEvent(new CustomEvent("panel-refresh"));
    }));
    const seedIn = el("input", { type: "number", value: t.seed, step: 1, style: "flex:1" });
    const applySeed = (v) => { const before = clone(t); t.seed = v | 0; seedIn.value = t.seed; if (t.mode !== "generated") t.mode = "generated"; updateTerrain(); commit(`Terrain seed ${t.seed}`, before); };
    seedIn.addEventListener("change", () => applySeed(+seedIn.value));
    seedIn.addEventListener("keydown", (e) => e.stopPropagation());
    body.append(el("label", { class: "field" }, el("span", {}, "Seed"), el("div", { class: "ctl" }, seedIn,
      el("button", { class: "btn", title: "Random seed", onclick: () => applySeed(Math.floor(Math.random() * 1e6)) }, "Random"))));
    body.append(sub("Shape"));
    for (const [k, label, min, max, step, unit] of PARAMS) {
      if (k === "edge_keep") body.append(sub("Blend to original"));
      const row = slider(label, {
        min, max, step, value: t[k], get: () => clone(t),
        onInput: (v) => { t[k] = v; if (t.mode === "generated") updateTerrain(); },
        onCommit: (v, before) => { t[k] = v; commit(`Terrain ${label.toLowerCase()}`, before); },
      });
      row.title = unit;
      body.append(row);
    }
    // The game's ground is finer than the editor's 1 m map: under generated terrain its leftover ridges (along the
    // old cliffs and roads) are smoothed away unless the level keeps them (terrain old_relief "keep"; absent: smooth).
    body.append(sub("Old ground"));
    const keep = el("input", { type: "checkbox", checked: t.old_relief === "keep", disabled: t.mode !== "generated" });
    keep.addEventListener("change", () => {
      const before = clone(t);
      if (keep.checked) t.old_relief = "keep"; else delete t.old_relief;
      commit(keep.checked ? "Keep the old ground's ridges" : "Smooth the old ground's ridges", before);
    });
    body.append(el("label", { class: "field" }, el("span", {}, "Keep the ridges of the game's old ground"), el("div", { class: "ctl" }, keep)));
    body.append(el("div", { class: "hint" }, t.mode !== "generated" ? "Only for generated terrain."
      : "Jagged lines remain where the game's cliffs and roads were. Untick for smooth ground. They are finer than the editor's map, so they show only in the game."));
    body.append(el("div", { class: "row" },
      el("button", { class: "btn primary", onclick: () => { const before = clone(t); t.mode = "generated"; updateTerrain(); commit("Regenerate terrain", before); } }, "Regenerate"),
      el("button", { class: "btn", title: "Back to the default terrain settings", onclick: () => {
        const before = clone(t);
        Object.assign(t, { mean: -24, broad: 7.5, rolling: 2, detail: 0.5, micro: 0.08, ridge: 1.8, edge_keep: 40, edge_blend: 100 });
        updateTerrain(); commit("Reset terrain parameters", before);
        document.dispatchEvent(new CustomEvent("panel-refresh"));
      } }, "Defaults")));
    body.append(el("div", { class: "hint" }, "Sculpting, roads and building pads are layered on top of this, so regenerating keeps them."));
  },
};

export { recompose };
