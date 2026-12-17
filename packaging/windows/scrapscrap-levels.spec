# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the SCRAPSCRAP Levels Windows app (onedir, windowed). Run from the repository root:
#   pyinstaller --noconfirm packaging/windows/scrapscrap-levels.spec
# Layout inside the bundle (_internal): editor/static (the page) and levels/examples (shipped examples), where
# editor/paths.py BUNDLE_DIR and server.examples_dir() look for them when frozen.
#
# Physics: Box3D comes from the game's own folder at run time (tools/box3d.py), so nothing of it is bundled. MuJoCo
# (pip package mujoco-core), the fallback engine, is left out unless the environment variable SCRAPSCRAP_WITH_MUJOCO
# is 1 when PyInstaller runs; requirements.txt installs it on Windows, so it is excluded explicitly otherwise.
import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve().parents[1]
EDITOR, TOOLS, FORMAT = ROOT / "editor", ROOT / "tools", ROOT / "scrapworld" / "src"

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
    name="SCRAPSCRAP Levels",
    console=False,
    disable_windowed_traceback=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="SCRAPSCRAP Levels")
