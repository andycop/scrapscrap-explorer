// SPDX-License-Identifier: GPL-3.0-or-later
// The side column's tab strip: the first tab shows the tool's panel (or the selected object's), the others their own
// panel. Each tab is one entry given to setupTabs, so a further tab (Layers, later) is one more entry, not new code.
// Which tab shows is kept for the session (sessionStorage, so also through a reload); main.js renderPanel draws only
// the tab that shows.
import { el } from "./ui.js";

// tabs: [{ id, label() (its name now), body (its tabpanel element) }]
let tabs = [], current = null, held = 0, onShow = null;
const scrolls = {};              // each panel's scroll position while it is hidden
const TAB_KEY = "scrapedit.sideTab";

export function setupTabs(strip, defs, show) {
  tabs = defs; current = defs[0].id; onShow = show;
  try { const was = sessionStorage.getItem(TAB_KEY); if (defs.some((t) => t.id === was)) current = was; } catch (_) { /* the first tab */ }
  strip.setAttribute("role", "tablist");
  strip.setAttribute("aria-label", "Side panel");
  for (const t of defs) {
    t.btn = el("button", { type: "button", class: "stab", role: "tab", id: `tab-${t.id}`, "aria-controls": t.body.id, "data-tab": t.id },
      el("span", { class: "stab-t" }));
    t.btn.addEventListener("click", () => showTab(t.id));
    t.body.setAttribute("role", "tabpanel");
    t.body.setAttribute("aria-labelledby", t.btn.id);   // no tab stop of its own: Tab goes from the tab to its first control
    strip.append(t.btn);
  }
  // Left and Right (Home, End) move between the tabs and show the one reached; the editor's own keys (arrows nudge
  // the selection, Space pans) must not see them, nor Enter and Space pressing a tab.
  strip.addEventListener("keydown", (e) => {
    const i = tabs.findIndex((t) => t.btn === document.activeElement);
    if (i < 0) return;
    const to = { ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: tabs.length - 1 }[e.key];
    if (to !== undefined) {
      e.preventDefault(); e.stopPropagation();
      const t = tabs[(to + tabs.length) % tabs.length];
      showTab(t.id); t.btn.focus();
    } else if (e.key === "Enter" || e.key === " ") e.stopPropagation();
  });
  mark();
}

export const currentTab = () => tabs.find((t) => t.id === current);
export const firstTab = () => tabs[0].id;

// Show a tab (no change when it already shows). The panel that is hidden keeps its scroll position for its return.
export function showTab(id) {
  if (id === current || !tabs.some((t) => t.id === id)) return;
  const was = currentTab();
  scrolls[was.id] = was.body.scrollTop;
  current = id;
  try { sessionStorage.setItem(TAB_KEY, id); } catch (_) { /* storage off: kept for this page only */ }
  mark();
  if (onShow) onShow();
}
export const restoreScroll = (t) => { if (scrolls[t.id] != null) { t.body.scrollTop = scrolls[t.id]; delete scrolls[t.id]; } };

// The first tab, for a new tool or an object selected, unless the change comes from inside a tab that should stay in
// view (placing from the Objects tab): fn runs with the tab held; it may be async.
export function showFirst() { if (!held) showTab(firstTab()); }
export function holdTab(fn) {
  held++;
  let r;
  try { r = fn(); } catch (e) { held--; throw e; }
  if (r && typeof r.then === "function") return Promise.resolve(r).finally(() => { held--; });
  held--;
  return r;
}

// The tabs' names and which one is selected; called after each redraw (the first tab's name follows the tool).
export function mark() {
  for (const t of tabs) {
    const on = t.id === current;
    t.btn.querySelector(".stab-t").textContent = t.label();
    t.btn.classList.toggle("on", on);
    t.btn.setAttribute("aria-selected", String(on));
    t.btn.tabIndex = on ? 0 : -1;
    t.body.hidden = !on;
  }
}
