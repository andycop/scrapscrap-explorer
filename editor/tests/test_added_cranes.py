# SPDX-License-Identifier: GPL-3.0-or-later
"""Adding cranes by cloning (tools/crane_place.add_cranes): several clones of one source crane, mixed sources, and
many cranes, each checked by re-reading the written level2 (crane_place.verify_added: object counts, links, PPtrs,
unique scene paths and save ids, positions read back).

Reads the pristine backup and the game's globalgamemanagers.assets and code (read only); writes only to a temporary
folder. Run: python -I editor/tests/test_added_cranes.py
"""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
require("test_added_cranes", base=False, pristine=True)

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
sys.path[:0] = [str(EDITOR), str(REPO / "tools")]
import numpy as np  # noqa: E402
import paths  # noqa: E402
import crane_place as CP  # noqa: E402
from ss import yaw_quat  # noqa: E402

ROOT = Path(tempfile.mkdtemp(prefix="scrapedit-cranes-test-"))
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


SRC = ["Level/Cranes/Machine_Crane", "Level/Cranes/Machine_Crane (1)", "Level/Cranes/Machine_Crane (2)"]
data, pristine = paths.game_data_dir(), paths.pristine_dir()
ground = lambda x, z: -20.0 + 0.01 * x  # noqa: E731


def specs(sources):
    out = []
    for k, src in enumerate(sources):
        rx, rz, yaw = -150.0 + 40.0 * k, 120.0 - 25.0 * (k % 3), 15.0 * k
        d = CP.crane_rules.yaw_rotate((0.0, 34.0), yaw)
        pc = CP.placement((rx, rz), yaw, (rx + d[0], rz + d[1]), ground, -0.34, -0.04)
        out.append(dict(source=src, name=f"Machine_Crane ({3 + k})", save_id=f"{0xabc000 + k:032x}", root=pc["root"],
                        quat=yaw_quat(yaw), pad_local=pc["pad_local"], pad_world=pc["pad"]))
    return out


for label, sources in (("3 from the same source", [SRC[0]] * 3),
                       ("2 sources mixed", [SRC[0], SRC[1], SRC[0], SRC[1]]),
                       ("8 cranes from all sources", [SRC[k % 3] for k in range(8)])):
    print(label)
    out = ROOT / label.replace(" ", "-")
    out.mkdir()
    try:
        raw, results = CP.add_cranes(pristine, data, specs(sources))
    except Exception as e:  # noqa: BLE001
        check(f"{label}: cloned", False, f"{type(e).__name__}: {e}")
        continue
    (out / "level2").write_bytes(raw)
    fails, notes = CP.verify_added(pristine, out, data, results)
    check(f"{label}: every verification passed ({len(notes)} checks)", not fails, fails[:4])
    _, S = CP.scene_env(data, out)
    rows = CP.geometry_rows(S, ground)
    names = [r["name"] for r in rows]
    want = ["Machine_Crane", "Machine_Crane (1)", "Machine_Crane (2)"] + [f"Machine_Crane ({3 + k})" for k in range(len(sources))]
    check(f"{label}: {len(want)} cranes under Level/Cranes with unique names", names == want, names)
    sids = [o.read_typetree()["_saveId"] for o in S.objects.values() if o.type.name == "MonoBehaviour" and CP.cls_of(o) == "CraneView"]
    check(f"{label}: {len(want)} unique save ids", len(sids) == len(want) and len(set(sids)) == len(sids), sids)
    check(f"{label}: original cranes untouched", all(np.allclose(r["tower"], r0["tower"]) for r, r0 in
                                                     zip(rows[:3], CP.geometry_rows(CP.scene_env(data, pristine)[1], ground))))

print("prices: clones with and without a price, shipped cranes repriced in place")
sp = specs([SRC[0], SRC[0], SRC[1]])
sp[0]["cost"] = (0, 0); sp[1]["cost"] = (9999, 99)                 # sp[2] keeps its source's price
out = ROOT / "priced"
out.mkdir()
raw, results = CP.add_cranes(pristine, data, sp)
(out / "level2").write_bytes(raw)
fails, notes = CP.verify_added(pristine, out, data, results)
check("priced clones: every verification passed, prices read back", not fails and any("price read back" in n for n in notes), fails[:4])
rows = {r["name"]: (r["power_cost"], r["ram_cost"]) for r in CP.geometry_rows(CP.scene_env(data, out)[1], ground)}
check("priced clones: crane table shows each price", rows == {"Machine_Crane": (7, 1), "Machine_Crane (1)": (7, 1), "Machine_Crane (2)": (7, 1),
      "Machine_Crane (3)": (0, 0), "Machine_Crane (4)": (9999, 99), "Machine_Crane (5)": (7, 1)}, rows)
check("read_prices: shipped prices", CP.read_prices(pristine, data, SRC) == {s_: (7, 1) for s_ in SRC})
pb = CP.priced_bytes(pristine, data, {SRC[2]: (123, 4)})
_, S0 = CP.scene_env(data, pristine)
pid = next(iter(pb))
old = S0.objects[pid].get_raw_data()
check("priced_bytes: one CraneView, same size, at most 8 bytes differ", len(pb) == 1 and len(pb[pid]) == len(old)
      and sum(x != y for x, y in zip(old, pb[pid])) <= 8 and CP.cls_of(S0.objects[pid]) == "CraneView")
try:
    CP.priced_bytes(pristine, data, {SRC[0]: (10000, 1)})
    check("priced_bytes: out-of-range power refused", False)
except ValueError as e:
    check("priced_bytes: out-of-range power refused", True, str(e))

print("prices in the level schema")
import compose  # noqa: E402
import worldfile as W  # noqa: E402
base = compose.load_base()
if True:
    def lvl(cost, oid="crane:Machine_Crane"):
        return {"format": W.FORMAT, "name": "t", "settings": {"foundation": "original"}, "terrain": dict(compose.TERRAIN_DEFAULTS),
                "roads": [], "objects": {oid: {"cost": cost}}, "pour": {"file": "pour.f32"}}
    try:
        got = W.check_level(lvl({"power": 12, "ram": 3.0}), base)["objects"]["crane:Machine_Crane"]["cost"]
        check("schema: price accepted, whole floats made int", got == {"power": 12, "ram": 3} and isinstance(got["ram"], int), got)
    except W.WorldError as e:
        check("schema: price accepted", False, str(e))
    for bad, why in (({"power": 10000, "ram": 1}, "out of range"), ({"power": 5, "ram": 100}, "out of range"),
                     ({"power": 1.5, "ram": 1}, "whole number"), ({"power": 5}, "ram"), ({"power": True, "ram": 1}, "number"),
                     ({"power": 5, "ram": 1, "x": 2}, "")):
        try:
            W.check_level(lvl(bad), base)
            check(f"schema: {bad} refused", False)
        except W.WorldError as e:
            check(f"schema: {bad} refused", why in str(e), str(e))
    try:
        W.check_level(lvl({"power": 1, "ram": 1}, next(o for o in base.objects if o.startswith("puzzle:"))), base)
        check("schema: price on a non-crane refused", False)
    except W.WorldError as e:
        check("schema: price on a non-crane refused", True, str(e))

print("bad specs are refused before anything is cloned")
sp = specs([SRC[0], SRC[0]])
sp[1]["name"] = sp[0]["name"]
try:
    CP.add_cranes(pristine, data, sp)
    check("duplicate names refused", False)
except ValueError as e:
    check("duplicate names refused", "different names" in str(e), str(e))
sp = specs(["Level/Cranes/Nope"])
try:
    CP.add_cranes(pristine, data, sp)
    check("unknown source refused", False)
except ValueError as e:
    check("unknown source refused", "source crane" in str(e), str(e))

shutil.rmtree(ROOT, ignore_errors=True)
print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
