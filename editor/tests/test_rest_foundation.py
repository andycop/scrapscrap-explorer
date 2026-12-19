# SPDX-License-Identifier: GPL-3.0-or-later
"""The foundation "rest" (editor/foundations.py REST, rest_seat; editor/compose.py apply_pad, pad_fit):
the building rests on the level's own ground. Everything here is the editor's own choice, not a rule of the game.

On made-up pieces and grounds:
  nothing carried   shaping the foundations (apply) leaves the ground as it is, to the bit, and holds no sample; with
                    the pad made first (compose.apply_pad), the ground outside the pad's blend equals the ground with
                    no building, to the bit, whatever the shipped ground was; neighbours share no footing
  the pad           is made from the level's ground: its height is the middle height of that ground under the
                    footprint, the same whatever the shipped ground was; level over the footprint plus the margin;
                    a wider margin and a wider feather reach further
  no lift           each piece keeps the height it had against the shipped ground at the building's centre, now
                    against the footing (the level's ground at that centre), also turned and moved
  cut and fill      pad_fit on a known slope gives the slope and how far the pad cuts and fills it; asking for the
                    figures does not change the pad
  the other modes   still shape and hold ground as before on the same world (their output against the code before
                    this mode is compared on whole levels outside this test)

Needs nothing from the game. Run: python -I editor/tests/test_rest_foundation.py
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

EDITOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EDITOR))
import foundations as FN  # noqa: E402
import compose as C  # noqa: E402
from ss import yaw_quat  # noqa: E402
from scrap import rot_rows  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


N, X0 = 160, 0.0
xc = X0 + np.arange(N) + 0.5
X, Z = np.meshgrid(xc, xc)
G = (X0 + 0.5, X0 + 0.5, 1.0)                              # the grid: nodes at the cell centres


def world(pieces, H0, place=None, pads=(), mode="rest", pad=None):
    """Buildings from pieces [(body, x, z, half x, half y, half z, yaw degrees, depth set into the ground)], standing
    on the shipped ground H0. Their Bodies, base and level document. place: {body: (x, z, yaw)} for moved ones;
    pads: bodies with a pad on (pad: its settings)."""
    body = np.array([p[0] for p in pieces]); nb = int(body.max()) + 1
    ids = [f"building:L1:{k}" for k in range(nb)]
    pos = np.array([[p[1], 0.0, p[2]] for p in pieces], float)
    half = np.array([p[3:6] for p in pieces], float)
    pos[:, 1] = FN.bilinear(H0, *G, pos[:, 0], pos[:, 2]) + half[:, 1] - np.array([p[7] for p in pieces])
    rot = np.stack([yaw_quat(p[6]) for p in pieces])
    c_old = np.stack([pos[body == k].mean(0) for k in range(nb)])
    h0c = FN.bilinear(H0, *G, c_old[:, 0], c_old[:, 2])
    B = FN.Bodies(ids, body, np.ones(len(pos), bool), pos, rot, half, np.ones(len(pos), bool), c_old, h0c, H0, G)
    objects = {}
    for k, i in enumerate(ids):
        s = body == k
        objects[i] = {"x": float(c_old[k, 0]), "z": float(c_old[k, 2]), "yaw": 0.0, "kind": "building",
                      "hx": float(np.abs(pos[s, 0] - c_old[k, 0]).max() + half[s].max()),
                      "hz": float(np.abs(pos[s, 2] - c_old[k, 2]).max() + half[s].max())}
    base = SimpleNamespace(objects=objects, xc=xc, zc=xc, x0=X0, z0=X0, H0=H0)
    objs = {ids[k]: {"x": float(v[0]), "z": float(v[1]), "yaw": float(v[2])} for k, v in (place or {}).items()}
    for k in pads:
        objs.setdefault(ids[k], {"x": objects[ids[k]]["x"], "z": objects[ids[k]]["z"], "yaw": 0.0})["pad"] = {"enabled": True, **(pad or {})}
    return B, base, {"objects": objs, "settings": {"foundation": mode}}


def with_pads(doc, base, ground, fits=None):
    """The level's ground with its pads, as compose step 4 makes them: (ground, {id: pad height})."""
    H, heights = ground.copy(), {}
    for oid, bo in base.objects.items():
        p = doc["objects"].get(oid) or {}
        pad = C.pad_params(p)
        if pad["enabled"]:
            heights[oid] = C.apply_pad(H, base, p.get("x", bo["x"]), p.get("z", bo["z"]), p.get("yaw", bo["yaw"]), bo["hx"], bo["hz"],
                                       pad["margin"], pad["feather"], pad["height"], fit=None if fits is None else fits.setdefault(oid, {}))
    return H, heights


def rect_distance(bo, p):
    dx, dz = X - p["x"], Z - p["z"]
    c, s = np.cos(np.radians(p["yaw"])), np.sin(np.radians(p["yaw"]))
    lx, lz = c * dx - s * dz, s * dx + c * dz
    return np.hypot(np.maximum(np.abs(lx) - bo["hx"], 0), np.maximum(np.abs(lz) - bo["hz"], 0))


# the shipped ground: a 9 m cliff and a slope. The level's own ground: another slope, 10 degrees along x.
SHIPPED = 9.0 * FN.sstep(69.0, 71.0, X) + 0.05 * Z
SLOPE = float(np.tan(np.radians(10.0)))
LEVEL = 3.0 + SLOPE * (X - 80.0)
hut = [(0, 62.0 + 1.6 * a, 80.0 + 1.6 * b, 0.8, 0.8, 0.8, 0.0, d) for a in range(3) for b in range(3)
       for d in [(0.0, 0.4, 2.2)[(a + b) % 3]]]           # pieces on the ground, 0.4 m and 2.2 m into it
far = [(1, 20.0 + 1.6 * a, 130.0 + 1.6 * b, 0.8, 0.8, 0.8, 0.0, 0.0) for a in range(2) for b in range(2)]
MOVE = {0: (84.0, 78.0, 30.0)}

print("nothing is carried from the shipped ground")
B, base, doc = world(hut + far, SHIPPED, place=MOVE, pads=(0,))
ID0 = B.ids[0]
pre, heights = with_pads(doc, base, LEVEL)
pl = FN.plan(doc, pre, base, B)
check("the moved building is placed (the test means something)", bool(pl.placed[0]), pl.placed)
H = pre.copy()
out = FN.apply(H, *G, SHIPPED, pl, B)
check("shaping the foundations leaves the ground as it is, to the bit", np.array_equal(H, pre))
check("no sample is held, nothing is eased", not out["held"].any() and "eased" not in out and "step_limit" not in out, list(out))
d = rect_distance(base.objects[ID0], doc["objects"][ID0])
outside = d >= 2.0 + 6.0
check("outside the pad's blend the ground equals the ground with no building, to the bit",
      np.array_equal(H[outside], LEVEL[outside]) and outside.sum() > 10000 and (~outside).sum() > 300)
docO = {"objects": doc["objects"], "settings": {"foundation": "original"}}
plO = FN.plan(docO, pre, base, B)
HO = pre.copy(); FN.apply(HO, *G, SHIPPED, plO, B)
check("with \"original\" the same building changes ground outside its pad and brings relief (the test means something)",
      np.abs(HO - pre)[outside].max() > 0.5 and np.abs(HO - pre).max() > 1.0, (np.abs(HO - pre)[outside].max(), np.abs(HO - pre).max()))
B2, base2, doc2 = world(hut + far, np.full((N, N), -7.0), place=MOVE, pads=(0,))
pre2, heights2 = with_pads(doc2, base2, LEVEL)
check("the ground is the same to the bit whatever the shipped ground was", np.array_equal(pre2, pre) and heights2 == heights)
near = [(1, 62.0 + 1.6 * a, 86.0 + 1.6 * b, 0.8, 0.8, 0.8, 0.0, 0.0) for a in range(2) for b in range(2)]
Bn, basen, docn = world(hut + near, SHIPPED, place={0: (64.0, 82.0, 0.0), 1: (63.0, 87.0, 0.0)}, mode="original")
check("close neighbours share a footing with \"original\" (the test means something)", len(FN.plan(docn, LEVEL, basen, Bn).groups) == 1)
docn["settings"]["foundation"] = "rest"
pln = FN.plan(docn, LEVEL, basen, Bn)
check("with \"rest\" each stands on its own ground: no shared footing", pln.groups == [] and pln.placed.all(), pln.groups)
check("  each footing is the level's ground at the building's centre",
      all(abs(pln.footing[b] - FN.bilinear(LEVEL, *G, *pln.place[b].xz(Bn.c_old[b, 0], Bn.c_old[b, 2]))) < 1e-12 for b in range(2)), pln.footing)
check("no building's ground is held by another's", FN.shaped_over(SHIPPED, *G, pln, Bn, 0, Bn.pos[:, 0], Bn.pos[:, 2]) == [])

print("the pad is made from the level's own ground")
inside = d <= 0
check("its height is the middle height of the level's ground under the footprint", heights[ID0] == float(np.median(LEVEL[inside])), heights[ID0])
check("the ground is level at that height over the footprint plus the margin", np.abs(H[d <= 2.0] - heights[ID0]).max() < 1e-12,
      np.abs(H[d <= 2.0] - heights[ID0]).max())
band = (d > 2.0) & (d < 8.0)
t = (H[band] - LEVEL[band]) / (heights[ID0] - LEVEL[band])
check("in the feather it lies between the pad and the level's ground", (t > -1e-9).all() and (t < 1 + 1e-9).all() and band.sum() > 200, (t.min(), t.max()))
check("the footing is the pad's height", abs(pl.footing[0] - heights[ID0]) < 1e-9, (pl.footing[0], heights[ID0]))


def changed(pad):
    Bp, basep, docp = world(hut + far, SHIPPED, place=MOVE, pads=(0,), pad=pad)
    Hp, _ = with_pads(docp, basep, LEVEL)
    plp = FN.plan(docp, Hp, basep, Bp); Hq = Hp.copy(); FN.apply(Hq, *G, SHIPPED, plp, Bp)
    return np.abs(Hq - LEVEL) > 1e-9, np.abs(Hq - Hq[d <= 0][0]) < 1e-9


c0, l0 = changed({"margin": 2.0, "feather": 6.0}); c1, l1 = changed({"margin": 5.0, "feather": 6.0}); c2, l2 = changed({"margin": 2.0, "feather": 12.0})
check("a wider margin gives a wider level part", (l1 & (d <= 5.0)).sum() == (d <= 5.0).sum() and not l0[(d > 3.0) & (d <= 5.0) & c0].any())
check("a wider feather reaches further", c2.sum() > c0.sum() and not c0[d >= 8.0].any() and c2[(d > 9.0) & (d < 13.0)].any(), (c0.sum(), c2.sum()))

print("no lift: each piece keeps its depth")
pos, rot = FN.rest_seat(pl, B, 0)
s = B.struct_sel[0]
check("every piece is as far above or below the footing as it was above or below the shipped ground at the building's centre",
      np.abs((pos[:, 1] - pl.footing[0]) - (B.pos[s, 1] - B.h0c[0])).max() < 1e-12, np.abs((pos[:, 1] - pl.footing[0]) - (B.pos[s, 1] - B.h0c[0])).max())
e_new, e_old = np.einsum("nij,nj->ni", np.abs(rot_rows(rot)), B.half[s])[:, 1], np.einsum("nij,nj->ni", np.abs(B.R[s]), B.half[s])[:, 1]
low_new, low_old = pos[:, 1] - e_new - pl.footing[0], B.pos[s, 1] - e_old - B.h0c[0]
check("  so the lowest corner of each piece is as deep in the level pad as it was under that height",
      np.abs(low_new - low_old).max() < 1e-9 and low_old.min() < -1.5 and low_old.max() > -0.5, (low_new.min(), low_old.min()))
ground = FN.bilinear(H, *G, pos[:, 0], pos[:, 2])
check("  and against the ground under it: the pad is level there", np.abs(ground - pl.footing[0]).max() < 1e-9, np.abs(ground - pl.footing[0]).max())
check("the lowest corner is not brought up to the pad (no lift as with \"surface\")", low_new.min() < -(FN.SURFACE_SINK + 1.0), low_new.min())
p = pl.place[0]
wx, wz = p.xz(B.pos[s, 0], B.pos[s, 2])
check("the pieces are turned and moved as the level places the building", np.abs(pos[:, 0] - wx).max() < 1e-9 and np.abs(pos[:, 2] - wz).max() < 1e-9
      and abs(np.hypot(pos[0, 0] - pos[-1, 0], pos[0, 2] - pos[-1, 2]) - np.hypot(*(B.pos[s][0, [0, 2]] - B.pos[s][-1, [0, 2]]))) < 1e-9)
allpos, _ = FN.rest_seat(pl, B, 0, B.body_sel[0])
check("the same for any of its pieces asked for", np.array_equal(allpos, pos))

print("how far the pad cuts and fills the level's ground")
fits = {}
preF, heightsF = with_pads(doc, base, LEVEL, fits)
check("asking for the figures does not change the pad", np.array_equal(preF, pre) and heightsF == heights)
f = fits[ID0]
bo = base.objects[ID0]
yaw = np.radians(doc["objects"][ID0]["yaw"])
reach = abs(np.cos(yaw)) * bo["hx"] + abs(np.sin(yaw)) * bo["hz"]          # how far the footprint reaches along the slope
check("the slope under the footprint is the level's (10 degrees)", abs(f["footprint"]["slope_deg"] - 10.0) < 0.05, f["footprint"])
check("the pad cuts and fills the footprint by about the slope times its reach", abs(f["footprint"]["cut_m"] - SLOPE * reach) < 2 * SLOPE
      and abs(f["footprint"]["fill_m"] - SLOPE * reach) < 2 * SLOPE, (f["footprint"], SLOPE * reach))
check("  the range of the ground under the footprint is given", abs(f["footprint"]["ground_max"] - f["footprint"]["ground_min"]
                                                                  - f["footprint"]["cut_m"] - f["footprint"]["fill_m"]) < 1e-9)
check("at the edge of the level part it cuts and fills more, by about the slope times the margin",
      0.5 * SLOPE * 2.0 < f["edge"]["cut_m"] - f["footprint"]["cut_m"] < 1.5 * SLOPE * 2.0 + SLOPE
      and f["edge"]["fill_m"] > f["footprint"]["fill_m"], (f["edge"], f["footprint"]))
check("the blend band is steeper than the ground was", f["feather_band"]["max_slope_deg"] > f["feather_band"]["max_slope_before_deg"] + 3
      and abs(f["feather_band"]["max_slope_before_deg"] - 10.0) < 0.05, f["feather_band"])
check("the pad's height, margin and feather are given", (f["pad_height"], f["margin"], f["feather"]) == (heights[ID0], 2.0, 6.0))
flat = {}
with_pads(doc, base, np.full((N, N), 3.0), flat)
check("on level ground there is nothing to cut or fill", flat[ID0]["footprint"]["cut_m"] == 0 and flat[ID0]["footprint"]["fill_m"] == 0
      and flat[ID0]["edge"]["cut_m"] == 0 and flat[ID0]["edge"]["fill_m"] == 0 and flat[ID0]["footprint"]["slope_deg"] < 1e-9, flat[ID0])

print("the other foundations")
check("the choices are original, surface, conform and rest", FN.FOUNDATIONS == ("original", "surface", "conform", "rest"))
check("a level that stores no foundation is built as \"original\", whatever new levels are given", FN.UNSET == "original" and C.NEW_LEVEL_FOUNDATION == "rest")
plO = FN.plan({"objects": doc["objects"], "settings": {"foundation": "original"}}, pre, base, B)
HO = pre.copy(); FN.apply(HO, *G, SHIPPED, plO, B)
for what, st_ in (("no foundation key", {"notes": ""}), ("no settings at all", None), ("an empty foundation", {"foundation": ""})):
    docU = {"objects": doc["objects"]} if st_ is None else {"objects": doc["objects"], "settings": st_}
    plU = FN.plan(docU, pre, base, B)
    HU = pre.copy(); FN.apply(HU, *G, SHIPPED, plU, B)
    check(f"a level with {what} is planned as \"original\" and gets its ground, to the bit", plU.mode == "original" and not C.is_rest(docU) and np.array_equal(HU, HO)
          and np.abs(HO - pre).max() > 1e-6)
for mode in ("original", "surface"):
    docM = {"objects": doc["objects"], "settings": {"foundation": mode}}
    plM = FN.plan(docM, pre, base, B)
    HM = pre.copy(); oM = FN.apply(HM, *G, SHIPPED, plM, B)
    check(f"\"{mode}\" still shapes and holds ground", oM["held"].sum() > 300 and np.abs(HM - pre).max() > 1e-6 and ("eased" in oM) == (mode == "original"),
          (int(oM["held"].sum()), np.abs(HM - pre).max()))
check("the footing rule is version 7", FN.FOOTING_RULE == 7, FN.FOOTING_RULE)

print(f"\n{passed} passed, {len(failures)} failed")
if failures:
    print("FAILED: " + "; ".join(failures))
    sys.exit(1)
