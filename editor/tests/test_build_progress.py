# SPDX-License-Identifier: GPL-3.0-or-later
"""How far a running build is and how long it has left (the Build window; server.py build_plan, progress_view,
GET /api/build/progress), on made-up timelines. No game files, no build.

  1. the plan: from the level's previous build (its stats.json timings), scaled when the level's pour grid holds more
     or fewer pieces than then (half to twice); without one, or with one of a very different size, from the pieces (on
     16 processes, a whole-map pour comes out near what the seven-cranes builds took on each engine, and a small one
     near a small build); a previous build that moved few pieces does not set the physics' speed, whether its pour
     grid was smaller or as big (a level made from the game's map, which moved only what its changes reach); the
     Physics setting off leaves the physics out; a previous build's stats the estimate cannot read are passed over;
     made again once the build says how many pieces it moves (replan): the physics and the settle for those, none when
     nothing moves; the engine: Box3D's speed by its version, MuJoCo's for any version, a previous build's physics
     only when it ran on the same engine (one that names none ran on MuJoCo) and simulated every tile (not one that
     took saved results from the build before it, whose physics time is short for them); which engine a build will use
     (server.physics_engine), with stand-ins for tools/box3d.py and tools/physics.py, then with the real
     tools/box3d.py (no game; SCRAPSCRAP_BOX3D=off)
  2. the time left along a whole-map build: before the physics, while its tiles finish (from the plan at first, then
     more and more from how fast they finish, by pieces, as of the last tile that finished, so between two tiles it
     counts down: from 30% done on only after a first guess; after the last build's physics time, the rest at a pace
     between that build's and the one so far, which counts in step with the share done), after it; a build that runs slower than planned gets a later estimate; a stage that runs past its
     time is not taken as about to end (its time left grows by a quarter of what it overruns); the stages after the
     physics take as much longer or shorter than planned as the physics did (a short physics says little, and the
     pace stays within its limits);
     the stages after it one by one (one that ends early brings the end forward); a build without the physics; the
     time left is never negative, never under 2 s before the build ends; the share done goes by the stages, near the
     share of the planned time when the build keeps to its plan, never back, under 1 until the end; a small level
     whose plan is far off (none, or a faster previous build): the bar holds back at the pour while it runs, and
     "early" is said until the pour ends; what the window says it does now, step by step, never going back when a
     stage ends again
  3. the route: no build: running false; a build's record: every field; the share done never goes back; the
     builder's events and log line; events the record cannot use change nothing; after the build: running false
     again; areas reused from the last build's saved physics results: the step names them, and they take no time (the
     estimate is for the pieces simulated); a painted physics area (the Physics brush): the physics for the moved
     pieces in it only (replan, and the builder's moved event with their count), and the first plan for its share of
     the scrap (build_plan)
  4. the physics reports its tiles: once before the first (0 done) and after each, the last with all done, with the
     pieces of the tiles done and of those reused; a tile that simulates pieces of an earlier pass again (resting on
     its own) counts its own pieces only, so the count ends at the moved pieces (MuJoCo; skipped without it)

Run: python -I editor/tests/test_build_progress.py
"""
import json
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
ROOT = needs.temp_root("scrapedit-build-progress-test-")
CFG = ROOT / "config.json"
CFG.write_text(json.dumps(dict(game_data_dir=str(ROOT / "no-game"), pristine_dir=str(ROOT / "backup"),
                               levels_dir=str(ROOT / "levels"), install_log=str(ROOT / "install_log.json"),
                               base_cache_dir=str(ROOT / "base"))), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)                # never the real settings
sys.path.insert(0, str(EDITOR))
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name} {detail}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


# a whole-map build, as its stats.json has it (16 processes), and a small one
PRIOR = {"timings": {"reading_originals": 4.32, "terrain_and_foundations": 0.88, "buildings": 0.14, "objects": 0.4,
                     "scrap_matching": 27.15, "scrap_pour": 7.81, "the_rest": 0.71, "settle": 41.69, "physics": 589.39,
                     "writing_files": 1.1, "read_back_and_checks": 5.59, "preview_image": 0.48, "total": 679.66},
         "physics": {"pieces": 221995, "seconds": 589.3}, "scrap": {"grid_total": 225100, "poured": 205359}}
SMALL = {"timings": {"reading_originals": 5.72, "terrain_and_foundations": 0.83, "scrap_pour": 3.36, "the_rest": 1.07,
                     "settle": 0.41, "physics": 2.2, "writing_files": 0.52, "read_back_and_checks": 2.25,
                     "preview_image": 0.42, "total": 16.99},
         "physics": {"pieces": 200, "seconds": 2.2}, "scrap": {"grid_total": 200, "poured": 200}}
total = lambda p: p["pre"] + p["physics"] + p["post"]   # noqa: E731
AFTER = 1.1 + 5.59 + 0.48                                 # writing the files, the checks, the preview

print("the plan")
p = server.build_plan(PRIOR, 225100)
check("from the previous build: its time", abs(total(p) - 679.66) < 0.5 and p["basis"] == "last build", f"({total(p):.1f} s)")
RATE = (589.3 - server.PHYS_FIXED) / 221995              # the previous build's speed, less the physics' start
check("the physics' speed is the previous build's", abs(p["rate"] - RATE) < 1e-9 and p["phys_fixed"] == server.PHYS_FIXED,
      f"({p['rate'] * 1000:.2f} ms a piece)")
p2 = server.build_plan(PRIOR, 225100 / 2)
check("half the scrap: half the physics and the settle", abs(p2["physics"] - 589.39 / 2) < 0.5
      and abs(p2["post_parts"][0][1] - 41.69 / 2) < 0.1 and p2["pre"] == p["pre"], f"({p2['physics']:.0f} s)")
p3 = server.build_plan(PRIOR, 225100, physics_on=False)
check("Physics off: no physics", p3["physics"] == 0.0)
p4 = server.build_plan(None, 225100, workers=16)
check("without a previous build: from the pieces", p4["basis"] == "pieces" and p4["physics"] > 0,
      f"({total(p4):.0f} s)")
# builds of the seven-cranes example with the same builder code (241,749 moved pieces, 16 processes), per engine: the
# whole build's seconds and the physics'
SEVEN = 241749
SEVEN_BUILDS = {"MuJoCo 4.1.0": (985, 898), "Box3D 0.1.0": (557, 469), "Box3D 0.2.0": (393, 306)}
for eng, (secs, phys_secs) in SEVEN_BUILDS.items():
    q = server.build_plan(None, SEVEN, workers=16, engine=eng)
    check(f"without a previous build, on {eng}: near that engine's build of the whole map",
          abs(total(q) - secs) < 0.1 * secs and abs(q["physics"] - phys_secs) < 0.1 * phys_secs,
          f"({total(q):.0f} s, the physics {q['physics']:.0f} s)")
p5 = server.build_plan(None, 200, workers=16)
check("without a previous build, a small pour: near the small build's time", abs(total(p5) - 16.99) < 8, f"({total(p5):.0f} s)")
p0 = server.build_plan(None, 0)
check("a level that pours nothing: no physics, under half a minute", p0["physics"] == 0 and total(p0) < 30, f"({total(p0):.0f} s)")
p6 = server.build_plan(SMALL, 225100, workers=16)
check("a small previous build does not set the speed for a whole-map pour, nor the time before it", p6["basis"] == "pieces"
      and abs(p6["physics"] - p4["physics"]) < 1 and p6["phys_fixed"] == server.PHYS_FIXED, f"({p6['physics']:.0f} s)")
p7 = server.build_plan(PRIOR, 2000, workers=16)
check("a whole-map previous build still gives the speed per piece for a small pour",
      abs(p7["physics"] - (server.PHYS_FIXED + 2000 * RATE)) < 0.01, f"({p7['physics']:.1f} s)")
LIKE = {"timings": dict(PRIOR["timings"], physics=2.5, total=95.0), "physics": {"pieces": 50, "seconds": 2.5},
        "scrap": {"grid_total": 225100, "poured": 50}}       # a map-based level's build that moved 50 pieces
p12 = server.replan(server.build_plan(LIKE, 225100, workers=16), 20000)
CPU, BUSY = server.PHYS_ENGINES["MuJoCo"]
check("a previous build as big by its pour grid that moved few pieces does not set the speed for many",
      abs(p12["physics"] - (server.PHYS_FIXED + 20000 * CPU / 16 / BUSY)) < 1e-6,
      f"({p12['physics']:.0f} s for 20,000 moved pieces)")
p8 = server.build_plan(PRIOR, 0)
check("a level that pours nothing now: no physics, and a first guess (the previous build was of another size)",
      p8["physics"] == 0 and p8["basis"] == "pieces")
check("the stages before the physics add up to the time before it, from the previous build or from the pieces",
      all(abs(sum(x for _, x in q["pre_parts"]) - q["pre"]) < 1e-6 and [s for s, _ in q["pre_parts"]] == list(server.PRE_STAGES)
          for q in (p, p2, p4, p5, p0, p6, p8)), p["pre_parts"])
check("from the previous build: each stage as long as it was then", abs(dict(p["pre_parts"])["scrap_matching"] - 27.15) < 0.01, p["pre_parts"])
p9 = server.build_plan({"timings": "not a table", "scrap": None}, 1000, workers=16)
p10 = server.build_plan({"timings": {"total": "x", "physics": float("inf")}, "physics": {"pieces": "y"}}, 1000, workers=16)
p11 = server.build_plan(["not", "a", "table"], 1000, workers=16)
check("a previous build's stats it cannot read are passed over", p9["basis"] == "pieces" and p10["basis"] == "pieces"
      and p11["basis"] == "pieces" and total(p9) == total(p10) == total(p11))

print("the plan made again for the pieces the build moves (a map-based level pours the whole map's grid)")
r0 = server.replan(p4, 0)
check("nothing moves: no physics, the settle's minimum", r0["physics"] == 0 and r0["post_parts"][0] == ("settle", 0.5)
      and r0["basis"] == "moved" and r0["pre"] == p4["pre"], r0)
r1 = server.replan(p4, 2000)
check("2,000 moved: the physics and the settle for those", abs(r1["physics"] - (server.PHYS_FIXED + 2000 * p4["rate"])) < 1e-6
      and abs(r1["post_parts"][0][1] - (server.SETTLE_FIXED + 2000 * server.SETTLE_PER_PIECE)) < 1e-6
      and abs(r1["post"] - sum(x for _, x in r1["post_parts"])) < 1e-9 and r1["moved"] == 2000, r1)
r2 = server.replan(p, 2000)
check("from the previous build: its speed per piece, and it still says so", abs(r2["physics"] - (server.PHYS_FIXED + 2000 * RATE)) < 0.01
      and r2["basis"] == "last build", f"({r2['physics']:.1f} s)")
r3 = server.replan(server.build_plan(None, 225100, physics_on=False, workers=16), 5000)
check("Physics off: still no physics", r3["physics"] == 0.0)

print("the engine the physics runs on (Box3D, the game's library, or MuJoCo)")
check("engines told apart: Box3D by its version, MuJoCo of any version, no name (an older build) as MuJoCo",
      server.engine_key("Box3D 0.1.0") == "Box3D 0.1" and server.engine_key("Box3D 0.2.3") == "Box3D 0.2"
      and server.engine_key("MuJoCo 4.1.0") == server.engine_key("MuJoCo") == "MuJoCo"
      and server.engine_key(None) == server.engine_key("") == server.engine_key(7) == "MuJoCo")
mj = server.build_plan(None, SEVEN, workers=16)
b1 = server.build_plan(None, SEVEN, workers=16, engine="Box3D 0.1.0")
b2 = server.build_plan(None, SEVEN, workers=16, engine="Box3D 0.2.0")
check("no engine named: MuJoCo's speed",
      mj["rate"] == server.build_plan(None, SEVEN, workers=16, engine="MuJoCo 4.1.0")["rate"])
check("the physics on Box3D 0.1 and 0.2 against MuJoCo, as the seven-cranes builds measured (469 s and 306 s to 898 s)",
      abs(b1["physics"] / mj["physics"] - 469 / 898) < 0.03 and abs(b2["physics"] / mj["physics"] - 306 / 898) < 0.03,
      f"({b1['physics'] / mj['physics']:.2f}, {b2['physics'] / mj['physics']:.2f})")
check("what comes before and after the physics does not depend on the engine", b1["pre"] == mj["pre"] == b2["pre"]
      and b1["post_parts"] == mj["post_parts"] == b2["post_parts"])
check("a Box3D version not measured goes by the game's 0.1",
      server.build_plan(None, SEVEN, workers=16, engine="Box3D 0.3.0")["rate"] == b1["rate"])
ON_B1 = dict(PRIOR, physics=dict(PRIOR["physics"], engine="Box3D 0.1.0"))     # the whole-map build, on Box3D 0.1
q = server.build_plan(ON_B1, 225100, engine="Box3D 0.1.0")
check("a previous build on the same engine: its time and its speed", abs(total(q) - 679.66) < 0.5
      and abs(q["rate"] - RATE) < 1e-9 and q["basis"] == "last build", f"({total(q):.1f} s)")
fresh = server.build_plan(None, 225100, workers=16, engine="Box3D 0.1.0")
q = server.build_plan(PRIOR, 225100, workers=16, engine="Box3D 0.1.0")   # PRIOR names no engine: it ran on MuJoCo
check("a previous build on MuJoCo (no engine named), Box3D now: the physics by Box3D's speed, the rest by that build",
      q["basis"] == "last build" and abs(q["physics"] - fresh["physics"]) < 1e-6 and q["rate"] == fresh["rate"]
      and abs(q["pre"] - p["pre"]) < 1e-9 and q["post_parts"] == p["post_parts"], f"({q['physics']:.0f} s)")
q = server.build_plan(ON_B1, 225100, workers=16)
check("a previous build on Box3D, MuJoCo now (SCRAPSCRAP_BOX3D=off, say): MuJoCo's speed",
      abs(q["physics"] - p4["physics"]) < 1e-6 and q["rate"] == p4["rate"], f"({q['physics']:.0f} s)")
q = server.build_plan(dict(PRIOR, physics=dict(PRIOR["physics"], engine="Box3D 0.2.0")), 225100, workers=16,
                      engine="Box3D 0.1.0")
check("a previous build on Box3D 0.2, 0.1 now: another engine", abs(q["physics"] - fresh["physics"]) < 1e-6
      and q["rate"] == fresh["rate"])
q = server.build_plan(dict(PRIOR, physics=dict(PRIOR["physics"], engine="MuJoCo 4.1.0")), 225100, engine="MuJoCo")
check("a previous build that names MuJoCo counts as one that names nothing",
      total(q) == total(p) and q["rate"] == p["rate"])
q = server.replan(server.build_plan(PRIOR, 225100, workers=16, engine="Box3D 0.1.0"), 2000)
check("made again for the moved pieces: the engine's speed",
      abs(q["physics"] - (server.PHYS_FIXED + 2000 * fresh["rate"])) < 1e-6 and q["basis"] == "last build",
      f"({q['physics']:.1f} s)")
q = server.build_plan(dict(PRIOR, physics=dict(PRIOR["physics"], engine=["not", "a", "name"])), 225100, workers=16,
                      engine="Box3D 0.1.0")
check("an engine name the estimate cannot read counts as MuJoCo", abs(q["physics"] - fresh["physics"]) < 1e-6)
# the whole-map build on Box3D 0.1 again, having taken most of its tiles from the build before it (tools/physics.py
# saved results): its physics took 31 s, for the tiles it simulated
REUSED = dict(ON_B1, timings=dict(ON_B1["timings"], physics=31.0, total=121.27),
              physics=dict(ON_B1["physics"], seconds=31.0, tiles=640, tiles_reused=600, cpu_seconds=210.0,
                           seconds_saved=3098.0))
q = server.build_plan(REUSED, 225100, workers=16, engine="Box3D 0.1.0")
check("a previous build that took tiles from the one before it: the physics by the engine's speed, not by its time",
      abs(q["physics"] - fresh["physics"]) < 1e-6 and q["rate"] == fresh["rate"] and q["basis"] == "last build"
      and abs(q["pre"] - p["pre"]) < 1e-6, f"({q['physics']:.0f} s, not 31 s)")
q = server.replan(server.build_plan(REUSED, 225100, workers=16, engine="Box3D 0.1.0"), SEVEN)
check("  made again for the moved pieces: the engine's speed",
      abs(q["physics"] - (server.PHYS_FIXED + SEVEN * fresh["rate"])) < 1e-6, f"({q['physics']:.0f} s)")
q = server.build_plan(dict(ON_B1, physics=dict(ON_B1["physics"], tiles=640, tiles_reused=0, seconds_saved=0)), 225100,
                      engine="Box3D 0.1.0")
check("a previous build that kept its tiles' results but took none: its time and its speed, as before",
      abs(total(q) - 679.66) < 0.5 and abs(q["rate"] - RATE) < 1e-9, f"({total(q):.1f} s)")

print("which engine a build will use (server.physics_engine)")
import types  # noqa: E402
KEEP = {k: sys.modules.get(k) for k in ("box3d", "physics")}
asked = []


def stub(lib=None, version=None, note="", mujoco=True, fail=False):
    """Stand-ins for tools/box3d.py (check answers lib, version, note and a code, or fails) and tools/physics.py
    (MuJoCo or not), as tools/physics_check.py asks them."""
    b = types.ModuleType("box3d")

    def check_(data_dir, env=None, system=None):
        asked.append(data_dir)
        if fail:
            raise OSError("the check failed")
        return lib, version, note, "" if lib else "off" if "off" in note else "missing"
    b.check, b.name = check_, lambda v: "Box3D " + ".".join(str(x) for x in v)
    m = types.ModuleType("physics")
    m.available = lambda: mujoco
    m.mujoco, m.IMPORT_ERROR = (object(), None) if mujoco else (None, ModuleNotFoundError("No module named 'mujoco'"))
    sys.modules["box3d"], sys.modules["physics"] = b, m


sys.path.insert(0, str(EDITOR.parent / "tools"))          # tools/physics_check.py (this test's settings name no tools folder)
try:
    stub(lib=Path("libbox3d.so"), version=(0, 1, 0))
    check("the game's Box3D can be used: Box3D, asked for the game folder the build reads",
          server.physics_engine({}) == "Box3D 0.1.0" and asked[-1] == server.paths.game_data_dir(), asked[-1:])
    check("the Physics setting off: no engine (and no physics in the plan)",
          server.physics_engine({"settings": {"physics": False}}) is None)
    stub(lib=Path("libbox3d.so"), version=(0, 1, 0), mujoco=False)
    check("Box3D without MuJoCo: Box3D", server.physics_engine({"settings": {"physics": True}}) == "Box3D 0.1.0")
    stub(note="no Box3D library for this system in the game's folder")
    check("no Box3D: MuJoCo", server.physics_engine({}) == "MuJoCo")
    stub(note="turned off (SCRAPSCRAP_BOX3D=off)", mujoco=False)
    check("neither: no engine", server.physics_engine({}) is None)
    av = server.physics_check()
    check("  and the same check says why, for the Build window and the set-up (server.physics_check)",
          av["available"] is False and av["cause"] == "box3d-off" and av["user_fixable"] is True and bool(av["step"]), av)
    stub(fail=True)
    check("Box3D's check failing: MuJoCo, and no error", server.physics_engine({}) == "MuJoCo")
finally:
    for k, mod in KEEP.items():
        if mod is None:
            sys.modules.pop(k, None)
        else:
            sys.modules[k] = mod
sys.path.insert(0, str(EDITOR.parent / "tools"))          # (this test's settings name no tools folder)
try:
    import box3d as B3  # noqa: E402
except ImportError:
    B3 = None
if B3 is None:
    print("  skip  the real tools/box3d.py: not there")
else:
    was = os.environ.get(B3.ENV)
    try:
        os.environ.pop(B3.ENV, None)
        eng = server.physics_engine({})
        check("the real tools/box3d.py, a game folder without the game: not Box3D",
              not str(eng).startswith("Box3D") and B3.usable(server.paths.game_data_dir())[0] is None, eng)
        os.environ[B3.ENV] = "off"
        check("SCRAPSCRAP_BOX3D=off: not Box3D", not str(server.physics_engine({})).startswith("Box3D"))
    finally:
        if was is None:
            os.environ.pop(B3.ENV, None)
        else:
            os.environ[B3.ENV] = was


print(f"the time left along a whole-map build (planned {total(p):.0f} s, physics {p['physics']:.0f} s on 178 tiles)")


def rec(started=1000.0, plan=None, stages=(), phys=None):
    return dict(started=started, plan=plan, stages=list(stages), phys=phys)


v = server.progress_view(rec(), 1003.0)
check("before the plan: reading the level, no estimate yet", v["remaining"] is None and v["step"] == "Reading the level"
      and v["elapsed"] == 3.0, v)
v = server.progress_view(rec(plan=p), 1000.0)
check("at the start: the planned time left", abs(v["remaining"] - total(p)) < 0.1 and v["planned"] == round(total(p), 1)
      and v["step"] == server.EARLY and v["basis"] == "last build", v)
v = server.progress_view(rec(plan=p, stages=[("reading_originals", 1003.0), ("terrain_and_foundations", 1003.5),
                                             ("reading_originals", 1003.6)]), 1003.7)
check("reading and shaping take turns: one step", v["step"] == server.EARLY, v)
v = server.progress_view(rec(plan=p, stages=[("reading_originals", 1003.0), ("terrain_and_foundations", 1003.5),
                                             ("buildings", 1003.6), ("reading_originals", 1003.7)]), 1003.8)
check("a stage that ends again does not take the step back", v["step"] == "Placing puzzle terminals, relics, safes and cranes", v)
pre = [("reading_originals", 1004.3), ("terrain_and_foundations", 1005.2), ("buildings", 1005.4), ("objects", 1005.8),
       ("scrap_matching", 1033.0), ("scrap_pour", 1040.8), ("the_rest", 1041.5)]
v = server.progress_view(rec(plan=p, stages=pre[:5]), 1035.0)
PP = dict(p["pre_parts"])
check("pouring: what the pour has left by plan, then the stages after it",
      abs(v["remaining"] - (PP["scrap_pour"] - 2.0 + PP["the_rest"] + p["physics"] + p["post"])) < 0.05
      and v["step"] == "Pouring the scrap" and v["early"], v)
v = server.progress_view(rec(plan=p, stages=pre[:5]), 1100.0)
check("a pour that overruns its plan: the stages after it are still left, and the bar stays at the pour",
      v["remaining"] >= 1.0 + PP["the_rest"] + p["physics"] + p["post"] - 0.05
      and v["fraction"] <= round(sum(x for _, x in p["pre_parts"][:6]) / total(p), 3), v)
v = server.progress_view(rec(plan=p, stages=pre + [("settle", 1042.0)]), 1042.3)
check("the physics starts next", v["step"] == "Letting the scrap come to rest" and v["remaining"] > 600, v)
phys = dict(t0=1042.5, done=0, total=178, pieces=221995, est=p["phys_fixed"] + 221995 * p["rate"])  # as progress_event
pre_ph = pre + [("settle", 1042.0)]
v = server.progress_view(rec(plan=p, stages=pre_ph, phys=phys), 1042.5)
check("physics, no tile done: the plan", abs(v["remaining"] - (589.3 + p["post"])) < 0.5
      and v["step"] == "Physics: scrap coming to rest (0 of 178 areas)", v)
ph = dict(phys, done=89, t_last=1042.5 + 294.65)
v = server.progress_view(rec(plan=p, stages=pre_ph, phys=ph), 1042.5 + 294.65)
check("half the tiles in half the planned time: the plan holds", abs(v["remaining"] - (294.65 + p["post"])) < 2,
      f"({v['remaining']} s left)")
ph_slow = dict(phys, done=89, t_last=1042.5 + 400.0)
v_slow = server.progress_view(rec(plan=p, stages=pre_ph, phys=ph_slow), 1042.5 + 400.0)
EST0 = phys["est"]                                          # 589.3 s, as the plan from the previous build says
check("the physics' time from the previous build", p["phys_basis"] == "last build" and p4["phys_basis"] == "engine", p["phys_basis"])
half = 400 + 0.5 * EST0 * (1 + 0.5 * (800 / EST0 - 1))      # half done in 400 s: the other half at a pace halfway
check("half the tiles in 400 s, after the last build's physics time: the other half at a pace halfway between the "
      "plan's and the one so far (800 s for the whole), and the stages after it take as much longer",
      abs(v_slow["remaining"] - (half - 400 + server.pace(half, EST0) * p["post"])) < 2, f"({v_slow['remaining']} s left)")
ph_busy = dict(phys, done=89, t_last=1042.5 + 1000.0)      # half done in 1000 s: a computer much busier than then
v_busy = server.progress_view(rec(plan=p, stages=pre_ph, phys=ph_busy), 1042.5 + 1000.0)
busy = 1000 + 0.5 * EST0 * (1 + 0.5 * (2000 / EST0 - 1))
check("  half in 1000 s, on a computer much busier than at the last build: the other half takes over twice its plan",
      abs(v_busy["remaining"] - (busy - 1000 + server.pace(busy, EST0) * p["post"])) < 2 and busy - 1000 > EST0,
      f"({v_busy['remaining']} s left)")
v_first = server.progress_view(rec(plan=dict(p, phys_basis="engine"), stages=pre_ph, phys=ph_slow), 1042.5 + 400.0)
check("  after a first guess: 400 s more (the pace so far, from 30% done on)",
      abs(v_first["remaining"] - (400 + server.pace(800, EST0) * p["post"])) < 2, f"({v_first['remaining']} s left)")
old_plan = {k: x for k, x in p.items() if k != "phys_basis"}   # a plan made before plans said where the physics' time is from
check("  a plan that does not say: as after a first guess",
      server.progress_view(rec(plan=old_plan, stages=pre_ph, phys=ph_slow), 1042.5 + 400.0)["remaining"] == v_first["remaining"])
v_on = server.progress_view(rec(plan=p, stages=pre_ph, phys=ph_slow), 1042.5 + 430.0)
check("30 s on with no tile finished: 30 s less left (it counts down, it does not grow)",
      abs(v_on["remaining"] - (v_slow["remaining"] - 30)) < 0.2, f"({v_on['remaining']} s left)")
ph_pc = dict(phys, done=20, t_last=1042.5 + 400.0, pieces_done=221995 // 2)
v_pc = server.progress_view(rec(plan=p, stages=pre_ph, phys=ph_pc), 1042.5 + 400.0)
check("the share done counts pieces, not areas (20 big areas hold half the pieces)",
      abs(v_pc["remaining"] - v_slow["remaining"]) < 0.5, f"({v_pc['remaining']} s left)")
ph_over = dict(phys, done=170, t_last=1042.5 + 560.0, pieces_done=int(221995 * 0.95))   # the last tiles run long
v_end = server.progress_view(rec(plan=dict(p, phys_basis="engine"), stages=pre_ph, phys=ph_over), 1042.5 + 589.5)
v_over = server.progress_view(rec(plan=dict(p, phys_basis="engine"), stages=pre_ph, phys=ph_over), 1042.5 + 700.0)
est_over = 560.0 / 0.95
check("the physics past its estimate with tiles still running: not taken as about to end, its time left grows by a "
      "quarter of what it overruns", abs(v_over["remaining"] - (server.OVERRUN * (700 - est_over)
      + server.pace(700 + server.OVERRUN * (700 - est_over), EST0) * p["post"])) < 0.5
      and v_over["remaining"] > v_end["remaining"], (v_end["remaining"], v_over["remaining"]))
v_early = server.progress_view(rec(plan=p, stages=pre_ph, phys=dict(phys, done=5)), 1042.5 + 60.0)
check("very few tiles done: still the plan (a slow first tile does not swing it)",
      abs(v_early["remaining"] - (589.3 - 60 + p["post"])) < 2, f"({v_early['remaining']} s left)")
post = pre_ph + [("physics", 1632.0)]
done_ph = dict(phys, done=178)
v = server.progress_view(rec(plan=p, stages=post, phys=done_ph), 1632.0)
check("the physics done: the settle, writing, checks and preview are left", abs(v["remaining"] - p["post"]) < 0.1
      and v["step"] == "Lowering the scrap onto what is under it", v)
v = server.progress_view(rec(plan=p, stages=post + [("settle", 1673.0)], phys=done_ph), 1674.0)
check("then writing the files: what the writing has left, the checks and the preview", v["step"] == "Writing the game files"
      and abs(v["remaining"] - (1.1 - 1.0 + 5.59 + 0.48)) < 0.05, v)
v = server.progress_view(rec(plan=p, stages=post + [("settle", 1642.0)], phys=done_ph), 1642.5)
check("a settle that ends early brings the end forward", abs(v["remaining"] - (1.1 - 0.5 + 5.59 + 0.48)) < 0.05, v)
v = server.progress_view(rec(plan=p, stages=post + [("settle", 1673.0), ("writing_files", 1674.0)], phys=done_ph), 1675.0)
check("then the checks", v["step"] == "Checking the build" and abs(v["remaining"] - (5.59 - 1.0 + 0.48)) < 0.05, v)
end = post + [("settle", 1673.0), ("writing_files", 1674.0), ("read_back_and_checks", 1680.0), ("preview_image", 1680.5),
              ("the_rest", 1680.6)]
v = server.progress_view(rec(plan=p, stages=end, phys=done_ph), 1680.7)
check("at the end: finishing, 2 s left until the build says it is done", v["step"] == "Finishing" and v["remaining"] == 2.0, v)
v = server.progress_view(rec(plan=p, stages=end, phys=done_ph), 1900.0)
check("a build that overruns its plan: never less than 2 s left", v["remaining"] == 2.0, v)
SETTLE = p["post_parts"][0][1]
v = server.progress_view(rec(plan=p, stages=post, phys=done_ph), 1632.0 + SETTLE + 40.0)
check("a settle that runs 40 s past its time: a quarter of that still to come, then writing, the checks and the preview",
      abs(v["remaining"] - (server.OVERRUN * 40.0 + AFTER)) < 0.1, v)
check("  it grows as the settle goes on (it does not stand at a few seconds)",
      server.progress_view(rec(plan=p, stages=post, phys=done_ph), 1632.0 + SETTLE + 100.0)["remaining"] > v["remaining"] + 10)
check("a stage on time counts down to its end, then grows by a quarter of what it overruns",
      server.stage_left(10, 4) == 6 and server.stage_left(10, 10) == 0 and server.stage_left(10, 30) == 5.0
      and server.OVERRUN == 0.25)
slow_ph = dict(phys, done=178)                              # the physics took twice its plan
post2 = pre_ph + [("physics", 1042.5 + 2 * EST0)]
v = server.progress_view(rec(plan=p, stages=post2, phys=slow_ph), 1042.5 + 2 * EST0)
k2 = server.pace(2 * EST0, EST0)
check("a physics that took twice its plan: the stages after it planned as much longer (damped: 30 s on both sides)",
      abs(v["remaining"] - k2 * p["post"]) < 0.1 and abs(k2 - (2 * EST0 + 30) / (EST0 + 30)) < 1e-9, (v["remaining"], k2))
check("  a physics of a few seconds says little about the rest", abs(server.pace(6.0, 2.0) - 36 / 32) < 1e-9)
check("  the pace stays within its limits", server.pace(10000, 10) == 3.0 and server.pace(0, 1000) == 0.5
      and server.PACE_LIMITS == (0.5, 3.0) and server.PACE_DAMP == 30.0)
v = server.progress_view(rec(plan=p, stages=pre + [("settle", 1050.0), ("writing_files", 1051.0)]), 1051.5)
check("the physics planned but not run: the settle that ended is not counted again",
      v["step"] == "Checking the build" and abs(v["remaining"] - (5.59 - 0.5 + 0.48)) < 0.05, v)

print("a sweep over a build that keeps to its plan: never negative, the share done near the share of the time, never back")
bad, back, worst, prev = [], [], 0.0, 0.0
for t in np.arange(999.0, 1700.0, 0.5):
    st = [x for x in end if x[1] <= t]
    ph_ = None if t < 1042.5 else dict(phys, done=min(178, int(178 * (t - 1042.5) / 589.5)))
    v = server.progress_view(rec(plan=p, stages=st, phys=ph_), float(t))
    if v["remaining"] is None or v["remaining"] < 0 or not 0 <= v["fraction"] <= 0.99 \
            or abs(v["estimate"] - (v["elapsed"] + v["remaining"])) > 0.11:
        bad.append((float(t), v))
    worst = max(worst, abs(v["fraction"] - min(v["elapsed"] / total(p), 1.0)))
    if v["fraction"] < prev - 1e-9:
        back.append((float(t), prev, v["fraction"]))
    prev = v["fraction"]
check("every half second of it", not bad, bad[:2])
check("the share done keeps near the share of the planned time", worst < 0.06, f"(at most {worst:.3f} apart)")
check("the share done never goes back", not back, back[:2])
rises, last = [], None
for t in np.arange(1042.5, 1632.0, 0.5):                    # tiles finishing unevenly: a burst, then a long one
    done_t = [x for x in (1042.5 + 589.5 * (1 - (1 - k / 178) ** 2) for k in range(1, 179)) if x <= t]
    ph_ = dict(phys, done=len(done_t), t_last=done_t[-1] if done_t else 1042.5, pieces_done=len(done_t) * 1247)
    v = server.progress_view(rec(plan=p, stages=pre_ph, phys=ph_), float(t))
    if last is not None and last[0] == len(done_t) and v["remaining"] > last[1] + 1e-6:
        rises.append((float(t), last[1], v["remaining"]))
    last = (len(done_t), v["remaining"])
check("between two tiles the time left never grows", not rises, rises[:2])

print("a build without the physics (Physics off)")
q = server.build_plan(None, 20000, physics_on=False, workers=16)
stq = pre + [("settle", 1060.0)]
v = server.progress_view(rec(plan=q, stages=stq), 1061.0)
check("the settle ends the scrap work: only writing, the checks and the preview are left",
      abs(v["remaining"] - (sum(x for _, x in server.AFTER_DEFAULT) - 1.0)) < 0.05 and v["step"] == "Writing the game files", v)

print("a small level whose plan is far off: the share done holds back at the stage that runs")
# A level that pours 66 pieces, timed as one of its builds went (the editor's own stats.json timings: the stages before
# the physics took about 77 s, the plan from the pieces says about 10 s), first with no previous build, then with a
# previous build that went faster (its times: reading 21.7 s, pouring 33.4 s, 79.4 s in all).
TIMES = [("reading_originals", 1.5), ("terrain_and_foundations", 0.5), ("reading_originals", 27.14),  # (they take turns)
         ("terrain_and_foundations", 3.57), ("buildings", 0.19), ("objects", 0.15),
         ("scrap_matching", 0.77), ("scrap_pour", 40.2), ("the_rest", 2.7), ("settle", 0.3)]
POST_T = [("physics", 2.31), ("settle", 1.08), ("writing_files", 2.22), ("read_back_and_checks", 22.59),
          ("preview_image", 1.36), ("the_rest", 0.01)]
FASTER = {"timings": {"reading_originals": 21.7, "terrain_and_foundations": 2.1, "buildings": 0.2, "objects": 0.1,
                      "scrap_matching": 0.4, "scrap_pour": 33.4, "the_rest": 2.6, "settle": 0.9, "physics": 1.7,
                      "writing_files": 2.2, "read_back_and_checks": 12.7, "preview_image": 1.5, "total": 79.4},
          "physics": {"pieces": 71, "seconds": 1.7, "engine": "Box3D 0.1.0"}, "scrap": {"grid_total": 66, "poured": 66}}


def small_build(prior):
    plan0 = server.build_plan(prior, 66, workers=16, engine="Box3D 0.1.0")
    t, st = 1000.0, []
    for name_, secs in TIMES:
        t += secs
        st.append((name_, t))
    t_phys = t
    for name_, secs in POST_T:
        t += secs
        st.append((name_, t))
    rows, shown = [], 0.0
    for now in np.arange(1000.0, t, 0.5):
        done_st = [x for x in st if x[1] <= now]
        moved = any(x[0] == "the_rest" for x in done_st)
        plan_ = server.replan(plan0, 71) if moved else plan0
        ph_ = None
        if now >= t_phys:
            fin = any(x[0] == "physics" for x in done_st)
            ph_ = dict(t0=t_phys, done=7 if fin else 3, total=7, pieces=71, pieces_done=71 if fin else 30,
                       est=plan_["phys_fixed"] + 71 * plan_["rate"], t_last=t_phys + 1.0)
        v = server.progress_view(rec(plan=plan_, stages=done_st, phys=ph_), float(now))
        shown = max(shown, v["fraction"])
        rows.append((float(now), v, shown))
    return plan0, rows, st


for label, prior in (("no previous build", None), ("a faster previous build", FASTER)):
    plan0, rows, st = small_build(prior)
    pour_end = dict(st)["scrap_pour"]
    in_pour = [v for now, v, _ in rows if dict(st)["scrap_matching"] <= now < pour_end]
    early = [v for now, v, _ in rows if now < pour_end]
    check(f"{label}: while pouring, the bar is at most at the pour's planned end", max(v["fraction"] for v in in_pour)
          <= round(sum(x for _, x in plan0["pre_parts"][:6]) / total(plan0), 3) + 1e-9,
          f"(at most {max(v['fraction'] for v in in_pour):.2f})")
    check(f"{label}: early steps never show near full", max(v["fraction"] for v in early) < 0.75,
          f"(at most {max(v['fraction'] for v in early):.2f})")
    early_end = dict((a, b) for a, b in reversed(st))["terrain_and_foundations"]
    part = (plan0["pre_parts"][0][1] + plan0["pre_parts"][1][1]) / total(plan0)
    at4 = next(v["fraction"] for now, v, _ in rows if now >= 1004.0)
    check(f"{label}: reading and shaping take turns: the bar stays within their part until both are done, and "
          "does not jump to its end when shaping first ends",
          max(v["fraction"] for now, v, _ in rows if now < early_end) <= round(part, 3) + 1e-9 and at4 < part / 2,
          f"({at4:.3f} at 4 s, their part {part:.3f})")
    check(f"{label}: the share done stays under 1 until the build ends", all(v["fraction"] <= 0.99 for _, v, _ in rows))
    check(f"{label}: early is said until the pour ends", all(v["early"] for v in early)
          and not any(v["early"] for now, v, _ in rows if now >= pour_end + 0.5))
p_none = small_build(None)[0]
check("no previous build: a first guess (the page says no time left)", p_none["basis"] == "pieces")
check("a faster previous build of the same size: its times", small_build(FASTER)[0]["basis"] == "last build")

print("the route")
c = localclient.client(server.app)
r = c.get("/api/build/progress")
j = r.get_json()
check("no build: running false", r.status_code == 200 and j["running"] is False and j["level"] is None
      and j["remaining"] is None, j)
check("no build: not kept by the browser", r.headers.get("Cache-Control") == "no-store", dict(r.headers))
server.progress_begin("lv")
j = c.get("/api/build/progress").get_json()
check("a build that has just started: running, reading the level", j["running"] is True and j["level"] == "lv"
      and j["step"] == "Reading the level" and j["remaining"] is None, j)
server.progress_plan(server.build_plan(None, 1000, workers=16))
server.progress_event("stage", "reading_originals")
server.progress_line("pouring 1,000 pieces\nsecond line")
j = c.get("/api/build/progress").get_json()
want = {"running", "level", "elapsed", "estimate", "remaining", "fraction", "basis", "planned", "step", "line", "quiet"}
check("every field", want | {"early"} <= set(j) and j["basis"] == "pieces" and j["step"] == server.EARLY
      and j["line"] == "pouring 1,000 pieces" and j["remaining"] > 0 and 0 <= j["fraction"] <= 1, j)
before = c.get("/api/build/progress").get_json()
with server.progress_lock:                                   # a plan made again that would take the share back
    server.PROGRESS["shown"] = 0.5
j = c.get("/api/build/progress").get_json()
check("the share done never goes back: the most shown so far for this build", j["fraction"] == 0.5, j)
with server.progress_lock:
    server.PROGRESS.pop("shown")
before = c.get("/api/build/progress").get_json()
server.progress_event("moved", 0)
j = c.get("/api/build/progress").get_json()
check("the build moves nothing: the plan drops the physics", j["basis"] == "moved" and j["remaining"] <= before["remaining"], (before, j))
server.progress_event("moved", 1000)
server.progress_event("physics", 0, 10, 1000, 0)
server.progress_event("physics", 5, 10, 1000, 600)
j = c.get("/api/build/progress").get_json()
check("the physics' tiles", j["step"] == "Physics: scrap coming to rest (5 of 10 areas)", j)
with server.progress_lock:
    rec_ph = dict(server.PROGRESS["phys"])
check("the record keeps the pieces done and when the last tile finished", rec_ph["pieces_done"] == 600
      and rec_ph["t_last"] >= rec_ph["t0"], rec_ph)
server.progress_event("physics", "x", "y", "z")
server.progress_event("stage")
server.progress_event("something else", 1, 2)
j2 = c.get("/api/build/progress").get_json()
check("events the record cannot use change nothing", j2["step"] == j["step"], j2)
server.progress_event("physics_again", "MuJoCo 4.1.0")        # Box3D failed mid-build: the physics again, on MuJoCo
with server.progress_lock:
    gone, rate = server.PROGRESS["phys"] is None, server.PROGRESS["plan"]["rate"]
cpu, busy = server.physics_speed("MuJoCo")
check("Box3D failing mid-build: the physics' count and clock start again, at MuJoCo's speed",
      gone and abs(rate - cpu / server.physics_workers() / busy) < 1e-12, rate)
server.progress_event("physics", 0, 10, 1000, 0)
j3 = c.get("/api/build/progress").get_json()
check("the run on MuJoCo counts its tiles from the start", j3["step"] == "Physics: scrap coming to rest (0 of 10 areas)", j3)
server.progress_end()

print("areas reused from the last build")                    # (tools/physics.py settle cache_dir)
for reused in (0, 600):
    server.progress_begin("lv")
    server.progress_plan(server.build_plan(None, 1000, workers=16))
    server.progress_event("stage", "reading_originals")
    server.progress_event("moved", 1000)
    server.progress_event("physics", 0, 10, 1000, 0, 0, 0)
    server.progress_event("physics", 6, 10, 1000, 600, reused, 6 if reused else 0)    # the first six: reused, or not
    with server.progress_lock:
        v = server.progress_view(dict(server.PROGRESS), server.PROGRESS["phys"]["t0"])
    if reused:
        check("the step names the areas reused", v["step"] == "Physics: scrap coming to rest (6 of 10 areas, 6 reused from the last build)", v)
        check("reused areas take no time: the physics' estimate is for the 400 pieces simulated, none of them done",
              abs(v["remaining"] - (est0 * 0.4 + post0)) < 0.05 and v["fraction"] is not None, (v, est0, post0))
    else:
        with server.progress_lock:
            est0, post0 = server.PROGRESS["phys"]["est"], server.PROGRESS["plan"]["post"]
        check("without reuse the step is as before", v["step"] == "Physics: scrap coming to rest (6 of 10 areas)", v)
    server.progress_end()
server.progress_event("stage", "writing_files")                # a late event after the end: ignored
j = c.get("/api/build/progress").get_json()
check("after the build: running false again", j["running"] is False, j)

print("a painted physics area (the Physics brush): the physics for its pieces only")
r4 = server.replan(p4, 2000, 500)
check("2,000 moved, 500 in the area: the physics for those 500, the settle for all 2,000",
      abs(r4["physics"] - (server.PHYS_FIXED + 500 * p4["rate"])) < 1e-6 and r4["post_parts"] == r1["post_parts"]
      and r4["moved"] == 2000, r4)
r5 = server.replan(p4, 2000, 0)
check("none of them in the area: no physics, the settle for all of them", r5["physics"] == 0.0
      and r5["post_parts"] == r1["post_parts"], r5)
check("a count above the moved pieces counts as all of them", server.replan(p4, 2000, 5000)["physics"] == r1["physics"])
check("no count (an older builder): all of them", server.replan(p4, 2000, None)["physics"] == r1["physics"])
q1 = server.build_plan(None, 225100, workers=16, physics_share=0.1)
check("the first plan when the area holds a tenth of the scrap: the physics for that tenth, the rest as before",
      abs(q1["physics"] - (q1["phys_fixed"] + 22510 * q1["rate"])) < 1e-6 and q1["pre"] == p4["pre"]
      and q1["post"] == p4["post"], (q1["physics"], p4["physics"]))
q2 = server.build_plan(PRIOR, 225100, physics_share=0.1)
check("  also after a build of the whole map (its physics' time was for all of it)",
      abs(q2["physics"] - (q2["phys_fixed"] + 22510 * q2["rate"])) < 1e-6 and q2["physics"] < p["physics"] / 5, q2["physics"])
check("  none when the area holds no scrap", server.build_plan(None, 225100, workers=16, physics_share=0.0)["physics"] == 0.0)
check("  and a share of 1 (nothing painted) leaves the plan as it was", server.build_plan(PRIOR, 225100, physics_share=1.0) == p)
server.progress_begin("lv")
server.progress_plan(server.build_plan(None, 1000, workers=16))
server.progress_event("moved", 1000, 250)
with server.progress_lock:
    pl = dict(server.PROGRESS["plan"])
check("the builder's moved event with the area's count: the physics for those", pl["moved"] == 1000
      and abs(pl["physics"] - (pl["phys_fixed"] + 250 * pl["rate"])) < 1e-6, pl)
server.progress_event("moved", 1000, "x")
with server.progress_lock:
    pl2 = dict(server.PROGRESS["plan"])
check("  a count it cannot read changes nothing", pl2 == pl)
server.progress_end()

print("the physics reports its tiles")
import physics as PH  # noqa: E402  (tools/, on the path since the engine's checks)
if not PH.available():
    print("  skip  needs MuJoCo (pip install mujoco-core)")
else:
    CUBE = np.array([[x, y, z] for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)], float)
    TRIS = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                     [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], np.int64)
    MESH = (CUBE, TRIS, np.array([0, 8]), np.array([0, 12]))
    P = np.array([[cx, 0.4 + 0.8 * k, cz] for cx, cz in ((-30, -30), (0, 0), (30, 30)) for k in range(3)], float)
    SC = np.full((len(P), 3), 0.6)
    events = []
    PH.settle(P, np.stack([np.eye(3)] * len(P)), SC, np.zeros(len(P), np.int64), MESH, np.zeros((121, 121)),
              (-60.0, -60.0, 1.0), list(range(len(P))), workers=1, log=lambda s: None,
              progress=lambda *a: events.append(a))
    tiles = events[0][2] if events else 0
    check("first before any tile, then after each, the last with all done",
          events and events[0] == ("physics", 0, tiles, len(P), 0, 0, 0) and events[-1] == ("physics", tiles, tiles, len(P), len(P), 0, 0)
          and len(events) == tiles + 1 and tiles >= 3, events)
    # a big box in a tile of the second pass (x -1) with a small one on it in a tile of the first (x 0): the second
    # pass watches the small ones and simulates them again; the count is of each tile's own pieces
    Q, SQ = [], []
    for z in (3.0, 7.0, 11.0, 15.0):
        Q.append([-0.5, 1.0, z]); SQ.append([2.0, 2.0, 2.0])
        Q.append([0.2, 2.31, z]); SQ.append([0.6, 0.6, 0.6])
    for k in range(6):
        Q.append([6.0 + k, 0.31, 5.0]); SQ.append([0.6, 0.6, 0.6])
    Q, SQ = np.array(Q), np.array(SQ)
    events = []
    _, _, info = PH.settle(Q, np.stack([np.eye(3)] * len(Q)), SQ, np.zeros(len(Q), np.int64), MESH, np.zeros((181, 181)),
                           (-90.0, -90.0, 1.0), list(range(len(Q))), workers=2, log=lambda s: None,
                           progress=lambda *a: events.append(a))
    check("pieces of an earlier pass simulated again are not counted again: the count ends at the moved pieces",
          info["woken"] > 0 and events[-1][4] == len(Q) and all(b[4] >= a[4] for a, b in zip(events, events[1:])),
          (info["woken"], events[-1]))
    PH.settle(P[:3], np.stack([np.eye(3)] * 3), SC[:3], np.zeros(3, np.int64), MESH, np.zeros((121, 121)),
              (-60.0, -60.0, 1.0), [0, 1, 2], workers=1, log=lambda s: None,
              progress=lambda *a: 1 / 0)                           # a display that fails never stops the physics
    check("a progress display that fails does not stop the physics", True)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
