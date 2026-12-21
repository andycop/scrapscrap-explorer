# SCRAPSCRAP Explorer manual

This manual describes the level editor as it is now. It follows the order in which you usually make a level:
look around, shape the ground, place things, pour the scrap, check, build, install and play.

For installation and the first start, see the [README](../README.md).

## Contents

- [The player page](#the-player-page)
- [The screen](#the-screen)
- [Navigation and shortcuts](#navigation-and-shortcuts)
- [Levels: new, open, save, undo](#levels-new-open-save-undo)
- [The map](#the-map)
- [3D preview](#3d-preview)
- [Landscape generator](#landscape-generator)
- [Sculpt](#sculpt)
- [Roads](#roads)
- [Starting from a blank map](#starting-from-a-blank-map)
- [Selecting and moving objects](#selecting-and-moving-objects)
- [Moving the base](#moving-the-base)
- [Buildings and foundations](#buildings-and-foundations)
- [Puzzle terminals and relics](#puzzle-terminals-and-relics)
- [Cranes](#cranes)
- [Safes](#safes)
- [Scrap pourer](#scrap-pourer)
- [Physics brush](#physics-brush)
- [Measure](#measure)
- [Validation](#validation)
- [Level settings](#level-settings)
- [Build](#build)
- [Install and restore](#install-and-restore)
- [Sharing levels](#sharing-levels)
- [The site window](#the-site-window)
- [Opening a level from the site](#opening-a-level-from-the-site)
- [Sharing a level on the site](#sharing-a-level-on-the-site)
- [Cliffs](#cliffs)
- [Limits and quirks of custom levels](#limits-and-quirks-of-custom-levels)
- [The Mac app](#the-mac-app)
- [Where the editor keeps its files](#where-the-editor-keeps-its-files)
- [Troubleshooting](#troubleshooting)

## The player page

The editor's own address (`http://127.0.0.1:8765/` unless you chose another port) opens the **player page** once the
editor is set up: a simple start page for playing levels, made to look like a game menu. The editor itself is at
`/editor` (for example `http://127.0.0.1:8765/editor`). `/play` always opens the player page.

**Going between the two: the PLAY | EDIT switch.** Both pages have the same switch at the right end of their top bar,
at the same place and with the same look: two halves, **PLAY** and **EDIT**, with the page you are on marked. Click the
other half to go there. From the editor, unsaved changes are saved first (as when you open another level); if that
save fails the editor says why and stays, with your changes. The editor reopens the level you had open, and the
player page comes back to the screen it showed (the list, a level or the options). While a level is being built, or
an install or restore runs, the other half is greyed and does nothing; hover over it for the reason. The switch needs
no browser Back button or address bar, so it works the same in the app's own window. **MAKE A LEVEL** on the player
page's menu opens the editor too.

**BACK.** The player page's top bar has **BACK** at its left end, at the same place on every screen: it goes one
screen up (from a level to the list, from the list or the options to the menu, from a finished or stopped PLAY to
the level). The menu has nowhere to go back to, so its place stays empty there. **Esc** does the same. While a level
is made ready, BACK is greyed and does nothing, like the switch. The buttons in a screen's own rows (OPEN, PLAY, EDIT
THIS LEVEL, TRY AGAIN and so on) only do things; none of them is a way back. Links into the editor from the level site
(`/site/open`) open the editor as before.

![The player page's list of levels, showing the levels on this PC](img/play-levels.webp)

- **PLAY A LEVEL** lists the levels in two parts. **ON THIS PC**: the levels in your levels folder and the shipped
  examples you have not imported yet, each with its picture and a status: IN THE GAME NOW, READY TO PLAY (a build made
  from the level as it is saved) or NOT BUILT YET. **FROM THE SITE**: the levels the level site lists, newest first,
  with their maker and picture, and **MORE** for the next ones. A site level shows ON THE SITE, or the status of the
  same version when it is already on this PC (matched by its content, so it never needs a second download), or NEWER
  ON THE SITE when you have an earlier version of it. The filters show all levels, only the site's, only this PC's, or
  only those ready to play. **See the site in your browser** opens the level site. The first time after the editor
  starts, finding out what is in the game can take a few seconds: the menu and the list's page show at once with
  "Checking what is in the game..." where the answer goes.
- The site's part is asked for only when you open the list, never at start, and never with your pairing: the editor
  asks the site in the editor's settings (`site_url`) for its public list and the pictures, one picture at a time as
  rows come into view, and keeps the list for 30 seconds and the pictures on disk (in the same per-user folder as the
  pairing, at most 400 pictures). When the site cannot be reached, is older than this editor expects, asks the editor
  to slow down, or says this editor is too old (with a link to the newer editor), the site's part says so in plain
  words, with TRY AGAIN where that helps; the levels on this PC always work.
- A site level's page shows its picture, maker, when it was shared, its file size and a link to its page on the site.
  When it was made for another game build than the one on this PC, the page says so; PLAY still gets it, as Open from
  link does. A level in a format this editor does not read has no PLAY. **PLAY** gets the level from the site with the
  same checks as Open from link (its size, its SHA-256, the editor's full check of the file and its content hash),
  imports it as a level fetched for playing with where it came from (`source.json`), then builds it and puts it in the
  game. If something goes wrong (the download, a file that does not match, a file the checks refuse, a full disk), the
  page says what in plain words, with TRY AGAIN, and nothing is written. **EDIT THIS LEVEL** opens your own copy, which
  keeps where it came from for Share.
- A level's page has **PLAY** and **EDIT THIS LEVEL** first, at the same place whatever the level's status, then what
  PLAY will do and the level's facts: its scrap pieces, when it was built and the size of its build. A level that is in the game has no PLAY
  (its place stays empty) and shows the next steps instead. **EDIT THIS LEVEL** opens the level in the editor; the
  line under the buttons says first what it will do, then how it goes. Your own level opens as it is. A level the
  player page fetched (a shipped example or a level from the site) is copied first under a free name, so the listed
  one stays as its maker made it; each click makes a new copy (-2, -3 and so on). A level from the site that is not on
  this PC yet is downloaded first, with the same checks as PLAY, and nothing is built or put in the game; a shipped
  example is imported first. If the download fails, the level is gone from the site, the site needs a newer editor or
  the editor refuses the file, the line says so and the page stays: press EDIT THIS LEVEL again where that can help. A
  level in a format this editor does not read has neither button. **PLAY** builds the
  level if it has no up-to-date build, then puts it in the game, on one screen with one progress line (the editor's
  own build steps and messages are under More detail). The line moves on with the build's steps in their order and never
  goes back; it shows a time left only when the estimate comes from the level's last build or from the scrap the build
  moves, and says "less than a minute" only once the scrap is poured (the time left is counted as the Build window
  counts it, so a small rise does not show). The text above PLAY says first what will happen, and how long
  the last build of that level took on this PC when the editor knows it. If the game is running, it stops before the
  install: close the game and press TRY AGAIN (the level is not built again). A reload picks a running build or
  install up again.
- While the level is being built, **CANCEL** stops the build, with no question: building it again brings back all a
  build had done. The screen then says the build was cancelled, with **TRY AGAIN**, and **BACK** goes to the level
  again: nothing in the game was changed, and the level's last build is as it was. If the build had finished just
  before CANCEL could stop it, the level is not put in the game; the screen says so, and TRY AGAIN puts it in. After a
  reload the page asks the editor how the build ended, so a cancelled build is said as cancelled also when the level
  already had an up-to-date build. If the editor could not remove the cancelled build's work folder, the screen says
  so and where it is. CANCEL
  keeps its place on the screen from the start, so it does not move while the build goes on. "Try a level now" on the
  first-start page has the same **Cancel**.
- When the level is in the game, the page shows the next steps: a line that the level is now in SCRAPSCRAP in place of the game's own map, then 1. Start the game, with the button **Start SCRAPSCRAP** beside it, and 2. In the game, start a new game; under them it offers **TRY MORE LEVELS** and **EDIT THIS
  LEVEL**. **Start SCRAPSCRAP** asks Steam to start the game on this computer, and only when you click it: the editor hands Steam's own address for the game to the system (Windows, macOS or Linux), and the line under the steps says what came of it: "Asked Steam to start the game.", that the game is already running (go to its window and start a new game there), or that Steam was not found or the start failed, in which case start SCRAPSCRAP from Steam yourself. The button and everything under it stay where they are whatever that line says. The page of a level that is in the game shows the same steps and button.
  Edit this level does what it does on the level's page.
- **OPTIONS** shows where the game is and what is in it, puts the original game back (the same as **Restore
  original** in the editor) and shows the editor's version, with the version line under it.
- **The version line** is the quiet line at the foot of the menu, and again in OPTIONS: which editor this is and what
  the check for a new version found, for example "Editor 1.5.0: up to date." When a newer editor exists it says so,
  with the link **Get it from the site**. It has a place of its own that is kept whatever it says, so nothing on the
  screen moves when its words come or change. [The Site window](#the-site-window) lists everything it can say.
- **QUIT** is shown only in the app's own window (the Windows app and the Mac app). While a level is being built it
  asks nothing: the build is cancelled, as CANCEL does, and the app closes once it has stopped (closing the window does
  the same). From that moment the app starts no new build, so TRY AGAIN pressed while it closes builds nothing.

![A level's page on the player page, with PLAY and EDIT THIS LEVEL](img/play-level.webp)

**Builds of levels fetched for playing (the editor's disk rule).** A build is a full copy of the game's big map file,
about 1 GB. Levels the player page imported for playing (shipped examples and levels from the site) are marked
as such in their folder (`player.json`). Each time the player page starts a build, the editor removes the builds of
such levels beyond the 3 played last. It never removes the build of the level in the game, of the level being played,
of any level you made, imported in the editor or changed and saved in the editor (saving a fetched level makes it
yours for good), and it removes nothing while a build, an install or a restore runs. Only the `build` folder goes: the
level stays in the list as NOT BUILT YET and is built again when you play it. This is the editor's own choice to
save disk space, not something the game asks for.

**Starting in the editor.** To make `/` open the editor instead (for a maker who mostly edits), add
`"start_page": "editor"` to `config.json`. The editor never writes this setting itself. `/play` still opens the player
page.

## The screen

![The editor window](img/overview.webp)

The window has five parts.

**Top bar.** At the left, the open level's name (after "/ LEVEL:"). Then:

- **Level**, a menu: New level, Open, Save as, Clear map (and Undo clear after a clear).
- **Save** (Ctrl+S).
- **Import** and **Export**, for world files (see [Sharing levels](#sharing-levels)). In a window 1100 pixels wide or
  less they show as two icons, an arrow into a tray and an arrow out of one; hover over one for its name.
- **Site**, a menu: Pair to the level site (it reads The level site once the editor is paired) and Share this level.
- Undo and Redo (the two arrow icons) and **Fit**.
- "Saved" (hover over it for the time) or "Unsaved changes" (hover over it for what last changed the level). Undo
  and redo that bring the level back to what was saved read "Saved" again. It comes last so that no button moves
  when it changes.

On the right:

- the problem count of [Validation](#validation), for example "2 errors · 7 notes" or "No problems", with a dot in
  the colour of the worst. Click it to open Validation. In a window 1100 pixels wide or less, a count of more than
  one kind shows its numbers only, in their colours, for example "2 · 7"; hover over it for the words.
- **Game**, a menu. Its dot shows what is installed in the game right now, and its first line says it in words, for
  example "Game: original files", with ", running" while the game runs; click that line or **Install or restore
  original** to open the install window.
- **Build**: saves the level and builds the game files.
- the **PLAY | EDIT** switch, at the very end, with EDIT marked: **PLAY** goes to the [player page](#the-player-page)
  (see there). It stays in use in the 3D preview.

In a window 1500 pixels wide or less the bar makes room for the switch: the tag at the left shows only its slash and
the save state shows its first word ("Saved" or "Unsaved"; hover over it for the rest). At 1000 pixels or less Build
is set tighter too.

Every button and menu item says more when you hover over it.

**Tool palette (left).** One button per tool, with its shortcut key in the corner. From top to bottom:

| Group | Tool | Key |
|---|---|---|
| Selection | Select / move / rotate (all objects) | V |
| Object palettes | Buildings | 1 |
| | Puzzle terminals | 2 |
| | Relics | 3 |
| | Cranes | 4 |
| | Safes | 5 |
| Ground and scrap | Landscape generator | T |
| | Sculpt | B |
| | Road spline | R |
| | Scrap pourer | P |
| | Physics brush | H |
| Checks | Measure | M |
| | Validation | K |
| | Level settings | , (comma) |

The object palettes are the select tool limited to one kind of object. Choosing one (or its key, 1 to 5) also opens
the [Objects list](#the-objects-list) showing only that kind, so you can find one by name: click a row to select it
and centre the map on it.

**Map (centre).** The level seen from above. The scale is shown at the right of the status bar.

<a id="layers"></a>**Layers.** The **LAYERS** button at the top right of the map (or the L key) opens the layer list over the
map's right edge, under three headings: Ground, Checks and On the map. Each row switches a layer on or off; hover over
a row (or move to it with Tab) to show its opacity slider. The list stays open while you work on the map, so you can
switch a layer and look again; close it with the button, L or Esc. It stays open or closed for the rest of the
session.

**Side panel (right).** Two tabs at its top. The first is named after the active tool, or after the selected object's
kind, and shows that tool's options or the object's details. **Objects** (key O) is the
[Objects list](#the-objects-list). The panels show little standing text: a panel's **?** beside the tabs opens its
help (the keys and what the controls do), and figures that are seldom needed sit in a closed **Details** section at
the end of the panel; a Details heading can show a short figure while closed. Details stays open or closed as you left
it while you work, and one setting serves every selected object, so opening it for one keeps it open for the next.
Warnings and failing checks always show in full.

**Status bar (bottom).**

![The status bar](img/statusbar.png)

At the left, the keys and mouse actions of the current tool, for example "Drag move, Q / E rotate 15° (Shift 1°),
Arrows nudge 1 m (Shift 10 m), Esc deselect" for a selected object. They change with the tool and with what is selected
or armed. The map's own (pan, zoom, Fit) follow, dimmer. When the bar is too narrow, the last ones give way and
"+N more" says how many; hover over the line to see them all.

At the right, dim: the cursor readout (under the mouse: x and z in metres, ground height h, slope in degrees, estimated
scrap pile height and pieces in that 1 m cell, the last two only where there is scrap) and the map's scale in pixels per
metre (metres per pixel when zoomed far out).

What the level holds and what buying everything costs are in [Level settings](#level-settings), Economy. The problem
count is on the top bar, before the Game menu.

## Navigation and shortcuts

| Action | How |
|---|---|
| Zoom | Mouse wheel, centred on the cursor |
| Pan | Drag with the right or middle mouse button, or hold Space and drag. With the select tools, dragging empty ground also pans. |
| Fit the whole map | F, or Fit on the top bar |
| Undo, redo | Ctrl+Z, Ctrl+Shift+Z or Ctrl+Y |
| Save | Ctrl+S |
| Deselect | Esc (it closes an open picker first; with nothing selected, it closes the Layers list) |
| Choose a tool | The keys in the palette table above |
| Layers list | L |
| Objects list | O |
| An object's menu | Right-click it, or the ContextMenu key or Shift+F10 for the selected object |

The status bar lists the keys of the tool in use as you work, and each panel's **?** its own. Keys do nothing while you
type in a text or number field.

## Levels: new, open, save, undo

New level, Open, Save as, Clear map and Undo clear are in the **Level** menu; Save is beside it.

- **New level** asks for a name and how to start:
  - **The game's map**: the shipped map, with every object where the game has it and the original scrap. The
    ground is the original too, except under the cranes: the editor sets each crane on a flat pad made from the
    ground under it, because a new level starts with the Improved foundation. That is the editor's own choice.
    Choose Original foundation in Level settings to build the map as shipped (see
    [Buildings and foundations](#buildings-and-foundations)).
  - **Blank map**: plain ground with nothing placed and no scrap poured. Every object waits in the Unplaced list,
    see [Starting from a blank map](#starting-from-a-blank-map).

  When there are no levels yet, the editor offers the same choice on opening, or to import a world file.
- **Clear map** turns the open level into a blank map: plain flat ground at the height of the base (blending back
  into the hills at the map's edge), no sculpting and no roads, every building, crane, puzzle terminal, relic and
  safe put away in the Unplaced list (each keeps its place), added cranes deleted, no scrap poured (all 241,737 loose
  pieces wait to be poured), no [physics area](#physics-brush) painted and every cliff removed. Notes and level settings stay. It saves pending
  changes first and asks before it clears.
- **Undo clear** appears next to Clear map after a clear and puts the level back as it was before the clear,
  replacing any changes made since. It works until you clear that level again, also after closing the editor. Ctrl+Z
  cannot undo a clear.
- **Open** lists your levels with their notes and when they were last saved, and under them the example levels
  that come with the editor (Examples), each with an Open button.
- **Save** (Ctrl+S) saves the open level. **Save as** saves it under a new name and continues with the copy. The
  old level stays as it was saved. The copy keeps the level's link to the level site, if it has one (see
  [Sharing a level on the site](#sharing-a-level-on-the-site)).
- Level names may use letters, digits, `-` and `_`, up to 64 characters, and start with a letter or digit.
  The editor does not give a level one of the names Windows keeps for devices (`CON`, `PRN`, `AUX`, `NUL`, `COM0` to
  `COM9`, `LPT0` to `LPT9`, in any case) on any system, so that a levels folder can be moved between systems. A level
  already saved under such a name still opens; copy it to another name.
- **Autosave.** The editor saves every 15 seconds when there are unsaved changes (not while you are dragging). It
  also saves before a build and before it opens another level. The browser asks before you close the tab with
  unsaved changes.
- **Undo** keeps the last 200 steps. Every edit is one step: a whole brush stroke, a whole drag. The undo list is
  cleared when you open another level, and it is not saved.

Levels live in the `levels` folder, one folder per level. The editor cannot delete or rename levels yet; delete or
rename the folder while the editor is not running.

## The map

The editor edits the central part of the world: 600 x 600 m, in 1 m steps.

The **base** is the green circle near the middle (it can be moved, see [Moving the base](#moving-the-base)). Cranes
keep out of its 20 m circle; other objects may stand in it (Validation adds a note). The ground of the base plateau
is always the base's own, whatever you do to the terrain: fully up to 26 m from the centre, blending into your
ground over the next 18 m (out to 44 m). The width of that blend is the base's **Feather**, which you can change
(see [Moving the base](#moving-the-base)).

The **player spawn** is the green arrow in the base. In a new game the player appears there facing up on the map.

![Base and player spawn](img/spawn.webp)

Where the ground tools overlap, roads win over sculpting, building pads win over roads, and the base plateau wins
over sculpting, roads and pads. So a road cannot cut through a building pad, and sculpting cannot change the base
plateau. A moved building inside the plateau and its blend (44 m from the base centre with the Feather of 18 m, or
26 m plus the Feather you set) brings ground that reaches past its outline and reshapes the plateau's edge;
Validation adds a note when one is closer. With the Improved foundation the order is different near the
base: pads are made on the ground with the base's blend in it and stay level there, and only the plateau itself
(26 m) wins over them (see [Buildings and foundations](#buildings-and-foundations)).

## 3D preview

A preview: a first version, to look at a level from the ground and from the air. It is the editor's own picture of
the editor's own ground data, in flat facets and height bands, with boxes for what is placed. It is not a picture of
how the game draws anything.

![The 3D preview of the seven-cranes example, seen from the air, with the view's panel](img/preview3d.webp)

One button sits over the map's bottom right corner, just above where the put-away bin shows while you drag an object.
It names the view a click takes you to: it says **3D** while the map shows, and a click (or the D key) puts the view
in the map's place; then it says **2D**, and a click (or Esc) brings the map back. Click anywhere on it. It stays the
same size in the same place, and nothing else on the screen moves.

Your place is kept. 3D opens close in on what was at the middle of the map, or on the selected object or base if
there is one, seen from the south with north ahead as on the map (from higher up, or from another side, where a hill
is in the way). Going back centres the map, zoomed in, on what the view was looking at.

It is for looking only. Nothing can be selected, moved or changed in the view, and a click does nothing.

While 3D shows, the side column shows the view's own panel in the place of the tool's panel and the Objects list.
They are back exactly as you left them when the map is back: the same tab, the same scroll, the same sections open.
From the top, the panel holds:

- **A small map** of the whole level, north up. The teal dot is the camera and the wedge is where it looks; the pale
  arrow marked W shows where W takes you, the short bar marked D where D does. It is a picture, not a control: a
  click on it does nothing.
- **A readout**: the camera's position, its height above the ground, the way it looks and its speed. If an object
  was selected when the view opened, its name is on the first line; it is the one outlined in white.
- **View**: four buttons, each with its key. Scrap piles (1), Riding scrap (X) and W = north (M) show whether they
  are on; Reset view (R) goes back to the view as it opened. A line under them says what a switch has just done.
- **Controls**: the keys and mouse moves of the table below.

Everything on the page that only works on the map is switched off while 3D shows, and comes back as it was: the
tool palette, Undo, Redo, Fit, the problem count and the side column's ? are greyed and cannot be clicked or reached
with Tab; the Layers button and the footer's hints are out of sight. The editor's own shortcuts (tools, undo,
moving the selection, Layers) do not run. The Level, Site and Game menus, Save (and Ctrl+S), Import, Export and
Build still work, and the view follows a change they make to the level. In a narrow or short window the panel
scrolls; the small map and the buttons stay at its top.

| Action | How |
|---|---|
| Look around | Drag. Turning changes the view only. |
| Move | W A S D or the arrow keys: W goes where you look. Moving is level: it never changes your height, however steeply you look up or down. |
| Higher, lower | Mouse wheel, in finer steps near the ground; also E or Space (up) and Q (down) |
| Faster | Hold Shift (4 times). - and = set the speed; it also grows with height. |
| W = north | M, or the panel's button, switches W A S D to the map's directions (W north, D east) and back |
| Go round a place | Drag with the right button, or hold Alt and drag |
| Back to how it opened | R, or Reset view |
| Scrap piles | 1, or the panel's button, shows and hides the editor's pile estimate on the ground |
| Scrap on buildings | X, or Riding scrap, shows and hides the loose scrap riding on buildings |
| Back to the map | Esc, or the 2D button |

What it shows:

- **The ground** as the map has it at that moment, unsaved changes included: the terrain setting, sculpting, roads
  (paler), building pads and the base plateau. Every 1 m cell is drawn near what you look at, every third cell
  farther away, so small features far off show less.
- **The base**: its 20 m ring on the ground, and inside the ring a flat arrow pointing north with N, E, S and W.
- **Buildings** as one see-through box each, over the building's footprint and as high as its top. A building
  within 170 m of the camera is drawn from its own pieces instead: the outline of each structure piece's box, as
  the editor's building data has them, moved and turned with the building and standing as high over the ground at
  its place as they stood over the original ground. These are boxes round the pieces, not their shapes, and where
  the editor puts them here is not the build's own placing of a moved building. **Cranes** as a
  mast and a jib of the game's lengths (18 m and 40 m, with 6.5 m behind the mast), with the drop-off pad as a low
  box and a pin; which way the jib points is the editor's choice. **Puzzle terminals, relics and safes** as small
  boxes of a fixed height with a pin, and the **player start** as a small green box that points the way it faces.
  The selected object has a white outline that shows through hills.
- **Scrap**, when switched on: the pile estimate raises and colours the ground (the same estimate as the map's
  scrap layer); the scrap riding on buildings is drawn as one low outline for each 1 m cell that carries scrap, on
  top of the building's box, because the editor knows the cells but not the height of each piece.

It leaves out the buildings' real shapes (near ones are boxes round their pieces), anything beyond the 600 m map, textures and everything else of the game's
look. The camera keeps 1.5 m above the ground and rides over hills, coming back down after.

The view needs WebGL. Where the window cannot draw it, 3D says "3D preview is not available here" in the map's
place and the map stays as it was.

## Landscape generator

![Landscape generator](img/terrain.webp)

Replaces the original terrain with seeded random hills.

- **Original / Generated** chooses which terrain the level uses. Your sculpting, roads and building pads are kept
  on top of either, so you can switch and regenerate without losing them.
- **Seed** picks the random pattern. **Random** chooses a new one. The same seed and settings always give the same
  terrain.
- **Shape**: Mean height (-60 to 20 m), and how strong four sizes of hills are, from Broad hills through Rolling
  hills and Detail to Micro. Ridges adds sharp ridges on high ground.
- **Blend to original**: Edge kept is how much of the original ground stays untouched at the tile edge, Edge blend
  how far the generated ground blends into it. This keeps the edge of the tile matching the world around it.
- **Old ground**: **Keep the ridges of the game's old ground** leaves the jagged lines where the game's cliffs and
  roads were. Untick it (the default) for smooth ground. The ridges are finer than the editor's map, so they show
  only in the game. Generated terrain only.
- **Regenerate** applies the current settings, **Defaults** resets them.

The base plateau is always kept and feathered into the new ground.

## Sculpt

![Sculpt brush](img/sculpt.webp)

A brush for the ground. Hold the mouse button, and move or stay in one place; the longer you hold, the stronger
the effect. One press is one undo step. A press also ends, keeping what it did, when you press Escape, change the
tool, open the 3D preview or leave the editor's window.

| Mode | Effect |
|---|---|
| Raise, Lower | Moves the ground up or down. Strength is in metres per second. |
| Smooth | Evens out bumps. |
| Flatten | Pulls the ground towards one height: the value in "Flatten to", or, if that is empty, the height where the stroke starts. Alt+click picks the height under the cursor. |
| Noise | Adds random bumps. Noise scale sets their size. |
| Erase | Removes your sculpting under the brush: the ground goes back to the terrain without sculpting. |

Radius (1 to 80 m) and Falloff (how soft the edge is) shape the brush. The circle on the map shows the brush: the
dashed inner ring is where it works at full strength.

Sculpting is kept apart from the terrain, so you can switch or regenerate the terrain and keep it. "Delta range"
under **Details** shows the deepest cut and the highest raise, and **Clear sculpt layer** removes all sculpting in one
undo step.

Roads, buildings and the base plateau win where they overlap, so the brush does nothing there (and works partly
at their soft edges). The blue Held ground stripes, shown while the Sculpt tool is on, mark where buildings and the
base keep the ground (see [Buildings keep their ground](#buildings-keep-their-ground)). To change that ground,
change the road, the pad height or the building instead. Sculpting can move the ground anywhere the game's files can store it: from about -140 m to 559 m.

## Roads

![Road spline with its profile](img/road.webp)

A road is a smooth line that grades the ground along it, for haul roads and ramps.

- Click on the map to add points. If no road is selected, the first click starts a new one.
- Drag a point to move it. Shift+click inserts a point on the nearest segment. Alt+click or Delete removes a point.
- Enter or Esc finishes the road. Click a road to select it again. **New road** deselects, so the next click
  starts a new road.

Settings per road:

| Setting | Default | Meaning |
|---|---|---|
| Width | 6 m | Width of the graded road surface |
| Edge falloff | 6 m | How far the road blends into the ground beside it |
| Max grade | 12% | The steepest the road may climb |
| Smoothing | 8 m | How much the height profile is smoothed |

The **Profile** chart shows the ground along the road (grey) and the graded road (orange). Length, rise and the
steepest graded stretch are listed below it. If a building pad or the base plateau later overrides part of a
road, the road may end up steeper than its limit; Validation adds a note about that.

## Starting from a blank map

![A blank map with three objects placed and the Objects list showing what is unplaced](img/unplaced.webp)

A level built from scratch goes best in this order, because each step builds on the one before:

1. **Landscape.** Shape the ground with the [Landscape generator](#landscape-generator) and the [Sculpt](#sculpt)
   brush while nothing stands on it.
2. **Roads.** Lay the [roads](#roads) over the finished ground.
3. **Cranes.** Place the [cranes](#cranes) and their drop-off pads where the scrap will be carried.
4. **Buildings.** Place the [buildings](#buildings-and-foundations).
5. **Relics and puzzles.** Place the relics and puzzle terminals, and the safes.
6. **Scrap.** Pour the scrap last, with the [Scrap pourer](#scrap-pourer), over everything else.

Make a blank map with **New level**, Blank map, or clear an existing level with **Clear map**. Then place objects from the
[Objects list](#the-objects-list) (the **Objects** tab at the top of the side panel, key O): it shows the unplaced
objects and empties as you place them. Drag a row onto the map, or click it and then the map. Or drag a kind's
button onto the map and choose from the [picker](#placing-by-kind-the-picker) that opens there. Ctrl+Z undoes a
placement like any move.

A level does not need every object or every piece of scrap. Whatever stays unplaced, and whatever scrap is not
poured, is left out of the built level. Level settings shows what the level holds; Validation lists unplaced
objects and unpoured scrap as notes, not errors.

A blank map's ground is smooth. To keep the jagged ridges the game's old cliffs and roads leave behind instead, tick
**Keep the ridges of the game's old ground** in the Landscape generator. They show only in the
game, not on the editor's map.

### The Objects list

The **Objects** tab (key O) is one list of the buildings, puzzle terminals, relics, cranes and safes. The base is not
in it: it cannot be put away, and you select it by clicking its circle on the map.

- **Filter by name** at the top narrows the list as you type; Esc in the box clears it.
- **UNPLACED / PLACED / ALL** choose which objects show, each with its count. The list shows UNPLACED while anything
  is unplaced, so it empties as you place things, and ALL once everything is placed, until you choose a view
  yourself.
- **The kind buttons** (ALL, then one per kind, with how many of that kind show) show or hide a kind; several can be
  on at once, and ALL shows every kind again. The object palettes and keys 1 to 5 show one kind. With one kind on,
  that kind's own buttons sit under the list: **Pad all** and **Unpad unmoved** for buildings. Hover over a kind
  button to see its name.
- The rows are grouped by kind; click a group's heading to fold or open it. An unplaced row has a dashed outline and
  a grip: drag it onto the map, or click it and then the map. While it waits for the click, **Place where it was**
  puts it back where it stood before, and **Middle of the view** puts it in the middle of the map (then the arrow
  keys nudge it). A placed row selects the object, centres the map on it and shows its panel.
- A round mark after a name is an error, a triangle a warning. **ADDED** marks an added crane. A building's pieces
  and a puzzle terminal's or relic's cover are in the row's tooltip. Under **Details** at the end: the counts per kind
  and the base's state.
- The cranes group ends with **New crane**: drag it onto the map, or click it and then the map, to add a crane there.

The list keeps its filter, view, kinds, folded groups and scroll position while you work.

### Placing by kind: the picker

Drag a kind's button (the row of kind buttons in the Objects list) onto the map: a picker opens where you dropped
it, listing that kind's **unplaced** objects. Choose one and it is placed there. When only one of the kind is
unplaced there is no picker: it is placed at once. With the keyboard, Shift+Enter on a kind button opens the picker
in the middle of the map view; Up and Down move through it, Enter chooses. Nothing changes until you choose; Esc,
the x or a click elsewhere closes it.

- The **building** picker opens with a name filter ready for typing, and shows each building's footprint and pieces.
- The **crane** picker also has **New crane** (a crane like Add crane makes, at the drop point) and, while a crane
  is selected, **Like Crane (N)** (a new crane with that crane's yaw, pad offset and price, at the drop point). It
  shows how many added cranes the level has against the editor's limit of 32.
- **ALREADY PLACED** lists the placed objects of the kind, with which way and how far each is from the drop point
  (arrows in the map's own directions: up is up the map). Choosing one moves it to the drop point, as dragging it
  there would: a building takes its pad and its scrap along, a crane keeps its drop-off pad at the same offset. One
  Ctrl+Z puts it back. Hovering a row rings that object on the map; if the picker covers it (on a small screen), the
  picker moves aside and stays there while it is open. When every object of the kind is placed, the
  picker opens on these; for buildings the section starts folded while any building is unplaced.

## Selecting and moving objects

Select tool (V) or one of the object palettes (1 to 5):

- Click an object to select it. Its details appear in the side panel.
- Or click it in the [Objects list](#the-objects-list) (key O, view PLACED or ALL). The side panel then shows its
  first tab, named after the object's kind; a tool key does the same.
- To move it far, drag its kind's button onto the map and choose it under **ALREADY PLACED** in the
  [picker](#placing-by-kind-the-picker).
- Drag it to move it, drag the round handle to turn it.
- Type exact values into X, Z and Yaw under **Details** in the side panel.
- **Center view** centres the map on it, **Reset to original** puts it back where the shipped map has it.
- **Put away** takes it off the map: it is left out of the level and waits in the Objects list's **UNPLACED** view,
  keeping its place. Click it there, then click the map to place it again,
  or drag it onto the map. Ctrl+Z undoes a Put away. Added cranes are deleted instead.
- **Drag it off the map** to put it away (an added crane: to delete it): while you drag, a box shows at the map's
  bottom right and the side column takes a dashed edge. Let go over either: the one under the pointer lights up and
  says what will happen (PUT AWAY or DELETE, with the object's name). There is no question; one Ctrl+Z brings the
  object back where it stood before the drag, with its pad and its scrap. The base cannot be put away: dragged onto
  them it stays where it was. Roads are deleted in the Road tool, as before.
- **Right-click** an object on the map (press and release without moving; a right drag still pans) or a row of the
  Objects list for its menu: Select, Center view, Reset to original, Flatten pad (buildings), Plan pad, Clear sweep and
  Make another like this (cranes), and last **Put away**, or **Delete crane** for an added crane. The base's menu has
  no remove item. An unplaced object's row offers Place where it was and Place in the middle of the view. With the
  keyboard, the ContextMenu key or Shift+F10 opens the menu of the focused row, or else of the selected object; Up and
  Down move, Enter chooses, Esc closes it.
- **A building's scrap.** Many buildings carry loose scrap on or inside them. Putting a building away puts that
  scrap back into the pour budget, so the Scrap pourer's Remaining goes up by that many pieces. Placing it again
  takes them from the budget, so it comes back with its scrap. When fewer pieces are left unpoured than it carries,
  the editor asks: **Place it without its scrap** (the building stands bare, and the scrap stays where the pourer
  has it) or **Cancel**. The building's panel shows how much scrap is on it, under **Details**. Its scrap moves with it: wherever
  the building stands, the Scrap pourer counts that scrap under it.

**Problems.** The selected object's errors and warnings are at the top of its panel, one line each: the editor's
sentence without the object's name, cut to fit. Click a line to open the full text, word for word as in Validation,
with its fix button; click it again to fold it. An open line stays open while you work.

Under **Details** the panel also shows where the object stood originally and how far it moved, the ground height and
slope under it, whether it can be walked to from the base, and its distance from the base. "Above ground ... (kept)" is its
height above the ground in the shipped map; the build keeps that height wherever you put it.

Objects can go anywhere on the map, the base included; only cranes keep out of the base keep-out radius. A move
stops at the map's edge.

## Moving the base

The base can be moved to another place on the map, and raised or lowered. Its flat ground (the base plateau) goes
with it, and the place where it stood becomes ordinary ground, shaped by the landscape, sculpting, roads and pads like
anywhere else. The player starts at the base, so the start point moves with it. Select the base and open **Details**
for its position, **Raise or lower**, and **Feather**: how far the base's flat ground blends into the ground round
it, from 2 to 40 m (the editor's own limits; the game's own map has 18 m, and a level that does not set it builds as
before). The 26 m of flat ground itself cannot be changed. A narrow Feather leaves a steep bank where your ground is
much higher or lower than the base. This has been played in game: the
start point, the robots, the machines, the tower and the ending all work at the new place.

![A moved base, selected, with its panel](img/base-move.webp)

- With the Select tool (V), click the base's green circle to select it. Drag it to move it, or use the arrow keys
  (1 m a press, 10 m with Shift). Ctrl+Z undoes a move.
- Under **Details** in the side panel, type **X** and **Z**, and **Raise or lower** in metres (a minus value lowers
  it). Its flat ground is raised or lowered with it. Details also shows where the game has the base, how far it moved
  and the player's start.
- **Put back where the game has it** moves it back to its own place and height.
- The base stays on the map: everything within 26 m of its centre must stand on the map's ground. A drag stops
  there, and a typed value is held there. How far it can be raised or lowered is limited only by the heights the
  game's files can store.
- The base does not turn.
- Everything measured from the base follows it: reachability, the distances from the base, the crane rules, the
  clear area around the player's start and the cliffs' directions. Validation notes buildings that stand in the
  base's flat ground at its new place; **Move building out of the way** shifts one.
- The game's outer wall stands 27 m inside the map's left edge and 37 m inside its bottom edge. Validation adds a
  note when the base's flat ground reaches past it.
- The build report shows where the build put the base and the player's start.
- A level with a moved base needs version 1.1.0 of the editor or newer: older editors refuse its world file.

## Buildings and foundations

![A moved and turned building, selected, with its pad options](img/building.webp)

There are 83 buildings: huts, watching posts, containers and similar, each made of many scrap pieces. Some carry
an "L2" tag in the list; they are expected to behave like the others. Buildings are not scrap you can pour: their 4,349 pieces
count towards the totals but stay part of the building.

79 of them also carry loose scrap (about 24,500 pieces) that rests on them and moves with them. The map draws it
as light squares around the outline. It belongs to the building's footprint: the checks below and Move building out
of the way count it, and the building keeps the ground under it.

**Pads.** Moving or turning a building switches on its pad, which flattens the ground under it. Pad options:

| Option | Default | Meaning |
|---|---|---|
| Flatten pad | on once moved | Switch the pad on or off |
| Margin | 2 m | Flat ground around the building's outline |
| Feather | 6 m | How far the pad blends into the surrounding ground |
| Height | auto | Pad height. Auto uses the median ground height under the building. |

The Buildings palette (and the Objects list showing only buildings) has **Pad all** (pads for every building, useful
on generated terrain) and **Unpad unmoved**.

**Foundations.** Level settings has a Foundation choice, which decides how buildings and cranes meet the ground in
the build:

- **Improved foundation (recommended)**: each crane and each moved building sits on a flat pad made from your
  level's own ground; see below. It is the editor's default: a new level starts with it. (Stored as `rest`.)
- **Original foundation**: a moved building brings the ground relief it had in the shipped map, and pieces that
  were set into the ground stay buried. This holds in game. With it, ground you have not changed stays as shipped,
  under the cranes too. (Stored as `original`.)
- **Flat pad foundation (not recommended)**: a moved building is set on top of a flat pad with nothing buried.
  Panel buildings collapse in game with it. Do not use it. (Stored as `surface`.)
- **Fitted foundation (experimental)**: the ground follows the underside of the building. Experimental, not
  confirmed in game. (Stored as `conform`.)

The names are what the editor shows. The word in brackets is what `level.json` and a world file store under
`settings`, `foundation`; it did not change when the names did, so a level made before opens and builds as it did.

Which one a new level starts with, and which one the editor recommends, is the editor's own choice, not a rule of
the game. A level keeps the Foundation it has until you change it: one made before the Improved foundation became
the default, or imported from a world file, is still built as it was.

**Switching an older level to the Improved foundation.** When you open a level whose Foundation is Original
foundation, a bar over the map offers the Improved one, with two buttons. **Switch this level to the improved
foundation** sets Foundation to Improved foundation, exactly as choosing it in Level settings does: the map shows
the pads at once, and Undo (Ctrl+Z) puts the level back. **Keep as it is** leaves the level alone, and the editor
notes the answer beside the level (`prompts.json` in its folder, copied with the level, never part of a world file
or a build) and does not ask about that level again. Either way the choice stays in Level settings. The bar is not
shown for a level on the Flat pad or the Fitted foundation, for a new level (it starts with the Improved
foundation), or while a build, an install or a restore is running.

![The bar over the map that offers to switch a level to the Improved foundation](img/rest-offer.webp)

**The Improved foundation.** With it the build brings nothing from the shipped map's ground and shapes no
foundation. The ground is the level's own: terrain, sculpting, roads, and the building's pad if its Pad is on. The
pad is made from the level's ground under the building (height "auto" takes the middle height of the ground under
its footprint), is level over the footprint plus Margin, and blends into the ground round it over Feather. The
building is then set on it without being lifted: the height the shipped ground had at the building's centre is
put on the level's ground at that centre, so each piece keeps the depth it had against that one height. A
building whose shipped ground was not level keeps pieces that hang above a level pad, or sit deeper in it, by the
difference. Outside the pad nothing is held: the Sculpt tool works right up to it, and no building keeps ground
there. A building with its Pad off gets no pad: it is set on the ground as it is. These are the editor's own
choices, not rules of the game. A build's `stats.json` gives, under `rest`, how far each pad cuts into and fills
the ground it is made on, at its edge and across the footprint.

With the Improved foundation every placed crane gets a pad as well, under its foot (the base plate and the control
desk, 5.6 by 6.9 m): level at the middle height of the level's ground there, over the foot plus 2 m, blended into
the ground round it over 6 m. The crane is set on the ground at its tower as before, which is now the pad. A crane
has no pad settings: the two figures are fixed. Crane pads are made after roads and after the buildings' pads (where
two pads overlap, the crane's is the level one). The crane's drop-off pad gets no pad of its own. The map shows the
crane pads as it shows the buildings', and `stats.json` lists each crane's cut and fill under `rest`. With any other
Foundation a crane changes no ground. These too are the editor's own choices.

**Pads near the base, with the Improved foundation.** The base's flat ground and its blend are laid first, and the
pads (buildings' and cranes') are made after it, on the ground with the blend in it. So a pad in the blend is level,
at the middle height of the ground there, and its own Feather blends into the blended ground. The flat ground of the
base itself (26 m from its centre) still wins: a pad changes nothing there, and has its full effect from 2 m outside
it (28 m). A pad whose level part reaches nearer the base than 28 m is not level on that side. Under a pad the build
also takes out what is left of the shipped map's fine relief, so the pad is as level in the built ground as on the
map.

**The build checks every pad.** With the Improved foundation the build measures the ground it writes across the
level part of every pad and gives the range in `stats.json` (`rest`, each building's and crane's `pad`: `final_min`,
`final_max`, `final_range_m`, `level`). A pad that varies by more than 0.10 m is a warning that says why and what to
do: it stands too close to the base (move it the stated distance further away), or another pad made later reaches
onto it at another height (move the two apart, or give them the same pad height; pads are made in the map's building
order, cranes last, and the later one is the level one).

### Buildings keep their ground

One rule: **a building keeps its ground, and wins.** Under and around a building that has a pad, was moved, or
stands on ground you changed unevenly, the build shapes the ground to fit the building, after sculpting and after
roads. So:

- Sculpting there has no effect (the brush leaves it alone).
- A road that crosses a building is interrupted there: it steps up or down to the building's ground.
- The ground moves with the building when you move it.

**Close neighbours share one foundation.** Buildings that stand within a few metres of each other and have no pad,
moved or not, stand on one shared foundation, at the height of the highest of them, and keep the height differences
the shipped ground gives them where they stand, so one neighbour's foundation does not bury another. A padded
building stands on its pad, on a foundation of its own. Where two foundations overlap, each building keeps the
ground under and close to its own pieces, and so does a building on ground you did not change, which has no
foundation of its own: a neighbour's foundation does not raise or lower the ground a building stands on. Only
buildings so close that their pieces almost touch can still share ground; if one then ends up under the ground or
clear of it, the build names it in its notes.

**Walls in held ground are eased.** With the Original foundation, the relief a building brings can end in a wall:
between the building's pieces and the edge of the ground it holds, or where two buildings' grounds meet. After
shaping the foundations the editor eases the ground they hold: between neighbouring height samples no step is left
steeper than 45 degrees wherever the ground that is kept allows it. Where it does not (kept ground on both sides,
too far apart in height for the room between), the ground between takes an even slope instead of a wall. Kept
exactly as shaped: the ground under every piece of a building (every height sample of each grid cell a piece's box
touches), the ground of a building that has no foundation of its own, the base's plateau, and all ground no
foundation holds. The limit and its angle are the editor's own choice, not a rule of the game. The Flat pad and
Fitted foundations are not eased. A build's `stats.json` gives the figures under `step_limit`.

A build made by an older version of the editor can still be installed; the Install window adds a note that building
it again would use the current foundation and ground rules, or the current scrap placement (editor 1.2.0 places
loose scrap in the build differently from 1.1.0), or both.

The **Held ground** layer shows this ground as blue stripes (stronger where the hold is complete, fading at the
soft edge). It is always shown while the Sculpt or Road tool is on. To change held ground, move the building, set
its pad height, or route the road around it.

![Held ground: blue stripes where buildings and the base keep their ground](img/held.webp)

### Buildings in the way

Validation lists where something runs into a building, measured against the real outline (pieces and riding
scrap), not the box around it:

- a crane tower inside a building, or closer than 2 m to one (error when inside the crane's footing, otherwise a
  warning);
- a puzzle terminal, relic or safe standing on a building (a note);
- a road whose surface or shoulder crosses a building (a note);
- buildings on top of each other (a note).

Apart from the crane checks these are notes: they all build, and the game copes with them.

Only places where something was moved or added are checked against unmoved buildings, because the shipped map puts
some safes inside huts on purpose. Roads are always checked. Each entry has **Move building out of the way**: it
shifts the building, keeping its heading, to the nearest spot within 80 m that is clear of other buildings, roads,
cranes and their pads, puzzle terminals, relics, safes and the base (one undo step).

While a crane is selected or dragged, every building within 45 m of it is drawn in white even if the Buildings
layer is off, and buildings in its way turn amber with the reason. The same happens to buildings a selected or
dragged object overlaps, and, while the Road tool is on, to buildings a road crosses.

## Puzzle terminals and relics

![Puzzle terminals palette](img/puzzles.webp)

There are 14 puzzle terminals and 18 relics. In the shipped map they are hidden under scrap, and the player digs
them out.

The editor estimates how much scrap covers each one (the tallest estimated pile within 2.5 m) and shows it in the
list (the row's tooltip) and the panel, next to the cover it had in the original map. If the cover is less than the wanted cover
(Level settings, default 1 m), a dashed yellow ring appears around it and Validation adds a note "not buried". Pour more
scrap over it if you want it hidden.

Validation adds a note for one that cannot be reached on foot from the base (if it was already out of reach in the
shipped map, the player probably reaches it by climbing).

## Cranes

![A selected crane: its reach ring and pad, in green where the pad can go, and in its panel the cranes that feed it and its price](img/crane.webp)

Cranes pick up scrap within their reach and drop it on their drop-off pad. The shipped map has three. You can move
them, move their pads and add more.

**Parts on the map.** The orange square is the tower. The line from it ends in a small ring: the drop-off pad. The
large circle is the reach ring, from 3.2 m (the minimum reach) to 40 m (the jib). The selected crane's ring is
drawn solid and shaded, the others dashed.

**Moving.**

- Drag the tower to move it. **The pad stays where it is.** Hold Ctrl while dragging (or with the arrow keys) to
  move the tower and the pad together.
- Drag the pad ring to move the pad, or type Pad X and Pad Z under **Details** in the panel.
- **Plan pad** places the pad for you. It looks at every spot within the crane's reach and picks a good one:
  towards the base, about 34 m out, not too high, on gentle ground the player can walk to, outside buildings. If no
  ground within reach is low enough, it says so and leaves the pad alone: then move the crane.

**The rules.** All cranes work the same way:

- **Pad height.** The pad may be at most 7 m higher than the crane. A crane can only lift its load 7 m above its own
  base, so with a higher pad the scrap would be dropped inside the hillside. This is an error in the editor and
  makes the build fail. A pad may be as far below the crane as you like: the crane lowers its load as far as it
  can (23 m) and lets go, and the scrap falls the rest of the way. The crane panel then shows how far it falls.
- **Pad distance.** The shipped pads are 31 to 44.1 m from their crane. A pad farther than 44 m gets a warning, or
  for a shipped crane farther than its own shipped distance where that is more (Crane (1) ships at 44.1 m). The editor
  treats a pad beyond 50 m as out of reach (the editor's own limit, not checked in game), and a pad closer than 3.2 m gets a warning too.
- **The path the load travels.** The crane carries its load at a fixed height, in a straight line, and passes
  straight through hills. Where the ground within reach, or between the crane and its pad, rises into that path,
  the load would be dragged through the hill. Validation warns, and that ground shows in red while the crane is
  selected.
- **Pad ground.** A pad inside a building, on ground steeper than 30 degrees (the editor's own choice of limit), or on ground the player cannot walk
  to, gets a warning.
- **Neighbours.** Two cranes less than 45 m apart at a similar height get a note: their arms may visually cross.

Problems that the shipped map already has (for an unmoved crane) are shown as notes, not warnings, except a pad on
ground steeper than 30 degrees, which stays a warning.

**Where the pad can go.** While a crane is selected, the map shades in green every spot where its pad would work:
within reach and not more than 7 m higher than the crane. A pad that is too high is drawn in red, with a red dashed line to its crane.

**The crane panel** shows the crane's own problems at the top (click one to open it, then use its button), the
**Drop-off pad** line with the pad distance and height and **Plan pad** and **Clear sweep**, **Feeds** and **Fed by**, the price, and its buttons. Under **Details**, with
the usual object details: Pad X and Z, the pad height compared with the crane, what is allowed, the pad distance,
whether the load's path is clear (or how much ground is in the way), the pad's slope, whether the player can walk
there, and how much ground would make a good pad spot. A failing pad check stays in view while Details is closed.

**Clear sweep** lowers the ground wherever it rises into the load's path, in one undo step. It never lowers the base
plateau. Under roads and building pads it lowers the ground before they are applied, so there it may not change the
final ground.

**Adding cranes.** In the Cranes palette, click **Add crane**, then click the map where the tower should go; or drag
**New crane** (the end of the cranes in the [Objects list](#the-objects-list)) onto the map, or choose New crane in
the crane [picker](#placing-by-kind-the-picker). The new crane works like the shipped ones and its pad is placed by
Plan pad. **Make another** in a crane's panel adds a crane beside it with the same yaw, pad offset and price, built
from the same shipped crane. Added cranes are named Crane (3), Crane (4) and so on, and are marked ADDED in the list.
Delete one with the Delete key or **Delete crane**. The three shipped cranes cannot be deleted. The editor allows at
most 32 added cranes in a level (its own limit): at 32, New crane, Make another and Add crane say so and add
nothing, until an added crane is deleted. A level that already holds more (made by hand, for example) keeps every one
of them; Validation and a message when it opens say it is over the editor's limit, that Export world and Share this
level refuse it until it has 32 or fewer, and how many to delete. The counts per kind are under Details in the Objects list.

**Price to unlock.** Each crane has a price in power cells (0 to 9,999) and RAM (0 to 99), set in its panel. The
shipped cranes cost 7 power cells and 1 RAM, and an added crane starts at that price too. A crane priced 0 and 0
starts unlocked. The prices count towards the budgets in Level settings. Added cranes unlock at the default price in
game; a changed price has not been tried in game yet.

**Automated cranes and relays.** Once the player buys Auto Crane, every unlocked crane works on its own, added ones
included. An automated crane is expected to look within its reach (3.2 to 40 m) for dense spots of at least 10 pieces, pick up
to 100 pieces where its magnet lands, and drop them on its pad. The editor assumes it does not pick up within 10 m of its own pad
(its own choice, not verified in game; shown as the dashed circle around the selected crane's pad). So a crane whose pad lies inside another crane's reach feeds
that crane, which carries the scrap on: a relay. The crane panel lists **Feeds** and **Fed by** for the selected
crane, and the **Crane relays** layer draws an arrow from each feeding pad to the crane that picks up from it. A pad
within 10 m of the receiving crane's own pad gets a note (amber arrow), since that crane may not pick up there (by the editor's assumption).
Relays work in game: scrap passes from crane to crane, added cranes included, and can be brought all the way to the
base.

![The seven-cranes example with the Crane relays layer on](img/relays.webp)

Close to buildings the editor's crane numbers are estimates. The crane table in the build report has the final
numbers.

## Safes

There are 20 safes. You can move and turn them like any other object. They are small: they are hidden when you
zoom out a long way and their labels appear only when you zoom in. Some safes stand inside huts in the shipped map
on purpose, so overlap notes only appear for objects you moved.

A safe you move onto open ground is set into it so that no part of its underside is above the ground; on a slope
the uphill side is sunk in, at most nine tenths of the safe's height, the editor's limit (see
[Limits and quirks](#limits-and-quirks-of-custom-levels)). A safe that lands on scrap rests on the scrap. Relics
on the ground are set in the same way; puzzle terminals too, but no deeper than a third of their height.

## Scrap pourer

![Scrap pourer](img/pour.webp)

The scrap pourer paints where the loose scrap lies. You paint an amount of pieces per square metre; the build then
places real pieces to match.

**Hold to keep pouring.** Pour and Erase work for as long as you hold the mouse button, whether you move or not.
Pour adds Rate pieces for every second held, on a slow computer as on a fast one; a quick click adds a sixtieth of
that. Held in one place, the pile grows to the height cap and then widens: once the ground under the brush is full,
the scrap goes to the ground around it. If there is no room near the brush at all, the editor says so once and adds
nothing; raise the height cap or pour somewhere else. The count at the top of the panel follows while you hold. One
press is one undo step, however long you hold. A press also ends, keeping what it poured, when you press Escape,
change the tool, open the 3D preview or leave the editor's window; while the pointer is off the map nothing is
poured.

**Budget.** The game has 241,737 loose pieces. A level made from the game's map starts with all of them placed
where the shipped map has them, so "Remaining" is 0 and there is nothing left to pour; to pour somewhere new, first
erase or move scrap elsewhere, or simply pour more. A blank map starts with none poured, so Remaining is 241,737.
Any amount builds: pieces left unpoured are left out of the level, and when more than 241,737 are poured the build
adds copies of the map's own pieces for the difference (the panel then shows how many are above the map's amount).
How a level with more scrap than the game was made with plays and runs is for you to find out. The pieces of placed
buildings and safes are not pourable.

**Modes** (X cycles them):

| Mode | Effect |
|---|---|
| Pour | Adds pieces under the brush, Rate pieces a second, from the remaining budget and beyond it, anywhere on the map, the base included. Where the ground under the brush is full to the height cap, they go to the ground around it. In the game the pieces rest on and against the base's own structures. |
| Erase | Takes pieces away under the brush, up to Rate pieces a second; they go back into the budget. |
| Move | Press to pick up the scrap under the brush, drag, and release to lay it down there. Hold Shift while dragging to keep picking up along the way. The total does not change. If there is not enough room under the height cap, it spreads further out, and as a last resort the rest goes back where it came from. |

Brush settings: Radius (1 to 80 m), Rate (pieces per second), Falloff. **Height cap** (stored with the level)
limits how high a pile may grow. Under **Details**: the pieces that are not pourable (placed buildings and safes), the
tallest estimated pile, the area covered and the strokes logged.

**Actions:**

- **Distribute remainder** spreads the remaining pieces over the existing piles, or over walkable ground if there
  are no piles. It leaves 3 m around the player's start clear.
- **Original scrap** puts the scrap back as it is in the shipped map.
- **Clear all** removes all loose scrap (it all goes back into the budget).

**Pile heights are estimates.** In game the scrap settles, so the real piles differ somewhat.

**In game.** The pour stacks pieces cell by cell, which on its own leaves towers, walls and pieces balanced on a
corner. So the build then lets every piece it moved come to rest as a solid body (the **Physics** level setting, on
by default; the [Physics brush](#physics-brush) can keep it to the areas you paint): the pieces are dropped in waves, lowest first, from where the pour put them, so piles slump into
heaps, stacks topple, and safes and other pieces on slopes tip over or slide down. A piece whose support slides
away later comes down with it. Piles come out a little lower and wider than painted, and pieces on a slope can slide
a long way down it (the build report's Physics row says how far the pieces moved sideways). Last, every moved piece
is lowered by its own shape onto whatever is under it (the ground, other scrap, a building). So is loose scrap the
build left in place within 2 m of where a piece was moved from, poured or came to rest, where it has air under it,
and loose scrap left in place anywhere that rested on a piece that came down. The build then checks all these pieces
by their shapes and warns if any still hang more than 5 cm, or only hold each other up. Scrap rests on a puzzle
terminal's colliders, not on the space the pour keeps clear around it. A relic has no collider in the game's files
(register F-079), so the editor lets nothing rest on it: the physics keeps scrap out of a box around a relic, and
scrap the physics left on top of that box is then lowered onto what is under it, which can bring it into that box.

**The physics engine.** The physics runs on Box3D, the physics library the game ships (register F-186), loaded
straight from the game's folder: `scrapscrap_Data/Plugins/libbox3d.so` on Linux,
`scrapscrap_Data/Plugins/x86_64/box3d.dll` on Windows. There is nothing to install for it. Where the editor can't use
Box3D, the physics runs on MuJoCo instead, which `pip install -r requirements.txt` installs on Windows x64, Macs with
Apple silicon and Linux on x86-64 or 64-bit ARM. That happens:

- when the game's folder has no Box3D library for the system the editor runs on. One such case is the game's
  Windows build run through Proton on Linux: its folder holds the Windows library (`box3d.dll`), which Python on
  Linux can't load;
- on a Mac: the editor doesn't look for Box3D in the game's folder there yet, as that is untested
  (`SCRAPSCRAP_BOX3D` can still name a library);
- when the library is a Box3D version the editor doesn't know (it knows 0.1 and 0.2), or one built with double
  precision;
- when the environment variable `SCRAPSCRAP_BOX3D` is `off` (see below);
- when Box3D fails during a build: the physics then runs again on MuJoCo.

The build log and the build report's Physics row name the engine, and say why Box3D was not used.

**When no engine can be used.** The editor checks this before every build, and once at the end of the first set-up;
nothing is remembered from an earlier check, as a game update can change the answer. With Physics on and no engine,
the Build window says "This build will run without physics." while it builds, and the report's heading is "Built
without physics" in amber: the scrap was only lowered straight down, so piles keep their poured shape, and the level
can still be installed. The same holds when the physics stops with an error during a build. Both places give the
next step for the cause:

- In the app (the packaged editor) the only engine is the game's Box3D, and nothing can be installed. When the
  game's library is missing or will not open: in Steam, right-click SCRAPSCRAP, Properties, Installed Files, "Verify
  integrity of game files", then build again. When the editor has no game folder: **Install or restore original** in the **Game** menu, then its install
  button, asks for it.
  When `SCRAPSCRAP_BOX3D` is set and keeps the editor from the game's library, the editor says so: remove the
  setting and start the editor again. When the library is one this version of the editor cannot use, or the physics
  stopped with an error, there is nothing to change on your side: look for a newer version of the editor, or report
  it with the editor's log (`app.log` in the `logs` folder of the app's data folder).
- Run from source, the same steps apply, and MuJoCo can be installed as the second engine: close the editor, run
  `pip install -r requirements.txt` in its `.venv`, start it again. MuJoCo has no ready-built package for some
  computers, such as Windows on Arm and Macs with an Intel processor; there, switch Physics off.

On a Mac the editor's own choice is MuJoCo, so a build that runs on MuJoCo there is not reported as a problem.

`SCRAPSCRAP_BOX3D`, set where the editor is started, overrides the choice: `off` never uses Box3D, and the path of a
Box3D library file uses that library instead of the game's, for example a Box3D 0.2 built from Box3D's source. The
editor checks that library as it checks the game's: its version, its precision, its functions and the layout of its
structs.

The two engines take the same steps by the same rules, with these differences. Box3D's ground is one-sided: a piece
pressed far enough into it can fall through, so the editor lifts a moving piece that reaches into it back out (the
ground guard). On Box3D, a piece pushed clear of what it overlaps as it is released is never pushed deeper into the
base's structure, a crane, a puzzle terminal or a relic; it goes straight up instead. Box3D steps 60 times a second (4
substeps each), MuJoCo 100 times. A piece rolling on the ground is held back as much on either, but between two pieces
Box3D works out the rolling friction differently. Box3D lets a piece spin up to a quarter turn a step (about 47
radians a second), where the editor caps it at 8 on MuJoCo. Pieces that turn while they touch can end up sunk into
each other, or into the base's structure, more often on Box3D than on MuJoCo (`SCRAPSCRAP_BOX3D=off` builds on
MuJoCo). The same level can come to rest a little differently on each.

The physics' time depends on the engine. It takes about 14 seconds of processor time per 1,000 moved pieces on the
game's Box3D 0.1.0 (31 on MuJoCo, about 10 on a Box3D 0.2 build), spread over half the processor's threads (at most
16): a few seconds for a level with a few piles. For the seven-cranes example (241,749 moved pieces) on a 32-thread
processor, the physics took 469 s on Box3D, 898 s on MuJoCo and 306 s on a Box3D 0.2 build; the whole build took
557 s, 985 s and 393 s. It takes longer with fewer threads.

**Building again.** The physics keeps its result for each area (24 m square) in the level's `physics-cache` folder.
When a build finds an area whose scrap, ground, buildings and other surroundings are exactly as they were in the last
build, on the same engine with the same settings and the same version of the editor, it takes that result instead of
working the area out again, and comes out exactly as if it had. Building a level again without changes to its scrap
and ground then takes seconds for the physics. The build log says how many areas were reused. The folder keeps only
the last build's areas, and deleting it is safe: the next build works every area out again.

## Physics brush

The physics brush paints where the build lets the scrap it moved come to rest as solid bodies (see
[In game](#scrap-pourer) under Scrap pourer). With nothing painted that is everywhere: every piece the build moves
comes to rest as a solid body. Once something is painted, only the moved pieces whose middle is in the painted area
do; the build lowers every other piece it moved straight down onto what is under it, as with **Physics** off. So a
pile can slump into a heap while a tower or a stack elsewhere keeps the shape the pour gave it.

- **Paint** adds the ground under the brush to the area and **Erase** takes it out (X or Alt+click switches between
  them; [ and ] change the radius). The brush has a hard edge: each square metre is in the area or not.
- **Clear area** erases the whole area, so the physics takes every moved piece again.
- Under **Details**, once something is painted, the panel shows how much ground is painted and how much poured scrap
  lies in it.
- The **Physics area** layer shows the area as a light green wash with a solid edge, always while the brush is on.

Paint a whole pile: where the edge of the area cuts through a pile, the pieces outside stay as the pour left them and
the pieces inside slump against them. With the level's **Physics** setting off, nothing comes to rest as a solid
body, painted or not. The build log and the build report's Physics row say how many of the moved pieces were in the
painted area.

The area is saved with the level (`physics.f32` in the level's folder) and goes with it into an exported world file,
so whoever imports the file builds with the same area. Save as, Clear map (and Undo clear), and the copy made for a
new game version take it along with the rest of the level. A file with a painted area is world file format 3, which
editors up to 1.4.2 cannot open (they say the file was made by a newer editor); the level site takes it. A level
with nothing painted is written as before, so older editors still open it. See [Sharing levels](#sharing-levels).

## Measure

![Measure tool](img/measure.webp)

Drag a line on the map. The panel shows the distance (flat and 3D), the height difference, the average grade, the
steepest metre along the line, the total climb and descent, and whether the whole line is walkable at the maximum
walkable slope; under **Details**, both end points with their heights. Esc clears the line.

## Validation

![Validation panel](img/validation.webp)

The Validation panel (K, or click the problem count on the top bar) lists the live checks of the level. Each entry
says what is wrong, why it matters in the game, and what to do. **Click an entry** to go to it: the object is
selected, the map is centred on it and its panel opens. Many entries also have a button that fixes the problem in
one click (one undo step), for example **Plan pad**, **Clear sweep**, **Distribute**, **Trim**, **Add pad**,
**Pad all**, **Move building out of the way**, **Reset sculpting here** or **Put back**. The **Layers: slope, reachability, scrap** button opens the Layers list, where the Slope, Reachability and Scrap density layers are switched on and off. Technical detail lines, when entries have them, are under **Details** at the end.

When there are errors, hovering over **Build** says how many there are and how many will make the build fail.

Right after a change, the editor first shows an estimate of the new ground and then, about a second later, the
ground the build will actually write (with the foundations under moved buildings). Until then the panel says
**Updating after your last change**, and Build waits for the final checks before listing problems.

**Reachability** is the ground you can walk to from the base without climbing anything steeper than the maximum
walkable slope from Level settings. It does not count climbing scrap piles or buildings, or jumping, so it is
cautious: some things that were already out of reach in the shipped map are only warned about.

There are three levels. **Errors** (red) are about the game files or a crane: things the build cannot write, or
that stop a crane working. **Warnings** (amber) are crane checks that deserve a look. **Notes** (blue) say how
something may look or play; they are never counted as problems and never stop Build or Install. The editor does not
decide what a level should be: an object in the base, scrap out of reach or buildings on top of each other all
build, and how they play is for you to find out. A new level from the game's map shows no errors, no warnings and about ten notes: they
describe the map as the level starts with it. A blank map shows two notes.

| Check | Level | What to do (button) |
|---|---|---|
| Crane inside the base | error | Move it out of the green circle (Put back). |
| Crane where the player cannot walk, or on steep ground | warning | Move it, or make a way up with sculpt or a road. |
| Crane pad more than 7 m higher than the crane | error, the build fails | Move the pad lower or the crane higher (Plan pad). |
| Crane pad off the map | error | Move the pad (Plan pad). |
| Crane pad farther than 44 m (or than a shipped crane's own shipped distance, if more), or closer than 3.2 m | warning | Move the pad (Plan pad). |
| Ground in the path the load travels | warning | Clear sweep, or move the crane to higher ground. |
| Crane pad inside a building, on steep ground, or where the player cannot walk | warning | Move the pad (Plan pad). |
| Crane tower inside a building | error | Move the crane, or Move building out of the way. |
| Crane tower closer than 2 m to a building | warning | As above. |
| Cranes close together at a similar height | note | Only cosmetic. |
| Object (not a crane) inside the base | note | Nothing to do unless you want it elsewhere (Put back). |
| Puzzle terminal, relic, safe or building where the player cannot walk | note | Move it, or make a way up with sculpt or a road, if you want it reachable. |
| Object on steep ground | note | Move it to flatter ground, or flatten the ground, if it matters. |
| Puzzle terminal or relic not buried | note | Pour more scrap over it if you want it hidden. |
| Building moved without a pad | note | Switch its pad on (Add pad) if it floats or sinks. |
| Buildings without pads on generated terrain | note | Pad all. |
| Moved object overlaps another object (not a building) | note | Move one of them if it matters. |
| Loose scrap not poured | note | Nothing to do unless you want it in the level: pour it, or Distribute. The build leaves it out. |
| Unplaced objects | note | Nothing to do unless you want them in the level: place them from the Unplaced list. |
| More loose scrap than the game's 241,737 | note | Nothing to do unless you want fewer: erase some, or Trim. The build adds copies for the difference. |
| Scrap where the player cannot walk | note | Move that scrap to reachable ground if you want it collected. |
| Scrap within 3 m of the player's start | note | The player may start inside scrap; erase it at the green arrow if you want a clear start. |
| Scrap on steep ground | note | Scrap on slopes slides; move it if it matters. |
| Road steeper than its limit | note | A building pad or the base plateau overrides part of the road; move one of them if it matters. |
| Large sculpting, at its limit, or hidden under a road, pad, building or the base | note | Reset sculpting here, or paint over it with the Sculpt tool's Erase mode, if it shows. |
| Sculpted step of more than 15 m between neighbouring metres | note | Smooth it, or Reset sculpting here, if you did not mean a wall. |
| Puzzle terminal, relic or safe on a building | note | Move it, or Move building out of the way, if it matters. |
| Road crossing a building | note | Route the road around it, or Move building out of the way. |
| Buildings on top of each other | note | Move one apart, or Move building out of the way, if it matters. |
| Moved building reaching into the base plateau | note | Move it further from the base, or Move building out of the way, if it matters. |
| Building inside the flat ground of a moved base | note | Move the base or the building apart, or Move building out of the way, if it matters. |
| Moved base's flat ground past the game's outer wall | note | Move the base further from the edge, if it matters. |

The build adds its own notes in the build report, for example scrap that found no free spot, buildings that do not
touch the ground, or building pieces that end up under the ground. A note about a building names it and says how high
its lowest piece stands or how deep its pieces go, and the neighbour whose ground reaches under it if there is one:
click it to go to the building.

## Level settings

![Level settings](img/settings.webp)

- **Notes**: free text, shown in the Open list.
- **Foundation**: Improved foundation (recommended, and what a new level starts with), Original foundation, Flat
  pad foundation (not recommended) or Fitted foundation (experimental), see
  [Buildings and foundations](#buildings-and-foundations).
- **Physics**: on (default) lets the moved scrap come to rest as solid bodies (on Box3D, the physics library the game
  ships, or on MuJoCo), off only lowers it onto what is under it; see [In game](#scrap-pourer) under Scrap pourer. The
  [Physics brush](#physics-brush) keeps it to the areas you paint. The setting stays on this computer: shared world
  files leave it out.
- **Economy**: what the level holds and what buying everything costs, with what each currency buys:
  - **In this level**: RAM (2 from each placed puzzle terminal), floppies (2 from each placed puzzle terminal, 4 from each placed safe), power cells (made from the scrap: 10 scrap make a cube, 3 cubes make a cell), relics, cranes and scrap pieces (poured loose pieces plus the pieces of placed buildings and safes). The game's map has RAM 28, floppies 108, power cells about 8,561, relics 18, cranes 3 and 246,106 scrap pieces.
  - **To buy everything**: power cells (6,405 for every player upgrade, 4,000 of them the four mega unlocks, plus the unlock price of every placed crane), RAM (23 for every PC level plus the RAM price of every placed crane) and floppies (109 for every robot and machine upgrade). The figures are from the game's data (build 27323992; F-126 in [game-facts.md](game-facts.md)).
  - **Power cells** buy player upgrades and unlock cranes. They come from the scrap: about 8,600 on the shipped map.
  - **RAM** buys PC levels, which raise the cap on upgrades, and unlocks cranes. The shipped map has 28, 2 from each
    puzzle terminal.
  - **Floppies** buy robot and machine upgrades. The shipped map has 108, from the puzzle terminals and safes.

  Putting puzzle terminals and safes away, leaving scrap unpoured and setting crane prices all change these numbers.
  The editor shows them and does not judge them. **Cubes per cell** only changes the numbers shown; the game uses 3.

  These are numbers only. A level may hold less than buying everything costs (a survival level with too few
  upgrades, say) or more; the editor does not judge it, and either way the level builds. To be ended in a normal game, a level needs enough scrap to put 80 cubes on the trash tower, about 800 pieces through the presses (derived from the game's data, see [the game reference](game.md)).
- **Validation**: Max walk slope (default 45 degrees) is used for the slope layer, reachability and the walkable
  checks. Cover wanted (default 1 m) is the cover puzzle terminals and relics should have.
- **Details**, closed at the end of the panel, holds when the level was created and saved, **Cubes per cell**, the
  **Pile estimate** (m3 per piece and Spread shape the estimated scrap piles; leave them at their defaults) and the
  **Base data** with **Re-export base data**.
- **Base data** shows when the editor last read the original map. **Re-export base data** reads it again (about 15
  seconds) and reloads the editor. You need it after the editor itself has been updated, or when a build says the
  editor's copy of the original map does not match the game files.

## Build

Click **Build**. The editor saves the level and builds the two game data files for it into the level's `build`
folder. A build takes from under half a minute on a fast computer to about two minutes on a slow one, plus the
physics for the scrap it moved (see [Scrap pourer](#scrap-pourer)), and needs about 0.9 GB of disk space per
level. Only one build runs at a time.

Builds read the large game file (`sharedassets2.assets`) through an index of where things are in it, instead of
loading the whole file into memory, and write the new file in pieces. The index is a small file the editor makes
next to its base data the first time it builds for a game version. This needs far less memory: measured with physics
off on Linux, the compass-test example went from about 4.5 GB to 2.8 GB at its peak and seven-cranes from 5.3 GB to
3.4 GB; on Windows seven-cranes went from a 5.8 GB to a 3.3 GB working set. The files are the same either way. If
a build through the index runs into a problem, the editor throws that attempt away and builds the level again
without it, and the build report says so. To build without the index always, add `"indexed_build_off": true` to
`config.json` (or set the environment variable `SCRAPEDIT_INDEXED_BUILD=0`; `1` forces it on). The key
`"indexed_build"` that version 1.4.1 wrote into `config.json` is no longer read.

While it runs, a window in the player page's look shows the level's name and picture (from its last build, when it
has one), five segments that fill as the build goes and never go back, what it is doing and the time left; under
**More detail**, the estimate, how long the build has run and the step in words. It stays
open until the build has finished, and the editor cannot be used meanwhile. Its background is the player page's
sky under dust that lifts as the build goes (the clouds drift slowly, so a long step does not look stuck; with reduced
motion set in the system the clouds stand still and the dust clears in five steps). A build that did not finish shows
the scene grey, under all its dust; the build report that follows a finished build is plain. The estimate comes from the level's last
build when its scrap grid held about as many pieces (its physics' time only if that ran on the same engine and
simulated every area: a build that reused areas from the one before it took no time for those), else from
the amount of scrap to pour and the engine
the physics will run on, and is worked out again once the build knows how many pieces it moves; during the physics it
follows how fast the pieces come to rest (areas reused from the last build take no time and are left out of it). When
the estimate comes from the level's last build, the rest of the physics is counted at a pace between that build's and
the one so far, the one so far counting for more as more areas finish: the areas of the physics' passes finish in
bursts, so how fast they go swings, while the same level took that time before. A step that runs past its expected time is not taken
as about to end: its time left stops going down, then grows by a quarter of what it overruns. The steps after the
physics are taken to be as much longer (or shorter) than planned as the physics was, so on a computer busy with other
work the time left after the physics grows with it. Between the editor's answers the time left counts down by itself;
when an answer is a little higher, the count stops where it is instead of going up, and only a rise of more than 15
seconds and 15% shows at once.

When a wait is long, a line above More detail says what the window knows; its room is kept from the start, so nothing
moves when it shows, and it goes as soon as its reason does.

- If the build has reported nothing for a minute, or runs far past its estimate, while the editor's server still
  answers, the line says the build is in a long step and still running, and since when. There is nothing to press:
  wait, or use Cancel build.
- If the editor's server has not answered for a minute, the line says so, with for how long, and offers **Stop
  waiting**. Stop waiting closes the window and does not stop the build: a build still running on the server goes
  on, and the Install window shows it once it has finished. The line goes if the server answers again.
- If the build has reported nothing for ten minutes although the server answers (the editor's choice of time), the
  line says so and offers Stop waiting beside Cancel build.
- If saving the level first has taken over a minute, the line offers Stop waiting; the build is then not started, and
  your changes stay in the editor, marked as unsaved.

The window's one button is **Cancel build**. It asks nothing (Build again brings back all a build had done, and the
physics keeps the areas it finished, so the next build takes them). The editor stops the build at its next safe point:
within a quarter of a second while the physics works on its areas (its processes end at once), and otherwise within a
few seconds, also on a level of the whole map. The window says "Cancelling the build" meanwhile, then that the build was
cancelled, in the same place, with **Close**. The level's last build, its state (installable or not) and the game are as
they were, and nothing half-written is left in the level's folder. Pressed while the level is still being saved, the
build is not started. If the build had finished just before the cancel could stop it, its report opens with a line that
says so, and the Install window does not open by itself. Nothing in the window moves as the build goes on, so Cancel
build stays where it is. With the keyboard, Tab and Shift+Tab go round the window's own controls, More detail and
Cancel build (and Stop waiting once it is offered), and never to the editor behind it; this holds for every window
of the editor. The window makes each of those steps itself and leaves none to the browser, so its ring is the same
whichever controls the browser's own Tab stops at.

When something goes wrong around a cancel, the window says so in its own lines, with the longer part under **More
detail**, and keeps its size:

- The editor's server did not take the cancel: the build is still running, and Cancel build can be pressed again.
- The build's work folder (`build.partial` in the level's folder) could not be removed, for example because another
  program holds one of its files open. The editor tries for about a second and a half, then says that the folder is
  still there and where. The build is cancelled all the same. The next build of the level removes the folder first;
  you can also delete it yourself.
- The files the editor keeps about the level's last build (`build_input` in the level's folder) could not all be put
  back, for example with a full disk. The editor then puts back at least its record of the last build, so the level's
  state stays the last build's; if it cannot do even that, it marks the level as to be built again before it can be
  installed, and says so. The level is never left shown as "a build is running", and a cancelled build is never shown
  as built.

In the Windows app and the Mac app, closing the window during a build cancels the build the same way, with no
question, and the app closes once it has stopped (its title says "stopping the build" meanwhile). While it closes it
starts no new build.

**Before building**, if Validation has errors, Build first lists them: for example "2 problems will make this build
fail". Click an entry (or **Go to first problem**) to fix it, or **Build anyway** (just **Build** when none of them makes
the build fail).

![Pre-flight before a build](img/preflight.png)

![Build report](img/build-report.png)

When the build has finished, the report opens in the same window. Its heading says whether the build worked and how
long it took, beside the build's preview picture (click it to see it larger). Since 1.5.0 this picture and the one
an exported file holds are drawn with more contrast (the shades follow the ground round the base, steep ground is
darker); a build or a file made before keeps the picture it has, which is not a fault and no reason to build again,
until the level is built or exported again. It lists first the **problems** (the build ran, but
something in it will not work in the game) and the points **worth a look** (the build works, but check these). They
read like Validation entries: what is wrong, why it matters and what to do, and **Show on map** goes to the object.
Some have a **Technical detail** line; quote it if you report a problem. The report closes only through its buttons.
After Show on map, a bar over the map, **Back to the build report**, opens it again; the bar goes when it is closed,
when another build starts, when another level is opened or when the level is saved under another name. Then come
**What the build did** (Terrain, Buildings, Scrap, Loose scrap, Objects, Base, Unplaced, Added cranes, Settled) and
what to do next. Result, Time, Folder, Foundation, Editor match, Grid match, This level has, Buying everything,
Cliffs, Physics, Checks and the Cranes table are under **Details** at the end; a row the editor marks red or amber
stays in view, and so does the Cranes table when one of its figures is marked, and the Physics row when none of the
moved pieces was in the painted physics area. The rows:

| Row | Meaning |
|---|---|
| Result | "all checks passed", or how many problems were found; "built without physics" when no physics engine could be used or the physics step stopped with an error (the build is usable, the scrap was only lowered, and the heading and the sentences under it say so and give the next step) |
| Folder | Where the files were written |
| Foundation | The level's foundation by its name, with a few words about it |
| Editor match | How closely the built ground matches what the editor shows |
| Terrain | How much ground changed and by how much at most |
| Buildings | Buildings placed with a foundation (and how many share one), buildings that follow the ground, untouched buildings |
| Scrap | Pieces kept exactly in place, pieces poured, pieces riding on moved buildings |
| Grid match | How closely the poured pieces follow your painted scrap, at 5 m resolution (scrap riding on moved buildings is not counted; "no poured scrap" when there is none) |
| Objects | Objects placed in new positions |
| Unplaced | Objects left out of the level, per kind |
| Loose scrap | When some is left out: loose pieces placed out of those the map has, and how many are left out |
| This level has, Buying everything | The same numbers as Level settings, Economy, for the built level |
| Cliffs | Cliff faces kept, moved with the ground, or removed where the ground changed under them |
| Added cranes | The cranes you added |
| Physics | How many moved pieces came to rest as solid bodies (with a painted physics area: how many of the moved pieces were in it), how long it took and on which engine (and why not on Box3D, if not), how many of its areas were reused from the last build, and how far they moved sideways |
| Settled | How many of the pieces the build moved it lowered onto what is under them, how many loose pieces it left in place it lowered as well, and any that still hang |
| Checks | Pieces under the ground, pieces floating, the largest overlap with buildings (where the pour placed the pieces, before they came to rest) |

Then the **crane table**, one row per crane: how much higher or lower the drop-off pad is than the crane (red when
more than 7 m higher), the pad distance (amber when farther than the pad distance rule allows), and how far the load
drops onto the pad.

Typical **problems**: a crane pad too high, scrap not all placed (then nothing is written at all), poured pieces deep
under the ground or floating, or a building reaching too far into the ground with the chosen foundation. **A build
with problems cannot be installed**: fix them and build again.

Typical points **worth a look**: a building with pieces under the ground (one entry per building, worst first, with
how many pieces and how deep, and the building next to it whose ground usually causes it; click one to go to the
building), a crane pad a little farther than usual (see Pad distance under Cranes), or a few
poured pieces that found no free spot and rest on top of a building.

**If a build does not finish** (a fault in the builder, or the editor server stopped or did not answer), a window
says so: "The build did not finish. Nothing was changed in the game.", with the reason, what to do, and the
technical details under **Details**. The previous build of the level is left as it was, and Install is not offered
for the level until a build finishes. If it was a fault in the builder, your level is not the cause: try again, and
if it keeps happening, report it with the details. If the editor was closed or restarted during a build, the window
says the editor's server stopped or restarted while building, and the next time the editor starts it tidies up
and marks that build as interrupted. Only one build runs at a time; a second Build of the same level (for example
from another browser tab) is refused while the first runs.

## Install and restore

![Install window](img/install.png)

Open the **Game** menu and click **Install or restore original** (or the game line above it). The window shows what is installed now, in a few words,
whether the game is running and the state of this level's build ("up to date" or "older than the level", and its
checks, or that the last build did not finish). Under **Details**: the game folder and which version of the game
it holds (Windows, Linux or macOS; in view when the folder is not found), what is installed in full, and the backup
of the original files, with the game version it holds (for example "Linux build" or "Windows build").

- **Install to game** installs the current build. It is only offered for a build that finished, passed its checks
  and was made from the level as it is saved now. Otherwise the button reads **Build and install**: it builds first,
  and installs only if that build succeeds. If the build has problems, you get the build report instead.
- **Restore original** appears when the game does not have its original files.

![Install confirmation](img/install-confirm.png)

Every install and restore asks for confirmation and names the two files it will overwrite. Then:

- **The game must be closed.** Install and restore refuse to start while it runs.
- Install changes two of the game's data files. The editor made a verified backup of the originals on its first
  start, and checks that backup before every install and restore. It never overwrites the backup.
- Progress is shown in a window that you can hide and keep editing.
- When an install has finished, that window shows the next steps with the **Start SCRAPSCRAP** button, as the player
  page does (see [the player page](#the-player-page)), and how to put the original game back. If you hid the window,
  a short message at the bottom says the install is done instead.
- **Start a new game** after installing or restoring, unless the level only adds scrap. A saved game lists the
  pieces you already destroyed by their numbers, so an old save still loads on a changed level:
  - A level that only **adds** scrap to the map you already played can be continued from an old save. The new
    scrap appears in your cleaned-up world.
  - A level that **moves or removes** things should be started as a new game. Otherwise the gaps from the old save
    land in odd places.

The first line of the **Game** menu shows "original files", the name of the installed level (with "older build" if
the level has been built again since), "modified (unknown)" for files the editor does not recognise, or "not
found". It is refreshed every 30 seconds and whenever you return to the browser tab.

**Restore** checks the backup, then puts the original files back. Letting Steam verify the game files also restores
the originals.

**Game updates.** A game update, or Steam verifying the files, puts the original files back and removes an installed
level. The editor sets itself up for the new version on its next start, when the game's files are Steam's own for that
version and its checks on them pass. The README lists the versions it has been tested on.
After an update, builds made before it cannot be installed (build the level again), and the editor does not restore
an old backup over the new version. See the red banner entry in
[Troubleshooting](#troubleshooting) for what to do.

**If the game updates while a level is installed:** close the game, let Steam verify the game files (right-click the
game, Properties, Installed Files, Verify integrity), then click **Set up for the new game version** in the editor.
After that, build your level again and install it.

## Sharing levels

A level can be shared as a `.scrapworld` file. It is small (usually a few hundred KB) because it holds only your
level: layout, ground edits, roads, scrap, the painted physics area, notes and a preview picture. It never contains
game files. Whoever
imports it builds and installs it on their own machine, from their own copy of the game.

**Export.** Click **Export** on the top bar; the Export world window opens. Unsaved changes are saved first. You can enter your name as the
author (optional; remembered in this browser only, not in the level). The browser then downloads
`<level>.scrapworld`. When the level has a painted physics area, the window says in one line that editors up to 1.4.2
cannot open the file.

![Export world, for a level with a painted physics area](img/export-world.png)

**What an exported file holds.** The level as it is built: its name, notes, settings, ground edits, roads, the objects
you changed, the scrap grid, the physics area painted with the Physics brush (if any), the Steam build number the level was made for, a preview picture, the editor's version,
the author name if you gave one, and the counts shown on import. It also holds the marks of the game version (two file
hashes) when the editor knows your game version, and none otherwise.

It does not hold, by the editor's choice, anything that marks your computer or the way you worked: no times (not when
the level was made, saved or exported; every zip entry carries the date 1980-01-01), nothing that names your operating
system, no brush log (the scrap pourer's stroke counter starts again at 0), no road ids made from the clock (roads are
numbered road-1, road-2 and so on), and no old position of an object you put away (imported, it waits in the
Unplaced list at the game's own spot; a crane you put away keeps its position). Exporting the same saved level again,
with the same editor on the same computer, gives exactly the same file (another computer can compress it
differently; the level inside and its content hash stay the same). Your saved level keeps all of this; only the
exported copy leaves it out. Every export works this way: Export world, Share and the example levels.

**Import.** Click **Import** on the top bar and choose a file, or drop a `.scrapworld` file anywhere on the
editor window. Before anything is added you see:

- a top-down preview of the level
- its name, author and notes (and its export time, for files from editors older than 1.3.0)
- the number of scrap pieces, added cranes, moved objects and roads, and how much physics area is painted (when the
  file has one)
- the name it will get here; you can change it

![Import world, for the compass-test example's file](img/import-world.webp)

Click **Import** and the level is added and opened. An existing level is never replaced: if the name is taken, the
editor adds -2, -3 and so on. Then build and install it as usual, and start a new game.

Five example levels come with the editor in `levels/examples`: `seven-cranes.scrapworld` (seven cranes, four of
them added, passing the scrap from crane to crane to the base), `blank-map.scrapworld` (a blank map to start your own level from), `four-piles.scrapworld` (the blank
map with four piles of 50 scrap pieces round the base, a quick level to clear by hand), `scrap-scrap-welcome.scrapworld`
(the welcome level the first-start page offers: SCRAP SCRAP as two rows of raised letters in the ground of a cleared
map, with poured scrap round the base and on two of the letters, the three cranes, the puzzle terminals, the relics
and six safes; it uses the Improved foundation (stored as `rest`), which editors before 1.5.0 do not know, so they refuse its file) and `compass-test.scrapworld`
(a test yard: the blank map with a safe or a puzzle terminal at six of the eight compass points, 30 m from the base
centre, for checking in the game how things sit on the ground, and south-south-west of the base a pile of scrap with
a physics area painted over half of it; this way of checking is the editor project's own). You do not need Import world
for them: click **Open** and click the **Open** button next to one under **Examples** (the welcome window of a fresh
install lists them too). They are listed as blank-map, four-piles, seven-cranes, compass-test and scrap-scrap-welcome, the names the levels get. It is
added as a level and opened, with the same checks and messages as Import world. An
example you opened before opens that level again instead of adding a second copy. Import world is for files someone
shared with you.

Version 1.1.0 shipped an earlier crane example, six-cranes. A level you opened from it stays in your levels as
six-cranes, unchanged. seven-cranes is listed as an example you have not opened yet, and opening it adds a new level
named seven-cranes beside it. If you unpacked a new version over an older folder, the old six-cranes (or the 1.0.0
demo) example file stays in levels/examples; the editor leaves it out of the Examples list as long as it is unchanged,
and does not delete it. You can delete it yourself.

**Safety.** Only open world files from people you trust. The editor checks each file thoroughly and refuses anything
that is not a well-formed world file, with a message saying why, but treat world files like any other download. Author names and notes are shown as plain
text only.

**Game versions.** If the file was made for a different version of the game than yours, the import still goes
ahead, with a warning. The level may then need adjusting before it builds cleanly. A file that holds no game version
marks (made on a game version its editor did not know) gets the warning that it does not say which game build it was
made for. A level that keeps nothing of the game's own map (every building, safe, puzzle terminal, relic and crane of
the map left out and every cliff removed, as on the blank map and levels made from it, such as the Blank map and Four
piles examples) gets neither warning: what it holds is its own, and each build lays it over your game's own ground
and base.

## The site window

The editor runs on your computer, and making, building and installing levels need no internet. The editor contacts
one place, the level site (the address in the editor's settings, `site_url`), at these times:

- **Once at each start**, to ask whether there is a newer editor (the version check). You can switch this off, see
  **Check for a new editor version each time the editor starts** below. On the editor's first start, it asks only
  when its set-up has finished: the first-start page says so before you press **Set up the editor**.
- **When the player page lists the site's levels.** Opening **PLAY A LEVEL** asks the site for its list without a
  further click, then for the pictures as rows come into view, and, when you open or play one of the site's levels,
  for its description and its file. See [the player page](#the-player-page).
- **When you use a site feature**: **Check now**, **Open from link** (and a link on the site that opens a level in
  the editor), **Look this level up on the site**, pairing and unpairing, and **Share**.

A running editor does not ask again by the clock: after the check at start, nothing but the uses listed above
contacts the site. Two things repeat for a while, and only after you started them: while a pairing code is
waiting, the editor keeps asking the site whether you have allowed it, until the code runs out or the window is
closed; and after a Share, the open Share window asks how the site's check of the level went, for at most 10
minutes.

The editor uploads a level only when you press Share and confirm.

Click **Pair to the level site** in the **Site** menu (once the editor is paired, the same item reads **The level
site**). The window shows the site's address, whether this editor is paired with the site,
and this editor's version. Opening the window does not contact the site.

![The Site window of an editor that is not paired](img/site-window.png)

**The version line** in the window says which editor this is and what the check for a new version found. The same
line, with the same words, is on the player page (at the foot of its menu and in OPTIONS). It never says that a check
was made when none was: "up to date" is only said for a check answered since the editor started. It says one of:

- "Editor 1.5.0: up to date." when a check since the editor started was answered and this is the latest editor.
- "Editor 1.6.0 is available (you have 1.5.0)." with the link **Get it from the site**, which opens the site's
  download page in your browser. This is the only state that stands out, and it is not an error.
- the site's message that this editor is too old for it, with **Get it from the site**. The site's features are then
  off in this editor until you update it. Your levels, builds and installs keep working, and a pairing is kept.
- "Editor 1.5.0. The check for a new version at start is switched off.", with where to switch it on, when the
  check at start is unticked and nothing was checked since the editor started.
- "Editor 1.5.0. The level site did not answer the check for a new version.", and that the editor asks again the
  next time it starts when the check at start is on. There is nothing for you to fix.
- "Editor 1.5.0. The check for a new version was not sent.", with the reason, when the editor refused to send it
  (for example a site address it does not accept).
- "Editor 1.5.0. No check for a new version has been made since the editor started." in the other cases, for
  example when the check at start was switched on only after this start.
- "Editor 1.5.0" alone while the check at start is still asking the site. The editor does not wait for the answer
  before it opens; a page that is open then shows the answer in the same place when it has come. For that it asks
  the editor (not the site) again a few times in the first minute, and then no more.

When a newer editor exists (the second and third lines above), the **Site** button of the top bar also has a small
dot, and the line is the first item of the Site menu, a link to the site's download page. The dot does not change
the button's size, and it is not shown in any other state.

**Check now** asks the site whether this editor is current, and the version line then shows the answer. If the site
does not answer, the window says so. The time of the last answer and of a later failed check are shown under the
line; the answer and these times are kept on your computer. A newer editor that the site named in an earlier run is
still offered after a restart, unless this editor is that version by now.

**What is sent.** The version check is one question to the site. Besides the check at start and **Check now**, the
editor asks it the first time in a run that the player page's list, a level opened or looked up from the site, or
**Share** needs the site, and reuses the answer for up to 24 hours while it keeps running (**TRY AGAIN** in the
player page's list asks afresh). With it the editor says which version it is and
which system it runs on (Windows, macOS or Linux), whether it is the packaged app, and whether this is its first
check of the day, the week and the month. The site adds these to daily totals, so the site knows which editor versions are still in use. That tells us how far back the site must keep working with older editors, and when the format of shared levels can change without breaking the editors people have. It sends nothing that identifies your computer or you. To know whether a
check is the first, the editor keeps the date of the last answered check on your computer. Every other call to the
site also carries this editor's version. Once the editor is paired, sharing a level, asking how a share went and
unpairing are made with the pairing, so in your account's name; the version check and the player page's list never
are. As with any website, the site sees the internet address a request comes from.

**Visit the site** opens the site in a new browser tab. The link gives the site this editor's address on your
computer (such as `http://127.0.0.1:8765`) and nothing else from the editor.

**Check for a new editor version each time the editor starts** is ticked unless you untick it. While it is ticked,
the editor asks the site once at each start; it does not wait for the answer before it opens, and when the site does
not answer it starts as usual and only notes the failed check in this window. The answer is shown in this window:
when there is a newer editor, the update line and **Get it from the site**. Untick it and the editor no longer asks
at start; the other contacts listed above stay. Your choice is kept on your computer. A setting stored as off by an
earlier version of the editor stays off. Starting the editor with the environment variable
`SCRAPEDIT_NO_START_CHECK` set (to anything) also leaves the check at start out, whatever the setting.

### Pairing with the site

Pairing lets this editor act for your account on the site. Press **Pair with the site**. The window shows a short
code, the site address to enter it at, and the time left. Click the code to select all of it, or press **Copy**
beside it to put it on the clipboard ("Copied" shows beside the button). Sign in on the site, enter the code there and allow the
editor (**Open the site to allow it** opens that page with the code filled in). The editor keeps asking the site in
the background, and the window then says **Paired as** your name on the site. If the site does not answer for a
while, the editor keeps trying until the code runs out.

If you refuse on the site, the window says so. If the code runs out first, press **Get a new code**. **Stop pairing**,
or closing the window, stops it.

**Unpair** removes the pairing from this computer, and asks the site to drop it too. If the site cannot be reached,
the pairing is still removed here, and the window says it may stay listed under Paired editors on the site until you
revoke it there. If you revoke the editor on the site, the editor finds out the next time it uses the pairing and
says it is no longer paired.

The site's address is the setting `site_url` in `config.json`. The pairing, the last check and this setting are kept
in your user folder (`~/.config/scrapedit` on Linux, `~/Library/Application Support/scrapedit` on macOS,
`%APPDATA%\scrapedit` on Windows), not in the editor's folder.

## Opening a level from the site

A level shared on the site can be opened straight from its link. No pairing or sign-in is needed.

**Open from link.** Click **Open** in the **Level** menu. Under **From the level site**, paste the link of a level page
(for example `https://scrapscrap-explorer.com/levels/seven-cranes`, or with `/versions/2` for one version) and click
**Open from link** (or press Enter). The editor asks the site for the level, downloads it and checks it. Then the
usual Import world window opens, with the site's title, maker, version, licence and the counts the maker stated above
the file's own details. Nothing is added until you click **Import**. The editor takes only links to the site set in
`config.json`. A link for another site is refused with a message that says so and names the configured site; the
editor fetches nothing from it. A link on the right site that does not name a level is refused too, and so is a level
this editor cannot read or one that is too large, before anything is downloaded. If something goes wrong, the message shows in the window and what you
pasted stays.

**Open in editor.** After **Visit the site**, a level page on the site can show **Open in editor**. It opens a new
editor tab that only asks: "Fetch and open this level from ...?" with the level's address name and version, and says
that the editor will download it from the site, check it and open it as a new level. Nothing is fetched until you
click **Fetch and open** (Enter does not press it; **Cancel** leaves). Then the editor downloads the level and gives it
the full check:

- If the check finds nothing that needs your attention, the level is added at once under the site's title (any
  character other than a letter, digit, - or _ becomes a dash, and a number is added if you already have a level of
  that name, as in the Import world window), and opened ready to edit. A short note at the bottom of the page says
  which level was opened, by whom, from where and under which name.
- If anything needs your attention, the usual Import world window opens instead, with the site's lines above the
  file's own, and nothing is added until you click **Import**. This happens when the file has any warning (it says
  it was made for a different game build or does not say which, or the game build here is not known yet), when a
  count the maker's editor stated is not the file's own count, when the site has a newer version than the one the
  link names, or when the site's title gives no usable level name.
- If something goes wrong (the site does not answer, the level is gone, it is too large, the file is not the level
  the site describes, and so on), the message shows in the question and nothing is added. Click **Fetch and open**
  again to try again.

The tab where you were editing is left as it was. A link that does not name a level shows "This link does not name a
level on the site." and does nothing else. **Open from link** (above) always shows the Import world window.

**Where a level came from.** A level opened from the site remembers which level and version it is, in a file
`source.json` in its folder. For a level you imported from a file you downloaded from
the site, open the level, click **Open** and **Look this level up on the site**: if the site has a version with
exactly this content, the editor records it the same way. A level changed after it was downloaded is not found.

Site text (titles, maker names, notes, messages) is shown as plain text only. Like any world file, a level from the
site gets the editor's full check before it can be imported.

## Sharing a level on the site

**Share this level** in the **Site** menu puts the open level on the site as a draft, under your account. Pair the editor first (see
[Pairing with the site](#pairing-with-the-site)). Unsaved changes are saved first.

Nothing is uploaded when you press Share. The Share window first shows exactly what will be sent:

- the preview picture, the level's name, the file's size and the counts the file states
- your notes
- **Share as**: **New level**, or **New version of** a level, offered when the level's `source.json` names a level
  that is yours on the site: one you shared from this level before, or opened from the site. Then **New version of**
  is picked; pick **New level** to make a separate level instead
- for a new level made from a level on the site, the line "Remix of <title> by <maker> (version N)". It is always
  sent; the site records where a level came from
- the categories the site offers; pick up to the number the site allows, or none and pick them on the site later
- the licence line: shared levels are published under CC BY 4.0, as the site's statement says
- the name you share as. The author field in the file is left empty, because the site shows your name
- what else is in the file, as in every exported world file (see [Sharing levels](#sharing-levels)):
  the marks of the game version the level was made on when the editor knows that version, and the editor's version
  (which the request also names). The file holds no times

The window's buttons (**Share**, and later **Send it again**, **Discard** and the like) sit at its foot beside
**Close**, so they stay in view; Enter never sends. Press **Share** in the window to send it. The site checks the level; the window shows its progress and then the
outcome: a link to open the draft on the site (check the title and notes there, then publish it), or the site's
reasons if it did not take the level. If the site already has this exact level from you, nothing new is made and the
window says so.

**Sharing again.** When the site has taken the level, the editor writes its `source.json`, naming the level and
version the share made, so the next Share of the level offers **New version of** it, also while it is a draft or
taken back to draft on the site. A copy of the level made with Save as keeps that file and offers the same (saved
over a level that exists, the copy has this level's file in place of that level's own); a level you
export and import again, or copy for a new game version, does not have it. If you shared a level before this
editor wrote the file, open it, click **Open** and **Look this level up on the site**: this finds a published
version with exactly this content, so do it before you change the level.

Messages show at the top of the window. The editor refuses before uploading anything if it is not paired (the window
then offers **Open the Site window**, where you pair), if the site says this editor is too old, or if the
level's file is larger than the site takes or in a world file format the site does not take. A message from the site
(for example that you have shared enough levels for today, with the time to wait, or that the site is busy) shows in
the window, your choices stay, and you can press Share in the window again.

**If something stops a share.** When you press Share in the window, the editor first keeps a copy of the exact file
and the request in your user folder (the same folder as the pairing, never with the pairing token). If the site does
not answer, or you close the window or the editor, press **Share** on the level again: the window offers **Send it
again** (the same file and request, so the site never makes two copies) or **Look again** (when the site already has
it), and **Discard**. The editor looks for at most 10 minutes at a time; after that the window says to look again
later. If the site reports that its check failed, press **Share again** to send the level as it is now. A message
from the site after an upload that may have arrived (no answer came first) also keeps the copy, so the next try uses
the same request. If you changed the level since, the window says so: **Send it again** sends it as it was then.
The window names the categories you picked as the site does (or by their address names if it could not get the site's
list). When the level under that name is no longer the one the share was made from, or the kept copy cannot be read, the
window offers only **Discard**. Discard waits while a send is under way. The editor removes a kept copy that was
never sent after 7 days (its own choice); one the site may have stays until its outcome is known or you discard it.

## Cliffs

The original map has 44 cliffs: rock faces placed on the ground, not part of the ground itself. They do not follow
new ground. When you build, the builder looks at the ground within 5 m of each cliff. A cliff whose ground changed
by no more than 0.25 m stays where it is. One whose ground rose or fell by about the same amount everywhere (within
0.5 m) moves with it. Any other cliff is removed from the level, since it would otherwise hang in the air or stick
out of a hill. With generated terrain the ground changes everywhere, so every cliff is removed.
The build report counts them (Cliffs: kept, moved, removed). Builds made by older versions of the editor sank these
cliffs out of sight instead; the Cliffs layer shows them as such until the level is built again.

To find where the cliffs were, switch on the **Cliffs** layer. It draws each original cliff line, coloured by the last
build. Hover over a line to see its name, how far and in which direction it is from the player spawn, and how high
the cliff was. Use it to sculpt a rise of your own where a cliff used to be, or to keep the ground there unchanged so
the cliff stays.

## Limits and quirks of custom levels

- **Hanging scrap.** The build lets the scrap it moves come to rest, and lowers loose scrap it left in place near
  it or on it (see [In game](#scrap-pourer) under Scrap pourer). All other loose scrap keeps the shipped map's
  placement exactly, including any piece that has air under it there. A building moves as a whole and its parts are
  never moved on their own, so a part that rested on loose scrap or on another structure (a ladder's foot, a beam's
  end) can hang a little where the building now stands.
- **Objects on a slope are set into the ground** ([issue #46](https://github.com/andycop/scrapscrap-explorer/issues/46)).
  A safe, relic or puzzle terminal standing on the ground goes down until no part of its underside is above the
  ground: on a slope its downhill edge touches and its uphill side is set into the ground. How deep is the editor's
  own limit: a puzzle terminal no deeper than a third of its height, so that two thirds of it stay above the ground;
  a safe or relic no deeper than nine tenths, so that some of it stays above the ground. On ground steeper than
  that it stops at the limit, its downhill side stands clear of the ground, and the build warns, naming the object
  (click the warning to go to it). The build report's object rows say how deep each one is set in; with the
  **Physics** setting on, the row of a safe the build moved says it came to rest with the scrap instead.
  With the **Physics** setting on, a safe the build moved then comes to rest as a solid body with the scrap (see
  [In game](#scrap-pourer) under Scrap pourer), so on a slope it can tip over or slide instead of standing set in.
- **A single tipped piece is sunk into the ground.** A loose piece lying on its own on bare ground, tipped, would
  touch the ground at one corner or edge and stand clear of it elsewhere. The build sinks such a piece until no part
  of its underside is above the ground, but no deeper than half its height as it lies: that limit is the
  editor's choice, so that at least half of the piece stays visible. A piece tipped far stops at the limit with air under its
  high side (the build's stats count them under "single_pieces"). Pieces in a heap, against a building or object,
  or with a piece resting on them are not sunk. Round pieces (a wheel rim, a barrel) are rested by their box, so
  their rim can show a little more air than the box.
  With the **Physics** setting on, the pieces the build moved come to rest as solid bodies after that, so a tipped
  piece lies down on the ground instead.
- **Only cranes can be added.** Buildings, puzzle terminals, relics and safes can be moved, turned or put away
  (left out of the level), but there are never more of them than the shipped map has. Added cranes work in game
  like the shipped ones: they unlock, automate and pass scrap on to each other.
- **Anything goes, within the files.** The editor stops only what the build cannot write or what stops a crane
  working. Objects in the base, scrap anywhere, buildings overlapping or out of reach: all build, and how they play
  is for you to find out (Validation lists them as notes).
- **Objects: at most the shipped ones; scrap: any amount.** A level can use fewer objects than the game's map (plus
  added cranes), and any amount of loose scrap: fewer pieces than the map's 241,737, or more (the build adds copies
  of the map's own pieces). More scrap than the game was made with may change how it plays and runs.
- **Foundations.** With the Original foundation, moved buildings hold in game. With the Flat pad foundation, panel
  buildings collapse in game; the Fitted foundation is experimental. The Improved foundation is what the editor
  gives a new level.
- **Crane heads pass through terrain.** Loads travel in a straight line at a fixed height, through any hill in the
  way. Validation warns where a hill reaches the load.
- **The base can be moved, not turned.** Its plateau goes with it and keeps its shape; sculpting, roads and pads
  do not change it. Objects other than cranes may stand in it.
- **Only the central 600 x 600 m are edited.** Objects and the base can go anywhere on it.
- **Linux, Windows and macOS.** The editor sets itself up for the game version Steam has installed (the README
  lists the versions it has been tested on; Intel Macs are untested). Build a level on the machine you
  install it on (shared world files work across all three). Builds of the same level on different machines can differ
  slightly in where the poured scrap lands.
- Levels cannot be renamed or deleted from within the editor.

## The Mac app

From 1.5.0 the editor is also released as a Mac app. The app is not signed by a developer known to Apple, so macOS
refuses to open it until you allow it, once, as described below. If a signed build replaces it, those steps go away
and this section will be shortened.

The app is the same editor in a window of its own, as on Windows: no Python to install and no browser tab. It is for
Macs with Apple silicon; it does not run on an Intel Mac. It has been tried on one Mac, with macOS 27.

**What to download and where to put it.** The app is one zip file on the release's page, named for its version:
`SCRAPSCRAP-Levels-1.5.0-mac-arm64.zip` for 1.5.0 (about 100 MB). Double-click it in Finder to unpack it: you get
`SCRAPSCRAP Levels` (about 265 MB), the app. Drag it into your Applications folder. The app keeps nothing beside
itself, so any other folder works too. (The Windows app is the zip beside it, `SCRAPSCRAP-Levels-1.5.0-windows.zip`.)

**Opening it the first time.** These are the steps on macOS 27; the wording on an earlier macOS can differ.

1. Double-click **SCRAPSCRAP Levels**. macOS shows a window titled **"SCRAPSCRAP Levels" Not Opened**, saying that
   Apple could not verify that the app is free of malware. Click **Done**. (Do not click **Move to Trash**.)
2. Open the Apple menu, choose **System Settings**, then click **Privacy & Security** in the sidebar.
3. Scroll down to **Security**. It says **"SCRAPSCRAP Levels" was blocked to protect your Mac.** Click **Open
   Anyway** beside it. Apple's instructions say this button is there for about an hour after step 1; if it is gone,
   do step 1 again.
4. Confirm that you want to open it and enter your login password when macOS asks.

After that the app opens with a double-click like any other. You do this once for each copy you download, so again
after you download a newer version.

Steps 1 to 3 are as an earlier test build of the app showed them on one Mac with macOS 27, up to the **Open Anyway**
button's name. That name and step 4 are from Apple's instructions, "Open a Mac app from an unknown developer" in the Mac User Guide: nobody has clicked
through them with this app yet.

**The first start** is the editor's usual one, described in the [README](../README.md): the app looks for the game
in Steam's usual folder, says what it is about to do and waits for you before it copies anything.

**The internet.** The app contacts the level site at the same times as the editor run any other way, and sends the
same: see [The site window](#the-site-window).

**Tab and the keyboard.** On a Mac, the kind of window the app shows its page in stops Tab only at text fields and
lists, and passes over buttons and links, unless **Keyboard navigation** is on in System Settings, Keyboard;
Option+Tab stops at the others. The app asks for Tab to stop at buttons and links whatever that setting is. Nobody
has pressed Tab in the app since it asks for that: if Tab passes over the buttons of the top bar or of the player
page, use Option+Tab or turn Keyboard navigation on. Inside the editor's windows (Build, Install, Open level and
the others) Tab does not depend on any of this.

**Where it keeps things.** Everything the app writes goes into one folder for your user, shared by every copy and
version of the app: `~/Library/Application Support/SCRAPSCRAP Levels` (in Finder: **Go**, **Go to Folder**, and
paste that). It holds the same things as on Windows, listed under
[Where the editor keeps its files](#where-the-editor-keeps-its-files), except the window's own memory (the last
level, your author name), which macOS keeps in `~/Library/WebKit/com.scrapscrap-explorer.levels` and
`~/Library/Caches/com.scrapscrap-explorer.levels`. The pairing with the level site is kept apart, in
`~/Library/Application Support/scrapedit`. The app runs one copy at a time.

**Removing it.** Put the game's original files back first (**OPTIONS** on the player page, or **Install or restore
original** in the editor's **Game** menu and then **Restore original**). Then move the app to the Trash and delete
`~/Library/Application Support/SCRAPSCRAP Levels` (keep its `levels` folder if you want your levels), the two
`com.scrapscrap-explorer.levels` folders named above, `~/Library/Caches/numba` if no other program of yours uses it
(the app keeps compiled code there), and `~/Library/Application Support/scrapedit` if you
paired with the site.

## Where the editor keeps its files

**The Windows app** keeps everything it writes in one folder for your Windows user, shared by every copy and version
of the app: `%LOCALAPPDATA%\SCRAPSCRAP Levels` (paste that into the Explorer address bar to open it). An updated copy
of the app finds your settings, levels and its copy of the game's original files there, and does not need a first
start again. In it:

- `config.json`, the settings;
- `levels`, your levels and their builds;
- `backup` (or `backup-<build>` after a game update), the editor's copy of the game's original map files, about
  900 MB;
- `data`, what the editor read from those files (about 7 MB) and its record of installs;
- `logs`, the app's log (a few files of 2 MB at most), and `webview`, the window's own memory.

Each kept build of a level takes about 900 MB more. The pairing with the level site is kept apart, in
`%APPDATA%\scrapedit`.

The app runs one copy at a time, because every copy uses this folder. Starting it again while it is open brings the
open window to the front.

**Moving from an earlier copy.** Earlier test copies of the app kept these files beside the program. When such a copy
is replaced by a new version in the same place, the new version says what it will move and where, and asks once:
**OK** moves the files into the folder above, **Cancel** leaves them where they are and starts without them, and the question is not asked again. If the
move is interrupted, nothing is lost, and the next start finishes it.

**Removing the app.** Put the game's original files back first (**OPTIONS** on the player page, or **Install or
restore original** in the editor's **Game** menu and then **Restore original**), then delete the app's folder and `%LOCALAPPDATA%\SCRAPSCRAP Levels` (keep
its `levels` folder if you want your levels), and `%APPDATA%\scrapedit` if you paired with the site. The logs never
hold the pairing's key or codes, nor the contents of your settings.

**Run from source**, the editor keeps `editor/config.json` and the folders it names in the checkout, as before. The
environment variable `SCRAPEDIT_DATA_ROOT` selects a data folder the way the app does: a folder, or `user` for this
system's usual place (`~/Library/Application Support/SCRAPSCRAP Levels` on a Mac, `~/.local/share/scrapscrap-levels`
on Linux, or under `$XDG_DATA_HOME`).

## Troubleshooting

**The build notes "... loose scrap pieces, ... more than the game's 241,737".** This is information, not a
problem: the level has more loose scrap than the shipped map, and the build added copies of the map's own pieces.
Erase some, or click Trim in Validation, if you want the game's amount back.

**"Crane ...: its drop-off pad is ... higher than the crane."** The crane cannot lift its load that high, so it
would drop the scrap inside the hillside. Click the entry, then Plan pad: the pad moves to a spot that works (the
green area on the map). If Plan pad says no ground within reach is low enough, move the crane to higher ground
first.

**The landscape around a road, pad or building has huge spikes or pits.** Older versions of the editor let the
Flatten and Smooth brushes keep pushing the sculpting wherever a road, pad, building or the base held the ground, so
it grew to hundreds of metres out of sight and showed at the edges. When you open such a level, the editor limits
the sculpting to the heights the game's files can store and says so; Validation (K) then lists the six worst areas as "The sculpting here changes the
ground by up to ... m" (and how many more there are). Click **Reset sculpting here** on each entry (it removes the sculpting in that area, fading out at
its edge, in one undo step), check the ground, then save. For a small spot, the Sculpt tool's **Erase** mode does
the same under the brush. Re-sculpt the area afterwards if you had shaped it on purpose.

**A red banner says "SCRAPSCRAP has been updated".** Steam has updated the game, and the editor's copy of the
original game files is from the older version. Level files built from them would break the updated game, so Build,
Install and Restore are switched off and explain this when clicked; nothing in the game was changed. Keep editing
and saving levels as usual.

![The banner when the editor knows the new version](img/banner-ready.png)

![The banner when the editor does not know the new version yet](img/banner-problem.png)

- When the game's files check out as Steam's own files for the new version, the banner has a button, **Set up for
  the new game version**. It checks that the game is closed, backs up the new original files into a new folder
  beside the old backup (the old one is kept), checks them, reads the map from them again and reloads the editor,
  showing its progress. If a check fails, it stops, says which one and what to do, and the editor keeps working
  with the previous setup.
- Otherwise the banner says what is wrong with the game's files, usually that a level is still installed: let Steam
  verify the game files, then reload the page.

**"This level was made for the previous game version."** Levels remember the game version they were made for.
Opened on a newer version, a level that needs no changes asks once: **Continue** marks it as made for the new
version when you next save it (close without saving to leave it as it was), **Make a copy instead** keeps it as it
is and opens a copy for the new version. If moving it would change or lose something, the editor lists what and
only offers a copy; the original level stays untouched. If the level cannot be moved at all (the editor has no map
of the new version yet), you can still look at it and edit it, but not build it. Building a level made for another
version without answering this question stops with "This level was made for another game version": open the level
again to answer it.

**"The game is running."** Install and restore never touch the files of a running game. Quit the game completely
and try again.

**"Refused by the editor: the address is not this editor's own".** The editor answers only requests from its own
page at 127.0.0.1 or localhost with its port (http://127.0.0.1:8765/ unless you chose another port). Open the page
at that address. If you reach the editor through an ssh port forward to another port, start it with
`--allow-host 127.0.0.1:<that port>`, for example `--allow-host 127.0.0.1:9000` (it accepts only 127.0.0.1,
localhost or [::1] with a port, and may be given more than once).

**"The last build stopped because of a fault in the builder."** (or, right after building, "The builder stopped
with an internal fault"). Your level is not the cause, and nothing was installed. Try again; if it keeps happening,
report it with the details shown in the build window.

**The editor shows a "first start" page instead of the map.** The editor is preparing itself, or could not. Before
it copies anything, the page says what it is about to do (where it found the game, where its backup goes and how
much space that takes, and in short when it talks to the level site, with exactly what is sent under **More detail**)
and waits for **Set up the editor**; **Not the right folder?** lets you enter another game folder first. While it works, the page shows the step it is on; the technical steps, paths and check results are
under **More detail**. When it is done, the page says Ready: **See all levels** opens the player page and **Open the
editor** opens the map. If something is
wrong, the page says so in plain words, with the technical text under More detail, and the terminal shows the same.

![The first-start page before anything is copied](img/before-we-start.png)

At the end of the set-up the editor also checks that it can use physics (see
[The physics engine](#scrap-pourer)). When it can, the page says nothing of it but one line under More detail. When
it cannot and you can fix it, the page says what to do, with **Try again** and **Continue without physics**; the
set-up is complete either way. A cause you cannot fix is only a line under More detail.

The Ready page also offers **Try a level now**: it imports the welcome level (one of the shipped examples, scrap-scrap-welcome), builds it
and installs it into the game, on the same page, with the level's own preview picture beside one progress line and the build's and install's own messages
under More detail. It then shows the same next steps as the player page, with the **Start SCRAPSCRAP** button (see
[the player page](#the-player-page)), and offers **Try more levels** (the player page's list) and **Edit
this level** (your own copy of it in the editor). Installing replaces the game's map until you put the original back:
**OPTIONS** on the player page, or **Install or restore original** in the editor's **Game** menu and then **Restore
original**. The welcome level is
imported as a level fetched for playing, so the disk rule of [the player page](#the-player-page) applies to its build. If the game is running, the install waits: close the game and press Try
again (the build is not repeated). Which example is the welcome level is `WELCOME_EXAMPLE` in `editor/server.py`;
when that file is missing, the Ready page offers only Open the editor.

![The first-start page when the game folder was not found](img/first-start.png)

- *The game folder was not found.* Enter the path of the game's folder on the page (the `SCRAPSCRAP` folder, or the
  folder inside it: `scrapscrap_Data` on Windows and Linux, `scrapscrap.app` on a Mac) and click Use this folder. (Steam shows the folder:
  right-click the game, Manage, Browse local files.)
- *A game version new to the editor.* When the game is a version the editor has not seen before and its files are
  Steam's own for that version, the first start sets the editor up for it after you press **Set up the editor**: it
  backs up the two game files, runs its checks on them and reads the map. The page shows each step and says Ready
  when it is done, after up to two minutes. Nothing in the game folder is changed.
- *SCRAPSCRAP was updated to Steam build ...* The editor was set up for an older version of the game. Close the game
  and click **Set up for the new game version**: the page shows the progress while the editor keeps the old backup,
  backs up and checks the new files, and it opens the map when it is done. Your levels are not changed.
- *This game version is not supported yet.* The game's files are Steam's own, but the editor's checks on them
  failed. The page says which check stopped it and lists the steps. Nothing in the game was changed. A later version
  of the editor may support this game version; please report it (see Reporting a problem in the README).
- *The game holds changed map files, and this app has no copy of the originals.* The files match neither the
  versions the editor knows nor Steam's own record of the installed version, and the editor has no saved copy of the
  original files. This happens, for example, when a level was put into the game with another copy of the editor (one
  kept in another folder, or whose files were deleted). Two ways forward: open that earlier copy and use **Restore
  original**, then press Try again; or let Steam verify the game files (right-click the game, Properties, Installed
  Files, Verify integrity) and press Try again.
- *The game is running.* Close the game completely and press Try again.
- *The backup is not usable.* The editor never overwrites a backup. Move the backup folder the page names away (`backup`,
  or `backup-<build>` after a game update), verify the game files in Steam, and press Try again.

**The first status check is slow.** The editor checks the game files, which are large. Later checks are quick.

**Scrap hangs in the air in game.** That is the yard. It comes down when you get close.

