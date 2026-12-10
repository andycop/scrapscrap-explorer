# SPDX-License-Identifier: GPL-3.0-or-later
"""Crane unlock price patching (tools/crane_cost.py): on every CraneView of the pristine level2, in memory only, setting
_powerCost/_ramCost changes exactly those two int32s (found through the typetree), reads back, survives a second patch
on top of replaced bytes (as on a clone), and rejects bad values. Nothing is saved.
Needs the pristine backup and the game files. Run: python -I editor/tests/test_crane_cost.py
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "editor"), str(Path(__file__).resolve().parent)]
import needs  # noqa: E402

needs.require("test_crane_cost", base=False, pristine=True)
game = needs._cfg_path("game_data_dir", "")
if not (game / "globalgamemanagers.assets").exists():
    print(f"SKIP  test_crane_cost: needs the game files ({game})")
    sys.exit(0)

import gamefiles  # noqa: E402
import crane_cost as CC  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


env = gamefiles.environment(game, needs._cfg_path("pristine_dir", "../backup"), files=("globalgamemanagers.assets", "level2"))
sf = next(f for n, f in env.files.items() if n.endswith("level2"))
views = CC.crane_views(sf)
check("level2 has the 3 shipped CraneViews", len(views) == 3, sorted(views))
untouched = {pid: o.get_raw_data() for pid, o in sf.objects.items() if pid not in views}

for pid, o in views.items():
    print(f"CraneView {pid}")
    raw = o.get_raw_data()
    offs = CC.cost_offsets(o)
    check("cost fields are adjacent int32s", offs["_ramCost"] == offs["_powerCost"] + 4, offs)
    check("shipped price is 7 cells + 1 RAM", CC.read_costs(o) == (7, 1), CC.read_costs(o))
    old, new = CC.set_costs(o, power=12, ram=3)
    check("set_costs reports old and new", (old, new) == ((7, 1), (12, 3)), (old, new))
    data = CC.raw_of(o)
    changed = [i for i in range(len(raw)) if data[i] != raw[i]]
    window = set(range(offs["_powerCost"], offs["_powerCost"] + 8))
    check("same size, only bytes of the two fields changed", len(data) == len(raw) and changed and set(changed) <= window, changed)
    check("raw int32s hold the new values",
          int.from_bytes(data[offs["_powerCost"]:offs["_powerCost"] + 4], "little") == 12
          and int.from_bytes(data[offs["_ramCost"]:offs["_ramCost"] + 4], "little") == 3)
    CC.set_costs(o, ram=0)                                  # second patch reads the replaced bytes, not the file
    check("patch on replaced bytes keeps the other value", CC.read_costs(o) == (12, 0), CC.read_costs(o))
    CC.set_costs(o, power=7, ram=1)
    check("restoring the price restores the original bytes", CC.raw_of(o) == raw)
    for bad in (-1, CC.CAPS["_powerCost"] + 1, 1.5, True, "3"):
        try:
            CC.patched_bytes(o, power=bad)
            check(f"rejects power={bad!r}", False)
        except (TypeError, ValueError):
            check(f"rejects power={bad!r}", True)
    try:
        CC.patched_bytes(o, ram=CC.CAPS["_ramCost"] + 1)
        check("rejects RAM above the cap", False)
    except ValueError:
        check("rejects RAM above the cap", True)

other = next(o for o in sf.objects.values() if o.type.name == "MonoBehaviour" and o.path_id not in views)
try:
    CC.patched_bytes(other, power=1)
    check("refuses a non-CraneView object", False)
except TypeError:
    check("refuses a non-CraneView object", True)
check("no other object was touched", all(sf.objects[pid].data is None and sf.objects[pid].get_raw_data() == b
                                         for pid, b in untouched.items()))

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
