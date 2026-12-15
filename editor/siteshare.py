# SPDX-License-Identifier: GPL-3.0-or-later
"""Share the open level on the level site as a draft (contract 6, 2.8, 2.9 and 8.3).

The local server's routes call this module (server.py, the block "share a level on the site"). It never imports server:
the server lends it the export (Host below).

The flow:
1. prepare(): the page has saved the level. Nothing is sent to the site yet. The level is exported as Export world
   does, with the author left empty (owner decision D6: the site shows the uploader's name). Refused here, before any
   upload: not paired, a pairing without the share scope, an editor the site calls too old, a site that does not take
   shares, a file over the site's upload limit, a world format the site does not take (both from GET info). The
   reply is what the Share window shows: name, preview, stated counts, notes, the site's categories, "New level" or
   "New version of <title>" (only when source.json names a level whose maker is the paired member), the fixed remix
   line, the licence line and the paired name. The exported bytes wait in memory (DRAFTS) for Confirm.
2. confirm(): the player pressed Confirm. A new Idempotency-Key is made, the pending share record (key, the exact
   bytes, the ShareRequest, share_id null) is written, and only then POST shares is sent. Its answer stores share_id.
3. check(): resumes a pending record. Without a share_id (the answer never came) the same bytes go again with the same
   key, but only when the player pressed Send it again (resend); with one (from the record, or kept in memory when the
   record could not be saved), one GET shares/{share_id}. A poll never uploads. The page calls it again after poll_after seconds while the site is
   checking, and gives up after 10 minutes ("still checking, look again later"); the record stays, so opening Share
   again resumes it.
4. The record is deleted when the share is ready, refused or failed, when the site refuses the upload with an error
   (nothing was made: the next Confirm uses a new key), when the site no longer knows the share, or on discard().
   On a resend (the first answer was lost) only a refusal that proves nothing exists under the key deletes it
   (NOTHING_MADE_*); any other refusal keeps the record and key for "Send it again". One upload per level at a time.
5. The record keeps what the window showed (name, preview, counts, notes) and the identity of the level it was made
   from (the created stamp of its level.json). It is offered to send again only while that level is the one under
   the name; else only Discard. Records older than RECORD_KEEP_DAYS are removed.

The pending record is a JSON file per level in the per-user folder of the pairing (sitetoken.default_dir(), folder
"shares"). It never holds the token. Site text (messages, titles, maker names) goes to the page as plain text; the page
sets it with textContent.
"""
import base64
import hashlib
import json
import math
import os
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timezone

import sitelink
import siteopen
import worldfile

RECORD_DIR = "shares"
RECORD_FORMAT = 2            # 2: with identity and shown (what the window showed)
RECORD_KEEP_DAYS = 7         # a record older than this is removed (the editor's choice)
KEEP = 3                     # prepared shares kept in memory, waiting for Confirm (the editor's choice)
KEEP_SECONDS = 3600          # and for how long
POLL_DEFAULT = 5             # seconds before the next look while the site is checking, if it does not say
SHARE_ID_RE = re.compile(r"^sh_[A-Za-z0-9]{8,32}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
PNG_URL = "data:image/png;base64,"
RECORD_MAX_BYTES = 16 << 20  # a record file larger than this is not read (the editor's choice)
RECORD_FIELDS = frozenset(("format", "level", "site_url", "member_id", "key", "content_hash", "file_sha256",
                           "request", "file", "time", "share_id", "update_title", "remix_line", "identity", "shown"))
SHOWN_FIELDS = frozenset(("name", "notes", "counts", "preview", "format"))
UNREADABLE = "An unfinished share of this level cannot be read. Discard it, then press Share again."
OTHER_LEVEL = ("An earlier share of a level named {} was not finished, and the level now under that name is a "
               "different one. Discard the earlier share, then press Share again to share this level.")
LICENCE = "CC-BY-4.0"        # contract 2.8: the only licence the site takes
LICENCE_NAME = "CC BY 4.0"

NOT_PAIRED = "This editor is not paired with the site. Pair it in the Site window first."
NO_SCOPE = "This pairing does not allow sharing. Unpair in the Site window and pair again."
TOO_OLD = "This editor is too old for the site. Get the new version from the site first."
NOT_OFFERED = "The site does not take shared levels right now."
GONE = "This share is no longer waiting. Press Share again."
BUSY = "A share of this level is already under way. Finish or discard it first."
OTHER_SITE = ("This unfinished share was started for another site address. Discard it, or set site_url in "
              "config.json back to {}.")
OTHER_MEMBER = "This unfinished share was started by another account. Discard it to share as you."
NOT_KNOWN = "The site no longer has this share (it keeps them 7 days). Press Share again."
STRANGE = "The site's answer could not be used. Try again in a minute."
SENDING_NOW = "This share is still being sent. Wait for the site's answer, then look again."
# Site answers to a resend (the same key and bytes) that prove nothing exists under the key: the site refuses the
# identical request for what is in it, so it refused the first one too. Anything else on a resend keeps the record.
NOTHING_MADE_STATUS = (400, 415)
NOTHING_MADE_422 = ("hash_mismatch", "licence_required")

_lock = threading.RLock()    # DRAFTS, SENDING and the record files
DRAFTS = {}                  # id -> {"level", "data", "origin", "member_id", ...}
SENDING = set()              # levels whose upload is under way in this editor
SENT_IDS = {}                # record key -> share_id the site gave, also when it could not be saved in the record
UNSENT = "The site has not said that it has this share. Press Send it again to send the same file."
NOT_SAVED = ("The editor could not save the share's progress in {} ({}). It keeps looking while it runs; if it is "
             "closed before the site has finished, look for the level on the site.")


class Refusal(Exception):
    """A plain message for the Share window, with the HTTP status the local route answers. extra: more fields for
    the reply (retry_after, page_url)."""

    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.message, self.status, self.extra = message, status, extra


class Host:
    """What the local server lends this module: export(name) -> the world file's bytes of the saved level, made as
    Export world makes them but with the author empty (raises Refusal); level_dir(name) -> its folder."""

    def __init__(self, export, level_dir):
        self.export, self.level_dir = export, level_dir


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _plain(v, limit=300):
    """Site text as one plain line (siteclient.plain, through sitelink)."""
    return sitelink._text(v, limit)


def _sc():
    import siteclient
    return siteclient


# ---------------------------------------------------------------- the pending share record

def record_dir():
    import sitetoken
    return sitetoken.default_dir() / RECORD_DIR


def record_file(level):
    """The record of a level: one file per level name (the name hashed, so it is never used as a path)."""
    return record_dir() / (hashlib.sha256(level.encode("utf-8")).hexdigest()[:32] + ".json")


def read_record(level):
    """(record, bad) for this level: (None, False) when there is none, (None, True) when there is one that cannot be
    read or does not pass _valid_record (an unfinished share that can only be discarded). Never raises."""
    try:
        with open(record_file(level), "rb") as f:
            raw = f.read(RECORD_MAX_BYTES + 1)
    except FileNotFoundError:
        return None, False
    except OSError:
        return None, True
    if len(raw) > RECORD_MAX_BYTES:
        return None, True
    try:
        d = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None, True
    data = _valid_record(d, level)
    if data is None:
        return None, True
    if d["share_id"] is None and d["key"] in SENT_IDS:  # stored in memory only (the record could not be saved)
        d["share_id"] = SENT_IDS[d["key"]]
    d["data"] = data
    return d, False


def load_record(level):
    """The pending record of this level, or None (none, or one that is not usable). Never raises."""
    return read_record(level)[0]


def _text(v, limit):
    return isinstance(v, str) and len(v) <= limit


def _valid_record(d, level):
    """The file's bytes when d is a record exactly as save_record writes it for this level, else None: every field
    of the type and size the editor writes, the key a UUID, the request exactly a ShareRequest as confirm() makes
    it, the bytes matching their SHA-256."""
    if not (isinstance(d, dict) and set(d) == RECORD_FIELDS and d["format"] == RECORD_FORMAT and d["level"] == level):
        return None
    if not (_text(d["site_url"], 300) and _text(d["member_id"], 100) and _text(d["key"], 36) and _text(d["time"], 40)
            and _text(d["update_title"], 200) and _text(d["remix_line"], 400) and _text(d["file"], RECORD_MAX_BYTES)):
        return None
    try:
        if str(uuid.UUID(d["key"])) != d["key"]:
            return None
        data = base64.b64decode(d["file"], validate=True)
    except ValueError:
        return None
    sid = d["share_id"]
    if sid is not None and not (isinstance(sid, str) and SHARE_ID_RE.match(sid)):
        return None
    if not (data and HEX64.match(d["file_sha256"] if isinstance(d["file_sha256"], str) else "")
            and isinstance(d["content_hash"], str) and HEX64.match(d["content_hash"])
            and hashlib.sha256(data).hexdigest() == d["file_sha256"]):
        return None
    q = d["request"]
    if not (isinstance(q, dict) and set(q) == _sc().SHARE_FIELDS and q["file_sha256"] == d["file_sha256"]
            and q["content_hash"] == d["content_hash"] and q["licence"] == LICENCE and _text(q["editor_version"], 40)):
        return None
    if not (q["update_of"] is None or (isinstance(q["update_of"], str) and siteopen.SLUG_RE.match(q["update_of"]))):
        return None
    rx = q["remix_of"]
    if not (rx is None or (isinstance(rx, dict) and set(rx) == {"slug", "number"} and isinstance(rx["slug"], str)
                           and siteopen.SLUG_RE.match(rx["slug"]) and _int(rx["number"]) and rx["number"] >= 1)):
        return None
    if rx is not None and q["update_of"] is not None:
        return None
    cats = q["categories"]
    if not (isinstance(cats, list) and len(cats) <= 20 and len(set(map(str, cats))) == len(cats)
            and all(isinstance(x, str) and siteopen.SLUG_RE.match(x) for x in cats)):
        return None
    ident, sh = d["identity"], d["shown"]
    if not (isinstance(ident, dict) and set(ident) == {"created"} and (ident["created"] is None
                                                                       or _text(ident["created"], 64))):
        return None
    if not (isinstance(sh, dict) and set(sh) == SHOWN_FIELDS and _text(sh["name"], 200) and _text(sh["notes"], 20000)
            and _int(sh["format"]) and _text(sh["preview"], 4 << 20) and sh["preview"].startswith(PNG_URL)
            and isinstance(sh["counts"], dict) and len(sh["counts"]) <= 20
            and all(_text(k, 40) and _int(v) for k, v in sh["counts"].items())):
        return None
    return data


def save_record(rec):
    """Write the record atomically (a temporary file renamed over it, user-only permissions). Raises OSError."""
    folder = record_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    _private(folder, 0o700)
    out = {k: v for k, v in rec.items() if k != "data"}
    out["file"] = base64.b64encode(rec["data"]).decode("ascii")
    body = (json.dumps(out, indent=1) + "\n").encode("utf-8")
    final = record_file(rec["level"])
    tmp = folder / f".{final.name}.{secrets.token_hex(6)}.tmp"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        _private(tmp, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, final)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def _private(path, mode):
    """User-only permissions, where the platform has them (on Windows chmod sets only the read-only flag)."""
    if os.name == "posix":
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def delete_record(level):
    try:
        record_file(level).unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass                                             # a stale record is checked again before it is used


def record_view(rec):
    """What the page may see of a pending record (no bytes, no key)."""
    req = rec["request"]
    rmx = req.get("remix_of")
    return {"level": rec["level"], "started": rec.get("time", ""), "sent": rec.get("share_id") is not None,
            "size_bytes": len(rec["data"]), "content_hash": rec.get("content_hash", ""),
            "update_of": req.get("update_of"), "update_title": rec.get("update_title", ""),
            "remix_line": rec.get("remix_line", "") if rmx else "", "categories": list(req.get("categories") or []),
            "site_url": rec["site_url"], "sending": rec["level"] in SENDING,
            "name": rec["shown"]["name"], "notes": rec["shown"]["notes"], "counts": dict(rec["shown"]["counts"]),
            "preview": rec["shown"]["preview"], "format": rec["shown"]["format"]}


def identity(host, level):
    """What tells the saved level under this name apart from another made under the same name later: the created
    stamp of its level.json. None when there is no saved level of that name."""
    try:
        doc = json.loads((host.level_dir(level) / "level.json").read_text(encoding="utf-8"))
    except Exception:                                    # no such level, a bad name (the server aborts), a bad file
        return None
    c = doc.get("created") if isinstance(doc, dict) else None
    return {"created": c if isinstance(c, str) and len(c) <= 64 else None}


def pending_view(host, rec):
    """record_view, and whether the level now under that name is another level (then only Discard is offered)."""
    v = record_view(rec)
    if host is not None and identity(host, rec["level"]) != rec["identity"]:
        v.update(other_level=True, message=OTHER_LEVEL.format(rec["level"]))
    return v


def cleanup_records():
    """Remove records (and left-over temporary files) older than RECORD_KEEP_DAYS, so the folder cannot grow
    without bound. Never raises."""
    limit = time.time() - RECORD_KEEP_DAYS * 86400
    try:
        files = [f for f in record_dir().iterdir() if f.suffix in (".json", ".tmp")]
    except OSError:
        return
    for f in files:
        try:
            if f.stat().st_mtime < limit:
                f.unlink()
        except OSError:
            pass


def unreadable_view(level):
    """The page's view of a record that cannot be read: it can only be discarded."""
    return {"level": level, "unreadable": True, "message": UNREADABLE}


# ---------------------------------------------------------------- the site client, ready to share

def _ready():
    """(client, info, pairing) after the local refusals and GET info (cached for the day). Raises Refusal."""
    c = sitelink.client()
    if not c.origin:
        raise Refusal(c.bad_site_url or STRANGE)
    p = c.pairing()
    if p is None:
        raise Refusal(NOT_PAIRED, 409)
    if "share" not in p.scopes:
        raise Refusal(NO_SCOPE, 409)
    if c.too_old:
        raise Refusal(TOO_OLD, 409)
    r = c.info()
    if not r.ok:
        if r.kind == "too_old":
            raise Refusal(TOO_OLD, 409)
        raise Refusal(r.message or STRANGE, 502)
    if c.too_old:
        raise Refusal(TOO_OLD, 409)
    feats = r.data.get("features")
    if isinstance(feats, list) and "share" not in feats:
        raise Refusal(NOT_OFFERED, 409)
    return c, r.data, p


def _limits(info):
    lim = info.get("limits") if isinstance(info.get("limits"), dict) else {}
    cap = lim.get("max_upload_bytes")
    mx = lim.get("max_categories")
    fmts = info.get("world_formats")
    cats = []
    for x in info.get("categories") or []:
        if isinstance(x, dict) and isinstance(x.get("slug"), str) and siteopen.SLUG_RE.match(x["slug"]) \
                and x["slug"] not in {c["slug"] for c in cats}:
            cats.append({"slug": x["slug"], "name": _plain(x.get("name"), 80) or x["slug"]})
    return {"max_upload_bytes": cap if _int(cap) and cap >= 1 else None,
            "max_categories": mx if _int(mx) and 0 <= mx <= 20 else 2,
            "world_formats": [f for f in fmts if _int(f)] if isinstance(fmts, list) else None,
            "categories": cats[:100]}


def _licence(info):
    lic = info.get("licence") if isinstance(info.get("licence"), dict) else {}
    return {"id": LICENCE, "name": _plain(lic.get("name"), 120) or LICENCE_NAME,
            "statement": _plain(lic.get("statement"), 600)}


# ---------------------------------------------------------------- 1. prepare

def describe(data):
    """What the file itself says (it is the editor's own export): format, name, notes, stated counts, preview."""
    raw = worldfile.read_members(data)
    w = worldfile.check_world(raw)
    preview = worldfile.check_preview(raw["preview.png"])
    return {"format": w["format"], "name": w["world"]["name"], "notes": w["world"]["notes"],
            "author": w["world"]["author"], "counts": dict(w["counts"] or {}),
            "preview": "data:image/png;base64," + base64.b64encode(preview).decode("ascii")}


def _source_level(host, level, c, p):
    """(update, remix) from the level's source.json: update is {"slug", "title"} when the level it names on this site
    has the paired member as its maker (then "New version of <title>" is offered), remix is {"ref", "line"} for a
    new level (the fixed "Remix of <title> by <maker>" line). Both None without a usable source.json."""
    src = siteopen.read_source(host.level_dir(level))
    if not src or src.get("site_url") != c.origin:
        return None, None
    slug, number = src["slug"], src["number"]
    title, maker, maker_id = slug, "", None
    r = c.level_version(slug, number)
    if r.ok and isinstance(r.data, dict) and r.data.get("slug") == slug:
        title = _plain(r.data.get("title"), 120) or slug
        m = r.data.get("maker") if isinstance(r.data.get("maker"), dict) else {}
        maker = _plain(m.get("display_name"), 80)
        maker_id = m.get("member_id") if isinstance(m.get("member_id"), str) else None
    line = f"Remix of {title}" + (f" by {maker}" if maker else "") + f" (version {number})"
    update = {"slug": slug, "title": title} if maker_id is not None and maker_id == p.member_id else None
    return update, {"ref": {"slug": slug, "number": number}, "line": line}


def prepare(host, level):
    """The Share window's content for a saved level, or the pending record of an unfinished share of it. Sends
    nothing to the site but GET info and, when source.json names a level, GET levels/{slug}/versions/{n}. Raises
    Refusal."""
    if not isinstance(level, str) or not level:
        raise Refusal("Open a level first.")
    with _lock:
        cleanup_records()
        rec, bad = read_record(level)
    if bad:
        return {"pending": unreadable_view(level)}
    if rec is not None:
        return {"pending": pending_view(host, rec)}
    c, info, p = _ready()
    lim = _limits(info)
    data = host.export(level)
    try:
        d = describe(data)
        h = {"file_sha256": worldfile.file_sha256(data), "content_hash": worldfile.content_hash(data)}
    except worldfile.WorldError as e:
        raise Refusal(f"This level cannot be shared: {e}") from None
    if lim["world_formats"] is not None and d["format"] not in lim["world_formats"]:
        raise Refusal(f"The site does not take world files of format {d['format']} yet, so this level cannot be "
                      "shared from this editor.", 409)
    if lim["max_upload_bytes"] is not None and len(data) > lim["max_upload_bytes"]:
        raise Refusal(f"This level's file is {_size(len(data))}; the site takes at most "
                      f"{_size(lim['max_upload_bytes'])}.", 413)
    update, remix = _source_level(host, level, c, p)
    did = secrets.token_urlsafe(18)
    with _lock:
        _expire()
        while len(DRAFTS) >= KEEP:
            DRAFTS.pop(min(DRAFTS, key=lambda k: DRAFTS[k]["at"]))
        DRAFTS[did] = {"level": level, "data": data, "hashes": h, "origin": c.origin, "member_id": p.member_id,
                       "identity": identity(host, level),
                       "shown": {k: d[k] for k in ("name", "notes", "counts", "preview", "format")},
                       "update": update, "remix": remix, "categories": [x["slug"] for x in lim["categories"]],
                       "max_categories": lim["max_categories"], "at": time.monotonic()}
    return {"draft": {
        "id": did, "level": level, "name": d["name"], "preview": d["preview"], "notes": d["notes"],
        "counts": d["counts"], "format": d["format"], "size_bytes": len(data), "content_hash": h["content_hash"],
        "categories": lim["categories"], "max_categories": lim["max_categories"],
        "update": update, "remix_line": remix["line"] if remix else "",
        "licence": _licence(info), "display_name": p.display_name, "site_url": c.origin}}


def _expire():
    t = time.monotonic()
    for k in [k for k, v in DRAFTS.items() if t - v["at"] > KEEP_SECONDS]:
        DRAFTS.pop(k, None)


def _size(n):
    return f"{n / (1 << 20):.1f} MB" if n >= (1 << 20) else f"{math.ceil(n / 1024)} KB"


# ---------------------------------------------------------------- 2. confirm

def confirm(did, categories, update):
    """Confirm pressed: write the pending record, then POST shares. categories: slugs from the site's list (at most
    max_categories); update: True for "New version of <title>" when it was offered. Returns the reply for the page
    (outcome()). Raises Refusal; on a refusal by the site the record is gone and the prepared share stays, so the
    window keeps the player's choices and a new Confirm makes a new key."""
    with _lock:
        _expire()
        dr = DRAFTS.get(did) if isinstance(did, str) else None
    if dr is None:
        raise Refusal(GONE, 410, code="draft_gone")
    if not (isinstance(categories, list) and all(isinstance(x, str) for x in categories)):
        raise Refusal("Pick the categories from the list.")
    if len(set(categories)) != len(categories) or any(x not in dr["categories"] for x in categories):
        raise Refusal("Pick the categories from the list.")
    if len(categories) > dr["max_categories"]:
        raise Refusal(f"Pick at most {dr['max_categories']} categories.")
    if update is True and dr["update"] is None:
        raise Refusal("This level can only be shared as a new level.")
    c, info, p = _ready()
    if c.origin != dr["origin"] or p.member_id != dr["member_id"]:
        with _lock:
            DRAFTS.pop(did, None)
        raise Refusal(GONE, 410, code="draft_gone")
    meta = {"content_hash": dr["hashes"]["content_hash"], "file_sha256": dr["hashes"]["file_sha256"],
            "update_of": dr["update"]["slug"] if update is True else None,
            "remix_of": dr["remix"]["ref"] if dr["remix"] and update is not True else None,
            "categories": list(categories), "licence": LICENCE, "editor_version": _release()}
    rec = {"format": RECORD_FORMAT, "level": dr["level"], "site_url": c.origin, "member_id": p.member_id,
           "key": str(uuid.uuid4()), "content_hash": meta["content_hash"], "file_sha256": meta["file_sha256"],
           "request": meta, "data": dr["data"], "time": utc_now(), "share_id": None,
           "update_title": dr["update"]["title"] if update is True else "",
           "remix_line": dr["remix"]["line"] if meta["remix_of"] else "",
           "identity": dr["identity"] or {"created": None}, "shown": dr["shown"]}
    with _lock:
        if read_record(dr["level"]) != (None, False):
            raise Refusal(BUSY, 409)
        try:
            save_record(rec)
        except OSError as e:
            raise Refusal(f"Nothing was sent: the editor could not keep a record of the share in "
                          f"{record_dir()} ({e.strerror or type(e).__name__}).", 503) from None
        DRAFTS.pop(did, None)
        SENDING.add(dr["level"])
    return _send(c, rec, keep_draft=dr, draft_id=did, marked=True)


def _release():
    import release
    return release.RELEASE


# ---------------------------------------------------------------- 3. check (resume)

def check(level, resend=False, host=None):
    """Resume a pending share: with a share_id (on disk or in memory) one GET shares/{id}; without one, resend (same
    key, same bytes) only when resend is True (the player pressed Send it again), else {"state": "unsent"} and no
    site call. host: to tell whether the level now under that name is the one the share was made from; a resend
    for another level is refused. Returns the reply for the page; {"state": "none"} when there is no record. Raises Refusal (the record
    stays)."""
    with _lock:
        rec, bad = read_record(level) if isinstance(level, str) else (None, False)
    if bad:
        return {"ok": True, "state": "unreadable", "message": UNREADABLE, "pending": unreadable_view(level)}
    if rec is None:
        return {"ok": True, "state": "none", "message": GONE}
    c = sitelink.client()
    if c.origin != rec["site_url"]:
        raise Refusal(OTHER_SITE.format(rec["site_url"]), 409)
    p = c.pairing()
    if p is None:
        raise Refusal(NOT_PAIRED, 409)
    if p.member_id != rec.get("member_id"):
        raise Refusal(OTHER_MEMBER, 409)
    if rec.get("share_id") is None:
        view = pending_view(host, rec)
        if resend is not True or view.get("other_level"):  # a poll never uploads, nor a share of another level
            return {"ok": True, "state": "unsent", "message": view.get("message") or UNSENT, "pending": view}
        _ready()
        return _send(c, rec, resend=True)
    r = c.share_status(rec["share_id"])
    return _after_poll(c, rec, r)


def discard(level):
    """Forget the pending share of this level (the site keeps what it already has)."""
    if isinstance(level, str) and level:
        with _lock:
            delete_record(level)
    return {"ok": True, "state": "none"}


# ---------------------------------------------------------------- answers

def _nothing_made(r):
    """True when the site's refusal of a resend proves that nothing exists under the key (NOTHING_MADE_*)."""
    sc = _sc()
    return isinstance(r, sc.SiteError) and (r.status in NOTHING_MADE_STATUS
                                            or (r.status == 422 and r.code in NOTHING_MADE_422))


def _send(c, rec, keep_draft=None, draft_id=None, resend=False, marked=False):
    """POST shares with the record's key and bytes, then what the answer means. One upload per level at a time:
    another send of the same level meanwhile is refused ("still being sent"). marked: the caller already put the
    level in SENDING. resend: the record was made by an earlier send whose answer was lost, so a refusal deletes it
    only when it proves nothing was made (_nothing_made)."""
    level = rec["level"]
    with _lock:
        if not marked:
            if level in SENDING:
                raise Refusal(SENDING_NOW, 409, code="sending")
            SENDING.add(level)
    try:
        r = c.share_upload(rec["data"], rec["request"], rec["key"])
    finally:
        with _lock:
            SENDING.discard(level)
    sc = _sc()
    if r.ok:
        return _take_share(c, rec, r.data, sent=True)
    if isinstance(r, sc.NotAnswering):                   # the answer never came: keep the record, resend on Try again
        return {"ok": True, "state": "not_answering", "message": r.message, "pending": record_view(rec)}
    if resend and not _nothing_made(r):                  # the first upload may have arrived: keep the record and key
        raise _refusal(c, r)
    with _lock:                                          # the site (or this editor) refused: nothing was made
        delete_record(rec["level"])
        if keep_draft is not None:
            keep_draft["at"] = time.monotonic()
            DRAFTS[draft_id] = keep_draft                # the window keeps the choices; Confirm again makes a new key
    raise _refusal(c, r)


def _after_poll(c, rec, r):
    sc = _sc()
    if r.ok:
        return _take_share(c, rec, r.data, sent=False)
    if isinstance(r, sc.NotAnswering):
        return {"ok": True, "state": "not_answering", "message": r.message, "pending": record_view(rec),
                "retry_after": r.retry_after}
    if isinstance(r, sc.SiteError) and r.status == 404:
        with _lock:
            delete_record(rec["level"])
        return {"ok": True, "state": "gone", "message": NOT_KNOWN}
    raise _refusal(c, r)                                 # 401, 429, ...: the record stays for later


def _refusal(c, r):
    sc = _sc()
    msg = r.message or STRANGE
    extra = {}
    if isinstance(r, sc.SiteError):
        if r.retry_after:
            msg += " " + _wait_text(r.retry_after)
            extra["retry_after"] = r.retry_after
        d = r.details or {}
        url = siteopen.page_link({"page_url": d.get("page_url")}, c.origin) if isinstance(d, dict) else ""
        if url:
            extra["page_url"] = url
        if r.kind == "too_old":
            msg = TOO_OLD
    # the editor's own reply, never the site's status: the page keeps the window and the choices for every one
    return Refusal(msg, 409, site_code=getattr(r, "code", "") or "", **extra)


def _wait_text(seconds):
    m = max(1, math.ceil(seconds / 60))
    if m < 120:
        return f"(Wait about {m} minute{'s' if m != 1 else ''}.)"
    return f"(Wait about {math.ceil(m / 60)} hours.)"


def _take_share(c, rec, d, sent):
    """A Share from the site: store share_id while it is checking, delete the record in a final state."""
    sid = d.get("share_id") if isinstance(d, dict) else None
    state = d.get("state") if isinstance(d, dict) else None
    if not (isinstance(sid, str) and SHARE_ID_RE.match(sid) and isinstance(state, str)
            and re.fullmatch(r"[a-z][a-z_]{1,31}", state)) or (rec.get("share_id") and sid != rec["share_id"]):
        return {"ok": True, "state": "not_answering", "message": STRANGE, "pending": record_view(rec)}
    msg = _plain(d.get("message"))
    out = {"ok": True, "state": state, "message": msg, "share_id": sid,
           "already_shared": d.get("already_shared") is True}
    if state in ("ready", "refused", "failed"):
        with _lock:
            delete_record(rec["level"])
    if state == "ready":
        res = d.get("result") if isinstance(d.get("result"), dict) else {}
        warn = res.get("warnings") if isinstance(res.get("warnings"), list) else []
        out.update(page_url=_on_site(res.get("page_url"), c.origin),
                   slug=res.get("slug") if isinstance(res.get("slug"), str) and siteopen.SLUG_RE.match(res["slug"]) else "",
                   number=res.get("number") if _int(res.get("number")) else None, draft=res.get("draft") is True,
                   warnings=[_plain(w) for w in warn[:20] if isinstance(w, str)])
        out["message"] = msg or "Your level is on the site."
    elif state == "refused":
        ms = d.get("messages") if isinstance(d.get("messages"), list) else []
        out.update(messages=[_plain(m) for m in ms[:20] if isinstance(m, str)])
        out["message"] = msg or "The site did not take this level."
    elif state == "failed":
        out["message"] = msg or "The site could not check this level. Share it again."
    else:                                                # checking, or a state a newer site may add
        rec["share_id"] = sid
        SENT_IDS[rec["key"]] = sid                       # polls go on in this run even if the record cannot be saved
        try:
            with _lock:
                save_record(rec)
        except OSError as e:
            out["note"] = NOT_SAVED.format(record_dir(), e.strerror or type(e).__name__)
        pa = d.get("poll_after")
        qp = d.get("queue_position")
        out.update(poll_after=pa if _int(pa) and 2 <= pa <= 60 else POLL_DEFAULT,
                   queue_position=qp if _int(qp) and qp >= 0 else None, pending=record_view(rec))
        out["message"] = msg or "The site is checking your level."
    return out


def _on_site(url, origin):
    """A browser link on the configured site, else ""."""
    if isinstance(url, str) and origin and len(url) <= 300 and url.startswith(origin + "/") \
            and not any(c.isspace() or c in "\"'<>\\" for c in url):
        return url
    return ""
