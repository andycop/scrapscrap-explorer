# SPDX-License-Identifier: GPL-3.0-or-later
"""The memory figures of the test runner's parallel run (run.py -j) on made-up jobs of a few seconds: each job's row
shows the peak memory of its process and the processes it starts, or nothing where psutil is missing.

Run: python -I editor/tests/test_run_jobs.py
"""
import contextlib
import io
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run  # noqa: E402

done = fails = 0
HOLD = "import time; x = b'x' * (400 << 20); time.sleep(3)"
JOBS = {"small": "import time; time.sleep(3); print('done')",
        "parent": f"import subprocess, sys; subprocess.run([sys.executable, '-I', '-c', {HOLD!r}], check=True)"}


def check(msg, ok, extra=None):
    global done, fails
    print(f"{'ok  ' if ok else 'FAIL'} {msg}" + ("" if ok or extra is None else f": {extra}"))
    done += 1
    fails += 0 if ok else 1


def go(names, jobs):
    """{job: its row's GB or None} of a parallel run, and the exit code."""
    said = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(said):
        rc = run.parallel(list(names), jobs, Path(tmp), warm=False)
    rows = {}
    for n in names:
        gb = re.search(rf"^{n} .* s +([\d.]+) GB ", said.getvalue(), re.M)
        rows[n] = float(gb[1]) if gb else None
    return rows, rc


run.command = lambda name: [sys.executable, "-I", "-c", JOBS[name]]
run.PeakMemory.EVERY = 0.2

rows, rc = go(JOBS, 2)
check("two jobs side by side run and pass", rc == 0, rows)
check("a job's row counts the memory of a process it starts", (rows["parent"] or 0) >= 0.3, rows)
check("and not the memory of the job beside it", rows["small"] is not None and rows["small"] < 0.2, rows)

sys.modules["psutil"] = None                             # import psutil now fails
rows, rc = go(["small"], 1)
check("without psutil the run goes on and the row shows no memory", rc == 0 and rows["small"] is None, rows)

print(f"\n{done - fails} passed, {fails} failed")
sys.exit(1 if fails else 0)
