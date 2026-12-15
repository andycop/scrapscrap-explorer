// SPDX-License-Identifier: GPL-3.0-or-later
// Open a level from the site: the "From the level site" part of the Open window (Open from link, Visit the site, Look
// this level up on the site), the site's lines in the import window, and the /site/open page (an Open in editor link
// on the site), which asks before fetching anything.
// Everything the site sends (title, maker, notes, messages) is set as text, never as HTML.
import { api } from "./api.js";
import { el, modal } from "./ui.js";

const SLUG_RE = /^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$/;
const NUMBER_RE = /^[1-9][0-9]{0,8}$/;
export const BAD_LINK = "This link does not name a level on the site.";

const siteHost = (url) => { try { return new URL(url).host; } catch (_) { return url || "the site"; } };
const link = (href, text) => el("a", { href, target: "_blank", rel: "noopener noreferrer", style: "color:var(--accent)" }, text);
const COUNT_NAMES = [["pieces", "scrap pieces"], ["added_cranes", "added cranes"], ["moved_objects", "moved objects"], ["roads", "roads"], ["unplaced_objects", "unplaced objects"]];

// The site's lines for the import window: title, maker, version, licence and the counts the maker's editor stated.
// Counts of 0 are left out (the site gives 0 for a count the file did not state).
export function siteRows(site) {
  const stated = COUNT_NAMES.filter(([k]) => site.stated_counts && site.stated_counts[k] > 0)
    .map(([k, w]) => `${Number(site.stated_counts[k]).toLocaleString()} ${w}`).join(", ");
  const version = `${site.number}${site.current_number && site.current_number !== site.number ? ` (the newest is ${site.current_number})` : ""}`;
  const rows = [["Title", site.title], ["Maker", site.maker || "(not given)"], ["Version", version], ["Licence", site.licence || "(not given)"]];
  if (stated) rows.push(["Stated", stated]);
  return el("div", {},
    el("p", {}, "From ", site.page_url ? link(site.page_url, siteHost(site.site_url)) : siteHost(site.site_url), ":"),
    el("div", { class: "kv" }, ...rows.flatMap(([k, v]) => [el("span", {}, k), el("span", {}, v)])),
    el("p", { class: "hint" }, "The file itself:"));
}

// The "From the level site" part of the Open window. level: the open level's name (or null). onFetched(reply): a level
// was fetched and checked; the caller closes the Open window and shows the import window. beforeLookup(): run before a
// look-up (saves unsaved changes, so the saved level is the one looked up). Errors stay in this window.
export function siteSection(level, onFetched, beforeLookup) {
  const input = el("input", { type: "text", placeholder: "Paste a level link from the site", "aria-label": "Level link from the site", style: "flex:1;min-width:0" });
  const err = el("p", { class: "err", role: "alert", hidden: true });
  const say = el("p", { class: "hint", hidden: true });
  const show = (p, msg) => { p.textContent = msg || ""; p.hidden = !msg; };
  let busy = false;
  const go = el("button", { type: "button", class: "btn" }, "Open from link");
  const visit = el("span", {});
  const lookupBox = el("div", {});
  const box = el("div", { class: "site-from" }, el("p", {}, el("b", {}, "From the level site")),
    el("div", { style: "display:flex;gap:8px;align-items:center" }, input, go), err, say,
    el("div", { style: "display:flex;gap:12px;align-items:center;margin-top:6px" }, visit), lookupBox);

  async function openLink() {
    if (busy) return;
    const text = input.value.trim();
    if (!text) { show(err, "Paste the link of a level page on the site first."); input.focus(); return; }
    busy = true; go.disabled = true; go.textContent = "Fetching..."; show(err, ""); show(say, "Asking the site. This can take a little while.");
    try {
      const r = await api.siteOpen({ link: text });
      if (input.isConnected) onFetched(r);
    } catch (e) { show(say, ""); show(err, e.message); input.focus(); input.select(); }
    busy = false; go.disabled = false; go.textContent = "Open from link"; show(say, "");
  }
  go.addEventListener("click", openLink);
  // Enter in the link field opens the link (the window's own Enter handler would close it).
  const enter = (e) => {
    if (!input.isConnected) { window.removeEventListener("keydown", enter, true); return; }
    if (e.key === "Enter" && e.target === input) { e.preventDefault(); e.stopPropagation(); openLink(); }
  };
  window.addEventListener("keydown", enter, true);

  api.siteStatus().then((st) => {
    if (st.visit_url) visit.replaceChildren(link(st.visit_url, "Visit the site"));
    if (!st.site_actions) {
      input.disabled = true; go.disabled = true;
      show(err, st.site_url_problem || (st.too_old ? "This editor is too old for the site. Get the new version from the site (Site button)." : "The site is not set up in this editor."));
    }
  }).catch(() => {});
  if (level) lookupPart(level, lookupBox, beforeLookup);
  return box;
}

// For the open level: where on the site it came from, or the button to look it up by its content hash.
async function lookupPart(level, box, beforeLookup) {
  let src;
  try { src = (await api.levelSource(level)).source; } catch (_) { return; }
  if (src) { box.replaceChildren(el("p", { class: "hint" }, `${level} came from the site: ${src.slug}, version ${src.number}.`)); return; }
  const err = el("p", { class: "err", role: "alert", hidden: true });
  const out = el("p", { hidden: true });
  const btn = el("button", { type: "button", class: "btn" }, "Look this level up on the site");
  btn.addEventListener("click", async () => {
    btn.disabled = true; err.hidden = true; out.hidden = true;
    try {
      if (beforeLookup) await beforeLookup();
      const r = await api.siteLookup(level);
      if (r.found) {
        out.className = "ok";
        out.replaceChildren(`Found: ${r.site.title}${r.site.maker ? ` by ${r.site.maker}` : ""}, version ${r.site.number}. The editor now knows where ${level} came from.`);
        btn.remove();
      } else {
        out.className = "hint";
        out.textContent = `${level} is not on the site as it is now. A level changed after it was downloaded is not found.`;
        btn.disabled = false;
      }
      out.hidden = false;
    } catch (e) { err.textContent = e.message; err.hidden = false; btn.disabled = false; }
  });
  box.replaceChildren(el("div", { style: "display:flex;gap:8px;align-items:center;margin-top:6px" }, btn,
    el("span", { class: "hint" }, `for ${level}, if you imported it from a file downloaded from the site`)), out, err);
}

// The /site/open page. Returns {slug, version} from the address, null if this is not /site/open, or {bad: true}.
export function siteOpenRequest() {
  if (location.pathname !== "/site/open") return null;
  const q = new URLSearchParams(location.search);
  const slugs = q.getAll("slug"), versions = q.getAll("version");
  if (slugs.length !== 1 || versions.length !== 1) return { bad: true };
  const slug = slugs[0], v = versions[0];
  if (!SLUG_RE.test(slug) || !(v === "current" || NUMBER_RE.test(v))) return { bad: true };
  return { slug, version: v === "current" ? "current" : Number(v) };
}

// Ask, then fetch, then the import window (importWindow(info, send, open, site, keys) from main.js). Returns the imported
// level's name, or null (nothing imported). Nothing is fetched before Fetch it, nothing written before Import.
// Any web page can open /site/open, so key presses alone never fetch or import: the question has no primary button
// and ignores Enter (the player clicks Fetch it), and the import window ignores Enter for a moment after it opens and
// a key held down from before. Cancel and Escape leave the question while the site is being asked.
export async function siteOpenPage(req, importWindow) {
  history.replaceState(null, "", "/");                 // a reload opens the editor, not this question again
  if (req.bad) { await finish(BAD_LINK); return null; }
  let st = null;
  try { st = await api.siteStatus(); } catch (_) { /* the fetch says why */ }
  const host = siteHost(st && st.site_url);
  const body = el("div", { class: "install-box" },
    el("p", {}, `Import this level from ${host}?`),
    el("div", { class: "kv" }, el("span", {}, "Level"), el("span", {}, req.slug), el("span", {}, "Version"), el("span", {}, String(req.version))),
    el("p", {}, "The editor will fetch it from the site and show its title, maker and preview before anything is imported."));
  const asking = el("p", { class: "hint", hidden: true }, "Asking the site. This can take a little while; Cancel stops waiting.");
  body.append(asking);
  let got = null;
  const v = await modal("Open a level from the site", body, [["Cancel", null], ["Fetch it", "fetch"]], { noEnter: true, leaveWhileBusy: true, check: async () => {
    asking.hidden = false;
    try { got = await api.siteOpen({ slug: req.slug, version: req.version }); } catch (e) { return e.message; }
    finally { asking.hidden = true; }
    return null;
  } });
  if (v !== "fetch" || !got) { await finish("Nothing was imported."); return null; }
  const name = await importWindow(got, (n) => api.siteImport(got.id, n), false, got.site, { enterAfter: 1500 });
  if (!name) { await finish("Nothing was imported."); return null; }
  return name;
}

async function finish(msg) {
  const body = el("div", { class: "install-box" }, el("p", {}, msg),
    el("p", { class: "hint" }, "You can close this tab, or open the editor here."));
  await modal("Open a level from the site", body, [["Open the editor here", "ok", true]]);
  location.replace("/");
}
