# SCRAPSCRAP Explorer

An unofficial level editor for SCRAPSCRAP. It builds a new world from your own copy of the game: you reshape the
ground, move the base (and the player's start with it), move buildings, puzzle terminals, relics, cranes and safes,
add cranes and set their unlock price, pour the scrap where you want it, and install the result into the game to
play it.

The status bar keeps the level's economy in view, as plain numbers: the power cells, RAM, floppies, relics, cranes
and scrap pieces the level has, and what buying everything costs in the game's data (power cells 6,405 for every
player upgrade, 4,000 of them the four mega unlocks; RAM 23 for every PC level; floppies 109 for every robot and
machine upgrade; plus each crane's price, 7 power cells and 1 RAM for a shipped crane). The map supplies about
8,600 power cells from its scrap, 28 RAM and 108 floppies.

![The editor with a level open](docs/img/overview.webp)

You use the editor in your browser at `http://127.0.0.1:8765/`. The editor runs on your computer. It contacts the level
site once at each start, to ask whether there is a newer editor (you can switch that off in the Site window); when the
player page lists the site's levels; and when you use a site feature (Check now, Open from link, Pair, Share). With
the version check it sends its version and system, and nothing that identifies your computer or you. It uploads a
level only when you press Share and confirm. [The site window](docs/manual.md#the-site-window) in the manual says
exactly when the site is contacted and what is sent.

The full manual is in [docs/manual.md](docs/manual.md).

**Permission.** Published with the permission of the game's developers. This is not an official product, and no
game files are included or shared.

## Status

Early and experimental.

The editor sets itself up for whatever version of the game Steam has installed: its first start checks the game
files against Steam's own record of that version, backs them up and runs its own checks on them. A small game
update needs no new version of the editor. These are the game versions it has been tested on:

| Game version | Linux | Windows | macOS |
|---|---|---|---|
| Steam build 27212244 | tested | tested | not tested |
| Steam build 27292262 | tested | tested | tested on Apple silicon |
| Steam build 27323992 | tested | tested | tested on Apple silicon |

- Tested from a clean install on Windows 11, on Linux and on an Apple silicon Mac. Intel Macs are untested.
- After a game update, open each of your levels, let the editor carry it over to the new version, and build it
  again. If an update changes how the game stores its levels, the editor's checks fail and it stops without
  touching the game.
- From 1.5.0 there are two apps that need no Python: a Windows app and a Mac app for Apple silicon, each a zip on the
  release's page. Neither is signed, so Windows and macOS warn before they run it. On Linux, and on any system if
  you prefer, you run the editor from source with Python (see below).
- Tested in Chromium-based browsers.

## What you need

- Your own copy of SCRAPSCRAP, installed through Steam. The editor works on your copy; it ships nothing from the game.
- To run from source (not for the apps): Python 3.12 or later (developed with Python 3.13). On a Mac the Python that comes with macOS is too old.
  Check with `python3 --version` first: on an older Python the install step fails with
  "No matching distribution found for numpy".
- About 2 GB of free disk space: about 0.9 GB for a backup of the original game files, and about 0.9 GB for each
  level you build. After a game update the editor keeps a second backup for the new version.
- Memory for building: builds read the large game file through an index instead of loading it whole. Measured peaks
  for the largest example level (seven-cranes, physics off): about 3.4 GB on Linux (5.3 GB without the index) and a
  3.3 GB working set on Windows (5.8 GB without it). See [Build](docs/manual.md#build) to turn the index off.

## Installing

### The apps (Windows, and Macs with Apple silicon)

Download the app's zip from this project's **Releases** page on GitHub: `SCRAPSCRAP-Levels-1.5.0-windows.zip` or
`SCRAPSCRAP-Levels-1.5.0-mac-arm64.zip` for 1.5.0. No Python is needed, and the editor opens in a window of its own.

- **Windows:** unzip it anywhere and run `SCRAPSCRAP Levels.exe` in the `SCRAPSCRAP Levels` folder; it needs the
  whole folder. Wait until Windows has finished unpacking (its progress window has closed) before you start the app:
  the folder can look complete some seconds before every file is in it. The first time you open the app, Windows shows a blue page saying "Windows protected your PC",
  because the app is not signed. Click "More info", then "Run anyway". Windows does not ask again after that.
- **Mac:** unpack the zip and drag `SCRAPSCRAP Levels` into Applications. The app is not signed, so macOS refuses to
  open it until you allow it once: the steps are in the manual, under [The Mac app](docs/manual.md#the-mac-app).

Each app keeps its settings, your levels and its backup of the game's files in one folder for your user, see
[Where the editor keeps its files](docs/manual.md#where-the-editor-keeps-its-files). The rest of this section is
about running the editor from source.

### Windows, from source

1. Install Python 3.13 from python.org. In the installer, tick **Add python.exe to PATH**.
2. Download the latest release from this project's **Releases** page on GitHub and unzip it, for example to
   `Documents\scrapscrap-explorer`.
3. In that folder, double-click `start.bat`. The editor opens in your browser.

The first run sets itself up (a minute or two); later runs start at once. To stop the editor, close its
Command Prompt window or press Ctrl+C in it.

By hand instead: open a Command Prompt in that folder (in Explorer, type `cmd` in the address bar and press Enter)
and run:

```bat
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python editor\server.py
```

### Linux, from source

1. Install Python 3 and its venv module from your distribution (on Debian and Ubuntu: `python3-venv`).
2. Clone the repository with git, or download it as a zip (on its GitHub page: **Code**, **Download ZIP**) and unpack
   it. Or download the latest release from this project's **Releases** page and unpack it.
3. In a terminal on Linux, in that folder:

   ```sh
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   .venv/bin/python editor/server.py
   ```

### macOS, from source

1. Install Python 3.13 (or 3.12) with the macOS installer from python.org. This is the documented way; the Python
   that comes with macOS is too old.
2. Clone the repository with git, or download it as a zip (on its GitHub page: **Code**, **Download ZIP**) and unpack
   it. Or download the latest release from this project's **Releases** page and unpack it.
3. In Terminal on the Mac, in that folder (`python3.13` is the name the python.org installer gives it):

   ```sh
   python3.13 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   .venv/bin/python editor/server.py
   ```

The first command makes the editor its own copy of Python in the folder `.venv`; inside it the program is called
plain `python`, which is why the other two lines say `.venv/bin/python` and `.venv/bin/pip`. The first two commands
are needed only once. Afterwards, start the editor with the last command alone.

**After an update of the editor** (a new release unpacked over the old folder, or `git pull`), run the `pip install`
line once more before starting it: a new version can need another package (MuJoCo, the physics engine the builds
fall back on, came in that way). On Windows, `start.bat` does this by itself when `requirements.txt` has changed.

**The physics** that brings the scrap a build moves to rest runs on Box3D, the physics library the game ships. The
editor loads it from your copy of the game, so there is nothing to install for it. Where the editor can't use Box3D
(on a Mac, with the game's Windows build run through Proton on Linux, with a Box3D version the editor doesn't know,
or when Box3D fails during a build), the physics runs on MuJoCo, which the `pip install` line installs. The
environment variable `SCRAPSCRAP_BOX3D` overrides the choice, on any system: `off` never uses Box3D, and the path of
another Box3D library (a newer Box3D 0.2 build, say) uses that library. With neither engine the editor still builds, and the build
report says the physics did not run. The manual has the details ([docs/manual.md](docs/manual.md), Scrap pourer, In
game).

The editor opens its page in your browser. If it does not (for example over a remote connection), open the address
the terminal shows after `The editor is ready.`: http://127.0.0.1:8765/. To keep it from opening the browser, add
`--no-browser` to the last command. Stop the editor with Ctrl+C in its terminal.

The editor answers only its own page at 127.0.0.1 or localhost with its port. If an ssh port forward brings it to
another port on your computer, start it with `--allow-host 127.0.0.1:<that port>` (for example
`--allow-host 127.0.0.1:9000`).

**First start.** The editor looks for the game in the usual Steam folders, including extra Steam libraries. If it
does not find it, the editor page asks for the game's folder: the `SCRAPSCRAP` folder Steam installed it in (in
Steam: right-click the game, Manage, Browse local files), or the folder inside it, `scrapscrap_Data` on Windows and
Linux, `scrapscrap.app` on a Mac. On the first start the editor checks that the game files are the original,
unmodified ones, keeps a verified backup of them, and prepares itself. Nothing is copied before you agree: the page
first says what the editor is about to do and starts when you press **Set up the editor** (scripted, without the page:
`POST /api/setup`). It then shows the progress, with the technical steps under More detail, and offers **Open the
editor** when it is done. This takes from half a minute to two minutes, depending on
the computer. For a game version the editor has not seen before, it also checks the files against Steam's own
record of the installed version and runs its own checks on them, which takes up to two minutes. If the game folder
is wrong, the files are modified, or the checks fail, the page says what is wrong and what to do. Modified files
usually mean a custom level is still installed: let Steam verify the game files (right-click the game, Properties,
Installed Files, Verify integrity) and press Try again.

## Making a level in five steps

1. **New.** Click New and give the level a name. Start from the game's map (the shipped map, with each crane set
   on a flat pad) or from a blank map (plain ground, nothing placed).
2. **Edit.** Use the tools on the left: landscape generator, sculpt brush, roads, the object palettes and the scrap
   pourer. The Validation panel and the status bar tell you what still needs attention. Objects you put away and
   scrap you do not pour are left out of the built level.
3. **Build.** Click Build. The editor saves the level and builds it: from under half a minute on a fast computer to
   about two minutes on a slow one, plus the physics for the scrap the build moves, from a few seconds for a few
   piles to about 8 minutes on a 32-thread processor when the whole map is poured again (469 s for the seven-cranes
   example; 898 s, about 15 minutes, where the physics runs on MuJoCo; longer with fewer threads). A window shows the
   time left, then the report with the build's checks.
4. **Install.** Close the game, then click Install to game.
5. **Start a NEW game** (a level that only adds scrap can carry on from an old save; see the manual).
   Saves made on another map do not match the new one. Back up your saves first if you want to keep them.

## Example levels

[`levels/examples/seven-cranes.scrapworld`](levels/examples/seven-cranes.scrapworld) is a finished level to try: seven
cranes (four of them added) pass the scrap from crane to crane all the way to the base, and three roads lead around
the yard. Click Open and click the Open button next to seven-cranes under Examples (on a fresh install, the welcome window lists the examples too), then Build and Install.
An example you opened before opens again as your own level instead of being added a second time. It replaces
six-cranes, the crane example of version 1.1.0: a level you opened from that one stays as it is.

[`levels/examples/blank-map.scrapworld`](levels/examples/blank-map.scrapworld) is a blank map: flat ground with no
buildings, safes, puzzles, relics, cranes, cliffs or scrap. Start your own level from it. It is listed as blank-map under Examples.

[`levels/examples/four-piles.scrapworld`](levels/examples/four-piles.scrapworld) is the blank map with four piles of
50 scrap pieces round the base, 200 in all: a quick level to clear by hand. It is listed as four-piles.

[`levels/examples/compass-test.scrapworld`](levels/examples/compass-test.scrapworld) is a test yard: the blank map
with tests at the compass points, about 30 m from the base centre. North is up on the editor's map. There
is a large safe, small safes (one turned 45 degrees), a puzzle terminal, two safes on small sculpted ramps and one
pile of about 3,700 loose pieces south-south-west of the base, with a physics area painted over half of it, so the
build lets the painted part come to rest as solid bodies and only lowers the rest. Nothing else is on the map, so each
object stands on its own. Its file is world file format 3 (it holds the painted area), which editors up to 1.4.2
cannot open. Use it to check in the game how things sit on the ground: walk to each compass point and look at what is there. This
way of checking is the editor project's own, not part of the game. It is listed as compass-test.

[`levels/examples/scrap-scrap-welcome.scrapworld`](levels/examples/scrap-scrap-welcome.scrapworld) is the welcome
level, the one the first-start page offers under Try a level now: SCRAP SCRAP stands in the ground of a cleared map as
two rows of raised flat-topped letters, north and south of the base, with poured scrap in a ring round the base and on
the letter A of each word (4,923 pieces), and the three cranes, the puzzle terminals, the relics and six safes placed
around the base. It uses the Improved foundation (stored as `rest`), which editors before 1.5.0 do not know: they refuse its
file. It is listed as scrap-scrap-welcome.

## Restoring the original game

Click Install (top right), then Restore original. The editor checks its backup and puts the original files back.
Letting Steam verify the game files does the same. Start a new game afterwards.

## On a Mac

- The backup of the original files is kept in the editor's folder, never inside the game's app.
- The first time you install a level, macOS may ask whether Terminal may change other apps (App Management), when
  you started the editor from the Terminal app. Allow it: that is what lets the editor install and restore. Our Mac
  test ran the editor from a remote shell, so this prompt has not been seen in testing.
- While a custom level is installed, macOS's signature check of the game's app reports changed files. The game still
  starts. Restore original makes the check valid again.
- Restored files may lose a tag that macOS adds to the game's files. This is harmless, and letting Steam verify the
  game files puts everything back exactly.
- A level built on a Mac is not byte for byte the same as the same level built on Linux or Windows: the poured scrap
  can land slightly differently. The physics, too, can bring the scrap to rest a little differently on another
  computer, and on a Mac it runs on MuJoCo: the editor doesn't look for Box3D there yet, as that is untested. The build runs the same checks on each.

## When the game updates

A game update replaces the game's files with the new originals, so an installed level is gone and the game plays
its own map again. Your levels in the editor are not affected.

- The editor notices the update and shows a red banner over the map. Building, installing and restoring are off
  until it is set up for the new version, so nothing old is put into the new game. You can keep editing and saving.
- When the game's files check out as Steam's own files for the new version, the banner has a button, **Set up for
  the new game version**. It backs up the new original files (the old backup is kept), checks them, reads the map
  again and reloads. If one of its checks fails, it stops and says which one and what to do.
- Otherwise the banner says what is wrong, usually that a level is still installed. Let Steam verify the game files
  (right-click the game, Properties, Installed Files, Verify integrity), then reload the page.
- If the editor opens its first start page instead (for example after you install a newer version of the editor),
  the page offers the same setup with one button, **Set up for the new game version**.
- Opening a level made for the previous version asks once whether to continue with it on the new version, or to
  make a copy. If the update changed something the level uses, the editor lists it and makes a copy, keeping the
  original as it was.
- Builds made before the update cannot be installed. Build the level again.

## Safety

- The editor works on your own copy of the game. Installing a level replaces two of the game's data files
  (`level2` and `sharedassets2.assets`), and only when you click Install and confirm.
- Before the first change, the editor keeps a verified backup of the original files, and it can restore them at any
  time. It never overwrites that backup.
- Install and restore refuse to run while the game is running.
- Back up your saves before you play a custom level, and start a new game after every install or restore.
- Use it at your own risk.

## Sharing levels

A level can be shared as a small `.scrapworld` file, usually a few hundred KB.

- **Export** (on the top bar) saves the level and downloads `<level>.scrapworld`. You can add your name as the
  author; it is remembered in this browser only.
- **Import** (on the top bar), or drop a `.scrapworld` file onto the editor window. You see a preview, the author,
  the notes and a few counts before you confirm. The level is added under a free name and opens; an existing level
  is never replaced.

A world file holds only the level's own changes and settings, never any game files. Whoever imports it needs their
own copy of the game, and builds and installs it as usual. The editor checks every imported file and refuses
anything that is not a well-formed world file. Even so, only open world files from people you trust. If the file
was made for a different version of the game, the import goes ahead with a warning, and the level may need
adjusting before it builds cleanly. A level that keeps nothing of the game's own map, such as one made from the
blank map, imports without that warning.

## Limits and quirks of custom levels

- **The scrap the build moves comes to rest as solid bodies** ([issue #23](https://github.com/andycop/scrapscrap-explorer/issues/23)).
  With the **Physics** setting on (the default), the pieces the build moves (poured scrap, scrap riding on a moved
  building, poured safes) are dropped as solid bodies of their own shape, then lowered onto what is under them. On a
  build of the seven-cranes example with the physics on Box3D, 29 of its 241,748 loose scrap pieces had more than 5 cm
  of air under them, measured on their meshes in 4 cm columns by `evidence/mesh_gaps.py` (on MuJoCo: 21;
  1.2.0: 3,898), and 1 more than 1 m (MuJoCo: 2; 1.2.0: 558). Within 30 m of the hilltop directly south of the base
  (x -13, z -110), where floating scrap was seen in the game with an earlier version, 3 had more than 5 cm (MuJoCo:
  1) and none more than 1 m (1.2.0: 195 and 38). None of its 20 safes stood off the ground (1.2.0: 3). This
  takes time: on a 32-thread processor that build takes 557 s with Box3D and 985 s with MuJoCo (1.2.0: 44 seconds).
  The build also lowers loose scrap it left in place near the pieces it moved or on them; all other loose scrap keeps
  the shipped map's placement, including any piece that has air under it there.
- **Objects on a slope are set into the ground** ([issue #46](https://github.com/andycop/scrapscrap-explorer/issues/46)).
  A safe, relic or puzzle terminal standing on the ground goes down until no part of its underside is above the
  ground: on a slope its downhill edge touches and its uphill side is set into the ground. How deep is the editor's
  own limit: a puzzle terminal no deeper than a third of its height, so that two thirds of it stay above the ground;
  a safe or relic no deeper than nine tenths, so that some of it stays above the ground. On ground steeper than
  that it stops at the limit, its downhill side stands clear of the ground, and the build warns, naming the object
  (click the warning to go to it). The build report's object rows say how deep each one is set in.
  With the **Physics** setting on, a safe the build moved then comes to rest as a solid body with the scrap, so on
  a slope it can tip over or slide instead of standing set in.
- **A single tipped piece is sunk into the ground.** A loose piece lying on its own on bare ground, tipped, would
  touch the ground at one corner or edge and stand clear of it elsewhere. The build sinks such a piece until no part
  of its underside is above the ground, but no deeper than half its height as it lies: that limit is the
  editor's choice, so that at least half of the piece stays visible. A piece tipped far stops at the limit with air under its
  high side (the build's stats count them under "single_pieces"). Pieces in a heap, against a building or object,
  or with a piece resting on them are not sunk. Round pieces (a wheel rim, a barrel) are rested by their box, so a
  round piece lying tipped on bare ground can show about 0.1 m of air under one side.
  With the **Physics** setting on, the pieces the build moved come to rest as solid bodies after that, so a tipped
  piece lies down on the ground instead.
- **Rebuilding an older level changes its scrap.** A level made with an earlier version of the editor and built
  again with this one has the scrap the build moves brought to rest by the physics: heaps come out lower and wider
  than before, stacks topple, and some pieces slide down slopes.
- **Only cranes can be added.** Buildings, puzzle terminals, relics and safes can be moved, turned or put away (left
  out of the level), but never added. A level can hold any amount of loose scrap, less or more than the original map.
- **Added cranes work in game** like the shipped ones: they unlock, automate, and pass scrap from crane to crane all
  the way to the base when one crane's drop-off pad lies within the next one's reach. A crane price other than the
  default (7 power cells, 1 RAM) has not been tried in game yet.
- **Foundations.** With the Original foundation, moved buildings hold in game. With the Flat pad foundation, panel
  buildings collapse in game; the Fitted foundation is experimental. A new level starts with the Improved
  foundation, the editor's own choice.
- **Crane heads pass through terrain.** A crane carries its load in a straight line at a fixed height, and the hook
  goes straight through any hill in the way. The editor warns where a hill reaches the load.
- **Crane numbers in the editor are estimates.** The crane table in the build report has the final ones.
- **Only the central part of the world is editable** (600 x 600 m). The base can be moved on it, and raised or
  lowered, but not turned.
- **Build a level on the machine you install it on.** A build belongs to the game version and the computer it was
  made for; shared levels travel as world files and are built again.
- Levels cannot be renamed or deleted from within the editor yet. Use Save as, or delete the level's folder in
  `levels/` while the editor is not running.

## Reporting a problem

Open an issue on this project's GitHub page. Please include:

- what you did and what happened, with a screenshot if it helps;
- the technical detail the editor shows in its message window, if there is one, and the last lines of the
  editor's terminal;
- your system (Windows, Linux or macOS) and the game version, shown in the Install window;
- if it is about a level, its world file (Export on the top bar).

## Contributing and running the tests

[CONTRIBUTING.md](CONTRIBUTING.md) says how changes reach this repository, how to run and build the editor from
source, and how to report a security problem ([SECURITY.md](SECURITY.md)).

For contributors: `python -I editor/tests/run.py --tier fast -j 4` runs the tests that need no game files; the
full parallel run and how to choose `-j` by memory are in [docs/testing.md](docs/testing.md).

## Licence

GPL-3.0-or-later. See [LICENSE](LICENSE).

## Disclaimer

This is an unofficial fan project, published with the permission of the game's developers but not affiliated with
or endorsed by them or the publisher of SCRAPSCRAP. It contains no game assets: it works with the files of your own
installed copy, on your computer.
