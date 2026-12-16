# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared helpers for reading and in-place patching SCRAPSCRAP's scene (level2) and terrain data.

Edits are written as same-size byte patches into copies of the original files, so file structure never changes.
"""
import struct
import numpy as np
import UnityPy

SCENE, ASSETS = "level2", "sharedassets2.assets"
HEIGHT_MAX = 32766.0


def environment(data):
    """An empty UnityPy environment that looks up referenced files in the game's data folder. Left to itself UnityPy
    looks in the current working folder and everything below it, so what it found depended on where the editor was
    started from (and could be another game version's file)."""
    return UnityPy.Environment(path=str(data))


def load_references(env, data, partial=False):
    """Load every file that the files in env refer to (resources.assets, the engine's built-in resources) from the
    game's data folder: by its name there, or under Resources/ for the engine's own files ("Library/unity default
    resources" is Resources/unity default resources on Windows, Linux and macOS alike). A reference that cannot be
    found raises FileNotFoundError, since readers that catch errors would otherwise drop what it holds without a
    word; partial=True skips it instead (for an incomplete copy of the game files)."""
    from pathlib import Path
    data, missing, seen = Path(data), [], set()
    todo = list(env.files.values())
    while todo:
        f = todo.pop()
        for ext in getattr(f, "externals", ()):
            name = ext.path.rsplit("/")[-1]
            if name.lower() in seen or env.get_cab(name):
                continue
            seen.add(name.lower())
            p = next((p for p in (data / name, data / "Resources" / name) if p.is_file()), None)
            if p is None:
                missing.append(ext.path)
                continue
            todo.append(env.load_file(p.as_posix(), name=name, is_dependency=True))
    if missing and not partial:
        raise FileNotFoundError(f"game files not found in {data}: {', '.join(sorted(missing))}. The game install "
                                "looks incomplete; let Steam verify the game's files, then try again.")
    return missing


class Game:
    def __init__(self, data, src=None, partial=False, indexed=False, index_dir=None, log=None):
        """data: the game's scrapscrap_Data folder. src: folder holding pristine level2 and sharedassets2.assets
        (the backup), so builds never start from an already-modified install. Files these refer to are read from
        data (load_references); partial=True allows an incomplete copy of the game files. indexed=True: the
        original sharedassets2 is mapped copy-on-write instead of read whole, and its index (tools/gamefile_index.py,
        kept in index_dir) is read or made; self.index is then that index, else None."""
        self.data = data
        self.index, self.index_how = None, None
        src = src or data
        where = {SCENE: src, ASSETS: src, "globalgamemanagers.assets": data}
        self.env = environment(data)
        for f in (SCENE, "globalgamemanagers.assets", ASSETS):
            self.env.load_file(f"{where[f]}/{f}")
        self.missing_references = load_references(self.env, data, partial)
        self.files = {n.split("/")[-1]: f for n, f in self.env.files.items()}
        self.scene = self.files[SCENE]
        if indexed:
            import gamefile_index as GI
            self.raw = {SCENE: bytearray(open(f"{src}/{SCENE}", "rb").read()), ASSETS: GI.open_copy(f"{src}/{ASSETS}")}
            self.src_assets = f"{src}/{ASSETS}"
        else:
            self.raw = {n: bytearray(open(f"{src}/{n}", "rb").read()) for n in (SCENE, ASSETS)}
        self.transforms = {}  # path -> (ObjectReader, parsed)
        for o in self.scene.objects.values():
            if o.type.name == "Transform":
                self.transforms[o.path_id] = (o, o.read())
        self._paths = {}
        for pid, (o, t) in self.transforms.items():
            self._paths.setdefault(self.path_of(t), []).append(pid)
        if indexed:
            self.index, self.index_how = GI.load_or_make(self, src, index_dir, log)

    def named(self, name):
        """The MonoBehaviour of sharedassets2 called name, from the index (None without an index or if the index has
        no such object; callers then look for it the slow way)."""
        e = (self.index or {}).get("named", {}).get(name) if self.index else None
        if e is None:
            return None
        o = self.files[ASSETS].objects[e[0]]
        assert (o.byte_start, o.byte_size) == (e[1], e[2]), f"{name}: the index does not match the file"
        return o

    def close(self):
        """Let go of the game files. UnityPy keeps a file open while anything read from it lives; on Windows an open
        file cannot be replaced or removed. Objects read from this Game must not be used afterwards."""
        import gc
        import mmap
        mapped = [b for b in (getattr(self, "raw", None) or {}).values() if isinstance(b, mmap.mmap)]
        self.env = self.files = self.scene = None
        self.transforms, self._paths = {}, {}
        self.raw = {}
        gc.collect()
        for b in mapped:                    # a mapping that still has views into it is closed when the last one goes
            try:
                b.close()
            except BufferError:
                pass

    # ---- hierarchy
    def path_of(self, t):
        names = []
        while True:
            names.append(t.m_GameObject.read().m_Name)
            if not t.m_Father: break
            t = t.m_Father.read()
        return "/".join(reversed(names))

    def find(self, path):
        ids = self._paths.get(path, [])
        if len(ids) != 1:
            raise KeyError(f"{path}: {len(ids)} matches")
        return self.transforms[ids[0]]

    @staticmethod
    def local_matrix(t):
        p, q, s = t.m_LocalPosition, t.m_LocalRotation, t.m_LocalScale
        x, y, z, w = q.x, q.y, q.z, q.w
        r = np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                      [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                      [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
        m = np.eye(4)
        m[:3, :3] = r * np.array([s.x, s.y, s.z])
        m[:3, 3] = [p.x, p.y, p.z]
        return m

    def world_matrix(self, t):
        m = self.local_matrix(t)
        while t.m_Father:
            t = t.m_Father.read()
            m = self.local_matrix(t) @ m
        return m

    def world_pos(self, t):
        return self.world_matrix(t)[:3, 3]

    # ---- patching
    POS_OFFSET = 12 + 16  # m_GameObject PPtr, m_LocalRotation, then m_LocalPosition

    def set_world_pos(self, path, world):
        """path: a unique hierarchy path, or an (ObjectReader, Transform) pair."""
        o, t = self.find(path) if isinstance(path, str) else path
        parent = self.world_matrix(t.m_Father.read()) if t.m_Father else np.eye(4)
        local = (np.linalg.inv(parent) @ np.array([*world, 1.0]))[:3]
        buf, at = self.raw[SCENE], o.byte_start + self.POS_OFFSET
        old = struct.unpack_from("<3f", buf, at)
        cur = (t.m_LocalPosition.x, t.m_LocalPosition.y, t.m_LocalPosition.z)
        assert np.allclose(old, cur, atol=1e-4), f"position offset mismatch for {path}: {old} vs {cur}"
        struct.pack_into("<3f", buf, at, *map(float, local))
        return old, tuple(local)

    # ---- terrain
    def terrains(self):
        out = []
        for o in self.scene.objects.values():
            if o.type.name == "Terrain":
                tr = o.read()
                go = tr.m_GameObject.read()
                tf = next(c.component.read() for c in go.m_Component if c.component.type.name == "Transform")
                tdo = tr.m_TerrainData.deref()
                out.append(Tile(self, go.m_Name, self.world_pos(tf), tdo))
        return out

    def children(self, path):
        o, t = self.find(path)
        return [self.transforms[c.path_id] for c in t.m_Children]

    def child(self, item, name):
        """The one direct child of item (an (ObjectReader, Transform) pair) with this name; KeyError if there is not
        exactly one (a repeated child name must never silently pick the first)."""
        hits = [self.transforms[c.path_id] for c in item[1].m_Children
                if c.path_id in self.transforms and self.transforms[c.path_id][1].m_GameObject.read().m_Name == name]
        if len(hits) != 1:
            raise KeyError(f"{self.path_of(item[1])}/{name}: {len(hits)} matches")
        return hits[0]

    def core(self):
        """The gameplay terrain tile (name starting "Core"); KeyError unless there is exactly one."""
        hits = [t for t in self.terrains() if t.name.startswith("Core")]
        if len(hits) != 1:
            raise KeyError(f"Core terrain tile: {len(hits)} matches")
        return hits[0]

    def write(self, out_dir):
        if self.index is None:
            for n, b in self.raw.items():
                open(f"{out_dir}/{n}", "wb").write(b)
            return
        import gamefile_index as GI                     # indexed: sharedassets2 streamed from the mapping
        open(f"{out_dir}/{SCENE}", "wb").write(self.raw[SCENE])
        GI.write_file(f"{out_dir}/{ASSETS}", self.raw[ASSETS], keep=self.keep_ranges(), src_path=self.src_assets)

    def keep_ranges(self):
        """Ranges of the mapped sharedassets2 the build may have changed (indexed only): metadata, terrain, baked
        world. Pages outside them hold the original's bytes and need not stay in memory once written."""
        import gamefile_index as GI
        ix = self.index
        out = [(0, ix["data_offset"])] + GI.windows(ix)
        bw = ix["named"].get("BakedWorld_ScrapCanyon_250k_Safes")
        if bw is not None:
            out.append((bw[1], bw[1] + bw[2]))
        return out


class Tile:
    def __init__(self, game, name, origin, tdo):
        self.game, self.name, self.origin, self.obj = game, name, origin, tdo
        td = tdo.read()
        self.td = td
        hm = td.m_Heightmap
        self.res = hm.m_Resolution
        self.scale = np.array([hm.m_Scale.x, hm.m_Scale.y, hm.m_Scale.z])
        self.size = self.scale[0] * (self.res - 1)
        self.raw_heights = np.asarray(hm.m_Heights, dtype=np.int16).reshape(self.res, self.res)  # [z, x]
        self.levels = hm.m_Levels
        buf = game.raw[ASSETS]
        blob = bytes(buf[tdo.byte_start:tdo.byte_start + tdo.byte_size])
        key = struct.pack("<i", self.res * self.res) + self.raw_heights.astype("<i2").tobytes()[:64]
        ix = (game.index or {}).get("terrain") if getattr(game, "index", None) else None
        if ix and ix["path_id"] == tdo.path_id:          # indexed: the stored offsets, checked against what was read
            at = ix["heights"][0]
            assert bytes(buf[at - 4:at - 4 + len(key)]) == key, "heights array not where the index says"
            self.heights_at = at
            return
        i = blob.find(key)
        assert i >= 0 and blob.find(key, i + 1) < 0, "could not uniquely locate heights array"
        self.heights_at = tdo.byte_start + i + 4

    def world_heights(self):
        return self.raw_heights.astype(np.float32) / HEIGHT_MAX * self.scale[1] + self.origin[1]

    def set_world_heights(self, h):
        raw = np.clip(np.round((h - self.origin[1]) / self.scale[1] * HEIGHT_MAX), 0, HEIGHT_MAX).astype("<i2")
        self.raw_heights = raw
        b = raw.tobytes()
        self.game.raw[ASSETS][self.heights_at:self.heights_at + len(b)] = b

    def sample(self, x, z):
        """World ground height at world x,z (bilinear)."""
        fx = (x - self.origin[0]) / self.scale[0]; fz = (z - self.origin[2]) / self.scale[2]
        i = int(np.clip(np.floor(fx), 0, self.res - 2)); j = int(np.clip(np.floor(fz), 0, self.res - 2))
        u, v = fx - i, fz - j
        h = self.world_heights()
        return float(h[j, i]*(1-u)*(1-v) + h[j, i+1]*u*(1-v) + h[j+1, i]*(1-u)*v + h[j+1, i+1]*u*v)

    # ---- level-of-detail tables (must match the heights or patches cull and simplify wrongly)
    def _locate_floats(self, values):
        arr = np.asarray(values, dtype="<f4")
        key = struct.pack("<i", len(arr)) + arr.tobytes()
        buf = self.game.raw[ASSETS]
        blob = bytes(buf[self.obj.byte_start:self.obj.byte_start + self.obj.byte_size])
        i = blob.find(key)
        assert i >= 0 and blob.find(key, i + 1) < 0, "could not uniquely locate float array"
        return self.obj.byte_start + i + 4, len(arr)

    def lod_tables(self):
        """Patch min/max heights and bilinear simplification error for every level, in Unity's patch order."""
        H = self.raw_heights.astype(np.float64) / HEIGHT_MAX
        n_full = self.res
        mm, err = [], []
        for lvl in range(self.levels + 1):
            n = 1 << (self.levels - lvl); step = 1 << lvl; span = 16 * step
            if lvl == 0:
                d = np.zeros_like(H)
            else:
                c = H[::step, ::step]
                yy, xx = np.mgrid[0:n_full, 0:n_full]
                i = np.minimum(xx // step, c.shape[1] - 2); j = np.minimum(yy // step, c.shape[0] - 2)
                u = (xx - i * step) / step; v = (yy - j * step) / step
                d = np.abs(c[j, i]*(1-u)*(1-v) + c[j, i+1]*u*(1-v) + c[j+1, i]*(1-u)*v + c[j+1, i+1]*u*v - H)
            # blocks of span+1 samples overlapping by one
            def blocks(a, f):
                core = f(a[:-1, :-1].reshape(n, span, n, span), axis=(1, 3))
                edge_r = f(a[:-1, span::span].reshape(n, span, n), axis=1)
                edge_b = f(a[span::span, :-1].reshape(n, n, span), axis=2)
                corner = a[span::span, span::span]
                return f(np.stack([core, edge_r, edge_b, corner]), axis=0)
            mm.append(np.stack([blocks(H, np.min), blocks(H, np.max)], -1).reshape(-1, 2))
            err.append(blocks(d, np.max).reshape(-1))
        return np.concatenate(mm).astype("<f4"), np.concatenate(err).astype("<f4")

    def write_lod_tables(self):
        hm = self.td.m_Heightmap
        ix = (self.game.index or {}).get("terrain") if getattr(self.game, "index", None) else None
        if not hasattr(self, "_mm_at") and ix and ix["path_id"] == self.obj.path_id:
            buf = self.game.raw[ASSETS]                  # indexed: the stored offsets, checked against what was read
            for k, vals in (("minmax", hm.m_MinMaxPatchHeights), ("error", hm.m_PrecomputedError)):
                at, n = ix[k]
                arr = np.asarray(vals, dtype="<f4")
                assert n == len(arr) and bytes(buf[at - 4:at + min(64, arr.nbytes)]) == \
                    struct.pack("<i", n) + arr.tobytes()[:64], f"terrain {k} table not where the index says"
            self._mm_at, self._err_at = tuple(ix["minmax"]), tuple(ix["error"])
        if not hasattr(self, "_mm_at"):
            self._mm_at = self._locate_floats(hm.m_MinMaxPatchHeights)
            self._err_at = self._locate_floats(hm.m_PrecomputedError)
        mm, err = self.lod_tables()
        buf = self.game.raw[ASSETS]
        assert mm.size == self._mm_at[1] and err.size == self._err_at[1]
        buf[self._mm_at[0]:self._mm_at[0] + mm.nbytes] = mm.tobytes()
        buf[self._err_at[0]:self._err_at[0] + err.nbytes] = err.tobytes()
        return mm, err


def yaw_quat(deg):
    h = np.radians(deg) / 2
    return np.array([0.0, np.sin(h), 0.0, np.cos(h)])


def quat_mul(a, b):
    """Hamilton product a*b for arrays of (x, y, z, w); either side may be a single quaternion."""
    ax, ay, az, aw = np.moveaxis(np.asarray(a, dtype=np.float64), -1, 0)
    bx, by, bz, bw = np.moveaxis(np.asarray(b, dtype=np.float64), -1, 0)
    return np.stack([aw*bx + ax*bw + ay*bz - az*by, aw*by - ax*bz + ay*bw + az*bx,
                     aw*bz + ax*by - ay*bx + az*bw, aw*bw - ax*bx - ay*by - az*bz], -1)


def yaw_xz(x, z, deg, about):
    """Rotate points about a vertical axis through `about` (x, z); matches yaw_quat."""
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    dx, dz = x - about[0], z - about[1]
    return about[0] + c * dx + s * dz, about[1] - s * dx + c * dz


def turn(game, item, deg):
    """Add a yaw to a transform whose parent is unrotated, by patching its stored rotation."""
    o, t = item
    if t.m_Father:
        assert np.allclose(game.world_matrix(t.m_Father.read())[:3, :3], np.eye(3), atol=1e-4), "parent is rotated or scaled"
    q = t.m_LocalRotation
    old = (q.x, q.y, q.z, q.w)
    at = o.byte_start + 12
    assert np.allclose(struct.unpack_from("<4f", game.raw[SCENE], at), old, atol=1e-4)
    struct.pack_into("<4f", game.raw[SCENE], at, *map(float, quat_mul(yaw_quat(deg), old)))
