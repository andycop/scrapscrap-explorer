# Browser checks of the editor page

The editor's page driven in a headless browser: the checks written while the editor's look was refreshed (tasks 2 to
13 of that work) and the checks of the 1.5 merge (t15: the Export window's world format 3 line, export and import of
a painted physics area, the Import window's Physics area row, and the Share window against an address nothing
answers and against the tests' fake site). One run ends with one line, `SUITE: N of M checks passed`.

This tier is opt-in. It is not part of the fast, build or all tiers and does not run in CI, and the editor does not
depend on anything it needs.

## What it needs

- Node 18 or newer.
- `playwright-core`, for example `npm install --no-save playwright-core` in this folder, or set
  `SCRAPEDIT_PLAYWRIGHT` to a folder whose `node_modules` has it.
- A headless Chromium: `npx playwright-core install chromium-headless-shell`, or set `SCRAPEDIT_CHROMIUM` to its
  executable. Only headless: the runner never opens a window.
- A stand-in game folder, never the real game: a folder with `game/SCRAPSCRAP/scrapscrap_Data` in which `level2` and
  `sharedassets2.assets` are copies (the rest may be links to the real game's files) and `pristine/` with copies of
  the two original files. The runner refuses a `level2` that is a link. Install and restore requests are refused in
  every section anyway; the only builds are of copies of the four-piles example, into the run folder.
- The editor's base data for the stand-in's game version: `--base-cache DIR` or `SCRAPEDIT_BASE_CACHE`, a folder
  holding `base-<build>` (`editor/data` of an editor that has done its first start). The run's editor does not do a
  first start of its own.
- The project's Python environment (`.venv` in the checkout, or `SUITE_PY`, for example in a git worktree).
- The comparison sections (t2, t5, t6, t8, t9, t47) start the editor of an earlier commit of the refresh branch
  beside this one (`git archive`), so they need that branch's history. Leave them out with `--only` where it is not
  there.

## Running it

From the project root:

```
SCRAPEDIT_STANDIN=/path/to/standin SCRAPEDIT_BASE_CACHE=editor/data python -I editor/tests/run.py --tier browser
node editor/tests/browser/run.mjs --standin DIR --base-cache editor/data   # the same, directly
node editor/tests/browser/run.mjs --standin DIR --only t15,t13            # some sections
node editor/tests/browser/run.mjs --standin DIR --shots                   # also the screenshots
```

Options: `--port` (default 8792; the next port is used too, and 8765 and 8767 are refused), `--tmp` (the run folder,
wiped at each run; default `scrapedit-browser-tests` in the system's temporary folder), `--out` (results and
screenshots; default `out/browser-tests`). A full run takes about 40 minutes.

The runner starts this checkout's editor with its own config, its own per-user folders (HOME, XDG_*, APPDATA) and its
own copy of the example levels, all in the run folder, starts one headless browser and runs the sections one after
another against it. The Share checks (t15) run a second editor on the next port, paired with an address nothing
answers and then with the tests' fake site (`editor/tests/fakesite.py`); nothing ever goes to the real site, and Share
is never pressed.

The `nomove` section holds the rule that no status readout moves a control: the rectangles of the top bar's buttons
and of the items of its three menus are the same to the pixel with the level saved, changed, undone, being saved and
refused by a save, and with more or fewer problems counted, at 1920, 1366 and 900 wide and with a short and a long
name.

The `fb102` section holds the top bar's Import and Export (buttons of the bar, in no menu, each opening its window; a
glyph with its words as the name at 900 wide; nothing off the bar, cut or overlapping at 1920, 1366 and 900 wide), the
SITE menu's first item in an editor that is paired and one that is not, and the pairing window's code: still selected
after 5 seconds of the countdown, Copy puts it on the clipboard (the run's browser is allowed the clipboard for the
second editor's address only) and "Copied" moves nothing, the older copy command where the browser's clipboard is not
there, and a failed copy said inside the window. Its pairing runs on a second editor on the next port against the
tests' fake site, which gives a code and never allows it; nothing goes to the real site.

The `physnote` section holds how a build without physics is shown: the Build window's line before the build, whose
How to fix this moves nothing in the window when it opens, the report's "Built without physics", and the first
set-up page's screen for a cause the user can fix. The run's editor has its engines, so the section answers the
page's requests itself (the physics check, the build and the set-up's state), with the real texts taken from
`tools/physics_check.py`; no build runs. With `--shots` it also writes its screenshots at 1920 and 1366 wide.

The `p3d` section holds the 3D preview: the one 2D / 3D button at the map's bottom right (a click anywhere on it flips the
view, it names the view the click goes to, clear of the drag-to-remove bin for every object, nothing of it on the top
bar), that switching moves no control, the button included, at 1920, 1366 and 900 wide, that 3D opens on what was at
the middle of the map or on the selected object and the map comes back centred on what the view looked at, that W, A,
S, D and the arrow keys never change the height while the wheel does, that the level's state is the same after a
storm of clicks, drags and editing keys in 3D, that Ctrl+S still saves there, the opening times, and the words shown
where the window cannot draw WebGL (a second page whose WebGL is taken away). It also holds the side column in 3D:
the view's panel in the place of the map's tabs (heading, small map, readout, switches, controls) with nothing
written over the view, the column back exactly as it was (tab, scroll, open help), the ? never showing the map's
hints in 3D, the switches doing what their keys do, the small map north up and not a control, and the panel at 900
wide; that everything which only works on the map is switched off in 3D (greyed or covered, never clicked, never a
Tab stop, no key) and back as it was, with the same rectangles before, during and after, while the menus, Save,
Import, Export and Build stay live; and that buildings near the camera are drawn from their own pieces, read once
from `/api/base/pieces.bin`, each piece inside its building's footprint, with the bytes and frame times printed
(`PIECES`). Its saves are answered by the section itself and never reach the run's editor. It needs a headless
browser that can draw WebGL in software, as the headless Chromium does.

The `restoffer` section holds the offer to switch a level on the foundation "original" to "rest": who is asked, the
one-click switch and its undo, the remembered "Keep as it is", an error staying in the bar, no bar while a build runs,
and every control's rectangle the same before, with and after the bar. With `--shots` it writes `prompt-1366.png` and
`after-switch-1366.png`.

The `startgame` section holds the next steps shown once a level is in the game, at the end of each route that puts
one there (the first-start page's Try a level now, the player page's PLAY and its page of the level in the game, the
editor's Install window): the line, the two steps, the Start SCRAPSCRAP button as the one primary button, that nothing
is asked to start before a click, that a click sends one POST with an empty object to `/api/game/start`, every answer
said in the block's own line, and that no control moves whatever that line says. The install and the start request
are answered by the section itself and never reach the run's editor, which also runs with `SCRAPEDIT_NO_GAME_START`;
nothing is installed and the game is never started.

The `nav` section holds the navigation that is pinned in place and EDIT THIS LEVEL on a level's page: the PLAY | EDIT
switch at the same pixels in the editor and on every screen of the player page (menu, list, level, options, a level
the site no longer has, getting a level ready, done, a stopped install) at 1920, 1366 and 900 wide, with the same look
and the page you are on marked; BACK at the same pixels on each of those screens, its place kept on the menu, and no
BACK or HOME among any screen's own buttons; that nothing on the editor's top bar is off the bar, cut or overlapping
at those widths; that the switch saves unsaved changes first and stays when the save fails, comes back to the level
and to the player screen that were open, is greyed and inert with BACK while a build or install runs, and stays live
in the 3D preview; and that PLAY and EDIT THIS LEVEL are at the same pixels in every status of a level at 1366 and 900
wide, with EDIT THIS LEVEL on a site level fetching it first and saying a failed download, a level gone from the site,
a site that needs a newer editor and a refused file in its own line. The build, the install, the site and the edit
copy are answered by the section itself.

The `cancel` section holds Cancel build (#103) as the pages show it: in the Build window, Cancel build in the same
place to the pixel from the moment the window opens, with the window the same size, as the level is saved, the step
changes (to two lines too) and the time left counts, and when it is pressed; one request to the server for that level
and no question; Cancelling the build, then Build cancelled in the same window with Close only; pressed while the
level is saved, no build started; a build that had finished first, its report with a line that says so and no install;
Tab and Shift+Tab from the open Build window reaching Cancel build and More detail and never leaving the window; a
cancel the server does not take, and a cancelled build whose work folder or kept files could not be tidied up, said
inside the window with nothing moving. On the player page, CANCEL
in a fixed place on the wait screen, the cancelled screen, TRY AGAIN after a reload building the level again, the
screen for a build that had finished first, and a build cancelled after a reload said as cancelled although the level
already had an up-to-date build; on the first set-up page, its Cancel and the cancelled screen. As in
`physnote`, the section answers the build, progress, cancel and install status requests itself, so no build runs, and
the wait screens are reached as a reload finds a build running: PLAY and Try a level now are never pressed.

The `ring` section holds the Tab ring of the editor's windows: in each window it opens (New level, Open level, Save
as, Clear the map, Export world, Install into the game, Share, The level site, the Build window on the map and in the
3D preview, a build report, a build that did not finish) every stop of the ring can take the focus and is in sight,
and Tab and Shift+Tab stop at every control of the window in order, come round again and never leave it; and on a
made-up window, that the ring leaves out what is hidden with its room kept, not shown, inert, disabled, with tabindex
-1 or without size. Every step has to be the window's own: the check reads that the browser's step was refused for
each Tab, and tries the ring again with keys made up in the page, which no browser acts on, so it holds in a browser
whose own Tab passes over buttons and links (WebKit on a Mac) though the run's browser is Chromium. It also holds
that each stop reached is marked and shown, that Tab from a control that is no stop goes to the nearest stop, and
that fields, a list and radio buttons are left by Tab for the next stop. The build and the site's changing routes
are answered by the section itself.

The `waitline` section holds the Build window's line for a long wait (#115): nothing for the first minute of a
server that does not answer, then the line with for how long and what Stop waiting does; the line gone within two
seconds of the server answering again; a build the server knows is running but that has reported nothing for a
minute said as a long step, with Stop waiting not offered (hidden, disabled, no stop for Tab); ten minutes without a
report; a build far past its estimate; a save of over a minute; Stop waiting pressed. The window, Cancel build, More
detail and the line stay at the same pixels throughout. The section answers the build, its progress and the save
itself and moves the page's clock on by the minute, so it takes seconds and no build runs.

The `saved` section holds "Saved" and "Unsaved changes" on the top bar (#116, #100): the large example opened and
left alone for 35 seconds, reloaded, and the small example after a build's report is closed, stay "Saved" with
nothing sent and the level's files the same to the byte; a real change shows at once, with what changed in the
tooltip; undo back to the level as saved reads "Saved" and redo "Unsaved changes"; the autosave still saves; a save
that fails and an undo during a save leave the level unsaved. It also holds Save as and the level's `source.json`
(its link to a level on the site; a made-up one, and no site is asked): the copy keeps it, also over a level that
exists, and the level it was made from stays as it was saved. Its saves go to the run's own copy of the levels; the
build's answers are made by the section.

The `verline` section holds the version line (`static/js/versionline.js`): on the player page's menu and in its
OPTIONS, the words and the link's address in every state the editor's server can give, at 1920, 1366 and 900 wide
(900 x 600, the least size of the app's window), the line whole and in sight in a place of its own, and BACK, the
PLAY | EDIT switch, the menu's items and the options' rows at the same pixels in every state; a check at start that
is still asking when the page loads, its answer shown in place without a reload, and the page asking the editor's
server six more times at most and then no more (the page's clock is moved on); in the editor, the top bar's buttons
at the same pixels in every state, the dot on SITE and the line as the SITE menu's first item only when a newer
editor exists, and the site window's line with the same words. The section makes the states up itself (the run's
editor's status with its version line replaced); no site is asked.

The `pourhold` section holds the brushes that act while the button is held: the Scrap pourer held still pours Rate
pieces for every second held, also with the page's frames held back to five a second and past what the ground under
the brush takes under the height cap; the panel's count follows while the button is down and no control moves; the
map is drawn at most once a frame; a quick click pours 1/60 s worth; no loop runs after release, Escape, the window
losing focus or being hidden, a tool change or the 3D preview opening, nor while the pointer is off the map; every
press is one undo step; a pour past the map's own pieces goes on without a message; ground full all round is said
once. It also holds Erase held still, Sculpt (Raise) held still and ended by Escape and by a tool change, and the
Physics brush painting nothing more while held still. It counts the animation frames the page asks for. Nothing is
saved.

The `cuts` section holds the rule for closed lists (selects, `static/js/listtitle.js`): where a list's closed box cuts
its chosen entry short, the list's tooltip gives that entry in full. At 1920, 1366, 1280x752 and 900 wide it opens
every tool's panel and side tab, the details of one object of each kind and of the base, the Layers drawer, the
windows New level, Open, Save as, Export, Install, Site and Share, and the player page's menu, list of levels and
OPTIONS, and in each chooses every entry of every list in turn, measuring the entry in the list's own font against
its closed box (`lib.mjs` `listsTitled`, also used by `restoffer` and `t47`). It prints a table of the lists with
their worst case, and lists as INFO the text that a box clips (an ellipsis or a hidden overflow) in each view.

The `dropid` section holds what a drop on the map does with the object id it carries: an unplaced crane dropped
under the Unplaced list's drag type is placed, and a drop whose id is a name every object inherits (`__proto__`,
`constructor`, `toString`, `hasOwnProperty`) or that the base does not know places nothing and leaves the level's
objects and `Object.prototype` as they were. Nothing is saved.

`pictures.mjs` is not a check: it takes the manual's and the README's pictures (`docs/img`) again, with the same
stand-in game folder, base data, Playwright and headless browser as the checks, on its own port (8796). See "The
manual's pictures" in `docs/testing.md`.

`dropped.txt` lists earlier checks the runner does not run and why, and the checks changed to follow the page.
