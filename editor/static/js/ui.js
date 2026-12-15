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
  const range = el("input", { type: "range", min: opts.min, max: opts.max, step: opts.step ?? "any", value: opts.value });
  const num = el("input", { type: "number", min: opts.min, max: opts.max, step: opts.step ?? "any", value: fmtv(opts.value), style: "width:64px;flex:0 0 64px" });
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
  const box = el("div", { class: "seg" });
  for (const [v, label, title] of options) {
    const b = el("button", { class: v === value ? "on" : "", title: title || "" }, label);
    b.addEventListener("click", () => { for (const x of box.children) x.classList.remove("on"); b.classList.add("on"); onChange(v); });
    box.append(b);
  }
  return box;
}

export function sub(title, right) { return el("div", { class: "sub" }, el("span", {}, title), right ? el("span", {}, right) : null); }

let toastTimer = null;
export function toast(msg, isErr = false, ms = 2600) {
  const t = document.getElementById("toast");
  t.textContent = msg; t.className = "show" + (isErr ? " err" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = ""), ms);
}

// Modal dialog. buttons: [[label, value, primary]]. body: element. Returns a promise of the chosen value.
// opts.check(value), optional: called before the window closes on any value but null (Cancel, Escape). It may be async;
// a text it returns (or the message of an error it throws) is shown inside the window, next to opts.input, and the
// window stays open with everything entered kept; focus goes back to opts.input with its text selected.
// opts.noEnter: Enter does nothing (the player must click). opts.enterAfter: Enter is ignored for that many ms after
// the window opens, and a held key's repeats always. opts.leaveWhileBusy: Cancel and Escape close the window while
// check runs; what check gives afterwards is dropped.
export function modal(title, body, buttons, opts = {}) {
  const m = document.getElementById("modal");
  document.getElementById("modal-title").textContent = title;
  const b = document.getElementById("modal-body"); b.replaceChildren(body);
  const acts = document.getElementById("modal-actions"); acts.replaceChildren();
  m.classList.remove("hidden");
  return new Promise((resolve) => {
    let busy = false, errEl = null, closed = false;
    const opened = performance.now();
    const close = (v) => { if (closed) return; closed = true; m.classList.add("hidden"); document.removeEventListener("keydown", key, true); resolve(v); };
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
      if (e.key === "Escape") { e.stopPropagation(); if (!busy || opts.leaveWhileBusy) close(null); }
      if (e.key === "Enter" && e.target.tagName !== "TEXTAREA" && !(e.target.tagName === "BUTTON" && e.target.closest(".examples"))) {
        e.stopPropagation(); e.preventDefault();
        if (opts.noEnter || (opts.enterAfter && (e.repeat || performance.now() - opened < opts.enterAfter))) return;
        const p = buttons.find((x) => x[2]); done(p ? p[1] : null);
      }
    };
    document.addEventListener("keydown", key, true);
    for (const [label, value, primary] of buttons) acts.append(el("button", { class: "btn" + (primary ? " primary" : ""), "data-cancel": value == null ? "1" : null, onclick: () => done(value) }, label));
    m.done = done;
    const f = body.querySelector("input"); if (f) setTimeout(() => { f.focus(); f.select && f.select(); }, 0);
  });
}

// check(text), optional: as modal's opts.check, given the text typed; a text it returns keeps the window open.
export async function prompt(title, label, value, check = null) {
  const inp = el("input", { type: "text", value: value || "" });
  const body = el("div", {}, el("div", { class: "hint" }, label), inp);
  const ok = await modal(title, body, [["Cancel", null], ["OK", "ok", true]], check ? { input: inp, check: () => check(inp.value) } : {});
  return ok ? inp.value.trim() : null;
}
