# SPDX-License-Identifier: GPL-3.0-or-later
"""When a build through the game file index fails, the level is built again without it (tools/build_level.py build).

The builder's own work (_build) is replaced by a stand-in that writes a marker file and can be told to fail: the
indexed try raises, its streamed comparison reports a problem, or its terrain read-back does. Each time the result
must be the build made without the index, with a warning that says why and stats["indexed"]["fallback"] (also in the
stats.json written), the failed try's file must never reach the build folder, and no work folder may be left. A build
that succeeds through the index is not built twice, a build made without the index is not retried, and when both
tries fail the previous build stays as it was.

Needs nothing from the game. Run: python -I editor/tests/test_index_fallback.py
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[1]
for p_ in (str(EDITOR), str(EDITOR.parent / "tools")):
    sys.path.insert(0, p_)
os.environ.pop("SCRAPEDIT_INDEXED_BUILD", None)
import paths  # noqa: E402
import build_level as BL  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


calls, mode = [], {"fail": None, "plain_raises": False}


def stand_in(level_dir, out_dir, indexed=None, **kw):
    """Writes sharedassets2.assets holding "indexed" or "plain" and stats.json, like the builder's last steps."""
    calls.append(indexed)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "sharedassets2.assets").write_text("indexed" if indexed else "plain", encoding="utf-8")
    fails, warns = [], []
    stats = {"indexed": {"on": bool(indexed)}, "fails": fails, "warnings": warns}
    if indexed and mode["fail"] == "raise":
        raise ValueError("forced: the index does not check against the file")
    if indexed and mode["fail"] == "compare":
        stats["indexed"]["compare"] = ["byte 878078928 of the original changed or moved"]
        fails.append("sharedassets2 against the original: byte 878078928 of the original changed or moved")
    if indexed and mode["fail"] == "terrain":
        stats["indexed"]["compare"] = "ok"
        stats["indexed"]["terrain_read_back"] = "its heights are not the ones written"
        fails.append("terrain read back from sharedassets2: its heights are not the ones written")
    if not indexed and mode["plain_raises"]:
        raise RuntimeError("forced: the old way fails too")
    BL.write_stats(out_dir, stats)
    return {"ok": not fails, "fails": fails, "warnings": warns, "stats": stats, "out": str(out_dir)}


BL._build = stand_in
paths._cfg = dict(paths.DEFAULTS)                   # the default settings: no opt-out
root = Path(tempfile.mkdtemp(prefix="index-fallback-"))
out = root / "build"
seen = []


def run(fail, indexed=None, plain_raises=False):
    calls.clear()
    seen.clear()
    mode.update(fail=fail, plain_raises=plain_raises)
    return BL.build(root / "level", out, log=lambda *a: None, indexed=indexed,
                    finish=lambda work, r: seen.append((Path(work / "sharedassets2.assets").read_text(encoding="utf-8"),
                                                        list(r["warnings"]))))


def content():
    return (out / "sharedassets2.assets").read_text(encoding="utf-8")


def on_disk():
    return json.loads((out / "stats.json").read_text(encoding="utf-8"))


print("an indexed build that works is kept, and made once")
r = run(None)
check("one try, through the index (the default)", calls == [True], calls)
check("its file is the build", r["ok"] and content() == "indexed" and not r["warnings"], (r["ok"], content(), r["warnings"]))

for fail, what in (("raise", "the indexed try raises"), ("compare", "its streamed comparison finds a problem"),
                   ("terrain", "its terrain read-back finds a problem")):
    print(f"{what}: built again without the index")
    r = run(fail)
    check("  two tries, the second without the index", calls == [True, False], calls)
    check("  the build passes and holds the second try's file", r["ok"] and content() == "plain", (r["ok"], r["fails"], content()))
    w = [x for x in r["warnings"] if x.startswith("This build did not use the game file index")]
    check("  one warning that names the reason", len(w) == 1 and ("forced" in w[0] or "byte" in w[0] or "heights" in w[0]), r["warnings"])
    fb = (r["stats"].get("indexed") or {}).get("fallback")
    check("  stats indexed: off, with the reason", r["stats"]["indexed"].get("on") is False and fb, r["stats"].get("indexed"))
    d = on_disk()
    check("  the written stats.json says the same", d.get("indexed") == r["stats"]["indexed"] and w[0] in d.get("warnings", []))
    if fail != "raise":
        check("  the first try's numbers kept", (r["stats"]["indexed"].get("first_try") or {}).get("on") is True)
    check("  the caller's record (finish) saw the final build", seen and seen[0][0] == "plain" and w[0] in seen[0][1], seen)
    check("  no work folder left", not out.with_name(out.name + ".partial").exists() and not out.with_name(out.name + ".old").exists())

print("a build without the index is never retried")
r = run(None, indexed=False, plain_raises=True)
check("  one try, without the index", calls == [False], calls)
check("  it crashed and the previous build is unchanged", r.get("crashed") and content() == "plain", r.get("fails"))
os.environ["SCRAPEDIT_INDEXED_BUILD"] = "0"
r = run("raise")
check("  nor with the environment variable at 0", calls == [False] and r["ok"], calls)
os.environ.pop("SCRAPEDIT_INDEXED_BUILD")
paths._cfg = dict(paths.DEFAULTS, indexed_build_off=True)
r = run("raise")
check("  nor with indexed_build_off in the settings", calls == [False] and r["ok"], calls)
paths._cfg = dict(paths.DEFAULTS)

print("both ways fail")
(out / "sharedassets2.assets").write_text("previous", encoding="utf-8")
r = run("raise", plain_raises=True)
check("  two tries", calls == [True, False], calls)
check("  a crash, the old way's error, the previous build kept", r.get("crashed") and "the old way fails too" in r["fails"][0]
      and content() == "previous", (r.get("fails"), content()))
check("  no work folder left", not out.with_name(out.name + ".partial").exists())

shutil.rmtree(root)
print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
