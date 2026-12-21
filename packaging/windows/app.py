# SPDX-License-Identifier: GPL-3.0-or-later
r"""SCRAPSCRAP Levels: the level editor as a Windows app with its own window (unsigned).

This file only changes how the editor starts and is shown. It runs the unchanged editor server (editor/server.py,
main()) on this computer's loopback address in a background thread and shows its page in a pywebview window. Closing
the window ends the program, and the server with it.

Port: "--port N" on the command line (used as given; the app stops with a message if it is taken), else the port in
the editor's settings (config.json "port", 8765 by default) when it is free, else a free port the system gives. The
server is started with that port, so its local guard (Host and Origin) accepts exactly the address the window loads.

Physics worker processes: the physics runs in a pool of worker processes (tools/physics.py), started with the
"spawn" method on Windows. Frozen, a worker is this program again, started as "<exe> --multiprocessing-fork ...";
multiprocessing.freeze_support(), the first thing done below, turns such a start into a worker and never reaches the
window. The Box3D library is loaded from the game's own folder (tools/box3d.py), so nothing of it is bundled.

numba: in a frozen program numba caches compiled code in its per-user folder (%LOCALAPPDATA%\numba\Cache), keyed
on this program's exe; NUMBA_CACHE_DIR has no effect there because the frozen modules have no source file.

Data folder: before the editor is imported, dataroot.launcher_env() sets SCRAPEDIT_DATA_ROOT to the per-user folder
%LOCALAPPDATA%\SCRAPSCRAP Levels (unless SCRAPEDIT_DATA_ROOT or SCRAPEDIT_CONFIG is set), and editor/paths.py keeps
the settings, base data, game backup and levels there; logs/ and the window's storage (webview/) go there too. Every
copy and version of the app uses that one folder. When it has no settings yet and this copy has an earlier copy's
data beside it (config.json in the program's folder), the window asks once, then moves that data in
(editor/dataroot.py, adopt_earlier() here) before the editor starts. Run from source, nothing changes unless
SCRAPEDIT_DATA_ROOT is set.

One copy at a time: the lock in editor/onecopy.py, held in the data folder while the app runs. A second start brings
the running copy's window forward (or says it is open) and ends; a crashed copy holds no lock.

Output: a windowed app has no console, so everything the server prints goes to logs/app.log in the data folder
(LogFile: a few files of 2 MB at most).

Missing files: Windows' Extract All writes the program first and the libraries in _internal over the next 20 seconds
or so, while the app's folder already looks complete. A start in that time failed inside numpy with a traceback and
numpy's advice text. Now the launcher first compares the folder with the build's list of the app's files
(appfiles.py, milliseconds), and the first large imports (the editor server and the window library) are wrapped
(load()): either way a frozen app that cannot load its own files shows one plain message (MISSING_FILES) in a small
window, writes the technical detail to the log, and ends with exit code 1 (cannot_start()).

Helper runs: editor/selfcheck.py checks a new game version in a child process started as
"<python> -I <path>/selfcheck.py --inner ...". Frozen, sys.executable is this program, so such a call arrives here
and is run as that module, with no window.

Outside links: the window shows only the editor's own page. A link to another site (target=_blank or not) is
opened in the user's default browser, only for an http or https address and only when the user clicked it; any
other address is refused, and the window never leaves the editor's page nor opens a second window. See
guard_links().

Downloads (the level export) are allowed: each asks where to save in a Save dialog. See main().

Start page: the window opens the editor's own address ("/", on the port picked once any move is done), which is the player page once the editor is set up (and
the first-start page before). The player page's QUIT closes the window through PageApi.quit, the one function this
window gives its page (window.pywebview.api.quit); a normal browser has none, so the page hides QUIT there.
"""
import io
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

TITLE = "SCRAPSCRAP Levels"
FROZEN = bool(getattr(sys, "frozen", False))

if not FROZEN:                                           # from source: python packaging/windows/app.py
    _repo = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(_repo / "editor"), str(_repo / "tools"), str(_repo / "scrapworld" / "src")]


def _std_streams(log_path=None):
    """A windowed program may have no stdout or stderr. Use the handles it was given (pipes from a parent), else the
    log file, else a sink."""
    for name, fd in (("stdout", 1), ("stderr", 2)):
        if getattr(sys, name) is not None:
            continue
        stream = None
        try:
            stream = open(fd, "w", encoding="utf-8", errors="replace", buffering=1, closefd=False)
            stream.write("")
        except (OSError, ValueError):
            stream = None
        if stream is None and log_path is not None:
            stream = open(log_path, "a", encoding="utf-8", errors="replace", buffering=1)
        setattr(sys, name, stream or open(os.devnull, "w"))


def helper_run(argv):
    """True if argv is a helper call ("-I <name>.py args..."): run that module as __main__ and exit."""
    if len(argv) >= 3 and argv[1] == "-I" and argv[2].lower().endswith(".py"):
        import runpy
        _std_streams()
        mod = Path(argv[2]).stem
        sys.argv = [argv[2]] + argv[3:]
        try:
            runpy.run_module(mod, run_name="__main__", alter_sys=True)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
            sys.stdout.flush()
            os._exit(code)
        sys.stdout.flush()
        os._exit(0)
    return False


MISSING_FILES = (f"{TITLE} could not start because some of its files are missing or not complete.\n\n"
                 "If the zip is still being unpacked, wait until that has finished (the app's folder can look "
                 "complete before every file is in it), then start the app again.\n\n"
                 "If it still does not start, unpack the zip again into a new folder.")


def bundle_dirs():
    """(the app's folder, its _internal folder) of the frozen app."""
    return Path(sys.executable).resolve().parent, Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))


def alert(text):
    """One small window with text and an OK button, made with what the system has, before anything of the app's own
    libraries is loaded: on Windows the system's message box (user32, through ctypes, whose two files Extract All
    writes among the first), on macOS an alert (onecopy.tell, osascript)."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x30 | 0x10000)   # MB_ICONWARNING, MB_SETFOREGROUND
            return
        except Exception:                                # noqa: BLE001 (then as below)
            pass
    import onecopy
    onecopy.tell(TITLE, text)


def cannot_start(detail, log_dir=None):
    """The app cannot load its own files: the detail goes to the log (opened here if it is not yet, and if it cannot
    be, the message still shows), the user sees MISSING_FILES only, and the program ends with exit code 1."""
    if log_dir is not None and not isinstance(sys.stdout, LogFile) and (FROZEN or sys.stdout is None):
        try:
            sys.stdout = sys.stderr = LogFile(log_dir)
        except OSError:
            _std_streams()
    try:
        print(f"\n--- {TITLE} {time.strftime('%Y-%m-%d %H:%M:%S')}: cannot start, some of its files are missing or "
              f"not complete\n{detail}", flush=True)
    except Exception:                                    # noqa: BLE001 (nowhere to write: the message still shows)
        pass
    alert(MISSING_FILES)
    os._exit(1)


def load(name):
    """Import one of the app's large modules (the editor server with numpy and the rest; the window library). In the
    frozen app an ImportError or OSError here means its files are not all there (a DLL that cannot be found):
    cannot_start() says so plainly. Run from source it is raised as it is."""
    import importlib
    try:
        return importlib.import_module(name)
    except (ImportError, OSError):
        if not FROZEN:
            raise
        import traceback
        cannot_start(traceback.format_exc().rstrip())


def pick_port(preferred):
    """The preferred port if nothing listens on it and it can be held, else a free port from the system."""
    for p in (preferred, 0):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("127.0.0.1", p))
            return s.getsockname()[1]
        except OSError:
            continue
        finally:
            s.close()
    raise RuntimeError("no free port")


def wait_for_port(port, timeout=120):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.1)
    return False


STARTING = ("<!DOCTYPE html><html><body style='font-family:Segoe UI,sans-serif;background:#1e1e1e;color:#ddd;"
            "display:flex;align-items:center;justify-content:center;height:90vh'><p>Starting the level editor...</p>"
            "</body></html>")


def port_arg(argv):
    """The N of "--port N" in argv, or None."""
    for i, a in enumerate(argv[1:-1], 1):
        if a == "--port":
            try:
                return int(argv[i + 1])
            except ValueError:
                return None
    return None


def _origin(url):
    """(scheme, host:port) of an http or https URL, lower case, or None."""
    try:
        p = urlsplit(str(url).strip())
    except ValueError:
        return None
    scheme = p.scheme.lower()
    if scheme not in ("http", "https") or not p.netloc:
        return None
    return scheme, p.netloc.lower()


def stays_in_window(url, home):
    """True for an address the window may show itself: the editor's own page (same origin as home), or the
    window's own start and error pages (about: and the data: page pywebview loads its HTML as), or a blob: address
    the editor's page made itself (the level export)."""
    s = str(url).strip().lower()
    if s.startswith(("about:", "data:")):
        return True
    if s.startswith("blob:"):
        url = str(url).strip()[5:]
    return _origin(url) is not None and _origin(url) == _origin(home)


def open_outside(url, home, user_initiated, opener=None):
    """Open url in the default browser if it is an http or https address of another site and the user clicked it.
    Returns True if it was handed to the browser. Anything else (file:, other schemes, the editor's own address,
    a request no click made) is refused and only noted in the log."""
    o = _origin(url)
    if o is None or o == _origin(home) or not user_initiated:
        why = "not an http or https address of another site" if o is None or o == _origin(home) else "not a click"
        print(f"link: refused ({why}): {str(url)[:20]}...", flush=True)
        return False
    open_url = opener or (lambda u: threading.Thread(target=webbrowser.open, args=(u,), daemon=True).start())
    open_url(str(url).strip())
    print(f"link: opened {o[0]}://{o[1]}/... in the default browser", flush=True)
    return True


def guard_links(home, opener=None):
    """Route outside links to the default browser in pywebview's WebView2 window (pywebview 6.2.1).

    pywebview's own handler (webview/platforms/edgechromium.py, EdgeChrome.on_new_window_request) hands any address
    of a new-window request to webbrowser.open, whatever its scheme, and its navigation handler lets the window
    itself go to any address. Both are replaced here, before the window is made: a new-window request never opens a
    window, a navigation away from the editor's page is cancelled, and either goes to open_outside(). home is the
    editor's address, or a function giving it (the port is chosen after the window opens).
    Returns False (and changes nothing) where that module or those handlers are missing."""
    try:
        from webview.platforms import edgechromium as ec
        cls = ec.EdgeChrome
        own_nav = cls.on_navigation_start
        cls.on_new_window_request                        # noqa: B018 (present in the pinned version)
    except Exception as e:                               # noqa: BLE001
        print(f"links: no guard ({type(e).__name__}: {e})", flush=True)
        return False

    def at():
        return home() if callable(home) else home

    def on_new_window_request(self, sender, args):
        args.Handled = True                              # no second window, and the request is not loaded here
        open_outside(str(args.Uri), at(), bool(args.IsUserInitiated), opener)

    def on_navigation_start(self, sender, args):
        url = str(args.Uri)
        if not stays_in_window(url, at()):
            args.Cancel = True                           # the window stays on the editor's page
            open_outside(url, at(), bool(args.IsUserInitiated), opener)
            return
        own_nav(self, sender, args)

    cls.on_new_window_request = on_new_window_request
    cls.on_navigation_start = on_navigation_start
    print("links: outside links go to the default browser (the window keeps to the editor's page)", flush=True)
    return True


_window = None                                           # the app's window, for PageApi (kept off the API object itself)


class PageApi:
    """What the page in this window may call (window.pywebview.api). Only quit."""

    def quit(self, force=False):
        """Close the app (the player page's QUIT), as closing the window does: while a level is being built, the build
        is cancelled first and the window closes once it has stopped, with no question (window_closing). force: no
        longer used (pages before this one asked first, then sent it)."""
        server = sys.modules.get("server")
        if _window is not None and getattr(server, "building_level", None) and not _forced:
            stop_build_then_close(_window, server)       # not destroy(): window_closing would refuse it, and pywebview
        elif _window is not None:                        # 6.2.1 releases its script wait even after a refused close
            _window.destroy()
        return {"closing": True}


_forced = False                                          # True once the window may close at once
_moving = False                                          # True while data of an earlier copy is being moved
_stopping = False                                        # True while a closing window waits for its build to stop
STOP_WAIT = 60                                           # seconds it waits at most (the editor's choice; a cancelled
                                                         # build stops at its next safe point, within seconds)


def window_closing(window):
    """The window is about to close (its close button, Alt+F4, or the page's QUIT): True lets it close.

    While the data of an earlier copy is moved: asks first (nothing is lost; the next start finishes the move).
    While a level is being built: no question (building it again brings back all it had done). The build is
    cancelled as the build window's Cancel does, and the window closes once it has stopped, so the level's last build
    stays as it was and nothing half-written is left in its folder (stop_build_then_close)."""
    if _moving:
        return window.create_confirmation_dialog(
            TITLE, "The editor is still moving your levels and settings. Close anyway? Nothing is lost: the move "
                   "goes on when you start the app again.")
    server = sys.modules.get("server")
    if getattr(server, "building_level", None) and not _forced:
        stop_build_then_close(window, server)
        return False
    return True


def stop_build_then_close(window, server, wait=None):
    """Cancel the build that runs and close the window once it has stopped, on a thread of its own (the window's
    closing event must answer at once). A second close meanwhile changes nothing. From the first moment the server
    starts no new build (server.refuse_builds), so the wait cannot be for one build and the close over another. After
    wait seconds (STOP_WAIT) it closes anyway: the editor then cleans up at its next start, as after any build that
    was cut off."""
    global _stopping
    if _stopping:
        return
    _stopping = True
    refuse = getattr(server, "refuse_builds", None)
    if refuse is not None:                               # no new build from here on: the window is closing, and a
        refuse()                                         # build started now (TRY AGAIN) would be closed over
    wait = STOP_WAIT if wait is None else wait
    name = getattr(server, "building_level", None)
    print(f"window: closing; cancelling the build of {name} first", flush=True)
    try:
        window.set_title(f"{TITLE}: stopping the build...")   # the window stays a moment: say why
    except Exception:
        pass

    def run():
        global _forced
        t = time.monotonic()
        try:
            server.cancel_build()
            while getattr(server, "building_level", None) and time.monotonic() - t < wait:
                time.sleep(0.1)
            print(f"window: the build {'stopped' if not getattr(server, 'building_level', None) else 'did not stop'} "
                  f"({time.monotonic() - t:.1f} s); closing", flush=True)
        finally:
            _forced = True
            window.destroy()

    threading.Thread(target=run, name="close after the build", daemon=True).start()


class LogFile(io.TextIOBase):
    """Where a windowed app's output goes: logs/app.log, kept to LOG_LIMIT bytes; a full log is renamed app.1.log and
    older ones move up to app.<LOG_KEEP>.log, the oldest is dropped (the editor's choice: at most about 8 MB of logs).
    The limit counts the bytes the file gets: a line ending is written as LINE_END (two bytes on Windows), and a
    character can take several bytes.
    The editor never writes the site pairing's token, device codes or the settings' contents to its output."""

    def __init__(self, folder, limit=None, keep=None):
        self.folder, self.limit, self.keep = Path(folder), limit or LOG_LIMIT, keep or LOG_KEEP
        self.folder.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._fh = None
        self._open()
        if self._size >= self.limit:
            self._rotate()

    def _open(self):
        # newline: said outright (it is what a text file does by itself), so that _bytes counts what is written
        self._fh = open(self.folder / "app.log", "a", encoding="utf-8", errors="replace", buffering=1, newline=LINE_END)
        self._size = self._fh.tell()

    @staticmethod
    def _bytes(s):
        """The bytes s takes in the file: each "\n" is written as LINE_END, the rest as UTF-8."""
        return len(s.encode("utf-8", "replace")) + s.count("\n") * (len(LINE_END) - 1)

    def _rotate(self):
        self._fh.close()
        for i in range(self.keep, 0, -1):
            src = self.folder / ("app.log" if i == 1 else f"app.{i - 1}.log")
            try:
                os.replace(src, self.folder / f"app.{i}.log")
            except OSError:
                pass
        self._open()

    def write(self, s):
        with self._lock:
            n = self._bytes(s)
            if self._size + n > self.limit and self._size:
                self._rotate()
            self._fh.write(s)
            self._size += n
        return len(s)

    def flush(self):
        with self._lock:
            if not self._fh.closed:
                self._fh.flush()

    def close(self):
        with self._lock:
            self._fh.close()
        super().close()

    def writable(self):
        return True

    @property
    def encoding(self):                                  # as a real text file has, for code that reads it
        return "utf-8"

    @property
    def errors(self):
        return "replace"

    @property
    def buffer(self):
        return self._fh.buffer

    def fileno(self):
        return self._fh.fileno()


LOG_LIMIT, LOG_KEEP = 2 << 20, 3
LINE_END = os.linesep                                    # what a line ending is written as in the log ("\r\n" on Windows)


def page(text):
    """A plain page of the window's own (before the editor answers)."""
    import html
    body = "".join(f"<p>{html.escape(t)}</p>" for t in text.split("\n\n"))
    return ("<!DOCTYPE html><html><body style='font-family:Segoe UI,sans-serif;background:#1e1e1e;color:#ddd;"
            "display:flex;align-items:center;justify-content:center;height:90vh'><div style='max-width:46em'>"
            f"{body}</div></body></html>")


def adopt_earlier(window, plan):
    """Move the data of an earlier copy into the data folder (editor/dataroot.py), after asking. Returns False when the
    editor must not start (the move stopped; the next start finishes it)."""
    global _moving
    import dataroot
    if plan.get("refused"):
        print(f"data: earlier copy's data left in place: {plan['refused']}", flush=True)
        if plan.get("stop"):
            window.load_html(page(f"The editor stopped: {plan['refused']}"))
            return False
        dataroot_tell(f"The editor found settings of an earlier copy beside this app but left them where they are: "
                      f"{plan['refused']} It starts without them.")
        return True
    if not plan.get("resume"):
        window.load_html(page("Moving your levels and settings from the earlier copy of the app: please answer the "
                              "question in the small window."))
        if not window.create_confirmation_dialog(TITLE, dataroot.question(plan)):
            print(f"data: the user chose to leave the earlier copy's data in {plan['old_dir']}", flush=True)
            return True
    print(f"data: moving the earlier copy's data from {plan['old_dir']} to {plan['root']}"
          f"{' (finishing an interrupted move)' if plan.get('resume') else ''}", flush=True)
    _moving = True
    try:
        say = lambda t: (print(f"data: {t}", flush=True),
                         window.load_html(page(f"{t}...\n\nMoving your levels and settings to {plan['root']}. "
                                               "Please wait; the editor opens when it is done.")))
        notes = dataroot.adopt(plan, say=say)
    except (dataroot.AdoptError, OSError) as e:
        print(f"data: the move stopped: {type(e).__name__}: {e}", flush=True)
        window.load_html(page(f"Moving your levels and settings stopped: {e}\n\nNothing was lost. Close the app and "
                              "start it again to finish the move."))
        return False
    finally:
        _moving = False
    for n in notes:
        print(f"data: {n}", flush=True)
    import paths                                         # imported before the move: read the moved settings and the
    paths._cfg = None                                    # game versions this editor checked (data/builds.json) now
    paths.load_local_builds()
    paths._pb_cache.clear()
    print("data: move done", flush=True)
    return True


def dataroot_tell(text):
    import onecopy
    onecopy.tell(TITLE, text)


WINDOW_SIZE = (1400, 900)                                # the size the window opens at where the screen allows it
WINDOW_LEAST = (900, 600)                                # the smallest the window can be made (the editor's choice)


def opening_window(area, scale=1.0, want=WINDOW_SIZE, least=WINDOW_LEAST):
    """How the window opens, as arguments for webview.create_window: {"width", "height"} and, only when the size had
    to be reduced, "x" and "y". area: the screen's work area (x, y, width, height), the part not taken by a taskbar,
    in the screen's own pixels, or None when it is not known; scale: screen pixels per pixel of the window's sizes
    (1.5 at a display scaling of 150%). The window is never larger than the work area and never smaller than least;
    reduced, it is centred in the work area, and on a work area smaller than least it starts at the area's top left
    corner so that its title bar can be reached. Where the wanted size fits, or the area is not known, the answer is
    the wanted size and no place: the window opens as it did before."""
    plain = dict(width=int(want[0]), height=int(want[1]))
    try:
        ax, ay, aw, ah = (int(v / scale) for v in area)
    except (TypeError, ValueError, ZeroDivisionError):
        return plain
    if aw <= 0 or ah <= 0:
        return plain
    w = max(int(least[0]), min(int(want[0]), aw))
    h = max(int(least[1]), min(int(want[1]), ah))
    if (w, h) == (plain["width"], plain["height"]):
        return plain
    return dict(width=w, height=h, x=ax + max(0, (aw - w) // 2), y=ay + max(0, (ah - h) // 2))


def screen_area():
    """(the main screen's work area (x, y, width, height), its scale) for opening_window, or (None, 1.0) where
    pywebview does not give a work area (it gives one on Windows only: Screen.frame is the WorkingArea there) or
    anything about the screens cannot be read."""
    try:
        scale = 1.0
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()    # as pywebview does when it makes the window: real pixels
            scale = ctypes.windll.user32.GetDpiForSystem() / 96 or 1.0
        import webview
        screens = list(webview.screens)
        s = next((s for s in screens if s.x == 0 and s.y == 0), screens[0])
        f = s.frame
        return (int(f.X), int(f.Y), int(f.Width), int(f.Height)), scale
    except Exception:                                    # noqa: BLE001 (then the window opens as it always did)
        return None, 1.0


def window_icon():
    """{"icon": path} for webview.start on Windows, else {}. Without it pywebview 6.2.1 gives the window the program's
    own icon through ExtractIconW (webview/platforms/winforms.py), one 32 px image that Windows shrinks for the title
    bar; with the .ico's path it loads the file with .NET's Icon class, so the title bar can take the .ico's own
    16 px drawing. The Mac app's icon is the bundle's (app.icns in the Mac spec): nothing is passed there."""
    if sys.platform != "win32":
        return {}
    import paths
    path = paths.static_dir() / "icon" / "app.ico"       # the page's static files, bundled with the app
    return {"icon": str(path)} if path.is_file() else {}


def main(link_guard=None, on_window=None):
    """link_guard: another system's launcher gives its own guard_links (packaging/macos/mac_app.py); Windows uses
    guard_links() above. on_window: called with the window once it is made and before it shows, for a setting of
    that system's own web view (tab_to_buttons_cocoa in packaging/macos/mac_app.py)."""
    global _window
    t0 = time.monotonic()
    asked = port_arg(sys.argv)
    import appfiles
    missing = appfiles.check(*bundle_dirs()) if FROZEN else None   # first: are the app's own files all there?
    import dataroot
    root = dataroot.launcher_env(FROZEN)                 # packaged: SCRAPEDIT_DATA_ROOT, a per-user folder
    import paths                                         # the editor's settings file (in the data folder)
    home = paths.CONFIG_FILE.parent
    log_dir = home / "logs"
    if missing:
        cannot_start(missing, log_dir)                   # before the lock, the server and the window
    if FROZEN or sys.stdout is None:
        sys.stdout = sys.stderr = LogFile(log_dir)
    print(f"\n--- {TITLE} start {time.strftime('%Y-%m-%d %H:%M:%S')} (frozen={FROZEN}, data folder {home})", flush=True)

    import onecopy
    guard = onecopy.Guard(home)
    if not guard.acquire():
        other = guard.running()
        print(f"--- another copy is running (pid {other.get('pid')}, {other.get('url')}); this one ends", flush=True)
        if not onecopy.bring_to_front(other.get("pid"), TITLE):
            onecopy.tell(TITLE, onecopy.second_start_text(TITLE, home))
        os._exit(0)

    plan = None
    if FROZEN and root and paths.CONFIG_FILE == root / "config.json":
        plan = dataroot.adoption_plan(paths.APP_DIR, root)   # data an earlier copy kept beside this program
    failed, state = [], {}

    def start_server():
        """Pick the port and start the unchanged editor server in a thread (after any move: it reads the settings)."""
        if asked:
            port = asked                                 # server.main reports it if the port is taken
        else:
            try:
                preferred = int(paths.config().get("port", 8765))
            except Exception:                            # noqa: BLE001 (server.main reports a bad settings file)
                preferred = 8765
            port = pick_port(preferred)
        server = load("server")                          # the unchanged editor server (numpy and the rest)
        sys.argv = [sys.argv[0], "--port", str(port), "--no-browser"]

        def run_server():
            try:
                server.main()
            except SystemExit as e:                      # main() exits on a broken settings file
                failed.append(f"the editor stopped (exit {e.code}); see {log_dir / 'app.log'}")
            except Exception as e:                       # noqa: BLE001
                import traceback
                traceback.print_exc()
                failed.append(f"{type(e).__name__}: {e}")

        threading.Thread(target=run_server, name="editor-server", daemon=True).start()
        return port

    webview = load("webview")                            # the window library (pythonnet on Windows)
    # Downloads: the editor's "Export level" is a blob: link with a download attribute made by its own page. pywebview
    # 6.2.1 cancels every download unless ALLOW_DOWNLOADS is on (webview/platforms/edgechromium.py,
    # EdgeChrome.on_download_starting); with it on, that handler asks where to save in a Save dialog (Downloads
    # folder first) and cancels if the user closes it.
    webview.settings["ALLOW_DOWNLOADS"] = True

    def serve():
        state["t1"] = time.monotonic()
        state["port"] = start_server()
        state["url"] = f"http://127.0.0.1:{state['port']}/"
        guard.announce(state["url"])

    if not plan:
        serve()                                          # nothing to move: the editor starts at once, as before

    def show(window):
        if plan:
            if not adopt_earlier(window, plan):
                return
            serve()
        t1, port, url = state["t1"], state["port"], state["url"]
        while not failed and not wait_for_port(port, timeout=1):
            if time.monotonic() - t1 > 120:
                failed.append("the editor did not answer within 2 minutes")
        if failed:
            window.load_html(f"<p style='font-family:sans-serif'>The level editor could not start: {failed[0]}</p>")
            return
        print(f"window: loading {url} ({time.monotonic() - t0:.1f} s after launch)", flush=True)
        window.load_url(url)

    def closing():
        return window_closing(window)

    if link_guard is not None:
        link_guard(lambda: state.get("url", "http://127.0.0.1:0/"))
    elif sys.platform == "win32":
        guard_links(lambda: state.get("url", "http://127.0.0.1:0/"))   # outside links: default browser
    area, scale = screen_area()
    opening = opening_window(area, scale)                # never larger than the screen's work area
    print(f"window: opens {opening} (work area {area}, scale {scale:g})", flush=True)
    window = _window = webview.create_window(TITLE, html=STARTING, min_size=WINDOW_LEAST, js_api=PageApi(), **opening)
    window.events.closing += closing
    if on_window is not None:
        on_window(window)                                # another system's own setting of the window
    storage = home / "webview"                           # keeps the page's own memory (last level, author name)
    webview.start(show, window, private_mode=False, storage_path=str(storage), **window_icon())
    print(f"--- {TITLE} closed", flush=True)
    guard.release()
    os._exit(0)                                          # ends the server thread and any helper threads with it


if __name__ == "__main__":
    if FROZEN:
        import multiprocessing
        multiprocessing.freeze_support()                 # a physics worker start runs the worker here and exits
    helper_run(sys.argv)
    main()
