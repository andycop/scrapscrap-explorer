// SPDX-License-Identifier: GPL-3.0-or-later
// Put a level in the game from a plain page: build it unless an up-to-date build is there, then install it, through the
// editor's usual routes (POST /api/levels/<name>/build followed with GET /api/build/progress, GET /api/install/status,
// POST /api/install followed with GET /api/install/job). Used by the first-start page (setup.html, "Try a level now")
// and the player page (play.html). The pages own every word; this module only reports what happens:
//
//   ev.step(stage, fraction, more, progress)   stage "check", "build", "install" or "wait" (another install or restore
//                                              runs); fraction 0..1 within the stage; more: the technical line for
//                                              "More detail"; progress: the build's GET /api/build/progress answer
//   ev.problem(kind, more, retry)              kind "busy" (another level is being built), "build" (the build failed),
//                                              "game" (the game is running), "install" (the install failed) or
//                                              "error"; retry() resumes at the right step (a refused install never
//                                              builds again unless the build is gone)
//   ev.done(message)                           the level is in the game
//   ev.cancelled(retry, finished, note)        the build stopped on cancel() (the page's Cancel): nothing in the game
//                                              changed, the level's last build is as it was; retry() builds again.
//                                              finished: the build had finished before it could be stopped; the flow
//                                              still stops there (nothing goes into the game after a Cancel), and
//                                              retry() puts that build in the game. note: "" or what the server adds
//                                              about the cancelled build (its work folder could not be removed, or
//                                              the files kept about the last build could not be put back), for the
//                                              page to show with it
//
// cancel(): cancels the build the flow follows now (the server stops it at its next safe point and its request
// answers cancelled); asked again while the server builds that level without having it. No question first: building
// again brings back all a build had done. Returns false when no build is being followed.
//
// hooks.beforeBuild(name): awaited before a build starts (the player page's disk rule); its errors are ignored.
import { api } from "./api.js";

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const buildReady = (b) => !!(b && b.installable && b.up_to_date);
const GAME_RUNNING = /game is running|game was started/i;

export function playFlow(ev, hooks = {}) {
  let running = false, lastPrepare = null, following = null, cancelAsked = false;

  // The whole run, from wherever it stands. prepare(): the page's own first step (an import, say); returns the level
  // name, or null when the page has shown something else instead.
  async function run(prepare) {
    if (running) return;
    running = true;
    lastPrepare = prepare;
    try {
      ev.step("check", 0.01, "Getting the level ready...");
      const name = await prepare();
      if (!name) return;
      const st = await api.installStatus(name);
      if (!buildReady(st.build) && !(await build(name))) return;
      await install(name);
    } catch (e) {
      ev.problem("error", e.message, () => run(prepare));
    } finally { running = false; }
  }

  const again = () => run(lastPrepare);

  // Build: started with the build route, followed with the progress route. Returns true when the build is installable.
  async function build(name) {
    if (hooks.beforeBuild) { try { await hooks.beforeBuild(name); } catch (_) { /* never stops the build */ } }
    let settled = null;
    following = name; cancelAsked = false;               // (a Cancel from here on is for this build)
    api.build(name).then((r) => { settled = { r }; }, (e) => { settled = { e }; });
    await sleep(300);
    await followBuild(name, () => settled);
    if (settled && settled.r && settled.r.cancelled) {
      ev.cancelled(again, false, cancelNote(settled.r));
      return false;
    }
    if (settled && settled.e && settled.e.status === 409 && !/this level/.test(settled.e.message)) {
      ev.problem("busy", settled.e.message, again);
      return false;
    }
    return builtOk(name, settled && settled.r, settled && settled.e, cancelAsked);
  }

  // Follows the build until the server no longer builds the level (and done() says its request answered). Returns
  // { stopping, cancelled }: whether the server last said the build was being cancelled, and whether it then says
  // that this level's build, the last one it ran, was cancelled (the progress answer's last; null when it does not say).
  async function followBuild(name, done) {
    following = name;
    let stopping = false;
    try {
      for (;;) {
        let p = null;
        try { p = await api.buildProgress(); } catch (_) { /* the server is busy: ask again */ }
        const mine = p && p.running && p.level === name;
        if (mine) stopping = !!p.cancelling;
        if (mine && cancelAsked && !p.cancelling) api.buildCancel(name).catch(() => { /* asked again next time */ });
        if (mine) ev.step("build", p.fraction != null ? p.fraction : 0.02, [p.step, p.line].filter(Boolean).join("\n") || "Building...", p);
        if (!mine && (!done || done())) {
          const last = p && !p.running && p.last && p.last.level === name ? p.last : null;
          return { stopping, cancelled: last ? !!last.cancelled : null };
        }
        await sleep(1000);
      }
    } finally { following = null; }
  }

  async function cancel() {
    if (!following) return false;
    cancelAsked = true;
    try { await api.buildCancel(following); } catch (_) { /* asked again while following */ }
    return true;
  }

  // What the server adds to a cancelled build's answer, as one text for the page ("" when nothing).
  const cancelNote = (r) => [r.restore_problem, r.leftover ? `The build's work folder could not be removed and is still there: ${r.leftover}. The next build of this level removes it.` : null].filter(Boolean).join(" ");

  // stopped: a Cancel was asked for while the build ran (here, or seen on the server after a reload). The flow then
  // stops after the build even when it had finished first.
  async function builtOk(name, r, e, stopped = false) {
    const b = (await api.installStatus(name)).build;
    if (buildReady(b) && stopped) { ev.cancelled(again, true, ""); return false; }
    if (buildReady(b)) return true;
    if (stopped) { ev.cancelled(again, false, ""); return false; }
    const fails = (r && r.fails) || (b && b.fails) || [];
    ev.problem("build", fails.length ? fails.join("\n") : (r && (r.message || r.error)) || (e && e.message) || "The build did not finish.", again);
    return false;
  }

  // Install: refused while the game runs (asked first, and the install job says so too).
  async function install(name) {
    ev.step("install", 0, "Checking the game...");
    const st = await api.installStatus(name);
    if (st.running) return ev.problem("game", "", () => installAgain(name));
    if (!buildReady(st.build)) { if (!(await build(name))) return; return install(name); }
    try { await api.install(name); } catch (e) { return installFailed(name, e.message); }
    return followInstall(name);
  }

  async function followInstall(name) {
    for (;;) {
      let j = null;
      try { j = (await api.installJob()).job; } catch (_) { /* ask again */ }
      if (j && j.label === `level ${name}`) {
        if (j.state === "done") return ev.done(j.message);
        if (j.state !== "running") return installFailed(name, j.message);
        ev.step("install", j.total ? j.done / j.total : 0.05, `${j.phase}...`);
      } else if (j && j.state === "running") {
        ev.step("wait", 0, `${j.label}: ${j.phase}...`);
      } else return installFailed(name, "The install did not start.");
      await sleep(500);
    }
  }

  // Try again after a refused or failed install: starts at the install.
  async function installAgain(name) {
    if (running) return;
    running = true;
    try { await install(name); } catch (e) { installFailed(name, e.message); } finally { running = false; }
  }

  function installFailed(name, msg) {
    if (GAME_RUNNING.test(msg || "")) return ev.problem("game", msg, () => installAgain(name));
    return ev.problem("install", msg, () => installAgain(name));
  }

  // After a reload: the build or install of this level that is running, or how its last install ended. Returns true
  // when it picked something up, false when nothing of this level runs or ran (the page shows its usual screen).
  async function resume(name, prepare) {
    if (!name) return false;
    let p = null, j = null;
    try { p = await api.buildProgress(); } catch (_) { /* treated as no build running */ }
    try { j = (await api.installJob()).job; } catch (_) { /* treated as no install */ }
    if (prepare) lastPrepare = prepare;
    if (p && p.running && p.level === name) {
      running = true;
      cancelAsked = false;
      try {
        // This page did not send the build's request, so it has no answer to read: the server's word on how the build
        // ended decides. Cancelled: said as cancelled, also when the level's build before it is ready and up to date
        // (which builtOk would take for this build having finished first).
        const end = await followBuild(name, null);
        if (end.cancelled === true) ev.cancelled(again, false, "");
        else if (await builtOk(name, null, null, end.stopping || cancelAsked)) await install(name);
      }
      catch (e) { installFailed(name, e.message); } finally { running = false; }
      return true;
    }
    if (j && j.label === `level ${name}`) {
      if (j.state === "done") { ev.done(j.message); return true; }
      if (j.state === "running") { running = true; try { await followInstall(name); } finally { running = false; } return true; }
      installFailed(name, j.message);
      return true;
    }
    return false;
  }

  return { run, resume, installAgain, cancel, get running() { return running; } };
}
