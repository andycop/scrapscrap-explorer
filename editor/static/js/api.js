// SPDX-License-Identifier: GPL-3.0-or-later
// Thin wrappers around the editor server API.

async function check(r) {
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`, data = null;
    try { data = await r.json(); if (data.error) msg = data.error; } catch (_) { /* not json */ }
    throw Object.assign(new Error(msg), { status: r.status, data });
  }
  return r;
}

export const api = {
  async json(url, opts) { return (await check(await fetch(url, opts))).json(); },
  async f32(url, opts) { return new Float32Array(await (await check(await fetch(url, opts))).arrayBuffer()); },
  meta() { return this.json("/api/base/meta"); },
  riders() { return this.json("/api/base/riders?counts=1"); },
  pieces() { return fetch("/api/base/pieces.bin").then((r) => { if (!r.ok) throw new Error(`building pieces: ${r.status}`); return r.arrayBuffer(); }); },
  baseGrid(name) { return this.f32(`/api/base/${name}.f32`); },
  levels() { return this.json("/api/levels"); },
  newLevel(name, blank = false) { return this.json("/api/levels", post(blank ? { name, blank: true } : { name })); },
  clearMap(name) { return this.json(`/api/levels/${enc(name)}/clear`, post({})); },
  clearUndoInfo(name) { return this.json(`/api/levels/${enc(name)}/clear/undo?t=${Date.now()}`); },
  undoClear(name) { return this.json(`/api/levels/${enc(name)}/clear/undo`, post({})); },
  contents(name) { return this.json(`/api/levels/${enc(name)}/contents?t=${Date.now()}`); },
  level(name) { return this.json(`/api/levels/${enc(name)}?t=${Date.now()}`); },
  grid(name, g) { return this.f32(`/api/levels/${enc(name)}/grid/${g}?t=${Date.now()}`); },
  async putGrid(name, g, arr) {
    await check(await fetch(`/api/levels/${enc(name)}/grid/${g}`, { method: "PUT", body: arr.buffer.slice(0), headers: { "Content-Type": "application/octet-stream" } }));
  },
  putLevel(name, doc) { return this.json(`/api/levels/${enc(name)}`, { method: "PUT", body: JSON.stringify(doc), headers: { "Content-Type": "application/json" } }); },
  // what the page has asked about the level and need not ask again (the level folder's prompts.json)
  prompts(name) { return this.json(`/api/levels/${enc(name)}/prompts?t=${Date.now()}`); },
  declineRestOffer(name) { return this.json(`/api/levels/${enc(name)}/prompts`, post({ rest_offer: "declined" })); },
  copy(name, to, overwrite = false) { return this.json(`/api/levels/${enc(name)}/copy`, post(overwrite ? { to, overwrite: true } : { to })); },
  generate(params) { return this.f32("/api/terrain/generate", post(params)); },
  // A build can take many minutes (the physics): the Build window follows it (buildProgress) and stops waiting
  // through signal only when the server no longer builds it or the user chooses to (the error then has aborted: true).
  async build(name, signal) {
    try { return await this.json(`/api/levels/${enc(name)}/build`, Object.assign(post({}), signal ? { signal } : {})); }
    catch (e) { if (e.name === "AbortError") throw Object.assign(new Error("stopped waiting for the build"), { aborted: true }); throw e; }
  },
  // The running build: step, estimate and time left (running: false when none runs).
  // Whether a build can run the physics here and now, and if not why and the next step (the server's physics_check)
  physics(signal) { return this.json(`/api/physics?t=${Date.now()}`, signal ? { signal } : undefined); },
  buildProgress(signal) { return this.json(`/api/build/progress?t=${Date.now()}`, signal ? { signal } : undefined); },
  // Cancel the running build of this level (the Build window's and the player page's Cancel): the server stops it at
  // its next safe point, and the build request then answers cancelled. Answers { cancelling, level }: cancelling
  // false when no build of this level runs (not started yet, or just finished).
  buildCancel(name) { return this.json("/api/build/cancel", post({ level: name })); },
  composed(name) { return this.f32(`/api/levels/${enc(name)}/composed.f32`); },
  composeExact(sculpt, level) {          // the exact ground, then how much it follows the sculpting (2 x N x N)
    return this.f32("/api/compose?follow=1", { method: "POST", body: new Blob([sculpt.buffer.slice(0), JSON.stringify(level)]), headers: { "Content-Type": "application/octet-stream" } });
  },
  reexport() { return this.json("/api/base/reexport", post({})); },
  migration(name) { return this.json(`/api/levels/${enc(name)}/migration`); },
  migrate(name, to) { return this.json(`/api/levels/${enc(name)}/migrate`, post({ to })); },
  gameSetup() { return this.json("/api/game/setup", post({})); },
  gameSetupJob() { return this.json("/api/game/setup/job"); },
  buildCliffs(name) { return this.json(`/api/levels/${enc(name)}/build/cliffs?t=${Date.now()}`); },
  installStatus(level) { return this.json(`/api/install/status${level ? `?level=${enc(level)}` : ""}`); },
  install(level) { return this.json("/api/install", post({ level })); },
  restore() { return this.json("/api/restore", post({})); },
  installJob() { return this.json("/api/install/job"); },
  startGame() { return this.json("/api/game/start", post({})); },
  async exportWorld(name, author) { return (await check(await fetch(`/api/levels/${enc(name)}/world`, post({ author })))).blob(); },
  inspectWorld(buf) { return this.json("/api/world/inspect", { method: "POST", body: buf, headers: { "Content-Type": "application/octet-stream" } }); },
  examples() { return this.json(`/api/examples?t=${Date.now()}`); },
  importExample(file) { return this.json("/api/examples/import", post({ file })); },
  siteStatus() { return this.json(`/api/site/status?t=${Date.now()}`); },
  siteCheck(force = false) { return this.json("/api/site/check", post({ force })); },
  siteSettings(settings) { return this.json("/api/site/settings", post(settings)); },
  importWorld(buf, name) { return this.json(`/api/world/import?name=${enc(name || "")}`, { method: "POST", body: buf, headers: { "Content-Type": "application/octet-stream" } }); },
  sitePair() { return this.json(`/api/site/pair?t=${Date.now()}`); },
  sitePairStart() { return this.json("/api/site/pair", post({})); },
  sitePairCancel() { return this.json("/api/site/pair", post({ cancel: true })); },
  siteUnpair() { return this.json("/api/site/unpair", post({})); },
  siteOpen(what) { return this.json("/api/site/open", post(what)); },
  siteImport(id, name) { return this.json("/api/site/import", post({ id, name })); },
  levelSource(name) { return this.json(`/api/levels/${enc(name)}/source?t=${Date.now()}`); },
  siteLookup(level) { return this.json("/api/site/lookup", post({ level })); },
  sharePrepare(level) { return this.json("/api/site/share/prepare", post({ level })); },
  shareConfirm(what) { return this.json("/api/site/share/confirm", post(what)); },
  shareCheck(level, resend = false) { return this.json("/api/site/share/check", post({ level, resend: resend === true })); },
  shareDiscard(level) { return this.json("/api/site/share/discard", post({ level })); },
  // the player page (play.html) and the first-start page's welcome level
  welcome() { return this.json(`/api/welcome?t=${Date.now()}`); },
  playLevels() { return this.json(`/api/play/levels?t=${Date.now()}`); },
  playLevel(name) { return this.json(`/api/play/levels/${enc(name)}?t=${Date.now()}`); },
  playExample(file) { return this.json(`/api/play/examples/${enc(file)}?t=${Date.now()}`); },
  playImport(file) { return this.json("/api/play/import", post({ file })); },
  playStart(level, build) { return this.json("/api/play/start", post({ level, build: build === true })); },
  playEdit(level) { return this.json("/api/play/edit", post({ level })); },
  playSiteLevels(cursor, again = false) {
    const q = new URLSearchParams({ t: String(Date.now()) });
    if (cursor) q.set("cursor", cursor);
    if (again) q.set("again", "1");
    return this.json(`/api/play/site/levels?${q}`);
  },
  playSiteLevel(slug, number) { return this.json(`/api/play/site/levels/${enc(slug)}/${enc(String(number))}?t=${Date.now()}`); },
  playSitePlay(slug, number) { return this.json("/api/play/site/play", post({ slug, number })); },
};

function post(body) { return { method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" } }; }
function enc(s) { return encodeURIComponent(s); }
