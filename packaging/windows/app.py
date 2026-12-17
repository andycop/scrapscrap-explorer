# SPDX-License-Identifier: GPL-3.0-or-later
r"""SCRAPSCRAP Levels: the level editor as a Windows app with its own window (beta packaging trial).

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

Output: a windowed app has no console, so everything the server prints goes to logs/app.log beside the settings file.

Helper runs: editor/selfcheck.py checks a new game version in a child process started as
"<python> -I <path>/selfcheck.py --inner ...". Frozen, sys.executable is this program, so such a call arrives here
and is run as that module, with no window.

Outside links: the window shows only the editor's own page. A link to another site (target=_blank or not) is
opened in the user's default browser, only for an http or https address and only when the user clicked it; any
other address is refused, and the window never leaves the editor's page nor opens a second window. See
guard_links().

Downloads (the level export) are allowed: each asks where to save in a Save dialog. See main().

Start page: the window opens the editor's own address ("/"), which is the player page once the editor is set up (and
the first-start page before). The player page's QUIT closes the window through PageApi.quit, the one function this
window gives its page (window.pywebview.api.quit); a normal browser has none, so the page hides QUIT there.
"""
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
    window, a navigation away from the editor's page is cancelled, and either goes to open_outside().
    Returns False (and changes nothing) where that module or those handlers are missing."""
    try:
        from webview.platforms import edgechromium as ec
        cls = ec.EdgeChrome
        own_nav = cls.on_navigation_start
        cls.on_new_window_request                        # noqa: B018 (present in the pinned version)
    except Exception as e:                               # noqa: BLE001
        print(f"links: no guard ({type(e).__name__}: {e})", flush=True)
        return False

    def on_new_window_request(self, sender, args):
        args.Handled = True                              # no second window, and the request is not loaded here
        open_outside(str(args.Uri), home, bool(args.IsUserInitiated), opener)

    def on_navigation_start(self, sender, args):
        url = str(args.Uri)
        if not stays_in_window(url, home):
            args.Cancel = True                           # the window stays on the editor's page
            open_outside(url, home, bool(args.IsUserInitiated), opener)
            return
        own_nav(self, sender, args)

    cls.on_new_window_request = on_new_window_request
    cls.on_navigation_start = on_navigation_start
    print(f"links: outside links go to the default browser (window kept on {home})", flush=True)
    return True


_window = None                                           # the app's window, for PageApi (kept off the API object itself)


class PageApi:
    """What the page in this window may call (window.pywebview.api). Only quit."""

    def quit(self, force=False):
        """Close the app. While a level is being built, only with force (the page asks first): returns
        {"building": name} instead."""
        import server
        name = getattr(server, "building_level", None)
        if name and force is not True:
            return {"building": name}
        global _forced
        _forced = True
        if _window is not None:
            _window.destroy()
        return {"closing": True}


_forced = False


def main():
    global _window
    t0 = time.monotonic()
    asked = port_arg(sys.argv)
    import paths                                         # the editor's own settings file (SCRAPEDIT_CONFIG or beside the program)
    log_dir = paths.CONFIG_FILE.parent / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "app.log"
    if FROZEN or sys.stdout is None:
        sys.stdout = sys.stderr = open(log_path, "a", encoding="utf-8", errors="replace", buffering=1)
    print(f"\n--- {TITLE} start {time.strftime('%Y-%m-%d %H:%M:%S')} (frozen={FROZEN})", flush=True)

    if asked:
        port = asked                                     # server.main reports it if the port is taken
    else:
        try:
            preferred = int(paths.config().get("port", 8765))
        except Exception:                                # noqa: BLE001 (server.main reports a bad settings file)
            preferred = 8765
        port = pick_port(preferred)
    url = f"http://127.0.0.1:{port}/"

    import server                                        # the unchanged editor server
    sys.argv = [sys.argv[0], "--port", str(port), "--no-browser"]
    failed = []

    def run_server():
        try:
            server.main()
        except SystemExit as e:                          # main() exits on a broken settings file
            failed.append(f"the editor stopped (exit {e.code}); see {log_path}")
        except Exception as e:                           # noqa: BLE001
            import traceback
            traceback.print_exc()
            failed.append(f"{type(e).__name__}: {e}")

    threading.Thread(target=run_server, name="editor-server", daemon=True).start()

    import webview
    # Downloads: the editor's "Export level" is a blob: link with a download attribute made by its own page. pywebview
    # 6.2.1 cancels every download unless ALLOW_DOWNLOADS is on (webview/platforms/edgechromium.py,
    # EdgeChrome.on_download_starting); with it on, that handler asks where to save in a Save dialog (Downloads
    # folder first) and cancels if the user closes it.
    webview.settings["ALLOW_DOWNLOADS"] = True

    def show(window):
        while not failed and not wait_for_port(port, timeout=1):
            if time.monotonic() - t0 > 120:
                failed.append("the editor did not answer within 2 minutes")
        if failed:
            window.load_html(f"<p style='font-family:sans-serif'>The level editor could not start: {failed[0]}</p>")
            return
        print(f"window: loading {url} ({time.monotonic() - t0:.1f} s after launch)", flush=True)
        window.load_url(url)

    def closing():
        """Ask before closing while a build runs (closing ends it; the editor recovers the level at its next start)."""
        if getattr(server, "building_level", None) and not _forced:   # QUIT on the page has asked already
            return window.create_confirmation_dialog(
                TITLE, f"The level {server.building_level} is still being built. Close anyway? The build will stop.")
        return True

    if sys.platform == "win32":
        guard_links(url)                                 # outside links: default browser, never this window
    window = _window = webview.create_window(TITLE, html=STARTING, width=1400, height=900, min_size=(900, 600),
                                             js_api=PageApi())
    window.events.closing += closing
    storage = paths.CONFIG_FILE.parent / "webview"       # keeps the page's own memory (last level, author name)
    webview.start(show, window, private_mode=False, storage_path=str(storage))
    print(f"--- {TITLE} closed", flush=True)
    os._exit(0)                                          # ends the server thread and any helper threads with it


if __name__ == "__main__":
    if FROZEN:
        import multiprocessing
        multiprocessing.freeze_support()                 # a physics worker start runs the worker here and exits
    helper_run(sys.argv)
    main()
