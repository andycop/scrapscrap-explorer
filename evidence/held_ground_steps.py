"""The editor's ground under and round buildings, before and after footing rule 4 (editor/foundations.py).

Not a measurement of the game: every figure is about the ground the editor composes (and a build would write) for a
saved level. It backs the figures given with footing rule 4: the distance from a ground sample to a building over
every piece (piece_distance), and the editor's step limit on the ground a foundation holds outside the pieces
(limit_steps). Both are the editor's own choices.

Read only. Reads each level folder given (level.json, sculpt.f32) and the editor's base data (`paths.base_dir()`,
with its building bodies, foundations.npz). Nothing is written, no level is built, the game is not needed.

Run (from the repository root; about 20 seconds per level):
  .venv/bin/python -I evidence/held_ground_steps.py <level folder> [<level folder> ...]
        [--sample=x,z] [--window=x0,x1,z0,z1]

  --sample=x,z            the tile sample nearest to (x, z) whose height is printed (default -157.664,-155.359)
  --window=x0,x1,z0,z1    the box in which the largest step is printed (default 14,41,-20,11)

Three columns per level, each the level composed in full (compose.compose_heightmap):
  rule 3       as up to footing rule 3: the distance over the 16 nearest piece centres only (the old lines, kept in
               this script as nearest16), no step limit
  distance     the distance over every piece, no step limit
  rule 4       the distance over every piece and the step limit: what the editor composes now

What is printed. "Tile" is the game tile's grid of height samples the foundations are shaped on, "1 m grid" the
editor's grid, read from it. The sets of samples (eased, kept for the pieces, held) are those of rule 4 in every
column, so the columns compare the same samples.
  steps      the largest step between neighbouring tile samples (along x or z, and diagonal ones divided by the square
             root of 2), where both are eased samples, and where at least one is; how many such steps are over the
             limit, over 2 m and over 5 m; the samples the limit gave an even slope because the kept ground left no
             room; the largest step anywhere on held ground (kept samples included)
  spikes     single tile samples more than 5 m (and 1 m) above or below all eight neighbours
  places     1 m cells with more than 5 m between the highest and lowest of the 3 x 3 cells round them, on or next to
             held ground, and the number of separate groups of such cells
  sample     the height of the tile sample named
  window     the largest step between neighbouring 1 m cells, and between neighbouring tile samples, in the box
  kept       against the "distance" column: the samples kept for the pieces that differ, and the ground under the
             pieces (bilinear at each piece's centre and the eight corners of its box) that differs; the samples in
             the base's full plateau that differ; and the samples no building holds that differ from the ground
             before the foundations. All 0 by design in the last two columns.
  change     against rule 3: how many tile samples differ by more than 1 mm, 0.1 m, 1 m and 5 m, and the most
  build      what the build takes from this ground for the buildings, worked out as tools/build_level.py does from
             the piece centres (without a build, on the unrounded tile heights): the range of the buildings' vertical
             shifts, the largest change of one against rule 3, and the riders that would be poured instead of
             travelling because the ground under them changed by more than the build's tolerance
  time       seconds to compose the level: the first time (footprints made) and again (footprints kept), and again
             with the "follow" grid the editor's Sculpt tool asks for
"""
import sys
import time
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor"), str(REPO / "tools")]
import compose as C  # noqa: E402
import foundations as FN  # noqa: E402
from scrap import rot_rows  # noqa: E402

RIDER_TOL = 1.0     # tools/build_level.py POUR_DEFAULTS pour rider_ground_tol (not imported: that module loads the builder)


def nearest16(mx, mz, reach, x, z):
    """The distance as footprint took it up to footing rule 3: over the 16 nearest piece centres."""
    from scipy.spatial import cKDTree
    kq = min(16, len(mx))
    dist, near = cKDTree(np.stack([mx, mz], 1)).query(np.stack([x, z], 1), k=kq)
    if kq == 1:
        dist, near = dist[:, None], near[:, None]
    return (dist - reach[near]).min(1)


def composed(doc, sculpt, base, B, distance, limit):
    """The level composed with the given distance function, with or without the step limit: (stages, seconds first,
    seconds again, seconds with follow)."""
    real = FN.piece_distance, FN.limit_steps
    FN.piece_distance = distance
    if not limit:
        FN.limit_steps = lambda H, free, c, deg=None: {}
    try:
        FN._shapes.clear()
        t = time.time(); _, st = C.compose_heightmap(doc, sculpt=sculpt, base=base, bodies=B, stages=True); t0 = time.time() - t
        t = time.time(); C.compose_heightmap(doc, sculpt=sculpt, base=base, bodies=B); t1 = time.time() - t
        t = time.time(); C.compose_heightmap(doc, sculpt=sculpt, base=base, bodies=B, follow=np.ones((C.N, C.N), np.float32)); t2 = time.time() - t
    finally:
        FN.piece_distance, FN.limit_steps = real
        FN._shapes.clear()
    return st, t0, t1, t2


def pairs(A):
    nj, ni = A.shape
    for dj, di, wt in ((0, 1, 1.0), (1, 0, 1.0), (1, 1, 2 ** 0.5), (1, -1, 2 ** 0.5)):
        a = (slice(0, nj - dj), slice(max(-di, 0), ni - max(di, 0))); b = (slice(dj, nj), slice(max(di, 0), ni + min(di, 0)))
        yield np.abs(A[a] - A[b]) / wt, a, b


def step_figures(T, eased, held, limit):
    both = one = anyheld = 0.0
    n = {"limit": 0, 2.0: 0, 5.0: 0}
    for s, a, b in pairs(T):
        m2, m1, mh = eased[a] & eased[b], eased[a] | eased[b], held[a] | held[b]
        both = max(both, float(s[m2].max(initial=0))); one = max(one, float(s[m1].max(initial=0)))
        anyheld = max(anyheld, float(s[mh].max(initial=0)))
        n["limit"] += int((s[m1] > limit + 1e-6).sum()); n[2.0] += int((s[m1] > 2).sum()); n[5.0] += int((s[m1] > 5).sum())
    return both, one, n, anyheld


def spikes(T):
    P = np.pad(T, 1, mode="edge"); n = T.shape[0]
    nb = np.stack([P[1 + dj:n + 1 + dj, 1 + di:n + 1 + di] for dj in (-1, 0, 1) for di in (-1, 0, 1) if (dj, di) != (0, 0)])
    a = np.maximum(T - nb.max(0), nb.min(0) - T)
    return int((a > 5).sum()), int((a > 1).sum())


def build_reads(T, pl, B):
    """Per building its vertical shift, and the riders poured instead of travelling, as tools/build_level.py works
    them out for the foundation "original" from the ground T at the piece centres."""
    tox, toz, tc = B.tile_geo
    bil = lambda A, x, z: FN.bilinear(A, tox, toz, tc, x, z)
    e0 = np.einsum("nij,nj->ni", np.abs(B.R), B.half)
    g0 = bil(B.tile, B.pos[:, 0], B.pos[:, 2])
    bottom0, top0 = B.pos[:, 1] - e0[:, 1], B.pos[:, 1] + e0[:, 1]
    shift, demoted, riders = np.zeros(B.nb), 0, 0
    for b in range(B.nb):
        if not (pl.placed[b] or pl.follow[b]):
            continue
        s = B.body_sel[b]; p = pl.place[b]
        if pl.follow[b]:
            new, e_y = B.pos[s].copy(), e0[s, 1]
            shift[b] = pl.follow_dy[b]
        else:
            a_old = np.array([B.c_old[b, 0], bil(B.tile, B.c_old[b, 0], B.c_old[b, 2]), B.c_old[b, 2]])
            cnx, cnz = p.xz(B.c_old[b, 0], B.c_old[b, 2])
            new = np.array([cnx, pl.footing[b], cnz]) + (B.pos[s] - a_old) @ p.R.T
            e_y = np.einsum("nij,nj->ni", np.abs(rot_rows(p.q(B.rot[s]))), B.half[s])[:, 1]
            clear = new[:, 1] - e_y - bil(T, new[:, 0], new[:, 2])
            st = B.piece_struct[s]
            set_in = st & (bottom0[s] - g0[s] < 0) & (top0[s] - g0[s] > 0)
            if set_in.any():
                shift[b] = -min(max(clear[set_in].max() + 0.1, 0.0), 2.5)
            else:
                shift[b] = float(np.clip(-(clear[st].min() - (bottom0[s] - g0[s])[st].min()), -5, 5))
        new[:, 1] += shift[b]
        rd = ~B.piece_struct[s]
        u_old = bottom0[s] - g0[s]
        u_new = new[:, 1] - e_y - bil(T, new[:, 0], new[:, 2])
        riders += int(rd.sum())
        demoted += int((rd & (u_old < 0.5) & (np.abs(u_new - u_old) > RIDER_TOL)).sum())
    return shift, demoted, riders


def under_points(pl, B):
    """Each piece's centre and the eight corners of its box (their x and z), of the buildings in the game."""
    xs, zs = [], []
    for b in range(B.nb):
        if pl.unplaced[b]:
            continue
        s = B.body_sel[b]; p = pl.place[b]
        mx, mz = p.xz(B.pos[s, 0], B.pos[s, 2])
        G = rot_rows(p.q(B.rot[s]))[:, [0, 2], :] * B.half[s][:, None, :]
        for sa in (0, 1, -1):                                # the centre, then the box's corners
            for sb in ((0,) if sa == 0 else (1, -1)):
                for sc in ((0,) if sa == 0 else (1, -1)):
                    xs.append(mx + sa * G[:, 0, 0] + sb * G[:, 0, 1] + sc * G[:, 0, 2]); zs.append(mz + sa * G[:, 1, 0] + sb * G[:, 1, 1] + sc * G[:, 1, 2])
    return np.concatenate(xs), np.concatenate(zs)


def measure(folder, base, B, sample, window):
    from scipy import ndimage
    doc, sculpt, _ = C.load_level(folder)
    mode = (doc.get("settings") or {}).get("foundation") or FN.DEFAULT
    tox, toz, tc = B.tile_geo
    n = B.tile.shape[0]
    cols = [("rule 3", nearest16, False), ("distance", FN.piece_distance, False), ("rule 4", FN.piece_distance, True)]
    runs = [composed(doc, sculpt, base, B, fn, lim) for _, fn, lim in cols]
    st4 = runs[2][0]; pl = st4["plan"]; shaped = st4["shaped"] or {}
    print(f"\n== {Path(folder).name}: foundation \"{mode}\", {int(pl.placed.sum())} buildings with a foundation, "
          f"{len(FN.keepers(pl))} holding their ground without one")
    if st4["tile"] is None or "eased" not in shaped:
        same = all(np.array_equal(r[0]["tile"], runs[0][0]["tile"]) if r[0]["tile"] is not None else True for r in runs)
        print(f"   no step limit here (no building with a foundation, or not \"original\"); the three grounds are "
              f"{'the same' if same else 'NOT the same'}")
        print("   time, first / again / with follow: " + "; ".join(f"{c[0]} {r[1]:.2f} / {r[2]:.2f} / {r[3]:.2f} s" for c, r in zip(cols, runs)))
        return
    eased, under, held = shaped["eased"], shaped["under"], shaped["held"]
    limit = float(np.tan(np.radians(FN.STEP_LIMIT_DEG))) * tc
    print(f"   tile samples {tc:.4f} m apart; the limit is {limit:.4f} m a step; eased samples {int(eased.sum())}, kept for the "
          f"pieces {int(under.sum())}, held in all {int(held.sum())}; step limit figures {shaped['step_limit']}")
    X, Z = np.meshgrid(base.xc, base.zc)
    JJ = np.clip(np.rint((Z - toz) / tc).astype(int), 0, n - 1); II = np.clip(np.rint((X - tox) / tc).astype(int), 0, n - 1)
    held1 = ndimage.maximum_filter(held[JJ, II].astype(np.uint8), 3) > 0
    si, sj = int(round((sample[0] - tox) / tc)), int(round((sample[1] - toz) / tc))
    wi = np.flatnonzero((base.xc >= window[0]) & (base.xc <= window[1])); wj = np.flatnonzero((base.zc >= window[2]) & (base.zc <= window[3]))
    ti = np.flatnonzero((tox + np.arange(n) * tc >= window[0]) & (tox + np.arange(n) * tc <= window[1]))
    tj = np.flatnonzero((toz + np.arange(n) * tc >= window[2]) & (toz + np.arange(n) * tc <= window[3]))
    ux, uz = under_points(pl, B)
    pre_tile = C.to_tile_heights(st4["pre"], base, B.tile, (tox, toz), tc, C.replace_weight(doc, base), carry=C.base_place(doc, base))
    T3, Td = runs[0][0]["tile"], runs[1][0]["tile"]
    shift3 = None
    bp = C.base_place(doc, base)
    TX, TZ = np.meshgrid(tox + np.arange(n) * tc, toz + np.arange(n) * tc)
    plateau = np.hypot(TX - bp.x, TZ - bp.z) < base.meta["base"]["plateau_inner"]
    rows = {k: [] for k in ("steps both", "steps one", "over", "anyheld", "spikes", "places", "sample", "window", "kept", "plateau", "unheld",
                            "change", "build", "time")}
    for (name, _, _), (st, t0, t1, t2) in zip(cols, runs):
        T = st["tile"]
        both, one, cnt, anyheld = step_figures(T, eased, held, limit)
        rows["steps both"].append(f"{both:.3f} m"); rows["steps one"].append(f"{one:.3f} m")
        rows["over"].append(f"{cnt['limit']} / {cnt[2.0]} / {cnt[5.0]}"); rows["anyheld"].append(f"{anyheld:.2f} m")
        rows["spikes"].append("%d / %d" % spikes(T))
        H1 = FN.bilinear(T, tox, toz, tc, X, Z)
        bad = ((ndimage.maximum_filter(H1, 3) - ndimage.minimum_filter(H1, 3)) > 5) & held1
        rows["places"].append(f"{int(bad.sum())} in {ndimage.label(bad, structure=np.ones((3, 3)))[1]}")
        rows["sample"].append(f"{T[sj, si]:.2f} m")
        W1, Wt = H1[np.ix_(wj, wi)], T[np.ix_(tj, ti)]
        rows["window"].append(f"{max(np.abs(np.diff(W1, axis=0)).max(), np.abs(np.diff(W1, axis=1)).max()):.2f} / "
                              f"{max(np.abs(np.diff(Wt, axis=0)).max(), np.abs(np.diff(Wt, axis=1)).max()):.2f} m")
        du = np.abs(T - Td)[under]; dp = np.abs(FN.bilinear(T, tox, toz, tc, ux, uz) - FN.bilinear(Td, tox, toz, tc, ux, uz))
        rows["kept"].append(f"{int((du > 0).sum())} (most {du.max():.3f} m) / {int((dp > 0).sum())} of {len(dp)} (most {dp.max():.3f} m)")
        rows["plateau"].append(f"{int((np.abs(T - Td)[plateau] > 0).sum())} of {int(plateau.sum())}")
        dn = np.abs(T - pre_tile)[~held]
        rows["unheld"].append(f"{int((dn > 0).sum())} of {int((~held).sum())}")
        ch = np.abs(T - T3)
        rows["change"].append(" / ".join(str(int((ch > v).sum())) for v in (1e-3, 0.1, 1.0, 5.0)) + f", most {ch.max():.2f} m")
        shift, demoted, riders = build_reads(T, st["plan"], B)
        shift3 = shift if shift3 is None else shift3
        act = pl.placed | pl.follow
        rows["build"].append(f"{shift[act].min():.2f} to {shift[act].max():.2f} m, most change {np.abs(shift - shift3).max():.3f} m; "
                             f"{demoted} of {riders} riders poured")
        rows["time"].append(f"{t0:.2f} / {t1:.2f} / {t2:.2f} s")
    label = {"steps both": "largest step, both samples eased", "steps one": "largest step, at least one eased",
             "over": "such steps over the limit / 2 m / 5 m", "anyheld": "largest step on held ground, kept samples too",
             "spikes": "single samples over 5 m / 1 m off all neighbours", "places": "1 m cells with over 5 m in 3 x 3, in groups",
             "sample": f"height of the sample at {tox + si * tc:.3f}, {toz + sj * tc:.3f}",
             "window": "largest step in the window, 1 m cells / tile samples", "kept": "kept samples / piece points differing from \"distance\"",
             "plateau": "samples in the base's full plateau differing from \"distance\"",
             "unheld": "unheld samples differing from before foundations", "change": "samples changed from rule 3 by over 1 mm / 0.1 / 1 / 5 m",
             "build": "buildings' shifts; riders poured", "time": "compose time, first / again / with follow"}
    for k, vals in rows.items():
        print(f"   {label[k]}")
        for (name, _, _), v in zip(cols, vals):
            print(f"      {name:<9} {v}")


def main(argv):
    opts = dict(a[2:].split("=", 1) for a in argv if a.startswith("--"))
    folders = [a for a in argv if not a.startswith("--")]
    if not folders:
        raise SystemExit(__doc__)
    sample = tuple(float(v) for v in opts.get("sample", "-157.664,-155.359").split(","))
    window = tuple(float(v) for v in opts.get("window", "14,41,-20,11").split(","))
    base = C.load_base()
    B = FN.bodies(base.dir)
    print(f"footing rule {FN.FOOTING_RULE}; step limit {FN.STEP_LIMIT_DEG} degrees; samples kept within {FN.STEP_KEEP_CELLS:.3f} cells "
          f"of a piece's box; sample {sample}; window x {window[0]} to {window[1]}, z {window[2]} to {window[3]}")
    for f in folders:
        measure(f, base, B, sample, window)


if __name__ == "__main__":
    main(sys.argv[1:])
