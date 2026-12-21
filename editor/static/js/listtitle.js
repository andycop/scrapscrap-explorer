// SPDX-License-Identifier: GPL-3.0-or-later
// The one rule for every closed list (select) of the editor's page and the player page: when the chosen entry's text
// is wider than the list's closed box, the list's tooltip (title) gives that text in full; a list whose chosen entry
// fits gets no tooltip from this rule. A tooltip the list was made with is kept: when it already holds the chosen
// entry's text it stays as it is, else the entry's text comes first and the list's own tooltip on a line under it.
// Kept up to date when the choice changes, when the window is resized, for lists added later (panels are made again
// often) and when the pointer comes over a list, so the tooltip shown is always the one for the box as it is.
// The open list, the keyboard and screen readers already give every entry in full.

// the drop arrow with its padding at the end of the closed box (about 23 px in Chromium); the browser checks of the
// editor (editor/tests/browser/lib.mjs LIST_ARROW) measure with the same
export const LIST_ARROW = 24;
let ctx = null;

// whether the chosen entry's text is wider than the closed box, in the list's own font
export function listCut(sel) {
  const o = sel.selectedOptions && sel.selectedOptions[0], text = o ? o.textContent : "";
  if (!text || !(sel.clientWidth > 0)) return false;
  const cs = getComputedStyle(sel);
  ctx = ctx || document.createElement("canvas").getContext("2d");
  ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
  return ctx.measureText(text).width > sel.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - LIST_ARROW;
}

export function fitTitle(sel) {
  if (!sel.isConnected) return;
  if (!("ownTitle" in sel.dataset)) sel.dataset.ownTitle = sel.getAttribute("title") || "";
  const own = sel.dataset.ownTitle, o = sel.selectedOptions[0], text = o ? o.textContent : "";
  const want = !listCut(sel) || own.includes(text) ? own : (own ? `${text}\n${own}` : text);
  if (!want) sel.removeAttribute("title");
  else if (sel.getAttribute("title") !== want) sel.setAttribute("title", want);
}

const all = (root) => (root.tagName === "SELECT" ? [root] : root.querySelectorAll ? [...root.querySelectorAll("select")] : []);
let frame = 0;
const soon = () => { if (!frame) frame = requestAnimationFrame(() => { frame = 0; for (const s of document.querySelectorAll("select")) fitTitle(s); }); };

// once per page, at its start
export function watchListTitles() {
  if (window.__listTitles) return;
  window.__listTitles = true;
  document.addEventListener("change", (e) => { if (e.target.tagName === "SELECT") fitTitle(e.target); soon(); }, true);
  document.addEventListener("mouseover", (e) => { if (e.target.tagName === "SELECT") fitTitle(e.target); }, true);
  document.addEventListener("focusin", (e) => { if (e.target.tagName === "SELECT") fitTitle(e.target); }, true);
  window.addEventListener("resize", soon);
  new MutationObserver((ms) => { if (ms.some((m) => [...m.addedNodes].some((n) => n.nodeType === 1 && all(n).length))) soon(); })
    .observe(document.documentElement, { childList: true, subtree: true });
  soon();
}
