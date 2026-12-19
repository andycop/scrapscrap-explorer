# SPDX-License-Identifier: GPL-3.0-or-later
"""The Build window's time left on recorded builds (GitHub issue 84). Builds recorded with recorded_builds/record.py
(the plan, and when each stage and each physics area ended) are replayed through the server's progress record and
route (server.progress_begin, progress_plan, progress_event, GET /api/build/progress) on a clock of their own, asked
every 1.5 s as the Build window asks, with the window's count between answers on top (static/js/countdown.js, run
in Node), every quarter of a second.

Each recording is replayed at the speed it was recorded at, and as on a computer busy with other work: every event
2.5 and 4 times later after the start, the plan unchanged. For each:

  - the server: the share done never goes back and stays under 1, and the estimate is the time run plus the time left
  - the window: it never says "a few seconds" (under 10 s) while more than a minute is truly left, and the time left
    seldom goes up (a small rise stops the count instead): at most once per minute and a half of the build, and once
    more. (The editor's own bar, set from these recordings: a build with no last build to go by rises most, as each
    pass of the physics ends, 7 times in the 648 s of seven-cranes-new.)

The recordings (seven-cranes built again with its last build to go by, built again taking every physics area from
it, imported afresh with no last build, and four-piles) were made on a 32-thread Linux computer doing nothing else.
No game files, no build. Without Node, the window's count is left out (a skip line says so).

Run: python -I editor/tests/test_estimate_replay.py
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

HERE = Path(__file__).resolve().parent
EDITOR = HERE.parent
ROOT = needs.temp_root("scrapedit-estimate-replay-")
CFG = ROOT / "config.json"
CFG.write_text(json.dumps(dict(game_data_dir=str(ROOT / "no-game"), pristine_dir=str(ROOT / "backup"),
                               levels_dir=str(ROOT / "levels"), install_log=str(ROOT / "install_log.json"),
                               base_cache_dir=str(ROOT / "base"))), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)                # never the real settings
sys.path.insert(0, str(EDITOR))
import server  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name} {detail}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


NOW = [0.0]


class Clock:
    """The server's time module, with the replay's own clock for time()."""

    def __getattr__(self, k):
        import time
        return getattr(time, k)

    @staticmethod
    def time():
        return NOW[0]


server.time = Clock()
POLL, TICK = 1.5, 0.25                                     # as the Build window asks, and as often as it redraws


def replay(rec, slow):
    """[(seconds since the start, the route's answer or None when not asked then)] every TICK, and the build's
    length, with every event slow times later after the start."""
    t0 = rec["started"]
    evs = sorted(([e[0], t0 + (e[1] - t0) * slow] + e[2:] for e in rec["events"]), key=lambda e: e[1])
    end = t0 + (rec["ended"] - t0) * slow
    NOW[0] = t0
    server.progress_begin(rec["level"])
    out, i, last, k = [], 0, None, 0
    with server.app.test_request_context():
        while True:
            t = t0 + k * TICK
            if t > end + 1e-9:
                break
            while i < len(evs) and evs[i][1] <= t:
                NOW[0] = evs[i][1]
                if evs[i][0] == "plan":
                    server.progress_plan(evs[i][2])
                else:
                    server.progress_event(evs[i][2], *evs[i][3])
                i += 1
            NOW[0] = t
            p = None
            if last is None or t - last >= POLL - 1e-9:
                last, p = t, server.build_progress().get_json()
            out.append((t - t0, p))
            k += 1
    server.progress_end()
    return out, end - t0


def page_counts(series):
    """The window's time left at each tick (static/js/countdown.js under Node), or None without Node."""
    node = shutil.which("node")
    if not node:
        return None
    work = ROOT / "countdown"
    work.mkdir(exist_ok=True)
    shutil.copyfile(EDITOR / "static" / "js" / "countdown.js", work / "countdown.mjs")   # an ES module, whatever Node's default
    (work / "in.json").write_text(json.dumps([[t, None if p is None else p.get("remaining"), p is not None] for t, p in series]),
                                  encoding="utf-8")
    (work / "run.mjs").write_text("""
import { readFileSync, writeFileSync } from "node:fs";
import { countdown } from "./countdown.mjs";
const dir = process.argv[2], rows = JSON.parse(readFileSync(`${dir}/in.json`, "utf8"));
let now = 0;
const c = countdown(() => now), out = [];
for (const [t, r, asked] of rows) { now = t; if (asked) c.take(r); out.push(c.left); }
writeFileSync(`${dir}/out.json`, JSON.stringify(out));
""", encoding="utf-8")
    p = subprocess.run([node, str(work / "run.mjs"), str(work)], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"countdown.js under Node: {p.stderr.strip()[-400:]}")
    return json.loads((work / "out.json").read_text(encoding="utf-8"))


recordings = sorted((HERE / "recorded_builds").glob("*.json"))
check("the recordings are there", len(recordings) >= 4, [r.name for r in recordings])
node_said = False
for f in recordings:
    rec = json.loads(f.read_text(encoding="utf-8"))
    for slow in (1.0, 2.5, 4.0):
        series, length = replay(rec, slow)
        print(f"{f.stem}, {'as recorded' if slow == 1 else f'{slow:g} times slower'}: {length:.0f} s")
        answers = [(t, p) for t, p in series if p is not None and p.get("running")]
        fr = [p["fraction"] for _, p in answers if p.get("fraction") is not None]
        check("the share done never goes back and stays under 1",
              all(b >= a for a, b in zip(fr, fr[1:])) and all(x < 1 for x in fr) and len(fr) > 2, fr[-3:])
        check("the estimate is the time run plus the time left", all(
            abs(p["estimate"] - (p["elapsed"] + p["remaining"])) <= 0.11 for _, p in answers if p.get("remaining") is not None))
        shown = page_counts(series)
        if shown is None:
            if not node_said:
                print("  skip  the window's count (static/js/countdown.js) needs Node on the PATH")
                node_said = True
            continue
        few = sum(TICK for (t, _), s in zip(series, shown) if s is not None and s < 10 and length - t > 60)
        check("never \"a few seconds\" while more than a minute is truly left", few == 0, f"({few:.0f} s of it)")
        rises = sum(1 for a, b in zip(shown, shown[1:]) if a is not None and b is not None and b - (a - TICK) >= max(2.0, 0.1 * a))
        allowed = int(length // 90) + 1
        check(f"the time left seldom goes up: {rises} times (at most {allowed})", rises <= allowed)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
