# SPDX-License-Identifier: GPL-3.0-or-later
"""Building foundations: the ground the build shapes under placed buildings. One implementation, used by the editor
(compose.compose_heightmap, on its 600 x 600 grid of 1 m) and by the builder (tools/build_level.py, on the game's
1025 x 1025 tile), so that the terrain the editor shows and analyses is the terrain the build writes.

Steps:
  bodies     each building's rigid body from the game files: its structure pieces plus the loose pieces riding on it
             (building_bodies). The editor keeps what foundations need in the base cache (foundations.npz).
  plan       from the level and the composed ground BEFORE foundations (600 grid), decide per building
             (plan): placed (moved, pad on, or uneven ground change under it: gets a foundation), follow (ground
             under it changed by about the same everywhere: it moves up or down with it, terrain kept) or untouched,
             and the footing height of each placed building: the new ground at its centre. Close neighbours (no pad,
             moved or not, foundation cores overlapping) stand on one shared footing, at the highest lift above the
             shipped ground (where each stands) any of them has, so they keep the height differences the shipped
             ground gives them. Computed once, used for every grid.
  apply      shape the ground of any grid (apply): blend towards each placed building's foundation over its footprint
             plus a feathered margin, all of them together: each ground node takes the foundation with the highest
             weight there, so no building's margin covers another building's ground, a padded or moved one's
             included. A building with no foundation of its own (follow, untouched) takes part too, holding the
             ground it stands on as it is. Where two weigh the same (their cores meet), the nearer building keeps it.
               original  the building's own relief comes with it (clipped to 2.5 m when moved)
               surface   a flat pad at the footing height
               conform   the ground follows the building's underside (tools/foundation.py)
               rest      nothing is shaped here. The ground stays the level's own (with the pads of
                         compose step 4, made from the level's ground), and each building is set on it without a
                         lift (rest_seat)

The foundations are always shaped on the game tile (the editor keeps a copy of the original tile in the base
cache); the editor samples the result at its 1 m cell centres (compose.compose_heightmap), so it shows and analyses
the heights the build writes. The build compares the two (stats.json "parity").
"""
import functools, json, os, sys, threading
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

paths.tools_on_path()
from ss import yaw_quat, quat_mul, yaw_xz          # noqa: E402
from scrap import rot_rows                          # noqa: E402

FOUNDATIONS = ("original", "surface", "conform", "rest")
REST = "rest"                 # the building rests on the level's own ground (rest_seat)
UNSET = "original"            # a level that stores no foundation is built as "original": what every level was given
#                               before new levels were given "rest" (compose.NEW_LEVEL_FOUNDATION). Never change
#                               it: such a level must build as it did.
TERRAIN_TOL = 0.02          # m: ground change below this counts as unchanged
FOLLOW_PTP = 0.5            # m: ground change under a building with less spread than this: it follows the ground
ORIGINAL_FEATHER = (2.0, 9.0)
MOVED_RELIEF_CLIP = 2.5
SURFACE_SINK = 0.08         # tools/build_level.py POUR_DEFAULTS structures
CONFORM_CLEAR, CONFORM_MAX_SLOPE = 0.03, 40.0
PAD_DEFAULTS = dict(enabled=False, margin=2.0, feather=6.0, height=None)
# The step limit on the ground foundations hold (limit_steps). The editor's own choice, not a rule of the game.
STEP_LIMIT_DEG = 45.0       # the steepest step left between neighbouring samples of that ground, where it can be met
STEP_KEEP_CELLS = 2 ** 0.5  # samples within this many grid cells of a piece's box are kept as shaped: every sample of
                            # every grid cell a piece's box touches, so the ground under the pieces does not change
STEP_SNAP = 1e-9            # m: a change below this is no change
CACHE = "foundations.npz"
CACHE_VERSION = 2
GROUP_CORE = 0.99           # blend weight of a foundation's core: neighbours whose cores overlap share one footing
# The footing rule, recorded with each build (server.build_info): a build made under an older rule is out of date.
#   1  each placed building's footing from the ground at its own centre; overlapping foundations in placement order
#   2  close neighbours share one footing (footing_groups); unmoved buildings' foundations by weight, not by order
#   3  every foundation by weight, a padded or moved building's too, and buildings without a foundation of their own
#      hold their ground against them: no margin lowers or raises the ground a neighbour stands on; where two cores
#      meet, the nearer building keeps the ground. Moved buildings without a pad share footings as well, measured from
#      the shipped ground where they stand (issues #12, #43)
#   4  the distance from a ground sample to a building is taken over all its pieces (piece_distance; before, over the
#      16 nearest piece centres, which missed long pieces and left single samples far above or below their
#      neighbours); and with "original" the ground a foundation holds outside the pieces is eased to the editor's step
#      limit (limit_steps, STEP_LIMIT_DEG)
#   5  the experimental foundation "rest" (REST, rest_seat). "original", "surface" and "conform" give the same ground
#      and the same building heights as under rule 4
#   6  with "rest", each placed crane gets a pad under its foot (compose.apply_crane_pads). "original", "surface" and
#      "conform" give the same ground and heights as under rule 4, and "rest" without a placed crane as under rule 5
#   7  with "rest", the base's plateau and its blend are laid before the pads (buildings' and cranes'), so a pad in
#      the blend is level; a pad changes nothing on the plateau itself and takes full effect from 2 m outside it
#      (compose.REST_BASE_GUARD), and the map's relief finer than the 1 m grid is taken out under pads
#      (compose.pad_hold). "original", "surface" and "conform" give the same ground and heights as under rule 4;
#      "rest" with no pad within reach of the base's blend, on generated terrain away from it, as under rule 6
FOOTING_RULE = 7
# The scrap rule, recorded with each build in the same way (built_from.json scrap_rule; records without one are rule 1).
# A build made under an older rule stays installable; the Install window shows a note (server.build_info).
#   1  loose scrap poured and kept on its record boxes (editor 1.1.0 and earlier)
#   2  the loose templates in tools/shapes.py LOOSE take their true box, and the scrap kept in place follows the
#      supporters found on those boxes (apply_shapes sup_geo)
#   3  poured pieces rest on the ground actually under them (tools/pour.py ground_floor: corners and exact cells, no
#      half-cell growth, no highest-of-nine ground); safes, relics and puzzle terminals on the ground are seated into
#      it (no part of the underside above the ground, at most build_level.SINK_MAX of the height, puzzle terminals
#      SEAT_EMBED_MAX); all 20 safe
#      records take the safe templates' true box (tools/shapes.py rule_halves); riders set loose (of an unplaced or
#      bare building) take their true box like other loose scrap; a single poured piece on bare ground sinks until no
#      part of its underside is above the ground, at most build_level.PIECE_SINK_MAX of its height. Issue #46.
#   4  the pieces the build moves (poured, travelling riders, poured safes) come to rest by their visual mesh: as
#      rigid bodies (tools/physics.py, the level setting "physics", default on), then lowered onto what is under them
#      (tools/settle.py); loose pieces kept in place next to them come down too where what held them up moved away;
#      a poured relic is lowered onto what is under it after them. Issue #23.
# A change to what builds pour or keep (tools/shapes.py ACTIVE, the pour in tools/build_level.py) raises it.
SCRAP_RULE = 4


def sstep(a, b, v):
    t = np.clip((v - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def angdiff(a, b):
    return ((a - b + 540.0) % 360.0) - 180.0


def bilinear(A, ox, oz, c, x, z):
    """Sample grid A (node (j, i) at x = ox + i c, z = oz + j c) at world positions, clamped to the grid."""
    n = A.shape[0]
    fx = np.clip((np.asarray(x, np.float64) - ox) / c, 0, n - 1.001); fz = np.clip((np.asarray(z, np.float64) - oz) / c, 0, n - 1.001)
    i, j = np.floor(fx).astype(int), np.floor(fz).astype(int); u, v = fx - i, fz - j
    return A[j, i]*(1-u)*(1-v) + A[j, i+1]*u*(1-v) + A[j+1, i]*(1-u)*v + A[j+1, i+1]*u*v


class Place:
    """Level placement of one object: rotate by dyaw about the original position, then move to the new one."""
    def __init__(self, bo, p):
        self.ox, self.oz = float(bo["x"]), float(bo["z"])
        self.nx, self.nz = float(p.get("x", bo["x"])), float(p.get("z", bo["z"]))
        self.yaw = float(p.get("yaw", bo["yaw"]))
        self.dyaw = angdiff(self.yaw, float(bo["yaw"]))
        self.moved = abs(self.nx - self.ox) > 1e-3 or abs(self.nz - self.oz) > 1e-3 or abs(self.dyaw) > 1e-3
        self.R = rot_rows(yaw_quat(self.dyaw)[None])[0]

    def xz(self, x, z):
        rx, rz = yaw_xz(np.asarray(x, float), np.asarray(z, float), self.dyaw, (self.ox, self.oz))
        return rx + self.nx - self.ox, rz + self.nz - self.oz

    def inv_xz(self, x, z):
        return yaw_xz(np.asarray(x, float) - self.nx + self.ox, np.asarray(z, float) - self.nz + self.oz, -self.dyaw, (self.ox, self.oz))

    def q(self, rot):
        q = quat_mul(yaw_quat(self.dyaw), rot)
        return q / np.linalg.norm(q, axis=-1, keepdims=True)


# ---------------------------------------------------------------- bodies (from the game files)

def building_bodies(g, H0, ox, oz, tcell):
    """Buildings as rigid bodies, from the baked world in the game files (Game g) and the original tile heights H0.
    Returns a dict of per-piece arrays over all baked pieces and the building id per body.

    Every piece is on its record box here: piv0 (record pos), half_rec (record half), tmpl (record template), and
    e0, bottom0, top0, g0, sup, root from that box. Riders, structures and the foundations cache (Bodies) stay on
    the record box. pos0 and half start as copies of piv0 and half_rec; apply_shapes turns them into the box the
    build's geometry uses (tools/shapes.py) and sets e0, bottom0, top0 and g0 to match, keeping the record-box ones
    as e0_rec, bottom0_rec, top0_rec and g0_rec."""
    import struct
    import pour as P
    from ss import ASSETS
    from scrap import supporters
    from baked_layers import BakedLayers
    abuf = g.raw[ASSETS]

    def find_asset(name):
        o = g.named(name) if getattr(g, "index", None) else None      # indexed build: from the game file index
        if o is not None:
            return o
        key = struct.pack("<i", len(name)) + name.encode()
        hits = [o for o in g.files[ASSETS].objects.values() if o.type.name == "MonoBehaviour"
                and bytes(abuf[o.byte_start + 28:o.byte_start + 32 + len(name)]) == key]
        assert len(hits) == 1, f"{name}: {len(hits)} matches"
        return hits[0]
    bw_obj = find_asset("BakedWorld_ScrapCanyon_250k_Safes")
    bl = BakedLayers(g, bw_obj)
    lay = np.concatenate([np.full(L.count, li) for li, L in enumerate(bl.layers)])
    idx = np.concatenate([np.arange(L.count) for L in bl.layers])
    keys = np.concatenate([L.rec["key"] for L in bl.layers]).astype(np.int64)
    piv0 = np.concatenate([L.rec["pos"] for L in bl.layers]).astype(np.float64)
    rot0 = np.concatenate([L.rec["rot"] for L in bl.layers]).astype(np.float64)
    half_rec = np.concatenate([L.rec["half"] for L in bl.layers]).astype(np.float64)
    tmpl = np.concatenate([L.rec["tmpl"] for L in bl.layers]).astype(np.int64)
    pos0, half = piv0, half_rec                          # the record box (names as below)
    R0 = rot_rows(rot0)
    n_all = len(pos0)
    struct_body = np.full(n_all, -1)
    bodies = []                                          # building id per body
    for li, L in enumerate(bl.layers):
        gid = L.groups(); size = np.bincount(gid)
        sel = np.flatnonzero(lay == li)
        linked = size[gid] > 1
        ids, inv = np.unique(gid[linked], return_inverse=True)
        struct_body[sel[linked]] = len(bodies) + inv
        for k in range(len(ids)):
            bodies.append(f"building:L{li + 1}:{int(keys[sel[linked][inv == k]].min())}")
    in_struct = struct_body >= 0
    e0 = np.einsum("nij,nj->ni", np.abs(R0), half)
    bottom0, top0 = pos0[:, 1] - e0[:, 1], pos0[:, 1] + e0[:, 1]
    g0 = bilinear(H0, ox, oz, tcell, pos0[:, 0], pos0[:, 2])
    on_ground = (bottom0 - g0) < 0.5
    sup = supporters(pos0, bottom0, top0, np.hypot(e0[:, 0], e0[:, 2]), stop=on_ground | in_struct)
    root = np.where(sup >= 0, sup, np.arange(n_all))
    for _ in range(60):
        nxt = root[root]
        if np.array_equal(nxt, root): break
        root = nxt
    return dict(abuf=abuf, find_asset=find_asset, bw_obj=bw_obj, sup=sup, bl=bl, lay=lay, idx=idx, keys=keys, rot0=rot0, R0=R0, struct_body=struct_body,
                bodies=bodies, in_struct=in_struct, root=root,
                piv0=piv0, half_rec=half_rec, tmpl=tmpl, e0_rec=e0, bottom0_rec=bottom0, top0_rec=top0, g0_rec=g0,
                pos0=piv0.copy(), half=half_rec.copy(), cl=np.zeros_like(piv0), e0=e0.copy(), bottom0=bottom0.copy(),
                top0=top0.copy(), g0=g0.copy())


def apply_shapes(bd, shapes, use, H0, ox, oz, tcell):
    """Set the geometry box of each piece (tools/shapes.py): pos0 (box centre), half, cl (c_local, piece frame) and
    e0, bottom0, top0, g0 from that box. use (bool per piece): pieces that take the shape table; the others keep
    their record box (cl 0). Record pos and half (piv0, half_rec) and the record-box values (*_rec, sup, root) are
    left as they are. sup_geo: the piece each one rests on, found as sup is but on these boxes (what the build's
    support checks see, build_level.unsupported). With the identity table every value equals its record-box one
    exactly (sup_geo equals sup)."""
    from scrap import supporters
    pos0, half, cl = shapes.box(bd["tmpl"], bd["piv0"], bd["R0"], bd["half_rec"], use)
    e0 = np.einsum("nij,nj->ni", np.abs(bd["R0"]), half)
    bottom0, top0 = pos0[:, 1] - e0[:, 1], pos0[:, 1] + e0[:, 1]
    g0 = bilinear(H0, ox, oz, tcell, pos0[:, 0], pos0[:, 2])
    sup_geo = supporters(pos0, bottom0, top0, np.hypot(e0[:, 0], e0[:, 2]), stop=((bottom0 - g0) < 0.5) | (bd["struct_body"] >= 0))
    bd.update(pos0=pos0, half=half, cl=cl, e0=e0, bottom0=bottom0, top0=top0, g0=g0, sup_geo=sup_geo)
    return bd


def add_riders(bd, budget_mask):
    """Loose pieces carried by a building (resting on it, or inside its footprint): rider_body per piece. On the
    record boxes (piv0, half_rec), whatever apply_shapes did."""
    import pour as P
    pos0, R0, half, struct_body = bd["piv0"], bd["R0"], bd["half_rec"], bd["struct_body"]
    bottom0, top0, root, in_struct = bd["bottom0_rec"], bd["top0_rec"], bd["root"], bd["in_struct"]
    rider_body = np.where(budget_mask & in_struct[root], struct_body[root], -1)
    rc = 0.5
    for b in range(len(bd["bodies"])):                   # riders inside a building's own footprint
        m = struct_body == b
        lo_xz = pos0[m][:, [0, 2]].min(0) - 7; hi_xz = pos0[m][:, [0, 2]].max(0) + 7
        nx_, nz_ = int((hi_xz[0] - lo_xz[0]) / rc) + 1, int((hi_xz[1] - lo_xz[1]) / rc) + 1
        LO = np.full((nz_, nx_), P.BIG); HI = np.full((nz_, nx_), -P.BIG)
        P.rasterise_boxes(pos0[m], R0[m], half[m], lo_xz[0], lo_xz[1], rc, LO, HI, 0.0)
        cand = np.flatnonzero(budget_mask & (rider_body < 0) & (pos0[:, 0] > lo_xz[0]) & (pos0[:, 0] < hi_xz[0])
                              & (pos0[:, 2] > lo_xz[1]) & (pos0[:, 2] < hi_xz[1]))
        ci = ((pos0[cand, 0] - lo_xz[0]) / rc).astype(int); cj = ((pos0[cand, 2] - lo_xz[1]) / rc).astype(int)
        hit = (HI[cj, ci] > -P.BIG) & (bottom0[cand] <= HI[cj, ci] + 0.3) & (top0[cand] >= LO[cj, ci])
        rider_body[cand[hit]] = b
    bd["rider_body"] = rider_body
    bd["riders"] = rider_body >= 0
    bd["body"] = np.where(bd["riders"], rider_body, struct_body)
    return bd


class Bodies:
    """What foundations need of each building: its pieces (structure and riders) with positions, rotations, sizes,
    horizontal reach and whether a structure piece is in the bottom row, the structure's centre and the original
    ground height there (tile heights)."""
    def __init__(self, ids, piece_body, piece_struct, pos, rot, half, bottom_row, c_old, h0c, tile, tile_geo):
        self.ids = list(ids)
        self.index = {b: k for k, b in enumerate(self.ids)}
        self.nb = len(self.ids)
        self.piece_body, self.piece_struct = np.asarray(piece_body, np.int64), np.asarray(piece_struct, bool)
        self.pos, self.rot, self.half = np.asarray(pos, np.float64), np.asarray(rot, np.float64), np.asarray(half, np.float64)
        self.R = rot_rows(self.rot)
        self.reach = np.hypot(*np.einsum("nij,nj->ni", np.abs(self.R), self.half)[:, [0, 2]].T)
        self.bottom_row = np.asarray(bottom_row, bool)
        self.c_old, self.h0c = np.asarray(c_old, np.float64), np.asarray(h0c, np.float64)
        self.tile = np.asarray(tile, np.float64)                 # original game tile heights (1025 x 1025)
        self.tile_geo = tuple(float(v) for v in tile_geo)         # (x origin, z origin, sample spacing)
        self.body_sel = [np.flatnonzero(self.piece_body == b) for b in range(self.nb)]
        self.struct_sel = [s[self.piece_struct[s]] for s in self.body_sel]

    @classmethod
    def from_build(cls, bd, H0, ox, oz, tcell):
        """From building_bodies + add_riders (the builder's own arrays, game tile heights H0). On the record boxes
        (piv0, half_rec): the building's centre c_old and its pieces do not depend on the shape table."""
        import foundation as FD
        body, struct_body = bd["body"], bd["struct_body"]
        sel = np.flatnonzero(body >= 0)
        sp = np.flatnonzero(struct_body >= 0)
        lo0, hi0 = FD.corner_gaps(bd["piv0"][sp], bd["R0"][sp], bd["half_rec"][sp], H0, ox, oz, tcell)
        bottom = np.zeros(len(body), bool)
        bottom[sp] = (lo0 <= 0.1) & (hi0 > 0)
        nb = len(bd["bodies"])
        c_old = np.stack([bd["piv0"][struct_body == b].mean(0) for b in range(nb)])
        h0c = bilinear(H0, ox, oz, tcell, c_old[:, 0], c_old[:, 2])
        return cls(bd["bodies"], body[sel], struct_body[sel] >= 0, bd["piv0"][sel], bd["rot0"][sel], bd["half_rec"][sel],
                   bottom[sel], c_old, h0c, H0, (ox, oz, tcell))

    def save(self, path):
        tmp = Path(path).with_suffix(f".{os.getpid()}.tmp.npz")   # unique per process: builds may run side by side
        np.savez_compressed(tmp, version=np.int64(CACHE_VERSION), ids=np.array(self.ids), piece_body=self.piece_body,
                            piece_struct=self.piece_struct, pos=self.pos, rot=self.rot, half=self.half,
                            bottom_row=self.bottom_row, c_old=self.c_old, h0c=self.h0c, tile=self.tile, tile_geo=np.array(self.tile_geo))
        paths.replace_retry(tmp, path)

    @classmethod
    def load(cls, path):
        with np.load(path, allow_pickle=False) as z:
            if int(z["version"]) != CACHE_VERSION:
                raise ValueError("old foundations cache")
            return cls([str(s) for s in z["ids"]], z["piece_body"], z["piece_struct"], z["pos"], z["rot"], z["half"],
                       z["bottom_row"], z["c_old"], z["h0c"], z["tile"], z["tile_geo"])

    def to_json(self):
        """For the browser mirror (static/js/foundations.js): per building, the pieces' x, z, reach and structure flag."""
        out = []
        for b in range(self.nb):
            s = self.body_sel[b]
            out.append({"id": self.ids[b], "c": [round(float(self.c_old[b, 0]), 5), round(float(self.c_old[b, 2]), 5)],
                        "h0c": round(float(self.h0c[b]), 5),
                        "x": [round(float(v), 4) for v in self.pos[s, 0]], "z": [round(float(v), 4) for v in self.pos[s, 2]],
                        "r": [round(float(v), 4) for v in self.reach[s]], "s": [int(v) for v in self.piece_struct[s]]})
        return out


_lock = threading.Lock()


def make_cache(base_dir, log=print):
    """Read the pristine game files once and keep the building bodies in the base cache."""
    import compose
    from ss import Game
    src, data = paths.pristine_dir(), paths.game_data_dir()
    log(f"foundations: reading building bodies from {paths.display(src)}")
    g = Game(data.as_posix(), src.as_posix())
    core = g.core()
    H0 = core.world_heights().astype(np.float64)
    ox, oz, tcell = float(core.origin[0]), float(core.origin[2]), float(core.scale[0])
    bd = building_bodies(g, H0, ox, oz, tcell)
    base = compose.load_base(base_dir)
    safe_keys = [int(o["key"]) for o in base.meta["objects"] if o["kind"] == "safe"]
    budget_mask = (bd["lay"] == 0) & ~bd["in_struct"] & ~np.isin(bd["keys"], safe_keys)
    add_riders(bd, budget_mask)
    B = Bodies.from_build(bd, H0, ox, oz, tcell)
    B.save(Path(base_dir) / CACHE)
    return B


@functools.lru_cache(maxsize=2)
def _load(path, mtime):
    return Bodies.load(path)


def bodies(base_dir=None):
    """The building bodies from the base cache, made on first use."""
    d = Path(base_dir) if base_dir else paths.base_dir()
    p = d / CACHE
    with _lock:
        if p.exists():
            try:
                return _load(str(p), p.stat().st_mtime)
            except Exception:                           # damaged or an old format: make it again
                pass
        make_cache(d)
        return _load(str(p), p.stat().st_mtime)


# ---------------------------------------------------------------- plan (once, on the editor grid)

class Plan:
    pass


def plan(doc, pre, base, B):
    """Which buildings get a foundation, and their footing heights. pre: the composed 600 x 600 ground before
    foundations (float64; cells within 1 mm of the original must already equal it)."""
    objs = doc.get("objects") or {}
    mode = ((doc.get("settings") or {}).get("foundation")) or UNSET
    pl = Plan()
    pl.mode = mode
    pl.place = [Place(base.objects[i], objs.get(i) or base.objects[i]) for i in B.ids]
    pl.pads = [{**PAD_DEFAULTS, **((objs.get(i) or {}).get("pad") or {})} for i in B.ids]
    nb = B.nb
    pl.placed = np.zeros(nb, bool); pl.follow = np.zeros(nb, bool); pl.follow_dy = np.zeros(nb); pl.footing = np.zeros(nb)
    ox, oz = base.x0 + 0.5, base.z0 + 0.5
    xs, zs = base.xc, base.zc
    D = pre - base.H0
    changed = np.abs(D) > TERRAIN_TOL
    pl.unplaced = np.array([isinstance(objs.get(i), dict) and objs[i].get("unplaced") is True for i in B.ids], bool)
    for b in range(nb):
        p = pl.place[b]
        if pl.unplaced[b]:                               # left out of the game: no foundation, its ground as composed
            continue
        if p.moved or pl.pads[b]["enabled"]:
            pl.placed[b] = True; continue
        s = B.body_sel[b]
        lo = B.pos[s][:, [0, 2]].min(0) - 3; hi = B.pos[s][:, [0, 2]].max(0) + 3
        i0, i1 = np.searchsorted(xs, [lo[0], hi[0]]); j0, j1 = np.searchsorted(zs, [lo[1], hi[1]])
        win = (slice(max(j0 - 1, 0), j1 + 1), slice(max(i0 - 1, 0), i1 + 1))
        if not changed[win].any():
            continue
        if np.ptp(D[win]) <= FOLLOW_PTP:
            pl.follow[b] = True
            pl.follow_dy[b] = float(np.median(bilinear(D, ox, oz, 1.0, B.pos[s, 0], B.pos[s, 2])))
        else:
            pl.placed[b] = True
    for b in np.flatnonzero(pl.placed):
        cnx, cnz = pl.place[b].xz(B.c_old[b, 0], B.c_old[b, 2])
        pl.footing[b] = float(bilinear(pre, ox, oz, 1.0, cnx, cnz))
    pl.groups = footing_groups(pl, B, base) if mode not in ("conform", REST) else []    # rest: each on its own ground
    for grp in pl.groups:                                # one footing: the group's highest lift, shipped differences kept
        ref = {b: shipped_ground(pl, B, b) for b in grp}
        lift = max(pl.footing[b] - ref[b] for b in grp)
        for b in grp:
            pl.footing[b] = float(ref[b] + lift)
    pl.order = sorted(np.flatnonzero(pl.placed), key=lambda b: pl.place[b].moved)    # moved ones last (shaping_order)
    return pl


def shipped_ground(pl, B, b):
    """The shipped ground height at building b's centre where the level puts it: B.h0c for one in its place, the
    original tile there for a moved one (bilinear, as compose samples it). A footing group's lift is measured from it."""
    p = pl.place[b]
    if not p.moved:
        return float(B.h0c[b])
    cnx, cnz = p.xz(B.c_old[b, 0], B.c_old[b, 2])
    tox, toz, tc = B.tile_geo
    return float(bilinear(B.tile, tox, toz, tc, cnx, cnz))


def footing_groups(pl, B, base):
    """Close neighbours that share one footing: placed buildings without a pad, moved or not, whose foundation cores
    (full blend weight, within about 2 m of their pieces) overlap on the editor grid, joined transitively. Lists of
    2 or more body indices, each sorted, in order of their first building. (A padded building stands on its pad, at
    the pad's height: it keeps its own footing. Before footing rule 3 moved buildings kept theirs as well.)"""
    mode = pl.mode
    xs, zs, ox, oz = base.xc, base.zc, base.x0 + 0.5, base.z0 + 0.5
    cover = {}
    for b in np.flatnonzero(pl.placed):
        if pl.pads[b]["enabled"]:
            continue
        hit = cached_footprint(B, b, *shape_of(B, b, mode, pl.pads[b]), base.H0, xs, zs, ox, oz, 1.0, base.H0.shape, p=pl.place[b], mode=mode)
        if hit is None:
            continue
        j0, j1, i0, i1, w, _, _ = hit
        jj, ii = np.nonzero(w > GROUP_CORE)
        cover[int(b)] = set(((jj + j0) * 100000 + (ii + i0)).tolist())
    parent = {b: b for b in cover}

    def root(b):
        while parent[b] != b:
            parent[b] = parent[parent[b]]
            b = parent[b]
        return b
    ks = sorted(cover)
    for x in range(len(ks)):
        for y in range(x + 1, len(ks)):
            if not cover[ks[x]].isdisjoint(cover[ks[y]]):
                parent[root(ks[y])] = root(ks[x])
    groups = {}
    for b in ks:
        groups.setdefault(root(b), []).append(b)
    return [g for g in groups.values() if len(g) > 1]


# ---------------------------------------------------------------- apply (any grid)

SHAPE_CACHE = 1200              # footprints kept, and with each its under-the-pieces mask (cached_under); they
                                # depend on the placement only, not on the terrain
_shapes, _shape_lock = {}, threading.Lock()


def shape_of(B, b, mode, pad):
    """The pieces a building's foundation is shaped around and its blend distances (full weight to f0, none from f1)."""
    if mode == "surface":
        f0 = float(pad["margin"])
        return B.struct_sel[b], f0, f0 + float(pad["feather"])
    return B.body_sel[b], ORIGINAL_FEATHER[0], ORIGINAL_FEATHER[1]


def cached_footprint(B, b, s, f0, f1, H0, xs, zs, ox, oz, c, shape, p, mode):
    """footprint, kept: the same placement on the same grid gives the same shape."""
    key = (id(B), id(H0), b, mode, p.nx, p.nz, p.yaw, f0, f1, ox, oz, c, shape)
    with _shape_lock:
        hit = _shapes.get(key)
    if hit is None:
        hit = footprint(B, b, s, p, mode, f0, f1, H0, xs, zs, ox, oz, c)
        with _shape_lock:
            _shapes[key] = hit
            while len(_shapes) > SHAPE_CACHE:
                _shapes.pop(next(iter(_shapes)))
    return hit


NEAREST = 16                    # piece centres looked up per point before the pieces with a longer reach are added


def piece_distance(mx, mz, reach, x, z):
    """Distance from each point (x, z) to the nearest piece's edge: the smallest, over ALL the pieces, of the distance
    to a piece's centre (mx, mz) less that piece's reach. Negative inside a piece's circle.
    The NEAREST centres of each point come from a tree. A piece that is not among them is at least as far as the
    last of them (dist_k), so its edge is no nearer than dist_k less its reach: it can only give a smaller distance
    than the one found (d) if its reach is over dist_k - d. Those pieces are then tried, longest reach first, at the
    points where that holds, so the result is the smallest over every piece. (Up to footing rule 3 only the 16 nearest
    centres counted: a long piece further off was missed at some points and not at their neighbours, and the blend
    weight jumped between them.)"""
    from scipy.spatial import cKDTree
    mx, mz, reach = np.asarray(mx, np.float64), np.asarray(mz, np.float64), np.asarray(reach, np.float64)
    x, z = np.asarray(x, np.float64), np.asarray(z, np.float64)
    n = len(mx)
    k = min(NEAREST, n)
    dist, near = cKDTree(np.stack([mx, mz], 1)).query(np.stack([x, z], 1), k=k)
    if k == 1:
        dist, near = dist[:, None], near[:, None]
    d = (dist - reach[near]).min(1)
    if n > k:
        far = dist[:, -1]
        order = np.argsort(-reach, kind="stable")
        for a in range(0, n, 32):
            blk = order[a:a + 32]
            m = np.flatnonzero(far - d < reach[blk[0]])      # points a piece with this reach (or less) could still win
            if not len(m):
                break
            d[m] = np.minimum(d[m], (np.hypot(x[m, None] - mx[blk], z[m, None] - mz[blk]) - reach[blk]).min(1))
    return d


def footprint(B, b, s, p, mode, f0, f1, H0, xs, zs, ox, oz, c):
    """Blend weight and relief of one building's foundation on a grid window: (j0, j1, i0, i1, w, relief, d) or None.
    d: each node's distance to the nearest piece's edge (its centre less its reach; negative inside), which w is made
    from and apply breaks ties by."""
    mx, mz = p.xz(B.pos[s, 0], B.pos[s, 2])
    reach = B.reach[s]
    padr = float(reach.max()) + f1 + 1
    i0, i1 = np.searchsorted(xs, [mx.min() - padr, mx.max() + padr]); j0, j1 = np.searchsorted(zs, [mz.min() - padr, mz.max() + padr])
    if i0 >= i1 or j0 >= j1:
        return None
    sx, sz = np.meshgrid(xs[i0:i1], zs[j0:j1])
    d = piece_distance(mx, mz, reach, sx.ravel(), sz.ravel()).reshape(sx.shape)
    w = 1 - sstep(f0, f1, d)
    if mode == "surface":
        relief = 0.0
    else:
        qx, qz = p.inv_xz(sx, sz)
        relief = bilinear(H0, ox, oz, c, qx, qz) - B.h0c[b]
        if p.moved:                                      # a moved building brings its relief, clipped
            relief = np.clip(relief, -MOVED_RELIEF_CLIP, MOVED_RELIEF_CLIP)
    return (j0, j1, i0, i1, w, relief, d)


def cached_under(B, b, s, hit, xs, zs, ox, oz, c, shape, p, mode):
    """under_pieces for a building's footprint window (hit, from cached_footprint), kept the same way."""
    key = ("under", id(B), b, mode, p.nx, p.nz, p.yaw, len(s), ox, oz, c, shape)
    with _shape_lock:
        got = _shapes.get(key)
    if got is None:
        j0, j1, i0, i1, _, _, d = hit
        got = np.zeros(d.shape, bool)
        near = d <= STEP_KEEP_CELLS * c                  # a piece's box lies inside its reach circle
        sx, sz = np.meshgrid(xs[i0:i1], zs[j0:j1])
        got[near] = under_pieces(B, s, p, sx[near], sz[near], STEP_KEEP_CELLS * c)
        with _shape_lock:
            _shapes[key] = got
            while len(_shapes) > SHAPE_CACHE:
                _shapes.pop(next(iter(_shapes)))
    return got


def under_pieces(B, s, p, x, z, margin=0.0):
    """Per point (x, z): it lies under one of the pieces s (placement p), or within margin of one. Under a piece: inside
    the outline of its box seen from above (the box's three half axes laid flat span it: a point is inside when,
    across each axis, it is no further out than the three together reach), which lies inside the box's extent along
    x and z. With a margin the outline is grown by it along each of those directions, so the answer errs on the side
    of "under"."""
    x, z = np.asarray(x, np.float64), np.asarray(z, np.float64)
    out = np.zeros(len(x), bool)
    if not len(x) or not len(s):
        return out
    mx, mz = p.xz(B.pos[s, 0], B.pos[s, 2])
    G = rot_rows(p.q(B.rot[s]))[:, [0, 2], :] * B.half[s][:, None, :]        # (pieces, x and z, the three half axes)
    ext = np.abs(G).sum(2)
    from scipy.spatial import cKDTree
    pairs = cKDTree(np.stack([x, z], 1)).query_ball_point(np.stack([mx, mz], 1), np.hypot(ext[:, 0], ext[:, 1]) + margin)
    k = np.concatenate([np.full(len(q), i) for i, q in enumerate(pairs)]).astype(int)   # piece and point of each pair
    q = np.concatenate([np.asarray(q, int) for q in pairs])
    dx, dz = x[q] - mx[k], z[q] - mz[k]
    ok = (np.abs(dx) <= ext[k, 0] + margin) & (np.abs(dz) <= ext[k, 1] + margin)
    ln = np.hypot(G[:, 0], G[:, 1])                      # (pieces, 3): each half axis's length seen from above
    for a in range(3):
        nx, nz = -G[:, 1, a], G[:, 0, a]                 # across axis a (not unit: every term carries its length)
        lim = np.abs(nx[:, None] * G[:, 0] + nz[:, None] * G[:, 1]).sum(1) + margin * ln[:, a]
        ok &= (np.abs(dx * nx[k] + dz * nz[k]) <= lim[k]) | (ln[k, a] < 1e-9)
    out[q[ok]] = True
    return out


def limit_steps(H, free, c, deg=None):
    """The editor's step limit (the editor's own choice, not a rule of the game): change the nodes of H marked free,
    in place, so that the steps between neighbouring nodes are no steeper than deg degrees (default STEP_LIMIT_DEG)
    wherever the nodes that are not free allow it: at most tan(deg) c between neighbours along x or z, and that
    times the square root of 2 between diagonal ones. No node that is not free is changed.

    Per connected patch of free nodes that has a step over the limit (other patches are left as they are):
      1. the band the fixed nodes round the patch allow: U, the lowest over them of "its height plus the limit times
         the way to it through free nodes", and Lo, the highest of "its height less that".
      2. where they cross (Lo above U) the fixed nodes on either side are too far apart in height for the limit to
         be met between them. Those nodes take an even slope instead, each the mean of its neighbours weighted by
         nearness (one linear solve), and count as fixed from here on (U and Lo are made again with them).
      3. every other free node is brought inside the band, and then takes the mean of two surfaces that keep the
         limit by construction: the highest one nowhere above those heights and the lowest one nowhere below them.
         A wall on its own becomes a slope centred on it, half as steep as the limit, that reaches the wall's
         height (at 45 degrees) to each side; ground within the limit already, further off, stays as it is.
    So: between two free nodes outside the even slopes of step 2 no step is over the limit; between such a node and a
    fixed one neither, unless the even slope or the fixed nodes next to it leave no room (the band is then closed to
    its middle). A node moved by less than STEP_SNAP keeps its exact height, so applying the limit again changes
    nothing. Returns {"limit_deg", "changed", "max_change_m", "even_slope" (the nodes of step 2), "over_limit" (the
    free nodes left with a step over the limit to any neighbour)}."""
    from scipy import ndimage, sparse
    from scipy.sparse.csgraph import dijkstra
    deg = STEP_LIMIT_DEG if deg is None else float(deg)
    L = float(np.tan(np.radians(deg))) * c
    stats = {"limit_deg": deg, "changed": 0, "max_change_m": 0.0, "even_slope": 0, "over_limit": 0}
    free = np.asarray(free, bool)
    if not free.any():
        return stats
    nj, ni = H.shape
    half = ((0, 1, 1.0), (1, 0, 1.0), (1, 1, 2 ** 0.5), (1, -1, 2 ** 0.5))       # each pair of neighbours once

    def pair(dj, di):                                    # slices of a node and of its neighbour (dj, di) away
        return ((slice(0, nj - dj), slice(max(-di, 0), ni - max(di, 0))), (slice(dj, nj), slice(max(di, 0), ni + min(di, 0))))

    def over(A):                                         # per node: it is free and has a step over the limit
        bad = np.zeros(A.shape, bool)
        for dj, di, wt in half:
            a, b = pair(dj, di)
            o = (np.abs(A[a] - A[b]) > L * wt + STEP_SNAP) & (free[a] | free[b])
            bad[a] |= o & free[a]; bad[b] |= o & free[b]
        return bad
    bad = over(H)
    if not bad.any():
        return stats
    lab, _ = ndimage.label(free, structure=np.ones((3, 3)))
    act = np.isin(lab, np.unique(lab[bad]))              # whole patches: what one node becomes depends on its patch
    n = int(act.sum())
    num = np.full(H.shape, -1); num[act] = np.arange(n)
    h = H[act]
    rows, cols, wts = [], [], []
    for dj, di, wt in half:                              # the patch's own steps, both ways
        a, b = pair(dj, di)
        m = act[a] & act[b]
        ra, rb = num[a][m], num[b][m]
        rows += [ra, rb]; cols += [rb, ra]; wts += [np.full(len(ra), L * wt)] * 2
    rows, cols, wts = np.concatenate(rows), np.concatenate(cols), np.concatenate(wts)
    # The patch as a graph, made once: its steps, and a start node (n) with an edge to every node, whose weights
    # each search sets. FAR stands for "no edge": anything found that far away counts as not reached.
    FAR = 1e15
    graph = sparse.csr_matrix((np.concatenate([wts, np.zeros(n)]), (np.concatenate([rows, np.full(n, n)]),
                                                                   np.concatenate([cols, np.arange(n)]))), shape=(n + 1, n + 1))
    graph.sort_indices()                                     # row n: one entry per node, in node order (the last n)
    g_rows = np.repeat(np.arange(n), np.diff(graph.indptr[:n + 1])); g_cols = graph.indices[:len(g_rows)]

    def lowest(v):
        """Per node the smallest of v at any node plus the limit times the way from it, through the patch."""
        ok = np.isfinite(v)
        if not ok.any():
            return np.full(n, np.inf)
        shift = float(v[ok].min()) - 1.0                 # the start node's edges: all weights at least 1
        graph.data[-n:] = np.where(ok, np.where(ok, v, 0) - shift, FAR)
        d = dijkstra(graph, directed=True, indices=n)[:n]
        return np.where(d < FAR / 2, d + shift, np.inf)
    U0, Lo0 = np.full(n, np.inf), np.full(n, -np.inf)    # what the fixed neighbours allow next to them
    fsum, fcnd = np.zeros(n), np.zeros(n)                # the fixed neighbours' heights and number, weighted by nearness
    Hp = np.pad(H, 1, constant_values=0.0); fixed = np.pad(~free, 1, constant_values=False)
    jj, ii = np.nonzero(act)
    for dj in (-1, 0, 1):
        for di in (-1, 0, 1):
            if dj or di:
                f = fixed[jj + 1 + dj, ii + 1 + di]; v = Hp[jj + 1 + dj, ii + 1 + di]; wt = 2 ** 0.5 if dj and di else 1.0
                U0 = np.where(f, np.minimum(U0, v + L * wt), U0); Lo0 = np.where(f, np.maximum(Lo0, v - L * wt), Lo0)
                fsum += f * v / wt; fcnd += f / wt
    U, Lo = lowest(U0), -lowest(-Lo0)
    even = np.isfinite(U) & np.isfinite(Lo) & (Lo > U + STEP_SNAP)
    r = np.zeros(n)
    if even.any():
        from scipy.sparse.linalg import spsolve
        ne = int(even.sum())
        k = np.cumsum(even) - 1
        near = L / wts
        inner, edge = even[rows] & even[cols], even[rows] & ~even[cols]
        diag = fcnd + np.bincount(rows[even[rows]], near[even[rows]], n)
        rhs = fsum + np.bincount(rows[edge], near[edge] * ((U + Lo) / 2)[cols[edge]], n)   # free neighbours: mid band
        A = sparse.csc_matrix((np.concatenate([diag[even], -near[inner]]), (np.concatenate([np.arange(ne), k[rows[inner]]]),
                                                                           np.concatenate([np.arange(ne), k[cols[inner]]]))), shape=(ne, ne))
        r[even] = np.atleast_1d(spsolve(A, rhs[even]))
        e = ~even[rows] & even[cols]                     # an even slope bounds its neighbours as a fixed node does
        np.minimum.at(U0, rows[e], r[cols[e]] + wts[e]); np.maximum.at(Lo0, rows[e], r[cols[e]] - wts[e])
        U0[even], Lo0[even] = np.inf, -np.inf
        graph.data[:len(g_rows)][even[g_rows] | even[g_cols]] = FAR      # no way through an even slope
        U, Lo = lowest(U0), -lowest(-Lo0)
    band = np.isfinite(U) & np.isfinite(Lo) & ~even
    mid = np.where(band, (np.where(band, U, 0) + np.where(band, Lo, 0)) / 2, 0)
    g = np.where(band, np.clip(h, np.minimum(Lo, mid), np.maximum(U, mid)), h)
    top, bottom = lowest(np.where(even, np.inf, g)), -lowest(np.where(even, np.inf, -g))
    r = np.where(even, r, (np.where(even, 0, top) + np.where(even, 0, bottom)) / 2)
    r = np.where(np.abs(r - h) <= STEP_SNAP, h, r)
    H[act] = r
    stats.update(changed=int((r != h).sum()), max_change_m=float(np.abs(r - h).max()), even_slope=int(even.sum()),
                 over_limit=int(over(H).sum()))
    return stats


def apply(H, ox, oz, c, H0, pl, B, keep=None, ease=True):
    """Shape the foundations into H in place (grid nodes at x = ox + i c, z = oz + j c; H0: the original heights on
    the same grid). Returns a dict: conform_shift per body, rotated structure (Rb) and bottom row per body (conform),
    and stats.
    original, surface: every placed building's foundation together: each grid node is blended towards the foundation
    with the highest weight there, so a building's feathered margin never covers another building's own core (before
    footing rule 3, padded and moved buildings were shaped one by one after the others, and their margins could
    lower or raise the ground a neighbour stood on). The buildings with no foundation of their own (keepers) take
    part with the same footprint, their target the ground as it is: where one wins, the node keeps its height. Where
    cores meet (both at full weight), the node goes to the building whose pieces are nearer, so each keeps the ground
    under its own pieces; close neighbours that share a footing (footing_groups) have the same target there anyway.
    original only: last, the editor's step limit (limit_steps, the editor's own choice) on the ground the placed
    buildings' foundations hold, except within STEP_KEEP_CELLS cells of a piece's box (under_pieces; any building's
    piece): the relief a building brings may leave walls between its pieces and the edge of its ground and where two
    buildings' grounds meet, and those are eased to STEP_LIMIT_DEG where the ground under the pieces and the ground
    no foundation holds allow. Ground under pieces, ground a building without a foundation keeps, and ground no
    foundation holds are not changed by it, nor the nodes marked in keep (a bool grid like H; compose gives the
    base's plateau). out["step_limit"]: its figures; out["eased"], out["under"]: the nodes it may move and the ones
    kept for the pieces; out["held"]: every node some building has. ease=False leaves the limit out (ease_held
    does it afterwards; compose keeps the ground between the two for its measure of how far it follows a brush). surface: a flat pad with the margin and feather the level gives
    it, left as the level asks.
    rest: nothing is shaped: H is left as it is, to the bit, and no node is held.
    conform: each building's vertical shift is decided by the first grid the plan is applied to (the editor grid, in
    compose_heightmap) and reused on any other grid, so both agree."""
    n = H.shape[0]
    xs = ox + np.arange(n) * c; zs = oz + np.arange(H.shape[0]) * c
    out = {"conform_shift": np.zeros(B.nb), "Rb": {}, "bottom": {}, "conform_stats": []}
    mode = pl.mode
    if mode == "conform":
        return apply_conform(H, ox, oz, c, pl, B, out)
    if mode == REST:                                     # nothing is shaped and nothing is held: H stays as it is
        out["held"] = np.zeros(H.shape, bool)
        return out
    own_w, own_t, own_d = np.zeros_like(H), np.zeros_like(H), np.full_like(H, np.inf)
    own_p = np.zeros(H.shape, bool)                      # the node goes to a placed building's foundation
    under = np.zeros(H.shape, bool)                      # the node is under a piece of a building, or next to one
    for b in shaping_order(pl) + keepers(pl):
        hit = cached_footprint(B, b, *shape_of(B, b, mode, pl.pads[b]), H0, xs, zs, ox, oz, c, H.shape, p=pl.place[b], mode=mode)
        if hit is None:
            continue
        j0, j1, i0, i1, w, relief, d = hit
        if mode == "original":
            under[j0:j1, i0:i1] |= cached_under(B, b, B.body_sel[b], hit, xs, zs, ox, oz, c, H.shape, p=pl.place[b], mode=mode)
        wm, dm = own_w[j0:j1, i0:i1], own_d[j0:j1, i0:i1]
        win = (w > wm) | ((w == wm) & (d < dm))
        target = pl.footing[b] + relief if pl.placed[b] else H[j0:j1, i0:i1]
        own_t[j0:j1, i0:i1] = np.where(win, target, own_t[j0:j1, i0:i1])
        own_w[j0:j1, i0:i1] = np.where(win, w, wm)
        own_d[j0:j1, i0:i1] = np.where(win, d, dm)
        own_p[j0:j1, i0:i1] = np.where(win, bool(pl.placed[b]), own_p[j0:j1, i0:i1])
    H += (own_t - H) * own_w
    out["held"] = own_w > 0                              # some building's foundation (or a keeper) has the node
    if mode == "original":
        out["under"] = under
        out["eased"] = own_p & out["held"] & ~under      # held by a placed building's foundation, not under a piece
        if keep is not None:
            out["eased"] &= ~np.asarray(keep, bool)
    if ease:
        ease_held(H, c, out)
    return out


def ease_held(H, c, out):
    """The step limit on the ground apply shaped (out: what apply returned for H): limit_steps on out["eased"], its
    figures in out["step_limit"]. Nothing for the foundations that are not eased (surface, conform)."""
    if "eased" in out:
        out["step_limit"] = limit_steps(H, out["eased"], c)
    return out


def rest_seat(pl, B, b, s=None):
    """Where the foundation "rest" puts the pieces s of building b (default: its structure pieces): (positions,
    rotations as quaternions). The building is turned and moved as the level places it, and set at the height that
    puts its ground reference on its footing, with no lift and no sinking after that:
      ground reference  the shipped ground at the centre of its structure pieces (B.h0c[b])
      footing           the level's ground at that centre where the building now stands (pl.footing[b]: the ground
                        before foundations, so with a pad on, the pad's height there)
    So every piece keeps the height above or below the footing that it had above or below the ground reference: a
    piece set 2 m into the reference is 2 m into a level pad. The reference is one point. Where the shipped ground
    under a building was not level, its pieces stood on or in ground at other heights than the reference, and on a
    level pad those hang above it or sit deeper by that difference. The build (tools/build_level.py) seats placed
    buildings this way under "rest" and checks its result against this function."""
    s = B.struct_sel[b] if s is None else s
    p = pl.place[b]
    a_old = np.array([B.c_old[b, 0], B.h0c[b], B.c_old[b, 2]])
    cnx, cnz = p.xz(B.c_old[b, 0], B.c_old[b, 2])
    return np.array([cnx, pl.footing[b], cnz]) + (B.pos[s] - a_old) @ p.R.T, p.q(B.rot[s])


def shaping_order(pl):
    """The placed buildings in the order apply weighs their foundations: unmoved ones without a pad, then padded and
    moved ones (pl.order: moved last). An earlier one keeps a node on a tie of both weight and distance."""
    first = [b for b in pl.order if not (pl.place[b].moved or pl.pads[b]["enabled"])]
    return first + [b for b in pl.order if pl.place[b].moved or pl.pads[b]["enabled"]]


def keepers(pl):
    """The buildings with no foundation of their own that are in the game (follow, untouched), which apply weighs
    after the placed ones, each holding the ground it stands on. Only when some building is placed: with none,
    nothing is shaped."""
    if not pl.placed.any():
        return []
    return np.flatnonzero(~pl.placed & ~pl.unplaced).tolist()


def shaped_over(H0, ox, oz, c, pl, B, b, x, z):
    """The other buildings whose foundation (or, for one without a foundation of its own, whose ground) holds the
    ground at the points (x, z), building b's pieces, instead of b's own: apply takes at each place the foundation
    with the highest weight there, the nearest building's on a tie. [(body, weight)]: each such building with its
    largest weight at the points it holds, the largest first. Grid nodes at x = ox + i c, z = oz + j c; H0: the
    original heights on that grid. (original and surface; conform shapes each building's own ground.)"""
    if pl.mode in ("conform", REST):
        return []
    n = H0.shape[0]
    xs = ox + np.arange(n) * c; zs = oz + np.arange(H0.shape[0]) * c
    x, z = np.asarray(x, float), np.asarray(z, float)
    best_w, best_d, best_k = np.zeros(len(x)), np.full(len(x), np.inf), np.full(len(x), -1)
    for k in shaping_order(pl) + keepers(pl):
        hit = cached_footprint(B, k, *shape_of(B, k, pl.mode, pl.pads[k]), H0, xs, zs, ox, oz, c, H0.shape, p=pl.place[k], mode=pl.mode)
        if hit is None:
            continue
        j0, j1, i0, i1, w, _, d = hit
        fx, fz = (x - ox) / c - i0, (z - oz) / c - j0
        inside = (fx >= 0) & (fx <= w.shape[1] - 1.001) & (fz >= 0) & (fz <= w.shape[0] - 1.001)
        if not inside.any():
            continue
        fi, fj = np.floor(fx[inside]).astype(int), np.floor(fz[inside]).astype(int)
        u, v = fx[inside] - fi, fz[inside] - fj
        wk, dk = np.zeros(len(x)), np.full(len(x), np.inf)
        wk[inside] = w[fj, fi]*(1-u)*(1-v) + w[fj, fi+1]*u*(1-v) + w[fj+1, fi]*(1-u)*v + w[fj+1, fi+1]*u*v
        dk[inside] = d[fj, fi]*(1-u)*(1-v) + d[fj, fi+1]*u*(1-v) + d[fj+1, fi]*(1-u)*v + d[fj+1, fi+1]*u*v
        win = ((wk > best_w) | ((wk == best_w) & (dk < best_d))) & (wk > 0)
        best_w, best_d, best_k = np.where(win, wk, best_w), np.where(win, dk, best_d), np.where(win, k, best_k)
    out = {}
    for k, w_ in zip(best_k.tolist(), best_w.tolist()):
        if k >= 0 and k != b:
            out[k] = max(out.get(k, 0.0), w_)
    return sorted(out.items(), key=lambda t: -t[1])


def apply_conform(H, ox, oz, c, pl, B, out):
    import foundation as FD
    given = getattr(pl, "conform_shift", None)
    for b in pl.order:
        p, pad = pl.place[b], pl.pads[b]
        s = B.struct_sel[b]
        a_old = np.array([B.c_old[b, 0], B.h0c[b], B.c_old[b, 2]])
        cnx, cnz = p.xz(B.c_old[b, 0], B.c_old[b, 2])
        pb = np.array([cnx, pl.footing[b], cnz]) + (B.pos[s] - a_old) @ p.R.T
        Rb = rot_rows(p.q(B.rot[s])); out["Rb"][b] = Rb
        bm = B.bottom_row[s].copy()
        low = (pb[:, None, :] + np.einsum("nij,nkj->nki", Rb, FD.SG8[None] * B.half[s][:, None, :]))[..., 1].min(1)
        if not bm.any():                                 # nothing touched the ground: its lowest pieces are the bottom row
            bm = low <= low.min() + 0.1
        out["bottom"][b] = bm
        if given is not None:                            # decided on the editor grid (the first apply of this plan)
            dy = float(given[b])
        else:
            dy = float(np.median(bilinear(H, ox, oz, c, pb[bm, 0], pb[bm, 2]) - low[bm]))
        out["conform_shift"][b] = dy
        pb[:, 1] += dy
        out["conform_stats"].append(FD.conform_building(H, ox, oz, c, pb, Rb, B.half[s], bm, sink=SURFACE_SINK,
                                                        clear=CONFORM_CLEAR, max_slope_deg=CONFORM_MAX_SLOPE,
                                                        margin=float(pad["margin"]), feather=float(pad["feather"])))
    if len(pl.order):
        for b in pl.order:
            p = pl.place[b]; s = B.struct_sel[b]
            a_old = np.array([B.c_old[b, 0], B.h0c[b], B.c_old[b, 2]])
            cnx, cnz = p.xz(B.c_old[b, 0], B.c_old[b, 2])
            pb = np.array([cnx, pl.footing[b] + out["conform_shift"][b], cnz]) + (B.pos[s] - a_old) @ p.R.T
            FD.clamp_under(H, ox, oz, c, pb, out["Rb"][b], B.half[s], out["bottom"][b], sink=SURFACE_SINK - 0.011, clear=CONFORM_CLEAR)
        if given is None:
            pl.conform_shift = out["conform_shift"].copy()
        cs = out["conform_stats"]
        out["stats"] = pl.stats = {"max_step_m": float(max(x["max_step_m"] for x in cs)), "max_slope_deg": float(max(x["max_slope_deg"] for x in cs)),
                        "max_cut_m": float(max(x["cut_m"] for x in cs)), "sample_spacing_m": c}
    return out
