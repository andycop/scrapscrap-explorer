# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a level from the site (contract 5.1 to 5.4): the link parser, the fetch behind "Open from link" and the
"Fetch and open" button of /site/open, the import of a fetched level with its source.json, and "Look this level up
on the site" (GET versions/by-hash).

The local server's routes call this module (server.py, the block "open a level from the site"). It never imports
server: the server hands over what it needs (Host below), so the import is the server's usual one (read_world_bytes
and import_world, the same functions as Import world).

A file from the site is a file from a stranger (scope risk R3). Before anything is written:
- the link is checked here: the configured site only, the slug pattern of contract 14, a version number from 1;
- the site's description of the version is checked: the same slug, a number, both hashes, a size, a world format;
  a format this editor does not read, or a size above worldfile.MAX_FILE (or the site's own upload limit), is refused
  without downloading;
- siteclient.Client.download reads at most size_bytes, refuses a file_url that is not a path under the API prefix on
  the configured site, wants application/zip with the contract header, and checks the SHA-256;
- the bytes then get the full check of read_world (with the share file rules of scrapworld) and their content hash
  must be the one the site states;
- the bytes stay in this process (PENDING) until the player presses Import in the import window (or, on /site/open,
  until the page imports a level that needs no attention at once), which checks them again and writes the level
  under a free local name (made from the site's title only through safe_name, never a path), then source.json.
Site text (title, maker, notes) goes to the page as plain text; the page sets it with textContent.
"""
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from urllib.parse import unquote, urlsplit

import sitelink
import worldfile

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")    # contract 14
NUMBER_RE = re.compile(r"^[1-9][0-9]{0,8}$")                       # a version number from 1 (the editor's cap: 9 digits)
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
STAMP_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
API_PREFIX = "/scrapworld-api/v1"
SOURCE_FILE = "source.json"
SOURCE_FIELDS = ("site_url", "slug", "number", "content_hash", "file_sha256", "imported_at", "local_fingerprint")
KEEP = 3                     # fetched levels kept in memory, waiting for Import (the editor's choice)
KEEP_SECONDS = 3600          # and for how long
ASK_BUDGET = 90.0            # seconds for GET info plus the version's description, tries included (the editor's choice)
FILE_SLACK = 15.0            # seconds the download may take beyond the client's connect timeout and reply deadline

BAD_LINK = "This link does not name a level on the site."
OTHER_SITE = "This link is for a different site. The editor opens levels only from {site}."
NOT_DESCRIBED = "The site's description of this level is not usable, so it was not downloaded."
TOO_OLD = "This editor is too old for the site. Get the new version from the site first."
NOT_OFFERED = "The site does not offer opening levels from a link right now."
GONE = "This level is no longer waiting to be imported. Open the link again."
SLOW = "The site is not answering. Nothing was downloaded. Try again later."
FETCHING = "The editor is already fetching a level from the site. Wait a moment and try again."

_lock = threading.Lock()
_fetching = threading.Lock()  # one fetch at a time; another one is refused at once, never queued
PENDING = {}                 # id -> {"data", "meta", "origin", "at"}


class Refusal(Exception):
    """A plain message for the window, with the HTTP status the local route answers. kind, for the player page's
    words: "download" (the site or the file did not arrive), "gone" (the site has no such version), "hash" (the file
    is not the one the site describes), "check" (the editor's checks refused the file), "format", "too_large", or ""
    (anything else)."""

    def __init__(self, message, status=400, kind=""):
        super().__init__(message)
        self.message, self.status, self.kind = message, status, kind


class Host:
    """What the local server lends this module: read(data) -> the read_world result (raises worldfile.WorldError),
    import_level(result, wanted) -> the new level's name, level_dir(name) -> its folder, fingerprint(folder) ->
    server.source_fingerprint, base() and local_build() for the export behind the content hash of a saved level."""

    def __init__(self, read, import_level, level_dir, fingerprint, base, local_build):
        self.read, self.import_level, self.level_dir = read, import_level, level_dir
        self.fingerprint, self.base, self.local_build = fingerprint, base, local_build


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _plain(v, limit=300):
    """Site text as one plain line (siteclient.plain, through sitelink, the one module that loads the site client)."""
    return sitelink._text(v, limit)


# ---------------------------------------------------------------- links

def parse_version(v):
    """A version as the routes take it: an int from 1, or "current". None if it is neither."""
    if v == "current":
        return "current"
    if _int(v) and 1 <= v <= 999_999_999:
        return v
    if isinstance(v, str) and NUMBER_RE.match(v):
        return int(v)
    return None


def parse_link(text, origin):
    """(slug, version) of a pasted level link, or raises Refusal(BAD_LINK), or Refusal(OTHER_SITE) for a web address
    on another site (another scheme, host or port). Accepted, on the configured site only
    (origin, as siteclient.check_site_url gives it): <site>/levels/<slug>, <site>/levels/<slug>/versions/<n>, and the
    same two under the API prefix; a trailing slash, a query and a fragment are allowed and ignored. Without a version
    the link names the current version."""
    if not origin or not isinstance(text, str):
        raise Refusal(BAD_LINK)
    text = text.strip()
    if not text or len(text) > 500 or any(c.isspace() or ord(c) < 32 for c in text) or "\\" in text:
        raise Refusal(BAD_LINK)
    try:
        u, o = urlsplit(text), urlsplit(origin)
        port, oport = u.port, o.port
    except ValueError:
        raise Refusal(BAD_LINK) from None
    if u.username is not None or u.password is not None:
        raise Refusal(BAD_LINK)
    scheme = u.scheme.lower()
    default = 443 if scheme == "https" else 80
    odefault = 443 if o.scheme == "https" else 80
    if scheme != o.scheme or (u.hostname or "") != o.hostname or (port or default) != (oport or odefault):
        if scheme in ("http", "https") and u.hostname:          # a web address on another site: say so, fetch nothing
            raise Refusal(OTHER_SITE.format(site=origin))
        raise Refusal(BAD_LINK)
    path = u.path
    if "%" in path and unquote(path) != path:                     # no encoded characters in a level link
        raise Refusal(BAD_LINK)
    if path.startswith(API_PREFIX + "/"):
        path = path[len(API_PREFIX):]
    m = re.fullmatch(r"/levels/([^/]+)(?:/versions/([^/]+))?/?", path)
    if not m or not SLUG_RE.match(m.group(1)):
        raise Refusal(BAD_LINK)
    if m.group(2) is None:
        return m.group(1), "current"
    if not NUMBER_RE.match(m.group(2)):
        raise Refusal(BAD_LINK)
    return m.group(1), int(m.group(2))


# ---------------------------------------------------------------- the site's description of a version

def check_version(meta, slug=None, number=None):
    """The LevelVersion the site sent, checked (raises Refusal(NOT_DESCRIBED) if it is not usable), as the plain
    values the page may show."""
    if not isinstance(meta, dict):
        raise Refusal(NOT_DESCRIBED)
    s, n = meta.get("slug"), meta.get("number")
    if not (isinstance(s, str) and SLUG_RE.match(s) and (slug is None or s == slug)):
        raise Refusal(NOT_DESCRIBED)
    if not (_int(n) and 1 <= n <= 999_999_999 and (not _int(number) or n == number)):
        raise Refusal(NOT_DESCRIBED)
    for k in ("content_hash", "file_sha256"):
        if not (isinstance(meta.get(k), str) and HEX64_RE.match(meta[k])):
            raise Refusal(NOT_DESCRIBED)
    if not (_int(meta.get("size_bytes")) and meta["size_bytes"] >= 1 and _int(meta.get("world_format"))):
        raise Refusal(NOT_DESCRIBED)
    maker = meta.get("maker") if isinstance(meta.get("maker"), dict) else {}
    counts = meta.get("stated_counts") if isinstance(meta.get("stated_counts"), dict) else {}
    cur = meta.get("current_number")
    return {
        "slug": s, "number": n,
        "current_number": cur if _int(cur) and cur >= 1 else None,
        "title": _plain(meta.get("title"), 120) or s,
        "maker": _plain(maker.get("display_name"), 80),
        "licence": _plain(meta.get("licence"), 40),
        "notes": _plain_notes(meta.get("notes")),
        "stated_counts": {k: v for k, v in counts.items()
                          if k in ("pieces", "added_cranes", "moved_objects", "roads", "unplaced_objects")
                          and _int(v) and 0 <= v <= 10**9},
        "content_hash": meta["content_hash"], "file_sha256": meta["file_sha256"],
        "size_bytes": meta["size_bytes"], "world_format": meta["world_format"],
    }


def _plain_notes(v):
    """Notes keep their line breaks (the page shows them with white-space: pre-wrap, as text)."""
    if not isinstance(v, str):
        return ""
    return "\n".join(_plain(line, 4000) for line in v[:4000].splitlines()).strip()


def page_link(meta, origin):
    """The version's page on the site, only if it is on the configured site."""
    url = meta.get("page_url") if isinstance(meta, dict) else None
    if isinstance(url, str) and len(url) <= 300 and url.startswith(origin + "/levels/") \
            and not any(c.isspace() or c in "\"'<>\\" for c in url):
        return url
    return ""


# ---------------------------------------------------------------- the site calls

def _client_ready():
    """The site client after GET info (cached for the day), or raises Refusal with the window's message."""
    c = sitelink.client()
    if not c.origin:
        raise Refusal(c.bad_site_url or NOT_DESCRIBED)
    if c.too_old:
        raise Refusal(TOO_OLD, 409)
    r = c.info()
    if not r.ok:
        raise Refusal(TOO_OLD if r.kind == "too_old" else (r.message or NOT_DESCRIBED), 409 if r.kind == "too_old" else 502)
    if c.too_old:
        raise Refusal(TOO_OLD, 409)
    feats = r.data.get("features")
    if isinstance(feats, list) and "open_link" not in feats:
        raise Refusal(NOT_OFFERED, 409)
    return c, r.data


def _site_message(r):
    return r.message or "The site did not give this level."


def _within(seconds, fn, *args):
    """fn(*args) in a helper thread, waited for at most `seconds`. When the time runs out this raises Refusal(SLOW);
    the call goes on in the background and what it gives is dropped (it writes nothing)."""
    box = {}

    def run():
        try:
            box["r"] = fn(*args)
        except BaseException as e:                       # noqa: BLE001 (handed to the caller below)
            box["e"] = e
    t = threading.Thread(target=run, daemon=True, name="site-open")
    t.start()
    t.join(seconds)
    if t.is_alive():
        raise Refusal(SLOW, 504, kind="download")
    if "e" in box:
        raise box["e"]
    return box["r"]


def _describe(slug, version):
    c, info = _client_ready()
    return c, info, c.level_version(slug, version)


def fetch(host, slug, version):
    """Fetch a version from the site, check it in full, and keep its bytes for Import. Returns the reply for the
    page: the import window's fields (world, counts, warnings, name, preview: as /api/world/inspect) plus "site" (the
    checked description) and "id" (for /api/site/import). Raises Refusal; writes nothing.
    The whole fetch is bounded: ASK_BUDGET for GET info and the description, then one download try within the
    client's own deadline. One fetch runs at a time; another is refused at once (FETCHING)."""
    if not (isinstance(slug, str) and SLUG_RE.match(slug)):
        raise Refusal(BAD_LINK)
    version = parse_version(version)
    if version is None:
        raise Refusal(BAD_LINK)
    if not _fetching.acquire(blocking=False):
        raise Refusal(FETCHING, 409)
    try:
        return _fetch(host, slug, version)
    finally:
        _fetching.release()


def _fetch(host, slug, version):
    c, info, r = _within(ASK_BUDGET, _describe, slug, version)
    if not r.ok:
        gone = getattr(r, "status", 0) in (404, 410)
        raise Refusal(_site_message(r), 404 if gone else 502,
                      kind="gone" if gone else "download" if r.kind == "not_answering" else "")
    site = check_version(r.data, slug, version)
    if site["world_format"] not in worldfile.FORMATS:
        raise Refusal(f"This level needs a newer editor (it is in world format {site['world_format']}). "
                      "It was not downloaded.", kind="format")
    cap = worldfile.MAX_FILE
    lim = (info.get("limits") or {}).get("max_upload_bytes") if isinstance(info.get("limits"), dict) else None
    if _int(lim) and lim > 0:
        cap = min(cap, lim)
    if site["size_bytes"] > cap:
        raise Refusal("This level is too large for this editor, so it was not downloaded.", kind="too_large")
    d = _within(c.connect_timeout + c.long_deadline + FILE_SLACK, c.download, r.data, cap, 1)
    if not d.ok:
        if getattr(d, "reason", "") == "hash_mismatch":
            raise Refusal("The file from the site does not match what the site says it is, so it was not used.", 502,
                          kind="hash")
        raise Refusal(_site_message(d), 502, kind="download")
    data = d.data
    try:
        res = host.read(data)
        same = worldfile.content_hash(data) == site["content_hash"]
    except worldfile.WorldError as e:
        raise Refusal(f"Not imported: {e}", kind="check") from None
    if not same:
        raise Refusal("The file from the site is not the level the site describes, so it is not imported.", 502,
                      kind="hash")
    pid = secrets.token_urlsafe(18)
    with _lock:
        _expire()
        while len(PENDING) >= KEEP:
            PENDING.pop(min(PENDING, key=lambda k: PENDING[k]["at"]))
        PENDING[pid] = {"data": data, "site": site, "origin": c.origin, "at": time.monotonic()}
    site = dict(site, site_url=c.origin, page_url=page_link(r.data, c.origin))
    return {"id": pid, "site": site, "result": res}


def describe(res, exists):
    """The import window's fields of a read_world result, as /api/world/inspect gives them (exists(name) tells
    whether a level of that name is already there, for the free name offered)."""
    import base64
    return {"world": res["world"], "counts": res["counts"], "warnings": res["warnings"],
            "name": worldfile.free_name(res["world"]["name"], exists),
            "preview": "data:image/png;base64," + base64.b64encode(res["preview"]).decode("ascii")}


COUNT_KEYS = ("pieces", "added_cranes", "moved_objects", "roads", "unplaced_objects")


def attention(site, res):
    """Why the /site/open page must show the import window instead of importing at once (Fetch and open): a list of
    short reasons, empty when the level may be imported straight away. Anything the import window shows that is more
    than plain information is a reason: any warning of the file itself (a different or unknown game build, among
    them), a count the maker's editor stated (above 0) that is not the file's own count, a newer version on the site,
    and a site title that gives no level name (the import window then offers the file's own name). The editor's
    choice; the paste route (Open from link) always shows the window."""
    why = []
    if res["warnings"]:
        why.append("warnings")
    counts = res["counts"]
    stated = site.get("stated_counts") or {}
    if any(v > 0 and counts.get(k) != v for k, v in stated.items() if k in COUNT_KEYS):
        why.append("stated_counts")
    cur = site.get("current_number")
    if cur and cur != site.get("number"):
        why.append("newer_version")
    if worldfile.safe_name(site.get("title")) == "imported-world" and site.get("title") != "imported-world":
        why.append("title_not_a_name")
    return why


def site_name(site, exists):
    """The name Fetch and open imports under: the site's title made a free level name the way the import window's
    suggested name is (worldfile.free_name). Import makes it free again, so a level made meanwhile is never replaced."""
    return worldfile.free_name(site.get("title"), exists)


def _expire():
    t = time.monotonic()
    for k in [k for k, v in PENDING.items() if t - v["at"] > KEEP_SECONDS]:
        PENDING.pop(k, None)


def import_fetched(host, pid, wanted):
    """Import a fetched level (Import in the import window): check the bytes again, write the level under a free
    name, then source.json. Returns (name, warnings, source). Raises Refusal."""
    with _lock:
        _expire()
        p = PENDING.pop(pid, None) if isinstance(pid, str) else None     # taken: one import per fetched id
    if p is None:
        raise Refusal(GONE, 410)
    if sitelink.client().origin != p["origin"]:
        raise Refusal(GONE, 410)
    try:
        res = host.read(p["data"])
        name = host.import_level(res, wanted or res["world"]["name"])
    except worldfile.WorldError as e:
        raise Refusal(f"Not imported: {e}") from None
    except BaseException:
        with _lock:                                      # not imported: the player may press Import again
            PENDING.setdefault(pid, p)
        raise
    d = host.level_dir(name)
    s = p["site"]
    warnings = list(res["warnings"])
    try:
        rec = source_record(p["origin"], s["slug"], s["number"], s["content_hash"], s["file_sha256"], utc_now(),
                            host.fingerprint(d))
        write_source(d, rec)
    except (OSError, Refusal) as e:
        why = e.message if isinstance(e, Refusal) else (e.strerror or type(e).__name__)
        warnings.append(f"The level was imported, but the editor could not record where it came from ({why}).")
        rec = None
    return name, warnings, rec


# ---------------------------------------------------------------- source.json

def source_record(site_url, slug, number, content_hash, file_sha256, imported_at, local_fingerprint):
    """The source.json record (contract 5.4), every value checked; raises Refusal if one is not as it must be."""
    origin = sitelink.client().origin
    ok = (isinstance(site_url, str) and site_url == origin
          and isinstance(slug, str) and SLUG_RE.match(slug)
          and _int(number) and number >= 1
          and all(isinstance(h, str) and HEX64_RE.match(h) for h in (content_hash, file_sha256, local_fingerprint))
          and isinstance(imported_at, str) and STAMP_RE.match(imported_at))
    if not ok:
        raise Refusal("The level's record of where it came from could not be made.", 500)
    return {"site_url": site_url, "slug": slug, "number": number, "content_hash": content_hash,
            "file_sha256": file_sha256, "imported_at": imported_at, "local_fingerprint": local_fingerprint}


def write_source(level_dir, rec):
    """Write source.json atomically (a temporary file renamed over it)."""
    tmp = level_dir / f".{SOURCE_FILE}.{secrets.token_hex(6)}.tmp"
    try:
        tmp.write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, level_dir / SOURCE_FILE)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def read_source(level_dir):
    """The level's source.json as checked values, or None (no file, or one that is not usable)."""
    try:
        d = json.loads((level_dir / SOURCE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(d, dict):
        return None
    ok = (isinstance(d.get("site_url"), str) and len(d["site_url"]) <= 200
          and isinstance(d.get("slug"), str) and SLUG_RE.match(d["slug"]) and _int(d.get("number")) and d["number"] >= 1)
    if not ok:
        return None
    return {k: d[k] for k in SOURCE_FIELDS if isinstance(d.get(k), (str, int)) and not isinstance(d.get(k), bool)}


# ---------------------------------------------------------------- look a level up by its content hash

def level_hash(host, d):
    """The content hash of a saved level: the hash of the world file Export world would make of it."""
    import compose
    doc, sculpt, pour = compose.load_level(d)
    if pour is None:
        raise Refusal("This level has no scrap grid yet. Save it first.")
    try:
        data = worldfile.export_world(doc, sculpt, pour, host.base(), game_build=host.local_build(),
                                      area=worldfile.level_area(d))
        return worldfile.content_hash(data)
    except worldfile.WorldError as e:
        raise Refusal(f"This level cannot be looked up: {e}") from None


def lookup(host, name):
    """Look a saved level up on the site by its content hash (contract 5.3, 2.4). On a match, writes source.json.
    Returns {"found": bool, "site": ..., "source": ...}. Raises Refusal."""
    d = host.level_dir(name)
    if not (d / "level.json").exists():
        raise Refusal(f"There is no level called {name}.", 404)
    if (d / SOURCE_FILE).exists():
        raise Refusal("This level already says which version on the site it came from.", 409)
    h = level_hash(host, d)
    c, _ = _client_ready()
    r = c.version_by_hash(h)
    if not r.ok:
        if getattr(r, "code", "") == "version_not_found":
            return {"found": False, "site": None, "source": None}
        raise Refusal(_site_message(r), 502)
    meta = r.data
    if not isinstance(meta, dict) or meta.get("content_hash") != h:
        raise Refusal("The site's answer about this level is not usable.", 502)
    site = check_version(meta)
    rec = source_record(c.origin, site["slug"], site["number"], h, site["file_sha256"], utc_now(), host.fingerprint(d))
    if (d / SOURCE_FILE).exists():
        raise Refusal("This level already says which version on the site it came from.", 409)
    try:
        write_source(d, rec)
    except OSError as e:
        raise Refusal(f"The match could not be recorded ({e.strerror or type(e).__name__}).", 503) from None
    return {"found": True, "site": dict(site, site_url=c.origin, page_url=page_link(meta, c.origin)), "source": rec}
