# Windows app packaging

Packages the editor, unchanged, as a double-clickable Windows program with its own window ("SCRAPSCRAP Levels"):
no Python install, no console window, no browser tab. From 1.5.0 the app is published with each release as a zip,
`SCRAPSCRAP-Levels-<version>-windows.zip`; it is not signed.

- `app.py` is the launcher. It starts the editor server (`editor/server.py`, `main()`) on 127.0.0.1 in a background
  thread, on the port from the editor's settings when it is free (else any free port), and shows the page in a
  pywebview window (Edge WebView2, part of Windows 11). Closing the window ends the program. While a level is being
  built it asks nothing: it cancels the build, as the build window's Cancel does, and closes once the build has
  stopped (the title says "stopping the build"; at most 60 seconds, the editor's choice), so the level's last build
  stays as it was. From the moment it starts closing, the server starts no new build (`server.refuse_builds`). The
  Mac app (`packaging/macos/mac_app.py`) runs the same `main()`, so it closes the same way. Server output goes to `logs\app.log` in the per-user data folder (see "Where it keeps things").
- `scrapscrap-levels.spec` is the PyInstaller spec: onedir, windowed. MuJoCo (the fallback physics engine) is left
  out unless `SCRAPSCRAP_WITH_MUJOCO=1` is set when PyInstaller runs; Box3D, the main engine, is loaded from the
  game's own folder at run time (`tools/box3d.py`), so nothing of it is bundled.
- `app.exe.config` goes beside the program as `SCRAPSCRAP Levels.exe.config` (the spec copies it there), where .NET
  Framework reads it. Windows' own unzip (Extract All) marks every file of a downloaded zip as coming from the
  internet, and .NET then refused pythonnet's `Python.Runtime.dll`, which the window needs: the app stopped at start
  with "Failed to resolve Python.Runtime.Loader.Initialize" (#105). Its `loadFromRemoteSources` setting lets .NET load
  the app's own DLLs with that mark. A folder built on the same PC has no mark, so it started either way.
- `appfiles.py` is the list of the app's own files. The spec writes `_internal\app-files.json` at the end of the
  build (every file of the app's folder with its size, the program and the list itself left out), and the launcher
  compares the folder with it first thing at each start: a few milliseconds (about 10 ms for the 573 files of
  1.5.0-rc.7), nothing is opened or read, files that are not in the list are ignored. If a listed file is missing or
  has another size, the app shows one small window ("could not start because some of its files are missing or not
  complete ... If the zip is still being unpacked, wait until that has finished ...") and ends with exit code 1; the
  detail goes to `logs\app.log`. The first large imports (the editor server, the window library) are wrapped the same
  way, so an `ImportError` or `OSError` there gives the same message and never a traceback (`load()` and
  `cannot_start()` in `app.py`). Why: Windows' Extract All writes the program first and the rest of the app over the
  next 20 seconds or so, while the app's folder already shows its final contents. A start in that time stopped with
  numpy's long "IMPORTANT: PLEASE READ THIS" error: `numpy.libs` and its two DLLs were not on disk yet.
- `make_zip.py` makes the release zip from the built folder: standard library only, the folder under its own name,
  deflate, a fixed order with everything under `_internal` first, then the `.exe.config`, then the program last. It
  refuses a folder that does not match the build's list of files. A tool that unpacks in the zip's order (tar,
  Python's zipfile; 7-Zip and most others are expected to, not checked) then writes the program only when the rest
  is there. Extract All does not keep to the zip's order (measured on Windows 11 with 1.5.0-rc.7: it writes each
  folder's own files in name order, then its subfolders, so the program first whatever the zip says); for it, the
  start check above is what helps.
- `app.py --port N` uses that port and no other (for tests); without it the port comes from the settings.
- Icon: the program and its window have the app's own icon, `editor/static/icon/app.ico` (16 to 256 px), drawn by
  `packaging/icon/make_icon.py`: the spec gives it to `EXE(icon=...)` (File Explorer, the taskbar) and `app.py` passes
  it to `webview.start(icon=...)` so the title bar can use its 16 px image (`window_icon()`). Not yet seen on a real
  desktop.
- Outside links (the site's pages, pairing) open in the user's default browser, only for http and https addresses and
  only on a click; the window itself never leaves the editor's page (`guard_links()` in `app.py`, for pywebview 6.2.1).
- Downloads are allowed (pywebview's `ALLOW_DOWNLOADS`), so "Export level" works: pywebview asks where to save in a
  Save dialog that opens on the Downloads folder.
- First start: when it would copy the game's original files (no backup yet), the editor starts nothing by itself. Its
  page says what it is about to do and waits for the "Set up the editor" button (scripted: `POST /api/setup` with `{}`).
- The internet: the app contacts the level site at the same times as the editor run from source and sends the same
  (once at each start for the version check unless that is switched off, and on a first start only when the set-up
  has finished; when the player page lists the site's levels; when a site feature is used). The manual lists it under
  [The site window](../../docs/manual.md#the-site-window). For a test, start the app with the environment variable
  `SCRAPEDIT_NO_START_CHECK` set and it makes no check at start.
  Its Ready screen offers "Try a level now": it builds the welcome level (`WELCOME_EXAMPLE` in `editor/server.py`, a
  file in `levels/examples`, which the spec bundles) and installs it, through the editor's usual routes.
- Start page: the window loads the editor's own address, `/`, which is the player page once the editor is set up
  (`editor/static/play.html`); the editor is at `/editor`. The player page's QUIT closes the window through the one
  function the window gives its page (`PageApi.quit` in `app.py`, `window.pywebview.api.quit`); while a level is being
  built it cancels the build first, as closing the window does.
- Window size: it opens at 1400 x 900 where the screen's work area (the screen without the taskbar) allows, else at
  the size of the work area, placed inside it, and never under the 900 x 600 minimum (`opening_window()` in `app.py`;
  these sizes are the editor's own choice). The work area comes from pywebview's screen list, on Windows only;
  elsewhere, or when it cannot be read, the window opens at 1400 x 900 as before. `app.log` has a line "window: opens".

## Build (on Windows, Python 3.13 from python.org)

From the repository root:

```
py -3.13 -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller==6.22.3 pywebview==6.2.1
venv\Scripts\pyinstaller.exe --noconfirm packaging\windows\scrapscrap-levels.spec
```

The program is `dist\SCRAPSCRAP Levels\SCRAPSCRAP Levels.exe`; ship the whole `dist\SCRAPSCRAP Levels` folder,
`SCRAPSCRAP Levels.exe.config` and `_internal\app-files.json` included.
Tested with Python 3.13.17, PyInstaller 6.22.3 (hooks-contrib 2026.11), pywebview 6.2.1 (pythonnet 3.2.1). The
freeze takes about 2 minutes. `requirements.txt` installs mujoco-core on Windows; the spec excludes it unless asked.

Make the zip with `make_zip.py`, not by hand (the hand-made zips up to 1.5.0-rc.7 had the program as their second
entry):

```
venv\Scripts\python.exe packaging\windows\make_zip.py "dist\SCRAPSCRAP Levels" SCRAPSCRAP-Levels-<version>-windows.zip
```

It takes about half a minute (743 entries and 118 MB for the 1.5.0-rc.7 folder) and its last line names the program
as the last entry.

The Mac zip (`ditto -c -k --keepParent`) is left as it is: in the 1.5.0-rc.6 Mac zip `Contents/Info.plist` is
already the last entry. Whether Finder starts a half-unpacked app, and in which order its Archive Utility writes the
files, was not checked. The Mac app runs the same launcher, so a failed first large import gives the same plain
message there; the Mac spec writes no list of files, so the file check is skipped on a Mac.

## Where it keeps things

Everything the app writes goes into one per-user folder, the same for every copy and version of the app, so an
updated copy finds the existing set-up (no second first start, the same levels and the same backup):

```
%LOCALAPPDATA%\SCRAPSCRAP Levels\
  config.json            settings (relative paths in it resolve against this folder)
  data\                  base data (base-<build>\, about 7 MB, with the index of the big game file), builds.json,
                         install_log.json
  backup\ or backup-<build>\   the copy of the game's original level2 and sharedassets2.assets (about 900 MB)
  levels\                your levels and their builds (a build is about 900 MB while it is kept)
  logs\app.log           the app's output, at most 4 files of 2 MB (app.log, app.1.log to app.3.log)
  webview\               the window's own storage (last level, author name)
  app.lock, running.json  the single-copy guard (below)
```

The launcher chooses the folder (`dataroot.launcher_env()` in `editor/dataroot.py`, called first in `app.py` main()):
it sets `SCRAPEDIT_DATA_ROOT` before the editor is imported, and `editor/paths.py` then reads `config.json` there with
defaults that keep every folder inside it. If `SCRAPEDIT_DATA_ROOT` or `SCRAPEDIT_CONFIG` is set already, that is
used instead. The site pairing keeps its own per-user folder, `%APPDATA%\scrapedit` (`editor/sitetoken.py`), as
before. numba caches its compiled code in `%LOCALAPPDATA%\numba\Cache` (numba's fixed choice for frozen programs;
`NUMBA_CACHE_DIR` does not apply).

Run from source, nothing changes by default: `editor/config.json` and the folders it names, as before. Set
`SCRAPEDIT_DATA_ROOT` to a folder to use that folder the way the app does, or to `user` for this system's per-user
folder: `%LOCALAPPDATA%\SCRAPSCRAP Levels` on Windows, `~/Library/Application Support/SCRAPSCRAP Levels` on macOS,
`$XDG_DATA_HOME/scrapscrap-levels` (by default `~/.local/share/scrapscrap-levels`) on Linux.

For a test run kept away from the real per-user folders:

```
set SCRAPEDIT_DATA_ROOT=C:\some\test\folder\data
set SCRAPEDIT_PAIRING_DIR=C:\some\test\folder\pairing
"dist\SCRAPSCRAP Levels\SCRAPSCRAP Levels.exe"
```

The window's storage also follows `SCRAPEDIT_DATA_ROOT`; WebView2 itself may still create a folder under
`%LOCALAPPDATA%`, so a test started from an administrator shell should point `LOCALAPPDATA` and `APPDATA` into the test
folder too.

### Moving the data of an earlier test copy

The test builds before 1.5.0 kept `config.json`, `data\`, `logs\` and `webview\` in the app folder, and `levels\` and `backup\`
or `backup-<build>\` in the folder above it. When the per-user folder has no `config.json` yet and the starting copy
has a `config.json` beside its exe, the window says in one sentence what it will move, from where to where, and asks
(OK: move them; Cancel: leave them where they are and start without them). It is asked only once: after Cancel the
files stay where they are and are not offered again. Nothing is touched before the answer.

- It moves `data\`, the levels folder and the backup folder that the old settings name, and writes the settings into
  the per-user folder with those folders inside it; any other setting is kept. A setting that names an absolute
  folder is kept and that folder is not moved. Logs and window storage stay where they were.
- Each folder is renamed when it is on the same drive. Otherwise it is copied into `<name>.partial`, every file is
  compared (size and SHA-256), only then the copy gets its name and the old folder is removed.
- A journal (`moving.json`) is written first and `config.json` last, and the editor does not start until the move is
  done: closing the app or a crash during the move loses nothing, and the next start finishes it.
- Nothing in the per-user folder is ever overwritten: if one of the target folders exists already, or the old
  settings cannot be read, the old data is left in place, the app says so and starts without it.
- Close any other copy of the app first: an older test copy has no single-copy guard.

A copy that is not beside such data (for example a new folder) does not look elsewhere: it starts with the usual
first start. If the game then holds a level that an older copy put there, the first-start page says so and offers
the two ways forward: open that older copy and use Restore original, or verify the game files in Steam.

### One copy at a time

Every copy shares one data folder, so the app runs one copy at a time (the editor's choice). The running copy holds an
operating system lock on `app.lock` in the data folder and writes where it answers into `running.json`. A second
start finds the lock held, brings the running copy's window to the front (its process id comes from `running.json`)
and ends; if that window cannot be found it shows one message instead. The system lets go of the lock when a process
ends in any way, so a crashed copy never blocks the next start. No fixed port is involved (editor/onecopy.py).

### Removing the app and its data

- Put the game back first: in the app, OPTIONS on the player page or Install and then Restore original in the
  editor puts the game's original files back from the backup. (Verifying the game files in Steam also works.)
- Delete the app folder.
- Delete `%LOCALAPPDATA%\SCRAPSCRAP Levels` (settings, your levels, the backup of the game files and logs; about
  1 GB plus about 900 MB for each kept build of a level). Keep its `levels` folder if you want your levels.
- If the app was paired with the level site, delete `%APPDATA%\scrapedit` too (or unpair in the app first).
- The data folder holds no account data: the site pairing is only in `%APPDATA%\scrapedit`, and the logs never
  hold the pairing token, device codes or the settings' contents (only the settings file's path).

## How the frozen program handles the editor's helper process

The game version self-checks (`editor/selfcheck.py`) run in a child process started as
`sys.executable -I selfcheck.py --inner ...`. In the frozen program `sys.executable` is the app itself, so `app.py`
recognises `-I <name>.py` as its first arguments and runs that module as `__main__` instead of opening a window. Builds
run inside the server process (`server.run_build`), so they need nothing special.

## Physics worker processes

The physics runs in a pool of worker processes (`tools/physics.py`), started with "spawn" on Windows. Frozen, each
worker is the app's exe started again with `--multiprocessing-fork`; `multiprocessing.freeze_support()`, the first
call in `app.py`, turns that start into a worker, so a worker never opens a window. When the app ends, its workers
end with it (each watches its parent).

The saved physics results of a level (`physics-cache` in its folder) are kept under a key that covers the physics
code (`fingerprint()` in `tools/physics.py`). From source that is the three modules' source text; the app has no `.py`
files, so there it is their compiled code, read from the program itself: an updated app never takes results an
earlier one saved. Nothing has to be added to the spec for it.

## Measured (1.5 beta, editor 1.4.2, Windows 11 test machine, 8 logical processors, 12 GB)

App frozen without MuJoCo, started with `--port`, default settings beside the exe (before the per-user data folder).

| What | Result |
|---|---|
| First start | Found the game, backed up the original files, passed all 7 game set-up checks (the game version check ran in the frozen helper process); first page 4.6 s after launch, the set-up then ran in the page |
| Later start | First page 3.7 s after launch |
| Build compass-test, physics on | 130 s, no warnings, no fails; physics engine "Box3D 0.1.0", the game's own library; indexed: on, index made, compare ok, terrain read back ok; physics 3.4 s in 3 workers, start method spawn (4 processes of the app at most) |
| Build seven-cranes | Stopped on purpose after 15 minutes, in physics pass 2 of 4 (Box3D, 4 workers, 5 processes, peak 3.3 GB working set, 6.5 GB private across the app's processes) |
| Install and restore of compass-test | Through the app's own routes, 4 times: each install about 8 s and the game's level2 and sharedassets2.assets byte-identical (sha256) to the build; each restore about 8 s and the files byte-identical to the backup |
| Size | 283 MB in 548 files (exe and `_internal`); 113 MB as a zip |
| Without MuJoCo | Nothing missing: builds use Box3D from the game. Without the game's Box3D library a build would have no physics engine in this bundle |

The window itself could not be seen on the test machine: started from a remote shell there is no desktop, and
WebView2 reports "Invalid window handle". The server, the builds and the installs do not depend on the window.

## Still missing for a Store package

- A Store package's own folder is read-only, which is fine now that the app writes only to its per-user folder. A
  packaged (MSIX) app's `%LOCALAPPDATA%` may be redirected by Windows into the package's own storage; check where the
  data lands there and that an update of the package keeps it.
- An app manifest, version resource and code signing; an MSIX package; the WebView2 runtime is part of
  Windows 11 but not of every Windows 10.
- A check of the window on a real desktop with this build.
