# SPDX-License-Identifier: GPL-3.0-or-later
"""The first-check headers of the version check (editor/firstcheck.py, sent by siteclient.Client.info) against the
fake site on 127.0.0.1 (fakesite.py): which flags go on which day, what is stored and when, what happens when the
state cannot be read or written, two checks at once, and the exact set of headers GET info carries. Dates are given
to the code; nothing here waits for a real day to pass. A guard fails the run if anything tries to reach an address
that is not this computer.

Run: python -I editor/tests/test_firstcheck.py
"""
import json
import os
import re
import sys
import threading
import uuid
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402
import fakesite  # noqa: E402
from fakesite import FakeSite, Reply, edge, error  # noqa: E402

fakesite.guard_network()
EDITOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EDITOR))
ROOT = needs.temp_root("scrapedit-firstcheck-test-")
os.environ["SCRAPEDIT_PAIRING_DIR"] = str(ROOT / "never-used")      # no test may touch the real per-user folder
import firstcheck as fc  # noqa: E402
import release  # noqa: E402
import siteclient as sc  # noqa: E402
import sitetoken  # noqa: E402

failures, passed = [], 0
ALL_REQUESTS = []


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


class Day:
    """The date the code is told it is."""

    def __init__(self, d):
        self.d = date.fromisoformat(d)

    def __call__(self):
        return self.d

    def set(self, d):
        self.d = date.fromisoformat(d)


def new_folder():
    return ROOT / f"state-{uuid.uuid4().hex[:8]}"


def client(fake, folder, day):
    clk = Clock()
    return sc.Client(site_url=fake.origin, store=sitetoken.TokenStore(folder),
                     first=fc.FirstCheck(folder, today=day), pacer=sc.Pacer(clock=clk, sleep=clk.sleep),
                     sleep=clk.sleep, clock=clk, connect_timeout=2, read_timeout=5, long_read_timeout=5, deadline=10,
                     long_deadline=10)


def sent(fake):
    """(Scrapworld-First, Cache-Control) of the last request the fake saw."""
    q = fake.requests[-1]
    return q.headers.get("scrapworld-first"), q.headers.get("cache-control")


def stored(folder):
    try:
        return json.loads((folder / fc.FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def ask(c, fake, day, d):
    day.set(d)
    r = c.info(force=True)
    return r, sent(fake)[0]


fs = FakeSite()

# ================================================================ the flags, as a function of two dates
D = date.fromisoformat
cases = [
    (None, "2026-12-19", "day, week, month", "no date stored"),
    ("2026-12-19", "2026-12-19", "none", "the same day"),
    ("2026-12-18", "2026-12-19", "day", "the next day, same week and month (Friday to Saturday)"),
    ("2026-12-20", "2026-12-21", "day, week", "Sunday to Monday: a new ISO week"),
    ("2026-11-30", "2026-12-01", "day, month", "Monday to Tuesday across a month end: a new month, the same week"),
    ("2026-11-29", "2026-12-01", "day, week, month", "a new week and a new month"),
    ("2026-12-31", "2027-01-01", "day, month", "the year boundary inside one ISO week (2026-W53)"),
    ("2027-01-03", "2027-01-04", "day, week", "the first Monday of 2027: ISO week 2027-W01 starts"),
    ("2024-12-29", "2024-12-30", "day, week", "Monday 2024-12-30 is already ISO week 2025-W01"),
    ("2024-12-30", "2025-01-01", "day, month", "2024-12-30 and 2025-01-01 are both in ISO week 2025-W01"),
    ("2025-12-19", "2026-12-19", "day, week, month", "a year later, the same week number and month number"),
    ("2026-01-05", "2026-02-05", "day, week, month", "a month later"),
    ("2026-12-19", "2026-12-18", "none", "the clock went back a day"),
    ("2026-12-19", "2025-01-01", "none", "the clock went back a long way"),
]
for last, today, want, what in cases:
    got = fc.flags(D(last) if last else None, D(today))
    check(f"flags: {what}: {want}", got == want, got)
allowed = {"none", "day", "day, week", "day, month", "day, week, month"}
check("flags: only the five values of the contract ever come out",
      {fc.flags(D(a) if a else None, D(b)) for a, b, _, _ in cases} <= allowed)

# ================================================================ a fresh state, then the days that follow
folder = new_folder()
day = Day("2026-12-16")                                  # a Wednesday
c = client(fs, folder, day)
check("fresh: no state file before the first check", stored(folder) is None)
r = c.info()
q = fs.requests[-1]
check("fresh: the check is answered", r.ok, repr(r))
check("fresh: first of day, week and month", sent(fs) == ("day, week, month", "no-cache"), sent(fs))
check("fresh: the stored state is the format and the UTC date, and nothing else",
      stored(folder) == {"format": 1, "last_answered": "2026-12-16"}, stored(folder))
check("fresh: the folder holds only the state file (no temporary file left)",
      sorted(p.name for p in folder.iterdir()) == [fc.FILE_NAME], sorted(p.name for p in folder.iterdir()))
want_names = ["accept-encoding", "cache-control", "host", "scrapworld-contract", "scrapworld-editor",
              "scrapworld-first", "scrapworld-kind", "scrapworld-system", "user-agent"]
names = sorted(k.lower() for k, _ in q.header_items)
check("exact headers of a first check: Host, Accept-Encoding, User-Agent, the two contract headers, the three "
      "first-check headers and Cache-Control", names == want_names, names)
check("  with these values", q.headers["user-agent"] == "scrapedit"
      and q.headers["scrapworld-editor"] == release.RELEASE and q.headers["scrapworld-contract"] == "1.3"
      and q.headers["accept-encoding"] == "identity" and q.headers["scrapworld-kind"] == "source"
      and q.headers["scrapworld-system"] == fc.system() and q.headers["cache-control"] == "no-cache", q.headers)
check("  and the query is the platform only", list(q.query) == ["platform"], q.query)
state_text = (folder / fc.FILE_NAME).read_text(encoding="utf-8")
check("the state file names no folder, user or machine",
      not any(w and w.lower() in state_text.lower() for w in (str(Path.home()), os.environ.get("USER", ""),
                                                             os.environ.get("USERNAME", ""))), state_text)

r, f = ask(c, fs, day, "2026-12-16")
q = fs.requests[-1]
check("the same day: none, and no Cache-Control", r.ok and sent(fs) == ("none", None), sent(fs))
names = sorted(k.lower() for k, _ in q.header_items)
check("exact headers of a later check: the same without Cache-Control",
      names == [n for n in want_names if n != "cache-control"], names)
check("the next day: day", ask(c, fs, day, "2026-12-17")[1] == "day" and sent(fs)[1] == "no-cache", sent(fs))
check("  and the date moved", stored(folder)["last_answered"] == "2026-12-17", stored(folder))
check("a new week (Monday): day, week", ask(c, fs, day, "2026-12-21")[1] == "day, week", sent(fs))
check("the year boundary (Friday 2027-01-01, the same ISO week as Thursday): day, month",
      ask(c, fs, day, "2026-12-31")[1] == "day, week" and ask(c, fs, day, "2027-01-01")[1] == "day, month", sent(fs))
check("the ISO week across the year boundary: 2027-01-03 is still 2026-W53, 2027-01-04 starts 2027-W01",
      ask(c, fs, day, "2027-01-03")[1] == "day" and ask(c, fs, day, "2027-01-04")[1] == "day, week", sent(fs))
check("a new month in the same week (Monday 2027-05-31 to Tuesday 2027-06-01): day, month",
      ask(c, fs, day, "2027-05-31")[1] == "day, week, month" and ask(c, fs, day, "2027-06-01")[1] == "day, month",
      sent(fs))

# a restart: another client reading the same folder
c2 = client(fs, folder, day)
check("after a restart on the same day: none", ask(c2, fs, day, "2027-06-01")[1] == "none", sent(fs))
check("after a restart on a later day: day", ask(c2, fs, day, "2027-06-02")[1] == "day", sent(fs))

# ================================================================ the clock went backwards
check("clock backwards: none", ask(c2, fs, day, "2027-05-20")[1] == "none" and sent(fs)[1] is None, sent(fs))
check("  and the stored date did not move back", stored(folder)["last_answered"] == "2027-06-02", stored(folder))
check("  still none on the stored day", ask(c2, fs, day, "2027-06-02")[1] == "none", sent(fs))
check("  and day again the day after it", ask(c2, fs, day, "2027-06-03")[1] == "day", sent(fs))

# ================================================================ a failed answer, then a good one
folder = new_folder()
day = Day("2026-12-16")
c = client(fs, folder, day)
n = len(fs.requests)
fs.push("GET", "info", edge(503), edge(503), edge(503))
r = c.info()
check("edge answers only: not answered, after three tries", isinstance(r, sc.NotAnswering)
      and len(fs.requests) == n + 3, repr(r))
check("  every try carried the flags", all(q.headers.get("scrapworld-first") == "day, week, month"
                                           for q in fs.requests[n:]), [q.headers for q in fs.requests[n:]])
check("  and no date is stored", (stored(folder) or {}).get("last_answered") is None, stored(folder))
fs.push("GET", "info", error(503, "site_busy", "The site is busy."))
r = c.info()
check("the site's own error: the flags went, no date is stored", isinstance(r, sc.SiteError)
      and sent(fs)[0] == "day, week, month" and (stored(folder) or {}).get("last_answered") is None, repr(r))
bad = fakesite.example("info.response")
del bad["editor"]
fs.push("GET", "info", Reply(200, bad))
r = c.info()
check("200 with a body that is not the site's Info: not an answer, no date is stored", isinstance(r, sc.NotAnswering)
      and sent(fs)[0] == "day, week, month" and (stored(folder) or {}).get("last_answered") is None, repr(r))
fs.push("GET", "info", Reply(200, "<html>", ctype="text/html", contract=None), Reply(200, fakesite.example("info.response")))
r = c.info()
check("an edge page and then the site's answer: answered on the second try, with the flags", r.ok and r.tries == 2
      and sent(fs)[0] == "day, week, month", repr(r))
check("  now the date is stored", stored(folder) == {"format": 1, "last_answered": "2026-12-16"}, stored(folder))
check("  and the next check says none", ask(c, fs, day, "2026-12-16")[1] == "none", sent(fs))
unreachable = sc.Client(site_url="http://127.0.0.1:1", store=sitetoken.TokenStore(new_folder()),
                        first=fc.FirstCheck(f2 := new_folder(), today=day), pacer=sc.Pacer(gap=0), connect_timeout=2)
r = unreachable.info()
check("no site at the address: not answering, no date stored, nothing raised", isinstance(r, sc.NotAnswering)
      and (stored(f2) or {}).get("last_answered") is None, repr(r))

# ================================================================ a state that cannot be read
for what, text in (("not JSON", "{{{"), ("another format", '{"format": 2, "last_answered": "2026-12-16"}'),
                   ("a date that is none", '{"format": 1, "last_answered": "2026-13-45"}'),
                   ("not an object", '["2026-12-16"]'), ("bytes that are not text", None)):
    folder = new_folder()
    folder.mkdir(parents=True)
    if text is None:
        (folder / fc.FILE_NAME).write_bytes(b"\xff\xfe\x00\x80")
    else:
        (folder / fc.FILE_NAME).write_text(text, encoding="utf-8")
    day = Day("2026-12-16")
    c = client(fs, folder, day)
    r = c.info()
    check(f"corrupt state ({what}): counted as no date, all three flags", r.ok and sent(fs)[0] == "day, week, month",
          sent(fs))
    check("  and written afresh", stored(folder) == {"format": 1, "last_answered": "2026-12-16"}, stored(folder))

# ================================================================ a state that cannot be written
blocker = ROOT / "a-file-not-a-folder"
blocker.write_text("x", encoding="utf-8")
day = Day("2026-12-16")
c = client(fs, blocker / "state", day)
r = c.info()
check("unwritable state: the check still works", r.ok, repr(r))
check("  and says none, not the flags", sent(fs) == ("none", None), sent(fs))
check("  again none on the next day (never the flags over and over)", ask(c, fs, day, "2026-12-17")[1] == "none",
      sent(fs))
check("  the other two headers still go", fs.requests[-1].headers.get("scrapworld-kind") == "source"
      and fs.requests[-1].headers.get("scrapworld-system") == fc.system(), fs.requests[-1].headers)

folder = new_folder()
day = Day("2026-12-16")


class FailsAfter(fc.FirstCheck):
    """The date can be kept before the check, and the write after the answer fails (a disk that filled meanwhile)."""
    writes = 0

    def _save(self, d):
        type(self).writes += 1
        if d is not None:
            raise OSError("no space")
        super()._save(d)


clk = Clock()
c = sc.Client(site_url=fs.origin, store=sitetoken.TokenStore(folder), first=FailsAfter(folder, today=day),
              pacer=sc.Pacer(clock=clk, sleep=clk.sleep), sleep=clk.sleep, clock=clk)
r = c.info()
check("the write after the answer fails: the check still works, with the flags once", r.ok
      and sent(fs)[0] == "day, week, month" and stored(folder) == {"format": 1, "last_answered": None}, stored(folder))
check("  and this run of the editor does not send them again that day", ask(c, fs, day, "2026-12-16")[1] == "none",
      sent(fs))

clk = Clock()
c = sc.Client(site_url=fs.origin, store=sc._Held(None), pacer=sc.Pacer(clock=clk, sleep=clk.sleep), sleep=clk.sleep,
              clock=clk)
check("a client whose store has no folder keeps no date and says none", c.info().ok and sent(fs) == ("none", None),
      sent(fs))


class Raises(fc.FirstCheck):
    def load(self):
        raise RuntimeError("unexpected")


clk = Clock()
c = sc.Client(site_url=fs.origin, store=sitetoken.TokenStore(new_folder()), first=Raises(new_folder(), today=day),
              pacer=sc.Pacer(clock=clk, sleep=clk.sleep), sleep=clk.sleep, clock=clk)
check("an unexpected error in the state: the check still works and says none", c.info().ok
      and sent(fs) == ("none", None), sent(fs))

# ================================================================ two checks at once
folder = new_folder()
day = Day("2026-12-16")
a, b = client(fs, folder, day), client(fs, folder, day)          # two clients on one folder, as two threads would be
n = len(fs.requests)
fs.push("GET", "info", Reply(200, fakesite.example("info.response"), delay=0.6),
        Reply(200, fakesite.example("info.response"), delay=0.6))
out = []
threads = [threading.Thread(target=lambda cl=cl: out.append(cl.info(force=True))) for cl in (a, b, a, b)]
for t in threads:
    t.start()
for t in threads:
    t.join(30)
got = sorted(q.headers.get("scrapworld-first") for q in fs.requests[n:])
check("the race: four checks at once are all answered", len(out) == 4 and all(r.ok for r in out), out)
check("  and exactly one carried the flags", got == ["day, week, month", "none", "none", "none"], got)
check("  the date is stored once", stored(folder) == {"format": 1, "last_answered": "2026-12-16"}, stored(folder))
check("  no claim is left behind: the next day's check carries day", ask(a, fs, day, "2026-12-17")[1] == "day",
      sent(fs))

folder = new_folder()
a = client(fs, folder, day)
n = len(fs.requests)
fs.push("GET", "info", Reply(200, edge(200).body, ctype="text/html", contract=None, delay=0.6))
t = threading.Thread(target=lambda: out.append(a.info(force=True)))
box = []
t2 = threading.Thread(target=lambda: box.append(sc.Client.info(a, force=True)))
t.start()
t.join(0.2)
t2.start()
t.join(30)
t2.join(30)
got = [q.headers.get("scrapworld-first") for q in fs.requests[n:]]
check("a check started while a flagged one is unanswered says none", got.count("none") >= 1
      and got[0] == "day, week, month", got)

# ================================================================ system and kind
real_platform, had_frozen = sys.platform, getattr(sys, "frozen", None)
try:
    for plat, want in (("win32", "windows"), ("darwin", "macos"), ("linux", "linux"), ("linux2", "linux"),
                       ("freebsd14", None), ("cygwin", None), ("sunos5", None)):
        sys.platform = plat
        h = fc.fixed_headers()
        check(f"system on {plat}: {want or 'header not sent'}", fc.system() == want
              and h.get("Scrapworld-System") == want and ("Scrapworld-System" in h) == (want is not None), h)
finally:
    sys.platform = real_platform
check("kind from source: source", fc.kind() == "source")
try:
    sys.frozen = True
    check("kind in the packaged app: app", fc.kind() == "app")
    folder = new_folder()
    c = client(fs, folder, Day("2026-12-16"))
    c.info()
    check("  and the check says so", fs.requests[-1].headers.get("scrapworld-kind") == "app", fs.requests[-1].headers)
finally:
    if had_frozen is None:
        del sys.frozen
    else:
        sys.frozen = had_frozen

# ================================================================ only GET info carries them; nothing identifying
n = len(fs.requests)
c = client(fs, new_folder(), Day("2026-12-16"))
c.levels()
c.level_version("seven-cranes", 2)
c.pair_start()
others = [k for q in fs.requests[n:] for k in q.headers
          if k in ("scrapworld-first", "scrapworld-system", "scrapworld-kind", "cache-control")]
check("the other calls carry none of the four headers", len(fs.requests) == n + 3 and others == [], others)

ALL_REQUESTS += fs.requests
info_requests = [q for q in ALL_REQUESTS if q.path.endswith("/info")]
allowed_names = set(want_names)
extra = sorted({k for q in info_requests for k in q.headers} - allowed_names)
check(f"no GET info of this run ({len(info_requests)}) carried any header beyond the expected set", extra == [], extra)
import getpass  # noqa: E402
import socket  # noqa: E402
try:
    who = getpass.getuser()
except Exception:                                        # noqa: BLE001
    who = ""
secrets_ = [w for w in (socket.gethostname(), who, str(Path.home()), str(ROOT)) if w and len(w) >= 4]
leaks = [(w, q.target) for q in info_requests for w in secrets_
         if any(w.lower() in str(v).lower() for v in list(q.headers.values()) + [q.target]
                if not str(v).startswith("127.0.0.1"))]
check("no GET info carried the machine's name, the user's name, the home folder or the data folder", not leaks,
      leaks[:3])
errs = []
for q in ALL_REQUESTS:
    errs += fakesite.check_request(q)
check("every request made here matches the pinned contract (the header values included)", not errs, errs[:5])
p = [fakesite._resolve(x) for x in fakesite.operation("GET", fakesite.PREFIX + "info")[1]["parameters"]]
by = {x["name"]: x for x in p if x["in"] == "header"}
check("the pinned contract names the three headers as optional, and takes these values and no other word",
      all(by.get(k, {}).get("required") is False for k in ("Scrapworld-First", "Scrapworld-System", "Scrapworld-Kind"))
      and all(re.search(by["Scrapworld-First"]["schema"]["pattern"], v) for v in allowed)
      and not any(re.search(by["Scrapworld-First"]["schema"]["pattern"], v) for v in ("", "year", "none, day"))
      and set(by["Scrapworld-System"]["schema"]["enum"]) == {"windows", "macos", "linux"}
      and set(by["Scrapworld-Kind"]["schema"]["enum"]) == {"app", "source"}, by)

# ================================================================ the guard
check("nothing tried to reach an address off this computer", fakesite.BLOCKED == [], fakesite.BLOCKED)
check("the real per-user folder was never used", not (ROOT / "never-used").exists())
try:
    fs.stop()
except Exception:                                        # noqa: BLE001
    pass
print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
