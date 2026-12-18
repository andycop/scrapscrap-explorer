# Game facts register

This is the register of proven facts about the game SCRAPSCRAP, kept so that people and AI agents working on the
editor build on evidence and not on assumptions. Only facts with evidence are in the tables; everything else is in
"Open questions" or is left out. Anyone may add a fact or challenge one, and the rules for that are below.
[game.md](game.md) is the readable overview and [manual.md](manual.md) describes the editor.

## The evidence rule

A fact about the game is accepted only with one of three kinds of evidence.

| Kind | Meaning | What the evidence column must say |
|---|---|---|
| READ | The value is in the game's files. | The file, the class and the field, with the value. |
| MEASURED | A script that can be rerun gives it. | What was measured, on what data. |
| SEEN | Observed in the running game. | The kind of game (normal or all-upgrades start), the level, and the date. |

The scripts that back MEASURED facts live in `evidence/` (see its README); a new MEASURED fact should come with one.

Anything else is not a fact. It goes in "Open questions" or is left out. Agreement between two AI agents is not
evidence. A fact that later fails to reproduce is removed or moved to "Disproved", with what replaced it.

## Build the facts were established on

Steam build 27323992, Linux, December 2026. A fact may differ on another build or platform. Where a row says
something else (for example a different build), the row wins.

## How to add or challenge a fact

- Add: take the next free id (the highest F- id in this file plus one), add one row to the right table with all
  five columns filled in (id, fact, kind, evidence, date), and use only the three kinds above. Never renumber or
  reuse an id.
- Challenge: try to reproduce the fact from its evidence. If it fails, move it to "Disproved" in the same change,
  keep its id, and say what you found and what replaces it. If it cannot be reproduced but is not shown wrong, move
  it to "Open questions".
- A SEEN row is made by a person playing, not by an agent starting the game. Record the game kind, the level and the
  date.

## Scrap pieces and shapes

| Id | Fact | Kind | Evidence | Date |
|---|---|---|---|---|
| F-001 | The map's scrap is stored in layers in one baked asset; each piece record holds a template reference, a position, a rotation and half extents. | READ | sharedassets2.assets, `BakedWorldAsset` (piece records). | 2026-12 |
| F-002 | A piece's template holds its name, scrap yield, a yield override flag, an unbreakable flag, an HP override and a structure material. | READ | sharedassets2.assets, `SpawnableDefinition`: `_scrapCount`, `_overrideScrapCount`, `_unbreakable`, `OverrideHp`, `StructureMaterial`. | 2026-12 |
| F-003 | On the shipped map, resting pieces sit a median 2 mm from the ground when the collision shape is placed using the template's offset from the recorded position. | MEASURED | Resting pieces of the shipped map compared with the ground height, shape placed from the template shape and its local offset. Rerun: `evidence/shape_resting.py` (lowest 5% of each non-scalable template's layer 0 pieces, 12,037 pieces, overall median -0.0021 m; a box centred on the record gives -0.085 m). | 2026-12 |
| F-004 | The safe templates have box collision shapes with half extents x 0.8239, z 0.5794 (Large) and x 0.6212, z 0.5794 (Small); the Large shape has a local offset of y 0.934. | READ | sharedassets2.assets, `SpawnableDefinition` ids 8769 (Large) and 8770 (Small): box half extents and shape local offset. Printed by `evidence/shape_resting.py`. | 2026-12 |
| F-005 | Template box half extents across the shipped pieces range from about 0.04 to about 3.8 m. | READ | sharedassets2.assets, `SpawnableDefinition` box half extents, all templates. Printed by `evidence/shape_resting.py` (single-box templates, 0.037 to 3.846 m). | 2026-12 |
| F-006 | The shipped map has 246,106 pieces: 241,737 loose, 4,349 in buildings and 20 safes (one piece each). | MEASURED | The editor's export of the baked records for build 27323992; the three counts sum exactly to 246,106. Rerun: `evidence/map_totals.py` (totals of the editor's base export). | 2026-12-13 |
| F-007 | Total scrap on the shipped map is 256,829: loose pieces 252,440, building pieces 4,349, safes 40. | MEASURED | Sum of `_scrapCount` over the baked pieces of the shipped map (the building and safe terms are one scrap per piece and 2 per safe). Rerun: `evidence/map_totals.py`. | 2026-12-13 |
| F-008 | There are 83 buildings (groups of pieces joined by links): 40 Slum huts, 31 Watching posts, 12 Containers; 79 of them carry loose pieces resting on them, 24,522 pieces in all. | MEASURED | Grouping of pieces by links in the editor's export of the shipped map. The grouping is the editor's rule, the counts are measured with it. Rerun: `evidence/map_totals.py` (83 building objects by type; riders are the non-structure pieces of `foundations.npz`, 24,522 on 79 buildings). | 2026-12-13 |
| F-009 | The three shipped cranes sit at different heights relative to the ground: tower -0.34 and pad -0.04 for one, -0.30 and -0.31 for another, -0.49 and -1.05 for the third. | MEASURED | Pristine level2, the three crane objects against the ground height under them. Rerun: `evidence/crane_geometry.py`. | 2026-12-13 |
| F-182 | On the same level and game as F-181, the heap of 60 loose pieces looked good to the project owner. | SEEN | New normal game, Linux, Steam build 27323992, level compass-test (built with editor commit 5ffcda8). The project owner's words: "SE heap looks good"; the level's only heap is at the SW point, so the remark is taken as that heap. | 2026-12-14 |
| F-185 | On the seven-cranes example built with editor commit cb597a1, the project owner saw, "directly south, top of a hill", "a tall tower with floating scrap - looks like an unlikely pile with some definetley floating", and said of the other piles: "the rest of the piles look fine. they are possibly slightly flatter." | SEEN | New normal game, Linux, Steam build 27323992, level seven-cranes (the editor's example, built with editor commit cb597a1). The quotes are the project owner's words. | 2026-12-15 |
| F-187 | On the compass-test level built with editor commit ff48c8f, a large pile of poured scrap south-south-west of the base had half of it, through the centre, inside the editor's painted physics area. In the game the painted half sat well stacked; the other half of the same pile had hollows that could be seen into, with unsupported scrap. | SEEN | Normal game, level compass-test (the project owner's own, with the physics brush painted over half of the pile), build installed 2026-12-17 21:47. The project owner's words: "one half of the pile looks well stacked in the game, the other half has hollows you can see into with unsupported scrap"; "the painted half was the well stacked one". Whether the game was newly started is not recorded. | 2026-12-17 |

## Conversion and currencies

| Id | Fact | Kind | Evidence | Date |
|---|---|---|---|---|
| F-020 | The Scrap Press turns 10 scrap into 1 trash cube. | READ | resources.assets, Scrap Press `ActorRecipeMachine`: `InputKind` 0 (scrap), `RequiredCount` 10, output `Actor_TrashCube`. | 2026-12 |
| F-021 | The Power Press turns 3 trash cubes into 1 power cell and also outputs a tower cube. | READ | sharedassets2.assets, Power Press (id 8670): `InputKind` 1 (cube), `RequiredCount` 3, output `Actor_PowerCell`, `TowerOutput` `Actor_TowerCube`. | 2026-12 |
| F-022 | The level cleanup counts 10 scrap per cube. | READ | level2, `LevelScrap._cleanup.ScrapsPerCube` 10. | 2026-12 |
| F-023 | Scrap per power cell is 30 and the shipped map holds about 8,561 cells of scrap if every piece is pressed. | READ | Arithmetic on read values: 256,829 (F-007) divided by 10 (F-020) divided by 3 (F-021) is 8,560.97. | 2026-12-13 |
| F-024 | About 3 tower cubes are made per power cell, and the game counts scrap into cubes this way. | MEASURED | A full-game save file: `towerNext` 25,632 cubes plus `lostScrap` 422 scrap is within 0.1 percent of the 25,682 cubes that 256,829 scrap gives at 10 per cube. Rerun: `evidence/save_keys.py` on the full-game save (25,632 + 422/10 = 25,674 cubes against 25,682.9, 0.03 percent apart). | 2026-12-13 |
| F-025 | The compacting robot batches 10 and cooks for 3 seconds. | READ | `Robot_TrashCompact`: `BatchCount` 10, `CookSeconds` 3. | 2026-12 |
| F-026 | Level cleanup settings: `CompleteAt` 0.995, `SlackCubes` 5, `NominalYield` 1, `StuckPieces` 64, `StuckSeconds` 120, `EmptySeconds` 5. | READ | level2, `LevelScrap._cleanup`. What they do is not known (see Open questions). | 2026-12 |
| F-027 | Reboot upkeep exists as data: `StartPower` 10, `LastUnitRam` 2, staged upkeep Solo 5, Duo 9, Trio 13 per 10 minute stage, with floppies 2, 3, 4. | READ | level2, `LevelScrap._noRebootUpkeep`. It is a running cost, not a purchase. | 2026-12 |
| F-028 | A full play-through of the shipped game collected about 7,000 power cells and about 21,000 tower cubes (3 per cell). | SEEN | Full play-through of the shipped map; whether the all-upgrades start was used is not stated; date not recorded. | not recorded |

## Tower and ending a level

| Id | Fact | Kind | Evidence | Date |
|---|---|---|---|---|
| F-040 | The skill tree has satellite uplink gates at 80, 700 and 2,000 tower cubes. | READ | level2, `SkillTreeManager._signalGates` = 80, 700, 2000. | 2026-12 |
| F-041 | The game's own text says the gates count trash tower cubes, that the tree stops selling when the tower reaches the next gate until the player scans the satellite from the top of the tower, and that reaching the first gate unlocks Warp to Top. | READ | level2, `SkillTreeManager` tooltip text ("Trash tower cubes before each satellite uplink, ascending ... Reaching the first one also unlocks Warp to Top on the tower."). | 2026-12 |
| F-042 | No onboarding quest has a tower objective, and a normal-game save had the quest complete while Warp to Top was still locked. | READ | level2 quest data (no tower objective); a normal-game save file with `questComplete` true and the warp locked. | 2026-12 |
| F-043 | `TrashTowerBreakSequence` has `_floors` 125 and `_chunkWidth` 4.0; its tooltip calls it the spire height of the ending animation's tower, built the way the real tower grows. | READ | level2, `TrashTowerBreakSequence._floors`, `_chunkWidth`. | 2026-12 |
| F-044 | The tower's top is a spire 2 cubes wide that widens the rows beneath once it is about 15 floors tall; the constants are `TIP_WIDTH` 2, `SPIRE_FLOORS` 15, `RING4_FLOORS` 20, `RING6_FLOORS` 25. | READ | Game tower constants as recorded in game.md; the class that holds them was not recorded in the source. | 2026-12 |
| F-045 | The game draws at most 16,000 tower cubes. | READ | Pool capacity and a log string in the game, as recorded in game.md; the class was not recorded in the source. | 2026-12 |
| F-046 | Warp to Top became available when the tower was about 16 rows (two rows of 4 x 4 below, the rest 2 x 2), at about 42 percent cleaned. | SEEN | Normal game, 2,000 piece test level with a moved base. | 2026-12-13 |
| F-047 | New tower cubes went to the wider base rows once the spire was built. | SEEN | Normal game, 2,000 piece test level with a moved base. | 2026-12-13 |
| F-048 | The ending was triggered from the tower top with the level at 100 percent cleaned, after the last few cubes were pushed through the Power Press. | SEEN | Normal game, 2,000 piece test level with a moved base. | 2026-12-13 |
| F-049 | The ending can only be triggered by warping to the top; a level cleaned to 100 percent without the warp could not be ended. | SEEN | Normal game, 400 piece level, earlier than 2026-12-13 (exact date not recorded); the warp requirement agrees with the 2,000 piece test level on 2026-12-13. | 2026-12-13 |
| F-050 | A full play-through ended with a tower 12 x 12 at the base narrowing to 4 x 4 at the top, thousands of rows tall. | SEEN | Full play-through of the shipped map; whether the all-upgrades start was used is not stated; date not recorded. | not recorded |
| F-051 | With the base moved, the tower, Warp to Top and the ending worked in a normal game. | SEEN | Normal game, 2,000 piece test level with a moved base. | 2026-12-13 |

## Saves

| Id | Fact | Kind | Evidence | Date |
|---|---|---|---|---|
| F-060 | A save is gzip-compressed JSON with a field `destroyedKeys`, a sorted, delta-encoded list of numeric keys. | MEASURED | Decoding two save files. Rerun: `evidence/save_keys.py`. | 2026-12-13 |
| F-061 | A full-game save has 246,106 destroyed keys, one per piece of the shipped map. | MEASURED | Decoding the full-game save; the count equals F-006. Rerun: `evidence/save_keys.py`. The count does not depend on how the keys are decoded (see Open questions). | 2026-12-13 |
| F-062 | The keys are not plain 0-based piece indexes: a save with 400 keys has a largest key of 351,970, above the piece count. | MEASURED | Decoding that save and comparing with 246,106 (F-006). Rerun: `evidence/save_keys.py`. Rests on the 400-key save only; the full-game save decodes to values above 2^32 (see Open questions). | 2026-12-13 |
| F-063 | A saved game loaded after its level was rebuilt with 1,000 more pieces showed the added pieces, with no new game needed. | SEEN | Normal game, test level rebuilt with 1,000 more pieces. | 2026-12-13 |
| F-169 | A save is gzip JSON and a progression log (`scrap-progression-N.json`, next to it) is plain JSON; both carry `version` 3. | MEASURED | Reading three saves and three logs: one normal full game, one all-upgrades game on a 400-piece edited level, one all-upgrades game on a full-size edited level. Rerun: `evidence/save_fields.py`. | 2026-12-13 |
| F-170 | A save has `playSeconds` (float, in-game play time), and its progression log carries the same value in its header; the two are equal in all three pairs. Events in the log carry `t` in the same play seconds, sorted. | MEASURED | Same three saves and logs. Rerun: `evidence/save_fields.py` (prints "playSeconds equal" when a save and its log are passed together). | 2026-12-13 |
| F-171 | A `cleanup` event in the log has `amount` in per mille of cleanup (1 to 1000) and `held` as the tower cubes at that moment, so the play second of a milestone can be read to the resolution of the events. In a normal full game the first event at 1000 per mille is at 32,085 s; in the 400-piece all-upgrades game at 23.6 s; the full-size all-upgrades game, at 63.6 percent, has none. The first event with at least 80 cubes (105 held) was at 8,753 s in the full game and at 32.2 s in the full-size all-upgrades game. | MEASURED | Same logs. Rerun: `evidence/save_fields.py`. That `held` is tower cubes rests on the 400-piece game (last `held` 33 and `towerNext` 33) and is near in the others (16,083 against 16,224 at the last event). | 2026-12-13 |
| F-172 | A save has a boolean `newGamePlus`: false in the normal full game, true in both all-upgrades games. `signalDownloads` 3 and `pcLevel` 7 are in all three saves, so they do not tell the modes apart in a finished game. | MEASURED | Same three saves. Rerun: `evidence/save_fields.py`. Only one normal game was available. | 2026-12-13 |
| F-173 | The only start time anywhere is `startedUtc` in the progression log header, one UTC text stamp. The save has no time field other than `playSeconds`, and log events have no wall-clock field. | MEASURED | Same files; the script lists string fields matching start, creation or date and the event keys. Rerun: `evidence/save_fields.py`. | 2026-12-13 |
| F-174 | The only level identity in a save is `bakeHash`, and it has the same value in a shipped-map save, a 400-piece edited level save and a full-size edited level save, so it does not tell levels apart. No level name, piece total or seed field exists in the save or the log; `gameVersion` (text) is in the log header only. | MEASURED | Same three saves. Rerun: `evidence/save_fields.py` (prints the distinct `bakeHash` values over the saves given). | 2026-12-13 |
| F-175 | No field is named as an ending. `upkeep.ended` is false in all three saves, including the two that reached 100 percent cleanup. | MEASURED | Same three saves. Rerun: `evidence/save_fields.py`. | 2026-12-13 |
| F-176 | Neither file has a checksum or signature field. The save's only integrity data is the gzip trailer, which protects against corruption, not editing. | MEASURED | Same files; the script lists fields named like a checksum or signature (none). Rerun: `evidence/save_fields.py`. | 2026-12-13 |

## Puzzles, relics and safes

| Id | Fact | Kind | Evidence | Date |
|---|---|---|---|---|
| F-070 | There are 14 puzzle terminals under `Level/Puzzle`, each with its own game class (CableMatch, ClimbSequence, Elementals, FlowConnect, GaugeSync, HelixJump, IceSlide, Labyrinth, LoopMark, OrderSwitch, SimonSays, StackerBridge, TimingSlots, WhackMole). | READ | level2, `Level/Puzzle` scene objects and their classes; the full table is in game.md. | 2026-12 |
| F-071 | Every puzzle gives 2 RAM and 2 floppies. | READ | All 14 puzzle scripts: `_ram` to `Actor_Ram`, `_ramCount` 2, `_floppy` to `Actor_Floppy`, `_floppyCount` 2. | 2026-12 |
| F-072 | A puzzle is worked from within 3.5 and locks when solved; the timings are `_winExitDelay` 0.2, `_solvedDelay` 0.3, `_startGrace` 0.25. | READ | Puzzle scripts: `_interactRange` 3.5, `_lockWhenSolved` 1, and the three timing fields. | 2026-12 |
| F-073 | The `_onSolved` event has no persistent calls on the CableMatch puzzle (the only one printed in full). | READ | level2, `CableMatchPuzzle._onSolved`. | 2026-12 |
| F-074 | A puzzle terminal's collider reaches only 0.53 to 0.54 m from its root. | MEASURED | Collider extents of the `Puzzle_*` roots in pristine level2. Rerun: `evidence/collider_reach.py`. | 2026-12-13 |
| F-076 | A puzzle placed by its lowest collider sank about 0.5 m into the ground. | MEASURED | Measured on SimonSays when its lowest collider was put on the ground. Rerun: `evidence/puzzle_sink.py` on a built level (collider lowest -0.03 m, mesh lowest -0.53 m against the ground at the centre). Needs a built level folder; the pristine scene alone cannot show the sink. | 2026-12-13 |
| F-077 | One puzzle terminal moved off its building sat partly sunk into the ground. | SEEN | Normal game, 2,000 piece test level. | 2026-12-13 |
| F-078 | There are 18 relics under `Level/Relic`; each has a `RelicSpawnVolume` whose `_fsm` points to a definition (ids 8700 to 8717) with the in-game name, bonus text and numbers. Relics have no price. | READ | level2 `Level/Relic`; sharedassets2.assets relic definitions; the full table is in game.md. | 2026-12 |
| F-079 | The relic scene roots in level2 hold no colliders. | MEASURED | Collider search of the `ActorRelic_*` roots in pristine level2. Rerun: `evidence/collider_reach.py` (18 relic roots, 0 collider points). | 2026-12-13 |
| F-081 | There are 20 safes, each one piece, from template `SD_DiskSafe_Small` or `SD_DiskSafe_Large`; the two differ only in size and mesh. | READ | sharedassets2.assets, templates 8770 and 8769; all other fields identical. | 2026-12 |
| F-082 | A safe has `Integrity` 250 and `MaxHitDamage` 25 (at least 10 hits), gives 2 scrap, and is breakable. | READ | Safe templates: `Integrity`, `MaxHitDamage`, `_scrapCount` 2 with override on, `_unbreakable` 0. | 2026-12 |
| F-083 | A broken safe bursts into `SD_FloppyDisk` pieces with `PackCap` 4 and `PackBurstShare` 1.0 (pickup delay 0.12, interval 0.05). | READ | Safe templates, `_breaksInto`: `Pack`, `PackCap`, `PackBurstShare`, `PackPickupDelay`, `PackPickupInterval`. | 2026-12 |
| F-084 | Eighteen of the 20 safe centres lie inside some building's footprint box; two (Safe Small 13 and Safe Large 20) lie in none. The boxes are coarse. | MEASURED | Safe centres against building oriented boxes in the editor's export of the shipped map. Rerun: `evidence/map_totals.py`. | 2026-12-13 |
| F-085 | A safe placed by editor 1.1.0 floated 1 to 2 m above the ground. | SEEN | Normal game, 2,000 piece test level. | 2026-12-13 |
| F-177 | On the shipped map every puzzle is under a pile: the tallest pile in a 7 m window is 2.73 m (CableMatch, lowest) to 16.95 m (ClimbSequence). The window maximum can overstate the cover over the exact spot. | MEASURED | The editor's export of the shipped map (base data format 4), pile height above ground in a 7 m window around each of the 14 puzzles, pile tops taken from each piece's template shape and offset (F-003) where the editor uses them (`tools/shapes.py`, EXPORT) and from the record box elsewhere. Rerun: `evidence/map_totals.py` prints the stored values; the measurement lives in the editor's export code (`editor/export_base.py`, `orig_cover`). Replaces F-075. | 2026-12-13 |
| F-178 | Relics on the shipped map are not buried: the Speed relic has 0.85 m and CompactBot 1.39 m of pile over it. | MEASURED | Same export as F-177. Rerun: `evidence/map_totals.py` prints the stored values. Replaces F-080. | 2026-12-13 |
| F-179 | The 20 safe records store their half extents in two forms. Three (keys 352350, 352351, 352353) store the template's box half extents (Small x 0.6212, y 1.0705, z 0.5794; Large x 0.8239, the same y and z); the other 17 store those half extents grown by the template's shape offset (y 1.0705 + 0.9341 = 2.0046, x and z by under 1 mm). Both safe templates have a shape local offset of y 0.9341. | READ | sharedassets2.assets (pristine), `BakedWorldAsset` `_entries[].Pieces[].Extents` of the safe keys, against the safe templates' `SpawnableBodyTemplate` `boxHalfExtents` and `shapeLocalOffset` (ids 8769, 8770). Printed by `evidence/seat_clearance.py --safes`. | 2026-12-14 |
| F-180 | On a level with five copies of one object per compass point at stepped heights (safes, including the copies of record 352350 of F-179; puzzle terminals; four kinds of loose piece), the owner judged every station correct against the editor's model of where the template's collision shape (with its offset) meets the ground (the model column given to him); he gave no rung number per station. By the owner's note, orientation is what makes some of them seem to float. | SEEN | New normal game, level ladder-test (a hand-edited build of editor commit 5ffcda8), Linux, Steam build 27323992. The owner's words: "all correct with a couple of notes. object orientation is the factor that makes some of them seem to 'float'"; no rung number per station was given. | 2026-12-14 |
| F-181 | On level compass-test built with editor commit 5ffcda8 (before the change of issue #46), with one object at each compass point 30 m from the base centre, the project owner saw: the large safe at N, on flat ground, "slightly sunk into ground"; the small safe at NE (record 352350, one of the three of F-179) "floats about half the height of the safe off the ground - maybe .25-.5m"; the small safe at E, turned 45 degrees, "on the ground"; the puzzle terminal at SE "on ground". | SEEN | New normal game, Linux, Steam build 27323992, level compass-test (the editor's compass-test example, built with editor commit 5ffcda8). The quotes are the project owner's words. | 2026-12-14 |
| F-184 | On level compass-test built from the fix of issue #46, the project owner said of the first build (commit b2d2fbd) "all of them work"; the only issue was the S row of single loose pieces: "the keyboard, printer, and wheel hub are almost buried. only a little bit is visible". Of a second build (commit 14e839c, single pieces sunk at most half their height) the project owner said "the S row looks better now", with no detail on the other stations. | SEEN | New normal game, Linux, Steam build 27323992, level compass-test built twice from the issue #46 fix branch (commits b2d2fbd and 14e839c). The quotes are the project owner's words. | 2026-12-14 |

## Cranes

| Id | Fact | Kind | Evidence | Date |
|---|---|---|---|---|
| F-100 | There are 3 shipped cranes under `Level/Cranes`; each costs 7 power cells and 1 RAM to unlock (21 and 3 in all). | READ | level2, `CraneView._powerCost` 7 and `_ramCost` 1 on all three. Printed by `evidence/crane_geometry.py`. | 2026-12 |
| F-101 | The shared crane settings are `MastHeight` 18.0, `JibLength` 40.0, `MinSlide` 3.2, `CableLength` 35.0, `CableHigh` 5.0, `HangClearance` 2.0, `HangJumbleDown` 2.6, `HangSpacing` 1.05, `CounterJibLength` 6.5, `HomeSlide` 3.2. | READ | sharedassets2.assets, `ActorCrane` "Actor_Crane" `_config`. Printed by `evidence/crane_geometry.py`. | 2026-12 |
| F-102 | The automatic crane settings are `AutoMinPieces` 10, `GrabCount` 100, `AutoPadClearance` 4.0, `GrabRadius` 6.0, `AutoRecheckSeconds` 2.0. | READ | Same `ActorCrane._config`. `AutoPadClearance` is the only pad-distance field of the auto crane. Printed by `evidence/crane_geometry.py`. | 2026-12-13 |
| F-103 | The shipped pads are 31.5, 44.1 and 42.6 m from their towers (horizontal, in the tower's frame). | MEASURED | Pad and tower positions in pristine level2. Rerun: `evidence/crane_geometry.py`. | 2026-12-13 |
| F-104 | The Auto Crane skill skips any crane that is not unlocked while its cost is above 0. | READ | Skill and crane unlock data as recorded in game.md; class and field not recorded in the source. | 2026-12 |
| F-105 | Crane unlock data holds `PowerCost`, `RamCost` and `Unlocked`. | READ | level2, `CraneUnlock`. | 2026-12 |
| F-192 | The three shipped cranes have the same foot. In the frame of the crane's root (x right, z forward, y up, metres): a base plate box collider from x -2.56 to 3.00, z -2.19 to 2.63, y -0.07 to 0.41; the control desk in front of it, whose mesh bounds and colliders reach to z 4.57 and x -1.69 to 1.69; over all of them the outline is x -2.59 to 3.02, z -2.29 to 4.57 (5.61 by 6.86 m, centre x 0.214, z 1.138). No collider or visible mesh of a crane reaches lower than 0.07 m below the root. Every collider in a crane's subtree is a `BoxCollider` (32 each). In the shipped map the plate's underside is 0.30 to 0.68 m, 0.22 to 0.45 m and -0.20 to 0.56 m under the ground at the tile samples under the outline (so on the third, on sloping ground, 0.20 m above it at one side). The `DumpPad` child holds a flat mesh about 4.4 m square (5.0 m on the third) whose `MeshRenderer` is stored switched off (`m_Enabled` 0), and no collider. | MEASURED | Pristine level2: non-trigger `BoxCollider` boxes and `MeshFilter` mesh bounds (`m_LocalAABB`, boxes of whole meshes) of active objects under each `Level/Cranes` child that reach below 3 m above the root, and the core terrain tile's samples inside the outline. Rerun: `evidence/crane_base.py`. | 2026-12-18 |
| F-193 | With the editor's experimental Foundation "rest" giving each crane a level pad made from the level's own ground under its foot, a shipped crane placed on a 25 degree sculpted slope stood with its base level on the pad, nothing hanging or buried. A second shipped crane, which by the editor's figures sat 0.08 m lower on its pad than the others, showed no visible difference. Whether a crane on such a pad picks up and drops scrap was not tested (the level has no scrap). | SEEN | Normal game, level foundation-test-cranes (cleared flat map at -18.2 m, the three shipped cranes 50 m from the base: north on flat ground, east on a 10 degree slope, west on a 25 degree slope; no buildings, no scrap), built on a work branch with footing rule 6 and installed 2026-12-18 18:43. The project owner: "I think that works"; asked whether the west crane's base was level on its pad with nothing hanging or buried: "yes it was level"; asked whether Crane (2) sitting lower showed: "not at all". | 2026-12-18 |

## Prices

All prices are READ from resources.assets, `StatUpgradeConfig` "StatUpgrades" (path 2873), decoded by the editor's
research script; sums are arithmetic on the read lists. Per-level lists are in game.md. Which price system the shop
charges is not verified (see Open questions).

| Id | Fact | Kind | Evidence | Date |
|---|---|---|---|---|
| F-120 | Player upgrades cost 1,511 power cells in all; for example damage is 5 levels at 1, 3, 6, 11, 17. | READ | `StatUpgradeConfig`: damage, attack, speed, stamina, battery, scrap, cube, chain, auto_collect. | 2026-12 |
| F-121 | Scrap and cube capacity each have 10 levels (1, 3, 6, 11, 17, 23, 29, 34, 57, 172). | READ | `StatUpgradeConfig` prices; skill assets `Skill_ScrapCapacity` and `Skill_CubeCapacity`. | 2026-12 |
| F-122 | Player abilities cost 894 power cells in all (ground_pound and shockwave_swing 287 each). | READ | `StatUpgradeConfig`: compact through scanner. | 2026-12 |
| F-123 | The four mega unlocks cost 1,000 power cells each (4,000), gated by `_megaUnlockShare` 0.95. | READ | `StatUpgradeConfig`: mega_magnet, mega_black_hole, mega_compact, mega_robot_battery; `_megaUnlockShare` 0.95. | 2026-12 |
| F-124 | Robot upgrades cost 85 floppies in all and machine upgrades 24 (per-level prices are not recorded). | READ | `StatUpgradeConfig` tab totals. | 2026-12 |
| F-125 | The PC levels (SCRAP OS) cost 0, 2, 2, 4, 4, 5, 6 RAM for versions 1.0 to 7.0, 23 RAM in all, no power cells or floppies. | READ | `StatUpgradeConfig` PC levels. | 2026-12 |
| F-126 | Buying everything costs 6,405 power cells (4,000 of them mega unlocks), 23 RAM and 109 floppies, before crane prices. | READ | Sum of F-120, F-122, F-123, F-124, F-125. Crane prices (F-100) are extra. | 2026-12 |
| F-127 | The skill tree data holds a second, older price system: 152 `SkillTreeNode` entries (134 resolved, 14 disabled, 4 unresolved) whose `cost` fields total 4,945, `duoCost` 5,993, `trioCost` 7,430, `ramCost` 19. | READ | resources.assets and level2 `SkillTreeNode`, summed over enabled nodes by the editor's economy script. | 2026-12 |
| F-128 | The skill tree `cost` for damage levels 1 to 5 is 1, 2, 3, 14, 22, which differs from the stat prices 1, 3, 6, 11, 17. | READ | `Skill_PlayerDamage` tiers 1 to 5 against `StatUpgradeConfig` damage. | 2026-12 |

## Map, base and player

| Id | Fact | Kind | Evidence | Date |
|---|---|---|---|---|
| F-140 | Everything of the base hangs under `Level/Base`: house, machines, robot dock, `TrashTowerMarker`, oxygen zone and `PlayerSpawn`. Three objects outside it move with it: `TowerTopPoint`, a radiance volume and a probe placement area. | READ | level2 scene hierarchy. | 2026-12 |
| F-141 | The base origin is x -12.91, height -19.21, z -13.56. | READ | level2, `Level/Base` transform. Printed by `evidence/base_extent.py`. | 2026-12-13 |
| F-142 | The base house reaches 18.47 m (farthest collider corner) to 18.93 m (farthest object origin) horizontally from the base origin. | MEASURED | Box colliders and object origins under `Level/Base` in pristine level2. Meshes were not measured. Rerun: `evidence/base_extent.py`. | 2026-12-13 |
| F-143 | The Scrap Press and Power Press are base machines (`ActorRecipeMachine`, two of them). | READ | level2 and resources.assets, `ActorRecipeMachine`. | 2026-12 |
| F-144 | The player's maximum ground angle is 45 degrees. | READ | sharedassets2.assets, `ActorPlayer` "Actor_Player" `_motor.MaxGroundAngle` 45.0. | 2026-12-13 |
| F-145 | `Level/WorldCollider` has four box colliders whose inner faces are at x = plus and minus 300 and z = plus and minus 300 (y 0 to 1000), and the box colliders block the player. | READ | level2, `Level/WorldCollider`: 4 box colliders (x boxes centred at plus and minus 350 size 100, z boxes likewise); `Box3DStaticBoxCollider._playerBlocker` is 1 on the `Level/WorldCollider` object (so on its four boxes) and 0 on the three other Box3D components in the scene (ScrapyardSign, Machine_Magnet colliders, Base_House blockers), which are different objects. Printed by `evidence/terrain_wall.py`. | 2026-12-13 |
| F-146 | The core terrain tile spans x -327.0 to 273.0 and z -337.0 to 263.0 (600 m), so the wall is 27 m outside the left edge and 37 m outside the bottom edge and lies inside the tile on the right and top. | MEASURED | `TerrainHeightmap` origin and scale (0.5859375 x 1024) of the core tile against F-145. 8 vista tiles surround it. Rerun: `evidence/terrain_wall.py`. | 2026-12-13 |
| F-147 | The core terrain stores heights from -140.62 to 559.38 m; the shipped ground spans -47.9 to 118.9 m. | MEASURED | Core tile `m_Scale.y` 700, origin y -140.6233, raw int16 divided by 32766. This is what the files can store, not what the game tolerates. Rerun: `evidence/terrain_wall.py`. | 2026-12-13 |
| F-148 | The shipped game has 44 cliffs under "Cliff Curves", each with a spline, a `CliffCurve` and a `CliffWalls` collider. | READ | level2, "Cliff Curves". | 2026-12 |
| F-164 | Crane relays work: one crane's pad can lie in another crane's reach and the load is passed on. | SEEN | Reported by the project owner on 2026-12-13; date of play, level and mode not recorded. | 2026-12-13 |
| F-165 | A game with all 44 cliffs removed plays fine. | SEEN | Reported by the project owner on 2026-12-13; date of play, level and mode not recorded. | 2026-12-13 |
| F-166 | The player spawns facing the terminal in the base, every time the project owner has played. | SEEN | Reported by the project owner on 2026-12-13; date of play, level and mode not recorded. | 2026-12-13 |
| F-167 | A new player in a normal game has very little stamina, so a level needs scrap near the base (reachable while the player stands in the base's recharge zone), not on it. On the shipped level, scrap to the west and south of the base is within reach from the recharge zone. | SEEN | Reported by the project owner on 2026-12-13; date of play, level and mode not recorded. Normal game. | 2026-12-13 |
| F-168 | In an all-upgrades (overcharged) game any amount of scrap can be completed, because the player starts with every ability unlocked, including Warp to Top. | SEEN | Reported by the project owner on 2026-12-13; date of play, level and mode not recorded. All-upgrades game. | 2026-12-13 |
| F-183 | In a new normal game, straight ahead when the player spawns is north, which is up on the editor's map. | SEEN | New normal game, level rt-1-2-0 (base not moved). The project owner's words: "straight ahead when I spawn is North and 'up' on our maps". | 2026-12-14 |
| F-188 | On level seven-cranes the ground in the game is jagged in two places beside buildings: north of Crane (3), west of Slum hut 2 and the puzzle box; and in the south-west, where very tall spikes are clustered around a set of buildings. On level Desolate-Spiral there are artifacts in the ground around buildings that the project owner judged realistic. | SEEN | All-upgrades (overcharged) games, 2026-12-18. seven-cranes built 10:00 at editor commit 07140a6 (foundation "original") and installed 10:09: the owner marked the first place with Crane (3)'s drop-off pad (x 26.4, z -8.6); of the second: "the very tall spike to the southwest is a similar artifact I think", "they are clustered around a set of buildings"; and "the spikes are clearly visible in the map now I know what to look for" (the editor's map). Desolate-Spiral built 09:25: "I found some artifacts around buildings, but they looked more realistic so actually worked". The editor's own ground for that seven-cranes build has a 13 m drop within 3 m at the first place and one height sample about 21.6 m above its neighbours at x -157.7, z -155.4. The cause in the game is not established by this row. | 2026-12-18 |
| F-189 | With the level setting Foundation "surface" (a flat pad from the level's ground, the building lifted until its deepest piece just touches the pad, nothing carried from the shipped map), on flat ground, five of eight test buildings stood whole and three lost pieces or collapsed: NW Slum hut 25 stood (3 panels); N Slum hut 22 stood (3 panels in an L); NE Container 8 stood; E Slum hut 20 stood; SW Container 2 stood whole; W Slum hut 8 lost some vertical panels; S Slum hut 18 collapsed with 2 panels left standing; SE Watching post 9 collapsed entirely. | SEEN | Normal game, level foundation-test (blank flat map at -18.2 m, eight bare buildings 36 to 52 m from the base, no scrap), built 2026-12-18 17:18 with footing rule 4 and installed 17:18. The project owner's words: "nw - standing, 3 panels, w some vertical panels fell, sw all standing, s collapsed 2 panels standing, se all collapsed, e standing, ne standing, n standing 3 panels in an l". The editor's own figures for that level put the three that fell as the ones with the most pieces left hanging above the pad after the lift (W 18 pieces up to 4.2 m, S 13 up to 7.5 m, SE 13 up to 4.8 m; SW 10 up to 1.2 m; the other four at most 0.3 m): a match in this one test, not an established cause. Repeated the same day with a physics area of 448 m2 painted away from every building (built and installed 17:24; the build's physics step moved 0 pieces in both builds, as it only takes loose scrap and the level has none): the owner saw "no difference". | 2026-12-18 |
| F-190 | With the level setting Foundation "original", on the same eight buildings at the same places as F-189, all eight stood. The ground the buildings brought with them showed as ripples in the flat plain around them and not under them: the buildings sat at the level of the plain, except one that sat slightly high on a small mound. | SEEN | Normal game, level foundation-test-original (blank flat map at -18.2 m, the eight bare buildings of F-189 36 to 52 m from the base, no scrap), built 2026-12-18 17:27 with footing rule 4 and installed. The project owner's words: "it is like there is a defomation around the building, they are for the most part actually sitting on the level of the flat plain but with odd ripples in the landscape around them. one sites slightly high on a small mound, but that is the only one. NONE of the deformed ground is under the actual buildings."; "all eight stood". Which building sat on the mound was not recorded. The difference from F-189 in the build is that the buildings were not lifted, so every piece kept its depth in the ground. | 2026-12-18 |
| F-191 | With the editor's experimental Foundation "rest" (on a work branch: nothing brought from the shipped map, a level pad made from the level's own ground, buildings not lifted), the eight bare buildings of F-189 were placed first on a flat plain and on 10 degree slopes, then on ground the project owner sculpted. On the first the ground was essentially flat with very slight rippling around buildings. On the sculpted ground the placement worked; jagged ground could still be made, and it was where the pads cut and filled the sculpted ground. | SEEN | Game mode not stated (taken to be a normal game, as F-189 and F-190). Level foundation-test-rest, built and installed 2026-12-18 17:59 (as made) and 18:13 and 18:17 (after the owner moved the buildings out, sculpted, and moved them back). The owner's words: first "that is just about perfect. some very slight rippling around buildings, but essentially flat"; then "the building placement works, it is still possible to create jagged features, but now they happen where the user sees them and they follow the logic of how the building is being placed". Which buildings stood was not stated. The 18:17 build's own record gives pads cutting up to 11.6 m and filling up to 12.5 m, with banks up to 75 degrees at the pad edge. | 2026-12-18 |

## Game files

| Id | Fact | Kind | Evidence | Date |
|---|---|---|---|---|
| F-160 | level2 holds the scene (puzzles, relics, cranes, base, cliffs, ending controller, crane prices, tower break sequence). | READ | Contents of level2 inspected by the editor's research scripts. | 2026-12 |
| F-161 | sharedassets2.assets holds the scrap world, piece templates, safe templates, relic definitions, shared crane settings, the Power Press and the terrain height data. | READ | Contents of sharedassets2.assets inspected by the research scripts. | 2026-12 |
| F-162 | resources.assets holds the price table (`StatUpgradeConfig`), the skill assets and the Scrap Press. | READ | Contents of resources.assets inspected by the research scripts. | 2026-12 |
| F-163 | The pristine backup folder of the game's original files, an older backup copy and a built level folder are each about 0.9 GB (929,947,017 B and 924,723,652 B for the two backups; a built level was 931,595,238 B and changes with every build). The installed game's whole data folder is larger, about 2.8 GB. | MEASURED | Rerun: `evidence/folder_sizes.py` (sum of file sizes, equals `du -sb`) on `backup` and `backup-27292262` (exact), on the installed data folder (2.8 GB) and on a built level (931,595,364 B on 2026-12-13, 126 B more than first recorded). | 2026-12-13 |
| F-186 | The game ships the Box3D physics library: `scrapscrap_Data/Plugins/libbox3d.so` in the Linux build; `scrapscrap_Data/Plugins/x86_64/box3d.dll` and `box3d_d.dll` in the Windows build. The Linux library and `box3d.dll` report Box3D version 0.1.0 (`b3GetVersion`) and single precision (`b3IsDoublePrecision` false), and export the same 593 functions named b3...; `box3d_d.dll` reports 0.1.0 and double precision, and exports `b3CreateWorldDoublePrecision` in place of `b3CreateWorld`. | MEASURED | Rerun: `evidence/box3d_library.py` on the Linux game and on the Windows build of the same Steam build (27323992, depot 5279842). `libbox3d.so` (1,105,888 B, SHA-256 41c6a379fb5a...) loaded through ctypes: `b3GetVersion` 0.1.0, `b3IsDoublePrecision` false. `box3d.dll` (1,092,608 B, SHA-256 8197b94ad379...) and `box3d_d.dll` (1,097,728 B, SHA-256 b51b370b37d8...) cannot be loaded by Python on Linux, which reads their export names from their export tables; the same script run by Windows CPython 3.12.10 under Wine (Proton Experimental 11.0) on the same computer loads them: `box3d.dll` `b3GetVersion` 0.1.0, `b3IsDoublePrecision` false; `box3d_d.dll` 0.1.0, true. No Mac build was looked at. | 2026-12-16 |

## Disproved

| Id | Claim that was believed | What the evidence shows instead |
|---|---|---|
| X-001 | A scrap piece is a box centred on its recorded position. | The position is where the template shape is anchored with an offset (F-003, F-004); resting pieces fit with the offset. The editor up to 1.1.0 treated it as the centre. |
| X-002 | The onboarding checklist locks the ending. | No quest has a tower objective and a normal save had the quest complete with the warp locked (F-042). The warp unlocks at 80 tower cubes (F-040, F-041). |
| X-003 | The tower target is pieces divided by 10 minus 4. | The files hold no target formula (F-026). 20,606 would be the result for 246,106 pieces, not the 25,632 cubes a full-game save ended with. Replaced by an open question. |
| X-004 | 30 scrap per tower block. | 10 scrap per cube (F-020) and 3 cubes per cell (F-021): 30 scrap is per power cell, and each cube is one tower cube (F-024). |
| X-005 | 125 rows is the tower's height or a trigger for the teleport. | 125 is `TrashTowerBreakSequence._floors`, the ending animation's stand-in tower (F-043). The real tower is thousands of rows (F-050) and the warp unlocks at the first gate (F-041). |
| X-006 | Buying everything costs 6,289 power cells and 99 floppies (and the exporter's 4,965 cells and 21 RAM). | The current build gives 6,405 cells, 23 RAM and 109 floppies (F-126). 4,965 and 21 are close to legacy skill-tree sums that are 4,945 and 19 (F-127). |
| X-007 | There is no pickup within 10 m of a pad as a game rule. | The only pad-distance field of the auto crane is `AutoPadClearance` 4.0 (F-102). 10 m is an editor constant. |
| X-008 | Mac and Linux game files are byte identical. | Build 27292262 level2 differs in content hash between the two platforms, and sharedassets2.assets differs in size (908,093,364 B on Mac, 920,936,724 B on Linux). |
| X-009 | The shipped map has 40 safe pieces. | 20 safe pieces; 40 is their scrap (F-006, F-007). The apparent conflict between 241,737 loose pieces and 256,829 scrap is not a conflict. |
| X-010 | 0.8 m is a safe's footprint and 3.0 m is a puzzle's size. | The safe half extents are 0.6212 or 0.8239 by 0.5794 (F-004); the puzzle collider reaches 0.53 to 0.54 m (F-074); 3.0 m is only a margin under the interact range 3.5 (F-072). |
| F-075 | On the shipped map the tallest pile in a 7 m window over a puzzle is 2.73 m (CableMatch, lowest) to 16.69 m. | Those figures were measured on pile tops of boxes centred on the record position (X-001). With the template shape and offset (F-003) the same measurement gives 2.73 to 16.95 m; every puzzle is still under a pile (F-177). |
| F-080 | The Speed relic has 0.82 m and CompactBot 1.73 m of pile over it. | Measured on record-centred boxes (X-001). With the template shape and offset the export gives Speed 0.85 m and CompactBot 1.39 m; the relics are still not buried (F-178). |

## Open questions

Nobody has evidence for these yet. Each needs a read, a measurement or a play test, then a row above.

- How the destroyed keys of the full-game save are decoded: the first raw value is 4,294,967,297 and the decoded largest key is 4,294,968,822, above 2^32. The rule that fits the 400-key save (F-062) does not explain this, so the meaning of the keys is not understood.
- Where the tower target comes from (the level's cube target) and how `CompleteAt` 0.995 relates to it. A 1,000 piece level once showed 30 cubes as 29.7 percent (target 101), but the formula is not known.
- What `NominalYield`, `StuckPieces`, `StuckSeconds`, `EmptySeconds` and `SlackCubes` do.
- Whether the number of floppies per safe is exactly 4 (the cap is read, the number is inferred from the name); so the shipped floppy supply is 108 or something else.
- Which price system the shop charges: the stat prices (F-120) or the legacy skill tree costs (F-127).
- Why the editor's exporter once gave 4,965 cells and 21 RAM against 4,945 and 19.
- The two numbers for the press relics (`PressSpeed1` and `PressSpeed2`).
- How a relic bonus is applied when a relic is collected, and what `RefillCooldownSeconds` 60 refills.
- What fires when a puzzle is solved and how RAM and floppies are given.
- Per-level floppy prices for the robot and machine tabs.
- What `_megaUnlockShare` 0.95 gates.
- Whether any pad distance beyond 44.1 m works, and whether there is any game limit near 50 m.
- Whether a loaded crane's load collides with terrain on the way, and the real hang depth (the editor's 4.0 m is its own choice).
- Whether any pad slope limit exists (the editor's 30 degrees is its own choice).
- Whether the game has a limit on the number of cranes (the editor's 32 is its own choice), and how a changed crane price or an added crane's unlock plays.
- What `AutoPadClearance` 4.0 means (no pickup within 4 m of the pad is a guess).
- Whether a pad at the shipped 44.1 m distance works with a loaded crane; seen earlier, game kind, level and date not recorded.
- Whether safes stand in huts on purpose (design intent is not in the files).
- Whether disk pieces "travel" when a safe is moved, and why placed safes float.
- Whether `destroyedKeys` keys follow piece order, and how baked pieces sleep, wake or break (`Owner`, `NextKey`, `Overrides`, link thresholds).
- What the oxygen zone does and how it relates to the Battery relics.
- What the "L2" buildings are.
- How a moved building behaves on each foundation mode (original, surface, conform); earlier notes say "original" holds and "surface" collapses panel buildings, but game kind, level and date were not recorded.
- Measurement to do: how far the nearest shipped scrap is from the base recharge zone, to the west and south.
- How a level with more scrap than 241,737 pieces plays and runs.
- Which game files the editor must replace (level2 and sharedassets2.assets are what it replaces; whether anything else matters is untested).
- Whether levels carry over to a later game build, and whether a level built for an older build loads.
- What the shape model is exactly for compound pieces, and how the editor should place pieces and safes by it.
- Whether `cleanupForced` marks that the ending was reached: it is true in the two saves that hit 100 percent cleanup and false in the one that did not, but no save of a run known to have ended exists to compare with.
- What `bakeHash` is (the shipped map's bake, probably) and whether any edited level ever changes it; three saves are too few to say.
- Why `counters` is filled only in the normal full game and empty in both all-upgrades games, and whether the progression log and `startedUtc` are replaced when a new game starts in a used slot (a used slot seems to be overwritten, not proven).
- Whether `startedUtc` is the first start of the game or the last session start, and which clock it uses beyond the trailing Z.
- Which files Steam Auto-Cloud syncs for this game (a Steam auto-cloud file is in the save folder; its rules are not visible).

## Consequences

Rules of thumb for level makers that follow from the facts above. They are reasoning, not facts themselves.

- A level needs enough scrap to put 80 cubes on the tower before Warp to Top unlocks: at least 800 pieces' worth of scrap through the presses, and a little more in practice. Follows from F-020, F-021, F-040, F-041, F-046.
- A level cannot be ended without warping to the top, so the tower must reach the first gate. Follows from F-041, F-049.
- To let a player reach the later uplinks, the level needs enough scrap for 700 and 2,000 tower cubes (7,000 and 20,000 scrap). Follows from F-020, F-040.
- Do not place a puzzle terminal by its lowest collider alone; allow for the sink seen at that placement. Follows from F-076, F-077.
- Place a safe by the template shape and its offset, not by treating the position as its centre. Follows from F-003, F-004, F-085.
- Keep a moved base clear of the 300 m wall and check the house reach of about 19 m when choosing a spot. Follows from F-142, F-145, F-146.
- The farthest shipped pad is 44.1 m from its tower; treat longer pads as untested. Follows from F-103.
