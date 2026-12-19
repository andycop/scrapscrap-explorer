# SPDX-License-Identifier: GPL-3.0-or-later
"""Closing the app's window (packaging/windows/app.py window_closing, stop_build_then_close, PageApi.quit): with no
build it closes at once; while the data of an earlier copy is moved it asks first; while a level is being built it
asks nothing, cancels the build (server.cancel_build) and closes once the build has stopped, or after its wait when
the build does not stop; a second close meanwhile changes nothing; the player page's QUIT does the same. From the
moment the close begins the server is told to start no new build (server.refuse_builds), before the build is
cancelled, so none can start while the window waits to close; with no build running nothing is refused. A stand-in
window and server: no window, no pywebview and no game files are needed.

Run: python -I editor/tests/test_app_close.py
"""
import sys
import threading
import time
import types
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "packaging" / "windows"))
import app as launcher  # noqa: E402

fails = 0


def check(msg, ok, extra=None):
    global fails
    print(f"{'ok  ' if ok else 'FAIL'} {msg}" + ("" if ok or extra is None else f": {extra}"))
    fails += 0 if ok else 1


class Window:
    """What app.py asks of a pywebview window here."""

    def __init__(self, answer=True):
        self.answer, self.asked, self.titles = answer, [], []
        self.destroyed = threading.Event()

    def create_confirmation_dialog(self, title, message):
        self.asked.append(message)
        return self.answer

    def set_title(self, title):
        self.titles.append(title)

    def destroy(self):
        # pywebview closes through the window's closing event, which lets it close now
        if launcher.window_closing(self) is not False:
            self.destroyed.set()


def server(building=None, stops_after=0.3):
    """A stand-in for editor/server.py: a build of building that stops stops_after seconds after it is cancelled
    (None: never)."""
    s = types.ModuleType("server")
    s.building_level, s.cancels, s.refused, s.order = building, [], [], []

    def refuse_builds(why="closing"):
        s.refused.append(why)
        s.order.append("refuse")
    s.refuse_builds = refuse_builds

    def cancel_build(level=None):
        s.cancels.append(level)
        s.order.append("cancel")
        if stops_after is not None:
            threading.Timer(stops_after, lambda: setattr(s, "building_level", None)).start()
        return s.building_level
    s.cancel_build = cancel_build
    sys.modules["server"] = s
    return s


def fresh():
    launcher._forced = launcher._stopping = launcher._moving = False


fresh()
s = server(None)
w = Window()
check("no build: the window closes at once, nothing asked", launcher.window_closing(w) is True and not w.asked)
check("  and no build is refused", not s.refused)

fresh()
launcher._moving = True
w = Window(answer=False)
check("while the data of an earlier copy is moved: asked first, and the answer kept",
      launcher.window_closing(w) is False and len(w.asked) == 1 and "moving your levels" in w.asked[0])
launcher._moving = False

fresh()
s = server("seven-cranes", stops_after=0.3)
w = Window()
t0 = time.monotonic()
first = launcher.window_closing(w)
check("a build running: nothing asked, the window stays for now", first is False and not w.asked)
check("  new builds are refused from that moment (before the closing event has answered)", len(s.refused) == 1, s.refused)
check("  the title says why it stays", w.titles == [f"{launcher.TITLE}: stopping the build..."], w.titles)
second = launcher.window_closing(w)
check("  a second close meanwhile changes nothing", second is False and not w.asked)
closed = w.destroyed.wait(5)
check("  the build is cancelled once, and the window closes once it has stopped",
      closed and s.cancels == [None] and 0.25 < time.monotonic() - t0 < 3, (s.cancels, round(time.monotonic() - t0, 2)))
check("  builds were refused once, before the build was cancelled", s.order == ["refuse", "cancel"], s.order)

fresh()
s = server("seven-cranes", stops_after=None)
w = Window()
t0 = time.monotonic()
launcher.stop_build_then_close(w, s, wait=0.5)
closed = w.destroyed.wait(5)
check("a build that does not stop: the window closes anyway after the wait",
      closed and s.cancels == [None] and 0.45 < time.monotonic() - t0 < 3, round(time.monotonic() - t0, 2))
check("  the wait is a minute by default (the editor's choice)", launcher.STOP_WAIT == 60)

fresh()
server(None)
w = Window()
launcher._window = w
r = launcher.PageApi().quit()
check("QUIT, no build: the window closes at once", r == {"closing": True} and w.destroyed.is_set())

fresh()
s = server("four-piles", stops_after=0.3)
w = Window()
launcher._window = w
r = launcher.PageApi().quit()
check("QUIT during a build: no question, the build is cancelled and the window closes once it has stopped",
      r == {"closing": True} and not w.destroyed.is_set() and not w.asked and w.destroyed.wait(5) and s.cancels == [None])
check("  and new builds were refused first", s.order == ["refuse", "cancel"], s.order)

fresh()
s = server("four-piles", stops_after=0.3)
del s.refuse_builds                                      # (a server without it: the close goes on as before)
w = Window()
launcher.stop_build_then_close(w, s, wait=2)
check("a server that cannot refuse builds: the build is still cancelled and the window closes",
      w.destroyed.wait(5) and s.cancels == [None])

fresh()
s = server("four-piles", stops_after=0.3)
w = Window()
launcher._window = w
r = launcher.PageApi().quit(True)
check("QUIT with force (as pages before this one sent it): the same", r == {"closing": True} and w.destroyed.wait(5)
      and s.cancels == [None])
launcher._window = None
sys.modules.pop("server", None)

print(f"\n{'all passed' if not fails else f'{fails} failed'}")
sys.exit(1 if fails else 0)
