// SPDX-License-Identifier: GPL-3.0-or-later
// The "next steps" block shown wherever a level has just been put in the game (the first-start page, the player page
// and the editor's Install window): a line saying the level is in the game in place of the game's own map, then the
// steps, with the Start SCRAPSCRAP button beside step 1.
//
// The button asks the editor's server to ask Steam to start the game (POST /api/game/start, editor/gamestart.py). The
// page never opens a steam: address itself, and nothing here runs without a click. What comes back is said in the
// line under the steps, which keeps its height whatever it says, so the button and everything under the block stay
// where they are. If Steam is not found or the start fails, that line says so and how to start the game by hand.
//
//   nextSteps({ what, button, api })  -> the block's element
//     what     how the level is named in the first line ("The welcome level", "Level four-piles", "This level")
//     button   (text, onclick) => a <button>, in the page's own look (default: class "btn primary")
//     api      { startGame(), installStatus() } (default: ./api.js)
import { api as editorApi } from "./api.js";

export const TEXT = {
  before: "The button asks Steam to start SCRAPSCRAP on this computer.",
  asking: "Asking Steam to start the game...",
  asked: "Asked Steam to start the game.",
  running: "SCRAPSCRAP is already running. Go to its window and start a new game there.",
  busy: "An install or restore is still running. Wait until it has finished, then press the button again.",
  no_steam: "The editor did not find Steam on this computer, so it could not start the game. Start SCRAPSCRAP from Steam yourself.",
  failed: "The game could not be started from here. Start SCRAPSCRAP from Steam yourself.",
  off: "Starting the game from here is switched off in this editor. Start SCRAPSCRAP from Steam yourself.",
  server: "The editor did not answer, so the game was not started. Start SCRAPSCRAP from Steam yourself, or press the button again.",
};
const BAD = new Set(["no_steam", "failed", "off", "server", "busy"]);

const CSS = `
.nextsteps { text-align: left; }
.nextsteps .ns-head { margin: 0 0 6px; }
.nextsteps ol.ns-steps { margin: 0; padding-left: 24px; align-self: stretch; }
.nextsteps ol.ns-steps li { margin: 4px 0; }
.nextsteps .ns-row { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 14px; }
.nextsteps .ns-row button { flex: none; white-space: nowrap; }
.nextsteps .ns-note { margin: 6px 0 0; min-height: 3.2em; line-height: 1.6; font-size: 0.92em; overflow-wrap: anywhere; }
`;
function style() {
  if (document.getElementById("nextsteps-css")) return;
  const s = document.createElement("style");
  s.id = "nextsteps-css"; s.textContent = CSS;
  document.head.append(s);
}

function node(tag, cls, ...kids) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  n.append(...kids);
  return n;
}

export function nextSteps({ what = "The level", button = null, api = editorApi } = {}) {
  style();
  const note = node("p", "ns-note hint", TEXT.before);
  note.setAttribute("aria-live", "polite");
  let asking = false, touched = false;
  const say = (state, detail) => {
    note.textContent = TEXT[state] || TEXT.failed;
    note.dataset.state = state;
    note.classList.toggle("err", BAD.has(state));
    note.classList.toggle("ok", state === "asked");
    note.title = detail || "";
  };
  const click = async () => {
    if (asking) return;
    asking = true; touched = true;
    btn.setAttribute("aria-disabled", "true");            // not "disabled": the button keeps the focus and its look
    say("asking");
    try {
      const r = await api.startGame();
      say(TEXT[r.state] ? r.state : "failed", r.detail);
    } catch (e) { say("server", e && e.message); }
    asking = false;
    btn.removeAttribute("aria-disabled");
  };
  const btn = button ? button("Start SCRAPSCRAP", click) : node("button", "btn primary", "Start SCRAPSCRAP");
  if (!button) btn.addEventListener("click", click);
  btn.type = "button";
  btn.classList.add("ns-start");
  const box = node("div", "nextsteps",
    node("p", "ns-head", `${what} is now in SCRAPSCRAP, in place of the game's own map. To play it:`),
    node("ol", "ns-steps",
      node("li", "", node("div", "ns-row", node("span", "", "Start the game."), btn)),
      node("li", "", "In the game, start a new game.")),
    note);
  // said at once when the game already runs (nothing is started, and a click would say the same)
  Promise.resolve().then(() => api.installStatus()).then((st) => { if (st && st.running && !touched) say("running"); }, () => {});
  return box;
}
