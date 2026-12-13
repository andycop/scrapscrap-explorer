# SPDX-License-Identifier: GPL-3.0-or-later
"""Setting the editor up for a new game version (editor/gamesetup.py, and the first start in editor/firstrun.py that
uses it), in a fake Steam library: Steam's app manifest and depot manifest, the game's code and Steam's own files of the
current version (linked where the system allows, else copied), and originals of an older version as the editor's backup.

  - status offers the setup only when the game was updated and its files are Steam's own
  - the setup job backs up, self-checks, switches the settings and reads the base data; nothing else is written
  - a game version the editor has never seen is adopted after its self-checks (recorded as checked on this computer)
  - game files that are not Steam's own stop the job before anything is written
  - first start, no backup, a game version the editor does not know: set up automatically (backup-<build>)
  - first start, a backup of an older version and an updated game: the setup is offered, then runs on request
  - first start, no backup, a known game version: the backup is made in the configured folder, no setup

Needs: the game installed with Steam's depot manifest and the configured originals of the game's current version. The
update cases also need backup/ holding the originals of an older version; they are skipped without it. About eight
minutes. Writes only to a temporary folder; never touches the game, the backups, the settings or the levels.
Run: python -I editor/tests/test_gamesetup.py
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402
require("test_gamesetup", base=False, pristine=True)

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
sys.path[:0] = [str(EDITOR), str(REPO / "tools")]
import paths  # noqa: E402
import gamefiles  # noqa: E402
import selfcheck  # noqa: E402

G = paths.game_data_dir()
NEW, OLD = paths.pristine_dir(), REPO / "backup"
man, why = selfcheck.steam_manifest(G)
new_key = gamefiles.pristine_build(NEW)
old_key = gamefiles.pristine_build(OLD) if (OLD / "level2").exists() else None
new_build = gamefiles.steam_build_of(G)
if man is None or not new_build:
    print(f"SKIP  test_gamesetup: needs Steam's depot manifest of the installed game ({why or 'ok'}) and its build number")
    sys.exit(0)
UPDATE = bool(old_key and new_key and old_key != new_key and old_key in paths.KNOWN_BUILDS)

ROOT = needs.temp_root("scrapedit-gamesetup-test-")
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def place(src, dst):
    """dst stands for src without writing to src: a symbolic link, else a hard link, else a copy (Windows allows
    symbolic links only in developer mode, and hard links only on the same drive)."""
    for make in (os.symlink, os.link, shutil.copyfile):
        try:
            make(src, dst)
            return dst
        except (OSError, NotImplementedError):
            continue
    raise OSError(f"could not place {src} at {dst}")


def place_tree(src, dst):
    shutil.copytree(src, dst, copy_function=place)


def stamp(folder):
    """Size and time of every file (unchanged files keep both), and the checksum list's text."""
    folder = Path(folder)
    out = {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(folder.iterdir()) if p.is_file()}
    sums = folder / "SHA256SUMS"
    return out, sums.read_text(encoding="utf-8") if sums.is_file() else None


# fake Steam library: steamapps/appmanifest, steamapps/depotcache (Steam's depot manifest of the installed version) and
# common/SCRAPSCRAP with the game's code and Steam's current files
lib = ROOT / "lib" / "steamapps"
INST = paths.install_dir(G)                      # steamapps/common/SCRAPSCRAP; the data folder may be inside an .app
REL = G.relative_to(INST)                        # scrapscrap_Data, or scrapscrap.app/Contents/Resources/Data
game = lib / "common" / INST.name
fd = game / REL
fd.mkdir(parents=True)
acf = next(f for f in INST.parent.parent.glob("appmanifest_*.acf") if INST.name in f.read_text(errors="replace"))
shutil.copyfile(acf, lib / acf.name)
steamapps = INST.parent.parent
caches = [steamapps / "depotcache", steamapps.parent / "depotcache", Path.home() / ".steam" / "steam" / "depotcache",
          Path.home() / ".local" / "share" / "Steam" / "depotcache"]
blk = acf.read_text(encoding="utf-8", errors="replace")
(lib / "depotcache").mkdir()
for depot, mid in re.findall(r'"(\d+)"\s*\{\s*"manifest"\s+"(\d+)"', blk[blk.find('"InstalledDepots"'):]):
    f = next((c / f"{depot}_{mid}.manifest" for c in caches if (c / f"{depot}_{mid}.manifest").is_file()), None)
    if f:
        shutil.copyfile(f, lib / "depotcache" / f.name)
code = paths.game_binary(G)
(game / code.relative_to(INST)).parent.mkdir(parents=True, exist_ok=True)
place(code, game / code.relative_to(INST))
for n in ("globalgamemanagers.assets", "globalgamemanagers",
          # the files that level2 and the shared assets refer to: the loader reads them from the data folder and
          # stops when one is missing
          "resources.assets", "resources.assets.resS", "sharedassets0.assets", "sharedassets0.assets.resS"):
    if (G / n).exists():
        place(G / n, fd / n)
place_tree(G / "il2cpp_data", fd / "il2cpp_data")
if (G / "Resources").is_dir():                   # the engine's own resources, also referred to
    place_tree(G / "Resources", fd / "Resources")
for n in ("level2", "sharedassets2.assets"):
    place(NEW / n, fd / n)
import gamesetup  # noqa: E402
needs.ignore_real_game()                         # the real game may be running on this machine
check("the fake library's files are Steam's own (its depot manifest is found)", gamesetup.steam_verified(fd)[0],
      gamesetup.steam_verified(fd)[1])
NEW_SUMS = (NEW / "SHA256SUMS").read_text(encoding="utf-8")
GGM = hashlib.sha256((G / "globalgamemanagers.assets").read_bytes()).hexdigest()

PRINT_KEEP = ("Checking", "Backing", "Recording", "Switching", "Reading", "Recorded", "Stopped", "Done", "Setting up")
SKIPPED = []


def scenario(label, base_cache_dir, mode="setup", versions="", fake_level2=None, old=True):
    """Run the setup (mode "setup": gamesetup.start; "first": the first start, then the offered setup if any) in a
    child process with its own settings. versions: "forget" makes the current version unknown, "know" makes sure it is
    known. Returns (result, job, work folder)."""
    work = ROOT / label
    work.mkdir(parents=True)
    if old:
        (work / "old").mkdir()
        for n in ("level2", "sharedassets2.assets", "SHA256SUMS"):
            place(OLD / n, work / "old" / n)
        old_base = paths.base_dir().parent / f"base-{paths.KNOWN_BUILDS[old_key]['steam_build']}"
        if (old_base / "meta.json").exists() and mode == "setup":
            shutil.copytree(old_base, work / base_cache_dir.replace("{build}", paths.KNOWN_BUILDS[old_key]["steam_build"]))
    gd = fd
    if fake_level2:
        gd = work / "lib" / "steamapps" / "common" / INST.name / REL
        place_tree(ROOT / "lib", work / "lib")
        (gd / "level2").unlink()
        (gd / "level2").write_bytes(fake_level2)
    (work / "config.json").write_text(json.dumps(dict(game_data_dir=str(gd), pristine_dir="old" if old else "backup",
                                                      levels_dir="levels", base_cache_dir=base_cache_dir,
                                                      tools_dir=str(REPO / "tools"), builds_file="builds.json",
                                                      install_log="install_log.json")), encoding="utf-8")
    code = f"""
import sys, time, json
sys.path[:0] = [{str(EDITOR)!r}, {str(REPO / 'tools')!r}]
import paths, gamesetup, firstrun, export_base, installer
installer.game_running = lambda: False            # the fake library has no game process
sums = {{ln.split()[1]: ln.split()[0] for ln in {NEW_SUMS!r}.splitlines() if ln.strip()}}
if {versions!r} == "forget":
    for k in [k for k, b in paths.KNOWN_BUILDS.items() if b["sha256"].get("level2") == sums["level2"]]:
        paths.KNOWN_BUILDS.pop(k, None)
    paths.AUTHOR_BUILDS = frozenset(paths.KNOWN_BUILDS)
elif {versions!r} == "know" and not paths.identify(sums):
    plat = paths.game_platform(paths.game_data_dir())
    paths.KNOWN_BUILDS["test-known"] = dict(label="test", platform=plat, steam_build={new_build!r}, verified="author",
        binary=paths.PLATFORM_BINARY[plat], sha256=dict(sums, **{{"globalgamemanagers.assets": {GGM!r}}}))
    paths.AUTHOR_BUILDS = frozenset(paths.KNOWN_BUILDS)
export = lambda: export_base.main([])
if {mode!r} == "setup":
    st = gamesetup.status(paths.game_data_dir(), paths.pristine_dir())
    gamesetup.start(export)
    while gamesetup.job()["state"] == "running":
        time.sleep(1)
    first = then = None
else:
    st = None
    first = firstrun.run(export)
    then = firstrun.run(export, set_up=True) if first.get("offer") else None
print("RESULT " + json.dumps(dict(status=st, first=first, then=then, job=gamesetup.job(), key=paths.pristine_key(),
      verified=paths.KNOWN_BUILDS.get(paths.pristine_key(), {{}}).get("verified"), base=str(paths.base_dir()))))
"""
    p = subprocess.run([sys.executable, "-I", "-c", code], env=dict(os.environ, SCRAPEDIT_CONFIG=str(work / "config.json")),
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    line = next((ln for ln in p.stdout.splitlines() if ln.startswith("RESULT ")), None)
    if line is None:
        print(p.stdout[-2000:], p.stderr[-2000:])
        return None, None, work
    r = json.loads(line[7:])
    for ln in (r["job"] or {}).get("log", []):
        if ln.startswith(PRINT_KEEP):
            print(f"        {ln}")
    return r, r["job"], work


def config(work):
    return json.loads((work / "config.json").read_text(encoding="utf-8"))


def done_with(work):
    needs.remove(work)      # about 0.9 GB per new backup


if UPDATE:
    old_stamp = stamp(OLD)

    print("a known new version")
    r, j, work = scenario("known", "data/base-{build}", versions="know")
    check("status offers the setup", r and r["status"]["update_ready"] and r["status"]["update_build"], r and r["status"])
    check("the job finished", j and j["state"] == "done", j and j["problem"])
    cfg = config(work)
    check("the settings name the new backup", cfg["pristine_dir"].startswith("backup-"), cfg)
    check("the new backup holds the files with checksums",
          all((work / cfg["pristine_dir"] / n).is_file() for n in ("level2", "sharedassets2.assets", "SHA256SUMS")))
    check("the base data of the new version was read", r and (Path(r["base"]) / "meta.json").is_file(), r and r["base"])
    check("the old originals are untouched", stamp(work / "old") == old_stamp)
    done_with(work)

    print("a version the editor has never seen, old single base folder setting")
    r, j, work = scenario("unknown", "data/base", versions="forget")
    check("the job finished", j and j["state"] == "done", j and j["problem"])
    check("recorded as checked on this computer", r and r["verified"] == "self-check", r and r["verified"])
    check("the local record holds the three file hashes",
          (work / "builds.json").is_file() and len(next(iter(json.loads((work / "builds.json").read_text()).values()))["sha256"]) == 3)
    cfg = config(work)
    check("base data is now kept per game version", "{build}" in cfg["base_cache_dir"], cfg)
    check("the previous base data is kept under its version",
          (work / "data" / f"base-{paths.KNOWN_BUILDS[old_key]['steam_build']}").is_dir() or not (paths.base_dir().parent
          / f"base-{paths.KNOWN_BUILDS[old_key]['steam_build']}" / "meta.json").exists())
    done_with(work)

    print("game files that are not Steam's own")
    r, j, work = scenario("modified", "data/base-{build}", fake_level2=b"an editor level is installed")
    check("status does not offer the setup and says why",
          r and not r["status"]["update_ready"] and "Verify the game files in Steam" in (r["status"]["update_problem"] or ""),
          r and r["status"])
    check("the job stops before writing anything",
          j and j["state"] == "failed" and not any(p.name.startswith("backup-") for p in work.iterdir()), j and j["problem"])
    check("the settings are unchanged", config(work)["pristine_dir"] == "old")
    done_with(work)

    print("first start: a backup of an older version, the game was updated")
    r, j, work = scenario("first-update", "data/base-{build}", mode="first")
    f, t = (r or {}).get("first") or {}, (r or {}).get("then") or {}
    check("the first start offers the setup for the new version",
          f.get("kind") == "update" and f.get("offer") == {"build": new_build}, f)
    check("the offered setup runs and the editor is ready", t.get("state") == "ok" and j and j["state"] == "done", t or j)
    cfg = config(work)
    check("new backup beside the old one, settings switched",
          cfg["pristine_dir"] == f"backup-{new_build}" and (work / cfg["pristine_dir"] / "SHA256SUMS").is_file(), cfg)
    check("the old originals are untouched", stamp(work / "old") == old_stamp)
    done_with(work)
else:
    SKIPPED.append("the two update cases (they need backup/ holding the originals of an older version known to the "
                   f"editor; backup/ is {old_key or 'missing'}, the current originals are {new_key})")
    print(f"SKIP  {SKIPPED[-1]}")

print("first start: no backup, a game version the editor does not know")
r, j, work = scenario("first-unknown", "data/base-{build}", mode="first", versions="forget", old=False)
f = (r or {}).get("first") or {}
check("the first start sets the editor up by itself", f.get("state") == "ok" and j and j["state"] == "done", f or j)
check("recorded as checked on this computer", r and r["verified"] == "self-check", r and r["verified"])
cfg = config(work)
check("the backup is backup-<build>, with checksums",
      cfg["pristine_dir"] == f"backup-{new_build}" and (work / cfg["pristine_dir"] / "SHA256SUMS").read_text(encoding="utf-8")
      == NEW_SUMS and not (work / "backup").exists(), cfg)
check("the base data of the new version was read", r and (Path(r["base"]) / "meta.json").is_file(), r and r["base"])
done_with(work)

print("first start: no backup, a known game version")
r, j, work = scenario("first-known", "data/base-{build}", mode="first", versions="know", old=False)
f = (r or {}).get("first") or {}
check("the first start makes the backup and the base data", f.get("state") == "ok", f)
check("no setup job, no local record, the configured backup folder",
      j is None and not (work / "builds.json").exists() and config(work)["pristine_dir"] == "backup"
      and (work / "backup" / "SHA256SUMS").read_text(encoding="utf-8") == NEW_SUMS, (j, config(work)))
done_with(work)

print(f"\n{passed} passed, {len(failures)} failed" + (f", SKIPPED: {'; '.join(SKIPPED)}" if SKIPPED else ""))
sys.exit(1 if failures else 0)
