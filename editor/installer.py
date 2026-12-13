# SPDX-License-Identifier: GPL-3.0-or-later
"""Install a built level into the game, or put the original files back.

The game reads its map from two files in its data folder: level2 and sharedassets2.assets. Before the first install
the shipped files are copied to the pristine folder (config "pristine_dir") with a SHA256SUMS file, and only if they
hash to the known shipped files (paths.KNOWN_BUILDS, Linux or Windows, or config "original_sha256"). Every install and restore first verifies that backup and
never rewrites a backup that verifies.

Safety rules:
- refuse while the game is running (process names from config "game_process_names", found with psutil);
- copy into a temporary file next to the target, check its hash, and only then rename it over the game file, so an
  interrupted copy never leaves a half-written game file (both files are staged before either is replaced);
- after the replace, hash the game files again and compare.

Long work (sharedassets2.assets is about 920 MB) runs in a background thread; job() reports progress for the UI.
Works the same on Linux and Windows (pathlib, shutil, hashlib, psutil; no shell commands).
"""
import datetime
import hashlib
import json
import os
import shutil
import threading
from pathlib import Path

import gamefiles
import paths

FILES = ("level2", "sharedassets2.assets")
SUMS = "SHA256SUMS"
TMP_SUFFIX = ".scrapedit-tmp"
CHUNK = 8 << 20


class InstallError(Exception):
    """A refusal or failure with a message meant for the user."""


class GameUpdated(InstallError):
    """The backup is fine, but Steam has updated the game past it (firstrun offers the setup for the new version)."""


class NotOriginal(InstallError):
    """No backup yet, and the game's files are not shipped files the editor knows (firstrun checks them with Steam)."""


# ---------------------------------------------------------------- hashing (cached by path, size and mtime)

_hash_cache = {}
_hash_lock = threading.Lock()


def file_hash(p, progress=None):
    p = Path(p)
    st = p.stat()
    key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    with _hash_lock:
        if key in _hash_cache:
            if progress:
                progress(st.st_size)
            return _hash_cache[key]
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(CHUNK)
            if not b:
                break
            h.update(b)
            if progress:
                progress(len(b))
    d = h.hexdigest()
    with _hash_lock:
        _hash_cache[key] = d
    return d


def fresh_hash(p, progress=None):
    """Hash from disk, ignoring the cache (used to verify what was just written)."""
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(CHUNK)
            if not b:
                break
            h.update(b)
            if progress:
                progress(len(b))
    return h.hexdigest()


def read_sums(folder):
    f = Path(folder) / SUMS
    out = {}
    for line in f.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) == 2:
            out[parts[1].lstrip("*")] = parts[0].lower()
    return out


# ---------------------------------------------------------------- the game process

def game_running():
    """True when the game is running (psutil process scan; on Linux the name may be cut to 15 characters)."""
    import psutil
    names = [n.lower() for n in paths.config().get("game_process_names", []) + paths.DEFAULTS["game_process_names"]]
    short = [n[:15] for n in names]
    for proc in psutil.process_iter(["name", "exe"]):
        try:
            n = (proc.info.get("name") or "").lower()
            exe = Path(proc.info.get("exe") or "").name.lower()
        except Exception:
            continue
        if n in names or n in short or (exe and exe in names):
            return True
    return False


# ---------------------------------------------------------------- the pristine backup

def check_backup(create=False, progress=None, phase=None):
    """Verify the pristine backup (creating it from the game files first if allowed and missing).
    Returns the dict of file -> sha256. Raises InstallError with an explanation otherwise."""
    pdir, gdir = paths.pristine_dir(), paths.game_data_dir()
    if (pdir / SUMS).exists():
        sums = read_sums(pdir)
        if set(FILES) - set(sums):
            raise InstallError(f"The backup's {SUMS} in {paths.display(pdir)} does not list {', '.join(FILES)}. The backup is not usable; nothing was changed. "
                               "Verify the game files in Steam, then move that backup folder away so a new one can be taken.")
        for f in FILES:
            src = pdir / f
            if not src.exists():
                raise InstallError(f"The backup file {paths.display(src)} is missing. The backup is not usable; nothing was changed.")
            phase and phase(f"Checking the backup of {f}")
            if fresh_hash(src, progress) != sums[f]:          # read from disk every time, never trusted from cache
                raise InstallError(f"The backup file {paths.display(src)} does not match its {SUMS}. The backup is damaged; nothing was changed. "
                                   "Verify the game files in Steam, then move the damaged backup folder away so a new one can be taken.")
        own, game = paths.identify(sums), paths.game_platform(gdir)
        if own in paths.KNOWN_BUILDS and game and paths.platform_of(own) != game:
            raise InstallError(f"The backup in {paths.display(pdir)} holds the original files of the {paths.KNOWN_BUILDS[own]['label']} "
                               f"build, but the game folder {paths.display(gdir)} is the {paths.PLATFORM_LABEL[game]} build. "
                               "Builds from that backup would not work in this game; nothing was changed. This game folder needs a "
                               "separate backup folder with its own original files.")
        try:                                             # a Steam update: old originals must not go into the new game
            gamefiles.check_game_version(gdir, own)
        except ValueError as e:
            raise GameUpdated(str(e)) from None
        return sums
    # no verified backup yet
    if any((pdir / f).exists() for f in FILES):
        raise InstallError(f"{paths.display(pdir)} holds game files but no {SUMS}, so they cannot be trusted as originals. "
                           "Move that folder away (or add the checksums) and try again.")
    if not create:
        raise InstallError("There is no backup of the original game files yet.")
    if not gdir.is_dir():
        raise InstallError(f"The game data folder {paths.display(gdir)} does not exist. Choose {paths.choose_folder_hint()} in the editor, then try again.")
    hashes = {}
    for f in FILES:
        g = gdir / f
        if not g.exists():
            raise InstallError(f"{paths.display(g)} is missing. Verify the game files in Steam.")
        phase and phase(f"Checking the game's {f}")
        hashes[f] = file_hash(g, progress)
    if not paths.identify(hashes):
        raise NotOriginal("The game files are not the shipped originals (they are modified, or the game was updated), and there is "
                           "no verified backup to restore from. Verify the game files in Steam (Properties, Installed Files, Verify) "
                           "and try again. If the game was updated, use Set up for the new game version in the editor.")
    pdir.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        phase and phase(f"Backing up the original {f}")
        got = copy_to_temp(gdir / f, pdir / f, progress)
        if got != hashes[f]:
            (pdir / (f + TMP_SUFFIX)).unlink(missing_ok=True)
            raise InstallError(f"Reading {f} for the backup gave a different hash than a moment ago. Nothing was changed.")
        paths.replace_retry(pdir / (f + TMP_SUFFIX), pdir / f)
        st = (gdir / f).stat()
        os.utime(pdir / f, ns=(st.st_atime_ns, st.st_mtime_ns))
    tmp = pdir / (SUMS + TMP_SUFFIX)
    tmp.write_text("".join(f"{hashes[f]}  {f}\n" for f in FILES), encoding="utf-8")
    paths.replace_retry(tmp, pdir / SUMS)
    return hashes


# ---------------------------------------------------------------- copying

def copy_to_temp(src, dst, progress=None, abort_check=None):
    """Copy src to dst + TMP_SUFFIX (flushed to disk) and return the sha256 of the bytes copied."""
    tmp = Path(str(dst) + TMP_SUFFIX)
    h = hashlib.sha256()
    try:
        with open(src, "rb") as fi, open(tmp, "wb") as fo:
            while True:
                b = fi.read(CHUNK)
                if not b:
                    break
                fo.write(b)
                h.update(b)
                if progress:
                    progress(len(b))
                if abort_check:
                    abort_check()
            fo.flush()
            os.fsync(fo.fileno())
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return h.hexdigest()


def keep_mode(old, new):
    """Give the staged file the permission bits of the game file it replaces (Steam's files are 0755 on Linux and
    macOS; a new file would get 0644). On Windows only the read-only flag is copied."""
    try:
        shutil.copymode(old, new)
    except FileNotFoundError:
        pass


def _replace_files(src_dir, expected, label, progress, phase, abort_check, keep_time=False):
    """Stage both files next to the game files, check them, then rename them over the game files and verify."""
    gdir = paths.game_data_dir()
    for f in FILES:                                       # leftovers of an interrupted earlier run
        (gdir / (f + TMP_SUFFIX)).unlink(missing_ok=True)
    need = sum((Path(src_dir) / f).stat().st_size for f in FILES)
    free = shutil.disk_usage(gdir).free
    if free < need + (64 << 20):
        raise InstallError(f"Not enough free disk space in {paths.display(gdir)} ({free >> 20} MB free, {need >> 20} MB needed for the copy).")
    try:
        for f in FILES:
            phase(f"Copying {f}")
            got = copy_to_temp(Path(src_dir) / f, gdir / f, progress, abort_check)
            if got != expected[f]:
                raise InstallError(f"{f} from {label} changed while it was copied (hash mismatch). The game files were not changed.")
            keep_mode(gdir / f, gdir / (f + TMP_SUFFIX))
        if game_running():
            raise InstallError("The game was started during the copy. Close it and try again; the game files were not changed.")
        phase("Replacing the game files")
        for f in FILES:
            if keep_time:                                 # the backup holds Steam's modification time
                st = (Path(src_dir) / f).stat()
                os.utime(gdir / (f + TMP_SUFFIX), ns=(st.st_atime_ns, st.st_mtime_ns))
            paths.replace_retry(gdir / (f + TMP_SUFFIX), gdir / f)
    finally:
        for f in FILES:
            (gdir / (f + TMP_SUFFIX)).unlink(missing_ok=True)
    for f in FILES:
        phase(f"Verifying the installed {f}")
        if fresh_hash(gdir / f, progress) != expected[f]:
            raise InstallError(f"The installed {f} does not match {label} after copying. Restore the original files, or verify the game files in Steam.")


def _preflight():
    gdir = paths.game_data_dir()
    if not gdir.is_dir():
        raise InstallError(f"The game data folder {paths.display(gdir)} does not exist. Choose {paths.choose_folder_hint()} in the editor, then try again.")
    if game_running():
        raise InstallError("The game is running. Close it first, then try again.")


def install(build_dir, label, progress=lambda n: None, phase=lambda s: None, abort_check=None, meta=None):
    """Copy a build folder's two files into the game."""
    _preflight()
    build_dir = Path(build_dir)
    for f in FILES:
        if not (build_dir / f).exists():
            raise InstallError(f"{paths.display(build_dir / f)} is missing. Build the level first.")
    sums = check_backup(create=True, progress=progress, phase=phase)
    made_for = None                                      # a build records the game build of its originals
    try:
        st = json.loads((build_dir / "stats.json").read_text(encoding="utf-8"))
        made_for = (st.get("stats") or st).get("game_build")
    except (OSError, ValueError, AttributeError):
        pass
    now = paths.identify(sums)
    if made_for and now and made_for != now:
        raise InstallError(f"This build was made for {paths.build_label(made_for)}, but the game and its backup are "
                           f"{paths.build_label(now)}. Build the level again; nothing was changed.")
    expected = {}
    for f in FILES:
        phase(f"Checking the build's {f}")
        expected[f] = file_hash(build_dir / f, progress)
    _replace_files(build_dir, expected, label, progress, phase, abort_check)
    log_install(dict(meta or {}, kind="build", label=label, folder=paths.display(build_dir), sha256=expected,
                     **build_origin(build_dir)))
    return expected


# The identifying fields of a level's source.json (a level imported from a share file) that an install log entry keeps.
# No path and no file name: only what ties an install to shared content.
SOURCE_FIELDS = ("site_url", "slug", "number", "content_hash", "file_sha256", "imported_at", "local_fingerprint")


def build_origin(build_dir):
    """What an install log entry records about where a level's build came from: "source" (the fingerprint the build
    was made from, from levels/<name>/build_input/built_from.json) and, when the level has a source.json, "shared"
    (its identifying fields). Keys are left out when the record is missing or unreadable."""
    root, out = Path(build_dir).parent, {}
    try:
        fp = json.loads((root / "build_input" / "built_from.json").read_text(encoding="utf-8")).get("source")
        if isinstance(fp, str) and fp:
            out["source"] = fp
    except (OSError, ValueError, AttributeError):
        pass
    try:
        sj = json.loads((root / "source.json").read_text(encoding="utf-8"))
        shared = {k: sj[k] for k in SOURCE_FIELDS if k in sj and isinstance(sj[k], (str, int, float, bool))}
        if shared:
            out["shared"] = shared
    except (OSError, ValueError, AttributeError):
        pass
    return out


def restore(progress=lambda n: None, phase=lambda s: None, abort_check=None):
    """Copy the verified original files back into the game."""
    _preflight()
    sums = check_backup(create=False, progress=progress, phase=phase)
    _replace_files(paths.pristine_dir(), sums, "the backup", progress, phase, abort_check, keep_time=True)
    log_install(dict(kind="original", label="original files", sha256={f: sums[f] for f in FILES}))
    return sums


def plan_bytes(build_dir=None):
    """Total bytes read and written by a job, for the progress bar: check the backup (or take it: hash the game files
    and copy them), then hash the build, copy it and verify it (a restore: copy and verify the backup)."""
    def size(d):
        return sum((Path(d) / f).stat().st_size for f in FILES)
    try:
        if (paths.pristine_dir() / SUMS).exists():
            check = size(paths.pristine_dir())
        else:
            check = 3 * size(paths.game_data_dir())
        return check + (3 * size(build_dir) if build_dir else 2 * size(paths.pristine_dir()))
    except OSError:
        return 0


# ---------------------------------------------------------------- install log and status

def log_install(entry):
    p = paths.path("install_log")
    try:
        log = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
    except Exception:
        log = []
    entry["time"] = datetime.datetime.now().isoformat(timespec="seconds")            # local, no zone (older readers)
    entry["time_utc"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    log.append(entry)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(log[-200:], indent=1), encoding="utf-8")
    paths.replace_retry(tmp, p)


def build_candidates():
    """(label, folder, level name or None) for every folder that holds a build."""
    out = []
    root = paths.levels_dir()
    if root.is_dir():
        for d in sorted(root.iterdir()):
            b = d / "build"
            if all((b / f).exists() for f in FILES):
                out.append((f"level {d.name}", b, d.name))
    for extra in paths.config().get("build_dirs_extra", []):
        r = Path(extra).expanduser()
        r = (r if r.is_absolute() else paths.CONFIG_FILE.parent / r).resolve()
        if r.is_dir():
            for d in sorted(r.iterdir()):
                if d.is_dir() and all((d / f).exists() for f in FILES):
                    out.append((paths.display(d), d, None))
    return out


def built_time(folder):
    """When the build in folder finished: the build record's time (levels/<name>/build_input/built_from.json, written
    when the build is complete), else the newest file in the folder. As "YYYY-MM-DD HH:MM"."""
    try:
        t = json.loads((Path(folder).parent / "build_input" / "built_from.json").read_text(encoding="utf-8"))["time"]
        return datetime.datetime.fromisoformat(t).isoformat(sep=" ", timespec="minutes")
    except (OSError, ValueError, KeyError, TypeError):
        pass
    mt = max(p.stat().st_mtime for p in Path(folder).iterdir() if p.is_file())
    return datetime.datetime.fromtimestamp(mt).isoformat(sep=" ", timespec="minutes")


def installed():
    """What the game folder holds now: the originals, a known build, or unknown modified files."""
    gdir = paths.game_data_dir()
    if not gdir.is_dir():
        return dict(kind="missing", label=f"game folder {paths.display(gdir)} not found")
    if not all((gdir / f).exists() for f in FILES):
        return dict(kind="missing", label="game files missing (verify them in Steam)")
    g = {f: file_hash(gdir / f) for f in FILES}
    sums = None
    if (paths.pristine_dir() / SUMS).exists():
        try:
            sums = read_sums(paths.pristine_dir())
        except Exception:
            sums = None
    if (sums and all(g[f] == sums.get(f) for f in FILES)) or (not sums and paths.identify(g)):
        return dict(kind="original", label="original game files")
    for label, folder, level in build_candidates():
        if file_hash(folder / "level2") != g["level2"]:          # cheap test first (a few MB)
            continue
        if file_hash(folder / "sharedassets2.assets") == g["sharedassets2.assets"]:
            return dict(kind="build", label=f"{label} (built {built_time(folder)})", level=level, folder=paths.display(folder))
    p = paths.path("install_log")
    try:
        for e in reversed(json.loads(p.read_text(encoding="utf-8")) if p.exists() else []):
            if e.get("sha256") == g:
                return dict(kind="build", label=f"{e.get('label')}, installed {e.get('time', '').replace('T', ' ')} (that build has been replaced since)",
                            level=e.get("level"), stale=True)
    except Exception:
        pass
    return dict(kind="unknown", label="modified game files that match no build here")


# ---------------------------------------------------------------- background job

_job = None
_job_lock = threading.Lock()


def job():
    with _job_lock:
        return dict(_job) if _job else None


def start(kind, build_dir=None, label=None, meta=None, abort_check=None):
    """Run an install or restore in a thread. Returns the job dict; raises InstallError if one is running."""
    global _job
    with _job_lock:
        if _job and _job["state"] == "running":
            raise InstallError("An install or restore is already running.")
        _job = dict(kind=kind, state="running", phase="Starting", done=0, total=plan_bytes(build_dir), label=label or "original files",
                    message="", started=datetime.datetime.now().isoformat(timespec="seconds"))
        snapshot = dict(_job)

    def progress(n):
        with _job_lock:
            _job["done"] = min(_job["done"] + n, _job["total"]) if _job["total"] else _job["done"] + n

    def phase(s):
        with _job_lock:
            _job["phase"] = s

    def run():
        try:
            if kind == "install":
                install(build_dir, label, progress, phase, abort_check, meta)
                msg = f"Installed {label}. Start a new game to play it."
            else:
                restore(progress, phase, abort_check)
                msg = "The original game files are back."
            with _job_lock:
                _job.update(state="done", phase="Done", message=msg, done=max(_job["done"], _job["total"]))
        except InstallError as e:
            with _job_lock:
                _job.update(state="error", message=str(e))
        except Exception as e:                       # unexpected: report, never leave the job "running"
            with _job_lock:
                _job.update(state="error", message=f"{type(e).__name__}: {e}")

    threading.Thread(target=run, name=f"scrapedit-{kind}", daemon=True).start()
    return snapshot
