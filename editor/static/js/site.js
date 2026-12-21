// SPDX-License-Identifier: GPL-3.0-or-later
// The site window: the level site's address, the pairing, the version check and its setting, and a link to the site.
// Site text (messages, versions) is always set as text, never as HTML. Opening the window makes no site call; in this
// window Check now and the pairing buttons do. The check at start (sitelink.at_start) is on until the player
// unticks it here.
import { api } from "./api.js";
import { el, modal } from "./ui.js";
import { pairing } from "./sitepair.js";
import { versionLine, paint, lineOf, follow } from "./versionline.js";

const when = (iso) => { const d = new Date(iso); return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(); };
const RESULT = { not_answering: "no answer", site_error: "refused by the site", refused: "not sent", too_old: "this editor is too old", ok: "answered" };

function siteLink(href, text) {
  return el("a", { href, target: "_blank", rel: "noopener noreferrer" }, text);
}

// Under the version line (./versionline.js, the same line as on the player page) when the site said this editor is
// too old for it.
function tooOldNote(st) {
  return st.version_line && st.version_line.state === "too_old"
    ? el("p", { class: "hint" }, "The site's features are off in this editor until you update it." + (st.paired ? " The pairing is kept." : "")) : null;
}

function lastLine(st) {
  const lc = st.last_check, v = st.version;
  const parts = [];
  if (v) parts.push(`Checked ${when(v.at)}.`);
  if (lc && lc.result !== "ok" && (!v || lc.at !== v.at)) {
    const failed = el("p", { class: "warn" }, `Last check ${when(lc.at)}${lc.auto ? " (at start)" : ""}: ${RESULT[lc.result] || lc.result}.`, lc.message ? ` ${lc.message}` : "");
    return parts.length ? [el("p", { class: "hint" }, parts.join(" ")), failed] : [failed];
  }
  return parts.length ? [el("p", { class: "hint" }, parts.join(" "))] : [];
}

// The SITE menu as the editor's server's status has it (no site call). Its item for the site window reads "Pair to
// the level site" until this editor is paired, then "The level site" (the same window either way). Only when a newer
// editor exists (the version line's states "update" and "too_old"): a dot on the SITE button, drawn over its corner
// so the button keeps its size, and the version line as the menu's first item, a link to the site's download page.
function paintSiteMenu(st) {
  const x = document.querySelector('#m-site [data-cmd="site"]');
  const text = st.paired ? "The level site" : "Pair to the level site";
  if (x.textContent !== text) x.textContent = text;
  x.title = st.paired ? "The level site: the pairing, its address, the version check and a link to the site"
    : "Pair this editor to the level site; also its address, the version check and a link to the site";
  const l = lineOf(st), newer = (l.state === "update" || l.state === "too_old") && !!l.link;
  const item = document.getElementById("site-update"), btn = document.getElementById("mb-site");
  if (newer) { item.href = l.link.href; item.textContent = `${l.text} ${l.link.text}`; } else { item.removeAttribute("href"); item.textContent = ""; }
  item.hidden = document.getElementById("site-update-sep").hidden = !newer;
  btn.classList.toggle("newer", newer);
  btn.querySelector(".upd-say").textContent = newer ? " (a newer editor is available)" : "";
}

// Asked of the editor's server at the start and when the site window closes. At the start the check at start may
// still be asking the site: then the status is asked again a few times (versionline.js follow), not for the session.
export async function siteMenuItem() {
  let st;
  try { st = await api.siteStatus(); } catch (_) { return; }
  paintSiteMenu(st);
  follow(st, () => api.siteStatus(), paintSiteMenu);
}

export async function siteWindow() {
  const body = el("div", { class: "install-box site-box" });
  const err = el("p", { class: "err", role: "alert", hidden: true });
  const showErr = (msg) => { err.textContent = msg; err.hidden = !msg; };
  let st = null, busy = false;
  const vline = versionLine();                           // one element for the window's life: its words change in place
  const pair = pairing(async () => {
    try { st = await api.siteStatus(); render(); }
    catch (e) { showErr(`The editor server does not answer (${e.message}). Check that it still runs in its terminal.`); }
  });

  const render = () => {
    paint(vline, st);
    const rows = [["Site", st.site_url || "not set", st.site_url ? "" : "err"],
      ["Paired", st.paired ? `as ${st.display_name}` : "not paired", st.paired ? "ok" : ""],
      ["This editor", st.editor_version, ""]];
    const kv = el("div", { class: "kv" }, ...rows.flatMap(([k, v, c]) => [el("span", {}, k), el("span", c ? { class: c } : {}, v)]));
    const check = el("button", { class: "btn", disabled: busy || !st.site_url, onclick: () => runCheck() }, busy ? "Checking..." : "Check now");
    const visit = st.visit_url ? siteLink(st.visit_url, "Visit the site") : null;
    const box = el("input", { type: "checkbox", checked: st.check_for_updates, disabled: busy, onchange: () => setAuto(box) });
    body.replaceChildren(...[kv,
      st.site_url_problem ? el("p", { class: "err" }, st.site_url_problem) : null,
      vline, tooOldNote(st), ...lastLine(st),
      pair.node(st),
      el("div", { class: "site-actions" }, check, visit),
      el("label", { class: "site-auto" }, box, " Check for a new editor version each time the editor starts"),
      el("p", { class: "hint" }, "The editor also contacts the site when the player page lists the site's levels and when you use a site feature (Check now, pairing, Open from link, Share). The version check sends this editor's version and system, whether it is the packaged app, and whether this is its first check of the day, the week and the month, so the site knows which editor versions are still in use and can keep working with them. It sends nothing that identifies your computer or you. The manual says exactly what is sent, under The site window."),
      err].filter(Boolean));
  };

  async function runCheck() {
    if (busy) return;
    busy = true; showErr(""); render();
    try { st = await api.siteCheck(true); if (st.check && st.check.result === "busy") showErr(st.check.message); }
    catch (e) { showErr(`The check did not run: ${e.message}`); }
    busy = false; render();
  }

  async function setAuto(box) {
    const want = box.checked;
    showErr("");
    try { st = await api.siteSettings({ check_for_updates: want }); render(); }
    catch (e) { box.checked = !want; showErr(`The setting was not changed: ${e.message}`); }
  }

  try { st = await api.siteStatus(); }
  catch (e) {
    body.replaceChildren(el("p", { class: "err" }, `The editor server does not answer (${e.message}). Check that it still runs in its terminal.`));
    return modal("The level site", body, [["Close", null, true]]);
  }
  await pair.load();
  render();
  follow(st, () => api.siteStatus(), (now) => { if (!busy) { st = now; render(); } }, () => body.isConnected);
  try { return await modal("The level site", body, [["Close", null, true]]); }
  finally { pair.close(); siteMenuItem(); }
}
