# SPDX-License-Identifier: GPL-3.0-or-later
"""Close neighbours share one footing (editor/foundations.py footing_groups, GitHub issue 12).

On made-up buildings (blocks of nine pieces on a sloping ground, with an uneven ground change under them so each gets
a foundation): a pair whose foundation cores touch shares one footing at the higher of their two lifts and keeps its
shipped height difference; a pair about 9 m apart keeps two footings; a chain of touching buildings is one group and
does not take in a building 9 m further on; a moved building is never in a group; where foundations overlap, each
ground node takes the strongest one, so a neighbour's margin does not cover a building's own core. Then the rule
version the build records.

Needs nothing from the game. Run: python -I editor/tests/test_footing_groups.py
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

EDITOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EDITOR))
import foundations as FN  # noqa: E402
from ss import yaw_quat  # noqa: E402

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
H0 = 0.08 * X + 0.03 * Z                           # shipped ground: a gentle slope, so the buildings stand at different heights
HALF, STEP = 0.8, 1.6                              # each building: 3 x 3 pieces of 1.6 m, 4.8 m across


def world(xs, z=80.0, moved=()):
    """Buildings centred at x = xs (along z = 80), their Bodies and base. moved: indices moved 0.3 m along z."""
    ids = [f"building:L1:{k}" for k in range(len(xs))]
    pos, body = [], []
    for k, x in enumerate(xs):
        for a in (-STEP, 0, STEP):
            for b in (-STEP, 0, STEP):
                pos.append([x + a, 0.0, z + b]); body.append(k)
    pos = np.array(pos); body = np.array(body)
    gy = FN.bilinear(H0, X0 + 0.5, X0 + 0.5, 1.0, pos[:, 0], pos[:, 2])
    pos[:, 1] = gy + HALF
    c_old = np.stack([pos[body == k].mean(0) for k in range(len(xs))])
    h0c = FN.bilinear(H0, X0 + 0.5, X0 + 0.5, 1.0, c_old[:, 0], c_old[:, 2])
    rot = np.repeat(yaw_quat(0.0)[None], len(pos), 0)
    B = FN.Bodies(ids, body, np.ones(len(pos), bool), pos, rot, np.full((len(pos), 3), HALF), np.ones(len(pos), bool),
                  c_old, h0c, H0, (X0 + 0.5, X0 + 0.5, 1.0))
    base = SimpleNamespace(objects={i: {"x": float(c_old[k, 0]), "z": float(c_old[k, 2]), "yaw": 0.0} for k, i in enumerate(ids)},
                           xc=xc, zc=xc, x0=X0, z0=X0, H0=H0)
    objs = {ids[k]: {"x": float(c_old[k, 0]), "z": float(c_old[k, 2]) + 0.3, "yaw": 0.0} for k in moved}
    return B, base, {"objects": objs, "settings": {"foundation": "original"}}


# the change: a ridge rising along x, so neighbours get different footings (and more than 0.5 m spread under each)
PRE = H0 + 6.0 / (1 + np.exp(-(X - 60.0) / 8.0)) + 0.15 * np.sin(Z)


def planned(xs, moved=()):
    B, base, doc = world(xs, moved=moved)
    pl = FN.plan(doc, PRE, base, B)
    ox = X0 + 0.5
    own = np.array([FN.bilinear(PRE, ox, ox, 1.0, *pl.place[b].xz(B.c_old[b, 0], B.c_old[b, 2])) for b in range(B.nb)])
    return B, base, pl, own - B.h0c


def gap(a, b):
    """Gap between the two buildings' outer piece faces, in m."""
    return abs(b - a) - 2 * (STEP + HALF)


print("a pair whose cores touch")
xs = [56.0, 56.0 + 4.8 + 1.5]                   # 1.5 m between their walls
B, base, pl, lift = planned(xs)
check(f"both get a foundation (gap {gap(*xs):.1f} m)", pl.placed.all(), pl.placed)
check("one group of the two", [sorted(map(int, g)) for g in pl.groups] == [[0, 1]], pl.groups)
check("their own lifts differ (the test means something)", abs(lift[0] - lift[1]) > 0.5, lift)
shared = pl.footing - B.h0c
check("one shared lift: the higher of the two", np.allclose(shared, lift.max()), (shared, lift))
check("the shipped height difference is kept", np.isclose(pl.footing[1] - pl.footing[0], B.h0c[1] - B.h0c[0]),
      (pl.footing, B.h0c))

print("a pair about 9 m apart")
xs = [56.0, 56.0 + 4.8 + 9.0]
B, base, pl, lift = planned(xs)
check(f"both get a foundation (gap {gap(*xs):.1f} m)", pl.placed.all(), pl.placed)
check("no group", pl.groups == [], pl.groups)
check("each on the new ground at its own centre", np.allclose(pl.footing - B.h0c, lift), (pl.footing - B.h0c, lift))
# their feathered margins overlap; the lower one's core keeps its own foundation, whatever the order
H = PRE.copy()
FN.apply(H, X0 + 0.5, X0 + 0.5, 1.0, H0, pl, B)
lo = int(np.argmin(pl.footing - B.h0c)); hi = 1 - lo
gc = FN.bilinear(H, X0 + 0.5, X0 + 0.5, 1.0, B.c_old[lo, 0], B.c_old[lo, 2])
check("the margins overlap (the test means something)", abs(xs[1] - xs[0]) - 2 * 1.6 - 2 * 1.13 < FN.ORIGINAL_FEATHER[1] * 2)
check("the lower building's centre stands on its own footing, not its neighbour's",
      abs(gc - pl.footing[lo]) < 0.02, (gc, pl.footing[lo], pl.footing[hi]))
sel = B.struct_sel[lo]
under = FN.bilinear(H, X0 + 0.5, X0 + 0.5, 1.0, B.pos[sel, 0], B.pos[sel, 2])
want = pl.footing[lo] + FN.bilinear(H0, X0 + 0.5, X0 + 0.5, 1.0, B.pos[sel, 0], B.pos[sel, 2]) - B.h0c[lo]
check("  and so does the ground under each of its pieces", np.abs(under - want).max() < 0.02, np.abs(under - want).max())

print("a chain")
xs = [40.0 + 6.3 * k for k in range(4)] + [40.0 + 6.3 * 3 + 4.8 + 9.0]   # four touching (1.5 m gaps), a fifth 9 m on
B, base, pl, lift = planned(xs)
check("all five get a foundation", pl.placed.all(), pl.placed)
check("the touching four are one group, the fifth is not in it", [sorted(map(int, g)) for g in pl.groups] == [[0, 1, 2, 3]], pl.groups)
check("the group's ends are further apart than 9 m (joined through the middle ones)", gap(xs[0], xs[3]) > 9, gap(xs[0], xs[3]))
check("the group shares its highest lift", np.allclose((pl.footing - B.h0c)[:4], lift[:4].max()), ((pl.footing - B.h0c)[:4], lift[:4]))
check("the fifth keeps its own", np.isclose(pl.footing[4] - B.h0c[4], lift[4]), (pl.footing[4] - B.h0c[4], lift[4]))

print("a moved building")
xs = [56.0, 56.0 + 6.3]
B, base, pl, lift = planned(xs, moved=(1,))
check("is not in a group with its touching neighbour", pl.groups == [], pl.groups)
check("and is shaped last", list(map(int, pl.order)) == [0, 1], pl.order)

print("where the cores stop touching")
grouped = []
for g in np.arange(1.0, 9.01, 0.5):
    B, base, pl, _ = planned([56.0, 56.0 + 4.8 + g])
    grouped.append((float(g), bool(pl.groups)))
last = max((g for g, k in grouped if k), default=None)
check("grouped up to a gap of a few metres, never beyond 6 m", last is not None and 2.0 <= last <= 6.0 and
      all(k == (g <= last) for g, k in grouped), grouped)
print(f"  pairs share a footing up to a gap of {last} m between their walls")

print("the rule version")
check("the footing rule is version 2", FN.FOOTING_RULE == 2, FN.FOOTING_RULE)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
