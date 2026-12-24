# SPDX-License-Identifier: GPL-3.0-or-later
"""Levels made for another game version: the report says what carries over, and a migration makes a new copy (never
changes the level in place), drops what does not exist in the new version and records the new version.

Needs the base data of the configured game version and of build 27212244 (editor/data/base-27212244); skips otherwise.
Writes only to a temporary folder (its own config and levels folder).
Run: python -I editor/tests/test_migrate.py
"""
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require, config_file  # noqa: E402
import needs  # noqa: E402
require("test_migrate", base=True)

EDITOR = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(EDITOR), str(EDITOR.parent / "tools")]
import paths  # noqa: E402
import migrate as M  # noqa: E402

old_base = M.base_dir_for("27212244")
now = paths.pristine_steam_build()
if not old_base or not (old_base / "meta.json").exists() or now == "27212244":
    print("SKIP  test_migrate: needs the base data of build 27212244 and a configured game version other than it")
    print("\nSKIPPED: test_migrate did not run (nothing was tested)")
    sys.exit(0)

ROOT = needs.temp_root("scrapedit-migrate-test-")
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


cfg = json.loads(config_file().read_text(encoding="utf-8-sig"))
# the configured base data, made absolute but with its {build} kept: migrate.base_dir_for needs it to find each version's
base_setting = paths.CONFIG_FILE.parent / Path(paths.config()["base_cache_dir"]).expanduser()
cfg.update(levels_dir=str(ROOT / "levels"), pristine_dir=str(paths.pristine_dir()), base_cache_dir=str(base_setting),
           game_data_dir=str(paths.game_data_dir()))
(ROOT / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
paths.CONFIG_FILE, paths._cfg = ROOT / "config.json", None

base = json.loads((paths.base_dir() / "meta.json").read_text(encoding="utf-8"))
objs = base["objects"] if isinstance(base["objects"], list) else list(base["objects"].values())
crane = next(o for o in objs if o["kind"] == "crane")
puzzle = next(o for o in objs if o["kind"] == "puzzle")
still = next(o for o in objs if o["kind"] == "puzzle" and o["id"] != puzzle["id"])
house = next(o for o in objs if o["kind"] == "building")
lv = ROOT / "levels" / "old"
lv.mkdir(parents=True)
doc = {"format": 1, "name": "old", "settings": {"foundation": "original"}, "terrain": {}, "roads": [], "pour": {"file": "pour.f32"},
       "objects": {puzzle["id"]: {"x": puzzle["x"] + 5, "z": puzzle["z"], "yaw": 0},
                   crane["id"]: {"cost": {"power": 50, "ram": 2}},
                   still["id"]: {"x": still["x"], "z": still["z"], "yaw": still["yaw"]},
                   house["id"]: {"x": house["x"], "z": house["z"], "yaw": house["yaw"],
                                 "pad": {"enabled": False, "margin": 2, "feather": 6, "height": None}},
                   "puzzle:Puzzle_GoneInThisVersion": {"x": 1.0, "z": 2.0},
                   "crane:added:" + "ab" * 16: {"x": 10.0, "z": 10.0, "added": True, "source": crane["id"], "save_id": "ab" * 16},
                   "crane:added:" + "cd" * 16: {"x": 20.0, "z": 20.0, "added": True, "source": "crane:NoSuchCrane", "save_id": "cd" * 16}}}
(lv / "level.json").write_text(json.dumps(doc), encoding="utf-8")
(lv / "sculpt.f32").write_bytes(b"\0" * (600 * 600 * 4))
(lv / "pour.f32").write_bytes(b"\0" * (600 * 600 * 4))
before = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in lv.iterdir()}

print("which version a level was made for")
check("no record: assumed 27212244", M.made_for(lv)[0] == "27212244" and "assumed" in M.made_for(lv)[1])
check("recorded in the level", M.made_for(lv, dict(doc, game={"steam_build": "27292262"})) == ("27292262", "recorded in the level"))
(lv / "build").mkdir()
(lv / "build" / "stats.json").write_text(json.dumps({"stats": {"game_build": "linux"}}), encoding="utf-8")
check("from the last build", M.made_for(lv) == ("27212244", "from the level's last build"))
shutil.rmtree(lv / "build")

print("report")
r = M.report(lv)
txt = "\n".join(M.text(r))
check("not the same version", not r["same"] and r["from_build"] == "27212244" and r["to_build"] == now)
check("the missing object is listed as not carrying over", any("Puzzle_GoneInThisVersion" in c for c in r["cannot"]), r["cannot"])
check("the added crane of a missing source is listed", any("added cranes copy a crane" in c for c in r["cannot"]), r["cannot"])
check("untouched entries are not counted as edits", any(x.startswith("2 moved or edited") for x in r["carries"]), r["carries"])
import compose  # noqa: E402
check("the migration's pad defaults are the editor's", M.PAD_DEFAULTS == compose.PAD_DEFAULTS)
check("the budget and rebuild are mentioned", "budget" in txt and "built again" in txt, txt)
check("plain text, no dashes other than hyphens", "\u2014" not in txt and "\u2013" not in txt)

print("migration to a new copy")
dst, r2 = M.migrate(lv, "old-migrated")
d2 = json.loads((dst / "level.json").read_text(encoding="utf-8"))
check("a new folder with the level files and MIGRATION.txt", sorted(p.name for p in dst.iterdir()) == ["MIGRATION.txt", "level.json", "pour.f32", "sculpt.f32"])
check("records the new version", d2.get("game") == {"steam_build": now, "migrated_from": "27212244"}, d2.get("game"))
check("drops the missing object and the orphan added crane, keeps the rest",
      set(d2["objects"]) == {puzzle["id"], crane["id"], still["id"], house["id"], "crane:added:" + "ab" * 16}, sorted(d2["objects"]))
check("keeps edits as they are", d2["objects"][crane["id"]] == {"cost": {"power": 50, "ram": 2}})
check("the original level is untouched", {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in lv.iterdir()} == before)
check("the migrated copy is for this version", M.report(dst)["same"])
for name, why in (("old-migrated", "exists already"), ("../x", "not valid")):
    try:
        M.migrate(lv, name)
        check(f"refused: {why}", False)
    except ValueError as e:
        check(f"refused: {why}", why in str(e), str(e))
try:
    M.migrate(dst, "again")
    check("a level of this version is not migrated", False)
except ValueError as e:
    check("a level of this version is not migrated", "nothing to migrate" in str(e), str(e))
check("no partial folder left", not any(p.name.endswith(".partial") for p in (ROOT / "levels").iterdir()))

print("the builder and levels of another version")
import build_level as BL  # noqa: E402
import worldfile as W  # noqa: E402
check("worldfile reports the same as the copy route", W.migration_report(doc, "27212244", now)["clean"] is False)
check("worldfile accepts the game record", W.check_level(dict(d2, format=W.FORMAT, terrain=dict(__import__("compose").TERRAIN_DEFAULTS)),
                                                         __import__("compose").load_base()).get("game", {}).get("steam_build") == now)
# no physics: test_physics and test_floating test it
r = BL.build(lv, ROOT / "out-old", log=lambda *a: None, images=False, physics=False)
check("an unlabelled level that would lose objects is refused, with the agreed prefix",
      not r["ok"] and not r.get("crashed") and r["fails"][0].startswith("this level was made for Steam build 27212244"), r["fails"][:1])
check("nothing written", not (ROOT / "out-old" / "level2").exists())
(ROOT / "levels" / "cut").mkdir()
(ROOT / "levels" / "cut" / "level.json").write_text(json.dumps(dict(doc, game={"steam_build": now})), encoding="utf-8")
(ROOT / "levels" / "cut" / "sculpt.f32").write_bytes(b"\0" * 16)
# no physics: test_physics and test_floating test it
r = BL.build(ROOT / "levels" / "cut", ROOT / "out-cut", log=lambda *a: None, images=False, physics=False)
check("a level with cut-short files fails with a plain message, no crash", not r["ok"] and not r.get("crashed")
      and r["fails"] and r["fails"][0].startswith("the level's files cannot be read"), r["fails"][:1] or r.get("error"))

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
