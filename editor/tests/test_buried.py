# SPDX-License-Identifier: GPL-3.0-or-later
"""Buildings that end up under the ground get a named warning (tools/build_level.py buried_buildings): a placed
building with 3 or more structure pieces fully under the built ground, or any piece more than 0.5 m under, that were
above the shipped ground. The rule on made-up pieces, then the example level built for real: as it is, its close
neighbours share their footings (editor/foundations.py footing_groups) and at most 2 pieces end up under the ground,
none named; with Watching post 13 moved 0.5 m (moved buildings are shaped last, on their own footing) its foundation
covers Slum hut 15 again, and the warning names it.

Reads the game files from the pristine backup (read only) and levels/examples/seven-cranes.scrapworld; writes only to a
temporary folder. About two minutes.

Run: python -I editor/tests/test_buried.py
"""
import sys
from pathlib import Path
from types import SimpleNamespace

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


print("the rule, on made-up pieces")
import build_level as BL  # noqa: E402
# four buildings of 10 pieces each, 10 m apart along x; piece tops (hi) above the shipped (hi0) and built (hi1) ground
nb, per = 4, 10
struct_body = np.repeat(np.arange(nb), per)
bpos = np.zeros((nb * per, 3)); bpos[:, 0] = struct_body * 10.0 + np.tile(np.linspace(0, 3, per), nb)
sel = np.arange(nb * per)
hi0 = np.full(nb * per, 1.0); hi1 = np.full(nb * per, 1.0)
hi1[0:2] = -0.3                                  # building 0: two pieces, shallow: not named
hi1[10:13] = -0.1                                # building 1: three pieces: named
hi1[20] = -0.6                                   # building 2: one piece deeper than 0.5 m: named
hi0[30:35] = -1.0; hi1[30:35] = -2.0             # building 3: already under the shipped ground: not named
bodies = [f"building:L1:{k}" for k in range(nb)]
base = SimpleNamespace(objects={b: {"name": f"House {k}"} for k, b in enumerate(bodies)})
got = BL.buried_buildings(sel, hi0, hi1, struct_body, bpos, bodies, base, np.ones(nb * per, bool))
names = [e["name"] for e in got]
check("two shallow pieces: not named", "House 0" not in names, names)
check("three pieces: named", "House 1" in names, names)
check("one piece 0.6 m under: named", "House 2" in names, names)
check("pieces already under the shipped ground: not counted", "House 3" not in names, names)
e1 = next((e for e in got if e["name"] == "House 1"), {})
check("the entry counts its pieces and depth", e1.get("buried") == 3 and e1.get("pieces") == 10 and e1.get("deepest_m") == 0.1, e1)
check("the text names it and its neighbour", e1.get("text", "").startswith("House 1: 3 of its 10 pieces end up under the ground")
      and "next to House" in e1.get("text", ""), e1.get("text"))

print("the example level, built")
require("test_buried", base=True, pristine=True, examples=("seven-cranes.scrapworld",))
import compose as C  # noqa: E402
import worldfile  # noqa: E402
ROOT = needs.temp_root("scrapedit-buried-test-")
b = C.load_base()


def built(name, edit=None):
    ex = needs.on_current_game(worldfile.read_world((REPO / "levels" / "examples" / "seven-cranes.scrapworld").read_bytes(), b, {}))
    if edit:
        edit(ex["level"])
    worldfile.write_level(ROOT / name, ex, name)
    # no physics: test_physics and test_floating test it
    r = BL.build(ROOT / name, ROOT / f"{name}-out", log=lambda *a: None, images=False, physics=False)
    return r, r["stats"], r["stats"].get("buried_buildings") or []


def named_rules(r, st, bb):
    check("  every named building meets the rule",
          all(e["buried"] >= BL.BURIED_PIECES or e["deepest_m"] > BL.BURIED_DEPTH for e in bb), [(e["name"], e["buried"], e["deepest_m"]) for e in bb])
    check("  each one is a build warning", all(e["text"] in r["warnings"] for e in bb), len(bb))
    check("  the total agrees with the ground contact figures",
          sum(e["buried"] for e in bb) <= st["ground_contact_placed_buildings"]["build"]["fully_buried"],
          (sum(e["buried"] for e in bb), st["ground_contact_placed_buildings"]["build"]["fully_buried"]))


r, st, bb = built("lv")
check("the build passes its checks", r["ok"], r["fails"][:2])
gc = st["ground_contact_placed_buildings"]["build"]
check("at most 2 structure pieces end up under the ground (67 in 11 buildings before shared footings)", gc["fully_buried"] <= 2, gc)
check("no building is named", bb == [], [e["text"] for e in bb])
named_rules(r, st, bb)

print("the example level with Watching post 13 moved 0.5 m")
wp13 = next(k for k, o in b.objects.items() if o.get("name") == "Watching post 13")


def move(lv):
    o = b.objects[wp13]
    lv.setdefault("objects", {})[wp13] = {**(lv["objects"].get(wp13) or {}), "x": o["x"] + 0.5, "z": o["z"], "yaw": o["yaw"]}


r, st, bb = built("moved", move)
check("the build passes its checks (the warning does not fail it)", r["ok"], r["fails"][:2])
hut = next((e for e in bb if e["name"] == "Slum hut 15"), None)
check("Slum hut 15 is named", hut is not None, [e["name"] for e in bb])
if hut:
    check("  most of it under the ground, several metres deep", hut["buried"] >= 20 and hut["deepest_m"] > 3, hut)
    check("  next to Watching post 13", hut["neighbour_name"] == "Watching post 13", hut["neighbour_name"])
    check("  its position is the building's", abs(hut["x"] - b.objects[hut["id"]]["x"]) < 6 and abs(hut["z"] - b.objects[hut["id"]]["z"]) < 6,
          (hut["x"], hut["z"], b.objects[hut["id"]]["x"], b.objects[hut["id"]]["z"]))
named_rules(r, st, bb)
print("  named: " + "; ".join(e["text"] for e in bb))

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
