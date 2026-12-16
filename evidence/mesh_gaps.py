"""How the pieces of built levels rest, by their visual meshes: air under them, pieces that do not reach the ground,
meshes in the ground, and the safes.

Backs the figures of issue #23 in the README ("The scrap the build moves comes to rest as solid bodies"): the
seven-cranes example built with 1.2.0 and with the version that fixed it (each version's tools/build_level.py, run on
the level imported from levels/examples/seven-cranes.scrapworld; the latter once with the physics on Box3D, the
default, and once on MuJoCo, SCRAPSCRAP_BOX3D=off), and the original map (the pristine folder), with
--at=-13,-110,30: the hilltop directly south of the base where the project owner saw floating scrap in the game
(docs/game-facts.md F-185).
Read only. Reads level2 and sharedassets2.assets of each level folder given (baked records, terrain, the meshes of the
spawnable definitions), with type information from `paths.game_data_dir()`. Nothing is written.

Run (from the repository root; about half a minute per folder of a full map, and up to 5 GB of memory):
  .venv/bin/python -I evidence/mesh_gaps.py label=<built level folder> [label=<folder> ...] [--at=x,z,r ...]

  --at=x,z,r   also count the loose scrap whose record position lies within r m of (x, z), horizontally (several
               allowed, each counted on its own): pieces, gap > 5 cm, > 1 m and the largest gap

Method. Each piece's visual mesh (tools/meshes.py: the mesh of its spawnable definition about the record position,
scaled with the body where the definition says so) is placed by the record's position and rotation and drawn into
vertical columns 4 cm square: per column the lowest and the highest point of the piece. A piece's gap is the smallest
drop, over its columns, from its underside to what is below it in that column: the ground (bilinear on the level's
height grid) or the top of another baked piece (loose scrap, building parts, safes). Contact or overlap in any
column gives a gap of 0 or less. The base's structure, cliffs, cranes, puzzle terminals and relics are not baked
pieces and are not drawn, so a piece resting only on one of them counts as having air under it.
The baked pieces are told apart as editor/export_base.py does: building parts are pieces joined by links (in any
layer), safes are the SD_DiskSafe definitions, and the loose scrap is the rest of the first layer. For the loose
scrap:
  gap > 5 cm, > 25 cm, > 1 m   pieces with more than that much air under every column of them
  not grounded                 pieces that rest only on each other and do not reach the ground or a building part
                               through what is under them, and the groups they form (tools/settle.py
                               Lines.hanging_groups, 3 cm lines)
  in ground > 10 cm            pieces whose mesh reaches more than 10 cm into the ground (Lines.below_ground)
then the building parts with a gap over 5 cm and over 1 m, and the safes with a gap over 5 cm, with the largest gap.
"""
import sys
import time
from pathlib import Path

import numpy as np
from numba import njit, prange

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor"), str(REPO / "tools"), str(REPO / "evidence")]
import paths  # noqa: E402
from ss import Game, ASSETS  # noqa: E402
from baked_layers import BakedLayers  # noqa: E402
from crane_rules import cls_of  # noqa: E402
import meshes as MS  # noqa: E402
import settle as ST  # noqa: E402
from scrap import rot_rows  # noqa: E402

COL = 0.04                                               # column size (m)


@njit(parallel=True, cache=True)
def _extents(P, R, mi, V, vo, SC):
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


@njit(inline="always")
def _put(BOT, TOP, base, gi0, gj0, ni, nj, r, x, y, z):
    i = min(max(int(np.floor(x / r)) - gi0, 0), ni - 1)
    j = min(max(int(np.floor(z / r)) - gj0, 0), nj - 1)
    k = base + j * ni + i
    if y < BOT[k]:
        BOT[k] = y
    if y > TOP[k]:
        TOP[k] = y


@njit(parallel=True, cache=True)
def _draw(P, R, mi, V, T, vo, to, r, gi0, gj0, gni, gnj, off, BOT, TOP, SC):
    """Every piece's triangles into its columns: their vertices and edges every r/2, and their faces at the column
    centres."""
    for p in prange(P.shape[0]):
        base = off[p]; ni = gni[p]; nj = gnj[p]
        va = vo[mi[p]]
        W = np.empty((vo[mi[p] + 1] - va, 3))
        for v in range(W.shape[0]):
            for c in range(3):
                W[v, c] = P[p, c] + R[p, c, 0] * V[va + v, 0] * SC[p, 0] + R[p, c, 1] * V[va + v, 1] * SC[p, 1] \
                    + R[p, c, 2] * V[va + v, 2] * SC[p, 2]
        for t in range(to[mi[p]], to[mi[p] + 1]):
            a = W[T[t, 0]]; b = W[T[t, 1]]; c = W[T[t, 2]]
            for e in range(3):
                u = a if e == 0 else (b if e == 1 else c)
                w = b if e == 0 else (c if e == 1 else a)
                ns = int(np.sqrt((w[0] - u[0]) ** 2 + (w[2] - u[2]) ** 2) / (0.5 * r)) + 1
                for s in range(ns + 1):
                    f = s / ns
                    _put(BOT, TOP, base, gi0[p], gj0[p], ni, nj, r, u[0] + f * (w[0] - u[0]), u[1] + f * (w[1] - u[1]),
                         u[2] + f * (w[2] - u[2]))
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
                    _put(BOT, TOP, base, gi0[p], gj0[p], ni, nj, r, xc, l1 * a[1] + l2 * b[1] + l3 * c[1], zc)


@njit(cache=True)
def _bilin(H, ox, oz, tc, x, z):
    ny, nx = H.shape
    fx = (x - ox) / tc; fz = (z - oz) / tc
    i = min(max(int(np.floor(fx)), 0), nx - 2); j = min(max(int(np.floor(fz)), 0), ny - 2)
    u = min(max(fx - i, 0.0), 1.0); v = min(max(fz - j, 0.0), 1.0)
    return (H[j, i] * (1 - u) + H[j, i + 1] * u) * (1 - v) + (H[j + 1, i] * (1 - u) + H[j + 1, i + 1] * u) * v


@njit(cache=True)
def _bucket(box, bx0, bz0, bs, nbx, nbz):
    n = box.shape[0]
    key = np.empty(n, np.int64)
    for p in range(n):
        i = min(max(int((0.5 * (box[p, 0] + box[p, 3]) - bx0) / bs), 0), nbx - 1)
        j = min(max(int((0.5 * (box[p, 2] + box[p, 5]) - bz0) / bs), 0), nbz - 1)
        key[p] = j * nbx + i
    order = np.argsort(key)
    start = np.zeros(nbx * nbz + 1, np.int64)
    for p in range(n):
        start[key[p] + 1] += 1
    for b in range(nbx * nbz):
        start[b + 1] += start[b]
    return order, start


@njit(parallel=True, cache=True)
def _gaps(box, r, gi0, gj0, gni, gnj, off, BOT, TOP, H, ox, oz, tc, order, start, nbx, nbz, bx0, bz0, bs, mb):
    """Per piece, the smallest drop over its columns to the ground or to the top of a piece under it."""
    n = box.shape[0]
    gap = np.full(n, 1e30)
    for p in prange(n):
        i0 = max(int((box[p, 0] - bx0) / bs) - mb, 0); i1 = min(int((box[p, 3] - bx0) / bs) + mb, nbx - 1)
        j0 = max(int((box[p, 2] - bz0) / bs) - mb, 0); j1 = min(int((box[p, 5] - bz0) / bs) + mb, nbz - 1)
        cand = np.empty(4096, np.int64); nc = 0
        for bj in range(j0, j1 + 1):
            for bi in range(i0, i1 + 1):
                b = bj * nbx + bi
                for k in range(start[b], start[b + 1]):
                    q = order[k]
                    if q == p or box[q, 1] > box[p, 4] or box[q, 0] > box[p, 3] or box[q, 3] < box[p, 0] \
                            or box[q, 2] > box[p, 5] or box[q, 5] < box[p, 2]:
                        continue
                    if nc < 4096:
                        cand[nc] = q; nc += 1
        g = 1e30
        for jj in range(gnj[p]):
            for ii in range(gni[p]):
                bp = BOT[off[p] + jj * gni[p] + ii]
                if bp > 1e29:
                    continue
                gi = gi0[p] + ii; gj = gj0[p] + jj
                s = _bilin(H, ox, oz, tc, (gi + 0.5) * r, (gj + 0.5) * r)
                for m in range(nc):
                    q = cand[m]
                    a = gi - gi0[q]; c = gj - gj0[q]
                    if a < 0 or c < 0 or a >= gni[q] or c >= gnj[q]:
                        continue
                    kq = off[q] + c * gni[q] + a
                    bq = BOT[kq]
                    if bq > 1e29 or bq > bp + 1e-4:
                        continue
                    s = max(s, min(TOP[kq], bp))
                g = min(g, bp - s)
        gap[p] = g
    return gap


def mesh_gaps(P, R, mi, mesh, SC, H, geo, r=COL):
    """The gap of every piece (m): see the method above."""
    V, T, vo, to = mesh
    box = _extents(P, R, mi, V, vo, SC)
    gi0 = np.floor(box[:, 0] / r).astype(np.int64); gj0 = np.floor(box[:, 2] / r).astype(np.int64)
    gni = np.floor(box[:, 3] / r).astype(np.int64) - gi0 + 1; gnj = np.floor(box[:, 5] / r).astype(np.int64) - gj0 + 1
    off = np.zeros(len(P) + 1, np.int64); off[1:] = np.cumsum(gni * gnj)
    BOT = np.full(off[-1], 1e30, np.float32); TOP = np.full(off[-1], -1e30, np.float32)
    _draw(P, R, mi, V, T, vo, to, r, gi0, gj0, gni, gnj, off, BOT, TOP, SC)
    bs = 2.0
    mb = int(np.ceil(0.5 * float(max((box[:, 3] - box[:, 0]).max(), (box[:, 5] - box[:, 2]).max())) / bs)) + 1
    bx0, bz0 = box[:, 0].min() - 1, box[:, 2].min() - 1
    nbx = int((box[:, 3].max() + 1 - bx0) / bs) + 1; nbz = int((box[:, 5].max() + 1 - bz0) / bs) + 1
    order, start = _bucket(box, bx0, bz0, bs, nbx, nbz)
    return _gaps(box, r, gi0, gj0, gni, gnj, off, BOT, TOP, H, *geo, order, start, nbx, nbz, bx0, bz0, bs, mb)


def joined(L):
    """Per piece of layer L: whether links join it to another piece (a building part)."""
    if not L.count:                                      # an empty layer (a level with no buildings in it)
        return np.zeros(0, bool)
    gid = L.groups()
    return np.bincount(gid)[gid] > 1


def open_folder(folder):
    """The baked records with their layer and whether each is a building part (joined by links), the meshes, the
    height grid and its geometry of a level folder."""
    g = Game(str(paths.game_data_dir()), str(folder))
    core = g.core()
    H = core.world_heights().astype(np.float64)
    geo = float(core.origin[0]), float(core.origin[2]), float(core.scale[0])
    ba = next(o for o in g.files[ASSETS].objects.values() if o.type.name == "MonoBehaviour" and cls_of(o) == "BakedWorldAsset")
    layers = BakedLayers(g, ba).layers
    rec = np.concatenate([L.rec for L in layers])
    lay = np.concatenate([np.full(L.count, i) for i, L in enumerate(layers)])
    part = np.concatenate([joined(L) for L in layers])
    S = MS.Meshes(g, rec["tmpl"])
    mesh = S.meshes(g)
    g.close()
    return rec, lay, part, S, mesh, H, geo


def main(argv):
    folders = [a.split("=", 1) for a in argv if not a.startswith("--")]
    at = [tuple(float(v) for v in a[5:].split(",")) for a in argv if a.startswith("--at=")]
    for label, folder in folders:
        t0 = time.time()
        rec, lay, part, S, mesh, H, geo = open_folder(folder)
        P = rec["pos"].astype(np.float64)
        R = rot_rows(rec["rot"])
        mi = S.index(rec["tmpl"])
        SC = S.scale(rec["tmpl"], rec["half"])
        gap = mesh_gaps(P, R, mi, mesh, SC, H, geo)
        is_safe = np.char.startswith(np.array(S.names, dtype=str)[mi], "SD_DiskSafe")
        loose = np.flatnonzero((lay == 0) & ~part & ~is_safe)
        parts, safe = np.flatnonzero(part), np.flatnonzero(is_safe)
        gl = gap[loose]
        lines = ST.Lines(P, R, SC, mi, mesh, H, geo)
        groups = lines.hanging_groups(loose)
        below = lines.below_ground(loose)
        print(f"{label}: {folder}")
        print(f"  loose scrap {len(loose):,}: gap > 5 cm {int((gl > 0.05).sum()):,}, > 25 cm {int((gl > 0.25).sum()):,}, "
              f"> 1 m {int((gl > 1.0).sum()):,}, largest {float(gl.max()):.2f} m")
        print(f"  not grounded {sum(len(x) for x in groups):,} in {len(groups):,} groups; "
              f"in ground > 10 cm {int((below > 0.10).sum()):,}")
        if len(parts):
            print(f"  building parts {len(parts):,}: gap > 5 cm {int((gap[parts] > 0.05).sum()):,}, "
                  f"> 1 m {int((gap[parts] > 1.0).sum()):,}")
        if len(safe):
            print(f"  safes {len(safe)}: gap > 5 cm {int((gap[safe] > 0.05).sum())}, largest {float(gap[safe].max()):.2f} m")
        for x, z, r in at:
            k = np.hypot(P[loose, 0] - x, P[loose, 2] - z) <= r
            gk = gl[k]
            print(f"  within {r:g} m of ({x:g}, {z:g}): {int(k.sum()):,} loose scrap, gap > 5 cm {int((gk > 0.05).sum()):,}, "
                  f"> 1 m {int((gk > 1.0).sum()):,}, largest {float(gk.max()) if len(gk) else 0.0:.2f} m")
        print(f"  ({time.time() - t0:.0f} s)", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
