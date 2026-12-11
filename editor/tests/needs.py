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
