# SPDX-License-Identifier: GPL-3.0-or-later
"""Ask Steam to start the game, for the "Start SCRAPSCRAP" button shown once a level is in the game (POST
/api/game/start). Only ever on the user's click: nothing in the editor calls this by itself.

One fixed address, STEAM_URL, is handed to the operating system's own opener, which gives it to Steam (Steam registers
itself for steam: addresses when it is installed). Nothing a request sends is part of that address or of the command:
start() takes no address, and command() builds its command from STEAM_URL alone.

Why the server opens it and the page has no steam: link:
- the packaged Windows and Mac apps show the page in their own window, whose link guard (packaging/windows/app.py
  open_outside, packaging/macos/mac_app.py) hands only http and https addresses of other sites to the system and
  refuses every other scheme; that rule stays as it is;
- in a plain browser a steam: link gets the browser's own "open this application?" question and tells the page nothing,
  so the page could not say that Steam was not found.
Why not webbrowser.open, which the editor uses for web addresses: for an address that is not a web address it may hand
it to a web browser on Linux, and it does not say whether anything took it. The calls below are the ones it rests on
(os.startfile on Windows, open on macOS, xdg-open on Linux), used directly so a failure can be told to the user.

Per system:
  Windows  os.startfile(STEAM_URL), after a look in the registry for the steam: handler
  macOS    /usr/bin/open STEAM_URL (fails when no application takes steam: addresses)
  Linux    xdg-open STEAM_URL when a handler for steam: is registered (xdg-mime); else the steam program on the PATH
           with the address as its argument; else Steam was not found

SCRAPEDIT_NO_GAME_START (any value) switches it off: start() then answers "off" and runs nothing. It can only make
the editor do less; the tests' servers set it.
"""
import os
import shutil
import subprocess
import sys

STEAM_APP_ID = "5279840"                                 # SCRAPSCRAP on Steam (steamapps/appmanifest_5279840.acf)
STEAM_URL = f"steam://rungameid/{STEAM_APP_ID}"
WAIT_S = 8                                               # how long the opener may take to say it failed
OFF_ENV = "SCRAPEDIT_NO_GAME_START"


def _windows_handler():
    """True when Windows has a handler for steam: addresses (HKEY_CLASSES_ROOT\\steam), None when it cannot be told."""
    try:
        import winreg
    except ImportError:
        return None
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"steam\shell\open\command"))
        return True
    except OSError:
        return False


def _linux_handler(which=shutil.which, run=subprocess.run):
    """True when a desktop entry is registered for steam: addresses, None when it cannot be told (no xdg-mime)."""
    tool = which("xdg-mime")
    if not tool:
        return None
    try:
        r = run([tool, "query", "default", "x-scheme-handler/steam"], capture_output=True, text=True, timeout=WAIT_S)
    except Exception:                                    # noqa: BLE001
        return None
    return bool((r.stdout or "").strip())


def command(system=None, which=shutil.which, windows_handler=_windows_handler, linux_handler=None):
    """How this system is asked to open STEAM_URL: (kind, what), with kind
      "startfile"  what is the address, for os.startfile (Windows)
      "run"        what is a command that hands the address over and ends (its exit status says whether it worked)
      "spawn"      what is a command that may keep running (the steam program itself): started and left alone
      None         Steam was not found; what says why
    The address is always STEAM_URL: this function has no argument that could change it."""
    system = system or sys.platform
    if system.startswith("win"):
        if windows_handler() is False:
            return None, "Windows has no program registered for steam: addresses"
        return "startfile", STEAM_URL
    if system == "darwin":
        return "run", ["/usr/bin/open", STEAM_URL]
    has = (linux_handler or (lambda: _linux_handler(which)))()
    opener = which("xdg-open")
    if opener and has:
        return "run", [opener, STEAM_URL]
    steam = which("steam")
    if steam:
        return "spawn", [steam, STEAM_URL]
    if opener and has is None:                           # cannot tell: let the desktop decide
        return "run", [opener, STEAM_URL]
    return None, "no program is registered for steam: addresses and there is no steam program on the PATH"


def _popen(argv):
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    if os.name == "posix":
        kw["start_new_session"] = True                   # Steam and the game outlive the editor
    return subprocess.Popen(argv, **kw)                  # a list, never a shell line


def _open(kind, what):
    """Do what command() said. Returns None when the system took it, else why not."""
    if kind == "startfile":
        os.startfile(what)                               # noqa: S606 (the fixed address; Windows only)
        return None
    p = _popen(what)
    if kind == "spawn":
        return None
    try:
        rc = p.wait(WAIT_S)
    except subprocess.TimeoutExpired:                    # still handing it over: it was taken
        return None
    return None if rc == 0 else f"{os.path.basename(what[0])} ended with status {rc}"


def start(running=None, busy=None, system=None, opener=None, env=None, plan=None):
    """Ask Steam to start the game. Returns {"state": ..., "detail": technical line or ""}:
      "running"   the game already runs; nothing was started
      "busy"      an install or restore is still running; nothing was started
      "off"       switched off with SCRAPEDIT_NO_GAME_START; nothing was started
      "no_steam"  Steam was not found on this computer
      "failed"    the system refused or the opener failed
      "asked"     the address was handed to the system
    running(), busy(): the server's checks. opener(kind, what) and plan() stand in for _open and command in tests."""
    env = os.environ if env is None else env
    if busy and busy():
        return dict(state="busy", detail="")
    try:
        if running and running():
            return dict(state="running", detail="")
    except Exception:                                    # noqa: BLE001 (cannot tell: Steam itself will not start it twice)
        pass
    if env.get(OFF_ENV):
        return dict(state="off", detail=f"{OFF_ENV} is set")
    kind, what = (plan or (lambda: command(system)))()
    if kind is None:
        return dict(state="no_steam", detail=what)
    try:
        why = (opener or _open)(kind, what)
    except Exception as e:                               # noqa: BLE001
        why = f"{type(e).__name__}: {e}"
    if why:
        return dict(state="failed", detail=str(why)[:300])
    return dict(state="asked", detail="")
