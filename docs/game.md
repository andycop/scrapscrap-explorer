# How SCRAPSCRAP hangs together

This is a reference of what is known about the game itself: its rules, how its objects relate, what they give and
what things cost. It is for people making levels with the editor and for contributors to the editor. It is not a
guide to the editor; for that, see the [manual](manual.md).

The facts were read from the files of the game as installed from Steam, build 27323992 (December 2026). Where the
editor's own numbers differ, both are shown.

## How sure we are

Every fact carries one of four marks.

| Mark | Meaning |
|---|---|
| Read | The value is in the game's files. |
| Derived | Computed from read values, or measured on the shipped map. A reasoned step, not a stored number. |
| Observed | Seen in play testing. Not found in the game's data. |
| Unknown | Nobody has found it out yet. |

Where two sources disagree, both values are shown and the row says so.

## The loop in brief

1. The map is full of loose scrap pieces. The player breaks, collects and hauls them. Read.
2. The Scrap Press turns 10 scrap into 1 trash cube. Read.
3. The Power Press turns 3 trash cubes into 1 power cell. Every cube also becomes a tower cube, about 3 tower cubes per power cell. Read.
4. Power cells buy player upgrades, abilities, mega unlocks and cranes. RAM buys PC levels and cranes. Floppies buy
   robot and machine upgrades. Read (prices below).
5. RAM and floppies come from puzzle terminals (2 and 2 each) and floppies also from safes (4 each). Read.
6. Relics are found items. Each gives one permanent bonus or builds one robot. Read.
7. Robots and cranes move scrap and cubes for the player. Read.
8. Tower cubes stack into the trash tower at the base. The level is ended by scanning the satellite from the top of
   the tower, reached with Warp to Top. See [Ending a level](#ending-a-level). Read / Observed.

The currencies at a glance:

| Currency | Comes from | Buys | Mark |
|---|---|---|---|
| Scrap | Broken scrap pieces | Nothing directly; it is pressed into cubes | Read |
| Trash cube | Scrap Press | Feeds the Power Press and the tower | Read |
| Power cell | Power Press | Player upgrades, abilities, mega unlocks, crane unlocks | Read |
| RAM | Puzzle terminals | PC levels (SCRAP OS), crane unlocks | Read |
| Floppy | Puzzle terminals, safes | Robot and machine upgrades | Read |

## Objects and how they relate

### Scrap pieces and templates

- The map's scrap lives in a baked world asset (`BakedWorldAsset`), in layers. Each piece record holds a template
  reference, a position, a rotation and half extents. Read.
- The template is a `SpawnableDefinition`. It holds the piece's name, its scrap yield (`_scrapCount`), a yield
  override flag (`_overrideScrapCount`), `_unbreakable`, `OverrideHp` and `StructureMaterial`. Read.
- A piece gives the scrap its template says, when it is broken. Read.
- The position in a piece record is the piece's pivot, not the centre of its collision shape. The shape comes from
  the template (a box, a cylinder or a compound shape, with an offset from the pivot). Measured on the shipped
  map: resting pieces sit a median 2 mm from the ground with this model. Derived (inferred from how pieces rest,
  not read from game code). The editor up to 1.1.0 treats the position as the centre, which makes some placed safes
  and poured scrap float (issues #23 and #24).
- By the game's code, the level build gives a piece's body a single box unless its template has `collideAsAuthored`
  set (5 templates, 366 of the shipped pieces); the template's own cylinder or compound shape is used by the game's
  pour-and-settle code, which nothing in the shipped game calls. Read (F-197, F-199, F-201, F-207); not seen in the
  game.
- Links join pieces. A link has two ends, a kind, a `ForceThreshold` and a `TorqueThreshold`. The field names
  suggest a link breaks under force. Unknown (no code reads them to simulate a break).
- A building is a connected group of pieces (more than one piece joined by links). A loose piece is in no building
  and is not a safe. Derived (how the editor groups them).
- Totals on the shipped map: 246,106 pieces, of which 241,737 are loose, 4,349 belong to buildings and 20 are
  safes (one piece each; their scrap is 40, 2 each). Derived (measured on the editor's data).
- Pieces with `_unbreakable` set, or a structure material, are structure rather than junk. Read (field names); how
  the game treats them is Unknown.
- The saved game lists destroyed pieces by key (`destroyedKeys`), so the map's piece order matters. Read. A key is
  the layer's `LayerId` in its high 32 bits and the piece's `Key` in the low. Read (F-208). After a
  level is rebuilt with more scrap and installed, an existing save loads with the added pieces present; no new game
  is needed. Observed. See the [manual](manual.md#install-and-restore).

### Structures and buildings

- 83 buildings on the shipped map: huts, watching posts, containers and similar. Derived. Some carry an "L2" tag
  in the editor and are expected to behave like the others. Unknown.
- 79 of the buildings carry loose scrap resting on them (about 24,500 pieces). Derived.
- Moving a building: the editor's Original foundation holds in game, its Flat pad foundation collapses panel
  buildings, its Fitted foundation is untested. Observed. See [Buildings and foundations](manual.md#buildings-and-foundations).

### Safes

- 20 safes. Each is one piece from a safe template: `SD_DiskSafe_Small` (half width 0.621) or `SD_DiskSafe_Large`
  (half width 0.824). They differ only in size and mesh. Read.
- A safe holds 250 integrity and takes at most 25 from one hit (`Integrity`, `MaxHitDamage`), so it takes at least
  10 hits. Derived (from the two read values).
- When broken it breaks into `SD_FloppyDisk` pieces, with `_breaksInto.PackCap` 4 and `PackBurstShare` 1.0. Read.
- That means 4 floppies per safe. Derived (the cap is read; "4 floppies" is inferred from its name). The editor
  uses the constant 4.
- A safe also gives 2 scrap (`_scrapCount` 2, override on). Read.
- Some safes stand inside huts on purpose. See [Safes](manual.md#safes).

### Puzzle terminals

- 14 terminals, under `Level/Puzzle`. Each has its own game class (list below). Read.
- Every one carries `_ram` pointing to `Actor_Ram` with `_ramCount` 2, and `_floppy` pointing to `Actor_Floppy`
  with `_floppyCount` 2. So each gives 2 RAM and 2 floppies. Read.
- The player works a terminal from within `_interactRange` 3.5. Read.
- The shipped map buries them under scrap. Derived. See
  [Puzzle terminals and relics](manual.md#puzzle-terminals-and-relics).
- What fires when a puzzle is solved is not fully known (see Triggers below).

### Relics

- 18 relics, under `Level/Relic`. Each scene object has a `RelicSpawnVolume` whose `_fsm` points to a definition in
  `sharedassets2.assets`. The definition holds the in-game name, the bonus text and the numbers. Read.
- Relics have no price. They are found, not bought. Read.
- The full list is in the tables below.

### Cranes and pads

- 3 cranes under `Level/Cranes`. Each has a `CraneView` with its own `_powerCost` and `_ramCost`, a save id, a drop
  pad (`DumpPad` child) and a home position (`HomeFacing` child). Read.
- All three cost 7 power cells and 1 RAM to unlock, 21 cells and 3 RAM in all. Read.
- Shared settings (`ActorCrane` config): `MastHeight` 18.0, `JibLength` 40.0, `MinSlide` 3.2, `CableLength` 35.0,
  `CableHigh` 5.0, `HangClearance` 2.0, `HangJumbleDown` 2.6, `CounterJibLength` 6.5, `HomeSlide` 3.2. Read.
- Automatic work settings (`ActorCrane._config`): `AutoMinPieces` 10, `GrabCount` 100, `AutoPadClearance` 4.0. Read.
  What `AutoPadClearance` means is Unknown.
- Measured on the shipped map: the pads are 31.5, 44.1 and 42.6 m from their towers. Derived.
- The editor's crane checks are explained in [Cranes](manual.md#cranes). Reach 3.2 to 40 m follows `MinSlide` and
  `JibLength` (Read). The other limits it uses (a pad beyond 50 m, a 30 degree pad slope, a 4.0 m hang depth, no
  pickup within 10 m of a pad, at most 32 added cranes) are the editor's own choices, not verified in game. Unknown.
- The Auto Crane skill skips any crane that is not unlocked while its cost is above 0. Read.
- Added cranes take the default price of 7 and 1. A changed price has not been tried in game. Unknown.
- Automated cranes look for spots of at least 10 pieces and carry up to 100 (`AutoMinPieces`, `GrabCount`). Read.
  Whether they refuse to pick up near their own pad is untested. Unknown.
- Relays, where one crane's pad lies in another's reach, work in game. Observed (F-164).

### The base

- Everything of the base hangs under `Level/Base`: the house, the machines, the robot dock, `TrashTowerMarker`,
  the oxygen zone and `PlayerSpawn`. Read.
- Three objects outside it move with it: `TowerTopPoint` (part of the ending), a radiance volume and a probe
  placement area. Read.
- Base centre x -12.91, z -13.56, height -19.21. Plateau fully flat to 26 m, blending to 44 m. Read.
- The player spawns facing the terminal in the base, every time it was seen. Observed (F-166).
- The base house reaches 18.5 to 18.9 m from the base centre. Derived (measured).
- The outer wall is 300 m from the centre each way and blocks the player. Read. The player cannot walk up more than
  45 degrees (`MaxGroundAngle` 45). Read.
- A moved base works in game: start point, robots, machines, tower and ending. Observed.
- The Scrap Press and Power Press are base machines (`ActorRecipeMachine`, two of them). Read.
- What the oxygen zone does is Unknown. Relics and skills mention a Battery (`_deltaBars`); how it ties to the
  oxygen zone is Unknown.

### Ending a level

- The skill tree has satellite uplink gates at 80, 700 and 2,000 tower cubes (`SkillTreeManager._signalGates`,
  level file). Read. The game's tooltip says: "Trash tower cubes before each satellite uplink, ascending. When the
  tower reaches the next entry the tree stops selling until the player scans the satellite from the top of the trash
  tower. Reaching the first one also unlocks Warp to Top on the tower." Read.
- The gates count cubes on the tower, not scrap pieces in the level. Read (tooltip).
- Warp to Top became available when the tower was about 16 rows (two rows of 4 x 4 below, 2 x 2 above), at about 42
  percent cleaned, in a normal game on a 2,000 piece level. Observed.
- The ending can only be triggered by warping to the top. A level cleaned to 100 percent without the warp could not
  be ended. Observed.
- The ending was triggered in a normal game on that 2,000 piece level, from the tower top, with the level at 100
  percent cleaned. It needed the last few cubes pushed through the Power Press first: breaking all the scrap is not
  enough, the cubes have to reach the tower. Observed.
- The onboarding checklist does not lock the ending: no quest has a tower objective (Read), and a normal save had the
  quest complete while the warp was still locked (Read from the save).
- Every scrap cube also becomes a tower cube: 10 scrap per cube and 3 cubes per power cell (Read), so about 3 tower
  cubes per power cell (Read from a full game save: 25,632 tower cubes against 8,797 power cell pickups; Observed
  too).
- The cleanup percentage is tower cubes divided by the level's cube target. Derived from a save (30 / 101 = 29.7
  percent on a 1,000 piece level). The target followed the level when scrap was added to an installed level. Derived.
- The tower's top is a spire 2 cubes wide (`TIP_WIDTH` 2, `SPIRE_FLOORS` 15); new cubes widen the rows beneath once it
  is about 15 floors tall (`RING4_FLOORS` 20, `RING6_FLOORS` 25). Read; seen at 16 rows. Observed.
- The game draws at most 16,000 tower cubes (pool capacity and a log string). Read.
- `TrashTowerBreakSequence._floors` is 125. It is the ending animation's stand-in tower (tooltip "Spire height in
  floors, built the way the real tower grows"), not a target or a trigger. Read.
- For level makers: a level needs enough scrap to put 80 cubes on the tower, about 800 pieces through the presses, to
  be endable in a normal game. Derived. The all-upgrades start has every uplink already downloaded (menu text), which
  is why a small level can be ended there; any amount of scrap can be completed in that game. Read; Observed (F-168).

### Cliffs and other scenery

- 44 cliffs under "Cliff Curves". Each has a spline, a `CliffCurve` and a `CliffWalls` collider. Read.
- Removing all 44 plays fine. Observed (F-165).
- Atmosphere objects (fog, cloud, radiance and probe volumes, god ray targets, rain, lightning) follow the ground
  under them in the editor's builder. Read (names only); their effect on play is Unknown.
- Robot obstacle volumes (9 in the dump) and indoor audio zones exist; what they do is Unknown.

### The player start

- `PlayerSpawn` sits in the base. See above. Scrap within 3 m of it is left clear by the editor's
  Distribute action; whether the game needs that is Unknown.

## Tables

### Relics (18)

All rows Read. The effect is the game's own bonus text; the numbers are the fields the text is built from.

| Scene name | In-game name | Effect | Numbers |
|---|---|---|---|
| ActorRelic_ChargeLink | Flip Phone | Recharging a robot also recharges nearby robots with an empty Battery. | `_radius` 17.0 |
| ActorRelic_Cleave | Bap Boy | Scrapping breaks additional nearby trash. | `_extraTargets` 1, `_radius` 1.0 |
| ActorRelic_CompactBot | Bowling Pin | Builds a robot that compacts scrap into trash cubes. | `_deltaCount` 1 |
| ActorRelic_Cooldown | Ducky | Your abilities recharge 5 seconds faster. | `_deltaSeconds` 5.0 |
| ActorRelic_Hauler | Soccer Ball | Builds a robot that carries scrap to the Scrap Press. | `_deltaCount` 1 |
| ActorRelic_HaulerCarry | Digital Camera | Scrap Haulers carry twice as much scrap. | `_scale` 2.0 |
| ActorRelic_HopperBacklog | Puzzle Cube | Every robot's Battery lasts 120 seconds longer. | `_seconds` 120.0 |
| ActorRelic_OxygenBar | Cartoon Tape | Adds one Battery. | `_deltaBars` 1 |
| ActorRelic_PowerHauler | Garden Gnome | Builds a robot that carries trash cubes to the Power Press. | `_deltaCount` 1 |
| ActorRelic_PowerHaulerCarry | Mystic 8 Ball | Cube Haulers carry twice as many trash cubes. | `_scale` 2.0 |
| ActorRelic_PressSpeed1 | Bippo Lighter | Scrap Press takes {0} scraps and produces {1} trash cubes. | `_batches` 1 |
| ActorRelic_PressSpeed2 | Ukulele | Scrap Press takes {0} scraps and produces {1} trash cubes. | `_batches` 1 |
| ActorRelic_PunchPerUpgrade | Shark Keychain | Hits 2% harder for every upgrade you own. | `_percentPerUpgrade` 0.02 |
| ActorRelic_ScrapBot | Boxing Gloves | Builds a robot that breaks trash into scrap. | `_deltaCount` 1 |
| ActorRelic_ScrapBotPunchPerUpgrade | Cool Branch | Scrap Bots hit 2% harder for every upgrade you own. | `_percentPerUpgrade` 0.02 |
| ActorRelic_Speed | Figurine | Moves faster. | `_deltaWalkSpeed` 0.5, `_deltaBoostSpeed` 1.0 |
| ActorRelic_StaminaBar | Toy Plane | Increases Stamina duration and recovery. | `_deltaBars` 1 |
| ActorRelic_TrashCubeCarry | Plant in a Boot | Doubles your trash cube capacity. | `_scale` 2.0 |

Notes:

- The two press relics have unfilled {0} and {1} in their text. Their `_press` field points to a press outside the
  file that was read, and it was not resolved. The two numbers are Unknown.
- A relic definition also holds `_config.RefillCooldownSeconds` 60. Read; what it refills is Unknown.
- The relic names inside the editor's data (for example "HaulerCarry" or "PressSpeed1") are the scene names with
  the prefix stripped.

### Puzzles (14)

All rows Read. Every puzzle gives 2 RAM and 2 floppies.

| Scene name | Game class |
|---|---|
| Puzzle_CableMatch | `CableMatchPuzzle` |
| Puzzle_ClimbSequence | `ClimbSequencePuzzle` |
| Puzzle_Elementals | `ElementalsPuzzle` |
| Puzzle_FlowConnect | `FlowConnectPuzzle` |
| Puzzle_GaugeSync | `GaugeSyncPuzzle` |
| Puzzle_HelixJump | `HelixJumpPuzzle` |
| Puzzle_IceSlide | `IceSlidePuzzle` |
| Puzzle_Labyrinth | `LabyrinthPuzzle` |
| Puzzle_LoopMarkPuzzle | `LoopMarkPuzzle` |
| Puzzle_OrderSwitch | `OrderSwitchPuzzle` |
| Puzzle_SimonSays | `SimonSaysPuzzle` |
| Puzzle_StackerBridge | `StackerBridgePuzzle` |
| Puzzle_TimingSlots | `TimingSlotsPuzzle` |
| Puzzle_WhackAMole | `WhackMolePuzzle` |

Shipped totals: 28 RAM and 28 floppies from puzzles. Derived (14 times 2).

### Safes (2 templates, 20 placed)

| Field | Small | Large | Mark |
|---|---|---|---|
| Scrap (`_scrapCount`, override on) | 2 | 2 | Read |
| Breaks into | `SD_FloppyDisk` | `SD_FloppyDisk` | Read |
| `PackCap` | 4 | 4 | Read |
| Floppies given | 4 | 4 | Derived |
| `Integrity` / `MaxHitDamage` | 250 / 25 | 250 / 25 | Read |
| Collision box half width | 0.621 | 0.824 | Read |

Shipped floppy supply: 108 (14 times 2, plus 20 times 4). Derived.

### Conversion rates

| Step | Rate | Mark |
|---|---|---|
| Scrap to trash cube | 10 scrap per cube (Scrap Press `RequiredCount` 10; `LevelScrap` cleanup `ScrapsPerCube` 10) | Read |
| Trash cubes to power cell | 3 cubes per cell (Power Press `RequiredCount` 3) | Read |
| Power Press `TowerOutput` | feeds the tower; about 3 tower cubes per power cell in a full game save | Read |
| Scrap per power cell | 30 | Derived |
| Power cells on the shipped map | about 8,561 (256,829 scrap divided by 30) | Derived |
| Compacting robot batch | `BatchCount` 10, `CookSeconds` 3 | Read |

The editor's "Cubes per cell" setting only changes the numbers it shows; the game uses 3.

### Prices

Prices are per level, in the order bought. Sums are Derived from the read lists. Source: the game's
`StatUpgradeConfig` ("StatUpgrades").

**Player upgrades (power cells), total 1,511**

| Stat | Levels | Prices | Sum |
|---|---|---|---|
| damage | 5 | 1, 3, 6, 11, 17 | 38 |
| attack | 3 | 3, 11, 57 | 71 |
| speed | 3 | 2, 6, 23 | 31 |
| stamina | 9 | 1, 3, 6, 8, 11, 17, 20, 25, 30 | 121 |
| battery | 12 | 1, 3, 6, 11, 17, 23, 29, 40, 52, 69, 86, 86 | 423 |
| scrap (capacity) | 10 | 1, 3, 6, 11, 17, 23, 29, 34, 57, 172 | 353 |
| cube (capacity) | 10 | 1, 3, 6, 11, 17, 23, 29, 34, 57, 172 | 353 |
| chain | 6 | 3, 7, 15, 25, 30, 39 | 119 |
| auto_collect | 1 | 2 | 2 |

The decoder printed 1 level for scrap and cube but 10 prices each; the skill assets (`Skill_ScrapCapacity`,
`Skill_CubeCapacity`) make it 10 levels. Read.

**Player abilities (power cells), total 894**

| Stat | Levels | Prices | Sum |
|---|---|---|---|
| compact | 1 | 2 | 2 |
| compact_cooldown | 3 | 2, 6, 25 | 33 |
| compact_battery | 1 | 3 | 3 |
| boost_jump | 3 | 3, 6, 13 | 22 |
| boost_jump_cooldown | 2 | 3, 13 | 16 |
| energy_blast | 1 | 11 | 11 |
| blast_cooldown | 3 | 13, 30, 33 | 76 |
| blast_radius | 1 | 30 | 30 |
| cluster_blast | 1 | 45 | 45 |
| black_hole | 1 | 36 | 36 |
| ground_pound | 1 | 287 | 287 |
| shockwave_swing | 1 | 287 | 287 |
| scanner | 1 | 6, 6, 34 | 46 |

The scanner lists 3 prices for one skill asset (`Skill_ScanRange`), so it is probably 3 levels. Read (prices),
Derived (levels).

**Mega unlocks (power cells), total 4,000**

| Stat | Price |
|---|---|
| mega_magnet | 1,000 |
| mega_black_hole | 1,000 |
| mega_compact | 1,000 |
| mega_robot_battery | 1,000 |

All Read. They are gated by `_megaUnlockShare` 0.95 (Read). The meaning of the gate, 95 percent of the other
upgrades bought, is a guess. Unknown.

**Robots (floppies), total 85, and machines (floppies), total 24**

The source lists these only by tab total, not per level, so the per-level floppy prices are not recorded here. Read
(totals).

| Group | Stats (levels) |
|---|---|
| Robots | scrap_bot (5), bot_knuckles (4), scrap_bot_plus (3), transport_bot (5), transport_plus (3), compact_bot (5), compact_bot_plus (3), power_bot (3), power_plus (3), robot_speed (3), robot_battery (4), warp_home (1) |
| Machines | press_batch (4), press_instant (1), magnet (1), magnet_strength (2), magnet_cooldown (2), auto_magnet (1), auto_crane (1) |

**PC levels (SCRAP OS), RAM**

| Version | 1.0 | 2.0 | 3.0 | 4.0 | 5.0 | 6.0 | 7.0 |
|---|---|---|---|---|---|---|---|
| RAM | 0 | 2 | 2 | 4 | 4 | 5 | 6 |

Total 23 RAM. No power cells or floppies. Read, with the sum Derived. Each level lists the stat lines it unlocks;
that list is not recorded here.

**Cranes**

| Crane | Power cells | RAM |
|---|---|---|
| each of the 3 shipped | 7 | 1 |
| all 3 | 21 | 3 |

Read.

**Buy everything**

| Currency | Current game (build 27323992) | Editor up to 1.4.3 | Mark |
|---|---|---|---|
| Power cells | 6,405 (2,405 below the mega unlocks, 4,000 for the four megas) | 6,289 | Derived / Read |
| RAM | 23 | 23 | Derived / Read |
| Floppies | 109 | 99 | Derived / Read |

The editor used the older figures up to 1.4.3. They are not reproduced by the current data; they probably come from
the previous game build. Unconfirmed. Later versions use the current game's figures (F-126). Crane prices are extra:
the editor adds them for each placed crane.

A second price system exists in the skill tree data (152 `SkillTreeNode` entries, 134 resolved, 14 disabled, 4
unresolved). Its legacy per-skill `cost` fields add up differently and do not match the stat prices above (for
example damage levels 1 to 5 cost 1, 2, 3, 14, 22 there, against 1, 3, 6, 11, 17 above).

| Skill tree total (enabled nodes) | Value | Mark |
|---|---|---|
| `cost` | 4,945 | Read |
| `duoCost` | 5,993 | Read |
| `trioCost` | 7,430 | Read |
| `ramCost` | 19 | Read |

Another pair of figures, 4,965 cells and 21 RAM, is written by the editor's exporter from an earlier read. It
disagrees with 4,945 and 19, and the cause is not known. Which price system the shop charges is not verified.
Unknown.

## Triggers and conditions

Only what the game's data states. Field names are as read.

| Where | Field | Value | What it suggests | Mark |
|---|---|---|---|---|
| Level completion | `CompleteAt` | 0.995 | Level completes at 99.5 percent of cubes | Read; meaning Derived |
| Level completion | `SlackCubes` | 5 | With 5 cubes to spare | Read; meaning Derived |
| Level completion | `NominalYield` | 1 | Not explained | Read |
| Level cleanup | `ScrapsPerCube` | 10 | Same as the press | Read |
| Level cleanup | `StuckPieces`, `StuckSeconds`, `EmptySeconds` | 64, 120, 5 | Settings for stuck pieces and an empty map; use unknown | Read; meaning Unknown |
| Reboot upkeep | `_noRebootUpkeep` | `StartPower` 10, `LastUnitRam` 2, staged upkeep Solo 5, Duo 9, Trio 13 per 10 minute stage, floppies 2, 3, 4 | A cost for rebooting, not a purchase | Read; meaning Derived |
| Puzzle | `_lockWhenSolved` | 1 | A solved puzzle locks | Read |
| Puzzle | `_onSolved` | empty on `CableMatch` (the only one printed in full) | The reward may not be an event; how RAM and floppies are given is not shown | Read; rest Unknown |
| Puzzle | `_winExitDelay`, `_solvedDelay`, `_startGrace` | 0.2, 0.3, 0.25 | Timings | Read |
| Puzzle | `_interactRange` | 3.5 | Reach to use the terminal | Read |
| Puzzle | `_teammateSolvedState` | "Reward" | Not explained | Read |
| Puzzle | `_winScore`, `_floorsToWin`, `_rowsToClear`, `_rounds`, `_goalCatches` | per puzzle | Win conditions | Read; values not recorded |
| Safe | `Integrity`, `MaxHitDamage`, `OverrideHp` | 250, 25, on | Breaks after enough hits | Read |
| Safe | `PackCap`, `PackPickupDelay`, `PackPickupInterval` | 4, 0.12, 0.05 | Floppies burst out and are picked up in turn | Read; meaning Derived |
| Relic | `RelicSpawnVolume._fsm` | points to the definition | Collecting applies the bonus text | Read; the trigger itself Unknown |
| Relic | `_config.RefillCooldownSeconds` | 60 | Not explained | Read |
| Mega unlocks | `_megaUnlockShare` | 0.95 | Gate for the mega unlocks | Read; meaning Unknown |
| Crane | `CraneUnlock` | `PowerCost`, `RamCost`, `Unlocked` | Pay once, then it works | Read |
| Ending | `EndSequenceController`, `TowerTopPoint`, `TrashTowerBreakSequence` | see [Ending a level](#ending-a-level) | The ending collapses the tower | Read (names); rest of the behaviour Unknown |
| Ending | `SkillTreeManager._signalGates` | 80, 700, 2000 | Tower cubes at which the satellite uplinks gate the tree | Read |

From play testing only, not found in the game's data:

- The player ends a level by warping to the top of the tower at the base. Observed. See [Ending a level](#ending-a-level).
- A new player in a normal game has very little stamina, so a level needs scrap near the base, reachable from the base's recharge zone, not on it. Observed (F-167).

## Where things live in the game files

For contributors. File names are those in the game's data folder.

| File | What it holds |
|---|---|
| `level2` | The scene: `Level/Puzzle`, `Level/Relic`, `Level/Cranes`, `Level/Base`, "Cliff Curves", the ending controller, crane prices (`CraneView`), the tower break sequence |
| `sharedassets2.assets` | The scrap world (`BakedWorldAsset`), piece templates (`SpawnableDefinition`), safe templates, relic definitions, shared crane settings (`ActorCrane`), unlock items, the Power Press, terrain height data |
| `resources.assets` | The price table (`StatUpgradeConfig`), skill assets, the Scrap Press |
| `globalgamemanagers.assets` | Script pointers, used to find classes by name |
| `GameAssembly` (`.so`, `.dll`, `.dylib`) | The game's compiled code; the crane maths were read from it |
| `sharedassets0.assets` | Loaded by research scripts; contents never described |

The game reads its map from `level2` and `sharedassets2.assets` only; those are the two files the editor replaces.
The editor's research scripts that read prices and rewards are listed in the repository's `research` folder.

## Open questions

- What a puzzle gives beyond 2 RAM and 2 floppies, and what exactly fires when it is solved.
- How a relic's bonus is applied when it is collected.
- The two numbers for the press relics (`PressSpeed1` and `PressSpeed2`).
- Which price system the shop charges: the stat prices or the older skill tree costs.
- Where the editor's former 6,289 cells and 99 floppies (up to 1.4.3) came from (probably the previous build;
  unconfirmed), and why its 4,965 cells and 21 RAM differ from 4,945 and 19.
- Per-level floppy prices for the robot and machine tabs (only totals are recorded).
- What `_megaUnlockShare` 0.95 gates.
- What the tower target formula is (the level's cube target), and how `CompleteAt` 0.995 relates to it.
- What `AutoPadClearance` 4.0 means for the automatic cranes.
- What `NominalYield`, `StuckPieces`, `StuckSeconds` and `EmptySeconds` do.
- Whether the 4 floppies per safe is exact (the cap is read; the number is inferred from its name).
- Item ids: the notes give power cell 8668, floppy 8666 and RAM 8670 as unlock item ids, but another read gives
  `Actor_PowerCell` 8669, `Actor_Floppy` 8667 and the Power Press 8670. They may be different id spaces, but this
  is not reconciled, so no ids are used above.
- How the oxygen zone and the Battery relate.
- How baked pieces sleep, wake or break (`Owner`, `NextKey`, `Overrides`, link thresholds), and why some stacks
  hang in the air until the player is near (Observed, mechanism unknown).
- How a changed crane price or an added crane's unlock plays in game.
- How a level with more scrap than 241,737 plays and runs.
- What the "L2" buildings are.
- Whether a piece in the running game collides as one box, as the code reads (F-207), and how the editor should
  place pieces and safes by the shape model (issues #23 and #24).
