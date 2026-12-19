# SPDX-License-Identifier: GPL-3.0-or-later
"""Pieces the build moves land on what is under them, by their visual mesh (tools/meshes.py, tools/settle.py):

  1. the settle, on made-up boxes: a box lands on the one under it, a box beside a taller one falls past it to the
     ground, a stack comes down together, two boxes that only hold each other up come down together, and fixed
     boxes do not move; lowered in parts with a stop asked between them (a cancel), a heap of boxes comes down the
     same as in one go, to the bit, and a stop that raises ends it; a box left 0.2 m in the ground (by the physics) is
     lifted out onto it; a puzzle terminal holds scrap up at its colliders' top (not on the pour's padding around
     them), and a relic holds nothing up
  2. the visual meshes: the middle of a barrel's mesh is 0.5 m above its pivot, a disk safe's 0.93 m; a building part
     scaled with its body (ScaleWithBody) gets the scale of its record's box: scaled, a typical part's mesh box is its
     record's box, unscaled it is not; drawn about the record's position (the pivot), (almost) no barrel, gas tank,
     PC case or disk safe of the shipped map reaches 0.2 m into the ground, and 6-35 % of them do when drawn about
     the record's position as the middle of the mesh
  3. a level built for real (levels/examples/four-piles.scrapworld, with four safes placed: two on its piles, two
     on bare ground): no piece the build moved hangs over what is under it or reaches far into the ground, and every
     safe stands on something (a blank map: it leaves no loose piece in place)
  4. the shipped map with a little of its scrap moved to the next cell in its densest pile, built with the physics:
     the build leaves loose pieces in place next to what it moved, and none of those, nor any piece it moved, hangs

Reads the game files from the pristine backup (read only) and the example level; writes only to a temporary folder.
About two minutes (the second build pours the whole map again and moves a few thousand pieces).

Run: python -I editor/tests/test_floating.py
"""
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


import settle as ST  # noqa: E402

print("the settle, on made-up boxes (flat ground at 0)")
H = np.zeros((11, 11)); geo = (-50.0, -50.0, 10.0)
mesh = (ST.CUBE_V.copy(), ST.CUBE_T.copy(), np.array([0, len(ST.CUBE_V)]), np.array([0, len(ST.CUBE_T)]))
I3 = np.eye(3)
#            middle              half
pieces = [((0.0, 2.0, 0.0), (0.2, 0.2, 0.2)),      # 0: over the fixed box, which is 1 m tall: lands on it
          ((0.71, 2.0, 0.0), (0.2, 0.2, 0.2)),     # 1: 1 cm beside it: falls past its side to the ground
          ((-3.0, 3.0, 0.0), (0.2, 0.2, 0.2)),     # 2: on top of 3, 0.6 m over it
          ((-3.0, 2.0, 0.0), (0.2, 0.2, 0.2)),     # 3: 1.8 m over the ground
          ((3.0, 2.0, 0.0), (0.2, 0.2, 0.2)),      # 4, 5: overlap side by side, each holding the other up
          ((3.1, 2.0, 0.05), (0.2, 0.2, 0.2)),
          ((6.0, 0.2, 0.0), (0.2, 0.2, 0.2))]      # 6: already on the ground
P = np.array([p for p, _ in pieces]); SC = np.array([h for _, h in pieces])
boxes = (np.array([[0.0, 0.5, 0.0]]), I3[None], np.array([[0.5, 0.5, 0.5]]))
lines = ST.Lines(P, np.repeat(I3[None], len(P), 0), SC, np.zeros(len(P), np.int64), mesh, H, geo, boxes=boxes, r=0.03)
gap0, _ = lines.check(np.arange(len(P)))
check("gaps before: 0.8 m over the fixed box, 1.8 m beside it, 0 on the ground",
      abs(gap0[0] - 0.8) < 0.01 and abs(gap0[1] - 1.8) < 0.01 and abs(gap0[6]) < 0.01, np.round(gap0, 3))
drop = lines.settle(np.arange(len(P)), tol=0.02)
want = {0: 0.8, 1: 1.8, 2: 2.4, 3: 1.8, 4: 1.8, 5: 1.8, 6: 0.0}
check("each lands where it should (drops 0.8, 1.8, 2.4, 1.8, 1.8, 1.8, 0 m)",
      all(abs(drop[k] - v) < 0.02 for k, v in want.items()), np.round(drop[:len(P)], 3))
check("the fixed box stays", drop[len(P)] == 0.0, drop[len(P)])
gap1, _ = lines.check(np.arange(len(P)))
check("nothing hangs afterwards", (gap1 <= 0.02).all(), np.round(gap1, 3))
check("no groups hold each other up", lines.hanging_groups(np.arange(len(P))) == [])
# pieces left in place (follow): one resting on a piece that comes down comes down with it, and so does one on that;
# one that already had air under it, and one resting on what stays, stay where they are
pieces = [((0.0, 0.5, 0.0), (0.2, 0.2, 0.2)),      # 0: moved, 0.3 m over the ground: comes down 0.3 m
          ((0.0, 0.9, 0.0), (0.2, 0.2, 0.2)),      # 1: left in place, resting on 0: follows it down
          ((0.0, 1.3, 0.0), (0.2, 0.2, 0.2)),      # 2: left in place, resting on 1: follows too
          ((3.0, 0.5, 0.0), (0.2, 0.2, 0.2)),      # 3: left in place, 0.3 m over the ground already: stays
          ((6.0, 0.2, 0.0), (0.2, 0.2, 0.2)),      # 4: left in place on the ground
          ((6.0, 0.6, 0.0), (0.2, 0.2, 0.2))]      # 5: left in place, resting on 4: stays
P = np.array([p for p, _ in pieces]); SC = np.array([h for _, h in pieces])
lines = ST.Lines(P, np.repeat(I3[None], len(P), 0), SC, np.zeros(len(P), np.int64), mesh, H, geo, r=0.03)
drop = lines.settle(np.array([0]), tol=0.02, follow=np.arange(1, len(P)))
check("left in place: what rested on a piece that came down follows it (0.3 m each), the rest stays",
      all(abs(drop[k] - v) < 0.02 for k, v in {0: 0.3, 1: 0.3, 2: 0.3, 3: 0.0, 4: 0.0, 5: 0.0}.items()) and lines.followed == 2,
      (np.round(drop[:len(P)], 3), lines.followed))
# the settle lowers the pieces in parts (settle.STOP_PIECES of them between two asks of a cancelled build's stop): the
# same as in one go, to the bit; a stop that raises ends it there
rng = np.random.default_rng(7)
n_h = 400
P_h = np.c_[rng.uniform(-4, 4, n_h), rng.uniform(0.5, 12.0, n_h), rng.uniform(-4, 4, n_h)]   # a heap of boxes in the air


def heap():
    return ST.Lines(P_h, np.repeat(I3[None], n_h, 0), np.full((n_h, 3), 0.25), np.zeros(n_h, np.int64), mesh, H, geo, r=0.03)


class Stopped(BaseException):
    pass


was, asked, stops = ST.STOP_PIECES, [], [0]


def stop_third():
    stops[0] += 1
    if stops[0] == 3:
        raise Stopped


try:
    whole = heap(); d_whole = whole.settle(np.arange(n_h), tol=0.02)
    ST.STOP_PIECES = 7
    parts = heap(); d_parts = parts.settle(np.arange(n_h), tol=0.02, stop=lambda: asked.append(1))
    try:
        heap().settle(np.arange(n_h), tol=0.02, stop=stop_third)
        ended = False
    except Stopped:
        ended = True
finally:
    ST.STOP_PIECES = was
check("the settle in parts of 7 pieces, a stop asked between them: the same drops and places as in one go, to the bit",
      np.array_equal(d_whole, d_parts) and np.array_equal(whole.y0, parts.y0) and np.array_equal(whole.box, parts.box)
      and d_whole.max() > 1.0 and len(asked) > n_h // 7, (len(asked), round(float(d_whole.max()), 2), len(whole.passes)))
check("  a stop that raises ends it there", ended and stops[0] == 3, stops[0])
import re  # noqa: E402
js = (Path(__file__).resolve().parents[1] / "static" / "js" / "problems.js").read_text(encoding="utf-8")


def js_regex(marker):
    """The regular expression of the problems.js entry whose line holds `marker`, as Python reads it."""
    ln = next(x.strip() for x in js.splitlines() if marker in x and x.strip().startswith("[/"))
    return ln[2:ln.index("/, (m")]


import build_level as BL  # noqa: E402
txt = BL.floating_warning(3, 7)
m = re.match(js_regex("still hang more than"), txt)
check("the build's floating warning is the one the problems list explains, with its counts",
      bool(m) and m.groups() == ("3", "0.05", "7"), txt)
import physics_check as PC  # noqa: E402
no_phys = re.search(r"^const WITHOUT_PHYSICS = /(.+)/;$", js, re.M)
for err, marker in ((ModuleNotFoundError("No module named 'mujoco'"), "MuJoCo is not installed"),
                    (RuntimeError("invalid value for environment variable MUJOCO_GL: x"), "would not load")):
    txt = BL.physics_not_run_warning(PC.check(None, env="off", mujoco_error=err))
    check(f"without the physics ({type(err).__name__}): the warning carries its cause's code, and the page knows it ({marker})",
          txt.startswith("physics: not run [box3d-off]: ") and marker in txt and bool(no_phys)
          and re.match(no_phys.group(1), txt) is not None, txt[:90])
lines = ST.Lines(np.array([[0.0, 0.0, 0.0], [2.0, 0.2, 0.0], [4.0, 0.19, 0.0]]), np.repeat(I3[None], 3, 0), np.full((3, 3), 0.2),
                 np.zeros(3, np.int64), mesh, H, geo, r=0.03)
up = lines.lift_out(np.arange(3), tol=0.02)
check("a box 0.2 m in the ground is lifted out onto it; one on it and one 1 cm in stay",
      abs(up[0] - 0.2) < 0.005 and up[1] == 0 and up[2] == 0 and abs(lines.below_ground(np.array([0]))[0]) < 0.005, np.round(up, 3))
import build_level as BL  # noqa: E402
pad, yaw = 0.15, np.radians(30.0)
Ry = np.array([[np.cos(yaw), 0, np.sin(yaw)], [0, 1, 0], [-np.sin(yaw), 0, np.cos(yaw)]])
crane = (np.array([5.0, 0.5, 5.0]), I3, np.array([1.0, 0.5, 1.0]))
puzzle = (np.array([0.0, 0.8, 0.0]), Ry, np.array([0.5, 0.4, 0.5]) + pad)     # colliders from 0.4 to 1.2 m, padded
relic = (np.array([-5.0, 0.4, 0.0]), I3, np.full(3, 0.4))
hold, rel = BL.rest_boxes([crane], [puzzle], [], pad, [relic])
pc, pR, ph = hold[1]
check("a puzzle terminal holds scrap up at its colliders' top, not on the pour's padding, which its sides and bottom keep",
      abs(pc[1] + ph[1] - 1.2) < 1e-9 and abs(pc[1] - ph[1] - (0.8 - 0.4 - pad)) < 1e-9 and np.allclose(ph[[0, 2]], 0.5 + pad)
      and np.allclose(pc[[0, 2]], 0.0), (np.round(pc, 3), np.round(ph, 3)))
check("a crane's boxes hold scrap up as they are; relics are kept apart (they keep scrap out in the physics only)",
      len(hold) == 2 and hold[0] is crane and rel == [relic])
lines = ST.Lines(np.array([[0.0, 3.0, 0.0], [-5.0, 3.0, 0.0]]), np.repeat(I3[None], 2, 0), np.full((2, 3), 0.2),
                 np.zeros(2, np.int64), mesh, H, geo, boxes=BL.box_arrays(hold), r=0.03)
drop = lines.settle(np.arange(2), tol=0.02)
check("a box over the terminal lands on its colliders' top (1.2 m); one over a relic falls past it to the ground",
      abs(drop[0] - 1.6) < 0.02 and abs(drop[1] - 2.8) < 0.02, np.round(drop[:2], 3))

print("the visual meshes and the shipped map")
require("test_floating", base=True, pristine=True, examples=("four-piles.scrapworld",))
import paths  # noqa: E402
import meshes as MS  # noqa: E402
import foundations as FN  # noqa: E402
from ss import Game, ASSETS  # noqa: E402
from scrap import rot_rows  # noqa: E402
from baked_layers import BakedLayers  # noqa: E402


def baked(g):
    """The baked world's layers in Game g."""
    import struct
    name = "BakedWorld_ScrapCanyon_250k_Safes"; key = struct.pack("<i", len(name)) + name.encode()
    buf = g.raw[ASSETS]
    bw = [o for o in g.files[ASSETS].objects.values() if o.type.name == "MonoBehaviour"
          and bytes(buf[o.byte_start + 28:o.byte_start + 32 + len(name)]) == key]
    return BakedLayers(g, bw[0])


g = Game(str(paths.game_data_dir()), str(paths.pristine_dir()))
bl = baked(g)
rec = bl.layers[0].rec
shp = MS.Meshes(g, rec["tmpl"])
mi = shp.index(rec["tmpl"])
names = np.array(shp.names)[mi]
core = g.core()
Hs = core.world_heights().astype(np.float64)
gs = (float(core.origin[0]), float(core.origin[2]), float(core.scale[0]))
V, T, vo, to = shp.meshes(g)


def middle(name):
    k = shp.names.index(name)
    return shp.bc[k]


bar = middle("SD_Barrel01")
check("a barrel's mesh middle is 0.5 m over its pivot", abs(bar[1] - 0.5) < 0.05 and abs(bar[0]) < 0.05 and abs(bar[2]) < 0.05, np.round(bar, 3))
for nm in ("SD_DiskSafe_Small", "SD_DiskSafe_Large"):
    if nm in shp.names:
        c = middle(nm)
        check(f"{nm}: its mesh middle is 0.93 m over its pivot", abs(c[1] - 0.934) < 0.03, np.round(c, 3))
sc = shp.scale(rec["tmpl"], rec["half"].astype(np.float64))
swb = shp.scales[mi]
check("ScaleWithBody pieces exist and only they are scaled", swb.any() and np.allclose(sc[~swb], 1.0), int(swb.sum()))
half = shp.be[mi] * sc                                           # the mesh's box, scaled where it scales
if swb.any():
    ratio_s = np.median(half[swb] / rec["half"][swb], 0)            # the scaled mesh box over the record's box
    ratio_u = np.median(shp.be[mi[swb]] / rec["half"][swb], 0)      # the same, unscaled
    check("scaled, a typical building part's mesh box is its record's box; unscaled, it is not",
          np.allclose(ratio_s, 1.0, atol=0.01) and np.abs(ratio_u - 1).max() > 0.2,
          f"median scaled {np.round(ratio_s, 3)}, unscaled {np.round(ratio_u, 3)}")

R = rot_rows(rec["rot"])
for grp in (("SD_Barrel01",), ("SD_GasTank01",), ("SD_PC_Case",), ("SD_DiskSafe_Small", "SD_DiskSafe_Large")):
    deep = {}
    for how in ("pivot", "middle"):
        lo = []
        for nm in grp:
            sel = np.flatnonzero(names == nm)
            if not len(sel):
                continue
            k = shp.names.index(nm)
            Vm = V[vo[k]:vo[k + 1]] - (shp.bc[k] if how == "middle" else 0.0)
            W = rec["pos"][sel].astype(np.float64)[:, None, :] + np.einsum("nij,vj->nvi", R[sel], Vm)
            gnd = FN.bilinear(Hs, *gs, W[..., 0].ravel(), W[..., 2].ravel()).reshape(W.shape[:2])
            lo.append((W[..., 1] - gnd).min(1))           # the mesh's lowest point over the ground under it
        deep[how] = float(np.mean(np.concatenate(lo) < -0.2)) if lo else None
    if deep["pivot"] is None:
        continue
    check(f"{' and '.join(grp)}: read as the pivot, (almost) none reaches 0.2 m into the ground; read as the middle, many do",
          deep["pivot"] < 0.015 and deep["middle"] > max(0.04, 3 * deep["pivot"]),
          f"pivot {deep['pivot']:.3f}, middle {deep['middle']:.3f} of them")
g.close()
del g, bl, rec, R

print("the example level, built, with four safes placed: two on its piles, two on bare ground")
import compose as C  # noqa: E402
import worldfile  # noqa: E402
import build_level as BL  # noqa: E402
ROOT = needs.temp_root("scrapedit-floating-test-")
b = C.load_base()
ex = needs.on_current_game(worldfile.read_world((REPO / "levels" / "examples" / "four-piles.scrapworld").read_bytes(), b, {}))
SPOTS = [(-33.5, -13.5), (-3.5, 6.5), (-24.0, -34.0), (-2.0, -34.0)]   # two pile tops; open ground south of the base
safe_ids = sorted(k for k, o in b.objects.items() if o.get("kind") == "safe")[:len(SPOTS)]
for sid, (x, z) in zip(safe_ids, SPOTS):
    ex["level"].setdefault("objects", {})[sid] = {"x": x, "z": z, "yaw": 30.0}
worldfile.write_level(ROOT / "lv", ex, "lv")
r = BL.build(ROOT / "lv", ROOT / "lv-out", log=lambda *a: None, images=False)
st = r["stats"]
check("the build passes its checks", r["ok"], r["fails"][:2])
s = st.get("settle", {})
check("the settle ran over the moved pieces", s.get("moved_pieces", 0) > 0, {k: s.get(k) for k in ("moved_pieces", "lowered", "max_drop_m", "seconds")})
if BL.PH.available():
    ph = st.get("physics") if isinstance(st.get("physics"), dict) else {}
    check("the physics ran over the same pieces, on the game's own meshes (no physics warning)",
          ph.get("pieces") == s.get("moved_pieces") and not any(w.startswith("physics:") for w in r["warnings"]),
          ({k: ph.get(k) for k in ("pieces", "tiles", "seconds")}, [w for w in r["warnings"] if w.startswith("physics:")]))
    rows = {x["id"]: x["placed"] for x in (st.get("objects") or {}).get("rows", [])}
    check("the safes' rows say they came to rest with the scrap, and no seat warning names them",
          all("came to rest" in rows.get(i, "") for i in safe_ids) and not any(w.startswith(tuple(safe_ids)) for w in r["warnings"])
          and not any(x.get("id") in safe_ids for x in st.get("seated", [])), {i: rows.get(i) for i in safe_ids})
else:
    print("  skip  the physics did not run (MuJoCo is not installed)")
check("no moved piece hangs afterwards", s.get("hanging_after") == 0 and s.get("pieces_in_hanging_groups") == 0, s)
kn = s.get("kept_nearby", {})
check("no loose piece left in place next to them hangs afterwards", kn.get("hanging_after") == 0, kn)
check("no floating warning", not any(w.startswith("floating:") for w in r["warnings"]), [w for w in r["warnings"] if w.startswith("floating:")])
ut = st.get("under_terrain", {})
check("no poured piece reaches 0.10 m into the ground", ut.get("below_0.10") == 0, {k: ut.get(k) for k in ("below_0.10", "max")})

def read_back(out):
    """The built level's pieces, ground and meshes, with the files closed again."""
    g2 = Game(str(paths.game_data_dir()), str(out))
    try:
        rec2 = np.concatenate([L.rec for L in baked(g2).layers])
        core2 = g2.core()
        H2 = core2.world_heights().astype(np.float64)
        geo2 = (float(core2.origin[0]), float(core2.origin[2]), float(core2.scale[0]))
        shp2 = MS.Meshes(g2, rec2["tmpl"])
        return rec2, H2, geo2, shp2, shp2.meshes(g2)
    finally:
        g2.close()


# read the built pieces back and check them by their mesh, with the meshes and settle code
import gc  # noqa: E402
rec2, H2, geo2, shp2, mesh2 = read_back(ROOT / "lv-out")
gc.collect()                                         # nothing may keep the built files open (the folder is removed)
mi2 = shp2.index(rec2["tmpl"])
sc2 = shp2.scale(rec2["tmpl"], rec2["half"].astype(np.float64))
lines2 = ST.Lines(rec2["pos"].astype(np.float64), rot_rows(rec2["rot"]), sc2, mi2, mesh2, H2, geo2)
safes = np.flatnonzero(np.char.startswith(np.array(shp2.names)[mi2].astype(str), "SD_DiskSafe"))
check("the built level has the four safes", len(safes) == len(SPOTS), len(safes))
if len(safes):
    gap_s, who_s = lines2.check(safes)
    check("every safe stands on the ground or on a piece (within 5 cm)", (gap_s <= 0.05).all(),
          f"gaps {np.round(gap_s, 3)} m, on {who_s.tolist()} (-1: the ground)")
    below = lines2.below_ground(safes)
    check("no safe reaches more than 5 cm into the ground", (below <= 0.05).all(), f"deepest {below.max():.3f} m")

print("the shipped map with a little of its scrap moved to the next cell in its densest pile")
del lines2, rec2, mesh2
gc.collect()
e_ = b.meta["economy"]
doc = dict(format=1, name="mp", grid=dict(b.meta["grid"]), terrain=dict(C.TERRAIN_DEFAULTS), sculpt=dict(file="sculpt.f32"),
           settings=dict(notes="", foundation="original", cubes_per_cell=e_["cubes_per_cell"], max_walk_slope=45.0, cover_min=1.0,
                         pile_volume_per_piece=b.meta["calibration"]["pile_volume_per_piece_m3"], pile_blur=1.5),
           roads=[], pour=dict(file="pour.f32", height_cap=8.0, budget=e_["loose_pieces"], strokes=[]),
           objects={o["id"]: dict(dict(x=o["x"], z=o["z"], yaw=o["yaw"]), **({"pad": dict(C.PAD_DEFAULTS)} if o["kind"] == "building" else {}))
                    for o in b.meta["objects"]})
sb = paths.pristine_steam_build()
if sb and sb != "config":
    doc["game"] = dict(steam_build=str(sb))
pour = b.grid("scrap.f32").astype(np.float32).copy()
j_, i_ = np.unravel_index(int(np.argmax(pour[:, :-1])), pour[:, :-1].shape)   # the densest cell, and the one east of it
k_ = min(6.0, float(pour[j_, i_]))
pour[j_, i_] -= k_; pour[j_, i_ + 1] += k_                  # the same amount of scrap in all: nothing to trim or add
worldfile.write_level(ROOT / "mp", dict(level=doc, sculpt=np.zeros_like(pour), pour=pour), "mp")
r = BL.build(ROOT / "mp", ROOT / "mp-out", log=lambda *a: None, images=False)
st = r["stats"]
s = st.get("settle", {})
kn = s.get("kept_nearby", {})
check("the build passes its checks", r["ok"], r["fails"][:2])
check("it moved some scrap and left loose pieces in place next to it", s.get("moved_pieces", 0) > 0 and kn.get("pieces", 0) > 0,
      {"moved": s.get("moved_pieces"), "kept nearby": kn.get("pieces"), "cell": (int(j_), int(i_)), "pieces moved over": k_})
if BL.PH.available():
    ph = st.get("physics") if isinstance(st.get("physics"), dict) else {}
    check("the physics ran over the moved pieces, on the map's own pieces, buildings and cliffs (no physics warning)",
          ph.get("pieces") == s.get("moved_pieces") and not any(w.startswith("physics:") for w in r["warnings"]),
          ({k: ph.get(k) for k in ("pieces", "tiles", "seconds", "into_fixed_boxes_m")}, [w for w in r["warnings"] if w.startswith("physics:")]))
else:
    print("  skip  the physics did not run (MuJoCo is not installed)")
check("no piece it moved hangs afterwards", s.get("hanging_after") == 0, {k: s.get(k) for k in ("hanging_after", "pieces_in_hanging_groups", "lowered")})
check("no loose piece it left in place next to them, or that came down with what it rested on, hangs afterwards",
      kn.get("hanging_after") == 0, kn)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
