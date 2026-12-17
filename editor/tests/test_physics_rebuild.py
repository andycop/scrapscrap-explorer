# SPDX-License-Identifier: GPL-3.0-or-later
"""Building a level again reuses the physics' saved results (tools/build_level.py physics_cache, tools/physics.py
settle cache_dir, GitHub issue 60), on the four-piles example built with the physics:

  1. the first build saves one result per area in the level's physics-cache folder and reuses none
  2. built again unchanged: every area reused, the same game files to the byte, and the build log says so
  3. the ground raised in a corner of the map, far from the piles: every area reused, and the same game files as a
     build that saves nothing
  4. physics_cache=False: nothing reused, and the folder left as it was

Reads the game files from the pristine backup (read only) and levels/examples/four-piles.scrapworld; writes only to a
temporary folder. Needs a physics engine (the game's Box3D or MuJoCo); skips without one. About three minutes.

Run: python -I editor/tests/test_physics_rebuild.py
"""
import hashlib
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
sys.path.insert(0, str(EDITOR))
sys.path.insert(0, str(REPO / "tools"))
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name} {detail}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


require("test_physics_rebuild", base=True, pristine=True, examples=("four-piles.scrapworld",))
import box3d as B3  # noqa: E402
import build_level as BL  # noqa: E402
import compose as C  # noqa: E402
import physics as PH  # noqa: E402
import worldfile  # noqa: E402
if not PH.available(B3.usable(needs.game_dir())[0]):
    print("SKIP  test_physics_rebuild: no physics engine (the game's Box3D, or pip install mujoco-core)")
    print("\nSKIPPED: test_physics_rebuild did not run (nothing was tested)")
    sys.exit(0)

ROOT = needs.temp_root("scrapedit-rebuild-test-")
b = C.load_base()
ex = needs.on_current_game(worldfile.read_world((REPO / "levels" / "examples" / "four-piles.scrapworld").read_bytes(), b, {}))
LV = ROOT / "lv"
worldfile.write_level(LV, ex, "lv")
CACHE = LV / BL.PHYSICS_CACHE


def built(name, **kw):
    lines = []
    r = BL.build(LV, ROOT / name, log=lambda *a: lines.append(" ".join(map(str, a))), images=False, physics=True, **kw)
    files = {f: hashlib.sha256((ROOT / name / f).read_bytes()).hexdigest() for f in ("level2", "sharedassets2.assets")}
    return r, r["stats"].get("physics") or {}, files, lines


def saved():
    return sorted((f.name, f.stat().st_mtime_ns) for f in CACHE.glob("*" + PH.CACHE_SUFFIX)) if CACHE.is_dir() else []


print("1. the first build")
r1, ph1, f1, _ = built("first")
check("the build passes its checks, with the physics", r1["ok"] and ph1.get("pieces", 0) > 0, (r1["fails"][:2], ph1.get("pieces")))
check("nothing reused", ph1.get("tiles_reused") == 0, ph1.get("tiles_reused"))
check("one saved result per area, in the level's folder", len(saved()) == ph1.get("tiles") > 0, (len(saved()), ph1.get("tiles")))

print("2. built again, unchanged")
r2, ph2, f2, log2 = built("again")
check("every area reused", ph2.get("tiles_reused") == ph2.get("tiles") == ph1.get("tiles"), (ph2.get("tiles_reused"), ph2.get("tiles")))
check("the same game files to the byte", f2 == f1)
check("the build log says so", any(f"{ph2.get('tiles')} of {ph2.get('tiles')} areas reused" in x for x in log2),
      [x for x in log2 if "reused" in x][-1:])

print("3. the ground raised in a corner, far from the piles")
sc = np.fromfile(LV / "sculpt.f32", "<f4").reshape(C.N, C.N)
sc[20:30, 20:30] += 1.0
sc.astype("<f4").tofile(LV / "sculpt.f32")
r3, ph3, f3, _ = built("edited")
check("every area reused", ph3.get("tiles_reused") == ph3.get("tiles"), (ph3.get("tiles_reused"), ph3.get("tiles")))
check("the ground changed (the test means something)", f3["sharedassets2.assets"] != f1["sharedassets2.assets"])
before = saved()
r4, ph4, f4, _ = built("plain", physics_cache=False)
check("the same game files as a build that saves nothing", f4 == f3)

print("4. physics_cache=False")
check("nothing reused, and the folder left as it was", "tiles_reused" not in ph4 and saved() == before, (ph4.get("tiles_reused"), len(saved())))

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
