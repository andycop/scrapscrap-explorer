# SPDX-License-Identifier: GPL-3.0-or-later
"""Compose a level's final heightmap. This module is the source of truth; editor/static/js/compose.js mirrors it
for live preview and must be kept in step with it.

Grid: 600 x 600 cells of 1 m over the gameplay tile, row-major [z][x], cell (j, i) centred at
x = x0 + i + 0.5, z = z0 + j + 0.5 (x0, z0 from the base cache meta.json, see paths.py). Heights are world metres.

Composition order (compose_heightmap):
  1. terrain:  the original heights, or generated terrain blended into the original towards the tile edge
  2. sculpt:   + the sculpt delta layer (sculpt.f32)
  3. roads:    each road spline in order grades the ground along it to a smooth profile with a grade limit
  4. pads:     each building with an enabled pad flattens its footprint (plus margin, feathered); then, with the
               foundation "rest" only, each placed crane gets a pad under its foot (crane_places)
  5. base:     the base plateau is always restored from the original and feathered into the result, where the level
               puts the base (level.json "base", see base_place): the shipped plateau's ground carried there, + lift;
               the blend is as wide as the base data has it, or as the level sets it (base "feather", base_outer)
     With the foundation "rest" only, 5 comes before 4: the pads are made on the ground with the base's
     blend in it and stay level there; the plateau itself (inside its inner radius) still wins (REST_BASE_GUARD)
  6. clamp to the range the terrain can store
  7. foundations: the ground the build shapes under placed buildings (editor/foundations.py, shared with the build;
     with "original" it ends with the editor's step limit on the ground they hold outside the pieces; with the
     "rest" nothing is shaped: the ground stays as steps 1 to 6 made it),
     shaped on the game tile and read back at the cell centres: the result is the ground the build writes

Notes for the builder: the game tile has 1025 x 1025 samples. To keep the tile seams exact, apply the change rather
than the absolute heights: tile = original_tile + upsample(composed - original_600); see to_tile_heights().

Usage as a library:
    from compose import load_base, load_level, compose_heightmap
    base = load_base(); level, sculpt, pour = load_level("levels/mylevel")
    H = compose_heightmap(level, sculpt=sculpt, base=base)
"""
import functools, json, math, sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402
N = 600

TERRAIN_DEFAULTS = dict(mode="original", seed=1, mean=-24.0, broad=7.5, rolling=2.0, detail=0.5, micro=0.08,
                        ridge=1.8, edge_keep=40.0, edge_blend=100.0)
# dominant wavelength in metres of each noise octave of the generated terrain
OCTAVES = (("broad", 270.0), ("rolling", 115.0), ("detail", 48.0), ("micro", 12.0), ("ridge", 170.0))
# What generated terrain does with the shipped map's own fine relief (the ground's detail finer than the 1 m grid:
# old cliff edges and road cuts): "smooth" takes it out wherever generated terrain has any weight, "keep" leaves it
# (faint ridges and spikes along old cliff lines; terrain rule 1). Absent means "smooth".
OLD_RELIEF = ("smooth", "keep")
# Which pieces a pour draws (level pour.pieces): "local" (absent): a re-poured cell keeps the pieces that started in
# it first, the rest come from nearby on the original map (scrap stays what it was where it was); "mix": every poured
# slot draws evenly from all the pieces being poured (on a cleared map, the whole shipped mix), in an order set by
# pour.seed (absent: 1), so a pile shows the typical mix wherever it is and terrain edits never reshuffle it.
POUR_PIECES = ("local", "mix")


def pour_pieces(level):
    """(pieces mode, seed) of a level's pour."""
    p = (level or {}).get("pour") or {}
    mode = p.get("pieces") if p.get("pieces") in POUR_PIECES else POUR_PIECES[0]
    seed = p.get("seed", 1)
    return mode, int(seed) if isinstance(seed, (int, float)) and not isinstance(seed, bool) else 1
RELIEF_FADE_M = 10.0          # how far in from where generated terrain starts the fine relief fades out
ROAD_DEFAULTS = dict(width=6.0, falloff=6.0, max_grade=12.0, smooth=8.0)
PAD_DEFAULTS = dict(enabled=False, margin=2.0, feather=6.0, height=None)


def sstep(a, b, v):
    t = np.clip((np.asarray(v, dtype=np.float64) - a) / max(b - a, 1e-9), 0.0, 1.0)
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------- base data

class Base:
    def __init__(self, base_dir=None):
        self.dir = Path(base_dir) if base_dir else paths.base_dir()
        self.meta = json.loads((self.dir / "meta.json").read_text(encoding="utf-8"))
        g = self.meta["grid"]
        assert g["nx"] == N and g["nz"] == N and g["cell"] == 1.0
        self.x0, self.z0 = float(g["x0"]), float(g["z0"])
        self.H0 = self.grid("height.f32").astype(np.float64)
        self.objects = {o["id"]: o for o in self.meta["objects"]}
        self.xc = self.x0 + np.arange(N) + 0.5
        self.zc = self.z0 + np.arange(N) + 0.5

    def grid(self, name):
        return np.fromfile(self.dir / name, dtype="<f4").reshape(N, N)

    @functools.cached_property
    def shapes(self):
        """The shape table of this base data (shapes.npz, tools/shapes.py), or None for base data of an older format
        (builds then keep every piece's record box; the next start exports the base data again)."""
        paths.tools_on_path()
        import shapes as SH
        return SH.ShapeTable.load(self.dir)


@functools.lru_cache(maxsize=2)
def load_base(base_dir=None):
    return Base(base_dir)


def bilinear(A, x0, z0, x, z):
    """Sample a cell-centred grid at world positions."""
    fx = np.clip(np.asarray(x, dtype=np.float64) - x0 - 0.5, 0, N - 1.001)
    fz = np.clip(np.asarray(z, dtype=np.float64) - z0 - 0.5, 0, N - 1.001)
    i, j = np.floor(fx).astype(int), np.floor(fz).astype(int)
    u, v = fx - i, fz - j
    return A[j, i] * (1 - u) * (1 - v) + A[j, i + 1] * u * (1 - v) + A[j + 1, i] * (1 - u) * v + A[j + 1, i + 1] * u * v


# ---------------------------------------------------------------- where the level puts the base (level.json "base")
# level.json "base": {"x", "z", "lift", "feather"}, optional. x, z: the world position of the base's centre (the
# Level/Base transform); lift: how far the base and its ground are raised (+) or lowered (-) from the shipped height
# (default 0). Absent, or equal to the shipped position (each value within BASE_SAME_M) with lift 0: the base is where
# the game ships it, and the level builds exactly as a level without the field. No rotation.
# feather (optional): the width in metres of the band round the base's plateau over which its ground blends into the
# level's (from the plateau's inner radius outwards). Absent, or the base data's own width (plateau_outer -
# plateau_inner, 18 m): as before, to the bit. BASE_FEATHER_RANGE is the editor's own choice.
BASE_SAME_M = 1e-6
BASE_NOT_NUMBERS = "The base position must be numbers: x and z in metres, and lift in metres (or left out)."
BASE_FEATHER_RANGE = (2.0, 40.0)
BASE_FEATHER_BAD = (f"The base's Feather must be a number from {BASE_FEATHER_RANGE[0]:g} to {BASE_FEATHER_RANGE[1]:g} m "
                    "(the editor's own limits).")


class BasePlace:
    """A level's base: centre x, z; offset dx, dz from the shipped centre (exactly 0 when within BASE_SAME_M); lift;
    moved (dx or dz not 0), changed (moved or lifted); feather (the level's own width of the blend round the plateau,
    None when the level has none or it is the base data's own); stored (the level keeps a "base" field)."""
    __slots__ = ("x", "z", "dx", "dz", "lift", "moved", "lifted", "changed", "feather", "stored")

    def __init__(self, x, z, dx, dz, lift, feather=None):
        self.x, self.z, self.dx, self.dz, self.lift = x, z, dx, dz, lift
        self.moved = dx != 0.0 or dz != 0.0
        self.lifted = lift != 0.0
        self.changed = self.moved or self.lifted
        self.feather = feather
        self.stored = self.changed or feather is not None

    def delta(self):
        """The world offset (x, y, z) that takes the shipped base to this one."""
        return (self.dx, self.lift, self.dz)

    def doc(self):
        """The level.json value (None: the shipped base with its own blend, the field is left out)."""
        if not self.stored:
            return None
        d = {"x": self.x, "z": self.z, "lift": self.lift}
        if self.feather is not None:
            d["feather"] = self.feather
        return d


def base_place(level, base):
    """Where a level puts the base (a BasePlace). Raises ValueError(BASE_NOT_NUMBERS) when the field is not an object
    of finite numbers (x and z default to the shipped centre, lift to 0), ValueError(BASE_FEATHER_BAD) for a feather
    that is not a number."""
    s = base.meta["base"]
    sx, sz = s["x"], s["z"]
    v = (level or {}).get("base") if isinstance(level, dict) else None
    if v is None:
        return BasePlace(sx, sz, 0.0, 0.0, 0.0)
    if not isinstance(v, dict):
        raise ValueError(BASE_NOT_NUMBERS)

    def num(k, default):
        a = v.get(k)
        if a is None:
            return default
        if isinstance(a, bool) or not isinstance(a, (int, float)) or not math.isfinite(a):
            raise ValueError(BASE_NOT_NUMBERS)
        return float(a)
    x, z, lift = num("x", sx), num("z", sz), num("lift", 0.0)
    dx, dz = x - sx, z - sz
    if abs(dx) <= BASE_SAME_M:
        x, dx = sx, 0.0
    if abs(dz) <= BASE_SAME_M:
        z, dz = sz, 0.0
    if abs(lift) <= BASE_SAME_M:
        lift = 0.0
    f = v.get("feather")
    if f is not None:
        if isinstance(f, bool) or not isinstance(f, (int, float)) or not math.isfinite(f):
            raise ValueError(BASE_FEATHER_BAD)
        f = float(f)
        if abs(f - (float(s["plateau_outer"]) - float(s["plateau_inner"]))) <= BASE_SAME_M:
            f = None
    return BasePlace(x, z, dx, dz, lift, f)


def base_outer(base, bp):
    """The outer radius of the blend round the base's plateau for a level's base: the base data's (plateau_outer), or
    the plateau's inner radius plus the level's own feather."""
    b = base.meta["base"]
    return b["plateau_outer"] if bp is None or bp.feather is None else float(b["plateau_inner"]) + bp.feather


def base_limits(base):
    """What the base data allows for a level's base: footprint_r (the inner plateau's radius: the base's structure and
    the flat ground under it, which must stay on the 600 m height map), x_range and z_range (the allowed centre),
    lift_range (the inner plateau's shipped ground + lift must stay within what the game's height field stores, 1 cm
    inside as compose clamps) and spawn_offset (the player's start, meta spawn, from the centre)."""
    lim = getattr(base, "_base_limits", None)
    if lim is None:
        b = base.meta["base"]
        R = float(b["plateau_inner"])
        X, Z = np.meshgrid(base.xc, base.zc)
        h = base.H0[np.hypot(X - b["x"], Z - b["z"]) <= R]
        lo, hi = base.meta.get("height_storable", [-140.0, 559.0])
        sp = base.meta.get("spawn") or {}
        lim = dict(footprint_r=R, x_range=[base.x0 + R, base.x0 + N - R], z_range=[base.z0 + R, base.z0 + N - R],
                   lift_range=[float(lo + 0.01 - h.min()), float(hi - 0.01 - h.max())],
                   storable=[float(lo), float(hi)],
                   spawn_offset={"x": float(sp.get("x", b["x"]) - b["x"]), "z": float(sp.get("z", b["z"]) - b["z"])})
        base._base_limits = lim
    return lim


def base_problem(level, base):
    """Why a level's base cannot be built, in plain words, or None: not numbers; too close to the edge of the height
    map (base_limits footprint_r); raised or lowered beyond what the height data stores; a feather outside
    BASE_FEATHER_RANGE."""
    try:
        bp = base_place(level, base)
    except ValueError as e:
        return str(e)
    if bp.feather is not None and not (BASE_FEATHER_RANGE[0] <= bp.feather <= BASE_FEATHER_RANGE[1]):
        return BASE_FEATHER_BAD
    if not bp.changed:
        return None
    L = base_limits(base)
    (xl, xh), (zl, zh), (ll, lh) = L["x_range"], L["z_range"], L["lift_range"]
    if not (xl <= bp.x <= xh and zl <= bp.z <= zh):
        return (f"The base is too close to the edge of the map: everything within {L['footprint_r']:g} m of its centre "
                f"must stand on the map's ground. Keep its centre between x {xl:.1f} and {xh:.1f}, and z {zl:.1f} and {zh:.1f}.")
    if not (ll <= bp.lift <= lh):
        lo, hi = L["storable"]
        return (f"The base cannot be raised or lowered that far: the game can only store ground from {lo:.1f} m to "
                f"{hi:.1f} m high. Keep its lift between {ll:.1f} and {lh:.1f} m.")
    return None


def plateau_ground(base, bp, X, Z):
    """The base plateau's ground for a level's base at the 600 cell centres X, Z: the shipped ground, carried by the
    base's offset (bilinear; cell-exact for whole metres) and raised by its lift."""
    G = base.H0 if not bp.moved else bilinear(base.H0, base.x0, base.z0, X - bp.dx, Z - bp.dz)
    return G + bp.lift if bp.lifted else G


# ---------------------------------------------------------------- 1. terrain

def terrain_params(level):
    t = level.get("terrain") or {}
    p = dict(TERRAIN_DEFAULTS)
    p.update({k: v for k, v in t.items() if k in TERRAIN_DEFAULTS})
    p["old_relief"] = t.get("old_relief") if t.get("old_relief") in OLD_RELIEF else OLD_RELIEF[0]
    return p


def noise(seed, octave, wavelength):
    """Band-limited noise with unit standard deviation and the given dominant wavelength in metres.
    Each octave has its own random stream, so changing one amplitude never reshuffles the others."""
    rng = np.random.default_rng([int(seed) & 0x7FFFFFFF, octave])
    f = np.fft.fftfreq(N, d=1.0)
    k = np.hypot(*np.meshgrid(f, f))
    k0 = 1.0 / wavelength
    spec = np.exp(-0.5 * ((k - k0) / (0.5 * k0)) ** 2)
    field = np.fft.ifft2(np.fft.fft2(rng.standard_normal((N, N))) * spec).real
    return field / field.std()


@functools.lru_cache(maxsize=64)
def _octave(seed, octave, wavelength):
    a = noise(seed, octave, wavelength)
    a.setflags(write=False)
    return a


def edge_distance(base):
    """Per 600 cell, the distance in from the tile edge, measured on a rounded square (superellipse, p = 4) so the
    corners blend softly."""
    X, Z = np.meshgrid(base.xc, base.zc)
    half = N / 2
    u = np.abs(X - (base.x0 + half)) / half; v = np.abs(Z - (base.z0 + half)) / half
    return half * (1 - (u ** 4 + v ** 4) ** 0.25)


def generated_weight(p, base):
    """Where generated terrain replaces the original (1) or blends into it towards the tile edge (0 at the edge)."""
    return sstep(p["edge_keep"], p["edge_keep"] + p["edge_blend"], edge_distance(base))


def generated_terrain(params, base):
    """Stage 1: original heights, or generated hills blended into the original towards the tile edge."""
    p = dict(TERRAIN_DEFAULTS); p.update(params or {})
    if p["mode"] != "generated":
        return base.H0.copy()
    oc = {name: _octave(int(p["seed"]), k, wl) for k, (name, wl) in enumerate(OCTAVES)}
    broad = oc["broad"]
    hills = p["broad"] * broad + p["rolling"] * oc["rolling"] + p["detail"] * oc["detail"] + p["micro"] * oc["micro"]
    hills = hills + p["ridge"] * np.abs(oc["ridge"]) * sstep(-0.2, 1.0, broad)   # ridges on the high ground only
    G = p["mean"] + hills
    w = generated_weight(p, base)
    return base.H0 + (G - base.H0) * w


# ---------------------------------------------------------------- 3. roads

def catmull(p0, p1, p2, p3, t):
    t2, t3 = t * t, t * t * t
    return 0.5 * (2 * p1 + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)


def road_samples(points):
    """Uniform Catmull-Rom through the control points, sampled about every metre. Returns (n, 2) x, z."""
    P = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    n = len(P)
    out = []
    for k in range(n - 1):
        p0, p1, p2, p3 = P[max(k - 1, 0)], P[k], P[k + 1], P[min(k + 2, n - 1)]
        m = max(1, int(np.ceil(np.hypot(*(p2 - p1)))))
        for i in range(m):
            out.append(catmull(p0, p1, p2, p3, i / m))
    out.append(P[-1])
    return np.array(out)


def road_profile(S, H, base, max_grade, smooth):
    """Arc length, ground under the centreline and the graded profile along the samples S.

    The ground is smoothed along the road (gaussian, sigma = smooth metres), then limited to max_grade percent:
    the mean of the largest grade-limited curve below it and the smallest one above it, which is itself
    grade-limited and stays between the two."""
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(S, axis=0).T))])
    h = bilinear(H, base.x0, base.z0, S[:, 0], S[:, 1])
    g = max(float(max_grade), 0.1) / 100.0
    sig = max(float(smooth), 0.5)
    n = len(s)
    hs = np.empty(n); up = np.empty(n); lo = np.empty(n)
    for a in range(0, n, 512):                  # in blocks to bound memory on long roads
        ds = s[a:a + 512, None] - s[None, :]
        w = np.exp(-0.5 * (ds / sig) ** 2)
        hs[a:a + 512] = (w * h[None, :]).sum(1) / w.sum(1)
    for a in range(0, n, 512):
        ds = np.abs(s[a:a + 512, None] - s[None, :])
        up[a:a + 512] = (hs[None, :] + g * ds).min(1)
        lo[a:a + 512] = (hs[None, :] - g * ds).max(1)
    return s, h, (up + lo) / 2


def apply_road(H, road, base):
    """Grade the ground along one road in place. Returns the samples, arc length, ground and profile."""
    r = dict(ROAD_DEFAULTS); r.update({k: v for k, v in road.items() if k in ROAD_DEFAULTS})
    pts = road.get("points") or []
    if len(pts) < 2:
        return None
    S = road_samples(pts)
    s, h, p = road_profile(S, H, base, r["max_grade"], r["smooth"])
    hw = max(float(r["width"]), 0.5) / 2
    fo = max(float(r["falloff"]), 0.5)
    R = hw + fo + 1
    best = np.full(H.shape, np.inf)
    target = np.zeros(H.shape)
    for k in range(len(S) - 1):
        ax, az = S[k]; bx, bz = S[k + 1]
        i0 = max(0, int(np.floor(min(ax, bx) - R - base.x0))); i1 = min(N - 1, int(np.ceil(max(ax, bx) + R - base.x0)))
        j0 = max(0, int(np.floor(min(az, bz) - R - base.z0))); j1 = min(N - 1, int(np.ceil(max(az, bz) + R - base.z0)))
        if i0 > i1 or j0 > j1:
            continue
        cx = base.xc[i0:i1 + 1][None, :]; cz = base.zc[j0:j1 + 1][:, None]
        ex, ez = bx - ax, bz - az
        L2 = ex * ex + ez * ez
        t = np.clip(((cx - ax) * ex + (cz - az) * ez) / L2, 0, 1) if L2 > 1e-12 else np.zeros((j1 - j0 + 1, i1 - i0 + 1))
        d = np.hypot(cx - (ax + t * ex), cz - (az + t * ez))
        bsub = best[j0:j1 + 1, i0:i1 + 1]; tsub = target[j0:j1 + 1, i0:i1 + 1]
        m = d < bsub
        bsub[m] = d[m]
        tsub[m] = (p[k] + t * (p[k + 1] - p[k]))[m] if np.ndim(t) else p[k]
    hit = best < hw + fo
    w = 1 - sstep(hw, hw + fo, best[hit])
    H[hit] += (target[hit] - H[hit]) * w
    return S, s, h, p


# ---------------------------------------------------------------- unplaced objects (the clean map)

def unplaced(place):
    """True for a level entry that leaves its object out of the game (level.json objects[id].unplaced)."""
    return isinstance(place, dict) and place.get("unplaced") is True


def riders_released(place):
    """True for a building whose rider scrap (loose scrap resting on or in it) is released: loose scrap in the budget
    that follows the pour grid, not carried with the building (level.json objects[id].riders == "released"). An
    unplaced building always releases its riders."""
    return isinstance(place, dict) and (place.get("riders") == "released" or place.get("unplaced") is True)


def sink_all_cliffs(level):
    """True when the level asks for every cliff to go (settings.sink_all_cliffs, a blank map; the builder removes
    them from level2, the name is kept for older level files)."""
    return ((level or {}).get("settings") or {}).get("sink_all_cliffs") is True


# ---------------------------------------------------------------- 4. building pads

def pad_params(place):
    p = dict(PAD_DEFAULTS); p.update((place or {}).get("pad") or {})
    return p


def apply_pad(H, base, x, z, yaw, hx, hz, margin, feather, height=None, fit=None, keep=None):
    """Flatten an oriented rectangle (centre x, z; half extents hx, hz; yaw in degrees, tools/ss.py convention)
    plus margin, feathered over `feather` metres. Height: the given value, else the median ground inside the
    rectangle. Returns the pad height.
    fit: a dict to fill with how far the pad cuts and fills the ground it is made on (pad_fit); the pad itself is
    the same with or without it.
    keep: an N x N grid of how much of the pad each cell takes (1 all of it, 0 none: the ground there stays), or
    None for all of it everywhere (base_yield, the foundation "rest")."""
    margin, feather = max(float(margin), 0.0), max(float(feather), 0.5)
    R = float(np.hypot(hx, hz)) + margin + feather + 1
    i0 = max(0, int(np.floor(x - R - base.x0))); i1 = min(N - 1, int(np.ceil(x + R - base.x0)))
    j0 = max(0, int(np.floor(z - R - base.z0))); j1 = min(N - 1, int(np.ceil(z + R - base.z0)))
    if i0 > i1 or j0 > j1:
        return None
    dx = base.xc[i0:i1 + 1][None, :] - x; dz = base.zc[j0:j1 + 1][:, None] - z
    c, s = np.cos(np.radians(yaw)), np.sin(np.radians(yaw))
    lx = c * dx - s * dz; lz = s * dx + c * dz
    d = np.hypot(np.maximum(np.abs(lx) - hx, 0), np.maximum(np.abs(lz) - hz, 0))
    sub = H[j0:j1 + 1, i0:i1 + 1]
    if height is None:
        inside = d <= 0
        ph = float(np.median(sub[inside])) if inside.any() else float(bilinear(H, base.x0, base.z0, x, z))
    else:
        ph = float(height)
    w = 1 - sstep(margin, margin + feather, d)
    if keep is not None:
        w = w * keep[j0:j1 + 1, i0:i1 + 1]
    before = sub.copy() if fit is not None else None
    sub += (ph - sub) * w
    if fit is not None:
        fit.update(pad_fit(before, sub, ph, d, np.maximum(np.abs(lx) - hx, np.abs(lz) - hz), lx, lz, margin, feather))
    return ph


def pad_fit(before, after, ph, d, ds, lx, lz, margin, feather):
    """How far a pad (height ph) cuts and fills the ground it is made on, from the 1 m cells of its window: before and
    after (the ground before and after this pad), d (distance outside the footprint rectangle, 0 inside), ds (the
    same, negative inside), lx and lz (the cells in the rectangle's own frame). Figures of the editor's ground only.
      footprint   cells inside the rectangle: the ground's lowest and highest height before the pad, the most the pad
                  cuts (ground above it) and fills (ground below it), and the slope in degrees of the plane that
                  fits the ground there best
      edge        the same cut and fill over the outermost 1 m of the pad's level part (the rectangle grown by the
                  margin), where the blend to the ground round it starts
      feather     the steepest slope in degrees between neighbouring cells in the blend band after the pad, and before
    None for a part with no cells."""
    def cutfill(m):
        if not m.any():
            return None
        g = before[m]
        return {"cells": int(m.sum()), "ground_min": float(g.min()), "ground_max": float(g.max()),
                "cut_m": float(max(g.max() - ph, 0.0)), "fill_m": float(max(ph - g.min(), 0.0))}

    def steepest(A, m):
        gz, gx = np.gradient(A) if min(A.shape) > 1 else (np.zeros_like(A), np.zeros_like(A))
        return float(np.degrees(np.arctan(np.hypot(gx, gz)[m].max()))) if m.any() else None
    inside = d <= 0
    dd = np.where(inside, ds, d)
    foot = cutfill(inside)
    if foot is not None and foot["cells"] >= 3:
        A = np.stack([lx[inside], lz[inside], np.ones(foot["cells"])], 1)
        co = np.linalg.lstsq(A, before[inside], rcond=None)[0]
        foot["slope_deg"] = float(np.degrees(np.arctan(np.hypot(co[0], co[1]))))
    band = (d > margin) & (d <= margin + feather)
    return {"pad_height": float(ph), "margin": float(margin), "feather": float(feather), "footprint": foot,
            "edge": cutfill((dd <= margin) & (dd > margin - 1.0)),
            "feather_band": {"max_slope_deg": steepest(after, band), "max_slope_before_deg": steepest(before, band)}}


# ---------------------------------------------------------------- 4b. crane pads (foundation "rest" only)
# The outline of a crane's foot in the crane's own frame (metres from its root; x right, z forward): the base plate
# and the control desk in front of it, the same on the three shipped cranes (docs/game-facts.md F-192, measured by
# evidence/crane_base.py). cx, cz: the outline's centre; hx, hz: its half sizes.
CRANE_FOOT = dict(cx=0.214, cz=1.138, hx=2.805, hz=3.428)
# The pad under a crane's foot with the foundation "rest": level over the outline plus margin, blended
# into the ground round it over feather, at the middle height (median) of the level's ground under the outline. The
# figures are the editor's own choice (a building's pad starts with the same two); a crane has no pad settings.
CRANE_PAD = dict(margin=2.0, feather=6.0)
REST = "rest"                 # the same word as foundations.REST (that module is only loaded for step 7)
# The foundation a new level is given (server.new_document), from the game's map or blank. The editor's own choice. A
# level that stores none is built as "original" (foundations.UNSET), as it always was.
NEW_LEVEL_FOUNDATION = REST
# With "rest" the pads are made after the base's plateau and its blend, so a pad in the blend stays level. The plateau
# itself still wins: a pad changes nothing within the plateau's inner radius, and takes full effect from
# REST_BASE_GUARD metres outside it (smoothly in between, so no step is left at the plateau's edge). A pad whose level
# part reaches nearer the base than that is not level there (pad_checks says so). The editor's own choice.
REST_BASE_GUARD = 2.0
# How much the ground under a pad's level part may vary in the built ground before the build warns (metres), and how
# far inside the level part's edge the build measures: the game tile's samples lie between the 1 m cells, and a sample
# nearer the edge than a cell's diagonal is interpolated towards a cell of the blend.
PAD_LEVEL_TOL = 0.10
PAD_LEVEL_INSET = 1.5


def is_rest(level):
    return ((level or {}).get("settings") or {}).get("foundation") == REST


def base_yield(base, bp):
    """With "rest": per 600 cell, how much of a pad the ground takes (apply_pad keep): 0 on the base's plateau, 1 from
    REST_BASE_GUARD outside its inner radius."""
    r = float(base.meta["base"]["plateau_inner"])
    X, Z = np.meshgrid(base.xc, base.zc)
    return sstep(r, r + REST_BASE_GUARD, np.hypot(X - bp.x, Z - bp.z))


def outline_distance(GX, GZ, x, z, yaw, hx, hz):
    """Distance in metres from the points GX, GZ to the rectangle of a pad (centre x, z; half sizes hx, hz; yaw as
    apply_pad): 0 on its edge, negative inside."""
    dx, dz = GX - x, GZ - z
    c, s = np.cos(np.radians(yaw)), np.sin(np.radians(yaw))
    ax, az = np.abs(c * dx - s * dz) - hx, np.abs(s * dx + c * dz) - hz
    d = np.hypot(np.maximum(ax, 0), np.maximum(az, 0))
    return np.where(d > 0, d, np.maximum(ax, az))


def pad_outlines(level, base):
    """The pads compose makes for a level, in the order it makes them: the buildings' enabled pads, then, with the
    foundation "rest", the placed cranes' (apply_crane_pads). Each a dict: kind ("building" or "crane"), id, name,
    x, z (the rectangle's centre), yaw, hx, hz, margin, feather."""
    out = []
    objs = (level or {}).get("objects") or {}
    for oid, bo in base.objects.items():
        if bo["kind"] != "building":
            continue
        place = objs.get(oid) or {}
        pad = pad_params(place)
        if not pad["enabled"] or unplaced(place):
            continue
        out.append(dict(kind="building", id=oid, name=bo.get("name") or oid, x=float(place.get("x", bo["x"])), z=float(place.get("z", bo["z"])),
                        yaw=float(place.get("yaw", bo["yaw"])), hx=float(bo["hx"]), hz=float(bo["hz"]),
                        margin=max(float(pad["margin"]), 0.0), feather=max(float(pad["feather"]), 0.5)))
    if is_rest(level):
        for oid, x, z, yaw in crane_places(level, base):
            fx, fz = crane_foot(x, z, yaw)
            out.append(dict(kind="crane", id=oid, name=(base.objects.get(oid) or objs.get(oid) or {}).get("name") or oid, x=fx, z=fz, yaw=yaw,
                            hx=CRANE_FOOT["hx"], hz=CRANE_FOOT["hz"], margin=CRANE_PAD["margin"], feather=CRANE_PAD["feather"]))
    return out


def pad_hold(level, base):
    """With "rest": per 600 cell, how much of the ground is a pad's (1 on every pad's level part, 0 where no pad
    reaches; base_yield taken in), for to_tile_heights (flat). None for any other foundation and for no pad."""
    if not is_rest(level):
        return None
    P = pad_outlines(level, base)
    if not P:
        return None
    keep = base_yield(base, base_place(level, base))
    free = np.ones((N, N))
    for p in P:
        R = float(np.hypot(p["hx"], p["hz"])) + p["margin"] + p["feather"] + 1
        i0 = max(0, int(np.floor(p["x"] - R - base.x0))); i1 = min(N - 1, int(np.ceil(p["x"] + R - base.x0)))
        j0 = max(0, int(np.floor(p["z"] - R - base.z0))); j1 = min(N - 1, int(np.ceil(p["z"] + R - base.z0)))
        if i0 > i1 or j0 > j1:
            continue
        GX, GZ = np.meshgrid(base.xc[i0:i1 + 1], base.zc[j0:j1 + 1])
        d = np.maximum(outline_distance(GX, GZ, p["x"], p["z"], p["yaw"], p["hx"], p["hz"]), 0)
        free[j0:j1 + 1, i0:i1 + 1] *= 1 - (1 - sstep(p["margin"], p["margin"] + p["feather"], d)) * keep[j0:j1 + 1, i0:i1 + 1]
    return 1 - free


def pad_checks(level, base, heights, G, gx0, gz0, cell):
    """With "rest": for every pad (pad_outlines; heights: {id: pad height} of the pads that were made), how level the
    ground G is across its level part. G: a ground grid [z][x] with its first sample at gx0, gz0 and `cell` metres
    between samples (the build passes the game tile it writes). Returns a list of dicts in pad order:
      kind, id, name, pad_height
      final_min, final_max, final_range_m   G over the pad's level part (the rectangle grown by the margin), measured
                  PAD_LEVEL_INSET inside its edge; None when no sample lies there
      level       False when final_range_m is over PAD_LEVEL_TOL
      base_m      how far the level part reaches inside the ring round the base where a pad has its full effect
                  (plateau inner radius + REST_BASE_GUARD), 0 when it does not: the base's ground is kept there
      over        the pads made later that reach onto this pad's level part at another height: [{kind, id, name,
                  pad_height}] (the later pad is the level one where two overlap)
    Figures of the editor's ground only."""
    out = []
    if not is_rest(level):
        return out
    bp = base_place(level, base)
    ring = float(base.meta["base"]["plateau_inner"]) + REST_BASE_GUARD
    P = [p for p in pad_outlines(level, base) if p["id"] in heights]
    n = G.shape[0]
    gx, gz = gx0 + np.arange(G.shape[1]) * cell, gz0 + np.arange(n) * cell

    def window(p, reach):
        R = float(np.hypot(p["hx"], p["hz"])) + reach + 2 * cell
        i0, i1 = np.searchsorted(gx, [p["x"] - R, p["x"] + R]); j0, j1 = np.searchsorted(gz, [p["z"] - R, p["z"] + R])
        GX, GZ = np.meshgrid(gx[i0:i1], gz[j0:j1])
        return (slice(j0, j1), slice(i0, i1)), GX, GZ, outline_distance(GX, GZ, p["x"], p["z"], p["yaw"], p["hx"], p["hz"])

    for k, p in enumerate(P):
        sl, GX, GZ, d = window(p, p["margin"])
        m = d <= p["margin"] - PAD_LEVEL_INSET
        e = dict(kind=p["kind"], id=p["id"], name=p["name"], pad_height=float(heights[p["id"]]), final_min=None, final_max=None,
                 final_range_m=None, level=True, base_m=0.0, over=[])
        if m.any():
            g = G[sl][m]
            e.update(final_min=float(g.min()), final_max=float(g.max()), final_range_m=float(g.max() - g.min()))
            e["level"] = e["final_range_m"] <= PAD_LEVEL_TOL
        lv = d <= p["margin"]
        if lv.any():
            e["base_m"] = float(max(ring - np.hypot(GX[lv] - bp.x, GZ[lv] - bp.z).min(), 0.0))
            for q in P[k + 1:]:
                if np.hypot(q["x"] - p["x"], q["z"] - p["z"]) > np.hypot(p["hx"], p["hz"]) + p["margin"] + np.hypot(q["hx"], q["hz"]) + q["margin"] + q["feather"]:
                    continue
                dq = outline_distance(GX[lv], GZ[lv], q["x"], q["z"], q["yaw"], q["hx"], q["hz"])
                if (dq < q["margin"] + q["feather"]).any() and abs(heights[q["id"]] - heights[p["id"]]) > 1e-6:
                    e["over"].append(dict(kind=q["kind"], id=q["id"], name=q["name"], pad_height=float(heights[q["id"]]),
                                          apart_m=float(q["margin"] + q["feather"] - dq.min())))
        out.append(e)
    return out


def pad_warning(e):
    """The build's warning for a pad that is not level in the built ground (an entry of pad_checks), with what the
    level's maker can do about it; None for a level pad."""
    if e["level"]:
        return None
    crane = e["kind"] == "crane"
    under, pad = ("its foot", "pad the editor makes for a crane") if crane else ("it", "building's pad")
    head = f"{e['name']}: the ground under {under} is not level (it varies by {e['final_range_m']:.2f} m across the {pad})"
    why = []
    if e["base_m"] > 0:
        why.append(f"it stands too close to the base, whose own ground is kept: move it about {math.ceil(e['base_m'])} m further from the base")
    over = sorted(e["over"], key=lambda q: -abs(q["pad_height"] - e["pad_height"]))
    for q in over[:2]:                                  # the two that differ most in height; the rest are counted
        other = f"{q['name']}'s pad" if q["kind"] == "building" else f"the pad under {q['name']}"
        fix = f"move the two about {math.ceil(q['apart_m'])} m apart"
        if not crane:
            fix += (f", or set this building's pad height to {q['pad_height']:.2f}" if q["kind"] == "crane"
                    else f", or give both pads the same height ({q['pad_height']:.2f})")
        why.append(f"{other} is laid over it: {fix}")
    if len(over) > 2:
        why.append(f"{len(over) - 2} more pad{'s' if len(over) > 3 else ''} reach onto it as well (stats.json, rest, lists them)")
    if not why:
        why.append("the map's ground under it is finer than the editor's 1 m grid there: move it, or use generated terrain")
    return head + ": " + "; ".join(why)


def crane_places(level, base):
    """The cranes a level puts in the game, as [(id, x, z, yaw)] of the crane's root: the shipped cranes that are not
    unplaced, in the base data's order (where the level says nothing: as shipped), then the cranes the level adds, in
    the level's order (an added crane without a yaw takes its source crane's, as the build does). An added crane
    with no usable place, or an unknown source and no yaw, is left out: the build refuses it."""
    objs = (level or {}).get("objects") or {}
    out = []
    for oid, bo in base.objects.items():
        if bo["kind"] != "crane":
            continue
        place = objs.get(oid) or {}
        if not unplaced(place):
            out.append((oid, float(place.get("x", bo["x"])), float(place.get("z", bo["z"])), float(place.get("yaw", bo["yaw"]))))
    for oid, spec in objs.items():
        if not (isinstance(spec, dict) and spec.get("added")) or unplaced(spec) or oid in base.objects:
            continue
        src = base.objects.get(spec.get("source") or "crane:Machine_Crane")
        yaw = spec.get("yaw", src["yaw"] if src and src["kind"] == "crane" else None)
        try:
            out.append((oid, float(spec["x"]), float(spec["z"]), float(yaw)))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def crane_foot(x, z, yaw):
    """The world centre (x, z) of the foot outline (CRANE_FOOT) of a crane whose root is at x, z, turned to yaw
    (degrees, tools/ss.py convention; the outline's rectangle has the same yaw)."""
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    fx, fz = CRANE_FOOT["cx"], CRANE_FOOT["cz"]
    return x + c * fx + s * fz, z - s * fx + c * fz


def apply_crane_pads(H, level, base, fits=None, keep=None):
    """With the foundation "rest": a pad under the foot of every crane the level places (crane_places order), made
    from the ground as it is when its turn comes. Any other foundation: nothing. Returns {crane id: pad height};
    fits: a dict to fill with {crane id: pad_fit}; keep: as apply_pad (base_yield)."""
    out = {}
    if not is_rest(level):
        return out
    for oid, x, z, yaw in crane_places(level, base):
        fx, fz = crane_foot(x, z, yaw)
        fit = {} if fits is not None else None
        ph = apply_pad(H, base, fx, fz, yaw, CRANE_FOOT["hx"], CRANE_FOOT["hz"], CRANE_PAD["margin"], CRANE_PAD["feather"], None, fit=fit, keep=keep)
        if ph is not None:
            out[oid] = ph
            if fits is not None:
                fits[oid] = fit
    return out


# ---------------------------------------------------------------- composition

def compose_heightmap(level, sculpt=None, base=None, level_dir=None, stages=False, foundations=True, bodies=None, follow=None):
    """The final 600 x 600 float32 heightmap of a level document.

    sculpt: the sculpt delta grid (600 x 600), or None to read sculpt.f32 from level_dir (zeros if absent).
    stages: also return a dict with the intermediate results, the pad heights, each pad's cut and fill ("pad_fit",
            see pad_fit), the same for the crane pads of the foundation "rest" ("crane_pads", "crane_pad_fit"), with
            "rest" how level each pad is in the final ground ("pad_checks", see pad_checks), the ground before foundations
            ("pre", float64), the foundation plan ("plan"), the game tile with the foundations ("tile") and what
            shaping them returned ("shaped": foundations.apply, None when no building has a foundation).
    foundations: include step 7, the ground the build shapes under placed buildings (editor/foundations.py);
            bodies: the building bodies to use (default: the base cache).
    follow: an N x N float32 array to fill with how much the final ground follows the ground before foundations
            (1 = fully, 0 = a foundation holds it), measured by shaping the foundations once more on the ground
            raised by 1 m with the same plan (footing heights kept, as a local change keeps them) and without the
            step limit: how far a brush moves the ground before the limit eases it, which is the most it can move
            the eased ground. The editor's sculpt brushes use it to leave alone what they cannot change."""
    base = base or load_base()
    if sculpt is None and level_dir and (Path(level_dir) / "sculpt.f32").exists():
        sculpt = np.fromfile(Path(level_dir) / "sculpt.f32", dtype="<f4").reshape(N, N)
    H = generated_terrain(terrain_params(level), base)
    st = {"terrain": H.copy()} if stages else None
    if sculpt is not None:
        H += np.asarray(sculpt, dtype=np.float64)
    for road in level.get("roads") or []:
        apply_road(H, road, base)
    b = base.meta["base"]
    bp = base_place(level, base)                     # where the level puts the base: its plateau goes with it
    X, Z = np.meshgrid(base.xc, base.zc)

    def lay_base(H):
        H += (plateau_ground(base, bp, X, Z) - H) * (1 - sstep(b["plateau_inner"], base_outer(base, bp), np.hypot(X - bp.x, Z - bp.z)))
    rest = is_rest(level)
    keep = None
    if rest:                                         # "rest": the base first, then the pads on the ground with its
        lay_base(H)                                  # blend in it; the plateau itself yields to no pad (base_yield)
        keep = base_yield(base, bp)
    pads, fits = {}, {}
    objs = level.get("objects") or {}
    for oid, bo in base.objects.items():
        if bo["kind"] != "building":
            continue
        place = objs.get(oid) or {}
        pad = pad_params(place)
        if not pad["enabled"] or unplaced(place):
            continue
        x, z, yaw = place.get("x", bo["x"]), place.get("z", bo["z"]), place.get("yaw", bo["yaw"])
        pads[oid] = apply_pad(H, base, x, z, yaw, bo["hx"], bo["hz"], pad["margin"], pad["feather"], pad["height"],
                              fit=fits.setdefault(oid, {}) if stages else None, keep=keep)
    crane_fits = {} if stages else None
    crane_pads = apply_crane_pads(H, level, base, crane_fits, keep)      # foundation "rest" only: after the buildings' pads
    if not rest:
        lay_base(H)
    lo, hi = base.meta.get("height_storable", [-140.0, 559.0])
    H = np.clip(H, lo + 0.01, hi - 0.01)
    # 7. foundations: computed from the float32 ground, where a change under 1 mm is no change (as the build)
    pre = H.astype(np.float32).astype(np.float64)
    pre = np.where(np.abs(pre - base.H0) < 1e-3, base.H0, pre)
    #    The build writes the game tile: the change mapped onto it (to_tile_heights), then the foundations shaped on
    #    it. Both are done here on the original tile from the base cache, and the result is read back at the cell
    #    centres, so this heightmap is the ground the build writes (to the height precision of the game files).
    pl = tile = shaped = None
    if foundations:
        import foundations as FN
        B = bodies or FN.bodies(base.dir)
        pl = FN.plan(level, pre, base, B)
        tox, toz, tc = B.tile_geo
        tile = to_tile_heights(pre, base, B.tile, (tox, toz), tc, replace_weight(level, base), carry=bp, flat=pad_hold(level, base))
        probe = tile + 1.0 if follow is not None and len(pl.order) else None
        if len(pl.order):
            #  the step limit on held ground (the editor's own choice) leaves the base's full plateau as it is
            TX, TZ = np.meshgrid(tox + np.arange(tile.shape[1]) * tc, toz + np.arange(tile.shape[0]) * tc)
            plateau = np.hypot(TX - bp.x, TZ - bp.z) < b["plateau_inner"]
            shaped = FN.apply(tile, tox, toz, tc, B.tile, pl, B, keep=plateau, ease=False)
            unlimited = tile.copy() if probe is not None else None      # before the limit, for the follow measure
            FN.ease_held(tile, tc, shaped)
        X, Z = np.meshgrid(base.xc, base.zc)
        H = np.clip(FN.bilinear(tile, tox, toz, tc, X, Z), lo + 0.01, hi - 0.01)
        if follow is not None:
            if probe is None:
                follow[...] = 1
            else:                                        # same plan: a local change does not move the footings
                FN.apply(probe, tox, toz, tc, B.tile, pl, B, ease=False)
                follow[...] = np.clip(FN.bilinear(probe - unlimited, tox, toz, tc, X, Z), 0, 1)
    elif follow is not None:
        follow[...] = 1
    if stages:
        st["pads"] = pads
        st["pad_fit"] = fits
        st["crane_pads"] = crane_pads
        st["crane_pad_fit"] = crane_fits
        st["pre"] = pre
        st["plan"] = pl
        st["tile"] = tile
        st["shaped"] = shaped
        st["pad_checks"] = pad_checks(level, base, {**pads, **crane_pads}, tile, B.tile_geo[0], B.tile_geo[1], B.tile_geo[2]) if tile is not None \
            else pad_checks(level, base, {**pads, **crane_pads}, H, base.x0 + 0.5, base.z0 + 0.5, 1.0)
        return H.astype(np.float32), st
    return H.astype(np.float32)


# Terrain rules. Rule 1 kept the original tile's own sub-metre relief (finer than the 600 grid) under generated
# terrain, so faint ghosts of the old roads and cliffs (up to about 5 m) stayed. Rule 2 (2026-12-11) faded it out
# with the generated terrain's blend weight, which left up to about 1 m in the blend band. Rule 3 (2026-12-11): the
# level chooses (terrain old_relief): "smooth" takes it out fully wherever generated terrain has any weight (a 10 m
# fade where it starts), "keep" is rule 1 exactly. Levels on the original terrain, and "keep", are the same under
# every rule. Builds record the rule (built_from.json terrain_rule).
TERRAIN_RULE = 3


def replace_weight(level, base):
    """Per 600 cell, how much of the original tile's fine relief the level takes out (0 to 1): all of it wherever
    generated terrain has any weight (fading in over RELIEF_FADE_M from where it starts), except on the base plateau
    (always the original; the rim fades with the plateau's own blend), wherever the level puts the base. None for
    the original terrain and for old_relief "keep" (rule 1 exactly). Under a moved base, to_tile_heights (carry)
    replaces the relief of the new place with the shipped plateau's own."""
    p = terrain_params(level or {})
    if p["mode"] != "generated" or p["old_relief"] == "keep":
        return None
    b = base.meta["base"]
    bp = base_place(level, base)
    X, Z = np.meshgrid(base.xc, base.zc)
    d = np.hypot(X - bp.x, Z - bp.z)
    fade = min(RELIEF_FADE_M, max(p["edge_blend"], 1e-6))
    return sstep(p["edge_keep"], p["edge_keep"] + fade, edge_distance(base)) * sstep(b["plateau_inner"], base_outer(base, bp), d)


def to_tile_heights(composed, base, tile_heights, tile_origin_xz, tile_spacing, replace=None, carry=None, flat=None):
    """Map the composed 600 grid onto the game tile's own samples as a change from the original, so that heights
    are untouched wherever the level did not change them (tile seams stay exact). replace (replace_weight): where
    the level replaces the ground, the original tile's sub-metre relief (the tile minus the 600 grid interpolated)
    is taken out in that proportion. None (the original terrain): exactly rule 1. carry (a BasePlace): when the
    base is moved, under its plateau (weighted by the plateau's blend) the relief of the new place is replaced by
    the shipped plateau's own relief, carried with the base, so the base stands on the ground it was made on.
    flat (pad_hold, the foundation "rest" only): where a pad lies, whatever relief is left is taken out in that
    proportion, so a pad's level part is level on the tile as it is on the 600 grid. None: nothing more is done."""
    n = tile_heights.shape[0]
    xs = tile_origin_xz[0] + np.arange(n) * tile_spacing
    zs = tile_origin_xz[1] + np.arange(n) * tile_spacing
    X, Z = np.meshgrid(xs, zs)
    delta = np.asarray(composed, np.float64) - base.H0
    out = tile_heights + bilinear(delta, base.x0, base.z0, X, Z)
    if replace is not None or (carry is not None and carry.moved):
        relief = tile_heights - bilinear(base.H0, base.x0, base.z0, X, Z)
    if replace is not None:
        out = out - bilinear(np.asarray(replace, np.float64), base.x0, base.z0, X, Z) * relief
    if carry is not None and carry.moved:
        b = base.meta["base"]
        w = 1 - sstep(b["plateau_inner"], base_outer(base, carry), np.hypot(X - carry.x, Z - carry.z))
        sel = w > 0
        fx = np.clip((X[sel] - carry.dx - tile_origin_xz[0]) / tile_spacing, 0, n - 1.001)
        fz = np.clip((Z[sel] - carry.dz - tile_origin_xz[1]) / tile_spacing, 0, n - 1.001)
        i, j = np.floor(fx).astype(int), np.floor(fz).astype(int)
        u, v = fx - i, fz - j
        src = (relief[j, i] * (1 - u) * (1 - v) + relief[j, i + 1] * u * (1 - v) + relief[j + 1, i] * (1 - u) * v
               + relief[j + 1, i + 1] * u * v)
        out[sel] += w[sel] * (src - relief[sel])
    if flat is not None:
        out = out - bilinear(np.asarray(flat, np.float64), base.x0, base.z0, X, Z) * (out - bilinear(np.asarray(composed, np.float64), base.x0, base.z0, X, Z))
    return out


# ---------------------------------------------------------------- level files

def load_level(level_dir):
    """(document, sculpt grid or None, pour grid or None) of a saved level."""
    level_dir = Path(level_dir)
    doc = json.loads((level_dir / "level.json").read_text(encoding="utf-8"))
    def grid(name):
        p = level_dir / name
        return np.fromfile(p, dtype="<f4").reshape(N, N) if p.exists() else None
    return doc, grid("sculpt.f32"), grid("pour.f32")


PHYSICS_AREA_FILE = "physics.f32"    # the level's physics area, painted with the Physics brush: 1 painted, 0 not
PHYSICS_PAINTED = 0.5                # a cell counts as painted from this value up (static/js/state.js PHYS_PAINTED)


def physics_area(level_dir):
    """The level's physics area (physics.f32, painted with the Physics brush) as a (600, 600) bool grid laid out as the
    level's other grids, or None when nothing is painted (no file, or no cell painted): the physics, when on, then
    takes every piece the build moves. A cell counts as painted from PHYSICS_PAINTED up. A file of the wrong size, or
    holding values that are not numbers, raises ValueError."""
    p = Path(level_dir) / PHYSICS_AREA_FILE
    if not p.exists():
        return None
    a = np.fromfile(p, dtype="<f4")
    if a.size != N * N or not np.isfinite(a).all():
        raise ValueError(f"the level's physics area ({PHYSICS_AREA_FILE}) is damaged")
    m = (a >= PHYSICS_PAINTED).reshape(N, N)
    return m if m.any() else None


if __name__ == "__main__":
    import sys, time
    d = sys.argv[1]
    lv, sc, po = load_level(d)
    t = time.time()
    H = compose_heightmap(lv, sculpt=sc)
    print(f"composed {d} in {time.time() - t:.2f} s: {H.min():.1f}..{H.max():.1f} m")
