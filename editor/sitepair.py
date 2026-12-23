# SPDX-License-Identifier: GPL-3.0-or-later
"""Pairing this editor with a member's account on the level site, and unpairing it (contract 4.1 and 4.3).

The local server's routes POST /api/site/pair, GET /api/site/pair and POST /api/site/unpair call this module. The
pairing works like the device code flow of RFC 8628:

1. start(): POST device/start through the site client. The site answers a secret device_code and a short user_code.
   The device_code stays in this module (never in a reply to the page, never in a log line).
2. A poll thread, owned by this module, sends POST device/token every `interval` seconds until the site answers with
   the token (stored at once by siteclient into the per-user pairing file), refuses, or the code expires. slow_down
   adds 5 s to the interval. While the site is not answering (edge pages, network failures, 5xx) it keeps going with
   the backoff of contract 8.2 and 8.4 (5 s doubling to 60 s), never past the code's expiry.
3. The page polls only view() (GET /api/site/pair): the state, the user code, the address to type it at, the time
   left, and the member's name once paired.

One pairing runs at a time. Closing the site window cancels it (cancel()); so does unpair(), a new start() after the
last one ended, and stop_all() when the server stops. A cancel that arrives while start() is still waiting for the
site's answer stops that pairing as soon as the answer comes (_cur["gen"]). A waiting pairing whose window has not
asked for its view for UNWATCHED seconds (the tab was closed or reloaded) ends by itself. A cancelled thread ends at its
next wait at once, or after the call it is making returns.

The race between a poll that is finishing and a cancel or an unpair is settled under the pairing store's lock: a
cancel sets its flag holding that lock, and the thread decides holding the same lock, after its token was saved,
whether it was cancelled meanwhile. If it was, the thread removes the pairing it saved (only if the store still holds
that very token) and tells the site to revoke it, so a cancelled pairing never stays behind in the editor.
"""
import math
import threading
import time

import sitelink

SLOW_DOWN = 5             # seconds added to the interval at each slow_down (contract 4.1, RFC 8628)
MAX_INTERVAL = 60         # the editor's choice: an interval the site asks for is used up to this
MAX_EXPIRES = 3600        # the editor's choice: a code is polled for at most this long, whatever the site says
SCALE = 1.0               # every wait and the expiry are multiplied by this (tests make it small)
JOIN = 5.0                # seconds stop_all() waits for a thread to end
UNWATCHED = 30.0          # the editor's choice: a waiting pairing nobody has looked at for this long is cancelled

WAITING, PAIRED, REFUSED, EXPIRED, ERROR, CANCELLED = "waiting", "paired", "refused", "expired", "error", "cancelled"
MSG = {
    REFUSED: "The pairing was refused on the site.",
    EXPIRED: "The code expired before the editor was allowed on the site. Get a new code to try again.",
    "invalid": "The site no longer knows this code. Get a new code to try again.",
    "bad_start": "The site's answer could not be used. Try again in a minute.",
    "already": "This editor is already paired. Unpair it first to pair with another account.",
    "stopping": "The editor is stopping.",
    "busy": "The site is not answering right now. The editor keeps trying until the code expires.",
    "starting": "The editor is already asking the site for a code. Wait a moment and try again.",
    "old_kept": "The editor is still paired with another site address and could not remove that pairing from its "
                "folder, {folder}, so it did not pair with this one. Check that no other program has that folder or "
                "its files open and that the disk is not full, then try again.",
    "untold": "The pairing was stopped after the site had allowed it. The site could not be told, so the pairing may "
              "still be listed on the site until you revoke it there.",
}

_lock = threading.Lock()          # _cur and every session's fields
_start_lock = threading.Lock()    # one start at a time
_cur = {"s": None, "stopping": False, "gen": 0, "notice": ""}   # gen: counts cancels; notice: shown by the window


def clock():
    return time.monotonic()


class _Recorder:
    """The pairing store as the poll thread's client sees it: the same file and lock, but save() remembers the token
    it wrote, so the thread can later remove exactly that pairing (TokenStore.delete_if) and nothing saved since."""

    def __init__(self, store, session):
        self._store, self._session = store, session

    def save(self, pairing):
        self._store.save(pairing)
        self._session.saved_token = pairing.token

    def __getattr__(self, name):
        return getattr(self._store, name)


class Session:
    """One pairing attempt. device_code and saved_token are never in view()."""

    def __init__(self, start, origin):
        self.device_code = start["device_code"]
        self.user_code = start["user_code"]
        self.address = _on_site(start["verification_uri"], origin) or origin + "/"
        self.open_url = _on_site(start["verification_uri_complete"], origin)
        self.interval = start["interval"]
        self.expires_at = clock() + start["expires_in"] * SCALE
        self.state, self.message, self.display_name, self.note = WAITING, "", "", ""
        self.cancel = threading.Event()
        self.saved_token = None
        self.thread = None
        self.seen = clock()                              # the last time the window asked for view()

    def end(self, state, message="", display_name=""):
        with _lock:
            if self.state == WAITING:
                self.state, self.message, self.display_name, self.note = state, message, display_name, ""

    def view(self):
        with _lock:
            left = max(0, math.ceil((self.expires_at - clock()) / SCALE)) if self.state == WAITING else 0
            v = {"ok": True, "state": self.state, "message": self.message}
            if self.state == WAITING:
                v.update(user_code=self.user_code, address=self.address, open_url=self.open_url or "",
                         seconds_left=left, note=self.note)
            if self.state == PAIRED:
                v["display_name"] = self.display_name
            return v


def _on_site(url, origin):
    """url when it is an address on the configured site (the same origin, then a path), else None."""
    if not (origin and isinstance(url, str) and len(url) <= 300 and not any(c.isspace() or ord(c) < 32 for c in url)):
        return None
    return url if url.startswith(origin + "/") else None


def _int(v, low, high):
    return v if isinstance(v, int) and not isinstance(v, bool) and low <= v <= high else None


def _check_start(d):
    """The DeviceStart answer, checked and with interval and expiry within the editor's bounds, or None."""
    import re
    import siteclient
    if not isinstance(d, dict):
        return None
    code, user = d.get("device_code"), d.get("user_code")
    exp = _int(d.get("expires_in"), 1, 10 ** 9)
    iv = _int(d.get("interval"), 1, 10 ** 9)
    if not (isinstance(code, str) and siteclient.DEVICE_CODE_RE.match(code) and isinstance(user, str)
            and re.fullmatch(r"[A-Z0-9]{2,8}(?:-[A-Z0-9]{2,8})?", user) and exp and iv
            and isinstance(d.get("verification_uri"), str) and isinstance(d.get("verification_uri_complete"), str)):
        return None
    return dict(d, expires_in=min(exp, MAX_EXPIRES), interval=min(iv, MAX_INTERVAL))


def _client_for(session, base):
    """A client like the editor's own (same site, pacing, waits and connection), whose store records what it saves."""
    import siteclient
    c = siteclient.Client(site_url=base.site_url, store=_Recorder(base.store, session), pacer=base.pacer,
                          sleep=base.sleep, clock=base.clock, connect=base.connect)
    c.contract = base.contract
    return c


def _store_lock(base):
    return base.store._lock


# ---------------------------------------------------------------- what the routes call

def view():
    """What the page may see of the pairing in progress (GET /api/site/pair), with "notice" when there is something
    the window should say whatever the state (the window asks for this every second while it shows a code)."""
    with _lock:
        s = _cur["s"]
        if s is not None:
            s.seen = clock()
        notice = _cur["notice"]
    v = s.view() if s is not None else {"ok": True, "state": "idle"}
    if notice:
        v["notice"] = notice
    return v


def start():
    """Start pairing (POST /api/site/pair). A pairing still waiting is given again (one at a time). Returns view(), or
    {"ok": True, "state": "error", "message": ...} when it could not start. A start while another one is still asking
    the site is refused at once (it does not wait behind it)."""
    if not _start_lock.acquire(blocking=False):
        return {"ok": True, "state": ERROR, "message": MSG["starting"]}
    try:
        return _start()
    finally:
        _start_lock.release()


def _start():
    with _lock:
        s = _cur["s"]
        stopping = _cur["stopping"]
        gen = _cur["gen"]
        _cur["notice"] = ""
    if stopping:
        return {"ok": True, "state": ERROR, "message": MSG["stopping"]}
    if s is not None and s.state == WAITING and not s.cancel.is_set():
        return s.view()
    base = sitelink.client()
    if not base.origin:
        return {"ok": True, "state": ERROR, "message": base.bad_site_url}
    if base.too_old:
        return {"ok": True, "state": ERROR,
                "message": "This editor is too old for the site. Update it to pair with the site."}
    if base.pairing() is not None:
        return {"ok": True, "state": ERROR, "message": MSG["already"]}
    other = _other_site(base)
    if other:
        return {"ok": True, "state": ERROR, "message": other}
    r = base.pair_start()
    if not r.ok:
        return {"ok": True, "state": ERROR, "message": r.message}
    d = _check_start(r.data)
    if d is None:
        return {"ok": True, "state": ERROR, "message": MSG["bad_start"]}
    s = Session(d, base.origin)
    c = _client_for(s, base)
    s.thread = threading.Thread(target=_run, args=(s, c, base), daemon=True, name="site-pairing")
    with _lock:
        if _cur["stopping"]:
            return {"ok": True, "state": ERROR, "message": MSG["stopping"]}
        if _cur["gen"] != gen:                           # cancelled (the window closed) while the site answered
            return {"ok": True, "state": CANCELLED, "message": ""}
        old = _cur["s"]
        _cur["s"] = s
        s.thread.start()                                 # under the lock: a cancel from now on finds this session
    if old is not None:
        _cancel(old, base)
    return view()


def _other_site(base):
    """A pairing stored for another site address is revoked there and removed before pairing with this one, so its
    token is not left behind. Returns a message for the window when that could not be done, else ""."""
    import sitetoken
    try:
        old = base.store.load()
    except Exception:                                    # noqa: BLE001 (a store that cannot be read: save says why)
        return ""
    if old is None or old.site_url == base.origin:
        return ""
    told = base.revoke(old).ok
    try:
        base.store.delete_if(old.token)
    except sitetoken.StoreError as e:                   # the system's reason goes to the log only
        print(f"site pairing: {e}", flush=True)
        return MSG["old_kept"].format(folder=base.store.folder)
    if not told:
        with _lock:
            _cur["notice"] = (f"The editor was paired with another site address ({old.site_url}). That pairing was "
                              "removed here, but that site could not be told, so it may still be listed there until "
                              "you revoke it there.")
    return ""


def cancel():
    """Cancel the pairing in progress, if any, and a start still waiting for the site (the site window was closed).
    Returns view()."""
    with _lock:
        s = _cur["s"]
        _cur["gen"] += 1
    if s is not None:
        _cancel(s, sitelink.client())
    return view()


def unpair():
    """Unpair (POST /api/site/unpair): cancel a pairing in progress, then DELETE token on the site and delete the
    stored pairing whatever the site answered (siteclient.Client.unpair). Returns a reply for the page: ok, message,
    and whether the site confirmed it."""
    base = sitelink.client()
    with _lock:
        s = _cur["s"]
        _cur["s"] = None
        _cur["gen"] += 1
    if s is not None:
        _cancel(s, base)
    r = base.unpair()
    return {"ok": bool(r.ok), "message": r.message, "was_paired": r.was_paired,
            "deleted_locally": r.deleted_locally, "revoked_on_site": r.revoked_on_site}


def stop_all(timeout=JOIN):
    """The server is stopping: no new pairing starts, the running one is cancelled and waited for (at most timeout
    seconds; its thread is a daemon, so it never keeps the editor's process alive)."""
    with _lock:
        _cur["stopping"] = True
        _cur["gen"] += 1
        s = _cur["s"]
    if s is not None:
        try:
            _cancel(s, sitelink.client())
        except Exception:                                # noqa: BLE001 (stopping goes on whatever)
            s.cancel.set()
        if s.thread is not None:
            s.thread.join(timeout)


def reset():
    """Forget the pairing in progress and allow starts again (tests: as a restart of the editor would)."""
    stop_all()
    with _lock:
        _cur["s"] = None
        _cur["stopping"] = False
        _cur["notice"] = ""


def _cancel(s, base):
    """Set the cancel flag under the store's lock, so a poll that is finishing sees it or has finished saving."""
    with _store_lock(base):
        s.cancel.set()
    s.end(CANCELLED)


# ---------------------------------------------------------------- the poll thread

def _run(s, c, base):
    try:
        _loop(s, c, base)
    except Exception:                                    # noqa: BLE001 (a thread never dies with a traceback)
        s.end(ERROR, "The pairing stopped because of an error in the editor. Try again.")


def _loop(s, c, base):
    import siteclient
    wait = s.interval
    streak = 0                                           # not-answering replies in a row
    while True:
        due = clock() + wait * SCALE
        while True:                                      # wait for the next poll, watching the window and the expiry
            now = clock()
            left = s.expires_at - now
            if left <= 0:
                s.end(EXPIRED, MSG[EXPIRED])
                return
            with _lock:
                idle = s.seen + UNWATCHED - now
            if idle <= 0:                                # the window was closed or reloaded without cancelling
                _cancel(s, base)
                return
            step = min(due - now, left, idle)
            if step <= 0:
                break
            if s.cancel.wait(step):
                return
        if clock() >= s.expires_at:
            s.end(EXPIRED, MSG[EXPIRED])
            return
        r = c.pair_poll(s.device_code)
        if r.ok:
            _finish_paired(s, c, r)
            return
        if s.cancel.is_set():
            return
        if isinstance(r, siteclient.NotAnswering) or (isinstance(r, siteclient.SiteError) and r.status >= 500):
            wait = max(s.interval, siteclient.backoff_delay(streak), _num(r.retry_after))
            streak += 1
            with _lock:
                s.note = MSG["busy"]
            continue
        streak = 0
        with _lock:
            s.note = ""
        if isinstance(r, siteclient.TooOld):
            base.too_old = True
            s.end(ERROR, r.message)
            return
        code = getattr(r, "code", "")
        if code == "authorization_pending":
            wait = s.interval
        elif code == "slow_down":
            s.interval = min(s.interval + SLOW_DOWN, MAX_INTERVAL)
            wait = s.interval
        elif isinstance(r, siteclient.SiteError) and r.status == 429:
            wait = max(s.interval, _num(r.retry_after))
        elif code == "access_denied":
            s.end(REFUSED, MSG[REFUSED])
            return
        elif code == "expired_token":
            s.end(EXPIRED, MSG[EXPIRED])
            return
        elif code == "invalid_device_code":
            s.end(EXPIRED, MSG["invalid"])
            return
        else:                                            # another refusal of the site, or of this editor (Refused)
            s.end(ERROR, r.message or MSG["bad_start"])
            return


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else 0


def _finish_paired(s, c, r):
    """The token is saved. Under the store's lock: if the pairing was cancelled meanwhile, take it back here; else it
    is the editor's pairing. Then, outside the lock (so cancel, unpair, start and stopping never wait on the site),
    one DELETE token tells the site; if it cannot be told, the window says so."""
    import sitetoken
    with _store_lock(c):
        if not s.cancel.is_set():
            s.end(PAIRED, display_name=r.data.get("display_name", ""))
            return
        cur = c.store.load()
        if s.saved_token is None or cur is None or cur.token != s.saved_token:
            return                                       # already removed (an unpair took it), or replaced
        try:
            c.store.delete_if(cur.token)                 # the store's lock is reentrant
        except sitetoken.StoreError as e:
            with _lock:
                _cur["notice"] = str(e)
    if not c.revoke(cur).ok:
        with _lock:
            _cur["notice"] = MSG["untold"]
