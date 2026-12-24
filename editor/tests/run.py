# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the editor's tests, each in its own process, and print one line per test file.

  python -I editor/tests/run.py           the fast core (about 4 minutes): file-format soundness and unit checks
                                           (world files, the format package, terrain rule, cliffs, cranes, footings, the step limit,
                                           installer, first start, migration, lookups, platforms, added cranes, cliff
                                           removal, game file references, shape table, puzzle seating, install log,
                                           level copy, local server guard, seating rule, the site client against a
                                           fake site, the pairing store, and that the editor contacts nothing on its
                                           own, the site window's local routes, pairing, opening a level from the
                                           site, sharing one, the physics on made-up scenes (on MuJoCo and on
                                           Box3D) and its saved results, the physics area as the editor keeps
                                           it, the Build window's estimate, the player page's routes and
                                           disk rule, the Start SCRAPSCRAP button's route, its levels from the site, the packaged app's icon and data
                                           folder and single-copy guard, and the physics where the program
                                           has no source files, with what a failed physics step says, and
                                           whether a build can run the physics, why not and the next step,
                                           and what a cancelled build leaves when tidying up after it fails)
  python -I editor/tests/run.py full      every test_*.py in this folder (about an hour: many full builds)
  python -I editor/tests/run.py NAME ...  the named tests (test_ may be left out). "stress[c1]" is one case of
                                           test_stress, "stress[full]" its full mode (20 random levels)

Options (docs/testing.md):
  -j N                 run N test files side by side (default 1: one after another, as above). Longest files first
                       (durations.json); a warm-up step first makes the base data and building bodies cache, so the
                       files only read them; each file gets its own TMPDIR and a log file under the scratch folder.
                       Each build holds about 0.9 GB of game data in memory: choose N by free memory, not by cores.
                       The files share the processor's threads (NUMBA_NUM_THREADS, unless you set it yourself), and
                       each row shows the file's peak memory, the processes it starts included.
                       test_stress runs as one job per case (SPLIT below), each with its own row and log.
  --tier fast|build|all  fast: the files that need no game files, plus the scrapworld package's tests;
                       build: every other test file; all: both. Replaces the names above.
  --tier browser       only the editor page's checks in a headless browser (browser/run.mjs). Opt-in, never part
                       of fast, build, all or CI: it needs Node, playwright-core, a headless Chromium and a stand-in
                       game folder in SCRAPEDIT_STANDIN and base data in
                       SCRAPEDIT_BASE_CACHE (browser/README.md).
  --shard I/N          only the I-th of N shares of the chosen files (balanced by durations.json), for spreading a
                       run over machines
  --scratch DIR        the scratch folder for a parallel run (default out/test-runs/<time> in the project)

Run from the project root with the project's Python (.venv/bin/python on Linux and Mac). Exit code 0 when every
test passed (a test that skips because something it needs is missing counts as passed and is listed as SKIPPED).
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FAST = ("test_worldfile", "test_format_split", "test_terrain_rule", "test_cliffs", "test_cranes", "test_footing_groups", "test_step_limit", "test_thumbnail",
        "test_crane_cost", "test_installer", "test_firstrun", "test_migrate", "test_lookups", "test_platforms",
        "test_added_cranes", "test_cliff_removal", "test_references", "test_shape_table", "test_puzzle_seat",
        "test_install_log", "test_copy_source", "test_localguard", "test_seat_rule", "test_sitetoken",
        "test_siteclient", "test_firstcheck", "test_site_offline", "test_start_check", "test_site_routes", "test_pairing", "test_open_link", "test_share",
        "test_physics", "test_box3d", "test_physics_cache", "test_build_progress", "test_gamefile_index",
        "test_index_fallback", "test_physics_area", "test_player", "test_gamestart", "test_play_site", "test_dataroot",
        "test_packaged_physics", "test_physics_check", "test_window_fit", "test_preview3d", "test_app_config",
        "test_app_close", "test_app_files", "test_app_icon", "test_make_zip", "test_estimate_replay", "test_cancel_cleanup", "test_build_fault", "test_progress_alive", "test_pour_stream", "test_foundation_names", "test_run_jobs")
# --tier fast: the files that need no game files (the rest form the build tier)
TIER_FAST = ("test_cranes", "test_footing_groups", "test_step_limit", "test_thumbnail", "test_rest_foundation", "test_rest_cranes", "test_base_feather", "test_new_level_default", "test_installer", "test_install_log", "test_firstrun",
             "test_copy_source", "test_localguard", "test_sitetoken", "test_siteclient", "test_firstcheck", "test_site_offline", "test_start_check",
             "test_site_routes", "test_pairing", "test_physics", "test_box3d", "test_physics_cache", "test_build_progress",
             "test_gamefile_index", "test_index_fallback", "test_physics_area", "test_player", "test_gamestart", "test_play_site",
             "test_dataroot", "test_packaged_physics", "test_physics_check", "test_window_fit", "test_preview3d",
             "test_app_config", "test_app_close", "test_app_files", "test_app_icon", "test_make_zip", "test_estimate_replay", "test_cancel_cleanup", "test_build_fault", "test_progress_alive", "test_pour_stream", "test_foundation_names", "test_run_jobs")
SCRAPWORLD = "scrapworld"            # the scrapworld package's unittest suite, as one entry
BROWSER = "browser"                  # the browser checks (browser/run.mjs), only with --tier browser
DEFAULT_SECONDS = 10
# Files a parallel run (-j, --tier, --shard) runs as several jobs, so that one long file does not set its length:
# SPLIT: the name asked for -> its jobs' names, "file[part]"; JOB_ARGS: a job's name -> the arguments its file gets.
# Without those options a name is one process, as before. test_stress stops when its cases differ from these lists.
_STRESS = ("a", "b", "b2", "c1", "c2", "p", "p-bad", "d0", "d1")
_STRESS_FULL = tuple(f"d{s}" for s in range(2, 20))             # the other random levels of its full mode
SPLIT = {"test_stress": [f"test_stress[{c}]" for c in _STRESS],
         "test_stress[full]": [f"test_stress[{c}]" for c in _STRESS + _STRESS_FULL]}
JOB_ARGS = {"test_stress[full]": ["--full"],
            **{f"test_stress[{c}]": [f"--only={c}"] for c in _STRESS},
            **{f"test_stress[{c}]": ["--full", f"--only={c}"] for c in _STRESS_FULL}}


def command(name):
    if name == SCRAPWORLD:
        return [sys.executable, "-I", "-m", "unittest", "discover", "-s", str(REPO / "scrapworld" / "tests")]
    if name == BROWSER:
        return ["node", str(HERE / "browser" / "run.mjs")] + (["--standin", os.environ["SCRAPEDIT_STANDIN"]]
                                                              if os.environ.get("SCRAPEDIT_STANDIN") else [])
    return [sys.executable, "-I", str(HERE / f"{name.partition('[')[0]}.py")] + JOB_ARGS.get(name, [])


def file_name(name):
    """A job's name for its log file and temporary folder: without the brackets, which shells and glob expand."""
    return name.replace("[", "-").replace("]", "")


def durations():
    try:
        d = json.loads((HERE / "durations.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    d = {k: float(v) for k, v in d.items() if not k.startswith("_")}
    for job in JOB_ARGS:                                 # a part without its own time counts as its file's entry
        d.setdefault(job, d.get(job.partition("[")[0], DEFAULT_SECONDS))
    return d


def last_line(text):
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return lines[-1] if lines else "(no output)"


def serial(names):
    """Today's behaviour: one file after another, output captured."""
    bad = []
    t_all = time.time()
    for n in names:
        t0 = time.time()
        p = subprocess.run(command(n), capture_output=True, text=True)
        print(f"{n:24s} exit {p.returncode}  {time.time() - t0:5.0f} s  {last_line(p.stdout + p.stderr)[:160]}", flush=True)
        if p.returncode != 0:
            bad.append(n)
    print(f"\n{len(names) - len(bad)} of {len(names)} test files passed in {time.time() - t_all:.0f} s"
          + (f"; failed: {', '.join(bad)}" if bad else ""))
    return 1 if bad else 0


class PeakMemory(threading.Thread):
    """The largest total resident memory of this run's child processes, and of each job's (its process and every
    process below it), sampled every 2 s (psutil; 0 and no jobs without it). A job that ends before a sample has no
    entry in by_job. Memory that processes share counts once for each of them."""
    EVERY = 2                                            # seconds

    def __init__(self):
        super().__init__(daemon=True)
        self.peak, self.stop = 0, threading.Event()
        self.jobs, self.by_job = {}, {}                  # running jobs: process id -> name; name -> peak bytes

    def run(self):
        try:
            import psutil
        except ImportError:
            return
        me = psutil.Process()
        while not self.stop.wait(self.EVERY):
            jobs, rss, parent = dict(self.jobs), {}, {}
            for c in me.children(recursive=True):
                try:
                    rss[c.pid], parent[c.pid] = c.memory_info().rss, c.ppid()
                except psutil.Error:
                    pass
            self.peak = max(self.peak, sum(rss.values()))
            now = {}
            for pid, size in rss.items():
                for _ in parent:                         # up to the job's own process
                    if pid in jobs:
                        break
                    pid = parent.get(pid)
                if pid in jobs:
                    now[jobs[pid]] = now.get(jobs[pid], 0) + size
            for name, size in now.items():
                self.by_job[name] = max(self.by_job.get(name, 0), size)


def parallel(names, jobs, scratch, warm):
    scratch.mkdir(parents=True, exist_ok=True)
    logs = scratch / "logs"
    logs.mkdir(exist_ok=True)
    env = dict(os.environ, NUMBA_CACHE_DIR=str(scratch / "numba"),     # compiled code stays out of the repo
               SCRAPEDIT_NO_START_CHECK="1")     # no editor a test starts asks the level site at start (sitelink.py)
    print(f"scratch folder: {scratch}", flush=True)
    t_all = time.time()
    if warm:
        t0 = time.time()
        p = subprocess.run([sys.executable, "-I", str(HERE / "warmup.py")], capture_output=True, text=True, env=env)
        (logs / "warmup.log").write_text(p.stdout + p.stderr, encoding="utf-8")
        print(f"{'warm-up':24s} exit {p.returncode}  {time.time() - t0:5.0f} s  {last_line(p.stdout + p.stderr)[:160]}",
              flush=True)
        if p.returncode != 0:
            print(f"\nthe warm-up failed (log: {logs / 'warmup.log'}); no test was run")
            return 1
    side = min(jobs, len(names))
    if side > 1:                                         # the builder's compiled loops would each take every thread
        env.setdefault("NUMBA_NUM_THREADS", str(max(2, (os.cpu_count() or 2) // side)))
        print(f"Numba threads per job: {env['NUMBA_NUM_THREADS']}", flush=True)
    mem = PeakMemory()
    mem.start()

    def one(n):
        tmp = scratch / "tmp" / file_name(n)
        tmp.mkdir(parents=True, exist_ok=True)
        e = dict(env, TMPDIR=str(tmp), TMP=str(tmp), TEMP=str(tmp))
        t0 = time.time()
        with open(logs / f"{file_name(n)}.log", "w", encoding="utf-8") as f:
            with subprocess.Popen(command(n), stdout=f, stderr=subprocess.STDOUT, env=e) as p:
                mem.jobs[p.pid] = n
                rc = p.wait()
                del mem.jobs[p.pid]
        return n, rc, time.time() - t0

    bad, total = [], 0.0
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for fut in as_completed([pool.submit(one, n) for n in names]):
            n, rc, secs = fut.result()
            total += secs
            text = (logs / f"{file_name(n)}.log").read_text(encoding="utf-8", errors="replace")
            peak = f"{mem.by_job[n] / 2**30:5.1f} GB" if n in mem.by_job else ""
            print(f"{n:24s} exit {rc}  {secs:5.0f} s  {peak:8s}  {last_line(text)[:160]}", flush=True)
            if rc != 0:
                bad.append(n)
    mem.stop.set()
    wall = time.time() - t_all
    split = any(n in JOB_ARGS for n in names)
    print(f"\n{len(names) - len(bad)} of {len(names)} test {'jobs' if split else 'files'} passed in {wall:.0f} s"
          + (f"; failed: {', '.join(sorted(bad))}" if bad else ""))
    print(f"wall time {wall:.0f} s with -j {jobs} (the {'jobs' if split else 'files'}' own times add up to {total:.0f} s)"
          + (f"; peak memory of the test processes {mem.peak / 2**30:.1f} GB" if mem.peak else "")
          + f"; logs in {logs}")
    return 1 if bad else 0


def shard(names, spec, secs):
    """The I-th of N shares (1-based), longest first into the share with the least time so far."""
    i, n = (int(x) for x in spec.split("/"))
    if not 1 <= i <= n:
        raise SystemExit(f"--shard {spec}: I must be between 1 and N")
    bins = [[0.0, []] for _ in range(n)]
    for name in sorted(names, key=lambda x: -secs.get(x, DEFAULT_SECONDS)):
        b = min(bins, key=lambda b: b[0])
        b[0] += secs.get(name, DEFAULT_SECONDS)
        b[1].append(name)
    return [x for x in names if x in bins[i - 1][1]]


def main(argv):
    ap = argparse.ArgumentParser(description="Run the editor's tests (see this file's docstring).")
    ap.add_argument("names", nargs="*", help="fast (default), full, or test names")
    ap.add_argument("-j", "--jobs", type=int, default=1)
    ap.add_argument("--tier", choices=("fast", "build", "all", "browser"))
    ap.add_argument("--shard")
    ap.add_argument("--scratch")
    a = ap.parse_args(argv)
    every = sorted(p.stem for p in HERE.glob("test_*.py"))
    if a.tier:
        if a.names:
            ap.error("--tier replaces the test names; give one or the other")
        fast = list(TIER_FAST) + [SCRAPWORLD]
        names = {"fast": fast, "build": [n for n in every if n not in TIER_FAST], "all": fast + [n for n in every if n not in TIER_FAST],
                 "browser": [BROWSER]}[a.tier]
    elif not a.names or a.names == ["fast"]:
        names = list(FAST)
    elif a.names == ["full"]:
        names = every
    else:
        names = [n if n.startswith("test_") or n == SCRAPWORLD else f"test_{n}" for n in a.names]
        for n in names:
            if "[" in n and n not in JOB_ARGS:
                ap.error(f"no such part of a test: {n}")
    secs = durations()
    if a.jobs > 1 or a.tier or a.shard:
        names = list(dict.fromkeys(job for n in names for job in SPLIT.get(n, [n])))
    if a.shard:
        names = shard(names, a.shard, secs)
    if a.jobs <= 1 and not a.tier and not a.shard:
        return serial(names)
    names.sort(key=lambda x: -secs.get(x, DEFAULT_SECONDS))
    scratch = Path(a.scratch).resolve() if a.scratch else REPO / "out" / "test-runs" / time.strftime("%Y%m%d-%H%M%S")
    warm = any(n not in TIER_FAST and n not in (SCRAPWORLD, BROWSER) for n in names)
    return parallel(names, max(1, a.jobs), scratch, warm)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
