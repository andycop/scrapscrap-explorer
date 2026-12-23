# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the baked scrap world (BakedWorldAsset)."""
import struct
import numpy as np
from ss import ASSETS

REC = np.dtype([("file", "<i4"), ("tmpl", "<i8"), ("pos", "<f4", 3), ("rot", "<f4", 4), ("half", "<f4", 3),
                ("n", "<i4"), ("hash", "<u4"), ("z", "<i4"), ("key", "<i4")])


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
