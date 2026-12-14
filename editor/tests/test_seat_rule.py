# SPDX-License-Identifier: GPL-3.0-or-later
"""How the pour sets pieces and objects on the ground (tools/pour.py, issue #46), on made-up ground. No game files.

  1. an object (seat 1) on a 20 degree plane, square to the slope and turned 30 degrees, and slightly tipped: no
     sample of its underside is more than 2 cm above the ground (no air), its downhill edge touches (within 2 cm),
     it is embedded no deeper than the editor's limit (a third of its height), and the depth the pour reports is
     the one measured here (2 cm)
  2. an object on a 40 degree plane, too steep to set in within the limit: it stops at the limit exactly, the pour
     says so, and the build's warning (tools/build_level.py seat_warning) is one the problems list reads
     (editor/static/js/problems.js), with the object's id and position
  3. a single loose piece, turned every which way, on flat ground and on a 15 degree plane: its lowest corner is on
     the ground (0 to 5 mm above it), no corner below it
  4. a heap of 150 pieces poured on flat ground: against the same heap poured by the pour of editor commit 5ffcda8
     (figures below, measured with that code on this input), the pieces overlap each other no more (median overlap
     at most 0.02 m more), the heap is no more than 0.05 m taller and at most 0.3 m lower, spreads the same (0.1 m),
     and more of its pieces lie on the ground
  5. the safe templates' second record form (tools/shapes.py rule_halves): both forms take the table, other
     templates only their rule half
  6. single loose pieces on bare ground (tools/build_level.py single_pieces, sink_single): a piece tipped a little
     sinks until no air is under its underside (2 cm); a piece tipped far stops at half its height (the editor's
     limit) with the air that leaves reported; two pieces side by side, or a piece held above the ground, are not
     single and do not move
  7. robustness: a piece whose fallback target is off the pour grid gets its own height, not the piece before it;
     a box with a zero half extent can be seated; the warning for a seated object reaching deeper than the limit
     at its side is one the problems list reads

Run: python -I editor/tests/test_seat_rule.py
"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import numpy as np

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
sys.path[:0] = [str(EDITOR), str(REPO / "tools")]
TMP = Path(tempfile.mkdtemp(prefix="scrapedit-seat-rule-"))
(TMP / "config.json").write_text(json.dumps({"levels_dir": str(TMP / "levels"), "install_log": str(TMP / "install_log.json")}),
                                 encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(TMP / "config.json")   # build_level imports paths: never the real settings
import pour as P  # noqa: E402
import shapes as SH  # noqa: E402
import build_level as BL  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name} {detail}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def rot(yaw=0.0, pitch=0.0, roll=0.0):
    """Rotation rows (scrap.rot_rows convention: world = R @ local) from angles in degrees."""
    a, b, c = np.radians([yaw, pitch, roll])
    Ry = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    Rx = np.array([[1, 0, 0], [0, np.cos(b), -np.sin(b)], [0, np.sin(b), np.cos(b)]])
    Rz = np.array([[np.cos(c), -np.sin(c), 0], [np.sin(c), np.cos(c), 0], [0, 0, 1]])
    return Ry @ Rx @ Rz


GC, G0, GN = 0.5, -20.0, 81          # terrain grid: 0.5 m cells from -20 m, 81 samples a side
CELL, X0, NC = 0.25, -20.0, 160      # pour grid


def plane(slope_deg):
    """Terrain rising along +x at the given slope: (G, Gc, ground(x, z))."""
    k = np.tan(np.radians(slope_deg))
    xs = G0 + np.arange(GN) * GC
    G = np.tile(k * xs, (GN, 1))
    c = X0 + (np.arange(NC) + 0.5) * CELL
    Gc = np.tile(k * c, (NC, 1))
    return G, Gc, (lambda x, z: k * np.asarray(x, float))


def pour_one(R, h, G, Gc, seat, at=(0.0, 0.0)):
    """One box poured at `at` (one candidate). Returns centre, reported depth, at-limit flag."""
    n = 1
    TS = np.full((NC, NC), -P.BIG); OLO = np.full((NC, NC), P.BIG); OHI = np.full((NC, NC), -P.BIG); S = Gc.copy()
    o = [np.zeros(n) for _ in range(3)] + [np.zeros(n, np.int64), np.zeros(n), np.zeros(n, np.int64)]
    P.pour(np.ascontiguousarray(R[None]), np.asarray(h, float)[None], np.array([at[0]]), np.array([at[1]]), np.zeros((1, 1, 2)),
           np.ones(1, np.int64), np.zeros(1), np.ones(1), np.ones(1) if seat else np.full(1, 0.4), np.ones(1, np.bool_),
           np.full(1, int(seat), np.uint8), BL.SEAT_EMBED_MAX, G, G0, G0, GC, Gc, TS, S, OLO, OHI, X0, X0, CELL, 0.0, 0.0, 0.0,
           0.5, 1.5, np.ones((40, 40), np.uint8), *o)
    return np.array([o[0][0], o[1][0], o[2][0]]), float(o[4][0]), int(o[5][0])


def underside(c, R, h, step=0.02):
    """World points on the faces of the box that look down (normal at most 60 degrees from straight down)."""
    pts = []
    for k in range(3):
        for sg in (-1, 1):
            if sg * R[1, k] > -0.5:
                continue
            u, w = (k + 1) % 3, (k + 2) % 3
            U, W = np.meshgrid(np.linspace(-h[u], h[u], int(2 * h[u] / step) + 2), np.linspace(-h[w], h[w], int(2 * h[w] / step) + 2))
            loc = np.zeros((U.size, 3)); loc[:, k] = sg * h[k]; loc[:, u] = U.ravel(); loc[:, w] = W.ravel()
            pts.append(c + loc @ R.T)
    return np.concatenate(pts)


def corners(c, R, h):
    return c + (BL.SG8 * h) @ R.T


print("1. an object on a 20 degree plane")
G, Gc, ground = plane(20.0)
h = np.array([0.62, 1.07, 0.58])                       # about a small safe's box
for label, R in (("square to the slope", rot()), ("turned 30 degrees", rot(30)), ("turned 30, tipped 3 degrees", rot(30, 3, 2))):
    c, depth, lim = pour_one(R, h, G, Gc, True)
    U = underside(c, R, h)
    clear = U[:, 1] - ground(U[:, 0], U[:, 2])
    height = 2 * float(np.abs(R[1]) @ h)
    check(f"{label}: no air under it (highest underside point at most 0.02 m above the ground)", clear.max() <= 0.02, f"({clear.max():+.3f} m)")
    check(f"{label}: its downhill edge touches (within 0.02 m)", clear.max() >= -0.02, f"({clear.max():+.3f} m)")
    check(f"{label}: embedded less than a third of its height", -clear.min() <= height / 3 + 1e-6 and not lim,
          f"({-clear.min():.3f} of {height:.3f} m)")
    check(f"{label}: the reported depth is the measured one (0.02 m)", abs(depth - (-clear.min())) <= 0.02, f"({depth:.3f} against {-clear.min():.3f})")

print("2. an object on a 40 degree plane: the embedding limit")
G, Gc, ground = plane(40.0)
hb = np.array([1.0, 0.5, 1.0])                         # wide and low: 2 m across, 1 m high
c, depth, lim = pour_one(rot(), hb, G, Gc, True)
U = underside(c, rot(), hb)
clear = U[:, 1] - ground(U[:, 0], U[:, 2])
check("it stops at the limit and the pour says so", lim == 1, lim)
check("its deepest point is a third of its height into the ground (1 mm)", abs(-clear.min() - 1.0 / 3.0) <= 1e-3, f"({-clear.min():.4f} m)")
check("its downhill side then stands clear of the ground", clear.max() > 0.1, f"({clear.max():.3f} m)")
txt = BL.seat_warning("safe:352082", depth, 1.0, -42.91, -13.56)
js = (EDITOR / "static" / "js" / "problems.js").read_text(encoding="utf-8")
src = next(ln for ln in js.splitlines() if "embedding limit" in ln and ln.strip().startswith("[/"))
m = re.match(src.strip()[2:src.strip().index("/, (m)")], txt)
check("the build warning names the object and its position in the form the problems list reads",
      bool(m) and m.group(1) == "safe:352082" and float(m.group(4)) == -42.9 and float(m.group(5)) == -13.6, txt)
check("the limit is the editor's constant, a third", abs(BL.SEAT_EMBED_MAX - 1.0 / 3.0) < 1e-12)


def js_regex(marker):
    """The regular expression of the problems.js entry whose line holds `marker`, as Python reads it."""
    ln = next(x.strip() for x in js.splitlines() if marker in x and x.strip().startswith("[/"))
    return ln[2:ln.index("/, (m)")]

print("3. single loose pieces")
rng = np.random.default_rng(3)
for slope in (0.0, 15.0):
    G, Gc, ground = plane(slope)
    worst_lo, worst_hi = 1.0, -1.0
    for t in range(40):
        R = rot(*rng.uniform(-180, 180, 3)); hp = rng.uniform(0.08, 0.6, 3)
        c, _, _ = pour_one(R, hp, G, Gc, False, at=tuple(rng.uniform(-3, 3, 2)))
        k = corners(c, R, hp)
        gap = (k[:, 1] - ground(k[:, 0], k[:, 2])).min()
        worst_lo, worst_hi = min(worst_lo, gap), max(worst_hi, gap)
    check(f"{slope:.0f} degree ground: the lowest corner of each of 40 pieces is 0 to 5 mm above the ground",
          worst_lo >= -1e-6 and worst_hi <= 0.005, f"(lowest corner gaps {worst_lo:+.4f} to {worst_hi:+.4f} m)")

print("4. a heap of 150 pieces on flat ground, against the pour of commit 5ffcda8")
# Figures of the same heap poured by tools/pour.py at commit 5ffcda8 (its own signature: ground floor TG, the highest
# of nine samples per cell, here flat 0), measured 2026-12-14 with the code of this test's heap() on that pour.
OLD = dict(top_max=3.341, pen_med=0.401, spread=2.036, on_ground=3)


def heap():
    rng = np.random.default_rng(7)
    n, K = 150, 8
    q = rng.normal(size=(n, 4)); q /= np.linalg.norm(q, axis=1)[:, None]
    x, y, z, w = q.T
    R = np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], 1),
                  np.stack([2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], 1),
                  np.stack([2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], 1)], 1)
    half = rng.uniform(0.12, 0.5, (n, 3))
    kk = np.arange(1, K); rad = 0.8 * np.sqrt(kk / (K - 1)); th = kk * 2.39996323 + rng.uniform(0, 2 * np.pi, (n, 1))
    jit = np.clip(rng.normal(0, 0.1, (n, 2)), -0.2, 0.2)
    cand = np.concatenate([jit[:, None, :], jit[:, None, :] + np.stack([rad * np.cos(th), rad * np.sin(th)], -1)], 1)
    tx = rng.uniform(-1.0, 1.0, n); tz = rng.uniform(-1.0, 1.0, n)
    gn, x0 = 80, -10.0
    G = np.zeros((41, 41)); Gc = np.zeros((gn, gn))
    TS = np.full((gn, gn), -P.BIG); OLO = np.full((gn, gn), P.BIG); OHI = np.full((gn, gn), -P.BIG); S = Gc.copy()
    o = [np.zeros(n) for _ in range(3)] + [np.zeros(n, np.int64)]
    P.pour(np.ascontiguousarray(R), half, tx, tz, np.ascontiguousarray(cand), np.full(n, K, np.int64), np.zeros(n), np.ones(n),
           np.full(n, 0.4), np.ones(n, np.bool_), np.zeros(n, np.uint8), 1 / 3, G, -10.0, -10.0, 0.5, Gc, TS, S, OLO, OHI,
           x0, x0, CELL, 0.0, 0.0, 0.0, 0.5, 1.5, np.ones((20, 20), np.uint8), *o, np.zeros(n), np.zeros(n, np.int64))
    C = np.stack(o[:3], 1)
    pen = P.obb_penetration(C, np.ascontiguousarray(R), half, C, np.ascontiguousarray(R), half, x0, x0, 2.0, 10, 10)
    e = np.einsum("nij,nj->ni", np.abs(R), half)
    return dict(top_max=float((C[:, 1] + e[:, 1]).max()), pen_med=float(np.median(pen)), spread=float(np.hypot(C[:, 0], C[:, 2]).max()),
                on_ground=int((C[:, 1] - e[:, 1] < 0.03).sum()), lowest=float((C[:, 1] - e[:, 1]).min()))


hp_ = heap()
check("the pieces overlap each other no more than before (median overlap at most 0.02 m more)", hp_["pen_med"] <= OLD["pen_med"] + 0.02,
      f"({hp_['pen_med']:.3f} m, before {OLD['pen_med']})")
check("the heap is no taller (0.05 m) and at most 0.3 m lower", OLD["top_max"] - 0.3 <= hp_["top_max"] <= OLD["top_max"] + 0.05,
      f"({hp_['top_max']:.3f} m, before {OLD['top_max']})")
check("it spreads as before (0.1 m)", abs(hp_["spread"] - OLD["spread"]) <= 0.1, f"({hp_['spread']:.3f} m, before {OLD['spread']})")
check("more of its pieces lie on the ground, none below it", hp_["on_ground"] > OLD["on_ground"] and hp_["lowest"] >= -1e-6,
      f"({hp_['on_ground']} within 3 cm, before {OLD['on_ground']}; lowest {hp_['lowest']:+.4f} m)")

print("5. the safe templates' two record forms")
rule, own = np.array([0.62, 2.0046, 0.58]), np.array([0.62, 1.0705, 0.5794])
check("a safe template takes its rule half and its own half", len(SH.rule_halves("SD_DiskSafe_Small", rule, own)) == 2
      and SH.rule_match([rule, own, rule * 0.5], SH.rule_halves("SD_DiskSafe_Small", rule, own)).tolist() == [True, True, False])
check("any other template only its rule half", SH.rule_match([rule, own], SH.rule_halves("SD_TV", rule, own)).tolist() == [True, False])

print("6. single loose pieces on bare ground")
G, Gc, ground = plane(0.0)
G = np.ascontiguousarray(G)
caps = []
for label, R, hp in (("tipped 10 degrees", rot(20, 10, 0), np.array([0.5, 0.2, 0.4])),
                     ("tipped 40 degrees", rot(20, 40, 15), np.array([0.5, 0.2, 0.4]))):
    c, _, _ = pour_one(R, hp, G, Gc, False)
    C = c[None].copy(); RR = R[None]; HH = hp[None]
    single = BL.single_pieces(C, RR, HH, np.ones(1, bool), [(C, RR, HH)], ground)
    depth, air, cap = BL.sink_single(C, RR, HH, single, G, G0, G0, GC)
    U = underside(C[0], R, hp)
    clear = U[:, 1] - ground(U[:, 0], U[:, 2])
    ht = 2 * float(np.abs(R[1]) @ hp); caps.append(bool(cap[0]))
    check(f"{label}: it is a single piece on bare ground", bool(single[0]))
    check(f"{label}: embedded no deeper than half its height", -clear.min() <= 0.5 * ht + 1e-6, f"({-clear.min():.3f} of {ht:.3f} m)")
    if cap[0]:
        check(f"{label}: stopped at the limit, the air left reported (2 cm)", abs(-clear.min() - 0.5 * ht) <= 0.005 and abs(air[0] - clear.max()) <= 0.02,
              f"(depth {-clear.min():.3f} m, air left {clear.max():.3f} m, reported {air[0]:.3f})")
    else:
        check(f"{label}: no air under its underside (2 cm)", clear.max() <= 0.02, f"({clear.max():+.3f} m)")
check("only the piece tipped far is stopped by the limit (so both branches ran)", caps == [False, True], caps)
hp = np.array([0.4, 0.2, 0.4]); R = rot(0, 10, 0)
C = np.array([[0.0, 0.0, 0.0], [0.85, 0.0, 0.0]]); RR = np.stack([R, R]); HH = np.stack([hp, hp])
for k in range(2):
    C[k], _, _ = pour_one(R, hp, G, Gc, False, at=(C[k, 0], C[k, 2]))
before = C.copy()
single = BL.single_pieces(C, RR, HH, np.ones(2, bool), [(C, RR, HH)], ground)
BL.sink_single(C, RR, HH, single, G, G0, G0, GC)
check("two pieces side by side are not single and keep their height", not single.any() and np.array_equal(C, before), single.tolist())
C = before[:1].copy(); top = C.copy(); top[0, 1] += 2 * float(np.abs(R[1]) @ hp) + 0.001     # one resting on it
single = BL.single_pieces(np.vstack([C, top]), np.stack([R, R]), np.stack([hp, hp]), np.array([True, False]),
                          [(np.vstack([C, top]), np.stack([R, R]), np.stack([hp, hp]))], ground)
check("a piece with another resting on it is not single (it keeps its rider's support)", not single[0])
C = before[:1].copy(); C[0, 1] += 0.1
check("a piece held 0.1 m above the ground is not single", not BL.single_pieces(C, RR[:1], HH[:1], np.ones(1, bool), [(C, RR[:1], HH[:1])], ground)[0])
check("the limits are the editor's constants: half for single pieces, nine tenths for safes and relics",
      abs(BL.PIECE_SINK_MAX - 0.5) < 1e-12 and abs(BL.SINK_MAX - 0.9) < 1e-12)

print("7. robustness")
G, Gc, ground = plane(0.0)
n = 2
R2 = np.ascontiguousarray(np.stack([rot(), rot()])); H2 = np.array([[1.0, 2.0, 1.0], [0.3, 0.25, 0.3]])
TS = np.full((NC, NC), -P.BIG); OLO = np.full((NC, NC), P.BIG); OHI = np.full((NC, NC), -P.BIG); S = Gc.copy()
o = [np.zeros(n) for _ in range(3)] + [np.zeros(n, np.int64), np.zeros(n), np.zeros(n, np.int64)]
P.pour(R2, H2, np.array([0.0, 30.0]), np.array([0.0, 0.0]), np.zeros((n, 1, 2)), np.ones(n, np.int64), np.zeros(n), np.ones(n),
       np.full(n, 0.4), np.ones(n, np.bool_), np.zeros(n, np.uint8), BL.SEAT_EMBED_MAX, G, G0, G0, GC, Gc, TS, S, OLO, OHI,
       X0, X0, CELL, 0.0, 0.0, 0.0, 0.5, 1.5, np.ones((40, 40), np.uint8), *o)
check("a piece whose target is off the pour grid falls back with its own height (on the ground), not the piece before it",
      o[3][1] == -1 and abs(o[1][1] - (ground(30.0, 0.0) + 0.25)) <= 1e-6, f"(y {o[1][1]:.3f}, the piece before {o[1][0]:.3f})")
yt, ys, ht = P.seat_floor(np.ascontiguousarray(rot(10)), np.array([0.5, 0.0, 0.5]), 0.0, 0.0, G, G0, G0, GC, P.SEAT_STEP)
check("a box with a zero half extent can be seated", np.isfinite([yt, ys, ht]).all(), (yt, ys, ht))
txt = BL.seat_deep_warning("relic:ActorRelic_Cleave", 0.41, 0.8, 12.34, -5.0)
m = re.match(js_regex("reaches deeper into the ground"), txt)
check("the deeper-than-the-limit warning names the object and its position in the form the problems list reads",
      bool(m) and m.group(1) == "relic:ActorRelic_Cleave" and float(m.group(4)) == 12.3 and float(m.group(5)) == -5.0, txt)

import shutil  # noqa: E402
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
