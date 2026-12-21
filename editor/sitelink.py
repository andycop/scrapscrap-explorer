# SPDX-License-Identifier: GPL-3.0-or-later
"""The editor's local side of the site link: the site window's status, the version check and its stored result.

The local server's routes /api/site/status, /api/site/check and /api/site/settings call this module. It makes no
network call of its own: the one site call here (GET info, the version check) goes through siteclient.Client, and
siteclient is only imported when a route or the start check needs it, so an editor that never uses the site never
loads it.

When this module contacts the site (the version check, GET info):
- when the player presses "Check now" in the site window (check(force=True));
- once at each start of the editor (at_start(), called by server.py), unless the player switched check_for_updates
  off or the environment variable SCRAPEDIT_NO_START_CHECK is set. On a first start the server calls at_start() only
  after the first-start page's set-up has finished, so nothing is sent before that page has said so.
There is no timer here and no repeated check: a running editor asks again only when the player uses the site (the
other site modules call the client's info() themselves, which keeps the answer in memory for up to 24 hours).

What is stored (site-check.json, in the same per-user folder as the pairing, sitetoken.default_dir()):
  check_for_updates  the setting, written only once the player has chosen it in the site window. Not in the file
                     (or no file): the default, START_CHECK_DEFAULT (on). A value written by an earlier version of
                     the editor is kept as it is: those versions wrote false whenever they stored a check, so a
                     false there may be the player's choice and is respected.
  last_check         the last attempt: site_url, at (UTC), auto (True for the start check), result (ok, not_answering,
                     site_error, too_old, refused) and message
  version            the last answer of the site about this editor: site_url, at, status (current, update_available,
                     too_old), message, latest_version, download_page_url
The same folder holds site-first-check.json, the date of the last answered check (firstcheck.py), from which GET info
says whether a check is the first of the day, week and month.
Nothing here is secret: the pairing token never passes through this module (status() uses Pairing.public()).
"""
import json
import os
import secrets
import sys
import threading
import time
from datetime import datetime, timezone

import release

STATE_FILE = "site-check.json"
STATE_FORMAT = 1
CHECK_EVERY = 24 * 3600            # how long a stored answer is given again by a check that is not forced
START_CHECK_DEFAULT = True         # the editor's choice: the check at start is on until the player switches it off
OFF_ENV = "SCRAPEDIT_NO_START_CHECK"   # set (any value): no check at start, whatever the setting (tests, a managed PC)
STATUSES = ("current", "update_available", "too_old")
RESULTS = ("ok", "not_answering", "site_error", "too_old", "refused")

_lock = threading.RLock()          # the client in memory; state file writes
_check_lock = threading.Lock()     # one check at a time
_mem = {"client": None, "started": False, "start": "", "run": ""}
# started: at_start() has run in this process. start: what it did, "" (not asked for yet), "off" (the setting was
# off), "none" (no check for another reason: OFF_ENV, or the state could not be read), "running", "done". run: the
# result of the last check that finished in this process (one of RESULTS), "" while there was none. Both are only for
# the version line (version_line()): they are never stored, so a line never passes off an earlier run's check as
# this run's.


def now():
    """Seconds since the epoch (tests replace this to move the clock)."""
    return time.time()


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _epoch(s):
    try:
        return datetime.strptime(str(s), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def _fresh(at):
    """True when a stored time is less than CHECK_EVERY ago (a time far in the future, after the clock was put back
    a long way, counts as old)."""
    t = _epoch(at)
    return t is not None and abs(now() - t) < CHECK_EVERY


# ---------------------------------------------------------------- the stored state

def state_dir():
    import sitetoken                   # no network module: only for the per-user folder of the pairing
    return sitetoken.default_dir()


def state_file():
    return state_dir() / STATE_FILE


def load_state():
    """The stored state, with defaults for anything missing or not usable. Never raises."""
    st = {"check_for_updates": START_CHECK_DEFAULT, "check_chosen": False, "last_check": None, "version": None}
    try:
        d = json.loads(state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return st
    if not isinstance(d, dict) or d.get("format") != STATE_FORMAT:
        return st
    if isinstance(d.get("check_for_updates"), bool):     # stored: the player's choice (see the module's text)
        st["check_for_updates"], st["check_chosen"] = d["check_for_updates"], True
    lc, v = d.get("last_check"), d.get("version")
    if isinstance(lc, dict) and isinstance(lc.get("site_url"), str) and _epoch(lc.get("at")) is not None \
            and lc.get("result") in RESULTS:
        st["last_check"] = {"site_url": lc["site_url"], "at": lc["at"], "auto": lc.get("auto") is True,
                            "result": lc["result"], "message": _text(lc.get("message"))}
    if isinstance(v, dict) and isinstance(v.get("site_url"), str) and _epoch(v.get("at")) is not None \
            and v.get("status") in STATUSES:
        st["version"] = {"site_url": v["site_url"], "at": v["at"], "status": v["status"],
                         "message": _text(v.get("message")), "latest_version": _text(v.get("latest_version"), 20),
                         "download_page_url": _text(v.get("download_page_url"))}
    return st


def save_state(st):
    """Write the state atomically (a temporary file renamed over the old one). Raises OSError if the disk refuses."""
    folder = state_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    data = dict(format=STATE_FORMAT)
    if st.get("check_chosen"):                           # never the default: only what the player chose
        data["check_for_updates"] = bool(st.get("check_for_updates"))
    data.update(last_check=st.get("last_check"), version=st.get("version"))
    tmp = folder / f".{STATE_FILE}.{secrets.token_hex(6)}.tmp"
    try:
        tmp.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, folder / STATE_FILE)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def _text(v, limit=300):
    """Site text as one plain line (siteclient.plain); a stored value read back is only cut to length, so reading the
    state at start does not load the site client. The page shows these with textContent, never as HTML."""
    if not isinstance(v, str):
        return ""
    if "siteclient" not in sys.modules:
        return v[:limit]
    return sys.modules["siteclient"].plain(v, limit)


# ---------------------------------------------------------------- the client

def client():
    """The one site client of this editor (made on first use, for the site_url in config.json)."""
    with _lock:
        if _mem["client"] is None:
            import siteclient
            _mem["client"] = siteclient.Client()
        return _mem["client"]


def forget():
    """Drop the client held in memory and forget that the start check ran (as a restart of the editor would). For
    tests."""
    with _lock:
        _mem["client"] = None
        _mem["started"] = False
        _mem["start"] = _mem["run"] = ""


def _site_link(url, origin):
    """url if it is an https (or test-site) address on the configured site, else the site's own address: the page
    only ever links to the site the player configured."""
    if origin and isinstance(url, str) and (url == origin or url.startswith(origin + "/")) \
            and not any(c.isspace() for c in url) and len(url) <= 300:
        return url
    return origin + "/" if origin else ""


# ---------------------------------------------------------------- status and check

def status(editor_address):
    """What the site window shows. Never the token, never the token id. editor_address: the editor's own address as
    the page sees it ("http://127.0.0.1:8765"), for the Visit the site link."""
    from urllib.parse import quote
    c = client()
    origin = c.origin or ""
    st = load_state()
    p = c.pairing() if origin else None
    pub = p.public() if p is not None else {}
    v = st["version"] if st["version"] and st["version"]["site_url"] == origin else None
    lc = st["last_check"] if st["last_check"] and st["last_check"]["site_url"] == origin else None
    too_old = bool(c.too_old or (v and v["status"] == "too_old"))
    out = {
        "ok": True,
        "editor_version": release.RELEASE,
        "site_url": origin,
        "site_url_problem": c.bad_site_url or "",
        "visit_url": f"{origin}/?editor={quote(editor_address, safe='')}" if origin else "",
        "paired": p is not None,
        "display_name": pub.get("display_name"),
        "scopes": pub.get("scopes", []),
        "paired_at": pub.get("paired_at"),
        "too_old": too_old,
        "site_actions": bool(origin) and not too_old,
        "check_for_updates": st["check_for_updates"],
        "last_check": dict(lc) if lc else None,
        "version": None,
    }
    if v:
        out["version"] = dict(v, download_page_url=_site_link(v["download_page_url"], origin))
    out["version_line"] = version_line(st, out["version"], lc, too_old)
    return out


def version_line(st, v, lc, too_old):
    """What the one version line of the pages says (static/js/versionline.js has the words; the player page's menu
    and OPTIONS, the editor's SITE menu and the site window all show this, so they cannot disagree). st: the stored
    state; v, lc: its version and last_check for the configured site (or None); too_old: as in status(). No site
    call. state is one of:
      too_old      the site said this editor is too old for it (stored, so also from an earlier run: the site's
                   features are off until a later answer says otherwise)
      checking     the check at start of this run is asking the site now
      update       the site said a newer editor exists: in this run, or in an earlier one and the version it named is
                   not this editor's (so an editor updated since then does not offer itself)
      current      a check of this run was answered: this editor is the latest
      no_answer    the last check of this run got no usable answer from the site
      not_sent     the last check of this run was refused by this editor before it reached the site (message says why)
      off          no check in this run, and the check at start is switched off in the site window
      not_checked  no check in this run for another reason (OFF_ENV, switched on only after the start, a first start
                   not finished, an editor that was not launched)
    retry_at_start: the next start will check again (the setting is on and OFF_ENV is not set)."""
    with _lock:
        start, run = _mem["start"], _mem["run"]
    line = {"state": "not_checked", "editor_version": release.RELEASE, "latest_version": "", "message": "",
            "download_page_url": "",
            "retry_at_start": bool(st["check_for_updates"]) and not os.environ.get(OFF_ENV)}
    if v:
        line["download_page_url"] = v["download_page_url"]
    if too_old:
        line.update(state="too_old", message=v["message"] if v and v["status"] == "too_old" else "",
                    latest_version=v["latest_version"] if v else "")
    elif start == "running":
        line["state"] = "checking"
    elif v and v["status"] == "update_available" and (run == "ok" or v["latest_version"] not in ("", release.RELEASE)):
        line.update(state="update", latest_version=v["latest_version"])
    elif run == "ok":
        line["state"] = "current"
    elif run == "refused":
        line.update(state="not_sent", message=lc["message"] if lc and lc["result"] == "refused" else "")
    elif run:
        line["state"] = "no_answer"
    elif start == "off" and not st["check_for_updates"]:
        line["state"] = "off"
    return line


def check(force=False, auto=False):
    """The version check: GET info through the site client. Without force, an answer of the site less than
    CHECK_EVERY old (stored, so also across restarts) is given again without a call, marked cached. Returns
    (result, version) where result is the stored last_check (or the cached one) and version the site's answer about
    this editor (None if it has never answered). A check while another one is asking the site is not queued behind it:
    it answers at once that the editor is already asking (result "busy", nothing stored)."""
    if _check_lock.locked():
        return {"site_url": client().origin or "", "at": _iso(now()), "auto": bool(auto), "result": "busy",
                "message": "The editor is already asking the site. Wait a moment and try again.", "cached": False}, None
    with _check_lock:
        c = client()
        origin = c.origin or ""
        st = load_state()
        v = st["version"] if st["version"] and st["version"]["site_url"] == origin else None
        if not force and v and _fresh(v["at"]):
            lc = st["last_check"] if st["last_check"] and st["last_check"]["site_url"] == origin else None
            return dict(lc or {}, cached=True), v
        t = now()
        if auto:                                         # the attempt is on record even if the editor is closed during it
            _store(last_check={"site_url": origin, "at": _iso(t), "auto": True, "result": "not_answering",
                               "message": ""})
        r = c.info(force=True)
        kind = getattr(r, "kind", "not_answering")
        result = {"site_url": origin, "at": _iso(t), "auto": bool(auto),
                  "result": kind if kind in RESULTS else "not_answering", "message": _text(r.message)}
        new = {"last_check": result}
        if r.ok:
            ed = r.data["editor"]
            stat = ed["status"] if ed["status"] in STATUSES else "current"   # contract 2.1: an unknown value is current
            v = new["version"] = {"site_url": origin, "at": _iso(t), "status": stat, "message": _text(ed["message"]),
                                  "latest_version": _text(ed.get("latest_version"), 20),
                                  "download_page_url": _site_link(ed.get("download_page_url"), origin)}
            result["message"] = ""
        elif kind == "too_old":                          # 426 editor_too_old: the same as status too_old
            v = new["version"] = {"site_url": origin, "at": _iso(t), "status": "too_old", "message": _text(r.message),
                                  "latest_version": _text(getattr(r, "latest_version", ""), 20),
                                  "download_page_url": _site_link(getattr(r, "download_page_url", ""), origin)}
        with _lock:
            _mem["run"] = result["result"]               # for the version line: a check of this run has finished
        try:
            _store(**new)
        except OSError as e:
            result = dict(result, message=(result["message"] + " " if result["message"] else "")
                          + f"The result could not be stored in {state_dir()} ({e.strerror or type(e).__name__}).")
        return dict(result, cached=False), v


def _store(**fields):
    """Read the state, change these fields, write it back (one writer at a time)."""
    with _lock:
        st = load_state()
        st.update(fields)
        save_state(st)


def set_check_for_updates(on):
    """Store the check_for_updates setting. Makes no site call. Raises OSError if the disk refuses."""
    _store(check_for_updates=bool(on), check_chosen=True)


def at_start():
    """The check at start. The server calls it when the editor starts, or, on a first start, when the first-start
    set-up has finished. It runs at most once in one run of the editor, whoever calls it and however often, and it
    schedules nothing: there is no later or repeated check. Returns the thread of the check, or None when there is
    none (switched off in the site window, OFF_ENV set, or already done in this run). The check runs beside the
    editor: the start does not wait for it, and a site that does not answer is only noted in the stored state."""
    with _lock:
        if _mem["started"]:
            return None
        _mem["started"] = True
    why = "none"
    try:
        if not os.environ.get(OFF_ENV):
            why = "running" if load_state()["check_for_updates"] else "off"
    except Exception:                                    # noqa: BLE001 (no home folder, ...: no start check)
        pass
    with _lock:
        _mem["start"] = why
    if why != "running":
        return None

    def run():
        try:
            check(force=True, auto=True)
        except Exception:                                # noqa: BLE001 (the start check never stops the editor)
            pass
        finally:
            with _lock:
                _mem["start"] = "done"

    th = threading.Thread(target=run, daemon=True, name="site-start-check")
    th.start()
    return th
