# SPDX-License-Identifier: GPL-3.0-or-later
"""Close neighbours share one footing (editor/foundations.py footing_groups, GitHub issue 12), and no building's
foundation reshapes the ground a neighbour stands on (apply, GitHub issue 43).

On made-up buildings (blocks of nine pieces on a sloping ground, with an uneven ground change under them so each gets
a foundation): a pair whose foundation cores touch shares one footing at the higher of their two lifts and keeps its
shipped height difference; a pair about 9 m apart keeps two footings; a chain of touching buildings is one group and
does not take in a building 9 m further on; a moved building without a pad is in a group, its lift measured from the
shipped ground where it now stands, and one with a pad is not; where foundations overlap, each ground node takes the
strongest one, so a neighbour's margin does not cover a building's own core, a padded neighbour's included; a building
with no foundation of its own keeps the ground it stands on when a padded neighbour's margin reaches it. Then the
rule version the build records.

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


def world(xs, z=80.0, moved=(), pads=()):
    """Buildings centred at x = xs (along z = 80), their Bodies and base. moved: indices moved 0.3 m along z; pads:
    indices with a pad switched on."""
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
    for k in pads:
        objs.setdefault(ids[k], {"x": float(c_old[k, 0]), "z": float(c_old[k, 2]), "yaw": 0.0})["pad"] = {"enabled": True}
    return B, base, {"objects": objs, "settings": {"foundation": "original"}}


# the change: a ridge rising along x, so neighbours get different footings (and more than 0.5 m spread under each)
PRE = H0 + 6.0 / (1 + np.exp(-(X - 60.0) / 8.0)) + 0.15 * np.sin(Z)


def planned(xs, moved=(), pads=(), pre=PRE):
    B, base, doc = world(xs, moved=moved, pads=pads)
    pl = FN.plan(doc, pre, base, B)
    ox = X0 + 0.5
    own = np.array([FN.bilinear(pre, ox, ox, 1.0, *pl.place[b].xz(B.c_old[b, 0], B.c_old[b, 2])) for b in range(B.nb)])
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
check("is in a group with its touching neighbour", [sorted(map(int, g)) for g in pl.groups] == [[0, 1]], pl.groups)
now = FN.bilinear(H0, X0 + 0.5, X0 + 0.5, 1.0, B.c_old[1, 0], B.c_old[1, 2] + 0.3)   # the shipped ground where it stands
check("its lift is measured from the shipped ground where it now stands", np.isclose(FN.shipped_ground(pl, B, 1), now)
      and not np.isclose(now, B.h0c[1]), (FN.shipped_ground(pl, B, 1), now, B.h0c[1]))
check("the two keep the height difference the shipped ground gives them, at the higher lift",
      np.isclose(pl.footing[1] - pl.footing[0], now - B.h0c[0]) and np.isclose(pl.footing[0] - B.h0c[0], max(lift[0], pl.footing[1] - now)),
      (pl.footing, now, B.h0c))
check("and comes after the unmoved one in the order (it loses an exact tie)", list(map(int, pl.order)) == [0, 1], pl.order)
B, base, pl, lift = planned(xs, moved=(1,), pads=(1,))
check("with a pad it keeps its own footing: no group", pl.groups == [], pl.groups)
check("  on the new ground at its centre", np.allclose(pl.footing - [B.h0c[0], now], lift + [0, B.h0c[1] - now]), (pl.footing, lift))

print("a padded building next to one without a pad (issue 43)")
xs = [56.0, 56.0 + 4.8 + 5.0]                   # 5 m between their walls: the pad's margin reaches the other one
B, base, pl, lift = planned(xs, pads=(0,))
check("both get a foundation, no group", pl.placed.all() and pl.groups == [], (pl.placed, pl.groups))
check("their footings differ (the test means something)", abs(lift[0] - lift[1]) > 0.5, lift)
H = PRE.copy()
FN.apply(H, X0 + 0.5, X0 + 0.5, 1.0, H0, pl, B)
sel = B.struct_sel[1]
under = FN.bilinear(H, X0 + 0.5, X0 + 0.5, 1.0, B.pos[sel, 0], B.pos[sel, 2])
want = pl.footing[1] + FN.bilinear(H0, X0 + 0.5, X0 + 0.5, 1.0, B.pos[sel, 0], B.pos[sel, 2]) - B.h0c[1]
check("the one without a pad stands on its own foundation under every piece", np.abs(under - want).max() < 0.02, np.abs(under - want).max())

print("a building with no foundation of its own next to a padded one (issue 43)")
# the ground changed only under the padded building (raised 3 m at its centre, x = 56, back to the shipped ground by
# x = 58.5): the other one, 5 m on (its pieces from x = 63.4), stands on unchanged ground and gets no foundation
PRE2 = H0 + 3.0 * (1 - FN.sstep(56.0, 58.5, X))
B, base, pl, lift = planned(xs, pads=(0,), pre=PRE2)
check("the padded one is placed, the other untouched", list(pl.placed) == [True, False] and not pl.follow[1], (pl.placed, pl.follow))
H = PRE2.copy()
FN.apply(H, X0 + 0.5, X0 + 0.5, 1.0, H0, pl, B)
s0, f0, f1 = FN.shape_of(B, 0, "original", pl.pads[0])
j0, j1, i0, i1, w0 = FN.footprint(B, 0, s0, pl.place[0], "original", f0, f1, H0, xc, xc, X0 + 0.5, X0 + 0.5, 1.0)[:5]
sel = B.struct_sel[1]
ii, jj = np.rint(B.pos[sel, 0] - X0 - 0.5).astype(int) - i0, np.rint(B.pos[sel, 2] - X0 - 0.5).astype(int) - j0
inside = (ii >= 0) & (ii < w0.shape[1]) & (jj >= 0) & (jj < w0.shape[0])
reach = float(w0[jj[inside], ii[inside]].max()) if inside.any() else 0.0
check("the padded one's margin reaches the other one's pieces (the test means something)", reach > 0.2, reach)
under = FN.bilinear(H, X0 + 0.5, X0 + 0.5, 1.0, B.pos[sel, 0], B.pos[sel, 2])
check("the untouched one keeps the ground it stands on under every piece",
      np.abs(under - FN.bilinear(PRE2, X0 + 0.5, X0 + 0.5, 1.0, B.pos[sel, 0], B.pos[sel, 2])).max() < 1e-9,
      np.abs(under - FN.bilinear(PRE2, X0 + 0.5, X0 + 0.5, 1.0, B.pos[sel, 0], B.pos[sel, 2])).max())
sel = B.struct_sel[0]
under = FN.bilinear(H, X0 + 0.5, X0 + 0.5, 1.0, B.pos[sel, 0], B.pos[sel, 2])
want = pl.footing[0] + FN.bilinear(H0, X0 + 0.5, X0 + 0.5, 1.0, B.pos[sel, 0], B.pos[sel, 2]) - B.h0c[0]
check("the padded one stands on its own foundation", np.abs(under - want).max() < 0.02, np.abs(under - want).max())
check("the ground between them changed (its margin still shapes the rest)", np.abs(H - PRE2)[78:83, 59:61].min() > 1.0,
      np.abs(H - PRE2)[78:83, 59:61].min())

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
check("the footing rule is version 4", FN.FOOTING_RULE == 4, FN.FOOTING_RULE)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
