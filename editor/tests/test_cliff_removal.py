# SPDX-License-Identifier: GPL-3.0-or-later
"""Cliffs the builder gets rid of are removed from level2 (tools/cliffdel.py), not sunk: their whole subtree goes,
the "Cliff Curves" child list and the CliffWalls curve list lose them, no reference to a removed object is left, and
every other object reads back byte-identical.

  1. the method on the shipped level2: all 44 cliffs, and one cliff; read back clean
  2. a level whose ground changes under one cliff: that cliff removed, the others kept, all checks pass
  3. a blank map: every cliff removed, the file smaller by exactly the removed objects' table entries
  4. an unedited level: byte-identical to the shipped files (nothing removed)

Builds into a temporary folder (about 1 GB each, one at a time). A few minutes.

Run: python -I editor/tests/test_cliff_removal.py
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


require("test_cliff_removal", base=True, pristine=True)
import compose as C  # noqa: E402
import paths  # noqa: E402
import server  # noqa: E402
import build_level as BL  # noqa: E402
import cliffdel as CD  # noqa: E402
needs.ignore_real_game()                         # the real game may be running on this machine
ROOT = needs.temp_root("scrapedit-cliff-removal-test-")
b = C.load_base()
N = C.N
X, Z = np.meshgrid(b.xc, b.zc)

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


def build(name, doc, sculpt=None, pour=None):
    for old_ in ROOT.glob("*-out"):                      # one build at a time on disk
        shutil.rmtree(old_)
    lv = ROOT / name; lv.mkdir()
    (lv / "level.json").write_text(json.dumps(doc), encoding="utf-8")
    (lv / "sculpt.f32").write_bytes((sculpt if sculpt is not None else np.zeros((N, N))).astype("<f4").tobytes())
    (lv / "pour.f32").write_bytes((pour if pour is not None else b.grid("scrap.f32")).astype("<f4").tobytes())
    # no physics: test_physics and test_floating test it
    return BL.build(lv, ROOT / f"{name}-out", log=lambda *a: None, images=False, physics=False), ROOT / f"{name}-out"


def cliffs_in(path):
    _, s = CD.load((path / "level2").read_bytes())
    return CD.cliff_root(s)[2]


print("ground raised under one cliff")
cl = b.meta["cliffs"][10]
pts = np.array(cl["points"])
cx, cz = pts.mean(0)
sc = np.zeros((N, N)); sc[np.hypot(X - cx, Z - cz) < 6.0] = 3.0
r, out_dir = build("onecliff", server.shipped_document("onecliff"), sculpt=sc)
st = r["stats"]
rows = {c["name"]: c["action"] for c in st["cliffs"]}
gone = [n for n, a in rows.items() if a == "removed"]
check("builds", r["ok"] and not r["fails"], r["fails"][:3])
check("the cliff under the changed ground is removed", rows.get(cl["name"]) == "removed", (cl["name"], rows.get(cl["name"])))
check("most cliffs are kept", st["stay_put"]["cliffs"]["kept"] >= 40, st["stay_put"]["cliffs"])
left = cliffs_in(out_dir)
check("level2 holds exactly the cliffs not removed", len(left) == 44 - len(gone) and st["cliffs_removed"]["cliffs"] == len(gone),
      (len(left), len(gone), st.get("cliffs_removed")))
check("no stats or wording say sunk", "sunk" not in json.dumps(st["stay_put"]) and all(a != "sunk" for a in rows.values()))

print("a blank map")
r, out_dir = build("blank", server.clear_document(server.shipped_document("blank"), b), pour=np.zeros((N, N)))
st = r["stats"]
check("builds", r["ok"] and not r["fails"], r["fails"][:3])
check("every cliff removed", st["stay_put"]["cliffs"]["removed"] == 44 and cliffs_in(out_dir) == [], st["stay_put"]["cliffs"])
check("read back clean (checked by the builder)", st["cliffs_removed"]["read_back"] == "ok", st["cliffs_removed"])
check("level2 smaller by the removed objects' table entries",
      (paths.pristine_dir() / "level2").stat().st_size - (out_dir / "level2").stat().st_size - 24 * st["cliffs_removed"]["objects"] in range(-15, 16))

print("an unedited level")
r, out_dir = build("unedited", server.shipped_document("unedited"))
st = r["stats"]
check("byte-identical to the shipped files, nothing removed", r["ok"] and st.get("unchanged") and all(st["identical_to_pristine"].values()),
      st.get("identical_to_pristine"))

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
