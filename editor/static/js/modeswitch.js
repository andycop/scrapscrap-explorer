// SPDX-License-Identifier: GPL-3.0-or-later
// The PLAY | EDIT switch at the right end of the top bar of the player page and of the editor: two labelled halves,
// the page you are on marked (aria-current), the other one a link to the other page. It is the one way from one
// to the other, in the same place and with the same look on both (its own styles below, so neither page's style
// sheet can make it differ), and it needs no browser Back or address bar, which the packaged app's window has not.
//
//   modeSwitch(mode, { leave })  -> the <nav> element; mode "play" or "edit"
//     leave   async () => true to go on, false to stay (the editor saves unsaved changes first; if the save fails
//             the editor says why and the page stays)
//   hold(why) / release()        the page itself says something runs (the player page's wait screen)
//   onBusy(fn)                   fn(why or "") now and whenever the answer changes (the player page's BACK follows it)
//
// While a level is being built, or an install or restore runs, the other half is greyed and does nothing, with the
// reason as its tooltip: asked of the editor every few seconds (GET /api/build/progress, GET /api/install/job; both
// only read) and at once when the page calls hold().
//
// The player page keeps the screen it showed (remember(), in this tab's sessionStorage), so PLAY from the editor
// comes back to it; the editor reopens the level it had open (its own localStorage entry).
const PLACE = "scrapscrap.play.place";
const WHY_BUILD = "A level is being built. This works again when the build has finished.";
const WHY_INSTALL = "An install or restore is running. This works again when it has finished.";
const POLL_MS = 3000;

const CSS = `
.modeswitch { flex: none; display: inline-flex; box-sizing: border-box; height: 28px; margin: 0; border: 2px solid #f2b632;
  font: 700 12px/1 "Space Mono", "DejaVu Sans Mono", "Cascadia Mono", Consolas, "Liberation Mono", Menlo, monospace; letter-spacing: .06em; text-shadow: none; }
.modeswitch a { display: flex; align-items: center; justify-content: center; box-sizing: border-box; width: 50px; height: 24px; padding: 0;
  color: #f6efdd; background: rgba(28, 27, 26, .55); text-decoration: none; cursor: pointer; }
.modeswitch a:hover { color: #f2b632; }
.modeswitch a[aria-current="page"], .modeswitch a[aria-current="page"]:hover { background: #f2b632; color: #1c1b1a; cursor: default; }
.modeswitch a[aria-disabled="true"], .modeswitch a[aria-disabled="true"]:hover { color: rgba(246, 239, 221, .4); cursor: default; }
.modeswitch a:focus-visible { outline: 2px solid #f6efdd; outline-offset: 2px; }
`;

let polled = "", held = "";
const listeners = new Set();
let timer = null;
const why = () => held || polled;
function tell() { const w = why(); for (const fn of listeners) fn(w); }

async function ask() {
  let w = "";
  try {
    const [p, j] = await Promise.all([fetch(`/api/build/progress?t=${Date.now()}`).then((r) => r.json()), fetch("/api/install/job").then((r) => r.json())]);
    if (p && p.running) w = WHY_BUILD;
    else if (j && j.job && j.job.state === "running") w = WHY_INSTALL;
  } catch (_) { /* the editor does not answer: the switch stays as it was */ return; }
  if (w !== polled) { polled = w; tell(); }
}
function watch() {
  if (timer) return;
  ask();
  timer = setInterval(() => { if (!document.hidden) ask(); }, POLL_MS);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) ask(); });
}

export function hold(reason) { held = reason || WHY_BUILD; tell(); }
export function release() { held = ""; tell(); ask(); }
export function onBusy(fn) { listeners.add(fn); fn(why()); watch(); }
export const busy = () => why();

// the player page's screen, for coming back to it (never the wait screen: what ran then has ended)
export function remember(hash) {
  try { if (/^#\/(levels|level\/|options)/.test(hash || "")) sessionStorage.setItem(PLACE, hash); else sessionStorage.removeItem(PLACE); } catch (_) { /* no storage: PLAY opens the menu */ }
}
function place() {
  try { const h = sessionStorage.getItem(PLACE) || ""; return /^#\/(levels|level\/|options)/.test(h) ? h : ""; } catch (_) { return ""; }
}

export function modeSwitch(mode, { leave = null } = {}) {
  if (!document.getElementById("modeswitch-css")) {
    const s = document.createElement("style");
    s.id = "modeswitch-css"; s.textContent = CSS;
    document.head.append(s);
  }
  const nav = document.createElement("nav");
  nav.className = "modeswitch";
  nav.setAttribute("aria-label", "Play levels or edit them");
  const half = (key, text, href, title) => {
    const a = document.createElement("a");
    a.textContent = text; a.href = href; a.dataset.mode = key; a.dataset.title = title;
    if (key === mode) a.setAttribute("aria-current", "page");
    return a;
  };
  const play = half("play", "PLAY", "/play", mode === "play" ? "You are on the player page" : "Go to the player page: pick a level and put it in the game");
  const edit = half("edit", "EDIT", "/editor", mode === "edit" ? "You are in the editor" : "Go to the editor: make and change levels");
  const other = mode === "play" ? edit : play;
  let going = false;
  nav.addEventListener("click", async (e) => {
    const a = e.target.closest("a");
    if (!a) return;
    e.preventDefault();
    if (a !== other || why() || going) return;
    going = true;
    try {
      if (leave && !(await leave())) return;
      location.href = other === play ? `/play${place()}` : "/editor";
    } catch (_) { /* leave() said why */ } finally { going = false; }
  });
  onBusy((w) => {
    for (const a of [play, edit]) a.title = a.dataset.title;
    if (w) { other.setAttribute("aria-disabled", "true"); other.title = w; } else other.removeAttribute("aria-disabled");
  });
  nav.append(play, edit);
  return nav;
}
