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

Unit and format checks that need no game files (cranes, footing groups, installer, install log, first start, level
copy, local server guard) plus the scrapworld package's tests. A minute or two. The scrapworld tests alone:
`python -m unittest discover -s scrapworld/tests`.

## Build tier and full run

```
python -I editor/tests/run.py --tier build -j 4     every other test file: the ones that build levels
python -I editor/tests/run.py --tier all -j 4       both tiers
```

Run one after another, the build tier takes about 50 minutes. With `-j N` the runner:

- first runs a warm-up (`editor/tests/warmup.py`) that makes the base data and the building bodies cache
  (`foundations.npz`) if they are missing or older than the code that makes them, so the test files only read them;
- starts the longest files first (`editor/tests/durations.json`; update it when a file's time changes a lot);
- gives each file its own temporary folder and log file under a scratch folder (default `out/test-runs/<time>/`,
  or `--scratch DIR`), and keeps Numba's compiled code there too;
- prints one line per file as it ends, then the usual summary, the wall time, the sum of the files' own times and the
  peak memory of the test processes. The exit code is non-zero if any file failed.

`--shard I/N` runs only the I-th of N balanced shares, to spread a run over machines. Without `-j`, `--tier` or
`--shard`, `run.py` behaves as before (`run.py`, `run.py full`, `run.py NAME ...`, one file after another).

## Choosing -j

Choose `-j` by free memory, not by cores. Each build holds about 0.9 GB of game data in memory and writes about
0.9 GB to disk, and a test file may build several levels in turn. Allow about 1.5 GB of free memory per job, plus
room for the rest of the machine: 16 GB free suits `-j 6` to `-j 8`. With too many jobs the machine swaps and the
run gets slower than a serial one. Keep the scratch folder on a disk with a few GB free per job, not on a small
memory-backed `/tmp`.

## Node

`test_parity` compares the page's terrain code (`editor/static/js/compose.js`) with the Python one by running it in
Node. Without `node` on the PATH those comparisons print a skip line and the rest of the file still runs.

## Continuous integration

`.github/workflows/tests.yml` runs the fast tier and the build tier (`-j 2`, set by the runner host's memory) on a self-hosted runner that holds a
copy of the game files. It runs only where the repository owner is the organisation that hosts that runner, never
on forks or the public copy, and it never uploads or prints game files.
