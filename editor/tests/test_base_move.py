# SPDX-License-Identifier: GPL-3.0-or-later
"""Moving the base (level.json "base": x, z, lift; compose.base_place, tools/basemove.py).

  1. the field: absent, equal to the shipped position or off it by less than compose.BASE_SAME_M all mean the
     shipped base; a base that is not numbers, too close to the edge of the height map or lifted beyond what the
     height data stores is refused with its plain message (compose, server, builder, world file)
  2. composition: the shipped base composes exactly as without the field; a moved base carries the shipped
     plateau's ground (cell exact for whole metres), raised by its lift; nothing is restored at the old place
  3. builds: a level without the field and the same level with it equal to the shipped position build
     byte-identical; a blank map with the base moved (+140 m x, -140 m z), a pile on the moved base and one where
     the base used to be: every read-back passes, the base and the three objects placed at it moved, the plateau
     under the base and the start's height above the ground as shipped, the pour keeps out of the moved structure
     and lies where the base used to be; the same with lift -10 m
  4. server routes: the base data's new keys, a blank map with a base, saving refuses a bad base, Clear the map
     keeps the base, compose refuses a base that is not numbers
  5. world files: a moved base round-trips (format 2) and the import window's counts say how far it moved; a level
     without it is format 1 and reads back without it;
     format 1 cannot carry a moved base; a world file with a base off the map is not imported

No Python crane rule measures from the base (tools/crane_rules.py, tools/crane_place.py): the ones that do are in
the page (static/js/cranes.js), so they are not tested here.

Reads the game files from the pristine backup (read only); writes only to a temporary folder (settings override,
SCRAPEDIT_CONFIG). Never installs. Four builds, about five minutes.

Run: python -I editor/tests/test_base_move.py
"""
import hashlib
import io
import json
import os
import sys
import zipfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402

require("test_base_move", base=True, pristine=True)
EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-base-move-test-")
LEVELS = ROOT / "levels"
LEVELS.mkdir()
REAL = needs.config_file()
real = json.loads(REAL.read_text(encoding="utf-8-sig")) if REAL.exists() else {}


def absol(p):
    p = Path(p).expanduser()
    return str(p if p.is_absolute() else (REAL.parent / p).resolve())


CFG = ROOT / "config.json"
CFG.write_text(json.dumps({
    "game_data_dir": str(needs.game_dir()),
    "pristine_dir": absol(real.get("pristine_dir", "../backup")),
    "levels_dir": str(LEVELS),
    "base_cache_dir": absol(real.get("base_cache_dir", "data/base-{build}")),
    "tools_dir": absol(real.get("tools_dir", "../tools")),
    "builds_file": absol(real.get("builds_file", "data/builds.json")),
    "build_dirs_extra": [], "install_log": str(ROOT / "install_log.json"),
}), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(EDITOR))
sys.path.insert(0, str(REPO / "tools"))
import compose as C  # noqa: E402
import paths  # noqa: E402
import worldfile as W  # noqa: E402
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)
import build_level as BL  # noqa: E402
import physics as PH  # noqa: E402
import basemove as BM  # noqa: E402
from foundations import bilinear  # noqa: E402
from ss import Game, SCENE, ASSETS  # noqa: E402
needs.ignore_real_game()

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name} {detail}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


b = C.load_base()
N = C.N
SB = b.meta["base"]
SP = b.meta["spawn"]
LIM = C.base_limits(b)
DX, DZ = 140.0, -140.0
NEW = (SB["x"] + DX, SB["z"] + DZ)
X, Z = np.meshgrid(b.xc, b.zc)
client = localclient.client(server.app)


def pile(x, z, r, n):
    out = np.zeros((N, N), np.float32)
    m = np.hypot(X - x, Z - z) <= r
    out[m] = n / m.sum()
    return out


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# ---------------------------------------------------------------- 1. the field
print("the field")
shipped = C.base_place({}, b)
check("absent: the shipped base", not shipped.changed and (shipped.x, shipped.z) == (SB["x"], SB["z"]))
same = C.base_place({"base": {"x": SB["x"], "z": SB["z"], "lift": 0}}, b)
check("equal to the shipped position: the shipped base", not same.changed and (same.x, same.z, same.lift) == (SB["x"], SB["z"], 0.0))
tiny = C.base_place({"base": {"x": SB["x"] + 5e-7, "z": SB["z"] - 5e-7, "lift": 1e-7}}, b)
check("off by less than BASE_SAME_M: the shipped base", not tiny.changed and tiny.doc() is None)
mv = C.base_place({"base": {"x": NEW[0], "z": NEW[1]}}, b)
check("moved: offset and centre", mv.moved and not mv.lifted and (mv.dx, mv.dz) == (NEW[0] - SB["x"], NEW[1] - SB["z"]) and mv.doc() == {"x": NEW[0], "z": NEW[1], "lift": 0.0})
check("the footprint is the inner plateau, on the map", LIM["footprint_r"] == SB["plateau_inner"]
      and LIM["x_range"] == [b.x0 + SB["plateau_inner"], b.x0 + N - SB["plateau_inner"]], LIM)
check("the shipped base itself is allowed", LIM["x_range"][0] <= SB["x"] <= LIM["x_range"][1] and LIM["z_range"][0] <= SB["z"] <= LIM["z_range"][1]
      and LIM["lift_range"][0] < 0 < LIM["lift_range"][1])
OFF = {"base": {"x": LIM["x_range"][1] + 0.5, "z": SB["z"]}}
msg_off = C.base_problem(OFF, b)
check("off the map: refused in plain words", msg_off is not None and msg_off.startswith("The base is too close to the edge of the map")
      and f"{LIM['footprint_r']:g} m" in msg_off, msg_off)
check("at the edge of what is allowed: accepted", C.base_problem({"base": {"x": LIM["x_range"][1], "z": LIM["z_range"][0]}}, b) is None)
msg_lift = C.base_problem({"base": {"x": SB["x"], "z": SB["z"], "lift": LIM["lift_range"][0] - 1}}, b)
check("lowered beyond the height data: refused", msg_lift is not None and msg_lift.startswith("The base cannot be raised or lowered that far"), msg_lift)
check("not numbers: refused", C.base_problem({"base": {"x": "east", "z": 0}}, b) == C.BASE_NOT_NUMBERS
      and C.base_problem({"base": {"x": float("nan"), "z": 0}}, b) == C.BASE_NOT_NUMBERS and C.base_problem({"base": [1, 2]}, b) == C.BASE_NOT_NUMBERS)

# ---------------------------------------------------------------- 2. composition
print("composition")
blank = server.clear_document(server.shipped_document("blank"), b)
zero = np.zeros((N, N), np.float32)
H_none, st_none = C.compose_heightmap(blank, sculpt=zero, base=b, stages=True)
H_same, st_same = C.compose_heightmap(dict(blank, base={"x": SB["x"], "z": SB["z"], "lift": 0}), sculpt=zero, base=b, stages=True)
check("the base as shipped composes exactly as without the field", np.array_equal(H_none, H_same)
      and np.array_equal(st_none["tile"], st_same["tile"]) and np.array_equal(st_none["pre"], st_same["pre"]))
orig = server.shipped_document("orig")
check("the same for the original terrain", np.array_equal(C.compose_heightmap(orig, sculpt=zero, base=b, foundations=False),
                                                         C.compose_heightmap(dict(orig, base={"x": SB["x"], "z": SB["z"]}), sculpt=zero, base=b, foundations=False)))
INNER_NEW = np.hypot(X - NEW[0], Z - NEW[1]) <= SB["plateau_inner"]
SRC = np.roll(np.roll(b.H0, int(DZ), axis=0), int(DX), axis=1)       # the shipped ground carried by whole cells
for lift in (0.0, -10.0):
    lv = server.clear_document(dict(server.shipped_document("m"), base={"x": NEW[0], "z": NEW[1], "lift": lift}), b)
    pre = C.compose_heightmap(lv, sculpt=zero, base=b, foundations=False).astype(np.float64)
    dev = float(np.abs(pre - (SRC + lift))[INNER_NEW].max())
    check(f"lift {lift:g}: the moved plateau is the shipped one carried (cell exact) + lift", dev < 1e-3, f"(max {dev:.5f} m)")
    old = np.hypot(X - SB["x"], Z - SB["z"]) <= SB["plateau_inner"]
    mean = lv["terrain"]["mean"]
    check(f"lift {lift:g}: the blank map's ground is the plateau height + lift", abs(mean - (server.plateau_height(b) + lift)) < 1e-9, mean)
    check(f"lift {lift:g}: nothing restored at the old place (the plain ground there)", float(np.abs(pre[old] - mean).max()) < 0.01,
          f"(max {float(np.abs(pre[old] - mean).max()):.3f} m from {mean} m)")

# ---------------------------------------------------------------- 3. builds
print("builds: the base as shipped")
PILE_FRONT = pile(SP["x"], SP["z"] + 7.0, 2.5, 150)


def build_dir(name, doc, pour, sculpt=None):
    lv = ROOT / name
    lv.mkdir()
    (lv / "level.json").write_text(json.dumps(doc), encoding="utf-8")
    (lv / "sculpt.f32").write_bytes((zero if sculpt is None else sculpt).astype("<f4").tobytes())
    (lv / "pour.f32").write_bytes(pour.astype("<f4").tobytes())
    r = BL.build(lv, ROOT / f"{name}-out", log=lambda *a: None, images=False)
    return r, ROOT / f"{name}-out"


r1, o1 = build_dir("plain", blank, PILE_FRONT)
h1 = {f: sha(o1 / f) for f in (SCENE, ASSETS)}
r2, o2 = build_dir("same", dict(blank, base={"x": SB["x"], "z": SB["z"], "lift": 0.0}), PILE_FRONT)
h2 = {f: sha(o2 / f) for f in (SCENE, ASSETS)}
check("both build", r1["ok"] and r2["ok"], (r1["fails"][:2], r2["fails"][:2]))
check("a level with the base as shipped builds byte-identical to one without the field", h1 == h2)
check("its report: the base not moved, the start as shipped", r2["stats"]["base"]["changed"] is False
      and r2["stats"]["base"]["built"] == r2["stats"]["base"]["shipped"], r2["stats"]["base"])
for o in (o1, o2):
    needs.remove(o)


def read_built(out):
    """Tile heights (and geometry) and baked piece positions and boxes of a build; the readers closed after."""
    g = Game(str(paths.game_data_dir()), str(out))
    try:
        core = g.core()
        Hw = core.world_heights().astype(np.float64)
        geo = (float(core.origin[0]), float(core.origin[2]), float(core.scale[0]))
        from baked_layers import BakedLayers
        from crane_rules import cls_of
        from scrap import rot_rows
        ba = next(o for o in g.files[ASSETS].objects.values() if o.type.name == "MonoBehaviour" and cls_of(o) == "BakedWorldAsset")
        bl = BakedLayers(g, ba)
        pos = np.concatenate([L.rec["pos"] for L in bl.layers]).astype(np.float64)
        rot = rot_rows(np.concatenate([L.rec["rot"] for L in bl.layers]).astype(np.float64))
        half = np.concatenate([L.rec["half"] for L in bl.layers]).astype(np.float64)
        return Hw, geo, pos, rot, half
    finally:
        core = None
        g.close()


g0 = Game(str(paths.game_data_dir()), str(paths.pristine_dir()))
try:
    c0 = g0.core()
    H_ship = c0.world_heights().astype(np.float64)
    BOXES = BL.base_structure_boxes(g0)
finally:
    c0 = None
    g0.close()
S_ship = BM.Scene((paths.pristine_dir() / SCENE).read_bytes())
WANT = {n: S_ship.world_pos(S_ship.one(n)) for n in (BM.ROOT,) + BM.OUTSIDE}
del S_ship


def moved_build(name, lift, pour):
    """A blank map with the base moved by (DX, DZ) and lifted, made through the server's routes and built by them."""
    rq = client.post("/api/levels", json={"name": name, "blank": True, "base": {"x": NEW[0], "z": NEW[1], "lift": lift}})
    check(f"{name}: the blank map with a base is made", rq.status_code == 200 and rq.get_json().get("base") == {"x": NEW[0], "z": NEW[1], "lift": lift},
          rq.get_json().get("base") if rq.status_code == 200 else rq.get_data(as_text=True)[:200])
    client.put(f"/api/levels/{name}/grid/pour", data=pour.astype("<f4").tobytes(), content_type="application/octet-stream")
    rb = client.post(f"/api/levels/{name}/build")
    j = rb.get_json()
    check(f"{name}: builds and passes every check", rb.status_code == 200 and j["built"] and not j["fails"], (j or {}).get("fails"))
    st = json.loads((LEVELS / name / "build" / "stats.json").read_text(encoding="utf-8"))
    moved_n = int((st.get("settle") or {}).get("moved_pieces") or 0)
    if not PH.available():
        print(f"  skip  {name}: the physics (MuJoCo is not installed or would not load: {PH.IMPORT_ERROR})")
    elif moved_n:                                        # then the physics has to have run (a failure is only a warning)
        ph_ = [w for w in j["warnings"] if w.startswith("physics:")]
        check(f"{name}: the physics ran (no physics warning)", bool(st.get("physics")) and not ph_, ph_[:1])
    sb = st["base"]
    d = np.array([DX, lift, DZ])
    check(f"{name}: the summary and the report say where the base is", j["summary"].get("base") == sb
          and j["report"]["base"] == {"x": NEW[0], "z": NEW[1], "lift": lift, "moved": True, "changed": True}, j["report"].get("base"))
    check(f"{name}: read back ok, the whole base moved", sb["read_back"] == "ok" and sb["transforms_moved"] > 600
          and sb["outside_objects"] == list(BM.OUTSIDE), (sb["read_back"], sb["transforms_moved"], sb["outside_objects"]))
    built = np.array([sb["built"][k] for k in "xyz"])
    check(f"{name}: the base where the level puts it", np.abs(built - (WANT[BM.ROOT] + d)).max() < 1e-3, sb["built"])
    S1 = BM.Scene((LEVELS / name / "build" / SCENE).read_bytes())
    off = max(float(np.abs(S1.world_pos(S1.one(n)) - (WANT[n] + d)).max()) for n in BM.OUTSIDE)
    check(f"{name}: the ending's tower top, the house's lighting volume and the probe box moved with it", off < 1e-3, f"(max {off:.5f} m)")
    del S1
    hs, hb = sb["start_shipped"]["height_above_ground"], sb["start"]["height_above_ground"]
    check(f"{name}: the start stands as high above the ground as shipped", abs(hb - hs) <= 0.02, f"({hb:.3f} m, shipped {hs:.3f} m)")
    check(f"{name}: the start where the base is", abs(sb["start"]["x"] - (SP["x"] + DX)) < 1e-3 and abs(sb["start"]["z"] - (SP["z"] + DZ)) < 1e-3, sb["start"])
    Hw, (ox, oz, tc), pos, rot, half = read_built(LEVELS / name / "build")
    cen = np.array([c for c, _, _ in BOXES])
    gd = np.abs(bilinear(Hw, ox, oz, tc, cen[:, 0] + DX, cen[:, 2] + DZ) - (bilinear(H_ship, ox, oz, tc, cen[:, 0], cen[:, 2]) + lift))
    check(f"{name}: the ground under the base's {len(BOXES)} structure colliders as shipped (+ lift)", gd.max() <= 0.02, f"(max {gd.max():.3f} m)")
    n_ = Hw.shape[0]
    TX, TZ = np.meshgrid(ox + np.arange(n_) * tc, oz + np.arange(n_) * tc)
    inner = np.hypot(TX - NEW[0], TZ - NEW[1]) <= SB["plateau_inner"]
    dp = np.abs(Hw[inner] - (bilinear(H_ship, ox, oz, tc, TX[inner] - DX, TZ[inner] - DZ) + lift))
    check(f"{name}: the plateau on the game's height tile as shipped (+ lift)", np.percentile(dp, 99) <= 0.02 and dp.max() <= 0.1,
          f"(p99 {np.percentile(dp, 99):.3f} m, max {dp.max():.3f} m)")
    return st, pos, rot, half


print("builds: the base moved (+140 m x, -140 m z)")
A_AT = (SP["x"] + DX, SP["z"] + DZ + 7.0)                # on the moved base's floor plates, in front of the start
B_AT = (SP["x"], SP["z"] + 7.0)                          # where the base's floor plates used to be
st, pos, rot, half = moved_build("moved", 0.0, pile(*A_AT, 2.5, 150) + pile(*B_AT, 2.5, 150))
check("moved: all 300 pieces in the level", st["pieces"]["in_build"] == 300 and st["grid_fidelity"]["misplaced_share_5m"] < 0.2,
      (st["pieces"]["in_build"], st["grid_fidelity"]["misplaced_share_5m"]))
check("moved: the pour's obstacles are the moved structure", st["base_structure_obstacles"] == len(BOXES) and st["obstacle_overlap_max_m"] <= 0.05,
      (st["base_structure_obstacles"], st["obstacle_overlap_max_m"]))
if st.get("physics"):                                    # the pieces then came to rest as rigid bodies: on it, not in it
    check("moved: the physics holds the moved structure solid", st["physics"]["into_fixed_boxes_m"]["max"] <= 0.05,
          st["physics"]["into_fixed_boxes_m"])
inside = np.zeros(len(pos), bool)
for c, R, h in BOXES:
    q = (pos - (c + np.array([DX, 0.0, DZ]))) @ R
    inside |= np.all(np.abs(q) <= h, axis=-1)
check("moved: no piece inside the moved structure", not inside.any(), int(inside.sum()))
at_a = int((np.hypot(pos[:, 0] - A_AT[0], pos[:, 2] - A_AT[1]) < 6).sum())
at_b = int((np.hypot(pos[:, 0] - B_AT[0], pos[:, 2] - B_AT[1]) < 6).sum())
check("moved: the pile on the moved base lies there", at_a >= 140, at_a)
check("moved: the pile where the base used to be lies there", at_b >= 140, at_b)
needs.remove(LEVELS / "moved" / "build")

print("builds: the base moved and lowered by 10 m")
st, pos, rot, half = moved_build("lowered", -10.0, np.zeros((N, N), np.float32))
check("lowered: the base 10 m down", abs(st["base"]["built"]["y"] - (WANT[BM.ROOT][1] - 10.0)) < 1e-3, st["base"]["built"])
needs.remove(LEVELS / "lowered" / "build")

print("a base off the map is refused")
rq = client.post("/api/levels", json={"name": "off", "blank": True, "base": OFF["base"]})
check("making a level: refused with the message, nothing written", rq.status_code == 400 and rq.get_json()["error"] == msg_off
      and not (LEVELS / "off").exists(), rq.get_data(as_text=True)[:200])
doc = json.loads((LEVELS / "lowered" / "level.json").read_text(encoding="utf-8"))
rq = client.put("/api/levels/lowered", json=dict(doc, base=OFF["base"]))
check("saving: refused with the message, the saved level unchanged", rq.status_code == 400 and rq.get_json()["error"] == msg_off
      and json.loads((LEVELS / "lowered" / "level.json").read_text(encoding="utf-8"))["base"] == doc["base"])
r_off, _ = build_dir("offmap", dict(blank, base=OFF["base"]), zero)
check("building: refused with the message", not r_off["ok"] and r_off["fails"] == [msg_off], r_off["fails"])

# ---------------------------------------------------------------- 4. server routes
print("server routes")
m = client.get("/api/base/meta").get_json()
check("base data: footprint, ranges and the start's offset", all(k in m["base"] for k in ("footprint_r", "x_range", "z_range", "lift_range", "spawn_offset"))
      and m["base"]["x"] == SB["x"] and m["base"]["footprint_r"] == LIM["footprint_r"], {k: m["base"].get(k) for k in ("footprint_r", "x_range", "lift_range")})
rq = client.put("/api/levels/lowered", json=dict(doc, base={"x": SB["x"], "z": SB["z"], "lift": 0}))
check("saving the shipped position leaves the field out", rq.status_code == 200
      and "base" not in json.loads((LEVELS / "lowered" / "level.json").read_text(encoding="utf-8")))
client.put("/api/levels/lowered", json=doc)
rq = client.post("/api/levels/lowered/clear")
cd = rq.get_json()["doc"]
check("Clear the map keeps the base and its lift", cd.get("base") == doc["base"] and abs(cd["terrain"]["mean"] - (server.plateau_height(b) - 10.0)) < 1e-9,
      (cd.get("base"), cd["terrain"]["mean"]))
bad = client.post("/api/compose", data=zero.tobytes() + json.dumps(dict(doc, base={"x": "east", "z": 0})).encode(), content_type="application/octet-stream")
check("compose: a base that is not numbers is a 400", bad.status_code == 400 and bad.get_json()["error"] == C.BASE_NOT_NUMBERS, bad.status_code)
okc = client.post("/api/compose", data=zero.tobytes() + json.dumps(doc).encode(), content_type="application/octet-stream")
check("compose: the moved level composes as the library does", okc.status_code == 200
      and np.array_equal(np.frombuffer(okc.data, "<f4").reshape(N, N), C.compose_heightmap(doc, sculpt=zero, base=b)))

# ---------------------------------------------------------------- 5. world files
print("world files")
pour0 = np.zeros((N, N), np.float32)
data = W.export_world(doc, zero, pour0, b)
rw = W.read_world(data, b, {})
check("a moved base: format 2, read back with the base", rw["format"] == 2 and rw["level"].get("base") == doc["base"], rw["level"].get("base"))
plain = server.shipped_document("plain")
d1 = W.export_world(plain, zero, b.grid("scrap.f32"), b)
r1w = W.read_world(d1, b, {})
check("a level without it: format 1, read back without it", r1w["format"] == 1 and "base" not in r1w["level"])
check("the import window's counts say how far the base moved", rw["counts"].get("base") == {"moved": True, "lifted": True,
      "dx": round(DX, 2), "dz": round(DZ, 2), "distance_m": round(float(np.hypot(DX, DZ)), 1), "lift": -10.0}
      and r1w["counts"].get("base", "missing") is None, (rw["counts"].get("base"), r1w["counts"].get("base", "missing")))
check("world.json's own counts leave it out (older editors read them)", "base" not in json.loads(zipfile.ZipFile(io.BytesIO(data)).read("world.json"))["counts"])
d1s = W.export_world(dict(plain, base={"x": SB["x"], "z": SB["z"], "lift": 0}), zero, b.grid("scrap.f32"), b)
check("a level with the base as shipped: format 1, the field left out", W.read_world(d1s, b, {})["format"] == 1
      and "base" not in W.read_world(d1s, b, {})["level"])


def rezip(data, edit_level, fmt=None):
    zin = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in zin.infolist():
            b_ = zin.read(info.filename)
            if info.filename == "level.json":
                lvd = json.loads(b_)
                edit_level(lvd)
                b_ = json.dumps(lvd).encode()
            elif info.filename == "world.json" and fmt is not None:
                w = json.loads(b_); w["format"] = fmt; b_ = json.dumps(w).encode()
            z.writestr(info.filename, b_)
    return out.getvalue()


def refused(data):
    try:
        W.read_world(data, b, {})
    except W.WorldError as e:
        return str(e)
    return None


m1 = refused(rezip(d1, lambda lv_: lv_.update(base={"x": NEW[0], "z": NEW[1]})))
check("format 1 cannot carry a moved base", m1 is not None and "format 2" in m1, m1)
m2 = refused(rezip(data, lambda lv_: lv_.update(base=OFF["base"])))
check("a world file with a base off the map is not imported, with the message", m2 == msg_off, m2)
m3 = refused(rezip(data, lambda lv_: lv_["base"].update(turn=90)))
check("unknown base fields are refused", m3 is not None and "unknown fields" in m3, m3)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
