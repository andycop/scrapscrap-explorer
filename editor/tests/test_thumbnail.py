# SPDX-License-Identifier: GPL-3.0-or-later
"""The shaded ground of a level's pictures (editor/thumbnail.py), which the world file's picture
(worldfile.render_preview) and the build's picture (tools/build_level.py preview) both draw from. Everything checked
here is the editor's own drawing and the editor's own choices.

On made-up height grids:
  blur        equals the plain average it stands for; keeps a level grid level; radius 0 changes nothing.
  play area   the disc round the base, also for a base moved to the edge of the map and for the build's finer grid.
  tone        runs from 0 to 1 and never falls as the ground rises; a level map, a map of ripples, a rugged map, a
              map raised to the top of the height range and a pit away from the base all give finite tones with no
              division by a tiny range; a flat play area is not stretched (the smallest range); high ground outside
              the play area takes at most 30 % of the tones and ground below it at most 1 part in 11, and neither
              gets more tone per metre than the play area; with the base in the high ground the range widens.
  ground      finite colours of the right shape; a low mesa on a plain inside high outer ground stands out far more
              than with the tones spread over the whole map; no made-up map comes out all dark or blown out; a
              coarser grid of the same ground gives about the same picture.
  the same bytes everywhere: the colours of one made-up map, to the last bit of the float64 values and as the 8-bit
              values a picture is made from, equal the values pinned here (MEASURED on Linux; the hosted Windows and
              macOS runs check theirs against them).
  both picture functions take their ground from thumbnail.ground.

Needs nothing from the game. Run: python -I editor/tests/test_thumbnail.py
"""
import hashlib
import sys
from pathlib import Path

import numpy as np

EDITOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EDITOR))
import thumbnail as T  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


N = 600
DARK, LIGHT = (62, 66, 70), (214, 210, 196)
I, J = np.meshgrid(np.arange(N), np.arange(N))            # column (x) and row (z) numbers
X0 = Z0 = -300.0                                          # the made-up map: 600 m square, 1 m cells, centre 0, 0
X, Z = X0 + 0.5 + I, Z0 + 0.5 + J
U = np.maximum(np.abs(X), np.abs(Z)) / 300.0              # 0 at the centre, 1 at the edge


def outer(height=88.0):
    """High ground round a level middle: nothing within 190 m of the centre, `height` at the edge, with ridges."""
    w = np.clip((U - 0.62) / 0.38, 0.0, 1.0)
    return height * w * w + 6.0 * w * (((I * 7 + J * 13) % 23) / 23.0)


def luma(col):
    c = np.clip(col, 0, 255)
    return c[..., 0] * 0.299 + c[..., 1] * 0.587 + c[..., 2] * 0.114


def ground(H, base=(0.0, 0.0), cell=1.0, x0=X0 + 0.5, z0=Z0 + 0.5):
    return T.ground(H, cell, x0, z0, base, DARK, LIGHT)


def mask(base=(0.0, 0.0)):
    return T.play_mask((N, N), 1.0, X0 + 0.5, Z0 + 0.5, base)


print("blur")
rng = np.random.default_rng(5)
A = rng.integers(-50, 50, (40, 30)).astype(np.float64)
r = 3


def plain(A, r):
    for axis in (0, 1):
        for _ in range(3):
            P = np.pad(A, [(r, r) if a == axis else (0, 0) for a in (0, 1)], mode="edge")
            A = np.mean([np.take(P, np.arange(k, k + A.shape[axis]), axis=axis) for k in range(2 * r + 1)], axis=0)
    return A


check("equals the plain average of 2 r + 1 cells, three times along each axis, edge cells repeated",
      np.allclose(T.blur(A, r), plain(A, r), atol=1e-9), float(np.abs(T.blur(A, r) - plain(A, r)).max()))
check("a level grid stays level", np.allclose(T.blur(np.full((50, 60), -18.25), 16), -18.25, atol=1e-9))
check("radius 0 changes nothing, and gives a copy", np.array_equal(T.blur(A, 0), A) and T.blur(A, 0) is not A)
check("a radius wider than the grid still gives finite values of the grid's shape",
      T.blur(A, 100).shape == A.shape and np.isfinite(T.blur(A, 100)).all())

print("play area")
m = mask()
check("the disc round the base: the cells within the radius, no others",
      np.array_equal(m, np.hypot(X, Z) <= T.PLAY_RADIUS_M) and m.sum() > 0)
check("its size is about the disc's area", abs(m.sum() - np.pi * T.PLAY_RADIUS_M ** 2) < 0.01 * np.pi * T.PLAY_RADIUS_M ** 2)
mc = mask((274.0, -274.0))
check("a base at the corner of the map still has cells, about a quarter of the disc or more",
      mc.sum() > 0.25 * m.sum() and mc[J[:, 0] < 300][:, :300].sum() == 0, int(mc.sum()))
fine = T.play_mask((1025, 1025), 600 / 1024, X0, Z0, (0.0, 0.0))
check("on the build's finer grid (1025 samples over 600 m) it covers the same ground",
      abs(fine.sum() * (600 / 1024) ** 2 - m.sum()) < 0.01 * m.sum())
check("a mask with no cells means the whole grid",
      T.tone_range(outer(), np.zeros((N, N), bool)) == T.tone_range(outer(), np.ones((N, N), bool)))

print("tone")
flat = np.full((N, N), -18.0)
ripples = -18.0 + 0.3 * (((I * 5 + J * 3) % 7) / 7.0)
mesa = np.where((np.abs(X - 40) < 30) & (np.abs(Z + 20) < 12), 8.0, 0.0) - 18.0      # 8 m high, as a letter's stroke
rugged = -18.0 + 60.0 * (((I // 15 + J // 15) % 2) * 1.0) + outer()
pit = -18.0 + outer() - 60.0 * np.clip((60.0 - np.hypot(X - 150, Z - 150)) / 30.0, 0.0, 1.0)
CASES = {
    "a level map": flat,
    "a map of 0.3 m ripples": ripples,
    "a plain inside high outer ground": -18.0 + outer(),
    "the same with a low mesa": mesa + outer(),
    "a rugged map (60 m steps)": rugged,
    "a map at the top of the height range": 559.0 + 0.0 * flat,
    "a map at the bottom of the height range": -140.0 + outer(),
    "a pit away from the base": pit,
    "a plateau round the base, lower ground outside": -18.0 + 80.0 * np.clip((230.0 - np.hypot(X, Z)) / 30.0, 0.0, 1.0),
}
for name, H in CASES.items():
    t = T.tone(H, mask())
    order = np.argsort(H, axis=None, kind="stable")
    check(f"{name}: finite, from 0 to 1, never falling as the ground rises",
          np.isfinite(t).all() and t.min() >= 0.0 and t.max() <= 1.0 and (np.diff(t.ravel()[order]) >= -1e-12).all(),
          (float(t.min()), float(t.max())))
    LO, lo, hi, HI = T.tone_range(H, mask())
    check(f"{name}: the play range is at least the smallest range wide, inside the whole map's",
          hi - lo >= T.PLAY_MIN_SPAN_M and LO <= lo < hi <= HI, (LO, lo, hi, HI))
check("a level map: one tone, the darkest", np.ptp(T.tone(flat, mask())) == 0.0 and T.tone(flat, mask()).max() == 0.0)
check("ripples of 0.3 m on a flat play area are not stretched: under 2 % of the tones",
      np.ptp(T.tone(ripples, mask())) <= 0.3 / T.PLAY_MIN_SPAN_M + 1e-12, float(np.ptp(T.tone(ripples, mask()))))
H = -18.0 + outer()
t = T.tone(H, mask())
LO, lo, hi, HI = T.tone_range(H, mask())
check("high ground outside the play area takes 30 % of the tones, the play range 70 %",
      abs(t[H <= hi].max() - 0.7) < 0.01 and t.max() > 0.99, float(t[H <= hi].max()))
t8 = T.tone(mesa + outer(), mask())
check("a mesa 8 m high gets a third of the play range's tones (it had under a tenth of the whole map's)",
      abs((t8[mesa > -11].min() - t8[m & (mesa < -17)].max()) - 0.7 * 8.0 / T.PLAY_MIN_SPAN_M) < 0.01,
      float(t8[mesa > -11].min() - t8[m & (mesa < -17)].max()))
for name, H in CASES.items():
    LO, lo, hi, HI = T.tone_range(H, mask())
    t = T.tone(H, mask())
    per_m = (t[(H >= lo) & (H <= hi)].max() - t[(H >= lo) & (H <= hi)].min()) / (hi - lo) if ((H >= lo) & (H <= hi)).any() else 0.0
    span = lambda sel: (float(np.ptp(t[sel])), float(np.ptp(H[sel]))) if sel.any() else (0.0, 1.0)  # noqa: E731
    (ta, ha), (tb, hb) = span(H >= hi), span(H <= lo)
    scale = 1.0 / ((hi - lo) + min(HI - hi, T.RIM_TONES * (hi - lo)) + min(lo - LO, T.LOW_TONES * (hi - lo)))
    check(f"{name}: ground above and below the play range gets no more tone per metre than the play range",
          ta <= scale * max(ha, 0.0) + 1e-9 and tb <= scale * max(hb, 0.0) + 1e-9 and ta <= 0.3 + 1e-9 and tb <= 1 / 8 + 1e-9,
          (ta, ha, tb, hb, per_m))
t = T.tone(pit, mask())
check("a pit away from the base keeps tones of its own, the darkest, and takes little from the play range",
      0.05 < t[m].min() < 0.12 and t[np.hypot(X - 150, Z - 150) < 20].max() < 0.01, (float(t[m].min())))
r0, r1 = T.tone_range(-18.0 + outer(), mask()), T.tone_range(-18.0 + outer(), mask((250.0, 0.0)))
check("with the base moved into the high ground the play range widens towards the whole map's",
      r1[2] - r1[1] > 2 * (r0[2] - r0[1]) and r1[3] == r0[3], (r0, r1))
nearly = -18.0 + outer() * (U < 0.9) + 30.0 * (np.hypot(X, Z) < 100)       # the 99th percentiles nearly meet
check("a whole-map range a hair wider than the play range: no jump in tone (no division by a tiny range)",
      np.isfinite(T.tone(nearly, mask())).all())
edge_case = flat.copy()
edge_case[:6, :] = flat[0, 0] + T.PLAY_MIN_SPAN_M + 1e-9                    # 1 % of cells a hair above the play range
te = T.tone(edge_case, mask())
check("ground a hair above the play range is a hair lighter, not 30 % lighter",
      te.max() <= 1.0 and te[:6].min() - (T.PLAY_MIN_SPAN_M / (T.PLAY_MIN_SPAN_M + 1e-9)) < 1e-6 and np.isfinite(te).all(),
      float(te[:6].min()))

print("ground")
for name, H in CASES.items():
    c = ground(H)
    Y = luma(c)
    check(f"{name}: finite colours, one per sample", c.shape == (N, N, 3) and np.isfinite(c).all() and c.min() >= 0.0)
    check(f"{name}: not all dark and not blown out (most of the picture between 30 and 235 of 255)",
          ((Y >= 30) & (Y <= 235)).mean() > 0.6 and c.max() <= 255.0 * 1.12, (float(Y.mean()), float(c.max())))
Y = luma(ground(mesa + outer()))
top, around = (mesa > -11), (np.abs(X - 40) < 60) & (np.abs(Z + 20) < 40) & (np.abs(X - 40) > 36) & (mesa < -17)
whole = DARK[1] + (LIGHT[1] - DARK[1]) * 8.0 / 88.0 - DARK[1]              # what 8 m gave over the whole map's range
check("a mesa 8 m high stands out from the plain round it by over 40 of 255, several times the whole-map tones' step",
      Y[top].mean() - Y[around].mean() > 40 and Y[top].mean() - Y[around].mean() > 3 * whole,
      (float(Y[top].mean() - Y[around].mean()), whole))
side = (np.abs(np.abs(X - 40) - 30) < 0.6) & (np.abs(Z + 20) < 10)
check("and its steep sides are darker than the plain on the side the light comes from too",
      Y[side & (X < 40)].mean() < Y[around].mean() and Y[side & (X > 40)].mean() < Y[around].mean(),
      (float(Y[side & (X < 40)].mean()), float(Y[side & (X > 40)].mean()), float(Y[around].mean())))
ridge = np.where(np.abs(X) < 8, 200.0, 0.0) - 18.0
check("a ridge far above its surroundings is lightened by at most the local limit",
      np.clip((ridge - T.blur(ridge, 16)) / T.LOCAL_RELIEF_M, -T.LOCAL_MAX, T.LOCAL_MAX).max() == T.LOCAL_MAX)
smooth_map = -18.0 + 12.0 * (U * U) + 8.0 * np.clip(1.0 - np.hypot(X - 50, Z) / 60.0, 0.0, 1.0)
a, b = ground(smooth_map), ground(smooth_map[::2, ::2], cell=2.0)
check("the same ground on a grid twice as coarse gives about the same picture (the grid's cell size is taken into account)",
      float(np.abs(a[::2, ::2] - b).mean()) < 2.0, float(np.abs(a[::2, ::2] - b).mean()))

print("the same bytes everywhere")
# the made-up map itself is worked out with +, -, *, / and square roots only, like the drawing: np.hypot's last digit
# differs between processors (seen on the hosted Linux run: the float64 value differed, the 8-bit one did not)
made = (mesa + outer() + 0.25 * (((I * 11 + J * 5) % 9) / 9.0)
        - 30.0 * np.clip((40.0 - np.sqrt((X + 120) * (X + 120) + (Z - 200) * (Z - 200))) / 25.0, 0.0, 1.0))
col = ground(made, base=(-12.5, 14.25))
col_fine = T.ground(made[:300, :300], 600 / 1024, X0, Z0, (-200.0, -200.0), (70, 62, 58), (232, 206, 160))
PINNED = {  # MEASURED on Linux (x86-64) with this file; the same on every system or the pictures differ between them
    "float64, 1 m cells": "f11ba7713703b0ea9d6d2d86e801ed885547bc70a32a8ae381e2956db0385345",
    "8-bit, 1 m cells": "b5dec64b7defea1d2be2d10fb57d14f993dd40b1ee6d4342d9d3df8d4b1bf3b8",
    "float64, the build's cell size": "a6968ebc97424f547fdf71f8b033147c932f325a3422f6db56d4c570bcfe0758",
    "8-bit, the build's cell size": "0d87e503be37faa811515f5bcc0bb54895dd46ae61a4a6fcd5d7124655976376",
}
got = {
    "float64, 1 m cells": hashlib.sha256(col.astype("<f8").tobytes()).hexdigest(),
    "8-bit, 1 m cells": hashlib.sha256(np.clip(col, 0, 255).astype(np.uint8).tobytes()).hexdigest(),
    "float64, the build's cell size": hashlib.sha256(col_fine.astype("<f8").tobytes()).hexdigest(),
    "8-bit, the build's cell size": hashlib.sha256(np.clip(col_fine, 0, 255).astype(np.uint8).tobytes()).hexdigest(),
}
if "--print" in sys.argv:
    print(got)
for k, v in PINNED.items():
    check(f"{k}: the pinned value", got[k] == v, got[k])
check("drawn twice, the same values", np.array_equal(col, ground(made, base=(-12.5, 14.25))))

print("both picture functions take their ground from here")
wf = (EDITOR / "worldfile.py").read_text(encoding="utf-8")
bl = (EDITOR.parent / "tools" / "build_level.py").read_text(encoding="utf-8")
body = lambda s, a, b: s[s.index(a):s.index(b, s.index(a))]  # noqa: E731
rp, pv = body(wf, "def render_preview(", "\n# ----"), body(bl, "def preview(", "\ndef main(")
check("worldfile.render_preview", "thumbnail.ground(" in rp and "np.percentile" not in rp and "np.gradient" not in rp)
check("build_level.preview", "TH.ground(" in pv and "np.percentile" not in pv and "np.gradient" not in pv)

print(f"\n{passed} passed, {len(failures)} failed")
if failures:
    print("FAILED: " + "; ".join(failures))
    sys.exit(1)
