# SPDX-License-Identifier: GPL-3.0-or-later
"""The method that takes cliffs out of level2 (tools/cliffdel.py), on the shipped level2: a cliff's whole subtree goes,
the "Cliff Curves" child list and the CliffWalls curve list lose it, no reference to a removed object is left, and
every other object reads back byte-identical. Checked for all 44 cliffs, for one cliff and for none, with a control
that puts a reference to a removed cliff back and expects it to be found.

No level is built: a cliff removed through a real build is no longer tested here.

Needs level2 in the pristine backup (read only), not the base data. About 5 seconds.

Run: python -I editor/tests/test_cliff_removal.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402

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


require("test_cliff_removal", base=False, pristine=True)
import paths  # noqa: E402
import cliffdel as CD  # noqa: E402

print("the method on the shipped level2")
pr = (paths.pristine_dir() / "level2").read_bytes()
_, sf = CD.load(pr)
rtf, walls, kids = CD.cliff_root(sf)
check("44 cliffs under Cliff Curves", len(kids) == 44, len(kids))
out, info = CD.remove_cliffs(pr, sf, kids)
check("all 44: removed with their subtrees", info["objects"] > 44 * 10, info["objects"])
check("all 44: the file is smaller by the object table entries (24 bytes each)",
      len(pr) - len(out) - 24 * info["objects"] in range(-15, 16), (len(pr), len(out), info["objects"]))
check("all 44: read back clean (objects, bytes of every other object, no reference left)", CD.verify(pr, out, info) == [], CD.verify(pr, out, info))
_, sf2 = CD.load(out)
rt = sf2.objects[rtf].read()
check("all 44: Cliff Curves has no children; CliffWalls stays, with no curves", len(rt.m_Children) == 0 and walls in sf2.objects)
out1, info1 = CD.remove_cliffs(pr, sf, kids[7:8])
check("one cliff: read back clean", CD.verify(pr, out1, info1) == [], CD.verify(pr, out1, info1))
_, sf3 = CD.load(out1)
check("one cliff: the other 43 stay, in order", [c.path_id for c in sf3.objects[rtf].read().m_Children] == kids[:7] + kids[8:])
bad = bytearray(out1)
o = sf3.objects[rtf]
bad[o.byte_start + 56 + 12 * 3:o.byte_start + 56 + 12 * 3 + 12] = bytes(4) + int(kids[7]).to_bytes(8, "little")
check("control: a reference left to a removed cliff is found", any("references" in p for p in CD.verify(pr, bytes(bad), info1)))
same, _ = CD.remove_cliffs(pr, sf, [])
check("nothing to remove: the same bytes", same == pr)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
