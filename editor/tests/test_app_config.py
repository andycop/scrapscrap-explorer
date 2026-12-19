# SPDX-License-Identifier: GPL-3.0-or-later
"""The Windows app's .NET settings (packaging/windows/app.exe.config, #105): loadFromRemoteSources is on, and the
PyInstaller spec puts the file beside the program as "<program>.exe.config", the name .NET Framework reads, so a copy
unzipped from a downloaded zip still loads pythonnet's Python.Runtime.dll. The spec runs here with stand-ins for
PyInstaller's build steps (only its own Python runs); no Windows, no PyInstaller and no game files are needed.

Run: python -I editor/tests/test_app_config.py
"""
import sys
import tempfile
import types
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WINDOWS = REPO / "packaging" / "windows"
CONFIG, SPEC = WINDOWS / "app.exe.config", WINDOWS / "scrapscrap-levels.spec"

fails = 0


def check(msg, ok, extra=None):
    global fails
    print(f"{'ok  ' if ok else 'FAIL'} {msg}" + ("" if ok or extra is None else f": {extra}"))
    fails += 0 if ok else 1


# ---------------------------------------------------------------- 1. the setting
root = ET.parse(CONFIG).getroot()
remote = root.findall("runtime/loadFromRemoteSources")
check("app.exe.config is a .NET configuration file", root.tag == "configuration", root.tag)
check("it turns loadFromRemoteSources on, once", [e.get("enabled") for e in remote] == ["true"],
      [e.attrib for e in remote])

# ---------------------------------------------------------------- 2. the spec puts it beside the program
made = {}


def EXE(*args, **kw):
    made["program"] = kw["name"]
    return types.SimpleNamespace(name=kw["name"])


def COLLECT(*args, **kw):                                # PyInstaller has filled the folder when COLLECT returns
    made["folder"] = kw["name"]
    (Path(DIST) / kw["name"]).mkdir()
    return types.SimpleNamespace(name=str(Path(DIST) / kw["name"]))


hooks = types.ModuleType("PyInstaller.utils.hooks")
hooks.collect_all = lambda package: ([], [], [])
for name, module in (("PyInstaller", types.ModuleType("PyInstaller")),
                     ("PyInstaller.utils", types.ModuleType("PyInstaller.utils")), ("PyInstaller.utils.hooks", hooks)):
    sys.modules[name] = module

with tempfile.TemporaryDirectory() as DIST:
    ns = {"SPECPATH": str(WINDOWS), "DISTPATH": DIST, "EXE": EXE, "COLLECT": COLLECT, "PYZ": lambda *a, **k: object(),
          "Analysis": lambda *a, **k: types.SimpleNamespace(pure=[], scripts=[], binaries=[], datas=[])}
    exec(compile(SPEC.read_text(encoding="utf-8"), str(SPEC), "exec"), ns)
    check("the program is in a folder of its own name (dist/<name>/<name>.exe)",
          made.get("program") and made.get("program") == made.get("folder"), made)
    beside = Path(DIST) / made["folder"] / f"{made['program']}.exe.config"
    found = sorted(p.relative_to(DIST).as_posix() for p in Path(DIST).rglob("*"))
    check("the spec copies app.exe.config beside the program as <program>.exe.config",
          beside.is_file() and beside.read_bytes() == CONFIG.read_bytes(), found)
    check("and nothing else beside it", found == [made["folder"], f"{made['folder']}/{made['program']}.exe.config"],
          found)

print(f"\n{'FAIL' if fails else 'PASS'}: {fails} failed")
sys.exit(1 if fails else 0)
