# SPDX-License-Identifier: GPL-3.0-or-later
"""The game files that level2 and sharedassets2.assets refer to (resources.assets, the engine's built-in resources)
are read from the game's data folder, whatever folder the editor was started from: the base's solid structure the
pour avoids is the same from two different working folders, and every mesh collider of the base resolves. A data
folder without a referenced file is refused with a plain message instead of losing what that file holds.

Reads the game files and the pristine backup (read only); writes only to a temporary folder.
Run: python -I editor/tests/test_references.py
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402
require("test_references", base=False, pristine=True)

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
sys.path[:0] = [str(EDITOR), str(REPO / "tools")]
import paths  # noqa: E402

ROOT = needs.temp_root("scrapedit-references-test-")
DATA, SRC = paths.game_data_dir(), paths.pristine_dir()
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


# Run in a fresh process from the given folder: base obstacles as the builder counts them, and the base's mesh
# colliders whose mesh could not be read.
PROBE = r"""
import json, sys
sys.path[:0] = [sys.argv[1]]
import ss, build_level as BL
g = ss.Game(sys.argv[2], sys.argv[3])
bad = []
def walk(t):
    go = t.m_GameObject.read()
    for c in go.m_Component:
        if c.component.type.name != "MeshCollider":
            continue
        d = c.component.read()
        if d.m_Mesh:
            try:
                d.m_Mesh.read()
            except Exception as e:
                bad.append(f"{go.m_Name}: {type(e).__name__}")
    for ch in t.m_Children:
        if ch.path_id in g.transforms:
            walk(g.transforms[ch.path_id][1])
walk(g.find("Level/Base")[1])
print(json.dumps({"obstacles": len(BL.base_structure_boxes(g)), "unresolved": bad, "missing": g.missing_references}))
"""


def probe(cwd):
    p = subprocess.run([sys.executable, "-I", "-c", PROBE, str(REPO / "tools"), str(DATA), str(SRC)], cwd=cwd,
                       capture_output=True, text=True)
    if p.returncode != 0:
        return {"error": (p.stderr or p.stdout).strip().splitlines()[-1:]}
    return json.loads(p.stdout.strip().splitlines()[-1])


print("base structure from two working folders")
empty = ROOT / "empty"
empty.mkdir()
a, b = probe(empty), probe(REPO)
print(f"  note  from an empty folder: {a}"[:200])
print(f"  note  from the project folder: {b}"[:200])
check("loads from an empty folder", "error" not in a, a.get("error"))
check("every mesh collider of the base resolves", not a.get("unresolved"), a.get("unresolved", [])[:3])
check("no referenced game file missing", a.get("missing") == [], a.get("missing"))
check("same base obstacles from the project folder", a.get("obstacles") == b.get("obstacles") and "error" not in b,
      f"{a.get('obstacles')} vs {b.get('obstacles')}")

print("a data folder without resources.assets")
fake = ROOT / "data"
fake.mkdir()
shutil.copy2(DATA / "globalgamemanagers.assets", fake)
from ss import Game  # noqa: E402
try:
    Game(fake.as_posix(), SRC.as_posix())
    msg = ""
except FileNotFoundError as e:
    msg = str(e)
import gc  # noqa: E402
gc.collect()                                     # let go of the half-read files (Windows keeps them open)
check("refused with a message naming the missing file", "resources.assets" in msg and "verify" in msg, msg[:160])
g = Game(fake.as_posix(), SRC.as_posix(), partial=True)
check("partial=True reads it anyway and lists what is missing", "resources.assets" in g.missing_references,
      g.missing_references)
g.close()

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
