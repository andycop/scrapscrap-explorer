# SPDX-License-Identifier: GPL-3.0-or-later
"""The self-check battery for adopting a game version's original files (editor/selfcheck.py): every check passes on the
configured originals, and originals of another game version are refused with plain reasons, never a crash.

Reads the game folder and the configured originals (and backup/, if it holds another game version); writes only to
temporary folders. About two minutes.
Run: python -I editor/tests/test_selfcheck.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
require("test_selfcheck", base=False, pristine=True)

EDITOR = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(EDITOR), str(EDITOR.parent / "tools")]
import gamefiles  # noqa: E402
import paths  # noqa: E402
import selfcheck  # noqa: E402

failures, passed = [], 0
CHECKS = ("steam", "game", "scripts", "base", "lookups", "counts", "roundtrip", "cranes")


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


print("the configured originals")
ok, res = selfcheck.run(paths.pristine_dir(), log=lambda *a: None)
by = {r["check"]: r for r in res}
check("every check ran", set(by) == set(CHECKS), sorted(by))
for c in CHECKS:
    r = by.get(c, {})
    if c in ("steam", "game") and not r.get("ok"):           # an installed level or no Steam manifest: not the files' fault
        print(f"  note  {c}: {r.get('detail')}")
        continue
    check(f"{c} passes", r.get("ok"), r.get("detail"))

old = EDITOR.parent / "backup"
cur = gamefiles.pristine_build(paths.pristine_dir())
if (old / "level2").exists() and old.resolve() != paths.pristine_dir().resolve() and gamefiles.pristine_build(old) != cur:
    print("originals of another game version")
    ok2, res2 = selfcheck.run(old, log=lambda *a: None)
    by2 = {r["check"]: r for r in res2}
    check("refused", not ok2)
    check("every result has a plain reason", all(r["detail"] and "Traceback" not in r["detail"] for r in res2), res2)
    check("the script check sees the mismatch", not by2["scripts"]["ok"], by2["scripts"]["detail"])
    check("the unedited round trip is not run on unusable files", not by2["roundtrip"]["ok"])
else:
    print("  note  no originals of another game version here; refusal not tested")

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
