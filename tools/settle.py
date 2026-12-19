# SPDX-License-Identifier: GPL-3.0-or-later
"""Mesh-accurate settling and floating check for baked pieces.

Every item (a piece's visual mesh, a box, a cliff mesh) is sampled on vertical lines through a world grid of R m: per
line the lowest and highest point of the item on it (2 mm steps above the item's own base, so a line costs 4 bytes;
an item taller than 131 m would be cut off there).
Heights are exact on each line, and an item only counts on the lines that pass through it, so a piece beside another
never rests on its side wall. A part thinner than R can fall between the lines, and then neither holds a piece up nor
stops one. A piece's gap is its smallest drop over its lines to the ground (bilinear, as everywhere in the builder)
or to the top of another item that starts below the piece's underside on that line; contact or overlap anywhere
gives 0. Its vertices are held to the ground as well, so a corner between the lines does not go into it.

settle() lowers the pieces it may move, lowest first, each by its whole gap when that is more than `tol`, so a piece
lands on the first thing under it. Pieces that rested on a lowered piece follow it; pieces that only hold each other
up come down together. check() gives the gaps without moving anything (the build report).
"""
import numpy as np
from numba import njit, prange

R_DEFAULT = 0.03                     # line spacing (m)
STOP_PIECES = 8192                   # pieces lowered between two calls of settle's stop (in a pass over a whole map's
                                     # pieces, about a second; one go took 20 s)
STEP = 0.002                         # height unit on a line (m)
EMPTY = 65535
CUBE_V = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], np.float64)
CUBE_T = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                   [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], np.int64)


@njit(parallel=True, cache=True, nogil=True)
def _extents(P, R, SC, mi, V, vo):
    n = P.shape[0]
    box = np.empty((n, 6))
    for p in prange(n):
        x0 = 1e30; x1 = -1e30; y0 = 1e30; y1 = -1e30; z0 = 1e30; z1 = -1e30
        for v in range(vo[mi[p]], vo[mi[p] + 1]):
            a0 = V[v, 0] * SC[p, 0]; a1 = V[v, 1] * SC[p, 1]; a2 = V[v, 2] * SC[p, 2]
            x = P[p, 0] + R[p, 0, 0] * a0 + R[p, 0, 1] * a1 + R[p, 0, 2] * a2
            y = P[p, 1] + R[p, 1, 0] * a0 + R[p, 1, 1] * a1 + R[p, 1, 2] * a2
            z = P[p, 2] + R[p, 2, 0] * a0 + R[p, 2, 1] * a1 + R[p, 2, 2] * a2
            x0 = min(x0, x); x1 = max(x1, x); y0 = min(y0, y); y1 = max(y1, y); z0 = min(z0, z); z1 = max(z1, z)
        box[p, 0] = x0; box[p, 1] = y0; box[p, 2] = z0; box[p, 3] = x1; box[p, 4] = y1; box[p, 5] = z1
    return box


@njit(parallel=True, cache=True, nogil=True)
def _vertex_ground(P, R, SC, mi, V, vo, y0, H, ox, oz, tc):
    """Per item: its lowest vertex's height over the ground under it, less its base y0 (add the current y0 to get it
    for the item where it is now: it only moves up and down)."""
    n = P.shape[0]
    out = np.empty(n)
    for p in prange(n):
        m = 1e30
        for v in range(vo[mi[p]], vo[mi[p] + 1]):
            a0 = V[v, 0] * SC[p, 0]; a1 = V[v, 1] * SC[p, 1]; a2 = V[v, 2] * SC[p, 2]
            x = P[p, 0] + R[p, 0, 0] * a0 + R[p, 0, 1] * a1 + R[p, 0, 2] * a2
            y = P[p, 1] + R[p, 1, 0] * a0 + R[p, 1, 1] * a1 + R[p, 1, 2] * a2
            z = P[p, 2] + R[p, 2, 0] * a0 + R[p, 2, 1] * a1 + R[p, 2, 2] * a2
            m = min(m, y - _bilinear(H, ox, oz, tc, x, z))
        out[p] = m - y0[p]
    return out


@njit(inline="always", nogil=True)
def _put(BOT, TOP, base, y0, gi0, gj0, ni, nj, r, x, y, z):
    i = min(max(int(np.floor(x / r)) - gi0, 0), ni - 1); j = min(max(int(np.floor(z / r)) - gj0, 0), nj - 1)
    u = int(round((y - y0) / STEP))
    u = min(max(u, 0), EMPTY - 1)
    k = base + j * ni + i
    if BOT[k] == EMPTY or u < BOT[k]: BOT[k] = u
    if u > TOP[k]: TOP[k] = u


@njit(parallel=True, cache=True, nogil=True)
def _rasterise(P, R, SC, mi, V, T, vo, to, r, y0, gi0, gj0, gni, gnj, off, BOT, TOP):
    """Every triangle's height on the grid lines through it (line (i, j) passes through ((i + .5) r, (j + .5) r))."""
    for p in prange(P.shape[0]):
        base = off[p]; ni = gni[p]; nj = gnj[p]
        va = vo[mi[p]]
        W = np.empty((vo[mi[p] + 1] - va, 3))
        for v in range(W.shape[0]):
            a0 = V[va + v, 0] * SC[p, 0]; a1 = V[va + v, 1] * SC[p, 1]; a2 = V[va + v, 2] * SC[p, 2]
            for c in range(3):
                W[v, c] = P[p, c] + R[p, c, 0] * a0 + R[p, c, 1] * a1 + R[p, c, 2] * a2
        for t in range(to[mi[p]], to[mi[p] + 1]):
            a = W[T[t, 0]]; b = W[T[t, 1]]; c = W[T[t, 2]]
            d = (b[0] - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (b[2] - a[2])
            if abs(d) < 1e-12:
                continue
            i0 = int(np.floor(min(a[0], b[0], c[0]) / r)); i1 = int(np.floor(max(a[0], b[0], c[0]) / r))
            j0 = int(np.floor(min(a[2], b[2], c[2]) / r)); j1 = int(np.floor(max(a[2], b[2], c[2]) / r))
            for j in range(j0, j1 + 1):
                zc = (j + 0.5) * r
                for i in range(i0, i1 + 1):
                    xc = (i + 0.5) * r
                    l1 = ((b[0] - xc) * (c[2] - zc) - (c[0] - xc) * (b[2] - zc)) / d
                    l2 = ((c[0] - xc) * (a[2] - zc) - (a[0] - xc) * (c[2] - zc)) / d
                    l3 = 1.0 - l1 - l2
                    if l1 < -1e-9 or l2 < -1e-9 or l3 < -1e-9:
                        continue
                    _put(BOT, TOP, base, y0[p], gi0[p], gj0[p], ni, nj, r, xc, l1 * a[1] + l2 * b[1] + l3 * c[1], zc)


@njit(cache=True, nogil=True)
def _bilinear(H, ox, oz, tc, x, z):
    ny, nx = H.shape
    fx = (x - ox) / tc; fz = (z - oz) / tc
    i = min(max(int(np.floor(fx)), 0), nx - 2); j = min(max(int(np.floor(fz)), 0), ny - 2)
    u = min(max(fx - i, 0.0), 1.0); v = min(max(fz - j, 0.0), 1.0)
    return (H[j, i] * (1 - u) + H[j, i + 1] * u) * (1 - v) + (H[j + 1, i] * (1 - u) + H[j + 1, i + 1] * u) * v


@njit(cache=True, nogil=True)
def _buckets(box, small, bx0, bz0, bs, nbx, nbz):
    n = small.shape[0]
    key = np.empty(n, np.int64)
    for k in range(n):
        p = small[k]
        i = min(max(int((0.5 * (box[p, 0] + box[p, 3]) - bx0) / bs), 0), nbx - 1)
        j = min(max(int((0.5 * (box[p, 2] + box[p, 5]) - bz0) / bs), 0), nbz - 1)
        key[k] = j * nbx + i
    order = small[np.argsort(key)]
    start = np.zeros(nbx * nbz + 1, np.int64)
    for k in range(n): start[key[k] + 1] += 1
    for b in range(nbx * nbz): start[b + 1] += start[b]
    return order, start


@njit(cache=True, nogil=True)
def _gap(p, box, r, y0, gi0, gj0, gni, gnj, off, BOT, TOP, H, ox, oz, tc, order, start, nbx, nbz, bx0, bz0, bs, mb, big, vb, excl, cand):
    """Gap of item p (see the module notes) and the item it would land on (-1: the ground; -2: p is on no line, too
    thin to judge, gap 0). Items marked in excl are not supports."""
    i0 = max(int((box[p, 0] - bx0) / bs) - mb, 0); i1 = min(int((box[p, 3] - bx0) / bs) + mb, nbx - 1)
    j0 = max(int((box[p, 2] - bz0) / bs) - mb, 0); j1 = min(int((box[p, 5] - bz0) / bs) + mb, nbz - 1)
    nc = 0
    for bj in range(j0, j1 + 1):
        for bi in range(i0, i1 + 1):
            b = bj * nbx + bi
            for k in range(start[b], start[b + 1]):
                q = order[k]
                if q == p or excl[q] or box[q, 1] > box[p, 4] or box[q, 0] > box[p, 3] or box[q, 3] < box[p, 0] \
                        or box[q, 2] > box[p, 5] or box[q, 5] < box[p, 2]:
                    continue
                if nc < cand.shape[0]:
                    cand[nc] = q; nc += 1
    for q in big:
        if q == p or excl[q] or box[q, 1] > box[p, 4] or box[q, 0] > box[p, 3] or box[q, 3] < box[p, 0] or box[q, 2] > box[p, 5] or box[q, 5] < box[p, 2]:
            continue
        if nc < cand.shape[0]:
            cand[nc] = q; nc += 1
    g = 1e30; w = -2
    for jj in range(gnj[p]):
        for ii in range(gni[p]):
            k = off[p] + jj * gni[p] + ii
            if BOT[k] == EMPTY: continue
            bp = y0[p] + BOT[k] * STEP
            gi = gi0[p] + ii; gj = gj0[p] + jj
            s = _bilinear(H, ox, oz, tc, (gi + 0.5) * r, (gj + 0.5) * r); sw = -1
            for m in range(nc):
                q = cand[m]
                a = gi - gi0[q]; c = gj - gj0[q]
                if a < 0 or c < 0 or a >= gni[q] or c >= gnj[q]: continue
                kq = off[q] + c * gni[q] + a
                if BOT[kq] == EMPTY: continue
                bq = y0[q] + BOT[kq] * STEP
                if bq > bp + 1e-4: continue
                tq = min(y0[q] + TOP[kq] * STEP, bp)      # q spans the underside here: p rests on or in it
                if tq > s: s = tq; sw = q
            if bp - s < g: g = bp - s; w = sw
    if w == -2:
        return 0.0, w
    if vb[p] + y0[p] < g:                                 # a vertex between the lines is nearer the ground
        g = vb[p] + y0[p]; w = -1
    return g, w


@njit(cache=True, nogil=True)
def _settle(seq, dirty, can_move, box, r, y0, gi0, gj0, gni, gnj, off, BOT, TOP, H, ox, oz, tc, order, start, nbx, nbz, bx0, bz0,
            bs, mb, big, vb, tol, max_drop):
    """Go through seq (movable pieces, lowest first) and lower each dirty one by its gap as it is when its turn comes.
    A piece that moves makes the movable pieces over it dirty, so a stack comes down in one go."""
    drop = np.zeros(box.shape[0]); cand = np.empty(8192, np.int64); excl = np.zeros(box.shape[0], np.bool_)
    for p in seq:
        if not dirty[p]:
            continue
        dirty[p] = False
        g, w = _gap(p, box, r, y0, gi0, gj0, gni, gnj, off, BOT, TOP, H, ox, oz, tc, order, start, nbx, nbz, bx0, bz0, bs, mb, big, vb, excl, cand)
        if not (g > tol and g < max_drop):
            continue
        y0[p] -= g; box[p, 1] -= g; box[p, 4] -= g; drop[p] += g
        i0 = max(int((box[p, 0] - bx0) / bs) - mb, 0); i1 = min(int((box[p, 3] - bx0) / bs) + mb, nbx - 1)
        j0 = max(int((box[p, 2] - bz0) / bs) - mb, 0); j1 = min(int((box[p, 5] - bz0) / bs) + mb, nbz - 1)
        for bj in range(j0, j1 + 1):
            for bi in range(i0, i1 + 1):
                b = bj * nbx + bi
                for k in range(start[b], start[b + 1]):
                    q = order[k]
                    if can_move[q] and box[q, 4] > box[p, 1] and box[q, 0] <= box[p, 3] and box[q, 3] >= box[p, 0] \
                            and box[q, 2] <= box[p, 5] and box[q, 5] >= box[p, 2]:
                        dirty[q] = True
        for q in big:
            if can_move[q] and box[q, 4] > box[p, 1] and box[q, 0] <= box[p, 3] and box[q, 3] >= box[p, 0] \
                    and box[q, 2] <= box[p, 5] and box[q, 5] >= box[p, 2]:
                dirty[q] = True
    return drop


@njit(cache=True, nogil=True)
def _over(moved, can_move, box, order, start, nbx, nbz, bx0, bz0, bs, mb, big):
    """Movable items over (or beside) the moved ones: the only ones whose support can have changed."""
    mark = np.zeros(box.shape[0], np.bool_)
    for p in moved:
        mark[p] = True
        i0 = max(int((box[p, 0] - bx0) / bs) - mb, 0); i1 = min(int((box[p, 3] - bx0) / bs) + mb, nbx - 1)
        j0 = max(int((box[p, 2] - bz0) / bs) - mb, 0); j1 = min(int((box[p, 5] - bz0) / bs) + mb, nbz - 1)
        for bj in range(j0, j1 + 1):
            for bi in range(i0, i1 + 1):
                b = bj * nbx + bi
                for k in range(start[b], start[b + 1]):
                    q = order[k]
                    if can_move[q] and box[q, 4] > box[p, 1] and box[q, 0] <= box[p, 3] and box[q, 3] >= box[p, 0] \
                            and box[q, 2] <= box[p, 5] and box[q, 5] >= box[p, 2]:
                        mark[q] = True
        for q in big:
            if can_move[q] and box[q, 4] > box[p, 1] and box[q, 0] <= box[p, 3] and box[q, 3] >= box[p, 0] \
                    and box[q, 2] <= box[p, 5] and box[q, 5] >= box[p, 2]:
                mark[q] = True
    return np.flatnonzero(mark)


@njit(parallel=True, cache=True, nogil=True)
def _check(which, box, r, y0, gi0, gj0, gni, gnj, off, BOT, TOP, H, ox, oz, tc, order, start, nbx, nbz, bx0, bz0, bs, mb, big, vb, excl):
    gap = np.empty(which.shape[0]); who = np.empty(which.shape[0], np.int64)
    for k in prange(which.shape[0]):
        cand = np.empty(8192, np.int64)
        gap[k], who[k] = _gap(which[k], box, r, y0, gi0, gj0, gni, gnj, off, BOT, TOP, H, ox, oz, tc, order, start, nbx, nbz, bx0, bz0, bs, mb, big, vb, excl, cand)
    return gap, who


@njit(parallel=True, cache=True, nogil=True)
def _touching(which, fixed, tol, box, r, y0, gi0, gj0, gni, gnj, off, BOT, TOP, H, ox, oz, tc, order, start, nbx, nbz, bx0,
              bz0, bs, mb, big, vb):
    """Per piece in which: up to 16 movable items it rests on (within tol under or into its underside, on any line)
    and whether it rests on the ground or on a fixed item."""
    n = which.shape[0]
    sup = np.full((n, 16), -1, np.int64); ground = np.zeros(n, np.bool_)
    for k in prange(n):
        p = which[k]
        cand = np.empty(8192, np.int64); nc = 0
        i0 = max(int((box[p, 0] - bx0) / bs) - mb, 0); i1 = min(int((box[p, 3] - bx0) / bs) + mb, nbx - 1)
        j0 = max(int((box[p, 2] - bz0) / bs) - mb, 0); j1 = min(int((box[p, 5] - bz0) / bs) + mb, nbz - 1)
        for bj in range(j0, j1 + 1):
            for bi in range(i0, i1 + 1):
                b = bj * nbx + bi
                for kk in range(start[b], start[b + 1]):
                    q = order[kk]
                    if q != p and box[q, 1] <= box[p, 4] and box[q, 0] <= box[p, 3] and box[q, 3] >= box[p, 0] \
                            and box[q, 2] <= box[p, 5] and box[q, 5] >= box[p, 2] and nc < 8192:
                        cand[nc] = q; nc += 1
        for q in big:
            if q != p and box[q, 1] <= box[p, 4] and box[q, 0] <= box[p, 3] and box[q, 3] >= box[p, 0] \
                    and box[q, 2] <= box[p, 5] and box[q, 5] >= box[p, 2] and nc < 8192:
                cand[nc] = q; nc += 1
        ns = 0; gr = False; seen = False
        for jj in range(gnj[p]):
            for ii in range(gni[p]):
                kc = off[p] + jj * gni[p] + ii
                if BOT[kc] == EMPTY: continue
                seen = True
                bp = y0[p] + BOT[kc] * STEP
                gi = gi0[p] + ii; gj = gj0[p] + jj
                if _bilinear(H, ox, oz, tc, (gi + 0.5) * r, (gj + 0.5) * r) >= bp - tol:
                    gr = True
                for m in range(nc):
                    q = cand[m]
                    a = gi - gi0[q]; c = gj - gj0[q]
                    if a < 0 or c < 0 or a >= gni[q] or c >= gnj[q]: continue
                    kq = off[q] + c * gni[q] + a
                    if BOT[kq] == EMPTY or y0[q] + BOT[kq] * STEP > bp + 1e-4 or y0[q] + TOP[kq] * STEP < bp - tol: continue
                    if fixed[q]:
                        gr = True
                    else:
                        dup = False
                        for t in range(ns):
                            if sup[k, t] == q: dup = True
                        if not dup and ns < 16:
                            sup[k, ns] = q; ns += 1
        if vb[p] + y0[p] <= tol:                          # a vertex on the ground
            gr = True
        ground[k] = gr or not seen                        # on no line at all: too thin to judge, left alone
    return sup, ground


@njit(cache=True, nogil=True)
def _grounded(which, sup, ground, n_items):
    """Pieces that reach the ground or something fixed through what they rest on."""
    at = np.full(n_items, -1, np.int64)
    for k in range(which.shape[0]): at[which[k]] = k
    g = ground.copy()
    changed = True
    while changed:
        changed = False
        for k in range(which.shape[0]):
            if g[k]: continue
            for t in range(sup.shape[1]):
                q = sup[k, t]
                if q < 0: break
                if at[q] >= 0 and g[at[q]]:
                    g[k] = True; changed = True; break
    return g


@njit(parallel=True, cache=True, nogil=True)
def _below(which, box, r, y0, gi0, gj0, gni, gnj, off, BOT, TOP, H, ox, oz, tc, vb):
    """How far each piece's mesh reaches below the ground (m; <= 0: all of it is above)."""
    out = np.full(which.shape[0], -1e30)
    for k in prange(which.shape[0]):
        p = which[k]
        for jj in range(gnj[p]):
            for ii in range(gni[p]):
                kc = off[p] + jj * gni[p] + ii
                if BOT[kc] == EMPTY: continue
                d = _bilinear(H, ox, oz, tc, (gi0[p] + ii + 0.5) * r, (gj0[p] + jj + 0.5) * r) - (y0[p] + BOT[kc] * STEP)
                if d > out[k]: out[k] = d
        out[k] = max(out[k], -(vb[p] + y0[p]))
    return out


class Lines:
    """Items sampled on the grid lines. Pieces: pivot P, rotation R (n, 3, 3), scale SC, definition index mi into the mesh
    table (V, T, vo, to from meshes.Meshes.meshes). boxes: (centres, rotations, halves) of fixed obstacles; extra: world
    meshes [(V, T)] that stay put (cliffs). Items are numbered pieces first, then boxes, then extra meshes."""

    def __init__(self, P, R, SC, mi, mesh, H, geo, boxes=None, extra=(), r=R_DEFAULT):
        V, T, vo, to = mesh
        Vs, Ts = [V, CUBE_V], [T, CUBE_T]
        vo_, to_ = list(vo), list(to)
        cube = len(vo) - 1
        vo_.append(vo_[-1] + len(CUBE_V)); to_.append(to_[-1] + len(CUBE_T))
        P, R, SC, mi = [np.asarray(P, np.float64)], [np.asarray(R, np.float64)], [np.asarray(SC, np.float64)], [np.asarray(mi, np.int64)]
        if boxes is not None and len(boxes[0]):
            P.append(np.asarray(boxes[0], np.float64)); R.append(np.asarray(boxes[1], np.float64))
            SC.append(np.asarray(boxes[2], np.float64)); mi.append(np.full(len(boxes[0]), cube, np.int64))
        for k, (ev, et) in enumerate(extra):
            Vs.append(np.asarray(ev, np.float64)); Ts.append(np.asarray(et, np.int64))
            vo_.append(vo_[-1] + len(ev)); to_.append(to_[-1] + len(et))
            P.append(np.zeros((1, 3))); R.append(np.eye(3)[None]); SC.append(np.ones((1, 3))); mi.append(np.array([cube + 1 + k]))
        self.V, self.T = np.concatenate(Vs), np.concatenate(Ts)
        self.vo, self.to = np.array(vo_, np.int64), np.array(to_, np.int64)
        self.P, self.R, self.SC, self.mi = (np.ascontiguousarray(np.concatenate(a)) for a in (P, R, SC, mi))
        self.H, self.geo, self.r = np.ascontiguousarray(H, np.float64), tuple(float(v) for v in geo), float(r)
        self.box = _extents(self.P, self.R, self.SC, self.mi, self.V, self.vo)
        r = self.r
        self.gi0 = np.floor(self.box[:, 0] / r).astype(np.int64); self.gj0 = np.floor(self.box[:, 2] / r).astype(np.int64)
        self.gni = np.floor(self.box[:, 3] / r).astype(np.int64) - self.gi0 + 1
        self.gnj = np.floor(self.box[:, 5] / r).astype(np.int64) - self.gj0 + 1
        self.y0 = self.box[:, 1].copy()
        self.vb = _vertex_ground(self.P, self.R, self.SC, self.mi, self.V, self.vo, self.y0, self.H, *self.geo)
        self.off = np.zeros(len(self.P) + 1, np.int64); self.off[1:] = np.cumsum(self.gni * self.gnj)
        self.BOT = np.full(self.off[-1], EMPTY, np.uint16); self.TOP = np.zeros(self.off[-1], np.uint16)
        _rasterise(self.P, self.R, self.SC, self.mi, self.V, self.T, self.vo, self.to, r, self.y0, self.gi0, self.gj0,
                   self.gni, self.gnj, self.off, self.BOT, self.TOP)
        self.bs = 2.0
        hw = 0.5 * np.maximum(self.box[:, 3] - self.box[:, 0], self.box[:, 5] - self.box[:, 2])
        large = hw > 4.0
        self.big, small = np.flatnonzero(large), np.flatnonzero(~large)
        self.mb = int(np.ceil(float(hw[small].max()) / self.bs)) + 1 if len(small) else 1
        self.bx0, self.bz0 = float(self.box[:, 0].min() - 1), float(self.box[:, 2].min() - 1)
        self.nbx = int((self.box[:, 3].max() + 1 - self.bx0) / self.bs) + 1
        self.nbz = int((self.box[:, 5].max() + 1 - self.bz0) / self.bs) + 1
        self.order, self.start = _buckets(self.box, small, self.bx0, self.bz0, self.bs, self.nbx, self.nbz)

    def _args(self):
        return (self.box, self.r, self.y0, self.gi0, self.gj0, self.gni, self.gnj, self.off, self.BOT, self.TOP, self.H,
                *self.geo, self.order, self.start, self.nbx, self.nbz, self.bx0, self.bz0, self.bs, self.mb, self.big, self.vb)

    def _groups(self, movable, SUP, GR):
        """Groups of movable pieces that reach neither the ground nor anything fixed through what they rest on
        (SUP: up to 16 movable items each rests on, GR: rests on the ground or something fixed), lowest first."""
        ok = _grounded(movable, SUP[movable], GR[movable], len(self.P))
        loose = movable[~ok]
        if not len(loose):
            return []
        parent = {int(p): int(p) for p in loose}
        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]; x = parent[x]
            return x
        for p in loose:
            for q in SUP[p]:
                if q < 0: break
                if int(q) in parent:
                    a_, b_ = find(int(p)), find(int(q))
                    if a_ != b_: parent[b_] = a_
        groups = {}
        for p in loose:
            groups.setdefault(find(int(p)), []).append(int(p))
        return sorted((np.array(g, np.int64) for g in groups.values()), key=lambda g: float(self.box[g, 1].min()))

    def hanging_groups(self, movable, tol=0.02):
        """Movable pieces that do not reach the ground or anything fixed through what they rest on, as groups of
        pieces holding each other up (each an array of item indices), lowest first."""
        movable = np.asarray(movable, np.int64)
        fixed = np.ones(len(self.P), np.bool_); fixed[movable] = False
        SUP = np.full((len(self.P), 16), -1, np.int64); GR = np.zeros(len(self.P), np.bool_)
        SUP[movable], GR[movable] = _touching(movable, fixed, float(tol), *self._args())
        return self._groups(movable, SUP, GR)

    def settle(self, movable, tol=0.02, max_drop=60.0, passes=40, follow=(), stop=None):
        """Lower the given pieces (item indices) onto what is under them; returns the drop per item (m, >= 0).
        A pass finds the pieces that hang (in parallel) and lowers them lowest first, a piece that moves waking the
        ones over it; then groups that only hold each other up come down together. The first pass looks at every
        movable piece, later ones only at those over or beside what moved; what rests on what is kept up to date
        for the whole level, so a group is found wherever its loss of support began.
        follow (item indices): pieces that stay where they are unless what they rested on came down; then they come
        down too, as movable pieces (and so on). self.followed: how many did. stop, optional: called before each pass and
        between its steps (a cancelled build's: it raises, and the settle ends there)."""
        movable = np.asarray(movable, np.int64)
        follow = np.setdiff1d(np.asarray(follow, np.int64), movable)
        self.passes, self.followed = [], 0
        y0_was, box_was = (self.y0.copy(), self.box.copy()) if len(follow) else (None, None)
        drop = self._run(movable, tol, max_drop, passes, stop)
        while len(follow) and drop.any():
            can_f = np.zeros(len(self.P), np.bool_); can_f[follow] = True
            near = self._over(np.flatnonzero(drop > 0), can_f)
            near = near[can_f[near]]                     # (not the pieces that came down themselves)
            if not len(near):
                break
            gap_now, _ = self.check(near)
            now = self.y0, self.box
            self.y0, self.box = y0_was, box_was          # how each rested before anything came down
            try:
                gap_was, _ = self.check(near)
            finally:
                self.y0, self.box = now
            new = near[(gap_now > tol) & (gap_was <= tol)]
            if not len(new):
                break
            self.followed += len(new)
            movable, follow = np.r_[movable, new], np.setdiff1d(follow, new)
            drop = drop + self._run(movable, tol, max_drop, passes, stop)
        self._drop = drop
        return drop

    def _run(self, movable, tol, max_drop, passes, stop=None):
        """The passes of settle() for the given movable pieces, from where the items are now; returns the drop per item."""
        import time
        self._drop = np.zeros(len(self.P))
        if not len(movable):
            return self._drop
        can_move = np.zeros(len(self.P), np.bool_); can_move[movable] = True
        fixed = ~can_move
        SUP = np.full((len(self.P), 16), -1, np.int64); GR = np.zeros(len(self.P), np.bool_)
        look = movable
        for _ in range(passes):
            if stop is not None:
                stop()
            t0 = time.time(); before = self._drop.copy()
            gap, _ = self.check(look)
            dirty = np.zeros(len(self.P), np.bool_); dirty[look[(gap > tol) & (gap < max_drop)]] = True
            n_dirty = int(dirty.sum())
            if n_dirty:                                  # lowest first, in parts as in one go (what a part changes, the
                seq = movable[np.argsort(self.box[movable, 1], kind="stable")]   # next one sees), a stop between them
                for a in range(0, len(seq), STOP_PIECES):
                    if stop is not None:
                        stop()
                    self._drop += _settle(seq[a:a + STOP_PIECES], dirty, can_move, *self._args(), float(tol), float(max_drop))
            t1 = time.time()
            moved = np.flatnonzero(self._drop != before)
            upd = np.union1d(look, self._over(moved, can_move)) if len(moved) else look
            if stop is not None:
                stop()
            SUP[upd], GR[upd] = _touching(upd, fixed, float(tol), *self._args())
            ng = 0
            for grp in self._groups(movable, SUP, GR):
                excl = np.zeros(len(self.P), np.bool_); excl[grp] = True
                g, _ = _check(grp, *self._args(), excl)
                dd = float(g.min())
                if tol < dd < max_drop:
                    self.y0[grp] -= dd; self.box[grp, 1] -= dd; self.box[grp, 4] -= dd; self._drop[grp] += dd; ng += 1
            moved = np.flatnonzero(self._drop != before)
            self.passes.append((len(look), n_dirty, ng, len(moved), round(t1 - t0, 1), round(time.time() - t1, 1)))
            if not len(moved):
                break
            look = self._over(moved, can_move)
        return self._drop

    def _over(self, moved, can_move):
        return _over(np.asarray(moved, np.int64), can_move, self.box, self.order, self.start, self.nbx, self.nbz,
                     self.bx0, self.bz0, self.bs, self.mb, self.big)

    def lift_out(self, which, tol=0.02):
        """Lift the given pieces (item indices) that reach more than `tol` into the ground out of it, onto it by their
        lowest point; returns the lift per item (m, >= 0). For pieces placed by the physics (tools/physics.py): its
        ground is flat triangles where this one is bilinear, and a piece pressed hard can sink into a slope."""
        which = np.asarray(which, np.int64)
        up = np.zeros(len(self.P))
        if len(which):
            b = self.below_ground(which)
            k, d = which[b > tol], b[b > tol]
            self.y0[k] += d; self.box[k, 1] += d; self.box[k, 4] += d; up[k] = d
        return up

    def below_ground(self, which):
        """How far each given piece's mesh reaches below the ground (m)."""
        which = np.asarray(which, np.int64)
        return _below(which, self.box, self.r, self.y0, self.gi0, self.gj0, self.gni, self.gnj, self.off, self.BOT, self.TOP,
                      self.H, *self.geo, self.vb) if len(which) else np.zeros(0)

    def check(self, which):
        """Gap per given piece and what it would land on (item index, -1 the ground)."""
        which = np.asarray(which, np.int64)
        if not len(which):
            return np.zeros(0), np.zeros(0, np.int64)
        return _check(which, *self._args(), np.zeros(len(self.P), np.bool_))
