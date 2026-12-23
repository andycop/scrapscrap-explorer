# Contributing

How work reaches this repository, how to run and test the editor from source, and the rules that keep the game's
files out of it. `AGENTS.md` has the rules for facts about the game; they apply to people and to AI agents alike.

## Branches

| Branch or tag | What it is | How it changes |
|---|---|---|
| `main` | The released versions | Only the owner merges here, by pull request, after a full review of everything since the last release |
| `release/<version>` | The shared branch the next release is built up on. `release/1.5` and `release/1.5.2` are the branches 1.5.0 and 1.5.2 were released from and are no longer worked on. There was no 1.5.1 release: `release/1.5.1` went into 1.5.2. New work goes to `release/1.5.3` | By pull request only; either maintainer merges |
| any other branch | Work in progress | Whoever made it |
| `v*` tags | Releases and pre-releases | Made by the owner; they cannot be moved or deleted |

Either maintainer may start a `release/<version>` branch.

**Freezing a release branch.** The owner says so on the release's checklist issue, with the date and the commit the
next release branch starts from. From then on the frozen branch takes only fixes for that release and its paperwork
(release notes, manual, pictures, the contract copy), still by pull request; everything else is opened against the
next release branch.

**Carrying fixes forward.** A fix goes into the frozen branch first. A maintainer then brings it into the next
release branch by a pull request that merges the frozen branch into it, so the next release never lacks a fix the
earlier one has. Nothing is merged the other way.

## Pull requests into a release branch

- Open the pull request against the current release branch, not against `main`.
- The check `hosted-fast (ubuntu-24.04)` must be green: the fast tests on one of GitHub's own Linux machines. The
  Windows and macOS jobs of the same run are for information: look at them, but they do not block.
- No approval is required. Either maintainer merges once that check is green.
- Each maintainer's code agent does a review pass on a submitted pull request. It also reviews each merged pull
  request afterwards and flags what it finds; such a finding does not block anything, but open findings are settled
  before a release (see the release checklist). Before running a branch that others have merged into, it reviews
  the incoming changes for security risks.
- Outside contributors are welcome to send pull requests from a fork. A maintainer approves the checks' run and
  merges.

## Running from source

You need Python 3.12 or later (developed with 3.13) and, to do anything beyond the first page, your own copy of
SCRAPSCRAP installed through Steam. From the folder you cloned or unpacked the source into:

Linux and macOS:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python editor/server.py
```

Windows:

```bat
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python editor\server.py
```

The first two lines are needed once, and again when `requirements.txt` changes. The editor answers at
`http://127.0.0.1:8765/` and opens that page in your browser; `--no-browser` stops it from opening one and
`--port N` uses another port.

**The first time.** The editor looks for the game in the usual Steam folders. If it does not find it, the page asks
for the game's folder. It then says what it is about to do and waits for **Set up the editor** before it copies
anything: it checks that the game's files are the original ones and keeps a backup of them (about 0.9 GB). The
[README](README.md) describes the first start in full.

**Where it keeps data.** Run from source, everything stays in the source folder and is ignored by git: the settings
in `editor/config.json` (written with defaults on the first start), the backup of the game's files in `backup/`,
your levels and their builds in `levels/`, and what the editor read from the game in `editor/data/`. To keep a test
run apart from that, set the environment variable `SCRAPEDIT_DATA_ROOT` to an empty folder before starting: the
editor then keeps all of it there. See [Where the editor keeps its files](docs/manual.md#where-the-editor-keeps-its-files).

## Tests

```
python -I editor/tests/run.py --tier fast -j 4
```

Run it with the project's Python (`.venv/bin/python` on Linux and macOS, `.venv\Scripts\python` on Windows) from
the source folder, before you open a pull request. This is the fast tier: it needs no game files and takes a minute
or two. Its parts that need the game's files skip when those are missing and are listed as SKIPPED. It is the tier
the hosted checks run.

The other tiers need the game's files, so they never run on GitHub's machines:

- `--tier build` builds levels (about 50 minutes one file after another; choose `-j` by free memory).
- `--tier browser` drives the editor's page in a headless browser and needs a stand-in game folder.

Each maintainer runs these on their own machine, with their own copy of the game, when a change calls for it, and
says in the pull request what was run and what it gave. [docs/testing.md](docs/testing.md) has the details.

## Your own app build

There are no shared downloadable test apps. To try the branch you run it from source, as above, or you make the app
yourself from the commit you want to test, so nobody runs an app that was built somewhere else. A build made this
way is unsigned and is for your own testing only: do not pass it on. Signed release builds come only from the
owner's private build pipeline.

Both builds use a Python 3.13 virtual environment of their own and the same two extra packages, at the versions the
builds were last made with. The commands keep the environment and the result under `out/`, which git ignores.

Windows (Python 3.13 from python.org), from the source folder:

```bat
py -3.13 -m venv out\build-venv
out\build-venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller==6.22.3 pywebview==6.2.1
out\build-venv\Scripts\pyinstaller.exe --noconfirm --distpath out\app --workpath out\app-build packaging\windows\scrapscrap-levels.spec
```

The program is `out\app\SCRAPSCRAP Levels\SCRAPSCRAP Levels.exe`; it needs the whole `SCRAPSCRAP Levels` folder.
Leave the environment variable `SCRAPSCRAP_WITH_MUJOCO` unset. To carry the build to another Windows machine as a
zip, make the zip with the repository's script, which checks the folder against the build's list of files and
writes the program as the last entry:

```bat
out\build-venv\Scripts\python.exe packaging\windows\make_zip.py "out\app\SCRAPSCRAP Levels" out\SCRAPSCRAP-Levels-windows.zip
```

On the other machine, wait until the unpacking has finished before you start the app. [packaging/windows/README.md](packaging/windows/README.md)
describes the app, where it keeps its data and how to start it with a data folder of its own for a test.

macOS (Apple silicon, Python 3.13), from the source folder:

```sh
python3.13 -m venv out/build-venv
out/build-venv/bin/python -m pip install -r requirements.txt pyinstaller==6.22.3 pywebview==6.2.1
out/build-venv/bin/pyinstaller --noconfirm --distpath out/app --workpath out/app-build packaging/macos/scrapscrap-levels-mac.spec
```

The app is `out/app/SCRAPSCRAP Levels.app`. If macOS refuses to open it, the steps for opening an unsigned app the
first time are in the manual, under [The Mac app](docs/manual.md#the-mac-app).

The app keeps its data in one per-user folder, not in the source folder, and it is the same folder for every copy
of the app. The two documents above say where it is and how to remove it.

## Facts about the game

A statement about how the game behaves is accepted only with evidence of one of three kinds (READ, MEASURED, SEEN)
and a row in the register, `docs/game-facts.md`. Anything else is an open question, and it is not written as a fact
in code comments, documents, issues or release notes. [AGENTS.md](AGENTS.md) has the full rule.

Fact ids: take the next free `F-` id when your pull request is about to merge. An id belongs to a fact only once it
is merged, so if two pull requests collide, the later one renumbers its own new row; a merged row never changes its
id. The hosted tests fail on an id that is used twice.

## In-game checks and the game's files

- A check in the running game is done by a person, in their own copy of the game. An agent never starts the game
  or installs a level into it.
- A change that needs such a check gets a test sheet: open an issue with the "In-game test sheet" template.
- What was seen is recorded as a SEEN row in `docs/game-facts.md`, by pull request, with the kind of game, the
  level and the date.
- **Game files are never uploaded anywhere**: not to issues, pull requests, workflow artifacts or caches. That
  includes a built level (a build is made from the game's own data files) and the editor's backup folder. Share a
  level as its world file (`.scrapworld`, Export on the top bar), which holds only the level's own changes.

## Security

Do not report a security problem in a public issue. Use private vulnerability reporting: on the repository's
**Security** tab, **Report a vulnerability**. See [SECURITY.md](SECURITY.md).

The repository has code scanning (CodeQL), secret scanning with push protection, and Dependabot alerts and security
updates switched on. If push protection refuses a push, take the secret out of the commit; do not bypass it. The
workflows use no secrets, and actions are pinned to a full commit.
