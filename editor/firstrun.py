# SPDX-License-Identifier: GPL-3.0-or-later
"""First start: make the verified backup of the original game files, then the editor's base data.

The base data (editor/data/base) is read from the pristine copies of level2 and sharedassets2.assets. On a fresh
checkout neither exists yet, so on the first start:
  1. an existing verified backup is checked and used (never overwritten);
  2. without one, the game's two files are hashed, and only if they are the known shipped files are they copied into
     the backup folder with a SHA256SUMS file (installer.check_backup);
  3. the base data is exported from the backup.
When something is wrong (game folder missing, files modified or from an unknown game version, damaged backup) the
server still starts and the browser shows a setup page with the cause and the fix. The game path can be entered there.
"""
import json
import threading

import installer
import paths

_lock = threading.Lock()
STATE = dict(state="idle", kind=None, title="", message="", phase="", done=0, total=0)

KNOWN_BUILDS = f"The editor knows the files of {paths.builds_text()} of the game; other builds are not supported yet."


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


def _problem(kind, title, message):
    _set(state="problem", kind=kind, title=title, message=message, phase="")
    return dict(STATE)


def ensure_backup(phase=None, progress=None):
    """Verify the backup, or create it from matching game files. Returns None, or a (kind, title, message) problem."""
    pdir, gdir = paths.pristine_dir(), paths.game_data_dir()
    cfg = paths.display(paths.CONFIG_FILE)
    if (pdir / installer.SUMS).exists():
        try:
            installer.check_backup(create=False, progress=progress, phase=phase)
            return None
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
                    "The editor did not find SCRAPSCRAP in the usual Steam folders. Enter the path of the game's "
                    "scrapscrap_Data folder on the editor page and retry.")
        what = "does not exist" if not gdir.is_dir() else "does not contain level2 and sharedassets2.assets"
        return ("game_dir", "The game folder was not found",
                f"The game data folder {paths.display(gdir)} {what}. Enter the path of the game's scrapscrap_Data "
                "folder on the editor page and retry.")
    try:
        installer.check_backup(create=True, progress=progress, phase=phase)
        return None
    except installer.InstallError as e:
        if "not the shipped originals" in str(e):
            return ("modified", "The game files are not the ones the editor knows",
                    "The game's level2 and sharedassets2.assets do not match the shipped files the editor knows. They "
                    "may be modified (a custom level is installed), or the game was updated, or this is a game build "
                    f"the editor does not know yet. {KNOWN_BUILDS} Verify the game files in Steam (right-click the game, "
                    "Properties, Installed Files, Verify integrity), then retry. Nothing was changed.")
        return ("backup", "The backup could not be made", str(e))


def run(export):
    """Do the first-start work. export() writes the base data. Returns the final STATE (a copy)."""
    if not _lock.acquire(blocking=False):
        return dict(STATE)
    try:
        if not needed():
            _set(state="ok", kind=None, title="", message="", phase="")
            return dict(STATE)
        _set(state="running", kind=None, title="", message="", phase="Checking the game files", done=0, total=0)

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
        if p:
            return _problem(*p)
        phase("Reading the original game files (about 15 seconds)")
        try:
            export()
        except Exception as e:                      # noqa: BLE001 (reported to the user, not swallowed)
            import traceback
            traceback.print_exc()
            return _problem("export", "Reading the game files failed",
                            f"{type(e).__name__}: {e}. {KNOWN_BUILDS} Verify the game files in Steam, then retry.")
        _set(state="ok", phase="", title="", message="")
        return dict(STATE)
    finally:
        _lock.release()


def set_game_dir(text):
    """Store a new game_data_dir in config.json (other settings kept). Returns an error message or None."""
    from pathlib import Path
    p = Path(str(text).strip().strip('"')).expanduser()
    if not str(text).strip():
        return "Enter a folder."
    if p.is_dir() and p.name.lower() != "scrapscrap_data" and (p / "scrapscrap_Data").is_dir():
        p = p / "scrapscrap_Data"                 # the game folder itself was given
    if not p.is_dir():
        return f"{p} is not a folder."
    missing = [f for f in installer.FILES if not (p / f).exists()]
    if missing:
        return f"{p} does not contain {' and '.join(missing)}. Choose the game's scrapscrap_Data folder."
    f = paths.CONFIG_FILE
    cfg = paths.read_config_file(f) if f.exists() else {}
    cfg["game_data_dir"] = str(p.resolve())
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    tmp.replace(f)
    paths._cfg = None                              # re-read on next use
    return None
