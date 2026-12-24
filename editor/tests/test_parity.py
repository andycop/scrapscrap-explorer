# SPDX-License-Identifier: GPL-3.0-or-later
"""Editor and build agree on the terrain: the heights tools/build_level.py writes compared with the editor's composed
terrain (compose.py, also served to the browser by /api/compose) at every 1 m cell centre.

  page       the page's own composition (static/js/compose.js, run by Node when it is installed) against compose.py:
             the base as shipped, moved by whole metres and lowered, and moved by fractions of a metre and raised with
             a building's pad on the plateau's rim, at the corner of its allowed range, and raised where it is (level
             "base"). No build.
  composed   seven-cranes on generated terrain with buildings moved, turned and padded, all 83 of them placed, with the
             foundations "original", "surface" and "conform": what /api/compose serves, and the base plateau beside a
             building moved next to it. No build.
  built      two small levels, the same but for the foundation, "rest" and "conform": a cleared map on generated
             terrain with ten buildings put back (moved, turned, padded, beside the base plateau, left in place), a
             sculpted hill and a road. No scrap, physics or settle: only the ground and the buildings matter here. The
             builder's own check that "rest" seats each building where foundations.rest_seat puts it runs on the first.

The builder reports the same comparison for every build (stats "parity"): test_stress and test_examples_new check it on
whole maps with "original" and "surface".

Reads the game files from the pristine backup (read only) and levels/examples/seven-cranes.scrapworld; writes only to a
temporary folder. Never touches the game install. About a minute and a half.

Run: python -I editor/tests/test_parity.py [--quick]      (--quick: builds the "rest" level only)
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402
require("test_parity", base=True, pristine=True, examples=("seven-cranes.scrapworld",))

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
sys.path.insert(0, str(EDITOR))
sys.path.insert(0, str(REPO / "tools"))
import compose as C  # noqa: E402
import build_level as BL  # noqa: E402
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)
import paths  # noqa: E402
needs.ignore_real_game()                         # the real game may be running on this machine
from foundations import bilinear  # noqa: E402
from ss import Game  # noqa: E402

ROOT = needs.temp_root("scrapedit-parity-test-")
COMPOSED = ("original", "surface", "conform")
BUILT = ("rest",) if "--quick" in sys.argv else ("rest", "conform")
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name} {detail}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


base = C.load_base()
import worldfile  # noqa: E402
example = needs.on_current_game(worldfile.read_world((REPO / "levels" / "examples" / "seven-cranes.scrapworld").read_bytes(), base, {}))
doc, sculpt, pour = example["level"], example["sculpt"], example["pour"]
doc["terrain"] = dict(doc.get("terrain") or {}, mode="generated", seed=4242)
blds = [o for o in base.meta["objects"] if o["kind"] == "building"]
for k, dx, dz, dyaw in ((0, 12, -8, 30), (5, -10, 6, -45), (11, 0, 15, 90), (20, 7, 7, 0), (33, -14, 0, 170)):
    o = blds[k]
    doc["objects"][o["id"]] = {"x": o["x"] + dx, "z": o["z"] + dz, "yaw": o["yaw"] + dyaw}
o = blds[40]
doc["objects"][o["id"]] = {"x": o["x"], "z": o["z"], "yaw": o["yaw"], "pad": {"enabled": True, "margin": 2, "feather": 6, "height": None}}
# a building moved as close to the base as the editor allows without a warning (outside the plateau, 44 m): its
# foundation leaves the base plateau as it is
B0 = base.meta["base"]
o = max(blds[45:60], key=lambda q: q["hx"] * q["hz"])
PARKED = o["id"]
doc["objects"][PARKED] = {"x": B0["x"] + B0["plateau_outer"] + float(np.hypot(o["hx"], o["hz"])), "z": B0["z"], "yaw": o["yaw"]}
XC, ZC = np.meshgrid(base.xc, base.zc)
INNER = np.hypot(XC - B0["x"], ZC - B0["z"]) < B0["plateau_inner"]

def written_heights(out, X, Z):
    """The heights in the built files at X, Z. The game file readers are closed before it returns (Windows cannot
    remove a folder with an open file)."""
    g = Game(str(paths.game_data_dir()), str(out))
    try:
        core = g.core()
        Hw = core.world_heights().astype(np.float64)
        return bilinear(Hw, float(core.origin[0]), float(core.origin[2]), float(core.scale[0]), X, Z)
    finally:
        core = None
        g.close()


client = localclient.client(server.app)


def page_compose(level, sculpt_, terrain_f32):
    """The page's own composition (static/js/compose.js composeHeightmap, run by Node) of a level, or None when Node
    is not on this machine."""
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        return None
    work = ROOT / "page-compose"
    work.mkdir(exist_ok=True)
    shutil.copyfile(EDITOR / "static" / "js" / "compose.js", work / "compose.mjs")   # an ES module, whatever Node's default
    (work / "meta.json").write_text(json.dumps(base.meta), encoding="utf-8")
    (work / "level.json").write_text(json.dumps(level), encoding="utf-8")
    base.H0.astype("<f4").tofile(work / "H0.f32")
    np.asarray(terrain_f32, "<f4").tofile(work / "terrain.f32")
    np.asarray(sculpt_, "<f4").tofile(work / "sculpt.f32")
    (work / "run.mjs").write_text("""
import { readFileSync, writeFileSync } from "node:fs";
import { composeHeightmap, makeScratch, N } from "./compose.mjs";
const dir = process.argv[2], f32 = (n) => { const b = readFileSync(`${dir}/${n}`); return new Float32Array(b.buffer, b.byteOffset, N * N); };
const base = { meta: JSON.parse(readFileSync(`${dir}/meta.json`, "utf8")), H0: f32("H0.f32") };
const out = new Float32Array(N * N);
composeHeightmap({ base, terrain: f32("terrain.f32"), sculpt: f32("sculpt.f32"), level: JSON.parse(readFileSync(`${dir}/level.json`, "utf8")),
                   out, scratch: makeScratch() });
writeFileSync(`${dir}/H.f32`, Buffer.from(out.buffer));
""", encoding="utf-8")
    p = subprocess.run([node, str(work / "run.mjs"), str(work)], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"compose.js under Node: {p.stderr.strip()[-400:]}")
    return np.fromfile(work / "H.f32", "<f4").reshape(600, 600)


# the page's composition (compose.js) against compose.py, the base as shipped, moved by whole metres and lowered, and
# moved by a fraction of a metre and raised, with a building's pad reaching into the moved plateau's rim
print("the page's terrain (compose.js) matches compose.py")
SHIP = base.meta["base"]
FRAC = (SHIP["x"] + 37.3, SHIP["z"] - 61.7)
padded = max(blds[60:80], key=lambda q: q["hx"] * q["hz"])
cases = (("the base as shipped", None, None),
         ("the base moved by whole metres (+140, -140) and lowered 10 m", {"x": SHIP["x"] + 140, "z": SHIP["z"] - 140, "lift": -10.0}, None),
         ("the base moved by fractions (+37.3, -61.7) and raised 4.25 m, a pad on its rim", {"x": FRAC[0], "z": FRAC[1], "lift": 4.25},
          {"x": FRAC[0] + B0["plateau_inner"] + float(np.hypot(padded["hx"], padded["hz"])), "z": FRAC[1], "yaw": padded["yaw"] + 20,
           "pad": {"enabled": True, "margin": 2, "feather": 6, "height": None}}),
         ("the base at the corner of its allowed range (east, south)", {"x": C.base_limits(base)["x_range"][1], "z": C.base_limits(base)["z_range"][0],
                                                                         "lift": 0.0}, None),
         ("the base where it is, raised 3 m (lift only)", {"x": SHIP["x"], "z": SHIP["z"], "lift": 3.0}, None))
for label, bpos, pad_place in cases:
    lvl = json.loads(json.dumps(doc))
    if bpos is not None:
        lvl["base"] = bpos
    if pad_place is not None:
        lvl["objects"][padded["id"]] = pad_place
    terr = C.generated_terrain(C.terrain_params(lvl), base).astype("<f4")      # the page gets stage 1 as float32
    H_js = page_compose(lvl, sculpt, terr)
    if H_js is None:
        print(f"  skip  {label}: Node is not installed")
        continue
    H_py = C.compose_heightmap(lvl, sculpt=sculpt, base=base, foundations=False)
    dev = float(np.abs(H_js.astype(np.float64) - H_py).max())
    k = int(np.argmax(np.abs(H_js.astype(np.float64) - H_py)))
    check(f"{label}: compose.js within 1 mm of compose.py", dev <= 1e-3,
          f"(max {dev * 1000:.3f} mm at x {base.xc[k % 600]:.1f}, z {base.zc[k // 600]:.1f})")
    if bpos is not None:
        bp_ = C.base_place(lvl, base)
        near = np.hypot(XC - bp_.x, ZC - bp_.z) < B0["plateau_outer"]
        moved_by = float(np.abs(H_py[near] - C.compose_heightmap(doc, sculpt=sculpt, base=base, foundations=False)[near]).max())
        check(f"{label}: the plateau did move there (control)", moved_by > 1.0, f"(up to {moved_by:.1f} m)")

print("the composed terrain, seven-cranes with every building placed (no build)")
for mode in COMPOSED:
    d = json.loads(json.dumps(doc))
    d["settings"]["foundation"] = mode
    # the browser gets the same terrain from the server
    resp = client.post("/api/compose", data=np.ascontiguousarray(sculpt, "<f4").tobytes() + json.dumps(d).encode(), content_type="application/octet-stream")
    E_api = np.frombuffer(resp.data, "<f4").reshape(600, 600)
    E_lib = C.compose_heightmap(d, sculpt=sculpt, base=base)
    check(f"{mode}: /api/compose serves the same terrain", resp.status_code == 200 and np.array_equal(E_api, E_lib))
    d2 = json.loads(json.dumps(d)); d2["objects"].pop(PARKED)        # the same level without that one move
    dev = float(np.abs(E_lib - C.compose_heightmap(d2, sculpt=sculpt, base=base))[INNER].max())
    check(f"{mode}: a building moved just outside the base plateau leaves the plateau as it is", dev <= 0.01,
          f"(max {dev:.4f} m inside {B0['plateau_inner']:.0f} m)")

# ---------------------------------------------------------------- the two small levels, built
MOVED = [blds[k]["id"] for k in (0, 5, 11, 20, 33)] + [PARKED]      # where doc, above, has them
PADDED = blds[40]["id"]
LEFT = [blds[k]["id"] for k in (16, 44, 51)]                         # where the map has them
PLACED = MOVED + [PADDED] + LEFT


def small_level(mode):
    """(level, sculpt): the cleared map on generated terrain with the buildings PLACED put back, one road past three of
    them and a 5 m hill under the edge of a moved one."""
    lv = server.clear_document(server.shipped_document(f"parity-{mode}"), base)
    lv["settings"]["foundation"] = mode
    lv["terrain"] = dict(C.TERRAIN_DEFAULTS, mode="generated", seed=4242)      # not the clean map's plain ground
    for oid in PLACED:
        lv["objects"][oid].pop("unplaced")
    for oid in MOVED + [PADDED]:
        lv["objects"][oid].update(doc["objects"][oid])
    lv["roads"] = [dict(C.ROAD_DEFAULTS, id="r0", points=[[-140.0, -30.0], [-95.0, -20.0], [-70.0, 25.0], [-35.0, 45.0]])]
    hill = lv["objects"][blds[5]["id"]]
    return lv, 5.0 * np.exp(-((XC - hill["x"] - 8) ** 2 + (ZC - hill["z"]) ** 2) / (2 * 10.0 ** 2))


rest_seat, seated = BL.FN.rest_seat, []


def seat_seen(pl, B, b, s=None):
    """foundations.rest_seat, keeping which buildings the builder asked it about."""
    seated.append(B.ids[b])
    return rest_seat(pl, B, b, s)


BL.FN.rest_seat = seat_seen
for mode in BUILT:
    print(f"a small level, built: foundation {mode}")
    d, hill = small_level(mode)
    lv, out = ROOT / f"lv-{mode}", ROOT / f"out-{mode}"
    lv.mkdir()
    (lv / "level.json").write_text(json.dumps(d, indent=1), encoding="utf-8")
    hill.astype("<f4").tofile(lv / "sculpt.f32")
    np.zeros((C.N, C.N), "<f4").tofile(lv / "pour.f32")
    seated.clear()
    # no physics and no settle: no scrap here, and test_physics and test_floating test them
    r = BL.build(lv, out, log=lambda *a: None, images=False, physics=False, settle=False)
    st = r["stats"]
    p, bd = st.get("parity") or {}, st.get("buildings") or {}
    check("build passes its checks", r["ok"], r["fails"])
    check(f"the {len(PLACED)} buildings were placed with foundations, {len(MOVED)} of them moved",
          st.get("foundation") == mode and bd.get("placed_with_foundation") == len(PLACED) and bd.get("moved") == len(MOVED),
          f"({bd.get('placed_with_foundation')} placed, {bd.get('moved')} moved)")
    if mode == "rest":                                   # a building seated elsewhere fails the build (r["fails"], above)
        check("the builder checked the seat of each of them against foundations.rest_seat", sorted(seated) == sorted(PLACED),
              f"({len(seated)} checked)")
    check("parity: written heights within 0.05 m of the editor's terrain", p.get("max_m", 99) <= 0.05,
          f"(max {p.get('max_m', float('nan')):.4f} m, mean {p.get('mean_m', float('nan')):.4f} m)")
    E_lib = C.compose_heightmap(d, sculpt=hill.astype("<f4"), base=base)
    if r["ok"]:
        dev = float(np.abs(written_heights(out, XC, ZC) - E_lib).max())
        check("written file read back agrees too", dev <= 0.05, f"(max {dev:.4f} m)")
    else:
        check("written file read back agrees too", False, "(no build to read)")
    # negative controls, on the composed ground: a build that left these out would not match
    plain = json.loads(json.dumps(d)); plain["roads"] = []; plain["objects"][PADDED].pop("pad")
    for what, other in (("the road, the pad and the hill", C.compose_heightmap(plain, sculpt=np.zeros_like(hill), base=base)),
                        ("foundations", C.compose_heightmap(d, sculpt=hill.astype("<f4"), base=base, foundations=False))):
        if mode == "rest" and what == "foundations":     # "rest" shapes no ground: there is nothing to leave out
            continue
        dev = float(np.abs(E_lib - other).max())
        check(f"control: terrain without {what} would differ", dev > 1.0, f"(max {dev:.1f} m)")
    if out.exists():                                     # about 0.9 GB: not kept beside the next one
        needs.remove(out)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
