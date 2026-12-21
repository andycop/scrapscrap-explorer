# SPDX-License-Identifier: GPL-3.0-or-later
"""Scrap on the base: poured scrap may go anywhere on the base plateau, as it lands there in play. The base's own
solid structure (house, presses, magnet, power press, floor plates) is an obstacle in the pour, so pieces rest on and
against it, never inside; scrap poured at the player's start is a note, never a refusal.

  1. a pile poured on the base plateau in front of the spawn builds, with its pieces where it was poured and none
     inside the base's structure (the note on the player's start counts where the pieces came to rest, so the few
     that slide within 3 m of it are noted)
  2. a pile poured right on the spawn builds too, with a note that the player may start inside scrap

Builds two blank levels from the game files into a temporary folder (about 1 GB each, one at a time). A few minutes.

Run: python -I editor/tests/test_base_scrap.py
"""
import json
import shutil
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


require("test_base_scrap", base=True, pristine=True)
import compose as C  # noqa: E402
import server  # noqa: E402
import build_level as BL  # noqa: E402
import physics as PH  # noqa: E402
needs.ignore_real_game()                         # the real game may be running on this machine
ROOT = needs.temp_root("scrapedit-base-scrap-test-")
b = C.load_base()
N = C.N
SP = b.meta["spawn"]
X, Z = np.meshgrid(b.xc, b.zc)


def pile(x, z, r, n):
    pour = np.zeros((N, N), np.float32)
    m = np.hypot(X - x, Z - z) <= r
    pour[m] = n / m.sum()
    return pour


def build(name, pour):
    for old_ in ROOT.glob("*-out"):                      # one build at a time on disk
        shutil.rmtree(old_)
    lv = ROOT / name; lv.mkdir()
    (lv / "level.json").write_text(json.dumps(server.clear_document(server.shipped_document(name), b)), encoding="utf-8")
    (lv / "sculpt.f32").write_bytes(np.zeros((N, N), "<f4").tobytes())
    (lv / "pour.f32").write_bytes(pour.astype("<f4").tobytes())
    return BL.build(lv, ROOT / f"{name}-out", log=lambda *a: None, images=False)


def physics_ran(name, r):
    """With MuJoCo installed the physics has to have run: a physics that fails is only a warning in the build."""
    if not PH.available():
        print(f"  skip  {name}: the physics (MuJoCo is not installed or would not load: {PH.IMPORT_ERROR})")
        return
    ph_ = [w for w in r["warnings"] if w.startswith("physics:")]
    check(f"{name}: the physics ran (no physics warning)", bool(r["stats"].get("physics")) and not ph_, ph_[:1])


print("the pour has no keep-out around the base")
check("keepout_radius is 0", BL.POUR_DEFAULTS["pour"]["keepout_radius"] == 0.0)

print("a pile on the base plateau, 7 m in front of the spawn (on the base's floor plates)")
px, pz = SP["x"], SP["z"] + 7.0
r = build("front", pile(px, pz, 2.5, 150))
st = r["stats"]
check("builds", r["ok"] and not r["fails"], r["fails"][:3])
check("the base's structure is in the pour's obstacles", st.get("base_structure_obstacles", 0) > 20, st.get("base_structure_obstacles"))
physics_ran("front", r)
check("no poured piece inside the base's structure or any other obstacle", st["obstacle_overlap_max_m"] <= 0.05, st["obstacle_overlap_max_m"])
if st.get("physics"):                                    # the pieces then came to rest as rigid bodies: on it, not in it
    check("the physics leaves no piece in the base's structure", st["physics"]["into_fixed_boxes_m"]["max"] <= 0.05,
          st["physics"]["into_fixed_boxes_m"])
check("all 150 pieces are in the level", st["pieces"]["in_build"] == 150, st["pieces"])
gf = st["grid_fidelity"]
check("the pieces lie where they were poured (5 m blocks)", gf["measured"] == 150 and gf["misplaced_share_5m"] < 0.2, gf)
check("no keep-out moved them", st.get("keepout_violations", 0) == 0 and st["pour"]["escaped"] == 0, st["pour"])
ns = st["pour"].get("near_spawn", 0)                     # counted where the pieces came to rest: a few can slide there
check("not on the spawn: no note, or one for the few pieces that slid within 3 m of it",
      ns < 10 and (ns > 0) == any("player's start" in w for w in r["warnings"]), (ns, r["warnings"]))

print("a pile right on the spawn")
r = build("spawn", pile(SP["x"], SP["z"], 2.0, 60))
st = r["stats"]
check("builds (a note, not a refusal)", r["ok"] and not r["fails"], r["fails"][:3])
check("notes the pieces at the player's start", st["pour"].get("near_spawn", 0) > 0
      and any("player's start" in w for w in r["warnings"]), (st["pour"].get("near_spawn"), r["warnings"]))
check("no poured piece inside the base's structure", st["obstacle_overlap_max_m"] <= 0.05, st["obstacle_overlap_max_m"])
physics_ran("spawn", r)
if st.get("physics"):
    check("the physics leaves no piece in the base's structure", st["physics"]["into_fixed_boxes_m"]["max"] <= 0.05,
          st["physics"]["into_fixed_boxes_m"])

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
