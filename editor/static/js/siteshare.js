// SPDX-License-Identifier: GPL-3.0-or-later
// The Share window: upload the open level to the level site as a draft. It first shows exactly what will be sent;
// nothing is uploaded before Share is pressed in the window. The editor's server keeps a record of an unfinished share,
// so opening Share again resumes it. Errors show in this window, which stays open with the choices kept.
// The window's buttons sit in its footer beside Close, so they are always in view; messages show at the top of the body.
// Enter does nothing here: only a press on Share or Send it again uploads.
// Everything the site sends (titles, names, messages) is set as text, never as HTML.
import { api } from "./api.js";
import { el, modal } from "./ui.js";

const POLL_LIMIT = 10 * 60 * 1000;        // look for at most 10 minutes, then "still checking, look again later"
const COUNT_NAMES = [["pieces", "scrap pieces"], ["added_cranes", "added cranes"], ["moved_objects", "moved objects"], ["roads", "roads"], ["unplaced_objects", "unplaced objects"]];
const when = (iso) => { const d = new Date(iso); return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(); };
const size = (n) => n >= 1 << 20 ? `${(n / (1 << 20)).toFixed(1)} MB` : `${Math.ceil(n / 1024)} KB`;
const onSite = (url, site) => typeof url === "string" && !!site && url.startsWith(site + "/");
const link = (href, text) => el("a", { href, target: "_blank", rel: "noopener noreferrer" }, text);
const statedText = (counts) => COUNT_NAMES.filter(([k]) => counts && counts[k] != null).map(([k, w]) => `${Number(counts[k]).toLocaleString()} ${w}`).join(", ");
// Category display names by slug, from the site's list when a draft was loaded in this page (a pending record holds
// only slugs; without a name the slug is shown).
const CATEGORY_NAMES = new Map();
const categoryText = (slugs) => slugs.map((s) => CATEGORY_NAMES.get(s) || s).join(", ");
const kv = (...rows) => el("div", { class: "kv" }, ...rows.flatMap(([k, v]) => [el("span", {}, k), el("span", {}, v)]));

// level: the open level's name. beforeShare(): saves unsaved changes first (the saved level is what is shared).
// Resolves "site" when the user asked for the Site window (the caller opens it), otherwise null.
export async function shareWindow(level, beforeShare) {
  const body = el("div", { class: "install-box site-box share-box" });
  const main = el("div", {});
  const err = el("p", { class: "err", role: "alert", hidden: true });
  const foot = el("span", { class: "share-foot" });       // this state's buttons, in the window's footer
  const toTop = () => { const sc = body.parentElement; if (sc) sc.scrollTop = 0; };
  const btn = (text, onclick, primary = false) => el("button", { type: "button", class: "btn" + (primary ? " primary" : ""), onclick }, text);
  const showErr = (msg) => {
    err.textContent = msg || ""; err.hidden = !msg;
    if (msg && /the Site window/.test(msg) && !foot.querySelector(".to-site")) {          // not paired, or no share scope
      const b = btn("Open the Site window", () => document.getElementById("modal").done("site"), true);
      b.classList.add("to-site"); foot.append(b);
    }
    if (msg) toTop();
  };
  body.append(err, main);
  let open = true, timer = null, draft = null, pollStart = 0, misses = 0;
  const stop = () => { if (timer) { clearTimeout(timer); timer = null; } };
  // show(nodes, buttons): this state's body and footer buttons (primary last, nearest the corner), from the top
  const show = (nodes, buttons = []) => { main.replaceChildren(...nodes.filter(Boolean)); foot.replaceChildren(...buttons.filter(Boolean)); toTop(); };

  // ---- loading: save, then ask the editor's server what would be sent (or the unfinished share).
  // save: false on the paths that only look again (after a failed check, "Look again"): only a Share press saves.
  async function load(save = true) {
    stop(); draft = null; showErr("");
    show([el("p", { class: "hint" }, "Getting the level ready. Nothing is sent yet.")]);
    try { if (save === true && beforeShare) await beforeShare(); }
    catch (e) { show([], [btn("Try again", load)]); showErr(`The level could not be saved, so it was not shared (${e.message}).`); return; }
    let r;
    try { r = await api.sharePrepare(level); }
    catch (e) { show([], [btn("Try again", load)]); showErr(e.message); return; }
    if (r.pending) pendingView(r.pending);
    else { draft = r.draft; draftView(); }
  }

  // ---- what will be sent, with the choices
  function draftView() {
    const d = draft;
    const stated = statedText(d.counts);
    if (d.chosenUpdate === undefined) d.chosenUpdate = !!d.update;   // a level of yours on the site: a new version of it unless you pick New level
    const asNew = el("input", { type: "radio", name: "share-as", value: "new", checked: !d.chosenUpdate });
    const asUpd = d.update ? el("input", { type: "radio", name: "share-as", value: "update", checked: !!d.chosenUpdate }) : null;
    const remix = el("p", { class: "hint" }, d.remix_line ? `${d.remix_line}. This line is always sent with a new level made from a level on the site.` : "");
    const showRemix = () => { remix.hidden = !d.remix_line || (asUpd && asUpd.checked); d.chosenUpdate = !!(asUpd && asUpd.checked); };
    asNew.addEventListener("change", showRemix);
    if (asUpd) asUpd.addEventListener("change", showRemix);
    for (const c of d.categories) if (c && typeof c.slug === "string" && typeof c.name === "string") CATEGORY_NAMES.set(c.slug, c.name);
    const picked = new Set(d.chosen || []);
    const boxes = d.categories.map((c) => {
      const b = el("input", { type: "checkbox", value: c.slug, checked: picked.has(c.slug) });
      b.addEventListener("change", () => { if (b.checked) picked.add(c.slug); else picked.delete(c.slug); d.chosen = [...picked]; limit(); });
      return [b, el("label", { class: "site-auto" }, b, " ", c.name)];
    });
    const limit = () => { for (const [b] of boxes) b.disabled = !b.checked && picked.size >= d.max_categories; };
    limit();
    const send = btn("Share", () => runConfirm(send), true);
    show([
      el("img", { src: d.preview, alt: "Preview of the level", style: "width:100%;max-width:420px;display:block;margin:0 auto 8px;border-radius:4px" }),
      el("p", {}, "This is what the editor will send to ", d.site_url, ":"),
      kv(["Level", d.name], ["File", `${size(d.size_bytes)}, world file format ${d.format}, no game files`],
        ["Stated", stated || "(none)"], ["Author", "left empty: the site shows your name"], ["Shared as", d.display_name],
        ["Also in the file", "the marks of the game version the level was made on (only for a game version the editor knows) and the editor's version (also sent with the request). No times, no author."]),
      d.notes ? el("p", { style: "white-space:pre-wrap;max-height:120px;overflow:auto" }, d.notes) : el("p", { class: "hint" }, "No notes. You can add them on the site."),
      el("p", {}, el("b", {}, "Share as")),
      el("label", { class: "site-auto" }, asNew, " New level"),
      asUpd ? el("label", { class: "site-auto" }, asUpd, ` New version of ${d.update.title}`) : null,
      remix,
      d.categories.length ? el("p", {}, el("b", {}, "Categories"), ` (up to ${d.max_categories}, optional: you can also pick them on the site)`) : null,
      ...boxes.map(([, l]) => l),
      el("p", {}, `Licence: CC BY 4.0${d.licence.name && d.licence.name !== "CC BY 4.0" ? ` (${d.licence.name})` : ""}.`, d.licence.statement ? ` ${d.licence.statement}` : ""),
      el("p", { class: "hint" }, "A new level goes on the site as a draft, which you publish there."),
    ], [send]);
    showRemix();
  }

  async function runConfirm(send) {
    if (!draft) return;
    send.disabled = true; send.textContent = "Sending..."; showErr("");
    for (const i of main.querySelectorAll("input")) i.disabled = true;
    let r;
    try { r = await api.shareConfirm({ id: draft.id, categories: draft.chosen || [], update: !!draft.chosenUpdate }); }
    catch (e) {
      if (!open) return;
      if (e.data && e.data.code === "draft_gone") { show([], [btn("Share again", load)]); showErr(e.message); return; }
      if (e.data && e.data.pending) { const site = draft.site_url; draft = null; pendingView(e.data.pending); showErr(e.message); errLink(e.data, site); return; }
      draftView(); showErr(e.message); errLink(e.data);
      return;
    }
    if (open) { pollStart = Date.now(); misses = 0; outcome(r); }
  }

  function errLink(data, site = draft ? draft.site_url : "") {
    if (data && onSite(data.page_url, site)) err.append(" ", link(data.page_url, "Open its page"));
  }

  // ---- an unfinished share (opened again later, or the site did not answer)
  function pendingView(p, note = "") {
    if (p.unreadable || p.other_level) { show([el("p", { class: "warn" }, p.message)], [btn("Discard", runDiscard, true)]); return; }
    const what = p.update_of ? `a new version of ${p.update_title || p.update_of}` : "a new level";
    if (p.sending) {
      show([el("p", {}, `A share of ${p.level} is still being sent. Wait for the site's answer, then look again.`)],
        [btn("Look again", () => load(false), true)]);
      return;
    }
    const go = btn(p.sent ? "Look again" : "Send it again", () => runCheck(go, !p.sent), true);
    show([
      note && note !== p.message ? el("p", { class: "warn" }, note) : null,
      p.changed ? el("p", { class: "warn" }, p.message) : null,
      el("p", {}, `A share of ${p.level} as ${what}, started ${when(p.started)}, has not finished.`),
      el("p", { class: "hint" }, p.sent
        ? "The site has the file. Look again to see whether it is ready."
        : `The editor sends the same file again (${size(p.size_bytes)}, the level as it was then). The site does not make a second copy if the first one arrived.`),
      el("img", { src: p.preview, alt: "Preview of the level", style: "width:100%;max-width:420px;display:block;margin:0 auto 8px;border-radius:4px" }),
      kv(["Level", p.name], ["File", `${size(p.size_bytes)}, world file format ${p.format}, no game files`], ["Stated", statedText(p.counts) || "(none)"]),
      p.notes ? el("p", { style: "white-space:pre-wrap;max-height:120px;overflow:auto" }, p.notes) : el("p", { class: "hint" }, "No notes."),
      p.remix_line ? el("p", { class: "hint" }, p.remix_line) : null,
      p.categories.length ? el("p", { class: "hint" }, `Categories: ${categoryText(p.categories)}`) : null,
      el("p", { class: "hint" }, "Discard forgets it here. Press Share again afterwards to share the level as it is now."),
    ], [btn("Discard", runDiscard), go]);
  }

  // resend: true only from the Send it again button; a look (and every timer) never uploads
  async function runCheck(go, resend = false) {
    if (go) { go.disabled = true; go.textContent = "Asking the site..."; }
    showErr("");
    pollStart = Date.now(); misses = 0;
    await look(resend === true);
  }

  async function look(resend = false) {
    stop();
    let r;
    try { r = await api.shareCheck(level, resend === true); }
    catch (e) {
      if (!open) return;
      if (e.data && e.data.pending) { pendingView(e.data.pending); showErr(e.message); errLink(e.data, e.data.pending.site_url); return; }
      await load(false); showErr(e.message); return;
    }
    if (open) outcome(r);
  }

  async function runDiscard() {
    stop(); showErr("");
    try { await api.shareDiscard(level); } catch (e) { showErr(`Not discarded: ${e.message}`); return; }
    await load();
  }

  // ---- what the site said
  function outcome(r) {
    stop();
    if (r.state === "none" || r.state === "gone") { show([el("p", { class: "warn" }, r.message)], [btn("Share again", load, true)]); return; }
    if (r.state === "not_answering") {
      misses += 1;
      if (r.pending && r.pending.sent && Date.now() - pollStart < POLL_LIMIT) {       // checking, the site went quiet: back off
        show([el("p", { class: "warn" }, r.message), el("p", { class: "hint" }, "The editor keeps looking.")]);
        timer = setTimeout(() => look(), Math.min(5000 * 2 ** (misses - 1), 60000));
        return;
      }
      pendingView(r.pending, r.message);
      return;
    }
    if (r.state === "unsent" || r.state === "unreadable") { pendingView(r.pending, r.message); return; }
    misses = 0;
    if (r.state === "ready") {
      const parts = [el("p", { class: "ok" }, r.message)];
      if (r.already_shared) parts.push(el("p", { class: "hint" }, "You had already shared exactly this level, so nothing new was made."));
      for (const w of r.warnings || []) parts.push(el("p", { class: "warn" }, w));
      show(parts, [r.page_url ? el("a", { href: r.page_url, target: "_blank", rel: "noopener noreferrer", class: "btn primary" }, r.draft ? "Open the draft on the site" : "Open it on the site") : null]);
      return;
    }
    if (r.state === "refused") {
      show([el("p", { class: "err" }, r.message), el("ul", {}, ...(r.messages || []).map((m) => el("li", {}, m))),
        el("p", { class: "hint" }, "Change the level and press Share again.")]);
      return;
    }
    if (r.state === "failed") { show([el("p", { class: "err" }, r.message)], [btn("Share again", load, true)]); return; }
    // checking, or a state a newer site may add: look again after poll_after seconds, for at most 10 minutes
    if (Date.now() - pollStart >= POLL_LIMIT) {
      show([el("p", { class: "warn" }, "The site is still checking. Look again later: press Share on this level again.")],
        [btn("Look again", () => runCheck(null), true)]);
      return;
    }
    show([el("p", {}, r.message),
      r.note ? el("p", { class: "warn" }, r.note) : null,
      r.queue_position ? el("p", { class: "hint" }, `Place in the queue: ${r.queue_position}.`) : null,
      el("p", { class: "hint" }, "You can close this window; press Share on this level again to see how it went.")]);
    timer = setTimeout(() => look(), (r.poll_after || 5) * 1000);
  }

  // noEnter: Enter neither uploads nor closes the window (closing would lose the choices)
  const shown = modal(`Share ${level} on the site`, body, [["Close", null]], { noEnter: true });
  document.getElementById("modal-actions").append(foot);
  load();
  try { return await shown; }
  finally { open = false; stop(); }
}
