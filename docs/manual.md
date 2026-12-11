# SCRAPSCRAP Explorer manual

This manual describes the level editor as it is now. It follows the order in which you usually make a level:
look around, shape the ground, place things, pour the scrap, check, build, install and play.

For installation and the first start, see the [README](../README.md).

## Contents

- [The screen](#the-screen)
- [Navigation and shortcuts](#navigation-and-shortcuts)
- [Levels: new, open, save, undo](#levels-new-open-save-undo)
- [The map](#the-map)
- [Landscape generator](#landscape-generator)
- [Sculpt](#sculpt)
- [Roads](#roads)
- [Selecting and moving objects](#selecting-and-moving-objects)
- [Buildings and foundations](#buildings-and-foundations)
- [Puzzle terminals and relics](#puzzle-terminals-and-relics)
- [Cranes](#cranes)
- [Safes](#safes)
- [Scrap pourer](#scrap-pourer)
- [Measure](#measure)
- [Validation](#validation)
- [Level settings](#level-settings)
- [Build](#build)
- [Install and restore](#install-and-restore)
- [Sharing levels](#sharing-levels)
- [Cliffs](#cliffs)
- [Limits and quirks of custom levels](#limits-and-quirks-of-custom-levels)
- [Troubleshooting](#troubleshooting)

## The screen

![The editor window](img/overview.webp)

The window has five parts.

**Menu bar (top).** New, Open, Save, Save as, Export world, Import world, Undo and Redo (the two arrow icons) and Fit on the left. In the middle, the name of the open
level and whether it is saved ("saved 11:42:32") or has "unsaved changes". On the right:

- the game readout, for example "Game: original files". It shows what is installed in the game right now, and adds
  ", running" while the game runs. Click it to open the install window.
- **Build**: saves the level and builds the game files.
- **Install**: opens the install window (install a build, or restore the original files).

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
| Checks | Measure | M |
| | Validation | K |
| | Level settings | , (comma) |

The object palettes are the select tool limited to one kind of object. They also list every object of that kind,
so you can find one by name: click a row to select it and centre the map on it.

**Map (centre).** The level seen from above. The scale is shown in the top left corner, in pixels per metre (metres per pixel when zoomed far out).

**Side panel (right).** The upper part shows the options of the active tool, or the details of the selected object.
The lower part is the layer list, see [Layers](#layers).

**Status bar (bottom).**

![The status bar](img/statusbar.png)

| Item | Meaning |
|---|---|
| Pieces 246,106 / 246,106 (100.0%) | Scrap pieces placed out of the total in the game. Placed means poured loose pieces, plus the 4,349 pieces that make up buildings and the 20 safes. The percentage is green when every loose piece is placed and amber otherwise. |
| Scrap 256,829 | The scrap value of everything placed. Pieces yield different amounts, so this is more than the number of pieces. |
| Power cells 8,561 / 6,331 135% | Power cells the level's scrap makes (10 scrap make a cube, 3 cubes make a cell), against what buying everything costs: 6,289 for every player upgrade plus the unlock price of every crane. |
| RAM 28 / 29 97% | RAM the puzzle terminals give (14 terminals, 2 each), against what everything costs: 23 for every PC level plus the RAM price of every crane. |
| Floppies 108 / 99 109% | Floppies the puzzle terminals (2 each) and the 20 safes (4 each) give, against the 99 that every robot and machine upgrade costs. |
| 0 errors, 59 warnings | Validation results. Notes are not counted. Click to open the Validation panel. |
| Cursor readout (right) | Under the mouse: x and z in metres, ground height h, slope in degrees, estimated scrap pile height and pieces in that 1 m cell (the last two only where there is scrap). |

The figures are those of the example level, which has six cranes (three of them added) at the default price; an unchanged
map needs 6,310 power cells and 26 RAM. Each budget is green at 100% or more and amber when the level is short, as
RAM is here. Hover over one for what that currency buys.

### Layers

The layer list switches parts of the map on and off. The slider next to each layer sets its opacity.

| Layer | Shows |
|---|---|
| Hillshade | Shaded relief of the ground. |
| Height tint | Colour by height, dark low, light high. |
| Contours | Height lines. |
| Slope | Steep ground, shaded from 15 degrees up and solid red where it is steeper than the maximum walkable slope (off by default). |
| Reachability | Hatches the ground you cannot walk to from the base (off by default, see [Validation](#validation)). |
| Held ground | Blue stripes on ground a building or the base keeps, where sculpting and roads have no effect (see [Buildings keep their ground](#buildings-keep-their-ground)). Always shown while the Sculpt or Road tool is on. |
| Scrap density | Where the loose scrap is, as orange piles. |
| Original map ghost | Where every object stood in the shipped map, dashed, with a line to its new place if it moved, and the shipped scrap as a blue area (off by default). Safes are left out when zoomed far out. |
| Cliffs | The cliffs of the original map as lines (off by default). After a build they are coloured by what the build did with each: kept, moved with the ground, or sunk out of sight (dashed). Hover over a line for its name, where it is from the player spawn and its height; click it to keep that note open. See [Cliffs](#cliffs). |
| Roads | Road splines. |
| Buildings and pads | Building outlines, the pieces they are made of, the scrap riding on them (light squares), and flattened pads. |
| Puzzles, Relics, Cranes, Safes | The objects of each kind. Cranes also show their reach ring and drop-off pad. |
| Crane relays | An arrow from each crane's drop-off pad to the crane that picks the scrap up from there (off by default, see [Cranes](#cranes)). |
| Player spawn | The green arrow at the base: where the player appears and which way they face. |
| Grid (50 m) | A 50 m grid (off by default). |
| Labels | Object and road names. |

Switching off an object layer also makes those objects impossible to click, which helps when things overlap.

## Navigation and shortcuts

| Action | How |
|---|---|
| Zoom | Mouse wheel, centred on the cursor |
| Pan | Drag with the right or middle mouse button, or hold Space and drag. With the select tools, dragging empty ground also pans. |
| Fit the whole map | F, or Fit in the menu bar |
| Undo | Ctrl+Z |
| Redo | Ctrl+Shift+Z or Ctrl+Y |
| Save | Ctrl+S |
| Deselect | Esc |
| Choose a tool | The keys in the palette table above |

Shortcuts for the select tools and object palettes:

| Action | How |
|---|---|
| Move an object | Drag it. Hold Shift to snap to whole metres. |
| Rotate an object | Drag the round handle. Hold Shift to snap to 15 degrees. |
| Rotate by 15 degrees | Q (left) or E (right). With Shift: 1 degree. |
| Nudge by 1 m | Arrow keys. With Shift: 10 m. |
| Move a crane tower and its pad together | Ctrl+drag the tower, or Ctrl+arrow keys |
| Move a crane's drop-off pad | Drag the small ring at the end of the crane's line |
| Delete an added crane | Delete or Backspace |
| Cancel "Add crane" | Esc |

Shortcuts in the other tools:

| Tool | Keys |
|---|---|
| Sculpt | [ and ] make the brush smaller or larger. Alt+click picks the flatten height. |
| Road spline | Click adds a point, Shift+click inserts a point on the nearest segment, Alt+click removes a point, Delete removes the selected point (or the road if no point is selected), Enter or Esc finishes the road. |
| Scrap pourer | X cycles Pour, Erase and Move. Alt+click switches between Pour and Erase. [ and ] change the brush size. In Move mode, hold Shift while dragging to keep picking up. |
| Measure | Drag to measure, Esc clears. |

Keys do nothing while you type in a text or number field.

## Levels: new, open, save, undo

- **New** creates a level that is an exact copy of the shipped map: every object where the game has it, the
  original ground and the original scrap.
- **Open** lists your levels with their notes and when they were last saved.
- **Save** (Ctrl+S) saves the open level. **Save as** saves it under a new name and continues with the copy. The
  old level stays as it was saved.
- Level names may use letters, digits, `-` and `_`, up to 64 characters, and start with a letter or digit.
- **Autosave.** The editor saves every 15 seconds when there are unsaved changes (not while you are dragging). It
  also saves before a build and before it opens another level. The browser asks before you close the tab with
  unsaved changes.
- **Undo** keeps the last 200 steps. Every edit is one step: a whole brush stroke, a whole drag. The undo list is
  cleared when you open another level, and it is not saved.

Levels live in the `levels` folder, one folder per level. The editor cannot delete or rename levels yet; delete or
rename the folder while the editor is not running.

## The map

The editor edits the central part of the world: 600 x 600 m, in 1 m steps.

The **base** is the green circle near the middle. It cannot be moved. Its keep-out radius (20 m) must stay clear
of objects and poured scrap. The ground of the base plateau is always restored to the original, whatever you do
to the terrain: fully up to 26 m from the centre, blending into your ground out to 44 m.

The **player spawn** is the green arrow in the base. In a new game the player appears there facing up on the map.

![Base and player spawn](img/spawn.webp)

Where the ground tools overlap, roads win over sculpting, building pads win over roads, and the base plateau wins
over sculpting, roads and pads. So a road cannot cut through a building pad, and sculpting cannot change the base
plateau. Keep moved buildings outside the plateau (44 m from the base centre): the ground a moved building brings
reaches past its outline and would reshape the plateau's edge. Validation warns when one is closer.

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
- **Regenerate** applies the current settings, **Defaults** resets them.

The base plateau is always kept and feathered into the new ground.

## Sculpt

![Sculpt brush](img/sculpt.webp)

A brush for the ground. Hold the mouse button and move; the longer you hold, the stronger the effect.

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
shows the deepest cut and the highest raise, and **Clear sculpt layer** removes all sculpting in one undo step.

Roads, buildings and the base plateau win where they overlap, so the brush does nothing there (and works partly
at their soft edges). The blue Held ground stripes, shown while the Sculpt tool is on, mark where buildings and the
base keep the ground (see [Buildings keep their ground](#buildings-keep-their-ground)). To change that ground,
change the road, the pad height or the building instead. Sculpting can move the ground at most 120 m, and never far outside the height range of the
shipped map.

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
road, the road may end up steeper than its limit; Validation warns about that.

## Selecting and moving objects

Select tool (V) or one of the object palettes (1 to 5):

- Click an object to select it. Its details appear in the side panel.
- Drag it to move it, drag the round handle to turn it.
- Type exact values into X, Z and Yaw in the side panel.
- **Center view** centres the map on it, **Reset to original** puts it back where the shipped map has it.

The panel also shows where the object stood originally and how far it moved, the ground height and slope under
it, whether it can be walked to from the base, and its distance from the base. "Above ground ... (kept)" is its
height above the ground in the shipped map; the build keeps that height wherever you put it.

Objects cannot be moved into the base keep-out radius or off the tile.

## Buildings and foundations

![A moved building with its pad](img/building.webp)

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

The Buildings palette has **Pad all** (pads for every building, useful on generated terrain) and **Unpad
unmoved**.

**Foundations.** Level settings has a Foundation choice, which decides how moved buildings meet the ground in the
build:

- **original**: the building brings the ground relief it had in the shipped map, and pieces that were set into the
  ground stay buried. This holds in game. It is the default and the one to use.
- **surface**: a flat pad with nothing buried. Panel buildings collapse in game with this mode. Do not use it.
- **conform**: the ground follows the underside of the building. Experimental, not confirmed in game.

### Buildings keep their ground

One rule: **a building keeps its ground, and wins.** Under and around a building that has a pad, was moved, or
stands on ground you changed unevenly, the build shapes the ground to fit the building, after sculpting and after
roads. So:

- Sculpting there has no effect (the brush leaves it alone).
- A road that crosses a building is interrupted there: it steps up or down to the building's ground.
- The ground moves with the building when you move it.

The **Held ground** layer shows this ground as blue stripes (stronger where the hold is complete, fading at the
soft edge). It is always shown while the Sculpt or Road tool is on. To change held ground, move the building, set
its pad height, or route the road around it.

![Held ground: blue stripes where buildings and the base keep their ground](img/held.webp)

### Buildings in the way

Validation lists where something runs into a building, measured against the real outline (pieces and riding
scrap), not the box around it:

- a crane tower inside a building, or closer than 2 m to one (error when inside the crane's footing, otherwise a
  warning);
- a puzzle terminal, relic or safe standing on a building;
- a road whose surface or shoulder crosses a building;
- buildings on top of each other.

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
list and the panel, next to the cover it had in the original map. If the cover is less than the wanted cover
(Level settings, default 1 m), a dashed yellow ring appears around it and Validation warns "not buried". Pour more
scrap over it to fix that.

They must also be reachable on foot from the base. One that cannot be reached is an error, unless it was already
out of reach in the shipped map (then it is a warning: the player probably reaches it by climbing).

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
- Drag the pad ring to move the pad, or type Pad X and Pad Z in the panel.
- **Plan pad** places the pad for you. It looks at every spot within the crane's reach and picks a good one:
  towards the base, about 34 m out, not too high, on gentle ground the player can walk to, outside buildings. If no
  ground within reach is low enough, it says so and leaves the pad alone: then move the crane.

**The rules.** All cranes work the same way:

- **Pad height.** The pad may be at most 7 m higher than the crane. A crane can only lift its load 7 m above its own
  base, so with a higher pad the scrap would be dropped inside the hillside. This is an error in the editor and
  makes the build fail. A pad may be as far below the crane as you like: the crane lowers its load as far as it
  can (23 m) and lets go, and the scrap falls the rest of the way. The crane panel then shows how far it falls.
- **Pad distance.** The shipped pads are 31 to 44 m from their crane. A pad farther than 44 m gets a warning
  (beyond 50 m the crane cannot reach it at all), and so does a pad closer than 3.2 m.
- **The path the load travels.** The crane carries its load at a fixed height, in a straight line, and passes
  straight through hills. Where the ground within reach, or between the crane and its pad, rises into that path,
  the load would be dragged through the hill. Validation warns, and that ground shows in red while the crane is
  selected.
- **Pad ground.** A pad inside a building, on ground steeper than 30 degrees, or on ground the player cannot walk
  to, gets a warning.
- **Neighbours.** Two cranes less than 45 m apart at a similar height get a note: their arms may visually cross.

Problems that the shipped map already has (for an unmoved crane) are shown as notes, not warnings, except a pad on
ground steeper than 30 degrees, which stays a warning.

**Where the pad can go.** While a crane is selected, the map shades in green every spot where its pad would work:
within reach and not more than 7 m higher than the crane. A pad that is too high is drawn in red, with a red dashed line to its crane.

**The crane panel** shows, under the usual object details, the crane's own problems at the top (click one to jump to
it, or use its button), then: Pad X and Z, the pad height compared with the crane, what is allowed, the pad
distance, whether the load's path is clear (or how much ground is in the way), the pad's slope, whether the player
can walk there, and how much ground would make a good pad spot.

**Clear sweep** lowers the ground wherever it rises into the load's path, in one undo step. It never lowers the base
plateau. Under roads and building pads it lowers the ground before they are applied, so there it may not change the
final ground.

**Adding cranes.** In the Cranes palette, click **Add crane**, then click the map where the tower should go. The new
crane works like the shipped ones and its pad is placed by Plan pad. Added cranes are named Crane (3), Crane (4) and so on, and are listed as "added". Delete one with
the Delete key or **Delete crane**. The three shipped cranes cannot be deleted. The palette header counts placed
cranes, for example "4 / 4 placed, 1 moved, 1 added".

**Price to unlock.** Each crane has a price in power cells (0 to 9,999) and RAM (0 to 99), set in its panel. The
shipped cranes cost 7 power cells and 1 RAM, and an added crane starts at that price too. A crane priced 0 and 0
starts unlocked. The prices count towards the budgets in the status bar. Added cranes unlock at the default price in
game; a changed price has not been tried in game yet.

**Automated cranes and relays.** Once the player buys Auto Crane, every unlocked crane works on its own, added ones
included. An automated crane is expected to look within its reach (3.2 to 40 m) for dense spots of at least 10 pieces, pick up
to 100 pieces where its magnet lands, and drop them on its pad. It does not pick up within 10 m of its own pad
(the dashed circle around the selected crane's pad). So a crane whose pad lies inside another crane's reach feeds
that crane, which carries the scrap on: a relay. The crane panel lists **Feeds** and **Fed by** for the selected
crane, and the **Crane relays** layer draws an arrow from each feeding pad to the crane that picks up from it. A pad
within 10 m of the receiving crane's own pad gets a note (amber arrow), since that crane will not pick up there.
Relays work in game: scrap passes from crane to crane, added cranes included, and can be brought all the way to the
base.

![Six cranes passing scrap to the base, with the Crane relays layer on](img/relays.webp)

Close to buildings the editor's crane numbers are estimates. The crane table in the build report has the final
numbers.

## Safes

There are 20 safes. You can move and turn them like any other object. They are small: they are hidden when you
zoom out a long way and their labels appear only when you zoom in. Some safes stand inside huts in the shipped map
on purpose, so overlap warnings only appear for objects you moved.

## Scrap pourer

![Scrap pourer](img/pour.webp)

The scrap pourer paints where the loose scrap lies. You paint an amount of pieces per square metre; the build then
places real pieces to match.

**Budget.** The game has 241,737 loose pieces, and a level must place exactly that many: no more, no less. A new
level starts with all of them placed where the shipped map has them, so "Remaining" is 0 and there is nothing left
to pour. To pour somewhere new, first erase or move scrap elsewhere. The 4,369 pieces in buildings and safes are not
pourable.

**Modes** (X cycles them):

| Mode | Effect |
|---|---|
| Pour | Adds pieces from the remaining budget under the brush. Nothing is poured inside the base radius. |
| Erase | Takes pieces away; they go back into the budget. |
| Move | Press to pick up the scrap under the brush, drag, and release to lay it down there. Hold Shift while dragging to keep picking up along the way. The total does not change. If there is not enough room under the height cap, it spreads further out, and as a last resort the rest goes back where it came from. |

Brush settings: Radius (1 to 80 m), Rate (pieces per second), Falloff. **Height cap** (stored with the level)
limits how high a pile may grow.

**Actions:**

- **Distribute remainder** spreads the remaining pieces over the existing piles, or over walkable ground outside
  the base if there are no piles.
- **Original scrap** puts the scrap back as it is in the shipped map.
- **Clear all** removes all loose scrap (it all goes back into the budget).

**Pile heights are estimates.** In game the scrap settles, so the real piles differ somewhat.

**In game.** Some poured stacks hang in the air until you get close, then come down. It is one of the yard's
atmospheric phenomena.

## Measure

![Measure tool](img/measure.webp)

Drag a line on the map. The panel shows both end points with their heights, the distance (flat and 3D), the
height difference, the average grade, the steepest metre along the line, the total climb and descent, and whether
the whole line is walkable at the maximum walkable slope. Esc clears the line.

## Validation

![Validation panel](img/validation.webp)

The Validation panel (K, or click the error count in the status bar) lists the live checks of the level. Each entry
says what is wrong, why it matters in the game, and what to do. **Click an entry** to go to it: the object is
selected, the map is centred on it and its panel opens. Many entries also have a button that fixes the problem in
one click (one undo step), for example **Plan pad**, **Clear sweep**, **Distribute**, **Trim**, **Add pad**,
**Pad all**, **Move building out of the way**, **Reset sculpting here** or **Put back**. The layer buttons switch the Slope, Reachability and Scrap layers on and off.

When there are errors, the **Build** button shows their number.

Right after a change, the editor first shows an estimate of the new ground and then, about a second later, the
ground the build will actually write (with the foundations under moved buildings). Until then the panel says
**Updating after your last change**, and Build waits for the final checks before listing problems.

**Reachability** is the ground you can walk to from the base without climbing anything steeper than the maximum
walkable slope from Level settings. It does not count climbing scrap piles or buildings, or jumping, so it is
cautious: some things that were already out of reach in the shipped map are only warned about.

There are three levels: **errors** (red) make the build fail or break the level, **warnings** (amber) deserve a
look, and **notes** (blue) are for information. A brand-new level shows no errors, about nine warnings and three
notes: they describe the shipped map as it is.

| Check | Level | What to do (button) |
|---|---|---|
| Object off the map | error | Move it back onto the map (Put back). |
| Object inside the base | error | Move it out of the green circle (Put back). |
| Puzzle terminal, relic or safe where the player cannot walk | error (warning if it was already so in the shipped map) | Move it, or make a way up with sculpt or a road. |
| Crane where the player cannot walk | warning | As above. |
| Object on steep ground | warning | Move it to flatter ground, or flatten the ground. |
| Puzzle terminal or relic not buried | warning | Pour more scrap over it. |
| Building moved without a pad | warning | Switch its pad on (Add pad). |
| Buildings without pads on generated terrain | warning | Pad all. |
| Building where the player cannot walk | warning | Usually fine if intended. |
| Moved object overlaps another object (not a building) | warning | Move one of them. |
| Scrap not placed yet | error, the build refuses | Pour, or Distribute, until Remaining is 0. |
| Too many scrap pieces | error, the build refuses | Erase scrap, or Trim, until Remaining is 0. |
| Scrap where the player cannot walk | error if clearly more than in the shipped map (by over 1% of the scrap), else warning | Move that scrap to reachable ground. |
| Scrap on steep ground | warning | Scrap on slopes slides; move it if it matters. |
| Scrap inside the base | warning | The shipped map has some there too. |
| Road steeper than its limit | warning | A building pad or the base plateau overrides part of the road; move one of them. |
| Crane pad more than 7 m higher than the crane | error, the build fails | Move the pad lower or the crane higher (Plan pad). |
| Crane pad off the map | error | Move the pad (Plan pad). |
| Crane pad farther than 44 m, or closer than 3.2 m | warning | Move the pad (Plan pad). |
| Ground in the path the load travels | warning | Clear sweep, or move the crane to higher ground. |
| Crane pad inside a building, on steep ground, or where the player cannot walk | warning | Move the pad (Plan pad). |
| Cranes close together at a similar height | note | Only cosmetic. |
| Sculpting at its limit, or large sculpting hidden under a road, pad, building or the base | error | Reset sculpting here, or paint over it with the Sculpt tool's Erase mode. |
| Sculpted step of more than 15 m between neighbouring metres | warning | Smooth it, or Reset sculpting here. |
| Crane tower inside a building | error | Move the crane, or Move building out of the way. |
| Crane tower closer than 2 m to a building | warning | As above. |
| Puzzle terminal, relic or safe on a building | warning | Move it, or Move building out of the way. |
| Road crossing a building | warning | Route the road around it, or Move building out of the way. |
| Buildings on top of each other | warning | Move one apart, or Move building out of the way. |
| Moved building reaching into the base plateau (its nearest part closer than 44 m to the base centre) | warning | Move it further from the base, or Move building out of the way. |

## Level settings

![Level settings](img/settings.webp)

- **Notes**: free text, shown in the Open list.
- **Foundation**: original, surface or conform, see [Buildings and foundations](#buildings-and-foundations).
- **Economy**: the three budgets of the status bar in full, with what each currency buys:
  - **Power cells** buy player upgrades and unlock cranes. They come from the scrap: about 8,600 on the shipped map.
  - **RAM** buys PC levels, which raise the cap on upgrades, and unlocks cranes. The map has 28.
  - **Floppies** buy robot and machine upgrades. The map has 108.

  Crane prices are the designer's lever on scarcity: more cranes, or dearer ones, than the RAM supply covers make
  the player choose between cranes and PC levels. **Cubes per cell** only changes the numbers shown; the game uses 3.
- **Validation**: Max walk slope (default 45 degrees) is used for the slope layer, reachability and the walkable
  checks. Cover wanted (default 1 m) is the cover puzzle terminals and relics should have.
- **Pile estimate**: m3 per piece and Spread shape the estimated scrap piles. Leave them at their defaults.
- **Base data** shows when the editor last read the original map. **Re-export base data** reads it again (about 15
  seconds) and reloads the editor. You need it after the editor itself has been updated, or when a build says the
  editor's copy of the original map does not match the game files.

## Build

Click **Build**. The editor saves the level and builds the two game data files for it into the level's `build`
folder. A build takes from under half a minute on a fast computer to about two minutes on a slow one, and needs
about 0.9 GB of disk space per
level. Only one build runs at a time; you can keep editing meanwhile.

**Before building**, if Validation has errors, Build first lists them: for example "2 problems will make this build
fail". Click an entry (or **Go to first problem**) to fix it, or **Build anyway**.

![Pre-flight before a build](img/preflight.png)

![Build report](img/build-report.png)

The build window lists first the **problems** (the build ran, but something in it will not work in the game) and
the points **worth a look** (the build works, but check these). They read like Validation entries: what is wrong,
why it matters and what to do, and clicking one goes to the object. Some have a **Technical detail** line; quote it
if you report a problem. Then come the details:

| Row | Meaning |
|---|---|
| Result | "all checks passed", or how many problems were found |
| Folder | Where the files were written |
| Foundation | The foundation mode, and what is known about it in game |
| Editor match | How closely the built ground matches what the editor shows |
| Terrain | How much ground changed and by how much at most |
| Buildings | Buildings placed with a foundation, buildings that follow the ground, untouched buildings |
| Scrap | Pieces kept exactly in place, pieces poured, pieces riding on moved buildings |
| Grid match | How closely the placed pieces follow your painted scrap, at 5 m resolution |
| Objects | Objects placed in new positions |
| Cliffs | Cliff faces kept, moved with the ground, or sunk out of sight where the ground changed under them |
| Added cranes | The cranes you added |
| Checks | Pieces under the ground, pieces floating, the largest overlap with buildings |

Then the **crane table**, one row per crane: how much higher or lower the drop-off pad is than the crane (red when
more than 7 m higher), the pad distance (amber when farther than 44 m), and how far the load drops onto the pad.
Last comes a preview image of the level.

Typical **problems**: a crane pad too high, scrap not all placed (then nothing is written at all), poured pieces deep
under the ground or floating, or a building reaching too far into the ground with the chosen foundation. **A build
with problems cannot be installed**: fix them and build again.

Typical points **worth a look**: a crane pad a little farther than 44 m (the shipped Crane (1) is at 44.1 m), or a few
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

Click **Install** (or the game readout next to it). The window shows the game folder and which version of the game
it holds (Windows, Linux or macOS), what is installed now,
whether the game is running, the state of this level's build ("up to date" or "older than the level", and its
checks, or that the last build did not finish) and the backup of the original files, with the game version it holds
(for example "Linux build" or "Windows build").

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
- **Start a new game** after installing or restoring. Saves made on another map do not match it.

The game readout in the menu bar shows "original files", the name of the installed level (with "older build" if
the level has been built again since), "modified (unknown)" for files the editor does not recognise, or "not
found". It is refreshed every 30 seconds and whenever you return to the browser tab.

**Restore** checks the backup, then puts the original files back. Letting Steam verify the game files also restores
the originals.

**Game updates.** A game update, or Steam verifying the files, puts the original files back and removes an installed
level. The editor supports Steam build 27212244 and Steam build 27292262 on Linux and Windows, and Steam build
27292262 on macOS (tested on Apple silicon). For another version
it can set itself up, when the game's files are Steam's own for that version and its checks on them pass.
After an update, builds made before it cannot be installed (build the level again), and the editor does not restore
an old backup over the new version. See the red banner entry in
[Troubleshooting](#troubleshooting) for what to do.

## Sharing levels

A level can be shared as a `.scrapworld` file. It is small (usually a few hundred KB) because it holds only your
level: layout, ground edits, roads, scrap, notes and a preview picture. It never contains game files. Whoever
imports it builds and installs it on their own machine, from their own copy of the game.

**Export.** Click **Export world** in the menu bar. Unsaved changes are saved first. You can enter your name as the
author (optional; remembered in this browser only, not in the level). The browser then downloads
`<level>.scrapworld`.

![Export world](img/export-world.png)

**Import.** Click **Import world** in the menu bar and choose a file, or drop a `.scrapworld` file anywhere on the
editor window. Before anything is added you see:

- a top-down preview of the level
- its name, author, export time and notes
- the number of scrap pieces, added cranes, moved objects and roads
- the name it will get here; you can change it

![Import world](img/import-world.webp)

Click **Import** and the level is added and opened. An existing level is never replaced: if the name is taken, the
editor adds -2, -3 and so on. Then build and install it as usual, and start a new game.

**Safety.** Only open world files from people you trust. The editor checks each file thoroughly and refuses anything
that is not a well-formed world file, with a message saying why, but treat world files like any other download. Author names and notes are shown as plain
text only.

**Game versions.** If the file was made for a different version of the game than yours, the import still goes
ahead, with a warning. The level may then need adjusting before it builds cleanly.

## Cliffs

The original map has 44 cliffs: rock faces placed on the ground, not part of the ground itself. They do not follow
new ground. When you build, the builder looks at the ground within 5 m of each cliff. A cliff whose ground changed
by no more than 0.25 m stays where it is. One whose ground rose or fell by about the same amount everywhere (within
0.5 m) moves with it. Any other cliff is sunk out of sight, since it would otherwise hang in the air or stick out of
a hill. With generated terrain the ground changes everywhere, so every cliff is sunk.
The build report counts them (Cliffs: kept, moved, sunk out of sight).

To find where the cliffs were, switch on the **Cliffs** layer. It draws each original cliff line, coloured by the last
build. Hover over a line to see its name, how far and in which direction it is from the player spawn, and how high
the cliff was. Use it to sculpt a rise of your own where a cliff used to be, or to keep the ground there unchanged so
the cliff stays.

## Limits and quirks of custom levels

- **Hanging scrap.** Some stacks of scrap hang in the air until you get close, then come down. Consider it one of
  the yard's atmospheric phenomena.
- **Only cranes can be added**, and only added cranes can be removed. Buildings, puzzle terminals, relics and safes
  can be moved and turned, but not added or removed. Added cranes work in game like the shipped ones: they unlock,
  automate and pass scrap on to each other.
- **The counts are fixed.** Every one of the 241,737 loose scrap pieces must be placed, and everything the shipped
  map has must be placed somewhere on the map.
- **Keep the default foundation.** Use "original" for moved buildings. With "surface", panel buildings collapse in
  game; "conform" is experimental.
- **Crane heads pass through terrain.** Loads travel in a straight line at a fixed height, through any hill in the
  way. Validation warns where a hill reaches the load.
- **The base stays put.** The base and its plateau cannot be moved or reshaped.
- **Only the central 600 x 600 m are edited.**
- **Linux, Windows and macOS.** The editor supports Steam builds 27212244 and 27292262 of the game on Linux and
  Windows, and 27292262 on macOS (tested on Apple silicon; Intel Macs untested). Build a level on the machine you
  install it on (shared world files work across all three). Builds of the same level on different machines can differ
  slightly in where the poured scrap lands.
- Levels cannot be renamed or deleted from within the editor.

## Troubleshooting

**The build reports "... scrap pieces are not placed yet" or "... scrap pieces too many are placed".** The amount of scrap is
fixed. Open the Scrap pourer: Remaining must be 0. Pour or click Distribute if it is positive, erase or click Trim
if it is negative. Nothing is written until it matches.

**"Crane ...: its drop-off pad is ... higher than the crane."** The crane cannot lift its load that high, so it
would drop the scrap inside the hillside. Click the entry, then Plan pad: the pad moves to a spot that works (the
green area on the map). If Plan pad says no ground within reach is low enough, move the crane to higher ground
first.

**The landscape around a road, pad or building has huge spikes or pits.** Older versions of the editor let the
Flatten and Smooth brushes keep pushing the sculpting wherever a road, pad, building or the base held the ground, so
it grew to hundreds of metres out of sight and showed at the edges. When you open such a level, the editor limits
the sculpting to 120 m and says so; Validation (K) then lists the six worst areas as "The sculpting here changes the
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

**"The last build stopped because of a fault in the builder."** (or, right after building, "The builder stopped
with an internal fault"). Your level is not the cause, and nothing was installed. Try again; if it keeps happening,
report it with the details shown in the build window.

**The editor shows a "first start" page instead of the map.** The editor is preparing itself, or could not. The
page shows the progress or says what is wrong, and the terminal shows the same.

![The first start page](img/first-start.png)

- *The game folder was not found.* Enter the path of the game's folder on the page (the `SCRAPSCRAP` folder, its
  `scrapscrap_Data` folder, or on a Mac `scrapscrap.app`) and click Save path and retry. (Steam shows the folder:
  right-click the game, Manage, Browse local files.)
- *A game version new to the editor.* When the game is a version the editor has not seen before and its files are
  Steam's own for that version, the first start sets the editor up by itself: it backs up the two game files, runs
  its checks on them and reads the map. Open the address at once: the page shows each step and continues into the
  editor when it is done, after about two minutes. Nothing in the game folder is changed.
- *SCRAPSCRAP was updated to Steam build ...* The editor was set up for an older version of the game. Close the game
  and click **Set up for the new game version**: the page shows the progress while the editor keeps the old backup,
  backs up and checks the new files, and it opens the map when it is done. Your levels are not changed.
- *This game version is not supported yet.* The game's files are Steam's own, but the editor's checks on them
  failed. The page says which check stopped it and lists the steps. Nothing in the game was changed. A later version
  of the editor may support this game version; please report it (see Reporting a problem in the README).
- *The game files are not the ones the editor knows.* The files match neither the versions the editor knows nor
  Steam's own record of the installed version, usually because a custom level is still installed. Let Steam verify
  the game files (right-click the game, Properties, Installed Files, Verify integrity) and press Retry.
- *The game is running.* Close the game completely and press Retry.
- *The backup is not usable.* The editor never overwrites a backup. Move the backup folder the page names away (`backup`,
  or `backup-<build>` after a game update), verify the game files in Steam, and press Retry.

**The first status check is slow.** The editor checks the game files, which are large. Later checks are quick.

**Scrap hangs in the air in game.** That is the yard. It comes down when you get close.

