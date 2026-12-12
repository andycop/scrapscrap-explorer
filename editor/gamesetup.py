# SPDX-License-Identifier: GPL-3.0-or-later
"""Set the editor up for a new game version after a Steam update, in one step, without the user editing any settings.
The first start uses the same steps (firstrun.py) when the game is a version the editor does not know and there is no
backup yet, and when the game was updated past the backup before the editor was started again.

status(gdir, pdir) says whether the game was updated past the editor's original files and, if so, whether the game's
current files can be adopted (they are Steam's own files for the installed version, by Steam's depot manifest).
start(export) runs the setup as a job in a thread (poll job()); run_now(export) runs it in the calling thread:
  1. the game is closed
  2. the game's files are Steam's own (depot manifest: size and SHA-1)
  3. back up the new original files into backup-<build> beside the current backup folder (the old one is kept)
  4. self-checks on the new files (editor/selfcheck.py); stop and say which failed
  5. record the new game version (paths.add_local_build), unless the editor already knows it
  6. switch the settings to the new backup folder (base data folder per game version)
  7. read the base data from the new files (export()); on failure the settings are switched back
"""
import datetime
import hashlib
import json
import os
import shutil
import threading
from pathlib import Path

import gamefiles
import installer
import paths
import selfcheck

STEPS = ["Checking that the game is closed", "Checking the game files against Steam's", "Backing up the new original files",
         "Checking the new files (about a minute)", "Recording the new game version", "Switching to the new game version",
         "Reading the new original files (about 15 seconds)"]
_lock = threading.Lock()
_job = None
_status_seen = {}


def _sha(p, algo):
    h = hashlib.new(algo)
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def steam_verified(gdir):
    """(True, None) if the game's level2, sharedassets2.assets and globalgamemanagers.assets are Steam's own files for
    the installed version, else (False, plain reason)."""
    man, why = selfcheck.steam_manifest(gdir)
    g = Path(gdir).resolve()                             # the manifest names files from the install folder on:
    rel = g.relative_to(paths.install_dir(g)).as_posix()     # scrapscrap_Data/..., or scrapscrap.app/Contents/...
    if man is None:
        return False, f"Steam's record of the installed game files was not found ({why})."
    bad = []
    for f in ("level2", "sharedassets2.assets", "globalgamemanagers.assets"):
        want = man.get(f"{rel}/{f}")
        p = Path(gdir) / f
        if want is None or not p.is_file() or p.stat().st_size != want[0] or _sha(p, "sha1") != want[1]:
            bad.append(f)
    if bad:
        what = "is not Steam's own file" if len(bad) == 1 else "are not Steam's own files"
        return False, (f"The game's {', '.join(bad)} {what} for this version (an editor level may be installed). "
                       "Verify the game files in Steam (right-click the game, Properties, Installed Files, Verify "
                       "integrity), then try again.")
    return True, None


def adoptable(gdir):
    """(Steam build id, None) if the editor can set itself up for the game in gdir (its files are Steam's own for the
    installed version, by Steam's depot manifest), else (None, plain reason)."""
    build = gamefiles.steam_build_of(gdir)
    ok, why = steam_verified(gdir)
    if ok and build:
        return build, None
    return None, why or "Steam's build number of the installed game was not found."


def status(gdir, pdir):
    """{"update_ready", "update_build", "update_problem"}: whether the editor can set itself up for the installed game
    version (only when the game was updated past the original files in pdir). Cached on the game files' times."""
    gdir, pdir = Path(gdir), Path(pdir)
    try:
        stamp = tuple((gdir / f).stat().st_mtime_ns for f in ("level2", "sharedassets2.assets", "globalgamemanagers.assets"))
    except OSError:
        return dict(update_ready=False, update_build=None, update_problem=None)
    key = (str(gdir), str(pdir), stamp, paths.pristine_key())
    if key in _status_seen:
        return _status_seen[key]
    out = dict(update_ready=False, update_build=None, update_problem=None)
    try:
        gamefiles.check_game_version(gdir, paths.pristine_key())
        updated = False
    except ValueError:
        updated = True
    if updated:
        out["update_build"] = gamefiles.steam_build_of(gdir)
        build, why = adoptable(gdir)
        out["update_ready"] = bool(build)
        out["update_problem"] = why
    _status_seen.clear()
    _status_seen[key] = out
    return out


def job():
    with _lock:
        return json.loads(json.dumps({k: v for k, v in _job.items() if k != "on_step"})) if _job else None


def _set(**kw):
    with _lock:
        _job.update(kw)


def _log(line):
    """A line for the page's list and the terminal."""
    with _lock:
        _job["log"].append(str(line))
    print(f"[game setup] {line}", flush=True)


def _detail(line):
    """Details (the self-checks' figures): the terminal only."""
    print(f"[game setup]   {line}", flush=True)


def _step(n):
    _set(step=STEPS[n], step_no=n + 1, message=STEPS[n])
    _log(STEPS[n])
    cb = _job.get("on_step")
    if cb:
        cb(STEPS[n])


def _fail(problem, todo=""):
    _set(state="failed", problem=problem, todo=todo)
    _log(f"Stopped: {problem}")


def _begin(busy):
    global _job
    with _lock:
        if _job and _job["state"] == "running":
            raise ValueError("the setup for the new game version is already running")
    reason = busy() if busy else None
    if reason:
        raise ValueError(reason)
    with _lock:
        _job = dict(state="running", step=STEPS[0], step_no=0, steps=len(STEPS), step_names=list(STEPS), message="", log=[], problem="", todo="",
                    build=None, started=datetime.datetime.now().isoformat(timespec="seconds"))


def start(export, busy=None):
    """Start the setup job. busy() returns a reason the editor cannot do it now (a build or install runs), or None.
    Returns the job, or raises ValueError with a plain reason."""
    _begin(busy)
    threading.Thread(target=_run, args=(export,), daemon=True).start()
    return job()


def run_now(export, busy=None, on_step=None):
    """The same setup in the calling thread (the first start). on_step(text) is called at each step. Returns the
    finished job, or raises ValueError with a plain reason when it cannot start."""
    _begin(busy)
    with _lock:
        _job["on_step"] = on_step
    try:
        _run(export)
    finally:
        with _lock:
            _job.pop("on_step", None)
    return job()


def _write_config(updates):
    f = paths.CONFIG_FILE
    cfg = paths.read_config_file(f) if f.exists() else {}
    before = {k: cfg.get(k) for k in updates}
    cfg.update(updates)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps({k: v for k, v in cfg.items() if v is not None}, indent=2) + "\n", encoding="utf-8")
    paths.replace_retry(tmp, f)
    paths._cfg = None
    paths._pb_cache.clear()
    return before


def _run(export):
    try:
        gdir, pdir = paths.game_data_dir(), paths.pristine_dir()
        _step(0)
        if installer.game_running():
            return _fail("The game is running.", "Close SCRAPSCRAP, then press the button again.")
        _step(1)
        build, why = adoptable(gdir)
        if not build:
            return _fail(why, "Verify the game files in Steam, then try again.")
        platform = paths.game_platform(gdir)
        if platform is None:
            return _fail(f"The game's code ({' or '.join(paths.PLATFORM_BINARY.values())}) was not found next to "
                         f"{paths.display(gdir)}.", "Verify the game files in Steam, then try again.")
        _set(build=build)
        _log(f"The game is Steam build {build}, and its files are Steam's own")
        _step(2)
        dest = pdir.parent / f"backup-{build}"
        hashes = {f: _sha(gdir / f, "sha256") for f in installer.FILES}
        if (dest / installer.SUMS).exists():
            have = installer.read_sums(dest)
            if any(have.get(f) != hashes[f] for f in installer.FILES):
                return _fail(f"The folder {paths.display(dest)} already holds other files.",
                             "Move that folder away, then try again. Nothing was changed.")
            if any(not (dest / f).is_file() or _sha(dest / f, "sha256") != hashes[f] for f in installer.FILES):
                return _fail(f"The backup in {paths.display(dest)} is damaged.", "Move that folder away, then try again.")
            _log(f"The folder {paths.display(dest)} already holds these files")
        else:
            if dest.exists() and any(dest.iterdir()):
                return _fail(f"The folder {paths.display(dest)} exists and is not empty.", "Move that folder away, then try again.")
            part = dest.with_name(dest.name + ".partial")
            shutil.rmtree(part, ignore_errors=True)
            part.mkdir(parents=True)
            for f in installer.FILES:
                shutil.copyfile(gdir / f, part / f)
                st = (gdir / f).stat()
                os.utime(part / f, ns=(st.st_atime_ns, st.st_mtime_ns))
                if _sha(part / f, "sha256") != hashes[f]:
                    shutil.rmtree(part, ignore_errors=True)
                    return _fail(f"Copying {f} gave different bytes (the game files changed while copying).", "Try again.")
            (part / installer.SUMS).write_text("".join(f"{hashes[f]}  {f}\n" for f in installer.FILES), encoding="utf-8")
            if installer.game_running():
                shutil.rmtree(part, ignore_errors=True)
                return _fail("The game was started during the backup.", "Close SCRAPSCRAP, then press the button again.")
            if dest.exists():
                dest.rmdir()
            part.rename(dest)
            _log(f"Backed up into {paths.display(dest)}")
        _step(3)
        passed, res = selfcheck.run(dest, gdir, log=_detail, say=_log)
        if not passed:
            bad = [r for r in res if not r["ok"]]
            return _fail("The editor cannot use this game version yet: " + "; ".join(f"{r['check']}: {r['detail']}" for r in bad[:3]),
                         "The new backup folder is kept and nothing else was changed. The editor needs updating for this "
                         "game version.")
        _step(4)
        key = paths.identify(hashes)
        if key is None:
            key = paths.add_local_build(platform, build, dict(hashes, **{"globalgamemanagers.assets": _sha(gdir / "globalgamemanagers.assets", "sha256")}),
                                        adopted=datetime.date.today().isoformat())
            _log(f"Recorded {paths.build_label(key)} as checked on this computer")
        else:
            _log(f"{paths.build_label(key)} is known to the editor")
        _step(5)
        old_base, old_build = paths.base_dir(), paths.pristine_steam_build()
        rel = os.path.relpath(dest, paths.CONFIG_FILE.parent)
        upd = {"pristine_dir": Path(rel).as_posix()}
        if "{build}" not in str(paths.config()["base_cache_dir"]):
            upd["base_cache_dir"] = "data/base-{build}"
        before = _write_config(upd)
        _log(f"The editor now uses {paths.display(paths.pristine_dir())} and {paths.display(paths.base_dir())}")
        _step(6)
        try:
            export()
        except Exception as e:                           # noqa: BLE001 (switch back, then report)
            _write_config(before)
            return _fail(f"Reading the new files failed: {type(e).__name__}: {e}",
                         "The settings were switched back to the previous game version.")
        if "base_cache_dir" in upd and old_build and (old_base / "meta.json").is_file():   # keep the old base data, by version
            import migrate
            keep = migrate.base_dir_for(old_build) or old_base.with_name(f"base-{old_build}")
            if not keep.exists() and keep != paths.base_dir():
                keep.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(old_base), str(keep))
                _log(f"The previous base data is kept as {paths.display(keep)}")
        _set(state="done", step="Done", step_no=len(STEPS), message=f"The editor is set up for Steam build {build}.")
        _log("Done")
    except Exception as e:                               # noqa: BLE001
        import traceback
        traceback.print_exc()
        _fail(f"{type(e).__name__}: {e}", "Nothing else was changed.")
