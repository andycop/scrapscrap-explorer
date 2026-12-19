# SPDX-License-Identifier: GPL-3.0-or-later
"""The editor's client for the level site: every call the editor makes to the site goes through Client._call.

Written to the editor-site contract (site repository, contract/contract.md, contract 1.3, with the edge rules of the
proposed 1.4 section 8.4, and the two browse calls of contract 1.4: GET levels and a version's preview). A pinned copy of its openapi.yaml is in docs/site-contract/. Nothing in this module runs on
import, and the editor's local server does not use it yet: the editor still makes no network call of its own.

The site address is the setting "site_url" in the editor's config.json (default https://scrapscrap-explorer.com).
It must be https, except http://127.0.0.1 and http://localhost (a test site on this computer). A Client can also be
made with site_url given directly (tests). The pairing token is kept by sitetoken.TokenStore.

What every call does (Client._call):
- sends exactly: Host, Accept-Encoding: identity, User-Agent: scrapedit, Scrapworld-Contract, Scrapworld-Editor
  (release.RELEASE), plus
  Authorization on token calls and the body headers (Content-Type, Content-Length, Idempotency-Key) where needed;
  GET info alone also carries Scrapworld-First, Scrapworld-System and Scrapworld-Kind (and Cache-Control: no-cache
  with a first check), which identify no computer and no person: see firstcheck.py;
- the token goes only to the site it was paired with, and only over https (or loopback http);
- follows at most one 308, only to the configured origin or https://scrapscrap-explorer.com, and never repeats a token
  call to any origin other than the paired one; no other redirect is followed (http.client follows none by itself);
- timeouts: 10 s to connect, 30 s for each read (120 s for a share upload and a file download), and a deadline for the
  whole reply; reply bodies are capped (CAP_JSON, or the file's stated size);
- classifies every reply into a Result: Ok, SiteError (the site answered with its error body), TooOld (426), Refused
  (this editor refused before or instead of calling) or NotAnswering (network failure, timeout, or a reply that is not
  from the site's API: no Scrapworld-Contract header, not JSON, a 200 challenge page, an HTML 403...);
- an edge reply is never parsed as a result and never drops the token; a pressed call is tried again after it, with
  backoff (5 s, then 10 s; PRESSED_TRIES tries in all), a Retry-After of up to BACKOFF_MAX seconds is honoured;
- calls start at least GAP seconds apart (one Pacer for the whole process);
- no call raises at its caller for an expected failure.

Contract points read conservatively are marked "CONTRACT:" below.
"""
import hashlib
import http.client
import io
import json
import logging
import os
import re
import secrets
import socket
import ssl
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from urllib.parse import quote, urlencode, urljoin, urlsplit

import firstcheck
import release
import sitetoken

log = logging.getLogger("scrapedit.site")

CANONICAL = "https://scrapscrap-explorer.com"     # contract principle 4: the canonical address and the default
DEFAULT_SITE_URL = CANONICAL
API_PREFIX = "/scrapworld-api/v1/"
USER_AGENT = "scrapedit"
CONTRACT_BASE = "1.3"     # the contract version sent until GET info says the site serves CONTRACT_BUILT
CONTRACT_BUILT = "1.4"    # this client also follows the edge rules proposed for 1.4 (section 8.4)
LOOPBACK = ("127.0.0.1", "localhost")

CONNECT_TIMEOUT = 10.0    # contract 8.1
READ_TIMEOUT = 30.0
LONG_READ_TIMEOUT = 120.0  # POST shares (contract 8.1); also the file download (the editor's choice)
JSON_DEADLINE = 60.0      # the whole reply of an ordinary call must arrive within this (the editor's choice)
LONG_DEADLINE = 180.0     # the whole reply of a share upload or a file download (the editor's choice)
CAP_JSON = 1 << 20        # 1 MiB: no JSON reply of the contract comes near it (the editor's choice)
CAP_PREVIEW = 2 << 20     # 2 MiB: a level's preview image (the editor's choice)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
GAP = 1.0                 # seconds between the starts of two calls (8.4 rule 3)
BACKOFF_FIRST = 5.0       # 8.4 rule 2: 5 s, doubling, at most 60 s
BACKOFF_MAX = 60.0
PRESSED_TRIES = 3         # tries of a call the player pressed for, when the edge answers (so waits of 5 s and 10 s)
INFO_MAX_AGE = 24 * 3600  # contract 2.1.3: GET info cached for the session, at most 24 hours

NOT_ANSWERING = "The site is not answering right now. Try again in a minute."
WRONG_ADDRESS = f"The site address in the editor's settings (site_url in config.json) should be {CANONICAL}."
NO_LONGER_PAIRED = "This editor is no longer paired with the site. Pair again to share or report plays."
NOT_PAIRED = "This editor is not paired with the site."
UNTOLD = "The site could not be told, so the pairing may still be listed on the site until you revoke it there."
BAD_LINK = "This link does not name a level on the site."

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
SHARE_ID_RE = re.compile(r"^sh_[A-Za-z0-9]{8,32}$")
DEVICE_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
API_PATH_RE = re.compile(r"^/scrapworld-api/v1/[A-Za-z0-9/_.-]{1,200}$")
CONTRACT_RE = re.compile(r"^1\.[0-9]{1,3}$")
CURSOR_RE = re.compile(r"^[A-Za-z0-9._:~-]{1,31}$")      # a next_cursor of GET levels (opaque, at most 31 characters)
CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
SHARE_FIELDS = frozenset(("content_hash", "file_sha256", "update_of", "remix_of", "categories", "licence",
                          "editor_version"))
# CONTRACT: 4.3 names only 401 token_revoked as "revoked on the site". token_invalid (401, a token the site does not
# know, for example one expired after 12 months unused) is read the same way: it can never work again. Both only when
# the reply carries Scrapworld-Contract and the uniform error body (8.4 rule 1).
DROP_TOKEN_CODES = frozenset(("token_revoked", "token_invalid"))
_CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f‎‏‪-‮⁦-⁩]")


# ---------------------------------------------------------------- results

@dataclass(frozen=True)
class Result:
    """Base of every answer. ok is True only for Ok and a completed Unpaired. message is one plain sentence for the
    player (site text is plain text: show it with textContent, never as HTML)."""
    ok = False
    kind = "result"
    message: str = ""
    tries: int = 1                    # requests made for this call (more than 1 only after an edge answer, 8.4)
    unclear_before: bool = False      # an earlier try of this call got no definite answer, so it may have arrived


@dataclass(frozen=True)
class Ok(Result):
    """The site's API answered with success. data: the JSON object, the file's bytes (download), or None (204)."""
    ok = True
    kind = "ok"
    status: int = 200
    data: object = None
    contract: str = ""

    def __repr__(self):
        d = f"{len(self.data)} bytes" if isinstance(self.data, (bytes, bytearray)) else type(self.data).__name__
        return f"Ok(status={self.status}, data=<{d}>)"


@dataclass(frozen=True)
class SiteError(Result):
    """The site's API answered with its error body (contract 7). code is an open set: show message for any code.
    token_dropped: this answer made the editor delete its stored pairing (401 token_revoked or token_invalid)."""
    kind = "site_error"
    status: int = 0
    code: str = ""
    retry_after: object = None
    details: object = None
    request_id: str = ""
    token_dropped: bool = False


@dataclass(frozen=True)
class TooOld(SiteError):
    """426 editor_too_old: the site's features are off for this editor; the pairing is kept (contract 2.1.4, 3)."""
    kind = "too_old"
    latest_version: str = ""
    download_page_url: str = ""


@dataclass(frozen=True)
class NotAnswering(Result):
    """No answer from the site's API (contract 8.1, 8.4): reason is one of network, timeout, certificate, edge (a reply
    without the contract header, or not JSON or not the expected type), redirect, too_large (a reply over its cap),
    hash_mismatch (a downloaded file that is not the one described). Never drops the token. retry_after: seconds,
    from a Retry-After header, if any."""
    kind = "not_answering"
    reason: str = "network"
    status: object = None
    retry_after: object = None


@dataclass(frozen=True)
class Refused(Result):
    """This editor refused before calling the site, or instead of following it (code: bad_site_url, bad_link,
    bad_request, not_paired, wrong_address, too_large, bad_file_url, store_failed)."""
    kind = "refused"
    code: str = ""


@dataclass(frozen=True)
class Unpaired(Result):
    """The outcome of unpair(): the pairing file is deleted whatever the site said (deleted_locally), and
    revoked_on_site says whether the site confirmed it. ok is True when nothing is stored any more."""
    kind = "unpaired"
    deleted_locally: bool = False
    revoked_on_site: bool = False
    was_paired: bool = False

    @property
    def ok(self):
        return self.deleted_locally or not self.was_paired


# ---------------------------------------------------------------- helpers

def backoff_delay(attempt):
    """Seconds to wait before try attempt + 2 after an edge reply: 5, 10, 20, 40, 60, 60, ... (8.4 rule 2). Also for
    the two poll loops of later stages (8.2: back off to at most 60 s while the site is not answering)."""
    return min(BACKOFF_FIRST * (2 ** max(0, int(attempt))), BACKOFF_MAX)


def this_platform():
    """The platform name the contract uses: linux, windows or macos."""
    return "windows" if sys.platform == "win32" else "macos" if sys.platform == "darwin" else "linux"


def check_site_url(url):
    """(origin, None) for an acceptable site address, else (None, message). The origin is "scheme://host[:port]",
    lower case, without a default port. https only; plain http for 127.0.0.1 and localhost (contract principle 4)."""
    msg = (f"The site address in the editor's settings (site_url) is not usable: it must be an https address such as "
           f"{CANONICAL}.")
    if not isinstance(url, str) or not url or len(url) > 200 or any(c.isspace() for c in url):
        return None, msg
    try:
        u = urlsplit(url)
        port = u.port
    except ValueError:
        return None, msg
    host = (u.hostname or "").lower()
    if u.scheme not in ("https", "http") or not host or u.username or u.password or u.query or u.fragment \
            or u.path not in ("", "/"):
        return None, msg
    if u.scheme == "http" and host not in LOOPBACK:
        return None, msg
    if ":" in host:                                      # the editor's choice: no IPv6 address, a host name instead
        return None, msg[:-1] + ", with a host name rather than an IPv6 address."
    default = 443 if u.scheme == "https" else 80
    return f"{u.scheme}://{host}" + (f":{port}" if port and port != default else ""), None


def _origin(scheme, host, port):
    default = 443 if scheme == "https" else 80
    return f"{scheme}://{host.lower()}" + (f":{port}" if port and port != default else "")


def configured_site_url():
    """The site_url setting from config.json, or the default. Never raises."""
    try:
        import paths
        v = paths.config().get("site_url")
    except Exception:                                    # noqa: BLE001 (a broken settings file is reported elsewhere)
        v = None
    return v if isinstance(v, str) and v.strip() else DEFAULT_SITE_URL


def plain(text, limit=300):
    """Site text made safe to show as one plain line: control and direction override characters removed, cut to
    limit characters. Still shown with textContent, never as HTML."""
    return _CONTROL.sub("", str(text))[:limit].strip()


_tls = {}


def tls_context():
    """The system's trusted certificates; certifi only where the system store is empty (python.org Python on macOS
    before "Install Certificates.command" has run). Decision D5 option a."""
    if "ctx" not in _tls:
        ctx = ssl.create_default_context()
        if not ctx.cert_store_stats().get("x509_ca"):
            vp = ssl.get_default_verify_paths()
            has_dir = False
            try:
                has_dir = bool(vp.capath) and os.path.isdir(vp.capath) and any(os.scandir(vp.capath))
            except OSError:
                pass
            has_file = bool(vp.cafile) and os.path.isfile(vp.cafile)
            if not (has_dir or has_file):
                try:
                    import certifi
                    ctx.load_verify_locations(certifi.where())
                except (ImportError, OSError, ssl.SSLError):
                    pass
        _tls["ctx"] = ctx
    return _tls["ctx"]


def _connect(scheme, host, port, timeout):
    """A new connection (not yet opened). Tests replace Client.connect to aim a host at a local fake site."""
    if scheme == "https":
        return http.client.HTTPSConnection(host, port, timeout=timeout, context=tls_context())
    return http.client.HTTPConnection(host, port, timeout=timeout)


class _Held:
    """A pairing store holding one pairing in memory and never changing anything (Client.revoke)."""

    def __init__(self, pairing):
        self._pairing = pairing

    def load_for(self, site_url):
        return self._pairing if self._pairing.site_url == site_url else None

    def delete_if(self, token):
        return False


class Pacer:
    """Spaces the starts of calls at least gap seconds apart, for every Client in this process (8.4 rule 3)."""

    def __init__(self, gap=GAP, clock=time.monotonic, sleep=time.sleep):
        self.gap, self.clock, self.sleep = gap, clock, sleep
        self._lock = threading.Lock()
        self._last = None

    def wait_turn(self):
        with self._lock:
            now = self.clock()
            if self._last is not None and now - self._last < self.gap:
                self.sleep(self.gap - (now - self._last))
                now = self.clock()
            self._last = now


PACER = Pacer()


class _Timeout(Exception):
    pass


class _TooLarge(Exception):
    pass


class _DeadlineReader(io.RawIOBase):
    """The reading side of a socket that never waits past the whole-reply deadline: each receive waits at most the
    read timeout or the time left, whichever is shorter, and none starts after the deadline."""

    def __init__(self, sock, deadline, read_timeout):
        super().__init__()
        self._sock, self._deadline, self._read_timeout = sock, deadline, read_timeout
        self._raw = sock.makefile("rb", buffering=0)    # the socket's own reader: keeps the socket open while in use

    def readable(self):
        return True

    def readinto(self, b):
        left = self._deadline - time.monotonic()
        if left <= 0:
            raise _Timeout
        self._sock.settimeout(min(self._read_timeout, left))
        try:
            return self._raw.readinto(b)
        except (socket.timeout, TimeoutError):
            if time.monotonic() >= self._deadline:
                raise _Timeout from None
            raise

    def close(self):
        try:
            self._raw.close()
        finally:
            super().close()


class _DeadlineSocket:
    """A connected socket whose makefile() (what http.client reads the status line, headers and body through) is a
    _DeadlineReader, so a reply dripped a byte at a time, headers included, ends at the deadline."""

    def __init__(self, sock, deadline, read_timeout):
        self._sock, self._deadline, self._read_timeout = sock, deadline, read_timeout

    def makefile(self, mode="r", *a, **k):
        if mode != "rb":
            raise ValueError("only binary reading")
        return io.BufferedReader(_DeadlineReader(self._sock, self._deadline, self._read_timeout))

    def __getattr__(self, name):
        return getattr(self._sock, name)


@dataclass
class _Raw:
    status: int
    headers: dict
    body: bytes = b""
    url: tuple = field(default_factory=tuple)


def _retry_after(v):
    try:
        n = int(str(v).strip())
        return n if 0 <= n <= 7 * 24 * 3600 else None
    except (TypeError, ValueError):
        return None


def _reject_constant(name):
    raise ValueError(f"{name} is not allowed")


def _parse_json(body):
    try:
        return json.loads(body.decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None


# ---------------------------------------------------------------- the client

class Client:
    """One client per site address. Every method returns a Result and never raises for an expected failure.

    site_url: None reads the setting (configured_site_url()). store: a sitetoken.TokenStore (default: the per-user
    folder). pacer, sleep, clock: injectable for tests. connect(scheme, host, port, timeout) -> an http.client
    connection: injectable for tests. first: a firstcheck.FirstCheck (default: one in the store's folder; a store
    without a folder keeps no date, and GET info then says Scrapworld-First: none)."""

    def __init__(self, site_url=None, store=None, pacer=None, sleep=time.sleep, clock=time.monotonic, connect=None,
                 first=None, connect_timeout=CONNECT_TIMEOUT, read_timeout=READ_TIMEOUT, long_read_timeout=LONG_READ_TIMEOUT,
                 deadline=JSON_DEADLINE, long_deadline=LONG_DEADLINE):
        self.site_url = configured_site_url() if site_url is None else site_url
        self.origin, self.bad_site_url = check_site_url(self.site_url)
        self.store = store if store is not None else sitetoken.TokenStore()
        self.first = first if first is not None else firstcheck.FirstCheck(getattr(self.store, "folder", None))
        self.pacer = pacer or PACER
        self.sleep, self.clock = sleep, clock
        self.connect = connect or _connect
        self.connect_timeout, self.read_timeout, self.long_read_timeout = connect_timeout, read_timeout, long_read_timeout
        self.deadline, self.long_deadline = deadline, long_deadline
        self.contract = CONTRACT_BASE
        self.too_old = False           # set by a 426, or by GET info saying too_old; cleared by GET info otherwise
        self._info = None
        self._info_at = None
        self._lock = threading.Lock()

    def __repr__(self):
        return f"Client({self.site_url!r})"

    # ---- the contract's calls

    def info(self, platform=None, max_age=INFO_MAX_AGE, force=False):
        """GET info (contract 2.1), never with the token. Ok.data is the Info object; data["editor"]["status"] is
        current, update_available, too_old, or a newer value to treat as current. Cached for max_age seconds."""
        with self._lock:
            if not force and self._info is not None and self.clock() - self._info_at < max_age:
                return self._info
        # whether this is the first check of the day, week and month, and what the editor runs as (firstcheck.py);
        # the date is moved only by an answer of the site: HTTP 200 with a valid body
        first_headers, claim = self.first.begin()
        answered = False
        try:
            r = self._call("GET", "info", query={"platform": platform or this_platform()},
                           extra_headers=first_headers)
            ed = None
            if r.ok:
                d = r.data
                ed = d.get("editor") if isinstance(d, dict) else None
                if not (isinstance(ed, dict) and isinstance(ed.get("status"), str)
                        and isinstance(ed.get("message"), str)
                        and isinstance(d.get("contract_max"), str) and CONTRACT_RE.match(d["contract_max"])):
                    return NotAnswering(message=NOT_ANSWERING, reason="edge", status=r.status)
                answered = r.status == 200
        finally:
            self.first.done(claim, answered)
        if r.ok:
            with self._lock:
                self._info, self._info_at = r, self.clock()
                self.too_old = ed["status"] == "too_old"
                # D4 option a: send 1.4 once the site serves it, else 1.3
                self.contract = CONTRACT_BUILT if _ver(d["contract_max"]) >= _ver(CONTRACT_BUILT) else CONTRACT_BASE
        return r

    def level_version(self, slug, version):
        """GET levels/{slug}/versions/{version} (contract 2.2). version: a whole number from 1, or "current"."""
        if not _slug_ok(slug) or not _version_ok(version):
            return Refused(message=BAD_LINK, code="bad_link")
        return self._call("GET", f"levels/{slug}/versions/{version}")

    def version_by_hash(self, content_hash):
        """GET versions/by-hash/{content_hash} (contract 2.4). 404 version_not_found is a SiteError."""
        if not isinstance(content_hash, str) or not HEX64_RE.match(content_hash):
            return Refused(message="That is not a content hash (64 lowercase hex digits).", code="bad_request")
        return self._call("GET", f"versions/by-hash/{content_hash}")

    def download(self, version, max_bytes=None, tries=PRESSED_TRIES):
        """GET the world file a LevelVersion (the Ok.data of level_version or version_by_hash) describes (contract
        2.3). Refuses a file_url that is not a path under the prefix on this origin, and a size_bytes above max_bytes
        (default worldfile.MAX_FILE) without downloading. Reads at most size_bytes; a longer body, a shorter one or a
        SHA-256 other than file_sha256 is NotAnswering (hash_mismatch or too_large). Ok.data is the bytes, not yet
        checked as a world file (the caller runs worldfile's full check next). tries: as _call (1: no retry)."""
        v = version if isinstance(version, dict) else {}
        url, sha, size = v.get("file_url"), v.get("file_sha256"), v.get("size_bytes")
        if not (isinstance(url, str) and API_PATH_RE.match(url) and ".." not in url.split("/")
                and isinstance(sha, str) and HEX64_RE.match(sha)
                and isinstance(size, int) and not isinstance(size, bool) and size >= 1):
            return Refused(message="The site's description of this level is not usable, so it was not downloaded.",
                           code="bad_file_url")
        if max_bytes is None:
            try:
                import worldfile
                max_bytes = worldfile.MAX_FILE
            except Exception:                            # noqa: BLE001 (no raw exception for the caller)
                log.warning("site download: the world file size limit could not be read")
                return Refused(message="This editor could not check the level's size, so it was not downloaded.",
                               code="too_large")
        if size > max_bytes:
            return Refused(message="This level is too large for this editor, so it was not downloaded.",
                           code="too_large")
        r = self._call("GET", url, expect="zip", cap=size, long=True, tries=tries)
        if r.ok and (len(r.data) != size or hashlib.sha256(r.data).hexdigest() != sha):
            return NotAnswering(message=NOT_ANSWERING, reason="hash_mismatch", status=r.status)
        return r

    def levels(self, cursor=None, limit=None, tries=1):
        """GET levels (contract 2.11, from 1.4): one page of the levels the site lists, sort newest (the only value
        this editor sends). Never with the token, even when paired. cursor: a next_cursor the site gave, passed back
        unchanged; limit: 1 to 50 (None: the site's default). Ok.data is the LevelList as the site sent it (the
        caller checks the items)."""
        query = {"sort": "newest"}
        if limit is not None:
            if not (isinstance(limit, int) and not isinstance(limit, bool) and 1 <= limit <= 50):
                return Refused(message="That is not a page size the site takes.", code="bad_request")
            query["limit"] = limit
        if cursor is not None:
            if not (isinstance(cursor, str) and CURSOR_RE.match(cursor)):
                return Refused(message="That is not a page of the site's list.", code="bad_request")
            query["cursor"] = cursor
        return self._call("GET", "levels", query=query, tries=tries)

    def preview(self, slug, number, tries=1):
        """GET levels/{slug}/versions/{number}/preview (contract 2.12, from 1.4): the version's preview image, never
        with the token. Ok.data is the PNG's bytes (at most CAP_PREVIEW, with the PNG signature)."""
        if not _slug_ok(slug) or not (isinstance(number, int) and not isinstance(number, bool) and number >= 1):
            return Refused(message=BAD_LINK, code="bad_link")
        r = self._call("GET", f"levels/{slug}/versions/{number}/preview", expect="png", cap=CAP_PREVIEW, tries=tries)
        if r.ok and not r.data.startswith(PNG_SIGNATURE):
            return NotAnswering(message=NOT_ANSWERING, reason="edge", status=r.status)
        return r

    def pair_start(self):
        """POST device/start with an empty object (contract 4.1 step 1). Ok.data is DeviceStart; its device_code is
        secret (kept by the local server, never sent to the page)."""
        return self._call("POST", "device/start", json_body={})

    def pair_poll(self, device_code):
        """One POST device/token (contract 4.1 step 4). Not retried here: the caller's poll loop waits interval
        seconds (backoff_delay while not answering). On success the token is stored at once and Ok.data is
        Pairing.public() (no token); pending, slow_down, access_denied, expired_token and invalid_device_code come
        back as SiteError with that code."""
        if not isinstance(device_code, str) or not DEVICE_CODE_RE.match(device_code):
            return Refused(message="The pairing code is not usable. Start pairing again.", code="bad_request")
        r = self._call("POST", "device/token", json_body={"device_code": device_code}, tries=1)
        if not r.ok:
            return r
        d = r.data
        m = d.get("member") if isinstance(d, dict) else None
        scopes = d.get("scopes")
        try:
            if not (d.get("token_type") == "Bearer" and isinstance(d.get("token_id"), str) and isinstance(m, dict)
                    and isinstance(m.get("member_id"), str) and isinstance(m.get("display_name"), str)
                    and isinstance(scopes, list) and all(isinstance(s, str) for s in scopes)):
                raise ValueError
            token = sitetoken.Token(d.get("access_token"))
        except ValueError:
            return NotAnswering(message=NOT_ANSWERING, reason="edge", status=r.status)
        pairing = sitetoken.Pairing(site_url=self.origin, token=token, token_id=d["token_id"],
                                    member_id=m["member_id"], display_name=plain(m["display_name"], 64),
                                    scopes=tuple(scopes), paired_at=_utc_now())
        try:
            self.store.save(pairing)
        except sitetoken.StoreError as e:                # the site issued a token the editor cannot keep: revoke it
            told = self.revoke(pairing).ok
            return Refused(message=f"{e} " + ("The site was told to forget this pairing." if told else UNTOLD),
                           code="store_failed")
        return Ok(status=r.status, data=pairing.public(), contract=r.contract)

    def pairing(self):
        """The stored pairing for this site (sitetoken.Pairing) or None. Never raises."""
        return self.store.load_for(self.origin) if self.origin else None

    def revoke(self, pairing):
        """One DELETE token (contract 4.3) with the token of `pairing`, a pairing that is not (or no longer) the stored
        one, sent only to the site address it was made for. No retry, no change to the stored pairing. Ok when the
        site confirmed it, or answered that the token is no longer valid."""
        held = _Held(pairing)
        c = Client(site_url=pairing.site_url, store=held, pacer=self.pacer, sleep=self.sleep, clock=self.clock,
                   connect=self.connect, connect_timeout=self.connect_timeout, read_timeout=self.read_timeout,
                   deadline=self.deadline)
        if c.origin != pairing.site_url:
            return Refused(message="The pairing's site address is not usable.", code="wrong_address")
        c.contract = self.contract
        r = c._call("DELETE", "token", token=True, expect="empty", tries=1)
        if isinstance(r, SiteError) and r.status == 401 and r.code in DROP_TOKEN_CODES:
            return Ok(status=r.status, data=None, contract=r.contract)
        return r

    def unpair(self):
        """DELETE token, then delete the stored pairing whatever the answer (contract 4.3). Works offline. A pairing
        stored for another site address is deleted without a call (its token is never sent to this site)."""
        stored = self.store.load()
        if stored is None:
            return Unpaired(message=NOT_PAIRED, was_paired=False)
        revoked = False
        if self.origin and stored.site_url == self.origin:
            r = self._call("DELETE", "token", token=True, expect="empty")
            revoked = r.ok or (isinstance(r, SiteError) and r.status == 401 and r.code in DROP_TOKEN_CODES)
        try:
            self.store.delete()
        except sitetoken.StoreError as e:
            return Unpaired(message=str(e), was_paired=True, revoked_on_site=revoked)
        msg = ("This editor is no longer paired with the site." if revoked else
               "This editor is no longer paired. The site could not be told, so the pairing may stay listed under "
               "Paired editors on the site until you revoke it there.")
        return Unpaired(message=msg, was_paired=True, deleted_locally=True, revoked_on_site=revoked)

    def share_upload(self, file_bytes, meta, idempotency_key, max_upload_bytes=None):
        """POST shares (contract 2.8): multipart with exactly the parts meta (a ShareRequest, exactly its seven
        fields) and file. idempotency_key: a UUID made when the player pressed Share, reused for every resend of the
        same bytes (8.3). Retried after an edge reply with the same key and bytes. Ok.data is the Share.
        max_upload_bytes: None takes limits.max_upload_bytes from the last GET info this client read, if any; a file
        over it is refused without sending."""
        try:
            key = str(uuid.UUID(str(idempotency_key)))
        except ValueError:
            return Refused(message="The share has no valid key. Press Share again.", code="bad_request")
        if not isinstance(file_bytes, (bytes, bytearray)) or not file_bytes:
            return Refused(message="There is no world file to share.", code="bad_request")
        if not isinstance(meta, dict) or set(meta) != SHARE_FIELDS:
            return Refused(message="The share request is not complete.", code="bad_request")
        if meta.get("file_sha256") != hashlib.sha256(file_bytes).hexdigest():
            return Refused(message="The world file changed after it was prepared. Press Share again.",
                           code="bad_request")
        if max_upload_bytes is None:
            max_upload_bytes = self._cached_upload_cap()
        if max_upload_bytes is not None and len(file_bytes) > max_upload_bytes:
            return Refused(message="This level's file is larger than the site accepts.", code="too_large")
        try:
            body, ctype = multipart(meta, bytes(file_bytes))
        except (TypeError, ValueError, RecursionError):  # a meta value JSON cannot hold
            return Refused(message="The share request is not complete.", code="bad_request")
        return self._call("POST", "shares", raw_body=body, content_type=ctype, token=True, long=True,
                          extra_headers={"Idempotency-Key": key})

    def _cached_upload_cap(self):
        """limits.max_upload_bytes from the cached GET info, or None when info has not been read (no call is made
        here; the site still refuses a file over its cap)."""
        with self._lock:
            info = self._info.data if self._info is not None else None
        lim = info.get("limits") if isinstance(info, dict) else None
        cap = lim.get("max_upload_bytes") if isinstance(lim, dict) else None
        return cap if isinstance(cap, int) and not isinstance(cap, bool) and cap >= 1 else None

    def share_status(self, share_id):
        """One GET shares/{share_id} (contract 2.9). Not retried here (the caller polls after poll_after seconds)."""
        if not isinstance(share_id, str) or not SHARE_ID_RE.match(share_id):
            return Refused(message="That is not a share id.", code="bad_request")
        return self._call("GET", f"shares/{share_id}", token=True, tries=1)

    # ---- the one request function

    def _call(self, method, path, *, query=None, json_body=None, raw_body=None, content_type=None, token=False,
              extra_headers=None, expect="json", cap=CAP_JSON, long=False, tries=PRESSED_TRIES):
        """Make one contract call, with the edge backoff of 8.4 rule 2 for up to `tries` tries, and classify it."""
        try:
            return self._call_inner(method, path, query=query, json_body=json_body, raw_body=raw_body,
                                    content_type=content_type, token=token, extra_headers=extra_headers,
                                    expect=expect, cap=cap, long=long, tries=tries)
        except Exception as e:                           # noqa: BLE001 (no raw exception for the caller; the token is
            log.warning("site call %s %s failed: %s", method, path, type(e).__name__)   # never in these texts)
            return NotAnswering(message=NOT_ANSWERING, reason="network")

    def _call_inner(self, method, path, *, query, json_body, raw_body, content_type, token, extra_headers, expect,
                    cap, long, tries):
        if not self.origin:
            return Refused(message=self.bad_site_url, code="bad_site_url")
        pairing = None
        if token:
            pairing = self.store.load_for(self.origin)
            if pairing is None:
                return Refused(message=NOT_PAIRED, code="not_paired")
        full = path if path.startswith(API_PREFIX) else API_PREFIX + path
        if query:
            full += "?" + urlencode(query)
        headers = {"User-Agent": USER_AGENT, "Scrapworld-Contract": self.contract,
                   "Scrapworld-Editor": release.RELEASE}
        body = None
        if json_body is not None:
            body = json.dumps(json_body, separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif raw_body is not None:
            body = raw_body
            headers["Content-Type"] = content_type
        if extra_headers:
            headers.update(extra_headers)
        attempt = 0
        while True:
            r = self._once(method, full, headers, body, pairing, expect, cap, long)
            if isinstance(r, NotAnswering) and r.reason == "edge" and attempt + 1 < tries:
                wait = backoff_delay(attempt)
                if r.retry_after is not None:
                    if r.retry_after > BACKOFF_MAX:
                        break
                    wait = max(wait, r.retry_after)
                log.info("site call %s %s: edge reply, trying again in %.0f s", method, path, wait)
                self.sleep(wait)
                attempt += 1
                continue
            break
        if attempt:                                      # every retry follows an edge answer (no definite answer)
            r = replace(r, tries=attempt + 1, unclear_before=True)
        if isinstance(r, TooOld):
            self.too_old = True
        if pairing is not None and isinstance(r, SiteError) and r.status == 401 and r.code in DROP_TOKEN_CODES:
            r = self._drop_token(r, pairing)
        log.info("site call %s %s: %s %s", method, path, r.kind, getattr(r, "status", "") or getattr(r, "code", ""))
        return r

    def _drop_token(self, r, pairing):
        """Delete the stored pairing after 401 token_revoked or token_invalid, if it is still the one sent."""
        try:
            if self.store.delete_if(pairing.token):     # checked and deleted under the store's lock
                return replace(r, token_dropped=True, message=NO_LONGER_PAIRED)
        except sitetoken.StoreError as e:
            return replace(r, message=f"{NO_LONGER_PAIRED} {e}")
        return r

    def _once(self, method, full, headers, body, pairing, expect, cap, long):
        """One request, following at most one allowed 308. Returns a Result."""
        u = urlsplit(self.origin)
        scheme, host, port = u.scheme, u.hostname, u.port or (443 if u.scheme == "https" else 80)
        target = full
        for hop in range(2):
            if pairing is not None:
                if _origin(scheme, host, port) != pairing.site_url:        # never reached: checked at the redirect
                    return Refused(message=WRONG_ADDRESS, code="wrong_address")
                hdrs = dict(headers, Authorization="Bearer " + pairing.token.reveal())
            else:
                hdrs = headers
            self.pacer.wait_turn()
            try:
                raw = self._exchange(scheme, host, port, method, target, hdrs, body, cap, long)
            except _Timeout:
                return NotAnswering(message=NOT_ANSWERING, reason="timeout")
            except _TooLarge:
                return NotAnswering(message=NOT_ANSWERING, reason="too_large")
            except ssl.SSLCertVerificationError:
                return NotAnswering(message="The site's certificate could not be checked. " + NOT_ANSWERING,
                                    reason="certificate")
            except (socket.timeout, TimeoutError):
                return NotAnswering(message=NOT_ANSWERING, reason="timeout")
            except (OSError, http.client.HTTPException, ValueError):
                return NotAnswering(message=NOT_ANSWERING, reason="network")
            if raw.status == 308 and hop == 0:
                loc = raw.headers.get("location", "")
                nu = urlsplit(urljoin(f"{_origin(scheme, host, port)}{target}", loc))
                try:
                    nport = nu.port or (443 if nu.scheme == "https" else 80)
                except ValueError:
                    return NotAnswering(message=NOT_ANSWERING, reason="redirect", status=308)
                nhost = (nu.hostname or "").lower()
                norigin = _origin(nu.scheme, nhost, nport) if nu.scheme in ("http", "https") and nhost else ""
                if norigin not in (self.origin, CANONICAL) or nu.username or nu.password:
                    return Refused(message=WRONG_ADDRESS, code="wrong_address")
                if pairing is not None and norigin != pairing.site_url:
                    # contract principle 4: a token call redirected to another origin is not repeated
                    return Refused(message=WRONG_ADDRESS, code="wrong_address")
                if not nu.path.startswith(API_PREFIX):
                    return NotAnswering(message=NOT_ANSWERING, reason="redirect", status=308)
                scheme, host, port = nu.scheme, nhost, nport
                target = nu.path + (f"?{nu.query}" if nu.query else "")
                continue
            if 300 <= raw.status < 400:                  # a second 308, or any other redirect: not followed, not retried
                return NotAnswering(message=NOT_ANSWERING, reason="redirect", status=raw.status)
            return self._classify(raw, expect)
        return NotAnswering(message=NOT_ANSWERING, reason="redirect", status=308)

    def _exchange(self, scheme, host, port, method, target, headers, body, cap, long):
        if scheme != "https" and host not in LOOPBACK:
            raise ValueError("plain http to a site that is not on this computer")
        read_timeout = self.long_read_timeout if long else self.read_timeout
        deadline = time.monotonic() + (self.long_deadline if long else self.deadline)
        conn = self.connect(scheme, host, port, self.connect_timeout)
        try:
            conn.connect()
            if conn.sock is not None:
                conn.sock.settimeout(read_timeout)
            # Accept-Encoding: identity is sent (http.client adds it): the site's front end answers a request with no
            # Accept-Encoding header with its own challenge page, not the site (seen on the live site, 2026-12-16)
            conn.putrequest(method, quote(target, safe="/?=&-_.~%"))
            for k, v in headers.items():
                conn.putheader(k, v)
            if body is not None or method in ("POST", "PUT"):
                conn.putheader("Content-Length", str(len(body or b"")))
            conn.endheaders(body)
            if conn.sock is not None:
                conn.sock = _DeadlineSocket(conn.sock, deadline, read_timeout)    # status line and headers too
            resp = conn.getresponse()
            hdrs = {k.lower(): v for k, v in resp.getheaders()}
            if resp.status != 308 and (hdrs.get("content-length") or "").strip().isdigit() \
                    and int(hdrs["content-length"]) > cap:
                raise _TooLarge                          # refused before reading the body
            chunks, got = [], 0
            limit = cap if resp.status != 308 else 64 * 1024
            while True:
                if time.monotonic() > deadline:
                    raise _Timeout
                c = resp.read1(65536)
                if not c:
                    break
                got += len(c)
                if got > limit:
                    if resp.status == 308:
                        break
                    raise _TooLarge
                chunks.append(c)
            return _Raw(status=resp.status, headers=hdrs, body=b"".join(chunks))
        finally:
            conn.close()

    def _classify(self, raw, expect):
        """Contract 8.1 and 8.4 rule 1: only a reply with the Scrapworld-Contract header and the expected content
        type is from the API; anything else is "not answering", whatever its status."""
        st, h = raw.status, raw.headers
        ra = _retry_after(h.get("retry-after"))
        contract = h.get("scrapworld-contract", "").strip()
        ctype = h.get("content-type", "").split(";")[0].strip().lower()
        if not CONTRACT_RE.match(contract):
            return NotAnswering(message=NOT_ANSWERING, reason="edge", status=st, retry_after=ra)
        if 200 <= st < 300:
            if expect == "empty":
                return Ok(status=st, data=None, contract=contract)
            if expect in ("zip", "png"):
                if ctype == ("application/zip" if expect == "zip" else "image/png"):
                    return Ok(status=st, data=raw.body, contract=contract)
                return NotAnswering(message=NOT_ANSWERING, reason="edge", status=st, retry_after=ra)
            d = _parse_json(raw.body) if ctype == "application/json" else None
            if isinstance(d, dict):
                return Ok(status=st, data=d, contract=contract)
            return NotAnswering(message=NOT_ANSWERING, reason="edge", status=st, retry_after=ra)
        if st >= 400 and ctype == "application/json":
            d = _parse_json(raw.body)
            e = d.get("error") if isinstance(d, dict) else None
            if isinstance(e, dict) and isinstance(e.get("code"), str) and CODE_RE.match(e["code"]) \
                    and isinstance(e.get("message"), str):
                ra_body = e.get("retry_after")
                ra = ra_body if isinstance(ra_body, int) and not isinstance(ra_body, bool) and ra_body >= 0 else ra
                details = e.get("details") if isinstance(e.get("details"), dict) else None
                msg = plain(e["message"]) or f"The site refused this ({e['code']})."
                common = dict(message=msg, status=st, code=e["code"], retry_after=ra, details=details,
                              request_id=plain(e.get("request_id") or "", 40))
                if st == 426:
                    dd = details or {}
                    return TooOld(**common, latest_version=plain(dd.get("latest_version") or "", 20),
                                  download_page_url=plain(dd.get("download_page_url") or "", 300))
                return SiteError(**common)
        return NotAnswering(message=NOT_ANSWERING, reason="edge", status=st, retry_after=ra)


# ---------------------------------------------------------------- small pieces

def multipart(meta, file_bytes):
    """(body, content type) of the POST shares body: exactly the parts meta (application/json) and file
    (application/zip). CONTRACT: the file part's filename is not specified; a fixed "world.scrapworld" is sent (no
    level name, no path)."""
    while True:
        b = "scrapedit-" + secrets.token_hex(16)
        if b.encode() not in file_bytes:
            break
    m = json.dumps(meta, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    body = b"".join([
        f"--{b}\r\n".encode(),
        b'Content-Disposition: form-data; name="meta"\r\nContent-Type: application/json\r\n\r\n', m, b"\r\n",
        f"--{b}\r\n".encode(),
        b'Content-Disposition: form-data; name="file"; filename="world.scrapworld"\r\n'
        b"Content-Type: application/zip\r\n\r\n", file_bytes, b"\r\n",
        f"--{b}--\r\n".encode()])
    return body, f"multipart/form-data; boundary={b}"


def _slug_ok(s):
    return isinstance(s, str) and bool(SLUG_RE.match(s))


def _version_ok(v):
    return v == "current" or (isinstance(v, int) and not isinstance(v, bool) and v >= 1)


def _ver(s):
    a, b = s.split(".")
    return int(a), int(b)


def _utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
