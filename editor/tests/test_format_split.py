# SPDX-License-Identifier: GPL-3.0-or-later
"""The format package (scrapworld/, shared with the level sharing website) against the editor:
  1. the package's copies of the editor's vocabulary agree with editor/compose.py, and every map object id is
     "<kind>:<name>" with a kind the package knows (the light check reads the kind from the id)
  2. worldfile re-exports the package (one WorldError, one checker), and the version it writes is the release
  3. the light check is never stricter than the editor on real files: it passes the example levels and every file
     the editor exports from them; the package's sample files get the answer samples.json says from the editor's
     import (the same message where it says "same")
  4. the content hash: the contract's test vectors on the examples, and the same after import, write, load and export
     (another name and author), while the file hash changes

Reads the base data and levels/examples (read only). Everything it writes goes to a temporary levels folder, chosen
with a config override (SCRAPEDIT_CONFIG). Never touches the game or the backup.
Run: python -I editor/tests/test_format_split.py
"""
import hashlib
import io
import json
import os
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402
require("test_format_split", base=True, examples=("blank-map.scrapworld", "four-piles.scrapworld", "seven-cranes.scrapworld", "compass-test.scrapworld"))

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-format-split-")
LEVELS = ROOT / "levels"
LEVELS.mkdir()
REAL = needs.config_file()
real = json.loads(REAL.read_text(encoding="utf-8-sig")) if REAL.exists() else {}


def absol(p):
    p = Path(p).expanduser()
    return str(p if p.is_absolute() else (REAL.parent / p).resolve())


CFG = ROOT / "config.json"
CFG.write_text(json.dumps({
    "game_data_dir": str(ROOT / "no-game"),
    "pristine_dir": absol(real.get("pristine_dir", "../backup")),
    "levels_dir": str(LEVELS),
    "base_cache_dir": absol(real.get("base_cache_dir", "data/base-{build}")),
    "tools_dir": absol(real.get("tools_dir", "../tools")),
    "builds_file": absol(real.get("builds_file", "data/builds.json")),
    "build_dirs_extra": [], "install_log": str(ROOT / "install_log.json"),
}), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(EDITOR))
import compose  # noqa: E402
import release  # noqa: E402
import worldfile as W  # noqa: E402
import scrapworld as S  # noqa: E402
from scrapworld import core as F  # noqa: E402

base = compose.load_base()
EXAMPLES = REPO / "levels" / "examples"
SAMPLES = REPO / "scrapworld" / "tests" / "samples"
SITE = S.Limits(max_file_bytes=4 << 20)
# content hashes: blank-map and four-piles are the contract's test vectors (editor 1.1.0); seven-cranes MEASURED
# 2026-12-14 with the contract's tools/content_hash.py on the corrected example that replaced six-cranes
# compass-test MEASURED 2026-12-14 with the same tool
VECTORS = {"blank-map": "64c04cfbf6b87d695015e0077377383764f1286b59b515398699dab125c7a9d9",
           "four-piles": "cfa12fc5dd1d553141333972d335a1fa5f5aa2f04e54c886c051d6fd062e3623",
           "seven-cranes": "84ebb4438dee017b97acba21417a76ca9f0cde72bb775a6ef53bc1aaa084b918",
           "compass-test": "6f857d1a97826790211f23bf781b8912ae8df66f5dda2dd1e310c698cc3a2f65"}
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def editor_says(data):
    try:
        W.read_world(data, base, {})
        return ("accepted", "")
    except W.WorldError as e:
        return ("refused", str(e))


print("the package's copies of the editor's vocabulary")
check("grid size", F.N == compose.N == W.N)
check("terrain keys", set(F.TERRAIN_KEYS) == set(compose.TERRAIN_DEFAULTS), (F.TERRAIN_KEYS, list(compose.TERRAIN_DEFAULTS)))
check("old relief", F.OLD_RELIEF == compose.OLD_RELIEF)
check("pour pieces", F.POUR_PIECES == compose.POUR_PIECES)
check("building pad keys", set(F.PAD_KEYS) == set(compose.PAD_DEFAULTS))
check("base tolerance", F.BASE_SAME_M == compose.BASE_SAME_M)
kinds = {bo["kind"] for bo in base.objects.values()}
check("every object kind of the map is known to the package", kinds <= set(F.OBJECT_KINDS), kinds)
check("every map object id is <kind>:<name> (the light check reads the kind from it)",
      all(F.FORMAT_ONLY.object_kind(oid) == bo["kind"] for oid, bo in base.objects.items()))
check("no map object id is in the added cranes' namespace", not any(oid.startswith("crane:added:") for oid in base.objects))
check("the map's cranes are valid added crane sources without the map",
      all(F.FORMAT_ONLY.crane_source(oid) for oid, bo in base.objects.items() if bo["kind"] == "crane"))

print("worldfile re-exports the package")
check("one WorldError", W.WorldError is S.WorldError)
check("one container reader, world.json check and preview check",
      W.read_members is S.read_members and W.check_world is S.check_world and W.check_preview is S.check_preview)
check("worldfile does not keep its own copy of the format constants",
      W.MEMBERS is F.MEMBERS and W.CAPS is F.CAPS and W.MAX_FILE == F.MAX_FILE and W.TEXT_MAX is F.TEXT_MAX)
check("the written version is the release", W.EDITOR_VERSION == f"scrapedit {release.RELEASE}" and W.EDITOR_RELEASE == release.RELEASE)
check("the written version passes every editor's check (text of at most 40 characters)",
      W.clean_text(W.EDITOR_VERSION, 40, "editor version") == W.EDITOR_VERSION)

print("the light check passes what the editor makes")
for name, chash in VECTORS.items():
    data = (EXAMPLES / f"{name}.scrapworld").read_bytes()
    r = S.light_check(data, SITE)
    check(f"{name}: light check passes", r["ok"], r["messages"])
    check(f"{name}: content hash is the expected one", r.get("content_hash") == chash == W.content_hash(data))
    check(f"{name}: the format-only level check passes", isinstance(S.check_level(json.loads(
        zipfile.ZipFile(io.BytesIO(data)).read("level.json")), r.get("format", 2)), dict))
    got = W.read_world(data, base, {})
    lname = f"{name}-copy"
    W.write_level(LEVELS / lname, got, lname, stamp="2026-12-13T00:00:00")
    doc, sculpt, pour = compose.load_level(LEVELS / lname)
    again = W.export_world(doc, sculpt, pour, base, author="someone else", game_build={})
    r2 = S.light_check(again, SITE)
    check(f"{name}: re-exported file passes the light check", r2["ok"], r2["messages"])
    check(f"{name}: import, write, load and export keep the content hash", r2.get("content_hash") == chash,
          (r2.get("content_hash"), chash))
    check(f"{name}: and change the file hash", hashlib.sha256(again).hexdigest() != hashlib.sha256(data).hexdigest())
    check(f"{name}: re-exported file names this release", r2["world"]["editor_version"] == W.EDITOR_VERSION)

print("the package's sample files through the editor's import")
manifest = json.loads((SAMPLES / "samples.json").read_text(encoding="utf-8"))["samples"]
for e in manifest:
    data = (SAMPLES / e["file"]).read_bytes()
    said, msg = editor_says(data)
    r = S.light_check(data, SITE)
    if e["editor"] == "accepted":
        check(f"{e['file']}: the editor imports it", said == "accepted", msg)
    elif e["editor"] == "same":
        check(f"{e['file']}: the editor refuses it with the same message", said == "refused" and msg == r["messages"][0],
              (msg, r["messages"]))
    else:
        check(f"{e['file']}: the editor refuses it", said == "refused", msg)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
