# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for installer.py against a stand-in game folder in a temporary directory (never the real game).

Run: python -I editor/tests/test_installer.py
"""
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

ROOT = needs.temp_root("scrapedit-installer-test-")
GAME, BACKUP, LEVELS, OUT = ROOT / "game", ROOT / "backup", ROOT / "levels", ROOT / "out"
FAKE_PROC = "fake-scrapgame-x"
FILES = ("level2", "sharedassets2.assets")


def blob(seed, size):
    h, out, n = hashlib.sha256(str(seed).encode()).digest(), bytearray(), 0
    while len(out) < size:
        out += hashlib.sha256(h + n.to_bytes(8, "little")).digest() * 64
        n += 1
    return bytes(out[:size])


def write_set(folder, seed):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "level2").write_bytes(blob(f"{seed}-l2", 3 << 20))
    (folder / "sharedassets2.assets").write_bytes(blob(f"{seed}-sa", 40 << 20))
    return {f: hashlib.sha256((folder / f).read_bytes()).hexdigest() for f in FILES}


ORIG = write_set(GAME, "original")
BUILD_A = write_set(LEVELS / "lvA" / "build", "a")
BUILD_X = write_set(OUT / "x", "x")
(LEVELS / "lvA" / "level.json").write_text("{}")
CFG = ROOT / "config.json"
CFG.write_text(json.dumps(dict(game_data_dir=str(GAME), pristine_dir=str(BACKUP), levels_dir=str(LEVELS), build_dirs_extra=[str(OUT)],
                               game_process_names=[FAKE_PROC, FAKE_PROC + ".exe"], original_sha256=ORIG, install_log=str(ROOT / "install_log.json"),
                               base_cache_dir=str(ROOT / "base"), tools_dir=str(ROOT / "tools"))))
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paths  # noqa: E402
import installer  # noqa: E402
needs.ignore_real_game()                         # the real game may be running on this machine

assert paths.game_data_dir() == GAME.resolve(), "config override not used"
results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail else ""))


def game_hashes():
    return {f: hashlib.sha256((GAME / f).read_bytes()).hexdigest() for f in FILES}


def raises(fn, text):
    try:
        fn()
    except installer.InstallError as e:
        return text.lower() in str(e).lower(), str(e)
    return False, "no error"


def running_as(proc, name, secs=10):
    """Wait until the stand-in process runs under its own name (its start has finished), up to secs: a fixed half
    second was not always enough on GitHub's macOS runner. Returns what psutil last saw of it, for a check's detail."""
    import psutil
    seen, end = "not seen", time.time() + secs
    while time.time() < end:
        if proc.poll() is not None:
            return f"it ended at once, exit {proc.returncode}"
        try:
            p = psutil.Process(proc.pid)
            got = (p.name(), Path(p.exe()).name)
        except psutil.Error as e:
            seen = repr(e)
        else:
            seen = f"seen as {got[0]!r}, program {got[1]!r}"
            if name.lower() in (got[0].lower(), got[1].lower()):
                return seen
        time.sleep(0.1)
    return seen


def place_stand_in(src, dst):
    """The stand-in program at dst: a copy under another name. On macOS the copy is signed again, for this computer only
    (codesign comes with the system): python.org's Python is signed together with its app's Info.plist, so macOS stops a
    plain copy of it outside the app at once (SIGKILL, "Taskgated Invalid Signature"). Not a hard link: macOS names a
    process's program by its file, so while there is a link, this test's own Python is given the stand-in's path too and
    counts as the running game."""
    shutil.copy(src, dst)
    if sys.platform == "darwin":
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(dst)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def no_temp_files():
    return not list(GAME.glob("*" + installer.TMP_SUFFIX)) and not list(BACKUP.glob("*" + installer.TMP_SUFFIX))


# 1. status of the untouched stand-in
check("status: original", installer.installed()["kind"] == "original", installer.installed()["label"])

# 2. game running refusal (mocked) leaves everything alone, takes no backup
real_running = installer.game_running
installer.game_running = lambda: True
ok, msg = raises(lambda: installer.install(LEVELS / "lvA" / "build", "level lvA"), "game is running")
check("refuses while the game runs (mocked)", ok, msg)
check("  game files untouched, no backup taken", game_hashes() == ORIG and not BACKUP.exists())
installer.game_running = real_running

# 3. real process detection: run a stand-in process with the configured name (a copy of sleep, or of ping on Windows)
if sys.platform == "win32":
    stand_in = (Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "PING.EXE", FAKE_PROC + ".exe", ["-n", "30", "127.0.0.1"])
elif sys.platform == "darwin":       # macOS stops a copy of a system program (/bin/sleep) at once; one of Python runs, signed again
    # The program running this test, not sys.executable: in a framework build of Python (python.org's, which GitHub's
    # macOS runners install) bin/python3.x is a launcher that replaces itself with Resources/Python.app/Contents/MacOS/
    # Python (CPython Makefile.pre.in installs Mac/pythonw there; Mac/Tools/pythonw.c), so a copy runs as "Python".
    import psutil
    stand_in = (Path(psutil.Process().exe()), FAKE_PROC, ["-c", "import time; time.sleep(30)"])
else:
    stand_in = (Path(shutil.which("sleep") or "/nonexistent"), FAKE_PROC, ["30"])
STAND_IN_ENV = dict(os.environ, PYTHONHOME=sys.base_prefix) if sys.platform == "darwin" else None  # the copy finds its library
runs = stand_in[0].is_file()
if runs:
    exe = ROOT / stand_in[1]
    place_stand_in(stand_in[0], exe)
    proc = subprocess.Popen([str(exe), *stand_in[2]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=STAND_IN_ENV)
    seen = running_as(proc, exe.name)
    runs = not (proc.poll() is not None and proc.returncode < 0)
    if not runs:                         # stopped by the system at once: no stand-in can run on this machine
        print(f"SKIP  real process detection: the stand-in was stopped by the system ({seen})")
    else:
        try:
            check("detects a running process by name (psutil)", installer.game_running(), seen)
            ok, msg = raises(lambda: installer.restore(), "game is running")
            check("  restore refused while it runs", ok, msg)
        finally:
            proc.kill(); proc.wait()
        gone = time.time() + 10          # GitHub's Windows runner has listed the ended stand-in a moment after wait()
        while installer.game_running() and time.time() < gone:
            time.sleep(0.2)
        check("  not running after it exits", not installer.game_running())
else:
    print("SKIP  real process detection: no stand-in program found")

# 3b. the tests ignore the real game (needs.ignore_real_game): a process with the game's own name is not seen
if runs and sys.platform != "win32":
    exe = ROOT / "scrapscrap.x86_64"
    place_stand_in(stand_in[0], exe)
    proc = subprocess.Popen([str(exe), *stand_in[2]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=STAND_IN_ENV)
    seen = running_as(proc, exe.name)
    try:
        wrapped, real = installer.game_running(), installer.game_running.real()   # (the unwrapped check does see it)
        check("a process with the real game's name is ignored by the tests", not wrapped and real,
              f"the tests' check {wrapped}, the real one {real}; the stand-in {seen}")
    finally:
        proc.kill(); proc.wait()

# 4. install: takes the backup first, then installs, verifies
POSIX = os.name == "posix"
if POSIX:                                                  # Steam's game files are 0755; a new file would be 0644
    for f in FILES:
        (GAME / f).chmod(0o755)
modes = lambda: {f: stat.S_IMODE((GAME / f).stat().st_mode) for f in FILES}  # noqa: E731
mtimes = lambda: {f: (GAME / f).stat().st_mtime_ns for f in FILES}  # noqa: E731
for f in FILES:                                            # Steam's files are older than anything the test writes
    os.utime(GAME / f, ns=(1_600_000_000 * 10**9, 1_600_000_000 * 10**9))
ORIG_MTIME = mtimes()
installer.install(LEVELS / "lvA" / "build", "level lvA", meta=dict(level="lvA"))
if POSIX:
    check("install: the game files keep their mode (0755)", modes() == {f: 0o755 for f in FILES}, modes())
sums = installer.read_sums(BACKUP)
check("install: backup taken with SHA256SUMS", sums == ORIG and all(hashlib.sha256((BACKUP / f).read_bytes()).hexdigest() == ORIG[f] for f in FILES))
check("install: game files are the build", game_hashes() == BUILD_A)
st = installer.installed()
check("status: build of lvA", st["kind"] == "build" and st.get("level") == "lvA", st["label"])
(LEVELS / "lvA" / "build_input").mkdir(exist_ok=True)       # the build record: when the build finished
(LEVELS / "lvA" / "build_input" / "built_from.json").write_text(json.dumps({"built": True, "time": "2026-12-11T09:34:05"}))
check("status: the build is labelled with the time it finished", "built 2026-12-11 09:34" in installer.installed()["label"],
      installer.installed()["label"])
check("no temp files left", no_temp_files())

# 5. status recognises a build from the extra folder (out/)
installer.install(OUT / "x", "out/x")
st = installer.installed()
check("status: build from out/", st["kind"] == "build" and "x" in st["label"], st["label"])

# 6. restore
installer.restore()
check("restore: originals back", game_hashes() == ORIG and installer.installed()["kind"] == "original")
if POSIX:
    check("restore: the game files keep their mode (0755)", modes() == {f: 0o755 for f in FILES}, modes())
check("restore: the game files get their original modification time back", mtimes() == ORIG_MTIME, (mtimes(), ORIG_MTIME))

# 7. interrupted copy: the game files stay whole and no temp file remains
calls = {"n": 0, "at": 1}          # chunk callbacks: 1 = in level2 (one 8 MB chunk), 4 = inside sharedassets2.assets
def stop_midway():
    calls["n"] += 1
    if calls["n"] == calls["at"]:
        raise KeyboardInterrupt("simulated interruption")
try:
    installer.install(LEVELS / "lvA" / "build", "level lvA", abort_check=stop_midway)
    interrupted = False
except KeyboardInterrupt:
    interrupted = True
check("interrupted copy: stopped", interrupted)
check("  game files untouched, no temp files", game_hashes() == ORIG and no_temp_files())
# the same after the first file was staged and the second interrupted
calls.update(n=0, at=4)
try:
    installer.install(LEVELS / "lvA" / "build", "level lvA", abort_check=stop_midway)
except KeyboardInterrupt:
    pass
check("  interrupted in the second file: game untouched, no temp files", game_hashes() == ORIG and no_temp_files())

# 8. leftover temp file from a crash is cleaned up by the next run
(GAME / ("level2" + installer.TMP_SUFFIX)).write_bytes(b"half")
installer.install(LEVELS / "lvA" / "build", "level lvA")
check("stale temp file removed by the next install", no_temp_files() and game_hashes() == BUILD_A)
installer.restore()

# 9. damaged backup: refused, nothing written (backup not rewritten, game untouched)
installer.install(LEVELS / "lvA" / "build", "level lvA")
data = bytearray((BACKUP / "level2").read_bytes()); data[1000] ^= 0xFF
(BACKUP / "level2").write_bytes(bytes(data))
before_backup = hashlib.sha256((BACKUP / "level2").read_bytes()).hexdigest()
ok, msg = raises(lambda: installer.restore(), "damaged")
check("damaged backup: restore refused", ok, msg)
ok, msg = raises(lambda: installer.install(OUT / "x", "out/x"), "damaged")
check("damaged backup: install refused too", ok, msg)
check("  backup not rewritten, game untouched", hashlib.sha256((BACKUP / "level2").read_bytes()).hexdigest() == before_backup and game_hashes() == BUILD_A)

# 10. no backup and the game is not pristine: refused, no backup written
shutil.rmtree(BACKUP)
ok, msg = raises(lambda: installer.install(OUT / "x", "out/x"), "not the shipped originals")
check("no backup + modified game: refused", ok, msg)
check("  no backup files written", not BACKUP.exists() or not any(BACKUP.iterdir()))
st = installer.installed()
check("status: still knows the installed build from its folder", st["kind"] == "build", st["label"])

# 11. unknown modified files
(GAME / "level2").write_bytes(blob("weird", 3 << 20))
check("status: unknown modified files", installer.installed()["kind"] == "unknown", installer.installed()["label"])

# 12. backup folder with files but no SHA256SUMS: refused (cannot be trusted), not touched
for f in FILES:
    (GAME / f).write_bytes(blob(f"original-{'l2' if f == 'level2' else 'sa'}", (3 if f == "level2" else 40) << 20))
check("  (stand-in originals rebuilt)", game_hashes() == ORIG)
BACKUP.mkdir()
(BACKUP / "level2").write_bytes(b"something")
ok, msg = raises(lambda: installer.install(LEVELS / "lvA" / "build", "level lvA"), "cannot be trusted")
check("backup files without SHA256SUMS: refused", ok, msg)
check("  untouched", (BACKUP / "level2").read_bytes() == b"something" and game_hashes() == ORIG)
shutil.rmtree(BACKUP)

# 13. missing game folder
cfg = json.loads(CFG.read_text()); paths._cfg = None
CFG.write_text(json.dumps(dict(cfg, game_data_dir=str(ROOT / "nope"))))
ok, msg = raises(lambda: installer.restore(), "does not exist")
check("missing game folder: clear error", ok, msg)
check("status: missing game folder", installer.installed()["kind"] == "missing")
CFG.write_text(json.dumps(cfg)); paths._cfg = None

# 14. background job with progress, and one job at a time
j = installer.start("install", LEVELS / "lvA" / "build", label="level lvA")
try:
    installer.start("restore")
    second = False
except installer.InstallError:
    second = True
check("only one job at a time", second)
seen = []
while installer.job()["state"] == "running":
    seen.append(installer.job()["done"]); time.sleep(0.005)
fin = installer.job()
check("job finished with progress", fin["state"] == "done" and fin["done"] >= fin["total"] > 0 and game_hashes() == BUILD_A, f"{fin['message']} {fin['done']}/{fin['total']}")
j = installer.start("restore")
while installer.job()["state"] == "running":
    time.sleep(0.01)
check("restore job", installer.job()["state"] == "done" and game_hashes() == ORIG, installer.job()["message"])
installer.game_running = lambda: True
installer.start("restore")
while installer.job()["state"] == "running":
    time.sleep(0.01)
check("job reports the refusal", installer.job()["state"] == "error" and "running" in installer.job()["message"], installer.job()["message"])
installer.game_running = real_running

log = json.loads((ROOT / "install_log.json").read_text())
check("install log written", len(log) >= 5 and log[-1]["kind"] == "original")

bad = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(bad)}/{len(results)} passed" + (f"; FAILED: {bad}" if bad else ""))
sys.exit(1 if bad else 0)
