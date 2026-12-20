// SPDX-License-Identifier: GPL-3.0-or-later
// Small DOM helpers for panels, dialogs and notices.

export function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "style") e.style.cssText = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "html") e.innerHTML = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}

// Slider + number. opts: { min, max, step, value, fmt, onInput(v), onCommit(v, before) }
export function slider(label, opts) {
  const fmtv = opts.fmt || ((v) => String(+(+v).toFixed(3)));
  const range = el("input", { type: "range", min: opts.min, max: opts.max, step: opts.step ?? "any", value: opts.value, "aria-label": label });
  const num = el("input", { type: "number", min: opts.min, max: opts.max, step: opts.step ?? "any", value: fmtv(opts.value), style: "width:64px;flex:0 0 64px", "aria-label": `${label}, exact value` });
  let before = null;
  const input = (v) => {
    if (before === null) before = opts.get ? opts.get() : opts.value;
    opts.onInput && opts.onInput(v);
  };
  const commit = (v) => {
    if (before !== null && opts.onCommit) opts.onCommit(v, before);
    before = null;
  };
  range.addEventListener("input", () => { num.value = fmtv(+range.value); input(+range.value); });
  range.addEventListener("change", () => commit(+range.value));
  num.addEventListener("change", () => {
    let v = +num.value; if (!Number.isFinite(v)) return;
    range.value = v; input(v); commit(v);
  });
  const row = el("label", { class: "field" }, el("span", {}, label), el("div", { class: "ctl" }, range, num));
  row.set = (v) => { range.value = v; num.value = fmtv(v); };
  return row;
}

export function numberField(label, value, onCommit, attrs = {}) {
  const inp = el("input", Object.assign({ type: "number", step: "any", value }, attrs));
  inp.addEventListener("change", () => { const v = +inp.value; if (Number.isFinite(v)) onCommit(v); });
  inp.addEventListener("keydown", (e) => e.stopPropagation());
  const row = el("label", { class: "field" }, el("span", {}, label), el("div", { class: "ctl" }, inp));
  row.input = inp;
  return row;
}

export function seg(options, value, onChange) {
  const box = el("div", { class: "seg", role: "group" });
  for (const [v, label, title] of options) {
    const b = el("button", { type: "button", class: v === value ? "on" : "", title: title || "", "aria-pressed": String(v === value) }, label);
    b.addEventListener("click", () => { for (const x of box.children) { x.classList.remove("on"); x.setAttribute("aria-pressed", "false"); } b.classList.add("on"); b.setAttribute("aria-pressed", "true"); onChange(v); });
    box.append(b);
  }
  return box;
}

export function sub(title, right) { return el("div", { class: "sub" }, el("span", {}, title), right ? el("span", {}, right) : null); }

// ---------------------------------------------------------------- panel frame
// The tool panel is drawn again from scratch on every change (main.js renderPanel), so what is open is kept here, per
// key, for the session.
const openSections = new Set(), openHelp = new Set();
let pendingHelp = null;

// Enter and Space press a focused button; the editor's own key handler (Space pans the map) must not see them.
const ownKeys = (e) => { if (e.key === "Enter" || e.key === " ") e.stopPropagation(); };

// A collapsible section, closed until opened; buildBody(box) fills it when it is open. opts.status: a short text at the
// right of the heading (opts.bad: in red, for a failing check, so it shows while the section is closed; "warn": in amber).
export function details(key, summaryText, buildBody, opts = {}) {
  const id = "dsec-" + key.replace(/[^\w-]/g, "_");
  const open = openSections.has(key);
  const box = el("div", { class: "dsec-body", id, hidden: !open });
  const head = el("button", { type: "button", class: "dsec-head", "aria-expanded": String(open), "aria-controls": id, "data-fkey": "dsec:" + key, onkeydown: ownKeys },
    el("span", { class: "dsec-mark", "aria-hidden": "true" }), el("span", { class: "dsec-name" }, summaryText),
    opts.status ? el("span", { class: "dsec-status" + (opts.bad === "warn" ? " warn" : opts.bad ? " bad" : "") }, opts.status) : null);
  const sec = el("div", { class: "dsec" + (open ? " open" : "") }, head, box);
  const fill = () => { if (!box.childNodes.length) buildBody(box); };
  head.addEventListener("click", () => {
    const now = !openSections.has(key);
    if (now) openSections.add(key); else openSections.delete(key);
    head.setAttribute("aria-expanded", String(now)); sec.classList.toggle("open", now); box.hidden = !now;
    if (now) fill();
  });
  if (open) fill();
  return sec;
}

// The heading of a selected object's panel: its colour, name and kind, a short figure (fig: [text, class], for a failing
// check), a tag (MOVED), and an x that deselects (onClose). Keyboard: the x is a button; Enter and Space press it.
export function objectHead({ color, name, kind, fig, tag, onClose }) {
  const x = el("button", { type: "button", class: "objx", title: "Deselect (Esc)", "aria-label": "Deselect", "data-fkey": "deselect", onkeydown: ownKeys }, "\u00d7");
  x.addEventListener("click", (e) => {
    const byKey = e.detail === 0;
    onClose();
    if (byKey) setTimeout(() => {           // the panel is drawn again without the x: the keyboard goes on in the panel
      const f = document.querySelector("#options-body button:not([disabled]), #options-body input, #options-title .stab.on");
      if (f) f.focus();
    }, 0);
  });
  return el("div", { class: "ohead" },
    el("span", { class: "sw", style: `background:${color}` }),
    el("b", { class: "nm" }, name),
    kind ? el("span", { class: "kd" }, kind) : null,
    fig ? el("span", { class: "fig " + (fig[1] || "") }, fig[0]) : null,
    el("span", { class: "sp" }),
    tag ? el("span", { class: "tag moved" }, tag) : null,
    x);
}

// A panel's hint paragraphs, shown behind a ? button in the panel heading (panelHead puts it there). The text is
// passed through as given. Call it from a tool's panel(); paragraphs that are null or empty are left out.
export function help(key, paragraphs) {
  const ps = paragraphs.filter((p) => p != null && p !== "" && p !== false);
  if (ps.length) pendingHelp = { key, paragraphs: ps };
}

// The ? of the side column's tab strip (slot), when the panel just drawn called help(). The help text, when open, goes
// at the top of the panel body. (The panel's name is its tab: sidetabs.js.)
export function panelHead(slot, body) {
  const hp = pendingHelp; pendingHelp = null;
  slot.replaceChildren();
  if (!hp) return;
  const open = openHelp.has(hp.key);
  const boxId = "helptext-" + hp.key.replace(/[^\w-]/g, "_");
  const btn = el("button", { type: "button", class: "help-btn" + (open ? " on" : ""), title: open ? "Hide the help" : "How this works",
    "aria-label": "Help", "aria-expanded": String(open), "aria-controls": boxId, "data-fkey": "help", onkeydown: ownKeys }, "?");
  const text = el("div", { class: "helptext", id: boxId, hidden: !open }, ...hp.paragraphs.map((p) => el("p", {}, p)));
  const set = (on) => {
    if (on) openHelp.add(hp.key); else openHelp.delete(hp.key);
    btn.classList.toggle("on", on); btn.setAttribute("aria-expanded", String(on)); btn.title = on ? "Hide the help" : "How this works";
    text.hidden = !on;
  };
  btn.addEventListener("click", () => set(!openHelp.has(hp.key)));
  btn.closeHelp = () => set(false);
  slot.append(btn);
  body.prepend(text);
}

// Esc closes the open help first (no window open over the editor).
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  const btn = document.querySelector(".help-btn.on");
  if (!btn || !document.getElementById("modal")?.classList.contains("hidden")) return;
  e.stopPropagation(); e.preventDefault();
  btn.closeHelp();
}, true);

let toastTimer = null;
export function toast(msg, isErr = false, ms = 2600) {
  const t = document.getElementById("toast");
  t.textContent = msg; t.className = "show" + (isErr ? " err" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = ""), ms);
}

// The controls of box that Tab can stop at, in the page's order: the ring a window's Tab goes round (modal). Only what
// can take the focus and is in sight: nothing disabled, with tabindex -1, inert or inside something inert, hidden
// (display none, visibility hidden, or inside closed details), or without any size. A control that keeps its room
// while it is hidden (visibility hidden) is therefore not in the ring.
const TAB_STOPS = "button, input, select, textarea, a[href], summary, [tabindex]";
export function tabStops(box) {
  return [...box.querySelectorAll(TAB_STOPS)].filter((x) => {
    if (x.disabled || x.tabIndex < 0 || x.type === "hidden") return false;
    if (x.closest("[inert]") || x.closest("fieldset[disabled]")) return false;
    if (x.tagName === "SUMMARY" && !(x.parentElement && x.parentElement.tagName === "DETAILS" && x.parentElement.querySelector(":scope > summary") === x)) return false;
    if (x.offsetParent === null && getComputedStyle(x).position !== "fixed") return false;   // (display none)
    if (typeof x.checkVisibility === "function" ? !x.checkVisibility({ visibilityProperty: true }) : getComputedStyle(x).visibility !== "visible") return false;
    const r = x.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  });
}

// The ring as Tab steps round it: the stops of box, with one stop for a group of radio buttons, as in a browser (the
// one that has the focus, else the chosen one, else the group's first). a: the element that has the focus.
function tabRing(box, a) {
  const items = tabStops(box);
  const group = (x) => items.filter((y) => y.type === "radio" && y.name === x.name && y.form === x.form);
  return items.filter((x) => {
    if (x.type !== "radio" || !x.name) return true;
    const g = group(x);
    return x === (g.includes(a) ? a : g.find((y) => y.checked) || g[0]);
  });
}

// Give x the focus as a step of Tab does: the text of a field is selected, and the focus is shown. A browser may not
// count a focus given by the page as one from the keyboard (:focus-visible), so the stop is marked for the style
// sheet (.tab-here) for as long as it has the focus.
function tabTo(x) {
  x.focus();
  if (document.activeElement !== x) return;
  if (x.tagName === "INPUT" && typeof x.select === "function") { try { x.select(); } catch { /* a kind without text */ } }
  x.classList.add("tab-here");
  x.addEventListener("blur", () => x.classList.remove("tab-here"), { once: true });
}

// Modal dialog. buttons: [[label, value, primary]]. body: element. Returns a promise of the chosen value.
// opts.check(value), optional: called before the window closes on any value but null (Cancel, Escape). It may be async;
// a text it returns (or the message of an error it throws) is shown inside the window, next to opts.input, and the
// window stays open with everything entered kept; focus goes back to opts.input with its text selected.
// opts.noEnter: Enter does nothing (the player must click). opts.enterAfter: Enter is ignored for that many ms after
// the window opens, and a held key's repeats always. opts.leaveWhileBusy: Cancel and Escape close the window while
// check runs; what check gives afterwards is dropped.
// opts.cls: a class for the window's box (for example "wait", the player page's panel look of the build window).
// opts.controls: elements put in the button row after the buttons, which do not close the window when pressed (the
// build window's Cancel: it asks the server, and the window stays to say what came of it).
// opts.locked: the window closes only through its buttons. Escape does nothing, and no key reaches the editor behind it.
// Enter presses the primary button, or the button that has the focus (unless noEnter or enterAfter holds it back).
// A locked window without buttons (a build that is running) stays until the next window replaces it.
// Every window: a click outside it shakes its buttons, since one of them has to be chosen. A new window replaces the
// one that is open; the replaced one's promise resolves with undefined.
let openModal = null;
export function modal(title, body, buttons, opts = {}) {
  const m = document.getElementById("modal");
  if (openModal) openModal.close(undefined, false);
  if (!m.shakeBound) {
    m.shakeBound = true;
    m.addEventListener("mousedown", (e) => { if (e.target === m) { e.preventDefault(); shakeModal(); } });
  }
  document.getElementById("modal-title").textContent = title;
  const b = document.getElementById("modal-body"); b.replaceChildren(body);
  const acts = document.getElementById("modal-actions"); acts.replaceChildren();
  acts.classList.toggle("empty", !buttons.length && !(opts.controls || []).length);
  m.classList.remove("hidden");
  const box = m.querySelector(".modal-box");             // focus moves into the window: Space or Enter no longer
  box.className = "modal-box" + (opts.cls ? ` ${opts.cls}` : "");
  if (!box.hasAttribute("tabindex")) box.tabIndex = -1;   // press a button behind it
  if (!box.contains(document.activeElement)) box.focus({ preventScroll: true });
  return new Promise((resolve) => {
    let busy = false, errEl = null, closed = false;
    const opened = performance.now();
    const me = {
      close(v, hide = true) {
        if (closed) return;
        closed = true;
        if (openModal === me) openModal = null;
        document.removeEventListener("keydown", key, true);
        if (hide) m.classList.add("hidden");
        resolve(v);
      },
    };
    openModal = me;
    const close = (v) => me.close(v);
    const showError = (msg) => {
      if (!errEl) {
        errEl = el("p", { class: "err", role: "alert" });
        if (opts.input) opts.input.after(errEl); else body.append(errEl);
      }
      errEl.textContent = msg;
      if (opts.input) { opts.input.focus(); opts.input.select && opts.input.select(); }
    };
    const done = async (v) => {
      if (closed) return;
      if (busy) { if (v == null && opts.leaveWhileBusy) close(null); return; }
      if (opts.check && v != null) {
        busy = true;
        for (const x of acts.querySelectorAll("button")) x.disabled = !(opts.leaveWhileBusy && x.dataset.cancel);
        let msg = null;
        try { msg = await opts.check(v); } catch (e) { msg = (e && e.message) || String(e); }
        busy = false;
        if (closed) return;
        for (const x of acts.querySelectorAll("button")) x.disabled = false;
        if (msg) { showError(msg); return; }
      }
      close(v);
    };
    const key = (e) => {
      if (e.key === "Escape") { e.stopPropagation(); if (opts.locked) shakeModal(); else if (!busy || opts.leaveWhileBusy) close(null); return; }
      if (e.key === "Enter" && e.target.tagName !== "TEXTAREA") {
        e.stopPropagation();
        if (box.contains(e.target) && /^(BUTTON|SUMMARY|A)$/.test(e.target.tagName)) {   // a button (or link) that has
          // the focus: Enter presses that one, unless noEnter or enterAfter holds Enter back as below
          if (opts.noEnter || (opts.enterAfter && (e.repeat || performance.now() - opened < opts.enterAfter))) e.preventDefault();
          return;
        }
        e.preventDefault();
        if (opts.noEnter || (opts.enterAfter && (e.repeat || performance.now() - opened < opts.enterAfter))) return;
        const p = buttons.find((x) => x[2]);
        if (p) done(p[1]); else if (opts.locked) shakeModal(); else done(null);
        return;
      }
      if (e.key === "Tab" && !e.ctrlKey && !e.metaKey) {   // Tab goes round the window's own controls
        // Every step is made here, none by the browser: which controls a browser's own Tab stops at differs between
        // browsers and their settings (some pass over buttons and links), so the ring would have gaps there.
        e.preventDefault();
        if (opts.locked) e.stopPropagation();
        const a = document.activeElement, items = tabRing(box, a), back = e.shiftKey;
        if (!items.length) return;
        const i = items.indexOf(a);
        let to = null;
        if (i >= 0) to = items[(i + (back ? items.length - 1 : 1)) % items.length];
        else if (a && a !== box && box.contains(a)) {
          // from something of the window that is no stop of the ring (a list that scrolls, a button that has just
          // been switched off): the nearest stop on that side of it in the page's order
          const side = back ? Node.DOCUMENT_POSITION_PRECEDING : Node.DOCUMENT_POSITION_FOLLOWING;
          const on = items.filter((x) => a.compareDocumentPosition(x) & side);
          to = back ? on[on.length - 1] : on[0];
        }
        tabTo(to || items[back ? items.length - 1 : 0]);   // (round to the other end, or in from the window itself)
        return;
      }
      if (opts.locked) {                                // no shortcut of the editor behind it (undo, tools, save),
        e.stopPropagation();                            // and no key reaches a control behind it
        if (!box.contains(e.target)) e.preventDefault();
      }
    };
    document.addEventListener("keydown", key, true);
    for (const [label, value, primary] of buttons) acts.append(el("button", { class: "btn" + (primary ? " primary" : ""), "data-cancel": value == null ? "1" : null, onclick: () => done(value) }, label));
    for (const c of opts.controls || []) acts.append(c);
    m.done = done;
    const f = body.querySelector("input"); if (f) setTimeout(() => { f.focus(); f.select && f.select(); }, 0);
  });
}

// Close the open window, if one is open (its promise resolves with undefined).
export function closeModal() { if (openModal) openModal.close(undefined); }

// Shake the open window's buttons (or the whole window when it has none to press): one of them has to be chosen.
export function shakeModal() {
  const m = document.getElementById("modal"), acts = document.getElementById("modal-actions");
  const t = acts.querySelector("button:not([disabled])") ? acts : m.querySelector(".modal-box");
  t.classList.remove("shake");
  void t.offsetWidth;                                 // restart the animation when it is still running
  t.classList.add("shake");
  t.addEventListener("animationend", () => t.classList.remove("shake"), { once: true });
}

// check(text), optional: as modal's opts.check, given the text typed; a text it returns keeps the window open.
export async function prompt(title, label, value, check = null) {
  const inp = el("input", { type: "text", value: value || "" });
  const body = el("div", {}, el("div", { class: "hint" }, label), inp);
  const ok = await modal(title, body, [["Cancel", null], ["OK", "ok", true]], check ? { input: inp, check: () => check(inp.value) } : {});
  return ok ? inp.value.trim() : null;
}
