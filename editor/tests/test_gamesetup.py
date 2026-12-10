# SPDX-License-Identifier: GPL-3.0-or-later
"""Setting the editor up for a new game version (editor/gamesetup.py), in a fake Steam library: symbolic links to the
game's code and to Steam's own files of the current version, and originals of an older version as the editor's backup.

  - status offers the setup only when the game was updated and its files are Steam's own
  - the setup job backs up, self-checks, switches the settings and reads the base data; nothing else is written
  - a game version the editor has never seen is adopted after its self-checks (recorded as checked on this computer)
  - game files that are not Steam's own stop the job before anything is written

Needs: the game installed with Steam's depot manifest, the configured originals of the game's current version, and
backup/ holding the originals of an older version. Skips otherwise. About four minutes. Writes only to a temporary
folder; never touches the game, the backups, the settings or the levels.
Run: python -I editor/tests/test_gamesetup.py
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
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
new_key, old_key = gamefiles.pristine_build(NEW), gamefiles.pristine_build(OLD) if (OLD / "level2").exists() else None
if man is None or not new_key or not old_key or new_key == old_key:
    print(f"SKIP  test_gamesetup: needs Steam's depot manifest ({why or 'ok'}), the current originals and backup/ with an "
          "older version")
    sys.exit(0)

ROOT = Path(tempfile.mkdtemp(prefix="scrapedit-gamesetup-test-"))
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


# fake Steam library: steamapps/appmanifest + common/SCRAPSCRAP with the game's code and Steam's current files
lib = ROOT / "lib" / "steamapps"
game = lib / "common" / G.parent.name
fd = game / G.name
fd.mkdir(parents=True)
acf = next(f for f in G.parent.parent.parent.glob("appmanifest_*.acf") if G.parent.name in f.read_text(errors="replace"))
shutil.copyfile(acf, lib / acf.name)
for n in ("GameAssembly.so", "GameAssembly.dll"):
    if (G.parent / n).exists():
        os.symlink(G.parent / n, game / n)
for n in ("globalgamemanagers.assets", "globalgamemanagers", "il2cpp_data"):
    os.symlink(G / n, fd / n)
for n in ("level2", "sharedassets2.assets"):
    os.symlink(NEW / n, fd / n)

PRINT_KEEP = ("Checking", "Backing", "Recording", "Switching", "Reading", "recorded", "stopped", "done")


def scenario(label, base_cache_dir, forget_new=False, fake_level2=None):
    """Run the setup in a child process with its own settings. Returns (status, job, files in the work folder)."""
    work = ROOT / label
    (work / "old").mkdir(parents=True)
    for n in ("level2", "sharedassets2.assets", "SHA256SUMS"):
        os.symlink(OLD / n, work / "old" / n)
    old_base = paths.base_dir().parent / f"base-{paths.KNOWN_BUILDS[old_key]['steam_build']}"
    if (old_base / "meta.json").exists():
        target = work / base_cache_dir.replace("{build}", paths.KNOWN_BUILDS[old_key]["steam_build"])
        shutil.copytree(old_base, target)
    gd = fd
    if fake_level2:
        gd = work / "lib" / "steamapps" / "common" / G.parent.name / G.name
        shutil.copytree(ROOT / "lib", work / "lib", symlinks=True)
        (gd / "level2").unlink()
        (gd / "level2").write_bytes(fake_level2)
    (work / "config.json").write_text(json.dumps(dict(game_data_dir=str(gd), pristine_dir="old", levels_dir="levels",
                                                      base_cache_dir=base_cache_dir, tools_dir=str(REPO / "tools"),
                                                      builds_file="builds.json", install_log="install_log.json")), encoding="utf-8")
    code = f"""
import sys, time, json
sys.path[:0] = [{str(EDITOR)!r}, {str(REPO / 'tools')!r}]
import paths, gamesetup, export_base, installer
installer.game_running = lambda: False            # the fake library has no game process
if {forget_new!r}:
    del paths.KNOWN_BUILDS[{new_key!r}]
    paths.AUTHOR_BUILDS = frozenset(paths.KNOWN_BUILDS)
st = gamesetup.status(paths.game_data_dir(), paths.pristine_dir())
gamesetup.start(lambda: export_base.main([]))
while gamesetup.job()["state"] == "running":
    time.sleep(1)
print("RESULT " + json.dumps(dict(status=st, job=gamesetup.job(), key=paths.pristine_key(),
      verified=paths.KNOWN_BUILDS.get(paths.pristine_key(), {{}}).get("verified"), base=str(paths.base_dir()))))
"""
    import subprocess
    p = subprocess.run([sys.executable, "-I", "-c", code], env=dict(os.environ, SCRAPEDIT_CONFIG=str(work / "config.json")),
                       capture_output=True, text=True)
    line = next((ln for ln in p.stdout.splitlines() if ln.startswith("RESULT ")), None)
    if line is None:
        print(p.stdout[-2000:], p.stderr[-2000:])
        return None, None, work
    r = json.loads(line[7:])
    for ln in r["job"]["log"]:
        if ln.startswith(PRINT_KEEP):
            print(f"        {ln}")
    return r, r["job"], work


print("a known new version")
r, j, work = scenario("known", "data/base-{build}")
check("status offers the setup", r and r["status"]["update_ready"] and r["status"]["update_build"], r and r["status"])
check("the job finished", j and j["state"] == "done", j and j["problem"])
cfg = json.loads((work / "config.json").read_text(encoding="utf-8"))
check("the settings name the new backup", cfg["pristine_dir"].startswith("backup-"), cfg)
check("the new backup holds the files with checksums",
      all((work / cfg["pristine_dir"] / n).is_file() for n in ("level2", "sharedassets2.assets", "SHA256SUMS")))
check("the base data of the new version was read", r and (Path(r["base"]) / "meta.json").is_file(), r and r["base"])
check("the old originals are untouched (still links to backup/)", all((work / "old" / n).is_symlink() for n in ("level2", "SHA256SUMS")))

print("a version the editor has never seen, old single base folder setting")
r, j, work = scenario("unknown", "data/base", forget_new=True)
check("the job finished", j and j["state"] == "done", j and j["problem"])
check("recorded as checked on this computer", r and r["verified"] == "self-check", r and r["verified"])
check("the local record holds the three file hashes",
      (work / "builds.json").is_file() and len(next(iter(json.loads((work / "builds.json").read_text()).values()))["sha256"]) == 3)
cfg = json.loads((work / "config.json").read_text(encoding="utf-8"))
check("base data is now kept per game version", "{build}" in cfg["base_cache_dir"], cfg)
check("the previous base data is kept under its version", (work / "data" / f"base-{paths.KNOWN_BUILDS[old_key]['steam_build']}").is_dir())

print("game files that are not Steam's own")
r, j, work = scenario("modified", "data/base-{build}", fake_level2=b"an editor level is installed")
check("status does not offer the setup and says why", r and not r["status"]["update_ready"] and "Verify the game files in Steam" in (r["status"]["update_problem"] or ""),
      r and r["status"])
check("the job stops before writing anything", j and j["state"] == "failed" and not any(p.name.startswith("backup-") for p in work.iterdir()),
      j and j["problem"])
check("the settings are unchanged", json.loads((work / "config.json").read_text(encoding="utf-8"))["pristine_dir"] == "old")

shutil.rmtree(ROOT, ignore_errors=True)
print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
