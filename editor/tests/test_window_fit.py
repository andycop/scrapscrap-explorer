# SPDX-License-Identifier: GPL-3.0-or-later
"""The size and place the app's window opens at (packaging/windows/app.py opening_window): never larger than the
screen's work area, the wanted 1400 x 900 where that fits, never under the 900 x 600 minimum. The sizes are the
editor's own choices. No window, no pywebview and no game files are needed.

Run: python -I editor/tests/test_window_fit.py
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "packaging" / "windows"))
import app as launcher  # noqa: E402

fails = 0


def check(msg, ok, extra=None):
    global fails
    print(f"{'ok  ' if ok else 'FAIL'} {msg}" + ("" if ok or extra is None else f": {extra}"))
    fails += 0 if ok else 1


fit = launcher.opening_window
PLAIN = dict(width=1400, height=900)

check("the wanted size and the minimum are 1400 x 900 and 900 x 600",
      launcher.WINDOW_SIZE == (1400, 900) and launcher.WINDOW_LEAST == (900, 600))
check("work area not known: the wanted size and no place, as before", fit(None) == PLAIN, fit(None))
check("a large screen: the wanted size and no place, as before", fit((0, 0, 1920, 1032)) == PLAIN, fit((0, 0, 1920, 1032)))
check("a work area of exactly the wanted size: unchanged", fit((0, 0, 1400, 900)) == PLAIN)

got = fit((0, 0, 1280, 752))                             # a 1280 x 800 screen with a 48 pixel taskbar
check("1280 x 800 with a taskbar: the whole work area, at its corner", got == dict(width=1280, height=752, x=0, y=0), got)
got = fit((0, 0, 1366, 720))
check("1366 x 768 with a taskbar: full width, full height", got == dict(width=1366, height=720, x=0, y=0), got)
got = fit((0, 0, 1600, 852))
check("wide enough, not high enough: 1400 wide, centred across, full height", got == dict(width=1400, height=852, x=100, y=0), got)
got = fit((0, 48, 1280, 752))
check("a taskbar at the top: the window starts under it", got == dict(width=1280, height=752, x=0, y=48), got)
got = fit((-1280, 0, 1280, 984))
check("a screen left of the origin: placed on that screen", got == dict(width=1280, height=900, x=-1280, y=42), got)

got = fit((0, 0, 800, 560))
check("a work area under the minimum: the minimum, at the area's corner", got == dict(width=900, height=600, x=0, y=0), got)
got = fit((0, 0, 1000, 500))
check("under the minimum one way only", got == dict(width=1000, height=600, x=0, y=0), got)

got = fit((0, 0, 1920, 1032), scale=1.5)                 # 1920 x 1080 at 150%: 1280 x 688 of the window's pixels
check("display scaling 150% on 1920 x 1080: sized in the window's own pixels", got == dict(width=1280, height=688, x=0, y=0), got)
got = fit((0, 0, 1920, 1032), scale=1.25)                # 1536 x 825
check("display scaling 125% on 1920 x 1080", got == dict(width=1400, height=825, x=68, y=0), got)
check("display scaling 200% on 3840 x 2160: the wanted size", fit((0, 0, 3840, 2064), scale=2.0) == PLAIN)

for area in ((0, 0, 1280, 752), (0, 0, 1024, 728), (0, 0, 800, 560), (0, 0, 1600, 852), (100, 50, 1300, 700)):
    g = fit(area)
    inside = (g["width"] <= max(area[2], 900) and g["height"] <= max(area[3], 600) and g["x"] >= area[0] and g["y"] >= area[1]
              and (area[2] < 900 or g["x"] + g["width"] <= area[0] + area[2])
              and (area[3] < 600 or g["y"] + g["height"] <= area[1] + area[3]))
    check(f"work area {area}: the window lies inside it (where the minimum allows)", inside, g)

for bad in ((), (0, 0, 0, 0), (0, 0, -5, 700), ("a", 0, 1, 1), (0, 0, 1280), 7):
    check(f"an area that makes no sense ({bad!r}): the wanted size, no error", fit(bad) == PLAIN, fit(bad))
check("a scale of 0: the wanted size, no error", fit((0, 0, 1280, 752), scale=0) == PLAIN)

area, scale = launcher.screen_area()                     # no pywebview here, or no screen: it must not raise
check("screen_area never raises and answers (area or None, a scale)",
      (area is None or len(area) == 4) and isinstance(scale, float) and scale > 0, (area, scale))

print(f"\n{'FAIL' if fails else 'PASS'}: {fails} failed")
sys.exit(1 if fails else 0)
