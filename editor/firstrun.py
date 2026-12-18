# SPDX-License-Identifier: GPL-3.0-or-later
"""First start: make the verified backup of the original game files, then the editor's base data.

The base data (editor/data/base) is read from the pristine copies of level2 and sharedassets2.assets. On a fresh
checkout neither exists yet, so on the first start:
  1. an existing verified backup is checked and used (never overwritten);
  2. without one, the game's two files are hashed, and only if they are the known shipped files are they copied into
     the backup folder with a SHA256SUMS file (installer.check_backup);
  3. the base data is exported from the backup.
A game version the editor does not know, with no backup yet, is set up the way a Steam update is (gamesetup.py) when
its files are Steam's own (depot manifest): backup-<build>, the self-checks, recorded as checked on this computer, base
data. When the game was updated past an existing backup, the page offers that same setup (run(export, set_up=True));
the old backup is kept.
Nothing is copied before the user agrees: when the first start would make the backup (no backup yet, the game files
found), the server does not start it by itself but shows what it is about to do (plan(), state "waiting") and waits
for the page's button (POST /api/setup). Without a backup to make (one is there already, or the game was not found)
it starts at once, as it only checks, reads or reports.
When something is wrong (game folder missing, files modified or from an unknown game version, damaged backup) the
server still starts and the browser shows a setup page with the cause and the fix. The game path can be entered there.
"""
import json
import shutil
import threading
from pathlib import Path

import installer
import paths

_lock = threading.Lock()
# offer: None, or {"build": Steam build} when the page can run the setup for that game version (POST /api/setup with
# {"set_up": true}); setup_build: the version being set up while state is "running"; plan: what the first start is
# about to do while state is "waiting" (plan())
STATE = dict(state="idle", kind=None, title="", message="", phase="", done=0, total=0, offer=None, setup_build=None,
             plan=None)
VERIFY = "Verify the game files in Steam (right-click the game, Properties, Installed Files, Verify integrity)"


def known_builds():
    return f"The editor knows the files of {paths.builds_text()} of the game; other builds are not supported yet."


_fmt = {}


def base_format(meta_file):
    """The format version of a base data meta.json (0 if it cannot be read), cached by file time and size."""
    try:
        st = meta_file.stat()
    except OSError:
        return 0
    key = (str(meta_file), st.st_mtime_ns, st.st_size)
    if key not in _fmt:
        try:
            v = json.loads(meta_file.read_text(encoding="utf-8")).get("format", 1)
        except (OSError, ValueError, AttributeError):
            v = 0
        _fmt.clear()
        _fmt[key] = v if isinstance(v, int) and not isinstance(v, bool) else 0
    return _fmt[key]


def needed():
    """True while the editor has no base data yet, or only base data of an older version (exported again then)."""
    f = paths.base_dir() / "meta.json"
    return not f.exists() or base_format(f) < paths.BASE_FORMAT


def _set(**kw):
    STATE.update(kw)


def result_file():
    """Why the last first start stopped (data/first_start.json beside the settings), for the tests' SKIP messages.
    Removed when a first start completes."""
    return paths.CONFIG_FILE.parent / "data" / "first_start.json"


def _record(problem=None):
    try:
        f = result_file()
        if problem is None:
            f.unlink(missing_ok=True)
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(problem, indent=1) + "\n", encoding="utf-8")
    except OSError:
        pass                                       # only a hint for the tests; the page shows the problem anyway


def _ok():
    _set(state="ok", kind=None, title="", message="", phase="", offer=None, setup_build=None, plan=None)
    _record(None)
    return dict(STATE)


def _problem(kind, title, message, offer=None):
    _set(state="problem", kind=kind, title=title, message=message, phase="", offer=offer, setup_build=None, plan=None)
    _record(dict(kind=kind, title=title, message=message))
    return dict(STATE)


def plan():
    """What the first start is about to do, for the page to show before anything is copied: None when it would copy
    nothing (not needed, a backup or backup files are there already, or the game files were not found: run() then only
    checks, reads or reports), else {"game_dir": the game's install folder, "game_data_dir", "copy_dir": the folder the
    backup goes into (pristine_dir's parent: backup, or backup-<build> for a game version the editor does not know),
    "size": bytes of the files to copy, "free": free bytes on that drive or None}. Reads only folder listings and
    file sizes."""
    if not needed():
        return None
    pdir, gdir = paths.pristine_dir(), paths.game_data_dir()
    if (pdir / installer.SUMS).exists() or any((pdir / f).exists() for f in installer.FILES):
        return None
    try:
        size = sum((gdir / f).stat().st_size for f in installer.FILES)
    except OSError:
        return None
    where = Path(pdir).resolve().parent
    d, free = where, None
    while not d.exists() and d != d.parent:
        d = d.parent
    try:
        free = shutil.disk_usage(d).free
    except OSError:
        pass
    return dict(game_dir=str(paths.install_dir(Path(gdir).resolve())), game_data_dir=str(Path(gdir).resolve()),
                copy_dir=str(where), size=size, free=free)


def wait(p):
    """Show plan p and wait for the page's button (POST /api/setup) before the first start runs."""
    _set(state="waiting", kind=None, title="", message="", phase="", done=0, total=0, offer=None, setup_build=None, plan=p)
    return dict(STATE)


def ensure_backup(phase=None, progress=None):
    """Verify the backup, or create it from matching game files. Returns None, or a (kind, title, message) problem.
    kind "update": the backup is fine but the game was updated past it; kind "unknown": no backup, and the game files
    are not shipped files the editor knows (run() then checks them with Steam)."""
    pdir, gdir = paths.pristine_dir(), paths.game_data_dir()
    cfg = paths.display(paths.CONFIG_FILE)
    if (pdir / installer.SUMS).exists():
        try:
            installer.check_backup(create=False, progress=progress, phase=phase)
            return None
        except installer.GameUpdated as e:
            return ("update", "SCRAPSCRAP was updated", str(e))
        except installer.InstallError as e:
            return ("backup", "The backup of the original game files is not usable",
                    f"{e} The backup folder is {paths.display(pdir)}. The editor never overwrites a backup; move that "
                    "folder away yourself, verify the game files in Steam, then retry.")
    if any((pdir / f).exists() for f in installer.FILES):
        return ("backup", "The backup folder holds unverified files",
                f"{paths.display(pdir)} contains game files but no {installer.SUMS}, so the editor cannot trust them as "
                "the originals. Move that folder away, then retry.")
    if not gdir.is_dir() or not all((gdir / f).exists() for f in installer.FILES):
        if not paths.game_dir_set():
            return ("game_dir", "The game folder was not found",
                    "The editor did not find SCRAPSCRAP in the usual Steam folders. Enter the path of "
                    f"{paths.choose_folder_hint()} on the editor page and retry.")
        what = "does not exist" if not gdir.is_dir() else "does not contain level2 and sharedassets2.assets"
        return ("game_dir", "The game folder was not found",
                f"The game data folder {paths.display(gdir)} {what}. Enter the path of {paths.choose_folder_hint()} "
                "on the editor page and retry.")
    try:
        installer.check_backup(create=True, progress=progress, phase=phase)
        return None
    except installer.NotOriginal as e:
        return ("unknown", "The game files are not the ones the editor knows", str(e))
    except installer.InstallError as e:
        return ("backup", "The backup could not be made", str(e))


def _why_steam(why):
    """gamesetup.adoptable's reason, with what to do: its "not Steam's own files" reason already says it."""
    return f"{why} {VERIFY}, then retry." if why.startswith("Steam's") else why


def _not_adoptable(why):
    """The problem shown when the game files are unknown and Steam does not vouch for them."""
    if why.startswith("Steam's"):
        return ("modified", "The game files are not the ones the editor knows",
                "The game's level2 and sharedassets2.assets are not shipped files the editor knows, the editor could "
                "not check them against Steam's own record of the installed version, and it has no saved copy of the "
                f"original files ({paths.display(paths.pristine_dir())} is empty or missing). If a level was put into "
                "the game with another copy of the editor, that copy keeps the original files: open it and use Restore "
                f"original, then retry here. Or: {_why_steam(why)} {known_builds()} Nothing was changed.")
    return ("modified", "The game files are not the ones the editor knows", f"{why} Nothing was changed.")


def _offer_update():
    """The problem shown when the game was updated past the backup: offer the setup, or say why it cannot run."""
    import gamesetup
    gdir = paths.game_data_dir()
    build, why = gamesetup.adoptable(gdir)
    old = paths.pristine_steam_build()
    if build:
        return _problem("update", f"SCRAPSCRAP was updated to Steam build {build}",
                        f"The editor's backup holds the original files of Steam build {old}, which no longer match the game. "
                        "Set the editor up for the new version: it keeps that backup, backs up and checks the new game "
                        "files (up to two minutes), then switches over. Nothing is changed until you start it.",
                        offer=dict(build=build))
    return _problem("update", "SCRAPSCRAP was updated",
                    f"The editor's backup holds the original files of Steam build {old}, which no longer match the game, "
                    f"and the new game files cannot be set up. {_why_steam(why)} Nothing was changed.")


def _set_up(export, busy=None):
    """Run the setup for the installed game version (gamesetup.run_now; it prints its own steps). Returns the final
    STATE."""
    import gamesetup
    build = gamesetup.adoptable(paths.game_data_dir())[0]
    _set(state="running", kind=None, title="", message="", offer=None, setup_build=build)
    try:
        j = gamesetup.run_now(export, busy=busy,           # done/total: steps, for the page's progress bar
                              on_step=lambda t: _set(phase=t, done=gamesetup.STEPS.index(t) + 1, total=len(gamesetup.STEPS)))
    except ValueError as e:
        return _problem("busy", "The setup could not start", f"The editor cannot set itself up now: {e}.")
    if j["state"] == "done":
        return _ok()
    problem, todo = j.get("problem") or "", j.get("todo") or ""
    if problem.startswith("The editor cannot use this game version yet"):
        return _problem("unsupported", "This game version is not supported yet",
                        f"The game is Steam build {j.get('build')} and its files are Steam's own, but the editor's checks "
                        f"on them failed. {problem.split(': ', 1)[-1]}. The new backup folder is kept and nothing else was "
                        "changed; a later version of the editor may support this game version.")
    if problem == "The game is running.":
        return _problem("game_running", "The game is running", "Close SCRAPSCRAP, then retry. Nothing was changed.")
    return _problem("setup", "The setup for this game version stopped", f"{problem} {todo}".strip())


def run(export, set_up=False, busy=None):
    """Do the first-start work. export() writes the base data. set_up: run the offered setup for an updated game
    (kind "update"); busy() as for gamesetup.start. Returns the final STATE (a copy)."""
    if not _lock.acquire(blocking=False):
        return dict(STATE)
    try:
        if not needed():
            return _ok()
        _set(state="running", kind=None, title="", message="", phase="Checking the game files", done=0, total=0,
             offer=None, setup_build=None, plan=None)

        def phase(t):
            _set(phase=t)
            print(f"[first start] {t}", flush=True)

        def progress(n):
            STATE["done"] += n

        try:
            sizes = [(paths.game_data_dir() / f).stat().st_size for f in installer.FILES]
            _set(total=2 * sum(sizes))
        except OSError:
            pass
        p = ensure_backup(phase=phase, progress=progress)
        if p and p[0] == "unknown":                 # a game version the editor does not know: set up if Steam vouches
            import gamesetup
            build, why = gamesetup.adoptable(paths.game_data_dir())
            if not build:
                return _problem(*_not_adoptable(why))
            phase(f"Setting up the editor for Steam build {build} of the game")
            return _set_up(export, busy)
        if p and p[0] == "update":
            if not set_up:
                return _offer_update()
            return _set_up(export, busy)
        if p:
            return _problem(*p)
        phase("Reading the original game files (about 15 seconds)")
        try:
            export()
        except Exception as e:                      # noqa: BLE001 (reported to the user, not swallowed)
            import traceback
            traceback.print_exc()
            return _problem("export", "Reading the game files failed",
                            f"{type(e).__name__}: {e}. {known_builds()} Verify the game files in Steam, then retry.")
        return _ok()
    finally:
        _lock.release()


def physics_line(av):
    """The first set-up's line about the physics, for the log and the page's More detail: av is the server's
    physics_check() answer (tools/physics_check.py). The set-up never waits on it and never fails for it."""
    try:
        if av.get("available"):
            return f"Physics: ready ({av.get('engine')})"
        return f"Physics: not available ({av.get('cause')}). {av.get('detail') or ''}".rstrip()
    except Exception:                               # noqa: BLE001 (an answer it cannot read)
        return "Physics: could not be checked"


def set_game_dir(text):
    """Store a new game_data_dir in config.json (other settings kept). Returns an error message or None."""
    from pathlib import Path
    p = Path(str(text).strip().strip('"')).expanduser()
    if not str(text).strip():
        return "Enter a folder."
    if p.is_dir() and not (p / "level2").exists():  # the game folder itself was given, or on macOS the app
        p = next((p / s for s in ("scrapscrap_Data", "scrapscrap.app/Contents/Resources/Data", "Contents/Resources/Data")
                  if (p / s / "level2").is_file()), p)
    if not p.is_dir():
        return f"{p} is not a folder."
    missing = [f for f in installer.FILES if not (p / f).exists()]
    if missing:
        return f"{p} does not contain {' and '.join(missing)}. Choose {paths.choose_folder_hint()}."
    f = paths.CONFIG_FILE
    cfg = paths.read_config_file(f) if f.exists() else {}
    cfg["game_data_dir"] = str(p.resolve())
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    paths.replace_retry(tmp, f)
    paths._cfg = None                              # re-read on next use
    return None
