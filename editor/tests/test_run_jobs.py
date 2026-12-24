# SPDX-License-Identifier: GPL-3.0-or-later
"""The test runner's parallel run (run.py -j) on made-up jobs of a few seconds: jobs that run side by side share the
processor's threads (NUMBA_NUM_THREADS) unless the person set the number, a job that runs alone keeps them all, and
each job's row shows the peak memory of its process and the processes it starts, or nothing where psutil is missing.

Run: python -I editor/tests/test_run_jobs.py
"""
import contextlib
import io
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run  # noqa: E402

done = fails = 0
SAY = "import os; print('threads', os.environ.get('NUMBA_NUM_THREADS'))"
HOLD = "import time; x = b'x' * (400 << 20); time.sleep(3)"
JOBS = {"small": f"import time; time.sleep(3); {SAY}",
        "parent": f"import subprocess, sys; subprocess.run([sys.executable, '-I', '-c', {HOLD!r}], check=True); {SAY}"}


def check(msg, ok, extra=None):
    global done, fails
    print(f"{'ok  ' if ok else 'FAIL'} {msg}" + ("" if ok or extra is None else f": {extra}"))
    done += 1
    fails += 0 if ok else 1


def go(names, jobs, own=None):
    """{job: (the threads it was given, its row's GB or None)} of a parallel run, and the exit code."""
    os.environ.pop("NUMBA_NUM_THREADS", None)            # this file may itself run under run.py -j
    if own:
        os.environ["NUMBA_NUM_THREADS"] = own
    said = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(said):
        rc = run.parallel(list(names), jobs, Path(tmp), warm=False)
    rows = {}
    for n in names:
        row = next(ln for ln in said.getvalue().splitlines() if ln.startswith(n + " "))
        gb = re.search(r" s +([\d.]+) GB ", row)
        rows[n] = (row.rpartition("threads ")[2], float(gb[1]) if gb else None)
    return rows, rc


run.command = lambda name: [sys.executable, "-I", "-c", JOBS[name]]
run.PeakMemory.EVERY = 0.2
cores = os.cpu_count() or 2

rows, rc = go(JOBS, 2)
check("two jobs side by side get half the threads each, at least 2",
      rc == 0 and all(r[0] == str(max(2, cores // 2)) for r in rows.values()), rows)
check("a job's row counts the memory of a process it starts", (rows["parent"][1] or 0) >= 0.3, rows)
check("and not the memory of the job beside it", rows["small"][1] is not None and rows["small"][1] < 0.2, rows)

rows, rc = go(["small"], 6, own="7")
check("a number of threads the person set is kept", rc == 0 and rows["small"][0] == "7", rows)
rows, rc = go(["small"], 1)
check("one job at a time is not limited", rc == 0 and rows["small"][0] == "None", rows)

sys.modules["psutil"] = None                             # import psutil now fails
rows, rc = go(["small"], 6)
check("without psutil the run goes on and the row shows no memory", rc == 0 and rows["small"][1] is None, rows)
check("nor is a single job limited under -j 6", rows["small"][0] == "None", rows)

print(f"\n{done - fails} passed, {fails} failed")
sys.exit(1 if fails else 0)
