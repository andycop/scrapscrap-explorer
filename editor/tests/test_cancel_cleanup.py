# SPDX-License-Identifier: GPL-3.0-or-later
"""What a cancelled build leaves, when the tidying up after it meets trouble. No game files, no build: the builder's
own work (tools/build_level.py _build) and the server's build (server.run_build) are replaced by stand-ins.

  1. the work folder (tools/build_level.py build, remove_work): removed after a cancel; a removal that fails at first
     is tried again and then succeeds; one that keeps failing leaves the build cancelled, not crashed, with the
     folder's path in the result ("leftover") and in the log, and the previous build untouched
  2. build_input after a cancel (server.restore_after_cancel): put back whole when nothing is in the way; when a file
     cannot be written the previous record alone is put back and the level's state is the previous build's; when the
     record cannot be written either, or there was none, the record is marked interrupted or removed; it never raises
     and the record never says "building" afterwards unless nothing at all can be written, and a cancelled build is
     never installable or up to date because of it; the message for the pages
  3. the routes: a cancelled build request answers 200 with cancelled true; GET /api/build/progress then says that
     the last build of that level was cancelled, and not cancelled after a build that finished; a build request is
     refused with 503 once the app's window is closing (server.refuse_builds), without touching the level, and
     taken again after refuse_builds(None)

Run: python -I editor/tests/test_cancel_cleanup.py
"""
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
ROOT = needs.temp_root("scrapedit-cancel-cleanup-test-")
CFG = ROOT / "config.json"
LEVELS = ROOT / "levels"
CFG.write_text(json.dumps(dict(game_data_dir=str(ROOT / "no-game"), pristine_dir=str(ROOT / "backup"),
                               levels_dir=str(LEVELS), install_log=str(ROOT / "install_log.json"),
                               base_cache_dir=str(ROOT / "base"))), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)                # never the real settings
for p_ in (str(EDITOR), str(EDITOR.parent / "tools")):
    sys.path.insert(0, p_)
os.environ.pop("SCRAPEDIT_INDEXED_BUILD", None)
import server  # noqa: E402
import build_level as BL  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)

fails = 0


def check(msg, ok, extra=None):
    global fails
    print(f"{'ok  ' if ok else 'FAIL'} {msg}" + ("" if ok or extra is None else f": {extra}"))
    fails += 0 if ok else 1


# ---------------------------------------------------------------- 1. the work folder
print("1. the work folder after a cancel")
real_rmtree = shutil.rmtree
BL.WORK_WAIT = 0.01                                      # (the waits between tries, short for the test)


def cancelled_build(level, refuse=0):
    """build() of a level whose stand-in _build writes into the work folder and is then cancelled. refuse: how many
    removals of the work folder fail first (None: all). Returns (result, log lines, removals tried)."""
    out, tried, log = level / "build", [], []

    def stand_in(level_dir, work, stop=None, **kw):
        work = Path(work)
        work.mkdir(parents=True, exist_ok=True)
        (work / "sharedassets2.assets").write_text("half written", encoding="utf-8")
        stop()                                           # the builder's next safe point: cancelled

    def rmtree(path, *a, **kw):
        if Path(path).name == "build.partial" and Path(path).exists():
            tried.append(1)
            if refuse is None or len(tried) <= refuse:
                return                                   # (as a held file: ignore_errors leaves the folder)
        return real_rmtree(path, *a, **kw)

    was = BL._build
    BL._build, BL.shutil.rmtree = stand_in, rmtree
    try:
        r = BL.build(level, out, log=log.append, images=False, cancel=lambda: True, indexed=False)
    finally:
        BL._build, BL.shutil.rmtree = was, real_rmtree
    return r, log, len(tried)


lv = LEVELS / "one"
(lv / "build").mkdir(parents=True)
(lv / "build" / "level2").write_text("the previous build", encoding="utf-8")
r, log, tried = cancelled_build(lv)
check("a cancel: cancelled, not crashed, no leftover named, the work folder gone",
      r.get("cancelled") is True and not r.get("crashed") and "leftover" not in r and not (lv / "build.partial").exists(), r)
check("  the log says nothing was written", any("nothing was written" in m for m in log), log)
r, log, tried = cancelled_build(lv, refuse=2)
check("a removal that fails twice is tried again and then succeeds: no leftover",
      r.get("cancelled") is True and "leftover" not in r and not (lv / "build.partial").exists() and tried == 3, (r, tried))
r, log, tried = cancelled_build(lv, refuse=None)
work = lv / "build.partial"
check("a removal that keeps failing: still a cancelled build, not an error",
      r.get("cancelled") is True and r.get("ok") is False and not r.get("crashed") and r.get("fails") == [], r)
check("  the result names the folder that is left", r.get("leftover") == str(work) and work.exists(), r.get("leftover"))
check("  it was tried several times (the editor's choice)", tried == BL.WORK_TRIES and BL.WORK_TRIES >= 3, tried)
check("  the log says the folder is still there, and where, and does not say nothing was written",
      any("still there" in m and str(work) in m for m in log) and not any("nothing was written" in m for m in log), log)
check("  the previous build is untouched", (lv / "build" / "level2").read_text(encoding="utf-8") == "the previous build")
check("remove_work never raises on a folder that is not there", BL.remove_work(lv / "nothing-here", tries=1) is True)
r, log, tried = cancelled_build(lv)
check("the next build removes the folder that was left, at its start", not work.exists() and "leftover" not in r)

# ---------------------------------------------------------------- 2. build_input after a cancel
print("2. build_input after a cancel")
real_write = server.write_atomic
GOOD = json.dumps(dict(source="abc", built=True, fails=[], warnings=[], time="2026-01-01T10:00:00"))


def level_with_build(name, record=GOOD):
    """A level folder as a build that is running leaves it: build/ of the previous build, build_input/ with the new
    build's files and a record that says building. Returns (folder, build_input, what build_input held before)."""
    d = LEVELS / name
    (d / "build").mkdir(parents=True)
    (d / "build" / "level2").write_text("the previous build", encoding="utf-8")
    (d / "level.json").write_text(json.dumps({"name": name}), encoding="utf-8")
    out = d / "build_input"
    out.mkdir()
    before = {"level.json": b"old level", "height.f32": b"old height"}
    if record is not None:
        before["built_from.json"] = record.encode()
    (out / "level.json").write_text("new level", encoding="utf-8")
    (out / "height.f32").write_text("new height", encoding="utf-8")
    (out / "report.json").write_text("new report", encoding="utf-8")
    (out / "built_from.json").write_text(json.dumps(dict(source="new", built=False, state="building")), encoding="utf-8")
    return d, out, before


def refusing(names):
    """write_atomic that fails for the named files (as a file held open by another program)."""
    def w(path, data):
        if Path(path).name in names:
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        return real_write(path, data)
    return w


state = lambda out: json.loads((out / "built_from.json").read_text(encoding="utf-8"))

d, out, before = level_with_build("whole")
t = server.restore_after_cancel("whole", out, before)
check("nothing in the way: put back whole, nothing to say",
      t is None and (out / "level.json").read_bytes() == b"old level" and not (out / "report.json").exists() and state(out) == json.loads(GOOD), t)

d, out, before = level_with_build("held")
server.write_atomic = refusing({"height.f32"})
try:
    t = server.restore_after_cancel("held", out, before)
finally:
    server.write_atomic = real_write
check("a file held open: no error raised, and the page is told", t == server.RESTORE_KEPT, t)
check("  the previous record is back: the level's state is the previous build's, not building",
      state(out) == json.loads(GOOD) and state(out).get("state") != "building", state(out))

d, out, before = level_with_build("norecord-write")
calls = []


def first_fails(path, data):
    """The previous record's bytes cannot be written (and nothing else), the interrupted record can."""
    if Path(path).name == "height.f32" or (Path(path).name == "built_from.json" and data == before["built_from.json"]):
        calls.append(Path(path).name)
        raise OSError(28, "No space left on device")
    return real_write(path, data)


server.write_atomic = first_fails
try:
    t = server.restore_after_cancel("norecord-write", out, before)
finally:
    server.write_atomic = real_write
m = state(out)
check("the previous record cannot be written back: marked interrupted, as at a start after a cut-off build",
      t == server.RESTORE_AGAIN and m.get("interrupted") is True and m.get("built") is False and m.get("state") != "building"
      and m.get("source") == "abc" and "built_from.json" in calls, (t, m))

d, out, before = level_with_build("first", record=None)   # the level had inputs but no record before this build
server.write_atomic = refusing({"height.f32"})
try:
    t = server.restore_after_cancel("first", out, before)
finally:
    server.write_atomic = real_write
m = state(out)
check("no record before the build: marked interrupted, never left building",
      t == server.RESTORE_AGAIN and m.get("interrupted") is True and m.get("state") != "building", (t, m))

d, out, before = level_with_build("nothing")
server.write_atomic = refusing({"height.f32", "built_from.json"})
try:
    t = server.restore_after_cancel("nothing", out, before)
finally:
    server.write_atomic = real_write
check("no record can be written: the record that says building is removed, and the page is told to build again",
      t == server.RESTORE_AGAIN and not (out / "built_from.json").exists(), t)

d = LEVELS / "never"
d.mkdir()
t = server.restore_after_cancel("never", d / "build_input", None)
check("a level that had no build_input: nothing left of it, nothing to say", t is None and not (d / "build_input").exists())

check("the message: a plain cancel", server.cancelled_message(None, None) == "The build was cancelled. The level's last build is as it was.")
msg = server.cancelled_message(server.RESTORE_AGAIN, "levels/x/build.partial")
check("the message: says what could not be put back and where the work folder is",
      msg.startswith("The build was cancelled. ") and "Build the level again before installing it." in msg
      and "levels/x/build.partial" in msg and "last build is as it was. The build's" not in msg, msg)

# ---------------------------------------------------------------- 3. the routes
print("3. the routes")
client = localclient.client(server.app)
real_run, real_dir = server.run_build, server.level_dir
lvl = LEVELS / "routes"
lvl.mkdir()
(lvl / "level.json").write_text(json.dumps({"name": "routes"}), encoding="utf-8")
ran = []


def run_cancelled(name, d, stop=None, ended=None):
    ran.append(name)
    seen["during"] = client.get("/api/build/progress").get_json()
    ended["cancelled"] = True
    return server.jsonify(ok=False, built=False, cancelled=True, fails=[], warnings=[], leftover=None, restore_problem=None,
                          message=server.cancelled_message(None, None))


def run_built(name, d, stop=None, ended=None):
    ran.append(name)
    return server.jsonify(ok=True, built=True, fails=[], warnings=[])


def post_build():
    return client.post("/api/levels/routes/build", json={})


seen = {}
j = client.get("/api/build/progress").get_json()
check("before any build: the progress says no build ran last", j["running"] is False and j.get("last") is None, j)
server.run_build = run_cancelled
try:
    r = post_build()
    j = client.get("/api/build/progress").get_json()
    check("a cancelled build answers 200 with cancelled true (not an error)", r.status_code == 200 and r.get_json().get("cancelled") is True, (r.status_code, r.get_json()))
    check("  while it ran the progress said running", seen["during"]["running"] is True and seen["during"]["level"] == "routes", seen)
    check("  afterwards the progress says the last build, of this level, was cancelled",
          j["running"] is False and j.get("last") == {"level": "routes", "cancelled": True}, j)
    server.run_build = run_built
    r = post_build()
    j = client.get("/api/build/progress").get_json()
    check("after a build that finished: the last build was not cancelled",
          r.status_code == 200 and j.get("last") == {"level": "routes", "cancelled": False}, j)

    ran.clear()
    server.refuse_builds()
    r = post_build()
    body = r.get_data(as_text=True)
    check("the app's window is closing: a build request is refused with 503 and says why",
          r.status_code == 503 and "closing" in body and not ran, (r.status_code, body[:200]))
    check("  no build runs, and the build lock is free", server.building_level is None and server.build_lock.acquire(blocking=False))
    server.build_lock.release()
    check("  the level was not touched", sorted(p.name for p in lvl.iterdir()) == ["level.json"], sorted(p.name for p in lvl.iterdir()))
    server.refuse_builds(None)
    r = post_build()
    check("refuse_builds(None): builds are taken again", r.status_code == 200 and ran == ["routes"], (r.status_code, ran))
finally:
    server.run_build = real_run
    server.refuse_builds(None)

print(f"\n{'all passed' if not fails else f'{fails} failed'}")
sys.exit(1 if fails else 0)
