# SPDX-License-Identifier: GPL-3.0-or-later
"""The app's icon (packaging/icon/make_icon.py): the files exist and are what the script makes, and every place that
should show it names it.

1. The files of make_icon.OUTPUTS are there: the Windows .ico has an image for every size in WINDOWS_SIZES (the
   small ones as 32-bit bitmaps, 256 px as PNG), the Mac .icns has every entry of ICNS_ENTRIES as a PNG of its size,
   and the pages' PNGs have their sizes.
2. The script draws the same pixels twice, and run again into a temporary folder it gives the committed files'
   pixels (within a small tolerance, for another Pillow's edge smoothing), so the files cannot drift from the script
   and CHOSEN cannot change without the files being made again.
3. The Windows spec gives EXE the .ico (run with stand-ins for PyInstaller's steps), the Mac spec gives BUNDLE the
   .icns, the Windows launcher passes the .ico to the window on Windows only, and the three pages link the PNGs.

No Windows, no Mac, no PyInstaller, no pywebview and no game files are needed.

Run: python -I editor/tests/test_app_icon.py
"""
import io
import os
import re
import struct
import sys
import tempfile
import types
from pathlib import Path

from PIL import Image, ImageChops

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "packaging" / "icon"))
import make_icon as mi  # noqa: E402

fails = 0


def check(msg, ok, extra=None):
    global fails
    print(f"{'ok  ' if ok else 'FAIL'} {msg}" + ("" if ok or extra is None else f": {extra}"))
    fails += 0 if ok else 1


def ico_images(path):
    """{size: (RGBA image, 'png' or 'bmp')} of an .ico, read from its directory."""
    data = Path(path).read_bytes()
    _, kind, count = struct.unpack_from("<HHH", data, 0)
    out = {}
    ico = Image.open(path)
    for i in range(count):
        w, h, _, _, planes, bits, length, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        w, h = w or 256, h or 256
        fmt = "png" if data[offset:offset + 8] == b"\x89PNG\r\n\x1a\n" else "bmp"
        out[w] = (ico.ico.getimage((w, h)).convert("RGBA"), fmt, (h, bits))
    return kind, out


def icns_entries(path):
    """[(type, RGBA image)] of an .icns, in the file's order (the table of contents skipped)."""
    data = Path(path).read_bytes()
    assert data[:4] == b"icns" and struct.unpack(">I", data[4:8])[0] == len(data)
    out, at = [], 8
    while at < len(data):
        kind, length = data[at:at + 4].decode("ascii"), struct.unpack(">I", data[at + 4:at + 8])[0]
        if kind != "TOC ":
            out.append((kind, Image.open(io.BytesIO(data[at + 8:at + length])).convert("RGBA")))
        at += length
    return out


def close(a, b):
    """Same size, and at most 1% of the pixels differ by more than 8 in a channel."""
    if a.size != b.size:
        return False, f"sizes {a.size} and {b.size}"
    diff = ImageChops.difference(a.convert("RGBA"), b.convert("RGBA"))
    worst = Image.merge("L", [ImageChops.lighter(ImageChops.lighter(diff.getchannel(0), diff.getchannel(1)),
                                                 ImageChops.lighter(diff.getchannel(2), diff.getchannel(3)))])
    off = sum(worst.histogram()[9:])
    return off <= 0.01 * a.size[0] * a.size[1], f"{off} of {a.size[0] * a.size[1]} pixels differ by more than 8"


files = {rel: REPO / rel for rel, _, _ in mi.OUTPUTS}
ICO, ICNS = next(REPO / r for r, k, _ in mi.OUTPUTS if k == "ico"), next(REPO / r for r, k, _ in mi.OUTPUTS if k == "icns")

# ---------------------------------------------------------------- 1. the files
missing = [rel for rel, p in files.items() if not p.is_file()]
check("every icon file the script writes is in the repository", not missing, missing)
check("the chosen candidate is one of the three", mi.CHOSEN in mi.CANDIDATES, mi.CHOSEN)

kind, ico = ico_images(ICO)
check("the .ico is an icon file (type 1)", kind == 1, kind)
check("the .ico has one image for each Windows size, 16 to 256", sorted(ico) == sorted(mi.WINDOWS_SIZES), sorted(ico))
check("each of its images has its size", all(img.size == (s, s) for s, (img, _, _) in ico.items()),
      {s: img.size for s, (img, _, _) in ico.items()})
check("the sizes below 256 are 32-bit bitmaps, 256 is a PNG",
      all((fmt == "png") == (s == 256) and bits == 32 for s, (_, fmt, (_, bits)) in ico.items()),
      {s: (fmt, bits) for s, (_, fmt, (_, bits)) in ico.items()})

icns = icns_entries(ICNS)
check("the .icns has exactly the entries of ICNS_ENTRIES, in order", [k for k, _ in icns] == [k for k, _ in mi.ICNS_ENTRIES],
      [k for k, _ in icns])
check("each entry is a PNG of its size", [img.size for _, img in icns] == [(p, p) for _, p in mi.ICNS_ENTRIES],
      [img.size for _, img in icns])
with Image.open(ICNS) as im:
    check("Pillow reads the .icns as an icon up to 1024 px", im.size == (1024, 1024), im.size)

pngs = {rel: s for rel, k, s in mi.OUTPUTS if k == "png"}
for rel, (s,) in pngs.items():
    with Image.open(REPO / rel) as im:
        check(f"{rel} is a {s} px PNG", im.format == "PNG" and im.size == (s, s), (im.format, im.size))

# ---------------------------------------------------------------- 2. what the script makes
for k in mi.CANDIDATES:
    for s in (16, 48, 256):
        check(f"candidate {k} at {s} px is drawn the same twice",
              mi.render(k, s).tobytes() == mi.render(k, s).tobytes())

with tempfile.TemporaryDirectory() as tmp:
    mi.write(tmp)
    _, again = ico_images(Path(tmp) / ICO.relative_to(REPO))
    for s in mi.WINDOWS_SIZES:
        ok, why = close(ico[s][0], again[s][0])
        check(f"the .ico's {s} px image is what the script draws for candidate {mi.CHOSEN}", ok, why)
    for (k, img), (_, img2) in zip(icns, icns_entries(Path(tmp) / ICNS.relative_to(REPO))):
        ok, why = close(img, img2)
        check(f"the .icns entry {k} is what the script draws", ok, why)
    for rel in pngs:
        ok, why = close(Image.open(REPO / rel), Image.open(Path(tmp) / rel))
        check(f"{rel} is what the script draws", ok, why)
ok, why = close(ico[256][0], mi.render(mi.CHOSEN, 256))
check("and the committed files are of CHOSEN, not of another candidate", ok, why)

# ---------------------------------------------------------------- 3. where it is named
made = {}


def stand_in(name):
    def step(*args, **kw):
        made[name] = kw
        if name == "COLLECT":
            (Path(DIST) / kw["name"] / "_internal").mkdir(parents=True, exist_ok=True)
        return types.SimpleNamespace(name=kw.get("name"))
    return step


hooks = types.ModuleType("PyInstaller.utils.hooks")
hooks.collect_all = lambda package: ([], [], [])
for name, module in (("PyInstaller", types.ModuleType("PyInstaller")),
                     ("PyInstaller.utils", types.ModuleType("PyInstaller.utils")), ("PyInstaller.utils.hooks", hooks)):
    sys.modules[name] = module
for spec, step, want in ((REPO / "packaging" / "windows" / "scrapscrap-levels.spec", "EXE", ICO),
                         (REPO / "packaging" / "macos" / "scrapscrap-levels-mac.spec", "BUNDLE", ICNS)):
    made.clear()
    with tempfile.TemporaryDirectory() as DIST:
        ns = {"SPECPATH": str(spec.parent), "DISTPATH": DIST, "EXE": stand_in("EXE"), "COLLECT": stand_in("COLLECT"),
              "BUNDLE": stand_in("BUNDLE"), "PYZ": lambda *a, **k: object(),
              "Analysis": lambda *a, **k: types.SimpleNamespace(pure=[], scripts=[], binaries=[], datas=[])}
        exec(compile(spec.read_text(encoding="utf-8"), str(spec), "exec"), ns)
    icon = made.get(step, {}).get("icon")
    check(f"{spec.name} gives {step} the icon {want.name}", icon and Path(icon).resolve() == want.resolve(), icon)

os.environ.setdefault("SCRAPEDIT_DATA_ROOT", tempfile.mkdtemp())
sys.path.insert(0, str(REPO / "packaging" / "windows"))
import app as launcher  # noqa: E402

real = sys.platform
try:
    sys.platform = "win32"
    on_windows = launcher.window_icon()
    sys.platform = "darwin"
    on_mac = launcher.window_icon()
finally:
    sys.platform = real
check("on Windows the launcher passes the .ico to the window (webview.start icon=)",
      on_windows.get("icon") and Path(on_windows["icon"]).resolve() == ICO.resolve(), on_windows)
check("on a Mac it passes nothing (the bundle's .icns is the app's icon)", on_mac == {}, on_mac)
check("the .ico is among the page's static files, which both specs bundle",
      ICO.resolve().is_relative_to((REPO / "editor" / "static").resolve()))

for page in ("index.html", "play.html", "setup.html"):
    head = (REPO / "editor" / "static" / page).read_text(encoding="utf-8").split("</head>")[0]
    links = re.findall(r'<link rel="(icon|apple-touch-icon)" href="([^"]+)"', head)
    check(f"{page} links the 16 and 32 px icons and the 180 px touch icon",
          sorted(h for _, h in links) == ["/static/icon/icon-16.png", "/static/icon/icon-180.png",
                                          "/static/icon/icon-32.png"], links)
    check("and every icon it links is a file under editor/static", all(
        (REPO / "editor" / h.lstrip("/")).is_file() for _, h in links), links)

print(f"\n{'FAIL' if fails else 'PASS'}: {fails} failed")
sys.exit(1 if fails else 0)
