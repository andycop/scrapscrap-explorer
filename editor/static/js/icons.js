// SPDX-License-Identifier: GPL-3.0-or-later
// The tool palette's glyphs (24 x 24 SVG paths), shared by the palette and the rows of the object lists.
import { KIND_INFO } from "./state.js";

export const ICON = {
  select: '<path d="M5 3 L5 19 L9 15 L12 21 L14.5 20 L11.5 14 L17 14 Z"/>',
  building: '<path d="M3 21V10l6-4v15M9 21V8l8-4v17M3 21h18M12 10h2M12 14h2"/>',
  puzzle: '<rect x="4" y="5" width="16" height="11" rx="1"/><path d="M9 20h6M12 16v4M8 9h3M8 12h6"/>',
  relic: '<path d="M12 2 L19 12 L12 22 L5 12 Z"/><path d="M12 7v10"/>',
  crane: '<path d="M6 21V4h2v17M4 21h6M8 5h12M18 5v6M16 11h4v3h-4zM8 9l5-4"/>',
  safe: '<rect x="4" y="4" width="16" height="16" rx="1.5"/><circle cx="12" cy="12" r="3.5"/><path d="M12 8.5v1.5M15.5 12H14"/>',
};

// The glyph of the palette that places this kind, in the kind's colour (the palette's dot), as an inline element.
export function kindIcon(kind) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", "kicon"); s.setAttribute("aria-hidden", "true");
  s.style.color = KIND_INFO[kind].color;
  s.innerHTML = ICON[kind];
  return s;
}
