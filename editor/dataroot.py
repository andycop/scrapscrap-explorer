# SPDX-License-Identifier: GPL-3.0-or-later
"""The editor's data root: one per-user folder for settings, the backup of the game's original files, base data,
levels, logs and the app window's storage, shared by every copy and version of the packaged app.

Which folder (chosen once, before editor/paths.py is imported):
- The environment variable SCRAPEDIT_DATA_ROOT names it: a folder path, or "user" for this system's usual per-user
  location (default_root()). The packaged app (packaging/windows/app.py, launcher_env()) sets it to default_root()
  unless SCRAPEDIT_DATA_ROOT or SCRAPEDIT_CONFIG is set already.
- Without it a source run keeps everything in the checkout as before (editor/config.json and the folders it names).
- SCRAPEDIT_CONFIG, when set, wins over both (the tests and the editor's self-checks use it).

Inside the data root: config.json, data/ (base data, builds.json, install_log.json), backup/ or backup-<build>/,
levels/, logs/, webview/ (the app window's storage) and the single-copy lock (editor/onecopy.py). The site pairing is
not here: it has its own per-user folder (editor/sitetoken.py).

Adoption (the trial copies of the app kept their data beside the program: config.json, data/, logs/ and webview/ in
the app folder, levels/ and backup/ or backup-<build>/ in the folder holding it). When the data root has no settings
yet and the starting copy has such data beside it, adoption_plan() says what would move, the app asks, and adopt()
moves it: data/, the configured levels folder and the configured backup folder, each renamed where possible, else
copied, checked file by file (size and SHA-256) and only then given its final name and removed at the old place. A
journal (moving.json) is written before anything moves, and config.json last, so an interrupted move is finished at
the next start and nothing is lost or overwritten: the plan is refused when any target already exists. Logs and the
window's storage stay where they were. Settings that name an absolute folder are kept as they are and that folder
is not moved.
"""
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

ENV = "SCRAPEDIT_DATA_ROOT"
NAME = "SCRAPSCRAP Levels"            # the folder's name on Windows and macOS
NAME_LINUX = "scrapscrap-levels"      # on Linux, under $XDG_DATA_HOME (lower case, as is usual there)
JOURNAL = "moving.json"
CONFIG = "config.json"

# The settings of a data root's own config.json, written on its first use (editor/paths.py DEFAULTS_ROOT): every folder
# inside the data root, nothing relative to the program's folder, so any copy of the app reads them the same way.
ROOT_LAYOUT = {"pristine_dir": "backup", "levels_dir": "levels", "base_cache_dir": "data/base-{build}",
               "install_log": "data/install_log.json", "build_dirs_extra": []}


def default_root(environ=None, platform=None, home=None):
    """This system's usual per-user folder for the editor's data: %LOCALAPPDATA%\\SCRAPSCRAP Levels on Windows,
    ~/Library/Application Support/SCRAPSCRAP Levels on macOS, $XDG_DATA_HOME/scrapscrap-levels (default
    ~/.local/share/scrapscrap-levels) elsewhere."""
    environ = os.environ if environ is None else environ
    platform = platform or sys.platform
    home = Path(home) if home else Path.home()
    if platform == "win32":
        base = environ.get("LOCALAPPDATA")
        return (Path(base) if base else home / "AppData" / "Local") / NAME
    if platform == "darwin":
        return home / "Library" / "Application Support" / NAME
    xdg = environ.get("XDG_DATA_HOME", "")
    return (Path(xdg) if xdg and os.path.isabs(xdg) else home / ".local" / "share") / NAME_LINUX


def from_env(environ=None):
    """The data root named by SCRAPEDIT_DATA_ROOT (an absolute Path), or None when it is not set."""
    environ = os.environ if environ is None else environ
    v = (environ.get(ENV) or "").strip()
    if not v:
        return None
    if v.lower() == "user":
        return default_root(environ).resolve()
    return Path(v).expanduser().resolve()


def launcher_env(frozen, environ=None):
    """For the packaged app, before the editor is imported: set SCRAPEDIT_DATA_ROOT to default_root() when neither it
    nor SCRAPEDIT_CONFIG is set. A run from source is left as it is. Returns the data root in use, or None."""
    environ = os.environ if environ is None else environ
    if frozen and not (environ.get(ENV) or "").strip() and not (environ.get("SCRAPEDIT_CONFIG") or "").strip():
        environ[ENV] = str(default_root(environ))
    return None if (environ.get("SCRAPEDIT_CONFIG") or "").strip() else from_env(environ)


# ---------------------------------------------------------------- adoption of data beside an older copy

class AdoptError(Exception):
    """The move stopped; the message says what is where. Nothing was lost."""


def _read_json(f):
    return json.loads(Path(f).read_text(encoding="utf-8-sig"))


def _rel_inside_data(v):
    """True for a relative setting inside data/ (it moves with that folder)."""
    p = Path(str(v).replace("\\", "/"))
    return not p.is_absolute() and len(p.parts) > 1 and p.parts[0] == "data" and ".." not in p.parts


def adoption_plan(old_dir, root):
    """What adopting the data beside the program in old_dir into the data root would do, or None when there is nothing
    to adopt (the data root has settings already, or old_dir has none). A move that was interrupted is returned from
    its journal with "resume": True.

    Returns {"old_dir", "root", "items": [{"what", "src", "dst"}], "config": the new settings, "size": bytes,
    "resume": bool}, or {"refused": plain reason} when the data is there but cannot be adopted safely (it is then
    left where it is)."""
    old_dir, root = Path(old_dir).resolve(), Path(root).resolve()
    j = root / JOURNAL
    if j.is_file():
        try:
            p = _read_json(j)
            p["items"] = [dict(it) for it in p["items"]]
            return dict(p, resume=True)
        except (OSError, ValueError, KeyError, TypeError):
            return {"refused": f"The record of an unfinished move, {j}, cannot be read. Nothing more was moved; move "
                               "what is listed there by hand, then delete that file.", "stop": True}
    if (root / CONFIG).exists() or not (old_dir / CONFIG).is_file():
        return None
    if old_dir == root or root in old_dir.parents or old_dir in root.parents:
        return None
    try:
        old = _read_json(old_dir / CONFIG)
        if not isinstance(old, dict):
            raise ValueError("not an object")
    except (OSError, ValueError) as e:
        return {"refused": f"The settings file {old_dir / CONFIG} of the earlier copy cannot be read ({e})."}
    cfg = {k: v for k, v in old.items() if k not in ("tools_dir", "build_dirs_extra")}
    cfg["build_dirs_extra"] = [x for x in old.get("build_dirs_extra") or [] if isinstance(x, str) and Path(x).is_absolute()]
    items = []
    if (old_dir / "data").is_dir():
        items.append(dict(what="data", src=str(old_dir / "data"), dst=str(root / "data")))
    for key in ("base_cache_dir", "install_log", "builds_file"):
        v = old.get(key)
        if v and not Path(str(v)).is_absolute() and not _rel_inside_data(v):
            return {"refused": f"The earlier copy's setting {key} ({v}) is not inside its data folder."}
    gd = str(old.get("game_data_dir") or "").strip()
    if gd and not Path(gd).expanduser().is_absolute():
        cfg["game_data_dir"] = str((old_dir / gd).resolve())
    for key, default, what, fixed in (("levels_dir", "../levels", "levels", "levels"),
                                      ("pristine_dir", "../backup", "backup", None)):
        v = str(old.get(key) or default)
        if Path(v).expanduser().is_absolute():
            continue                                     # a folder the user chose: kept where it is
        src = (old_dir / v).resolve()
        name = fixed or src.name
        if not name or (what == "backup" and name.lower() in ("data", "logs", "webview", "levels", CONFIG)):
            return {"refused": f"The earlier copy's {what} folder {src} has a name the editor's own folder uses."}
        cfg[key] = name
        if src.is_dir():
            if root in src.parents or src == root or src in root.parents:
                return {"refused": f"The earlier copy's {what} folder {src} overlaps the editor's folder {root}."}
            items.append(dict(what=what, src=str(src), dst=str(root / name)))
    taken = [it["dst"] for it in items if Path(it["dst"]).exists() or Path(it["dst"] + ".partial").exists()]
    if taken:
        return {"refused": f"The editor's folder {root} already holds {', '.join(Path(t).name for t in taken)}."}
    size = sum(_tree_size(Path(it["src"])) for it in items)
    return dict(old_dir=str(old_dir), root=str(root), items=items, config=cfg, size=size, resume=False)


def _tree_size(d):
    n = 0
    for p in Path(d).rglob("*"):
        try:
            if p.is_file() and not p.is_symlink():
                n += p.stat().st_size
        except OSError:
            pass
    return n


def _retry(fn, *a, tries=20, wait=0.25):
    """fn(*a), retried for a few seconds on PermissionError (Windows: a scanner holding a file just written)."""
    for i in range(tries):
        try:
            return fn(*a)
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(wait)


def _sha(f, progress=None):
    h = hashlib.sha256()
    with open(f, "rb") as fh:
        while True:
            b = fh.read(8 << 20)
            if not b:
                return h.hexdigest()
            h.update(b)
            if progress:
                progress(len(b))


def _files(d):
    d = Path(d)
    return {p.relative_to(d).as_posix(): p for p in d.rglob("*") if p.is_file()}


def verify_copy(src, dst, progress=None):
    """Raise AdoptError unless dst holds exactly the files of src, each with the same size and SHA-256."""
    a, b = _files(src), _files(dst)
    if set(a) != set(b):
        raise AdoptError(f"The copy of {src} does not hold the same files.")
    for rel, f in a.items():
        if f.stat().st_size != b[rel].stat().st_size or _sha(f) != _sha(b[rel], progress):
            raise AdoptError(f"The copy of {f} differs from the original.")


def move_item(src, dst, rename=os.rename, progress=None, say=lambda t: None):
    """Move the folder src to dst (dst must not exist unless an earlier, interrupted move of this item made it).
    First a rename; where that fails (another drive) a copy into dst.partial, checked file by file, then renamed to
    dst, and only then src is removed. Returns a note when an old file could not be removed, else None."""
    src, dst = Path(src), Path(dst)
    tmp = dst.with_name(dst.name + ".partial")
    if dst.exists():
        if not src.exists():
            return None                                  # moved earlier
        # dst only gets its name after its copy was checked: src is what an interrupted removal left. It is removed
        # only if it still holds exactly what dst holds; anything else stays where it is.
        try:
            verify_copy(src, dst)
        except (AdoptError, OSError):
            return f"{src} was left in place: it no longer matches the moved copy in {dst}."
    elif src.exists():
        try:
            _retry(rename, src, dst)
            return None
        except OSError:
            pass                                         # another drive, or a file held open: copy and check instead
        if tmp.exists():
            shutil.rmtree(tmp)                           # an unfinished copy of an interrupted earlier start
        say(f"Copying {src.name}")
        shutil.copytree(src, tmp, copy_function=shutil.copy2)
        say(f"Checking the copy of {src.name}")
        verify_copy(src, tmp, progress)
        _retry(os.rename, tmp, dst)
    else:
        return None
    shutil.rmtree(src, ignore_errors=True)
    return f"{src} could not be removed completely; it can be deleted." if src.exists() else None


def _write_json(f, d):
    f = Path(f)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    _retry(os.replace, tmp, f)


def adopt(plan, rename=os.rename, progress=None, say=lambda t: None):
    """Carry out adoption_plan()'s plan. Returns a list of notes (old files that could not be removed). Raises
    AdoptError (or OSError) when the move stops: the journal then stays, and the next start finishes the move."""
    if plan.get("refused"):
        raise AdoptError(plan["refused"])
    root = Path(plan["root"])
    root.mkdir(parents=True, exist_ok=True)
    if (root / CONFIG).exists() and not plan.get("resume"):
        raise AdoptError(f"{root / CONFIG} exists already; nothing more was moved.")
    _write_json(root / JOURNAL, {k: plan[k] for k in ("old_dir", "root", "items", "config", "size")})
    free = shutil.disk_usage(root).free
    notes = []
    for it in plan["items"]:
        src, dst = Path(it["src"]), Path(it["dst"])
        if src.exists() and not dst.exists():
            try:
                same = os.stat(src).st_dev == os.stat(root).st_dev
            except OSError:
                same = False
            need = 0 if same else _tree_size(src)
            if need and need + (64 << 20) > free:
                raise AdoptError(f"Not enough free space for {src} ({need >> 20} MB) in {root}. Nothing was lost: "
                                 f"what was moved is in {root}, the rest is still in its old place. Make room, then "
                                 "start the app again to finish the move.")
            free -= need
        say(f"Moving {it['what']}")
        n = move_item(src, dst, rename=rename, progress=progress, say=say)
        if n:
            notes.append(n)
    if not (root / CONFIG).exists():
        _write_json(root / CONFIG, plan["config"])
    old_cfg = Path(plan["old_dir"]) / CONFIG
    try:
        old_cfg.unlink(missing_ok=True)                  # the settings now live in the data root
    except OSError:
        notes.append(f"{old_cfg} could not be removed; it can be deleted.")
    (root / JOURNAL).unlink(missing_ok=True)
    return notes


def question(plan):
    """The one plain sentence the app shows before it moves anything, and what the two answers do."""
    gb = plan["size"] / (1 << 30)
    big = f" (about {gb:.1f} GB" + (", which may take a few minutes)" if gb >= 0.2 else ")") if plan["size"] else ""
    return (f"This version of SCRAPSCRAP Levels keeps your settings, levels and its copy of the game's original files "
            f"in one folder for every version of the app, {plan['root']}, and will now move them there from the earlier "
            f"copy in {plan['old_dir']}{big}.\n\nClose any other copy of the editor first. OK: move them. Cancel: leave "
            "them where they are and start without them. This is asked only once: if you cancel, the files stay where they are "
            "and will not be offered again.")
