# SPDX-License-Identifier: GPL-3.0-or-later
"""The Windows app's start with files missing (packaging/windows/appfiles.py, and app.py main(), load(),
cannot_start()). Windows' Extract All writes the program first and the libraries over the next 20 seconds or so; a
start in that time failed inside numpy with a traceback and numpy's advice text. Now:

1. appfiles: the build's list of the app's files (_internal/app-files.json) against a stand-in app folder laid out
   like the real one: complete, it passes; a listed file missing or of another size is named; files that are not
   listed (an earlier copy's settings beside the program, logs), a renamed program and a missing list pass; a list
   that cannot be read is reported. It takes milliseconds.
2. The launcher's main(), as the frozen app (FROZEN set, in a child process, stand-ins for the editor server, the
   window library and the message box): complete, it goes on to the editor server; a listed file missing, or the
   server's import failing as numpy's did, ends with exit code 1, the message box shows the plain message only (no traceback, no library's
   advice), and the detail is in the log; with no log possible the message still shows.

No Windows, no PyInstaller, no pywebview and no game files are needed.

Run: python -I editor/tests/test_app_files.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WINDOWS = REPO / "packaging" / "windows"
sys.path.insert(0, str(WINDOWS))
import appfiles  # noqa: E402
import app as launcher  # noqa: E402

PROGRAM = "SCRAPSCRAP Levels.exe"
fails = 0


def check(msg, ok, extra=None):
    global fails
    print(f"{'ok  ' if ok else 'FAIL'} {msg}" + ("" if ok or extra is None else f": {extra}"))
    fails += 0 if ok else 1


def stand_in(folder, many=600):
    """An app folder laid out like the real one (program, its .exe.config, _internal with nested folders and DLLs),
    with many small files in all. Returns its path."""
    app = Path(folder) / "SCRAPSCRAP Levels"
    files = {PROGRAM: b"MZ" + b"\0" * 300, f"{PROGRAM}.config": b"<configuration/>",
             "_internal/base_library.zip": b"PK" * 50, "_internal/python313.dll": b"MZ" * 70,
             "_internal/numpy/_core/_multiarray_umath.cp313-win_amd64.pyd": b"MZ" * 90,
             "_internal/numpy.libs/libscipy_openblas64_-x.dll": b"MZ" * 120,
             "_internal/numpy.libs/msvcp140-x.dll": b"MZ" * 40,
             "_internal/editor/static/index.html": b"<!DOCTYPE html>",
             "_internal/empty.txt": b""}
    for i in range(many - len(files)):
        files[f"_internal/pkg{i % 40}/sub{i % 7}/m{i}.pyd"] = b"x" * (i % 97)
    for rel, data in files.items():
        p = app / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return app


# ---------------------------------------------------------------- 1. the list and the check
with tempfile.TemporaryDirectory() as tmp:
    app = stand_in(tmp)
    check("with no list nothing is checked (a run from source, the Mac app, an older build)",
          appfiles.check(app) is None)
    listed = appfiles.write(app, PROGRAM)
    data = json.loads(listed.read_text(encoding="utf-8"))
    check("the list is _internal/app-files.json", listed == app / "_internal" / "app-files.json", listed)
    check("it lists every file but the program and itself, with sizes",
          PROGRAM not in data["sizes"] and "_internal/app-files.json" not in data["sizes"]
          and data["files"] == len(data["sizes"]) == 599 and data["sizes"]["_internal/empty.txt"] == 0
          and data["sizes"][f"{PROGRAM}.config"] == 16, {k: data[k] for k in ("files", "bytes")})
    t = time.perf_counter()
    result = appfiles.check(app)
    took = time.perf_counter() - t
    check("complete: it passes", result is None, result)
    check(f"in milliseconds ({took * 1000:.1f} ms for 600 files; the real app has about 570)", took < 1.0, took)

    dll = app / "_internal/numpy.libs/libscipy_openblas64_-x.dll"
    os.rename(dll, dll.with_suffix(".gone"))
    result = appfiles.check(app) or ""
    check("one listed DLL missing: it is named", "missing: _internal/numpy.libs/libscipy_openblas64_-x.dll" in result
          and "1 of the 599 files" in result, result)
    os.rename(dll.with_suffix(".gone"), dll)
    pyd = app / "_internal/numpy/_core/_multiarray_umath.cp313-win_amd64.pyd"
    pyd.write_bytes(b"MZ")
    result = appfiles.check(app) or ""
    check("a listed file of another size (half written): it is named",
          "other size: _internal/numpy/_core/_multiarray_umath.cp313-win_amd64.pyd (2 bytes, listed 180)" in result,
          result)
    pyd.write_bytes(b"MZ" * 90)
    (app / "config.json").write_text("{}", encoding="utf-8")
    (app / "logs").mkdir()
    (app / "logs" / "app.log").write_text("old", encoding="utf-8")
    os.rename(app / PROGRAM, app / "Renamed.exe")
    result = appfiles.check(app)
    check("files that are not listed, and a renamed program, are no alarm", result is None, result)
    os.rename(app / "Renamed.exe", app / PROGRAM)
    listed.write_text("{not json", encoding="utf-8")
    result = appfiles.check(app) or ""
    check("a list that cannot be read is reported", "cannot be read" in result, result)

# ---------------------------------------------------------------- 2. the launcher, as the frozen app
DRIVER = r'''
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])                          # packaging/windows
import app
sys.path.insert(0, sys.argv[2])                          # the stand-in editor server
app.FROZEN = True
bundle = Path(sys.argv[3])
app.bundle_dirs = lambda: (bundle, bundle / "_internal")
seen = Path(sys.argv[4])
app.alert = lambda text: seen.write_text(text, encoding="utf-8")
import dataroot
dataroot.adoption_plan = lambda *a, **k: None            # no earlier copy beside this stand-in
sys.argv = [sys.argv[0]]
app.main()
'''
SERVER = r'''
import os
from pathlib import Path
if os.environ["STAND_IN"] == "dll":
    raise ImportError("DLL load failed while importing _multiarray_umath: The specified module could not be found.")
Path(os.environ["STAND_IN_MARK"]).write_text("server imported", encoding="utf-8")
os._exit(0)
'''


def start(tmp, name, mode="ok", drop=None, no_log=False):
    """Run main() as the frozen app in a child process. Returns (exit code, what the message box showed or None,
    the log's text, whether the editor server was reached)."""
    base = Path(tmp) / name
    app = stand_in(base, many=40)
    appfiles.write(app, PROGRAM)
    if drop:
        (app / drop).unlink()
    mods = base / "mods"
    mods.mkdir()
    (mods / "server.py").write_text(SERVER, encoding="utf-8")
    (mods / "webview.py").write_text("settings = {}\n", encoding="utf-8")   # imported before the server; not reached
    (base / "driver.py").write_text(DRIVER, encoding="utf-8")
    data, seen, mark = base / "data", base / "seen.txt", base / "mark.txt"
    data.mkdir()
    if no_log:
        (data / "logs").write_text("a file where the log folder would be", encoding="utf-8")
    env = dict(os.environ, SCRAPEDIT_DATA_ROOT=str(data), SCRAPEDIT_PAIRING_DIR=str(base / "pairing"),
               SCRAPEDIT_NO_START_CHECK="1", STAND_IN=mode, STAND_IN_MARK=str(mark))
    env.pop("SCRAPEDIT_CONFIG", None)
    r = subprocess.run([sys.executable, "-I", str(base / "driver.py"), str(WINDOWS), str(mods), str(app), str(seen)],
                       env=env, capture_output=True, text=True, timeout=120)
    log = data / "logs" / "app.log"
    return (r.returncode, seen.read_text(encoding="utf-8") if seen.exists() else None,
            log.read_text(encoding="utf-8") if log.is_file() else "", mark.exists(), r.stdout + r.stderr)


def plain(text):
    return text == launcher.MISSING_FILES and not any(w in text for w in ("Traceback", "IMPORTANT", "numpy", "DLL"))


with tempfile.TemporaryDirectory() as tmp:
    code, seen, log, reached, out = start(tmp, "complete")
    check("complete: the start goes on to the editor server, no message", code == 0 and reached and seen is None,
          (code, seen, out[-600:]))
    check("and its log has the usual start line, no 'cannot start'", "SCRAPSCRAP Levels start" in log
          and "cannot start" not in log, log[-400:])

    code, seen, log, reached, out = start(tmp, "missing", drop="_internal/numpy.libs/msvcp140-x.dll")
    check("a listed DLL missing: exit code 1, the editor server is not reached", code == 1 and not reached,
          (code, reached, out[-600:]))
    check("the message box shows the plain message only", plain(seen or ""), seen)
    check("the log has the detail (which file)", "cannot start" in log
          and "missing: _internal/numpy.libs/msvcp140-x.dll" in log, log[-600:])

    code, seen, log, reached, out = start(tmp, "dll", mode="dll")
    check("the server's import fails as numpy's did: exit code 1", code == 1 and not reached, (code, out[-600:]))
    check("the message box shows the plain message only", plain(seen or ""), seen)
    check("the log has the technical detail", "cannot start" in log and "DLL load failed while importing "
          "_multiarray_umath" in log and "Traceback" in log, log[-800:])

    code, seen, log, reached, out = start(tmp, "nolog", drop="_internal/python313.dll", no_log=True)
    check("no log possible: the message still shows, exit code 1", code == 1 and plain(seen or ""),
          (code, seen, out[-600:]))

# ---------------------------------------------------------------- 3. run from source, nothing is hidden
launcher.FROZEN = False
try:
    launcher.load("no_such_module_of_the_editor")
    check("from source an import error is raised as it is", False)
except ImportError:
    check("from source an import error is raised as it is", True)

print(f"\n{'FAIL' if fails else 'PASS'}: {fails} failed")
sys.exit(1 if fails else 0)
