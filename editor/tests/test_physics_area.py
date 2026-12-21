# SPDX-License-Identifier: GPL-3.0-or-later
"""The physics area (the Physics brush, GitHub issue 61) as the editor keeps it, without the game files:

  1. compose.physics_area reads physics.f32: None with no file or nothing painted, the painted cells from
     PHYSICS_PAINTED up, and ValueError for a damaged file
  2. the server's grid routes: "physics" is a grid; a painted grid is saved and read back, an unpainted one leaves no
     file and reads as no content (204: a 404 shows in the browser's console as an error); a grid of the wrong size
     or with values that are not numbers is refused
  3. a copy of the level takes the area along, and making a copy for a new game version (migrate) does too
  4. the source fingerprint (whether the last build is up to date): an unpainted area or none leave it as it was, a
     painted or damaged one changes it
  5. the page: the same threshold (state.js PHYS_PAINTED), the brush on its own key (H), the grid loaded and saved as
     "physics", a Physics area layer, and every module of the page parsing as a module (with Node.js, where it is
     installed: one syntax error stops the whole page)

Clear map and its undo, and the builds, are in test_physics_area_build (they need the base data and the game).
Everything goes to a temporary levels folder (config override). Never touches the game or the backup.

Run: python -I editor/tests/test_physics_area.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
ROOT = needs.temp_root("scrapedit-physics-area-test-")
LEVELS = ROOT / "levels"
CFG = ROOT / "config.json"
CFG.write_text(json.dumps(dict(game_data_dir=str(ROOT / "no-game"), pristine_dir=str(ROOT / "backup"), levels_dir=str(LEVELS),
                               build_dirs_extra=[], install_log=str(ROOT / "install_log.json"), base_cache_dir=str(ROOT / "base"),
                               tools_dir=str(ROOT / "tools"))), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(EDITOR))
import compose as C  # noqa: E402
import migrate  # noqa: E402
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)

client = localclient.client(server.app)
failures, passed = [], 0
N = C.N
F = C.PHYSICS_AREA_FILE


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def level(name, area=None):
    d = LEVELS / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "level.json").write_text(json.dumps({"format": 1, "name": name, "settings": {}, "roads": [], "objects": {}}))
    for g in ("sculpt.f32", "pour.f32"):
        np.zeros((N, N), "<f4").tofile(d / g)
    if area is not None:
        np.asarray(area, "<f4").tofile(d / F)
    return d


def put(g, data):
    """PUT a grid of the level "routes" as the page sends it."""
    return client.put(f"/api/levels/routes/grid/{g}", data=data, content_type="application/octet-stream")


def grid(fill=0.0, rect=None, value=1.0):
    a = np.full((N, N), fill, np.float32)
    if rect:
        j0, j1, i0, i1 = rect
        a[j0:j1, i0:i1] = value
    return a


print("1. compose.physics_area")
d = level("read")
check("no file: None (the physics takes every moved piece)", C.physics_area(d) is None)
grid().tofile(d / F)
check("nothing painted: None", C.physics_area(d) is None)
grid(rect=(10, 20, 30, 45), value=0.49).tofile(d / F)
check("values under PHYSICS_PAINTED are not painted", C.physics_area(d) is None)
grid(rect=(10, 20, 30, 45), value=C.PHYSICS_PAINTED).tofile(d / F)
m = C.physics_area(d)
check("the painted cells, rows z and columns x as the other grids", m is not None and m.shape == (N, N) and m.dtype == bool
      and int(m.sum()) == 150 and m[10:20, 30:45].all(), None if m is None else int(m.sum()))
(d / F).write_bytes(b"\0" * 100)
try:
    C.physics_area(d); bad = None
except ValueError as e:
    bad = str(e)
check("a file of the wrong size: ValueError that names it", bad is not None and F in bad, bad)
a = grid(rect=(1, 2, 1, 2)); a[5, 5] = np.nan; a.tofile(d / F)
try:
    C.physics_area(d); bad = None
except ValueError as e:
    bad = str(e)
check("values that are not numbers: ValueError", bad is not None, bad)

print("2. the grid routes")
check("physics is one of the level's grids", "physics" in server.GRIDS)
d = level("routes")
painted = grid(rect=(100, 140, 200, 260))
r = put("physics", painted.tobytes())
check("a painted area is saved", r.status_code == 200 and (d / F).read_bytes() == painted.tobytes(), r.status_code)
r = client.get("/api/levels/routes/grid/physics")
check("and read back as saved", r.status_code == 200 and r.get_data() == painted.tobytes(), r.status_code)
r.close()                                    # let go of the served file: Windows cannot delete a file that is open
r = put("physics", grid().tobytes())
check("an unpainted area leaves no file", r.status_code == 200 and not (d / F).exists(), r.status_code)
r = client.get("/api/levels/routes/grid/physics")
check("  and reads as none, with no content, not as a 404 (the page starts it empty)",
      r.status_code == 204 and r.get_data() == b"", r.status_code)
r = client.get("/api/levels/no-such-level/grid/physics")
check("  a level that does not exist: 404", r.status_code == 404, r.status_code)
(level("no-sculpt") / "sculpt.f32").unlink()
r = client.get("/api/levels/no-sculpt/grid/sculpt")
check("  another grid a level has no file of: 404, as before", r.status_code == 404, r.status_code)
r = put("physics", grid(rect=(0, 1, 0, 1), value=0.25).tobytes())
check("  also when every value is under PHYSICS_PAINTED", r.status_code == 200 and not (d / F).exists(), r.status_code)
r = put("physics", b"\0" * 400)
check("a grid of the wrong size is refused", r.status_code == 400 and not (d / F).exists(), r.status_code)
a = painted.copy(); a[0, 0] = np.inf
r = put("physics", a.tobytes())
check("a grid with values that are not numbers is refused", r.status_code == 400 and not (d / F).exists(), r.status_code)
r = put("pour", grid().tobytes())
check("the other grids keep their file when all zero", r.status_code == 200 and (d / "pour.f32").exists())

print("3. copies")
level("src", painted)
r = client.post("/api/levels/src/copy", json={"to": "src2"})
check("a copy of the level takes the area along", r.status_code == 200 and (LEVELS / "src2" / F).read_bytes() == painted.tobytes(),
      r.status_code)
level("plain")
r = client.post("/api/levels/plain/copy", json={"to": "plain2"})
check("  and a level without one gives a copy without one", r.status_code == 200 and not (LEVELS / "plain2" / F).exists())
check("a copy for a new game version (migrate) takes it along", F in migrate.LEVEL_FILES and F in server.LEVEL_FILES,
      (migrate.LEVEL_FILES, server.LEVEL_FILES))

print("4. the source fingerprint")
d = level("fp")
before = server.source_fingerprint(d)
grid().tofile(d / F)
check("an unpainted area leaves it as it was", server.source_fingerprint(d) == before)
grid(rect=(0, 1, 0, 1), value=0.25).tofile(d / F)
check("  as do values under PHYSICS_PAINTED", server.source_fingerprint(d) == before)
painted.tofile(d / F)
fp1 = server.source_fingerprint(d)
check("a painted area changes it", fp1 != before)
grid(rect=(100, 140, 200, 261)).tofile(d / F)
check("  and another painted area changes it again", server.source_fingerprint(d) not in (before, fp1))
(d / F).write_bytes(b"\0" * 100)
check("a damaged file changes it (the build refuses it)", server.source_fingerprint(d) != before)

print("5. the page")
JS = EDITOR / "static" / "js"
st, tool, rnd, main = ((JS / f).read_text(encoding="utf-8") for f in ("state.js", "tools/physics.js", "render.js", "main.js"))
m = re.search(r"export const PHYS_PAINTED = ([0-9.]+);", st)
check("state.js PHYS_PAINTED is compose.PHYSICS_PAINTED", m and float(m.group(1)) == C.PHYSICS_PAINTED, m and m.group(1))
check("the brush and the layer go by it", "PHYS_PAINTED" in tool and "PHYS_PAINTED" in rnd)
keys = {}
for f in list((JS / "tools").glob("*.js")) + [JS / "panels.js"]:
    for k in re.findall(r'\bkey: "([^"]+)"', f.read_text(encoding="utf-8")):
        keys.setdefault(k, []).append(f.name)
check("the Physics brush has the key H, and no other tool has it", re.search(r'id: "physics", label: "Physics brush", key: "h"', tool)
      and keys.get("h") == ["physics.js"], keys.get("h"))
check("the page loads and saves the grid as physics", 'api.grid(name, "physics")' in main and 'api.putGrid(name, "physics", S.phys)' in main)
check("an area read as no content (nothing painted) starts empty, without the note that it could not be read",
      "if (phys.length && phys.length !== N * N) toast(" in main)
check("the Physics brush is in the toolbar", re.search(r"\[terrainTool, sculptTool, roadTool, pourTool, physicsTool\]", main) is not None)
check("the Physics area layer exists and is drawn with the others", '{ id: "physarea", label: "Physics area"' in rnd
      and re.search(r'const RASTERS = \[[^\]]*"physarea"', rnd) is not None)

node = shutil.which("node")
if node:                                         # .mjs copies: Node then parses each file as a module, as the browser does
    bad = []
    with tempfile.TemporaryDirectory(dir=ROOT) as td:
        for f in sorted(list(JS.glob("*.js")) + list((JS / "tools").glob("*.js"))):
            copy = Path(td) / (str(f.relative_to(JS)).replace(os.sep, "__").replace("/", "__")[:-3] + ".mjs")
            copy.write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
            r = subprocess.run([node, "--check", str(copy)], capture_output=True, text=True, timeout=60)
            if r.returncode:
                why = [ln for ln in r.stderr.splitlines() if "Error" in ln]
                bad.append(f"{f.relative_to(JS)}: {why[0] if why else r.stderr.strip()[:200]}")
    check("every module of the page parses as a module", not bad, bad)
else:
    print("  skip  every module of the page parses as a module: Node.js is not installed")

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
