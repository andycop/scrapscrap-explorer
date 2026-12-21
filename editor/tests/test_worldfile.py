# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for world files (.scrapworld): exact round trip, and rejection of malicious or malformed files. A level that
keeps nothing of the shipped map (the blank map and levels made from it) imports on any game build without a
warning (GitHub issue 18); one that keeps any of it is warned as before.

Runs against the editor's base cache and the example levels in levels/examples (read only). Everything it writes goes to a
temporary levels folder, chosen with a config override (SCRAPEDIT_CONFIG). Never touches the game or backup.

Run: python -I editor/tests/test_worldfile.py
"""
import io
import json
import os
import sys
import warnings
import zipfile
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore", "Duplicate name")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402
require("test_worldfile", base=True, examples=())

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
if not (REPO / "levels" / "examples" / "seven-cranes.scrapworld").exists():
    print("SKIP  test_worldfile: needs levels/examples/seven-cranes.scrapworld.")
    sys.exit(0)
ROOT = needs.temp_root("scrapedit-world-test-")
LEVELS = ROOT / "levels"
LEVELS.mkdir()
from needs import config_file  # noqa: E402
REAL = config_file()                                      # editor/config.json, or SCRAPEDIT_CONFIG (another game build)
real = json.loads(REAL.read_text(encoding="utf-8-sig")) if REAL.exists() else {}
def absol(p):
    p = Path(p).expanduser()
    return str(p if p.is_absolute() else (REAL.parent / p).resolve())
CFG = ROOT / "config.json"
CFG.write_text(json.dumps({
    "game_data_dir": str(ROOT / "no-game"),               # never used here
    "pristine_dir": absol(real.get("pristine_dir", "../backup")),   # read: SHA256SUMS only
    "levels_dir": str(LEVELS),
    "base_cache_dir": absol(real.get("base_cache_dir", "data/base-{build}")),   # the editor's default (paths.DEFAULTS)
    "tools_dir": absol(real.get("tools_dir", "../tools")),
    "builds_file": absol(real.get("builds_file", "data/builds.json")),   # game versions recorded on this computer (read)
    "build_dirs_extra": [], "install_log": str(ROOT / "install_log.json"),
}), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(EDITOR))
import compose  # noqa: E402
import worldfile as W  # noqa: E402
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)
needs.ignore_real_game()                         # the real game may be running on this machine

base = compose.load_base()
client = localclient.client(server.app)
EXAMPLES = REPO / "levels" / "examples"                 # example levels, as world files (source only)
SOURCES = ["seven-cranes"]
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def zbytes(members, compress=zipfile.ZIP_DEFLATED, attrs=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compress) as z:
        for name, data in members:
            zi = zipfile.ZipInfo(name)
            zi.compress_type = compress
            zi.external_attr = (attrs or {}).get(name, 0o644 << 16)
            z.writestr(zi, data)
    return buf.getvalue()


def members_of(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    return [(i.filename, z.read(i)) for i in z.infolist()]


def replace(data, name, new):
    return zbytes([(n, new if n == name else b) for n, b in members_of(data)])


def edit_json(data, name, fn):
    m = dict(members_of(data))
    doc = json.loads(m[name])
    fn(doc)
    return replace(data, name, json.dumps(doc).encode())


def rejected(name, data, expect=None):
    try:
        W.read_world(data, base, {})
    except W.WorldError as e:
        msg = str(e)
        check(f"rejected: {name}", expect is None or expect in msg, f"(message: {msg})")
        return
    except Exception as e:  # any other exception is a bug: the server would answer 500
        check(f"rejected: {name}", False, f"(unexpected {type(e).__name__}: {e})")
        return
    check(f"rejected: {name}", False, "(accepted)")


def import_http(data, name=""):
    r = client.post(f"/api/world/import?name={name}", data=data, content_type="application/octet-stream")
    return r.status_code, r.get_json()


# ---------------------------------------------------------------- round trip
print("round trip")
exports = {}
first_source_json = None
for src in SOURCES:
    W.write_level(LEVELS / src, W.read_world((EXAMPLES / f"{src}.scrapworld").read_bytes(), base, {}), src, stamp="2026-01-01T00:00:00")
    doc, sculpt, pour = compose.load_level(LEVELS / src)
    if first_source_json is None:
        first_source_json = (LEVELS / src / "level.json").read_bytes()
    r = client.post(f"/api/levels/{src}/world", json={"author": "Test <b>author</b>"})
    check(f"{src}: export answers 200 with a zip", r.status_code == 200 and r.data[:2] == b"PK", r.status_code)
    data = r.data
    exports[src] = data
    z = zipfile.ZipFile(io.BytesIO(data))
    check(f"{src}: exactly the five members", sorted(z.namelist()) == sorted(W.MEMBERS), z.namelist())
    check(f"{src}: no build output or base data inside", not any(n.endswith((".assets", "level2", "height.f32", "scrap.f32"))
                                                              for n in z.namelist()))
    print(f"    {src}.scrapworld: {len(data):,} bytes; " + ", ".join(f"{i.filename} {i.compress_size:,}" for i in z.infolist()))
    code, j = import_http(data, f"{src}-rt")
    check(f"{src}: import answers 200", code == 200 and j.get("ok"), j)
    got = j.get("name")
    doc2, sculpt2, pour2 = compose.load_level(LEVELS / got)
    strip = lambda x: {k: (W.sparse_objects(v, base) if k == "objects" else v) for k, v in x.items()
                       if k not in ("name", "created", "modified")}
    check(f"{src}: level.json semantically equal (except name and times)", strip(doc2) == strip(doc))
    wobjs = json.loads(z.read("level.json"))["objects"]
    def unchanged(oid, p):
        bo = base.objects[oid]
        return (not p or p.get("yaw", None) == bo["yaw"]
                or ("x" in p and p["x"] == bo["x"] and p["z"] == bo["z"])
                or (bo["kind"] == "building" and p.get("pad", "none") is None))
    same = [oid for oid, p in wobjs.items() if oid in base.objects and not p.get("added") and unchanged(oid, p)]
    check(f"{src}: the file holds only changed objects", not same and len(wobjs) < len(base.objects), (len(wobjs), same[:3]))
    check(f"{src}: import gives every map object its position", all(oid in doc2["objects"] and
          all(k in doc2["objects"][oid] for k in ("x", "z", "yaw")) for oid in base.objects))
    check(f"{src}: sculpt grid bit identical", np.array_equal(sculpt2.view("<u4"), sculpt.view("<u4")))
    check(f"{src}: pour grid bit identical", np.array_equal(pour2.view("<u4"), pour.view("<u4")))
    m = dict(members_of(data))
    delta = np.frombuffer(m["pour_delta.f64"], "<f8")
    changed = int((pour.reshape(-1) != base.grid("scrap.f32").reshape(-1)).sum())
    check(f"{src}: untouched cells store zero ({changed} changed cells)", int((delta != 0).sum()) == changed)
    w = json.loads(m["world.json"])
    local = server.local_build()
    want_gb = {f: local[f] for f in W.GAME_FILES} if W.paths.identify(local) in W.paths.KNOWN_BUILDS else {}
    check(f"{src}: world.json has the game build (when the editor knows it) and counts", w["game_build"] == want_gb
          and "pieces" in w["counts"], (w["game_build"], want_gb))
    check(f"{src}: no absolute paths in level.json", str(REPO) not in m["level.json"].decode() and str(Path.home()) not in m["level.json"].decode())

src = SOURCES[0]
data = exports[src]

print("the Physics setting is this computer's build choice: not in the file")
doc_src = json.loads(first_source_json)
for on in (False, True):
    (LEVELS / src / "level.json").write_text(json.dumps(dict(doc_src, settings=dict(doc_src["settings"], physics=on))), encoding="utf-8")
    r = client.post(f"/api/levels/{src}/world", json={"author": ""})
    check(f"physics {on}: export answers 200", r.status_code == 200, r.status_code)
    lv_ = json.loads(dict(members_of(r.data))["level.json"])
    check(f"physics {on}: the file's settings leave it out", "physics" not in lv_["settings"], sorted(lv_["settings"]))
    code, j = import_http(r.data, f"{src}-physics-{str(on).lower()}")
    doc2, _, _ = compose.load_level(LEVELS / j["name"]) if code == 200 else ({}, None, None)
    check(f"physics {on}: imported, the level has no Physics setting (the physics runs, the default)", code == 200
          and "physics" not in doc2.get("settings", {}), (code, sorted(doc2.get("settings", {}))))
    check(f"physics {on}: the same file as without the setting", lv_ == json.loads(dict(members_of(data))["level.json"]))
(LEVELS / src / "level.json").write_bytes(first_source_json)  # as written (the next checks compare it)
rejected("a Physics setting in a world file (this editor never writes one)",
         edit_json(data, "level.json", lambda d: d["settings"].update(physics=False)), "unknown fields: physics")

print("names and collisions")
code, j1 = import_http(data, src)
code2, j2 = import_http(data, src)
check("same name imported twice gets a suffix, never overwrites", j1["name"] != src and j2["name"] not in (src, j1["name"]), (j1, j2))
before = (LEVELS / src / "level.json").read_bytes()
check("original level untouched", before == first_source_json)
code, j = import_http(edit_json(data, "world.json", lambda w: w.update(name="../../etc/passwd")))
check("hostile world name sanitised to a plain level name", code == 200 and server.NAME_RE.match(j["name"]) and "/" not in j["name"], j)
check("nothing written outside the levels folder", not (ROOT / "etc").exists() and all(p.parent == LEVELS for p in LEVELS.iterdir()))
code, j = import_http(data, "..%2F..%2Fevil")
check("hostile requested name sanitised", code == 200 and server.NAME_RE.match(j["name"]), j)
r = client.post("/api/world/inspect", data=edit_json(data, "world.json", lambda w: w.update(game_build={"level2": "0" * 64, "sharedassets2.assets": "1" * 64})),
                content_type="application/octet-stream")
check("different game build: inspect accepts and warns", r.status_code == 200 and any("different build" in m for m in r.get_json()["warnings"]), r.get_json())
j = r.get_json()
check("inspect returns a re-encoded PNG preview", j["preview"].startswith("data:image/png;base64,"))
r = client.post("/api/world/inspect", data=data, content_type="application/octet-stream")
if json.loads(dict(members_of(data))["world.json"])["game_build"]:
    check("same game build: no warning", r.status_code == 200 and r.get_json()["warnings"] == [], r.get_json())
r = client.post("/api/world/inspect", data=edit_json(data, "world.json", lambda w: w.update(game_build={})),
                content_type="application/octet-stream")
check("no game build marks: the import window says the file does not say which build",
      r.status_code == 200 and any("does not say which game build" in m for m in r.get_json()["warnings"]), r.get_json())

print("a level that keeps nothing of the shipped map: no build warning on any game build (issue 18)")
OTHER_GB = {"level2": "0" * 64, "sharedassets2.assets": "1" * 64}
for ex, quiet in (("blank-map", True), ("four-piles", True), ("compass-test", False), ("seven-cranes", False)):
    exd = (EXAMPLES / f"{ex}.scrapworld").read_bytes()
    unsaid = edit_json(exd, "world.json", lambda w: w.update(game_build={}))
    for what, d, local in (("on another game build", exd, OTHER_GB), ("with no local backup", exd, {}),
                           ("from a file that does not say its build", unsaid, server.local_build())):
        got = W.read_world(d, base, local)["warnings"]
        check(f"{ex} {what}: {'no warning' if quiet else 'warned'}", (got == []) is quiet, got)
blank = (EXAMPLES / "blank-map.scrapworld").read_bytes()
a_safe = next(oid for oid, o in base.objects.items() if o["kind"] == "safe")
got = W.read_world(edit_json(blank, "level.json", lambda d: d["objects"][a_safe].pop("unplaced")), base, OTHER_GB)["warnings"]
check("a blank map with one safe of the map put back, on another build: warned", any("different build" in w for w in got), got)
got = W.read_world(edit_json(blank, "level.json", lambda d: d["objects"].pop(a_safe)), base, OTHER_GB)["warnings"]
check("a blank map whose file leaves one map object out of its list (in the game as shipped): warned",
      any("different build" in w for w in got), got)

print("what an exported file leaves out (every export: Export world, Share, the examples)")
import time  # noqa: E402
from unittest import mock  # noqa: E402
MARKED = "marked"
W.write_level(LEVELS / MARKED, W.read_world((EXAMPLES / "seven-cranes.scrapworld").read_bytes(), base, {}), MARKED,
              stamp="2026-01-02T03:04:05")
lj = LEVELS / MARKED / "level.json"
md = json.loads(lj.read_text(encoding="utf-8"))
md["modified"] = "2026-01-02T03:04:06"
md["game"] = dict(md.get("game") or {"steam_build": "27212244"}, platform="windows", migrated_from="27212244")
md["grid"] = dict(md.get("grid") or {}, order="row-major [z][x], float32 little endian",
                  cell_centre="x = x0 + (i + 0.5) * cell, z = z0 + (j + 0.5) * cell", sidecars="sculpt.f32, pour.f32")
assert len(md["roads"]) >= 2
for n, rd in enumerate(md["roads"]):
    rd["id"] = f"road-mxgj9b{n:02d}"                     # as road.js makes them: the time in base 36
md["pour"]["strokes"] = [{"mode": "pour", "radius": 6, "rate": 2, "dabs": 40, "pieces": 120}] * 3
by_kind = {}
for oid, bo in base.objects.items():
    by_kind.setdefault(bo["kind"], oid)
ub, uc = by_kind["building"], by_kind["crane"]
for oid in (ub, uc):                                     # moved, then put away: the old place stays in the saved level
    bo = base.objects[oid]
    md["objects"][oid] = dict(md["objects"].get(oid) or {}, x=bo["x"] + 7.5, z=bo["z"] - 3.25, yaw=bo["yaw"] + 30, unplaced=True)
md["objects"] = dict(reversed(list(md["objects"].items())))   # the order edits happened in
lj.write_text(json.dumps(md, indent=1), encoding="utf-8")
r = client.post(f"/api/levels/{MARKED}/world", json={})
check("the marked level exports", r.status_code == 200, r.status_code)
mz = zipfile.ZipFile(io.BytesIO(r.data))
mw, ml = json.loads(mz.read("world.json")), json.loads(mz.read("level.json"))
check("1 times: no created or modified in level.json", "created" not in ml and "modified" not in ml, sorted(ml))
check("1 times: no created or exported in world.json", "created" not in mw and "exported" not in mw, sorted(mw))
check("1 times: every zip entry is dated 1980-01-01 00:00:00", all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in mz.infolist()),
      [i.date_time for i in mz.infolist()])
check("3 system: every zip entry says system 3", all(i.create_system == 3 for i in mz.infolist()), [i.create_system for i in mz.infolist()])
check("3 system: level.json game has no platform, keeps steam_build and migrated_from",
      ml["game"] == {"steam_build": md["game"]["steam_build"], "migrated_from": "27212244"}, ml.get("game"))
check("4 road ids: road-1 to road-n in order, the roads otherwise as saved",
      [rd.get("id") for rd in ml["roads"]] == [f"road-{n + 1}" for n in range(len(md["roads"]))]
      and [{k: v for k, v in rd.items() if k != "id"} for rd in ml["roads"]]
      == [{k: v for k, v in rd.items() if k != "id"} for rd in md["roads"]], [rd.get("id") for rd in ml["roads"]])
check("5 brush log: pour strokes is an empty list", ml["pour"]["strokes"] == [], ml["pour"].get("strokes"))
check("6 leftovers: an unplaced building has no old x, z or yaw", ml["objects"][ub] == {k: v for k, v in md["objects"][ub].items()
      if k not in ("x", "z", "yaw")}, ml["objects"].get(ub))
check("6 leftovers: an unplaced crane keeps its pose (the build reads it)",
      all(ml["objects"][uc][k] == md["objects"][uc][k] for k in ("x", "z", "yaw")), ml["objects"].get(uc))
check("6 leftovers: grid holds its numbers only", sorted(ml["grid"]) == sorted(W.GRID_KEYS), sorted(ml["grid"]))
check("6 leftovers: objects in id order, not edit order", list(ml["objects"]) == sorted(ml["objects"]))
saved = json.loads(lj.read_text(encoding="utf-8"))
check("the saved level keeps all of it", saved["pour"]["strokes"] == md["pour"]["strokes"] and saved["created"] == "2026-01-02T03:04:05"
      and saved["game"]["platform"] == "windows" and saved["objects"][ub]["x"] == md["objects"][ub]["x"])
rm = W.read_world(r.data, base, {})
check("the exported file imports; the unplaced building waits at the game's own spot",
      all(rm["level"]["objects"][ub][k] == base.objects[ub][k] for k in ("x", "z", "yaw")) and rm["level"]["objects"][ub].get("unplaced") is True)
check("and the imported level composes the same terrain", np.array_equal(
    compose.compose_heightmap(rm["level"], sculpt=rm["sculpt"], base=base),
    compose.compose_heightmap(md, sculpt=compose.load_level(LEVELS / MARKED)[1], base=base)))

print("game build marks: only a game version the editor knows")
known = next(iter(W.paths.KNOWN_BUILDS.values()))["sha256"]
known2 = {f: known[f] for f in W.GAME_FILES}
check("a known build's hashes are kept", W.shared_build(known2) == known2)
check("upper case hashes of a known build are kept, as lower case", W.shared_build({f: v.upper() for f, v in known2.items()}) == known2)
check("an unknown build gives no marks", W.shared_build({"level2": "0" * 64, "sharedassets2.assets": "1" * 64}) == {})
check("one known hash and one unknown give no marks", W.shared_build(dict(known2, level2="2" * 64)) == {})
check("no build gives no marks", W.shared_build(None) == {} and W.shared_build({}) == {})
ez = zipfile.ZipFile(io.BytesIO(W.export_world(*compose.load_level(LEVELS / MARKED), base,
                                                  game_build={"level2": "3" * 64, "sharedassets2.assets": "4" * 64})))
check("an export for an unknown build writes an empty game_build", json.loads(ez.read("world.json"))["game_build"] == {})
ez = zipfile.ZipFile(io.BytesIO(W.export_world(*compose.load_level(LEVELS / MARKED), base, game_build=known2)))
check("an export for a known build writes its two hashes", json.loads(ez.read("world.json"))["game_build"] == known2)

print("determinism: the same saved level exports to the same bytes at any time")
first = client.post(f"/api/levels/{MARKED}/world", json={}).data
time.sleep(2.1)                                          # past the zip format's 2 second date step
second = client.post(f"/api/levels/{MARKED}/world", json={}).data
check("two exports 2 seconds apart are byte identical", first == second, (len(first), len(second)))
later = time.time() + 5 * 365 * 86400                    # a clock five years on, in another time zone's day
with mock.patch("time.time", return_value=later), mock.patch("time.localtime", return_value=time.localtime(later)), \
        mock.patch("time.gmtime", return_value=time.gmtime(later)):
    third = W.export_world(*compose.load_level(LEVELS / MARKED), base, game_build=server.local_build())
check("an export with the clock five years on is byte identical", third == first)
check("Export world and the share export give the same bytes", server.share_host().export(MARKED) == first)

print("malicious and malformed files")
mem = members_of(data)
rejected("not a zip", b"hello world" * 100)
rejected("a foundation this editor does not know: said in plain words, the stored value as the detail",
         edit_json(data, "level.json", lambda d: d["settings"].__setitem__("foundation", "floating")),
         'the level uses a foundation this version of the editor does not know; a newer version may open it (unknown foundation mode, stored as "floating")')
rejected("  a stored value that is no plain word is not repeated",
         edit_json(data, "level.json", lambda d: d["settings"].__setitem__("foundation", "<b>x</b> " * 9)), "(unknown foundation mode)")
rejected("empty", b"")
rejected("truncated zip", data[: len(data) // 2])
rejected("path traversal member name", zbytes([("../world.json" if n == "world.json" else n, b) for n, b in mem]), "exactly")
rejected("absolute member name", zbytes([("/etc/level.json" if n == "level.json" else n, b) for n, b in mem]), "exactly")
rejected("nested member name", zbytes([("x/preview.png" if n == "preview.png" else n, b) for n, b in mem]), "exactly")
rejected("extra member", zbytes(mem + [("evil.sh", b"rm -rf /")]), "exactly")
rejected("missing member", zbytes(mem[:-1]), "exactly")
rejected("duplicate member", zbytes(mem[:-1] + [(mem[0][0], mem[0][1])]), "exactly")
rejected("symlink member", zbytes(mem, attrs={"preview.png": 0o120777 << 16}), "plain files")
# zip bomb: 512 MB of zeros in a few hundred KB, claimed as the pour grid
# deflated member that expands to 512 MB
chunk = bytes(1 << 20)
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    for n, b in mem:
        if n != "pour_delta.f64":
            z.writestr(n, b, zipfile.ZIP_DEFLATED)
    zi = zipfile.ZipInfo("pour_delta.f64"); zi.compress_type = zipfile.ZIP_DEFLATED
    with z.open(zi, "w", force_zip64=True) as f:
        for _ in range(512):
            f.write(chunk)
print(f"    zip bomb file {len(buf.getvalue()):,} bytes, expands to 512 MB")
rejected("zip bomb (512 MB member)", buf.getvalue(), "too large")
# lying header: the central directory says the right size, the data expands much further
liar = io.BytesIO()
with zipfile.ZipFile(liar, "w") as z:
    for n, b in mem:
        z.writestr(n, b if n != "level.json" else b + b" " * (8 << 20), zipfile.ZIP_DEFLATED)
rejected("member larger than its cap", liar.getvalue(), "too large")
rejected("file over the size cap", data + bytes(W.MAX_FILE), "larger than")
rejected("sculpt grid wrong shape", replace(data, "sculpt.f32", bytes(599 * 600 * 4)), "600 x 600")
rejected("pour delta wrong shape", replace(data, "pour_delta.f64", bytes(600 * 600 * 4)), "600 x 600")
nan = np.zeros((600, 600), "<f4"); nan[300, 300] = np.nan
rejected("NaN in sculpt grid", replace(data, "sculpt.f32", nan.tobytes()), "finite")
inf = np.zeros((600, 600), "<f8"); inf[1, 1] = np.inf
rejected("infinity in pour delta", replace(data, "pour_delta.f64", inf.tobytes()), "finite")
neg = np.full((600, 600), -1000.0, "<f8")
rejected("negative scrap", replace(data, "pour_delta.f64", neg.tobytes()), "out of range")
inexact = np.zeros((600, 600), "<f8"); inexact[5, 5] = 0.1
rejected("pour delta that is not float32 exact", replace(data, "pour_delta.f64", inexact.tobytes()), "exact")
big = np.zeros((600, 600), "<f4"); big[0, 0] = 1e6
def accepted(name, data, test=lambda r: True):
    try:
        r = W.read_world(data, base, {})
    except W.WorldError as e:
        check(f"accepted: {name}", False, f"(refused: {e})")
        return
    check(f"accepted: {name}", test(r))


accepted("sculpt beyond the storable range (the ground is clamped to what the game stores)", replace(data, "sculpt.f32", big.tobytes()),
         lambda r: float(r["sculpt"][0, 0]) == 1e6)
rejected("NaN literal in level.json", edit_json(data, "level.json", lambda d: d["settings"].update(cover_min=float("nan"))), "not allowed")
lv = json.loads(dict(mem)["level.json"]); lv["settings"]["cover_min"] = "__X__"
rejected("1e999 number (infinite) in level.json", replace(data, "level.json", json.dumps(lv).encode().replace(b'"__X__"', b"1e999")), "finite")
rejected("number as text", edit_json(data, "level.json", lambda d: d["settings"].update(cover_min="1")), "number")
rejected("boolean as number", edit_json(data, "level.json", lambda d: d["settings"].update(cover_min=True)), "number")
rejected("huge yaw", edit_json(data, "level.json", lambda d: d["objects"].update({next(iter(base.objects)): {"x": 0, "z": 0, "yaw": 1e300}})), "out of range")
rejected("object far off the map", edit_json(data, "level.json", lambda d: d["objects"].update({next(iter(base.objects)): {"x": 1e6, "z": 0}})), "out of range")
rejected("huge notes string", edit_json(data, "level.json", lambda d: d["settings"].update(notes="A" * 100000)), "longer than")
rejected("huge author string", edit_json(data, "world.json", lambda w: w.update(author="B" * 5000)), "longer than")
rejected("unknown object id", edit_json(data, "level.json", lambda d: d["objects"].update({"building:L9:999999": {"x": 0, "z": 0}})), "unknown object id")
rejected("script as object id", edit_json(data, "level.json", lambda d: d["objects"].update({"<script>alert(1)</script>": {"x": 0, "z": 0}})), "unknown object id")
crane_src = next(k for k, v in base.objects.items() if v["kind"] == "crane")
good = {"x": 0, "z": 0, "yaw": 0, "pad": {"x": 10, "z": 10}, "added": True, "source": crane_src, "save_id": "ab" * 16, "name": "Crane 9"}
rejected("added crane, bad save id", edit_json(data, "level.json", lambda d: d["objects"].update({"crane:added:XYZ": dict(good)})), "unknown object id")
rejected("added crane, save id mismatch", edit_json(data, "level.json", lambda d: d["objects"].update({"crane:added:" + "cd" * 16: dict(good)})), "save id")
rejected("added crane, uppercase hex", edit_json(data, "level.json", lambda d: d["objects"].update({"crane:added:" + "AB" * 16: dict(good, save_id="AB" * 16)})), "unknown object id")
rejected("added crane, source not a crane", edit_json(data, "level.json", lambda d: d["objects"].update({"crane:added:" + "ab" * 16: dict(good, source="safe:1")})), "source")
rejected("added crane, unknown field", edit_json(data, "level.json", lambda d: d["objects"].update({"crane:added:" + "ab" * 16: dict(good, path="/etc")})), "unknown fields")
rejected("too many added cranes", edit_json(data, "level.json", lambda d: d["objects"].update(
    {f"crane:added:{k:032x}": dict(good, save_id=f"{k:032x}") for k in range(W.MAX_ADDED_CRANES + 1)})), "added cranes")
rejected("unknown top level field", edit_json(data, "level.json", lambda d: d.update(build_dir="/tmp/x")), "unknown fields")
rejected("sculpt file name with a path", edit_json(data, "level.json", lambda d: d.update(sculpt={"file": "../../x.f32"})), "sculpt.f32")
rejected("pour file name with a path", edit_json(data, "level.json", lambda d: d["pour"].update(file="/etc/passwd")), "pour.f32")
rejected("road with too many points", edit_json(data, "level.json", lambda d: d.update(roads=[{"points": [[0, 0]] * 1000}])), "more than")
rejected("road id with markup", edit_json(data, "level.json", lambda d: d.update(roads=[{"id": "<img src=x>", "points": [[0, 0], [1, 1]]}])), "id")
rejected("deeply nested JSON", replace(data, "level.json", b"[" * 100000 + b"]" * 100000), "")
rejected("wrong world format", edit_json(data, "world.json", lambda w: w.update(format=4)), "format")
rejected("bad game build hash", edit_json(data, "world.json", lambda w: w.update(game_build={"level2": "zz"})), "sha256")
rejected("preview not a PNG", replace(data, "preview.png", b"<svg onload=alert(1)>"), "PNG")
from PIL import Image  # noqa: E402
pb = io.BytesIO(); Image.new("L", (5000, 5000)).save(pb, "PNG")
rejected("preview with huge dimensions", replace(data, "preview.png", pb.getvalue()), "too large")
def encrypted(b):
    b = bytearray(b)
    b[6] |= 1                                            # first local header
    c = b.index(b"PK\x01\x02"); b[c + 8] |= 1           # its central directory entry
    return bytes(b)
rejected("encrypted flag", encrypted(data), "encrypted")

print("markup in text is kept as plain text")
evil = "<script>alert(1)</script><img src=x onerror=alert(2)>‮\x00"
r = W.read_world(edit_json(edit_json(data, "world.json", lambda w: w.update(notes=evil, author=evil)), "level.json",
                           lambda d: d["settings"].update(notes=evil)), base, {})
check("control and direction override characters stripped", "‮" not in r["world"]["notes"] and "\x00" not in r["world"]["author"])
check("markup passed on as text only (the dialog puts it in text nodes)", r["world"]["notes"].startswith("<script>") and r["level"]["settings"]["notes"].startswith("<script>"))
main_js = (EDITOR / "static" / "js" / "main.js").read_text(encoding="utf-8")
seg = main_js[main_js.index("async function importWorld"): main_js.index("// drop a .scrapworld")]
check("import dialog never uses innerHTML or html attributes", "innerHTML" not in seg and "html:" not in seg)
page = (EDITOR / "static" / "index.html").read_text(encoding="utf-8")
bar = page[page.index('<div class="bar">'): page.index('<span class="save-slot">')]
level_menu = page[page.index('id="m-level"'): page.index('id="m-site"')]
check("Import and Export are buttons of the top bar, each with a name for its glyph, and not items of the Level menu",
      all(f'<button data-cmd="{c}" class="world" aria-label="{n}" title="{n}: ' in bar and f'data-cmd="{c}"' not in level_menu
          and page.count(f'data-cmd="{c}"') == 1 for c, n in (("importworld", "Import world"), ("exportworld", "Export world")))
      and "world" not in level_menu.lower())

print("cleared levels store the scrap grid absolute (pour.f64)")
import hashlib  # noqa: E402
DEMO_POUR_SHA = "b2eb0265a839e151eb433a1f620e72b4361e187e90ffae85a685326e35881249"   # the corrected seven-cranes import (241,748 pieces), MEASURED 2026-12-14
r = W.read_world((EXAMPLES / "seven-cranes.scrapworld").read_bytes(), base, {})
check("seven-cranes.scrapworld (delta format) imports to the expected grid",
      hashlib.sha256(r["pour"].astype("<f4").tobytes()).hexdigest() == DEMO_POUR_SHA)
r = client.post("/api/levels", json={"name": "abs-blank", "blank": True})
check("blank level created", r.status_code == 200, r.status_code)
r = client.post("/api/levels/abs-blank/world", json={})
zb = zipfile.ZipFile(io.BytesIO(r.data))
check("blank level: members are the absolute set, no pour_delta.f64", sorted(zb.namelist()) == sorted(W.MEMBERS_ABS), zb.namelist())
check("blank level: world file format 2", json.loads(zb.read("world.json"))["format"] == 2)
check("blank level: stored grid is all zero", not np.frombuffer(zb.read("pour.f64"), "<f8").any())
client.post("/api/levels", json={"name": "abs-clear"})
r = client.post("/api/levels/abs-clear/clear")
check("level cleared", r.status_code == 200, r.status_code)
g = np.zeros((600, 600), "<f4"); g[300, 300] = 120; g[10, 590] = 79; g[599, 0] = 1
(LEVELS / "abs-clear" / "pour.f32").write_bytes(g.tobytes())
r = client.post("/api/levels/abs-clear/world", json={})
cdata = r.data
zc = zipfile.ZipFile(io.BytesIO(cdata))
stored = np.frombuffer(zc.read("pour.f64"), "<f8") if "pour.f64" in zc.namelist() else np.zeros(1)
check("cleared level: absolute grid, no delta member", sorted(zc.namelist()) == sorted(W.MEMBERS_ABS), zc.namelist())
check("cleared level: stored grid sums to exactly 200", float(stored.sum()) == 200.0, float(stored.sum()))
rc = W.read_world(cdata, base, {})
check("cleared level: round trip gives the same grid bit for bit", np.array_equal(rc["pour"].view("<u4"), g.view("<u4")))
code, j = import_http(cdata, "abs-clear-rt")
check("cleared level: imports as a level", code == 200 and j.get("ok"), j)
rejected("pour.f64 in a format 1 file", edit_json(cdata, "world.json", lambda w: w.update(format=1)), "format 2")
rejected("both scrap grid members", zbytes(members_of(cdata) + [("pour_delta.f64", bytes(600 * 600 * 8))]), "exactly")
rejected("negative absolute scrap", replace(cdata, "pour.f64", np.full(600 * 600, -1.0, "<f8").tobytes()), "out of range")

print("a cleared level's stated piece count must fit its grid")
MISMATCH = "counts pieces does not match the scrap grid's total"
lying = edit_json(cdata, "world.json", lambda w: w["counts"].update(pieces=201))
rejected("cleared level stating 201 pieces for a grid of 200", lying, MISMATCH)
rejected("cleared level stating no pieces count", edit_json(cdata, "world.json", lambda w: w["counts"].pop("pieces")), MISMATCH)
accepted("cleared level stating no counts at all", edit_json(cdata, "world.json", lambda w: w.pop("counts")))
for route in ("inspect", "import"):
    r = client.post(f"/api/world/{route}?name=lying", data=lying, content_type="application/octet-stream")
    check(f"{route} answers 400 with the reason for the import window", r.status_code == 400 and MISMATCH in r.get_data(as_text=True),
          (r.status_code, r.get_data(as_text=True)[:200]))
check("the refused file wrote no level", not (LEVELS / "lying").exists())
for f in sorted(EXAMPLES.glob("*.scrapworld")):
    accepted(f"shipped example {f.name}", f.read_bytes())

print("the painted physics area travels in the file (level.json physics_area, world file format 3)")
lvd = LEVELS / src
before = client.post(f"/api/levels/{src}/world", json={"author": ""}).data       # nothing painted
area = np.zeros(600 * 600, "<f4")
area[300 * 600 + 280: 300 * 600 + 300] = 1.0              # 20 cells in one row, and a block
for row in range(100, 110):
    area[row * 600 + 50: row * 600 + 60] = 1.0
(lvd / "physics.f32").write_bytes(area.tobytes())
r = client.post(f"/api/levels/{src}/world", json={"author": ""})
padata = r.data
check("painted: export answers 200", r.status_code == 200, r.status_code)
zp = zipfile.ZipFile(io.BytesIO(padata))
wp, lp = json.loads(zp.read("world.json")), json.loads(zp.read("level.json"))
check("painted: still exactly the five members (an editor that reads format 2 refuses format 3 by its number)",
      sorted(zp.namelist()) == sorted(W.MEMBERS), zp.namelist())
check("painted: world file format 3", wp["format"] == 3, wp["format"])
check("painted: level.json holds the area as physics_area cells",
      np.array_equal(W.physics_area_mask(lp.get("physics_area", {}).get("cells")).ravel(), area >= 0.5))
check("painted: world.json counts as before (no new count keys)", set(wp["counts"]) <= set(W.F.COUNT_KEYS) | {"unplaced_objects"},
      sorted(wp["counts"]))
check("painted: a new content hash (the area changes the build)", W.content_hash(padata) != W.content_hash(before))
r = client.post("/api/world/inspect", data=padata, content_type="application/octet-stream")
check("painted: the import window says how much is painted", r.status_code == 200 and r.get_json()["counts"].get("physics_m2") == 120,
      (r.status_code, (r.get_json() or {}).get("counts")))
code, j = import_http(padata, f"{src}-area")
check("painted: imports as a level", code == 200 and j.get("ok"), j)
got = LEVELS / j.get("name", "x") / "physics.f32"
check("painted: physics.f32 of the imported level is byte for byte the original",
      got.exists() and got.read_bytes() == (lvd / "physics.f32").read_bytes())
doc_a = json.loads((LEVELS / j.get("name", "x") / "level.json").read_text(encoding="utf-8"))
check("painted: the imported level.json does not hold the area (it is in physics.f32)", "physics_area" not in doc_a)
r2 = client.post(f"/api/levels/{j.get('name')}/world", json={"author": ""})
check("painted: exported again, the same content hash", r2.status_code == 200 and W.content_hash(r2.data) == W.content_hash(padata))
(lvd / "physics.f32").write_bytes(np.zeros(600 * 600, "<f4").tobytes())
r = client.post(f"/api/levels/{src}/world", json={"author": ""})
check("nothing painted (a file of zeros): the file is the one without an area, format as before",
      r.status_code == 200 and r.data == before and json.loads(dict(members_of(before))["world.json"])["format"] < 3)
(lvd / "physics.f32").unlink()
code, j = import_http(data, f"{src}-noarea")
check("a file without an area imports with no physics.f32", code == 200 and not (LEVELS / j["name"] / "physics.f32").exists(), j)
(lvd / "physics.f32").write_bytes(b"\0" * 100)
r = client.post(f"/api/levels/{src}/world", json={"author": ""})
check("a damaged physics.f32: export refused with a reason", r.status_code == 400 and "physics area" in r.get_data(as_text=True),
      (r.status_code, r.get_data(as_text=True)[:200]))
(lvd / "physics.f32").unlink()
cells = lp["physics_area"]["cells"]
rejected("physics_area in a format 2 file", edit_json(padata, "world.json", lambda w: w.update(format=2)), "needs world file format 3")
rejected("physics_area of the wrong size", edit_json(padata, "level.json", lambda d: d.update(physics_area={"cells": cells[:-8]})),
         "600 x 600")
rejected("physics_area not base64", edit_json(padata, "level.json", lambda d: d.update(physics_area={"cells": "*" * len(cells)})),
         "base64")
rejected("physics_area painting no cell", edit_json(padata, "level.json", lambda d: d.update(
    physics_area={"cells": "A" * len(cells)})), "paints no cell")
rejected("physics_area with an unknown field", edit_json(padata, "level.json", lambda d: d["physics_area"].update(extra=1)),
         "unknown fields")
r = client.post("/api/world/inspect", data=edit_json(padata, "level.json", lambda d: d.update(physics_area={"cells": cells[:-8]})),
                content_type="application/octet-stream")
check("a malformed area: inspect answers 400 with the reason for the import window",
      r.status_code == 400 and "physics_area must be a 600 x 600 grid" in r.get_data(as_text=True), r.get_data(as_text=True)[:200])
full = W.export_world(*compose.load_level(lvd), base, game_build={}, area=np.ones((600, 600), bool))
plain = W.export_world(*compose.load_level(lvd), base, game_build={})
print(f"    a fully painted map adds {len(full) - len(plain):,} bytes; 120 cells add {len(padata) - len(before):,} bytes")
check("a fully painted map adds under 4 KB to the file", 0 < len(full) - len(plain) < 4096, len(full) - len(plain))

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
