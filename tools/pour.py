# SPDX-License-Identifier: GPL-3.0-or-later
"""Physics-free scrap pour: heightfield deposition of oriented boxes, plus independent checks.

Grid convention: cell (j, i) covers x in [x0 + i*cell, x0 + (i+1)*cell), z likewise; samples are taken at cell centres.
A box is (centre c, rotation R with world-space columns = local axes, half extents h). The vertical line at a cell
centre meets the box in an interval [c_y + lo, c_y + hi] (empty when lo > hi).

Surfaces:
  T          hard floor: terrain (conservative max over the cell) raised by solid obstacles (founded structures)
  S          scrap surface, starts as T and rises as pieces land
  OLO, OHI   one suspended obstacle interval per cell (overhangs, crane arms, relics on towers); +inf where none
"""
import numpy as np
from numba import njit

BIG = 1e30


@njit(cache=True, inline="always")
def column(R, h0, h1, h2, dx, dz, infl):
    """Vertical interval (relative to the box centre) of the line at (dx, dz) through the box.

    infl > 0 grows the box horizontally by a square of that half size (conservative cover of a whole cell)."""
    lo = -BIG; hi = BIG
    for k in range(3):
        hk = h0 if k == 0 else (h1 if k == 1 else h2)
        if infl > 0.0:
            hk += infl * (abs(R[0, k]) + abs(R[2, k]))
        s = R[0, k] * dx + R[2, k] * dz
        a = R[1, k]
        if abs(a) < 1e-9:
            if abs(s) > hk:
                return 1.0, -1.0
        else:
            t1 = (-hk - s) / a; t2 = (hk - s) / a
            if t1 > t2:
                t1, t2 = t2, t1
            if t1 > lo: lo = t1
            if t2 < hi: hi = t2
    return lo, hi


@njit(cache=True)
def reach_xz(R, h):
    ex = abs(R[0, 0]) * h[0] + abs(R[0, 1]) * h[1] + abs(R[0, 2]) * h[2]
    ez = abs(R[2, 0]) * h[0] + abs(R[2, 1]) * h[1] + abs(R[2, 2]) * h[2]
    return ex, ez


@njit(cache=True)
def rasterise_boxes(C, R, H, x0, z0, cell, LO, HI, infl):
    """Union of vertical spans of boxes per cell: LO = min lower, HI = max upper (LO starts at +BIG, HI at -BIG)."""
    nz, nx = LO.shape
    for b in range(C.shape[0]):
        ex, ez = reach_xz(R[b], H[b])
        ex += infl; ez += infl
        i0 = max(int(np.floor((C[b, 0] - ex - x0) / cell)), 0); i1 = min(int(np.floor((C[b, 0] + ex - x0) / cell)), nx - 1)
        j0 = max(int(np.floor((C[b, 2] - ez - z0) / cell)), 0); j1 = min(int(np.floor((C[b, 2] + ez - z0) / cell)), nz - 1)
        for j in range(j0, j1 + 1):
            dz = z0 + (j + 0.5) * cell - C[b, 2]
            for i in range(i0, i1 + 1):
                dx = x0 + (i + 0.5) * cell - C[b, 0]
                lo, hi = column(R[b], H[b, 0], H[b, 1], H[b, 2], dx, dz, infl)
                if lo > hi:
                    continue
                if C[b, 1] + lo < LO[j, i]: LO[j, i] = C[b, 1] + lo
                if C[b, 1] + hi > HI[j, i]: HI[j, i] = C[b, 1] + hi


@njit(cache=True)
def _footprint(Rp, h, cx, cz, x0, z0, cell, nx, nz, bi, bj, blo, bhi, bli, bex):
    """Cells under the box centred at (cx, cz). Every cell the box touches (box grown by half a cell sideways) gets
    its conservative lowest point bli, used against the hard floor and obstacles. Cells whose centre line meets the
    box exactly (bex = 1) also get the exact interval blo, bhi, used against and for the scrap surface. The cell
    holding the centre is always exact, sampled on the centre line, so thin pieces always have support.
    Returns the number of entries filled, or -1 when the centre is off the grid."""
    ex, ez = reach_xz(Rp, h)
    infl = 0.5 * cell
    m = 0
    ic = int(np.floor((cx - x0) / cell)); jc = int(np.floor((cz - z0) / cell))
    if ic < 0 or jc < 0 or ic >= nx or jc >= nz:
        return -1
    lo, hi = column(Rp, h[0], h[1], h[2], 0.0, 0.0, 0.0)
    li, hii = column(Rp, h[0], h[1], h[2], x0 + (ic + 0.5) * cell - cx, z0 + (jc + 0.5) * cell - cz, infl)
    bi[m] = ic; bj[m] = jc; blo[m] = lo; bhi[m] = hi; bli[m] = min(li, lo); bex[m] = 1; m += 1
    i0 = max(int(np.floor((cx - ex - infl - x0) / cell)), 0); i1 = min(int(np.floor((cx + ex + infl - x0) / cell)), nx - 1)
    j0 = max(int(np.floor((cz - ez - infl - z0) / cell)), 0); j1 = min(int(np.floor((cz + ez + infl - z0) / cell)), nz - 1)
    for j in range(j0, j1 + 1):
        dz = z0 + (j + 0.5) * cell - cz
        for i in range(i0, i1 + 1):
            if i == ic and j == jc:
                continue
            dx = x0 + (i + 0.5) * cell - cx
            li, hii = column(Rp, h[0], h[1], h[2], dx, dz, infl)
            if li > hii:
                continue
            if m >= bi.shape[0]:
                return m
            lo, hi = column(Rp, h[0], h[1], h[2], dx, dz, 0.0)
            bi[m] = i; bj[m] = j; bli[m] = li
            if lo <= hi:
                blo[m] = lo; bhi[m] = hi; bex[m] = 1
            else:
                blo[m] = li; bhi[m] = hii; bex[m] = 0
            m += 1
    return m


@njit(cache=True)
def _rest(m, bi, bj, blo, bhi, bli, bex, TG, TS, S, OLO, OHI, nest, quant, work):
    """Resting centre height of a box over the footprint cells filled by _footprint. Returns (y, y_free).

    y_free: resting on the ground TG (hard: the conservative underside never below it) and on the scrap surface S.
    On scrap the piece rests on the `quant` quantile of the support heights under its exact footprint cells (1 = the
    single highest cell, i.e. pure ballistic deposition), sunk by `nest`. Below 1 a piece settles until that share
    of its footprint is held, so it interlocks with the scrap below the way meshes do inside their bounding boxes.
    y: additionally never below the top of a solid obstacle column TS, and lifted onto the top of any suspended
    obstacle (OLO..OHI) it would overlap. y - y_free is how far an obstacle forces the piece to climb."""
    y = -BIG
    ne = 0
    for q in range(m):
        i = bi[q]; j = bj[q]
        v = TG[j, i] - bli[q]
        if v > y: y = v
        if bex[q]:
            work[ne] = S[j, i] - nest - blo[q]; ne += 1
    if ne > 0:
        if quant >= 1.0 or ne == 1:
            v = work[0]
            for q in range(1, ne):
                if work[q] > v: v = work[q]
        else:
            srt = np.sort(work[:ne])
            v = srt[min(int(quant * ne), ne - 1)]
        if v > y: y = v
    y_free = y
    for q in range(m):
        v = TS[bj[q], bi[q]] - bli[q]
        if v > y: y = v
    for _ in range(16):
        moved = False
        for q in range(m):
            i = bi[q]; j = bj[q]
            if OLO[j, i] < BIG:
                if y + bhi[q] > OLO[j, i] and y + bli[q] < OHI[j, i]:
                    y = OHI[j, i] - bli[q]
                    moved = True
        if not moved:
            break
    return y, y_free


ESCAPE_R = np.array([1.2, 1.8, 2.5, 3.2, 4.0])


@njit(cache=True)
def pour(R, half, tx, tz, cand, ncand, nest, thick, quant, keep_ok, TG, TS, S, OLO, OHI, x0, z0, cell, bx, bz, keep_r,
         penalty, climb, region, out_x, out_y, out_z, out_k):
    """Drop pieces in the given order. For each, try its candidate offsets (cand[p, :ncand[p]], relative to its target
    tx, tz) and keep the lowest resting one (rest height + penalty * distance moved from candidate 0). A candidate
    that an obstacle would force to climb more than `climb` metres is blocked; if all are, rings of escape positions
    up to 4 m out are tried, so scrap piles up beside a tower instead of on its top. Candidates outside the keepout
    or outside `region` (1 m mask) are skipped. Then S is raised over the exact
    footprint to lower surface + thick * (upper - lower) (thick = 1: the full box).
    out_k: chosen candidate, 100 + n for an escape position, -1 for the exact-target fallback, -2 if still blocked."""
    nz, nx = S.shape
    cap = 32768
    bi = np.empty(cap, np.int64); bj = np.empty(cap, np.int64); blo = np.empty(cap); bhi = np.empty(cap)
    bli = np.empty(cap); bex = np.empty(cap, np.uint8); work = np.empty(cap)
    for p in range(R.shape[0]):
        Rp = R[p]; h = half[p]
        best = BIG; bk = -1; by = 0.0; bxp = 0.0; bzp = 0.0
        nesc = ESCAPE_R.shape[0] * 12
        for k in range(ncand[p] + nesc):
            if k < ncand[p]:
                ox = cand[p, k, 0]; oz = cand[p, k, 1]
            else:
                if best < 1e5 or ncand[p] == 1:     # escape only when every ordinary candidate is blocked
                    break
                e = k - ncand[p]
                ang = (e % 12) * (np.pi / 6) + 0.26 * (e // 12)
                ox = cand[p, 0, 0] + ESCAPE_R[e // 12] * np.cos(ang); oz = cand[p, 0, 1] + ESCAPE_R[e // 12] * np.sin(ang)
            cx = tx[p] + ox; cz = tz[p] + oz
            if not keep_ok[p] and (cx - bx) ** 2 + (cz - bz) ** 2 < keep_r * keep_r:
                continue
            ri = int(np.floor(cx - x0)); rj = int(np.floor(cz - z0))     # region mask has 1 m cells
            if ri < 0 or rj < 0 or ri >= region.shape[1] or rj >= region.shape[0] or region[rj, ri] == 0:
                continue
            m = _footprint(Rp, h, cx, cz, x0, z0, cell, nx, nz, bi, bj, blo, bhi, bli, bex)
            if m <= 0:
                continue
            y, yf = _rest(m, bi, bj, blo, bhi, bli, bex, TG, TS, S, OLO, OHI, nest[p], quant[p], work)
            d = np.sqrt((ox - cand[p, 0, 0]) ** 2 + (oz - cand[p, 0, 1]) ** 2)
            score = y + penalty * d
            if y - yf > climb:
                score += 1e6
            if score < best:
                best = score; bk = k if k < ncand[p] else 100 + k - ncand[p]; by = y; bxp = cx; bzp = cz
        if bk == -1:                                 # every candidate rejected: fall back to the exact target
            bxp = tx[p]; bzp = tz[p]
            m = _footprint(Rp, h, bxp, bzp, x0, z0, cell, nx, nz, bi, bj, blo, bhi, bli, bex)
            by, yf = _rest(m, bi, bj, blo, bhi, bli, bex, TG, TS, S, OLO, OHI, nest[p], quant[p], work)
        elif best >= 1e5:
            bk = -2
        m = _footprint(Rp, h, bxp, bzp, x0, z0, cell, nx, nz, bi, bj, blo, bhi, bli, bex)
        for q in range(m):
            if bex[q]:
                v = by + blo[q] + thick[p] * (bhi[q] - blo[q])
                if v > S[bj[q], bi[q]]: S[bj[q], bi[q]] = v
        out_x[p] = bxp; out_y[p] = by; out_z[p] = bzp; out_k[p] = bk


# ---------------------------------------------------------------- checks (written separately from the pour loop)

@njit(cache=True)
def replay_gaps(C, R, H, thick, T, OLO, OHI, x0, z0, cell):
    """Rebuild the scrap surface from scratch from final placements, in pour order (T = ground with solid obstacle
    columns folded in; S starts as T). Per piece returns
      gap_exact: min over exact cells (cell centre under the box) of lower surface - support, where support is the
                 replayed surface, or a suspended obstacle's top when the piece lies above it
      gap_touch: min over every cell the box touches (box grown half a cell sideways) of conservative lower surface
                 - T, and - obstacle top where the piece lies above that obstacle; i.e. contact with the ground, a
                 structure or an obstacle to within half a cell
    A piece floats when both exceed the tolerance. Pieces raise the surface like the pour does
    (lower + thick * (upper - lower)) over their exact cells."""
    nz, nx = T.shape
    S = T.copy()
    n = C.shape[0]
    gap = np.empty(n); gapT = np.empty(n)
    cap = 32768
    bi = np.empty(cap, np.int64); bj = np.empty(cap, np.int64); blo = np.empty(cap); bhi = np.empty(cap)
    bli = np.empty(cap); bex = np.empty(cap, np.uint8)
    for p in range(n):
        m = _footprint(R[p], H[p], C[p, 0], C[p, 2], x0, z0, cell, nx, nz, bi, bj, blo, bhi, bli, bex)
        g = BIG; gt = BIG
        y = C[p, 1]
        for q in range(m):
            i = bi[q]; j = bj[q]
            under_c = y + bli[q]
            v = under_c - T[j, i]
            if OLO[j, i] < BIG and under_c >= OHI[j, i] - 0.05:
                v = min(v, under_c - OHI[j, i])
            if v < gt: gt = v
            if bex[q]:
                under = y + blo[q]
                sup = S[j, i]
                if OLO[j, i] < BIG and under >= OHI[j, i] - 0.05 and OHI[j, i] > sup:
                    sup = OHI[j, i]
                if under - sup < g: g = under - sup
        for q in range(m):
            if bex[q]:
                v = y + blo[q] + thick[p] * (bhi[q] - blo[q])
                if v > S[bj[q], bi[q]]: S[bj[q], bi[q]] = v
        gap[p] = g; gapT[p] = gt
    return gap, gapT


@njit(cache=True)
def _bucket(P, x0, z0, bs, nbx, nbz):
    n = P.shape[0]
    key = np.empty(n, np.int64)
    for p in range(n):
        i = min(max(int((P[p, 0] - x0) / bs), 0), nbx - 1); j = min(max(int((P[p, 2] - z0) / bs), 0), nbz - 1)
        key[p] = j * nbx + i
    order = np.argsort(key)
    start = np.zeros(nbx * nbz + 1, np.int64)
    for p in range(n):
        start[key[p] + 1] += 1
    for b in range(nbx * nbz):
        start[b + 1] += start[b]
    return order, start


@njit(cache=True)
def aabb_support(P, E, A, AE, ground_top, x0, z0, bs, nbx, nbz, tol):
    """Grid-free support test on world-axis bounding boxes. Piece p (centre P, half extents E) counts as supported
    when the ground under its box is within `tol` of its underside, or when some other box in A (centres, AE half
    extents; may include p itself, which is skipped by exact equality) overlaps it in x and z, lies lower, and has
    its top within `tol` of p's underside or above it. Returns 1 for supported."""
    order, start = _bucket(A, x0, z0, bs, nbx, nbz)
    emax = 0.0
    for a in range(A.shape[0]):
        if AE[a, 0] > emax: emax = AE[a, 0]
        if AE[a, 2] > emax: emax = AE[a, 2]
    out = np.zeros(P.shape[0], np.uint8)
    for p in range(P.shape[0]):
        bot = P[p, 1] - E[p, 1]
        if bot - ground_top[p] <= tol:
            out[p] = 1; continue
        i0 = max(int((P[p, 0] - E[p, 0] - emax - x0) / bs), 0); i1 = min(int((P[p, 0] + E[p, 0] + emax - x0) / bs), nbx - 1)
        j0 = max(int((P[p, 2] - E[p, 2] - emax - z0) / bs), 0); j1 = min(int((P[p, 2] + E[p, 2] + emax - z0) / bs), nbz - 1)
        found = False
        for j in range(j0, j1 + 1):
            for i in range(i0, i1 + 1):
                b = j * nbx + i
                for q in range(start[b], start[b + 1]):
                    a = order[q]
                    if A[a, 0] == P[p, 0] and A[a, 1] == P[p, 1] and A[a, 2] == P[p, 2]:
                        continue
                    if abs(A[a, 0] - P[p, 0]) >= AE[a, 0] + E[p, 0] or abs(A[a, 2] - P[p, 2]) >= AE[a, 2] + E[p, 2]:
                        continue
                    if A[a, 1] > P[p, 1]:
                        continue
                    if A[a, 1] + AE[a, 1] >= bot - tol:
                        found = True; break
                if found: break
            if found: break
        out[p] = 1 if found else 0
    return out


@njit(cache=True)
def obb_penetration(Ca, Ra, Ha, Cb, Rb, Hb, x0, z0, bs, nbx, nbz):
    """For each box in a, the deepest overlap (separating-axis test, 15 axes) with any box in b; 0 if none touch."""
    order, start = _bucket(Cb, x0, z0, bs, nbx, nbz)
    rmax = 0.0
    for b in range(Cb.shape[0]):
        r = np.sqrt(Hb[b, 0] ** 2 + Hb[b, 1] ** 2 + Hb[b, 2] ** 2)
        if r > rmax: rmax = r
    out = np.zeros(Ca.shape[0])
    axes = np.empty((15, 3))
    for p in range(Ca.shape[0]):
        ra = np.sqrt(Ha[p, 0] ** 2 + Ha[p, 1] ** 2 + Ha[p, 2] ** 2)
        i0 = max(int((Ca[p, 0] - ra - rmax - x0) / bs), 0); i1 = min(int((Ca[p, 0] + ra + rmax - x0) / bs), nbx - 1)
        j0 = max(int((Ca[p, 2] - ra - rmax - z0) / bs), 0); j1 = min(int((Ca[p, 2] + ra + rmax - z0) / bs), nbz - 1)
        worst = 0.0
        for j in range(j0, j1 + 1):
            for i in range(i0, i1 + 1):
                bb = j * nbx + i
                for q in range(start[bb], start[bb + 1]):
                    b = order[q]
                    d = Cb[b] - Ca[p]
                    if d[0] == 0.0 and d[1] == 0.0 and d[2] == 0.0:
                        continue
                    rb = np.sqrt(Hb[b, 0] ** 2 + Hb[b, 1] ** 2 + Hb[b, 2] ** 2)
                    if np.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2) > ra + rb:
                        continue
                    na = 0
                    for k in range(3):
                        axes[na] = Ra[p][:, k]; na += 1
                        axes[na] = Rb[b][:, k]; na += 1
                    for k in range(3):
                        for l in range(3):
                            u = Ra[p][:, k]; v = Rb[b][:, l]
                            c = np.array([u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]])
                            ln = np.sqrt(c[0] ** 2 + c[1] ** 2 + c[2] ** 2)
                            if ln < 1e-6:
                                continue
                            axes[na] = c / ln; na += 1
                    pen = BIG
                    for s in range(na):
                        ax = axes[s]
                        pa = 0.0; pb = 0.0
                        for k in range(3):
                            pa += Ha[p, k] * abs(Ra[p][0, k] * ax[0] + Ra[p][1, k] * ax[1] + Ra[p][2, k] * ax[2])
                            pb += Hb[b, k] * abs(Rb[b][0, k] * ax[0] + Rb[b][1, k] * ax[1] + Rb[b][2, k] * ax[2])
                        o = pa + pb - abs(d[0] * ax[0] + d[1] * ax[1] + d[2] * ax[2])
                        if o < pen: pen = o
                        if pen <= 0.0: break
                    if pen > worst: worst = pen
        out[p] = worst
    return out
