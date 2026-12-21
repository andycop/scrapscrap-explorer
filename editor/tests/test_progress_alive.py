# SPDX-License-Identifier: GPL-3.0-or-later
"""The Build window's progress request is answered while the build is in a long compiled step (GitHub issue 115).

The build runs in the editor's own process, in the thread of its request, and the Build window asks GET
/api/build/progress beside it. A compiled step of the builder (tools/pour.py, tools/settle.py: numba) that keeps
Python's lock for its whole run stops every other thread of the editor until it returns: on a whole map the pour is
one such call, so the server answered nothing for its length and the window said the server had not answered. The
steps now let other threads run (nogil=True).

  1. the rule, read from the source: every compiled function of the builder says nogil=True
  2. with a stand-in build thread inside a real compiled step of the builder (pour.rasterise_boxes on made-up boxes,
     sized to run for seconds), the progress route goes on answering: the longest wait between two answers stays
     under half the step's length, and the answers say the build runs and for how long it has reported nothing (quiet)
  3. the control: the same step compiled as it was before (without nogil) holds the route for about its whole run,
     so part 2 would have failed
  4. quiet starts again at the build's next sign of life (a log line, an event), and is null when no build runs

No game files, no build. Compiles the step on its first run (some seconds).

Run: python -I editor/tests/test_progress_alive.py
"""
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-progress-alive-test-")
CFG = ROOT / "config.json"
CFG.write_text(json.dumps(dict(game_data_dir=str(ROOT / "no-game"), pristine_dir=str(ROOT / "backup"), levels_dir=str(ROOT / "levels"),
                               build_dirs_extra=[], install_log=str(ROOT / "install_log.json"), base_cache_dir=str(ROOT / "base"),
                               tools_dir=str(REPO / "tools"))), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(EDITOR))
sys.path.insert(0, str(REPO / "tools"))
import numpy as np  # noqa: E402
import numba  # noqa: E402
import server  # noqa: E402
import localclient  # noqa: E402  (requests as the editor's own page sends them)
import pour as P  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


# ---------------------------------------------------------------- 1. the rule
print("the rule")
found = {}
for f in sorted((REPO / "tools").glob("*.py")):
    text = f.read_text(encoding="utf-8")
    decos = re.findall(r"^[ \t]*@(?:numba\.)?(?:njit|jit|vectorize|guvectorize|cfunc)\b[^\n]*", text, re.M)
    if decos:
        found[f.name] = decos
bad = [f"{n}: {d.strip()}" for n, ds in found.items() for d in ds if "nogil=True" not in d]
check("the builder's compiled functions are in tools/pour.py and tools/settle.py", sorted(found) == ["pour.py", "settle.py"], sorted(found))
check("every one of them says nogil=True (a compiled step without it stops the editor's server for its whole run)",
      not bad and sum(len(d) for d in found.values()) >= 20, bad)

# ---------------------------------------------------------------- 2. and 3. the route beside a long step
rng = np.random.default_rng(1)


def boxes(n):
    """n made-up boxes over a 600 m square, and the grids rasterise_boxes fills (0.25 m cells)."""
    C = rng.uniform(0, 600, (n, 3))
    R = np.repeat(np.eye(3)[None], n, 0)
    H = rng.uniform(1.5, 3.0, (n, 3))
    return C, R, H, np.full((2400, 2400), 1e30), np.full((2400, 2400), -1e30)


def step(fn, n):
    C, R, H, LO, HI = boxes(n)
    return lambda: fn(C, R, H, 0.0, 0.0, 0.25, LO, HI, 0.125)


def sized(fn, want=2.5):
    """A call of fn sized to run for about `want` seconds on this machine (compiled first, then timed on a part)."""
    step(fn, 10)()
    n = 20_000
    t = time.perf_counter()
    step(fn, n)()
    per = max(time.perf_counter() - t, 1e-4) / n
    return step(fn, int(min(max(want / per, n), 3_000_000)))


def beside(run):
    """run() in a stand-in build thread while this thread asks the progress route without pause. Returns the step's
    seconds, the longest wait between two answers while it ran, the answers got meanwhile."""
    c = localclient.client(server.app)
    server.progress_begin("lv")
    server.progress_event("stage", "reading_originals")
    took = []

    def build():
        t = time.perf_counter()
        run()
        took.append(time.perf_counter() - t)
    th = threading.Thread(target=build)
    answers, worst = [], 0.0
    c.get("/api/build/progress")
    prev = time.perf_counter()
    th.start()
    while True:                                          # (one more answer after the step ends: a route that was
        alive = th.is_alive()                            # held all the while answers only then)
        j = c.get("/api/build/progress").get_json()
        now = time.perf_counter()
        worst, prev = max(worst, now - prev), now
        if not alive:
            break
        if th.is_alive():
            answers.append(j)
        time.sleep(0.005)
    th.join()
    server.progress_end()
    return took[0], worst, answers


print("the route beside a long compiled step")
took, worst, answers = beside(sized(P.rasterise_boxes))
check("the stand-in step ran long enough to tell (over a second)", took > 1.0, f"{took:.2f} s")
check("the progress route went on answering: the longest wait between two answers is under half of the step's length",
      worst < took / 2 and len(answers) >= 10, f"step {took:.2f} s, longest wait {worst:.2f} s, {len(answers)} answers")
check("its answers say the build runs, and for how long it has reported nothing",
      answers and all(a["running"] is True and a["level"] == "lv" for a in answers)
      and all(isinstance(a["quiet"], (int, float)) and a["quiet"] >= 0 for a in answers)
      and answers[-1]["quiet"] > took / 2 and answers[-1]["quiet"] >= answers[0]["quiet"],
      [a.get("quiet") for a in answers[:2] + answers[-2:]])

print("the control: the same step as it was compiled before")
held = numba.njit(P.rasterise_boxes.py_func)             # without nogil: Python's lock is kept for the whole call
took0, worst0, answers0 = beside(sized(held))
check("without nogil the route waits for about the whole step, so the check above would have failed",
      took0 > 1.0 and worst0 > 0.6 * took0, f"step {took0:.2f} s, longest wait {worst0:.2f} s, {len(answers0)} answers")

# ---------------------------------------------------------------- 4. quiet
print("quiet")
c = localclient.client(server.app)
check("no build: quiet is null", c.get("/api/build/progress").get_json()["quiet"] is None)
server.progress_begin("lv")
time.sleep(0.6)
q0 = c.get("/api/build/progress").get_json()["quiet"]
server.progress_line("pouring 1,000 pieces")
q1 = c.get("/api/build/progress").get_json()["quiet"]
time.sleep(0.6)
q2 = c.get("/api/build/progress").get_json()["quiet"]
server.progress_event("stage", "reading_originals")
q3 = c.get("/api/build/progress").get_json()["quiet"]
time.sleep(0.4)
server.progress_event("physics", 1, 10, 500, 50)
q4 = c.get("/api/build/progress").get_json()["quiet"]
check("quiet counts from the build's start, and starts again at each log line and each event of the builder",
      q0 >= 0.5 and q1 < 0.3 and q2 >= 0.5 and q3 < 0.3 and q4 < 0.3, [q0, q1, q2, q3, q4])
server.progress_end()
check("after the build: quiet is null again", c.get("/api/build/progress").get_json()["quiet"] is None)

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
