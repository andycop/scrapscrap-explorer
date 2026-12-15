# SPDX-License-Identifier: GPL-3.0-or-later
"""Before a parallel test run (run.py -j N): make sure the editor's base data and the building bodies cache
(foundations.npz) exist and are current, so the test files running side by side only read them.

Uses the settings the tests use (SCRAPEDIT_CONFIG, else editor/config.json). Without the game files there is nothing
to prepare: the tests that need them skip. Exit code 0 unless the preparation itself failed.

Run: python -I editor/tests/warmup.py
"""
import sys
import time
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EDITOR))
import paths  # noqa: E402



def sources():
    """A cache older than any of these may no longer match what a build computes: it is made again."""
    tools = paths.path("tools_dir")
    return (EDITOR / "foundations.py", tools / "foundation.py", tools / "build_level.py")


def main():
    src = paths.pristine_dir()
    if not all((src / f).exists() for f in ("level2", "sharedassets2.assets")):
        print(f"warm-up: no original game files in {src}; the tests that need them will skip")
        return 0
    t0 = time.time()
    import firstrun
    if firstrun.needed():
        import export_base
        print(f"warm-up: exporting the base data to {paths.base_dir()}", flush=True)
        export_base.main([])
    import foundations
    npz = paths.base_dir() / foundations.CACHE
    newest = max((p.stat().st_mtime for p in sources() if p.exists()), default=0)
    fresh = npz.exists() and npz.stat().st_mtime >= newest
    if fresh:
        try:
            foundations.Bodies.load(npz)
        except Exception:                                # noqa: BLE001 (damaged or an old format: made again below)
            fresh = False
    if not fresh:
        print(f"warm-up: making the building bodies cache {npz}", flush=True)
        foundations.make_cache(paths.base_dir())
    print(f"warm-up: base data and building bodies ready in {time.time() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
