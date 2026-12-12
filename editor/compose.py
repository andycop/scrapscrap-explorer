# SPDX-License-Identifier: GPL-3.0-or-later
"""Compose a level's final heightmap. This module is the source of truth; editor/static/js/compose.js mirrors it
for live preview and must be kept in step with it.

Grid: 600 x 600 cells of 1 m over the gameplay tile, row-major [z][x], cell (j, i) centred at
x = x0 + i + 0.5, z = z0 + j + 0.5 (x0, z0 from the base cache meta.json, see paths.py). Heights are world metres.

Composition order (compose_heightmap):
  1. terrain:  the original heights, or generated terrain blended into the original towards the tile edge
  2. sculpt:   + the sculpt delta layer (sculpt.f32)
  3. roads:    each road spline in order grades the ground along it to a smooth profile with a grade limit
  4. pads:     each building with an enabled pad flattens its footprint (plus margin, feathered)
  5. base:     the base plateau is always restored from the original and feathered into the result
  6. clamp to the range the terrain can store
  7. foundations: the ground the build shapes under placed buildings (editor/foundations.py, shared with the build),
     shaped on the game tile and read back at the cell centres: the result is the ground the build writes

Notes for the builder: the game tile has 1025 x 1025 samples. To keep the tile seams exact, apply the change rather
than the absolute heights: tile = original_tile + upsample(composed - original_600); see to_tile_heights().

Usage as a library:
    from compose import load_base, load_level, compose_heightmap
    base = load_base(); level, sculpt, pour = load_level("levels/mylevel")
    H = compose_heightmap(level, sculpt=sculpt, base=base)
"""
import functools, json, sys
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


def apply_pad(H, base, x, z, yaw, hx, hz, margin, feather, height=None):
    """Flatten an oriented rectangle (centre x, z; half extents hx, hz; yaw in degrees, tools/ss.py convention)
    plus margin, feathered over `feather` metres. Height: the given value, else the median ground inside the
    rectangle. Returns the pad height."""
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
    sub += (ph - sub) * w
    return ph


# ---------------------------------------------------------------- composition

def compose_heightmap(level, sculpt=None, base=None, level_dir=None, stages=False, foundations=True, bodies=None, follow=None):
    """The final 600 x 600 float32 heightmap of a level document.

    sculpt: the sculpt delta grid (600 x 600), or None to read sculpt.f32 from level_dir (zeros if absent).
    stages: also return a dict with the intermediate results, the pad heights, the ground before foundations
            ("pre", float64) and the foundation plan ("plan").
    foundations: include step 7, the ground the build shapes under placed buildings (editor/foundations.py);
            bodies: the building bodies to use (default: the base cache).
    follow: an N x N float32 array to fill with how much the final ground follows the ground before foundations
            (1 = fully, 0 = a foundation holds it), measured by shaping the foundations once more on the ground
            raised by 1 m with the same plan (footing heights kept, as a local change keeps them). The editor's
            sculpt brushes use it to leave alone what they cannot change."""
    base = base or load_base()
    if sculpt is None and level_dir and (Path(level_dir) / "sculpt.f32").exists():
        sculpt = np.fromfile(Path(level_dir) / "sculpt.f32", dtype="<f4").reshape(N, N)
    H = generated_terrain(terrain_params(level), base)
    st = {"terrain": H.copy()} if stages else None
    if sculpt is not None:
        H += np.asarray(sculpt, dtype=np.float64)
    for road in level.get("roads") or []:
        apply_road(H, road, base)
    pads = {}
    objs = level.get("objects") or {}
    for oid, bo in base.objects.items():
        if bo["kind"] != "building":
            continue
        place = objs.get(oid) or {}
        pad = pad_params(place)
        if not pad["enabled"] or unplaced(place):
            continue
        x, z, yaw = place.get("x", bo["x"]), place.get("z", bo["z"]), place.get("yaw", bo["yaw"])
        pads[oid] = apply_pad(H, base, x, z, yaw, bo["hx"], bo["hz"], pad["margin"], pad["feather"], pad["height"])
    b = base.meta["base"]
    X, Z = np.meshgrid(base.xc, base.zc)
    d = np.hypot(X - b["x"], Z - b["z"])
    H += (base.H0 - H) * (1 - sstep(b["plateau_inner"], b["plateau_outer"], d))
    lo, hi = base.meta.get("height_storable", [-140.0, 559.0])
    H = np.clip(H, lo + 0.01, hi - 0.01)
    # 7. foundations: computed from the float32 ground, where a change under 1 mm is no change (as the build)
    pre = H.astype(np.float32).astype(np.float64)
    pre = np.where(np.abs(pre - base.H0) < 1e-3, base.H0, pre)
    #    The build writes the game tile: the change mapped onto it (to_tile_heights), then the foundations shaped on
    #    it. Both are done here on the original tile from the base cache, and the result is read back at the cell
    #    centres, so this heightmap is the ground the build writes (to the height precision of the game files).
    pl = tile = None
    if foundations:
        import foundations as FN
        B = bodies or FN.bodies(base.dir)
        pl = FN.plan(level, pre, base, B)
        tox, toz, tc = B.tile_geo
        tile = to_tile_heights(pre, base, B.tile, (tox, toz), tc, replace_weight(level, base))
        probe = tile + 1.0 if follow is not None and len(pl.order) else None
        if len(pl.order):
            FN.apply(tile, tox, toz, tc, B.tile, pl, B)
        X, Z = np.meshgrid(base.xc, base.zc)
        H = np.clip(FN.bilinear(tile, tox, toz, tc, X, Z), lo + 0.01, hi - 0.01)
        if follow is not None:
            if probe is None:
                follow[...] = 1
            else:                                        # same plan: a local change does not move the footings
                FN.apply(probe, tox, toz, tc, B.tile, pl, B)
                follow[...] = np.clip(FN.bilinear(probe - tile, tox, toz, tc, X, Z), 0, 1)
    elif follow is not None:
        follow[...] = 1
    if stages:
        st["pads"] = pads
        st["pre"] = pre
        st["plan"] = pl
        st["tile"] = tile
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
    (always the original; the rim fades with the plateau's own blend). None for the original terrain and for
    old_relief "keep" (rule 1 exactly)."""
    p = terrain_params(level or {})
    if p["mode"] != "generated" or p["old_relief"] == "keep":
        return None
    b = base.meta["base"]
    X, Z = np.meshgrid(base.xc, base.zc)
    d = np.hypot(X - b["x"], Z - b["z"])
    fade = min(RELIEF_FADE_M, max(p["edge_blend"], 1e-6))
    return sstep(p["edge_keep"], p["edge_keep"] + fade, edge_distance(base)) * sstep(b["plateau_inner"], b["plateau_outer"], d)


def to_tile_heights(composed, base, tile_heights, tile_origin_xz, tile_spacing, replace=None):
    """Map the composed 600 grid onto the game tile's own samples as a change from the original, so that heights
    are untouched wherever the level did not change them (tile seams stay exact). replace (replace_weight): where
    the level replaces the ground, the original tile's sub-metre relief (the tile minus the 600 grid interpolated)
    is taken out in that proportion. None (the original terrain): exactly rule 1."""
    n = tile_heights.shape[0]
    xs = tile_origin_xz[0] + np.arange(n) * tile_spacing
    zs = tile_origin_xz[1] + np.arange(n) * tile_spacing
    X, Z = np.meshgrid(xs, zs)
    delta = np.asarray(composed, np.float64) - base.H0
    out = tile_heights + bilinear(delta, base.x0, base.z0, X, Z)
    if replace is not None:
        relief = tile_heights - bilinear(base.H0, base.x0, base.z0, X, Z)
        out = out - bilinear(np.asarray(replace, np.float64), base.x0, base.z0, X, Z) * relief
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


if __name__ == "__main__":
    import sys, time
    d = sys.argv[1]
    lv, sc, po = load_level(d)
    t = time.time()
    H = compose_heightmap(lv, sculpt=sc)
    print(f"composed {d} in {time.time() - t:.2f} s: {H.min():.1f}..{H.max():.1f} m")
