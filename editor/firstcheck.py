# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether a version check is this editor's first of the day, the week and the month, kept without any identity.

The level site counts how many editors of each version are in use. It is told nothing that identifies a computer
or a person: no install id, no hash, no machine name, no folder. Instead the editor remembers, on this computer
only, the UTC date of the last version check the site answered, and tells the site with each check (GET info) only:

  Scrapworld-First   none, or the periods this check is the first of, from day, week, month, in that order with
                     ", " between: "day", "day, week", "day, month", "day, week, month". UTC calendar day, ISO week
                     (Monday start) and calendar month, each worked out by itself.
  Scrapworld-System  windows, macos or linux (not sent on any other system).
  Scrapworld-Kind    app for the packaged app, source for a run from source.
  Cache-Control      no-cache, only when Scrapworld-First is not none.

The site adds the flags to its daily totals. Siteclient.Client.info is the only caller.

What is stored (site-first-check.json, in the same per-user folder as the pairing, sitetoken.default_dir()):
  format         1
  last_answered  the UTC date ("2026-12-19") of the last check the site answered, or null when there is none yet

Rules:
- no date stored (a new install, or the first run of a version with this feature): all three flags;
- the date is moved only after the site answered the check (HTTP 200 with a valid body), never back: with a clock
  that went backwards the editor sends none and keeps the stored date;
- a file that cannot be read counts as no date stored; but the flags are sent only after the file was written once
  successfully just before the check, so an editor that cannot keep the date sends none, not the flags every time;
- one check at a time may carry the flags: a second check started while the first is unanswered sends none;
- nothing here raises, and nothing here waits on anything but one small local file.

Two data folders are two installs: the count is per per-user folder, so the app and a run from source by the same
user of one computer count once (they share the folder), and a copy started with SCRAPEDIT_PAIRING_DIR set to
another folder, or by another user, counts again.
"""
import json
import logging
import os
import secrets
import sys
import threading
from datetime import date, datetime, timezone
from pathlib import Path

log = logging.getLogger("scrapedit.site")

FILE_NAME = "site-first-check.json"
STATE_FORMAT = 1
NONE = "none"

_guard = threading.Lock()
_in_flight = set()      # state files with a check carrying flags under way
_answered = {}          # state file -> the last answered date this process knows (kept if the write after it failed)


def utc_today():
    return datetime.now(timezone.utc).date()


def flags(last, today):
    """The Scrapworld-First value for a check on `today` when the last answered check was on `last` (None: never)."""
    if last is None:
        return "day, week, month"
    if today <= last:                                    # the same day, or a clock that went backwards
        return NONE
    out = ["day"]
    if today.isocalendar()[:2] != last.isocalendar()[:2]:
        out.append("week")
    if (today.year, today.month) != (last.year, last.month):
        out.append("month")
    return ", ".join(out)


def system():
    """windows, macos or linux, or None on any other system (the header is then not sent)."""
    p = sys.platform
    return "windows" if p == "win32" else "macos" if p == "darwin" else "linux" if p.startswith("linux") else None


def kind():
    return "app" if getattr(sys, "frozen", False) else "source"


def fixed_headers():
    """The two headers that say what this editor runs as."""
    h = {"Scrapworld-Kind": kind()}
    s = system()
    if s:
        h["Scrapworld-System"] = s
    return h


class FirstCheck:
    """The stored date in one folder. begin() gives the headers for one check and a claim; done(claim, answered)
    ends it. folder None: nothing is kept, and every check sends none. today: a function giving the UTC date
    (tests)."""

    def __init__(self, folder=None, today=utc_today):
        self.file = (Path(folder) / FILE_NAME) if folder is not None else None
        self.today = today
        self._key = os.path.normcase(os.path.abspath(self.file)) if self.file is not None else None

    def load(self):
        """The stored date, or None (no file, or one that cannot be read or is not this format). Never raises."""
        try:
            d = json.loads(self.file.read_text(encoding="utf-8"))
            if isinstance(d, dict) and d.get("format") == STATE_FORMAT and isinstance(d.get("last_answered"), str):
                return date.fromisoformat(d["last_answered"])
        except (OSError, ValueError, UnicodeDecodeError, AttributeError, TypeError):
            pass
        return None

    def _save(self, day):
        """Write the date atomically (a temporary file renamed over the old one). Raises OSError."""
        folder = self.file.parent
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = folder / f".{FILE_NAME}.{secrets.token_hex(6)}.tmp"
        try:
            tmp.write_text(json.dumps({"format": STATE_FORMAT, "last_answered": day.isoformat() if day else None},
                                      indent=1) + "\n", encoding="utf-8")
            os.replace(tmp, self.file)
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass

    def begin(self):
        """(headers, claim) for one check. claim is None when the check carries no flags."""
        headers = {"Scrapworld-First": NONE}
        claim = None
        try:
            headers.update(fixed_headers())
            if self.file is None:
                return headers, None
            with _guard:
                if self._key in _in_flight:
                    return headers, None
                today = self.today()
                last = self.load()
                known = _answered.get(self._key)
                if known is not None and (last is None or known > last):
                    last = known
                value = flags(last, today)
                if value == NONE:
                    return headers, None
                self._save(last)                         # proves the date can be kept; OSError: send none
                _in_flight.add(self._key)
                claim = today
            headers["Scrapworld-First"] = value
            headers["Cache-Control"] = "no-cache"
        except Exception as e:                           # noqa: BLE001 (the state never breaks the version check)
            log.info("first check: the state could not be read or written (%s); sending none", type(e).__name__)
            return {"Scrapworld-First": NONE, **{k: v for k, v in headers.items() if k.startswith("Scrapworld-")
                                                 and k != "Scrapworld-First"}}, None
        return headers, claim

    def done(self, claim, answered):
        """End a check begun with begin(). answered: the site answered it (HTTP 200 with a valid body)."""
        if claim is None:
            return
        try:
            with _guard:
                _in_flight.discard(self._key)
                if not answered:
                    return
                known = _answered.get(self._key)
                if known is None or claim > known:
                    _answered[self._key] = claim
                last = self.load()
                if last is None or claim > last:
                    self._save(claim)
        except Exception as e:                           # noqa: BLE001
            log.info("first check: the date could not be stored (%s)", type(e).__name__)
