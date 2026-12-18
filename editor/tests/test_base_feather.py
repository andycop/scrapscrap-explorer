# SPDX-License-Identifier: GPL-3.0-or-later
"""The base's Feather: the width of the band over which the base's flat ground blends into the level's (level.json
base "feather"; editor/compose.py base_place, base_outer, BASE_FEATHER_RANGE; static/js/compose.js baseOuter mirrors
it). The setting and its range are the editor's own choice, not a rule of the game.

On a made-up base and grounds:
  not set           a level without the value, and one that gives the base data's own width (18 m), compose to the
                    same ground as before, to the bit, with every foundation; nothing is stored for it
  a narrower blend  with 6 m the ground from 32 m out is the level's own, the plateau is untouched, and between the
                    two the ground lies between the plateau's and the level's
  a wider blend     with 40 m the blend reaches 66 m
  what is refused   a feather that is not a number, or outside 2 to 40 m, with a reason in plain words
  the stored value  kept with a base that is where the game has it; left out when it is the base data's own
  everything else   the fine relief's weight (replace_weight) and the pads of the foundation "rest" follow it: a pad
                    in the band is level in the final ground at several widths
  world files       the scrapworld package's level check takes the value in its range, in world file format 2 or later
  the page          compose.js holds the same range and, where Node is installed, composes the same ground

Needs nothing from the game. Run: python -I editor/tests/test_base_feather.py
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np

EDITOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EDITOR))
import compose as C  # noqa: E402
import worldfile as W  # noqa: E402
import scrapworld.core as F  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


N, X0, Z0 = C.N, -300.0, -280.0
xc, zc = X0 + np.arange(N) + 0.5, Z0 + np.arange(N) + 0.5
X, Z = np.meshgrid(xc, zc)
BX, BZ = -40.0, 10.0
HUT = {"id": "building:L1:1", "kind": "building", "name": "Hut", "x": 150.0, "z": 150.0, "yaw": 10.0, "hx": 4.0, "hz": 3.0}
CRANE = {"id": "crane:A", "kind": "crane", "name": "Crane", "x": 200.0, "z": -150.0, "yaw": 25.0}


def make_base(H0):
    objs = [CRANE, HUT]
    meta = {"grid": {"x0": X0, "z0": Z0, "nx": N, "nz": N, "cell": 1.0}, "objects": objs, "height_storable": [-140.0, 559.0],
            "base": {"x": BX, "z": BZ, "y": 0.0, "radius": 20.0, "plateau_inner": 26.0, "plateau_outer": 44.0}}
    return SimpleNamespace(meta=meta, objects={o["id"]: o for o in objs}, x0=X0, z0=Z0, xc=xc, zc=zc, H0=np.asarray(H0, np.float64))


def level(mode=None, feather="unset", objects=None, base_field=None, **kw):
    d = {"settings": {"foundation": mode} if mode else {}, "objects": objects or {}, "roads": []}
    if base_field is not None:
        d["base"] = base_field
    elif feather != "unset":
        d["base"] = {"x": BX, "z": BZ, "lift": 0.0, "feather": feather}
    d.update(kw)
    return d


def ground(doc, base, sculpt=None, stages=False):
    return C.compose_heightmap(doc, sculpt=sculpt, base=base, stages=stages, foundations=False)


SLOPE = float(np.tan(np.radians(12.0)))
SHIPPED = 3.0 + 0.6 * np.sin(X / 9.0) * np.cos(Z / 7.0)                # the shipped ground (the plateau's is kept)
OWN = 20.0 + SLOPE * (X - BX) + 0.02 * (Z - BZ)                        # the level's own ground: a 12 degree slope
SCULPT = (OWN - SHIPPED).astype(np.float64)
base = make_base(SHIPPED)
DB = np.hypot(X - BX, Z - BZ)
INNER = DB <= 26.0
MODES = ("original", "surface", "conform", "rest", None)
HUT_PAD = {HUT["id"]: {"x": BX + 60.0, "z": BZ - 70.0, "yaw": 10.0, "pad": {"enabled": True}}}

print("not set: as before, to the bit")
check("the base data's own width is 18 m", base.meta["base"]["plateau_outer"] - base.meta["base"]["plateau_inner"] == 18.0)
for mode in MODES:
    a = ground(level(mode, objects=HUT_PAD), base, SCULPT)
    same = [ground(level(mode, f, objects=HUT_PAD), base, SCULPT) for f in (None, 18, 18.0)]
    check(f"\"{mode or 'no setting'}\": no value, an empty value and 18 give the same ground, to the bit", all(np.array_equal(a, b) for b in same))
bp = C.base_place(level(feather=18.0), base)
check("18 is not a feather of the level's own: nothing is stored", bp.feather is None and not bp.stored and bp.doc() is None and C.base_outer(base, bp) == 44.0)
check("a level without a base field: the same", C.base_place({}, base).feather is None and C.base_place({}, base).doc() is None)
check("the blend is there (the test means something)", np.abs(ground(level(), base, SCULPT) - OWN)[(DB > 32) & (DB < 40)].max() > 0.5)

print("a narrower blend: 6 m")
H18 = ground(level(), base, SCULPT)
H6 = ground(level(feather=6.0), base, SCULPT)
free = ground(level(), make_base(SHIPPED + 0.0), SCULPT)                # (the level's own ground is OWN wherever the base does not reach)
check("from 32 m out the ground is the level's own, to the bit", np.array_equal(H6[DB >= 32.0], OWN.astype(np.float32)[DB >= 32.0]) and (DB >= 32.0).sum() > 1000)
check("  where with 18 m it was still blended, out to 44 m", np.abs(H18 - OWN)[(DB >= 32.0) & (DB < 44.0)].max() > 0.5
      and np.array_equal(H18[DB >= 44.0], OWN.astype(np.float32)[DB >= 44.0]))
check("the plateau is the base's own ground, to the bit, at either width", np.array_equal(H6[INNER], H18[INNER])
      and np.abs(H6[INNER] - SHIPPED[INNER]).max() < 1e-5)
band = (DB > 26.0) & (DB < 32.0)
lo, hi = np.minimum(SHIPPED, OWN)[band], np.maximum(SHIPPED, OWN)[band]
check("between 26 and 32 m the ground lies between the plateau's and the level's", (H6[band] >= lo - 1e-4).all() and (H6[band] <= hi + 1e-4).all()
      and np.abs(H6[band] - OWN[band]).max() > 0.5)
check("base_outer follows", C.base_outer(base, C.base_place(level(feather=6.0), base)) == 32.0)

print("a wider blend: 40 m")
H40 = ground(level(feather=40), base, SCULPT)
check("the blend reaches 66 m and no further", np.abs(H40 - OWN)[(DB > 50.0) & (DB < 62.0)].max() > 0.05
      and np.array_equal(H40[DB >= 66.0], OWN.astype(np.float32)[DB >= 66.0]) and np.array_equal(H40[INNER], H18[INNER]))

print("with a moved and raised base")
moved = {"x": BX + 31.0, "z": BZ - 12.0, "lift": 2.5, "feather": 6.0}
Hm = ground(level(base_field=moved), base, SCULPT)
DM = np.hypot(X - moved["x"], Z - moved["z"])
Hm18 = ground(level(base_field={k: v for k, v in moved.items() if k != "feather"}), base, SCULPT)
check("the narrower blend goes with the base", np.array_equal(Hm[DM >= 32.0], OWN.astype(np.float32)[DM >= 32.0]) and np.array_equal(Hm[DM <= 26.0], Hm18[DM <= 26.0])
      and np.abs(Hm18 - OWN)[(DM >= 32.0) & (DM < 44.0)].max() > 0.5)

print("what is refused")
lo_f, hi_f = C.BASE_FEATHER_RANGE
check("the editor's range is 2 to 40 m", (lo_f, hi_f) == (2.0, 40.0))
for bad in (1.9, 0, -3, 40.5, 1e9, "wide", float("nan"), float("inf"), True, [6]):
    check(f"a feather of {bad!r} is refused with the reason", C.base_problem(level(feather=bad), base) == C.BASE_FEATHER_BAD, C.base_problem(level(feather=bad), base))
for good in (2, 2.0, 6.5, 18, 40, None):
    check(f"a feather of {good!r} is taken", C.base_problem(level(feather=good), base) is None, C.base_problem(level(feather=good), base))
check("the reason says what is allowed, as the editor's own limits", "from 2 to 40 m" in C.BASE_FEATHER_BAD and "editor's own" in C.BASE_FEATHER_BAD, C.BASE_FEATHER_BAD)
check("a base that is not numbers is still refused as before", C.base_problem({"base": {"x": "east", "z": 0, "feather": 6}}, base) == C.BASE_NOT_NUMBERS)

print("the stored value")
bp = C.base_place(level(feather=6), base)
check("kept with a base that is where the game has it (not moved, not changed, stored)", bp.feather == 6.0 and not bp.changed and bp.stored
      and bp.doc() == {"x": BX, "z": BZ, "lift": 0.0, "feather": 6.0}, bp.doc())
check("kept with a moved base", C.base_place(level(base_field=moved), base).doc() == moved)
check("a moved base without one stores no feather", C.base_place(level(base_field={"x": BX + 5, "z": BZ}), base).doc() == {"x": BX + 5, "z": BZ, "lift": 0.0})
check("a level with a feather of its own needs the newer world file format (as a moved base does)", W.base_changed(level(feather=6), base)
      and not W.base_changed(level(feather=18), base) and not W.base_changed(level(), base))

print("what follows it")
gen = dict(mode="generated", seed=3, mean=5.0, broad=0.0, rolling=0.0, detail=0.0, micro=0.0, ridge=0.0, edge_keep=10.0, edge_blend=20.0)
r18 = C.replace_weight(level(terrain=gen), base)
r6 = C.replace_weight(level(feather=6, terrain=gen), base)
mid = (DB >= 32.0) & (DB < 44.0) & (C.edge_distance(base) > 60)
check("the fine relief's weight: all of it is taken out from 32 m with a 6 m feather, part of it with 18 m", np.abs(r6[mid] - 1).max() < 1e-12 and r18[mid].min() < 0.9
      and r6[INNER].max() == 0 and np.array_equal(r18, C.replace_weight(level(feather=18, terrain=gen), base)))
for f in (2.0, 6.0, 18.0, 40.0):
    objs = {HUT["id"]: {"x": BX + 5.0, "z": BZ + 37.0, "yaw": 30.0, "pad": {"enabled": True}}, CRANE["id"]: {"x": BX + 37.0, "z": BZ - 4.0, "yaw": 40.0}}
    H, st = ground(level("rest", f, objects=objs), base, SCULPT, stages=True)
    ok = all(e["level"] and e["final_range_m"] < 1e-4 and e["base_m"] == 0.0 for e in st["pad_checks"]) and len(st["pad_checks"]) == 2
    dh = C.outline_distance(X, Z, BX + 5.0, BZ + 37.0, 30.0, HUT["hx"], HUT["hz"])
    dc = C.outline_distance(X, Z, *C.crane_foot(BX + 37.0, BZ - 4.0, 40.0), 40.0, C.CRANE_FOOT["hx"], C.CRANE_FOOT["hz"])
    check(f"\"rest\", feather {f:g} m: a building's and a crane's pad 28 to 44 m from the centre are level in the final ground",
          ok and np.ptp(H[dh <= 2.0]) < 1e-5 and np.ptp(H[dc <= C.CRANE_PAD["margin"]]) < 1e-5 and DB[(dh <= 2.0) | (dc <= 2.0)].min() > 28.0
          and DB[(dh <= 2.0) | (dc <= 2.0)].max() < 44.5, (st["pad_checks"], np.ptp(H[dh <= 2.0]), np.ptp(H[dc <= 2.0])))
    check("  and the plateau is untouched, to the bit", np.array_equal(H[INNER], H18[INNER]))

print("world files (the scrapworld package's level check)")
check("the package holds the same range", F.BASE_FEATHER_RANGE == C.BASE_FEATHER_RANGE)
doc0 = {"format": 1, "settings": {}, "terrain": {}, "roads": [], "objects": {}, "pour": {}}


def checked(base_field, fmt=3):
    try:
        return F.check_level(dict(doc0, base=base_field), fmt)
    except F.WorldError as e:
        return str(e)


check("a base with a feather is kept by the check", checked({"x": BX, "z": BZ, "lift": 0, "feather": 6}).get("base") == {"x": BX, "z": BZ, "lift": 0.0, "feather": 6.0},
      checked({"x": BX, "z": BZ, "lift": 0, "feather": 6}))
check("a base without one is as before", checked({"x": BX, "z": BZ, "lift": 1.5}) == dict(doc0, base={"x": BX, "z": BZ, "lift": 1.5}) or
      checked({"x": BX, "z": BZ, "lift": 1.5}).get("base") == {"x": BX, "z": BZ, "lift": 1.5})
for bad in (1, 41, "wide", True):
    check(f"a feather of {bad!r} is refused", isinstance(checked({"x": BX, "z": BZ, "feather": bad}), str) and "level base feather" in checked({"x": BX, "z": BZ, "feather": bad}),
          checked({"x": BX, "z": BZ, "feather": bad}))
check("in a format 1 world file it is refused (the format cannot hold it)", checked({"x": BX, "z": BZ, "feather": 6}, 1) ==
      "a base with a feather of its own needs world file format 2", checked({"x": BX, "z": BZ, "feather": 6}, 1))
check("the editor's own check (with the map) drops a feather of the map's own width and keeps another",
      W.MapData(base).base({"x": BX, "z": BZ, "feather": 18}, 2) is None and W.MapData(base).base({"x": BX, "z": BZ, "feather": 7}, 2) == {"x": BX, "z": BZ, "lift": 0.0, "feather": 7.0})

print("the page (static/js)")
js = (EDITOR / "static" / "js" / "compose.js").read_text(encoding="utf-8")
m = re.search(r"BASE_FEATHER_RANGE = \[([\d.]+), ([\d.]+)\]", js)
check("compose.js holds the same range", m is not None and tuple(map(float, m.groups())) == C.BASE_FEATHER_RANGE)
bjs = (EDITOR / "static" / "js" / "base.js").read_text(encoding="utf-8")
check("the base's panel has the Feather field in its Details, with one undo step per change", 'numberField("Feather m"' in bjs and '"Base feather"' in bjs
      and bjs.index('details("object", "Details"') < bjs.index('numberField("Feather m"'))
check("a refused value is said in the panel, in the line under the field", "FEATHER_BAD" in bjs and "Not changed: Feather must be a number from" in bjs)
node = shutil.which("node")
if node:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copyfile(EDITOR / "static" / "js" / "compose.js", work / "compose.mjs")
        (work / "meta.json").write_text(json.dumps(base.meta), encoding="utf-8")
        base.H0.astype("<f4").tofile(work / "H0.f32")
        SCULPT.astype("<f4").tofile(work / "sculpt.f32")
        objs = {HUT["id"]: {"x": BX + 5.0, "z": BZ + 37.0, "yaw": 30.0, "pad": {"enabled": True}}, CRANE["id"]: {"x": BX + 37.0, "z": BZ - 4.0, "yaw": 40.0}}
        cases = {"unset": level("original", objects=objs), "f18": level("original", 18, objects=objs), "f6": level("original", 6, objects=objs),
                 "f40": level(None, 40, objects=objs), "rest-f2": level("rest", 2, objects=objs), "rest-f6": level("rest", 6, objects=objs),
                 "rest-f30": level("rest", 30, objects=objs), "moved-f6": level("rest", objects=objs, base_field=moved)}
        (work / "levels.json").write_text(json.dumps(cases), encoding="utf-8")
        (work / "run.mjs").write_text("""
import { readFileSync, writeFileSync } from "node:fs";
import { composeHeightmap, makeScratch, baseOuter, N } from "./compose.mjs";
const dir = process.argv[2], f32 = (n) => { const b = readFileSync(`${dir}/${n}`); return new Float32Array(b.buffer, b.byteOffset, N * N); };
const base = { meta: JSON.parse(readFileSync(`${dir}/meta.json`, "utf8")), H0: f32("H0.f32") };
const outer = {};
for (const [name, level] of Object.entries(JSON.parse(readFileSync(`${dir}/levels.json`, "utf8")))) {
  const out = new Float32Array(N * N), infl = new Float32Array(N * N);
  composeHeightmap({ base, terrain: f32("H0.f32"), sculpt: f32("sculpt.f32"), level, out, scratch: makeScratch(), infl });
  outer[name] = baseOuter(base.meta.base, level);
  writeFileSync(`${dir}/${name}.f32`, Buffer.from(out.buffer));
  writeFileSync(`${dir}/${name}.infl.f32`, Buffer.from(infl.buffer));
}
writeFileSync(`${dir}/outer.json`, JSON.stringify(outer));
""", encoding="utf-8")
        p = subprocess.run([node, str(work / "run.mjs"), str(work)], capture_output=True, text=True)
        check("compose.js runs under Node", p.returncode == 0, p.stderr.strip()[-400:])
        if p.returncode == 0:
            outer = json.loads((work / "outer.json").read_text(encoding="utf-8"))
            f32 = lambda a: np.asarray(a, np.float32).astype(np.float64)
            b32 = make_base(f32(SHIPPED))
            pages = {}
            for name, doc in cases.items():
                pages[name] = page = np.fromfile(work / f"{name}.f32", "<f4").reshape(N, N)
                mine = C.compose_heightmap(doc, sculpt=f32(SCULPT), base=b32, foundations=False)
                dev = float(np.abs(page - mine).max())
                check(f"{name}: the page's ground is within 1 mm of compose.py's", dev <= 1e-3, dev)
                check(f"{name}: the page has the same outer radius", outer[name] == C.base_outer(b32, C.base_place(doc, b32)), outer[name])
            check("the page's ground without the value and with 18 is the same, to the bit", np.array_equal(pages["unset"], pages["f18"]))
            infl = np.fromfile(work / "f6.infl.f32", "<f4").reshape(N, N)
            hutd = C.outline_distance(X, Z, BX + 5.0, BZ + 37.0, 30.0, HUT["hx"], HUT["hz"])
            check("the ground the page shows as held by the base (for the sculpt brush) ends at 32 m with a 6 m feather",
                  infl[(DB >= 32.0) & (hutd > 9.0)].min() == 1.0 and infl[INNER].max() == 0.0 and infl[(DB > 27) & (DB < 31) & (hutd > 9.0)].max() < 1.0)
else:
    print("  (Node is not installed: the page's composition is not run here)")

print(f"\n{passed} passed, {len(failures)} failed")
if failures:
    print("FAILED: " + "; ".join(failures))
    sys.exit(1)
