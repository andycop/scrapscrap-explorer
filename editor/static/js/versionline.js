// SPDX-License-Identifier: GPL-3.0-or-later
// The version line: which editor this is and what the check for a new version found. One module for the player page
// (its menu and OPTIONS), the editor's SITE menu and the site window, so the three cannot say different things.
//
// It reads version_line of GET /api/site/status (sitelink.version_line: state, editor_version, latest_version,
// message, download_page_url, retry_at_start) and never asks the site itself. The words for each state are here and
// nowhere else. Site text (the site's message, a version) is set as text, never as HTML.
//
// The check at start runs beside the editor, so a page can load before its answer is there (state "checking"). Then
// follow() asks the editor's server again after 1, 2, 4, 8, 16 and 32 seconds and stops at the first answer that is
// no longer "checking", or after the sixth try: a few single timeouts, no timer that runs for the session.

const TRIES = [1000, 2000, 4000, 8000, 16000, 32000];
const SWITCH_ON = "You can switch it on in the editor, in the Site menu's window for the level site.";

// What the line says: { state, text, link: { href, text } or null }. state "" (and no text) when the status holds no
// line, as from a server that did not answer.
export function lineOf(st) {
  const v = st && st.version_line;
  if (!v || !v.state) return { state: "", text: "", link: null };
  const me = `Editor ${v.editor_version}`;
  const link = v.download_page_url ? { href: v.download_page_url, text: "Get it from the site" } : null;
  switch (v.state) {
    case "too_old": return { state: v.state, text: v.message || "This editor is too old for the site.", link };
    case "update": return { state: v.state, text: v.latest_version ? `Editor ${v.latest_version} is available (you have ${v.editor_version}).`
      : `A newer editor is available (you have ${v.editor_version}).`, link };
    case "current": return { state: v.state, text: `${me}: up to date.`, link: null };
    case "checking": return { state: v.state, text: me, link: null };
    case "no_answer": return { state: v.state, text: `${me}. The level site did not answer the check for a new version.`
      + (v.retry_at_start ? " The editor asks again the next time it starts." : ""), link: null };
    case "not_sent": return { state: v.state, text: `${me}. The check for a new version was not sent.${v.message ? ` ${v.message}` : ""}`, link: null };
    case "off": return { state: v.state, text: `${me}. The check for a new version at start is switched off. ${SWITCH_ON}`, link: null };
    default: return { state: "not_checked", text: `${me}. No check for a new version has been made since the editor started.`, link: null };
  }
}

// The line's element: a paragraph a screen reader hears when its words change. Its place is the page's to reserve
// (the class "verline"), so painting it moves nothing.
export function versionLine(cls = "") {
  const p = document.createElement("p");
  p.className = `verline ${cls}`.trim();
  p.setAttribute("aria-live", "polite");
  return p;
}

// Put the status's line into the element (only when it differs, so a screen reader is not told the same twice).
export function paint(node, st) {
  const l = lineOf(st);
  const key = JSON.stringify(l);
  if (node.dataset.line === key) return l;
  node.dataset.line = key;
  node.dataset.state = l.state;
  const kids = [];
  if (l.text) { const s = document.createElement("span"); s.textContent = l.text; kids.push(s); }
  if (l.link) {
    const a = document.createElement("a");
    a.href = l.link.href; a.target = "_blank"; a.rel = "noopener noreferrer"; a.textContent = l.link.text;
    kids.push(" ", a);
  }
  node.replaceChildren(...kids);
  return l;
}

// While the status says the check at start is still asking, ask the editor's server again a few times (TRIES) and
// hand each new status to show(). ask: () => a promise of the status. alive: () => false once the page has moved on
// (nothing more is asked then). Returns at once; sets no repeating timer.
export function follow(st, ask, show, alive = () => true) {
  if (!st || !st.version_line || st.version_line.state !== "checking") return;
  let i = 0;
  const again = () => setTimeout(async () => {
    if (!alive()) return;
    let now = null;
    try { now = await ask(); } catch (_) { /* the editor's server did not answer: the next try asks again */ }
    if (!alive()) return;
    if (now && now.version_line && now.version_line.state !== "checking") { show(now); return; }
    if (++i < TRIES.length) again();
  }, TRIES[i]);
  again();
}
