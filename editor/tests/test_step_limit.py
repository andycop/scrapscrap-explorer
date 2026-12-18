# SPDX-License-Identifier: GPL-3.0-or-later
"""Footing rule 4 (editor/foundations.py): the distance from a ground sample to a building counts every piece, and the
editor's step limit eases the ground a foundation holds outside the pieces. The limit is the editor's own choice.

On made-up pieces and grounds:
  piece_distance  equals the plain smallest over all pieces (1 to 2,500 pieces, some with a long reach), also where
                  the 16 nearest centres alone give another answer; a building with one long piece has no jump in
                  its blend weight between neighbouring samples.
  under_pieces    equals a plain point-in-box test for boxes turned about the vertical; with a margin it takes in every
                  point within the margin of a box; a tilted box's outline lies inside its extent along x and z.
  limit_steps     a wall in free ground becomes a slope within the limit: no step with a free node over it; nodes that
                  are not free keep their heights to the bit; ground within the limit already keeps its heights to
                  the bit; a single spike goes; applying it twice changes nothing. Where fixed nodes on both sides
                  leave no room, the free nodes between them take an even slope with no wall, and the rest holds.
  apply           with "original": the samples of every grid cell a piece's box touches are the same to the bit as
                  without the limit, and so is the ground under any point of a piece; ground no foundation holds and
                  ground a building without a foundation of its own keeps are the same to the bit; the held ground
                  between has no step over 45 degrees; a second pass changes nothing; ground apply is told to keep
                  (the base's plateau, in compose) is not eased. With "surface" nothing is eased.

Needs nothing from the game. Run: python -I editor/tests/test_step_limit.py
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

EDITOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EDITOR))
import foundations as FN  # noqa: E402
from ss import yaw_quat, quat_mul  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def plain_distance(mx, mz, reach, x, z):
    d = np.full(len(x), np.inf)
    for k in range(len(mx)):
        d = np.minimum(d, np.hypot(x - mx[k], z - mz[k]) - reach[k])
    return d


def nearest16(mx, mz, reach, x, z):
    """The distance as footing rule 3 took it: over the 16 nearest piece centres only."""
    dist = np.hypot(x[:, None] - mx, z[:, None] - mz)
    near = np.argsort(dist, 1)[:, :16]
    return (np.take_along_axis(dist, near, 1) - reach[near]).min(1)


def steps(A):
    """Per pair of neighbouring nodes (along x, along z, both diagonals): the step per cell of way, with the slices of
    its two nodes."""
    nj, ni = A.shape
    for dj, di, wt in ((0, 1, 1.0), (1, 0, 1.0), (1, 1, 2 ** 0.5), (1, -1, 2 ** 0.5)):
        a = (slice(0, nj - dj), slice(max(-di, 0), ni - max(di, 0))); b = (slice(dj, nj), slice(max(di, 0), ni + min(di, 0)))
        yield np.abs(A[a] - A[b]) / wt, a, b


def worst_step(A, m, both=False):
    """The largest step per cell between neighbours of which one (both: each) is marked in m."""
    out = 0.0
    for s, a, b in steps(A):
        sel = (m[a] & m[b]) if both else (m[a] | m[b])
        if sel.any():
            out = max(out, float(s[sel].max()))
    return out


rng = np.random.default_rng(7)

print("the distance to a building counts every piece")
worst = 0.0
for n in (1, 5, 16, 17, 300, 2500):
    mx, mz = rng.uniform(-20, 20, n), rng.uniform(-20, 20, n)
    reach = np.where(rng.random(n) < 0.05, rng.uniform(3, 13, n), rng.uniform(0.2, 1.5, n))
    x, z = rng.uniform(-45, 45, 4000), rng.uniform(-45, 45, 4000)
    worst = max(worst, float(np.abs(FN.piece_distance(mx, mz, reach, x, z) - plain_distance(mx, mz, reach, x, z)).max()))
check("equal to the plain smallest over all pieces, for 1 to 2,500 pieces", worst < 1e-9, worst)
# 40 small pieces in a clump and one 12 m piece 15 m away: near the long piece's end the 16 nearest centres miss it
mx = np.r_[rng.uniform(-2, 2, 40), 15.0]; mz = np.r_[rng.uniform(-2, 2, 40), 0.0]; reach = np.r_[np.full(40, 0.5), 12.0]
x = np.linspace(3.2, 7.0, 39); z = np.zeros(39)
d, ref, old = FN.piece_distance(mx, mz, reach, x, z), plain_distance(mx, mz, reach, x, z), nearest16(mx, mz, reach, x, z)
check("the 16 nearest centres alone miss the long piece there (the test means something)", np.abs(old - ref).max() > 1.0,
      np.abs(old - ref).max())
check("  and piece_distance does not", np.abs(d - ref).max() < 1e-9, np.abs(d - ref).max())
check("  inside the long piece's circle the distance is negative", (d < 0).all(), d.max())

N, X0 = 120, 0.0
xc = X0 + np.arange(N) + 0.5
X, Z = np.meshgrid(xc, xc)


def world(pieces, H0, moved=(), pads=(), mode="original"):
    """Buildings from pieces [(body, x, z, half x, half y, half z, yaw degrees)], standing on H0. Their Bodies, base
    and level document. pads: bodies with a pad on (they get a foundation); moved: bodies moved 0.3 m along z."""
    body = np.array([p[0] for p in pieces]); nb = int(body.max()) + 1
    ids = [f"building:L1:{k}" for k in range(nb)]
    pos = np.array([[p[1], 0.0, p[2]] for p in pieces], float)
    half = np.array([p[3:6] for p in pieces], float)
    pos[:, 1] = FN.bilinear(H0, X0 + 0.5, X0 + 0.5, 1.0, pos[:, 0], pos[:, 2]) + half[:, 1]
    rot = np.stack([yaw_quat(p[6]) for p in pieces])
    c_old = np.stack([pos[body == k].mean(0) for k in range(nb)])
    h0c = FN.bilinear(H0, X0 + 0.5, X0 + 0.5, 1.0, c_old[:, 0], c_old[:, 2])
    B = FN.Bodies(ids, body, np.ones(len(pos), bool), pos, rot, half, np.ones(len(pos), bool), c_old, h0c, H0,
                  (X0 + 0.5, X0 + 0.5, 1.0))
    base = SimpleNamespace(objects={i: {"x": float(c_old[k, 0]), "z": float(c_old[k, 2]), "yaw": 0.0} for k, i in enumerate(ids)},
                           xc=xc, zc=xc, x0=X0, z0=X0, H0=H0)
    objs = {ids[k]: {"x": float(c_old[k, 0]), "z": float(c_old[k, 2]) + 0.3, "yaw": 0.0} for k in moved}
    for k in pads:
        objs.setdefault(ids[k], {"x": float(c_old[k, 0]), "z": float(c_old[k, 2]), "yaw": 0.0})["pad"] = {"enabled": True}
    return B, base, {"objects": objs, "settings": {"foundation": mode}}


FLAT = np.zeros((N, N))
B, base, doc = world([(0, 40.0 + 1.6 * a, 60.0 + 1.6 * b, 0.8, 0.8, 0.8, 0.0) for a in range(3) for b in range(3)]
                     + [(0, 62.0, 60.0, 12.0, 0.3, 0.3, 0.0)], FLAT, pads=(0,))
pl = FN.plan(doc, FLAT, base, B)
s0, f0, f1 = FN.shape_of(B, 0, "original", pl.pads[0])
w = FN.footprint(B, 0, s0, pl.place[0], "original", f0, f1, FLAT, xc, xc, X0 + 0.5, X0 + 0.5, 1.0)[4]
jump = max(float(np.abs(np.diff(w, axis=0)).max()), float(np.abs(np.diff(w, axis=1)).max()))
check("a building with one long piece: its blend weight has no jump between neighbouring samples",
      jump <= 1.5 / (f1 - f0) + 1e-9, jump)

print("under a piece: the outline of its box seen from above")
pieces = [(0, 30.0, 30.0, 4.0, 0.5, 1.0, 0.0), (0, 50.0, 40.0, 6.0, 0.4, 0.7, 35.0), (0, 44.0, 60.0, 0.3, 0.3, 5.0, -70.0)]
B, base, doc = world(pieces, FLAT, pads=(0,))
p = FN.plan(doc, FLAT, base, B).place[0]
px, pz = rng.uniform(15, 70, 60000), rng.uniform(15, 75, 60000)
got = FN.under_pieces(B, B.body_sel[0], p, px, pz)


def box_distance(q, x, z):
    """Distance from (x, z) to the box of piece q seen from above (0 inside), for a box turned about the vertical: its
    outline's sides along the box's own x and z axes laid flat."""
    R = FN.rot_rows(B.rot[[q]])[0]
    ax, az = R[[0, 2], 0], R[[0, 2], 2]
    u = (x - B.pos[q, 0]) * ax[0] + (z - B.pos[q, 2]) * ax[1]; v = (x - B.pos[q, 0]) * az[0] + (z - B.pos[q, 2]) * az[1]
    return np.hypot(np.maximum(np.abs(u) - B.half[q, 0], 0), np.maximum(np.abs(v) - B.half[q, 2], 0))


dist = np.min([box_distance(q, px, pz) for q in range(len(pieces))], 0)
check("equal to a plain point-in-box test for boxes turned about the vertical", np.array_equal(got, dist <= 1e-12),
      int((got != (dist <= 1e-12)).sum()))
check("  some points are under a piece and most are not (the test means something)", 200 < got.sum() < 20000, int(got.sum()))
wide = FN.under_pieces(B, B.body_sel[0], p, px, pz, 0.8)
check("with a margin: every point within the margin of a box counts", wide[dist <= 0.8].all(), int((~wide[dist <= 0.8]).sum()))
check("  and none further than the margin times the square root of 2 (a corner)", not wide[dist > 0.8 * 2 ** 0.5 + 1e-9].any(),
      float(dist[wide].max()))
tilt = quat_mul(yaw_quat(30.0), np.array([np.sin(0.35), 0.0, 0.0, np.cos(0.35)]))      # turned, then tipped about its x axis
Bt = FN.Bodies(["building:L1:0"], [0], [True], [[40.0, 2.0, 40.0]], [tilt / np.linalg.norm(tilt)], [[5.0, 0.5, 2.0]], [True],
               [[40.0, 2.0, 40.0]], [0.0], FLAT, (X0 + 0.5, X0 + 0.5, 1.0))
gt = FN.under_pieces(Bt, Bt.body_sel[0], p, px, pz)
ext = np.abs(Bt.R[0][[0, 2], :] * Bt.half[0]).sum(1)
corners = Bt.pos[0] + (np.array([[a, b, c] for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]) * Bt.half[0]) @ Bt.R[0].T
ins = FN.under_pieces(Bt, Bt.body_sel[0], p, corners[:, 0], corners[:, 2], 1e-9)
check("a tilted box: all eight corners are under it, and nothing outside its extent along x and z is",
      ins.all() and not gt[(np.abs(px - 40) > ext[0]) | (np.abs(pz - 40) > ext[1])].any() and gt.sum() > 100, (ins, int(gt.sum())))

print("the step limit on a made-up ground")
C_ = 0.5                                                 # grid spacing: the limit is then 0.5 m per step at 45 degrees
LIM = C_ * np.tan(np.radians(FN.STEP_LIMIT_DEG))
G = np.zeros((80, 120)); G[:, 60:] = 9.0                 # a 9 m wall down the middle
G += 0.02 * np.sin(np.arange(120) * 0.7)[None, :]        # with a little relief, well within the limit
free = np.zeros(G.shape, bool); free[:, 10:110] = True     # fixed: the low ground on the left, the high on the right
H = G.copy()
st = FN.limit_steps(H, free, C_)
check("no step that has a free node is over the limit", worst_step(H, free) <= LIM + 1e-9, (worst_step(H, free), LIM))
check("  before, the wall was (the test means something)", worst_step(G, free) > 8.9, worst_step(G, free))
check("the nodes that are not free keep their heights to the bit", np.array_equal(H[~free], G[~free]))
far = free.copy(); far[:, 40:80] = False                 # further from the wall than its height at 45 degrees
check("free ground already within the limit keeps its heights to the bit", np.array_equal(H[far], G[far]) and far.sum() > 1000)
check("the wall became a slope centred on it, half as steep as the limit, reaching the wall's height to each side",
      abs(H[40, 59] + H[40, 60] - 9.0) < 0.1 and abs(H[40, 51] - H[40, 50] - LIM / 2) < 0.02 and abs(H[40, 70] - H[40, 69] - LIM / 2) < 0.02
      and abs(H[40, 41] - G[40, 41]) < 1e-9 and abs(H[40, 43] - G[40, 43]) > 0.1, (H[40, 59], H[40, 60], H[40, 50], H[40, 51]))
check("the figures say so", st["changed"] > 0 and st["over_limit"] == 0 and st["even_slope"] == 0 and st["limit_deg"] == 45.0
      and abs(st["max_change_m"] - np.abs(H - G).max()) < 1e-12, st)
H2 = H.copy()
st2 = FN.limit_steps(H2, free, C_)
check("applying it twice changes nothing", np.array_equal(H2, H) and st2["changed"] == 0, (np.abs(H2 - H).max(), st2))
S_ = np.zeros((40, 40)); S_[20, 20] = 21.6               # a single sample far above its neighbours
Hs = S_.copy(); fr = np.zeros(S_.shape, bool); fr[10:30, 10:30] = True
FN.limit_steps(Hs, fr, C_)
check("a single spike goes: it and its neighbours end within the limit of each other", worst_step(Hs, fr) <= LIM + 1e-9
      and Hs[20, 20] < 11 and np.array_equal(Hs[~fr], S_[~fr]), (Hs[20, 20], worst_step(Hs, fr)))
R_ = rng.uniform(-3, 3, (60, 60)); fr = rng.random((60, 60)) < 0.6
Hr = R_.copy(); FN.limit_steps(Hr, fr, C_); Hr2 = Hr.copy(); FN.limit_steps(Hr2, fr, C_)
check("a rough ground with a random choice of free nodes: the others keep their heights to the bit, nothing leaves the "
      "range of heights, twice changes nothing", np.array_equal(Hr[~fr], R_[~fr]) and Hr.min() >= R_.min() and Hr.max() <= R_.max()
      and np.array_equal(Hr2, Hr), np.abs(Hr2 - Hr).max())
Hn = G.copy(); none = FN.limit_steps(Hn, np.zeros(G.shape, bool), C_)
check("no free node: nothing changes", np.array_equal(Hn, G) and none["changed"] == 0)
H60 = G.copy(); FN.limit_steps(H60, free, C_, deg=60.0)
check("another angle can be asked for: the slope is half as steep as that one", abs(H60[40, 56] - H60[40, 55] - C_ * np.tan(np.radians(60.0)) / 2) < 0.02,
      H60[40, 56] - H60[40, 55])

print("where the fixed ground leaves no room")
K = np.zeros((40, 60)); K[:, 30:] = 12.0                 # fixed ground 12 m apart in height, 6 free nodes (3.5 m of way) between
fr = np.zeros(K.shape, bool); fr[:, 27:33] = True
Hk = K.copy(); sk = FN.limit_steps(Hk, fr, C_)
row = Hk[20, 26:34]
check("the fixed nodes keep their heights to the bit", np.array_equal(Hk[~fr], K[~fr]))
check("the free nodes between take an even slope: every step the same, none of it a wall",
      np.ptp(np.diff(row)) < 1e-6 and abs(np.diff(row)[0] - 12.0 / 7) < 1e-6, np.diff(row))
check("the figures count them", sk["even_slope"] == fr.sum() and sk["over_limit"] == fr.sum(), sk)
Hk2 = Hk.copy(); FN.limit_steps(Hk2, fr, C_)
check("applying it twice changes nothing", np.array_equal(Hk2, Hk), np.abs(Hk2 - Hk).max())
M_ = np.zeros((60, 120)); M_[:, 20:] = 12.0; M_[:, 60:] = 12.0 + 6.0 * (np.arange(60, 120) >= 90)
fr = np.zeros(M_.shape, bool); fr[:, 17:23] = True; fr[:, 40:118] = True      # a tight gap at x 20, a wide one with a 6 m wall
Hm = M_.copy(); sm = FN.limit_steps(Hm, fr, C_)
wide = np.zeros(M_.shape, bool); wide[:, 40:118] = True
check("a tight gap and a wide patch together: the wide patch is all within the limit, the gap an even slope",
      worst_step(Hm, wide) <= LIM + 1e-9 and sm["even_slope"] == 60 * 6 and np.ptp(np.diff(Hm[30, 16:24])) < 1e-6, sm)

print("the foundations with the limit (apply, \"original\")")
# shipped ground: a 10 m cliff along x = 60 (2 m wide), a little slope; the level's ground is flat. Building 0 stands at
# the cliff's foot with a pad (it gets a foundation and brings the cliff), building 1 stands far off, untouched.
H0 = 10.0 * FN.sstep(59.0, 61.0, X) + 0.02 * Z
PRE = np.full((N, N), 3.0)
hut = [(0, 50.0 + 1.6 * a, 60.0 + 1.6 * b, 0.8, 0.8, 0.8, 0.0) for a in range(3) for b in range(3)]
beam = [(0, 55.0, 52.0, 3.0, 0.3, 0.3, 45.0)]            # a long piece turned 45 degrees: its box is far smaller than its circle
B, base, doc = world(hut + beam + [(1, 20.0 + 1.6 * a, 100.0 + 1.6 * b, 0.8, 0.8, 0.8, 0.0) for a in range(3) for b in range(3)],
                     H0, pads=(0,))
PRE[90:, :40] = H0[90:, :40]                             # building 1's ground is as shipped: no foundation of its own
pl = FN.plan(doc, PRE, base, B)
check("building 0 gets a foundation, building 1 none (the test means something)", list(pl.placed) == [True, False], pl.placed)
H = PRE.copy()
out = FN.apply(H, X0 + 0.5, X0 + 0.5, 1.0, H0, pl, B)
real = FN.limit_steps
FN.limit_steps = lambda H, free, c, deg=None: {}         # the same foundations without the limit
try:
    HN = PRE.copy(); FN.apply(HN, X0 + 0.5, X0 + 0.5, 1.0, H0, pl, B)
finally:
    FN.limit_steps = real
eased, sl = out["eased"], out["step_limit"]
check("without the limit the held ground has the cliff (the test means something)", worst_step(HN, eased) > 3.0, worst_step(HN, eased))
check("with it, no step on the eased ground is over 45 degrees", worst_step(H, eased) <= 1.0 + 1e-9 and sl["over_limit"] == 0
      and sl["changed"] > 100, (worst_step(H, eased), sl))
gx, gz = np.meshgrid(np.arange(40.0, 70.0, 0.05), np.arange(40.0, 80.0, 0.05))
gx, gz = gx.ravel(), gz.ravel()
on = FN.under_pieces(B, B.body_sel[0], pl.place[0], gx, gz)                    # points under a piece of building 0
cells = np.zeros((N, N), bool)
ci, cj = np.floor(gx[on] - X0 - 0.5).astype(int), np.floor(gz[on] - X0 - 0.5).astype(int)
for dj in (0, 1):
    for di in (0, 1):
        cells[cj + dj, ci + di] = True                   # the four samples of each grid cell such a point lies in
check("the samples of every grid cell a piece's box touches are the same to the bit as without the limit",
      np.array_equal(H[cells], HN[cells]) and cells.sum() > 40 and not (eased & cells).any(), int((H[cells] != HN[cells]).sum()))
check("  so the ground under any point of a piece is the same to the bit",
      np.array_equal(FN.bilinear(H, X0 + 0.5, X0 + 0.5, 1.0, gx[on], gz[on]), FN.bilinear(HN, X0 + 0.5, X0 + 0.5, 1.0, gx[on], gz[on])))
s0, f0, f1 = FN.shape_of(B, 0, "original", pl.pads[0])
j0, j1, i0, i1, w0, _, d0 = FN.footprint(B, 0, s0, pl.place[0], "original", f0, f1, H0, xc, xc, X0 + 0.5, X0 + 0.5, 1.0)
circ = np.zeros((N, N), bool); circ[j0:j1, i0:i1] = d0 <= 0
check("  the long piece's circle holds samples that are not under its box, and those are eased (the test means something)",
      (circ & eased).sum() > 5, int((circ & eased).sum()))
held = np.zeros((N, N), bool); held[j0:j1, i0:i1] = w0 > 0
s1 = FN.shape_of(B, 1, "original", pl.pads[1])
k0, k1, l0, l1, w1 = FN.footprint(B, 1, s1[0], pl.place[1], "original", s1[1], s1[2], H0, xc, xc, X0 + 0.5, X0 + 0.5, 1.0)[:5]
kept = np.zeros((N, N), bool); kept[k0:k1, l0:l1] = w1 > 0
check("ground no foundation holds is the same to the bit as before the foundations", np.array_equal(H[~held & ~kept], PRE[~held & ~kept])
      and (~held).sum() > 5000)
check("ground a building without a foundation of its own keeps is the same to the bit, and none of it is eased",
      np.array_equal(H[kept & ~held], PRE[kept & ~held]) and not (eased & kept & ~held).any() and kept.sum() > 100)
check("only eased samples differ from the foundations without the limit", np.array_equal(H[~eased], HN[~eased]))
H2 = H.copy(); st2 = FN.limit_steps(H2, eased, 1.0)
check("a second pass of the limit changes nothing", np.array_equal(H2, H) and st2["changed"] == 0, st2)
keep = (X > 56.0) & (Z > 62.0)                           # ground apply is told to leave alone (compose: the base's plateau)
HK = PRE.copy(); ok_ = FN.apply(HK, X0 + 0.5, X0 + 0.5, 1.0, H0, pl, B, keep=keep)
check("ground apply is told to keep is the same to the bit as without the limit, and the rest is still eased",
      np.array_equal(HK[keep], HN[keep]) and (keep & eased).sum() > 20 and not (ok_["eased"] & keep).any()
      and ok_["step_limit"]["changed"] > 50, ((keep & eased).sum(), ok_["step_limit"]))
B2, base2, doc2 = world(hut + beam, H0, pads=(0,), mode="surface")
pl2 = FN.plan(doc2, PRE, base2, B2)
HS = PRE.copy(); o2 = FN.apply(HS, X0 + 0.5, X0 + 0.5, 1.0, H0, pl2, B2)
check("with \"surface\" nothing is eased", "step_limit" not in o2 and "eased" not in o2, list(o2))

print("the rule version")
check("the footing rule is version 4", FN.FOOTING_RULE == 4, FN.FOOTING_RULE)
check("the limit is 45 degrees and keeps the samples of every cell a piece touches", FN.STEP_LIMIT_DEG == 45.0
      and abs(FN.STEP_KEEP_CELLS - 2 ** 0.5) < 1e-12, (FN.STEP_LIMIT_DEG, FN.STEP_KEEP_CELLS))

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
