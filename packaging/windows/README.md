# Windows app packaging (1.5 beta)

Packages the editor, unchanged, as a double-clickable Windows program with its own window ("SCRAPSCRAP Levels"):
no Python install, no console window, no browser tab. Nothing here is published yet.

- `app.py` is the launcher. It starts the editor server (`editor/server.py`, `main()`) on 127.0.0.1 in a background
  thread, on the port from the editor's settings when it is free (else any free port), and shows the page in a
  pywebview window (Edge WebView2, part of Windows 11). Closing the window ends the program. While a build runs it
  asks first. Server output goes to `logs/app.log` beside the settings file.
- `scrapscrap-levels.spec` is the PyInstaller spec: onedir, windowed. MuJoCo (the fallback physics engine) is left
  out unless `SCRAPSCRAP_WITH_MUJOCO=1` is set when PyInstaller runs; Box3D, the main engine, is loaded from the
  game's own folder at run time (`tools/box3d.py`), so nothing of it is bundled.
- `app.py --port N` uses that port and no other (for tests); without it the port comes from the settings.
- Outside links (the site's pages, pairing) open in the user's default browser, only for http and https addresses and
  only on a click; the window itself never leaves the editor's page (`guard_links()` in `app.py`, for pywebview 6.2.1).
- Downloads are allowed (pywebview's `ALLOW_DOWNLOADS`), so "Export level" works: pywebview asks where to save in a
  Save dialog that opens on the Downloads folder.
- First start: when it would copy the game's original files (no backup yet), the editor starts nothing by itself. Its
  page says what it is about to do and waits for the "Set up the editor" button (scripted: `POST /api/setup` with `{}`).
  Its Ready screen offers "Try a level now": it builds the welcome level (`WELCOME_EXAMPLE` in `editor/server.py`, a
  file in `levels/examples`, which the spec bundles) and installs it, through the editor's usual routes.
- Start page: the window loads the editor's own address, `/`, which is the player page once the editor is set up
  (`editor/static/play.html`); the editor is at `/editor`. The player page's QUIT closes the window through the one
  function the window gives its page (`PageApi.quit` in `app.py`, `window.pywebview.api.quit`); while a level is being
  built it asks first.

## Build (on Windows, Python 3.13 from python.org)

From the repository root:

```
py -3.13 -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller==6.22.3 pywebview==6.2.1
venv\Scripts\pyinstaller.exe --noconfirm packaging\windows\scrapscrap-levels.spec
```

The program is `dist\SCRAPSCRAP Levels\SCRAPSCRAP Levels.exe`; ship the whole `dist\SCRAPSCRAP Levels` folder.
Tested with Python 3.13.17, PyInstaller 6.22.3 (hooks-contrib 2026.11), pywebview 6.2.1 (pythonnet 3.2.1). The
freeze takes about 2 minutes. `requirements.txt` installs mujoco-core on Windows; the spec excludes it unless asked.

## Where it keeps things

As the source editor does (`editor/paths.py`): `config.json` beside the exe, and the folders it names (relative
paths resolve against the folder holding `config.json`). With the default settings that means, after a first start:
`config.json`, `logs\app.log`, `webview\` and the base data (`data\base-<build>\`, about 7 MB, with the index of
the big game file beside it) inside the app folder, and the backup of the original game files (`backup-<build>\`,
about 850 MB) and `levels\` in the folder that holds the app folder. Unpacked under Program Files, or in a Store
package, those folders are not writable; see "Still missing" below. Set `SCRAPEDIT_CONFIG` to use a settings file elsewhere,
and `SCRAPEDIT_PAIRING_DIR` for the site pairing. For a test run kept away from the real per-user folders:

```
set SCRAPEDIT_CONFIG=C:\some\test\folder\config.json
set SCRAPEDIT_PAIRING_DIR=C:\some\test\folder\pairing
"dist\SCRAPSCRAP Levels\SCRAPSCRAP Levels.exe"
```

The window's own storage (last level, author name) is kept in `webview\` beside the settings file. numba caches its
compiled code in `%LOCALAPPDATA%\numba\Cache` (numba's fixed choice for frozen programs; `NUMBA_CACHE_DIR` does not
apply).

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

## Measured (1.5 beta, editor 1.4.2, Windows 11 test machine, 8 logical processors, 12 GB)

App frozen without MuJoCo, started with `--port`, default settings beside the exe.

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

- Writable data outside the install folder: the defaults write config, logs, base data, backup and levels beside or
  next to the app folder, which Program Files and a Store package do not allow. The launcher could point
  `SCRAPEDIT_CONFIG` at a per-user folder before it imports the editor.
- An app manifest, icon, version resource and code signing; an MSIX package; the WebView2 runtime is part of
  Windows 11 but not of every Windows 10.
- A check of the window on a real desktop with this build.
