# SPDX-License-Identifier: GPL-3.0-or-later
"""The site's list of levels for the player page (contract 1.4, 2.11 and 2.12): a small, cached, read-only path from the
page to the site's public list and its preview images. The local server's routes /api/play/site/... call this module;
the page asks the editor, never the site.

What it does, and never does:
- every call goes through the one site client (sitelink.client(), siteclient.Client._call): the configured site only,
  under its API prefix, with the contract's headers, timeouts and size caps;
- GET levels and the preview are sent without the token, even when the editor is paired (the client sends a token only
  on the calls that ask for one, and these never do);
- the list is offered only when the site's GET info says contract_max is at least 1.4 (and, when it lists features,
  that "browse" is one of them); an older site is never asked for it;
- a page of the list is kept in memory for LIST_SECONDS (the site says max-age=30), so going back and forth on the page
  costs no call; the cursor the page may ask for is only one the site itself gave (a page cannot make the editor send
  any other query);
- previews are fetched one at a time (one lock for the whole process; the page also asks for them one at a time, as
  rows come into view), only for a version the list described with a preview, and kept on disk (a version's preview
  never changes) in the per-user folder, at most PREVIEW_FILES files and PREVIEW_BYTES bytes, the oldest used going
  first. A preview that could not be had is not asked for again for MISS_SECONDS;
- nothing is written but the preview cache. Fetching a level to play goes through siteopen (the verified path).
Site text (title, maker) goes to the page as plain text; the page sets it with textContent.
"""
import os
import re
import secrets
import threading
import time

import sitelink
import siteopen

LIST_SECONDS = 30            # a page of the list is reused this long (the site's Cache-Control max-age)
PAGE_SIZE = 24               # levels per page (the site's default)
KNOWN_MAX = 2000             # versions remembered from list pages (for their level page and preview)
CURSORS_MAX = 200            # next_cursor values remembered (the only cursors the page may ask for)
PREVIEW_DIR = "site-previews"
PREVIEW_FILES = 400          # previews kept on disk (the editor's choice)
PREVIEW_BYTES = 40 << 20     # and at most this many bytes in all
PREVIEW_WAIT = 30.0          # seconds a preview waits for its turn before giving up
MISS_SECONDS = 120           # a preview that could not be had is not asked for again for this long
BROWSE_FROM = (1, 4)         # the contract version that added GET levels and the preview

STAMP_RE = siteopen.STAMP_RE
BUILD_RE = re.compile(r"^[0-9]{1,12}$")
CURSOR_RE = re.compile(r"^[A-Za-z0-9._:~-]{1,31}$")    # as siteclient.CURSOR_RE (a next_cursor: opaque, short)
PREVIEW_PATH = "/scrapworld-api/v1/levels/{slug}/versions/{number}/preview"
FILE_PATH = "/scrapworld-api/v1/levels/{slug}/versions/{number}/file"

NO_SITE = "The editor has no usable site address, so it cannot show the site's levels."
OLD_SITE = "The site does not offer its list of levels to the editor yet."

_lock = threading.Lock()
_preview_lock = threading.Lock()   # one preview fetch at a time, for the whole process
_mem = {"origin": None, "pages": {}, "known": {}, "cursors": {}, "misses": {}}


def forget():
    """Drop everything kept in memory (as a restart of the editor would). For tests."""
    with _lock:
        _mem.update(origin=None, pages={}, known={}, cursors={}, misses={})


def _clock():
    return time.monotonic()


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _ver(s):
    try:
        a, b = str(s).split(".")
        return int(a), int(b)
    except ValueError:
        return (0, 0)


def _for(origin):
    """The memory for this site address (another address: everything kept is dropped first)."""
    if _mem["origin"] != origin:
        _mem.update(origin=origin, pages={}, known={}, cursors={}, misses={})


# ---------------------------------------------------------------- the state of the site, from GET info

def state(force=False):
    """(state, client, extra) before any list call. state: "ok", "no_site" (no usable address), "offline" (no answer),
    "error" (the site answered with an error), "too_old" (this editor is too old for the site), "old_site" (the site
    is older than contract 1.4 or does not offer browse). extra: message, download_page_url, retry_after."""
    c = sitelink.client()
    if not c.origin:
        return "no_site", c, {"message": NO_SITE, "detail": c.bad_site_url or ""}
    r = c.info(force=force)
    if not r.ok:
        return _failed(c, r), c, _extra(c, r)
    if c.too_old:
        ed = r.data.get("editor") or {}
        return "too_old", c, {"message": sitelink._text(ed.get("message")) or siteopen.TOO_OLD,
                              "download_page_url": sitelink._site_link(ed.get("download_page_url"), c.origin)}
    feats = r.data.get("features")
    if _ver(r.data.get("contract_max")) < BROWSE_FROM or (isinstance(feats, list) and "browse" not in feats):
        return "old_site", c, {"message": OLD_SITE}
    return "ok", c, {}


def _failed(c, r):
    if r.kind == "too_old":
        return "too_old"
    if r.kind == "site_error" and getattr(r, "status", 0) == 429:
        return "rate_limited"
    if r.kind == "site_error":
        return "error"
    if r.kind == "refused" and getattr(r, "code", "") == "bad_site_url":
        return "no_site"
    return "offline"


def _extra(c, r):
    out = {"message": r.message or ""}
    if r.kind == "too_old":
        out["download_page_url"] = sitelink._site_link(getattr(r, "download_page_url", ""), c.origin)
    ra = getattr(r, "retry_after", None)
    if _int(ra) and ra >= 0:
        out["retry_after"] = min(ra, 3600)
    return out


# ---------------------------------------------------------------- the list

def check_item(v, origin):
    """A LevelListItem as the plain values the page may show and the editor may use, or None if it is not usable (an
    item the editor cannot trust is left out of the list, never shown half)."""
    if not isinstance(v, dict):
        return None
    slug, n = v.get("slug"), v.get("number")
    if not (isinstance(slug, str) and siteopen.SLUG_RE.match(slug) and _int(n) and 1 <= n <= 999_999_999):
        return None
    for k in ("content_hash", "file_sha256"):
        if not (isinstance(v.get(k), str) and siteopen.HEX64_RE.match(v[k])):
            return None
    if not (_int(v.get("size_bytes")) and v["size_bytes"] >= 1 and _int(v.get("world_format"))):
        return None
    if v.get("file_url") != FILE_PATH.format(slug=slug, number=n):
        return None
    pv = v.get("preview_url")
    build = v.get("steam_build")
    return {
        "slug": slug, "number": n,
        "title": siteopen._plain(v.get("title"), 64) or slug,
        "maker": siteopen._plain(v.get("maker_name"), 64),
        "content_hash": v["content_hash"], "file_sha256": v["file_sha256"],
        "size_bytes": v["size_bytes"], "world_format": v["world_format"],
        "steam_build": build if isinstance(build, str) and BUILD_RE.match(build) else "",
        "created_at": v["created_at"] if isinstance(v.get("created_at"), str) and STAMP_RE.match(v["created_at"]) else "",
        "published_at": v["published_at"] if isinstance(v.get("published_at"), str)
        and STAMP_RE.match(v["published_at"]) else "",
        "page_url": siteopen.page_link(v, origin),
        "has_preview": pv == PREVIEW_PATH.format(slug=slug, number=n),
    }


def page(cursor=None, force=False):
    """One page of the site's list: {"state": "ok", "levels": [checked items], "next_cursor": str or None, "cached":
    bool}, or {"state": <not ok>, "message", ...} (see state(); also "rate_limited", "bad_cursor"). cursor: None for
    the first page, else a next_cursor this module was given by the site. force: ask the site even if a page less
    than LIST_SECONDS old is kept (TRY AGAIN), and read GET info again."""
    st, c, extra = state(force=force)
    if st != "ok":
        return dict(extra, state=st, levels=[], next_cursor=None)
    with _lock:
        _for(c.origin)
        if cursor is not None and cursor not in _mem["cursors"]:
            return {"state": "bad_cursor", "message": "That page of the list is no longer known. Start again.",
                    "levels": [], "next_cursor": None}
        kept = _mem["pages"].get(cursor)
        if kept and not force and _clock() - kept["at"] < LIST_SECONDS:
            return dict(kept["reply"], cached=True)
    r = c.levels(cursor=cursor, limit=PAGE_SIZE)
    if not r.ok:
        return dict(_extra(c, r), state=_failed(c, r), levels=[], next_cursor=None)
    d = r.data
    items = d.get("levels") if isinstance(d.get("levels"), list) else []
    rows = [x for x in (check_item(v, c.origin) for v in items[:50]) if x]
    nxt = d.get("next_cursor")
    nxt = nxt if isinstance(nxt, str) and CURSOR_RE.match(nxt) else None
    reply = {"state": "ok", "levels": rows, "next_cursor": nxt, "cached": False}
    with _lock:
        _for(c.origin)
        now = _clock()
        _mem["pages"][cursor] = {"at": now, "reply": reply}
        for x in rows:
            _mem["known"][f"{x['slug']}@{x['number']}"] = dict(x, at=now)
        if nxt:
            _mem["cursors"][nxt] = now
        _trim(_mem["known"], KNOWN_MAX, key=lambda k: _mem["known"][k]["at"])
        _trim(_mem["cursors"], CURSORS_MAX, key=lambda k: _mem["cursors"][k])
        _trim(_mem["pages"], CURSORS_MAX, key=lambda k: _mem["pages"][k]["at"])
    return reply


def _trim(d, most, key):
    if len(d) > most:
        for k in sorted(d, key=key)[:len(d) - most]:
            d.pop(k, None)


def known(slug, number):
    """The checked list item of a version the list described this session, or None."""
    with _lock:
        x = _mem["known"].get(f"{slug}@{number}")
        if x and _mem["origin"] == sitelink.client().origin:
            return {k: v for k, v in x.items() if k != "at"}
    return None


def describe(slug, number):
    """A version for its level page: the list's item if the list described it, else the site's description (contract
    2.2, GET levels/{slug}/versions/{number}; after a reload of the page). Returns (item or None, state, extra)."""
    x = known(slug, number)
    if x:
        return x, "ok", {}
    st, c, extra = state()
    if st != "ok":
        return None, st, extra
    r = c.level_version(slug, number)
    if not r.ok:
        if getattr(r, "status", 0) in (404, 410):
            return None, "gone", {"message": r.message or "The site does not have this level any more."}
        return None, _failed(c, r), _extra(c, r)
    try:
        v = siteopen.check_version(r.data, slug, number)
    except siteopen.Refusal as e:
        return None, "error", {"message": e.message}
    item = dict(r.data, maker_name=v["maker"], title=v["title"],
                file_url=r.data.get("file_url") if r.data.get("file_url") == FILE_PATH.format(slug=slug, number=number)
                else FILE_PATH.format(slug=slug, number=number))
    x = check_item(item, c.origin)
    if x is None:
        return None, "error", {"message": siteopen.NOT_DESCRIBED}
    x["has_preview"] = True                             # 2.2 names no preview; the site answers 404 when there is none
    x["current_number"] = v["current_number"]
    with _lock:
        _for(c.origin)
        _mem["known"][f"{slug}@{number}"] = dict(x, at=_clock())
    return x, "ok", {}


# ---------------------------------------------------------------- previews

def preview_dir():
    return sitelink.state_dir() / PREVIEW_DIR


def _preview_file(origin, slug, number):
    import hashlib
    site = hashlib.sha256(origin.encode("utf-8")).hexdigest()[:12]
    return preview_dir() / f"{site}-{slug}-{number}.png"


def preview(slug, number):
    """The PNG of a version's preview: from the disk cache, else fetched from the site (one at a time). Returns bytes,
    or None when there is none to show (the version is not one the list described with a preview, the site did not
    give it, or another preview kept the turn too long)."""
    x = known(slug, number)
    if not x or not x["has_preview"]:
        return None
    c = sitelink.client()
    f = _preview_file(c.origin, slug, number)
    data = _read(f)
    if data is not None:
        return data
    key = f"{slug}@{number}"
    with _lock:
        miss = _mem["misses"].get(key)
        if miss and _clock() - miss < MISS_SECONDS:
            return None
    if not _preview_lock.acquire(timeout=PREVIEW_WAIT):
        return None
    try:
        data = _read(f)                                  # fetched while this one waited
        if data is not None:
            return data
        r = c.preview(slug, number)
        if not r.ok:
            with _lock:
                _mem["misses"][key] = _clock()
            return None
        data = r.data
    finally:
        _preview_lock.release()
    _write(f, data)
    return data


def _read(f):
    try:
        data = f.read_bytes()
    except OSError:
        return None
    try:
        os.utime(f)                                      # used now: the oldest used go first
    except OSError:
        pass
    return data if data.startswith(b"\x89PNG\r\n\x1a\n") else None


def _write(f, data):
    """Keep a preview on disk, then keep the folder within its caps. A disk that refuses only costs the cache."""
    try:
        f.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = f.with_name(f".{f.name}.{secrets.token_hex(6)}.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, f)
    except OSError:
        try:
            tmp.unlink()
        except (OSError, UnboundLocalError):
            pass
        return
    trim_previews()


def trim_previews(files=None, size=None):
    """Remove the least recently used previews beyond PREVIEW_FILES files or PREVIEW_BYTES bytes."""
    files = PREVIEW_FILES if files is None else files
    size = PREVIEW_BYTES if size is None else size
    try:
        found = []
        for p in preview_dir().glob("*.png"):
            st = p.stat()
            found.append((st.st_mtime, p, st.st_size))
    except OSError:
        return
    found.sort(reverse=True)
    total = 0
    for i, (_, p, n) in enumerate(found):
        total += n
        if i >= files or total > size:
            try:
                p.unlink()
            except OSError:
                pass
