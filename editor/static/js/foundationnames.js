// SPDX-License-Identifier: GPL-3.0-or-later
// What the page calls each foundation. The one place: every text a person reads takes the name from here, so it
// cannot differ between two places. The keys are the values stored in level.json and in world files (settings
// "foundation"; foundations.py FOUNDATIONS); they are never shown on their own and never change.
//   name  the name, as a heading or a list entry starts it
//   tag   what the Level settings list adds after the name (the editor's own advice)
//   does  what it does, in a plain sentence or two. What is said of the game is in the register (docs/game-facts.md
//         F-189 for surface); the rest is the editor's own doing
export const FOUNDATION_NAMES = {
  rest: { name: "Improved foundation", tag: "recommended",
    does: "Each crane and each moved building sits on a flat pad made from your level's own ground." },
  original: { name: "Original foundation", tag: "",
    does: "A moved building brings the shipped map's ground with it." },
  surface: { name: "Flat pad foundation", tag: "not recommended",
    does: "A moved building is set on top of a flat pad, with nothing buried. Some buildings fell apart in the game with it." },
  conform: { name: "Fitted foundation", tag: "experimental",
    does: "The ground is shaped to follow the underside of each moved building. Not checked in the game." },
};
export const FOUNDATION_ORDER = ["rest", "original", "surface", "conform"];   // the list's order: the default of a new level first

// "Improved foundation"; a value the editor does not know is shown as stored, in quotes
export const foundationName = (v) => (FOUNDATION_NAMES[v] ? FOUNDATION_NAMES[v].name : `"${v}"`);
// inside a sentence: "the improved foundation"
export const theFoundation = (v) => (FOUNDATION_NAMES[v] ? `the ${FOUNDATION_NAMES[v].name[0].toLowerCase()}${FOUNDATION_NAMES[v].name.slice(1)}` : `the foundation "${v}"`);
// the Level settings list: "Improved foundation (recommended)"
export const foundationListName = (v) => { const f = FOUNDATION_NAMES[v]; return f ? (f.tag ? `${f.name} (${f.tag})` : f.name) : `"${v}"`; };
// the undo step of choosing one: "Use improved foundation"
export const foundationStep = (v) => `Use ${theFoundation(v).replace(/^the /, "")}`;
