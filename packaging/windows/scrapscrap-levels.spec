# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the SCRAPSCRAP Levels Windows app (onedir, windowed). Run from the repository root:
#   pyinstaller --noconfirm packaging/windows/scrapscrap-levels.spec
# Layout inside the bundle (_internal): editor/static (the page) and levels/examples (shipped examples), where
# editor/paths.py BUNDLE_DIR and server.examples_dir() look for them when frozen.
#
# Physics: Box3D comes from the game's own folder at run time (tools/box3d.py), so nothing of it is bundled. MuJoCo
# (pip package mujoco-core), the fallback engine, is left out unless the environment variable SCRAPSCRAP_WITH_MUJOCO
# is 1 when PyInstaller runs; requirements.txt installs it on Windows, so it is excluded explicitly otherwise.
#
# Beside the program: app.exe.config, as "SCRAPSCRAP Levels.exe.config"; in _internal: app-files.json, the list of
# the app's files the launcher checks at start (both at the end of this file). The zip: packaging/windows/make_zip.py.
import os
import shutil
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

NAME = "SCRAPSCRAP Levels"                               # the program and its folder: dist/<NAME>/<NAME>.exe
ROOT = Path(SPECPATH).resolve().parents[1]
EDITOR, TOOLS, FORMAT = ROOT / "editor", ROOT / "tools", ROOT / "scrapworld" / "src"
ICON = EDITOR / "static" / "icon" / "app.ico"            # the app's icon (packaging/icon/make_icon.py); bundled with the page too

datas = [
    (str(EDITOR / "static"), "editor/static"),
    (str(ROOT / "levels" / "examples"), "levels/examples"),
]
binaries, hidden = [], []
WITH_MUJOCO = os.environ.get("SCRAPSCRAP_WITH_MUJOCO") == "1"
packages = ["UnityPy", "TypeTreeGeneratorAPI", "archspec", "certifi", "webview"] + (["mujoco"] if WITH_MUJOCO else [])
for pkg in packages:                                     # import names, case as on disk
    try:
        d, b, h = collect_all(pkg)
    except Exception:                                    # noqa: BLE001 (a package that is not installed)
        continue
    datas += d
    binaries += b
    hidden += h
# pywebview's Android .jar (webview/lib/pywebview-android.jar), which only its Android code reads, is left out (#133).
# Its WebView2Loader.dll for arm64 and x86 stay, although the app is x64 only: when pywebview 6.2.1 opens the window
# it adds the folder of each of the three to Path (webview/platforms/edgechromium.py, the loop over 'win-arm64',
# 'win-x64', 'win-x86'), and webview/util.py interop_dll_path() raises FileNotFoundError for a folder that is missing.
datas = [x for x in datas if Path(x[0]).name != "pywebview-android.jar"]
binaries = [x for x in binaries if Path(x[0]).name != "pywebview-android.jar"]
# Every editor and builder module (tools/ includes box3d, physics_box3d and gamefile_index): some are imported only inside functions or after a sys.path change.
hidden += [p.stem for p in EDITOR.glob("*.py")] + [p.stem for p in TOOLS.glob("*.py")]
hidden += ["scrapworld"] + [f"scrapworld.{p.stem}" for p in (FORMAT / "scrapworld").glob("*.py") if p.stem != "__init__"]

a = Analysis(
    [str(ROOT / "packaging" / "windows" / "app.py")],
    pathex=[str(EDITOR), str(TOOLS), str(FORMAT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "IPython", "pytest"] + ([] if WITH_MUJOCO else ["mujoco"]),
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=NAME,
    console=False,
    disable_windowed_traceback=False,
    upx=False,
    icon=str(ICON),                                      # the program's icon in File Explorer and the taskbar
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=NAME)

# .NET Framework reads "<program>.exe.config" from beside the program. Windows' own unzip marks every file of a
# downloaded zip as coming from the internet, and .NET then refused pythonnet's Python.Runtime.dll, which the window
# needs: the app stopped at start with "Failed to resolve Python.Runtime.Loader.Initialize" (#105). The config's
# loadFromRemoteSources lets .NET load the app's own DLLs with that mark. A folder built on the same PC has no mark.
shutil.copyfile(ROOT / "packaging" / "windows" / "app.exe.config", Path(DISTPATH) / NAME / f"{NAME}.exe.config")

# The list of the app's files with their sizes, _internal/app-files.json, written last: the launcher compares the
# folder with it at each start and says plainly when files are missing (appfiles.py; a start while Windows is still
# unpacking the zip failed deep inside numpy). Make the zip with make_zip.py, which checks the folder against it.
import sys
sys.path.insert(0, str(ROOT / "packaging" / "windows"))
import appfiles
appfiles.write(Path(DISTPATH) / NAME, f"{NAME}.exe")
