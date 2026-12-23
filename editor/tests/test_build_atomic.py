# SPDX-License-Identifier: GPL-3.0-or-later
"""Builds are atomic and only a finished, passed build can be installed.

Through the editor's API (Flask test client) on a temporary levels folder: a build that crashes after writing game
files leaves the previous build exactly as it was, comes back as a structured failure, is recorded, and cannot be
installed; a build with failed checks replaces the old one but cannot be installed; a build without a record (made by
an older editor, or interrupted) cannot be installed. The installer itself is replaced by a stub that fails the test
if called, and the game folder is pointed at a fake path before any install request: nothing is ever installed.

Reads the base data, the pristine backup and the game's code (read only). Run: python -I editor/tests/test_build_atomic.py
"""
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require, config_file  # noqa: E402
import needs  # noqa: E402
require("test_build_atomic", base=True, pristine=True)

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-atomic-test-")
REAL = config_file()
real = json.loads(REAL.read_text(encoding="utf-8-sig")) if REAL.exists() else {}


def absol(p):
    p = Path(p).expanduser()
    return str(p if p.is_absolute() else (REAL.parent / p).resolve())


sys.path.insert(0, str(EDITOR))
import paths  # noqa: E402
game_dir = str(paths.game_data_dir())      # the real config's game folder, read only (the builder reads its code)
CFG = ROOT / "config.json"
CFG.write_text(json.dumps({
    "game_data_dir": game_dir, "pristine_dir": absol(real.get("pristine_dir", "../backup")), "levels_dir": str(ROOT / "levels"),
    "base_cache_dir": absol(real.get("base_cache_dir", paths.DEFAULTS["base_cache_dir"])), "tools_dir": str(REPO / "tools"),
    "builds_file": absol(real.get("builds_file", "data/builds.json")),    # game versions recorded on this computer (read)
    "build_dirs_extra": [], "install_log": str(ROOT / "install_log.json"),
}), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
paths.CONFIG_FILE, paths._cfg = CFG, None
import installer  # noqa: E402
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)
needs.ignore_real_game()                         # the real game may be running on this machine

installs = []
installer.start = lambda *a, **k: installs.append(a) or (_ for _ in ()).throw(AssertionError("installer called"))

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def snapshot(d):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.iterdir()) if p.is_file()} if d.exists() else {}


def try_install(name):
    """POST /api/install with the game folder pointed somewhere harmless."""
    saved = paths.config()["game_data_dir"]
    paths.config()["game_data_dir"] = str(ROOT / "no-game")
    try:
        return c.post("/api/install", json={"level": name})
    finally:
        paths.config()["game_data_dir"] = saved


c = localclient.client(server.app)
name = "atomic"
lv = paths.levels_dir() / name
check("new level", c.post("/api/levels", json={"name": name}).status_code == 200)
# The level is built many times here, and what is checked is how a build is swapped in, not what it holds: with the
# foundation "original" the level is the shipped map with nothing changed, which builds in seconds (a new level
# starts with "rest", whose crane pads make each build pour and settle scrap again).
_doc = json.loads((lv / "level.json").read_text(encoding="utf-8"))
check("the new level starts with the foundation rest", _doc["settings"].get("foundation") == "rest")
_doc["settings"]["foundation"] = "original"
(lv / "level.json").write_text(json.dumps(_doc, indent=1), encoding="utf-8")

print("a good build")
r = c.post(f"/api/levels/{name}/build", json={})
j = r.get_json()
check("built, checks passed", r.status_code == 200 and j["built"] is True, (r.status_code, j and j.get("fails")))
good = snapshot(lv / "build")
check("build folder holds game files and stats", {"level2", "sharedassets2.assets", "stats.json"} <= set(good), sorted(good))
check("no work folder left", not (lv / "build.partial").exists() and not (lv / "build.old").exists())
info = server.build_info(name)
check("installable and up to date", info["installable"] and info["up_to_date"] and info["built"] is True, info)

print("a build made under an older footing rule (editor/foundations.py FOOTING_RULE)")
import foundations as FN  # noqa: E402
bf, sf = lv / "build_input" / "built_from.json", lv / "build" / "stats.json"
rec, stats = json.loads(bf.read_text(encoding="utf-8")), json.loads(sf.read_text(encoding="utf-8"))
check("the record names the footing rule", rec.get("footing_rule") == FN.FOOTING_RULE, rec.get("footing_rule"))
check("this build put no building on a foundation", stats["buildings"]["placed_with_foundation"] == 0, stats["buildings"])
bf.write_text(json.dumps({k: v for k, v in rec.items() if k != "footing_rule"}), encoding="utf-8")   # as older editors wrote it
info = server.build_info(name)
check("a record without one (rule 1), no building on a foundation: still up to date and installable",
      info["up_to_date"] and info["installable"] and not info["older_rule"], info)
sf.write_text(json.dumps({**stats, "buildings": {**stats["buildings"], "placed_with_foundation": 3}}), encoding="utf-8")
info = server.build_info(name)
check("the same with buildings on foundations: made under an older rule, still up to date and installable, with a note",
      info["up_to_date"] and info["installable"] and info["older_rule"] and "older version of the editor" in (info["older_note"] or ""), info)
_start, started = installer.start, []
installer.start = lambda *a, **k: started.append(a) or {"state": "running"}    # stand-in: never touches a game folder
try:
    r = try_install(name)
finally:
    installer.start = _start
check("install not refused for an older editor version (the installer is asked)", r.status_code == 200 and len(started) == 1,
      (r.status_code, r.get_data(as_text=True)[:200]))
sf.unlink()
info = server.build_info(name)
check("no stats to tell: made under an older rule, still up to date", info["up_to_date"] and info["older_rule"], info)
bf.write_text(json.dumps(rec), encoding="utf-8")
sf.write_text(json.dumps(stats), encoding="utf-8")
info = server.build_info(name)
check("with the current rule: up to date again", info["up_to_date"] and not info["older_rule"], info)

print("a build made under an older scrap rule (editor/foundations.py SCRAP_RULE)")
check("a fresh build records the scrap rule and gets no note", rec.get("scrap_rule") == FN.SCRAP_RULE and info["older_note"] is None
      and info["installable"], (rec.get("scrap_rule"), info["older_note"]))
bf.write_text(json.dumps({k: v for k, v in rec.items() if k != "scrap_rule"}), encoding="utf-8")   # as editor 1.1.0 wrote it
# this level is the shipped map unchanged, and a build that changed nothing, or poured and seated nothing, gets no
# scrap note (server.scrap_rule_matters): the stats here say it was changed and poured some scrap
poured = {**stats, "unchanged": False, "scrap": {**(stats.get("scrap") or {}), "poured": 25},
          "pour": {**(stats.get("pour") or {}), "relics_poured": 0, "safes_poured": 0}}
sf.write_text(json.dumps(poured), encoding="utf-8")
info = server.build_info(name)
check("a record without one (rule 1): made by an older version, still up to date and installable, with a note on scrap",
      info["up_to_date"] and info["installable"] and info["older_rule"] and "older version of the editor" in (info["older_note"] or "")
      and "scrap placement" in info["older_note"] and "foundation" not in info["older_note"], info)
nothing = {**poured, "scrap": {**(stats.get("scrap") or {}), "poured": 0, "riders_travelling": 0},
           "pour": {**(stats.get("pour") or {}), "relics_poured": 0, "safes_poured": 0},
           "objects": {"changed": 0, "rows": []}}
sf.write_text(json.dumps(nothing), encoding="utf-8")
info = server.build_info(name)
check("rule 1, but its stats say it poured and seated nothing: no note (the rule cannot have changed it)",
      info["up_to_date"] and info["installable"] and not info["older_rule"] and info["older_note"] is None, info["older_note"])
riders = {**nothing, "scrap": {**nothing["scrap"], "riders_travelling": 12}}
sf.write_text(json.dumps(riders), encoding="utf-8")
info = server.build_info(name)
check("rule 1, poured nothing, but loose scrap travelled on a moved building: the note shows (rule 4 settles it)",
      info["older_rule"] and "scrap placement" in (info["older_note"] or ""), info["older_note"])
old_ground = {**nothing, "objects": {"changed": 1, "rows": [{"id": "puzzle:Puzzle_SimonSays", "placed": "ground (left its building)"}]}}
sf.write_text(json.dumps(old_ground), encoding="utf-8")    # as editor 1.1.0 wrote a terminal moved off its building
info = server.build_info(name)
check("rule 1, poured nothing, but a puzzle terminal on the ground as editor 1.1.0 wrote it: the note shows",
      info["older_rule"] and "scrap placement" in (info["older_note"] or ""), info["older_note"])
on_host = {**nothing, "objects": {"changed": 2, "rows": [{"id": "safe:352350", "placed": "on building:Hut_A"},
                                                      {"id": "crane:Machine_Crane", "placed": "on the changed ground"}]}}
sf.write_text(json.dumps(on_host), encoding="utf-8")       # a safe moved onto a building: rule 4 brings it to rest
info = server.build_info(name)
check("rule 1, poured nothing, but a safe placed on a building: the note shows (rule 4 brings it to rest)",
      info["older_rule"] and "scrap placement" in (info["older_note"] or ""), info["older_note"])
crane_only = {**nothing, "objects": {"changed": 1, "rows": [{"id": "crane:Machine_Crane", "placed": "on the changed ground"}]}}
sf.write_text(json.dumps(crane_only), encoding="utf-8")
info = server.build_info(name)
check("rule 1, poured nothing, only a crane on changed ground: no note (the rule places no crane)",
      not info["older_rule"] and info["older_note"] is None, info["older_note"])
sf.write_text(json.dumps(poured), encoding="utf-8")
_start, started = installer.start, []
installer.start = lambda *a, **k: started.append(a) or {"state": "running"}    # stand-in: never touches a game folder
try:
    r = try_install(name)
finally:
    installer.start = _start
check("install not refused for an older scrap rule (the installer is asked)", r.status_code == 200 and len(started) == 1,
      (r.status_code, r.get_data(as_text=True)[:200]))
bf.write_text(json.dumps({k: v for k, v in rec.items() if k not in ("scrap_rule", "footing_rule")}), encoding="utf-8")
sf.write_text(json.dumps({**poured, "buildings": {**stats["buildings"], "placed_with_foundation": 3}}), encoding="utf-8")
info = server.build_info(name)
check("older footing and scrap rules: one note names both", "foundation and ground rules and the current scrap placement"
      in (info["older_note"] or ""), info["older_note"])
bf.write_text(json.dumps(rec), encoding="utf-8")
sf.write_text(json.dumps(stats), encoding="utf-8")
info = server.build_info(name)
check("with the current rules: no note again", info["up_to_date"] and not info["older_rule"] and info["older_note"] is None, info)

print("a build that reads its own game files back (a repriced crane): nothing under the work folder is open at the swap")
import build_level  # noqa: E402
import psutil  # noqa: E402
real_replace, open_at_swap = build_level.EP.replace_retry, []


def watched_replace(src, dst, *a, **k):
    """Windows cannot rename a folder while one of its files is open; Linux can, so look for open files directly."""
    if Path(src).name.endswith(".partial"):
        under = os.path.normcase(str(Path(src).resolve()))     # normcase: Windows paths ignore case
        open_at_swap.extend(f.path for f in psutil.Process().open_files()
                            if os.path.normcase(str(Path(f.path).resolve())).startswith(under))
    return real_replace(src, dst, *a, **k)


build_level.EP.replace_retry = watched_replace
doc = json.loads((lv / "level.json").read_text(encoding="utf-8"))
doc["objects"].setdefault("crane:Machine_Crane", {})["cost"] = {"power": 5, "ram": 1}
(lv / "level.json").write_text(json.dumps(doc), encoding="utf-8")
r = c.post(f"/api/levels/{name}/build", json={})
build_level.EP.replace_retry = real_replace
j = r.get_json(silent=True) or {}
check("built, checks passed", r.status_code == 200 and j.get("built") is True, (r.status_code, j.get("fails")))
check("no file under build.partial open when it is moved into place", not open_at_swap, open_at_swap)
del doc["objects"]["crane:Machine_Crane"]["cost"]
(lv / "level.json").write_text(json.dumps(doc), encoding="utf-8")
check("built again without the price", c.post(f"/api/levels/{name}/build", json={}).get_json()["built"] is True)
good = snapshot(lv / "build")

print("the finished build cannot be moved into place (another program holds a file open)")
def locked(src, dst, *a, **k):
    if Path(src).name.endswith(".partial"):
        raise PermissionError(13, "Access is denied (simulated)", str(src))
    return real_replace(src, dst, *a, **k)


build_level.EP.replace_retry = locked
r = c.post(f"/api/levels/{name}/build", json={})
build_level.EP.replace_retry = real_replace
j = r.get_json(silent=True) or {}
check("structured failure that names the real cause", j.get("crashed") is True and "could not be moved into place" in str(j.get("fails")),
      (r.status_code, j.get("fails")))
check("previous build back in place, every file identical", snapshot(lv / "build") == good)
check("no work folder left", not (lv / "build.partial").exists() and not (lv / "build.old").exists())
check("built again", c.post(f"/api/levels/{name}/build", json={}).get_json()["built"] is True)
good = snapshot(lv / "build")

print("a build that crashes after writing its game files")
real_sha = build_level.file_sha               # called right after the game files are written


def boom(*a, **k):
    raise RuntimeError("simulated fault after the game files were written")


build_level.file_sha = boom
r = c.post(f"/api/levels/{name}/build", json={})
build_level.file_sha = real_sha
j = r.get_json(silent=True) or {}
check("structured failure, not an HTML page", r.status_code == 500 and j.get("crashed") is True and j.get("built") is False, (r.status_code, r.data[:200]))
check("error keeps the 'builder crashed: ' prefix the editor shows, with no exception text",
      j.get("error") == server.BUILD_FAULT_ERROR and "simulated fault" not in r.get_data(as_text=True)
      and "RuntimeError" not in r.get_data(as_text=True), j.get("error"))
check("the editor's own line says nothing was written and where the details are", j.get("message") == server.build_fault()
      and "Nothing was written" in j["message"] and j.get("fails") == [j["message"]], j.get("message"))
check("previous build untouched (every file identical)", snapshot(lv / "build") == good)
check("no work folder left", not (lv / "build.partial").exists() and not (lv / "build.old").exists())
info = server.build_info(name)
check("recorded: not installable, crashed, not up to date", not info["installable"] and info["crashed"] and not info["up_to_date"], info)
r = try_install(name)
check("install refused with a reason", r.status_code == 409 and "cannot be installed" in r.get_data(as_text=True), (r.status_code, r.data[:200]))

print("rebuilt after the crash")
r = c.post(f"/api/levels/{name}/build", json={})
check("built again", r.status_code == 200 and r.get_json()["built"] is True)
check("installable again", server.build_info(name)["installable"])

print("a build with failed checks")
doc = json.loads((lv / "level.json").read_text(encoding="utf-8"))
doc.setdefault("settings", {})["foundation"] = "no-such-mode"
(lv / "level.json").write_text(json.dumps(doc), encoding="utf-8")
r = c.post(f"/api/levels/{name}/build", json={})
j = r.get_json()
check("finishes with failed checks", r.status_code == 200 and j["built"] is False and j["fails"], j.get("fails"))
info = server.build_info(name)
check("replaced the old build (no game files from the previous build left)", not (lv / "build" / "level2").exists() and (lv / "build" / "stats.json").exists())
check("not installable", not info["installable"], info)
r = try_install(name)
check("install refused", r.status_code == 409, r.status_code)

print("a build without a record (older editor, or interrupted)")
doc["settings"]["foundation"] = "original"
(lv / "level.json").write_text(json.dumps(doc), encoding="utf-8")
check("built", c.post(f"/api/levels/{name}/build", json={}).get_json()["built"] is True)
(lv / "build_input" / "built_from.json").unlink()
info = server.build_info(name)
check("files exist but not installable, with a reason", info["exists"] and not info["installable"] and info["fails"], info)
r = try_install(name)
check("install refused", r.status_code == 409, r.status_code)
(lv / "build_input" / "built_from.json").write_text(json.dumps(dict(source=server.source_fingerprint(lv), built=False, state="building")), encoding="utf-8")
info = server.build_info(name)
check("a build still running (or killed) is not installable or up to date", not info["installable"] and not info["up_to_date"], info)

check("the installer was never called", not installs, installs)
print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
