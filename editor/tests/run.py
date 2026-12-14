# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the editor's tests, each in its own process, and print one line per test file.

  python -I editor/tests/run.py           the fast core (about 4 minutes): file-format soundness and unit checks
                                           (world files, the format package, terrain rule, cliffs, cranes, footings,
                                           installer, first start, migration, lookups, platforms, added cranes, cliff
                                           removal, game file references, shape table, puzzle seating, install log,
                                           level copy, local server guard, seating rule)
  python -I editor/tests/run.py full      every test_*.py in this folder (about an hour: many full builds)
  python -I editor/tests/run.py NAME ...  the named tests (test_ may be left out)

Run from the project root with the project's Python (.venv/bin/python on Linux and Mac). Exit code 0 when every
test passed (a test that skips because something it needs is missing counts as passed and is listed as SKIPPED).
"""
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FAST = ("test_worldfile", "test_format_split", "test_terrain_rule", "test_cliffs", "test_cranes", "test_footing_groups",
        "test_crane_cost", "test_installer", "test_firstrun", "test_migrate", "test_lookups", "test_platforms",
        "test_added_cranes", "test_cliff_removal", "test_references", "test_shape_table", "test_puzzle_seat",
        "test_install_log", "test_copy_source", "test_localguard", "test_seat_rule")


def main(argv):
    if not argv or argv == ["fast"]:
        names = list(FAST)
    elif argv == ["full"]:
        names = sorted(p.stem for p in HERE.glob("test_*.py"))
    else:
        names = [a if a.startswith("test_") else f"test_{a}" for a in argv]
    bad = []
    t_all = time.time()
    for n in names:
        t0 = time.time()
        p = subprocess.run([sys.executable, "-I", str(HERE / f"{n}.py")], capture_output=True, text=True)
        lines = [ln for ln in (p.stdout + p.stderr).splitlines() if ln.strip()]
        last = lines[-1] if lines else "(no output)"
        print(f"{n:24s} exit {p.returncode}  {time.time() - t0:5.0f} s  {last[:160]}", flush=True)
        if p.returncode != 0:
            bad.append(n)
    print(f"\n{len(names) - len(bad)} of {len(names)} test files passed in {time.time() - t_all:.0f} s"
          + (f"; failed: {', '.join(bad)}" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
