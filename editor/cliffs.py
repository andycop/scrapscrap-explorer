# SPDX-License-Identifier: GPL-3.0-or-later
"""The map's cliffs as plan outlines, read from the game files.

Each child of "Cliff Curves" in level2 is one cliff: a Transform, a Unity Splines SplineContainer (the line the cliff
follows, in the Transform's local space) and the game's CliffCurve script (rock, face and fit settings). The cliff
rock meshes are LOD chunks under the Transform, and the walls the player collides with are made by the CliffWalls
component at run time from the curves (its mesh in sharedassets2 is empty). Most curves have their Transform at the
world origin and carry their position in the spline, so a cliff's place is its spline, not its Transform.

SplineContainer layout (Unity.Splines 2, no typetree in the game files): the MonoBehaviour header (GameObject and
script references, enabled, empty name; 32 bytes), the obsolete single m_Spline (empty: 8 ints), then m_Splines:
count, and per spline m_EditModeType (int), m_Knots (count, then per knot float3 Position, TangentIn, TangentOut and
quaternion Rotation: 13 floats), m_MetaData (count, then {int mode, float tension}), m_Closed (bool, aligned to 4)
and four empty data dictionaries; finally m_Knots links (count). The reader checks that it used every byte.
"""
import struct

import numpy as np

STEP = 1.0              # m between outline points
FRONT_REACH = 10.0      # m: the cliff foot is measured this far out from the line (CliffCurve _fit FrontReach)


def splines(b):
    """[(knots (n, 13) float64, closed)] from a SplineContainer's raw bytes. Raises ValueError if the bytes are not one."""
    try:
        off = 64
        n, = struct.unpack_from("<i", b, off); off += 4
        if not 0 < n < 64:
            raise ValueError("not a spline container")
        out = []
        for _ in range(n):
            off += 4
            k, = struct.unpack_from("<i", b, off); off += 4
            if not 1 < k < 10000:
                raise ValueError("not a spline container")
            kn = np.frombuffer(b, "<f4", k * 13, off).reshape(k, 13).astype(np.float64); off += k * 52
            m, = struct.unpack_from("<i", b, off); off += 4 + m * 8
            closed = b[off] != 0; off += 4
            for _ in range(4):
                c, = struct.unpack_from("<i", b, off); off += 4
                if c != 0:
                    raise ValueError("spline data dictionaries are not read")
            out.append((kn, bool(closed)))
        c, = struct.unpack_from("<i", b, off); off += 4
        if c != 0 or off != len(b):
            raise ValueError("spline container has bytes the reader does not know")
        return out
    except struct.error:
        raise ValueError("not a spline container") from None


def _rot(q, v):
    u, w = q[:3], q[3]
    t = 2 * np.cross(u, v)
    return v + w * t + np.cross(u, t)


def bezier(kn, closed, step=STEP):
    """Points along the spline (local space), about step apart, Unity's cubic Bezier between knots."""
    pts = []
    for i in range(len(kn) if closed else len(kn) - 1):
        a, b = kn[i], kn[(i + 1) % len(kn)]
        p0, p3 = a[0:3], b[0:3]
        p1, p2 = p0 + _rot(a[9:13], a[6:9]), p3 + _rot(b[9:13], b[3:6])
        ns = max(2, int(np.ceil(np.linalg.norm(p3 - p0) / step)))
        t = np.linspace(0, 1, ns, endpoint=False)[:, None]
        pts.append((1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3)
    if not closed:
        pts.append(kn[-1:, 0:3])
    return np.concatenate(pts)


def read(g):
    """[(name, transform path id, world points (n, 3), closed)] for every cliff, in scene order. g: tools/ss.py Game."""
    out = []
    for o, t in g.children("Cliff Curves"):
        go = t.m_GameObject.read()
        found = None
        for c in go.m_Component:
            if c.component.type.name != "MonoBehaviour":
                continue
            r = c.component.deref() if hasattr(c.component, "deref") else c.component
            try:
                found = splines(bytes(r.get_raw_data()))
                break
            except ValueError:
                continue                                 # the CliffCurve script
        if found is None:
            raise ValueError(f"cliff {go.m_Name}: no spline found")
        m = g.world_matrix(t)
        for kn, closed in found:
            w = bezier(kn, closed) @ m[:3, :3].T + m[:3, 3]
            out.append((go.m_Name, int(o.path_id), w, closed))
    return out


def outlines(g, H, x0, z0):
    """Plan outlines for the base data: [{id, name, path_id, closed, points [[x, z]...], top, bottom, centre, length}].
    top: the median height of the cliff line (the cliff's upper edge follows it); bottom: the median, along the line,
    of the original ground FRONT_REACH out on the lower side (the foot). H: original ground at 1 m cells from (x0, z0)."""
    nz, nx = H.shape

    def ground(x, z):
        i = np.clip(np.floor(x - x0).astype(int), 0, nx - 1); j = np.clip(np.floor(z - z0).astype(int), 0, nz - 1)
        return H[j, i]

    out = []
    for name, pid, w, closed in read(g):
        x, z = w[:, 0], w[:, 2]
        tx, tz = np.gradient(x), np.gradient(z)
        n = np.hypot(tx, tz) + 1e-9
        nx_, nz_ = -tz / n * FRONT_REACH, tx / n * FRONT_REACH
        low = np.minimum(ground(x + nx_, z + nz_), ground(x - nx_, z - nz_))
        seg = np.hypot(np.diff(x), np.diff(z))
        out.append(dict(id=f"cliff:{name}", name=name, path_id=pid, closed=closed,
                        points=[[round(float(a), 2), round(float(b), 2)] for a, b in zip(x, z)],
                        top=round(float(np.median(w[:, 1])), 2), bottom=round(float(np.median(low)), 2),
                        centre=[round(float(x.mean()), 2), round(float(z.mean()), 2)],
                        length=round(float(seg.sum()), 1)))
    return out
