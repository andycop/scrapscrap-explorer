# SPDX-License-Identifier: GPL-3.0-or-later
"""Parse every layer ("entry") of the baked scrap world, not just the first.

BakedWorldAsset layout (from the IL2CPP typetree, _format 2):
    MonoBehaviour header, m_Name, _sourceSeed:int, _sourceHash:int, _entries: array of
        SpawnPosition:Vector3, SpawnRotation:Quaternion, SpawnSourceHash:int,
        Pieces: array of 68-byte records (see scrap.REC),
        Links: array of {A:int, B:int, Kind:u8 (aligned), ForceThreshold:float, TorqueThreshold:float} = 20 bytes,
        LayerId:int, Name:string (aligned), Owner:u8 (aligned), Source:string (aligned), NextKey:uint,
        Overrides: array (must be empty here; its element layout is not parsed)
    _format:int

Each Layer gives a writable numpy view `rec` into game.raw[ASSETS], exactly like scrap.BakedWorld, so pos/rot can be
patched in place. Nothing here changes any bytes by itself.
"""
import struct
import numpy as np
from ss import ASSETS
from scrap import REC

LINK = np.dtype([("a", "<i4"), ("b", "<i4"), ("kind", "u1"), ("pad", "u1", 3), ("force", "<f4"), ("torque", "<f4")])
assert LINK.itemsize == 20 and REC.itemsize == 68


def _string(buf, at):
    n = struct.unpack_from("<i", buf, at)[0]
    s = bytes(buf[at + 4:at + 4 + n]).decode("utf-8", "replace")
    return s, at + 4 + ((n + 3) & ~3)


class Layer:
    def __init__(self, buf, at):
        self.buf = buf
        self.header_at = at
        self.spawn_pos = np.array(struct.unpack_from("<3f", buf, at))
        self.spawn_rot = np.array(struct.unpack_from("<4f", buf, at + 12))
        self.spawn_hash = struct.unpack_from("<i", buf, at + 28)[0]
        self.count = struct.unpack_from("<i", buf, at + 32)[0]
        self.rec_at = at + 36
        self.rec = np.frombuffer(buf, dtype=REC, count=self.count, offset=self.rec_at)     # writable view
        assert self.count == 0 or np.abs(np.linalg.norm(self.rec["rot"], axis=1) - 1).max() < 1e-3, "piece records are not where expected"
        at = self.rec_at + self.count * REC.itemsize
        n_links = struct.unpack_from("<i", buf, at)[0]
        self.link_rows = np.frombuffer(buf, dtype=LINK, count=n_links, offset=at + 4).copy()
        self.links = np.stack([self.link_rows["a"], self.link_rows["b"]], 1).astype(np.int64)
        at += 4 + n_links * LINK.itemsize
        self.layer_id = struct.unpack_from("<i", buf, at)[0]
        self.name, at = _string(buf, at + 4)
        self.owner = buf[at]; at += 4
        self.source, at = _string(buf, at)
        self.next_key = struct.unpack_from("<I", buf, at)[0]
        n_over = struct.unpack_from("<i", buf, at + 4)[0]
        assert n_over == 0, f"layer {self.name}: {n_over} overrides, layout not parsed"
        self.end = at + 8
        self._groups = None

    def identity_spawn(self):
        return np.allclose(self.spawn_pos, 0) and np.allclose(self.spawn_rot, [0, 0, 0, 1])

    def link_pairs(self):
        """Links as piece-index pairs. Links refer to pieces by Key or by index; pick whichever joins closer pieces."""
        pos = self.rec["pos"].astype(np.float64)
        key_to_idx = np.full(int(self.rec["key"].max()) + 1, -1, dtype=np.int64)
        key_to_idx[self.rec["key"]] = np.arange(self.count)
        def dist(pairs):
            ok = (pairs >= 0).all(1) & (pairs < self.count).all(1)
            return np.median(np.linalg.norm(pos[pairs[ok, 0]] - pos[pairs[ok, 1]], axis=1)) if ok.any() else np.inf
        by_key = key_to_idx[np.clip(self.links, 0, len(key_to_idx) - 1)]
        by_key[(self.links < 0) | (self.links >= len(key_to_idx))] = -1
        self.links_are_keys = bool(dist(by_key) < dist(self.links))
        pairs = by_key if self.links_are_keys else self.links
        return pairs[(pairs >= 0).all(1) & (pairs < self.count).all(1)]

    def groups(self):
        """Group id per piece; pieces joined by links share an id (union-find, vectorised by scipy)."""
        if self._groups is None:
            from scipy.sparse import coo_matrix
            from scipy.sparse.csgraph import connected_components
            p = self.link_pairs()
            m = coo_matrix((np.ones(len(p)), (p[:, 0], p[:, 1])), shape=(self.count, self.count))
            _, self._groups = connected_components(m, directed=False)
        return self._groups


class BakedLayers:
    """All layers of a BakedWorldAsset, located in the raw bytes of game.raw[ASSETS]."""

    def __init__(self, game, obj):
        buf = game.raw[ASSETS]
        self.buf, self.start, self.size = buf, obj.byte_start, obj.byte_size
        name, at = _string(buf, self.start + 28)
        self.name = name
        self.seed, self.source_hash, n = struct.unpack_from("<iii", buf, at)
        self.hash_at = at + 4
        at += 12
        self.layers = []
        for _ in range(n):
            L = Layer(buf, at)
            self.layers.append(L)
            at = L.end
        self.format = struct.unpack_from("<i", buf, at)[0]
        assert at + 4 == self.start + self.size, f"parsed {at + 4 - self.start} of {self.size} bytes"
        assert self.format == 2

    def by_name(self, name):
        return next(L for L in self.layers if L.name == name)
