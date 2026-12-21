// SPDX-License-Identifier: GPL-3.0-or-later
// The player page (play.html): pick a level that is on this PC or on the level site and put it in the game with one
// button. Its own
// screens, addressed by the part after # so a reload comes back to the same place:
//   #/              home: the menu, and which level is in the game now
//   #/levels        the list: "ON THIS PC" (GET /api/play/levels) and "FROM THE SITE" (GET /api/play/site/levels)
//   #/level/<id>    one level (id "level:<name>", "example:<file>" or "site:<slug>@<number>"): picture, details, PLAY
//   #/ready/<id>    getting it ready: the build and the install with real progress, then the done screen
//   #/options       where the game is, put the original game back, the editor's version
// The menu and the options show the version line (../versionline.js): which editor this is and what the check for a
// new version found, the same words as the editor's site window.
// Building and installing are the shared steps of ../playflow.js (also used by the first-start page); the API helper
// is ../api.js. Nothing here is shared with the editor's own page code.
import { api } from "../api.js";
import { playFlow } from "../playflow.js";
import { nextSteps } from "../startgame.js";
import { modeSwitch, hold, release, onBusy, remember } from "../modeswitch.js";
import { countdown } from "../countdown.js";
import { versionLine, paint, follow } from "../versionline.js";
import { watchListTitles } from "../listtitle.js";

const STEAM = "https://store.steampowered.com/app/5279840/SCRAPSCRAP/";
const main = document.getElementById("screen");
const state = { flow: null, selected: null, filter: "all", lastLevels: null, site: null };

// ---------------------------------------------------------------- small helpers
function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "text") n.textContent = v;
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c !== null && c !== undefined && c !== false) n.append(c.nodeType ? c : document.createTextNode(String(c)));
  return n;
}
const tag = (t) => el("div", { class: "tag" }, t);
const big = (text, onclick, cls = "") => el("button", { type: "button", class: `big ${cls}`.trim(), onclick }, text);
const startButton = (text, onclick) => big(upper(text), onclick, "primary");   // the next steps' button (../startgame.js)
const link = (text, href, cls = "") => el("a", { class: `big ${cls}`.trim(), href }, text);
const upper = (s) => String(s || "").toUpperCase();
const go = (hash) => { if (location.hash === hash) render(); else location.hash = hash; };
function dust(f) { document.documentElement.style.setProperty("--dust", String(Math.max(0, Math.min(1, f)))); }

// ---------------------------------------------------------------- the top bar: BACK and the PLAY | EDIT switch
// Navigation is pinned in the bar, the same place on every screen; the buttons in a screen's own rows only do things.
// BACK goes one screen up (setBack says where; none on the menu, where its place stays empty). While a level is made
// ready, or a build, install or restore runs, BACK and the switch are greyed and do nothing, with the reason as
// their tooltip. Escape does what BACK does.
const backBtn = document.getElementById("back");
const WAITING = "A level is being made ready. This works again when it has finished.";
const nav = { to: null, busy: "", waiting: false };
function paintBack() {
  backBtn.classList.toggle("none", !nav.to);
  backBtn.href = nav.to || "#/";
  if (nav.to) backBtn.removeAttribute("tabindex"); else backBtn.tabIndex = -1;
  if (nav.to && nav.busy) { backBtn.setAttribute("aria-disabled", "true"); backBtn.title = nav.busy; }
  else { backBtn.removeAttribute("aria-disabled"); backBtn.title = "Back (Esc)"; }
}
function setBack(to, waiting = false) {
  nav.to = to;
  if (waiting && !nav.waiting) hold(WAITING); else if (!waiting && nav.waiting) release();
  nav.waiting = waiting;
  paintBack();
}
function goBack() { if (nav.to && !nav.busy) go(nav.to); }
backBtn.addEventListener("click", (e) => { e.preventDefault(); goBack(); });
document.getElementById("mode-slot").append(modeSwitch("play"));
onBusy((w) => { nav.busy = w; paintBack(); });

function show(...kids) {
  main.replaceChildren(...kids);
  const h = main.querySelector("h1");
  if (h) { h.tabIndex = -1; h.focus({ preventScroll: true }); }
}

function when(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const mon = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"][d.getMonth()];
  return `${d.getDate()} ${mon} ${d.getFullYear()}, ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}
const gb = (n) => (n >= 1e9 ? `${(n / 1073741824).toFixed(1)} GB` : `${Math.max(1, Math.round(n / 1048576))} MB`);
const minutes = (s) => { const m = Math.max(1, Math.round(s / 60)); return `about ${m} minute${m === 1 ? "" : "s"}`; };
const STATUS = { in_game: "IN THE GAME NOW", ready: "READY TO PLAY", not_built: "NOT BUILT YET", site: "ON THE SITE", newer: "NEWER ON THE SITE" };

function picture(src, alt, cls = "thumb") {
  if (!src) return el("div", { class: cls, role: "img", "aria-label": "No picture yet" });
  const img = el("img", { class: cls, src, alt });
  img.onerror = () => img.replaceWith(el("div", { class: cls, role: "img", "aria-label": "No picture yet" }));
  return img;
}

function failed(where, e) {
  show(el("div", { class: "head narrow" }, tag("/ STOPPED:"), el("h1", {}, "THE EDITOR DOES NOT ANSWER")),
    el("div", { class: "opts" }, el("p", {}, `${where} could not be loaded. Is the editor still running? Press TRY AGAIN.`),
      el("details", { class: "more" }, el("summary", {}, "More detail"), el("pre", {}, e.message || String(e)))),
    el("div", { class: "actions" }, big("TRY AGAIN", () => render(), "primary")));
  setBack("#/");
}

// ---------------------------------------------------------------- the version line
// One line in a place of its own that is kept from the first paint (css .verline), on the menu and in the options.
// It shows the last status this page had at once, then the editor's server's answer (GET /api/site/status: no site
// call), and follows a check at start that is still asking (versionline.js follow: a few tries, then no more).
let lastSite = null;
function showVersion(screen, cls = "") {
  const line = versionLine(cls);
  const here = () => route().name === screen && main.contains(line);
  const show = (s) => { lastSite = s; paint(line, s); };
  if (lastSite) paint(line, lastSite);
  api.siteStatus().then((s) => { if (!here()) { lastSite = s; return; } show(s); follow(s, () => api.siteStatus(), show, here); },
    () => { /* the editor's server did not answer: the line keeps what it had */ });
  return line;
}

// ---------------------------------------------------------------- home
// QUIT only inside the app's own window, Windows or Mac (packaging/windows/app.py gives the page
// window.pywebview.api.quit; the Mac app runs the same code).
const canQuit = () => !!(window.pywebview && window.pywebview.api && typeof window.pywebview.api.quit === "function");
window.addEventListener("pywebviewready", () => { if (route().name === "home") render(); });

// No question while a level is being built: the app cancels the build as CANCEL does (building it again brings back
// all it had done) and closes once it has stopped.
async function quit() {
  await window.pywebview.api.quit();
}

// The line under the menu says what the game holds. Asking can take a few seconds the first time (the editor checks
// the game's files), so the page shows at once with a plain line in its place, filled in when the answer comes.
const CHECKING = "Checking what is in the game...";

async function home() {
  dust(1);
  setBack(null);
  const nav = el("nav", { class: "menu", "aria-label": "Main menu" },
    link("PLAY A LEVEL", "#/levels"), link("MAKE A LEVEL", "/editor"), link("OPTIONS", "#/options"),
    canQuit() ? big("QUIT", quit, "quit") : null);
  const now = el("p", { class: "nowline loading", "aria-live": "polite" }, CHECKING);
  show(el("div", { class: "home", style: "display:flex;flex-direction:column;align-items:center" },
    tag("/ UNOFFICIAL LEVEL BROWSER:"), el("h1", { class: "title" }, "SCRAPSCRAP", el("br"), "LEVELS")),
  nav, now,
  el("div", { class: "foot" }, el("span", {}, "Unofficial. Not made by the game's developers."),
    el("a", { href: STEAM, target: "_blank", rel: "noopener noreferrer" }, "Get SCRAPSCRAP on Steam",
      el("span", { "aria-hidden": "true" }, " ↗"))),
  showVersion("home", "home-ver"));
  main.querySelector("nav a").focus({ preventScroll: true });
  let st = null;
  try { st = await api.installStatus(); } catch (_) { /* said in the line's place below */ }
  if (!main.contains(now)) return;                      // the page moved on meanwhile
  now.classList.remove("loading");
  if (!st) { now.textContent = "Could not check what is in the game. Everything else here still works."; now.classList.add("err"); return; }
  const i = st.installed || {};
  if (i.kind === "build" && i.level && !i.stale) now.replaceChildren("In the game now: ", el("b", {}, upper(i.level)));
  else if (i.kind === "original") now.textContent = "The game has its own map now.";
  else now.classList.add("hidden");
}

// ---------------------------------------------------------------- the list
// Two parts in one scrolling list: "ON THIS PC" (GET /api/play/levels) and "FROM THE SITE" (GET /api/play/site/levels,
// the site's list through the editor: the page never asks the site itself). The page shows at once (the first answer
// can take a few seconds, see CHECKING); each part follows on its own, from the last answer straight away when there is
// one, then from the new one. A part that cannot be loaded is said in its place; the other one still works.
const SITE_KEEP_MS = 30000;                              // the site part is asked again after this (the editor caches 30 s)
const FILTERS = [["all", "ALL"], ["site", "FROM THE SITE"], ["pc", "ON THIS PC"], ["ready", "READY TO PLAY"]];
const playable = (l) => l.status === "ready" || l.status === "in_game";

async function levels() {
  dust(1);
  setBack("#/");
  if (!FILTERS.some(([k]) => k === state.filter)) state.filter = "all";
  const list = el("div", { class: "list", role: "group", "aria-label": "Levels" });
  const pcHead = el("h2", { class: "part" }, "ON THIS PC"), pcBox = el("div", { class: "part-rows", "aria-busy": "true" },
    el("p", { class: "empty loading" }, CHECKING));
  const siteHead = el("h2", { class: "part" }, "FROM THE SITE"), siteBox = el("div", { class: "part-rows", "aria-busy": "true" },
    el("p", { class: "empty loading" }, "Asking the site for its levels..."));
  const showPc = state.filter !== "site", showSite = state.filter !== "pc";
  if (showPc) list.append(pcHead, pcBox);
  if (showSite) list.append(siteHead, siteBox);
  const filt = (key, label) => el("button", { type: "button", "aria-pressed": String(state.filter === key),
    onclick: () => { state.filter = key; render(); } }, `${state.filter === key ? "[X]" : "[ ]"} ${label}`);
  const siteLink = el("a", { class: "sitelink hidden", target: "_blank", rel: "noopener noreferrer" }, "See the site in your browser",
    el("span", { "aria-hidden": "true" }, " ↗"));
  show(el("div", { class: "head narrow" }, tag("/ LEVELS:"), el("h1", {}, "PLAY A LEVEL")),
    list, el("div", { class: "filters", role: "group", "aria-label": "Show" }, ...FILTERS.map(([k, t]) => filt(k, t))),
    el("div", { class: "actions" }, big("OPEN", () => state.selected && go(`#/level/${encodeURIComponent(state.selected)}`), "primary")),
    siteLink);

  const visible = () => [...list.querySelectorAll(".row")];
  function pick(id) {
    state.selected = id;
    for (const b of visible()) b.setAttribute("aria-pressed", String(b.dataset.id === id));
  }
  // After either part changed: keep the choice if it is still shown, else the first row shown; focus it when asked.
  function settle(focus) {
    const rows = visible();
    if (!rows.some((b) => b.dataset.id === state.selected)) state.selected = rows[0] ? rows[0].dataset.id : null;
    for (const b of rows) b.setAttribute("aria-pressed", String(b.dataset.id === state.selected));
    const sel = list.querySelector('.row[aria-pressed="true"]');
    if (sel && focus) { sel.focus({ preventScroll: true }); sel.scrollIntoView({ block: "nearest" }); }
  }
  function row(l) {
    const st = STATUS[l.status] || "";
    const thumb = l.kind === "site" ? siteThumb(l) : picture(l.picture, "");
    const b = el("button", { type: "button", class: "row", "aria-pressed": String(l.id === state.selected),
      "aria-label": `${l.name}${l.maker ? `, by ${l.maker}` : ""}: ${st}`,
      onclick: () => { if (state.selected === l.id) return go(`#/level/${encodeURIComponent(l.id)}`); pick(l.id); },
      ondblclick: () => go(`#/level/${encodeURIComponent(l.id)}`) },
    thumb, el("span", { class: "name" }, upper(l.name)), el("span", { class: "maker" }, l.maker ? `BY ${upper(l.maker)}` : ""),
    el("span", { class: `status st-${l.status}` }, st));
    b.dataset.id = l.id;
    return b;
  }

  // ON THIS PC
  function fillPc(j, focus) {
    if (!showPc) return;
    const had = list.contains(document.activeElement);
    const shown = state.filter === "ready" ? j.levels.filter(playable) : j.levels;
    pcBox.replaceChildren(...shown.map(row));
    pcBox.removeAttribute("aria-busy");
    if (!shown.length) pcBox.append(el("p", { class: "empty" }, state.filter === "ready" ? "No level on this PC is built yet." : "There are no levels on this PC yet."));
    settle(focus || had);
  }

  // FROM THE SITE: the pages kept in state.site ({at, pages: [{cursor, levels, next}], ...}); MORE adds the next one.
  function fillSite(focus) {
    if (!showSite) return;
    const s = state.site;
    const had = list.contains(document.activeElement);
    siteBox.removeAttribute("aria-busy");
    if (s.visit_url) { siteLink.href = s.visit_url; siteLink.classList.remove("hidden"); }
    if (s.state !== "ok" && !s.pages.length) { siteBox.replaceChildren(siteSays(s, () => loadSite(null, true))); settle(focus || had); return; }
    const all = s.pages.flatMap((p) => p.levels);
    const shown = state.filter === "ready" ? all.filter(playable) : all;
    siteBox.replaceChildren(...shown.map(row));
    if (!all.length) siteBox.append(el("p", { class: "empty" }, "There are no levels on the site yet. Levels that makers share there show up here."));
    else if (!shown.length) siteBox.append(el("p", { class: "empty" }, "None of the site's levels is built on this PC yet. Choose ALL to see them."));
    if (s.state !== "ok") siteBox.append(siteSays(s, () => loadSite(s.more, false)));
    else if (s.more) siteBox.append(big(s.loadingMore ? "GETTING MORE..." : "MORE", () => loadSite(s.more, false), "small more"));
    settle(focus || had);
    watchThumbs(list);
  }

  // Ask for a page: cursor null for the first one (again: TRY AGAIN, past the editor's 30 s cache).
  async function loadSite(cursor, again) {
    const s = state.site;
    if (cursor) { s.loadingMore = true; fillSite(false); }
    else if (again) { siteBox.setAttribute("aria-busy", "true"); siteBox.replaceChildren(el("p", { class: "empty loading" }, "Asking the site for its levels...")); }
    let j;
    try { j = await api.playSiteLevels(cursor, again); } catch (e) { j = { state: "editor", message: e.message, levels: [] }; }
    s.loadingMore = false;
    if (!main.contains(siteBox)) return;                 // the page moved on meanwhile
    if (j.state === "bad_cursor") return loadSite(null, false);
    Object.assign(s, { state: j.state, message: j.message, download_page_url: j.download_page_url, retry_after: j.retry_after,
      visit_url: j.visit_url || s.visit_url });
    if (j.state === "ok") {
      const page = { cursor, levels: j.levels, next: j.next_cursor };
      if (!cursor) {
        s.at = Date.now();
        const keep = s.pages.length > 1 && s.pages[1].cursor === j.next_cursor ? s.pages.slice(1) : [];
        s.pages = [page, ...keep];
      } else s.pages.push(page);
      s.more = s.pages[s.pages.length - 1].next;
    }
    fillSite(false);
  }

  if (state.lastLevels) fillPc(state.lastLevels, true);
  if (state.site && showSite) fillSite(!state.lastLevels);
  if (!state.lastLevels) main.querySelector(".actions .primary").focus({ preventScroll: true });
  if (showSite) {
    if (!state.site) state.site = { at: 0, pages: [], more: null, state: "loading" };
    loadSite(null, false);
  } else {
    api.siteStatus().then((s) => { if (s.visit_url && main.contains(siteLink)) { siteLink.href = s.visit_url; siteLink.classList.remove("hidden"); } }, () => {});
  }
  let j;
  try { j = await api.playLevels(); } catch (e) { j = { error: e }; }
  if (!main.contains(list)) return;                      // the page moved on meanwhile
  if (j.error) {
    if (state.lastLevels) return;                        // the last list stays
    pcBox.removeAttribute("aria-busy");
    pcBox.replaceChildren(el("div", { class: "empty err" },
      el("p", {}, "The levels on this PC could not be loaded. Is the editor still running? Press TRY AGAIN, or BACK for the menu."),
      el("details", { class: "more" }, el("summary", {}, "More detail"), el("pre", {}, j.error.message || String(j.error))),
      big("TRY AGAIN", () => render(), "small primary")));
    return;
  }
  const first = !state.lastLevels;
  state.lastLevels = j;
  fillPc(j, first && !list.contains(document.activeElement));
}

// What the site part says when it has no rows to show, in plain words, with what can be done. Never blocks ON THIS PC.
function siteSays(s, again) {
  const tryAgain = big("TRY AGAIN", again, "small primary");
  const box = (cls, ...kids) => el("div", { class: `empty ${cls}`.trim(), role: "status" }, ...kids.filter(Boolean));
  const detail = (t) => (t ? el("details", { class: "more" }, el("summary", {}, "More detail"), el("pre", {}, t)) : null);
  switch (s.state) {
    case "no_site":
      return box("", el("p", {}, "No level site is set for this editor, so only the levels on this PC are shown."), detail(s.message));
    case "offline":
      return box("err", el("p", {}, "The site could not be reached. Is this PC online? The levels on this PC still work."), tryAgain, detail(s.message));
    case "rate_limited": {
      const secs = s.retry_after ? Math.max(5, Math.min(600, s.retry_after)) : 60;
      return box("err", el("p", {}, `The site asked the editor to slow down. Wait ${secs < 90 ? `about ${secs} seconds` : minutes(secs)}, then press TRY AGAIN.`), tryAgain);
    }
    case "old_site":
      return box("", el("p", {}, "The site does not offer its list of levels to this editor yet. You can still see its levels in your browser."));
    case "too_old":
      return box("err", el("p", {}, s.message || "This editor is too old for the site."),
        s.download_page_url ? el("p", {}, el("a", { href: s.download_page_url, target: "_blank", rel: "noopener noreferrer" }, "Get the newer editor from the site",
          el("span", { "aria-hidden": "true" }, " ↗"))) : null,
        el("p", {}, "The levels on this PC still work."));
    case "editor":
      return box("err", el("p", {}, "The editor did not answer about the site's levels. Is it still running?"), tryAgain, detail(s.message));
    default:                                             // the site answered with an error of its own
      return box("err", el("p", {}, "The site did not give its list of levels just now."), tryAgain, detail(s.message));
  }
}

// Site thumbnails: fetched through the editor one at a time, as their rows come into view (the site asks for no bursts).
const thumbs = { queue: [], busy: false, seen: new WeakSet(), observer: null };

function siteThumb(l) {
  const box = el("div", { class: "thumb", role: "img", "aria-label": l.picture ? "Picture loading" : "No picture" });
  if (l.picture) box.dataset.src = l.picture;
  return box;
}

function watchThumbs(root) {
  if (thumbs.observer) thumbs.observer.disconnect();
  thumbs.queue = [];
  thumbs.observer = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (!e.isIntersecting || thumbs.seen.has(e.target)) continue;
      thumbs.seen.add(e.target);
      thumbs.observer.unobserve(e.target);
      thumbs.queue.push(e.target);
    }
    nextThumb();
  }, { root, rootMargin: "60px" });
  for (const t of root.querySelectorAll(".thumb[data-src]")) thumbs.observer.observe(t);
}

function nextThumb() {
  if (thumbs.busy) return;
  const box = thumbs.queue.shift();
  if (!box) return;
  if (!box.isConnected) return nextThumb();
  thumbs.busy = true;
  const img = el("img", { class: "thumb", alt: "" });
  const done = (ok) => {
    thumbs.busy = false;
    if (ok && box.isConnected) box.replaceWith(img);
    else if (box.isConnected) box.setAttribute("aria-label", "No picture");
    nextThumb();
  };
  img.onload = () => done(true);
  img.onerror = () => done(false);
  img.src = box.dataset.src;
}

// ---------------------------------------------------------------- one level
// ids: "level:<name>", "example:<file>", "site:<slug>@<number>"
function parseId(id) {
  const m = /^(level|example):(.+)$/.exec(id || "");
  if (m) return { kind: m[1], key: m[2] };
  const s = /^site:([a-z0-9-]{1,64})@([1-9][0-9]{0,8})$/.exec(id || "");
  return s ? { kind: "site", key: s[1], slug: s[1], number: Number(s[2]) } : null;
}
const getLevel = (id) => {
  const p = parseId(id);
  if (p.kind === "site") return api.playSiteLevel(p.slug, p.number);
  return p.kind === "level" ? api.playLevel(p.key) : api.playExample(p.key);
};
const kb = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
function day(iso) {
  const d = new Date(iso || "");
  if (Number.isNaN(d.getTime())) return "";
  return `${d.getDate()} ${["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"][d.getMonth()]} ${d.getFullYear()}`;
}

async function level(id) {
  dust(1);
  setBack("#/levels");
  const p = parseId(id);
  if (!p) return go("#/levels");
  let l;
  const here = () => route().name === "level" && route().arg === id;     // the page moved on while the editor was asked
  try { l = await getLevel(id); } catch (e) { if (!here()) return; if (e.status === 404) return gone(id, e); return failed("This level", e); }
  if (!here()) return;
  if (p.kind === "site" && l.ok === false) return siteLevelSays(id, l);
  if (l.kind === "example" && l.level) return go(`#/level/${encodeURIComponent(`level:${l.level}`)}`);   // imported meanwhile
  const site = l.kind === "site";
  const built = l.build && l.build.exists;
  const facts = el("div", { class: "facts" },
    l.maker ? el("div", { class: "fact" }, el("span", {}, "MAKER"), el("b", {}, upper(l.maker))) : null,
    site && l.created_at ? el("div", { class: "fact" }, el("span", {}, "SHARED"), el("b", {}, day(l.created_at))) : null,
    site ? el("div", { class: "fact" }, el("span", {}, "FILE SIZE"), el("b", {}, kb(l.size_bytes))) : null,
    l.pieces != null ? el("div", { class: "fact" }, el("span", {}, "SCRAP PIECES"), el("b", {}, l.pieces.toLocaleString("en"))) : null,
    built ? el("div", { class: "fact" }, el("span", {}, "BUILT"), el("b", {}, when(l.build.built_at))) : null,
    built && l.build.bytes ? el("div", { class: "fact" }, el("span", {}, "BUILD ON DISK"), el("b", {}, gb(l.build.bytes))) : null,
    el("div", { class: "fact" }, el("span", {}, "STATUS"), el("b", { class: `st-${l.status}` }, STATUS[l.status])),
    l.notes ? el("p", { class: "notes" }, l.notes) : null);
  const say = el("div", { class: "say" }), small = el("div", { class: "small-print" });   // what PLAY does, then the rest
  const kept = `To save disk space, the editor keeps the builds of only the ${l.keep} levels you played last of those that came with it or from the site.`;
  const canPlay = !site || l.readable;
  if (site && !l.readable) {
    say.append(el("p", { class: "warn" }, `This level is in a level format this editor does not read (format ${l.world_format}), or it is larger than this editor takes. A newer editor may read it.`));
  } else if (l.status === "in_game") {
    say.append(nextSteps({ what: "This level", button: startButton }));
  } else if (l.status === "ready") {
    say.append(el("p", {}, "PLAY puts this level in the game, in place of the game's own map. Please close the game first."));
  } else if (site && !l.level) {
    say.append(el("p", {}, `PLAY gets this level from the site (${kb(l.size_bytes)}), builds it on this PC from your own copy of the game's files, then puts it in the game, in place of the game's own map. Please close the game first.`));
  } else {
    say.append(el("p", {}, "PLAY first builds the level on this PC from your own copy of the game's files, then puts it in the game, in place of the game's own map. Please close the game first."
      + (l.build_seconds ? ` Last time, building it took ${minutes(l.build_seconds)} on this PC.` : "")));
  }
  if (site && l.readable && l.other_build) {
    say.append(el("p", {}, "This level was made for a different build of the game than the one on this PC. It can still be played and edited, but some objects, scrap or ground may not come out as the maker made them."));
  }
  if (site && l.status === "newer") {
    say.append(el("p", {}, `A newer version is on the site. You have an earlier one on this PC${l.older_level ? ` (${upper(l.older_level)})` : ""}; PLAY gets the newer one.`));
  } else if (site && l.newer_on_site) {
    say.append(el("p", {}, "A newer version of this level is on the site. Open it from the list to get it."));
  }
  if (l.kind === "example" || l.fetched || (site && !l.level)) {
    small.append(el("p", {}, l.fetched && !built && l.build_seconds
      ? `${kept} This level's build was removed to save space; it will be built again when you play it.`
      : `${kept} If this level's build is removed, it will be built again when you play it.`));
  }
  small.append(el("p", {}, "The editor can always put the original game back: OPTIONS, then PUT THE ORIGINAL GAME BACK."));
  if (site && l.page_url) {
    small.append(el("p", {}, el("a", { href: l.page_url, target: "_blank", rel: "noopener noreferrer" }, "See this level on the site",
      el("span", { "aria-hidden": "true" }, " ↗"))));
  }
  // PLAY and EDIT THIS LEVEL, first in the column and each in its own place whatever the level's status (a button that
  // is not offered keeps its place, unseen), with one line under them for what EDIT THIS LEVEL will do and how it went.
  const onPc = l.kind === "level" ? l.name : l.level || null;      // the level's name on this PC, when it is there
  const editSay = !onPc && site ? `EDIT THIS LEVEL downloads this level (${kb(l.size_bytes)}) and opens your own copy in the editor. Nothing is put in the game.`
    : l.fetched || l.kind === "example" || site ? "EDIT THIS LEVEL opens your own copy of it in the editor: you can change it and build it again."
      : "EDIT THIS LEVEL opens it in the editor: you can change it and build it again.";
  const editNote = el("p", { class: "editnote", "aria-live": "polite" }, canPlay ? editSay : "");
  const playBtn = big("PLAY", () => play(id), "primary"), editBtn = big("EDIT THIS LEVEL", () => editFromPage(l, id, onPc, editNote, editSay));
  const unseen = (b) => { b.classList.add("none"); b.disabled = true; b.setAttribute("aria-hidden", "true"); };
  if (l.status === "in_game" || !canPlay) unseen(playBtn);
  if (!canPlay) unseen(editBtn);
  show(el("div", { class: "head" }, tag(site ? "/ LEVEL FROM THE SITE:" : "/ LEVEL:"), el("h1", {}, upper(l.name))),
    el("div", { class: "level" }, el("div", { class: "pic" }, l.picture ? picture(l.picture, `Picture of ${l.name}`, "") : "NO PICTURE YET"),
      el("div", { class: "facts-wrap" }, el("div", { class: "actions start" }, playBtn, editBtn), editNote, say, facts, small)));
  const first = main.querySelector(".actions .primary:not(.none)") || main.querySelector(".actions .big:not(.none)");
  if (first) first.focus({ preventScroll: true });
}

// EDIT THIS LEVEL on a level's page, said in the line under the buttons from start to end. A level that is not on this
// PC yet is got first, and nothing is built or put in the game: a site level is fetched through the editor with the
// checks PLAY uses (POST /api/play/site/play: the site's description, the file's size and SHA-256, the editor's full
// check; a version already here is used as it is), a shipped example is imported. Then POST /api/play/edit gives the
// level to open: a level that was fetched is copied under a free name (a new copy each time), so the listed one stays
// as it came; your own level opens as it is. What goes wrong is said in the same line, and the button tries again.
let editing = false;
async function editFromPage(l, id, onPc, note, before) {
  if (editing) return;
  editing = true;
  const say = (text, cls = "", detail = "") => { note.textContent = text; note.className = `editnote ${cls}`.trim(); note.title = detail; };
  let name = onPc;
  try {
    if (!name && l.kind === "site") {
      say(`Getting the level from the site (${kb(l.size_bytes)}) and checking it...`, "busy");
      try { name = (await api.playSitePlay(l.slug, l.number)).name; }
      catch (e) {
        const kind = e.data && e.data.kind !== undefined ? e.data.kind : "editor";
        const words = (SITE_PROBLEMS[kind] || [null, "The level could not be got from the site. Nothing was changed on this PC. Press TRY AGAIN."])[1];
        return say(words.replace(/[Pp]ress TRY AGAIN/g, (m) => `${m[0]}ress EDIT THIS LEVEL again`), "err", e.message);
      }
    } else if (!name) {
      say("Getting the level ready...", "busy");
      name = (await api.playImport(parseId(id).key)).name;
    }
    say("Opening it in the editor...", "busy");
    const r = await api.playEdit(name);
    location.href = `/editor?level=${encodeURIComponent(r.name)}`;
  } catch (e) {
    say(`The editor could not open it (${e.message}). Press EDIT THIS LEVEL again.`, "err", e.message);
  } finally { editing = false; if (!note.classList.contains("err") && !note.classList.contains("busy")) say(before); }
}

// A level that is not there any more (404): a site level the site no longer has, or a level removed meanwhile.
function gone(id, e) {
  if (parseId(id).kind !== "site") return go("#/levels");
  return siteLevelSays(id, { state: "gone", message: (e.data && e.data.message) || e.message });
}

// A site level whose description could not be had (after a reload: the site is asked): plain words, TRY AGAIN.
function siteLevelSays(id, l) {
  const title = l.state === "gone" ? "THIS LEVEL IS NOT ON THE SITE" : l.state === "too_old" ? "THIS EDITOR IS TOO OLD FOR THE SITE" : "THE SITE DID NOT ANSWER";
  const words = l.state === "gone" ? "The site does not have this level any more. It may have been taken down by its maker."
    : l.state === "too_old" ? (l.message || "This editor is too old for the site.")
      : l.state === "rate_limited" ? "The site asked the editor to slow down. Wait a minute, then press TRY AGAIN."
        : l.state === "no_site" ? "No level site is set for this editor." : "The site could not be reached just now. Is this PC online? Press TRY AGAIN.";
  show(el("div", { class: "head narrow" }, tag("/ LEVEL FROM THE SITE:"), el("h1", {}, title)),
    el("div", { class: "opts" }, el("p", {}, words),
      l.download_page_url ? el("p", {}, el("a", { href: l.download_page_url, target: "_blank", rel: "noopener noreferrer" }, "Get the newer editor from the site")) : null,
      l.message && l.state !== "too_old" ? el("details", { class: "more" }, el("summary", {}, "More detail"), el("pre", {}, l.message)) : null),
    l.state === "gone" ? null : el("div", { class: "actions" }, big("TRY AGAIN", () => render(), "primary")));
  setBack("#/levels");
}

// ---------------------------------------------------------------- getting it ready
// The wait screen, drawn from what the shared steps report. Overall share: the build is most of it, the install the
// rest; the dust clears with it. CANCEL, while the level is being built, stops the build with no question (building
// it again brings back all it had done): the shared steps then report it cancelled. Nothing on the screen moves as it
// goes on, so CANCEL stays where it is: the step has room for two lines, the time left its line, More detail a
// fixed height, and CANCEL its place while it is not offered.
const wait = { id: null, name: null, label: "", picture: null, view: null, edit: null, back: null, site: null, cancelling: false,
  count: countdown() };

const levelHash = () => `#/level/${encodeURIComponent(wait.back || (wait.name ? `level:${wait.name}` : wait.id))}`;

function waitScreen() {
  setBack(levelHash(), true);
  const segs = el("div", { class: "segs", role: "progressbar", "aria-label": "How far it is", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": "0" },
    ...[0, 1, 2, 3, 4].map(() => el("div", { class: "seg" }, el("i", { style: "transform:scaleX(0)" }))));
  const v = {
    tag: tag("/ GETTING READY:"), segs,
    step: el("div", { class: "step", "aria-live": "polite" }, "GETTING THE LEVEL READY"),
    left: el("div", { class: "left" }),
    keep: el("p", {}, "Please keep this window open: it moves on by itself. Do not start the game until then."),
    cancel: el("button", { type: "button", class: "big cancel twolabel", onclick: cancelBuild }, el("span", {}, "CANCEL"), el("span", {}, "CANCELLING...")),
    more: el("pre", {}),
  };
  v.cancel.style.visibility = "hidden";                  // offered while the level is being built
  v.details = el("details", { class: "more" }, el("summary", {}, "More detail"), v.more);
  show(el("div", { class: "center" }, el("div", { class: "box" }, v.tag, el("div", { class: "panel waiting" },
    el("h1", {}, upper(wait.label)), el("div", { class: "lead" }, (wait.picture ? picture(wait.picture, "") : null), segs), v.step, v.left, v.keep,
    el("div", { class: "actions" }, v.cancel), v.details))));
  wait.view = v;
  wait.cancelling = false;
  wait.count = countdown();
  return v;
}

async function cancelBuild() {
  const v = wait.view;
  if (!v || wait.cancelling) return;
  wait.cancelling = true;
  v.cancel.disabled = true; v.cancel.classList.add("busy");
  v.step.textContent = "CANCELLING THE BUILD"; v.left.textContent = "";
  if (!(await flow().cancel()) && wait.view === v) {     // no build being followed (it has just ended)
    wait.cancelling = false;
    v.cancel.disabled = false; v.cancel.classList.remove("busy");
  }
}

function setShare(f) {
  const v = wait.view;
  if (!v) return;
  const pct = v.shown = Math.max(v.shown || 0, Math.max(0, Math.min(1, f)));   // never goes back on this screen
  v.segs.setAttribute("aria-valuenow", String(Math.round(pct * 100)));
  [...v.segs.children].forEach((s, i) => { s.firstChild.style.transform = `scaleX(${Math.max(0, Math.min(1, pct * 5 - i))})`; });
  dust(1 - pct);
}

// The time left, only when the estimate can be trusted: from this level's last build, or once the build knows what it
// moves (a guess from the scrap grid alone is far off: say nothing then). Under a minute is said only after the pour
// (p.early): before it, a slower run than planned can still have most of the build to come. r: the time left as
// counted between the server's answers (wait.count, as the Build window counts it: a small rise does not show).
function timeLeft(p, r = p && p.remaining) {
  if (!p || r == null || !p.basis || p.basis === "pieces") return "";
  if (r < 60) return p.early ? "ABOUT 1 MIN LEFT" : "LESS THAN A MINUTE LEFT";
  return `ABOUT ${Math.ceil(r / 60)} MIN LEFT`;
}

const onWait = () => route().name === "ready" && wait.view && main.contains(wait.view.step);
function stepName(p) {
  if (!p || !p.step) return "BUILDING THE LEVEL ON THIS PC";
  return /^Physics/i.test(p.step) ? "LETTING THE SCRAP COME TO REST" : upper(p.step);
}

const flowEvents = {
  step(stage, f, more, p) {
    if (!onWait()) return;
    const v = wait.view;
    const share = stage === "build" ? 0.02 + 0.83 * f : stage === "install" ? 0.85 + 0.15 * f : stage === "wait" ? 0.85 : 0.01;
    v.tag.textContent = stage === "build" ? "/ BUILDING:" : stage === "check" ? "/ GETTING READY:" : "/ PUTTING IT IN:";
    v.more.textContent = more || "";
    v.cancel.style.visibility = stage === "build" ? "visible" : "hidden";
    if (stage === "build" && (wait.cancelling || (p && p.cancelling))) {   // (also when another page cancelled it)
      v.cancel.disabled = true; v.cancel.classList.add("busy");
      v.step.textContent = "CANCELLING THE BUILD"; v.left.textContent = "";
      return;
    }
    v.step.textContent = stage === "build" ? stepName(p) : stage === "install" ? "PUTTING IT IN THE GAME"
      : stage === "wait" ? "WAITING FOR ANOTHER INSTALL OR RESTORE" : "GETTING THE LEVEL READY";
    if (stage === "build" && p) wait.count.take(p.remaining);
    v.left.textContent = stage === "build" ? timeLeft(p, wait.count.left) : "";
    setShare(share);
  },
  // CANCEL stopped the build: said in the screen's place, with TRY AGAIN (builds it again, or puts in the build that
  // had finished before it could be stopped). BACK, in the bar, goes to the level again, as after a stopped build.
  cancelled(retry, finished, note = "") {
    if (route().name !== "ready") return;
    show(el("div", { class: "center" }, el("div", { class: "box" }, tag("/ CANCELLED:"), el("div", { class: "panel" },
      el("h1", {}, finished ? "THE BUILD HAD FINISHED" : "THE BUILD WAS CANCELLED"),
      el("div", { class: "lead" }, (wait.picture ? picture(wait.picture, "") : null),
        el("p", { style: "text-align:left" }, finished
          ? "The build had finished before it could be cancelled, so the level is built, but it was not put in the game: nothing in the game was changed. Press TRY AGAIN to put it in the game."
          : "Nothing in the game was changed, and the level's last build is as it was. Press TRY AGAIN to build it again.")),
      note ? el("p", { class: "cancel-note", style: "text-align:left" }, note) : null,
      el("div", { class: "actions" }, big("TRY AGAIN", () => { waitScreen(); retry(); }, "primary"))))));
    wait.view = null;
    setBack(levelHash());
    main.querySelector(".panel .primary").focus({ preventScroll: true });
  },
  problem(kind, more, retry) {
    if (route().name !== "ready") return;
    const [title, msg] = {
      busy: ["ANOTHER LEVEL IS BEING BUILT", "The editor builds one level at a time. Wait until that build has finished, then press TRY AGAIN. Nothing in the game was changed."],
      build: ["THE LEVEL COULD NOT BE BUILT", "Nothing in the game was changed. Press TRY AGAIN to build it again. If it stops again, the reason is under More detail."],
      game: ["SCRAPSCRAP IS RUNNING", "Close the game, then press TRY AGAIN. The level is built; nothing in the game was changed yet."],
      install: ["THE LEVEL COULD NOT BE PUT IN THE GAME", "The game's files were checked before and after, so the game is unchanged or the level is fully in. Press TRY AGAIN."],
    }[kind] || ["SOMETHING WENT WRONG", "Nothing in the game was changed. Press TRY AGAIN."];
    show(el("div", { class: "center" }, el("div", { class: "box" }, tag("/ STOPPED:"), el("div", { class: "panel" },
      el("h1", {}, title), el("div", { class: "lead" }, (wait.picture ? picture(wait.picture, "") : null), el("p", { style: "text-align:left" }, msg)),
      el("div", { class: "actions" }, big("TRY AGAIN", () => { waitScreen(); retry(); }, "primary")),
      more ? el("details", { class: "more" }, el("summary", {}, "More detail"), el("pre", {}, more)) : null))));
    wait.view = null;
    setBack(levelHash());
    main.querySelector(".panel .primary").focus({ preventScroll: true });
  },
  done(msg) {
    if (route().name !== "ready") return;
    dust(0);
    setBack(levelHash());
    const note = el("p", { class: "hint err hidden" });
    show(el("div", { class: "center" }, el("div", { class: "box" }, tag("/ READY:"), el("div", { class: "panel" },
      el("h1", {}, upper(wait.label)),
      el("div", { class: "lead" }, (wait.picture ? picture(wait.picture, "") : null), el("div", { class: "segs", role: "img", "aria-label": "Done" },
        ...[0, 1, 2, 3, 4].map(() => el("div", { class: "seg" }, el("i", { style: "transform:scaleX(1)" }))))),
      el("div", { class: "step ok" }, "THE LEVEL IS IN THE GAME"),
      nextSteps({ what: "The level", button: startButton }),
      el("p", {}, "What next?"),
      el("div", { class: "actions" }, big("TRY MORE LEVELS", () => go("#/levels")), big("EDIT THIS LEVEL", () => editLevel(wait.name, note))),
      el("p", { class: "hint" }, wait.edit),
      note,
      el("p", { class: "hint" }, "The editor can always put the original game back: OPTIONS, then PUT THE ORIGINAL GAME BACK."),
      msg ? el("details", { class: "more" }, el("summary", {}, "More detail"), el("pre", {}, msg)) : null))));
    wait.view = null;
    main.querySelector(".panel .primary").focus({ preventScroll: true });
  },
};

// Edit this level: a level fetched for playing is copied first (POST /api/play/edit), so the one in the list stays as
// it came and its build may still be cleared to save space; the copy is the user's own.
async function editLevel(name, note) {
  try {
    const r = await api.playEdit(name);
    location.href = `/editor?level=${encodeURIComponent(r.name)}`;
  } catch (e) {
    if (note) { note.textContent = `The editor could not open it: ${e.message}`; note.classList.remove("hidden"); }
  }
}

function flow() {
  if (!state.flow) {
    state.flow = playFlow(flowEvents, { beforeBuild: (name) => api.playStart(name, true) });
  }
  return state.flow;
}

async function describe(id) {
  const l = await getLevel(id);
  if (l.ok === false) throw Object.assign(new Error(l.message || "The site did not describe this level."), { status: 502 });
  const site = l.kind === "site";
  wait.id = id; wait.label = l.name; wait.picture = l.picture; wait.name = l.kind === "level" ? l.name : l.level;
  wait.back = site ? id : null;
  wait.site = site ? { slug: l.slug, number: l.number, size: l.size_bytes } : null;
  wait.edit = l.fetched || l.kind === "example" || site
    ? "EDIT THIS LEVEL opens your own copy of it in the editor: you can change it and build it again."
    : "EDIT THIS LEVEL opens it in the editor: you can change it and build it again.";
  return l;
}

// PLAY on a level page: go to the wait screen, get the level first when it is not on this PC yet (a shipped example is
// imported; a site level is fetched through the editor and imported), then build and install.
async function play(id) {
  history.pushState(null, "", `#/ready/${encodeURIComponent(id)}`);
  try { await describe(id); } catch (e) { return failed("This level", e); }
  waitScreen();
  flow().run(prepare);
}

// The first step of a run for the level described in wait (the flow's prepare, also for TRY AGAIN after a reload):
// returns the level's name, or null when the page has shown something else instead.
async function prepare() {
  let name = wait.name;
  if (wait.site) {
    name = await fromSite(prepare);
    if (!name) return null;                              // the page said why, with TRY AGAIN
  } else if (!name) {
    name = (await api.playImport(parseId(wait.id).key)).name;
    wait.name = name; wait.id = `level:${name}`;
    history.replaceState(null, "", `#/ready/${encodeURIComponent(wait.id)}`);   // a reload finds the level by name
  }
  await api.playStart(name, false);                      // played now (the build, if any, applies the disk rule)
  return name;
}

// The first stage for a site level: GETTING THE LEVEL (the editor fetches it from the site, checks it and imports it;
// a version already on this PC is used as it is, with nothing downloaded). Returns the level's name, or null after
// showing what went wrong.
async function fromSite(prepare) {
  const v = wait.view, s = wait.site;
  if (v && main.contains(v.step) && !wait.name) {         // already on this PC: nothing to get, the editor says which
    v.tag.textContent = "/ GETTING IT:";
    v.step.textContent = "GETTING THE LEVEL";
    v.left.textContent = `FROM THE SITE, ${kb(s.size)}`;
    v.more.textContent = `Fetching version ${s.number} of ${s.slug} from the site, then checking it...`;
    setShare(0.01);
  }
  try {
    const r = await api.playSitePlay(s.slug, s.number);
    wait.name = r.name;
    return r.name;
  } catch (e) {
    siteProblem(e.data && e.data.kind !== undefined ? e.data.kind : "editor", e.message, () => { waitScreen(); flow().run(prepare); });
    return null;
  }
}

const SITE_PROBLEMS = {
  download: ["THE LEVEL COULD NOT BE DOWNLOADED", "The download from the site failed or was cut off. Nothing was changed on this PC. Check that this PC is online, then press TRY AGAIN."],
  hash: ["THE FILE DID NOT MATCH", "The file that came from the site is not the one the site describes, so the editor did not use it. Nothing was changed on this PC. Press TRY AGAIN; if it happens again, the site may be having trouble."],
  check: ["THE EDITOR REFUSED THE FILE", "The file from the site did not pass the editor's checks, so it was not used. Nothing was changed on this PC. The reason is under More detail."],
  format: ["THIS EDITOR CANNOT READ THIS LEVEL", "The level is in a format this editor does not read. Nothing was downloaded. A newer editor may read it."],
  too_large: ["THIS LEVEL IS TOO LARGE", "The level is larger than this editor takes. Nothing was downloaded."],
  disk: ["THE DISK IS FULL", "There is not enough free space on this PC to keep the level. Free some space, then press TRY AGAIN."],
  busy: ["THE EDITOR IS ALREADY GETTING A LEVEL", "The editor gets one level from the site at a time. Wait a moment, then press TRY AGAIN."],
  too_old: ["THIS EDITOR IS TOO OLD FOR THE SITE", "The site no longer serves levels to this editor. Get the newer editor from the site. Nothing was changed on this PC."],
  editor: ["THE EDITOR DOES NOT ANSWER", "Is the editor still running? Press TRY AGAIN."],
  gone: ["THIS LEVEL IS NOT ON THE SITE", "The site does not have this version any more. It may have been taken down by its maker. Nothing was changed on this PC."],
};

function siteProblem(kind, more, retry) {
  if (route().name !== "ready") return;
  const [title, msg] = SITE_PROBLEMS[kind] || ["THE LEVEL COULD NOT BE GOT FROM THE SITE", "Nothing was changed on this PC. Press TRY AGAIN. What the site said is under More detail."];
  const fixed = kind === "format" || kind === "too_large" || kind === "too_old" || kind === "gone";
  show(el("div", { class: "center" }, el("div", { class: "box" }, tag("/ STOPPED:"), el("div", { class: "panel" },
    el("h1", {}, title), el("div", { class: "lead" }, (wait.picture ? picture(wait.picture, "") : null), el("p", { style: "text-align:left" }, msg)),
    fixed ? el("p", {}, "BACK, at the top left, goes back to the level.") : el("div", { class: "actions" }, big("TRY AGAIN", retry, "primary")),
    more ? el("details", { class: "more" }, el("summary", {}, "More detail"), el("pre", {}, more)) : null))));
  wait.view = null;
  setBack(levelHash());
  const first = main.querySelector(".panel .primary");
  if (first) first.focus({ preventScroll: true }); else backBtn.focus({ preventScroll: true });
}

// #/ready/<id> opened by a reload or by going back to it: pick up what runs, else show the level page.
async function ready(id) {
  if (state.flow && state.flow.running && wait.id === id) { waitScreen(); return; }
  try { await describe(id); } catch (e) { return go("#/levels"); }
  waitScreen();
  if (!(await flow().resume(wait.name, prepare))) go(`#/level/${encodeURIComponent(id)}`);
}

// ---------------------------------------------------------------- options
async function options() {
  dust(1);
  let st, site = null;
  try { st = await api.installStatus(); } catch (e) { return failed("The options", e); }
  try { site = lastSite = await api.siteStatus(); } catch (_) { /* no version then; the line keeps what it had */ }
  if (route().name !== "options") return;                // the page moved on while the editor was asked
  const i = st.installed || {};
  const holds = i.kind === "original" ? "THE GAME'S OWN MAP" : i.kind === "build" && i.level ? upper(i.level)
    : i.kind === "busy" ? "AN INSTALL OR RESTORE IS RUNNING" : i.kind === "missing" ? "THE GAME WAS NOT FOUND" : "FILES THE EDITOR DOES NOT KNOW";
  const out = el("p", { "aria-live": "polite" });
  const restore = big("PUT THE ORIGINAL GAME BACK", () => confirmRestore(), "small primary");
  const box = el("div", { class: "opts" },
    el("div", { class: "fact" }, el("span", {}, "GAME FOLDER"), el("b", {}, st.game_dir || "-")),
    el("div", { class: "fact" }, el("span", {}, "IN THE GAME NOW"), el("b", {}, holds)),
    i.kind === "original" ? el("p", {}, "The game has its own map, so there is nothing to put back.") : el("div", {}, restore),
    out,
    el("div", { class: "fact" }, el("span", {}, "EDITOR VERSION"), el("b", {}, site ? site.editor_version : "-")),
    showVersion("options"));
  show(el("div", { class: "head narrow" }, tag("/ OPTIONS:"), el("h1", {}, "OPTIONS")), box);
  setBack("#/");

  function confirmRestore() {
    restore.classList.add("hidden");
    out.replaceChildren(
      el("span", {}, "This puts the game's own map back: the editor copies the game's original files back from the copy it made when it was set up. Your levels and their builds stay on this PC. Please close the game first."),
      el("span", { class: "actions", style: "justify-content:flex-start" },
        big("YES, PUT IT BACK", () => doRestore(), "small primary"), big("CANCEL", () => { out.replaceChildren(); restore.classList.remove("hidden"); restore.focus(); }, "small")));
    out.querySelector(".primary").focus();
  }
  async function doRestore() {
    out.replaceChildren(el("span", {}, "Putting the original game back..."));
    try { await api.restore(); } catch (e) { return said(e.message); }
    for (;;) {
      let j = null;
      try { j = (await api.installJob()).job; } catch (_) { /* ask again */ }
      if (j && j.kind === "restore" && j.state === "done") { out.replaceChildren(el("span", { class: "ok" }, "The original game is back.")); return setTimeout(() => { if (route().name === "options") render(); }, 1500); }
      if (j && j.kind === "restore" && j.state !== "running") return said(j.message);
      if (j && j.kind === "restore") out.firstChild.textContent = `Putting the original game back... ${j.total ? Math.round(100 * j.done / j.total) : 0}%`;
      await new Promise((r) => setTimeout(r, 500));
    }
  }
  function said(msg) {
    const running = /game is running|game was started/i.test(msg || "");
    out.replaceChildren(el("span", { class: "err" }, running ? "SCRAPSCRAP is running. Close the game, then try again. Nothing was changed."
      : "The original game could not be put back. Nothing was changed, or the editor's checks say what to do under More detail."),
    el("details", { class: "more" }, el("summary", {}, "More detail"), el("pre", {}, msg || "")),
    el("span", { class: "actions", style: "justify-content:flex-start" }, big("TRY AGAIN", () => doRestore(), "small primary")));
  }
}

// ---------------------------------------------------------------- routing
function route() {
  const h = location.hash.replace(/^#\/?/, "");
  const [name, ...rest] = h.split("/");
  const arg = rest.length ? decodeURIComponent(rest.join("/")) : null;
  return { name: name || "home", arg };
}

function render() {
  const r = route();
  remember(location.hash);
  if (r.name === "levels") return levels();
  if (r.name === "level") return level(r.arg);
  if (r.name === "ready") return ready(r.arg);
  if (r.name === "options") return options();
  return home();
}

window.addEventListener("hashchange", render);
document.addEventListener("keydown", (e) => {                   // Escape: what BACK does (nothing while a level is made ready)
  if (e.key !== "Escape" || e.defaultPrevented) return;
  goBack();
});
watchListTitles();                                      // a closed list that cuts its chosen entry short gives it in its tooltip
render();
