// SPDX-License-Identifier: GPL-3.0-or-later
// Pairing in the site window: the code to enter on the site, the time left, the outcome, and Unpair. The editor's
// server talks to the site and polls it; this page only asks the editor's server (GET /api/site/pair) once a second
// while a code is shown. It never sees the device code or the token. Site text is always set as text, never as HTML.
// While a code is shown its part of the window is made once; each second only the time left changes (and the lines of
// news, when their words change), so a selection of the code is kept, and so is what Copy said.
import { api } from "./api.js";
import { el } from "./ui.js";

const left = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
// An address on the configured site only (the same origin, then a path); anything else is not offered as a link.
const onSite = (url, site) => typeof url === "string" && !!site && url.startsWith(site + "/");

// Put text on the clipboard: the browser's clipboard where the page may use it, else the older copy command on a
// selection of node (which is left selected, so Ctrl+C works when this fails too). Resolves true when it was copied.
export async function copyText(text, node) {
  try { if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return true; } }
  catch (_) { /* refused: try the older way */ }
  try {
    const sel = window.getSelection(), r = document.createRange();
    r.selectNodeContents(node); sel.removeAllRanges(); sel.addRange(r);
    return document.execCommand("copy");
  } catch (_) { return false; }
}

// refresh(): the site window reloads its status and draws again (after pairing or unpairing).
export function pairing(refresh) {
  const box = el("div", { class: "site-pair" });
  let st = null, view = { state: "idle" }, timer = null, busy = false, said = null;
  let shown = null;                                     // the code's part of the window while a code shows: { key, left, news, newsKey }

  const say = (text, cls = "hint") => { said = text ? { text, cls } : null; };
  const stopTimer = () => { if (timer) { clearInterval(timer); timer = null; } };

  function draw() {
    if (!st) return box;
    const line = said ? el("p", { class: said.cls, role: said.cls === "err" ? "alert" : null }, said.text) : null;
    const notice = view.notice ? el("p", { class: "warn" }, view.notice) : null;   // the editor's server has news for the window
    if (view.state !== "waiting" || st.paired) shown = null;
    if (st.paired) {
      const unpair = el("button", { class: "btn", disabled: busy, onclick: () => runUnpair() }, busy ? "Unpairing..." : "Unpair");
      box.replaceChildren(...[notice, line, el("div", { class: "site-actions" }, unpair)].filter(Boolean));
      return box;
    }
    if (view.state === "waiting") {
      const key = JSON.stringify([view.user_code, view.address, view.open_url, st.site_url]);
      if (!shown || shown.key !== key) shown = codePart(key);
      shown.left.textContent = left(view.seconds_left || 0);
      const news = [view.note ? ["warn", view.note] : null, view.notice ? ["warn", view.notice] : null, said ? [said.cls, said.text] : null].filter(Boolean);
      const newsKey = JSON.stringify(news);
      if (shown.newsKey !== newsKey) {
        shown.newsKey = newsKey;
        shown.news.replaceChildren(...news.map(([cls, text]) => el("p", { class: cls, role: cls === "err" ? "alert" : null }, text)));
      }
      if (shown.nodes.some((n) => n.parentNode !== box)) box.replaceChildren(...shown.nodes);
      return box;
    }
    const again = view.state === "expired" ? "Get a new code" : "Pair with the site";
    const pair = el("button", { class: "btn", disabled: busy || !st.site_actions, onclick: () => runStart() }, busy ? "Asking the site..." : again);
    box.replaceChildren(...[notice, line, el("div", { class: "site-actions" }, pair),
      line || notice ? null : el("p", { class: "hint" }, "Pairing lets this editor share levels as you. You allow it on the site, signed in with your account.")].filter(Boolean));
    return box;
  }

  // The code's part of the window, made once for a code: the code, Copy, the time left, the lines of news, the buttons.
  function codePart(key) {
    const open = onSite(view.open_url, st.site_url) ? el("a", { href: view.open_url, target: "_blank", rel: "noopener noreferrer", class: "btn" }, "Open the site to allow it") : null;
    const where = onSite(view.address, st.site_url) ? el("a", { href: view.address, target: "_blank", rel: "noopener noreferrer" }, view.address) : st.site_url;
    const code = el("span", { class: "site-code" }, view.user_code);
    const copied = el("span", { class: "site-copied ok", role: "status" });
    let clear = null;
    const copy = el("button", { class: "btn", type: "button", title: "Copy the code to the clipboard", "aria-label": "Copy the pairing code", onclick: async () => {
      const ok = await copyText(code.textContent, code);
      clearTimeout(clear);
      copied.textContent = ok ? "Copied" : "";
      if (ok) clear = setTimeout(() => { copied.textContent = ""; }, 4000);
      if (ok) { if (said && said.copy) say(""); }
      else { say("The code was not copied. It is selected: press Ctrl+C to copy it.", "err"); said.copy = true; }
      draw();
    } }, "Copy");
    const leftEl = el("span", { class: "site-left" });
    const nodes = [
      el("p", {}, "Enter this code on the site, at ", where, ":"),
      el("div", { class: "site-code-row" }, code, copy, copied),
      el("p", { class: "hint" }, leftEl, " left. This window shows the outcome when you have allowed the editor on the site."),
      el("div", { class: "site-news" }),
      el("div", { class: "site-actions" }, open, el("button", { class: "btn", onclick: () => runCancel() }, "Stop pairing")),
    ];
    return { key, left: leftEl, news: nodes[3], newsKey: "[]", nodes };
  }

  // A new answer of GET or POST /api/site/pair.
  async function take(v) {
    const was = view.state;
    view = v || { state: "idle" };
    if (view.state === "waiting") { if (!timer) timer = setInterval(tick, 1000); }
    else stopTimer();
    if (view.state === "paired") { say(`Paired as ${view.display_name}.`, "ok"); await refresh(); return; }
    if (["refused", "error"].includes(view.state)) say(view.message, "err");
    else if (view.state === "expired") say(view.message, "warn");
    else if (view.state === "cancelled" && was === "waiting") say("Pairing stopped.");
    draw();
  }

  async function tick() {
    try { await take(await api.sitePair()); }
    catch (e) { say(`The editor server does not answer (${e.message}). Check that it still runs in its terminal.`, "err"); draw(); }
  }

  async function runStart() {
    if (busy) return;
    busy = true; say(""); draw();
    try { const v = await api.sitePairStart(); busy = false; await take(v); }
    catch (e) { busy = false; say(`Pairing did not start: ${e.message}`, "err"); draw(); }
  }

  async function runCancel() {
    stopTimer();
    try { await take(await api.sitePairCancel()); }
    catch (e) { say(`Pairing was not stopped: ${e.message}`, "err"); draw(); }
  }

  async function runUnpair() {
    if (busy) return;
    busy = true; say(""); draw();
    try {
      const r = await api.siteUnpair();
      say(r.message, !r.ok ? "err" : r.revoked_on_site || !r.was_paired ? "ok" : "warn");
    } catch (e) { say(`Not unpaired: ${e.message}`, "err"); }
    busy = false;
    view = { state: "idle" };
    await refresh();
  }

  return {
    // The part of the window for this status (the window calls it each time it draws).
    node(status) { st = status; return draw(); },
    // At open: a pairing that is still waiting (started before) is shown again.
    async load() { try { view = await api.sitePair(); if (view.state === "waiting") timer = setInterval(tick, 1000); else view = { state: "idle", notice: view.notice }; } catch (_) { view = { state: "idle" }; } },
    // The window is closing: stop asking, and always cancel, so a pairing that is waiting for the site, or a start
    // still asking it for a code, does not go on after the window has gone.
    close() { stopTimer(); api.sitePairCancel().catch(() => {}); },
  };
}
