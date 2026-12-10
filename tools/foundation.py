# SPDX-License-Identifier: GPL-3.0-or-later
"""Ground shaping under buildings for the "conform" foundation: the ground follows the building's own underside.

Works on any regular height grid A[z, x] whose sample (j, i) sits at (ox + i * c, oz + j * c) and is read bilinearly
(the game terrain tile, 1025 samples at 0.586 m). All functions only ever lower the ground where a piece is above it,
so nothing gets buried; the bottom row of pieces is made to touch.

conform_building(): for one placed building
  1. bottom row: the pieces that held the building up in the original (touching or crossing the old ground)
  2. under each bottom-row piece the ground is set to that piece's underside plus `sink` (the piece sits `sink`
     into the ground)
  3. every other sample within the pad (pieces' outline + margin + feather) is filled with the smoothest surface that
     meets those values and the untouched ground at the pad edge (a harmonic, Laplace, fill)
  4. the ground is lowered to stay under every other piece of the building (clearance `clear`)
  5. slopes inside the pad are capped at max_slope_deg by lowering only (lower Lipschitz envelope), so a deep post
     makes a cone-shaped hollow instead of a shaft; bottom-row pieces next to such a hollow may then not touch
clamp_under(): the final guard after every pad, puzzle footing and quantisation step.
"""
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve
import pour as P

SG8 = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)], float)


def bilinear(A, ox, oz, c, x, z):
    n = A.shape[0]
    fx = np.clip((np.asarray(x, np.float64) - ox) / c, 0, n - 1.001); fz = np.clip((np.asarray(z, np.float64) - oz) / c, 0, n - 1.001)
    i, j = np.floor(fx).astype(int), np.floor(fz).astype(int); u, v = fx - i, fz - j
    return A[j, i]*(1-u)*(1-v) + A[j, i+1]*u*(1-v) + A[j+1, i]*(1-u)*v + A[j+1, i+1]*u*v


def corner_gaps(Pp, R, half, A, ox, oz, c):
    """Per box: (lowest, highest) corner height above the ground A under that corner."""
    cn = Pp[:, None, :] + np.einsum("nij,nkj->nki", R, SG8[None] * half[:, None, :])
    gp = cn[..., 1] - bilinear(A, ox, oz, c, cn[..., 0].ravel(), cn[..., 2].ravel()).reshape(-1, 8)
    return gp.min(1), gp.max(1)


def envelope(shape, ox, oz, c, Pp, R, half, i0, j0, infl=None):
    """Lowest underside of the boxes over every sample of the patch starting at (j0, i0). infl = sample spacing
    (default): every sample whose surrounding bilinear cells the box touches (conservative, nothing between samples
    can dip below); a small infl: samples (nearly) under the box only. +BIG where no box."""
    LO = np.full(shape, P.BIG); HI = np.full(shape, -P.BIG)
    if len(Pp):
        P.rasterise_boxes(np.ascontiguousarray(Pp), np.ascontiguousarray(R), np.ascontiguousarray(half),
                          ox + (i0 - 0.5) * c, oz + (j0 - 0.5) * c, c, LO, HI, c if infl is None else infl)
    return LO


def bottom_limit(shape, ox, oz, c, Pp, R, half, bottom, i0, j0, sink, clear):
    """(target, limit) on the patch. target: underside + sink under bottom-row pieces, i.e. each bottom piece set
    `sink` into the ground (sampled almost exactly; bilinear interpolation reproduces a flat underside), +BIG
    elsewhere. limit: the most the ground may be anywhere: the target where there is one; next to a bottom-row piece
    no higher than its lowest point within a sample spacing plus sink; under every other piece `clear` below it."""
    Eb = envelope(shape, ox, oz, c, Pp[bottom], R[bottom], half[bottom], i0, j0, infl=0.3 * c)
    Ib = envelope(shape, ox, oz, c, Pp[bottom], R[bottom], half[bottom], i0, j0)
    In = envelope(shape, ox, oz, c, Pp[~bottom], R[~bottom], half[~bottom], i0, j0)
    target = np.where(Eb < P.BIG, Eb + sink, P.BIG)
    limit = np.minimum(np.where(Eb < P.BIG, target, Ib + sink), In - clear)
    return target, limit, np.minimum(Ib, In)


def conform_building(A, ox, oz, c, Pp, R, half, bottom, sink=0.08, clear=0.03, max_slope_deg=40.0, margin=1.5, feather=6.0):
    """Shape the ground A in place under one placed building. Returns a dict of stats for the pad."""
    n = A.shape[0]
    e = np.einsum("nij,nj->ni", np.abs(R), half)
    k = np.tan(np.radians(max_slope_deg)) * c                    # largest allowed step between neighbouring samples
    depth = max(float(np.ptp(Pp[:, 1] - e[:, 1])), 1.0)
    pad = margin + feather + depth / np.tan(np.radians(max_slope_deg)) + 2 * c
    i0 = max(int(np.floor(((Pp[:, 0] - e[:, 0]).min() - pad - ox) / c)), 0); i1 = min(int(np.ceil(((Pp[:, 0] + e[:, 0]).max() + pad - ox) / c)), n - 1)
    j0 = max(int(np.floor(((Pp[:, 2] - e[:, 2]).min() - pad - oz) / c)), 0); j1 = min(int(np.ceil(((Pp[:, 2] + e[:, 2]).max() + pad - oz) / c)), n - 1)
    sub = A[j0:j1 + 1, i0:i1 + 1]
    shp = sub.shape
    target, limit, LOall = bottom_limit(shp, ox, oz, c, Pp, R, half, bottom, i0, j0, sink, clear)
    # pad mask: samples within margin + feather of any piece's own sample footprint
    from scipy.ndimage import distance_transform_edt
    covered = LOall < P.BIG
    dist = distance_transform_edt(~covered) * c
    inpad = dist <= margin + feather
    fixed_b = target < P.BIG
    F = sub.copy()
    F[fixed_b] = target[fixed_b]
    # harmonic fill of the free pad samples, with the bottom-row values and the ground outside the pad as boundary
    free = inpad & ~fixed_b
    free[0, :] = free[-1, :] = False; free[:, 0] = free[:, -1] = False
    idx = -np.ones(shp, np.int64); fj, fi = np.nonzero(free); idx[fj, fi] = np.arange(len(fj))
    if len(fj):
        rows, cols, vals = [np.arange(len(fj))], [np.arange(len(fj))], [np.full(len(fj), 4.0)]
        rhs = np.zeros(len(fj))
        for dj, di in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nj, ni = fj + dj, fi + di
            nb = idx[nj, ni]
            inner = nb >= 0
            rows.append(np.flatnonzero(inner)); cols.append(nb[inner]); vals.append(-np.ones(int(inner.sum())))
            rhs[~inner] += F[nj[~inner], ni[~inner]]
        M = coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(len(fj), len(fj))).tocsr()
        F[fj, fi] = spsolve(M, rhs)
    # stay under every other piece, then cap the slope by lowering only (inside the pad)
    F = np.minimum(F, limit)
    diag = k * np.sqrt(2)
    for _ in range(4 * max(shp)):
        G = F.copy()
        for dj, di, step in ((1, 0, k), (-1, 0, k), (0, 1, k), (0, -1, k), (1, 1, diag), (1, -1, diag), (-1, 1, diag), (-1, -1, diag)):
            sh = np.full(shp, P.BIG)
            sh[max(dj, 0):shp[0] + min(dj, 0), max(di, 0):shp[1] + min(di, 0)] = F[max(-dj, 0):shp[0] + min(-dj, 0), max(-di, 0):shp[1] + min(-di, 0)]
            G = np.minimum(G, sh + step)
        G = np.where(inpad, G, F)
        if np.array_equal(G, F):
            break
        F = G
    lowered = float((sub - F)[inpad].max()) if inpad.any() else 0.0
    raised = float((F - sub)[inpad].max()) if inpad.any() else 0.0
    A[j0:j1 + 1, i0:i1 + 1] = np.where(inpad, F, sub)
    # steps inside the pad
    dz_ = np.abs(np.diff(F, axis=0))[(inpad[1:] & inpad[:-1])]; dx_ = np.abs(np.diff(F, axis=1))[(inpad[:, 1:] & inpad[:, :-1])]
    steps = np.concatenate([dz_, dx_]) if inpad.any() else np.zeros(1)
    return dict(window=(j0, j1, i0, i1), max_step_m=float(steps.max()), p99_step_m=float(np.percentile(steps, 99)),
                max_slope_deg=float(np.degrees(np.arctan(steps.max() / c))), cut_m=lowered, fill_m=raised)


def clamp_under(A, ox, oz, c, Pp, R, half, bottom, sink=0.08, clear=0.03):
    """Lower A wherever it would bury a piece: bottom-row pieces may sit `sink` in, others keep `clear` above."""
    n = A.shape[0]
    e = np.einsum("nij,nj->ni", np.abs(R), half)
    i0 = max(int(np.floor(((Pp[:, 0] - e[:, 0]).min() - ox) / c)) - 2, 0); i1 = min(int(np.ceil(((Pp[:, 0] + e[:, 0]).max() - ox) / c)) + 2, n - 1)
    j0 = max(int(np.floor(((Pp[:, 2] - e[:, 2]).min() - oz) / c)) - 2, 0); j1 = min(int(np.ceil(((Pp[:, 2] + e[:, 2]).max() - oz) / c)) + 2, n - 1)
    sub = A[j0:j1 + 1, i0:i1 + 1]
    _, lim, _ = bottom_limit(sub.shape, ox, oz, c, Pp, R, half, bottom, i0, j0, sink, clear)
    before = sub.copy()
    np.minimum(sub, lim, out=sub)
    point_guard(A, ox, oz, c, Pp, R, half, np.where(bottom, sink, -clear))
    return float((before - sub).max())


# corners and edge midpoints of a unit box
_EDGE_MID = np.array([[0, sy, sz] for sy in (-1, 1) for sz in (-1, 1)] + [[sx, 0, sz] for sx in (-1, 1) for sz in (-1, 1)]
                     + [[sx, sy, 0] for sx in (-1, 1) for sy in (-1, 1)], float)
GUARD_PTS = np.concatenate([SG8, _EDGE_MID])


def point_guard(A, ox, oz, c, Pp, R, half, allow, passes=12):
    """Lower A until, at every corner and edge midpoint of every box, the bilinear ground is at most `allow` above
    that point (allow > 0: may sit that far in; < 0: must clear by that much). Lowers the four samples around an
    offending point by the excess, so only ever lowers. Returns the number of passes that changed anything."""
    n = A.shape[0]
    pts = Pp[:, None, :] + np.einsum("nij,nkj->nki", R, GUARD_PTS[None] * half[:, None, :])
    x, y, z = pts[..., 0].ravel(), pts[..., 1].ravel(), pts[..., 2].ravel()
    al = np.repeat(np.asarray(allow, float), len(GUARD_PTS))
    fx = np.clip((x - ox) / c, 0, n - 1.001); fz = np.clip((z - oz) / c, 0, n - 1.001)
    i, j = np.floor(fx).astype(int), np.floor(fz).astype(int)
    used = 0
    for _ in range(passes):
        exc = bilinear(A, ox, oz, c, x, z) - (y + al)       # allow > 0: may sit that far in
        bad = exc > 1e-4
        if not bad.any():
            break
        used += 1
        drop = np.zeros_like(A)
        for dj in (0, 1):
            for di in (0, 1):
                np.maximum.at(drop, (j[bad] + dj, i[bad] + di), exc[bad])
        A -= drop
    return used
