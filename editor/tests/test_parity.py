# SPDX-License-Identifier: GPL-3.0-or-later
"""Editor and build agree on the terrain: buildings moved, turned and padded on generated terrain, built with
tools/build_level.py, and the heights written compared with the editor's composed terrain (compose.py, also served
to the browser by /api/compose) at every 1 m cell centre.

Reads the game files from the pristine backup (read only) and levels/examples/six-cranes.scrapworld; writes only to a temporary
folder. Never touches the game install. Takes about a minute per foundation mode.

Run: python -I editor/tests/test_parity.py [--quick]      (--quick: the default foundation mode only)
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402
require("test_parity", base=True, pristine=True, examples=("six-cranes.scrapworld",))

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
sys.path.insert(0, str(EDITOR))
sys.path.insert(0, str(REPO / "tools"))
import compose as C  # noqa: E402
import build_level as BL  # noqa: E402
import server  # noqa: E402
import paths  # noqa: E402
needs.ignore_real_game()                         # the real game may be running on this machine
from foundations import bilinear  # noqa: E402
from ss import Game  # noqa: E402

ROOT = needs.temp_root("scrapedit-parity-test-")
MODES = ["original"] if "--quick" in sys.argv else ["original", "surface", "conform"]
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
example = needs.on_current_game(worldfile.read_world((REPO / "levels" / "examples" / "six-cranes.scrapworld").read_bytes(), base, {}))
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


client = server.app.test_client()
for mode in MODES:
    print(f"foundation {mode}")
    lv = ROOT / f"lv-{mode}"
    lv.mkdir()
    d = json.loads(json.dumps(doc))
    d["settings"]["foundation"] = mode
    (lv / "level.json").write_text(json.dumps(d, indent=1), encoding="utf-8")
    sculpt.astype("<f4").tofile(lv / "sculpt.f32")
    pour.astype("<f4").tofile(lv / "pour.f32")
    r = BL.build(lv, ROOT / f"out-{mode}", log=lambda *a: None, images=False)
    st = r["stats"]
    p = st.get("parity") or {}
    check("build passes its checks", r["ok"], r["fails"])
    check("buildings were placed with foundations", st["buildings"]["placed_with_foundation"] > 0 and st["buildings"]["moved"] >= 5,
          f"({st['buildings']['placed_with_foundation']} placed, {st['buildings']['moved']} moved)")
    check("parity: written heights within 0.05 m of the editor's terrain", p.get("max_m", 99) <= 0.05,
          f"(max {p.get('max_m', float('nan')):.4f} m, mean {p.get('mean_m', float('nan')):.4f} m)")
    # the browser gets the same terrain from the server
    resp = client.post("/api/compose", data=np.ascontiguousarray(sculpt, "<f4").tobytes() + json.dumps(d).encode(), content_type="application/octet-stream")
    E_api = np.frombuffer(resp.data, "<f4").reshape(600, 600)
    E_lib = C.compose_heightmap(d, sculpt=sculpt, base=base)
    check("/api/compose serves the same terrain", resp.status_code == 200 and np.array_equal(E_api, E_lib))
    # negative control: the editor's terrain without foundations (as before) does not match the build
    X, Z = np.meshgrid(base.xc, base.zc)
    Hs = written_heights(ROOT / f"out-{mode}", X, Z)
    check("written file read back agrees too", np.abs(Hs - E_lib).max() <= 0.05, f"(max {np.abs(Hs - E_lib).max():.4f} m)")
    d2 = json.loads(json.dumps(d)); d2["objects"].pop(PARKED)        # the same level without that one move
    dev = float(np.abs(E_lib - C.compose_heightmap(d2, sculpt=sculpt, base=base))[INNER].max())
    check("a building moved just outside the base plateau leaves the plateau as it is", dev <= 0.01, f"(max {dev:.4f} m inside {B0['plateau_inner']:.0f} m)")
    E_old = C.compose_heightmap(d, sculpt=sculpt, base=base, foundations=False)
    check("control: terrain without foundations would differ (the old editor)", np.abs(Hs - E_old).max() > 1.0, f"(max {np.abs(Hs - E_old).max():.1f} m)")

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
