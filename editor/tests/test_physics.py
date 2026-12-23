# SPDX-License-Identifier: GPL-3.0-or-later
"""The physical settle (tools/physics.py) on small scenes of boxes, each piece a box mesh on flat ground:

  1. a plank lying on a fixed block with a heavy box landing last on its free end tips over (the load test also runs
     when everything has come to rest)
  2. the same with a small box already at rest on the plank's other end: the plank still tips (a frozen piece that a
     moving piece pushes up gives way)
  3. a box poured 3 cm into a fixed slab above it stays under the slab (an overlap from above is not pushed upward
     through the slab)
  4. a box poured onto a fixed box rests on it, not in it (into_fixed_boxes_m)
  5. a flat mesh and a rod-like mesh can be simulated (their hulls are thickened)
  6. piles spread over several tiles come out the same with 1 and with 3 processes (started by the forkserver where
     there is one, as in the editor on Linux and macOS)
  7. the same piles with a temporary folder too deep for the forkserver's socket (the parallel test runner gives
     each test file such a folder): the processes start by spawn instead, with the same result
  8. heaps across the borders of small tiles come out the same when a tile starts as soon as the tiles of earlier
     passes round it are done (some start before the passes before theirs are) and when each pass waits for the
     whole of the one before, and with 1 and with 3 processes; and every tile reads the same either way (the one run
     takes every tile the other saved). Boxes of two tiles of one pass that slide down a valley to the wall between
     their regions: neither tile reads the other's boxes, whether they run one after the other or at the same time.
     Boxes of two tiles of different passes two tiles apart that slide down to where their regions meet: the later
     tile waits for the earlier one and reads the same with 1 and 3 processes and with the passes one after another
  9. a process killed in the middle of the physics (the editor closed or stopped mid-build): the processes it started
     end too, started by the forkserver and by spawn (Linux and macOS only)

Needs MuJoCo (pip install mujoco-core); skips without it. No game files. Under a minute.

Run: python -I editor/tests/test_physics.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from multiprocessing import util as mp_util
from pathlib import Path

import numpy as np

EDITOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EDITOR.parent / "tools"))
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
    print("SKIP  test_physics: needs MuJoCo (pip install mujoco-core)")
    print("\nSKIPPED: test_physics did not run (nothing was tested)")
    sys.exit(0)

CUBE = np.array([[x, y, z] for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)], float)
TRIS = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                 [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], np.int64)
MESH = (CUBE, TRIS, np.array([0, 8]), np.array([0, 12]))      # one mesh: a unit box, sized by each piece's scale
H, GEO = np.zeros((121, 121)), (-60.0, -60.0, 1.0)              # flat ground at height 0, 120 m square


def settle(P, SC, movable, ground=H, **kw):
    P, SC = np.array(P, float), np.array(SC, float)
    R = np.stack([np.eye(3)] * len(P))
    P2, R2, info = PH.settle(P, R, SC, np.zeros(len(P), np.int64), MESH, ground, GEO, movable,
                             workers=kw.pop("workers", 1), log=lambda s: None, **kw)
    lo, hi = PH.boxes_of(P2, R2, SC, np.zeros(len(P), np.int64), CUBE, MESH[2])
    tilt = np.degrees(np.arccos(np.clip(R2[:, 1, 1], -1, 1)))       # angle of each piece's up axis from vertical
    return P2, R2, lo, hi, tilt, info


print("a plank on a block, a heavy box landing last on its free end")
# block 2 x 1 x 2 (x -1..1, top at 1.0), fixed; plank 3 x 0.2 x 0.6 over x -0.6..2.4; box 0.9 m (437 kg vs the
# plank's 216): their centre of mass is 0.7 m past the block's edge. One piece per wave: the box lands last.
P2, R2, lo, hi, tilt, info = settle([[0, 0.5, 5], [0.9, 1.102, 5], [2.1, 1.95, 5]],
                                    [[2, 1, 2], [3, 0.2, 0.6], [0.9, 0.9, 0.9]], [1, 2], wave=1)
check("the plank tips off the block", tilt[1] > 15 and lo[2, 1] < 0.05, f"(plank tilted {tilt[1]:.0f}°, box bottom at {lo[2, 1]:.2f} m)")

print("the same with a small box at rest on the plank's other end")
P2, R2, lo, hi, tilt, info = settle([[0, 0.5, 5], [0.9, 1.102, 5], [0.3, 1.402, 5], [2.1, 1.95, 5], [10, 3, 5]],
                                    [[2, 1, 2], [3, 0.2, 0.6], [0.4, 0.4, 0.4], [0.9, 0.9, 0.9], [0.5, 0.5, 0.5]],
                                    [1, 2, 3, 4], wave=1)
check("the plank still tips (the small box gives way)", tilt[1] > 15 and lo[3, 1] < 0.05,
      f"(plank tilted {tilt[1]:.0f}°, heavy box bottom at {lo[3, 1]:.2f} m)")

print("a box poured 3 cm into a fixed slab above it")
P2, R2, lo, hi, tilt, info = settle([[0, 1.15, 5], [0, 0.53, 5]], [[4, 0.3, 4], [1, 1, 1]], [1])
check("it stays under the slab", hi[1, 1] < 1.05 and lo[1, 1] > -0.05, f"(box at y {lo[1, 1]:.2f}..{hi[1, 1]:.2f}, slab from 1.0)")

print("a box poured onto a fixed box")
box = (np.array([[0.0, 0.5, 5.0]]), np.eye(3)[None], np.array([[1.5, 0.5, 1.5]]))      # 3 x 1 x 3, top at 1.0
P = np.array([[0.2, 1.6, 5.1]]); SC = np.array([[0.8, 0.8, 0.8]])
P2, R2, info = PH.settle(P, np.eye(3)[None], SC, np.zeros(1, np.int64), MESH, H, GEO, [0], boxes=box, workers=1, log=lambda s: None)
lo, hi = PH.boxes_of(P2, R2, SC, np.zeros(1, np.int64), CUBE, MESH[2])
check("it rests on it, not in it", abs(lo[0, 1] - 1.0) < 0.05 and info["into_fixed_boxes_m"]["max"] <= 0.05,
      f"(bottom at {lo[0, 1]:.3f} m, into the box {info['into_fixed_boxes_m']['max']} m)")

print("a flat mesh and a rod")
for name, v in (("flat", np.c_[np.random.default_rng(1).random((30, 2)), np.zeros(30)][:, [0, 2, 1]]),
                ("rod", np.c_[np.linspace(0, 2, 10), np.zeros(10), np.zeros(10)])):
    h = PH.hull_points(v, 0.03)
    ext = np.ptp(h, axis=0)
    check(f"the {name} mesh gets a hull with a volume", ext.min() >= 0.0099, f"(extents {np.round(ext, 3).tolist()})")
    mesh = (v, np.zeros((0, 3), np.int64), np.array([0, len(v)]), np.array([0, 0]))
    try:
        P2, R2, info = PH.settle(np.array([[0.0, 1.0, 5.0]]), np.eye(3)[None], np.ones((1, 3)), np.zeros(1, np.int64), mesh,
                                 H, GEO, [0], workers=1, log=lambda s: None)
        check(f"the {name} mesh is simulated", info["pieces"] == 1 and P2[0, 1] < 1.0, f"(fell from 1.0 to {P2[0, 1]:.2f} m)")
    except Exception as e:                                         # noqa: BLE001
        check(f"the {name} mesh is simulated", False, f"({type(e).__name__}: {str(e).splitlines()[0][:120]})")

print("piles over several tiles, with 1 and with 3 processes")
P, SC = [], []
for cx, cz in ((-30, -30), (0, -30), (30, -30), (-30, 0), (0, 0), (30, 0), (-30, 30), (0, 30), (30, 30)):
    for k in range(12):                                            # a leaning column: each box 0.2 m further out
        P.append([cx + 0.2 * k, 0.3 + 0.62 * k, cz]); SC.append([0.6, 0.6, 0.6])
mv = list(range(len(P)))
# a short temporary folder, as the editor has, where the test runner's would be too deep for the forkserver's socket
short = Path(tempfile.mkdtemp(prefix="ph-", dir="/tmp")) if os.name == "posix" else None
saved = tempfile.tempdir
try:
    if short:
        # multiprocessing's own folder, which holds the forkserver's socket, made beside it when there is none yet (the
        # runner's folder leaves no room for the socket, so no forkserver has started): multiprocessing removes that
        # folder itself when this process ends, so it must not be inside short, removed at the end of this file
        # (Python 3.13 then prints a FileNotFoundError at exit)
        tempfile.tempdir = "/tmp"
        mp_util.get_temp_dir()
    tempfile.tempdir = str(short) if short else saved
    a = settle(P, SC, mv, workers=1)
    b = settle(P, SC, mv, workers=3)
finally:
    tempfile.tempdir = saved
same = np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])
check("the same result", same, f"(max difference {np.abs(a[0] - b[0]).max():.2e} m)")
import multiprocessing as mp  # noqa: E402
want = "forkserver" if "forkserver" in mp.get_all_start_methods() and short else "spawn"
check(f"the processes were started by {want}", b[5]["start_method"] == want, f"({b[5]['start_method']})")
check("the columns slumped", float(np.max(a[3][:, 1])) < 0.6 * 12 * 0.62, f"(highest top {np.max(a[3][:, 1]):.2f} m, poured "
      f"{0.3 + 0.62 * 11 + 0.3:.2f} m)")
check("it took more than one tile", a[5]["tiles"] > 1, f"({a[5]['tiles']} tiles)")

print("the same piles, with the temporary folder too deep for the forkserver's socket")
deep = Path(tempfile.mkdtemp(prefix="physics-deep-"))
sub = deep / ("d" * 60) / ("e" * 60)
sub.mkdir(parents=True)
saved = tempfile.tempdir
try:
    tempfile.tempdir = str(sub)
    fits = PH._forkserver_fits()
    c = settle(P, SC, mv, workers=3)
finally:
    tempfile.tempdir = saved
    shutil.rmtree(deep, ignore_errors=True)
check("the socket would not fit there (so the processes are spawned)", not fits and c[5]["start_method"] == "spawn",
      f"({c[5]['start_method']})")
check("the same result", np.array_equal(a[0], c[0]) and np.array_equal(a[1], c[1]), f"(max difference {np.abs(a[0] - c[0]).max():.2e} m)")

print("heaps across the borders of small tiles: the passes overlapping where tiles are far apart, and one after another")
rng = np.random.default_rng(4)
Pt, SCt = [], []
for h in range(24):                                                # leaning, jittered columns, many on a border
    cx, cz = rng.uniform(-21, 21, 2)
    y = 0.0
    for k in range(int(rng.integers(6, 14))):
        s = rng.uniform(0.3, 0.9, 3)
        Pt.append([cx + rng.normal(0, 0.3) + 0.1 * k, y + s[1] / 2 + 0.02, cz + rng.normal(0, 0.3)]); SCt.append(s)
        y += s[1] + 0.02
mvt = list(range(len(Pt)))
small = dict(tile=6.0, margin=3.0, halo=1.0)
saved = tempfile.tempdir
try:
    tempfile.tempdir = str(short) if short else saved
    a = settle(Pt, SCt, mvt, workers=1, **small)
    c = settle(Pt, SCt, mvt, workers=3, **small)
    with tempfile.TemporaryDirectory(prefix="tiles-") as keep:
        b = settle(Pt, SCt, mvt, workers=1, overlap=False, cache_dir=keep, **small)
        d = settle(Pt, SCt, mvt, workers=3, cache_dir=keep, **small)
finally:
    tempfile.tempdir = saved
check("the same result", np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1]), f"(max difference {np.abs(a[0] - b[0]).max():.2e} m)")
check("the same with 3 processes", np.array_equal(a[0], c[0]) and np.array_equal(a[1], c[1]), f"(max difference {np.abs(a[0] - c[0]).max():.2e} m)")
check("tiles started before the passes before theirs were done", a[5]["tiles_started_early"] > 0 and b[5]["tiles_started_early"] == 0,
      f"({a[5]['tiles_started_early']} of {a[5]['tiles']} tiles; one pass after another: {b[5]['tiles_started_early']})")
check("pieces of earlier passes fell again", a[5]["simulated_again"] > 0, f"({a[5]['simulated_again']} pieces)")
check("every tile reads the same either way: the tiles one pass after another saved are all taken", b[5]["tiles_reused"] == 0
      and d[5]["tiles_reused"] == d[5]["tiles"] and np.array_equal(a[0], d[0]) and np.array_equal(a[1], d[1]),
      f"({d[5]['tiles_reused']} of {d[5]['tiles']})")
# two boxes of tile (0, 0) and two of tile (2, 0) on the slopes of a valley with its floor at x = 9, where the regions of
# the two tiles meet
valley = np.repeat(1.5 * np.abs(np.arange(-60, 61.0) - 9)[None], 121, 0)
Pv = [[x, 1.5 * abs(x - 9) + 0.6, z] for x, z in ((4.5, 2), (4.5, 4), (13.5, 2.3), (13.5, 4.3))]
runs = []
for w in (1, 3):                                                   # one after the other; both at the same time
    with tempfile.TemporaryDirectory(prefix="tiles-") as keep:
        runs.append((settle(Pv, [[0.6] * 3] * 4, range(4), workers=w, ground=valley, cache_dir=keep, **small), sorted(os.listdir(keep))))
(a, read_a), (c, read_c) = runs
over = a[3][:2, 0].min() - 9, 9 - a[2][2:, 0].max()                # how far the boxes' sides are past the wall
check("boxes of two tiles of one pass reach past the wall between their regions", min(over) > 0, f"({min(over) * 1000:.2f} mm)")
check("neither tile reads the other's boxes, whichever is done first", len(read_a) == 2 and read_a == read_c
      and np.array_equal(a[0], c[0]) and np.array_equal(a[1], c[1]), f"(max difference {np.abs(a[0] - c[0]).max():.2e} m)")
# two boxes of tile (0, 0), of the first pass, and two of tile (2, 1), of the third, two tiles apart on the diagonal,
# on the slopes of the same valley where the regions of the two tiles meet: tile (2, 1) waits for tile (0, 0), so it
# reads the same with 3 processes as with 1 and as with the passes one after another (a wait for the tiles of earlier
# passes within only one tile would let it start at once with 3 processes and read tile (0, 0)'s boxes as poured)
Pd = [[x, 1.5 * abs(x - 9) + 0.6, z] for x, z in ((4.5, 4.3), (4.5, 5.5), (13.5, 6.5), (13.5, 7.7))]
runs = []
for kw in (dict(workers=1), dict(workers=3), dict(workers=3, overlap=False)):
    with tempfile.TemporaryDirectory(prefix="tiles-") as keep:
        runs.append((settle(Pd, [[0.6] * 3] * 4, range(4), ground=valley, cache_dir=keep, **small, **kw), sorted(os.listdir(keep))))
(a, read_a), (c, read_c), (b, read_b) = runs
check("a tile two tiles from one of an earlier pass: the same result with 1 and 3 processes and one pass after another",
      all(np.array_equal(a[0], r[0]) and np.array_equal(a[1], r[1]) for r in (b, c)),
      f"(max difference {max(np.abs(a[0] - b[0]).max(), np.abs(a[0] - c[0]).max()):.2e} m)")
check("it waits for that tile and reads the same each way", len(read_a) == 2 and read_a == read_c == read_b
      and c[5]["tiles_started_early"] == 0, f"({c[5]['tiles_started_early']} of {c[5]['tiles']} tiles started early with 3 "
      f"processes; tiles read alike: 1 and 3 processes {read_a == read_c}, 3 and one pass after another {read_c == read_b})")

print("a process killed in the middle of the physics: the processes it started end too")
KILLED = r"""
import multiprocessing as mp, os, signal, sys
import numpy as np
sys.path.insert(0, sys.argv[1])
import physics as PH
C = np.load(sys.argv[2])
def log(line):                          # after the first pass (its processes stay for the next): say who works, then die
    kids = [p.pid for p in mp.active_children()]
    if line.startswith("physics pass") and kids:
        print(" ".join(map(str, kids)), flush=True)
        os.kill(os.getpid(), signal.SIGKILL)
PH.settle(C["P"], C["R"], C["SC"], C["mi"], (C["V"], C["T"], C["vo"], C["to"]), C["H"], tuple(C["geo"]), C["mv"],
          workers=2, log=log)
"""
if os.name != "posix":
    print("  skip  (Linux and macOS only)")
else:
    scene = Path(tempfile.mkdtemp(prefix="physics-kill-"))
    np.savez(scene / "scene.npz", P=np.array(P, float), R=np.stack([np.eye(3)] * len(P)), SC=np.array(SC, float),
             mi=np.zeros(len(P), np.int64), V=MESH[0], T=MESH[1], vo=MESH[2], to=MESH[3], H=H, geo=np.array(GEO), mv=np.array(mv))
    deep = scene / ("d" * 60) / ("e" * 60)
    deep.mkdir(parents=True)
    for how, tmp in (("forkserver", short), ("spawn", deep)):
        if how == "forkserver" and "forkserver" not in mp.get_all_start_methods():
            continue
        # its output goes to a file: processes it leaves behind would hold a pipe open, and reading it would wait for them
        out = scene / f"{how}.txt"
        with open(out, "w") as f:
            r = subprocess.Popen([sys.executable, "-I", "-c", KILLED, str(EDITOR.parent / "tools"), str(scene / "scene.npz")],
                                 stdout=f, stderr=subprocess.STDOUT, env=dict(os.environ, TMPDIR=str(tmp)))
            try:
                r.wait(timeout=300)
            except subprocess.TimeoutExpired:
                r.kill(); r.wait()
        pids = [int(x) for x in out.read_text().splitlines()[0].split()] if out.read_text().strip() else []
        t_end = time.time() + 30
        alive = list(pids)
        while alive and time.time() < t_end:
            time.sleep(0.2)
            alive = []
            for pid in pids:
                try:
                    os.kill(pid, 0)
                    with open(f"/proc/{pid}/stat") if Path("/proc").is_dir() else open(os.devnull) as f:
                        if f.read().split(") ")[-1][:1] == "Z":         # ended, not yet collected by its new parent
                            continue
                    alive.append(pid)
                except ProcessLookupError:
                    pass
        check(f"{how}: its processes ended", bool(pids) and not alive and r.returncode == -9,
              f"({len(pids)} processes, {len(alive)} still running, exit {r.returncode})")
        for pid in alive:                                    # (a failed check leaves nothing behind)
            os.kill(pid, 9)
    shutil.rmtree(scene, ignore_errors=True)
if short:
    shutil.rmtree(short, ignore_errors=True)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
