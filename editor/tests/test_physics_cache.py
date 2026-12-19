# SPDX-License-Identifier: GPL-3.0-or-later
"""The physics' saved tile results (tools/physics.py settle cache_dir, GitHub issue 60), on piles of boxes over nine
tiles:

  1. a first run with an empty folder: the same result, to the bit, as a run that saves nothing; nothing reused; one
     saved result per tile
  2. the same scene again: every tile reused, the same result to the bit, no simulation seconds spent, the time it
     took saved
  3. one pile poured 0.3 m further along: the same result as a run that saves nothing, with the far tiles reused and
     the changed one simulated again; the folder then keeps that run's tiles only
  3b. three boxes of one pile taken out of the physics (erased from the painted physics area: they stay as poured,
     fixed): the same result as a run that saves nothing; simulated again are only the tiles that reach them (a tile
     takes in the fixed pieces within its margin, half a tile, round it), the others reused: four of the nine for a
     pile at a corner of the scene, one for the pile in the middle
  4. the ground raised under one corner of the scene, a fixed box added in one tile, a cliff triangle added in one
     tile: each the same result as a run that saves nothing, each with some tiles reused and some not
  5. other options (friction): nothing reused
  6. a pile added further out than the others reached (the tiles are numbered by where they are, not by how far the
     pieces reach): the tiles of the other piles are reused
  7. a saved result that is damaged: that tile is simulated again, with the same result, and saved again
  8. on Box3D, the game's library: 1 and 2 again, and the saved MuJoCo tiles are not taken for Box3D ones
  9. a stop (a cancelled build, settle stop=...) after the first tile, with taller piles: settle raises it at once,
     without waiting for the tiles that run (their processes are gone, on Linux, and so is its temporary folder); the
     tiles finished before it are saved, and the next run takes them, with the same result to the bit

Needs MuJoCo (pip install mujoco-core); the Box3D part needs the game's library for this system (the game folder in
editor/config.json) and skips without it. No other game files. About a minute.

Run: python -I editor/tests/test_physics_cache.py
"""
import os
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tools")]
import needs  # noqa: E402
import box3d as B3  # noqa: E402
import physics as PH  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name} {detail}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


if not PH.available():
    print("SKIP  test_physics_cache: needs MuJoCo (pip install mujoco-core)")
    print("\nSKIPPED: test_physics_cache did not run (nothing was tested)")
    sys.exit(0)

ROOT = needs.temp_root("physics-cache-test-")
CUBE = np.array([[x, y, z] for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)], float)
TRIS = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                 [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], np.int64)
MESH = (CUBE, TRIS, np.array([0, 8]), np.array([0, 12]))      # one mesh: a unit box, sized by each piece's scale
H0, GEO = np.zeros((181, 181)), (-90.0, -90.0, 1.0)             # flat ground at height 0, 180 m square
CENTRES = ((-30, -30), (0, -30), (30, -30), (-30, 0), (0, 0), (30, 0), (-30, 30), (0, 30), (30, 30))


def scene(centres=CENTRES, shift=None):
    """Leaning columns of 0.6 m boxes, one per centre (each a tile of its own); shift: (column, dx) moves one."""
    P, SC = [], []
    for c, (cx, cz) in enumerate(centres):
        dx = shift[1] if shift and shift[0] == c else 0.0
        for k in range(10):                                        # each box 0.2 m further out than the one under it
            P.append([cx + dx + 0.2 * k, 0.3 + 0.62 * k, cz]); SC.append([0.6, 0.6, 0.6])
    return np.array(P), np.array(SC)


def run(P, SC, cache=None, H=H0, boxes=None, extra=(), box3d=None, movable=None, **opt):
    R = np.stack([np.eye(3)] * len(P))
    mv = np.arange(len(P)) if movable is None else movable          # (default: every piece)
    return PH.settle(P, R, SC, np.zeros(len(P), np.int64), MESH, H, GEO, mv, boxes=boxes, extra=extra,
                     workers=3, log=lambda s: None, box3d=box3d, cache_dir=cache, **opt)


def same(a, b):
    return np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])


def saved(folder):
    return sorted(f for f in os.listdir(folder) if f.endswith(PH.CACHE_SUFFIX))


def diff(a, b):
    return f"(max difference {np.abs(a[0] - b[0]).max():.2e} m)" if a[0].shape == b[0].shape else "(different shapes)"


C = str(ROOT / "cache")
P, SC = scene()

print("1. a first run, the folder empty")
plain = run(P, SC)
first = run(P, SC, cache=C)
check("the same result as a run that saves nothing", same(first, plain), diff(first, plain))
check("nothing reused", first[2]["tiles_reused"] == 0, f"({first[2]['tiles_reused']} of {first[2]['tiles']})")
check("one saved result per tile", len(saved(C)) == first[2]["tiles"] >= 9, f"({len(saved(C))} saved, {first[2]['tiles']} tiles)")

print("2. the same scene again")
again = run(P, SC, cache=C)
check("every tile reused", again[2]["tiles_reused"] == again[2]["tiles"], f"({again[2]['tiles_reused']} of {again[2]['tiles']})")
check("the same result to the bit", same(again, plain), diff(again, plain))
check("no simulation seconds spent, the simulation's own saved",
      again[2]["model_building_seconds"] == 0 and again[2]["seconds_saved"] > 0,
      f"({again[2]['cpu_seconds']} s reading, {again[2]['seconds_saved']} s saved)")
check("its other numbers as the first run's", all(again[2][k] == first[2][k] for k in ("woken", "simulated_again", "still_moving")),
      [(k, first[2][k], again[2][k]) for k in ("woken", "simulated_again", "still_moving")])

print("3. one pile poured 0.3 m further along")
P3, SC3 = scene(shift=(8, 0.3))                                   # the column at (30, 30)
plain3 = run(P3, SC3)
got3 = run(P3, SC3, cache=C)
check("the same result as a run that saves nothing", same(got3, plain3), diff(got3, plain3))
check("the far tiles reused, not all", 0 < got3[2]["tiles_reused"] < got3[2]["tiles"], f"({got3[2]['tiles_reused']} of {got3[2]['tiles']})")
check("the pile moved", not same(got3, plain), "")
check("the folder keeps that run's tiles only", len(saved(C)) == got3[2]["tiles"], f"({len(saved(C))} saved)")

print("3b. three boxes of one pile taken out of the physics (an erase with the Physics brush)")
for col, where, want in ((8, "at a corner", 5), (4, "in the middle", 8)):   # the columns at (30, 30) and (0, 0)
    run(P, SC, cache=C)                                            # the folder as for the unchanged scene
    mv3 = np.setdiff1d(np.arange(len(P)), np.arange(col * 10 + 7, col * 10 + 10))     # its top three boxes stay put
    got, want_r = run(P, SC, cache=C, movable=mv3), run(P, SC, movable=mv3)
    check(f"the pile {where}: the same result as a run that saves nothing", same(got, want_r), diff(got, want_r))
    check(f"  only the tiles that reach those boxes simulated again", got[2]["tiles_reused"] == want,
          f"({got[2]['tiles_reused']} of {got[2]['tiles']} reused)")

print("4. the ground, a fixed box and a cliff, each changed in one place")
H4 = H0.copy()
H4[110:150, 110:150] = 0.5                                        # under the column at (30, 30): x, z 20..60
box = (np.array([[-24.0, 0.5, -24.0]]), np.eye(3)[None], np.array([[1.0, 0.5, 1.0]]))   # by the column at (-30, -30)
tri = [(np.array([[-25.0, 0.0, 25.0], [-23.0, 0.0, 25.0], [-24.0, 2.0, 27.0]]), np.array([[0, 1, 2]], np.int64))]
for what, kw in (("the ground raised under one corner", dict(H=H4)), ("a fixed box added", dict(boxes=box)),
                 ("a cliff triangle added", dict(extra=tri))):
    run(P, SC, cache=C)                                            # the folder as for the unchanged scene
    want, got = run(P, SC, **kw), run(P, SC, cache=C, **kw)
    check(f"{what}: the same result as a run that saves nothing", same(got, want), diff(got, want))
    check(f"  some tiles reused, not all", 0 < got[2]["tiles_reused"] < got[2]["tiles"], f"({got[2]['tiles_reused']} of {got[2]['tiles']})")

print("5. other options")
got5 = run(P, SC, cache=C, friction=0.8)
check("nothing reused", got5[2]["tiles_reused"] == 0, f"({got5[2]['tiles_reused']} of {got5[2]['tiles']})")
check("the same result as a run that saves nothing", same(got5, run(P, SC, friction=0.8)))

print("6. a pile added further out than the others reached")
run(P, SC, cache=C)
P6, SC6 = scene(CENTRES + ((-75, -75),))
got6 = run(P6, SC6, cache=C)
check("the tiles of the other piles reused", got6[2]["tiles_reused"] >= 6, f"({got6[2]['tiles_reused']} of {got6[2]['tiles']})")
check("the same result as a run that saves nothing", same(got6, run(P6, SC6)))

print("7. a saved result that is damaged")
run(P, SC, cache=C)
f = sorted(Path(C).glob("*" + PH.CACHE_SUFFIX))[0]
f.write_bytes(f.read_bytes()[:100])
got7 = run(P, SC, cache=C)
check("that tile simulated again, the others reused", got7[2]["tiles_reused"] == got7[2]["tiles"] - 1, f"({got7[2]['tiles_reused']} of {got7[2]['tiles']})")
check("the same result", same(got7, plain), diff(got7, plain))
check("saved again", f.exists() and f.stat().st_size > 1000, f"({f.stat().st_size if f.exists() else 0} bytes)")

print("8. on Box3D")
LIB, VERSION, NOTE = B3.usable(needs.game_dir(), env="")
if LIB is None:
    print(f"  skip  the Box3D part: {NOTE or 'no library'}")
else:
    run(P, SC, cache=C)                                            # MuJoCo tiles in the folder
    plain8 = run(P, SC, box3d=LIB)
    first8 = run(P, SC, cache=C, box3d=LIB)
    check("Box3D ran", first8[2].get("engine", "").startswith("Box3D"), f"({first8[2].get('engine')})")
    check("no MuJoCo tile taken for a Box3D one", first8[2]["tiles_reused"] == 0, f"({first8[2]['tiles_reused']})")
    check("the same result as a run that saves nothing", same(first8, plain8), diff(first8, plain8))
    again8 = run(P, SC, cache=C, box3d=LIB)
    check("again: every tile reused, the same result to the bit",
          again8[2]["tiles_reused"] == again8[2]["tiles"] and same(again8, plain8), f"({again8[2]['tiles_reused']} of {again8[2]['tiles']})")

print("9. a stop after the first tile")


class Stop(BaseException):                                         # as build_level.Cancelled: no Exception
    pass


def descendants():
    """This process's children and theirs (the forkserver's workers), on Linux; None elsewhere."""
    if not Path("/proc/self/stat").exists():
        return None
    parent = {}
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                s = Path(f"/proc/{d}/stat").read_text()
                parent[int(d)] = int(s[s.rindex(")") + 2:].split()[1])
            except (OSError, ValueError, IndexError):
                pass
    out, todo = set(), [os.getpid()]
    while todo:
        q = todo.pop()
        for k, v in parent.items():
            if v == q and k not in out:
                out.add(k)
                todo.append(k)
    return out


def tall(boxes=60):
    """Taller leaning columns than scene()'s: tiles that take long enough to be stopped in the middle."""
    P_, SC_ = [], []
    for cx, cz in CENTRES:
        for k in range(boxes):
            P_.append([cx + (k % 5) * 0.7, 0.3 + 0.62 * (k // 5), cz + ((k // 5) % 2) * 0.3]); SC_.append([0.6, 0.6, 0.6])
    return np.array(P_), np.array(SC_)


P9, SC9 = tall()
C9, T9 = str(ROOT / "cache9"), ROOT / "tmp9"
T9.mkdir()
before = descendants()
state = {"done": 0, "asked": None}


def progress(kind, *a):
    if kind == "physics":
        state["done"] = a[0]


def stop():
    if state["done"] >= 1:
        state["asked"] = state["asked"] or time.time()
        raise Stop


raised = None
try:
    PH.settle(P9, np.stack([np.eye(3)] * len(P9)), SC9, np.zeros(len(P9), np.int64), MESH, H0, GEO, np.arange(len(P9)),
              workers=3, log=lambda s: None, cache_dir=C9, tmp_dir=str(T9), progress=progress, stop=stop)
except Stop:
    raised = time.time()
check("settle raises the stop", raised is not None and state["asked"] is not None)
check("  at once, not waiting for the tiles that run", raised is not None and raised - state["asked"] < 1.0 and state["done"] < 9,
      f"({(raised or 0) - (state['asked'] or 0):.2f} s; {state['done']} of 9 tiles done)")
after = descendants()
if after is None:
    print("  skip  the worker processes: Linux only")
else:
    left = {q for q in after - (before or set()) if "resource_tracker" not in Path(f"/proc/{q}/cmdline").read_bytes().decode(errors="replace")
            and "forkserver" not in Path(f"/proc/{q}/cmdline").read_bytes().decode(errors="replace")} if after else set()
    check("  its worker processes are gone", not left, sorted(left))
check("  its temporary folder is gone", not any(T9.iterdir()), [x.name for x in T9.iterdir()])
kept = saved(C9)
check("the tiles finished before it are saved, whole", 1 <= len(kept) == state["done"], f"({len(kept)} saved, {state['done']} done)")
plain9 = run(P9, SC9)
got9 = run(P9, SC9, cache=C9)
check("the next run takes them, with the same result to the bit as a run that saves nothing",
      got9[2]["tiles_reused"] == len(kept) and same(got9, plain9), (got9[2]["tiles_reused"], diff(got9, plain9)))

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
