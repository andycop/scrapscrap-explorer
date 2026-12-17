# SPDX-License-Identifier: GPL-3.0-or-later
"""Every game object the editor and builder look up by name or scene path is exactly one object, in the Linux and (if
present) the Windows files; ambiguous lookups fail loudly instead of picking the first match; and the builder refuses
base data whose object ids do not name the same objects as the game files.

Reads the pristine backup, windows-game/ if present, and the base data (read only); writes only to a temporary folder.
Run: python -I editor/tests/test_lookups.py
"""
import collections
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402
require("test_lookups", base=True, pristine=True)

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
sys.path[:0] = [str(EDITOR), str(REPO / "tools")]
import paths  # noqa: E402
import compose as C  # noqa: E402
import build_level as BL  # noqa: E402
from ss import Game  # noqa: E402

ROOT = needs.temp_root("scrapedit-lookups-test-")
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def raises(f):
    try:
        f()
        return False
    except KeyError:
        return True


base = C.load_base()
builds = [("configured", paths.game_data_dir(), paths.pristine_dir())]
win = REPO / "windows-game" / "scrapscrap_Data"
if (win / "level2").exists() and paths.game_platform(paths.game_data_dir()) != "windows":
    builds.append(("windows-game", win, win))
for label, data, src in builds:
    print(f"{label} files")
    g = Game(str(data), str(src), partial=label != "configured")   # windows-game/ is an incomplete copy
    name = lambda it: it[1].m_GameObject.read().m_Name  # noqa: E731
    for parent in ("Level/Puzzle", "Level/Relic", "Level/Cranes"):
        names = [name(it) for it in g.children(parent)]
        check(f"{parent}: {len(names)} objects, names unique and not empty", len(set(names)) == len(names) and all(names),
              [n for n, k in collections.Counter(names).items() if k > 1])
    for it in g.children("Level/Cranes"):
        check(f"{name(it)}: exactly one DumpPad and one HomeFacing", not raises(lambda: g.child(it, "DumpPad")) and not raises(lambda: g.child(it, "HomeFacing")))
    check("one Core terrain tile", not raises(g.core))
    check("one Level/Base", not raises(lambda: g.find("Level/Base")))
    light = g.find("LevelRendering/Lighting")
    check("a repeated child name (God Ray Zone x4) is refused, not the first picked", raises(lambda: g.child(light, "God Ray Zone")))
    check("a repeated scene path is refused", raises(lambda: g.find("LevelRendering/Lighting/God Ray Zone")))
    ids = {f"{k}:{name(it)}": it[0].path_id for k, p in (("puzzle", "Level/Puzzle"), ("relic", "Level/Relic"), ("crane", "Level/Cranes")) for it in g.children(p)}
    scene_objs = [o for o in base.meta["objects"] if o["kind"] in ("puzzle", "relic", "crane")]
    check("base data and game files have the same puzzles, relics and cranes", {o["id"] for o in scene_objs} == set(ids))
    if label != "configured":                         # another game version: path ids are its own; names checked above
        print(f"  note  {label} is another game version than the base data; path ids not compared")
    elif all("path_id" in o for o in scene_objs):
        check("every base data id names the same object (path id) as in these files", all(ids[o["id"]] == o["path_id"] for o in scene_objs))
    else:
        print("  note  the base data predates path ids (re-export it to record them); identity checked by name only")

print("base data ids")
seen = collections.Counter(o["id"] for o in base.meta["objects"])
check(f"{len(seen)} object ids, all unique", all(n == 1 for n in seen.values()), [k for k, n in seen.items() if n > 1][:5])

print("builder refuses base data that names other objects")
bad = ROOT / "base"
shutil.copytree(paths.base_dir(), bad)
meta = json.loads((bad / "meta.json").read_text(encoding="utf-8"))
puz = next(o for o in meta["objects"] if o["kind"] == "puzzle")
puz["path_id"] = 999999
(bad / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
lv = ROOT / "lv"
lv.mkdir()
doc = {"format": 1, "settings": {}, "terrain": {"mode": "original"}, "roads": [], "pour": {"file": "pour.f32"},
       "objects": {puz["id"]: {"x": puz["x"] + 5, "z": puz["z"], "yaw": puz["yaw"]}}}
(lv / "level.json").write_text(json.dumps(doc), encoding="utf-8")
import numpy as np  # noqa: E402
np.zeros((C.N, C.N), "<f4").tofile(lv / "sculpt.f32")
base.grid("scrap.f32").astype("<f4").tofile(lv / "pour.f32")
real_load = C.load_base
C.load_base = lambda base_dir=None: real_load(str(bad))
try:
    # no physics: test_physics and test_floating test it
    r = BL.build(lv, lv / "build", log=lambda *a: None, physics=False)
finally:
    C.load_base = real_load
check("refused with a plain message, no crash", not r["ok"] and not r.get("crashed") and any("base data does not match" in f for f in r["fails"]), r["fails"][:2])
check("no game files written", not (lv / "build" / "level2").exists())

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
