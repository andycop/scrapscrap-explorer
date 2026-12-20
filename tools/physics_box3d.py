# SPDX-License-Identifier: GPL-3.0-or-later
"""The physics' tile job (physics._job) on Box3D, the physics library the game ships (tools/box3d.py): the same
waves, halo, push-out, freezing, wake rules (follow, crush, tip, pin), holds, end and outputs as the job on MuJoCo,
rule for rule and in the same order; only the engine differs. It works in the game's frame (y up). The supports that pass
between tiles (the watched pieces' coming in, dep going out) stay in MuJoCo's frame, as physics.settle keeps them.

Where it differs from the MuJoCo job, because the engines differ:
- The ground is Box3D's height field, which is one-sided: a hull pressed far enough into it loses its contact with it
  and can fall through. At every check a moving piece reaching more than GUARD into the ground (the height field's
  triangles, ground_tri) is lifted back out of it and stops moving down (the ground guard).
- Box3D keeps a hull REST (5 mm) above a height field, so the height field lies REST below the ground grid: a piece
  comes to rest on the grid itself, as on MuJoCo, not 5 mm above it (where the pin rule would simulate it again).
- A hull takes fewer than 255 half edges in Box3D: one with more is made again with fewer corners, so it may reach a
  little further past its mesh.
- Rolling friction is Box3D's rolling resistance, which also resists twisting. Each piece's is roll over its hull's
  inner radius, the lever Box3D's contacts with the ground take (mesh_contact.c), so a piece rolling on the ground is
  held back as on MuJoCo. Between two hulls Box3D takes the larger resistance and a quarter of the larger inner radius
  (contact.c): a quarter of MuJoCo's for pieces of a size, more where one is much bigger.
- The linear speed is capped at v_max, as on MuJoCo, but the angular speed only at Box3D's own limit, a quarter turn a
  step (47 rad/s), not at w_max.
- Between two hulls Box3D keeps the feature it found for a contact in an earlier step while the contact's depth changes
  by less than 5 mm a step (its SAT cache, convex_manifold.c, in 0.1 and 0.2), even after the hulls have moved into
  each other another way. Pieces that turn while touching can so end up sunk into each other or into a fixed box, more
  often than on MuJoCo. Nothing here corrects it: dropping the moving pieces' contacts at every check ends the deep
  overlaps but makes the job about 7 times slower.
- The push-out never moves a piece deeper into a fixed box: where the way out of an overlap would, the piece goes
  straight up instead, or is left to the simulation. (A deep overlap's way out of a box can point down, and the push-out
  leaves a contact pointing down to the simulation.)
- Box3D steps 60 times a second, 4 substeps each; MuJoCo steps 100 times a second.
"""
import ctypes as C
import time
import numpy as np
import box3d as B3
import physics as PH

DT, SUBSTEPS = 1.0 / 60.0, 4     # Box3D's step (s) and substeps per step
YARD_SUBSTEPS, YARD_DAMPING = 3, (0.5, 3.0)    # #131 "step": the values of the game's settle code (game-facts F-195)
# #131 "place" (F-205): a piece is swept down onto what is under its pivot (a ray down; start that hit plus its half
# extents' length plus 0.5, way down twice that length plus 3) and made YARD_SKIN above its first touch; a cast that
# starts in something climbs YARD_CLIMB, up to YARD_CLIMBS times. The ray starts at y 2000, above the highest thing
# there, as in the game's settle code; with "under" that length plus 0.5 above where the pour put the piece, and from
# y 2000 only if that ray hits nothing: a piece stuck there is released where the pour put it, as without place (from
# y 2000, pieces poured under a crane's arm in seven-cranes landed on the arm, up to 56 m up). With "climb", a piece
# still stuck after YARD_CLIMBS climbs goes on up by YARD_CLIMB_MORE (m above its last climb, each farther than the
# one before), the way down growing as much, while what it starts in is loose pieces or the ground: one that starts in
# a fixed box, a wall, a cliff or a piece that never moves (a building's) stops there (an editor's choice, to keep
# pieces under what is built over them).
# "lie" (F-206): its smallest extent up, a heading at random and a tilt of up to YARD_TILT degrees about two axes (the
# order of the turns is this editor's choice: the game's was not read). Random per piece: the same in every run.
YARD_SKIN, YARD_CLIMB, YARD_CLIMBS, YARD_TILT = 0.005, 0.5, 4, 12.0
YARD_CLIMB_MORE = (1.0, 2.0, 4.0, 8.0, 16.0)
# #131 "rest" (F-204, values F-195): every YARD_CHECK steps a moving piece faster than YARD_REST_SPEED (m/s) or
# YARD_REST_SPIN (rad/s) starts its count again with its damping on; slow for the first time, its damping goes off and
# its count starts; slow YARD_REST_CHECKS checks more, it freezes if a contact with a normal at least YARD_SUPPORT up
# holds it and none of those is with a moving piece, else it freezes anyway after YARD_GIVE_UP checks. What wakes a
# frozen piece in the game's settle code is not in the register (F-204 has only that YardSettle.Wake can); here only
# the follow rule still wakes one (the tiles' edges need it), not crush, tip or pin.
YARD_CHECK, YARD_REST_SPEED, YARD_REST_SPIN, YARD_REST_CHECKS, YARD_GIVE_UP, YARD_SUPPORT = 4, 0.06, 0.3, 3, 30, 0.35
TOUCH = 0.01                     # a contact point counts as touching within this gap (m)
GUARD = 0.03                     # the ground guard (m): how far a moving piece may reach into the ground's triangles
REST = 0.005                     # how far above a height field Box3D keeps a hull (m): B3_MESH_REST_OFFSET, 0.1 and 0.2
HULL_LIMITS = (255, 44, 40, 36, 32, 28, 24, 20, 16)    # b3CreateHull's corner limits, tried in turn
V3 = B3.Vec3
S = PH.S


def _quat(R):
    """Rotation matrix -> Box3D quaternion (w >= 0)."""
    m = np.asarray(R, np.float64)
    t = m[0, 0] + m[1, 1] + m[2, 2]
    if t > 0:
        s = np.sqrt(t + 1.0) * 2
        q = ((m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s)
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = (0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s)
    elif m[1, 1] > m[2, 2]:
        s = np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = ((m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s)
    else:
        s = np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = ((m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s, (m[1, 0] - m[0, 1]) / s)
    q = np.array(q)
    if q[3] < 0:
        q = -q
    x, y, z, w = q / np.linalg.norm(q)
    return B3.Quat(V3(float(x), float(y), float(z)), float(w))


def _rot(q):
    """Box3D quaternion -> rotation matrix."""
    x, y, z, w = q.v.x, q.v.y, q.v.z, q.s
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _box(c, Rm, h):
    """The 8 corners of a box: centre c, rotation Rm, half sizes h."""
    s = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)], np.float64)
    return (s * h) @ np.asarray(Rm).T + c


def _axis_R(axis, a):
    """Rotation by angle a (rad) about axis 0 (x), 1 (y) or 2 (z)."""
    c, s = np.cos(a), np.sin(a)
    i, j = [(1, 2), (2, 0), (0, 1)][axis]
    m = np.eye(3)
    m[i, i], m[i, j], m[j, i], m[j, j] = c, -s, s, c
    return m


def _cast_points(q, n=B3.MAX_CAST_POINTS):
    """At most n of points q for a shape cast (Box3D sweeps at most 64): all when few enough, else n spread over them
    by farthest-point sampling, from the one furthest from their middle (the same every time)."""
    q = np.asarray(q, np.float64)
    if len(q) <= n:
        return q
    d = np.linalg.norm(q - q.mean(0), axis=1)
    pick = [int(np.argmax(d))]
    gap = np.linalg.norm(q - q[pick[0]], axis=1)
    for _ in range(n - 1):
        pick.append(int(np.argmax(gap)))
        gap = np.minimum(gap, np.linalg.norm(q - q[pick[-1]], axis=1))
    return q[pick]


def ground_at(g, x, z):
    """Bilinear height of a tile's ground grid g at points (x, z)."""
    A = g["heights"]
    fx, fz = (x - g["x0"]) / g["cell"], (z - g["z0"]) / g["cell"]
    i = np.clip(np.floor(fx).astype(np.int64), 0, A.shape[1] - 2); j = np.clip(np.floor(fz).astype(np.int64), 0, A.shape[0] - 2)
    u, t = np.clip(fx - i, 0, 1), np.clip(fz - j, 0, 1)
    return (A[j, i] * (1 - u) + A[j, i + 1] * u) * (1 - t) + (A[j + 1, i] * (1 - u) + A[j + 1, i + 1] * u) * t


def inner_radius(pts):
    """The radius of the largest sphere about a hull's centroid that fits in it: Box3D's innerRadius of the hull of
    pts, which its contacts with the ground take as the lever of a hull's rolling resistance (mesh_contact.c)."""
    from scipy.spatial import ConvexHull
    p = np.asarray(pts, np.float64)
    hull = ConvexHull(p)
    t = p[hull.simplices]                                   # the faces' triangles
    a = p[hull.vertices].mean(0)                            # a point inside: a tetrahedron from it to each face
    v = np.abs(np.einsum("ij,ij->i", t[:, 0] - a, np.cross(t[:, 1] - a, t[:, 2] - a)))
    c = ((t.sum(1) + a) / 4 * v[:, None]).sum(0) / v.sum()  # the centroid
    return float(-(hull.equations[:, :3] @ c + hull.equations[:, 3]).max())


def ground_tri(g, x, z):
    """Height at points (x, z) of the triangles Box3D's height field makes of a tile's ground grid g, where pieces
    rest on it: each cell cut along the diagonal from its corner at (x + cell, z) to the one at (x, z + cell)
    (height_field.c). Where a cell is twisted they lie off the bilinear grid (ground_at), below or above it as it
    twists, by up to a quarter of the twist."""
    A = g["heights"]
    fx, fz = (x - g["x0"]) / g["cell"], (z - g["z0"]) / g["cell"]
    i = np.clip(np.floor(fx).astype(np.int64), 0, A.shape[1] - 2); j = np.clip(np.floor(fz).astype(np.int64), 0, A.shape[0] - 2)
    u, t = np.clip(fx - i, 0, 1), np.clip(fz - j, 0, 1)
    h00, h10, h01, h11 = A[j, i], A[j, i + 1], A[j + 1, i], A[j + 1, i + 1]
    return np.where(u + t <= 1, h00 + u * (h10 - h00) + t * (h01 - h00), h11 + (1 - u) * (h01 - h11) + (1 - t) * (h10 - h11))


def _scene(job):
    """A tile job's region as physics._Tile has it, in the game's frame: its ground (the height grid, ground_sub times
    finer), the walls round it, the fixed boxes and cliffs in it, and the hull corners of every mesh key it uses."""
    W, o = PH._W, PH._W["o"]
    ids, region, statics, halo, watch, unst = job
    x0, z0, x1, z1 = region
    H = W["H"]; ox, oz, tc = W["geo"]
    i0 = max(int(np.floor((x0 - ox) / tc)), 0); i1 = min(int(np.ceil((x1 - ox) / tc)), H.shape[1] - 1)
    j0 = max(int(np.floor((z0 - oz) / tc)), 0); j1 = min(int(np.ceil((z1 - oz) / tc)), H.shape[0] - 1)
    sub = int(o["ground_sub"])
    Hc = PH._finer(np.array(H[j0:j1 + 1, i0:i1 + 1], np.float64), sub)     # rows along z, columns along x
    ground = dict(heights=Hc, x0=ox + i0 * tc, z0=oz + j0 * tc, cell=tc / sub)
    ex0, ez0, ex1, ez1 = (max(x0, ox + i0 * tc), max(z0, oz + j0 * tc), min(x1, ox + i1 * tc), min(z1, oz + j1 * tc))
    hmin, hmax = float(Hc.min()), float(Hc.max())
    cy, hy = (hmin + hmax) / 2 + 10, (hmax - hmin) / 2 + 20
    walls = [((ex0 - 0.5, cy, (ez0 + ez1) / 2), (0.5, hy, (ez1 - ez0) / 2 + 1)),
             ((ex1 + 0.5, cy, (ez0 + ez1) / 2), (0.5, hy, (ez1 - ez0) / 2 + 1)),
             (((ex0 + ex1) / 2, cy, ez0 - 0.5), ((ex1 - ex0) / 2 + 1, hy, 0.5)),
             (((ex0 + ex1) / 2, cy, ez1 + 0.5), ((ex1 - ex0) / 2 + 1, hy, 0.5))]
    boxes = []
    for c, Rb, h in zip(W["bc"], W["bR"], W["bh"]):
        e = np.abs(Rb) @ h
        if c[0] + e[0] >= x0 and c[0] - e[0] <= x1 and c[2] + e[2] >= z0 and c[2] - e[2] <= z1:
            Rb = np.asarray(Rb, np.float64)             # a mirrored collider: the same box with one axis turned round
            if np.linalg.det(Rb) < 0:
                Rb = Rb * np.array([1.0, 1.0, -1.0])
            boxes.append((np.asarray(c, np.float64), Rb, np.asarray(h, np.float64)))
    tris = []                                           # cliffs that stay: each triangle a 5 cm thick prism
    for cv, ct in W["extra"]:
        for t in ct:
            p = cv[t]
            if p[:, 0].max() < x0 or p[:, 0].min() > x1 or p[:, 2].max() < z0 or p[:, 2].min() > z1:
                continue
            nrm = np.cross(p[1] - p[0], p[2] - p[0]); ln = np.linalg.norm(nrm)
            if ln > 1e-9:
                tris.append(np.concatenate([p, p - 0.05 * nrm / ln]).astype(np.float64))
    key, hv, ho = np.asarray(W["key"]), W["hv"], W["ho"]
    keys = np.unique(np.concatenate([key[ids], key[[p for p, _, _ in statics]] if len(statics) else [],
                                     key[[h[0] for h in halo]] if len(halo) else []]).astype(np.int64))
    hulls = {int(k): np.asarray(hv[ho[k]:ho[k + 1]], np.float64) for k in keys}
    parts = {int(k): [np.asarray(q, np.float64) for q in PH.key_parts(W, int(k))] for k in keys}
    return dict(ground=ground, walls=walls, boxes=boxes, tris=tris, hulls=hulls, parts=parts)


class _World:
    """One tile's Box3D world: the ground (a height field), one static body with the walls, fixed boxes and cliffs,
    then a body per piece (static, or dynamic while it moves). A body is known by its handle, its index in .ids.
    close() frees what it holds in the library."""

    def __init__(self, B, sc, o):
        self.B, self.o = B, o
        self.dt, self.touch = DT, TOUCH
        self.yard = set(filter(None, str(o.get("yard", "")).split(",")))     # #131's switches (physics.YARD_ENV)
        self.substeps = YARD_SUBSTEPS if "step" in self.yard else SUBSTEPS
        self.damping = YARD_DAMPING if "step" in self.yard else (float(o["lin_damp"]), float(o["ang_damp"]))
        if self.yard - {"step", "shapes"} and not B.yard:
            raise RuntimeError(f"#131 {sorted(self.yard)}: this Box3D ({B.name}) has no casts bound (box3d.YARD_FUNCTIONS)")
        self.why = {}                                       # #131 place: why pieces were not put down
        if B.yard:
            self._hits = []
            self._fcn = B3.CastResultFcn(lambda sid, pt, n, f, mat, tri, child, ctx:
                                         (self._hits.append((f, sid.index1)), f if f > 0 else 1.0)[1])
            self._flt = B.DefaultQueryFilter()
            self._rises = [c * YARD_CLIMB for c in range(YARD_CLIMBS + 1)]
            if "climb" in self.yard:
                for m in YARD_CLIMB_MORE:
                    self._rises.append(self._rises[-1] + m)
        self.per_impulse = 1.0 / (DT * B.impulse_counted)    # a contact point's force (N) per unit of totalNormalImpulse
        self.own = []                                       # the hulls made here (the world keeps copies)
        self.hf = None
        self.reduced = {}                                   # {mesh key: (corners, limit)}: hulls made with fewer corners
        self.ids, self.handle, self.shape_body = [], {}, {}   # handle -> BodyId; BodyId.index1, ShapeId.index1 -> handle
        wd = B.DefaultWorldDef()
        wd.gravity = V3(0.0, -9.81, 0.0)
        wd.workerCount = 1
        wd.enableSleep = False      # as on MuJoCo: the job freezes pieces at rest itself (and a sleeping body moved or met
                                    # by a new static would keep its old contacts)
        wd.maximumLinearSpeed = float(o["v_max"])
        self.w = B.CreateWorld(C.byref(wd))
        if self.w.index1 == 0:
            self.w = None
            raise RuntimeError("b3CreateWorld failed")
        try:
            self._fill(sc)
        except BaseException:
            self.close()
            raise

    def _fill(self, sc):
        B, o = self.B, self.o
        self.sd = sd = B.DefaultShapeDef()
        sd.baseMaterial.friction = float(o["friction"])
        sd.density = float(o["density"])
        g = sc["ground"]
        Hc = np.asarray(g["heights"], np.float32)
        self._heights = np.ascontiguousarray(Hc.ravel())   # kept while the height field lives
        hd = B3.HeightFieldDef()
        hd.heights = self._heights.ctypes.data_as(C.POINTER(C.c_float))
        hd.materialIndices = None
        hd.scale = V3(float(g["cell"]), 1.0, float(g["cell"]))
        hd.countX, hd.countZ = Hc.shape[1], Hc.shape[0]
        hd.globalMinimumHeight, hd.globalMaximumHeight = float(Hc.min()) - 0.01, float(Hc.max()) + 0.01
        self.hf = B.CreateHeightField(C.byref(hd))
        if not self.hf:
            raise RuntimeError("b3CreateHeightField failed")
        gb = self._body(B3.STATIC, np.array([g["x0"], -REST, g["z0"]]), np.eye(3), False)   # pieces rest on the grid
        self._sh(gb, B.CreateHeightFieldShape(self.ids[gb], C.byref(sd), self.hf))
        fx = self._body(B3.STATIC, np.zeros(3), np.eye(3), False)
        self.solid = {fx}                                   # #131 climb: what stops one (and the pieces that never move)
        for c, h in sc["walls"]:
            self._sh(fx, B.CreateHullShape(self.ids[fx], C.byref(sd), self._hull(_box(np.array(c), np.eye(3), np.array(h)))))
        for c, Rm, h in sc["boxes"]:
            self._sh(fx, B.CreateHullShape(self.ids[fx], C.byref(sd), self._hull(_box(c, Rm, h))))
        for tv in sc["tris"]:
            self._sh(fx, B.CreateHullShape(self.ids[fx], C.byref(sd), self._hull(tv)))
        self.n_fixed = len(self.ids)                        # handles below this: the ground and the fixed body
        parts = sc.get("parts") or {k: [v] for k, v in sc["hulls"].items()}             # (one part: the hull)
        self.hulls = {k: [self._hull(q, k) for q in parts[k]] for k in sc["hulls"]}         # a hull per part
        self.cast_pts = {k: [_cast_points(q) for q in parts[k]] for k in sc["hulls"]}    # #131 place: what is swept
        self.half_ext = {k: (v.max(0) - v.min(0)) / 2 for k, v in sc["hulls"].items()}  # half extents, piece frame
        self.roll = {k: float(o["roll"]) / inner_radius(v) for k, v in sc["hulls"].items()}   # rolling resistance

    def close(self):
        B = self.B
        if self.w is not None:
            B.DestroyWorld(self.w)
            self.w = None
        if self.hf:
            B.DestroyHeightField(self.hf)
            self.hf = None
        for h in self.own:
            B.DestroyHull(h)
        self.own = []

    def _hull(self, pts, k=None):
        """Box3D's hull of points; one over Box3D's limit of 255 half edges again with fewer corners."""
        a = np.ascontiguousarray(pts, np.float32)
        ptr = a.ctypes.data_as(C.POINTER(V3))
        for m in HULL_LIMITS:
            h = self.B.CreateHull(ptr, len(a), m)
            if h:
                self.own.append(h)
                if m != HULL_LIMITS[0]:
                    self.reduced[k] = (len(a), m)
                return h
        raise RuntimeError(f"b3CreateHull failed ({len(a)} points)")

    def _sh(self, h, sid):
        if sid.index1 == 0:
            raise RuntimeError("Box3D made no shape")
        self.shape_body[sid.index1] = h
        return sid

    def _body(self, kind, P, R, damp):
        B = self.B
        bd = B.DefaultBodyDef()
        bd.type = kind
        bd.position = V3(float(P[0]), float(P[1]), float(P[2]))
        bd.rotation = _quat(R)
        if damp:
            bd.linearDamping, bd.angularDamping = self.damping
        bid = B.CreateBody(self.w, C.byref(bd))
        if bid.index1 == 0:
            raise RuntimeError("b3CreateBody failed")
        h = len(self.ids); self.ids.append(bid); self.handle[bid.index1] = h
        return h

    def piece(self, k, P, R, moving):
        """A body for a piece of mesh key k at pivot P, rotation R: dynamic if moving, else static (with damping too:
        it may wake later)."""
        h = self._body(B3.DYNAMIC if moving else B3.STATIC, P, R, True)
        self.sd.baseMaterial.rollingResistance = self.roll[k]
        for hull in self.hulls[k]:
            self._sh(h, self.B.CreateHullShape(self.ids[h], C.byref(self.sd), hull))
        return h

    def step(self, n):
        for _ in range(n):
            self.B.World_Step(self.w, self.dt, self.substeps)

    def collide(self):
        """The contacts where the bodies are now, without moving them."""
        self.B.World_Step(self.w, 0.0, 1)

    def _cdata(self, h):
        B = self.B; bid = self.ids[h]
        n = B.Body_GetContactCapacity(bid)
        if n <= 0:
            return None, 0
        arr = (B.ContactData * n)()
        return arr, B.Body_GetContactData(bid, arr, n)

    def contacts(self, h, forces=False):
        """The contact points of body h within TOUCH: [(other body's handle, -1 for the ground and the fixed body;
        normal pointing out of the other one into h; depth; where, in the world[; normal force (N): the point's impulse
        over the last step's substeps, over the step's time])]."""
        arr, m = self._cdata(h)
        if not m:
            return []
        out = []
        c = None
        sb, touch, n_fixed = self.shape_body, self.touch, self.n_fixed
        for i in range(m):
            cd = arr[i]
            ha = sb.get(cd.shapeIdA.index1, -1)
            mine_a = ha == h
            oh = sb.get(cd.shapeIdB.index1, -1) if mine_a else ha
            if oh < n_fixed:
                oh = -1
            for j in range(cd.manifoldCount):
                mf = cd.manifolds[j]
                pc = mf.pointCount
                if pc == 0:
                    continue
                nm = mf.normal                              # from shape A to shape B
                n_out = np.array([-nm.x, -nm.y, -nm.z]) if mine_a else np.array([nm.x, nm.y, nm.z])
                for q in range(pc):
                    pt = mf.points[q]
                    if pt.separation > touch:
                        continue
                    if c is None:
                        c = self.B.WorldCenter(self.ids[h])
                    an = pt.anchorA if mine_a else pt.anchorB      # from my centre of mass, world axes
                    pos = np.array([c.x + an.x, c.y + an.y, c.z + an.z])
                    if forces:
                        out.append((oh, n_out, -pt.separation, pos, max(pt.totalNormalImpulse, 0.0) * self.per_impulse))
                    else:
                        out.append((oh, n_out, -pt.separation, pos))
        return out

    def touching(self, h):
        """Whether any contact point of body h is within TOUCH."""
        arr, m = self._cdata(h)
        touch = self.touch
        for i in range(m):
            cd = arr[i]
            for j in range(cd.manifoldCount):
                mf = cd.manifolds[j]
                for q in range(mf.pointCount):
                    if mf.points[q].separation <= touch:
                        return True
        return False

    def com(self, h):
        c = self.B.WorldCenter(self.ids[h])
        return np.array([c.x, c.y, c.z])

    def velocities(self, hs):
        """Linear (m/s) and angular (rad/s) speeds of bodies hs."""
        B = self.B
        v = np.empty(len(hs)); w = np.empty(len(hs))
        for i, h in enumerate(hs):
            a = B.Body_GetLinearVelocity(self.ids[h]); b = B.Body_GetAngularVelocity(self.ids[h])
            v[i] = (a.x * a.x + a.y * a.y + a.z * a.z) ** 0.5; w[i] = (b.x * b.x + b.y * b.y + b.z * b.z) ** 0.5
        return v, w

    def pose(self, h):
        T = self.B.Body_GetTransform(self.ids[h])
        return np.array([T.p.x, T.p.y, T.p.z]), _rot(T.q)

    def set_pose(self, h, P, R):
        self.B.Body_SetTransform(self.ids[h], V3(float(P[0]), float(P[1]), float(P[2])), _quat(R))

    def freeze(self, h):
        self.B.Body_SetType(self.ids[h], B3.STATIC)

    def unfreeze(self, h):
        """Dynamic again, at rest."""
        B = self.B; bid = self.ids[h]
        B.Body_SetType(bid, B3.DYNAMIC)
        B.Body_SetLinearVelocity(bid, V3(0.0, 0.0, 0.0)); B.Body_SetAngularVelocity(bid, V3(0.0, 0.0, 0.0))
        B.Body_SetAwake(bid, True)

    def stop_down(self, h):
        B = self.B; v = B.Body_GetLinearVelocity(self.ids[h])
        B.Body_SetLinearVelocity(self.ids[h], V3(v.x, max(v.y, 0.0), v.z))

    def set_damping(self, h, on):
        """#131 rest: body h's damping on (the job's values) or off."""
        a, b = self.damping if on else (0.0, 0.0)
        self.B.Body_SetLinearDamping(self.ids[h], float(a)); self.B.Body_SetAngularDamping(self.ids[h], float(b))

    def _sweep(self, pts, origin, down):
        """The fraction of the way down at which points pts (world axes, about origin) first touch something (1: not
        within the way, 0: they start in something), and whether what they start in includes something solid (the
        fixed body: walls, boxes, cliffs; and the pieces in self.solid)."""
        self._hits.clear()
        a = np.ascontiguousarray(pts, np.float32)
        proxy = B3.ShapeProxy(a.ctypes.data_as(C.POINTER(V3)), len(a), 0.0)
        self.B.World_CastShape(self.w, V3(*(float(c) for c in origin)), C.byref(proxy), V3(0.0, -float(down), 0.0),
                               self._flt, self._fcn, None)
        f = min((h[0] for h in self._hits), default=1.0)
        return f, f <= 0 and any(g <= 0 and self.shape_body.get(i, -1) in self.solid for g, i in self._hits)

    def land(self, k, P, R):
        """#131 place (F-205): the pivot of a piece of mesh key k, turned R, put down at P's x, z YARD_SKIN above where
        its shapes first touch what is there; None when nothing is under it, its shapes miss what the ray hit, or they
        stay in something after YARD_CLIMBS climbs (with "climb": after the further ones, or at a fixed box)."""
        x, z = float(P[0]), float(P[2])
        L = float(np.linalg.norm(self.half_ext[k]))
        down = 2 * L + 3.0
        parts = [q @ R.T for q in self.cast_pts[k]]
        why = "no ray hit"
        for top in ((float(P[1]) + L + 0.5, 2000.0) if "under" in self.yard else (2000.0,)):    # (YARD_SKIN's notes)
            r = self.B.World_CastRayClosest(self.w, V3(x, top, z), V3(0.0, -4000.0, 0.0), self._flt)
            if not r.hit:
                continue                                    # (the next start, if any)
            why = "stuck"
            for n, rise in enumerate(self._rises):
                y0, way = r.point.y + L + 0.5 + rise, down + rise
                hits = [self._sweep(q, (x, y0, z), way) for q in parts]
                f = min(h[0] for h in hits)
                if f > 0:
                    break
                if n >= YARD_CLIMBS and "climb" in self.yard and any(h[1] for h in hits):
                    why = "stuck at a fixed box"            # (climb: not on up through it, nor a solid piece)
                    break
            if f <= 0:
                break
            if f >= 1.0:
                why = "no touch"
                break
            if top < 2000.0:
                self.why["under"] = self.why.get("under", 0) + 1
            if n > YARD_CLIMBS:
                self.why["climbed more"] = self.why.get("climbed more", 0) + 1
            return np.array([x, y0 - f * way + YARD_SKIN, z])
        self.why[why] = self.why.get(why, 0) + 1
        return None

    def lie(self, k, seed):
        """#131 lie (F-206): a rotation laying a piece of mesh key k with its smallest extent up, at a heading at
        random and tilted up to YARD_TILT degrees about x and z (random by seed)."""
        rng = np.random.default_rng(seed)
        i = int(np.argmin(self.half_ext[k]))
        A = np.eye(3) if i == 1 else _axis_R(2, np.pi / 2) if i == 0 else _axis_R(0, -np.pi / 2)    # axis i -> up
        yaw, tx, tz = rng.uniform(0, 2 * np.pi), *np.radians(rng.uniform(-YARD_TILT, YARD_TILT, 2))
        return _axis_R(1, yaw) @ _axis_R(0, tx) @ _axis_R(2, tz) @ A


def _supports(E, h_of, p_of, p):
    """The pieces holding piece p up now, and where (in each one's frame and in the world): its contacts pushing it up
    (normal over 0.3 up, as physics._holds counts them)."""
    qs, loc, wor = [], [], []
    for other, n, d, pos in E.contacts(h_of[p]):
        q = p_of.get(other, -1)
        if q < 0 or n[1] <= 0.3:
            continue
        Pm, Rm = E.pose(h_of[q])
        qs.append(q); wor.append(pos); loc.append(Rm.T @ (pos - Pm))
    return np.array(qs, np.int64), np.array(loc, np.float64).reshape(-1, 3), np.array(wor, np.float64).reshape(-1, 3)


def _frame(sp):
    """A support (pieces, points in their frames, points in the world) from MuJoCo's frame to the game's, or back."""
    qs, loc, wor = sp
    return (np.asarray(qs, np.int64), np.asarray(loc, np.float64).reshape(-1, 3) @ S,
            np.asarray(wor, np.float64).reshape(-1, 3) @ S)


def job(j):
    """physics._job on Box3D (the library physics._init loaded into the worker), with the same arguments and results."""
    t0 = time.time()
    sc = _scene(j)
    E = _World(PH._W["box3d"], sc, PH._W["o"])
    try:
        return _run(j, sc, E, t0)
    finally:
        E.close()


def _run(j, sc, E, t0):
    ids, region, statics, halo, watch, unst = j
    W = PH._W
    o = W["o"]
    lo, hi, key = W["lo"], W["hi"], W["key"]
    h_of, p_of = {}, {}                                     # piece -> body handle, and back

    def place_static(p, Pp, Rp):
        h = E.piece(int(key[p]), np.asarray(Pp, np.float64), np.asarray(Rp, np.float64), False)
        h_of[p] = h; p_of[h] = p
        if "solid" in W and W["solid"][p]:                  # (#131 climb: a piece that never moves stops one)
            E.solid.add(h)

    spose = {}
    for p, Pp, Rp in statics:
        place_static(int(p), Pp, Rp); spose[int(p)] = (np.asarray(Pp, np.float64), np.asarray(Rp, np.float64))
    tbuild = time.time() - t0
    order = ids[np.argsort(np.asarray(lo[ids, 1]), kind="stable")]
    waves = [order[a:a + int(o["wave"])] for a in range(0, len(order), int(o["wave"]))]
    halo = sorted(halo, key=lambda h: h[3])                  # neighbours' pieces join as the pour reaches their height
    moves = {int(h[0]): {int(h[4])} for h in halo}          # static pieces that move later: {piece: {tile they move with}}
    moves.update((int(q), set(t)) for q, t in unst.items())
    frozen, active, lift, shift, rest, fmass, fsup, supp, woken, ycom = {}, [], {}, {}, {}, {}, {}, {}, {}, {}
    rd = {}                                                 # {piece: frozen pieces it holds up}
    for p, sp in watch.items():
        if p in spose:
            frozen[p], supp[p] = spose[p], _frame(sp)
            for q in set(supp[p][0].tolist()):
                rd.setdefault(q, set()).add(p)
    watched = set(frozen)
    hulls, ground = sc["hulls"], sc["ground"]
    up_y = np.array([0.0, 1.0, 0.0])
    count = dict(guarded=0, box_up=0, unplaced=0, gave_up=0)

    def under(p, P, R):
        """How far the hull of piece p at (P, R) reaches under the ground grid (0: not)."""
        w = hulls[int(key[p])] @ R.T + P
        return max(0.0, float((ground_at(ground, w[:, 0], w[:, 2]) - w[:, 1]).max()))

    def clear(p):
        P, R = E.pose(h_of[p])
        h = under(p, P, R)
        if h > o["pen_tol"]:
            E.set_pose(h_of[p], P + (h + o["lift_pad"]) * up_y, R)
            ycom[p] += h + o["lift_pad"]; lift[p] += h + o["lift_pad"]

    boxes = sc["boxes"]
    brad = [float(np.linalg.norm(h)) for _, _, h in boxes]

    def in_box(p, P, R):
        """How deep the hull of piece p at (P, R) reaches into the tile's fixed boxes (as physics.inside_boxes)."""
        pts = hulls[int(key[p])]
        rp = float(np.linalg.norm(pts, axis=1).max())
        d = 0.0
        for (c, Rb, h), rb in zip(boxes, brad):
            if np.linalg.norm(P - c) < rp + rb:
                loc = (P + pts @ R.T - c) @ Rb
                d = max(d, float((h - np.abs(loc)).min(1).max()))
        return d

    def push_out(new):
        """physics._push_out: the new pieces out of what they overlap from below or from the side, along the contact
        normal, sideways where it slants down, straight up when still stuck after 25 tries unless something overlaps
        it from above; and up out of the ground. Never deeper into a fixed box."""
        newset = set(new)
        for p in new:
            clear(p)
        for it in range(40):
            E.collide()
            depth, dirn, above = {}, {}, set()
            for p in new:
                for other, n, d, _ in E.contacts(h_of[p]):
                    if d <= o["pen_tol"]:
                        continue
                    q = p_of.get(other, -1)
                    if q in newset:                         # two new pieces: the one the overlap pushes up moves
                        if abs(n[1]) >= 0.3:                # (side by side: the higher one)
                            x, u = (p, n) if n[1] > 0 else (q, -n)
                        else:
                            x, u = (p, n) if ycom[p] >= ycom[q] else (q, -n)
                    else:
                        x, u = p, n
                    if u[1] < 0:
                        hu = np.hypot(u[0], u[2])
                        if hu <= 0.3:                       # the other one is above it: left to the simulation
                            above.add(x)
                            continue
                        u = np.array([u[0] / hu, 0.0, u[2] / hu])   # slanting down: sideways
                    if d > depth.get(x, 0.0):
                        depth[x] = d; dirn[x] = u
            if not depth:
                for p in new:                               # what the moves left in the ground (Box3D's ground
                    clear(p)                                # doesn't push it out)
                break
            for x in depth:
                u = dirn[x]
                if it >= 25:                                # still stuck: straight up, if nothing is above it
                    if x in above:
                        continue
                    u = up_y
                dv = (depth[x] + o["lift_pad"]) * u
                P, R = E.pose(h_of[x])
                if boxes and u[1] < 0.99:                   # never deeper into a fixed box: straight up instead
                    was = in_box(x, P, R)
                    if in_box(x, P + dv, R) > max(was, o["pen_tol"]):
                        dv = (depth[x] + o["lift_pad"]) * up_y
                        if in_box(x, P + dv, R) > max(was, o["pen_tol"]):
                            continue
                        count["box_up"] += 1
                E.set_pose(h_of[x], P + dv, R)
                ycom[x] += dv[1]; lift[x] += dv[1]; shift[x] += float(np.hypot(dv[0], dv[2]))
                if dv[1] < depth[x]:
                    clear(x)

    def guard_ground(bodies):
        """The ground guard: a moving piece reaching more than GUARD into the ground's triangles back out of them."""
        for p in bodies:
            P, R = E.pose(h_of[p])
            w = hulls[int(key[p])] @ R.T + P
            d = float((ground_tri(ground, w[:, 0], w[:, 2]) - w[:, 1]).max())
            if d > GUARD:
                E.set_pose(h_of[p], P + (d + o["lift_pad"]) * up_y, R)
                E.stop_down(h_of[p])
                count["guarded"] += 1

    def support(hc, cpos, bodies):
        """physics._support: the pieces pushing a body up and where, in each one's frame and in the world."""
        qs, loc, wor = [], [], []
        for c, ob, sp in hc:
            if ob > 0:
                q = bodies[ob - 1]
            elif sp >= 0:
                q = sp
            else:
                continue
            Pm, Rm = E.pose(h_of[q])
            qs.append(q); wor.append(cpos[c]); loc.append(Rm.T @ (cpos[c] - Pm))
        return np.array(qs, np.int64), np.array(loc, np.float64).reshape(-1, 3), np.array(wor, np.float64).reshape(-1, 3)

    yrest = "rest" in E.yard
    ycount, ysupp = {}, {}                                  # #131 rest: slow checks so far (absent: fast); supports

    def yard_rest(bodies, hs, v, w):
        """#131 rest (YARD_CHECK's notes): the indices of the bodies that freeze now, their supports in ysupp."""
        cand, moving_now = [], set(bodies)
        for k, p in enumerate(bodies):
            if v[k] > YARD_REST_SPEED or w[k] > YARD_REST_SPIN:
                if p in ycount:
                    del ycount[p]; E.set_damping(hs[k], True)
                continue
            if p not in ycount:
                ycount[p] = 0; E.set_damping(hs[k], False)
                continue
            ycount[p] += 1
            if ycount[p] < YARD_REST_CHECKS:
                continue
            qs, loc, wor, held, on_moving = [], [], [], False, False
            for other, n, d, pos in E.contacts(hs[k]):
                if n[1] < YARD_SUPPORT:
                    continue
                held = True
                q = p_of.get(other, -1)
                if q < 0:
                    continue
                if q in moving_now:
                    on_moving = True
                Pm, Rm = E.pose(h_of[q])
                qs.append(q); wor.append(pos); loc.append(Rm.T @ (pos - Pm))
            if (held and not on_moving) or ycount[p] >= YARD_GIVE_UP:
                count["gave_up"] += not (held and not on_moving)
                cand.append(k)
                ysupp[p] = (np.array(qs, np.int64), np.array(loc, np.float64).reshape(-1, 3),
                            np.array(wor, np.float64).reshape(-1, 3))
        return cand

    steps = amax = nh = builds = wakes = 0
    chk = YARD_CHECK if yrest else max(1, int(round(o["check"] / E.dt)))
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
            for hq in halo[k0:nh]:
                place_static(int(hq[0]), hq[1], hq[2])
            new = [int(p) for p in batch]
            stuck = []                                      # #131 place: pieces it could not put down
            for p in new:
                Pp, Rp = np.asarray(W["P"][p], np.float64), np.asarray(W["R"][p], np.float64)
                if "lie" in E.yard:
                    Rp = E.lie(int(key[p]), p)
                dy = 0.0
                if "place" in E.yard:
                    Pl = E.land(int(key[p]), Pp, Rp)
                    if Pl is None:
                        stuck.append(p); count["unplaced"] += 1
                    else:
                        dy = float(Pl[1] - Pp[1]); Pp = Pl
                h = E.piece(int(key[p]), Pp, Rp, True)
                h_of[p] = h; p_of[h] = p
                ycom[p] = (lo[p, 1] + hi[p, 1]) / 2 + dy; lift[p] = shift[p] = 0.0; rest[p] = 0.0
            if "place" not in E.yard:
                push_out(new)
            elif stuck:                                     # (placed pieces start clear of everything)
                push_out(stuck)
            latest, t_wave = set(new), 0.0
        builds += 1                                         # (where the MuJoCo job builds a model)
        hs = [h_of[p] for p in bodies]
        nb = len(bodies) + 1
        rebuild = False
        while not rebuild:
            E.step(chk)
            dt = chk * E.dt; steps += chk; t_wave += dt
            guard_ground(bodies)
            v, w = E.velocities(hs)
            if yrest:
                cand = yard_rest(bodies, hs, v, w)
            else:
                touch = np.fromiter((E.touching(h) for h in hs), bool, len(hs))
                calm = (v < o["v_freeze"]) & (w < o["w_freeze"]) & touch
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
            rebuild = due or done or many or (yrest and bool(cand))     # (#131 rest: a piece at rest freezes at once)
        # The contacts now, as physics._contacts gives MuJoCo's: side 1 a body of this list, side 0 what it touches (a
        # body of the list, gb > 0, each such pair once; a static piece, fp >= 0; ground, walls, boxes, cliffs:
        # neither), the normal pointing from side 0 to side 1. (#131 rest: none read; its rule needs none of them.)
        ki = {p: k for k, p in enumerate(bodies)}
        gb, fp, nz, cpos, fn = [], [], [], [], []
        for k, p in enumerate([] if yrest else bodies):
            for other, n, d, pos, f in E.contacts(h_of[p], forces=True):
                q = p_of.get(other, -1)
                kq = ki.get(q, -1) if q >= 0 else -1
                if 0 <= kq < k:
                    continue
                gb.append((kq + 1, k + 1)); fp.append((q if q >= 0 and kq < 0 else -1, -1))
                nz.append(n[1]); cpos.append(pos); fn.append(f)
        gb = np.array(gb, np.int64).reshape(-1, 2); fp = np.array(fp, np.int64).reshape(-1, 2)
        nz = np.array(nz, np.float64); cpos = np.array(cpos, np.float64).reshape(-1, 3); fn = np.array(fn, np.float64)
        up = np.c_[-nz, nz] > 0.3                           # up[c, s]: contact c pushes side s upward
        holds = PH._holds(gb, up, fp)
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
            Pa, Ra = E.pose(h_of[a])
            for p in list(on):
                qs, loc, wor = supp[p] if p in frozen else (np.zeros(0, np.int64), None, None)
                s = qs == a
                if not s.any():
                    on.discard(p)
                elif woken.get(p, 0) < 6 and (np.linalg.norm(loc[s] @ Ra.T + Pa - wor[s], axis=1) > o["follow"]).any():
                    wake.add(p)
        test = [f for f in loads if f in fsup and f not in wake and woken.get(f, 0) < 2] \
            if t_end < o["settle_max"] and o["wake_ratio"] > 0 and not yrest else []    # also when all is at rest
        bmass = lambda b: PH._mass(bodies[b - 1])           # noqa: E731 (a body's mass, as physics._mass)
        if test:
            # It gives way again when what now rests on it would crush it or tip it over: each resting body's weight
            # shared among what holds it up by how hard each contact pushes it up.
            push = np.zeros(len(gb))
            sel = (up[:, 0] & (gb[:, 0] > 0)) | (up[:, 1] & (gb[:, 1] > 0))
            push[sel] = fn[sel] * np.abs(nz[sel])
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
                        share = bmass(b) * pb / tot[b]
                        msum += share; wsum = wsum + share * (cpos[cs][:, [0, 2]] * push[cs, None]).sum(0) / pb
                heavy = max(bmass(b) for b in on) > o["wake_ratio"] * m
                if heavy or PH._off(held, wsum / msum) > PH._off(held, com) + o["tip_margin"]:
                    wake.add(f)
        # It also wakes when a moving piece under it pushes it up harder than pin_ratio times the weight of it and what
        # rests on it (in that piece's way). The pieces pushing it don't freeze meanwhile.
        lift_by, pushers = {}, {}
        for s in (0, 1):
            for c in np.flatnonzero((fp[:, s] >= 0) & (gb[:, 1 - s] > 0) & up[:, s]).tolist():
                f = int(fp[c, s])
                if f in frozen and f not in wake and woken.get(f, 0) < 6:
                    lift_by[f] = lift_by.get(f, 0.0) + fn[c] * abs(nz[c])
                    pushers.setdefault(f, set()).add(int(gb[c, 1 - s]) - 1)
        pinned = set()
        for f, fu in lift_by.items():
            if fu <= o["pin_ratio"] * 9.81 * PH._mass(f):
                continue
            col, todo = {f}, [f]                            # it and the frozen pieces it holds up, directly or not
            while todo:
                x = todo.pop()
                for q in rd.get(x, ()):
                    if q in frozen and q not in col and (supp[q][0] == x).any():
                        col.add(q); todo.append(q)
            if fu > o["pin_ratio"] * 9.81 * (sum(PH._mass(q) for q in col) + sum(bmass(b) for b in loads.get(f, ()))):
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
        still = []
        for k, p in enumerate(bodies):
            if k in ck:
                frozen[p] = E.pose(h_of[p])
                fmass[p] = PH._mass(p)
                if yrest:                                   # (its supports from yard_rest; at the end: read now)
                    ycount.pop(p, None)
                    supp[p] = ysupp.pop(p, None) or _supports(E, h_of, p_of, p)
                else:
                    hc = holds.get(k + 1, [])
                    fsup[p] = (E.com(h_of[p])[[0, 2]], fmass[p], cpos[[c for c, _, _ in hc]][:, [0, 2]].reshape(-1, 2))
                    supp[p] = support(hc, cpos, bodies)
                for q in set(supp[p][0].tolist()):
                    rd.setdefault(q, set()).add(p)
                E.freeze(h_of[p])
            else:
                still.append(p)
        for f in wake:                                      # back into the simulation, at rest where it froze
            frozen.pop(f)
            E.unfreeze(h_of[f])
            if yrest:
                E.set_damping(h_of[f], True)
            still.append(f); rest[f] = 0.0
            woken[f] = woken.get(f, 0) + 1
        wakes += len(wake)
        active = still
        if done:
            moving = int((v > 0.2).sum())
            break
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
    P2 = np.array([frozen[p][0] for p in out], np.float64).reshape(-1, 3)
    R2 = np.array([frozen[p][1] for p in out], np.float64).reshape(-1, 3, 3)
    kept = [p for p in watched if not woken.get(p)]
    return out, P2, R2, np.array([lift.get(p, 0.0) for p in out]), np.array([shift.get(p, 0.0) for p in out]), dict(
        pieces=len(ids), watched=len(watched), again=len(watched) - len(kept), waves=len(waves), steps=steps, builds=builds,
        woken=wakes, build_seconds=round(tbuild, 2), statics_used_max=len(spose) + nh, seconds=time.time() - t0,
        active_max=amax, moving=moving, top_speed=float(v.max()) if len(v) else 0.0, guarded=count["guarded"],
        box_up=count["box_up"], reduced_hulls=len(E.reduced), unplaced=count["unplaced"], unplaced_why=dict(E.why),
        gave_up=count["gave_up"]), kept, {p: (set(t), _frame(supp[p])) for p, t in dep.items()}
