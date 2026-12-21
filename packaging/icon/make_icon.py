# SPDX-License-Identifier: GPL-3.0-or-later
"""The app's icon: drawn here, in code, and written as the files the Windows app, the Mac app and the pages use.

The icon is the project's own mark. Every shape is drawn below from plain geometry (polygons and rounded squares);
no font, no picture and no artwork from anywhere else is read, and nothing of the game's own look (its logo, title
lettering, characters or key art) is used. What it does borrow is this editor's own look: the yellow and the dust
colours of the player page (editor/static/css/play.css and scene.css), its slanted yellow tag (the "/ LEVEL:" tag of
the player page, clip-path in play.css .tag), and the editor's map seen from above (contour lines round a flat yard).

Three candidates, A, B and C (draw_a, draw_b, draw_c). CHOSEN below is the one the app uses: to switch, change that
one letter and run this script again; it rewrites every file listed in OUTPUTS.

  A  the slanted yellow tag on dark dust, with one bold slash cut through it, parallel to the tag's slanted end
  B  the yard from above: rings of contour lines round a flat yard, a small yellow marker in the middle
  C  the tag over the map: one contour ring, with the yellow slanted tag laid across it

Small icons are not the big one made smaller: up to 24 px each candidate has a simpler drawing (fewer shapes, thicker
lines), and up to 48 px a middle one. Edges that run straight across or down are put on whole pixels at the small
sizes, so they stay sharp; A's slanted edges are drawn there as whole-pixel steps.

Run from the repository root (Python with Pillow, nothing else; no network):
  python packaging/icon/make_icon.py                 write the icon files of CHOSEN (OUTPUTS)
  python packaging/icon/make_icon.py --out DIR       write them under DIR instead of the repository (the tests do this)
  python packaging/icon/make_icon.py --candidates DIR   write each candidate's 256 px picture into DIR

The output is deterministic: the same Pillow gives the same pixels each time.
"""
import argparse
import io
import math
import struct
import sys
from pathlib import Path

from PIL import Image, ImageDraw

CHOSEN = "A"                                             # the candidate the app uses: "A", "B" or "C"

REPO = Path(__file__).resolve().parents[2]

# Colours, as in the player page's style sheets.
YELLOW = (0xF2, 0xB6, 0x32)                              # play.css --yellow
INK = (0x1C, 0x1B, 0x1A)                                 # play.css --ink
DUST_TOP = (0x5E, 0x47, 0x32)                            # scene.css --scene-dust, at 60%
DUST_BOTTOM = (0x46, 0x35, 0x2A)                         # scene.css --scene-dust, at 100%
CONTOUR = (0xE6, 0xE0, 0xD4)                             # the map's contour colour (js/render.js, layer "contours")

# The files, relative to the repository: (path, kind, sizes). kind: ico (Windows), icns (macOS) or png (one size).
WINDOWS_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
OUTPUTS = (
    ("editor/static/icon/app.ico", "ico", WINDOWS_SIZES),   # the Windows program and its window
    ("packaging/macos/app.icns", "icns", None),
    ("editor/static/icon/icon-16.png", "png", (16,)),
    ("editor/static/icon/icon-32.png", "png", (32,)),
    ("editor/static/icon/icon-180.png", "png", (180,)),  # apple-touch-icon
)

# macOS: (entry type, pixel size). ic04 and ic05 are the 16 and 32 point icons at 1x, written in the ARGB format
# (ICNS_ARGB, see argb_bytes); every other entry is a PNG. ic11, ic12, ic13, ic14 and ic10 are the 16, 32, 128, 256 and 512 point
# icons at 2x; ic07, ic08 and ic09 the 128, 256 and 512 point icons at 1x. The 1x small sizes were PNGs typed icp4
# and icp5 at first: on a Mac, Finder's list view then showed the 16 point icon in wrong colours while the larger
# sizes were right, so they are ARGB now, the format Apple's iconutil writes for ic04 and ic05.
ICNS_ENTRIES = (("ic04", 16), ("ic05", 32), ("ic11", 32), ("ic12", 64), ("ic07", 128), ("ic13", 256),
                ("ic08", 256), ("ic14", 512), ("ic09", 512), ("ic10", 1024))
ICNS_ARGB = ("ic04", "ic05")                             # the entries written as ARGB, not PNG


def level(size):
    """How much detail a size gets: 0 up to 24 px, 1 up to 48 px, 2 above."""
    return 0 if size <= 24 else 1 if size <= 48 else 2


class Canvas:
    """A drawing at `size` px, drawn `ss` times larger and averaged down (Image.reduce, a plain box average). Shapes
    are given in units of the plate: (0, 0) its top left corner, (1, 1) its bottom right."""

    def __init__(self, size, mac=False):
        self.size = size
        self.ss = max(4, -(-512 // size))                # at least 512 px drawn, so edges get enough samples
        big = size * self.ss
        self.img = Image.new("RGB", (big, big), DUST_BOTTOM)
        self.mask = Image.new("L", (big, big), 0)
        self.draw = ImageDraw.Draw(self.img)
        if mac:                                          # macOS: the plate inside Apple's grid (824 of 1024 px)
            self.x0, self.w = 100 / 1024, 824 / 1024
            radius = 0.225
        else:                                            # Windows and the pages: the plate fills the square
            self.x0 = 0.0 if size <= 24 else 1 / 32
            self.w = 1 - 2 * self.x0
            radius = 2 / 16 if size <= 24 else 0.17
        self.radius = radius

    def px(self, u, snap=False):
        """A plate unit as a drawing coordinate; snap: onto a whole pixel of the final size."""
        v = (self.x0 + u * self.w) * self.size
        if snap:
            v = round(v)
        return v * self.ss

    def pt(self, x, y, snap=False):
        return (self.px(x, snap), self.px(y, snap))

    def plate(self):
        """The plate: a rounded square in the dust colours, darker towards the bottom."""
        a, b = self.px(0, True), self.px(1, True)
        r = self.radius * (b - a)
        ImageDraw.Draw(self.mask).rounded_rectangle((a, a, b - 1, b - 1), r, fill=255)
        for y in range(int(a), int(b)):
            t = (y - a) / max(1, b - a - 1)
            c = tuple(round(DUST_TOP[i] + (DUST_BOTTOM[i] - DUST_TOP[i]) * t) for i in range(3))
            self.draw.line((a, y, b - 1, y), fill=c)

    def fill_px(self, x0, row, x1, fill):
        """Pixels x0 to x1 (not included) of one row of the final size, filled."""
        ss = self.ss
        self.draw.rectangle((x0 * ss, row * ss, x1 * ss - 1, (row + 1) * ss - 1), fill=fill)

    def poly(self, points, fill, snap=False):
        self.draw.polygon([self.pt(x, y, snap) for x, y in points], fill=fill)

    def ring(self, cx, cy, r, width, fill, wobble=0.0, phase=0.0, steps=180):
        """A closed contour line: a slightly irregular loop of the given width round (cx, cy). Drawn through a mask of
        its own, so the plate shows through inside it."""
        def loop(rr):
            pts = []
            for i in range(steps):
                t = 2 * math.pi * i / steps
                k = 1 + wobble * (0.55 * math.sin(3 * t + phase) + 0.45 * math.sin(5 * t + 2.1 * phase + 1.0))
                pts.append(self.pt(cx + rr * k * math.cos(t), cy + rr * k * math.sin(t)))
            return pts
        m = Image.new("L", self.img.size, 0)
        d = ImageDraw.Draw(m)
        d.polygon(loop(r + width / 2), fill=255)
        d.polygon(loop(r - width / 2), fill=0)
        self.img.paste(fill, (0, 0), m)

    def done(self):
        rgb = self.img.reduce(self.ss)
        alpha = self.mask.reduce(self.ss)
        out = rgb.convert("RGBA")
        out.putalpha(alpha)
        return out


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


# ---------------------------------------------------------------- the candidates
def tag(c, x0, y0, x1, y1, slant, fill, snap):
    """The slanted tag of the player page: a bar whose right end slants like a "/" (top edge longer)."""
    c.poly([(x0, y0), (x1, y0), (x1 - slant, y1), (x0, y1)], fill, snap)


def slash(c, xb, y0, y1, width, slant, fill, snap):
    """A bold "/" drawn as a parallelogram: bottom edge from xb to xb + width, leaning right by slant."""
    c.poly([(xb + slant, y0), (xb + slant + width, y0), (xb + width, y1), (xb, y1)], fill, snap)


def draw_a(c):
    """A: the slanted yellow tag with one bold slash cut through it."""
    lv = level(c.size)
    if lv == 0:                                          # whole pixels, row by row: no blurred edge
        k, o = c.w * c.size / 16, c.x0 * c.size        # on a 16 px plate: tag 14 x 10 px, slash 3 px wide
        top, bot = round(o + 3 * k), round(o + 13 * k)
        for row in range(top, bot):
            lean = round(3 * k * (bot - 1 - row) / max(1, bot - 1 - top))   # 0 on the bottom row, 3 px on the top
            c.fill_px(round(o + 1 * k), row, round(o + 12 * k) + lean, YELLOW)
            x = round(o + 4 * k) + lean
            c.fill_px(x, row, x + max(3, round(3 * k)), INK)
    else:
        top, bot = (0.24, 0.76) if lv == 1 else (0.27, 0.73)
        h = bot - top
        sl = h * 0.36                                    # the lean of the end and of the slash, the same
        tag(c, 0.12, top, 0.90, bot, sl, YELLOW, lv == 1)
        slash(c, 0.30, top, bot, 0.15 if lv == 1 else 0.13, sl, INK, False)


def draw_b(c):
    """B: the yard from above, rings of contour lines round a flat yard with a small yellow marker in it."""
    lv = level(c.size)
    if lv == 0:                                          # one thick ring and the marker
        u = 1 / 16
        c.ring(0.5, 0.5, 4.9 * u, 2.0 * u, CONTOUR, wobble=0.06, phase=0.4)
        c.poly([(6 * u, 6 * u), (10 * u, 6 * u), (10 * u, 10 * u), (6 * u, 10 * u)], YELLOW, True)
        return
    rings = ((0.50, 0.050, 0.07), (0.33, 0.055, 0.0)) if lv == 1 else \
        ((0.62, 0.030, 0.09), (0.47, 0.034, 0.07), (0.33, 0.038, 0.05))
    for i, (r, w, wob) in enumerate(rings):              # outer first
        shade = mix(DUST_TOP, CONTOUR, 0.55 + 0.15 * i if lv == 2 else 0.9)
        c.ring(0.5, 0.5, r, w, shade, wobble=wob, phase=0.4 + i)
    m = 0.10 if lv == 1 else 0.075
    c.poly([(0.5 - m, 0.5 - m), (0.5 + m, 0.5 - m), (0.5 + m, 0.5 + m), (0.5 - m, 0.5 + m)], YELLOW, lv == 1)


def draw_c(c):
    """C: the tag over the map, one contour ring with the yellow slanted tag laid across its lower half."""
    lv = level(c.size)
    if lv == 0:
        u = 1 / 16
        c.ring(0.5, 6.5 * u, 4.6 * u, 2.0 * u, CONTOUR, wobble=0.05, phase=0.9)
        tag(c, 0, 9 * u, 15 * u, 14 * u, 2.5 * u, YELLOW, True)
        return
    rings = ((0.36, 0.06),) if lv == 1 else ((0.46, 0.035), (0.31, 0.04))
    for i, (r, w) in enumerate(rings):
        shade = mix(DUST_TOP, CONTOUR, 0.9 if lv == 1 else 0.6 + 0.2 * i)
        c.ring(0.5, 0.42, r, w, shade, wobble=0.07, phase=0.9 + i)
    top, bot = (0.58, 0.84) if lv == 1 else (0.60, 0.82)
    tag(c, 0.0 if lv == 1 else -0.05, top, 0.92, bot, (bot - top) * 0.45, YELLOW, lv == 1)


CANDIDATES = {"A": draw_a, "B": draw_b, "C": draw_c}


def render(candidate, size, mac=False):
    """One icon image, RGBA, size x size px."""
    c = Canvas(size, mac)
    c.plate()
    CANDIDATES[candidate](c)
    return c.done()


# ---------------------------------------------------------------- the files
def png_bytes(img):
    b = io.BytesIO()
    img.save(b, "PNG", optimize=False)
    return b.getvalue()


def ico_frame(img):
    """One image of an .ico: 256 px as PNG, smaller ones as a 32-bit bitmap with its AND mask (the classic layout
    that every Windows part reads, the .NET Icon class included)."""
    w, h = img.size
    if w >= 256:
        return png_bytes(img)
    head = struct.pack("<IiiHHIIiiII", 40, w, 2 * h, 1, 32, 0, 0, 0, 0, 0, 0)
    pixels = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes("raw", "BGRA")   # rows bottom up
    alpha = img.getchannel("A").transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes()
    stride = (w + 31) // 32 * 4                          # AND mask rows: 1 bit a pixel, padded to 4 bytes
    mask = bytearray(stride * h)
    for y in range(h):
        for x in range(w):
            if alpha[y * w + x] == 0:                    # 1: transparent
                mask[y * stride + x // 8] |= 0x80 >> (x % 8)
    return head + pixels + bytes(mask)


def write_ico(path, candidate, sizes):
    """An .ico with one image for each size, each drawn for its size."""
    frames = [(s, ico_frame(render(candidate, s))) for s in sizes]
    out = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    for s, data in frames:
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    path.write_bytes(out + b"".join(data for _, data in frames))


def icns_packbits(channel):
    """One channel of an icns ARGB image, run-length packed: a control byte below 128 is followed by that many plus
    one bytes as they are; 128 or more means the next byte repeated (control - 125) times, so 3 to 130 times."""
    out, i, n = bytearray(), 0, len(channel)
    while i < n:
        run = 1
        while i + run < n and run < 130 and channel[i + run] == channel[i]:
            run += 1
        if run >= 3:
            out += bytes((run + 125, channel[i]))
            i += run
            continue
        start = i                                        # literals, up to the next run of 3 or 128 bytes
        while i < n and i - start < 128:
            if i + 2 < n and channel[i] == channel[i + 1] == channel[i + 2]:
                break
            i += 1
        out.append(i - start - 1)
        out += channel[start:i]
    return bytes(out)


def argb_bytes(img):
    """An icns ARGB image: the header "ARGB", then the A, R, G and B channels one after another, each packed.

    The colours are stored premultiplied by alpha (Pillow's "RGBa"), so a fully clear pixel is 0, 0, 0, 0. Both were
    checked with iconutil on a Mac: it reads the colour of a part-clear pixel as premultiplied (straight colours came
    back too light at the rounded corners), and with straight colours it read the last run of the B channel as zeros,
    which took the blue out of the plate's bottom row in the 16 px picture. With clear pixels at 0, the last run of every
    channel is the clear corner's zeros, and it was read right."""
    r, g, b, a = img.convert("RGBA").convert("RGBa").split()
    return b"ARGB" + b"".join(icns_packbits(ch.tobytes()) for ch in (a, r, g, b))


def write_icns(path, candidate):
    """An .icns of the entries of ICNS_ENTRIES (ARGB for ICNS_ARGB, PNG for the rest), written here so the file
    needs no Mac to make."""
    images = {}
    for t, px in ICNS_ENTRIES:
        if (t, px) not in images:
            img = render(candidate, px, mac=True)
            images[t, px] = argb_bytes(img) if t in ICNS_ARGB else png_bytes(img)
    body = b"".join(t.encode("ascii") + struct.pack(">I", 8 + len(images[t, px])) + images[t, px]
                    for t, px in ICNS_ENTRIES)
    toc = b"TOC " + struct.pack(">I", 8 + 8 * len(ICNS_ENTRIES)) + b"".join(
        t.encode("ascii") + struct.pack(">I", 8 + len(images[t, px])) for t, px in ICNS_ENTRIES)
    data = toc + body
    path.write_bytes(b"icns" + struct.pack(">I", 8 + len(data)) + data)


def write(root, candidate=None):
    """Write every file of OUTPUTS under root. Returns the paths written."""
    candidate = candidate or CHOSEN
    written = []
    for rel, kind, sizes in OUTPUTS:
        path = Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if kind == "ico":
            write_ico(path, candidate, sizes)
        elif kind == "icns":
            write_icns(path, candidate)
        else:
            path.write_bytes(png_bytes(render(candidate, sizes[0])))
        written.append(path)
    return written


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", help="write the files under this folder instead of the repository")
    ap.add_argument("--candidates", help="write each candidate's 256 px picture into this folder")
    args = ap.parse_args(argv)
    if args.candidates:
        folder = Path(args.candidates)
        folder.mkdir(parents=True, exist_ok=True)
        for k in CANDIDATES:
            render(k, 256).save(folder / f"candidate-{k}-256.png")
            print(folder / f"candidate-{k}-256.png")
        return 0
    for p in write(Path(args.out) if args.out else REPO):
        print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
