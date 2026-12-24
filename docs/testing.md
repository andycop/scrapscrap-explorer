# Running the tests

For contributors. The tests live in `editor/tests/` (one `test_*.py` file each, run in its own process) and in
`scrapworld/tests/` (the share file format package, plain unittest). Run everything from the project root with the
project's Python (`.venv/bin/python` on Linux and Mac, `.venv\Scripts\python` on Windows).

The tests use the editor's settings (`editor/config.json`, or the file named by `SCRAPEDIT_CONFIG`). Tests that need
the game files, the pristine backup or the base data skip cleanly when they are missing; a skip counts as a pass and
is listed as SKIPPED.

## Fast tier (no game files)

```
python -I editor/tests/run.py --tier fast -j 4
```

Unit and format checks that need no game files (cranes, footing groups, the shaded ground of the level pictures on made-up heights, installer, install log, first start, level
copy, local server guard, the physics on made-up scenes and its processes ending with a build that is killed, the
physics on Box3D (its parts that need the game's library skip without it), the physics' saved results on made-up
scenes and its stop when a build is cancelled, the physics area as the editor keeps it, the Build window's estimate,
its time left on recorded builds replayed (`test_estimate_replay`, below), the indexed build's file writer and
comparison on a made-up file, its fallback to a build without the index, the app's window closing during a build (the Windows
and the Mac app share that code; a stand-in window), and what a cancelled build leaves when the tidying up after it
fails (`test_cancel_cleanup`: stand-ins for the builder and the build), and what a build that stops on an unexpected
error answers (`test_build_fault`: a made-up base and stand-ins for the builder), and this runner's own share of the
processor and memory figures on made-up jobs (`test_run_jobs`)) plus the scrapworld package's tests. A minute or two.

`test_estimate_replay` replays builds recorded with `editor/tests/recorded_builds/record.py` (the plan and when each
stage and physics area ended: no game data) through the server's progress route, at the speed they were recorded at
and as on a computer 2.5 and 4 times busier, with the Build window's count between answers
(`editor/static/js/countdown.js`, run in Node: without Node that part is skipped). When the builder's progress events
change, record the four builds again on a computer that does nothing else meanwhile (the file names say which).

The scrapworld tests alone: `python -m unittest discover -s scrapworld/tests`.

## Build tier and full run

```
python -I editor/tests/run.py --tier build -j 4     every other test file: the ones that build levels
python -I editor/tests/run.py --tier all -j 4       both tiers
```

Run one after another, the build tier takes about 50 minutes on a machine that does nothing else. At `-j 6` on a
20-thread Linux machine that was busy with other work it took 46 minutes (2026-12-23, before `test_stress` was split
into jobs, below): the files' own times then added up to 4 hours. With `-j N` the runner:

- first runs a warm-up (`editor/tests/warmup.py`) that makes the base data and the building bodies cache
  (`foundations.npz`) if they are missing or older than the code that makes them, so the test files only read them;
- runs `test_stress` as one job per case (below);
- starts the longest files first (`editor/tests/durations.json`; update it when a file's time changes a lot);
- gives each file its own temporary folder and log file under a scratch folder (default `out/test-runs/<time>/`,
  or `--scratch DIR`), and keeps Numba's compiled code there too;
- shares the processor's threads between the files: the builder's compiled loops (Numba, `tools/settle.py`) would
  otherwise use every thread in every file at once. Each file gets the machine's threads divided by the number of
  files side by side, at least 2, in `NUMBA_NUM_THREADS`; a value you set yourself is kept. A file that runs alone
  is not limited, nor is the warm-up. The physics' worker processes (below) are not covered by this limit;
- prints one line per file as it ends, with its peak memory (see Choosing -j), then the usual summary, the wall time,
  the sum of the files' own times and the peak memory of the test processes. The exit code is non-zero if any file
  failed.

`test_stress` builds one hard level after another, so as one process it alone set the length of a parallel run. With
`-j`, `--tier` or `--shard` the runner starts each of its cases as a job of its own, with its own row
(`test_stress[a]`), result, log (`test_stress-a.log`) and temporary folder:

```
python -I editor/tests/run.py -j 4 stress              its nine cases (a, b, b2, c1, c2, p, p-bad, d0, d1), side by side
python -I editor/tests/run.py -j 4 "stress[full]"      full mode: the same seven levels and 20 random ones (d0 to d19), one job each
python -I editor/tests/run.py "stress[c1]"             one case, for example one that failed
python -I editor/tests/test_stress.py                  all nine in one process, with one table at the end (also --full, --only=a,c1)
```

The tiers run the nine cases, never full mode. The list of cases is in `run.py` (`SPLIT`, `JOB_ARGS`), and `test_stress`
stops with a FAIL line when its own cases differ from it, so a new case cannot be left out of a parallel run.

The physics (the level setting Physics, `tools/physics.py`) takes about 14 s of processor time per 1,000 moved pieces
on Box3D, the physics library the game ships, and about 31 s on MuJoCo, where Box3D can't be used. It runs on half the
processor's threads, at most 16, so a level that pours the whole map again (about 240,000 moved pieces) spends about
8 minutes on it on Box3D and 15 on MuJoCo on a 32-thread processor, longer on fewer. `test_physics` simulates on
MuJoCo; `test_box3d` checks Box3D itself. `test_floating` (including a level made from the game's map with a little of
its scrap moved), `test_base_scrap` and `test_base_move` build with the physics on the engine the build picks (and
fail if MuJoCo is installed but the physics did not run), and so do
`test_build_atomic` and `test_examples_new` (except seven-cranes) through the editor's build route, and
`test_physics_rebuild`, which builds the four-piles example again and again to check the physics' saved results,
`test_physics_area_build`, which builds it with painted physics areas, and `test_build_cancel`, which cancels its
builds through the editor's route (during the physics and at the end of a stage) and builds it again. The other files
build without it (`build_level.build(physics=False)`, or the level setting off), as `test_shapes` builds without the
settle, so that the build tier keeps its time.

`--shard I/N` runs only the I-th of N balanced shares, to spread a run over machines. Without `-j`, `--tier` or
`--shard`, `run.py` behaves as before (`run.py`, `run.py full`, `run.py NAME ...`, one file after another).

## Choosing -j

Choose `-j` by free memory, not by cores. Builds read the game files through an index by default (see Build in
the manual) rather than holding them whole, write about 0.9 GB to disk each, and a test file may build several
levels in turn; a build tier run at `-j 2` with the index on peaked at 8.0 GB for the test processes on one Linux
machine, and one at `-j 6` at 13.6 GB (2026-12-23, before `test_stress` was split into jobs).
`SCRAPEDIT_INDEXED_BUILD=0` runs the tests the old way. Allow about 2.5 GB of free memory per job, plus room for the
rest of the machine: 16 GB free suits `-j 6`. A `test_stress` case needs more than that at its peak: case p reached
3.8 GB (over 3 GB for a fifth of its time), and one process that ran cases a and b 4.7 GB. The longest cases start
together at the beginning of a parallel run, so the peak can be higher than the 13.6 GB above; the run prints it at
the end. With too many jobs the machine swaps and the run gets slower than a serial one. Keep the scratch folder on a disk with a few GB free per job, not on a small
memory-backed `/tmp`.

Each row of a run with `-j`, `--tier` or `--shard` shows that file's own peak, to see which files are the heavy ones. It is
the memory of the file's process and of every process it starts (the physics' workers, an editor under test) added up,
looked at every 2 seconds with psutil. So a shorter spike can be missed, memory that several of those processes share
is counted once for each, and a file that ends within 2 seconds may show no figure; without psutil none is shown.

Measured on a build tier run at `-j 6` on a 20-thread Linux machine (2026-12-24, 3 Numba threads per file): most files
that build levels peaked at 2.5 to 3.7 GB, `test_floating` at 4.1, `test_pour_pieces` at 4.5 and `test_cleanmap` at
7.9 GB; all test processes together at 14.4 GB, since the peaks do not fall together. Fewer threads make a build
slower: `test_stress[c1]` alone on that machine took 149 s with 20 threads, 214 s with 6 and about 300 s with 3.

## The level site in tests

No test contacts the level site: the site tests use a stand-in site on 127.0.0.1 (`editor/tests/fakesite.py`) and a
guard that fails on any other address. The editor's version check at start is on by default, so the tests switch it
off for every editor they start: `editor/tests/needs.py`, `run.py` and the browser run set the environment variable
`SCRAPEDIT_NO_START_CHECK`. `test_start_check` and `test_site_routes` take it out again and test the check against
the stand-in site. Set the variable yourself when you start an editor by hand for a test and do not want it to ask
the site at start.

## Node

`test_parity` compares the page's terrain code (`editor/static/js/compose.js`) with the Python one by running it in
Node. Without `node` on the PATH those comparisons print a skip line and the rest of the file still runs.

## Browser checks (opt-in)

`python -I editor/tests/run.py --tier browser` drives the editor's page in a headless browser
(`editor/tests/browser/run.mjs`). It is never part of the other tiers or of CI: it needs Node, `playwright-core`, a
headless Chromium and a stand-in game folder (`SCRAPEDIT_STANDIN`). See `editor/tests/browser/README.md`.

## The manual's pictures

`editor/tests/browser/pictures.mjs` takes every picture the manual and the README use (`docs/img`) again from the
pages as they are now, under the file names the documents already use. It needs what the browser checks need (Node,
`playwright-core`, a headless Chromium, a stand-in game folder and the editor's base data: see
`editor/tests/browser/README.md`) and nothing else: the `.webp` pictures are made by the same browser. From the
project root:

```
node editor/tests/browser/pictures.mjs --standin DIR --base-cache editor/data                  every picture
node editor/tests/browser/pictures.mjs --standin DIR --base-cache editor/data --only crane,settings
node editor/tests/browser/pictures.mjs --list                                                  what each one shows
```

A full run takes about six minutes and ends with `PICTURES: N of M written`. It starts this checkout's editor on
port 8796 (`--port`) with its own settings, per-user folders and copies of the shipped examples in a run folder
(`--tmp`), and one headless browser. Each picture is one recipe in the file: the example it opens, the tool, panel or
window, what is selected, the window's size (1600 x 950 for the editor's window) and the part cut out. Only shipped
examples are used, and the folder names in the pictures are stand-ins, so a run on any computer gives the same
pictures apart from the build's date and time. The run fails a picture whose page shows one of the run's own
folders, the checkout's path, the home folder or the user's name.

Nothing is installed and the game is never started. The run's editor is not paired and does not ask the level site:
the check at start is off and the script answers the page's requests that would make the editor ask it, so a run
works without a network. One level is built, the four-piles example (200 pieces), for the build report, the Install
window and the player page; that takes a minute or two and about 0.9 GB in the run folder. The first-start pages and
the two "SCRAPSCRAP has been updated" banners cannot be reached in an editor that is set up, so for those the script
gives the page the editor's answer itself. `--out DIR` writes the pictures somewhere else than `docs/img`.

After a run, look at each changed picture beside its caption and the text round it in `docs/manual.md`, and commit
the ones whose content changed. The app's own window (its title bar, the Windows and Mac apps) is not something a
headless browser shows: the pictures are of the pages.

## Continuous integration

`.github/workflows/tests.yml` runs the fast tier on a self-hosted Linux runner on every push, and the build tier on
the Mac runner (see below) on every push. The Linux build tier (`-j 2`, set by the runner host's memory, and the
slower of the two) runs on `main`, on branches named `release/...` and when the workflow is started by hand, on a
runner that holds a copy of the game files. The workflow runs only where the repository variable `SELF_HOSTED_TESTS` is `true`, so never on forks
or on a copy of the repository without such runners, and it never uploads or prints game files.

`.github/workflows/hosted-tests.yml` runs the fast tier on GitHub's own machines (Linux, Windows and macOS) on every
pull request and on pushes to `main` and to branches named `release/...`. Those machines hold no game files: the
settings it writes name folders that do not exist, so the parts that need the game's own physics library skip and are
listed as SKIPPED. Only the Linux job fails the run; the Windows and macOS jobs are shown for information. It uses no
secrets and a read-only token, and it also checks that no fact id appears twice in `docs/game-facts.md`.

## Mac runner

The `mac` job runs the fast tier and then the build tier (`-j 2`, the machine has 16 GB) on a self-hosted Apple
silicon Mac with the runner label `mac`, one run at a time. The runner itself is installed in the home folder of a
normal user account and runs as that user's launch agent, so it is online while that user is logged in; nothing is
installed system wide. Everything the job needs is in `$HOME/ci-scrapscrap`: a read-only copy of the game's data
folder and code in the app bundle layout the editor expects (`game/scrapscrap.app/Contents/Resources/Data` and
`game/scrapscrap.app/Contents/Frameworks/GameAssembly.dylib`, without the game's program, so it cannot be started),
the pristine backup (`backup-<build>` with `level2`, `sharedassets2.assets` and `SHA256SUMS`), a `builds.json` that
makes that Mac game version known to the tests, a `uv` binary in `bin/` and a Python 3.13 in `python/`. The job makes
its venv with that `uv` in the runner's temporary folder on every run. The installed game is never used or changed.
