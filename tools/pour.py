# SPDX-License-Identifier: GPL-3.0-or-later
"""Physics-free scrap pour: heightfield deposition of oriented boxes, plus independent checks.

Grid convention: cell (j, i) covers x in [x0 + i*cell, x0 + (i+1)*cell), z likewise; samples are taken at cell centres.
A box is (centre c, rotation R with world-space columns = local axes, half extents h). The vertical line at a cell
centre meets the box in an interval [c_y + lo, c_y + hi] (empty when lo > hi).

Surfaces:
  G, Gc      the terrain (bilinear on its own grid) and its height at the pour cells' centres: the ground a piece
             rests on is sampled where the piece is (ground_floor, seat_floor), nothing grown around it
  TS         tops of solid obstacles (founded structures), conservative over the cell
  S          scrap surface, starts as Gc (with scrap kept in place) and rises as pieces land
  OLO, OHI   one suspended obstacle interval per cell (overhangs, crane arms, relics on towers); +inf where none
"""
import numpy as np
from numba import njit

BIG = 1e30


@njit(cache=True, inline="always", nogil=True)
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


@njit(cache=True, nogil=True)
def reach_xz(R, h):
    ex = abs(R[0, 0]) * h[0] + abs(R[0, 1]) * h[1] + abs(R[0, 2]) * h[2]
    ez = abs(R[2, 0]) * h[0] + abs(R[2, 1]) * h[1] + abs(R[2, 2]) * h[2]
    return ex, ez


@njit(cache=True, nogil=True)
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


@njit(cache=True, nogil=True)
def _footprint(Rp, h, cx, cz, x0, z0, cell, nx, nz, bi, bj, blo, bhi, bli, bex):
    """Cells under the box centred at (cx, cz). Every cell the box touches (box grown by half a cell sideways) gets
    its conservative lowest point bli, used against solid obstacles (TS), suspended obstacles and the checks after
    the pour (replay_gaps); the ground itself is sampled where the box is (ground_floor). Cells whose centre line
    meets the box exactly (bex = 1) also get the exact interval blo, bhi, used against and for the scrap surface. The cell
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


@njit(cache=True, inline="always", nogil=True)
def ground_at(G, gx0, gz0, gc, x, z):
    """Bilinear height of the terrain grid G (origin gx0, gz0, cell gc) at x, z; the clamp of tools/foundation.py
    bilinear."""
    n = G.shape[0]
    fx = min(max((x - gx0) / gc, 0.0), n - 1.001); fz = min(max((z - gz0) / gc, 0.0), n - 1.001)
    i = int(np.floor(fx)); j = int(np.floor(fz)); u = fx - i; v = fz - j
    return G[j, i] * (1 - u) * (1 - v) + G[j, i + 1] * u * (1 - v) + G[j + 1, i] * (1 - u) * v + G[j + 1, i + 1] * u * v


@njit(cache=True, nogil=True)
def ground_floor(Rp, h, cx, cz, m, bi, bj, blo, bex, Gc, G, gx0, gz0, gc):
    """Lowest centre height at which a box (centre x, z, rotation Rp, half h) clears the ground under it, sampled
    where the box actually is: its corners, edge midpoints and face centres against the terrain under each, and its
    lower surface at the exact footprint cells of _footprint (the centre cell on the centre line, against the terrain
    there; the others at their cell centres, against Gc, the terrain at the cell centres). For a box on planar ground the deepest
    point is a corner, so the box then touches the ground with nothing below it and nothing grown around it."""
    y = -BIG
    for sx in (-1.0, 0.0, 1.0):                      # corners, edge midpoints and face centres (the points the build's
        for sy in (-1.0, 0.0, 1.0):                  # check after the pour tests, build_level.settle_corrections)
            for sz in (-1.0, 0.0, 1.0):
                dx = Rp[0, 0] * sx * h[0] + Rp[0, 1] * sy * h[1] + Rp[0, 2] * sz * h[2]
                dy = Rp[1, 0] * sx * h[0] + Rp[1, 1] * sy * h[1] + Rp[1, 2] * sz * h[2]
                dz = Rp[2, 0] * sx * h[0] + Rp[2, 1] * sy * h[1] + Rp[2, 2] * sz * h[2]
                v = ground_at(G, gx0, gz0, gc, cx + dx, cz + dz) - dy
                if v > y: y = v
    for q in range(m):
        if not bex[q]:
            continue
        g = ground_at(G, gx0, gz0, gc, cx, cz) if q == 0 else Gc[bj[q], bi[q]]
        v = g - blo[q]
        if v > y: y = v
    return y


@njit(cache=True, nogil=True)
def seat_floor(Rp, h, cx, cz, G, gx0, gz0, gc, step):
    """For an object seated into the ground: (y_touch, y_seat, height). Its underside is every face of the box that
    looks down (outward normal at most 60 degrees from straight down; a box always has one), sampled on a grid of at
    most `step` over each such face, edges and corners included, each sample against the terrain under it. y_touch:
    the centre height at which the box rests on the highest ground under it (no sample below the ground). y_seat:
    the height at which no sample of its underside is above the ground (the lowest ground under it touches). Seated
    at y_seat the box is embedded y_touch - y_seat at its deepest. height: the box's vertical extent."""
    hy = abs(Rp[1, 0]) * h[0] + abs(Rp[1, 1]) * h[1] + abs(Rp[1, 2]) * h[2]
    yt = -BIG; ys = BIG
    for k in range(3):
        for sg in (-1.0, 1.0):
            if sg * Rp[1, k] > -0.5:                 # this face's outward normal is sg * axis k
                continue
            u = (k + 1) % 3; w = (k + 2) % 3
            nu = max(int(np.ceil(2 * h[u] / step)) + 1, 2); nw = max(int(np.ceil(2 * h[w] / step)) + 1, 2)
            for a in range(nu):                  # (at least both edges, also for a zero half extent)
                fu = -h[u] + 2 * h[u] * a / (nu - 1)
                for b in range(nw):
                    fw = -h[w] + 2 * h[w] * b / (nw - 1)
                    px = Rp[0, k] * sg * h[k] + Rp[0, u] * fu + Rp[0, w] * fw
                    py = Rp[1, k] * sg * h[k] + Rp[1, u] * fu + Rp[1, w] * fw
                    pz = Rp[2, k] * sg * h[k] + Rp[2, u] * fu + Rp[2, w] * fw
                    v = ground_at(G, gx0, gz0, gc, cx + px, cz + pz) - py
                    if v > yt: yt = v
                    if v < ys: ys = v
    return yt, ys, 2 * hy


@njit(cache=True, nogil=True)
def _rest(m, bi, bj, blo, bhi, bli, bex, y_ground, seat, Gc, TS, S, OLO, OHI, nest, quant, work):
    """Resting centre height of a box over the footprint cells filled by _footprint. Returns (y, y_free).

    y_free: resting on the ground (y_ground, from ground_floor or, for a seated object, seat_floor) and on the
    scrap surface S. S starts as the terrain at the cell centres (Gc) and rises as pieces land. On scrap the piece
    rests on the `quant` quantile of the support heights under its exact footprint cells (1 = the single highest
    cell, i.e. pure ballistic deposition), sunk by `nest`. Below 1 a piece settles until that share of its footprint
    is held, so it interlocks with the scrap below the way meshes do inside their bounding boxes. A seated object
    (seat 1) counts only cells that hold scrap: its ground is y_ground alone.
    y: additionally never below the top of a solid obstacle column TS, and lifted onto the top of any suspended
    obstacle (OLO..OHI) it would overlap. y - y_free is how far an obstacle forces the piece to climb."""
    y = y_ground
    ne = 0
    for q in range(m):
        i = bi[q]; j = bj[q]
        if bex[q]:
            if seat and S[j, i] <= Gc[j, i] + 1e-6:
                continue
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


SEAT_STEP = 0.05               # m: sample spacing under a seated object (seat_floor)


@njit(cache=True, nogil=True)
def _place(Rp, h, cx, cz, x0, z0, cell, nx, nz, bi, bj, blo, bhi, bli, bex, Gc, G, gx0, gz0, gc, seat, seat_max, TS, S,
           OLO, OHI, nest, quant, work, res):
    """Footprint and resting height of one box at (cx, cz). Returns m (footprint entries, <= 0: off the grid) and
    fills res with y, y_free, the depth of the box's deepest point below the ground under it, and 1 when a seated
    object stopped at the embedding limit (else 0).
    A piece (seat 0) rests on the ground actually under it (ground_floor). An object (seat 1) is seated into the
    ground: its lower surface goes down until no part of it is above the ground under it (seat_floor), but its
    deepest point no more than seat_max times its height below the ground; at that limit it stops (res[3] = 1)."""
    m = _footprint(Rp, h, cx, cz, x0, z0, cell, nx, nz, bi, bj, blo, bhi, bli, bex)
    if m <= 0:                                       # off the pour grid: on the ground at its own points, nothing else
        yg = ground_floor(Rp, h, cx, cz, 0, bi, bj, blo, bex, Gc, G, gx0, gz0, gc)
        res[0] = yg; res[1] = yg; res[2] = 0.0; res[3] = 0.0
        return m
    lim = 0.0
    if seat:
        yt, ys, ht = seat_floor(Rp, h, cx, cz, G, gx0, gz0, gc, SEAT_STEP)
        yl = yt - seat_max * ht
        yg = ys
        if yl > ys:
            yg = yl
        y, yf = _rest(m, bi, bj, blo, bhi, bli, bex, yg, 1, Gc, TS, S, OLO, OHI, nest, quant, work)
        if yl > ys and y <= yl + 1e-9:
            lim = 1.0
        res[2] = max(yt - y, 0.0)
    else:
        yg = ground_floor(Rp, h, cx, cz, m, bi, bj, blo, bex, Gc, G, gx0, gz0, gc)
        y, yf = _rest(m, bi, bj, blo, bhi, bli, bex, yg, 0, Gc, TS, S, OLO, OHI, nest, quant, work)
        res[2] = max(yg - y, 0.0)
    res[0] = y; res[1] = yf; res[3] = lim
    return m


@njit(cache=True, nogil=True)
def pour(R, half, tx, tz, cand, ncand, nest, thick, quant, keep_ok, seat, seat_max, G, gx0, gz0, gc, Gc, TS, S, OLO, OHI,
         x0, z0, cell, bx, bz, keep_r, penalty, climb, region, out_x, out_y, out_z, out_k, out_depth, out_lim):
    """Drop pieces in the given order. For each, try its candidate offsets (cand[p, :ncand[p]], relative to its target
    tx, tz) and keep the lowest resting one (rest height + penalty * distance moved from candidate 0). A candidate
    that an obstacle would force to climb more than `climb` metres is blocked; if all are, rings of escape positions
    up to 4 m out are tried, so scrap piles up beside a tower instead of on its top. Candidates outside the keepout
    or outside `region` (1 m mask) are skipped. Then S is raised over the exact
    footprint to lower surface + thick * (upper - lower) (thick = 1: the full box).
    The ground: G is the terrain (bilinear, origin gx0, gz0, cell gc), Gc the terrain at the pour cells' centres (S
    starts from it). seat[p] = 1 seats piece p into the ground as an object (_place), at most seat_max of its height.
    out_k: chosen candidate, 100 + n for an escape position, -1 for the exact-target fallback, -2 if still blocked.
    out_depth: how deep the box's deepest point lies below the ground under it; out_lim: 1 when a seated object
    stopped at the embedding limit."""
    nz, nx = S.shape
    cap = 32768
    bi = np.empty(cap, np.int64); bj = np.empty(cap, np.int64); blo = np.empty(cap); bhi = np.empty(cap)
    bli = np.empty(cap); bex = np.empty(cap, np.uint8); work = np.empty(cap); res = np.zeros(4)
    for p in range(R.shape[0]):
        Rp = R[p]; h = half[p]
        best = BIG; bk = -1; by = 0.0; bxp = 0.0; bzp = 0.0; bd = 0.0; bl = 0.0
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
            m = _place(Rp, h, cx, cz, x0, z0, cell, nx, nz, bi, bj, blo, bhi, bli, bex, Gc, G, gx0, gz0, gc, seat[p], seat_max,
                       TS, S, OLO, OHI, nest[p], quant[p], work, res)
            if m <= 0:
                continue
            y = res[0]; yf = res[1]
            d = np.sqrt((ox - cand[p, 0, 0]) ** 2 + (oz - cand[p, 0, 1]) ** 2)
            score = y + penalty * d
            if y - yf > climb:
                score += 1e6
            if score < best:
                best = score; bk = k if k < ncand[p] else 100 + k - ncand[p]; by = y; bxp = cx; bzp = cz; bd = res[2]; bl = res[3]
        if bk == -1:                                 # every candidate rejected: fall back to the exact target
            bxp = tx[p]; bzp = tz[p]
            _place(Rp, h, bxp, bzp, x0, z0, cell, nx, nz, bi, bj, blo, bhi, bli, bex, Gc, G, gx0, gz0, gc, seat[p], seat_max,
                   TS, S, OLO, OHI, nest[p], quant[p], work, res)
            by = res[0]; bd = res[2]; bl = res[3]
        elif best >= 1e5:
            bk = -2
        m = _footprint(Rp, h, bxp, bzp, x0, z0, cell, nx, nz, bi, bj, blo, bhi, bli, bex)
        for q in range(m):
            if bex[q]:
                v = by + blo[q] + thick[p] * (bhi[q] - blo[q])
                if v > S[bj[q], bi[q]]: S[bj[q], bi[q]] = v
        out_x[p] = bxp; out_y[p] = by; out_z[p] = bzp; out_k[p] = bk; out_depth[p] = bd; out_lim[p] = int(bl)


# ---------------------------------------------------------------- checks (written separately from the pour loop)

@njit(cache=True, nogil=True)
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


@njit(cache=True, nogil=True)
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


@njit(cache=True, nogil=True)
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


@njit(cache=True, nogil=True)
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


@njit(cache=True, nogil=True)
def alone_boxes(pc, pe, oc, oe, margin):
    """For each box (centre pc, world half extents pe): True when no box of (oc, oe) other than itself (equal centre
    and extents, as numpy allclose) lies within its xz box grown by margin and reaches no higher than its top plus
    margin. Boxes are filed in a 2 m grid over their xz extent grown by the largest pe plus margin, so each box only
    meets those filed in its own centre's cell."""
    n, m = len(pc), len(oc)
    cs = 2.0
    emx = 0.0; emz = 0.0
    for p in range(n):
        emx = max(emx, pe[p, 0]); emz = max(emz, pe[p, 2])
    x0 = pc[0, 0]; x1 = pc[0, 0]; z0 = pc[0, 2]; z1 = pc[0, 2]
    for p in range(n):
        x0 = min(x0, pc[p, 0]); x1 = max(x1, pc[p, 0]); z0 = min(z0, pc[p, 2]); z1 = max(z1, pc[p, 2])
    nx = int((x1 - x0) / cs) + 1; nz = int((z1 - z0) / cs) + 1
    cnt = np.zeros(nx * nz + 1, np.int64)
    for pas in range(2):
        if pas == 1:
            for k in range(nx * nz):
                cnt[k + 1] += cnt[k]
            lst = np.empty(cnt[nx * nz], np.int64)
            fill = cnt[:nx * nz].copy()
        for q in range(m):
            rx = oe[q, 0] + emx + margin; rz = oe[q, 2] + emz + margin
            i0 = max(int(np.floor((oc[q, 0] - rx - x0) / cs)), 0); i1 = min(int(np.floor((oc[q, 0] + rx - x0) / cs)), nx - 1)
            j0 = max(int(np.floor((oc[q, 2] - rz - z0) / cs)), 0); j1 = min(int(np.floor((oc[q, 2] + rz - z0) / cs)), nz - 1)
            for j in range(j0, j1 + 1):
                for i in range(i0, i1 + 1):
                    if pas == 0:
                        cnt[j * nx + i + 1] += 1
                    else:
                        lst[fill[j * nx + i]] = q; fill[j * nx + i] += 1
    res = np.ones(n, np.bool_)
    for p in range(n):
        i = min(int(np.floor((pc[p, 0] - x0) / cs)), nx - 1); j = min(int(np.floor((pc[p, 2] - z0) / cs)), nz - 1)
        c = j * nx + i
        for t in range(cnt[c], cnt[c + 1]):
            q = lst[t]
            same = True
            for k in range(3):
                if abs(oc[q, k] - pc[p, k]) > 1e-8 + 1e-5 * abs(pc[p, k]) or abs(oe[q, k] - pe[p, k]) > 1e-8 + 1e-5 * abs(pe[p, k]):
                    same = False
            if same:
                continue                                 # itself
            if (abs(oc[q, 0] - pc[p, 0]) < oe[q, 0] + pe[p, 0] + margin and abs(oc[q, 2] - pc[p, 2]) < oe[q, 2] + pe[p, 2] + margin
                    and oc[q, 1] - oe[q, 1] < pc[p, 1] + pe[p, 1] + margin):     # (one resting on it too)
                res[p] = False
                break
    return res


@njit(cache=True, nogil=True)
def carry_lifts(px, pz, e, rank, bot, top, lift, front, rmax, rounds):
    """Carry lifts up through the pieces resting on lifted ones, in place (lift), for at most `rounds` rounds; returns
    how many pieces were lifted that had no lift before. Piece p rests on q when it was poured later (rank), their
    world-axis boxes (half extents e) meet sideways, its bottom is within 0.3 m below q's top and below q's lifted top,
    and its lift is less than q's: it then takes q's lift. The pieces of one round are taken in index order, as the
    loop over a KD tree's ball query this replaces did (the ball: centre distance at most q's reach plus rmax)."""
    n = len(px)
    if n == 0 or len(front) == 0:
        return 0
    cs = 2.0
    x0 = px.min(); z0 = pz.min()
    nx = int((px.max() - x0) / cs) + 1; nz = int((pz.max() - z0) / cs) + 1
    cnt = np.zeros(nx * nz + 1, np.int64)
    cell = np.empty(n, np.int64)
    for p in range(n):
        cell[p] = min(int((pz[p] - z0) / cs), nz - 1) * nx + min(int((px[p] - x0) / cs), nx - 1)
        cnt[cell[p] + 1] += 1
    for k in range(nx * nz):
        cnt[k + 1] += cnt[k]
    lst = np.empty(n, np.int64); fill = cnt[:nx * nz].copy()
    for p in range(n):
        lst[fill[cell[p]]] = p; fill[cell[p]] += 1
    emx = e[:, 0].max(); emz = e[:, 2].max()
    mark = np.zeros(n, np.bool_)
    carried = 0
    for _ in range(rounds):
        nxt = np.empty(0, np.int64); k = 0; buf = np.empty(1024, np.int64)
        for q in front:
            r = np.sqrt(e[q, 0] ** 2 + e[q, 2] ** 2) + rmax
            i0 = max(int(np.floor((px[q] - e[q, 0] - emx - x0) / cs)) - 1, 0); i1 = min(int(np.floor((px[q] + e[q, 0] + emx - x0) / cs)) + 1, nx - 1)
            j0 = max(int(np.floor((pz[q] - e[q, 2] - emz - z0) / cs)) - 1, 0); j1 = min(int(np.floor((pz[q] + e[q, 2] + emz - z0) / cs)) + 1, nz - 1)
            for j in range(j0, j1 + 1):
                for i in range(i0, i1 + 1):
                    c = j * nx + i
                    for t in range(cnt[c], cnt[c + 1]):
                        p = lst[t]
                        dx = px[p] - px[q]; dz = pz[p] - pz[q]
                        if dx * dx + dz * dz > r * r:
                            continue
                        if rank[p] <= rank[q] or abs(dx) > e[p, 0] + e[q, 0] or abs(dz) > e[p, 2] + e[q, 2]:
                            continue
                        if top[q] - 0.3 <= bot[p] + lift[p] < top[q] + lift[q] and lift[p] < lift[q]:
                            if lift[p] == 0:
                                carried += 1
                            lift[p] = lift[q]
                            if not mark[p]:
                                mark[p] = True
                                if k == len(buf):
                                    nb = np.empty(2 * k, np.int64); nb[:k] = buf; buf = nb
                                buf[k] = p; k += 1
        if k == 0:
            break
        nxt = np.sort(buf[:k])
        for t in range(k):
            mark[nxt[t]] = False
        front = nxt
    return carried
