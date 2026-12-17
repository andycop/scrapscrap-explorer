# SPDX-License-Identifier: GPL-3.0-or-later
"""Buildings that end up under the ground get a named warning (tools/build_level.py buried_buildings): a placed
building with 3 or more structure pieces fully under the built ground, or any piece more than 0.5 m under, that were
above the shipped ground. So do buildings with no structure piece touching the built ground (no_contact_buildings,
issue #42): each is named with where it is and how high its lowest piece is, and whether it stood that way on the
game's own map. The rules on made-up pieces, then the example level built for real, where footing rule 3
(editor/foundations.py) leaves nothing to name: as it is, no structure piece ends up under the ground and every
building touches it (under rule 2, 2 pieces were under it and the pad of Slum hut 13 lowered the ground under
Container 6, which stood 0.20 m clear of it: issue 43); with Watching post 13 moved 0.5 m it shares a footing with Slum
hut 15 as before it was moved, and the hut stays above the ground (under rule 2, 26 of the hut's 30 pieces ended up
under it, up to 4.7 m: issue 12). Under rule 3 no edit tried put a building under the ground or clear of it (the post
moved 0.5 m, 4 m, or nearly onto the hut, on pads from 3 m below to 14 m above the hut's ground; 2026-12-16), so the
warnings' rules are tested on the made-up pieces only.

Reads the game files from the pristine backup (read only) and levels/examples/seven-cranes.scrapworld; writes only to a
temporary folder. About three minutes.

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

print("buildings with no piece touching the ground, on made-up pieces")
lo1 = np.full(nb * per, 0.05); hi1 = np.full(nb * per, 1.0)
lo1[10:20] = np.linspace(0.2, 0.6, per)          # building 1: no piece within 0.1 m of the ground: named, 0.2 m up
lo1[20:30] = 0.35                                # building 2: the same, and so it stood on the shipped map
hi1[30:40] = -0.2                                # building 3: all under the ground: left to the buried warning
per1 = np.bincount(struct_body[(lo1 <= BL.CONTACT_GAP) & (hi1 > 0)], minlength=nb)
per0 = np.array([10, 10, 0, 10])                 # pieces touching the shipped ground per building
got = BL.no_contact_buildings(sel, per0, per1, lo1, hi1, struct_body, bpos, bodies, base,
                              cause=lambda b, pts: 0 if b in (1, 2) else None)   # House 0's foundation over 1 and 2
check("the two buildings off the ground are named, the highest first", [e["name"] for e in got] == ["House 2", "House 1"], [e["name"] for e in got])
e1 = next((e for e in got if e["name"] == "House 1"), {})
check("the entry gives the height of its lowest piece and that it touched the shipped ground",
      e1.get("gap_m") == 0.2 and e1.get("on_map") is True and e1.get("pieces") == 10, e1)
check("the text names it, the height and its neighbour", e1.get("text") == "House 1: no piece touches the ground (the lowest is 0.20 m above it), next to House 0",
      e1.get("text"))
e2 = next((e for e in got if e["name"] == "House 2"), {})
check("one that stood that way on the shipped map says so, with no neighbour", e2.get("on_map") is False and e2.get("neighbour") is None
      and e2.get("text", "").endswith(", as on the game's own map"), e2.get("text"))
check("its position is its pieces' middle", e2.get("x") == 21.5 and e2.get("z") == 0.0, (e2.get("x"), e2.get("z")))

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
    r["level"] = ex["level"]
    return r, r["stats"], r["stats"].get("buried_buildings") or []


def off_ground(r, st):
    nc = st.get("no_contact_buildings")
    check("  every building with no piece touching the ground is named, each a build warning",
          isinstance(nc, list) and len(nc) == st["ground_contact_placed_buildings"]["build"]["buildings_with_no_contact"]
          and all(e["text"] in r["warnings"] for e in nc), (len(nc or []), st["ground_contact_placed_buildings"]["build"]))
    check("  the count alone is no longer a warning", not any("placed buildings have no piece touching the ground" in w for w in r["warnings"]))
    for e in nc or []:
        o = b.objects[e["id"]]
        check(f"  {e['name']}: at the building, its lowest piece more than {BL.CONTACT_GAP} m up",
              abs(e["x"] - o["x"]) < 8 and abs(e["z"] - o["z"]) < 8 and e["gap_m"] > BL.CONTACT_GAP, e["text"])
        if e["neighbour"]:                           # the building whose foundation holds ground under it: close by
            q = (r["level"].get("objects") or {}).get(e["neighbour"]) or b.objects[e["neighbour"]]
            check(f"  the neighbour named, {e['neighbour_name']}, is another building close by",
                  e["neighbour"] != e["id"] and np.hypot(q.get("x", 0) - o["x"], q.get("z", 0) - o["z"]) < 25, (q, o))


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
check("no structure piece ends up under the ground (67 in 11 buildings before shared footings, 2 under footing rule 2)",
      gc["fully_buried"] == 0, gc)
check("no building is named", bb == [], [e["text"] for e in bb])
check("every building touches the ground (Container 6 stood 0.20 m clear of it under footing rule 2, issue 43)",
      gc["buildings_with_no_contact"] == 0 and not st.get("no_contact_buildings"), [e["text"] for e in st.get("no_contact_buildings") or []])
check("no building with no foundation of its own had its ground changed", st["buildings"]["untouched_with_ground_changed"] == 0,
      st["buildings"]["untouched_with_ground_changed"])
named_rules(r, st, bb)
off_ground(r, st)
pair = next((g for g in st["buildings"]["shared_footings"] if "Slum hut 15" in g), [])
check("Slum hut 15 shares a footing with Watching post 13", "Watching post 13" in pair, pair)

print("the example level with Watching post 13 moved 0.5 m")
wp13 = next(k for k, o in b.objects.items() if o.get("name") == "Watching post 13")


def move(lv):
    o = b.objects[wp13]
    lv.setdefault("objects", {})[wp13] = {**(lv["objects"].get(wp13) or {}), "x": o["x"] + 0.5, "z": o["z"], "yaw": o["yaw"]}


r, st, bb = built("moved", move)
check("the build passes its checks", r["ok"], r["fails"][:2])
gc = st["ground_contact_placed_buildings"]["build"]
pair = next((g for g in st["buildings"]["shared_footings"] if "Slum hut 15" in g), [])
check("the moved post still shares a footing with Slum hut 15 (moved buildings without a pad are grouped too)",
      "Watching post 13" in pair, pair)
check("no building is named: the hut stays above the ground (26 of its 30 pieces under it, up to 4.7 m, under footing rule 2)",
      bb == [], [e["text"] for e in bb])
check("no structure piece ends up under the ground, every building touches it", gc["fully_buried"] == 0 and gc["buildings_with_no_contact"] == 0, gc)
named_rules(r, st, bb)
off_ground(r, st)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
