# SPDX-License-Identifier: GPL-3.0-or-later
"""The example levels (levels/examples/*.scrapworld): blank-map and four-piles hold only the level's own source (no
game data); each of them, seven-cranes and compass-test imports into a fresh levels folder (moved onto the game version the editor builds
for, as the editor does, needs.on_current_game), builds through the editor's build route and passes its checks with
the expected contents. seven-cranes builds with the level setting Physics off (it pours the whole map again, and its
physics alone takes about 8 minutes on Box3D, 15 on MuJoCo); the others build with it.

  blank-map    nothing placed: no building, safe, puzzle, relic or crane, every cliff removed, 0 pieces of scrap; the
               level Clear the map makes (server.clear_document), so this is also the build test of a cleared map:
               every baked piece removed, the empty baked world reads back with the game's layouts
  four-piles   the same blank map with exactly 200 loose pieces, in four separate piles of 50 (counted by position
               in the built baked world)
  seven-cranes its edits (4 added cranes, 16 moved objects, 3 roads) and every loose piece it pours; none of its
               buildings, all on foundations, ends up under the ground or clear of it, and the heights written match
               the editor's terrain
  compass-test  a blank map with 6 moved objects (5 safes, 1 puzzle terminal), two sculpted ramps and 3,742 poured
               pieces, a physics area of 456 m2 painted over part of them; nothing else placed

Reads the base data, the pristine backup and the game folder (read only); writes only to a temporary folder (a
config override, SCRAPEDIT_CONFIG). Never installs. About three minutes.

Run: python -I editor/tests/test_examples_new.py
"""
import io
import json
import os
import struct
import sys
import zipfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402

EXAMPLES = ("blank-map.scrapworld", "four-piles.scrapworld", "seven-cranes.scrapworld", "compass-test.scrapworld")
require("test_examples_new", base=True, pristine=True, examples=EXAMPLES)
if not (needs.game_dir() / "il2cpp_data").exists():
    print(f"SKIP  test_examples_new: needs the game folder ({needs.game_dir()}) to build.")
    print("\nSKIPPED: test_examples_new did not run (nothing was tested)")
    sys.exit(0)

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-examples-test-")
LEVELS = ROOT / "levels"
LEVELS.mkdir()
REAL = needs.config_file()
real = json.loads(REAL.read_text(encoding="utf-8-sig")) if REAL.exists() else {}


def absol(p):
    p = Path(p).expanduser()
    return str(p if p.is_absolute() else (REAL.parent / p).resolve())


CFG = ROOT / "config.json"
CFG.write_text(json.dumps({
    "game_data_dir": str(needs.game_dir()),                           # read: the builder's type information
    "pristine_dir": absol(real.get("pristine_dir", "../backup")),   # read: the original files the build starts from
    "levels_dir": str(LEVELS),
    "base_cache_dir": absol(real.get("base_cache_dir", "data/base-{build}")),
    "tools_dir": absol(real.get("tools_dir", "../tools")),
    "builds_file": absol(real.get("builds_file", "data/builds.json")),
    "build_dirs_extra": [], "install_log": str(ROOT / "install_log.json"),
}), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(EDITOR))
sys.path.insert(0, str(REPO / "tools"))
import compose  # noqa: E402
import paths  # noqa: E402
import worldfile as W  # noqa: E402
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)
needs.ignore_real_game()

base = compose.load_base()
client = localclient.client(server.app)
N = W.N
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def built_pieces(bdir):
    """Positions of every baked piece in a built sharedassets2 (both layers)."""
    from ss import Game, ASSETS
    from baked_layers import BakedLayers
    g = Game(str(paths.game_data_dir()), str(bdir))
    try:
        abuf = g.raw[ASSETS]
        name = "BakedWorld_ScrapCanyon_250k_Safes"
        key = struct.pack("<i", len(name)) + name.encode()
        hits = [o for o in g.files[ASSETS].objects.values() if o.type.name == "MonoBehaviour"
                and bytes(abuf[o.byte_start + 28:o.byte_start + 32 + len(name)]) == key]
        assert len(hits) == 1, f"{name}: {len(hits)} matches"
        bl = BakedLayers(g, hits[0])
        return (np.concatenate([L.rec["pos"] for L in bl.layers]).astype(np.float64).reshape(-1, 3),
                np.concatenate([L.rec["half"] for L in bl.layers]).astype(np.float64).reshape(-1, 3))
    finally:
        g.close()


def import_and_build(fname, clean_map=True, pieces=None, physics=True):
    data = (REPO / "levels" / "examples" / fname).read_bytes()
    z = zipfile.ZipFile(io.BytesIO(data))
    names = [i.filename for i in z.infolist()]
    print(f"{fname} ({len(data):,} bytes)")
    level = json.loads(z.read("level.json"))
    lab = (level.get("game") or {}).get("steam_build")
    print(f"  info  made for game version {lab}; the editor builds for {server.current_game()}")
    if clean_map:
        clean_map_source(z, names, level, pieces)
    world = needs.on_current_game(W.read_world(data, base, {}))
    check("imports (as the editor's Import world does)", world["world"]["name"] == fname.split(".")[0], world["world"]["name"])
    name = world["world"]["name"]
    W.write_level(LEVELS / name, world, name)
    if not physics:                                      # the level setting Physics off, as the Settings panel sets it
        lj = LEVELS / name / "level.json"
        doc = json.loads(lj.read_text(encoding="utf-8"))
        doc.setdefault("settings", {})["physics"] = False
        lj.write_text(json.dumps(doc), encoding="utf-8")
    r = client.post(f"/api/levels/{name}/build")
    j = r.get_json() or {}
    check("builds and passes its checks", r.status_code == 200 and j.get("built") is True and not j.get("fails"),
          (r.status_code, j.get("fails"), j.get("error")))
    info = server.build_info(name)
    check("the build is installable and up to date", info["installable"] and info["up_to_date"], info)
    st = json.loads((LEVELS / name / "build" / "stats.json").read_text(encoding="utf-8"))
    if clean_map:
        clean_map_build(st)
    return world, st, built_pieces(LEVELS / name / "build")


def clean_map_source(z, names, level, pieces):
    # source only: exactly the five members, the sculpt grid untouched, every map object only flagged as left out,
    # the preview the editor's own small drawing
    check("holds exactly the world file members", any(sorted(names) == sorted(m) for m in W.MEMBER_SETS), names)
    check("no sculpting (the sculpt grid is all zero)", not np.frombuffer(z.read("sculpt.f32"), "<f4").any())
    # a cleared level stores its scrap grid itself (pour.f64), not as a difference from the shipped grid: nothing
    # of the game's own scrap layout is in the file
    check("the scrap grid is stored as the grid itself (pour.f64), not as a difference from the shipped one",
          "pour.f64" in names and "pour_delta.f64" not in names, names)
    if "pour.f64" in names:
        g = np.frombuffer(z.read("pour.f64"), "<f8").reshape(N, N)
        if pieces == 0:
            check("the stored scrap grid is all zero", not g.any(), int((g != 0).sum()))
        else:
            from scipy.ndimage import label
            lab_, n_ = label(g > 0)
            sums = sorted(float(g[lab_ == k].sum()) for k in range(1, n_ + 1))
            check(f"the stored scrap grid holds exactly {pieces} pieces in four piles of 50 and nothing else",
                  float(g.sum()) == pieces and (g >= 0).all() and sums == [pieces / 4] * 4, (float(g.sum()), sums))
    check("every map object only marked as left out (no positions or game data)",
          len(level["objects"]) == len(base.objects) and all(p == {"unplaced": True} for p in level["objects"].values()),
          {json.dumps(p) for p in level["objects"].values()})
    from PIL import Image
    with Image.open(io.BytesIO(z.read("preview.png"))) as im:
        check("the preview is the editor's 480 px drawing", im.size == (480, 480) and im.mode == "P", (im.size, im.mode))


def clean_map_build(st):
    lc = st["level_contents"]
    check("nothing placed: no building, safe, puzzle, relic or crane",
          all(v["placed"] == 0 and v.get("added", 0) == 0 for v in lc["objects"].values()), lc["objects"])
    cr, rows = st.get("cliffs_removed") or {}, st.get("cliffs") or []
    check("every cliff removed", (cr.get("cliffs", 0) > 0 and cr.get("read_back") == "ok")
          or (rows and all(c.get("action") in ("sunk", "removed") for c in rows)), (cr, {c.get("action") for c in rows}))


print("blank map")
world, st, (pos, half) = import_and_build("blank-map.scrapworld", pieces=0)
check("the level holds no scrap", world["counts"]["pieces"] == 0 and float(world["pour"].sum()) == 0.0, world["counts"])
check("the build has 0 pieces (stats)", st["pieces"]["in_build"] == 0 and st["scrap"]["in_level"] == 0, st["pieces"])
check("the built baked world holds 0 pieces", len(pos) == 0, len(pos))
# The build test of Clear the map: first that the example is such a level, then what its build has to give.
ex, cleared = world["level"], server.clear_document(server.shipped_document("cleared"), base)
zero = np.zeros((N, N), np.float32)
left_out = lambda d: {k for k, p in d["objects"].items() if p.get("unplaced")}
check("it is the level Clear the map makes: the same objects left out, terrain, roads, cliffs, pieces and ground",
      left_out(ex) == left_out(cleared) == set(base.objects) and ex["terrain"] == cleared["terrain"] and ex["roads"] == cleared["roads"] == []
      and ex["settings"].get("sink_all_cliffs") is cleared["settings"].get("sink_all_cliffs") is True
      and compose.pour_pieces(ex) == compose.pour_pieces(cleared)
      and np.array_equal(compose.compose_heightmap(ex, sculpt=zero, base=base), compose.compose_heightmap(cleared, sculpt=zero, base=base)),
      (ex["terrain"], cleared["terrain"], ex["settings"], cleared["settings"]))
check("every object unplaced, counted by the builder", all(st["unplaced"][k] == v for k, v in (("building", 83), ("puzzle", 14), ("relic", 18),
      ("safe", 20), ("crane", 3))), st["unplaced"])
check("35 scene objects switched off", len(st.get("switched_off") or []) == 35, len(st.get("switched_off") or []))
rp = st["removed_pieces"]
check("every baked piece removed", rp["total"] == base.meta["economy"]["total_pieces"], rp)
check("the empty baked world reads back with the game's layouts", (rp.get("typetree_read_back") or {}).get("pieces") == [0, 0], rp.get("typetree_read_back"))
check("each of the 44 cliffs removed, and the file without them read back", len(st["cliffs"]) == 44 and all(c["action"] == "removed" for c in st["cliffs"])
      and st["cliffs_removed"]["read_back"] == "ok", ({c["action"] for c in st["cliffs"]}, st.get("cliffs_removed")))
check("no scrap placed, nothing beyond the grid", st["scrap"]["placed"] == 0 and st["scrap"]["beyond_grid"] == 0, st["scrap"])
check("shortages are numbers, not failures", st["level_contents"]["resources"]["power_cells"]["present"] == 0, st["level_contents"]["resources"])

print("four piles")
world, st, (pos, half) = import_and_build("four-piles.scrapworld", pieces=200)
pour = np.asarray(world["pour"], np.float64)
check("the level holds 200 pieces", world["counts"]["pieces"] == 200 and float(pour.sum()) == 200.0, world["counts"])
from scipy.ndimage import label  # noqa: E402
lab, n = label(pour > 0)
groups = [pour[lab == k].sum() for k in range(1, n + 1)]
check("its scrap grid is four separate piles of 50", n == 4 and groups == [50.0] * 4, groups)
x0, z0, cell = base.x0, base.z0, float(world["level"]["grid"]["cell"])
J, I = np.nonzero(pour > 0)
cx, cz = x0 + (I + 0.5) * cell, z0 + (J + 0.5) * cell
cen = np.array([[np.average(cx[lab[J, I] == k], weights=pour[J, I][lab[J, I] == k]),
                 np.average(cz[lab[J, I] == k], weights=pour[J, I][lab[J, I] == k])] for k in range(1, n + 1)])
reach = max(float(np.hypot(cx[lab[J, I] == k] - cen[k - 1, 0], cz[lab[J, I] == k] - cen[k - 1, 1]).max()) for k in range(1, n + 1))
check("the build has 200 pieces (stats)", st["pieces"]["in_build"] == 200 and st["scrap"]["in_level"] == 200, st["pieces"])
check("the built baked world holds 200 pieces", len(pos) == 200, len(pos))
d = np.hypot(pos[:, None, 0] - cen[None, :, 0], pos[:, None, 2] - cen[None, :, 1])
near = d.argmin(1)
per = [int((near == k).sum()) for k in range(n)]
check("built: 50 pieces at each pile", per == [50] * 4, per)
far = float(d[np.arange(len(pos)), near].max()) if len(pos) else 0.0
check("built: every piece within 1.5 m of where its pile was poured", far <= reach + 1.5, (round(far, 2), round(reach, 2)))
gap = min(float(np.hypot(*(pos[near == a][:, None, [0, 2]] - pos[near == b][None, :, [0, 2]]).transpose(2, 0, 1)).min())
          for a in range(n) for b in range(a + 1, n))
check("built: no container-sized piece in the piles (half length 3 m or more)", len(half) == 0 or float(half.max()) < 3.0,
      round(float(half.max()), 2) if len(half) else None)
check("built: the piles stay apart (more than 6 m between pieces of different piles)", gap > 6.0, round(gap, 1))

print("seven-cranes (six-cranes, the crane example of 1.1.0 once called demo, with a fourth added crane)")
# Without the physics: seven-cranes pours the whole map again, and its physics alone takes about 8 minutes on Box3D
# (15 on MuJoCo) on 16 processes. The other examples build with it, through the same route; test_floating checks what it does.
world, st, (pos, half) = import_and_build("seven-cranes.scrapworld", clean_map=False, physics=False)
lc = st["level_contents"]
check("its edits come through: 4 added cranes, 16 moved objects, 3 roads",
      world["counts"].get("added_cranes") == 4 and world["counts"].get("moved_objects") == 16 and world["counts"].get("roads") == 3,
      world["counts"])
check("every loose piece it pours is in the build (241,748: the map's 241,737 and 11 copies)",
      st["scrap"]["in_level"] == world["counts"]["pieces"] == base.meta["economy"]["loose_pieces"] + 11,
      (st["scrap"].get("in_level"), world["counts"].get("pieces")))
check("every shipped object placed, and the 4 added cranes", all(v["unplaced"] == 0 for v in lc["objects"].values())
      and lc["objects"]["crane"].get("added") == 4, lc["objects"])
gap = (st.get("parity") or {}).get("max_m", 99)          # the builder's own comparison (terrain_parity)
check(f"the written heights are within 0.05 m of the editor's terrain (max {gap:.4f} m)", gap <= 0.05)
# The buildings on a full map: test_buried builds five of them on a small level and tests the warnings' own rules.
bd = st["buildings"]
gc = (st.get("ground_contact_placed_buildings") or {}).get("build") or {}
buried, off = st.get("buried_buildings"), st.get("no_contact_buildings")     # None: not in the stats, a failure below
check("every building of the map has a foundation, and the ground contact figures cover them all",
      gc.get("buildings") == bd["placed_with_foundation"] == bd["total"] == lc["objects"]["building"]["placed"], (gc, bd))
check("no building is named as buried, no structure piece ends up under the ground", buried == [] and gc.get("fully_buried") == 0,
      ([e["text"] for e in buried or []], gc))
check("no building is named as off the ground, every one touches it", off == [] and gc.get("buildings_with_no_contact") == 0,
      ([e["text"] for e in off or []], gc))
check("Watching post 13, left where it is, shares a footing with Slum hut 15",
      any({"Watching post 13", "Slum hut 15"} <= set(g) for g in bd["shared_footings"]), bd["shared_footings"])

print("compass-test (a test yard: one test at each compass point around the base)")
world, st, (pos, half) = import_and_build("compass-test.scrapworld", clean_map=False)
lc = st["level_contents"]
check("its edits come through: 6 moved objects, no added cranes, no roads, 3,742 pieces, 456 m2 of physics area",
      world["counts"].get("moved_objects") == 6 and world["counts"].get("added_cranes") == 0 and world["counts"].get("roads") == 0
      and world["counts"].get("pieces") == 3742 and world["counts"].get("physics_m2") == 456, world["counts"])
check("placed: 5 safes and 1 puzzle terminal, nothing else",
      {k: v["placed"] for k, v in lc["objects"].items()} == {"building": 0, "crane": 0, "puzzle": 1, "relic": 0, "safe": 5}, lc["objects"])
check("the build holds the poured pieces and the 5 safes", st["pieces"]["in_build"] == st["scrap"]["in_level"] + 5 == len(pos)
      and abs(st["scrap"]["in_level"] - 3742) <= 1, (st["pieces"], st["scrap"].get("in_level"), len(pos)))
pa = st.get("physics_area") or {}
check("the painted physics area comes through: the physics takes only the moved pieces in its 456 m2",
      pa.get("painted_m2") == 456 and 0 < pa.get("moved_pieces_in_area", 0) < pa.get("moved_pieces", 0), pa)
check("the sculpting comes through (two ramps)", float(world["sculpt"].max()) > 0, float(world["sculpt"].max()))

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
