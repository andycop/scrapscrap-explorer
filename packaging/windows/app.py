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
"""
import os
import socket
import sys
import threading
import time
from pathlib import Path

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


def main():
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
        if getattr(server, "building_level", None):
            return window.create_confirmation_dialog(
                TITLE, f"The level {server.building_level} is still being built. Close anyway? The build will stop.")
        return True

    window = webview.create_window(TITLE, html=STARTING, width=1400, height=900, min_size=(900, 600))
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
