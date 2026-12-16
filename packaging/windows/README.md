# Windows app packaging (1.5 beta trial)

Packages the editor, unchanged, as a double-clickable Windows program with its own window ("SCRAPSCRAP Levels"):
no Python install, no console window, no browser tab. Nothing here is published yet.

- `app.py` is the launcher. It starts the editor server (`editor/server.py`, `main()`) on 127.0.0.1 in a background
  thread, on the port from the editor's settings when it is free (else any free port), and shows the page in a
  pywebview window (Edge WebView2, part of Windows 11). Closing the window ends the program. While a build runs it
  asks first. Server output goes to `logs/app.log` beside the settings file.
- `scrapscrap-levels.spec` is the PyInstaller spec: onedir, windowed.

## Build (on Windows, Python 3.13 from python.org)

From the repository root:

```
py -3.13 -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller pywebview
venv\Scripts\pyinstaller.exe --noconfirm packaging\windows\scrapscrap-levels.spec
```

The program is `dist\SCRAPSCRAP Levels\SCRAPSCRAP Levels.exe`; ship the whole `dist\SCRAPSCRAP Levels` folder.
Tested with PyInstaller 6.22.3, pywebview 6.2.1 (pythonnet 3.2.1).

## Where it keeps things

As the source editor does (`editor/paths.py`): `config.json` beside the exe, and the folders it names (relative
paths resolve against the folder holding `config.json`). Set `SCRAPEDIT_CONFIG` to use a settings file elsewhere,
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
