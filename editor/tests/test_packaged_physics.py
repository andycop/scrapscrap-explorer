# SPDX-License-Identifier: GPL-3.0-or-later
"""The physics where the program has no source files (a packaged app holds its modules compiled only), and what a
build says when the physics step fails. No game files, no build.

  1. the key of the saved physics results (tools/physics.py fingerprint): in a source checkout it is made from the
     three modules' source text, exactly as before (worked out again here, on its own); with only compiled modules
     on disk (.pyc files in a folder of their own, started in a new process) it is made from the compiled code:
     it does not fail, two processes give the same key, a change of one module's code changes it, a comment
     added after the code does not, and the key differs from the source one; with neither source nor
     code it is None, and settle then runs the physics all the same and keeps no results (MuJoCo; skipped without)
  2. the packaged apps' PyInstaller specs name every module the key covers among their hidden imports (all of
     tools/*.py), so the compiled code is in the program
  3. a failed physics step (tools/build_level.py physics_failed_warning): the error, its kind and where it was raised
     go to the build log; the warning it returns is read back as the cause "failed" (tools/physics_check.py), and the
     page's build report, Install window and build state show such a build as built without physics, not as a plain
     success (the texts are in editor/static/js/main.js; editor/tests/test_physics_check.py has the other causes);
     every warning of a build goes to its log (log_warnings)

Run: python -I editor/tests/test_packaged_physics.py
"""
import hashlib
import json
import platform
import py_compile
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
TOOLS = REPO / "tools"
sys.path[:0] = [str(HERE), str(REPO / "editor"), str(TOOLS)]
import needs  # noqa: E402
import physics as PH  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name} {detail}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


ROOT = needs.temp_root("packaged-physics-test-")
OPT = dict(PH.DEFAULTS)

# ---------------------------------------------------------------- 1. the key
print("1. the key of the saved physics results")
import scipy  # noqa: E402

h = hashlib.blake2b(digest_size=20)                      # the key as it has always been made in a source checkout
for f in ("physics.py", "physics_box3d.py", "box3d.py"):
    h.update(f.encode() + b"|" + (TOOLS / f).read_bytes())
h.update(b"mujoco|" + str(getattr(PH.mujoco, "__version__", "")).encode())
h.update(json.dumps(OPT, sort_keys=True, default=str).encode())
h.update(f"{PH.CACHE_VERSION}|{sys.version}|{np.__version__}|{scipy.__version__}|{platform.machine()}|{sys.platform}".encode())
src_key = PH.fingerprint(OPT)
check("source checkout: the key is the one made from the source text, unchanged", src_key == h.digest())
check("the modules the key covers", PH.FINGERPRINT_MODULES == ("physics", "physics_box3d", "box3d"), PH.FINGERPRINT_MODULES)


def compiled(folder, change=None):
    """A folder with the three modules compiled only (no .py). change: {module: function of its source text}."""
    folder.mkdir(parents=True)
    for name in PH.FINGERPRINT_MODULES:
        text = (TOOLS / f"{name}.py").read_text(encoding="utf-8")
        if change and name in change:
            text = change[name](text)
        src = folder / f"{name}.src"
        src.write_text(text, encoding="utf-8")
        py_compile.compile(str(src), cfile=str(folder / f"{name}.pyc"), dfile=f"{name}.py", doraise=True)
        src.unlink()
    return folder


PROBE = ("import sys, json; sys.path.insert(0, sys.argv[1]); import physics as PH; "
         "k = PH.fingerprint(dict(PH.DEFAULTS)); "
         "print(json.dumps(dict(file=PH.__file__, key=k.hex() if k else None, src=PH._module_source('physics') is not None)))")


def probe(folder):
    p = subprocess.run([sys.executable, "-I", "-c", PROBE, str(folder)], capture_output=True, text=True, timeout=300)
    if p.returncode:
        return dict(error=p.stderr.strip().splitlines()[-1] if p.stderr.strip() else f"exit {p.returncode}")
    return json.loads(p.stdout.strip().splitlines()[-1])


plain = compiled(ROOT / "plain")
a, b = probe(plain), probe(plain)
check("compiled modules only: the key is made, nothing fails", a.get("key") is not None and "error" not in a, a.get("error", ""))
check("  the module really came from the compiled file, with no source beside it",
      str(a.get("file", "")).endswith("physics.pyc") and a.get("src") is False, a.get("file"))
check("  two processes give the same key", a.get("key") == b.get("key") and a.get("key") is not None)
check("  it is not the source key (the two are never mixed up)", a.get("key") != src_key.hex())
for name in PH.FINGERPRINT_MODULES:
    c = probe(compiled(ROOT / f"changed-{name}", {name: lambda t: t + "\n_CHANGED_FOR_THE_TEST = 12345\n"}))
    check(f"  a change of {name}'s code changes the key", c.get("key") not in (None, a.get("key")), c.get("error", ""))
c = probe(compiled(ROOT / "changed-const", {"physics": lambda t: t.replace("CACHE_SUFFIX = \".tile.npz\"", "CACHE_SUFFIX = \".tile2.npz\"")}))
check("  a changed constant inside a module changes the key", c.get("key") not in (None, a.get("key")), c.get("error", ""))
c = probe(compiled(ROOT / "comments", {"box3d": lambda t: t + "\n# a comment line more\n"}))
check("  a comment added after the code leaves the key as it is", c.get("key") == a.get("key"), c.get("error", ""))

was = PH._module_source, PH._module_code
try:
    PH._module_source = lambda name: None
    code_key = PH.fingerprint(OPT)
    check("in this process, without the source: the key comes from the loader's compiled code", code_key not in (None, src_key))
    PH._module_code = lambda name: None
    check("neither source nor code: no key (None), not an error", PH.fingerprint(OPT) is None)
    if PH.available():
        CUBE = np.array([[x, y, z] for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)], float)
        TRIS = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                         [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], np.int64)
        MESH = (CUBE, TRIS, np.array([0, 8]), np.array([0, 12]))
        P = np.array([[0.2 * k, 0.3 + 0.62 * k, 0.0] for k in range(4)])
        lines, cache = [], ROOT / "cache-no-key"
        r = PH.settle(P, np.stack([np.eye(3)] * len(P)), np.full((len(P), 3), 0.6), np.zeros(len(P), np.int64), MESH,
                      np.zeros((41, 41)), (-20.0, -20.0, 1.0), np.arange(len(P)), workers=1, log=lines.append,
                      cache_dir=str(cache))
        check("  settle runs the physics all the same", r[2].get("pieces") == len(P) and "tiles_reused" not in r[2], r[2].get("pieces"))
        check("  and keeps no results, saying so in the log", not list(cache.glob("*")) if cache.exists() else True)
        check("  the log line", any("no results are kept" in s for s in lines), [s for s in lines if "kept" in s])
    else:
        print("  SKIP  settle without a key: needs MuJoCo (pip install mujoco-core)")
finally:
    PH._module_source, PH._module_code = was

# ---------------------------------------------------------------- 2. the specs
print("2. the packaged apps' specs")
specs = sorted((REPO / "packaging").glob("*/*.spec"))
check("there is a spec to look at", len(specs) >= 1, [s.name for s in specs])
for spec in specs:
    text = spec.read_text(encoding="utf-8")
    check(f"{spec.parent.name}/{spec.name}: every tools module is a hidden import (so the key's modules are compiled in)",
          'p.stem for p in TOOLS.glob("*.py")' in text and "hiddenimports=hidden" in text)
check("the key's modules are tools modules", all((TOOLS / f"{n}.py").is_file() for n in PH.FINGERPRINT_MODULES))

# ---------------------------------------------------------------- 3. a failed physics step is said
print("3. a failed physics step")
import build_level as BL  # noqa: E402


def raiser():
    raise FileNotFoundError(2, "No such file or directory", "somewhere/physics.py")


log = []
try:
    raiser()
except Exception as e:                                   # noqa: BLE001
    warning = BL.physics_failed_warning(e, log.append)
check("the warning names the error and what the build did instead",
      warning.startswith("physics: failed (FileNotFoundError: ") and "somewhere/physics.py" in warning
      and warning.endswith("so the moved pieces were only lowered straight down onto what is under them"), warning)
check("the build log has the failure in one line", any(s.startswith("physics FAILED (FileNotFoundError: ") and "only lowered" in s for s in log), log[-1:])
check("the build log says where it was raised (the traceback)", any("Traceback" in s for s in log) and any("in raiser" in s for s in log))
check("the failure line is the last one (the one a progress display keeps)", log[-1].startswith("physics FAILED"))
log = []
BL.log_warnings(["physics: failed (X: y), so ...", "under terrain: 5 poured pieces"], log.append)
check("every warning of a build goes to its log", log == ["warning: physics: failed (X: y), so ...", "warning: under terrain: 5 poured pieces"], log)
src = (TOOLS / "build_level.py").read_text(encoding="utf-8")
check("the builder logs its warnings when it ends, and the physics failure where it happens",
      "log_warnings(warns, log)" in src and "warns.append(physics_failed_warning(e, log))" in src)

import physics_check as PC  # noqa: E402
JS = REPO / "editor" / "static" / "js"
problems, main = (JS / "problems.js").read_text(encoding="utf-8"), (JS / "main.js").read_text(encoding="utf-8")
check("the editor reads the warning back as the cause \"failed\" (tools/physics_check.py cause_of)", PC.cause_of([warning]) == ("failed", warning))
m = re.search(r"^const WITHOUT_PHYSICS = /(.+)/;$", problems, re.M)
check("the page knows the warning (problems.js WITHOUT_PHYSICS)", bool(m) and re.search(m.group(1), warning) is not None, m and m.group(1))
check("  and not a warning of a physics that ran", bool(m) and re.search(m.group(1), "physics: 1,200 areas reused") is None)
for frozen, where in ((True, "app.log"), (False, "terminal")):
    step = PC.without_physics([warning], frozen=frozen, mujoco="ready")["step"]
    check(f"  its next step names the log ({'the app' if frozen else 'run from source'}: {where})",
          step.startswith("Build again. If it fails again, report it to the author") and where in step, step)
for what, text in (("the build report's heading", 'const NO_PHYSICS_HEAD = "Built without physics";'), ("its tag", '"/ BUILT, WITHOUT PHYSICS:"'),
                   ("its Result row", '"built without physics: the scrap was only lowered"'),
                   ("the build state in the Install window", '", built without physics"'),
                   ("the sentence in the build report", "body.append(noPhysicsSay(noPhys));"),
                   ("the sentence before an install", "${NO_PHYSICS_MEANS} ${noPhysicsStep(b.without_physics)}")):
    check(f"  not a plain success: {what}", text in main)

print(f"\n{passed} checks passed, {len(failures)} failed")
if failures:
    print("FAILED: " + ", ".join(failures))
    sys.exit(1)
print("ALL PASSED")
