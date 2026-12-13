# SPDX-License-Identifier: GPL-3.0-or-later
"""Read and re-seat the baked scrap world (BakedWorldAsset) on a new ground surface."""
import struct
import numpy as np
from ss import ASSETS, yaw_quat, quat_mul, yaw_xz

REC = np.dtype([("file", "<i4"), ("tmpl", "<i8"), ("pos", "<f4", 3), ("rot", "<f4", 4), ("half", "<f4", 3),
                ("n", "<i4"), ("hash", "<u4"), ("z", "<i4"), ("key", "<i4")])
HEADER_HASH_AT = 72


class BakedWorld:
    def __init__(self, game, obj):
        self.buf, self.start = game.raw[ASSETS], obj.byte_start
        self.count = struct.unpack_from("<i", self.buf, self.start + 112)[0]
        self.rec = np.frombuffer(self.buf, dtype=REC, count=self.count, offset=self.start + 116)   # writable view
        assert np.abs(np.linalg.norm(self.rec["rot"], axis=1) - 1).max() < 1e-3, "baked world layout is not what was expected"
        at = self.start + 116 + self.count * 68
        n_links = struct.unpack_from("<i", self.buf, at)[0]
        links = np.frombuffer(self.buf, dtype="<i4", count=n_links * 5, offset=at + 4).reshape(n_links, 5)
        self.links = links[:, :2].copy()

    def groups(self):
        """Group id per piece: pieces joined by links share an id. Returns (ids, link_refs_are_keys)."""
        if getattr(self, "_groups", None) is not None: return self._groups
        pos = self.rec["pos"].astype(np.float64)
        key_to_idx = np.full(int(self.rec["key"].max()) + 1, -1, dtype=np.int64)
        key_to_idx[self.rec["key"]] = np.arange(self.count)
        def dist(pairs):
            ok = (pairs >= 0).all(1) & (pairs < self.count).all(1)
            return np.median(np.linalg.norm(pos[pairs[ok, 0]] - pos[pairs[ok, 1]], axis=1)) if ok.any() else np.inf
        by_key = key_to_idx[np.clip(self.links, 0, len(key_to_idx) - 1)]
        as_keys = dist(by_key) < dist(self.links)
        pairs = by_key if as_keys else self.links
        pairs = pairs[(pairs >= 0).all(1) & (pairs < self.count).all(1)]
        parent = np.arange(self.count)
        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]; i = parent[i]
            return i
        for a, b in pairs:
            ra, rb = find(int(a)), find(int(b))
            if ra != rb: parent[rb] = ra
        roots = np.array([find(i) for i in range(self.count)])
        _, ids = np.unique(roots, return_inverse=True)
        self._groups = (ids, as_keys)
        return self._groups


def rot_rows(q):
    x, y, z, w = np.asarray(q, dtype=np.float64).T
    return np.stack([np.stack([1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], 1),
                     np.stack([2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], 1),
                     np.stack([2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)], 1)], 1)     # [n, row, col]


def quat_rotate(q, v):
    return np.einsum("nij,nj->ni", rot_rows(q), v)


def tilt_quat(normal, max_deg):
    """Rotation taking straight up onto the given surface normal, limited to max_deg."""
    n = normal / np.linalg.norm(normal, axis=1, keepdims=True)
    ang = np.minimum(np.arccos(np.clip(n[:, 1], -1, 1)), np.radians(max_deg))
    axis = np.stack([n[:, 2], np.zeros(len(n)), -n[:, 0]], 1)
    ln = np.linalg.norm(axis, axis=1, keepdims=True)
    axis = np.where(ln > 1e-9, axis / np.maximum(ln, 1e-9), np.array([1.0, 0, 0]))
    return np.concatenate([axis * np.sin(ang / 2)[:, None], np.cos(ang / 2)[:, None]], 1)


def conj(q):
    return q * np.array([-1.0, -1, -1, 1])


def supporters(pos, bottom, top, reach, stop):
    """For each piece, the index of the piece it rests on (the highest one beneath it), or -1.

    `stop` marks pieces whose support we do not look for (on the ground, or part of a structure)."""
    from scipy.spatial import cKDTree
    pairs = cKDTree(pos).query_pairs(r=2.6, output_type="ndarray")
    a, b = pairs[:, 0], pairs[:, 1]
    swap = pos[a, 1] < pos[b, 1]
    up, low = np.where(swap, b, a), np.where(swap, a, b)
    dxz = np.hypot(pos[up, 0] - pos[low, 0], pos[up, 2] - pos[low, 2])
    ok = (~stop[up]) & (dxz < 0.75 * (reach[up] + reach[low])) & (bottom[up] - top[low] < 0.45) & (pos[up, 1] - pos[low, 1] > 0.1)
    up, low = up[ok], low[ok]
    sup = np.full(len(pos), -1)
    if not len(up):                                       # no piece rests on another (a few pieces far apart)
        return sup
    order = np.lexsort((top[low], up))                    # per upper piece, the candidate with the highest top comes last
    up, low = up[order], low[order]
    last = np.r_[up[1:] != up[:-1], True]
    sup[up[last]] = low[last]
    return sup


def reseat(world, sample, H0, H, cell, angle, pivot, footing=None):
    """Turn every piece about `pivot` and seat it on the new ground H.

    sample(A, x, z) reads a height grid at world positions. Linked structures move as rigid bodies and keep their
    foundation depth. Loose scrap that rests on a structure rides with it. Loose scrap that was held up by something
    that is no longer there (an old cliff ledge) is lowered to the ground along with whatever is stacked on it.

    footing: optional per-group ground height of a prepared footing (NaN where there is none). A structure with a
    footing is only turned, never tilted, and placed at the same height above the footing as it stood above the old
    ground, so every piece that was set into the ground still is.
    """
    rec = world.rec
    pos = rec["pos"].astype(np.float64); rot = rec["rot"].astype(np.float64); half = rec["half"].astype(np.float64)
    n = world.count
    gid, _ = world.groups()
    ng = int(gid.max()) + 1
    size = np.bincount(gid, minlength=ng)
    in_structure = size[gid] > 1

    def blur(A, sigma_m):
        f = np.fft.fftfreq(A.shape[0], d=cell); k2 = f[None, :] ** 2 + f[:, None] ** 2
        return np.fft.ifft2(np.fft.fft2(A) * np.exp(-2 * (np.pi * sigma_m) ** 2 * k2)).real
    def window_min(A, r_cells):
        out = A.copy()
        for ax in (0, 1):
            acc = out.copy()
            for s in range(1, r_cells + 1):
                acc = np.minimum(acc, np.roll(out, s, ax)); acc = np.minimum(acc, np.roll(out, -s, ax))
            out = acc
        return out
    def ext(q):                                            # half-size of each piece along world x, y, z as it lies
        return np.einsum("nij,nj->ni", np.abs(rot_rows(q)), half)

    # ---- how each piece sat in the old quarry
    e = ext(rot)
    bottom, top = pos[:, 1] - e[:, 1], pos[:, 1] + e[:, 1]
    c = sample(H0, pos[:, 0], pos[:, 2])
    floor = sample(window_min(H0, int(round(2.5 / cell))), pos[:, 0], pos[:, 2])
    raw = bottom - c                                       # underside relative to the ground under its centre
    at_cliff_foot = raw < -0.75                            # the ground under the centre is a cliff face, not the floor
    gap = np.where(~at_cliff_foot, raw, np.where(bottom + 0.3 >= floor, np.clip(bottom - floor, 0, None), 0.0))
    gap = np.where(in_structure, raw, gap)                 # structures are founded deep on purpose: keep the depth as is

    on_ground = gap < 0.5
    sup = supporters(pos, bottom, top, np.hypot(e[:, 0], e[:, 2]), stop=on_ground | in_structure)
    root = np.where(sup >= 0, sup, np.arange(n))
    for _ in range(40):
        nxt = root[root]
        if np.array_equal(nxt, root): break
        root = nxt
    rides = ~in_structure & in_structure[root]             # rests, directly or through other scrap, on a structure
    orphan_root = ~in_structure[root] & ~on_ground[root]   # the bottom of its stack was held up by something now gone
    gap = np.where(orphan_root & ~rides, np.clip(gap - gap[root], -0.75, None), gap)
    body = np.where(rides, gid[root], gid)                 # which rigid body each piece moves with

    # ---- slope of the old and new ground, smoothed to the scale of a car
    S0, S1 = blur(H0, 2.5), blur(H, 2.5)
    gz0, gx0 = np.gradient(S0, cell); gz1, gx1 = np.gradient(S1, cell)
    centroid = np.stack([np.bincount(gid, pos[:, i], ng) / size for i in range(3)], 1)
    old_steep = sample(H0 - window_min(H0, int(round(2.5 / cell))), centroid[:, 0], centroid[:, 2]) > 1.5
    n_old = np.stack([-sample(gx0, centroid[:, 0], centroid[:, 2]), np.ones(ng), -sample(gz0, centroid[:, 0], centroid[:, 2])], 1)
    n_old[old_steep] = [0, 1, 0]
    cx, cz = yaw_xz(centroid[:, 0], centroid[:, 2], angle, pivot)
    n_new = np.stack([-sample(gx1, cx, cz), np.ones(ng), -sample(gz1, cx, cz)], 1)
    q_group = quat_mul(tilt_quat(n_new, 22), quat_mul(yaw_quat(angle), conj(tilt_quat(n_old, 22))))
    has_footing = np.zeros(ng, bool) if footing is None else ~np.isnan(footing)
    q_group[has_footing] = yaw_quat(angle)

    # ---- rigid move of each body about its own lowest point, so a stack stays upright and a structure tilts whole
    g_bottom = np.full(ng, np.inf); np.minimum.at(g_bottom, gid, bottom)
    anchor_old = np.stack([centroid[:, 0], g_bottom, centroid[:, 2]], 1)
    anchor_new = np.stack([cx, sample(H, cx, cz), cz], 1)
    if has_footing.any():                                  # pure lift: same height above the footing as above the old ground
        ref_old = sample(H0, centroid[:, 0], centroid[:, 2])
        anchor_old[has_footing, 1] = ref_old[has_footing]; anchor_new[has_footing, 1] = footing[has_footing]
    qp = q_group[body]
    new_pos = anchor_new[body] + quat_rotate(qp, pos - anchor_old[body])
    new_rot = quat_mul(qp, rot)
    new_rot /= np.linalg.norm(new_rot, axis=1, keepdims=True)

    # ---- height: every body keeps the clearance its own members had (for structures, their typical foundation depth)
    clear = new_pos[:, 1] - ext(new_rot)[:, 1] - sample(H, new_pos[:, 0], new_pos[:, 2])
    err = clear - gap
    shift = np.zeros(ng)
    single = size == 1
    shift[gid[~in_structure]] = -err[~in_structure]        # one member each
    was_set_in = in_structure & (raw < 0) & (top - c > 0)    # crossed the ground surface: these are what hold a structure
    lost = 0
    for gi in np.flatnonzero(~single):
        m = gid == gi
        if has_footing[gi]:
            a = m & was_set_in
            worst = clear[a].max() if a.any() else -1.0     # the least-buried of its original footings
            shift[gi] = -min(max(worst + 0.1, 0.0), 2.5)
            lost += int((clear[a] + shift[gi] >= 0).sum())
        else:
            shift[gi] = -np.median(err[m])
    new_pos[:, 1] += np.clip(shift, -8, 8)[body]

    under = new_pos[:, 1] - ext(new_rot)[:, 1] - sample(H, new_pos[:, 0], new_pos[:, 2])
    tx, tz = yaw_xz(pos[:, 0], pos[:, 2], angle, pivot)
    loose = ~in_structure & ~rides
    stats = dict(pieces=n, footings_lost=lost, set_in=int(was_set_in.sum()), groups=int((~single).sum()), linked=int(in_structure.sum()), biggest=int(size.max()),
                 riders=int(rides.sum()), lowered=int((orphan_root & ~rides).sum()),
                 lowered_stacks=int((orphan_root & ~rides & (root == np.arange(n))).sum()),
                 lowered_by_p50=float(np.median(raw[root][orphan_root & ~rides])) if (orphan_root & ~rides).any() else 0.0,
                 cliff_foot=int(at_cliff_foot.sum()), founded=int(sum(np.median(under[gid == gi]) < -0.05 for gi in np.flatnonzero(~single))),
                 sunk_03=int(((under < -0.3) & loose).sum()), sunk_1=int(((under < -1.0) & loose).sum()),
                 moved_sideways_p99=float(np.percentile(np.hypot(new_pos[:, 0] - tx, new_pos[:, 2] - tz), 99)))
    rec["pos"] = new_pos.astype("<f4"); rec["rot"] = new_rot.astype("<f4")
    return new_pos, stats
