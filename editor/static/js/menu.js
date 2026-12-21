// SPDX-License-Identifier: GPL-3.0-or-later
// One dropdown menu, for the top bar's LEVEL, SITE and GAME and for right-click menus.
//
// A menu is an element with role="menu" holding items (role="menuitem": buttons or links), <hr> separators and plain
// text. An item with aria-disabled="true" shows as disabled and does nothing when chosen; its data-reason says why,
// on a line under it and as its tooltip. An item with the class "off" (Build and Install while the game is updated
// past the editor's files) shows as disabled with its reason too, but still runs when chosen, so its command explains
// itself as it does on the bar. A hidden item is skipped.
//
// openMenu(menu, { anchor, at, button, focus, onSide, onClose }) shows it under anchor (an element) or at a point
// (at = { x, y } in window pixels). Only one menu is open at a time. buildMenu(items) makes a menu from a list:
// { label, key, disabled, reason, action, checked, cls, title } for an item (checked makes it a menuitemcheckbox),
// "-" for a separator, { text } for a line of text, { head, kind | color, tag } for a heading line.
// contextMenu(items, x, y) opens such a menu at a point and removes it when it closes. menuBar(buttons) wires the
// top bar's menu buttons (data-menu names the menu's id).
//
// Keys: Enter, Space or Down on a menu button opens its menu (Up opens it at the last item); in a menu Up and Down
// move, Home and End jump, Enter or Space chooses, Esc closes and gives the focus back to the button, Left and Right
// go to the next menu of the bar, a letter jumps to the next item starting with it, Tab closes. A click outside closes.

import { kindIcon } from "./icons.js";

let current = null;      // { menu, button, onSide, onClose }
let hoverAt = -1e9;      // when pointing at a menu button last switched the bar's open menu

const ITEM = '[role="menuitem"], [role="menuitemcheckbox"]';
const shown = (x) => !x.hidden && x.getClientRects().length > 0;
const items = (menu) => [...menu.querySelectorAll(ITEM)].filter(shown);
const inert = (x) => x.getAttribute("aria-disabled") === "true" && !x.classList.contains("off");
// an item's own words, without its key hint or reason line
const labelOf = (x) => [...x.childNodes].filter((n) => !(n.classList && (n.classList.contains("dd-key") || n.classList.contains("dd-reason"))))
  .map((n) => n.textContent).join("").trim();

// Bring the disabled look and reason in line with the item's state before showing it (main.js toggles "off").
function sync(menu) {
  for (const x of menu.querySelectorAll(ITEM)) {
    if (x.classList.contains("off")) { x.setAttribute("aria-disabled", "true"); x.dataset.synced = "1"; }
    else if (x.dataset.synced) { x.removeAttribute("aria-disabled"); delete x.dataset.synced; }
    const off = x.getAttribute("aria-disabled") === "true", why = off ? x.dataset.reason || "" : "";
    let r = x.querySelector(":scope > .dd-reason");
    if (why) {
      if (!r) { r = document.createElement("small"); r.className = "dd-reason"; x.append(r); }
      r.textContent = why;
      if (!x.dataset.title) x.dataset.title = x.title || "";
      x.title = why;
    } else {
      if (r) r.remove();
      if (x.dataset.title !== undefined) { x.title = x.dataset.title; delete x.dataset.title; }
    }
  }
}

function place(menu, { anchor, at }) {
  menu.style.left = "0px"; menu.style.top = "0px";
  menu.hidden = false;
  const w = menu.offsetWidth, h = menu.offsetHeight, vw = window.innerWidth, vh = window.innerHeight;
  let x, y;
  if (anchor) {
    const r = anchor.getBoundingClientRect();
    x = r.left; y = r.bottom;
    if (x + w > vw - 4) x = r.right - w;         // near the right edge: right-aligned under the button
  } else {
    x = at.x; y = at.y;
    if (x + w > vw - 4) x = at.x - w;
    if (y + h > vh - 4) y = at.y - h;
  }
  menu.style.left = `${Math.max(4, Math.min(x, vw - w - 4))}px`;
  menu.style.top = `${Math.max(4, Math.min(y, vh - h - 4))}px`;
}

export function openMenu(menu, opts = {}) {
  if (current) closeMenu(false);
  sync(menu);
  place(menu, opts);
  current = { menu, button: opts.button || null, onSide: opts.onSide || null, onClose: opts.onClose || null };
  if (current.button) { current.button.setAttribute("aria-expanded", "true"); current.button.classList.add("open"); }
  const list = items(menu);
  const f = opts.focus === "last" ? list[list.length - 1] : opts.focus === "menu" ? null : list[0];
  (f || menu).focus({ preventScroll: true });
}

// Close the open menu; with restore, the focus goes back to its button.
export function closeMenu(restore = true) {
  const c = current;
  if (!c) return;
  current = null;
  c.menu.hidden = true;
  if (c.button) { c.button.setAttribute("aria-expanded", "false"); c.button.classList.remove("open"); if (restore) c.button.focus({ preventScroll: true }); }
  if (c.onClose) c.onClose();
  if (c.menu.dataset.transient) c.menu.remove();
}

export const menuOpen = () => !!current;

function choose(item) {
  if (inert(item)) return;
  closeMenu(true);
  item.click();
}

function move(menu, d) {
  const list = items(menu);
  if (!list.length) return;
  const i = list.indexOf(document.activeElement);
  const n = i < 0 ? (d > 0 ? 0 : list.length - 1) : (i + d + list.length) % list.length;
  list[n].focus({ preventScroll: true });
}

function bindMenu(menu) {
  if (menu.dataset.bound) return;
  menu.dataset.bound = "1";
  menu.setAttribute("role", "menu");
  if (!menu.hasAttribute("tabindex")) menu.tabIndex = -1;
  for (const x of menu.querySelectorAll(ITEM)) x.tabIndex = -1;
  for (const x of menu.querySelectorAll("hr")) x.setAttribute("role", "separator");
  menu.addEventListener("keydown", (e) => {
    if (!current || current.menu !== menu) return;
    const list = items(menu), k = e.key;
    if (k === "Tab") { closeMenu(true); return; }               // the focus then moves on from the button
    e.stopPropagation();                                          // no editor shortcut while a menu is open
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    let done = true;
    if (k === "ArrowDown") move(menu, 1);
    else if (k === "ArrowUp") move(menu, -1);
    else if (k === "Home") list[0] && list[0].focus();
    else if (k === "End") list.length && list[list.length - 1].focus();
    else if (k === "Enter" || k === " ") { const it = document.activeElement.closest && document.activeElement.closest(ITEM); if (it && menu.contains(it)) choose(it); }
    else if (k === "Escape") closeMenu(true);
    else if ((k === "ArrowLeft" || k === "ArrowRight") && current.onSide) current.onSide(k === "ArrowLeft" ? -1 : 1);
    else if (k.length === 1 && /\S/.test(k)) {
      const ch = k.toLowerCase(), i = list.indexOf(document.activeElement);
      const order = [...list.slice(i + 1), ...list.slice(0, i + 1)];
      const hit = order.find((x) => labelOf(x).toLowerCase().startsWith(ch));
      if (hit) hit.focus();
    } else done = false;
    if (done) e.preventDefault();
  });
  // a click on an item closes the menu before the item's own handler runs (a window it opens keeps the focus)
  menu.addEventListener("click", (e) => {
    const it = e.target.closest(ITEM);
    if (!it || !menu.contains(it)) return;
    if (inert(it)) { e.preventDefault(); e.stopPropagation(); return; }
    if (current && current.menu === menu) closeMenu(true);
  }, true);
  menu.addEventListener("pointermove", (e) => {
    const it = e.target.closest(ITEM);
    if (it && menu.contains(it) && document.activeElement !== it) it.focus({ preventScroll: true });
  });
}

document.addEventListener("pointerdown", (e) => {
  if (!current) return;
  if (current.menu.contains(e.target) || (current.button && current.button.contains(e.target))) return;
  closeMenu(false);
}, true);
window.addEventListener("resize", () => closeMenu(false));
window.addEventListener("blur", () => closeMenu(false));

export function buildMenu(list) {
  const m = document.createElement("div");
  m.className = "dd-menu";
  m.hidden = true;
  for (const it of list) {
    if (it === "-") { m.append(document.createElement("hr")); continue; }
    if (it.text != null) { const t = document.createElement("div"); t.className = "dd-text"; t.textContent = it.text; m.append(t); continue; }
    if (it.head != null) {            // a heading line: what the menu is for (a kind's glyph, a name, a tag)
      const t = document.createElement("div"); t.className = "dd-head";
      if (it.kind) t.append(kindIcon(it.kind));
      else if (it.color) { const d = document.createElement("span"); d.className = "dd-dot"; d.style.background = it.color; d.setAttribute("aria-hidden", "true"); t.append(d); }
      const n = document.createElement("span"); n.className = "dd-hn"; n.textContent = it.head; t.append(n);
      if (it.tag) { const g = document.createElement("span"); g.className = "ol-tag"; g.textContent = it.tag; t.append(g); }
      m.append(t); continue;
    }
    const b = document.createElement("button");
    b.type = "button"; b.setAttribute("role", it.checked != null ? "menuitemcheckbox" : "menuitem");
    if (it.checked != null) b.setAttribute("aria-checked", String(!!it.checked));
    if (it.cls) b.className = it.cls;
    if (it.title) b.title = it.title;
    b.append(it.label);
    if (it.key) { const k = document.createElement("span"); k.className = "dd-key"; k.setAttribute("aria-hidden", "true"); k.textContent = it.key; b.append(k); }
    if (it.disabled) { b.setAttribute("aria-disabled", "true"); if (it.reason) b.dataset.reason = it.reason; }
    if (it.action) b.addEventListener("click", () => it.action());
    m.append(b);
  }
  bindMenu(m);
  return m;
}

export function contextMenu(list, x, y, opts = {}) {
  const m = buildMenu(list);
  m.dataset.transient = "1";
  document.body.append(m);
  openMenu(m, { at: { x, y }, focus: "first", ...opts });
  return m;
}

export function menuBar(buttons) {
  const list = [...buttons];
  const menuOf = (b) => document.getElementById(b.dataset.menu);
  const open = (b, focus) => openMenu(menuOf(b), { anchor: b, button: b, focus,
    onSide: (d) => open(list[(list.indexOf(b) + d + list.length) % list.length], "first") });
  for (const b of list) {
    const m = menuOf(b);
    bindMenu(m);
    b.setAttribute("aria-haspopup", "menu");
    b.setAttribute("aria-expanded", "false");
    b.setAttribute("aria-controls", m.id);
    if (b.id) m.setAttribute("aria-labelledby", b.id);
    b.addEventListener("click", (e) => {
      // a menu that pointing at its button opened a moment ago stays open when the button is then clicked
      if (current && current.button === b) { if (performance.now() - hoverAt > 400) closeMenu(false); }
      else open(b, e.detail === 0 ? "first" : "menu");
    });
    b.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " " || e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault(); e.stopPropagation();
        open(b, e.key === "ArrowUp" ? "last" : "first");
      }
    });
    // with a menu of the bar open, pointing at another menu button opens that one
    b.addEventListener("pointerenter", () => {
      if (current && current.button && current.button !== b && list.includes(current.button)) { open(b, "menu"); hoverAt = performance.now(); }
    });
  }
}
