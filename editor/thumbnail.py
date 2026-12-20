# SPDX-License-Identifier: GPL-3.0-or-later
"""The shaded ground of a level's pictures: the one place both of them get it from.

Two pictures of a level are drawn from above: the one stored in a world file (editor/worldfile.py render_preview,
480 px) and the one a build writes (tools/build_level.py preview, 1200 px). Each draws its own scrap, roads, objects
and base marker; the ground under them (a tone by height, a hillshade, darker steep ground and a little local
contrast) comes from ground() here, so the two cannot drift apart. The editor's own map (static/js/render.js) is
drawn by other code and is not touched by this.

Everything here is the editor's own drawing and the editor's own choices. Nothing here is a rule of the game.

The same heights give the same bytes on every computer: only +, -, *, / and square roots on float64, in a fixed
order, with numpy's sort for the percentiles. No library call whose last digit can differ between systems (no
trigonometry, no powers, no matrix product, no interpolation routine) feeds a pixel.
"""
import numpy as np

# ---- the play area (the editor's own choice, used only to pick the picture's tones) -------------------------------
# In the editor's height data the outer part of the 600 m map is far higher than the middle (the blank-map example:
# about 1 m between the 1st and 99th percentile of height within 160 m of the base, about 88 m over the whole map),
# while what a level adds (mounds, pits, letters) is mostly a few metres high. With the tones spread over the whole
# map's heights the outer part takes nearly all of them and those shapes all but vanish. So the tones are spread over
# the heights of a "play area" instead: the ground within PLAY_RADIUS_M of the level's base, wherever the level puts
# it. The editor has no other notion of a play area, and this one is used for nothing but these pictures.
#
# PLAY_RADIUS_M: 160 m, which is half the map (300 m) less the 140 m at each edge that generated terrain leaves to the
#   original ground by default (compose.TERRAIN_DEFAULTS edge_keep + edge_blend): with the base at its shipped place
#   the disc is about the part of the map a level's own terrain fills. With the base moved towards the edge the disc
#   takes in some of the high outer ground, the range widens, and the picture goes towards the whole-map tones it had
#   before there was a play area: that is meant. A base must keep its footprint on the map (compose.base_limits), so
#   the disc always holds ground.
# PLAY_MIN_SPAN_M: 24 m. The play range is never narrower than this, so a flat play area is drawn as flat, dark ground
#   and is not stretched until its ripples look like hills; three times the 8 m of the welcome example's letters, which
#   so get a third of the play area's tones.
# The range is the 1st to 99th percentile of the play area's heights, so a few very high or low cells do not set it.
# Ground above the range (the outer ground, a sculpted mountain) keeps relief of its own in the lightest tones, and
# ground below it (a pit away from the base) in the darkest: each is squeezed into at most RIM_TONES or LOW_TONES times
# the play range's width of tone, and never gets more tone per metre than the play area. With no ground below the
# range, the ground above it so takes at most 30 % of the tones (3/7 of the play area's 70 %).
PLAY_RADIUS_M = 160.0
PLAY_MIN_SPAN_M = 24.0
RIM_TONES = 3.0 / 7.0
LOW_TONES = 1.0 / 7.0

# ---- local contrast: ground above its surroundings is lightened, ground below them darkened -----------------------
LOCAL_BLUR_M = 16.0         # "surroundings": the heights blurred over about this many metres (see blur())
LOCAL_RELIEF_M = 30.0       # this much height above the surroundings is one whole tone range
LOCAL_MAX = 0.5             # and the change is never more than this much of the tone range, so a ridge is not blown out

# ---- steep ground is darkened: a mound or a letter gets a dark outline on every side, not only away from the light --
EDGE_FROM, EDGE_TO = 0.2126, 0.7002     # rise over run where the darkening starts and where it is full (12 and 35 degrees)
EDGE_DARK = 0.5                         # full darkening: half the brightness

# ---- the light (as before these pictures had a play area): from the north-west, with some ambient light -----------
LIGHT = (-0.5, 0.7, 0.5)
AMBIENT, DIRECT = 0.35, 0.75


def blur(A, r):
    """A blurred with a box of 2 r + 1 cells three times along each axis, the edge cells repeated outwards: close to a
    Gaussian blur of about r cells, from running sums only."""
    A = np.asarray(A, np.float64)
    r = int(r)
    if r < 1:
        return A.copy()
    w = 2 * r + 1
    for axis in (0, 1):
        for _ in range(3):
            pad = [(0, 0), (0, 0)]
            pad[axis] = (r + 1, r)
            c = np.cumsum(np.pad(A, pad, mode="edge"), axis=axis)
            n = A.shape[axis]
            hi = np.take(c, np.arange(w, w + n), axis=axis)
            lo = np.take(c, np.arange(0, n), axis=axis)
            A = (hi - lo) / w
    return A


def play_mask(shape, cell, x0, z0, base_xz, radius=None):
    """The cells of a height grid within the play radius of the base. The grid: shape (rows, columns), row-major
    [z][x], sample [0][0] at world x0, z0, `cell` metres between samples. base_xz: the base's centre (x, z)."""
    radius = PLAY_RADIUS_M if radius is None else radius
    dx = x0 + np.arange(shape[1], dtype=np.float64) * cell - float(base_xz[0])
    dz = z0 + np.arange(shape[0], dtype=np.float64) * cell - float(base_xz[1])
    return dz[:, None] * dz[:, None] + dx[None, :] * dx[None, :] <= radius * radius


def tone_range(H, play):
    """(LO, lo, hi, HI): the play range lo..hi (1st to 99th percentile of the heights in the mask `play`, at least
    PLAY_MIN_SPAN_M wide) and how far the whole grid's 1st and 99th percentile reach below and above it (LO <= lo,
    HI >= hi). A mask with no cells in it means the whole grid."""
    H = np.asarray(H, np.float64)
    LO, HI = float(np.percentile(H, 1)), float(np.percentile(H, 99))
    h = H[play] if play is not None and np.any(play) else H
    lo = float(np.percentile(h, 1))
    hi = max(float(np.percentile(h, 99)), lo + PLAY_MIN_SPAN_M)
    return min(LO, lo), lo, hi, max(HI, hi)


def tone(H, play):
    """0 (darkest) to 1 (lightest) for every cell, by height: see the play area's comment at the top."""
    H = np.asarray(H, np.float64)
    LO, lo, hi, HI = tone_range(H, play)
    span = hi - lo                                        # at least PLAY_MIN_SPAN_M: never a division by a tiny range
    low, rim = min(lo - LO, LOW_TONES * span), min(HI - hi, RIM_TONES * span)
    t = np.clip(H - lo, 0.0, span)
    if low > 0:
        t = t + low * np.clip((H - LO) / (lo - LO), 0.0, 1.0)
    if rim > 0:
        t = t + rim * np.clip((H - hi) / (HI - hi), 0.0, 1.0)
    return t / (low + span + rim)


def ground(H, cell, x0, z0, base_xz, dark, light):
    """The shaded ground of a picture: float64 colours 0 to 255 (not yet clipped or rounded), one per sample of H, in
    H's own order (row 0 is the south edge).

    H: heights in metres, row-major [z][x], sample [0][0] at world x0, z0, `cell` metres between samples.
    base_xz: the centre (x, z) of the level's base, for the play area. dark, light: the colours of the lowest and the
    highest tone."""
    H = np.asarray(H, np.float64)
    cell = float(cell)
    t = tone(H, play_mask(H.shape, cell, x0, z0, base_xz))
    local = np.clip((H - blur(H, int(LOCAL_BLUR_M / cell + 0.5))) / LOCAL_RELIEF_M, -LOCAL_MAX, LOCAL_MAX)
    t = np.clip(t + local, 0.0, 1.0)
    dark, light = np.asarray(dark, np.float64), np.asarray(light, np.float64)
    col = dark + (light - dark) * t[..., None]
    gz, gx = np.gradient(H, cell)
    steep2 = gx * gx + gz * gz
    lx, ly, lz = LIGHT
    lit = np.clip((-gx * lx + ly - gz * lz) / np.sqrt((steep2 + 1.0) * (lx * lx + ly * ly + lz * lz)), 0.0, 1.0)
    e = np.clip((np.sqrt(steep2) - EDGE_FROM) / (EDGE_TO - EDGE_FROM), 0.0, 1.0)
    e = e * e * (3.0 - 2.0 * e)
    return col * ((AMBIENT + DIRECT * lit) * (1.0 - EDGE_DARK * e))[..., None]
