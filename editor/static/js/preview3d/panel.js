// SPDX-License-Identifier: GPL-3.0-or-later
// The 3D preview's panel: what the side column shows while the view is open, in the place of the map's tabs. From
// the top: whose picture this is, a small map of the level (north up) with where the camera is and where it looks,
// a readout of the camera, the view's switches as buttons with their keys, and the list of the view's controls.
// The small map is a picture to read, not a control: no click on it does anything. Nothing here writes to the level.
import { KIND_COLOR, miniImage, miniAt } from "./scene.js";

export const MINI = 180;           // the small map's side, in CSS pixels (the editor's choice)
const VIEW = "#4fd1c5", PALE = "#f6efdd", DARK = "#0c0c0c";

// el: the page's element maker (ui.js). TEXT: the view's words (preview3d.js), the one source of the keys' names.
// act: { pile(), riders(), north(), reset() }, what the switches do.
export function makePanel(el, TEXT, act) {
  const val = {}, sw = {};
  const row = (k, name) => [el("span", {}, name), (val[k] = el("span", {}, ""))];
  const mini = el("canvas", { class: "p3d-mini", width: MINI, height: MINI, role: "img", "aria-label": TEXT.miniName });
  const selRow = el("div", { class: "kv p3d-sel", hidden: true }, ...row("sel", TEXT.read.sel));
  const read = el("div", { class: "kv p3d-readout", "aria-hidden": "true" }, ...row("pos", TEXT.read.pos), ...row("above", TEXT.read.above), ...row("look", TEXT.read.look), ...row("speed", TEXT.read.speed));
  const say = el("div", { class: "p3d-say", role: "status" });
  const buttons = TEXT.switches.map((s) => (sw[s.id] = el("button", { type: "button", class: "btn p3d-sw", "data-sw": s.id, title: `${s.title} (${s.key})`, "aria-keyshortcuts": s.key,
    "aria-pressed": s.state ? "false" : null, onclick: () => act[s.id]() }, el("span", {}, s.label), el("b", { "aria-hidden": "true" }, s.key))));
  const keys = el("div", { class: "kv p3d-keys" }, ...TEXT.keys.flatMap(([k, what]) => [el("b", {}, k), el("span", {}, what)]));
  // the column's heading while the view shows, where the tabs' names were
  const head = el("div", { class: "p3d-head", hidden: true }, el("span", { class: "stab on" }, el("span", { class: "stab-t" }, TEXT.tag)));
  const box = el("section", { id: "p3d-panel", class: "tabpanel p3d-panel", "aria-label": TEXT.name, hidden: true },
    el("p", { class: "lead" }, TEXT.what),
    mini, selRow, read,
    el("div", { class: "sub" }, el("span", {}, TEXT.switchesTitle)), el("div", { class: "p3d-sws" }, ...buttons), say,
    el("div", { class: "sub" }, el("span", {}, TEXT.keysTitle)), keys);

  const put = (e, t) => { if (e.textContent !== t) e.textContent = t; };
  const n0 = (v) => (Number.isFinite(v) ? v.toFixed(0) : "-");
  let img = null, imgRev = -1, imgWorld = null;

  // the small map: the ground's picture (made again only when the ground shown changes), what is placed, the base's
  // ring, then the camera: a wedge where it looks, an arrow where W goes and a bar where D goes
  function drawMini(v) {
    const w = v.world, nav = v.nav, cam = nav.cam, d = Math.min(3, Math.max(1, Math.round(window.devicePixelRatio || 1))), W = MINI;
    if (mini.width !== W * d) { mini.width = mini.height = W * d; }
    if (!img || imgRev !== v.groundRev || imgWorld !== w) {
      img = document.createElement("canvas"); img.width = img.height = W;
      const g0 = img.getContext("2d"), im = g0.createImageData(W, W); im.data.set(miniImage(w, W)); g0.putImageData(im, 0, 0);
      imgRev = v.groundRev; imgWorld = w;
    }
    const g = mini.getContext("2d"), at = (x, z) => miniAt(w, W, x, z);
    g.setTransform(d, 0, 0, d, 0, 0); g.imageSmoothingEnabled = false; g.drawImage(img, 0, 0, W, W);
    for (const o of v.snap.objects) { const [x, y] = at(o.x, o.z), r = o.kind === "building" ? 1.5 : 2.5; g.fillStyle = KIND_COLOR[o.kind]; g.fillRect(x - r / 2, y - r / 2, r, r); }
    const b = v.snap.base, [bx, bz] = at(b.x, b.z);
    g.strokeStyle = KIND_COLOR.base; g.lineWidth = 1.5; g.beginPath(); g.arc(bx, bz, Math.max(3, b.r / w.N * W), 0, 7); g.stroke();
    const a = cam.yaw * Math.PI / 180, [px, pz] = at(cam.x, cam.z);
    g.fillStyle = "rgba(79,209,197,.38)"; g.beginPath(); g.moveTo(px, pz); g.arc(px, pz, 34, a - Math.PI / 2 - 0.5, a - Math.PI / 2 + 0.5); g.closePath(); g.fill();
    const [mf, mr] = nav.moveAxes(), wx = px + mf[0] * 24, wz = pz - mf[1] * 24, dx = px + mr[0] * 12, dz = pz - mr[1] * 12, ah = Math.atan2(-mf[1], mf[0]);
    for (const [col, lw] of [[DARK, 4], [PALE, 2]]) {
      g.strokeStyle = col; g.lineWidth = lw; g.beginPath(); g.moveTo(px, pz); g.lineTo(wx, wz); g.moveTo(px, pz); g.lineTo(dx, dz);
      g.moveTo(wx + Math.cos(ah + 2.6) * 7, wz + Math.sin(ah + 2.6) * 7); g.lineTo(wx, wz); g.lineTo(wx + Math.cos(ah - 2.6) * 7, wz + Math.sin(ah - 2.6) * 7); g.stroke();
    }
    const font = getComputedStyle(mini).fontFamily;
    g.font = "bold 10px " + font; g.textAlign = "center"; g.lineWidth = 3; g.strokeStyle = DARK; g.fillStyle = PALE;
    for (const [t, x, y] of [["W", px + mf[0] * 33, pz - mf[1] * 33 + 3.5], ["D", px + mr[0] * 20, pz - mr[1] * 20 + 3.5]]) { g.strokeText(t, x, y); g.fillText(t, x, y); }
    g.fillStyle = VIEW; g.strokeStyle = DARK; g.lineWidth = 1; g.beginPath(); g.arc(px, pz, 3.5, 0, 7); g.fill(); g.stroke();
    g.fillStyle = PALE; g.strokeStyle = DARK; g.lineWidth = 3; g.font = "bold 11px " + font;
    for (const [t, x, y] of [["N", W / 2, 12], ["S", W / 2, W - 5], ["W", 8, W / 2 + 4], ["E", W - 8, W / 2 + 4]]) { g.strokeText(t, x, y); g.fillText(t, x, y); }
    panel.cam = { x: px, y: pz, yaw: cam.yaw };       // where the camera was drawn, for the checks
  }

  const panel = {
    box, head, mini, cam: null,
    // i: the view's readout (viewer.js info()), v: the viewer
    update(i, v) {
      put(val.pos, `x ${n0(i.x)}, z ${n0(i.z)}`);
      put(val.above, Number.isFinite(i.above) ? `${n0(i.above)} m above the ground` : "off the map");
      put(val.look, `${String(i.heading).padStart(3, "0")} ${i.point}`);
      put(val.speed, `${n0(i.speed)} m/s${i.fast ? " (Shift)" : ""}`);
      put(say, i.note || "");
      for (const [id, on] of [["pile", i.pile], ["riders", i.riders], ["north", i.mode === "map"]]) if (sw[id].getAttribute("aria-pressed") !== String(!!on)) sw[id].setAttribute("aria-pressed", String(!!on));
      if (v && v.snap && v.world) drawMini(v);
    },
    // the name of what was selected on the map when the view opened (it is outlined in white), or nothing
    selected(name) { selRow.hidden = !name; put(val.sel, name || ""); },
    forget() { img = null; imgWorld = null; },
  };
  return panel;
}
