# SPDX-License-Identifier: GPL-3.0-or-later
"""Skip a test cleanly when the data it needs is not on this machine (base data, the pristine backup and the example
levels are made from or need the game files, and are not part of the source). Reads editor/config.json (or the file
named by SCRAPEDIT_CONFIG) if present, without writing anything."""
import json
import os
import sys
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent


def _cfg_path(key, default):
    f = config_file()
    cfg = json.loads(f.read_text(encoding="utf-8-sig")) if f.exists() else {}
    p = Path(cfg.get(key) or default).expanduser()
    return p if p.is_absolute() else (f.parent / p).resolve()


def config_file():
    """The settings file the editor would use: SCRAPEDIT_CONFIG if set, else editor/config.json."""
    return Path(os.environ["SCRAPEDIT_CONFIG"]).resolve() if os.environ.get("SCRAPEDIT_CONFIG") else EDITOR / "config.json"


def _with_paths(fn):
    """fn(paths) for the current settings, without leaving paths imported: tests set SCRAPEDIT_CONFIG after require(),
    and paths reads it once, when first imported."""
    was = "paths" in sys.modules
    if str(EDITOR) not in sys.path:
        sys.path.insert(0, str(EDITOR))
    import paths
    try:
        return fn(paths)
    finally:
        if not was:
            sys.modules.pop("paths", None)


def _base_dir():
    """(paths.base_dir(), paths.BASE_FORMAT) for the current settings ("data/base-{build}" names the game build)."""
    return _with_paths(lambda p: (p.base_dir(), p.BASE_FORMAT))


def game_dir():
    """The game's scrapscrap_Data folder as the editor finds it (an empty game_data_dir searches the Steam libraries)."""
    return _with_paths(lambda p: p.game_data_dir())


def require(test, base=True, pristine=False, examples=()):
    """Exit with a SKIP message (exit code 0) unless everything asked for exists."""
    missing = []
    if base:
        bdir, want = _base_dir()
        if not (bdir / "meta.json").exists():
            missing.append(f"the editor's base data ({bdir}, made from the game files on the editor's first start)")
        elif json.loads((bdir / "meta.json").read_text(encoding="utf-8")).get("format", 1) < want:
            missing.append(f"base data of the current version ({bdir} is older; the editor exports it again at its next start)")
    if pristine:
        pdir = _cfg_path("pristine_dir", "../backup")
        if not all((pdir / f).exists() for f in ("level2", "sharedassets2.assets", "SHA256SUMS")):
            missing.append(f"the verified backup of the original game files ({pdir})")
    for name in examples:
        if not (REPO / "levels" / "examples" / name).exists():
            missing.append(f"the example level levels/examples/{name}")
    if missing:
        print(f"SKIP  {test}: needs " + "; ".join(missing) + ". " + _first_start_hint())
        sys.exit(0)


def _first_start_hint():
    """Why the editor's last first start stopped (editor/firstrun.py writes data/first_start.json), else the general
    advice."""
    f = config_file().parent / "data" / "first_start.json"
    try:
        p = json.loads(f.read_text(encoding="utf-8"))
        return (f"The editor's last first start stopped: {p['title']}. {p['message']} Fix that (the editor page "
                "explains it), then rerun.")
    except (OSError, ValueError, KeyError, TypeError):
        return "Start the editor once with the game installed, then rerun."


# ---------------------------------------------------------------- temporary folders

class CleanupError(Exception):
    pass


def open_under(folder):
    """Files under folder that this process still has open (psutil). Windows cannot remove or replace an open file,
    so a test that leaves one open would fail there; finding it here makes that visible on every system."""
    try:
        import psutil
    except ImportError:
        return []
    root = os.path.normcase(str(Path(folder).resolve())) + os.sep
    try:
        return sorted(f.path for f in psutil.Process().open_files() if os.path.normcase(f.path).startswith(root))
    except psutil.Error:
        return []


def remove(folder, tries=20, wait=0.25):
    """Remove a folder a test made, or raise CleanupError: a file under it still open by the test, or anything left
    behind (on Windows a virus scanner may hold a fresh file for a moment, hence the retries)."""
    import gc
    import shutil
    import time
    folder = Path(folder)
    gc.collect()                                         # readers that are no longer used close their files
    held, last = open_under(folder), None
    for _ in range(tries):
        if not folder.exists():
            break
        try:
            shutil.rmtree(folder)
        except FileNotFoundError:
            break
        except OSError as e:
            last = e
            time.sleep(wait)
            gc.collect()
    problems = []
    if held:
        problems.append(f"{len(held)} files still open by the test ({', '.join(held[:3])})")
    if folder.exists():
        problems.append(f"it could not be removed ({last})")
    if problems:
        raise CleanupError(f"{folder}: " + "; ".join(problems))


def temp_root(prefix, keep=False):
    """A new temporary folder for a test, removed when the test ends (also after a crash). If it cannot be removed
    cleanly the test prints a FAIL line and exits with 1, so a leak is never silent. keep: leave it (and say where)."""
    import atexit
    import tempfile
    root = Path(tempfile.mkdtemp(prefix=prefix))
    atexit.register(_at_exit, root, keep)
    return root


def _at_exit(root, keep):
    if keep:
        print(f"kept: {root}", flush=True)
        return
    try:
        remove(root)
    except CleanupError as e:
        print(f"  FAIL  clean-up: {e}", flush=True)
        sys.stderr.flush()
        os._exit(1)
