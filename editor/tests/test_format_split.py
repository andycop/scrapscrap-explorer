# SPDX-License-Identifier: GPL-3.0-or-later
"""The format package (scrapworld/, shared with the level sharing website) against the editor:
  1. the package's copies of the editor's vocabulary agree with editor/compose.py, and every map object id is
     "<kind>:<name>" with a kind the package knows (the light check reads the kind from the id)
  2. worldfile re-exports the package (one WorldError, one checker), and the version it writes is the release
  3. the light check is never stricter than the editor on real files: it passes the example levels and every file
     the editor exports from them; the package's sample files get the answer samples.json says from the editor's
     import (the same message where it says "same")
  4. the content hash: the contract's test vectors on the examples, and the same after import, write, load and export
     (another name and author), while the file hash changes; each shipped example is what this editor exports of it
     (same members, contents, zip entry fields, preview pixels and content hash; identical bytes only within one run,
     since the deflate output depends on the zlib build)
  5. the 1.2.0 reader (git archive of the tag v1.2.0, when git and the tag are at hand) passes the files this editor
     exports, and this editor imports the examples as 1.2.0 shipped them

Reads the base data and levels/examples (read only). Everything it writes goes to a temporary levels folder, chosen
with a config override (SCRAPEDIT_CONFIG). Never touches the game or the backup.
Run: python -I editor/tests/test_format_split.py
"""
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402
require("test_format_split", base=True, examples=("blank-map.scrapworld", "four-piles.scrapworld", "seven-cranes.scrapworld", "compass-test.scrapworld",
                                                 "scrap-scrap-welcome.scrapworld"))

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
EXPORTED = {}                                            # name: bytes this editor exported (for the 1.2.0 reader)
EXAMPLES = REPO / "levels" / "examples"
SAMPLES = REPO / "scrapworld" / "tests" / "samples"
SITE = S.Limits(max_file_bytes=4 << 20)
# content hashes of the examples as exported since 1.3.0 (no times, road ids renumbered, no brush log, grid numbers
# only), MEASURED 2026-12-15 with scrapworld.content_hash (whose definition is the contract's) on levels/examples;
# compass-test MEASURED again 2026-12-17 (the owner's level with a painted physics area, world file format 3) and
# again the same day for 1.4.3 (its notes now say what it holds)
VECTORS = {"blank-map": "3bc5571a0c2e1960807355e4ef5b53985a05b14c0a5c6364e56a6ee174ab6fdc",
           "four-piles": "3efdfc38e13dd7cb58ce027b76316daf7c857c0cb289cda3d93efbeb8eb88b80",
           "seven-cranes": "a9590ae06fb05abbbec631256e513cd42712eda395a27ba563a4618ce0e8a233",
           "compass-test": "97b9d280de7dfd0d51d91cf6436d2cdc266f324c82f21505e2dc452f32b011a2",
           # the welcome level, MEASURED 2026-12-19 (format 2, foundation "rest")
           "scrap-scrap-welcome": "822c3932813ba107de1947042762aea91f0e0c22c01293d7c5a56c22b13db1b1"}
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
check("base feather range", F.BASE_FEATHER_RANGE == compose.BASE_FEATHER_RANGE)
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
    area = W.level_area(LEVELS / lname)                  # the painted physics area (compass-test has one)
    again = W.export_world(doc, sculpt, pour, base, author="someone else", game_build={}, area=area)
    r2 = S.light_check(again, SITE)
    check(f"{name}: re-exported file passes the light check", r2["ok"], r2["messages"])
    check(f"{name}: import, write, load and export keep the content hash", r2.get("content_hash") == chash,
          (r2.get("content_hash"), chash))
    check(f"{name}: and change the file hash", hashlib.sha256(again).hexdigest() != hashlib.sha256(data).hexdigest())
    check(f"{name}: re-exported file names this release", r2["world"]["editor_version"] == W.EDITOR_VERSION)
    mine = W.export_world(dict(doc, name=name), sculpt, pour, base, author=got["world"]["author"],
                          game_build=got["world"]["game_build"], area=area)
    # Identical bytes are promised only on the same install: the deflate streams (Python's zlib for the zip, Pillow's
    # for the PNG) differ between zlib builds. Across machines the test compares what is promised.
    za, zb = zipfile.ZipFile(io.BytesIO(mine)), zipfile.ZipFile(io.BytesIO(data))
    wa, wb = (json.loads(z.read("world.json")) for z in (za, zb))
    check(f"{name}: same member names in the same order as the shipped example", za.namelist() == zb.namelist(),
          (za.namelist(), zb.namelist()))
    check(f"{name}: same member contents after inflating (preview aside: its PNG encoding is checked by its pixels)",
          all(za.read(n) == zb.read(n) for n in zb.namelist() if n not in ("world.json", "preview.png")))
    # editor_version aside: a shipped example names the editor that exported it, a re-export names this one
    same = lambda w: dict(w, game_build=None, editor_version=None)  # noqa: E731
    check(f"{name}: same world.json (the editor version aside, and build marks when this machine does not know the build)",
          same(wa) == same(wb) and wa["game_build"] in ({}, wb["game_build"])
          and wa["editor_version"] == W.EDITOR_VERSION,
          (wa.get("editor_version"), wb.get("editor_version"), wa.get("game_build"), wb.get("game_build")))
    meta = lambda z: [(i.filename, i.date_time, i.create_system, i.external_attr, i.compress_type)  # noqa: E731
                      for i in z.infolist()]
    check(f"{name}: same zip entry dates, made-on system, permissions and compression", meta(za) == meta(zb),
          (meta(za), meta(zb)))
    pa, pb = (Image.open(io.BytesIO(z.read("preview.png"))) for z in (za, zb))
    check(f"{name}: same preview picture, pixel for pixel", pa.size == pb.size
          and pa.convert("RGBA").tobytes() == pb.convert("RGBA").tobytes(), (pa.size, pb.size))
    check(f"{name}: same content hash as the shipped example", W.content_hash(mine) == W.content_hash(data) == chash)
    check(f"{name}: exported twice in one run, the same bytes", W.export_world(
        dict(doc, name=name), sculpt, pour, base, author=got["world"]["author"], game_build=got["world"]["game_build"],
        area=area) == mine)
    EXPORTED[name] = again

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

print("the 1.2.0 reader and this editor read each other's files")
OLD_TAG = "v1.2.0"
OLD_READER = r"""
import json, sys
from pathlib import Path
old = Path(sys.argv[1])
sys.path[:0] = [str(old / "scrapworld" / "src"), str(old / "editor")]
import scrapworld as S, compose, worldfile as W
assert Path(W.__file__).resolve().is_relative_to(old.resolve()) and S.__version__ == "1.2.0"
base = compose.load_base()
out = {}
for f in sys.argv[2:]:
    data = Path(f).read_bytes()
    r = S.light_check(data, S.Limits(max_file_bytes=4 << 20))
    try:
        W.read_world(data, base, {})
        read = "accepted"
    except W.WorldError as e:
        read = "refused: " + str(e)
    out[Path(f).name] = {"light": r["ok"], "messages": r["messages"], "content_hash": r.get("content_hash"), "read_world": read}
print(json.dumps(out))
"""


def git(*args, binary=False):
    r = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True)
    return r.stdout if r.returncode == 0 else None


if git("rev-parse", "--verify", "--quiet", OLD_TAG + "^{commit}") is None:
    print(f"  SKIP  the 1.2.0 round trips: git or the tag {OLD_TAG} is not at hand")
else:
    OLD = ROOT / "v1.2.0"
    OLD.mkdir()
    with tarfile.open(fileobj=io.BytesIO(git("archive", "--format=tar", OLD_TAG, "scrapworld", "editor"))) as t:
        t.extractall(OLD, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    (OLD / "editor" / "config.json").unlink(missing_ok=True)
    # one file with every item an export leaves out, made from a saved level that holds them all
    sc = W.read_world((EXAMPLES / "seven-cranes.scrapworld").read_bytes(), base, {})
    lv = dict(sc["level"], created="2026-01-02T03:04:05", modified="2026-01-02T03:04:06")
    lv["game"] = dict(lv.get("game") or {"steam_build": "27212244"}, platform="windows")
    lv["roads"] = [dict(rd, id=f"road-mxgj9b{n:02d}") for n, rd in enumerate(lv["roads"])]
    lv["pour"] = dict(lv["pour"], strokes=[{"mode": "pour", "radius": 6, "rate": 2, "dabs": 40, "pieces": 120}])
    lv["objects"] = dict(lv["objects"])
    ub = next(oid for oid, bo in base.objects.items() if bo["kind"] == "building")
    lv["objects"][ub] = dict(lv["objects"][ub], x=base.objects[ub]["x"] + 5, unplaced=True)
    EXPORTED["everything-left-out"] = W.export_world(lv, sc["sculpt"], sc["pour"], base,
                                                     game_build={"level2": "5" * 64, "sharedassets2.assets": "6" * 64})
    files = []
    for name, b in EXPORTED.items():
        (ROOT / f"{name}.scrapworld").write_bytes(b)
        files.append(str(ROOT / f"{name}.scrapworld"))
    (ROOT / "old_reader.py").write_text(OLD_READER, encoding="utf-8")
    run = subprocess.run([sys.executable, "-I", str(ROOT / "old_reader.py"), str(OLD)] + files, capture_output=True,
                         text=True, env=dict(os.environ, SCRAPEDIT_CONFIG=str(CFG)))
    said = json.loads(run.stdout) if run.returncode == 0 else {}
    check("the 1.2.0 reader runs", run.returncode == 0, run.stderr[-800:])
    newer = "unsupported world file format (made by a newer editor?)"
    for name, b in EXPORTED.items():
        o = said.get(f"{name}.scrapworld", {})
        if json.loads(zipfile.ZipFile(io.BytesIO(b)).read("world.json"))["format"] >= 3:
            # a painted physics area (format 3): refused with the plain newer-editor message, never misread
            check(f"1.2.0 light check refuses {name} (format 3) as made by a newer editor",
                  o.get("light") is False and o.get("messages") == [newer], o)
            check(f"1.2.0 import refuses {name} (format 3) as made by a newer editor",
                  o.get("read_world") == "refused: " + newer, o)
            continue
        if json.loads(zipfile.ZipFile(io.BytesIO(b)).read("level.json")).get("settings", {}).get("foundation") == "rest":
            # the foundation "rest" (since the 1.5.0 pre-releases) in a format 2 file: an editor that does not know
            # the word refuses the file and says so, never reads it as another foundation
            check(f"1.2.0 light check refuses {name} (foundation rest) with its unknown foundation message",
                  o.get("light") is False and o.get("messages") == ["unknown foundation mode"], o)
            check(f"1.2.0 import refuses {name} (foundation rest) with its unknown foundation message",
                  o.get("read_world") == "refused: unknown foundation mode", o)
            continue
        check(f"1.2.0 light check passes this editor's export of {name}", o.get("light") is True, o)
        check(f"1.2.0 import accepts {name}", o.get("read_world") == "accepted", o)
        check(f"1.2.0 gives {name} the same content hash", o.get("content_hash") == W.content_hash(b), o)
    for f in sorted(VECTORS):
        old = git("show", f"{OLD_TAG}:levels/examples/{f}.scrapworld")
        if old is None:
            continue
        r = S.light_check(old, SITE)
        check(f"{f} as 1.2.0 shipped it passes this light check", r["ok"], r["messages"])
        try:
            W.read_world(old, base, {})
            check(f"{f} as 1.2.0 shipped it imports here", True)
        except W.WorldError as e:
            check(f"{f} as 1.2.0 shipped it imports here", False, str(e))

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
