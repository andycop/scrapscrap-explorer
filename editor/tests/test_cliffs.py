# SPDX-License-Identifier: GPL-3.0-or-later
"""The map's cliffs as plan outlines (editor/cliffs.py, base data "cliffs").

Reads the game files from the pristine backup and the configured base data (read only); writes nothing.
Run: python -I editor/tests/test_cliffs.py
"""
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
require("test_cliffs", base=True, pristine=True)

EDITOR = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(EDITOR), str(EDITOR.parent / "tools")]
import cliffs  # noqa: E402
import compose  # noqa: E402
import export_base  # noqa: E402
import paths  # noqa: E402
from ss import Game  # noqa: E402

passed, failures = 0, []


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def refused(b):
    try:
        cliffs.splines(b)
    except ValueError:
        return True
    return False


print("reading spline containers")
one = struct.pack("<i", 1) + struct.pack("<ii", 1, 2) + np.zeros(26, "<f4").tobytes() + struct.pack("<i", 0) + struct.pack("<i", 1) + struct.pack("<4i", 0, 0, 0, 0) + struct.pack("<i", 0)
good = b"\0" * 64 + one
sp = cliffs.splines(good)
check("a well-formed container reads", len(sp) == 1 and sp[0][0].shape == (2, 13) and sp[0][1] is True, sp)
check("empty or short bytes are refused", refused(b"") and refused(b"\0" * 64) and refused(good[:-4]))
check("trailing bytes are refused", refused(good + b"\0\0\0\0"))
check("spline data it does not read is refused", refused(good[:-20] + struct.pack("<4i", 1, 0, 0, 0) + struct.pack("<i", 0)))

print("the map's cliffs")
g = Game(paths.game_data_dir().as_posix(), paths.pristine_dir().as_posix())
rows = cliffs.read(g)
names = [r[0] for r in rows]
check("44 cliffs, one spline each, unique names", len(rows) == 44 and len(set(names)) == 44, (len(rows), len(set(names))))
base = compose.load_base()
x0, z0 = base.meta["grid"]["x0"], base.meta["grid"]["z0"]
inside = [r[0] for r in rows if not (x0 - 50 <= r[2][:, 0].min() and r[2][:, 0].max() <= x0 + 650
                                     and z0 - 50 <= r[2][:, 2].min() and r[2][:, 2].max() <= z0 + 650)]
check("every outline lies on the map", not inside, inside)
spacing = np.concatenate([np.hypot(np.diff(r[2][:, 0]), np.diff(r[2][:, 2])) for r in rows])
check("points about 1 m apart", spacing.max() < 3.0 and np.median(spacing) > 0.5, (float(spacing.min()), float(spacing.max())))

out = cliffs.outlines(g, base.H0, x0, z0)
keys = {"id", "name", "path_id", "closed", "points", "top", "bottom", "centre", "length"}
check("outline records have the documented fields", all(set(c) == keys for c in out), [sorted(c) for c in out[:1]])
check("the top is above the foot", all(c["top"] > c["bottom"] for c in out),
      [(c["name"], c["top"], c["bottom"]) for c in out if c["top"] <= c["bottom"]])
meta = base.meta
check(f"base data format {export_base.BASE_FORMAT} holds the outlines", meta.get("format") == export_base.BASE_FORMAT
      and [c["id"] for c in meta.get("cliffs", [])] == [c["id"] for c in out], meta.get("format"))
check("the editor asks for a re-export of older base data", paths.BASE_FORMAT == export_base.BASE_FORMAT)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
