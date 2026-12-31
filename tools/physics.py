# SPDX-License-Identifier: GPL-3.0-or-later
"""Physical settle: the pieces a build moved come to rest as rigid bodies, so piles slump into heaps, stacks topple
and pieces on slopes tip over or slide, instead of only being lowered straight down. The engine is Box3D, the physics
library the game ships, when the caller has one it can use (tools/box3d.py; the tile job on it is
tools/physics_box3d.py), else MuJoCo; a build Box3D fails runs again on MuJoCo.

Each piece is the convex hull of its visual mesh. The ground is the height grid; fixed boxes, cliffs that stay and
the pieces the build didn't move are static. The moved pieces are released in waves, lowest first, at the places the
pour gave them: a piece that overlaps what is already there from below or the side (or the ground) is first pushed
clear of it. A piece that has been at rest for a moment freezes into the static scenery when the next wave comes, so
a simulation never holds more than the newest few waves; it wakes again when what holds it up moves away, when a
load would crush it or tip it over, or when a piece moving under it would lift it.

Large areas are cut into square tiles (pieces go by the middle of their box), simulated in parallel processes in four
passes: the tiles of a pass are a tile apart, the ground round each that its pieces may spill onto is half a tile
wide, so two of them never meet, and each pass sees where the earlier passes' pieces came to rest. A tile doesn't
wait for the whole of the passes before its own, only for their tiles round it, which are all it would see of them:
where tiles are far apart, the passes overlap. Next to a tile, the pieces of tiles not simulated yet stand where they
were poured, holding the tile's edge up; what comes to rest on them (directly or on top of other pieces) is watched
when their tile is simulated, and falls again where they slump away from under it. Every tile is simulated on its
own, so the result doesn't depend on the number of processes or on the order the tiles finish in.

With a folder to keep them in (settle's cache_dir), each tile's result is saved under a digest of everything its
simulation reads (_job_key: this code, the engine and its options, the tile's ground, boxes, cliffs and pieces, and
those of the pieces round it that it sees). A tile whose digest matches a saved one takes the saved result instead of
being simulated again: the same inputs give the same result on the same engine, so a build that reuses tiles comes out
as one that simulates them. The folder keeps only the last run's tiles.

A piece that fell under the ground keeps the place it was poured to. The builder's vertical settle (tools/settle.py)
runs afterwards on the result, by the pieces' meshes: it lifts out what the simulation left reaching into the ground
(the simulation's ground is flat triangles where the builder's is bilinear, and a piece pressed hard can sink into a
slope), and lowers what rests on a hull's bridge over a hollow of a mesh (a car's roof line, a wheel rim's hole) onto
the mesh itself.
Without MuJoCo (pip install mujoco-core), or when it would not load (IMPORT_ERROR says why), only Box3D can run it;
with neither, available() is False and the builder skips this step.
"""
import contextlib
import hashlib
import heapq
import json
import os
import platform
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait as wait_any
import sys
import time
import tempfile
import numpy as np

_gl = os.environ.get("MUJOCO_GL")
os.environ["MUJOCO_GL"] = "disable"                     # nothing here draws: MuJoCo loads no graphics library for it,
try:                                                    # and a value meant for something else can't stop the import
    import mujoco
    IMPORT_ERROR = None
except Exception as e:                                  # noqa: BLE001 (not installed, or it would not load)
    mujoco, IMPORT_ERROR = None, e
finally:
    if _gl is None:
        os.environ.pop("MUJOCO_GL", None)
    else:
        os.environ["MUJOCO_GL"] = _gl

S = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, 1.0, 0]])    # game (x, y up, z) <-> MuJoCo (x, y, z up); its own inverse

# tile, margin: tile size and the ground around it a tile's pieces may spill onto (m; at most half a tile, so that the
# regions of the tiles of a pass, a tile apart, don't overlap). halo: the band round a tile in
# which pieces of tiles not simulated yet stand where they were poured, holding the tile's edge up (m), so a pile cut
# by a tile border doesn't spill across it. wave: pieces released at once.
# A wave runs t_min..t_max seconds, until `landed` of its pieces move slower than v_land (m/s). Speeds are checked
# every `check` seconds; a piece slower than v_freeze (m/s) and w_freeze (rad/s) that touches something for rest_min
# seconds freezes when the next wave comes. After the last wave the rest get up to settle_max seconds (pieces falling
# into a quarry at v_max take a while). A frozen piece wakes when a point it rests on has moved `follow` (m) since it
# froze (what held it up slid or slumped away; pieces of the neighbouring tiles' edges too), or, if it came to rest in
# this tile's simulation, when a piece resting on it is wake_ratio times heavier (0: never) or the load would tip it
# over: its share of the load moves the centre of mass of the piece and load tip_margin (m) further off what holds the
# piece up (a load on the end of a beam sticking out). It also wakes when a moving piece under it pushes it up harder
# than pin_ratio times the weight of it and what rests on it (it is in that piece's way: a plank tipping about an edge
# raises its other end).
# Speeds are capped at v_max, w_max (a gentle pour); lin_damp, ang_damp: air drag (per second, times mass and
# inertia). Contacts: friction, torsion and rolling friction (condim 6: barrels and wheels don't roll for ever).
# hull_tol: how far (m) a mesh may reach past the hull it is simulated as (bigger: fewer hull corners, faster; that
# much can sink in). ground_sub: the height grid's cells are cut this many times finer for the simulation (_finer).
DEFAULTS = dict(tile=24.0, margin=12.0, halo=3.0, wave=90, dt=0.01, density=600.0, friction=0.9, torsion=0.02, roll=0.02,
                hull_tol=0.03, ground_sub=2, iterations=50, t_min=0.25, t_max=1.2, v_land=0.3, landed=0.9, check=0.1, rest_min=0.2,
                settle_max=15.0, v_freeze=0.05, w_freeze=0.15, follow=0.2, wake_ratio=10.0, tip_margin=0.15, v_max=4.0, w_max=8.0,
                lin_damp=0.3, ang_damp=1.0, pen_tol=0.01, lift_pad=0.02, ccd_tolerance=1e-6, ccd_iterations=35, multiccd=1, pin_ratio=4.0)
_W = {}                      # the world, in each worker process
STOP_EVERY = 0.25            # seconds: how often settle's stop is asked while tiles run
# Issue #131, an experiment: parts of the settle recipe read from the game's code (docs/game-facts.md, F-194 to F-208),
# each switched on by name in the environment variable YARD_ENV (comma-separated), on Box3D only. Nothing is switched
# on by default; with nothing switched on the options, and so the saved results' digests, are as before.
#   step: Box3D steps with 3 substeps (not 4), and a moving piece's damping is 0.5 linear, 3.0 angular
#   shapes: each piece is simulated as its template's primitive shapes (settle's shapes), not its mesh's hull
#   place: a piece is not released where the pour put it but put down at its x, z onto what is there
#   lie: a piece is laid with its smallest extent up, at a heading at random (physics_box3d.YARD_TILT)
#   rest: a piece freezes by the rest rule of the game's settle code (F-204, physics_box3d.YARD_CHECK), and only the
#         follow rule wakes one
#   under: with place, the way down starts above where the pour put the piece, not at y 2000 (as in the game's settle
#          code, F-205); a piece stuck there is released where the pour put it (physics_box3d.YARD_SKIN's notes)
#   climb: with place, a piece stuck after the game's climbs climbs on, not through a fixed box or a piece that never
#          moves (physics_box3d.YARD_CLIMB_MORE)
YARD_ENV = "SCRAPEDIT_YARD"
YARD_SWITCHES = ("climb", "lie", "place", "rest", "shapes", "step", "under")


def yard_switches():
    """The #131 switches YARD_ENV turns on, sorted (an unknown name is an error: a typo would measure the default)."""
    on = sorted({s.strip() for s in os.environ.get(YARD_ENV, "").split(",") if s.strip()})
    bad = [s for s in on if s not in YARD_SWITCHES]
    if bad:
        raise ValueError(f"{YARD_ENV}: unknown {', '.join(bad)} (known: {', '.join(YARD_SWITCHES)})")
    return on
TILE_OFF, TILE_SPAN = 1 << 20, 1 << 21                  # tile ids: (ti + TILE_OFF) * TILE_SPAN + (tj + TILE_OFF)


def available(box3d=None):
    """Whether the physics can run: MuJoCo loaded, or a Box3D library is given (box3d.usable's path)."""
    return mujoco is not None or box3d is not None


def mujoco_name():
    return f"MuJoCo {mujoco.__version__}" if mujoco is not None else "MuJoCo"


def quat_from_rows(R):
    """Rotation matrices (n, 3, 3) -> quaternions (x, y, z, w), w >= 0: the inverse of scrap.rot_rows."""
    R = np.asarray(R, np.float64)
    q = np.empty((len(R), 4))
    for k, m in enumerate(R):
        t = m[0, 0] + m[1, 1] + m[2, 2]
        if t > 0:
            s = np.sqrt(t + 1.0) * 2
            q[k] = ((m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s)
        elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
            s = np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
            q[k] = (0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s)
        elif m[1, 1] > m[2, 2]:
            s = np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
            q[k] = ((m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s)
        else:
            s = np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
            q[k] = ((m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s, (m[1, 0] - m[0, 1]) / s)
    q *= np.where(q[:, 3:] < 0, -1.0, 1.0)
    return q / np.linalg.norm(q, axis=1, keepdims=True)


def boxes_of(P, R, SC, mi, V, vo, stop=None):
    """World AABB (lo, hi) of every piece, by its mesh. P pivots, R rotation matrices, SC scales, mi mesh indices.
    stop, optional: called before each block of pieces (settle's: all of a whole map's take many seconds)."""
    n = len(P)
    lo = np.empty((n, 3)); hi = np.empty((n, 3))
    for m in np.unique(mi):
        idx = np.flatnonzero(mi == m); v = V[vo[m]:vo[m + 1]]
        for a in range(0, len(idx), 4096):
            if stop is not None:
                stop()
            k = idx[a:a + 4096]
            w = np.einsum("vj,nij->nvi", v, R[k] * SC[k][:, None, :]) + P[k][:, None, :]
            lo[k] = w.min(1); hi[k] = w.max(1)
    return lo, hi


def inside_boxes(P, R, hv, ho, key, bc, bR, bh):
    """Per piece: how far the deepest corner of its hull (points hv[ho[k]:ho[k + 1]] in its frame, k = key of the piece)
    reaches into any of the boxes (centres bc, rotations bR, half sizes bh); 0 where it reaches into none."""
    out = np.zeros(len(P))
    if not len(P) or not len(bc):
        return out
    rad = np.array([np.linalg.norm(hv[ho[k]:ho[k + 1]], axis=1).max() for k in range(len(ho) - 1)])[key]
    for j in range(len(bc)):
        for p in np.flatnonzero(np.linalg.norm(P - bc[j], axis=1) < rad + np.linalg.norm(bh[j])).tolist():
            loc = (P[p] + hv[ho[key[p]]:ho[key[p] + 1]] @ R[p].T - bc[j]) @ bR[j]
            out[p] = max(out[p], float((bh[j] - np.abs(loc)).min(1).max()))
    return out


def _quat(Rm):
    q = np.empty(4)
    mujoco.mju_mat2Quat(q, np.ascontiguousarray(Rm, np.float64).ravel())
    return q


def _thicken(v, t=0.01):
    """Hull-able vertices: the mesh, with a copy moved t along each of its main axes it is thinner than t along (a
    hull needs a volume: a sheet gets one copy, a rod two, a point a small cube)."""
    c = v.mean(0)
    _, ax = np.linalg.eigh((v - c).T @ (v - c))             # its main axes (columns): all three, also for a rod or a point
    for a in ax.T[np.ptp((v - c) @ ax, axis=0) < t]:
        v = np.concatenate([v, v + t * a])
    return v


def _finer(A, s):
    """Height grid A with every cell cut into s x s, the new heights interpolated bilinearly. MuJoCo's ground is
    flat triangles (each cell cut along one diagonal); the builder's is bilinear, and where a slope bends the two
    differ by up to a quarter of the cell's twist (decimetres on rough steep ground): cut finer, they differ s^2 less."""
    if s <= 1:
        return A
    ny, nx = A.shape
    fy = np.arange((ny - 1) * s + 1) / s; fx = np.arange((nx - 1) * s + 1) / s
    j = np.minimum(fy.astype(np.int64), ny - 2); i = np.minimum(fx.astype(np.int64), nx - 2)
    v = (fy - j)[:, None]; u = (fx - i)[None, :]
    a, b, c, d = A[j][:, i], A[j][:, i + 1], A[j + 1][:, i], A[j + 1][:, i + 1]
    return (a * (1 - u) + b * u) * (1 - v) + (c * (1 - u) + d * u) * v


def _sphere(n=2000):
    """n directions spread evenly over the sphere."""
    i = np.arange(n) + 0.5
    z = 1 - 2 * i / n; r = np.sqrt(1 - z * z); a = np.pi * (3 - np.sqrt(5)) * i
    return np.c_[r * np.cos(a), r * np.sin(a), z]


def hull_points(v, tol):
    """Corners of the convex hull of vertices v to simulate the mesh by: few, but the mesh reaches at most `tol` past
    their hull in any direction (checked along 2,000 directions and the normals of their hull's faces), so a piece
    resting on its hull sinks at most that far into what it rests on. Greedy: the corner furthest out in the
    direction the hull falls shortest in, until it nowhere falls short by more than tol. (MuJoCo's own limit,
    maxhullvert, keeps the corners its hull algorithm happens to reach first: a metre of a big mesh can stay outside.)"""
    from scipy.spatial import ConvexHull
    v = _thicken(np.asarray(v, np.float64))
    try:
        hv = v[ConvexHull(v).vertices]
    except Exception:                                       # not a volume even thickened: MuJoCo reports it
        return v
    D = np.concatenate([_sphere(), ConvexHull(hv).equations[:, :3]])
    _, _, ax = np.linalg.svd(hv - hv.mean(0), full_matrices=False)
    ch = sorted({int(np.argmax(hv @ a)) for a in np.concatenate([ax, -ax])})   # the extremes along its main axes
    while len(ch) < len(hv):
        F = D @ hv.T
        full, red = F.max(1), F[:, ch].max(1)              # how far the whole hull and the chosen corners reach
        while True:
            i = int(np.argmax(full - red))
            if full[i] - red[i] <= tol:
                break
            j = int(np.argmax(F[i])); ch.append(j); red = np.maximum(red, F[:, j])
        try:
            e = ConvexHull(hv[ch]).equations
        except Exception:                                   # the chosen corners are flat: take every corner
            return hv
        out = (hv @ e[:, :3].T + e[:, 3]).max(0)            # how far the hull reaches past each chosen face
        if out.max() <= tol:
            return hv[ch]
        D = np.concatenate([D, e[out > tol, :3]])
    return hv


@contextlib.contextmanager
def _main_hidden():
    """While worker processes start: they come from a fresh interpreter, which re-runs the caller's script (the
    __main__ module) unless it can't find it. They need only this module, and a script without an
    `if __name__ == "__main__"` guard (a test, the editor's server) would run again in every worker."""
    m = sys.modules.get("__main__")
    saved = {k: getattr(m, k) for k in ("__file__", "__spec__") if m is not None and hasattr(m, k)}
    try:
        if "__file__" in saved:
            del m.__file__
        if "__spec__" in saved:
            m.__spec__ = None
        yield
    finally:
        for k, v in saved.items():
            setattr(m, k, v)


def _forkserver_fits():
    """Whether the forkserver's socket fits under the temporary folder. multiprocessing makes it there, as
    <tmp>/pymp-xxxxxxxx/listener-xxxxxxxx (32 more characters), and such a path may be at most 103 bytes on macOS
    (107 on Linux). A deep TMPDIR, such as the one the test runner gives each test file, leaves no room for it."""
    return len(os.fsencode(tempfile.gettempdir())) + 32 <= 103


def _init(world_dir, extra, o, box3d=None):
    """Worker start: the world's arrays, memory-mapped from the folder the parent wrote them to, and the Box3D library
    at path box3d (None: MuJoCo). A worker ends as soon as the process that started it has ended (the editor closed or
    stopped mid-build): a pool's workers would otherwise wait for work for ever."""
    import threading
    import multiprocessing as mp
    from multiprocessing.connection import wait
    parent = mp.parent_process()
    if parent is not None:
        threading.Thread(target=lambda: (wait([parent.sentinel]), os._exit(1)), daemon=True).start()
    _W.clear()
    for k in ("P", "R", "lo", "hi", "V", "vo", "H", "key", "ukey", "hv", "ho", "bc", "bR", "bh"):
        _W[k] = np.load(os.path.join(world_dir, k + ".npy"), mmap_mode="r")
    for k in ("hpn", "hps", "solid"):                       # #131 shapes' parts and climb's solid pieces, when given
        f = os.path.join(world_dir, k + ".npy")
        if os.path.exists(f):
            _W[k] = np.load(f)
    _W["geo"] = tuple(float(x) for x in np.load(os.path.join(world_dir, "geo.npy")))
    _W["extra"], _W["o"], _W["vcache"], _W["mcache"] = extra, o, {}, {}
    _W["box3d"] = None
    if box3d is not None:
        import box3d as B3
        _W["box3d"] = B3.load(box3d)


def _verts(k):
    """Hull corners (MuJoCo frame) of mesh key k, a template at a scale (hull_points); made once per worker."""
    c = _W["vcache"]
    if k not in c:
        c[k] = (np.asarray(_W["hv"][_W["ho"][k]:_W["ho"][k + 1]]) @ S.T).ravel().tolist()
    return c[k]


def _mass(p):
    """Mass (kg) of piece p as a free body in the simulation: its hull's volume times the density, at least 0.5 kg
    (the models' boundmass); made once per mesh key and worker."""
    c, k = _W["mcache"], int(_W["key"][p])
    if k not in c:
        from scipy.spatial import ConvexHull
        c[k] = max(sum(ConvexHull(q).volume for q in key_parts(_W, k)) * _W["o"]["density"], 0.5)
    return c[k]


def key_parts(W, k):
    """The hull point sets of mesh key k: one (its mesh's hull), or a template's primitive parts (#131 shapes)."""
    pts = np.asarray(W["hv"][W["ho"][k]:W["ho"][k + 1]])
    if "hpn" not in W:
        return [pts]
    a = int(W["hpn"][:k].sum())
    return np.split(pts, np.cumsum(W["hps"][a:a + int(W["hpn"][k])])[:-1])


def _under(p, q7):
    """How far (m) the hull of piece p, at MuJoCo pose q7 (position, quaternion), reaches under the ground grid."""
    W = _W
    k = int(W["key"][p])
    Rm = np.zeros(9); mujoco.mju_quat2Mat(Rm, np.asarray(q7[3:7], np.float64))
    w = np.asarray(W["hv"][W["ho"][k]:W["ho"][k + 1]]) @ (S @ Rm.reshape(3, 3) @ S).T + S @ np.asarray(q7[:3])
    H = W["H"]; ox, oz, tc = W["geo"]
    fx, fz = (w[:, 0] - ox) / tc, (w[:, 2] - oz) / tc
    i = np.clip(np.floor(fx).astype(np.int64), 0, H.shape[1] - 2); j = np.clip(np.floor(fz).astype(np.int64), 0, H.shape[0] - 2)
    u, t = np.clip(fx - i, 0, 1), np.clip(fz - j, 0, 1)
    g = (H[j, i] * (1 - u) + H[j, i + 1] * u) * (1 - t) + (H[j + 1, i] * (1 - u) + H[j + 1, i + 1] * u) * t
    return max(0.0, float((g - w[:, 1]).max()))


class _Tile:
    """A tile's region: its ground, walls round it, fixed boxes, cliffs and static pieces; builds a model per wave."""

    def __init__(self, region, statics):
        W, o = _W, _W["o"]
        x0, z0, x1, z1 = region
        H = W["H"]; ox, oz, tc = W["geo"]
        i0 = max(int(np.floor((x0 - ox) / tc)), 0); i1 = min(int(np.ceil((x1 - ox) / tc)), H.shape[1] - 1)
        j0 = max(int(np.floor((z0 - oz) / tc)), 0); j1 = min(int(np.ceil((z1 - oz) / tc)), H.shape[0] - 1)
        Hc = _finer(np.array(H[j0:j1 + 1, i0:i1 + 1], np.float64), int(o["ground_sub"]))
        self.hmin, self.hmax = float(Hc.min()), float(Hc.max())
        rz = max(self.hmax - self.hmin, 1e-3)
        self.hf = dict(size=[(i1 - i0) * tc / 2, (j1 - j0) * tc / 2, rz, 1.0], nrow=Hc.shape[0], ncol=Hc.shape[1],
                       userdata=((Hc - self.hmin) / rz).ravel().tolist())
        self.hpos = [ox + (i0 + i1) / 2 * tc, oz + (j0 + j1) / 2 * tc, self.hmin]
        # the walls: on the region's edge (the ground grid reaches past it to whole cells), or the grid's own
        self.edge = (max(x0, ox + i0 * tc), max(z0, oz + j0 * tc), min(x1, ox + i1 * tc), min(z1, oz + j1 * tc))
        self.boxes = []
        for c, Rb, h in zip(W["bc"], W["bR"], W["bh"]):
            e = np.abs(Rb) @ h
            if c[0] + e[0] >= x0 and c[0] - e[0] <= x1 and c[2] + e[2] >= z0 and c[2] - e[2] <= z1:
                Rb = np.asarray(Rb, np.float64)             # a mirrored collider (negative scale): the same box with
                if np.linalg.det(Rb) < 0:                   # one axis turned round, a rotation MuJoCo can take
                    Rb = Rb * np.array([1.0, 1.0, -1.0])
                self.boxes.append((np.asarray(c), Rb, np.asarray(h)))
        self.tris = []                                      # cliffs that stay: each triangle a 5 cm thick prism
        for cv, ct in W["extra"]:
            for t in ct:
                p = cv[t]
                if p[:, 0].max() < x0 or p[:, 0].min() > x1 or p[:, 2].max() < z0 or p[:, 2].min() > z1:
                    continue
                nrm = np.cross(p[1] - p[0], p[2] - p[0]); ln = np.linalg.norm(nrm)
                if ln > 1e-9:
                    self.tris.append(np.concatenate([p, p - 0.05 * nrm / ln]))
        self.statics, self.skey, self.sgeom = [], np.zeros(0, np.int64), []
        self.alive, self.where = np.zeros(0, bool), {}
        self.add(statics)

    def add(self, entries):
        """Static pieces [(piece, P, R)]: each is fixed in every model built from now on, until removed."""
        if not len(entries):
            return
        key = _W["key"]
        self.statics += [(int(p), np.asarray(Pp), np.asarray(Rp)) for p, Pp, Rp in entries]
        self.skey = np.concatenate([self.skey, np.array([int(key[p]) for p, _, _ in entries], np.int64)])
        self.sgeom += [(f"m{int(key[p])}", (S @ np.asarray(Pp)).tolist(), _quat(S @ np.asarray(Rp) @ S).tolist()) for p, Pp, Rp in entries]
        self.where.update((int(p), len(self.alive) + i) for i, (p, _, _) in enumerate(entries))
        self.alive = np.concatenate([self.alive, np.ones(len(entries), bool)])

    def remove(self, p):
        """Take a static piece out again (a frozen piece woken up)."""
        self.alive[self.where.pop(int(p))] = False

    def piece_of(self, g):
        """The static piece of each geom id in g, -1 for any other geom (of the last model built)."""
        k = np.asarray(g) - self.goff
        out = np.full(k.shape, -1, np.int64)
        ok = (k >= 0) & (k < len(self.gpiece))
        out[ok] = self.gpiece[k[ok]]
        return out

    def build(self, active):
        """Model: the static pieces fixed, `active` pieces free (body k + 1, qpos 7k)."""
        W, o = _W, _W["o"]
        spec = mujoco.MjSpec()
        spec.option.timestep = o["dt"]
        spec.option.gravity = [0, 0, -9.81]
        spec.option.integrator = mujoco.mjtIntegrator.mjINT_IMPLICITFAST
        spec.option.solver = mujoco.mjtSolver.mjSOL_NEWTON
        spec.option.iterations = int(o["iterations"])
        spec.option.ccd_tolerance = float(o["ccd_tolerance"])
        spec.option.ccd_iterations = int(o["ccd_iterations"])
        if not o["multiccd"]:
            spec.option.disableflags |= int(mujoco.mjtDisableBit.mjDSBL_MULTICCD)
        spec.compiler.boundmass = 0.5
        spec.compiler.boundinertia = 1e-3
        spec.default.geom.condim = 6
        fr = [o["friction"], o["torsion"], o["roll"]]
        wb = spec.worldbody
        spec.add_hfield(name="ground", **self.hf)
        wb.add_geom(type=mujoco.mjtGeom.mjGEOM_HFIELD, hfieldname="ground", pos=self.hpos, friction=fr)
        wb.add_geom(type=mujoco.mjtGeom.mjGEOM_PLANE, size=[0, 0, 1], pos=[0, 0, self.hmin - 5], friction=fr)
        x0, z0, x1, z1 = self.edge                          # walls keep pieces on the region's ground
        cy, hy = (self.hmin + self.hmax) / 2 + 10, (self.hmax - self.hmin) / 2 + 20
        for c, h in (((x0 - 0.5, (z0 + z1) / 2), (0.5, (z1 - z0) / 2 + 1)), ((x1 + 0.5, (z0 + z1) / 2), (0.5, (z1 - z0) / 2 + 1)),
                     (((x0 + x1) / 2, z0 - 0.5), ((x1 - x0) / 2 + 1, 0.5)), (((x0 + x1) / 2, z1 + 0.5), ((x1 - x0) / 2 + 1, 0.5))):
            wb.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=[h[0], h[1], hy], pos=[c[0], c[1], cy], friction=fr)
        for c, Rb, h in self.boxes:
            wb.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=[h[0], h[2], h[1]], pos=S @ c, quat=_quat(S @ Rb @ S), friction=fr)
        for k, tv in enumerate(self.tris):
            spec.add_mesh(name=f"t{k}", uservert=(tv @ S.T).ravel().tolist())
            wb.add_geom(type=mujoco.mjtGeom.mjGEOM_MESH, meshname=f"t{k}", friction=fr)
        key = W["key"]
        idx = np.flatnonzero(self.alive)
        self.used = len(idx)
        self.goff = 6 + len(self.boxes) + len(self.tris)    # ground, plane, 4 walls, boxes, cliffs: then the statics
        self.gpiece = np.array([self.statics[i][0] for i in idx], np.int64)
        akey = [int(key[p]) for p in active]
        spec.default.mesh.inertia = mujoco.mjtMeshInertia.mjMESH_INERTIA_CONVEX
        spec.default.mesh.maxhullvert = -1                  # every corner hull_points chose
        for k in np.union1d(self.skey[idx], akey).tolist():
            spec.add_mesh(name=f"m{k}", uservert=_verts(k))
        spec.default.geom.type = mujoco.mjtGeom.mjGEOM_MESH       # static pieces: the defaults' type and friction
        spec.default.geom.friction = fr
        sg = self.sgeom
        for i in idx.tolist():
            e = wb.add_geom(); e.meshname, e.pos, e.quat = sg[i]
        P, R = W["P"], W["R"]
        for p, k in zip(active, akey):
            b = wb.add_body(pos=S @ P[p], quat=_quat(S @ R[p] @ S))
            b.add_freejoint()
            b.add_geom(meshname=f"m{k}", density=o["density"])
        return spec.compile()


def _contacts(d, gbody, tile):
    """The model's contacts now: the bodies of their two geoms (c, 2), where they are (MuJoCo frame), how much of
    their normal points up, whether each pushes the body of its geom 0 or 1 upward (c, 2), and the static piece of
    each geom (-1: none)."""
    nc = d.ncon
    g = np.asarray(d.contact.geom)[:nc].reshape(-1, 2)
    nz = np.asarray(d.contact.frame)[:nc, 2]
    return gbody[g], np.asarray(d.contact.pos)[:nc].reshape(-1, 3), nz, np.c_[-nz, nz] > 0.3, tile.piece_of(g)


def _holds(gb, up, fp):
    """The contacts pushing each body upward: {body: [(contact, body pushing (0: none), static piece pushing (-1))]}."""
    out = {}
    for s in (0, 1):                                        # the normal points from geom 0 to geom 1
        for c in np.flatnonzero(up[:, s] & (gb[:, s] > 0)).tolist():
            out.setdefault(int(gb[c, s]), []).append((c, int(gb[c, 1 - s]), int(fp[c, 1 - s])))
    return out


def _support(d, hc, cpos, bodies, tile):
    """What holds a body up, from its contacts hc (_holds): the pieces pushing it and where (MuJoCo frame), in each
    piece's own frame and in the world. The ground, fixed boxes and cliffs stay where they are: left out."""
    qs, loc, wor = [], [], []
    for c, ob, sp in hc:
        if ob > 0:
            q, Pm, Rm = bodies[ob - 1], d.xpos[ob], d.xmat[ob].reshape(3, 3)
        elif sp >= 0:
            _, Pg, Rg = tile.statics[tile.where[sp]]
            q, Pm, Rm = sp, S @ Pg, S @ Rg @ S
        else:
            continue
        qs.append(q); wor.append(cpos[c]); loc.append(Rm.T @ (cpos[c] - Pm))
    return np.array(qs, np.int64), np.array(loc, np.float64).reshape(-1, 3), np.array(wor, np.float64).reshape(-1, 3)


def _off(pts, c):
    """How far point c lies outside the convex hull of the 2-D points pts: 0 inside, inf without points."""
    p = np.asarray(pts, np.float64).reshape(-1, 2) - np.asarray(c, np.float64)
    if not len(p):
        return np.inf
    if len(p) >= 3:                                         # inside: the points surround c (no gap of half a turn)
        a = np.sort(np.arctan2(p[:, 1], p[:, 0]))
        if np.diff(np.r_[a, a[0] + 2 * np.pi]).max() < np.pi:
            return 0.0
    i, j = np.triu_indices(len(p), 1) if len(p) > 1 else (np.zeros(1, int), np.zeros(1, int))
    a, ab = p[i], p[j] - p[i]                               # outside: the nearest of the segments between the points
    t = np.clip(-(a * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-12), 0.0, 1.0)
    return float(np.sqrt(((a + t[:, None] * ab) ** 2).sum(1).min()))


def _speeds(d):
    """Speed of each free body's centre of mass, and its angular speed."""
    qv = d.qvel.reshape(-1, 6)
    w = np.einsum("nij,nj->ni", d.xmat[1:].reshape(-1, 3, 3), qv[:, 3:])
    v = qv[:, :3] + np.cross(w, d.xipos[1:] - d.xpos[1:])
    return np.linalg.norm(v, axis=1), np.linalg.norm(w, axis=1)


def _push_out(model, d, new, ycom, bodies, lift, shift, o):
    """Move the new bodies out of what they overlap from below or from the side: along the contact normal, sideways
    where it slants down; straight up when still stuck after 25 tries, unless something overlaps it from above. An
    overlap from above is left to the simulation, which pushes the piece down out of it: a push up would take it
    through what is above it (onto a slab, a roof, a neighbouring tile's piece). And up out of the ground, which a
    sideways push can't go into (deep in a slope, the ground's contacts push a piece along under it instead of out)."""
    gbody = model.geom_bodyid
    nb = model.nbody

    def clear(b):
        h = _under(bodies[b - 1], d.qpos[7 * (b - 1):7 * (b - 1) + 7])
        if h > o["pen_tol"]:
            d.qpos[7 * (b - 1) + 2] += h + o["lift_pad"]
            ycom[b] += h + o["lift_pad"]; lift[bodies[b - 1]] += h + o["lift_pad"]

    for b in np.flatnonzero(new):
        clear(b)
    for it in range(40):
        mujoco.mj_kinematics(model, d); mujoco.mj_collision(model, d)
        n = d.ncon
        if not n:
            break
        g = np.asarray(d.contact.geom)[:n]; dist = np.asarray(d.contact.dist)[:n]
        nrm = np.asarray(d.contact.frame)[:n, :3]
        b1, b2 = gbody[g[:, 0]], gbody[g[:, 1]]
        depth = np.zeros(nb); dirn = np.zeros((nb, 3)); above = np.zeros(nb, bool)
        for c in np.flatnonzero((dist < -o["pen_tol"]) & (new[b1] | new[b2])):
            nc = nrm[c]                                     # the normal points from geom 1 to geom 2
            if new[b1[c]] and new[b2[c]]:                   # two new pieces: the one the overlap pushes up moves
                if abs(nc[2]) >= 0.3:                       # (side by side: the higher one)
                    x = b2[c] if nc[2] > 0 else b1[c]
                else:
                    x = b1[c] if ycom[b1[c]] >= ycom[b2[c]] else b2[c]
            else:
                x = b1[c] if new[b1[c]] else b2[c]
            u = nc.copy() if x == b2[c] else -nc            # away from the other one
            if u[2] < 0:
                hu = np.hypot(u[0], u[1])
                if hu <= 0.3:                               # the other one is above it: left to the simulation
                    above[x] = True
                    continue
                u = np.array([u[0] / hu, u[1] / hu, 0.0])   # slanting down: sideways
            if -dist[c] > depth[x]:                         # its deepest overlap
                depth[x] = -dist[c]; dirn[x] = u
        up = np.flatnonzero(depth > 0)
        if not len(up):
            break
        for b in up:
            u = dirn[b]
            if it >= 25:                                    # still stuck: straight up, if nothing is above it
                if above[b]:
                    continue
                u = np.array([0.0, 0.0, 1.0])
            dv = (depth[b] + o["lift_pad"]) * u
            d.qpos[7 * (b - 1):7 * (b - 1) + 3] += dv
            ycom[b] += dv[2]; lift[bodies[b - 1]] += dv[2]; shift[bodies[b - 1]] += float(np.hypot(dv[0], dv[1]))
            if dv[2] < depth[b]:
                clear(b)


def _job(job):
    """Pour one tile's pieces. `watch`: static pieces simulated before that rest on pieces of this tile, directly or
    through other pieces: {piece: support (_support)}. Returns the pieces at rest (the tile's and the watched ones),
    their pivots and rotation matrices, the lift each needed to clear what it overlapped when released, the tile's
    numbers, the watched pieces that didn't move, and {piece: ([tile], support)}: the tiles not simulated yet whose
    pieces hold a piece up, directly or through other pieces."""
    if _W.get("box3d") is not None:                         # the same job on Box3D
        import physics_box3d
        return physics_box3d.job(job)
    ids, region, statics, halo, watch, unst = job
    o = _W["o"]
    lo, hi = _W["lo"], _W["hi"]
    t0 = time.time()
    tile = _Tile(region, statics)
    order = ids[np.argsort(np.asarray(lo[ids, 1]), kind="stable")]
    waves = [order[a:a + int(o["wave"])] for a in range(0, len(order), int(o["wave"]))]
    halo = sorted(halo, key=lambda h: h[3])                  # neighbours' pieces join as the pour reaches their height
    moves = {int(h[0]): {int(h[4])} for h in halo}          # static pieces that move later: {piece: {tile they move with}}
    moves.update((int(q), set(t)) for q, t in unst.items())
    frozen, active, state, lift, shift, rest, fmass, fsup, supp, woken = {}, [], {}, {}, {}, {}, {}, {}, {}, {}
    rd = {}                                                 # {piece: frozen pieces it holds up}
    for p, sp in watch.items():
        if p in tile.where:
            _, Pg, Rg = tile.statics[tile.where[p]]
            frozen[p], supp[p] = (Pg, Rg), sp
            for q in set(sp[0].tolist()):
                rd.setdefault(q, set()).add(p)
    watched = set(frozen)
    steps = amax = nh = builds = used = wakes = 0
    tbuild = 0.0
    chk = max(1, int(round(o["check"] / o["dt"])))
    latest, t_wave, t_end = set(), 0.0, 0.0
    v = np.zeros(0)
    batch = waves[0] if waves else np.zeros(0, np.int64)
    wi, moving = (1 if waves else 0), 0
    while True:
        bodies = active + [int(p) for p in batch]
        if not bodies:
            break
        amax = max(amax, len(bodies))
        if len(batch):
            level = float(np.max(lo[batch, 1]))
            k0 = nh
            while nh < len(halo) and halo[nh][3] <= level:
                nh += 1
            tile.add([h[:3] for h in halo[k0:nh]])
        tb = time.time()
        model = tile.build(bodies); builds += 1; used = max(used, tile.used)
        tbuild += time.time() - tb
        d = mujoco.MjData(model)
        for b in range(1, model.nbody):
            a = model.jnt_dofadr[model.body_jntadr[b]]
            model.dof_damping[a:a + 3] = o["lin_damp"] * model.body_mass[b]
            model.dof_damping[a + 3:a + 6] = o["ang_damp"] * model.body_inertia[b].max()
        for k, p in enumerate(active):                      # carried over from the last model
            q, qd = state[p]
            d.qpos[7 * k:7 * k + 7] = q; d.qvel[6 * k:6 * k + 6] = qd
        nb = model.nbody
        if len(batch):
            new = np.zeros(nb, bool); ycom = np.zeros(nb)
            for k, p in enumerate(bodies[len(active):], len(active)):
                new[k + 1] = True; ycom[k + 1] = (lo[p, 1] + hi[p, 1]) / 2; lift[p] = shift[p] = 0.0; rest[p] = 0.0
            _push_out(model, d, new, ycom, bodies, lift, shift, o)
            latest, t_wave = {int(p) for p in batch}, 0.0
        mujoco.mj_forward(model, d)
        gbody = model.geom_bodyid
        rebuild = False
        while not rebuild:
            for _ in range(chk):
                mujoco.mj_step(model, d)
                qv = d.qvel.reshape(-1, 6)
                sv = np.linalg.norm(qv[:, :3], axis=1); f = sv > o["v_max"]
                if f.any():
                    qv[f, :3] *= (o["v_max"] / sv[f])[:, None]
                sw = np.linalg.norm(qv[:, 3:], axis=1); f = sw > o["w_max"]
                if f.any():
                    qv[f, 3:] *= (o["w_max"] / sw[f])[:, None]
            dt = chk * o["dt"]; steps += chk; t_wave += dt
            v, w = _speeds(d)
            touch = np.zeros(nb, bool)
            if d.ncon:
                g = np.asarray(d.contact.geom)[:d.ncon]; touch[gbody[g[:, 0]]] = True; touch[gbody[g[:, 1]]] = True
            calm = (v < o["v_freeze"]) & (w < o["w_freeze"]) & touch[1:]
            for k, p in enumerate(bodies):
                rest[p] = rest[p] + dt if calm[k] else 0.0
            cand = [k for k, p in enumerate(bodies) if rest[p] >= o["rest_min"]]
            if wi < len(waves):
                landed = np.mean([v[k] < o["v_land"] for k, p in enumerate(bodies) if p in latest] or [1.0])
                due = (t_wave >= o["t_min"] and landed >= o["landed"]) or t_wave >= o["t_max"] or len(cand) == len(bodies)
                done = many = False
            else:
                t_end += dt
                due = False
                done = len(cand) == len(bodies) or t_end >= o["settle_max"]
                many = len(cand) >= max(8, 0.25 * len(bodies))
            rebuild = due or done or many
        gb, cpos, nz, up, fp = _contacts(d, gbody, tile)    # up[c, s]: contact c pushes the body of its geom s upward
        holds = _holds(gb, up, fp)
        loads = {}                                          # {frozen piece: {body resting on it: [contact]}}
        for s in (0, 1):
            for c in np.flatnonzero((fp[:, s] >= 0) & (gb[:, 1 - s] > 0) & up[:, 1 - s]):
                f = int(fp[c, s])
                if f in frozen:
                    loads.setdefault(f, {}).setdefault(int(gb[c, 1 - s]), []).append(c)
        # A frozen piece wakes when a point it rests on has moved away (what held it up slid off or slumped).
        wake = set()
        for k, a in enumerate(bodies):
            on = rd.get(a)
            if not on:
                continue
            Pa, Ra = d.xpos[k + 1], d.xmat[k + 1].reshape(3, 3)
            for p in list(on):
                qs, loc, wor = supp[p] if p in frozen else (np.zeros(0, np.int64), None, None)
                s = qs == a
                if not s.any():
                    on.discard(p)
                elif woken.get(p, 0) < 6 and (np.linalg.norm(loc[s] @ Ra.T + Pa - wor[s], axis=1) > o["follow"]).any():
                    wake.add(p)
        test = [f for f in loads if f in fsup and f not in wake and woken.get(f, 0) < 2] \
            if t_end < o["settle_max"] and o["wake_ratio"] > 0 else []     # also when all is at rest: the last loads
        if test:
            # A frozen piece of this tile gives way again when what now rests on it would crush it or tip it over.
            # (A piece's own centre of mass is often off the contacts that push it up: pieces in a pile lean on each
            # other. What counts is how much further off the load moves it.) Each resting body's weight is shared
            # among what holds it up by how hard each contact pushes it up.
            f6, push = np.zeros(6), np.zeros(len(gb))
            for c in np.flatnonzero((up[:, 0] & (gb[:, 0] > 0)) | (up[:, 1] & (gb[:, 1] > 0))):
                mujoco.mj_contactForce(model, d, int(c), f6); push[c] = max(f6[0], 0.0) * abs(nz[c])
            tot = np.zeros(nb)
            for s in (0, 1):
                np.add.at(tot, gb[up[:, s], s], push[up[:, s]])
            for f in test:
                on = loads[f]
                com, m, held = fsup[f]
                msum, wsum = m, m * com                     # it and the part of each load it carries, at the contacts
                for b, cs in on.items():
                    pb = push[cs].sum()
                    if tot[b] > 0 and pb > 0:
                        share = float(model.body_mass[b]) * pb / tot[b]
                        msum += share; wsum = wsum + share * (cpos[cs, :2] * push[cs, None]).sum(0) / pb
                heavy = max(float(model.body_mass[b]) for b in on) > o["wake_ratio"] * m
                if heavy or _off(held, wsum / msum) > _off(held, com) + o["tip_margin"]:
                    wake.add(f)
        # A frozen piece also wakes when a moving piece under it pushes it up harder than pin_ratio times the weight of
        # it and what rests on it: it is in that piece's way (a plank tipping about an edge raises its other end under a
        # piece frozen there). Deep in a pile a piece is pressed between what is under it and the column on it: that
        # push lifts nothing. The pieces pushing it don't freeze meanwhile.
        f6, lift_by, pushers = np.zeros(6), {}, {}
        for s in (0, 1):
            for c in np.flatnonzero((fp[:, s] >= 0) & (gb[:, 1 - s] > 0) & up[:, s]).tolist():
                f = int(fp[c, s])
                if f in frozen and f not in wake and woken.get(f, 0) < 6:
                    mujoco.mj_contactForce(model, d, c, f6)
                    lift_by[f] = lift_by.get(f, 0.0) + max(f6[0], 0.0) * abs(nz[c])
                    pushers.setdefault(f, set()).add(int(gb[c, 1 - s]) - 1)
        pinned = set()
        for f, fu in lift_by.items():
            if fu <= o["pin_ratio"] * 9.81 * _mass(f):
                continue
            col, todo = {f}, [f]                            # it and the frozen pieces it holds up, directly or not
            while todo:
                x = todo.pop()
                for q in rd.get(x, ()):
                    if q in frozen and q not in col and (supp[q][0] == x).any():
                        col.add(q); todo.append(q)
            if fu > o["pin_ratio"] * 9.81 * (sum(_mass(q) for q in col) + sum(float(model.body_mass[b]) for b in loads.get(f, ()))):
                pinned.add(f)
        wake |= pinned
        if done and wake and t_end < o["settle_max"]:     # still falling: not done yet
            done = False
        if done:                                            # time's up: everything stays where it is now
            cand, wake, pinned = list(range(len(bodies))), set(), set()
        hold = {b - 1 for f in wake for b in loads.get(f, ())}   # what rests on a waking piece doesn't freeze
        hold |= {k for f in pinned for k in pushers[f]}
        on_body = {}                                        # nor does what rests on those (its weight moves them)
        for b, hl in holds.items():
            for _, ob, _ in hl:
                if ob > 0:
                    on_body.setdefault(ob - 1, set()).add(b - 1)
        todo = list(hold)
        while todo:
            for a in on_body.get(todo.pop(), ()):
                if a not in hold:
                    hold.add(a); todo.append(a)
        ck = set(cand) - hold
        still, fz = [], []
        for k, p in enumerate(bodies):
            if k in ck:
                frozen[p] = (S @ d.xpos[k + 1], S @ d.xmat[k + 1].reshape(3, 3) @ S)
                fmass[p] = float(model.body_mass[k + 1])
                hc = holds.get(k + 1, [])
                fsup[p] = (d.xipos[k + 1, :2].copy(), fmass[p], cpos[[c for c, _, _ in hc], :2].reshape(-1, 2))
                supp[p] = _support(d, hc, cpos, bodies, tile)
                for q in set(supp[p][0].tolist()):
                    rd.setdefault(q, set()).add(p)
                fz.append((p,) + frozen[p])
            else:
                still.append(p); state[p] = (d.qpos[7 * k:7 * k + 7].copy(), d.qvel[6 * k:6 * k + 6].copy())
        for f in wake:                                      # back into the simulation, at rest where it froze
            Pf, Rf = frozen.pop(f)
            tile.remove(f)
            still.append(f); state[f] = (np.r_[S @ Pf, _quat(S @ Rf @ S)], np.zeros(6)); rest[f] = 0.0
            woken[f] = woken.get(f, 0) + 1
        wakes += len(wake)
        active = still
        if done:
            moving = int((v > 0.2).sum())
            break
        tile.add(fz)
        if due:
            batch = waves[wi]; wi += 1
        else:
            batch = np.zeros(0, np.int64)
    # The pieces held up by static pieces that move later, directly or through other pieces: the tiles they move with.
    rdep = {}
    for p in frozen:
        for q in set(supp[p][0].tolist()):
            rdep.setdefault(q, []).append(p)
    dep, todo = {}, [q for q in moves if q in rdep]
    while todo:
        q = todo.pop()
        t = moves[q] if q in moves else dep[q]
        for p in rdep.get(q, ()):
            cur = dep.setdefault(p, set())
            if not t <= cur:
                cur |= t; todo.append(p)
    out = np.array(list(frozen), np.int64)
    P2 = np.array([frozen[p][0] for p in out]).reshape(-1, 3)
    R2 = np.array([frozen[p][1] for p in out]).reshape(-1, 3, 3)
    kept = [p for p in watched if not woken.get(p)]
    return out, P2, R2, np.array([lift.get(p, 0.0) for p in out]), np.array([shift.get(p, 0.0) for p in out]), dict(
        pieces=len(ids), watched=len(watched), again=len(watched) - len(kept), waves=len(waves), steps=steps, builds=builds,
        woken=wakes, build_seconds=round(tbuild, 2), statics_used_max=used, seconds=time.time() - t0, active_max=amax, moving=moving,
        top_speed=float(v.max()) if len(v) else 0.0), kept, {p: (set(t), supp[p]) for p, t in dep.items()}


# ---------------------------------------------------------------- saved tile results (settle's cache_dir)
CACHE_VERSION = 1            # raise when what a tile job returns, or what its digest covers, changes
CACHE_SUFFIX = ".tile.npz"


FINGERPRINT_MODULES = ("physics", "physics_box3d", "box3d")    # the code a tile's result depends on


def _code_digest(h, code):
    """Feed h with what a compiled module does: its instructions, names and constants, and those of every function
    and class in it. Not the file's path or its table of line numbers, and nothing that differs between two runs of
    the same program (a set's order), so the same compiled code gives the same bytes in every process."""
    def const(c):
        if hasattr(c, "co_code"):
            _code_digest(h, c)
        elif isinstance(c, (tuple, frozenset)):
            h.update(f"{type(c).__name__}{len(c)}(".encode())
            for x in (c if isinstance(c, tuple) else sorted(c, key=repr)):
                const(x)
            h.update(b")")
        else:
            h.update(f"{type(c).__name__}:{c!r};".encode())
    h.update(b"code|" + code.co_name.encode() + b"|" + code.co_code + b"|" + bytes(getattr(code, "co_exceptiontable", b"")))
    h.update(repr((code.co_argcount, code.co_posonlyargcount, code.co_kwonlyargcount, code.co_flags, code.co_names,
                   code.co_varnames, code.co_freevars, code.co_cellvars)).encode())
    for c in code.co_consts:
        const(c)


def _module_source(name):
    """The source text (bytes) of the module `name` beside this one, or None when there is no such file: a packaged
    app (PyInstaller) holds its modules compiled, inside its archive, and no .py."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name + ".py"), "rb") as fh:
            return fh.read()
    except OSError:
        return None


def _module_code(name):
    """The compiled code of the module `name` as the program would import it, from whatever loads it (a packaged
    app's archive, a .pyc without its source), or None when the loader gives none."""
    import importlib.util
    pkg = __name__.rpartition(".")[0]
    try:
        spec = importlib.util.find_spec(f"{pkg}.{name}" if pkg else name)
        return spec.loader.get_code(spec.name)
    except Exception:                                    # noqa: BLE001 (no such module, or a loader without get_code)
        return None


def fingerprint(o, box3d=None):
    """What every tile's result depends on besides the tile itself (bytes, for _job_key): the code of this module and
    of the Box3D ones, the engine (the Box3D library's bytes, or MuJoCo's version), the options, and the versions of
    Python, NumPy and SciPy and the processor family the numbers are worked out on.

    The code is each module's source text when the file is beside this one (a source checkout). Where it is not (a
    packaged app), it is the module's compiled code, taken from the program's own loader (_code_digest): both change
    when the code changes, so results saved by another version are never taken. None when a module gives neither:
    the caller then keeps no saved results (settle), since nothing would say which code made them."""
    import scipy
    h = hashlib.blake2b(digest_size=20)
    for name in FINGERPRINT_MODULES:
        f = name + ".py"
        src = _module_source(name)
        if src is not None:
            h.update(f.encode() + b"|" + src)
            continue
        code = _module_code(name)
        if code is None:
            return None
        h.update(f.encode() + b"|compiled|")
        _code_digest(h, code)
    if box3d is not None:
        with open(box3d, "rb") as fh:
            h.update(b"box3d|" + hashlib.sha256(fh.read()).digest())
    else:
        h.update(b"mujoco|" + str(getattr(mujoco, "__version__", "")).encode())
    h.update(json.dumps(o, sort_keys=True, default=str).encode())
    h.update(f"{CACHE_VERSION}|{sys.version}|{np.__version__}|{scipy.__version__}|{platform.machine()}|{sys.platform}".encode())
    return h.digest()


def _job_key(job, w):
    """The digest (hex) of everything a tile job reads, the world w being the arrays the workers get (_init) plus "fp"
    (fingerprint) and "tri" (every cliff triangle, (n, 3, 3)): the tile's region; its pieces (where they were poured,
    their boxes and shapes); the static pieces, the neighbours' pieces and the watched pieces, with where they are,
    their shapes and supports; the ground grid round the region; the fixed boxes and cliff triangles near it; and the
    hull of every shape among them. Ground, boxes and triangles are taken a little wider than the job takes them, so
    nothing it reads is left out."""
    ids, region, statics, halo, watch, unst = job
    h = hashlib.blake2b(w["fp"], digest_size=20)

    def put(a, dt=np.float64):
        a = np.ascontiguousarray(np.asarray(a, dt))
        h.update(np.asarray(a.shape, np.int64).tobytes())
        h.update(a.tobytes())
    x0, z0, x1, z1 = (float(v) for v in region)
    put([x0, z0, x1, z1])
    key = w["key"]
    ids = np.asarray(ids, np.int64)
    put(ids, np.int64); put(key[ids], np.int64)
    put(w["P"][ids]); put(w["R"][ids]); put(w["lo"][ids]); put(w["hi"][ids])
    sp = np.array([int(e[0]) for e in statics], np.int64)
    put(sp, np.int64); put(key[sp], np.int64)
    put(np.reshape([e[1] for e in statics], (-1, 3))); put(np.reshape([e[2] for e in statics], (-1, 3, 3)))
    hq = np.array([int(e[0]) for e in halo], np.int64)
    put(hq, np.int64); put(key[hq], np.int64)
    put(np.reshape([e[1] for e in halo], (-1, 3))); put(np.reshape([e[2] for e in halo], (-1, 3, 3)))
    put([float(e[3]) for e in halo]); put([int(e[4]) for e in halo], np.int64)
    for q in sorted(watch):
        qs, loc, wor = watch[q]
        put([int(q)], np.int64); put(qs, np.int64); put(np.reshape(loc, (-1, 3))); put(np.reshape(wor, (-1, 3)))
    put([len(watch), len(unst)], np.int64)
    for q in sorted(unst):
        put([int(q)], np.int64); put(sorted(unst[q]), np.int64)
    H = w["H"]; ox, oz, tc = (float(v) for v in w["geo"])
    i0 = max(int(np.floor((x0 - ox) / tc)) - 2, 0); i1 = min(int(np.ceil((x1 - ox) / tc)) + 2, H.shape[1] - 1)
    j0 = max(int(np.floor((z0 - oz) / tc)) - 2, 0); j1 = min(int(np.ceil((z1 - oz) / tc)) + 2, H.shape[0] - 1)
    put([ox, oz, tc, H.shape[0], H.shape[1], i0, i1, j0, j1])
    put(H[j0:j1 + 1, i0:i1 + 1])
    bc, bR, bh = w["bc"], w["bR"], w["bh"]                # (the same bytes whether there are none or none near it)
    e = np.einsum("nij,nj->ni", np.abs(bR), bh)
    m = (bc[:, 0] + e[:, 0] >= x0 - 1) & (bc[:, 0] - e[:, 0] <= x1 + 1) & (bc[:, 2] + e[:, 2] >= z0 - 1) & (bc[:, 2] - e[:, 2] <= z1 + 1)
    put(bc[m].reshape(-1, 3)); put(bR[m].reshape(-1, 3, 3)); put(bh[m].reshape(-1, 3))
    tri = w["tri"]
    m = ~((tri[:, :, 0].max(1, initial=-np.inf) < x0 - 1) | (tri[:, :, 0].min(1, initial=np.inf) > x1 + 1)
          | (tri[:, :, 2].max(1, initial=-np.inf) < z0 - 1) | (tri[:, :, 2].min(1, initial=np.inf) > z1 + 1))
    put(tri[m].reshape(-1, 3, 3))
    hv, ho = w["hv"], w["ho"]
    for k in np.unique(np.concatenate([key[ids], key[sp], key[hq]])).astype(np.int64).tolist():
        put([k], np.int64); put(hv[ho[k]:ho[k + 1]])
        if "hpn" in w:                                       # (#131 shapes: how a key's points split into parts)
            put([len(q) for q in key_parts(w, k)], np.int64)
    if "solid" in w:                                         # (#131 climb: which static pieces never move)
        put(np.asarray(w["solid"])[sp], np.uint8)
    return h.hexdigest()


def cache_read(folder, key):
    """The saved result of the tile job with this digest (_job_key), as _job returns it, its numbers marked cached
    (seconds: the time to read it; seconds_saved: the simulation's own), or None: none saved, or one that can't be
    read."""
    t0 = time.time()
    try:
        with np.load(os.path.join(folder, key + CACHE_SUFFIX), allow_pickle=False) as z:
            out, P2, R2, lf, sh = (np.array(z[k]) for k in ("out", "P2", "R2", "lift", "shift"))
            s = json.loads(str(z["stats"]))
            kept = z["kept"].tolist()
            dp, toff, tl, soff = z["dep_p"].tolist(), z["dep_toff"], z["dep_t"], z["dep_soff"]
            qs, loc, wor = np.array(z["dep_qs"]), np.array(z["dep_loc"]), np.array(z["dep_wor"])
        dep = {p: (set(tl[toff[i]:toff[i + 1]].tolist()), (qs[soff[i]:soff[i + 1]], loc[soff[i]:soff[i + 1]], wor[soff[i]:soff[i + 1]]))
               for i, p in enumerate(dp)}
    except Exception:                                     # noqa: BLE001 (any damage: simulate the tile again)
        return None
    s.update(cached=True, seconds_saved=float(s.get("seconds", 0.0)), seconds=time.time() - t0, build_seconds=0.0)
    return out, P2, R2, lf, sh, s, kept, dep


def cache_write(folder, key, res):
    """Save a tile job's result under its digest: written whole or not at all (a failure only means it isn't saved)."""
    out, P2, R2, lf, sh, s, kept, dep = res
    toff, tl, soff, qs, loc, wor = [0], [], [0], [], [], []
    for p, (t, sp) in dep.items():                         # (in the job's order)
        tl += sorted(t); toff.append(len(tl))
        qs.append(np.asarray(sp[0], np.int64)); loc.append(np.reshape(sp[1], (-1, 3))); wor.append(np.reshape(sp[2], (-1, 3)))
        soff.append(soff[-1] + len(qs[-1]))
    tmp = os.path.join(folder, f".{key}.{os.getpid()}.tmp.npz")
    try:
        np.savez(tmp, out=np.asarray(out, np.int64), P2=np.asarray(P2, np.float64), R2=np.asarray(R2, np.float64),
                 lift=np.asarray(lf, np.float64), shift=np.asarray(sh, np.float64),
                 stats=np.array(json.dumps(s, default=lambda x: x.item() if hasattr(x, "item") else str(x))),
                 kept=np.asarray(kept, np.int64), dep_p=np.array(list(dep), np.int64), dep_toff=np.array(toff, np.int64),
                 dep_t=np.array(tl, np.int64), dep_soff=np.array(soff, np.int64),
                 dep_qs=np.concatenate(qs) if qs else np.zeros(0, np.int64),
                 dep_loc=np.concatenate(loc) if loc else np.zeros((0, 3)), dep_wor=np.concatenate(wor) if wor else np.zeros((0, 3)))
        os.replace(tmp, os.path.join(folder, key + CACHE_SUFFIX))
    except Exception:                                     # noqa: BLE001 (not saved: the next build simulates it)
        with contextlib.suppress(OSError):
            os.remove(tmp)


def cache_prune(folder, keep):
    """Remove the saved tiles not in keep (digests), and leftovers of writes that never finished."""
    with contextlib.suppress(OSError):
        for f in os.listdir(folder):
            if (f.endswith(CACHE_SUFFIX) and f[:-len(CACHE_SUFFIX)] not in keep) or (f.startswith(".") and f.endswith(".tmp.npz")):
                with contextlib.suppress(OSError):
                    os.remove(os.path.join(folder, f))


def _end_workers(ex):
    """End a pool's worker processes at once, and the tiles they run with them (a stopped simulation: shutdown alone
    would wait for those tiles). Python 3.14 has ProcessPoolExecutor.terminate_workers for it; before that, the pool's
    own table of its processes."""
    end = getattr(ex, "terminate_workers", None)
    if end is not None:
        end()
        return
    procs = list((getattr(ex, "_processes", None) or {}).values())
    ex.shutdown(wait=False, cancel_futures=True)
    for p in procs:
        with contextlib.suppress(Exception):
            p.terminate()
    for p in procs:                                          # gone before the caller removes their folder (Windows)
        with contextlib.suppress(Exception):
            p.join(10)


def settle(P, R, SC, mi, mesh, H, geo, movable, boxes=None, extra=(), workers=None, log=print, progress=None, tmp_dir=None,
           box3d=None, engine_note="", cache_dir=None, stop=None, shapes=None, **opt):
    """_settle on Box3D, the library at path box3d (box3d.usable's), else on MuJoCo. A build that fails on Box3D (an
    error, a worker process that died) runs again on MuJoCo, if MuJoCo loaded; a stop (see _settle) is no failure and
    ends it. The info says which engine did it (engine) and why not Box3D, if not (engine_note: the reason given, or why
    Box3D failed)."""
    args = (P, R, SC, mi, mesh, H, geo, movable)
    kw = dict(boxes=boxes, extra=extra, workers=workers, log=log, progress=progress, tmp_dir=tmp_dir, cache_dir=cache_dir,
              stop=stop, shapes=shapes, **opt)
    if box3d is not None:
        import box3d as B3
        try:
            name = B3.name(B3.probe(box3d))
            P2, R2, info = _settle(*args, box3d=box3d, **kw)
        except Exception as e:                              # noqa: BLE001 (any failure: MuJoCo may still do it)
            if mujoco is None:
                raise
            why = f"{type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}".rstrip(": ")
            log(f"physics: Box3D failed ({why}); the physics runs again on MuJoCo")
            if progress is not None:                        # a display starts its count and clock again
                try:
                    progress("physics_again", mujoco_name())
                except Exception:                           # noqa: BLE001 (a display never stops the simulation)
                    pass
            P2, R2, info = _settle(*args, **kw)
            info.update(engine=mujoco_name(), engine_note=f"Box3D failed ({why})")
            return P2, R2, info
        info.update(engine=name, engine_note="")
        return P2, R2, info
    P2, R2, info = _settle(*args, **kw)
    info.update(engine=mujoco_name(), engine_note=engine_note)
    return P2, R2, info


def _settle(P, R, SC, mi, mesh, H, geo, movable, boxes=None, extra=(), workers=None, log=print, progress=None, tmp_dir=None,
            box3d=None, cache_dir=None, stop=None, overlap=True, shapes=None, **opt):
    """Pivots and rotation matrices of every piece after the movable ones (indices into P) came to rest. P pivots (n, 3),
    R rotation matrices (n, 3, 3), SC scales, mi mesh indices into mesh = (V, T, vo, to) (meshes.Meshes.meshes); H the
    height grid at geo = (ox, oz, cell); boxes = (centres, rotations, half sizes) of fixed boxes; extra = [(V, T)]
    world meshes that stay (cliffs). Returns (P, R, info).
    progress, optional: called as progress("physics", tiles done, tiles in all four passes, moved pieces, moved pieces
    of the tiles done (their own: not the pieces of earlier passes a tile simulates again), of those the ones of tiles
    reused, tiles reused) before the first tile starts and after each tile, for
    a display of how far the simulation is (it can never stop it); settle calls progress("physics_again", engine)
    before it runs again on MuJoCo. cache_dir: a folder for the tiles' results (made if missing): a tile whose inputs
    match a saved result's takes it instead of being simulated (_job_key), every tile simulated is saved, and the
    folder keeps only this run's tiles afterwards; the info then says how many were reused (tiles_reused) and how
    many seconds of simulation that saved (seconds_saved). None: nothing saved. tmp_dir: where the world's arrays go for the worker processes (a folder of its own is made
    there and removed afterwards; the builder gives its work folder, which the editor removes if a build is cut off),
    the system's temporary folder by default.
    stop, optional: called every STOP_EVERY seconds while tiles run, to stop the simulation (a cancelled build) by
    raising something that is not an Exception (build_level.Cancelled, as KeyboardInterrupt is not): then the worker
    processes are ended at once, with the tiles they run, and the exception goes on to the caller. The tiles finished
    before it are saved (cache_dir) as usual, whole, so the next run takes them.
    overlap: True, a tile starts as soon as the tiles of earlier passes round it are done; False, once every tile of
    the passes before its own is (the same result, later: for comparing the two). Not an option of the simulation
    (it is not in the digests of _job_key), so either takes the other's saved tiles.
    shapes, for the #131 switch "shapes" only (YARD_ENV): (a key per piece, and per key the point sets of its parts,
    each a convex primitive in the piece's frame), simulated in place of the meshes' hulls."""
    import multiprocessing as mp
    o = dict(DEFAULTS, **opt)
    if not 0 <= float(o["margin"]) <= float(o["tile"]) / 2:
        raise ValueError("margin: at most half a tile, or tiles simulated at the same time would share ground")
    yard = yard_switches()
    if yard:                                                 # (in the options: the results' digests tell them apart)
        if box3d is None:
            raise ValueError(f"{YARD_ENV}: the #131 switches run on Box3D only")
        o["yard"] = ",".join(yard)
    t0 = time.time()
    P = np.asarray(P, np.float64); R = np.asarray(R, np.float64); SC = np.asarray(SC, np.float64); mi = np.asarray(mi)
    V, _, vo, _ = mesh
    mv = np.asarray(movable, np.int64)
    lo, hi = boxes_of(P, R, SC, mi, V, vo, stop)
    yw = {}                                                  # #131: more arrays for the workers (_init)
    if "climb" in yard:                                      # the pieces that never move stop a climb
        yw["solid"] = np.ones(len(P), np.uint8); yw["solid"][mv] = 0
    if "shapes" in yard:
        if shapes is None:
            raise ValueError(f"{YARD_ENV} shapes: settle was given no shapes")
        skey, parts = shapes
        key = np.asarray(skey, np.int64).reshape(-1)
        ukey = np.c_[np.arange(len(parts)), np.ones((len(parts), 3))]
        hp = [np.concatenate([np.asarray(q, np.float64).reshape(-1, 3) for q in ps]) for ps in parts]
        yw["hpn"] = np.array([len(ps) for ps in parts], np.int64)
        yw["hps"] = np.array([len(q) for ps in parts for q in ps], np.int64)
    else:
        ukey, key = np.unique(np.round(np.c_[mi, SC], 5), axis=0, return_inverse=True)
        hp = []
        for u in ukey:                                       # (thousands on a whole map: a stop is heard between them)
            if stop is not None:
                stop()
            hp.append(hull_points(np.asarray(V[vo[int(u[0])]:vo[int(u[0]) + 1]], np.float64) * u[1:], float(o["hull_tol"])))
    ho = np.r_[0, np.cumsum([len(h) for h in hp])]
    bc, bR, bh =(np.zeros((0, 3)), np.zeros((0, 3, 3)), np.zeros((0, 3))) if boxes is None else \
        (np.asarray(boxes[0], np.float64).reshape(-1, 3), np.asarray(boxes[1], np.float64).reshape(-1, 3, 3), np.asarray(boxes[2], np.float64).reshape(-1, 3))
    extra = [(np.asarray(v, np.float64), np.asarray(t, np.int64)) for v, t in extra]
    is_mv = np.zeros(len(P), bool); is_mv[mv] = True
    ts, m, hb = float(o["tile"]), float(o["margin"]), float(o["halo"])
    ti = np.floor((lo[mv, 0] + hi[mv, 0]) / 2 / ts).astype(np.int64)
    tj = np.floor((lo[mv, 2] + hi[mv, 2]) / 2 / ts).astype(np.int64)
    tiles = {}
    for p, a, b in zip(mv.tolist(), ti.tolist(), tj.tolist()):
        tiles.setdefault((a, b), []).append(p)
    # tile ids from the tiles' own place (in the same order as by (ti, tj)), not from how far the pieces reach, so a
    # saved tile's ids hold in a build whose pieces reach further
    tile_of = np.full(len(P), -1, np.int64)
    tile_of[mv] = (ti + TILE_OFF) * TILE_SPAN + (tj + TILE_OFF)
    tid = {t: int(tile_of[ids[0]]) for t, ids in tiles.items()}
    newP, newR, lifts, shifts = P.copy(), R.copy(), np.zeros(len(P)), np.zeros(len(P))
    blo, bhi = lo.copy(), hi.copy()                          # boxes where the pieces are now
    # The passes: tiles whose column and row are both even first, then odd and even, even and odd, both odd. A tile
    # starts as soon as the tiles of earlier passes within two tiles of it are done, not when the whole of the passes
    # before its own is. Two and not one: the regions of tiles two apart can touch, and a mesh reaches a little past its
    # region's walls. The regions of tiles further apart are at least a whole tile apart (the margin is at most half
    # one). So it sees what it would see then: where the earlier passes' pieces came to rest, and which of them rest on
    # pieces still to come; and nothing of its own pass or the later ones. The result is the same either way.
    ps = {t: (t[0] % 2) + 2 * (t[1] % 2) for t in tiles}
    piece_pass = np.full(len(P), -1, np.int64)               # the pass of each moved piece's tile (-1: a piece that stays)
    piece_pass[mv] = (ti % 2) + 2 * (tj % 2)
    in_pass = [frozenset(tid[t] for t in tiles if ps[t] == c) for c in range(4)]
    later = [frozenset(tid[t] for t in tiles if ps[t] > c) for c in range(4)]
    if overlap:
        deps = {t: [u for u in ((t[0] + x, t[1] + y) for x in range(-2, 3) for y in range(-2, 3))
                    if u in tiles and ps[u] < ps[t]] for t in tiles}
    else:                                                    # every tile of the passes before
        deps = {t: [u for u in tiles if ps[u] < ps[t]] for t in tiles}
    succ = {t: [] for t in tiles}                            # the tiles waiting for each
    for t, du in deps.items():
        for u in du:
            succ[u].append(t)
    # Of the tiles ready to go, the one with the longest chain of tiles waiting on it goes first, a tile's time
    # reckoned by its pieces: the chain through the densest piles sets the physics' time, so it starts as early as it can.
    rank = {}
    for t in sorted(tiles, key=lambda t: -ps[t]):
        rank[t] = len(tiles[t]) + max((rank[u] for u in succ[t]), default=0)
    vp = np.full(len(P), -1, np.int64)                       # the pass of the tile that last put each piece where it is
    pend = {}                                                # {piece: ({tile}, support)}: at rest on pieces still to come

    def job_of(t):
        """Tile t's job (_job), from what the earlier passes left: the pieces that stay and those of the earlier
        passes, where they are now, round it; the pieces at rest on pieces of its tile that it watches, and the ones
        static here that move later; the pieces of tiles still to come next to it, as poured. With the watched pieces'
        entries as they were, for when it is done."""
        c, (a, b), ids = ps[t], t, tiles[t]
        region = (a * ts - m, b * ts - m, (a + 1) * ts + m, (b + 1) * ts + m)
        k = (bhi[:, 0] >= region[0]) & (blo[:, 0] <= region[2]) & (bhi[:, 2] >= region[1]) & (blo[:, 2] <= region[3])
        sq = np.flatnonzero(k & (~is_mv | ((vp >= 0) & (vp < c))))
        st = [(int(q), newP[q].copy(), newR[q].copy()) for q in sq]   # copies: results land meanwhile
        watch, unst, view = {}, {}, {}
        for q in sq[is_mv[sq]].tolist():
            e = pend.get(q)
            s = e[0] & (in_pass[c] | later[c]) if e is not None else None   # the tiles of this pass and later ones
            if not s:
                continue
            mine = s & in_pass[c]                            # each to one tile of this pass, if on its ground
            if mine and min(mine) == tid[t] and blo[q, 0] >= region[0] + 1 and bhi[q, 0] <= region[2] - 1 \
                    and blo[q, 2] >= region[1] + 1 and bhi[q, 2] <= region[3] - 1:
                watch[q], view[q] = e[1], (s, e[1])
            elif s & later[c]:                               # static here, watched later
                unst[q] = s & later[c]
        band = (a * ts - hb, b * ts - hb, (a + 1) * ts + hb, (b + 1) * ts + hb)
        k = (piece_pass >= c) & (hi[:, 0] >= band[0]) & (lo[:, 0] <= band[2]) & (hi[:, 2] >= band[1]) & (lo[:, 2] <= band[3])
        halo = [(int(q), P[q], R[q], float(lo[q, 1]), int(tile_of[q])) for q in np.flatnonzero(k & (tile_of != tid[t]))]
        return (np.array(ids, np.int64), region, st, halo, watch, unst), view
    workers = max(1, min(int(workers or min(16, max(1, (os.cpu_count() or 2) // 2))), len(tiles) or 1))
    stats = []
    n_done = [0, 0, 0, 0]                                    # tiles done, their pieces, of those reused: pieces, tiles
    world = None
    fp = fingerprint(o, box3d) if cache_dir is not None else None
    if cache_dir is not None and fp is None:                 # nothing to tell this code's results from another's
        log("physics: this program's own code cannot be read, so no results are kept for the next build")
        cache_dir = None
    if cache_dir is not None:                                # what the tiles' digests are made from (_job_key)
        os.makedirs(cache_dir, exist_ok=True)
        world = dict(P=P, R=R, lo=lo, hi=hi, key=key.ravel(), H=np.asarray(H, np.float64), geo=np.asarray(geo, np.float64),
                     bc=bc, bR=bR, bh=bh, hv=np.concatenate(hp), ho=ho, fp=fp,
                     tri=np.concatenate([v[t] for v, t in extra]) if extra else np.zeros((0, 3, 3)))
        world.update(yw)

    def tick():                                              # how far the simulation is, for the caller's display
        if progress is not None:
            try:
                progress("physics", n_done[0], len(tiles), len(mv), n_done[1], n_done[2], n_done[3])
            except Exception:                                # noqa: BLE001 (a display never stops the simulation)
                pass
    tick()
    # The worker processes start from a fresh interpreter (forkserver, spawn on Windows), not a fork of this one: the
    # editor builds in a thread of its server. They memory-map the world from a temporary folder. Spawn needs no
    # socket, so it also serves where the forkserver's would not fit (_forkserver_fits).
    if "forkserver" in mp.get_all_start_methods() and _forkserver_fits():
        ctx = mp.get_context("forkserver")
        ctx.set_forkserver_preload([__name__])
    else:
        ctx = mp.get_context("spawn")
    t_first = t_last = None                                  # the first tile's start, the last one's end
    early = 0                                                # tiles started before the passes before their own were done
    with tempfile.TemporaryDirectory(prefix="physics-", dir=tmp_dir, ignore_cleanup_errors=True) as wd:   # (Windows may hold a file)
        for k, a in dict(P=P, R=R, lo=lo, hi=hi, V=np.asarray(V, np.float64), vo=np.asarray(vo), H=np.asarray(H, np.float64),
                         key=key.ravel(), ukey=ukey, hv=np.concatenate(hp), ho=ho, bc=bc, bR=bR, bh=bh,
                         geo=np.asarray(geo, np.float64), **yw).items():
            if stop is not None:                             # (a stop is heard between the arrays)
                stop()
            np.save(os.path.join(wd, k + ".npy"), a)
        # A pool that fails (BrokenProcessPool: on Box3D the physics then runs again on MuJoCo, see settle; on MuJoCo
        # the build warns and only lowers the pieces) when one of its processes dies, out of memory for one, where
        # multiprocessing.Pool would wait for that process's job for ever. Its processes start as the first jobs go in
        # (_main_hidden).
        ex = ProcessPoolExecutor(workers, mp_context=ctx, initializer=_init, initargs=(wd, extra, o, box3d))
        t_first = time.time()
        try:
            waiting = {t: len(du) for t, du in deps.items()}
            ready = [(-rank[t], t) for t in tiles if not waiting[t]]
            heapq.heapify(ready)
            running, views = {}, {}
            to_go = [sum(1 for t in tiles if ps[t] == c) for c in range(4)]
            done_pass = [[0, 0, 0, 0] for _ in range(4)]    # tiles, pieces, of earlier passes fell again, tiles reused

            def finish(t, res, k):
                """Tile t's result (simulated, or saved by an earlier build) taken in: where its pieces came to rest,
                which of them rest on pieces still to come; the tiles waiting for it may go once it is in."""
                nonlocal t_last
                ids, P2, R2, lf, sh, s, kept, dep = res
                c = ps[t]
                newP[ids] = P2; newR[ids] = R2; lifts[ids] += lf; shifts[ids] += sh; stats.append(s)
                if k:
                    s["key"] = k
                blo[ids], bhi[ids] = boxes_of(newP[ids], newR[ids], SC[ids], mi[ids], V, vo)
                vp[ids] = c
                own = int(np.count_nonzero(tile_of[ids] == tid[t]))   # the tile's own pieces: not the pieces of
                n_done[0] += 1                                         # earlier passes it watched, so the count
                n_done[1] += own                                       # ends at the moved pieces
                if s.get("cached"):
                    n_done[2] += own; n_done[3] += 1
                tick()
                view = views.pop(t)
                kept = {q: view[q] for q in kept if q in view}         # still on what held them up before
                for q in ids.tolist():
                    pend.pop(q, None)
                pend.update(kept)
                for q, (tt, sp) in dep.items():
                    pend[q] = (tt | kept[q][0], sp) if q in kept else (tt, sp)
                for u in succ[t]:
                    waiting[u] -= 1
                    if not waiting[u]:
                        heapq.heappush(ready, (-rank[u], u))
                dp = done_pass[c]
                dp[0] += 1; dp[1] += len(tiles[t]); dp[2] += s["again"]; dp[3] += bool(s.get("cached"))
                to_go[c] -= 1
                t_last = time.time()
                if not to_go[c]:
                    log(f"physics pass {c + 1} of 4: {dp[0]} tiles, {dp[1]:,} pieces, {dp[2]:,} pieces of earlier passes "
                        f"fell again, done {t_last - t_first:.1f} s in"
                        + (f"; {dp[3]} of the tiles reused from the last build" if world is not None else ""))

            while ready or running:
                while ready and len(running) < workers:      # one job per process, so the next to go is still the best
                    if stop is not None:                     # (a stop is heard between the tiles' set-ups and digests)
                        stop()
                    t = heapq.heappop(ready)[1]
                    early += any(to_go[x] for x in range(ps[t]))   # before every tile of the passes before was done
                    j, views[t] = job_of(t)
                    k = _job_key(j, world) if world is not None else None
                    r = cache_read(cache_dir, k) if k else None
                    if r is not None:                        # in at once: the tiles waiting for it may go
                        finish(t, r, k)
                    else:
                        with _main_hidden():
                            running[ex.submit(_job, j)] = (t, k)
                if not running:
                    continue
                done, _ = wait_any(running, timeout=None if stop is None else STOP_EVERY, return_when=FIRST_COMPLETED)
                for fut in sorted(done, key=lambda f: running[f][0]):   # (the tiles that have just finished are saved
                    t, k = running.pop(fut)                              # before a stop is asked)
                    r = fut.result()
                    if k:
                        cache_write(cache_dir, k, r)
                    finish(t, r, k)
                if stop is not None:
                    stop()
        except BaseException as e:
            if not isinstance(e, Exception):                     # a stop (or Ctrl+C): the tiles running now are not
                _end_workers(ex)                                 # wanted, and shutdown would wait for them to finish
            raise
        finally:
            ex.shutdown(wait=True, cancel_futures=True)
    if cache_dir is not None:                                # the folder keeps this run's tiles only
        cache_prune(cache_dir, {s["key"] for s in stats if s.get("key")})
    # A piece that went under the ground (off its region's ground, through a gap) keeps the place it was poured to: the
    # top of its box more than 25 cm under the ground (bilinear, as the builder's) at the middle of its box.
    ox, oz, tc = (float(x) for x in geo)
    Hh = np.asarray(H, np.float64)
    fx, fz = ((blo[mv, 0] + bhi[mv, 0]) / 2 - ox) / tc, ((blo[mv, 2] + bhi[mv, 2]) / 2 - oz) / tc
    i = np.clip(np.floor(fx).astype(np.int64), 0, Hh.shape[1] - 2); j = np.clip(np.floor(fz).astype(np.int64), 0, Hh.shape[0] - 2)
    u, t = np.clip(fx - i, 0, 1), np.clip(fz - j, 0, 1)
    gnd = (Hh[j, i] * (1 - u) + Hh[j, i + 1] * u) * (1 - t) + (Hh[j + 1, i] * (1 - u) + Hh[j + 1, i + 1] * u) * t
    lost = mv[bhi[mv, 1] < gnd - 0.25]
    newP[lost] = P[lost]; newR[lost] = R[lost]
    # the boxes are solid to the pieces: they rest on and against them, reaching in only by the contacts' tolerance
    ins = inside_boxes(newP[mv], newR[mv], np.concatenate(hp), ho, key.ravel()[mv], bc, bR, bh) if len(mv) else np.zeros(1)
    side = np.linalg.norm((newP[mv] - P[mv])[:, [0, 2]], axis=1) if len(mv) else np.zeros(1)
    lf = lifts[mv] if len(mv) else np.zeros(1)
    sh = shifts[mv] if len(mv) else np.zeros(1)
    work, span = sum(s["seconds"] for s in stats), t_last - t_first if t_last else 0.0
    info = dict(pieces=int(len(mv)), tiles=len(tiles), processes=workers, start_method=ctx.get_start_method(),
                seconds=round(time.time() - t0, 1),
                cpu_seconds=round(work, 1),
                busy=round(work / (workers * span), 2) if span > 0 else 0.0,     # the share of the processes' time on tiles
                tiles_started_early=early,
                model_building_seconds=round(sum(s["build_seconds"] for s in stats), 1),
                woken=int(sum(s["woken"] for s in stats)), simulated_again=int(sum(s["again"] for s in stats)),
                slowest_tile_seconds=round(max((s["seconds"] for s in stats), default=0.0), 1),
                still_moving=int(sum(s["moving"] for s in stats)), under_ground_kept_poured=int(len(lost)),
                into_fixed_boxes_m={"over_0.05": int((ins > 0.05).sum()), "max": round(float(ins.max()), 3)},
                moved_sideways_m={"p50": round(float(np.median(side)), 2), "p90": round(float(np.percentile(side, 90)), 2),
                                  "max": round(float(side.max()), 2)},
                lifted_at_release_m={"p50": round(float(np.median(lf)), 2), "p90": round(float(np.percentile(lf, 90)), 2),
                                     "max": round(float(lf.max()), 2)},
                pushed_aside_at_release_m={"p50": round(float(np.median(sh)), 2), "p90": round(float(np.percentile(sh, 90)), 2),
                                           "max": round(float(sh.max()), 2)})
    if box3d is not None:                                    # pieces lifted out of Box3D's one-sided ground (physics_box3d)
        info["ground_guard_lifts"] = int(sum(s.get("guarded", 0) for s in stats))
    if yard:                                                 # #131: which switches, and pieces place could not put down
        info["yard"] = o["yard"]
        info["unplaced"] = int(sum(s.get("unplaced", 0) for s in stats))
        why = {}
        for s in stats:
            for k, n in (s.get("unplaced_why") or {}).items():
                why[k] = why.get(k, 0) + n
        info["unplaced_why"] = why
        info["gave_up"] = int(sum(s.get("gave_up", 0) for s in stats))
    if cache_dir is not None:
        info["tiles_reused"] = int(sum(1 for s in stats if s.get("cached")))
        info["seconds_saved"] = round(sum(s.get("seconds_saved", 0.0) for s in stats if s.get("cached")), 1)
    return newP, newR, info

