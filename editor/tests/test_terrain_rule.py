# SPDX-License-Identifier: GPL-3.0-or-later
"""Terrain rule 3 (compose.TERRAIN_RULE): under generated terrain the level chooses what happens to the original game
tile's own sub-metre relief (terrain old_relief): "smooth" (the default) takes it out wherever generated terrain has
any weight (compose.replace_weight, compose.to_tile_heights), so a blank map is smooth in game and not covered in
ridges and spikes along the old cliff and road lines; "keep" leaves it, exactly as rule 1.

  1. the original terrain and old_relief "keep": no replace weight, and the tile heights are exactly rule 1
  2. a blank level, "smooth": no point in the playable area is off the smooth composed surface (rule 1: metres)
  3. the base plateau and the tile edge keep the original relief
  4. build records: an older build is out of date only if it was made from generated terrain that smooths
  5. world files carry old_relief ("keep" needs format 2; "smooth" is the default and left out of format 1)

Reads the editor's base data; writes only to a temporary folder. A few seconds.

Run: python -I editor/tests/test_terrain_rule.py
"""
import json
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


require("test_terrain_rule", base=True)
import compose as C  # noqa: E402
import foundations as FN  # noqa: E402
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)
needs.ignore_real_game()                         # the real game may be running on this machine
b = C.load_base()
B = FN.bodies(b.dir)
N = C.N
tox, toz, tc = B.tile_geo
n = B.tile.shape[0]
X, Z = np.meshgrid(tox + np.arange(n) * tc, toz + np.arange(n) * tc)


def rule1(composed):
    """The tile heights as rule 1 wrote them (the code before rule 2, verbatim)."""
    delta = np.asarray(composed, np.float64) - b.H0
    return B.tile + C.bilinear(delta, b.x0, b.z0, X, Z)


print("the original terrain: exactly rule 1")
doc = server.shipped_document("t")
check("no replace weight", C.replace_weight(doc, b) is None)
rng = np.random.default_rng(3)
sculpt = np.zeros((N, N)); sculpt[200:260, 300:380] = rng.normal(0, 2, (60, 80))
comp = C.compose_heightmap(doc, sculpt=sculpt.astype(np.float32), base=b, foundations=False).astype(np.float64)
t2 = C.to_tile_heights(comp, b, B.tile, (tox, toz), tc, C.replace_weight(doc, b))
check("sculpted original terrain: the same floats as rule 1", np.array_equal(t2, rule1(comp)))
doc["terrain"]["old_relief"] = "smooth"
check("original terrain ignores old_relief", C.replace_weight(doc, b) is None)
keep = server.clear_document(server.shipped_document("keep"), b)
keep["terrain"]["old_relief"] = "keep"
check("generated terrain, old_relief keep: no replace weight", C.replace_weight(keep, b) is None)
_, sk = C.compose_heightmap(keep, sculpt=sculpt.astype(np.float32), base=b, stages=True)
tk = C.to_tile_heights(sk["pre"], b, B.tile, (tox, toz), tc, C.replace_weight(keep, b))
check("generated terrain, old_relief keep: the same floats as rule 1", np.array_equal(tk, rule1(sk["pre"])))

print("a blank level, old_relief smooth (the default): smooth on the game tile")
blank = server.clear_document(server.shipped_document("blank"), b)
check("absent old_relief means smooth", C.terrain_params(blank)["old_relief"] == "smooth" and "old_relief" not in blank["terrain"])
r = C.replace_weight(blank, b)
check("generated terrain has a replace weight between 0 and 1", r is not None and r.min() >= 0 and r.max() <= 1 and r.max() == 1.0,
      (None if r is None else (float(r.min()), float(r.max()))))
_, st = C.compose_heightmap(blank, sculpt=np.zeros((N, N), np.float32), base=b, stages=True)
pre = st["pre"]
tile_new = st["tile"]
tile_old = rule1(pre)
wg = C.generated_weight(C.terrain_params(blank), b)
bpl = b.meta["base"]
G600 = (wg > 0.999) & (np.hypot(*np.meshgrid(b.xc - bpl["x"], b.zc - bpl["z"])) >= bpl["plateau_outer"])
full = C.bilinear(G600.astype(np.float64), b.x0, b.z0, X, Z) > 0.999
dev_new = np.abs(tile_new[full] - np.median(tile_new[full])).max()
dev_old = np.abs(tile_old[full] - np.median(tile_old[full])).max()
check("where the generated ground is complete it is flat (within 0.1 m)", dev_new < 0.1, f"({dev_new:.3f} m)")
check("control: rule 1 left metres of old relief there", dev_old > 1.0, f"({dev_old:.2f} m)")
check("the ground the editor shows is the tile read back (flat too)",
      np.abs(C.compose_heightmap(blank, sculpt=np.zeros((N, N), np.float32), base=b)[G600] - blank["terrain"]["mean"]).max() < 0.1)

bb = b.meta["base"]
dpl = np.hypot(X - bb["x"], Z - bb["z"])
edist = C.bilinear(C.edge_distance(b), b.x0, b.z0, X, Z)
p_ = C.terrain_params(blank)
playable = (edist >= p_["edge_keep"] + C.RELIEF_FADE_M) & (dpl >= bb["plateau_outer"])
smooth = C.bilinear(np.asarray(pre, np.float64), b.x0, b.z0, X, Z)
off = np.abs(tile_new - smooth) * playable
k = np.unravel_index(np.argmax(off), off.shape)
check("no point in the playable area is off the smooth surface (within 1 cm; base plateau excepted)", off[k] < 0.01,
      f"({off[k]:.2e} m at x {X[k]:.0f}, z {Z[k]:.0f})")
band = playable & (C.bilinear(C.generated_weight(p_, b), b.x0, b.z0, X, Z) < 0.999)
check("that includes the blend band towards the tile edge", band.sum() > 100000, int(band.sum()))
old = np.abs(tile_old - smooth) * band
check("control: rule 1 left metres of old relief in the band", old.max() > 2.0, f"({old.max():.2f} m)")
rim = (dpl >= bb["plateau_inner"]) & (dpl < bb["plateau_outer"])
check("the base plateau's rim: under 0.5 m of relief left (rule 1: metres)", np.abs(tile_new - smooth)[rim].max() < 0.5,
      f"({np.abs(tile_new - smooth)[rim].max():.2f} m; rule 1 {np.abs(tile_old - smooth)[rim].max():.2f} m)")

print("the base plateau and the tile edge keep the original relief")
plateau = dpl < bb["plateau_inner"] - 1
check("inside the base plateau the tile is the original", np.abs(tile_new[plateau] - B.tile[plateau]).max() < 1e-6,
      f"({np.abs(tile_new[plateau] - B.tile[plateau]).max():.2e} m)")
edge = (np.minimum.reduce([X - tox, Z - toz, tox + (n - 1) * tc - X, toz + (n - 1) * tc - Z]) < 20)
check("within 20 m of the tile edge the tile is the original (seams stay exact)", np.abs(tile_new[edge] - B.tile[edge]).max() < 1e-6,
      f"({np.abs(tile_new[edge] - B.tile[edge]).max():.2e} m)")

print("build records: older terrain rule")
ROOT = needs.temp_root("scrapedit-terrain-rule-test-")
import paths  # noqa: E402
import installer  # noqa: E402
paths.levels_dir = lambda: ROOT


def fake_build(name, mode, rule, stats_flag, old_relief=None):
    d = ROOT / name
    (d / "build").mkdir(parents=True)
    (d / "build_input").mkdir()
    lv = server.shipped_document(name)
    if mode == "generated":
        lv["terrain"] = dict(C.TERRAIN_DEFAULTS, mode="generated")
        if old_relief:
            lv["terrain"]["old_relief"] = old_relief
    (d / "level.json").write_text(json.dumps(lv))
    for f in installer.FILES:
        (d / "build" / f).write_bytes(b"x")
    (d / "build" / "level_used.json").write_text(json.dumps(lv))
    st = {"buildings": {"placed_with_foundation": 0}}
    if stats_flag:
        st["terrain_generated"] = mode == "generated"
        st["terrain_old_relief"] = old_relief or "smooth"
    (d / "build" / "stats.json").write_text(json.dumps(st))
    rec = dict(source=server.source_fingerprint(d), built=True, fails=[], warnings=[], time="t", footing_rule=FN.FOOTING_RULE,
               scrap_rule=FN.SCRAP_RULE)
    if rule is not None:
        rec["terrain_rule"] = rule
    (d / "build_input" / "built_from.json").write_text(json.dumps(rec))
    return server.build_info(name)


i = fake_build("orig-old", "original", None, False)
check("original terrain, built before rule 2 (no record, no stats flag): up to date", i["up_to_date"] and not i["older_rule"], i)
i = fake_build("orig-old-flag", "original", 1, True)
check("original terrain, rule 1 record: up to date", i["up_to_date"] and not i["older_rule"])
i = fake_build("gen-old", "generated", None, False)
check("generated terrain built before rule 2: made by an older version (a note, still up to date)", i["up_to_date"] and i["older_rule"] and i["older_note"])
i = fake_build("gen-rule2", "generated", 2, True)
check("generated terrain under rule 2 (blend band left rough): made by an older version (a note, still up to date)", i["up_to_date"] and i["older_rule"] and i["older_note"])
i = fake_build("gen-new", "generated", C.TERRAIN_RULE, True)
check("generated terrain under the current rule: up to date", i["up_to_date"] and not i["older_rule"])
i = fake_build("gen-keep", "generated", 2, True, "keep")
check("generated terrain, old_relief keep, older rule: up to date (keep is rule 1 exactly)", i["up_to_date"] and not i["older_rule"])

print("a build made for another game version")
_pk, _start = paths.pristine_key, installer.start
NOW_KEY = _pk()                                               # the game version the editor uses now, on this machine
NOW_BUILD = paths.KNOWN_BUILDS[NOW_KEY]["steam_build"]        # (a self-checked key such as mac-27323992 is local)
OTHER_KEY = "linux-27292262" if NOW_BUILD != "27292262" else "linux"
OTHER_BUILD = paths.KNOWN_BUILDS[OTHER_KEY]["steam_build"]
paths.pristine_key = lambda: NOW_KEY
installer.start = lambda *a, **k: (_ for _ in ()).throw(AssertionError("installer called"))
try:
    fake_build("other-game", "original", C.TERRAIN_RULE, True)
    sp = ROOT / "other-game" / "build" / "stats.json"
    sp.write_text(json.dumps(dict(json.loads(sp.read_text()), game_build=OTHER_KEY)))
    i = server.build_info("other-game")
    check("not installable, marked as made for another game version, with both versions and what to do",
          not i["installable"] and i["other_game_version"] and OTHER_BUILD in i["other_game_reason"]
          and NOW_BUILD in i["other_game_reason"] and "build it again" in i["other_game_reason"] and not i["fails"], i)
    r = localclient.client(server.app).post("/api/install", json={"level": "other-game"})
    check("install refused up front with the same reason", r.status_code == 409 and i["other_game_reason"] in r.get_data(as_text=True),
          (r.status_code, r.get_data(as_text=True)[:300]))
    sp.write_text(json.dumps(dict(json.loads(sp.read_text()), game_build=NOW_KEY)))
    i = server.build_info("other-game")
    check("the same build made for the current game version: installable", i["installable"] and not i["other_game_version"], i)
finally:
    paths.pristine_key, installer.start = _pk, _start

print("world files")
import worldfile as W  # noqa: E402
lv = server.shipped_document("w"); lv["terrain"] = server.blank_terrain(b)
sc, po = np.zeros((N, N), np.float32), b.grid("scrap.f32").astype(np.float32)
check("smooth (absent): format 1", W.needs_format(lv) == 1)
lv["terrain"]["old_relief"] = "smooth"
check("smooth (explicit): format 1", W.needs_format(lv) == 1)
back = W.read_world(W.export_world(lv, sc, po, b), b)
check("smooth: round trip reads smooth", C.terrain_params(back["level"])["old_relief"] == "smooth", back["level"]["terrain"])
lv["terrain"]["old_relief"] = "keep"
check("keep: format 2", W.needs_format(lv) == 2)
back = W.read_world(W.export_world(lv, sc, po, b), b)
check("keep: round trip keeps it", back["format"] == 2 and back["level"]["terrain"].get("old_relief") == "keep", back["level"]["terrain"])
lv["terrain"]["old_relief"] = "spiky"
try:
    W.check_level(lv, b, 2); ok = False
except W.WorldError as e:
    ok = "old_relief" in str(e)
check("an unknown old_relief is refused", ok)
lv["terrain"]["old_relief"] = "keep"
try:
    W.check_level(lv, b, 1); ok = False
except W.WorldError as e:
    ok = "format 2" in str(e)
check("keep in a format 1 file is refused", ok)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
