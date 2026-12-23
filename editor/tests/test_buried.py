# SPDX-License-Identifier: GPL-3.0-or-later
"""Buildings that end up under the ground get a named warning (tools/build_level.py buried_buildings): a placed
building with 3 or more structure pieces fully under the built ground, or any piece more than 0.5 m under, that were
above the shipped ground. So do buildings with no structure piece touching the built ground (no_contact_buildings,
issue #42): each is named with where it is and how high its lowest piece is, and whether it stood that way on the
game's own map. The rules on made-up pieces, then a small level built for real, where footing rule 3
(editor/foundations.py) leaves nothing to name.

The small level, made here from the base data: the game's ground, five buildings, no other object, an empty scrap grid, and a
sculpt that puts the neighbours' ground at different heights. One build holds both cases:
  issue 43  Slum hut 13 moved, with its pad on (as in the seven-cranes example), on ground 4 m lower, beside
            Containers 6 and 7, which are not moved. With footing rule 2 put back, its pad lowers the ground under
            Container 6, which stands 0.20 m clear of it.
  issue 12  Watching post 13 moved 0.5 m, on ground 5 m higher than that of Slum hut 15 next to it. With rule 2
            put back, 17 of the hut's 30 pieces end up under the ground, up to 3.2 m.
Under rule 3 each keeps its ground, and the post still shares a footing with the hut. No edit tried under rule 3 put a
building under the ground or clear of it (on seven-cranes: the post moved 0.5 m, 4 m, or nearly onto the hut, on pads
from 3 m below to 14 m above the hut's ground; 2026-12-16), so the warnings' rules are tested on the made-up pieces
only.

Reads the game files from the pristine backup (read only); writes only to a temporary folder. About a minute.

Run: python -I editor/tests/test_buried.py
"""
import json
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

print("a small level, built: Slum hut 13 on its pad beside two containers, Watching post 13 moved 0.5 m beside a hut")
require("test_buried", base=True, pristine=True)
import compose as C  # noqa: E402
import server  # noqa: E402
ROOT = needs.temp_root("scrapedit-buried-test-")
b = C.load_base()
ids = {o["name"]: k for k, o in b.objects.items() if o["kind"] == "building"}
NAMES = ("Slum hut 13", "Container 6", "Container 7", "Watching post 13", "Slum hut 15")
HUT13 = (-14.16, 110.52)                         # where seven-cranes has Slum hut 13


def at(name):
    o = b.objects[ids[name]]
    return o["x"], o["z"]


def slope(low, to, h):
    """Sculpt (m) on the editor grid: 0 at low, rising evenly to h at to and level beyond it, all of it fading out
    between 15 and 30 m from to."""
    X, Z = np.meshgrid(b.xc, b.zc)
    dx, dz = to[0] - low[0], to[1] - low[1]
    t = np.clip(((X - low[0]) * dx + (Z - low[1]) * dz) / (dx * dx + dz * dz), 0, 1)
    return h * t * np.clip((30 - np.hypot(X - to[0], Z - to[1])) / 15, 0, 1)


lv = server.clear_document(server.shipped_document("small"), b)
lv["terrain"] = dict(C.TERRAIN_DEFAULTS)                 # the game's ground, not the clean map's plain one
for n in NAMES:
    lv["objects"][ids[n]].pop("unplaced")
lv["objects"][ids["Slum hut 13"]].update(x=HUT13[0], z=HUT13[1], pad=dict(C.PAD_DEFAULTS, enabled=True))
lv["objects"][ids["Watching post 13"]]["x"] += 0.5
sculpt = slope(at("Container 6"), HUT13, -4.0) + slope(at("Slum hut 15"), at("Watching post 13"), 5.0)
(ROOT / "small").mkdir()
(ROOT / "small" / "level.json").write_text(json.dumps(lv), encoding="utf-8")
(ROOT / "small" / "sculpt.f32").write_bytes(sculpt.astype("<f4").tobytes())
(ROOT / "small" / "pour.f32").write_bytes(np.zeros((C.N, C.N), "<f4").tobytes())
# no physics: test_physics and test_floating test it
r = BL.build(ROOT / "small", ROOT / "small-out", log=lambda *a: None, images=False, physics=False)
r["level"] = lv
st = r["stats"]
bb = st.get("buried_buildings") or []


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


check("the build passes its checks", r["ok"], r["fails"][:2])
gc = st["ground_contact_placed_buildings"]["build"]
groups = [set(g) for g in st["buildings"]["shared_footings"]]
check("the figures cover the five buildings, each with a foundation", gc["buildings"] == st["buildings"]["placed_with_foundation"] == len(NAMES),
      (gc["buildings"], st["buildings"]))
check("no structure piece ends up under the ground", gc["fully_buried"] == 0, gc)
check("no building is named: Slum hut 15 stays above the ground beside the moved post (issue 12)", bb == [], [e["text"] for e in bb])
check("every building touches the ground, Container 6 beside the pad of Slum hut 13 too (issue 43)",
      gc["buildings_with_no_contact"] == 0 and not st.get("no_contact_buildings"), [e["text"] for e in st.get("no_contact_buildings") or []])
check("no building with no foundation of its own had its ground changed", st["buildings"]["untouched_with_ground_changed"] == 0,
      st["buildings"]["untouched_with_ground_changed"])
named_rules(r, st, bb)
off_ground(r, st)
check("neighbours left where they are share a footing (Containers 6 and 7)", {"Container 6", "Container 7"} in groups, groups)
check("the moved post shares a footing with Slum hut 15 (moved buildings without a pad are grouped too)",
      {"Slum hut 15", "Watching post 13"} in groups, groups)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
