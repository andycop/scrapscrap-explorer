# SPDX-License-Identifier: GPL-3.0-or-later
"""The pairing with the level site: where the editor keeps its site token, and the value types that hide it.

Contract (site repository, contract/contract.md) 4.2 and 4.3. The project owner decided (2026-12-14) that the pairing
lives in the per-user system folder, not in the editor's own folder (which a player may zip up, copy or unzip to a
shared place):

  Linux    $XDG_CONFIG_HOME/scrapedit (default ~/.config/scrapedit)
  macOS    ~/Library/Application Support/scrapedit
  Windows  %APPDATA%\\scrapedit

The file is site-pairing.json. On Linux and macOS the folder is made private to the user (0700) and the file is
created with mode 0600 before any byte is written. Windows has no such modes: the file is private because %APPDATA%
is inside the user's own profile, whose access list admits only that user (and administrators); the editor sets no
access list of its own. The environment variable SCRAPEDIT_PAIRING_DIR names another folder (for tests).

Rules for the token, kept by this module and siteclient.py:
- it is held in a Token, whose repr and str hide it; only siteclient puts it into an Authorization header;
- it is never logged, never written anywhere but this file, never returned to the browser page (Pairing.public());
- it is sent only to the site it was issued for (Pairing.site_url, compared by siteclient before every token call).
"""
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

FILE_NAME = "site-pairing.json"
STORE_FORMAT = 1
TOKEN_RE = re.compile(r"^swt1_[A-Za-z0-9_-]{43}$")          # contract 4.2, openapi PairingToken.access_token
_POSIX = os.name == "posix"


class Token:
    """The site token. Its text is hidden from repr, str, format and logs; reveal() gives it to siteclient only."""
    __slots__ = ("_v",)

    def __init__(self, value):
        if not isinstance(value, str) or not TOKEN_RE.match(value):
            raise ValueError("not a site token")          # the value itself is never put in the message
        object.__setattr__(self, "_v", value)

    def __setattr__(self, k, v):
        raise AttributeError("Token is read-only")

    def reveal(self):
        return self._v

    def __repr__(self):
        return "Token(<hidden>)"

    __str__ = __repr__

    def __format__(self, spec):
        return repr(self)

    def __eq__(self, other):
        return isinstance(other, Token) and hmac.compare_digest(self._v, other._v)

    def __hash__(self):
        return hash(("Token", self._v[-8:]))

    def __reduce__(self):                                  # no pickling (a pickle would hold the text)
        raise TypeError("a site token cannot be pickled")


@dataclass(frozen=True)
class Pairing:
    """One stored pairing: the site it belongs to (an origin, "https://scrapscrap-explorer.com"), the token and what
    the site said about it. repr shows Token(<hidden>)."""
    site_url: str
    token: Token
    token_id: str
    member_id: str
    display_name: str
    scopes: tuple = field(default_factory=tuple)
    paired_at: str = ""

    def public(self):
        """What the editor's page may see (contract 4.3): never the token, never the token id."""
        return dict(paired=True, display_name=self.display_name, scopes=list(self.scopes), paired_at=self.paired_at,
                    site_url=self.site_url)


def default_dir():
    """The per-user folder for the pairing on this system (see the module text)."""
    env = os.environ.get("SCRAPEDIT_PAIRING_DIR")
    if env:
        return Path(env).expanduser()
    home = Path.home()
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        return (Path(base) if base else home / "AppData" / "Roaming") / "scrapedit"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "scrapedit"
    xdg = os.environ.get("XDG_CONFIG_HOME", "")
    return (Path(xdg) if xdg and os.path.isabs(xdg) else home / ".config") / "scrapedit"


class StoreError(Exception):
    """The pairing file could not be written or deleted. The message names the folder, never the token."""


class TokenStore:
    """The pairing file in one folder. load() never raises for a missing or unreadable file (it is then "not paired");
    save() and delete() raise StoreError when the disk refuses."""

    def __init__(self, folder=None):
        self.folder = Path(folder) if folder is not None else default_dir()
        self.file = self.folder / FILE_NAME
        self._lock = _lock_for(self.file)

    def __repr__(self):
        return f"TokenStore({str(self.folder)!r})"

    # ---- reading
    def load(self):
        """The stored Pairing, or None (no file, or a file that is not a valid pairing)."""
        try:
            raw = self.file.read_bytes()
        except OSError:
            return None
        if _POSIX:
            self._tighten()
        try:
            d = json.loads(raw.decode("utf-8"))
            if not isinstance(d, dict) or d.get("format") != STORE_FORMAT:
                return None
            scopes = d.get("scopes") or []
            if not (isinstance(d.get("site_url"), str) and isinstance(d.get("token_id"), str)
                    and isinstance(d.get("member_id"), str) and isinstance(d.get("display_name"), str)
                    and isinstance(scopes, list) and all(isinstance(s, str) for s in scopes)):
                return None
            return Pairing(site_url=d["site_url"], token=Token(d.get("access_token")), token_id=d["token_id"],
                           member_id=d["member_id"], display_name=d["display_name"], scopes=tuple(scopes),
                           paired_at=str(d.get("paired_at") or ""))
        except (ValueError, UnicodeDecodeError, RecursionError):     # RecursionError: a file nested too deep
            return None

    def load_for(self, site_url):
        """The stored Pairing if it belongs to this site (origin compared exactly), else None. A pairing made with
        another site address in the settings is not used (contract 4.3) and is left in place."""
        p = self.load()
        return p if p is not None and p.site_url == site_url else None

    # ---- writing
    def save(self, pairing):
        """Write the pairing atomically: a temporary file created private (0600 on Linux and macOS) before any byte is
        written, flushed to disk, then renamed over the old file."""
        if not isinstance(pairing, Pairing) or not isinstance(pairing.token, Token):
            raise TypeError("save() takes a Pairing")
        doc = dict(format=STORE_FORMAT, site_url=pairing.site_url, access_token=pairing.token.reveal(),
                   token_id=pairing.token_id, member_id=pairing.member_id, display_name=pairing.display_name,
                   scopes=list(pairing.scopes), paired_at=pairing.paired_at)
        data = (json.dumps(doc, indent=1) + "\n").encode("utf-8")
        with self._lock:
            self._save(data)

    def _save(self, data):
        try:
            self._make_folder()
            tmp = self.folder / f".{FILE_NAME}.{secrets.token_hex(6)}.tmp"
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(tmp, flags, 0o600)
            try:
                if _POSIX:
                    os.fchmod(fd, 0o600)                   # whatever the umask
                with os.fdopen(fd, "wb") as f:
                    fd = None
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                _replace(tmp, self.file)
            except BaseException:
                if fd is not None:
                    os.close(fd)
                try:
                    tmp.unlink()
                except OSError:
                    pass
                raise
        except OSError as e:
            raise StoreError(f"The pairing could not be saved in {self.folder}: {e.strerror or type(e).__name__}.") from None

    def delete(self):
        """Remove the pairing (and any left-over temporary file). Returns True if a pairing file was there."""
        with self._lock:
            return self._delete()

    def delete_if(self, token):
        """Remove the pairing only if it still holds this token (a Token), checked and removed under the same lock
        as save(), so a pairing saved meanwhile in this process is never removed. Returns True if it was removed."""
        with self._lock:
            cur = self.load()
            if cur is None or cur.token != token:
                return False
            self._delete()
            return True

    def _delete(self):
        had = self.file.exists()
        try:
            if had:
                self.file.unlink()
            for t in self.folder.glob(f".{FILE_NAME}.*.tmp"):
                t.unlink()
        except FileNotFoundError:
            pass
        except OSError as e:
            raise StoreError(f"The pairing in {self.folder} could not be deleted: {e.strerror or type(e).__name__}.") from None
        return had

    # ---- helpers
    def _make_folder(self):
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if _POSIX:
            os.chmod(self.folder, 0o700)                  # the folder is the editor's own: private to the user

    def _tighten(self):
        """A pairing file that someone made readable by others is made private again (Linux and macOS)."""
        try:
            if self.file.stat().st_mode & 0o077:
                os.chmod(self.file, 0o600)
        except OSError:
            pass


_LOCKS = {}
_LOCKS_LOCK = threading.Lock()


def _lock_for(file):
    """One lock per pairing file in this process, shared by every TokenStore on that file."""
    key = os.path.normcase(os.path.abspath(file))
    with _LOCKS_LOCK:
        return _LOCKS.setdefault(key, threading.RLock())


def _replace(src, dst, tries=20, wait=0.25):
    """os.replace, retried briefly on PermissionError (Windows: a virus scanner may hold a file just written)."""
    for i in range(tries):
        try:
            return os.replace(src, dst)
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(wait)
