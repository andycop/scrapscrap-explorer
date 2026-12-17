// SPDX-License-Identifier: GPL-3.0-or-later
// The player page (play.html): pick a level that is on this PC and put it in the game with one button. Its own
// screens, addressed by the part after # so a reload comes back to the same place:
//   #/              home: the menu, and which level is in the game now
//   #/levels        the list "ON THIS PC" (GET /api/play/levels)
//   #/level/<id>    one level (id "level:<name>" or "example:<file>"): picture, details, PLAY
//   #/ready/<id>    getting it ready: the build and the install with real progress, then the done screen
//   #/options       where the game is, put the original game back, the editor's version
// Building and installing are the shared steps of ../playflow.js (also used by the first-start page); the API helper
// is ../api.js. Nothing here is shared with the editor's own page code.
import { api } from "../api.js";
import { playFlow } from "../playflow.js";

const STEAM = "https://store.steampowered.com/app/5279840/SCRAPSCRAP/";
const main = document.getElementById("screen");
const state = { flow: null, selected: null, filter: "all", lastLevels: null };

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
const link = (text, href, cls = "") => el("a", { class: `big ${cls}`.trim(), href }, text);
const upper = (s) => String(s || "").toUpperCase();
const go = (hash) => { if (location.hash === hash) render(); else location.hash = hash; };
function dust(f) { document.documentElement.style.setProperty("--dust", String(Math.max(0, Math.min(1, f)))); }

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
const STATUS = { in_game: "IN THE GAME NOW", ready: "READY TO PLAY", not_built: "NOT BUILT YET" };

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
    el("div", { class: "actions" }, big("TRY AGAIN", () => render(), "primary"), big("HOME", () => go("#/"))));
}

// ---------------------------------------------------------------- home
// QUIT only inside the Windows app's window (packaging/windows/app.py gives the page window.pywebview.api.quit).
const canQuit = () => !!(window.pywebview && window.pywebview.api && typeof window.pywebview.api.quit === "function");
window.addEventListener("pywebviewready", () => { if (route().name === "home") render(); });

async function quit() {
  const r = await window.pywebview.api.quit(false);
  if (r && r.building) {
    show(el("div", { class: "center" }, el("div", { class: "box" }, tag("/ QUIT:"), el("div", { class: "panel" },
      el("h1", {}, "A LEVEL IS BEING BUILT"),
      el("p", {}, `The level ${r.building} is still being built. Quitting now stops the build; it can be built again later.`),
      el("div", { class: "actions" }, big("KEEP BUILDING", () => render(), "primary"), big("QUIT ANYWAY", () => window.pywebview.api.quit(true)))))));
  }
}

// The line under the menu says what the game holds. Asking can take a few seconds the first time (the editor checks
// the game's files), so the page shows at once with a plain line in its place, filled in when the answer comes.
const CHECKING = "Checking what is in the game...";

async function home() {
  dust(1);
  const nav = el("nav", { class: "menu", "aria-label": "Main menu" },
    link("PLAY A LEVEL", "#/levels"), link("MAKE A LEVEL", "/editor"), link("OPTIONS", "#/options"),
    canQuit() ? big("QUIT", quit, "quit") : null);
  const now = el("p", { class: "nowline loading", "aria-live": "polite" }, CHECKING);
  show(el("div", { class: "home", style: "display:flex;flex-direction:column;align-items:center" },
    tag("/ UNOFFICIAL LEVEL BROWSER:"), el("h1", { class: "title" }, "SCRAPSCRAP", el("br"), "LEVELS")),
  nav, now,
  el("div", { class: "foot" }, el("span", {}, "Unofficial. Not made by the game's developers."),
    el("a", { href: STEAM, target: "_blank", rel: "noopener noreferrer" }, "Get SCRAPSCRAP on Steam",
      el("span", { "aria-hidden": "true" }, " ↗"))));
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
// The page shows at once (the first answer can take a few seconds, see CHECKING); the rows follow, from the last
// answer straight away when there is one, then from the new one. A list that cannot be loaded is said in its place.
async function levels() {
  dust(1);
  const list = el("div", { class: "list", role: "group", "aria-label": "Levels on this PC", "aria-busy": "true" },
    el("p", { class: "empty loading" }, CHECKING));
  const filt = (key, label) => el("button", { type: "button", "aria-pressed": String(state.filter === key),
    onclick: () => { state.filter = key; render(); } }, `${state.filter === key ? "[X]" : "[ ]"} ${label}`);
  const site = el("a", { class: "siterow hidden", target: "_blank", rel: "noopener noreferrer" }, "FIND MORE LEVELS ON THE SITE");
  show(el("div", { class: "head narrow" }, tag("/ LEVELS ON THIS PC:"), el("h1", {}, "PLAY A LEVEL")),
    list, el("div", { class: "filters", role: "group", "aria-label": "Show" }, filt("all", "ALL ON THIS PC"), filt("ready", "READY TO PLAY")),
    site,
    el("div", { class: "actions" }, big("OPEN", () => state.selected && go(`#/level/${encodeURIComponent(state.selected)}`), "primary"),
      link("BACK", "#/")));

  function pick(id) {
    state.selected = id;
    for (const b of list.querySelectorAll(".row")) b.setAttribute("aria-pressed", String(b.dataset.id === id));
  }
  function fill(j, focus) {
    const shown = state.filter === "ready" ? j.levels.filter((l) => l.status !== "not_built") : j.levels;
    if (!shown.some((l) => l.id === state.selected)) state.selected = shown[0] ? shown[0].id : null;
    const had = list.contains(document.activeElement);
    list.replaceChildren();
    list.removeAttribute("aria-busy");
    for (const l of shown) {
      const row = el("button", { type: "button", class: "row", "aria-pressed": String(l.id === state.selected),
        "aria-label": `${l.name}${l.maker ? `, by ${l.maker}` : ""}: ${STATUS[l.status]}`,
        onclick: () => { if (state.selected === l.id) return go(`#/level/${encodeURIComponent(l.id)}`); pick(l.id); },
        ondblclick: () => go(`#/level/${encodeURIComponent(l.id)}`) },
      picture(l.picture, ""), el("span", { class: "name" }, upper(l.name)), el("span", { class: "maker" }, upper(l.maker)),
      el("span", { class: `status st-${l.status}` }, STATUS[l.status]));
      row.dataset.id = l.id;
      list.append(row);
    }
    if (!shown.length) list.append(el("p", { class: "empty" }, state.filter === "ready" ? "No level is built yet. Choose ALL ON THIS PC." : "There are no levels on this PC yet."));
    const sel = list.querySelector('.row[aria-pressed="true"]');
    if (sel && (focus || had)) { sel.focus({ preventScroll: true }); sel.scrollIntoView({ block: "nearest" }); }
  }

  if (state.lastLevels) fill(state.lastLevels, true);
  else main.querySelector(".actions .primary").focus({ preventScroll: true });
  const asked = (async () => {
    try { return await api.playLevels(); } catch (e) { return { error: e }; }
  })();
  (async () => {                                         // the site's address, as the editor's Site window makes it
    try {
      const s = await api.siteStatus();
      if (s.visit_url && main.contains(site)) { site.href = s.visit_url; site.classList.remove("hidden"); }
    } catch (_) { /* no site link then */ }
  })();
  const j = await asked;
  if (!main.contains(list)) return;                      // the page moved on meanwhile
  if (j.error) {
    if (state.lastLevels) return;                        // the last list stays
    list.removeAttribute("aria-busy");
    list.replaceChildren(el("div", { class: "empty err" },
      el("p", {}, "The list of levels could not be loaded. Is the editor still running? Press TRY AGAIN, or BACK for the menu."),
      el("details", { class: "more" }, el("summary", {}, "More detail"), el("pre", {}, j.error.message || String(j.error))),
      big("TRY AGAIN", () => render(), "small primary")));
    return;
  }
  const first = !state.lastLevels;
  state.lastLevels = j;
  fill(j, first);
}

// ---------------------------------------------------------------- one level
function parseId(id) {
  const m = /^(level|example):(.+)$/.exec(id || "");
  return m ? { kind: m[1], key: m[2] } : null;
}
const getLevel = (id) => { const p = parseId(id); return p.kind === "level" ? api.playLevel(p.key) : api.playExample(p.key); };

async function level(id) {
  dust(1);
  const p = parseId(id);
  if (!p) return go("#/levels");
  let l;
  try { l = await getLevel(id); } catch (e) { if (e.status === 404) return go("#/levels"); return failed("This level", e); }
  if (l.kind === "example" && l.level) return go(`#/level/${encodeURIComponent(`level:${l.level}`)}`);   // imported meanwhile
  const built = l.build && l.build.exists;
  const facts = el("div", { class: "facts" },
    l.maker ? el("div", { class: "fact" }, el("span", {}, "MAKER"), el("b", {}, upper(l.maker))) : null,
    l.pieces != null ? el("div", { class: "fact" }, el("span", {}, "SCRAP PIECES"), el("b", {}, l.pieces.toLocaleString("en"))) : null,
    built ? el("div", { class: "fact" }, el("span", {}, "BUILT"), el("b", {}, when(l.build.built_at))) : null,
    built && l.build.bytes ? el("div", { class: "fact" }, el("span", {}, "BUILD ON DISK"), el("b", {}, gb(l.build.bytes))) : null,
    el("div", { class: "fact" }, el("span", {}, "STATUS"), el("b", { class: `st-${l.status}` }, STATUS[l.status])),
    l.notes ? el("p", { class: "notes" }, l.notes) : null);
  const say = el("div", { class: "say" }), small = el("div", { class: "small-print" });   // what PLAY does, then the rest
  const kept = `To save disk space, the editor keeps the builds of only the ${l.keep} levels you played last of those that came with it or from the site.`;
  if (l.status === "in_game") {
    say.append(el("p", {}, "This level is in the game now. To play it: start SCRAPSCRAP from Steam, then start a new game."));
  } else if (l.status === "ready") {
    say.append(el("p", {}, "PLAY puts this level in the game, in place of the game's own map. Please close the game first."));
  } else {
    say.append(el("p", {}, "PLAY first builds the level on this PC from your own copy of the game's files, then puts it in the game, in place of the game's own map. Please close the game first."
      + (l.build_seconds ? ` Last time, building it took ${minutes(l.build_seconds)} on this PC.` : "")));
  }
  if (l.kind === "example" || l.fetched) {
    small.append(el("p", {}, l.fetched && !built && l.build_seconds
      ? `${kept} This level's build was removed to save space; it will be built again when you play it.`
      : `${kept} If this level's build is removed, it will be built again when you play it.`));
  }
  small.append(el("p", {}, "The editor can always put the original game back: OPTIONS, then PUT THE ORIGINAL GAME BACK."));
  show(el("div", { class: "head" }, tag("/ LEVEL:"), el("h1", {}, upper(l.name))),
    el("div", { class: "level" }, el("div", { class: "pic" }, l.picture ? picture(l.picture, `Map of ${l.name}, seen from above`, "") : "NO PICTURE YET"),
      el("div", { class: "facts-wrap" }, facts, say,
        el("div", { class: "actions start" },
          l.status === "in_game" ? big("EDIT THIS LEVEL", () => editLevel(l.name)) : big("PLAY", () => play(id), "primary"),
          link("BACK", "#/levels")),
        small)));
  if (l.status !== "in_game") main.querySelector(".actions .primary").focus({ preventScroll: true });
}

// ---------------------------------------------------------------- getting it ready
// The wait screen, drawn from what the shared steps report. Overall share: the build is most of it, the install the
// rest; the dust clears with it.
const wait = { id: null, name: null, label: "", picture: null, view: null, edit: null };

function waitScreen() {
  const segs = el("div", { class: "segs", role: "progressbar", "aria-label": "How far it is", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": "0" },
    ...[0, 1, 2, 3, 4].map(() => el("div", { class: "seg" }, el("i", { style: "transform:scaleX(0)" }))));
  const v = {
    tag: tag("/ GETTING READY:"), segs,
    step: el("div", { class: "step", "aria-live": "polite" }, "GETTING THE LEVEL READY"),
    left: el("div", { class: "left" }),
    keep: el("p", {}, "Please keep this window open: it moves on by itself. Do not start the game until then."),
    more: el("pre", {}),
  };
  v.details = el("details", { class: "more" }, el("summary", {}, "More detail"), v.more);
  show(el("div", { class: "center" }, el("div", { class: "box" }, v.tag, el("div", { class: "panel" },
    el("h1", {}, upper(wait.label)), el("div", { class: "lead" }, (wait.picture ? picture(wait.picture, "") : null), segs), v.step, v.left, v.keep, v.details))));
  wait.view = v;
  return v;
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
// (p.early): before it, a slower run than planned can still have most of the build to come.
function timeLeft(p) {
  if (!p || p.remaining == null || !p.basis || p.basis === "pieces") return "";
  if (p.remaining < 60) return p.early ? "ABOUT 1 MIN LEFT" : "LESS THAN A MINUTE LEFT";
  return `ABOUT ${Math.ceil(p.remaining / 60)} MIN LEFT`;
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
    v.step.textContent = stage === "build" ? stepName(p) : stage === "install" ? "PUTTING IT IN THE GAME"
      : stage === "wait" ? "WAITING FOR ANOTHER INSTALL OR RESTORE" : "GETTING THE LEVEL READY";
    v.left.textContent = stage === "build" ? timeLeft(p) : "";
    v.more.textContent = more || "";
    setShare(share);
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
      el("div", { class: "actions" }, big("TRY AGAIN", () => { waitScreen(); retry(); }, "primary"),
        big("BACK TO THE LEVEL", () => go(`#/level/${encodeURIComponent(wait.name ? `level:${wait.name}` : wait.id)}`))),
      more ? el("details", { class: "more" }, el("summary", {}, "More detail"), el("pre", {}, more)) : null))));
    wait.view = null;
    main.querySelector(".panel .primary").focus({ preventScroll: true });
  },
  done(msg) {
    if (route().name !== "ready") return;
    dust(0);
    const note = el("p", { class: "hint err hidden" });
    show(el("div", { class: "center" }, el("div", { class: "box" }, tag("/ READY:"), el("div", { class: "panel" },
      el("h1", {}, upper(wait.label)),
      el("div", { class: "lead" }, (wait.picture ? picture(wait.picture, "") : null), el("div", { class: "segs", role: "img", "aria-label": "Done" },
        ...[0, 1, 2, 3, 4].map(() => el("div", { class: "seg" }, el("i", { style: "transform:scaleX(1)" }))))),
      el("div", { class: "step ok" }, "THE LEVEL IS IN THE GAME"),
      el("p", {}, "To play it:"),
      el("ol", {}, el("li", {}, "Start SCRAPSCRAP from Steam."), el("li", {}, "Start a new game.")),
      el("p", {}, "What next?"),
      el("div", { class: "actions" }, big("TRY MORE LEVELS", () => go("#/levels"), "primary"), big("EDIT THIS LEVEL", () => editLevel(wait.name, note))),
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
  wait.id = id; wait.label = l.name; wait.picture = l.picture; wait.name = l.kind === "level" ? l.name : l.level;
  wait.edit = l.fetched || l.kind === "example"
    ? "EDIT THIS LEVEL opens your own copy of it in the editor: you can change it and build it again."
    : "EDIT THIS LEVEL opens it in the editor: you can change it and build it again.";
  return l;
}

// PLAY on a level page: go to the wait screen, import a shipped example first (for playing), then build and install.
async function play(id) {
  history.pushState(null, "", `#/ready/${encodeURIComponent(id)}`);
  try { await describe(id); } catch (e) { return failed("This level", e); }
  waitScreen();
  flow().run(async () => {
    let name = wait.name;
    if (!name) {
      name = (await api.playImport(parseId(id).key)).name;
      wait.name = name; wait.id = `level:${name}`;
      history.replaceState(null, "", `#/ready/${encodeURIComponent(wait.id)}`);   // a reload finds the level by name
    }
    await api.playStart(name, false);                    // played now (the build, if any, applies the disk rule)
    return name;
  });
}

// #/ready/<id> opened by a reload or by going back to it: pick up what runs, else show the level page.
async function ready(id) {
  if (state.flow && state.flow.running && wait.id === id) { waitScreen(); return; }
  try { await describe(id); } catch (e) { return go("#/levels"); }
  waitScreen();
  if (!(await flow().resume(wait.name))) go(`#/level/${encodeURIComponent(id)}`);
}

// ---------------------------------------------------------------- options
async function options() {
  dust(1);
  let st, site = null;
  try { st = await api.installStatus(); } catch (e) { return failed("The options", e); }
  try { site = await api.siteStatus(); } catch (_) { /* no version line then */ }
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
    el("div", {}, el("a", { href: "/editor", class: "big small", style: "justify-content:flex-start;padding:0;display:inline-flex" }, "OPEN THE EDITOR")));
  show(el("div", { class: "head narrow" }, tag("/ OPTIONS:"), el("h1", {}, "OPTIONS")), box,
    el("div", { class: "actions" }, link("BACK", "#/")));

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
  if (r.name === "levels") return levels();
  if (r.name === "level") return level(r.arg);
  if (r.name === "ready") return ready(r.arg);
  if (r.name === "options") return options();
  return home();
}

window.addEventListener("hashchange", render);
document.addEventListener("keydown", (e) => {                   // Escape: back, except while a level is made ready
  if (e.key !== "Escape" || e.defaultPrevented) return;
  const r = route().name;
  if (r === "levels" || r === "options") go("#/");
  else if (r === "level") go("#/levels");
});
render();
