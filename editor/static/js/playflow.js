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
//
// hooks.beforeBuild(name): awaited before a build starts (the player page's disk rule); its errors are ignored.
import { api } from "./api.js";

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const buildReady = (b) => !!(b && b.installable && b.up_to_date);
const GAME_RUNNING = /game is running|game was started/i;

export function playFlow(ev, hooks = {}) {
  let running = false, lastPrepare = null;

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
    api.build(name).then((r) => { settled = { r }; }, (e) => { settled = { e }; });
    await sleep(300);
    await followBuild(name, () => settled);
    if (settled && settled.e && settled.e.status === 409 && !/this level/.test(settled.e.message)) {
      ev.problem("busy", settled.e.message, again);
      return false;
    }
    return builtOk(name, settled && settled.r, settled && settled.e);
  }

  async function followBuild(name, done) {
    for (;;) {
      let p = null;
      try { p = await api.buildProgress(); } catch (_) { /* the server is busy: ask again */ }
      const mine = p && p.running && p.level === name;
      if (mine) ev.step("build", p.fraction != null ? p.fraction : 0.02, [p.step, p.line].filter(Boolean).join("\n") || "Building...", p);
      if (!mine && (!done || done())) return;
      await sleep(1000);
    }
  }

  async function builtOk(name, r, e) {
    const b = (await api.installStatus(name)).build;
    if (buildReady(b)) return true;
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
      try { await followBuild(name, null); if (await builtOk(name, null, null)) await install(name); }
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

  return { run, resume, installAgain, get running() { return running; } };
}
