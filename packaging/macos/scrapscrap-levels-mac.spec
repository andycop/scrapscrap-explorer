# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the SCRAPSCRAP Levels macOS app (onedir inside a .app bundle, windowed, Apple silicon only,
# unsigned). Run from the repository root, on a Mac:
#   pyinstaller --noconfirm packaging/macos/scrapscrap-levels-mac.spec
# The same content as packaging/windows/scrapscrap-levels.spec; what differs is the entry (mac_app.py, which runs the
# Windows launcher's main()), the BUNDLE step and target_arch. Layout inside the bundle: PyInstaller puts the data
# under Contents/Resources and links it from Contents/Frameworks, which is sys._MEIPASS: editor/static (the page) and
# levels/examples (shipped examples) are found there by editor/paths.py BUNDLE_DIR and server.examples_dir().
#
# Physics: the editor does not use Box3D on macOS yet (tools/box3d.py: untested there), so MuJoCo (pip package
# mujoco-core) is the only physics engine a build has on a Mac, and unlike the Windows spec this one bundles it.
# Set the environment variable SCRAPSCRAP_WITH_MUJOCO to 0 when PyInstaller runs to leave it out: builds then only
# lower moved pieces straight down and say so in a warning.
import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve().parents[1]
EDITOR, TOOLS, FORMAT = ROOT / "editor", ROOT / "tools", ROOT / "scrapworld" / "src"
LAUNCHER = ROOT / "packaging" / "windows"                # app.py, the launcher both systems share
NAME = "SCRAPSCRAP Levels"
ICON = ROOT / "packaging" / "macos" / "app.icns"        # the app's icon (packaging/icon/make_icon.py)
BUNDLE_ID = "com.scrapscrap-explorer.levels"             # a trial value; fix it before the first signed build

sys.path.insert(0, str(EDITOR))
from release import RELEASE                              # noqa: E402 (the editor's version, for Info.plist)

datas = [
    (str(EDITOR / "static"), "editor/static"),
    (str(ROOT / "levels" / "examples"), "levels/examples"),
]
# The physics cache's key covers the source text of these modules (tools/physics.py fingerprint()), read from the
# folder the frozen module reports as its own, which is the bundle's root: without the files there, a build's physics
# stops with FileNotFoundError and the build only lowers the moved pieces.
datas += [(str(TOOLS / f), ".") for f in ("physics.py", "physics_box3d.py", "box3d.py")]
binaries, hidden = [], []
WITH_MUJOCO = os.environ.get("SCRAPSCRAP_WITH_MUJOCO", "1") != "0"
packages = ["UnityPy", "TypeTreeGeneratorAPI", "archspec", "certifi", "webview"] + (["mujoco"] if WITH_MUJOCO else [])
for pkg in packages:                                     # import names, case as on disk
    try:
        d, b, h = collect_all(pkg)
    except Exception:                                    # noqa: BLE001 (a package that is not installed)
        continue
    datas += d
    binaries += b
    hidden += h
# mujoco ships a small app of its own, "MuJoCo (mjpython).app" (a launcher for its viewer, which the editor never
# uses). Inside this bundle it stops codesign from sealing the app ("Too many levels of symbolic links"), so it is
# left out.
datas = [x for x in datas if "mjpython" not in x[0]]
binaries = [x for x in binaries if "mjpython" not in x[0]]
# Files collect_all() brings in that nothing in the app loads (#133): MuJoCo's manual (mujoco/doc), its test data
# (mujoco/testdata) and its own tests (mujoco/*_test.py), and pywebview's webview/lib, which holds only Windows DLLs
# and an Android .jar (pywebview 6.2.1 reads it from webview/util.py interop_dll_path() and android_jar_path(), used
# by its Windows and Android code; on a Mac it opens the window with Cocoa).
def unused(entry):
    where = (Path(entry[1]) / Path(entry[0]).name).as_posix()       # the file's path inside the bundle
    return (where.startswith(("mujoco/doc/", "mujoco/testdata/", "webview/lib/"))
            or (where.startswith("mujoco/") and where.endswith("_test.py")))
datas = [x for x in datas if not unused(x)]
binaries = [x for x in binaries if not unused(x)]
hidden = [h for h in hidden if not (h.startswith("mujoco.") and h.endswith("_test"))]
# Every editor and builder module: some are imported only inside functions or after a sys.path change.
hidden += [p.stem for p in EDITOR.glob("*.py")] + [p.stem for p in TOOLS.glob("*.py")]
hidden += ["scrapworld"] + [f"scrapworld.{p.stem}" for p in (FORMAT / "scrapworld").glob("*.py") if p.stem != "__init__"]
hidden += ["app"]                                        # the shared launcher, imported by mac_app.py

a = Analysis(
    [str(ROOT / "packaging" / "macos" / "mac_app.py")],
    pathex=[str(EDITOR), str(TOOLS), str(FORMAT), str(LAUNCHER)],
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
    target_arch="arm64",
    codesign_identity=None,                              # no identity: PyInstaller leaves the ad-hoc signature only
    entitlements_file=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=NAME)
app = BUNDLE(
    coll,
    name=f"{NAME}.app",
    icon=str(ICON),                                      # Finder, the Dock and the app switcher
    bundle_identifier=BUNDLE_ID,
    version=RELEASE,
    info_plist={
        "CFBundleDisplayName": NAME,
        "CFBundleShortVersionString": RELEASE,
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "12.0",                # the editor's choice for the trial; not tested below macOS 27
    },
)
