# SPDX-License-Identifier: GPL-3.0-or-later
"""What a build that stops on an unexpected error answers (editor/server.py run_build, build_fault, log_place). No
game files and no real build: the base is made up and tools/build_level.py build is replaced by stand-ins.

  1. the builder cannot even start (an exception around it): the reply, the Build window's message and the build
     record carry the editor's own line, which says where the details are; none of the exception's text is in the
     reply or in what the page reads back (build_info); the detail is in the log
  2. the builder returns a crash on an exception it has no plain words for (unexpected): the same
  3. the builder returns a crash it words itself (the disk is full): its own message is kept
  4. a build that finishes with failed checks and warnings: they are in the reply as the builder gave them
  the builder marks a crash on an exception it has no plain words for as unexpected (tools/build_level.py build)
  5. where the line says the details are: the app's log file when the output goes to the packaged apps' log
     (packaging/windows/app.py LogFile), else the terminal the editor runs in

Run: python -I editor/tests/test_build_fault.py
"""
import contextlib
import io
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-build-fault-test-")
LEVELS = ROOT / "levels"
CFG = ROOT / "config.json"
CFG.write_text(json.dumps(dict(game_data_dir=str(ROOT / "no-game"), pristine_dir=str(ROOT / "backup"), levels_dir=str(LEVELS),
                               build_dirs_extra=[], install_log=str(ROOT / "install_log.json"), base_cache_dir=str(ROOT / "base"),
                               tools_dir=str(REPO / "tools"))), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
os.environ.pop("SCRAPEDIT_TOOLS_DIR", None)
sys.path.insert(0, str(EDITOR))
import compose as C  # noqa: E402
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)
import paths  # noqa: E402

paths.tools_on_path()
import build_level  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


N, X0, Z0 = C.N, -300.0, -280.0
xc, zc = X0 + np.arange(N) + 0.5, Z0 + np.arange(N) + 0.5
OBJS = [{"id": "crane:A", "kind": "crane", "name": "Crane", "x": 60.0, "z": 20.0, "yaw": 25.0},
        {"id": "building:L1:1", "kind": "building", "name": "Hut", "x": 70.0, "z": 26.0, "yaw": 10.0, "hx": 4.0, "hz": 3.0}]
META = {"grid": {"x0": X0, "z0": Z0, "nx": N, "nz": N, "cell": 1.0}, "objects": OBJS, "height_storable": [-140.0, 559.0],
        "base": {"x": -200.0, "z": -200.0, "y": 0.0, "radius": 20.0, "plateau_inner": 26.0, "plateau_outer": 44.0},
        "economy": {"cubes_per_cell": 3, "loose_pieces": 1000}, "calibration": {"pile_volume_per_piece_m3": 0.8}}
SCRAP = np.zeros((N, N), "<f4")
BASE = SimpleNamespace(meta=META, objects={o["id"]: o for o in OBJS}, x0=X0, z0=Z0, xc=xc, zc=zc, H0=np.full((N, N), 3.0),
                       grid=lambda name: SCRAP)
server.base = lambda: BASE                               # the routes' base data: made up, no game files
C.compose_heightmap = lambda doc, **k: (BASE.H0.astype(np.float32), {"pads": {}})   # the ground is not under test
client = localclient.client(server.app)

SECRET = "SECRET-DETAIL-4711"                             # in every exception and builder text below
WHERE = str(ROOT / "private" / "file.bin")


def build_with(stand_in):
    real = build_level.build
    build_level.build = stand_in
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            r = client.post("/api/levels/fault/build", json={})
    finally:
        build_level.build = real
    return r, out.getvalue() + err.getvalue()


def record():
    return json.loads((LEVELS / "fault" / "build_input" / "built_from.json").read_text(encoding="utf-8"))


r = client.post("/api/levels", json={"name": "fault", "blank": True})
check("a level to build", r.status_code == 200, r.get_data(as_text=True)[:200])
LINE = server.build_fault()
check("the line says what happened, that nothing was written, what to do and where the details are",
      LINE.startswith("The build stopped on an unexpected error in the editor.") and "Nothing was written" in LINE
      and "Build again" in LINE and "the terminal window the editor runs in" in LINE, LINE)


def plain_fault(label, r, said):
    j = r.get_json(silent=True) or {}
    text = r.get_data(as_text=True)
    check(f"{label}: answers 500 with crashed true and the editor's own line as the message and the only fail",
          r.status_code == 500 and j.get("crashed") is True and j.get("built") is False and j.get("message") == LINE
          and j.get("fails") == [LINE] and j.get("warnings") == [], (r.status_code, j))
    check(f"{label}: the error keeps the prefix the page looks for, with no exception text",
          j.get("error") == server.BUILD_FAULT_ERROR and j["error"].startswith("builder crashed: "), j.get("error"))
    check(f"{label}: nothing of the exception is in the reply (its text, its type, the path)",
          SECRET not in text and "RuntimeError" not in text and "KeyError" not in text and WHERE not in text, text[:300])
    info = server.build_info("fault")
    check(f"{label}: the record says crashed, and what the page reads back has the same line only",
          info["crashed"] and not info["installable"] and info["fails"] == [LINE] and SECRET not in json.dumps(info), info)
    check(f"{label}: the detail is in the log", SECRET in said, said[-300:])
    return record()


print("1. the builder cannot start")


def cannot_start(*a, **k):
    raise RuntimeError(f"{SECRET} in {WHERE}")


r, said = build_with(cannot_start)
rec = plain_fault("cannot start", r, said)
check("cannot start: the record keeps the detail for this computer (error, never sent by build_info)",
      SECRET in rec.get("error", "") and "could not start" in rec["error"], rec)

print("2. the builder returns an unexpected crash")


def unexpected(*a, **k):
    e = f"KeyError: '{SECRET}' in {WHERE}"
    print(f"Traceback ... {e}")                           # (the builder logs its traceback)
    return {"ok": False, "crashed": True, "fails": [f"the builder stopped with an error ({e}); nothing was written and "
                                                    "the previous build is unchanged"],
            "warnings": [], "stats": {}, "out": "x", "error": e, "traceback": f"Traceback ... {e}", "unexpected": True}


r, said = build_with(unexpected)
plain_fault("unexpected crash", r, said)

print("3. a crash the builder words itself")
DISK = "the disk is full (a build needs about 1 GB free in the level folder); nothing was written and the previous build is unchanged"


def disk_full(*a, **k):
    return {"ok": False, "crashed": True, "fails": [DISK], "warnings": [], "stats": {}, "out": "x",
            "error": "OSError: [Errno 28] No space left on device", "traceback": "tb", "unexpected": False}


r, said = build_with(disk_full)
j = r.get_json(silent=True) or {}
check("disk full: its own message is kept, in the reply and in the record",
      r.status_code == 500 and j.get("crashed") is True and j.get("message") == DISK and j.get("fails") == [DISK]
      and server.build_info("fault")["fails"] == [DISK], j)

print("4. a build that finishes with failed checks and warnings")


def with_fails(*a, **k):
    return {"ok": False, "fails": ["crane A: its pad is out of reach"], "warnings": ["a warning of the build"],
            "stats": {}, "out": "x"}


r, said = build_with(with_fails)
j = r.get_json(silent=True) or {}
check("failed checks and warnings are in the reply as the builder gave them",
      r.status_code == 200 and j.get("built") is False and j.get("fails") == ["crane A: its pad is out of reach"]
      and j.get("warnings") == ["a warning of the build"], (r.status_code, j))

print("the builder's own crash results (tools/build_level.py build, a stand-in for its work)")
for exc, want in ((KeyError(SECRET), True), (MemoryError(), False), (OSError(28, "No space left on device"), False)):
    def raising(*a, **k):
        raise exc
    was = build_level._build
    build_level._build = raising
    try:
        res = build_level.build(LEVELS / "fault", ROOT / "bl-out", log=lambda m: None, images=False, indexed=False)
    finally:
        build_level._build = was
    check(f"{type(exc).__name__}: crashed, unexpected is {want}", res.get("crashed") is True and res.get("unexpected") is want, res)

print("5. where the details are")


class LogFile(io.StringIO):                              # what packaging/windows/app.py sets as the output
    folder = ROOT / "data" / "logs"


real_out = sys.stdout
sys.stdout = LogFile()
try:
    there = server.log_place()
finally:
    sys.stdout = real_out
check("the packaged apps: the log file in the data folder",
      there == f"the editor's log, {paths.display(ROOT / 'data' / 'logs' / 'app.log')}", there)
check("run from source: the terminal", server.log_place() == "the terminal window the editor runs in", server.log_place())
app_src = (REPO / "packaging" / "windows" / "app.py").read_text(encoding="utf-8")
check("the packaged apps' output is a LogFile writing app.log in its folder (what log_place looks for)",
      "class LogFile(" in app_src and 'self.folder / "app.log"' in app_src and "sys.stdout = sys.stderr = LogFile(log_dir)" in app_src)

print(f"\n{passed}/{passed + len(failures)} passed")
sys.exit(1 if failures else 0)
