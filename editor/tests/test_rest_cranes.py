# SPDX-License-Identifier: GPL-3.0-or-later
"""Crane pads of the experimental foundation "rest" (editor/compose.py CRANE_FOOT, CRANE_PAD, crane_places, crane_foot,
apply_crane_pads; static/js/compose.js mirrors them). Everything here is the editor's own choice, not a rule of the
game; the outline of a crane's foot is measured from the game's files (docs/game-facts.md F-192).

On a made-up base and grounds:
  which cranes      the shipped cranes that are not unplaced, then the added ones; where each one's foot outline lies
  the pad           with "rest", made from the level's own ground under the outline: its middle height, level over the
                    outline plus the margin, blended over the feather; the ground under the crane's root is the pad's
                    height; outside the blend the ground is the ground without the crane, to the bit; whatever the
                    shipped ground was
  cut and fill      the figures a build writes to stats.json (rest.cranes) for a crane on a known slope
  order             after roads and buildings' pads; with "rest" the base's plateau and its blend come before the
                    pads, and the plateau itself (inside its inner radius) yields to no pad
  near the base     a crane and a building in the base's blend, on a slope: their pads are level in the final ground
                    and the plateau is untouched; one that reaches onto the plateau is not level, and the build's
                    check says so with what to do; the map's relief finer than the 1 m grid is taken out under a pad
  the other modes   "original", "surface" and "conform" give the same ground with and without cranes, to the bit, and
                    "rest" with no crane placed gives the ground of the level without that setting
  the page          compose.js holds the same figures and, where Node is installed, composes the same ground

Needs nothing from the game. Run: python -I editor/tests/test_rest_cranes.py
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
import foundations as FN  # noqa: E402
import crane_rules  # noqa: E402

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
CRANES = [{"id": "crane:A", "kind": "crane", "name": "Crane", "x": 60.0, "z": 20.0, "yaw": 25.0},
          {"id": "crane:B", "kind": "crane", "name": "Crane (1)", "x": -80.0, "z": 90.0, "yaw": -140.0},
          {"id": "crane:C", "kind": "crane", "name": "Crane (2)", "x": 10.0, "z": -150.0, "yaw": 0.0}]
HUT = {"id": "building:L1:1", "kind": "building", "name": "Hut", "x": 70.0, "z": 26.0, "yaw": 10.0, "hx": 4.0, "hz": 3.0}
ADDED = "crane:added:0123456789abcdef0123456789abcdef"


def make_base(H0):
    objs = CRANES + [HUT]
    meta = {"grid": {"x0": X0, "z0": Z0, "nx": N, "nz": N, "cell": 1.0}, "objects": objs, "height_storable": [-140.0, 559.0],
            "base": {"x": -200.0, "z": -200.0, "y": 0.0, "radius": 20.0, "plateau_inner": 26.0, "plateau_outer": 44.0}}
    return SimpleNamespace(meta=meta, objects={o["id"]: o for o in objs}, x0=X0, z0=Z0, xc=xc, zc=zc, H0=np.asarray(H0, np.float64))


def level(mode, objects=None, roads=None, **kw):
    d = {"settings": {"foundation": mode} if mode else {}, "objects": objects or {}, "roads": roads or []}
    d.update(kw)
    return d


def ground(doc, base, sculpt=None, stages=False):
    """The ground before foundations (compose steps 1 to 6)."""
    return C.compose_heightmap(doc, sculpt=sculpt, base=base, stages=stages, foundations=False)


def outline_distance(x, z, yaw):
    fx, fz = C.crane_foot(x, z, yaw)
    dx, dz = X - fx, Z - fz
    c, s = np.cos(np.radians(yaw)), np.sin(np.radians(yaw))
    lx, lz = c * dx - s * dz, s * dx + c * dz
    return np.hypot(np.maximum(np.abs(lx) - C.CRANE_FOOT["hx"], 0), np.maximum(np.abs(lz) - C.CRANE_FOOT["hz"], 0))


ALL_OUT = {c["id"]: {"unplaced": True} for c in CRANES}
SLOPE = float(np.tan(np.radians(10.0)))
SHIPPED = 2.0 + 0.03 * X + 4.0 * np.sin(Z / 17.0)                  # the shipped ground: nothing like the level's
SCULPT = (5.0 + SLOPE * (X - 60.0) - SHIPPED).astype(np.float64)   # the level's own ground: 10 degrees along x
base = make_base(SHIPPED)
M, F = C.CRANE_PAD["margin"], C.CRANE_PAD["feather"]

print("which cranes a level places")
doc = level("rest", {"crane:B": {"unplaced": True}, "crane:C": {"x": 12.0, "z": -140.0, "yaw": 90.0},
                     ADDED: {"added": True, "source": "crane:B", "x": 100.0, "z": 100.0, "save_id": "0" * 32},
                     "crane:added:" + "1" * 32: {"added": True, "unplaced": True, "x": 0.0, "z": 0.0, "yaw": 0.0},
                     "crane:added:" + "2" * 32: {"added": True, "yaw": 3.0}})
got = C.crane_places(doc, base)
check("shipped cranes that are not unplaced (as shipped where the level says nothing), then the added ones",
      got == [("crane:A", 60.0, 20.0, 25.0), ("crane:C", 12.0, -140.0, 90.0), (ADDED, 100.0, 100.0, -140.0)], got)
check("a level with no objects places the three shipped cranes", [g[0] for g in C.crane_places({}, base)] == [c["id"] for c in CRANES])
for yaw in (0.0, 25.0, -140.0, 90.0):
    fx, fz = C.crane_foot(7.0, -3.0, yaw)
    w = crane_rules.yaw_rotate((C.CRANE_FOOT["cx"], C.CRANE_FOOT["cz"]), yaw)
    check(f"the outline's centre is the foot's centre turned with the crane (yaw {yaw:g})", abs(fx - 7.0 - w[0]) < 1e-12 and abs(fz + 3.0 - w[1]) < 1e-12)
check("the crane's root lies inside its foot outline, off its centre", abs(C.CRANE_FOOT["cx"]) < C.CRANE_FOOT["hx"] and abs(C.CRANE_FOOT["cz"]) < C.CRANE_FOOT["hz"]
      and C.CRANE_FOOT["cz"] > 1.0)
check("the outline takes in the base plate and the control desk (F-192: x -2.59 to 3.02, z -2.29 to 4.57)",
      all(abs(a - b) < 0.006 for a, b in zip((C.CRANE_FOOT["cx"] - C.CRANE_FOOT["hx"], C.CRANE_FOOT["cx"] + C.CRANE_FOOT["hx"],
                                              C.CRANE_FOOT["cz"] - C.CRANE_FOOT["hz"], C.CRANE_FOOT["cz"] + C.CRANE_FOOT["hz"]), (-2.59, 3.02, -2.29, 4.57))))

print("the pad under a crane's foot, with \"rest\"")
only_a = {**ALL_OUT, "crane:A": {}}
bare = ground(level("rest", ALL_OUT), base, SCULPT)
AWAY = np.hypot(X + 200.0, Z + 200.0) > 44.0               # outside the base's plateau and its blend
check("the level's ground without cranes is its own slope away from the base (the test means something)",
      np.abs(bare - (5.0 + SLOPE * (X - 60.0)))[AWAY].max() < 1e-4)
H, st = ground(level("rest", only_a), base, SCULPT, stages=True)
d = outline_distance(60.0, 20.0, 25.0)
ph = st["crane_pads"]["crane:A"]
check("only the placed crane gets a pad", list(st["crane_pads"]) == ["crane:A"] and st["pads"] == {}, st["crane_pads"])
check("its height is the middle height of the level's ground under the outline", abs(ph - float(np.median(bare.astype(np.float64)[d <= 0]))) < 1e-4
      and (d <= 0).sum() > 30, (ph, (d <= 0).sum()))
check("the ground is level at that height over the outline plus the margin", np.abs(H[d <= M] - ph).max() < 1e-5, np.abs(H[d <= M] - ph).max())
check("the ground under the crane's root is the pad's height", abs(float(C.bilinear(H.astype(np.float64), X0, Z0, 60.0, 20.0)) - ph) < 1e-5)
band = (d > M) & (d < M + F)
lo, hi = np.minimum(bare[band], ph), np.maximum(bare[band], ph)
check("in the feather it lies between the pad and the level's ground", (H[band] >= lo - 1e-5).all() and (H[band] <= hi + 1e-5).all()
      and band.sum() > 200 and np.abs(H[band] - bare[band]).max() > 0.3)
out = d >= M + F
check("outside the blend the ground is the ground without the crane, to the bit", np.array_equal(H[out], bare[out]) and (~out).sum() > 300)
H2, st2 = ground(level("rest", only_a), make_base(np.full((N, N), -7.0)), SCULPT + SHIPPED + 7.0, stages=True)
check("the pad is the same whatever the shipped ground was", abs(st2["crane_pads"]["crane:A"] - ph) < 1e-9 and np.abs(H2 - H)[AWAY].max() < 1e-5,
      (st2["crane_pads"], np.abs(H2 - H)[AWAY].max()))

print("how far the pad cuts and fills the level's ground")
f = st["crane_pad_fit"]["crane:A"]
yaw = np.radians(25.0)
reach = abs(np.cos(yaw)) * C.CRANE_FOOT["hx"] + abs(np.sin(yaw)) * C.CRANE_FOOT["hz"]
check("the slope under the outline is the level's (10 degrees)", abs(f["footprint"]["slope_deg"] - 10.0) < 0.05, f["footprint"])
check("the pad cuts and fills by about the slope times the outline's reach", abs(f["footprint"]["cut_m"] - SLOPE * reach) < 2 * SLOPE
      and abs(f["footprint"]["fill_m"] - SLOPE * reach) < 2 * SLOPE, (f["footprint"], SLOPE * reach))
check("more at the edge of its level part", f["edge"]["cut_m"] > f["footprint"]["cut_m"] and f["edge"]["fill_m"] > f["footprint"]["fill_m"], f["edge"])
check("the pad's height, margin and feather are given", (f["pad_height"], f["margin"], f["feather"]) == (ph, M, F))
check("asking for the figures does not change the ground", np.array_equal(ground(level("rest", only_a), base, SCULPT), H))
flat = ground(level("rest", only_a), base, 5.0 - SHIPPED, stages=True)[1]["crane_pad_fit"]["crane:A"]
check("on level ground there is nothing to cut or fill", flat["footprint"]["cut_m"] < 1e-9 and flat["edge"]["fill_m"] < 1e-9
      and flat["footprint"]["slope_deg"] < 1e-6, flat)

print("the order of the stages")
hut_pad = {"x": 66.0, "z": 23.0, "yaw": 10.0, "pad": {"enabled": True, "height": 9.0}}
Hb, sb = ground(level("rest", {**only_a, HUT["id"]: hut_pad}), base, SCULPT, stages=True)
check("a crane's pad is made after the buildings' pads: where both are level, the crane's height stands",
      np.abs(Hb[d <= M] - sb["crane_pads"]["crane:A"]).max() < 1e-5 and sb["pads"][HUT["id"]] == 9.0, np.abs(Hb[d <= M] - sb["crane_pads"]["crane:A"]).max())
check("  and its height is taken from the ground with the building's pad on it", sb["crane_pads"]["crane:A"] > ph + 1.0, (sb["crane_pads"], ph))
road = [{"points": [[30.0, 22.0], [90.0, 18.0]], "width": 6.0, "falloff": 6.0}]
Hr = ground(level("rest", only_a, road), base, SCULPT, stages=True)
check("and after the roads: the pad is level across a road", np.abs(Hr[0][d <= M] - Hr[1]["crane_pads"]["crane:A"]).max() < 1e-5)
at_base = {**ALL_OUT, "crane:A": {"x": -200.0 + 30.0, "z": -200.0, "yaw": 0.0}}
Hp = ground(level("rest", at_base), base, SCULPT)
Hn = ground(level("rest", ALL_OUT), base, SCULPT)
inner = np.hypot(X + 200.0, Z + 200.0) <= 26.0
dp = outline_distance(-170.0, -200.0, 0.0)
check("the base's plateau yields to no pad: within its inner radius the ground is the base's, to the bit",
      np.array_equal(Hp[inner], Hn[inner]) and (inner & (dp <= M + F)).sum() > 50 and np.abs(Hp - Hn).max() > 0.1,
      ((inner & (dp <= M + F)).sum(), np.abs(Hp - Hn).max()))

print("pads in the base's blend (26 to 44 m from its centre), on sloped ground")
BX, BZ = -200.0, -200.0
DB = np.hypot(X - BX, Z - BZ)
check("the ground in the blend slopes without a pad (the test means something)", np.ptp(Hn[(DB > 30) & (DB < 40)]) > 5.0)
crane_in = {**ALL_OUT, "crane:A": {"x": BX + 36.0, "z": BZ + 2.0, "yaw": 40.0}}
hut_in = {HUT["id"]: {"x": BX - 3.0, "z": BZ + 36.0, "yaw": 30.0, "pad": {"enabled": True}}}
both = {**crane_in, **hut_in}
Hi, si = ground(level("rest", both), base, SCULPT, stages=True)
dc = outline_distance(BX + 36.0, BZ + 2.0, 40.0)
dh = C.outline_distance(X, Z, BX - 3.0, BZ + 36.0, 30.0, HUT["hx"], HUT["hz"])
for name, dd, ph_, m_ in (("crane", dc, si["crane_pads"]["crane:A"], M), ("building", dh, si["pads"][HUT["id"]], 2.0)):
    lvl = dd <= m_
    check(f"a {name} in the blend: its pad's level part lies wholly in the blend", DB[lvl].min() > 26.0 + C.REST_BASE_GUARD and DB[lvl].max() < 44.0 and lvl.sum() > 60,
          (DB[lvl].min(), DB[lvl].max()))
    check(f"  and is level in the final ground", np.abs(Hi[lvl] - ph_).max() < 1e-5, np.abs(Hi[lvl] - ph_).max())
    check(f"  at the middle height of the ground there with the base's blend in it", abs(ph_ - float(np.median(
        ground(level("rest", {k: v for k, v in both.items() if (k == "crane:A") != (name == "crane")} if name == "building" else {**ALL_OUT, **hut_in}), base, SCULPT).astype(np.float64)[dd <= 0]))) < 1e-4)
check("  the plateau is untouched, to the bit", np.array_equal(Hi[inner], Hn[inner]))
check("  away from the pads the ground is the ground without them, to the bit", np.array_equal(Hi[(dc >= M + F) & (dh >= 8.0)], Hn[(dc >= M + F) & (dh >= 8.0)]))
old = ground(level("original", hut_in | ALL_OUT), base, SCULPT)
check("with \"original\" the base's blend is still laid over a building's pad there (before foundations), as it was",
      np.ptp(old[dh <= 2.0]) > 0.5 and np.array_equal(old[inner], Hn[inner]), np.ptp(old[dh <= 2.0]))
grid_geo = (X0 + 0.5, Z0 + 0.5, 1.0)
ck = {e["id"]: e for e in C.pad_checks(level("rest", both), base, {**si["pads"], **si["crane_pads"]}, Hi.astype(np.float64), *grid_geo)}
check("the check finds both pads level, clear of the base, with no pad laid over them",
      all(e["level"] and e["final_range_m"] < 1e-4 and e["base_m"] == 0.0 and e["over"] == [] and C.pad_warning(e) is None for e in ck.values()) and len(ck) == 2, ck)
check("the stages give the same check", [e["id"] for e in si["pad_checks"]] == [HUT["id"], "crane:A"] and all(e["level"] for e in si["pad_checks"]))
Hq, sq = ground(level("rest", at_base), base, SCULPT, stages=True)
e = sq["pad_checks"][0]
check("a crane whose pad reaches onto the plateau: its pad is not level, and the check says how far it reaches in",
      not e["level"] and e["final_range_m"] > 0.5 and 1.0 < e["base_m"] < 10.0, e)
w = C.pad_warning(e)
check("  the warning names it and says what to do", w is not None and w.startswith("Crane: the ground under its foot is not level")
      and f"move it about {int(np.ceil(e['base_m']))} m further from the base" in w, w)
step = np.abs(np.diff(Hq.astype(np.float64), axis=1))[:, :-1][(DB[:, 1:-1] > 24.0) & (DB[:, 1:-1] < 30.0)].max()
step0 = np.abs(np.diff(Hn.astype(np.float64), axis=1))[:, :-1][(DB[:, 1:-1] > 24.0) & (DB[:, 1:-1] < 30.0)].max()
check("  no cliff is left at the plateau's edge (the pad comes in over 2 m)", step < step0 + 0.75 * abs(sq["crane_pads"]["crane:A"] - float(np.median(Hn[inner]))) + 0.5, (step, step0))
over = {**ALL_OUT, "crane:A": {}, HUT["id"]: {"x": 69.0, "z": 25.0, "yaw": 10.0, "pad": {"enabled": True, "height": 9.0}}}
so = ground(level("rest", over), base, SCULPT, stages=True)[1]
eo = so["pad_checks"][0]
check("a building's pad with a crane's pad laid over it at another height: not level, and the check names the crane",
      eo["id"] == HUT["id"] and not eo["level"] and [q["id"] for q in eo["over"]] == ["crane:A"] and eo["base_m"] == 0.0, eo)
wo = C.pad_warning(eo)
check("  the warning says what to do", wo is not None and "the pad under Crane is laid over it: move the two about" in wo
      and f"or set this building's pad height to {so['crane_pads']['crane:A']:.2f}" in wo, wo)
check("  the crane's own pad, made last, is level", so["pad_checks"][1]["level"] and C.pad_warning(so["pad_checks"][1]) is None)
check("no check for the other foundations", ground(level("original", over), base, SCULPT, stages=True)[1]["pad_checks"] == [])

print("the map's relief finer than the 1 m grid, under a pad")
TN = 1025; TC = 600.0 / (TN - 1)
TX, TZ = np.meshgrid(X0 + np.arange(TN) * TC, Z0 + np.arange(TN) * TC)
relief = 0.8 * np.sin(TX * 2.1) * np.cos(TZ * 1.7)                       # what the tile has between the 1 m cells
tile0 = C.bilinear(SHIPPED, X0, Z0, TX, TZ) + relief
doc_r = level("rest", both)
pre = ground(doc_r, base, SCULPT).astype(np.float64)
hold = C.pad_hold(doc_r, base)
check("pad_hold is 1 on every pad's level part, 0 away from the pads and on the plateau, and nothing for other foundations",
      np.abs(hold[(dc <= M) | (dh <= 2.0)] - 1).max() < 1e-12 and hold[(dc >= M + F) & (dh >= 8.0)].max() == 0 and hold[DB <= 26.0].max() == 0
      and C.pad_hold(level("original", both), base) is None and C.pad_hold(level("rest", ALL_OUT), base) is None)
T0 = C.to_tile_heights(pre, base, tile0, (X0, Z0), TC)
T1 = C.to_tile_heights(pre, base, tile0, (X0, Z0), TC, flat=hold)
tdc = C.outline_distance(TX, TZ, *C.crane_foot(BX + 36.0, BZ + 2.0, 40.0), 40.0, C.CRANE_FOOT["hx"], C.CRANE_FOOT["hz"])
core = tdc <= M - C.PAD_LEVEL_INSET
check("without it the tile keeps the relief on the pad (the test means something)", np.ptp(T0[core]) > 0.5 and core.sum() > 100, np.ptp(T0[core]))
check("with it the pad is level on the tile", np.ptp(T1[core]) < 1e-9, np.ptp(T1[core]))
check("  and the tile is the same, to the bit, where no pad reaches", np.array_equal(T1[tdc > M + F + 2], T0[tdc > M + F + 2]) or
      np.array_equal(T1[(tdc > M + F + 2) & (C.outline_distance(TX, TZ, BX - 3.0, BZ + 36.0, 30.0, HUT["hx"], HUT["hz"]) > 10.0)],
                     T0[(tdc > M + F + 2) & (C.outline_distance(TX, TZ, BX - 3.0, BZ + 36.0, 30.0, HUT["hx"], HUT["hz"]) > 10.0)]))
tk = C.pad_checks(doc_r, base, {**si["pads"], **si["crane_pads"]}, T1, X0, Z0, TC)
check("  the check, on the tile as the build runs it, finds both pads level", all(e["level"] and e["final_range_m"] < 1e-6 for e in tk) and len(tk) == 2, tk)
check("  and on the tile with the relief left in, not level, with advice", all(not e["level"] and C.pad_warning(e) for e in C.pad_checks(doc_r, base, {**si["pads"], **si["crane_pads"]}, T0, X0, Z0, TC)))

print("the other foundations, and \"rest\" without cranes")
placed = {"crane:C": {"x": 12.0, "z": -140.0, "yaw": 90.0}, ADDED: {"added": True, "source": "crane:B", "x": 100.0, "z": 100.0, "yaw": 5.0},
          HUT["id"]: hut_pad}
gone = {**ALL_OUT, HUT["id"]: hut_pad}
for mode in ("original", "surface", "conform", None):
    a, sa = ground(level(mode, placed, road), base, SCULPT, stages=True)
    check(f"\"{mode or 'no setting'}\": the ground is the same with and without cranes, to the bit, and no crane has a pad",
          np.array_equal(a, ground(level(mode, gone, road), base, SCULPT)) and sa["crane_pads"] == {} and sa["crane_pad_fit"] == {})
r0 = ground(level("rest", gone, road), base, SCULPT)
check("\"rest\" with no crane placed gives the ground of the same level with \"original\" before foundations, to the bit",
      np.array_equal(r0, ground(level("original", gone, road), base, SCULPT)))
r1 = ground(level("rest", placed, road), base, SCULPT)
check("\"rest\" with cranes placed changes it (the test means something)", np.abs(r1 - r0).max() > 0.5, np.abs(r1 - r0).max())
check("the footing rule is version 7", FN.FOOTING_RULE == 7, FN.FOOTING_RULE)

print("the page (static/js/compose.js)")
js = (EDITOR / "static" / "js" / "compose.js").read_text(encoding="utf-8")
m = re.search(r"CRANE_FOOT = \{ cx: ([\d.]+), cz: ([\d.]+), hx: ([\d.]+), hz: ([\d.]+) \}", js)
check("holds the same foot outline", m is not None and tuple(map(float, m.groups())) == tuple(C.CRANE_FOOT[k] for k in ("cx", "cz", "hx", "hz")))
m = re.search(r"CRANE_PAD = \{ margin: ([\d.]+), feather: ([\d.]+) \}", js)
check("holds the same margin and feather", m is not None and tuple(map(float, m.groups())) == (M, F))
node = shutil.which("node")
if node:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copyfile(EDITOR / "static" / "js" / "compose.js", work / "compose.mjs")
        (work / "meta.json").write_text(json.dumps(base.meta), encoding="utf-8")
        base.H0.astype("<f4").tofile(work / "H0.f32")
        SCULPT.astype("<f4").tofile(work / "sculpt.f32")
        cases = {"rest": level("rest", placed, road), "rest-none": level("rest", gone, road), "original": level("original", placed, road),
                 "rest-base": level("rest", both), "rest-plateau": level("rest", at_base), "original-base": level("original", {**ALL_OUT, **hut_in})}
        (work / "levels.json").write_text(json.dumps(cases), encoding="utf-8")
        (work / "run.mjs").write_text("""
import { readFileSync, writeFileSync } from "node:fs";
import { composeHeightmap, makeScratch, N } from "./compose.mjs";
const dir = process.argv[2], f32 = (n) => { const b = readFileSync(`${dir}/${n}`); return new Float32Array(b.buffer, b.byteOffset, N * N); };
const base = { meta: JSON.parse(readFileSync(`${dir}/meta.json`, "utf8")), H0: f32("H0.f32") };
const pads = {};
for (const [name, level] of Object.entries(JSON.parse(readFileSync(`${dir}/levels.json`, "utf8")))) {
  const out = new Float32Array(N * N);
  const r = composeHeightmap({ base, terrain: f32("H0.f32"), sculpt: f32("sculpt.f32"), level, out, scratch: makeScratch() });
  pads[name] = r.cranePads;
  writeFileSync(`${dir}/${name}.f32`, Buffer.from(out.buffer));
}
writeFileSync(`${dir}/pads.json`, JSON.stringify(pads));
""", encoding="utf-8")
        p = subprocess.run([node, str(work / "run.mjs"), str(work)], capture_output=True, text=True)
        check("compose.js runs under Node", p.returncode == 0, p.stderr.strip()[-400:])
        if p.returncode == 0:
            pads = json.loads((work / "pads.json").read_text(encoding="utf-8"))
            f32 = lambda a: np.asarray(a, np.float32).astype(np.float64)
            for name, doc in cases.items():
                page = np.fromfile(work / f"{name}.f32", "<f4").reshape(N, N)
                mine, sm = C.compose_heightmap(doc, sculpt=f32(SCULPT), base=make_base(f32(SHIPPED)), stages=True, foundations=False)
                dev = float(np.abs(page - mine).max())
                check(f"{name}: the page's ground is within 1 mm of compose.py's", dev <= 1e-3, dev)
                check(f"{name}: the same cranes have a pad, at the same heights", list(pads[name]) == list(sm["crane_pads"])
                      and all(abs(pads[name][k] - v) < 1e-3 for k, v in sm["crane_pads"].items()), (pads[name], sm["crane_pads"]))
            check("  the page makes pads for cranes with \"rest\" only", len(pads["rest"]) == 4 and pads["rest-none"] == {} and pads["original"] == {} and pads["original-base"] == {}, pads)
else:
    print("  (Node is not installed: the page's composition is not run here)")

print(f"\n{passed} passed, {len(failures)} failed")
if failures:
    print("FAILED: " + "; ".join(failures))
    sys.exit(1)
