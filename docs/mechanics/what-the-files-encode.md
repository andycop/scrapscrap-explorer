# What game logic the files encode (SCRAPSCRAP, Steam build 27323992, Linux)

> **Status: research notes, not facts.** This is a read-only study of what the game's files appear to hold. None of
> it has been tried in the game, and none of it is in the register (`docs/game-facts.md`), which stays the only list
> of accepted facts about the game. The rows proposed in section D carry placeholder ids and are proposals only. Do
> not quote anything here as a fact about the game. The editor does none of the things discussed here.

Research notes, 2026-12-21. Static reading only: nothing was run in the game, nothing was written to any game folder,
level folder or repository. Everything below is a map of POTENTIAL. Where a row says READ it was read from the game's
files (type information, asset values or a disassembly listing that can be rerun); where it says "inferred" it rests on
names or on a partial reading and needs a test. Nothing here is a register fact until the owner accepts it.

Files read: pristine `level2` and `sharedassets2.assets` (`backup-27323992`), the installed `resources.assets` and
`globalgamemanagers.assets` (dated 2026-12-11, untouched by the editor), `GameAssembly.so` and `global-metadata.dat`.
Code read from `origin/release/1.5` in the detached worktree `out/mechanics`.

## One-page summary

Grades: (1) data only, values the editor can already write; (2) clone or add objects with existing components, as the
editor does for cranes; (3) needs new assets written into the files; (4) needs code, not possible by editing files.

| Question | Grade | Confidence | The one fact it rests on | First test |
|---|---|---|---|---|
| Inject a second competitor base | 4 for a competitor; 2 for an "outpost" | High that no competitor exists; medium that an outpost works | No team, faction, rival or AI-player concept exists in the code (only co-op crew and a puzzle mini-game enemy); tower, robot dock, skill PC, satellite, player start and home zone are each a single object or static. But each base machine carries its own recharge zone, and machines are a list. | T6: clone `Machine_ScrapPress` 60 m west with `_unlockIndex` 0 |
| Tie robots to the second base | 4 for a second robot home; 2 for robots working at an outpost | Medium | `RobotDock._sActive` is one static (its `OnEnable` writes it); robots park in the one home zone. Haulers pick the best of ALL press hoppers and robots follow the player on a leash. | T6, all-upgrades game: do haulers feed the outpost press? |
| Vary rewards from safes, relics, puzzles | 1 (3 for per-safe variety beyond two kinds) | High for where it lives, medium for in-game result | Puzzle rewards are per terminal in level2 (`_ram`, `_ramCount`, `_floppy`, `_floppyCount`; the "_ram" slot is any pickup asset). Safe rewards are per template (`PackPickup`, `PackCap`). Relic effects are per definition, chosen per spawn point. | T2 (puzzle pays 20 power cells), T3 (small safe pays RAM) |
| Inject new models and textures | 1 for re-skins with existing meshes and materials; 3 for new ones | Medium-low | A piece template names its `_visualMesh` and `_material`; scene objects use ordinary `MeshFilter`/`MeshRenderer`. Shaders are compiled into the build; far rendering uses impostors keyed by (mesh, material). | T9: give the small safe template another mesh |
| Change level unlock levels | 1 | High | `SkillTreeManager._signalGates` (level2) is an int array whose length is the gate count; crane prices and machine `_unlockIndex` are per object in level2; the PC-level caps (`PcLevel.Unlocks`), prices and `Requires` are in `StatUpgradeConfig` in resources.assets, a file the editor does not install yet. | T4: gates [5, 10, 15, 20] |
| New unlock rules (X cranes active) | 4 | High | A requirement is only a list of other upgrade ids (`Stat.Requires`); the progress counters (`ProgressStat`, 17 values) have none for cranes; quests show objectives but carry no reward or gate. | none; closest data-only substitutes listed in B |
| Relics that downgrade upgrades | 1 | High for the code, medium for what the player sees | Every relic `Apply` adds its stored amount to the shared upgrade totals. Speed and Damage add with no clamp, so a negative amount lowers them; whole-number relics (Battery, Stamina, robot counts, press) floor the total at 0; Cooldown, punch-per-upgrade and carry-scale relics ignore negatives. | T1: Speed relic with -2 / -4 |

The three most promising to try first:

1. T1, a negative Speed relic. Same-size edit of two floats in sharedassets2; the code path is fully read (a plain add,
   no clamp), so the outcome is decisive both ways and harmless to a fresh save.
2. T2, a puzzle that pays power cells. Same-size edit of one terminal in level2; the drop code spawns whatever pickup
   asset the slot names, so this proves per-object reward control.
3. T4, four uplink gates at 5, 10, 15, 20 tower cubes. Proves that progression thresholds are level data with a free
   count, on a small level, in a normal game.

Looks impossible by editing files: a competing base or AI opponent (no such concept, and the tower, robot dock, skill
PC, satellite and player start are single by design); a second robot home; unlock rules on world state such as cranes
built (no counter and no rule type exists); new rule kinds of any sort (requirement and quest types are fixed enums in
code).

## A. Inventory of game logic by where it lives

How the game is built: Unity 6 with the Entities (ECS) package and IL2CPP. The scene objects in level2 are authoring
components (`...View`, `...Volume`, `...Marker`); at level start "Register" classes turn them into entities
(`CraneRegister`, `MachineRegister`, `RelicRegister`, `TrashTowerRegister`, `RobotRegister`). Behaviour is in
systems in code (`...System`). Tunable numbers live in ScriptableObject assets (`Actor...`, `Skill...`,
`LevelScrap`, `StatUpgradeConfig`) and in the scene components. There are no baked entity subscenes besides an 8 KB
`StreamingAssets/EntityScenes/scene_info.bin` (not read). Online co-op for up to 3 (Solo, Duo, Trio) is built in
(`Net...` classes, Steam lobbies, `CoopTuning`, `NoReboot.MAX_CREW` 3).

Object counts (MonoBehaviours by script class): `scripts/mb_inventory.py`. level2 has 3,024 MonoBehaviours, among them
1 `SimulationController`, 1 `RobotDock`, 1 `TrashTowerMarker`, 1 `SatelliteUplink`, 1 `SkillTreeManager`, 3
`CraneView`, 3 `ScrapPressView`, 1 `PowerPressView`, 1 `MagnetMachineView`, 7 `OxygenZoneVolume`, 6
`RobotObstacleVolume`, 18 `RelicSpawnVolume`, 14 puzzles. sharedassets2 holds the definitions (17 relic classes in 18
assets, 4 robot configs, `LevelScrap`, the quest line, `Actor_Player`, `Actor_Crane`, `Actor_PowerPress`, the
pickups). resources.assets holds `StatUpgradeConfig`, most `Skill...` assets, `Actor_ScrapPress`,
`Actor_MagnetMachine`, `Actor_Scrap`, `Actor_TrashCube`.

### A1. The base

What "the base" is: a group of scene objects under `Level/Base` (F-140), not one component. The logic pieces and their
singleton status (READ from the type information, `scripts/dump_types.py`, and the scene values, `scripts/scene_logic.py`):

| Piece | Where | How many the code allows |
|---|---|---|
| Player start | `SimulationController._playerSpawn` (level2, a Transform ref to `Level/Base/PlayerSpawn`) | one reference |
| Home recharge zone | `SimulationController._oxygenZone` -> `Level/Base/OxygenZone` (capsule, size 20 x 25 x 20) | one "home" reference |
| Other recharge zones | `OxygenZoneVolume` on the house (box 14.3 x 25 x 17.7) and on each of the 5 base machines (capsule 20) | a static list (`s_enabled`); `PlayerOxygenSystem.TickOxygen` calls `OxygenZoneElement.AnyContains` over a buffer of zones (READ, callee list), so recharge is plausibly "inside any active zone" |
| Tower | `TrashTowerMarker` on `Level/Base/TrashTower` (`_interactRange` 4) | static list of markers, but `TrashTowerRegister.RegisterActive` creates the tower entity only when the tower query is empty, from `FindMarker` (READ, disassembly callees); `TrashTowerRegister.TryGet` returns one tower and is used by 12 methods (press spit, save, warp, robots' parking, flight) |
| Uplink | `SatelliteUplink` (`Level/Satellite`, far above the map) | `static _sCurrent` |
| Skill PC | `SkillTreeManager` (`_signalGates` [80, 700, 2000]) and `SkillTreeMachineView` (its `_skillTree` is a reference) | `static _sActive` |
| Robot dock | `RobotDock` (`Level/Base/RobotDock`): robot config refs 2:8718 to 2:8721, four lot Transforms, `_lotSpacing` 1.6 | `static _sActive`, written by `OnEnable` (READ, disassembly): the last one enabled wins |
| Presses and magnet | `ScrapPressView` x3 (`_unlockIndex` 0, 1, 2), `PowerPressView` (0), `MagnetMachineView` (1) | static lists `_sActive`/`_sAll`; robots choose among all hoppers (`RobotHaulDeliverSystem.BestHopper`, `RobotPowerHaulDeliverSystem.NearestHopper`, `RobotHaulSeekSystem.CollectScrapPressOrigins`) |
| Machine unlock | `MachineRegister.ShouldBeLive` | READ (disassembly): `_unlockIndex` <= 0 is always live; otherwise only a machine whose recipe input is scrap is live, and only when `_unlockIndex` <= `MachineSkillStats.ScrapPressExtra` and the "combined press" upgrade is not owned |
| Save | `GameSaveData`: one `towerNext`, `machines` keyed by (kind, unlock index), `cranes`/`puzzles`/`relics` keyed by `_saveId` strings | a cloned machine with the same kind and index shares a save entry; a cloned puzzle or crane needs its own `_saveId` (the editor's crane clone already sets one) |

Teams and opponents: a name search over every class, field and enum of the game's own assemblies
(`scripts/dump_types.py`, then grep for team, faction, enemy, rival, opponent, competitor, NPC, hostile) finds only
co-op terms (`StatUpgrades.TEAM_OWNER` "#team" next to "#host", `Puzzle.CoopSolve.Teammate`, `_teammateSolvedState`),
an `Attacker` field on a trash hit event, and `PUZZLES.Elementals.EnemyEntity`, which belongs to one puzzle terminal's
screen mini-game. The only autonomous machines in the world are the player's robots and the cranes (birds are scenery).

What a second base could be by editing files:

- A competitor or rival: grade 4. There is nothing to compete with: no second player-owned economy, no AI that
  collects, no score per side.
- An "outpost": grade 2. Clone `Level/Base/Machine_ScrapPress` (it carries its `OxygenZone` and
  `RobotObstacleVolume` as children) to another place with `_unlockIndex` 0, as the editor clones cranes. It would be a
  live press with a recharge ring around it. A cloned `Machine_PowerPress` (input kind 1, `_unlockIndex` 0) would also be
  live; its tower cubes would fly to the one tower (`MachineCookSystem.SpitTower` uses `TrashTowerRegister.TryGet`)
  over `TowerFlightSeconds` 0.9, so from far away they may look odd or land oddly.
- A second tower, a second skill PC with its own tree, a second uplink, a second player start: grade 4 (single by design).
  A second skill PC screen that points at the same `SkillTreeManager` is a grade 2 lead (its render texture and camera
  are shared, untested).

What is most likely to break with an outpost: saved machine state (two entries with the same kind and index), robots'
parking (they still park at the home dock), the compass marker (it follows the base, not the outpost), and the
`RobotObstacleVolume` and press rig colliders on uneven ground.

### A2. Robots

Classes (namespace `BAP.SCRAP`): configs `RobotScrapTrash`, `RobotHaulScrap`, `RobotTrashCompact`, `RobotPowerHaul`
(sharedassets2 8720, 8718, 8721, 8719), each `_config.Home` (`MoveSpeed` 6, `BatterySeconds` 240 for the scrap bot,
`ChargeRadius` 0.35) and work values (scrap bot `Damage` 13, `Interval` 0.25, `ScrapRange` 1.4); `RobotDock` (scene);
`RobotFollowConfig` inside `LevelScrap._robotFollow` (`FollowRadius` 20, `FieldWaitSeconds` 30, `AutoWorkerNumber` 4,
`HaulFollowers` 1); enum `RobotCrewKind` Scrap 0, Haul 1, Compact 2; runtime state `RobotHome` (`DockPosition`),
`RobotLeash` (`Center`, `Radius`), `RobotEnergy`.

How they are spawned: by code, not placed. `RobotRegister.TrySpawn(fsm, dock)` is called from the save restore,
`RobotSyncSystem`, the network sync and a benchmark; the number wanted per kind is `RobotSkillStats.ScrapBotDesired`
etc., which upgrades (`SkillScrapBot.deltaCount`) and relics (`ActorRelicScrapBot._deltaCount`) add to.

What they are bound to: the single dock (static), the single home zone (`RobotReturnSystem.ParkDestination` ->
`RobotDock.HomeLotCell` -> `HomeShift`, which has 13 calls to `LotFits`, and `LotFits` tests
`OxygenZone.ContainsXZ`, so lots are fitted into the home zone), the tower (`TowerShift`), and the players (leash,
`RobotLeashSystem.Closest(players, position)`). The dock's lot markers are serialized Transform references, so they could
point anywhere, but the home-fit code is built to pull a lot into the home zone; what it does with a lot that cannot fit
was not read.

The all-upgrades ("overcharged") game: its helper robots that disturb buildings (F-209 note) are the scrap bots
breaking trash, which is code behaviour on `RobotWork.Damage`; their damage and range are data in `Robot_ScrapTrash`.

### A3. Rewards

Pickups are `ActorScrap` assets with a `PickupKind` (enum: Scrap 0, TrashCube 1, PowerCell 2, Ram 3, Floppy 4):
`Actor_Scrap` (resources 2735), `Actor_TrashCube` (resources 2737), `Actor_PowerCell` (2:8669), `Actor_Ram` (2:8671),
`Actor_Floppy` (2:8667), `Actor_TowerCube` (2:8672). `_currencyOnCollect` is 0 on all.

Puzzles (14 terminals in level2, class `BAP.SCRAP.PUZZLES.Puzzle` and subclasses): per terminal `_ram` (an
`ActorScrap` reference, 2:8671), `_ramCount` 2, `_floppy` (2:8667), `_floppyCount` 2, `_saveId`. READ (disassembly):
`Puzzle.SpawnDrop` loads `_ram` and `_floppy` and calls `ScrapSpawn.Request`, a generic spawn of the named pickup;
`Puzzle.RamFor` takes `max(0, _ramCount)` and splits it between co-op players (`PuzzleSolveShare` All, First gets the
rounded-up half, Rest the remainder). `GrantToPool` stores into the inventory and logs RAM or floppy. So: per-terminal,
data only, and the "RAM" slot can name a power cell, floppy, trash cube or scrap pickup. `_onSolved` (a UnityEvent)
exists but is empty on the one terminal printed (F-073).

Safes (two templates, `SD_DiskSafe_Large` 8769 and `SD_DiskSafe_Small` 8770): `_breaksInto.Pack` = [`SD_FloppyDisk`
8771], `PackCap` 4, `PackPickup` -> `Actor_Floppy` 8667, `BonusPickup` null, `DropOwnScrap` 0, `Integrity` 250,
`MaxHitDamage` 25. READ (disassembly): `TrashBurstSystem.Burst` reads the outcomes' `Replace`, `Launch` and
`PackPickup` and calls `QueuePack`, which reads `Pack`, `PackCap` and `PackPickup` and calls `QueuePackPickups`. Over all
142 templates in sharedassets2 only the two safes use `Pack`/`PackPickup`; none uses `Replace`, `Launch`,
`BonusPickup` or `DropOwnScrap` (`scripts/breaks_into.py`). `Burst` does not read `BonusPickup`; whether any other code
does was not found. Per safe instance there is no reward field: a piece record names its template
(`BakedHeapPiece.Definition`, a direct reference), so two reward kinds come free (Large and Small), more need cloned
templates (grade 3, a cloned ScriptableObject in sharedassets2).

Relics: 18 scene objects `Level/Relic/ActorRelic_*`, each a `RelicSpawnVolume` with `_fsm` -> a definition in
sharedassets2 (8700 to 8717). A definition holds `_displayName`, `_description`, `_bonus` (text), `_saveId`, `_config`
(body template 8910, collect animation, `RefillCooldownSeconds` 60), `_viewPrefab`, and the class's own amount fields.
READ (disassembly): `RelicRegister.TrySpawnFromVolume` skips a volume whose definition's `_saveId` the save already
holds (`GameSave.HasRelic`); collecting calls `RelicStore.ApplyGrant` -> `SkillGrant.ApplyRelic`, which runs the class's
`Apply` on the shared upgrade totals (`SkillGrantContext`: player, robot and machine stats), writes them back and
reapplies the robot battery bonus. On load, `SkillGrant.ApplySavedRelics` -> `GameSave.GrantSavedRelics` reapplies every
saved relic (resolved by saveId through `EnsureRelicMap`).

What each relic class's `Apply` does (READ, `evidence/yard_disasm.py ActorRelic<Name>.Apply`; field names from the
offsets in `PlayerSkillStats`, `RobotSkillStats`, `MachineSkillStats`):

| Class (shipped asset) | Field | Applied to | Sign handling |
|---|---|---|---|
| Speed (ActorRelic_Speed, 0.5 and 1.0) | `_deltaWalkSpeed`, `_deltaBoostSpeed` | `WalkBonus`, `BoostBonus` | plain add, no clamp |
| Damage (none shipped) | `_deltaDamage` | `DamageBonus` | plain add, no clamp |
| Oxygen (ActorRelic_OxygenBar, 1) | `_deltaBars` | `OxygenBarBonus` (the in-game Battery) | add, total floored at 0 |
| Stamina (ActorRelic_StaminaBar, 1) | `_deltaBars` | `StaminaBarBonus` | add, total floored at 0 |
| Carry (none shipped) | `_deltaScrap` | `ScrapCarryBonus` | add, total floored at 0 |
| ScrapBot, HaulBot, CompactBot, PowerHaulBot (1 each) | `_deltaCount` | `...BotDesired` | add, total floored at 0 |
| PressBatch (PressSpeed1 and 2, 1 each) | `_batches` | `ScrapPressBatchBonus` | add, total floored at 0 |
| PressSpeed (none shipped) | `_steps` | `ScrapPressSpeedSteps` | add, total floored at 0 |
| Cleave (1, 1.0) | `_extraTargets`, `_radius`, `_deltaAimRange`, `_deltaPickupRadius` | cleave count (floored 0), radius (set only if above 0), aim range and pickup radius (floored 0) | mixed |
| AutoCollect, Jump, ScrapRange (none shipped) | `_deltaRadius`, `_deltaHeight`, `_deltaRange` | auto-collect radius, jump height, aim range | add, total floored at 0 |
| RobotBattery (ActorRelic_HopperBacklog, 120) | `_seconds` | `BatteryBonusSeconds` | add, total floored at 0 |
| Cooldown (5.0) | `_deltaSeconds` | three cooldown reductions | negative amount treated as 0 |
| PunchPerUpgrade, ScrapBotPunchPerUpgrade (0.02) | `_percentPerUpgrade` | punch per upgrade | negative treated as 0 |
| HaulCarryScale, PowerHaulCarryScale, TrashCubeCarryScale (2.0) | `_scale` | live carry scale times max(1, scale) | below 1 treated as 1 |
| ChargeLink (17.0) | `_radius`, `_coverHome` | charge link radius (max of current and amount), home flag | only raises |
| HopperBacklog class | none | `Apply` is an empty method | does nothing |

MonoScripts for all 25 relic classes exist in globalgamemanagers.assets (`scripts/mb_inventory.py`), so a definition of
an unshipped class (Damage, Jump, Carry, AutoCollect, ScrapRange, PressSpeed) can be made by writing a new MonoBehaviour
asset that points at the existing MonoScript (grade 3).

Other payers: the Power Press (`Actor_PowerPress` 2:8670: `InputKind` 1, `RequiredCount` 3, `Output`
`Actor_PowerCell`, `TowerOutput` `Actor_TowerCube`) and the Scrap Press (`Actor_ScrapPress` resources 2736:
`RequiredCount` 10, `Output` `Actor_TrashCube`). Both outputs are pickup references, so a press could pay RAM or
floppies. The no-reboot mode's upkeep table is in `LevelScrap._noRebootUpkeep`.

Randomness: the puzzle drop scatters with `Random` (positions only); the safe burst uses `Random.Range` for speeds and
spin. Amounts are fixed numbers in all three systems.

### A4. Upgrades, the skill tree and unlocks

Two systems exist (F-127): the legacy skill tree (`SkillTreeNode` x152 in sharedassets2 with `data` -> a `Skill`
asset and `unlockableNodes`) and the current stat shop, `StatUpgradeConfig` "StatUpgrades" (resources.assets path 2873,
loaded with `Resources.Load`, so it cannot be moved into level2). Decoded with the project's
`scripts/stat_upgrades.py`:

- `Stat`: `Id`, `Tab` (enum `StatTab`: Stats 0, Abilities 1, Robots 2, Machines 3, Mega 4, Upkeep 5), `Family`, `Group`,
  `Requires` (string[] of other stat ids, for example `compact_cooldown` requires `compact`, `robot_speed` requires all
  four bot stats), `Levels` (`Skill` assets that hold the effect amounts), `Prices`, `RamPrices`, `FloppyPrices`,
  `NoRebootLevel`.
- `PcLevel` (7: SCRAP OS 1.0 to 7.0): `Version`, `Ram` (0, 2, 2, 4, 4, 5, 6), `Power`, `Floppy`, `Unlocks` = list of
  (`Line`, `MaxLevel`): the highest level of each stat buyable at that PC version. This is the "unlock levels" table.
- Flags: `_megaUnlockShare` 0.95, `_unlockEverything` 0, `_useRequirements` 1.
- READ (disassembly of `StatUpgrades.MegaUnlocked`): the mega tab opens when `_unlockEverything` is set, or when the
  levels owned (each capped at its maximum) reach `_megaUnlockShare` (clamped to 0..1) times the sum of every non-mega
  stat's maximum level at the top PC version, less 0.001. This answers the register's open question "what
  `_megaUnlockShare` 0.95 gates". What else `_unlockEverything` and `_useRequirements` switch was not traced (their
  getters are inlined).

Thresholds by place:

| Threshold | Where | Type | Editable by |
|---|---|---|---|
| Uplink gates 80, 700, 2000 tower cubes | level2 `SkillTreeManager._signalGates` | int[] | level2, grade 1 |
| Gate count | the array's length (READ: `TryGetNextSignalGate` indexes `_signalGates[_signalDownloads]` while below the length; `get_SignalGateCount` returns the length; each gate value is raised to at least 1) | | level2, grade 1 |
| Crane price | level2 `CraneView._powerCost` 7, `_ramCost` 1, per crane (F-100) | int | level2, grade 1 (editor already) |
| Extra presses and magnet | level2 `RecipeMachineView._unlockIndex`, `MagnetMachineView._unlockIndex` | int | level2, grade 1 |
| Upgrade caps per PC level | resources `StatUpgradeConfig._pcLevels[].Unlocks` | (string, int)[] | resources.assets, grade 1 data, new file to install |
| Upgrade prices, PC prices, prerequisites | resources `StatUpgradeConfig` | int[], string[] | same |
| Mega unlock share | resources `_megaUnlockShare` | float | same |
| Legacy skill costs (`cost`, `duoCost`, `trioCost`, `ramCost`) | `Skill` assets, mostly resources, some sharedassets2 | int | split over two files |
| Upgrade effect amounts | `Skill...` subclasses (for example `SkillScrapBot.deltaCount`, `SkillPlayerSpeed.deltaWalkSpeed`, `SkillLevelTrack._levelBonus`) | float/int | mostly resources |
| Cleanup completion | sharedassets2 `LevelScrap._cleanup.CompleteAt` 0.995 (F-026) | float | sharedassets2, grade 1 |
| Player start values | sharedassets2 `Actor_Player`: oxygen (Battery) `StartingBars` 3 of `MaxBars` 15, stamina `StartingBars` 1 of 8, `WalkSpeed` 4, `BoostSpeed` 8, `_scrapCapacity` 10, `_trashCubeCapacity` 1 | | sharedassets2, grade 1 |

Rule kinds that exist (so what an unlock condition can be): a stat's `Requires` (other stat ids owned), its cap at the
current PC level, the signal gate (tower cubes, then a satellite scan), a price in power, RAM or floppies, the mega share,
a machine's `_unlockIndex` against an upgrade count. Quests (`QuestLine_Main` 2:8685 lists 6 chapters and 3 side lines; 11 chapter assets in all)
are data with an objective type enum `ProgressStat`: None 0, ScrapCollected 1, TrashBroken 2, MachineDeposit 3,
ScrapCompacted 4, SkillTreeOpened 5, SkillUnlocked 6, RobotRecharged 7, PuzzleSolved 8, RelicFound 9, LeftHome 10,
PuzzleScanned 11, ScanCompleted 12, RelicScanned 13, PcUpgraded 14, SafeScanned 15, FloppyUpgrade 16; `QuestCountFrom`
ChapterStart 0, Lifetime 1. A quest objective has a label, hint, stat, key, skill, target; a chapter has no reward and
nothing reads quest completion as a gate (F-042). There is no counter for cranes unlocked or working.

### A5. Game modes and win or lose

- Modes are chosen in the main menu from player preferences, not from level data: normal, New Game Plus
  (`NewGamePlus`, pref "scrap.new_game_plus", by its name unlocked by finishing a game; `MainMenu` reads `NewGamePlus.get_IsUnlocked`; the
  all-upgrades start of the register, save field `newGamePlus`), and "No Reboot" (`NoReboot`, pref
  "scrap.no_reboot.available": a run with a crew of up to 3, upkeep stages, game over and extraction; save field
  `noReboot`). `NewGamePlus.CollectSkills` and `CollectRelics` gather every skill and relic for the all-upgrades start;
  `Skill._excludeFromDebugUnlock` is a per-skill data flag (1 on the `_x10` robot skills).
- Win: warping to the tower top at full cleanup (F-048, F-049) plays `EndSequenceController` (level2: `_totalSeconds`
  147, timings) and `TrashTowerBreakSequence` (F-043). Lose: only in No Reboot (`BeginGameOver`, upkeep `Overdue`).
- Data that shapes them: `LevelScrap._cleanup` (F-026), `_noRebootUpkeep` (12 stages, Solo/Duo/Trio prices),
  `_autosaveSeconds` 90, `_powerCapacity` 0 and `_ramCapacity` 0, `_duoTrashBonusHp` 0, `_trioTrashBonusHp` 10.
- Missions as data: only the onboarding quests (A4). No timer, score or objective drives the ending.

### A6. Models and textures

- Scene objects (base, cranes, machines, puzzles, house): ordinary `GameObject`/`Transform`/`MeshFilter`/`MeshRenderer`
  in level2, referencing `Mesh` and `Material` objects in sharedassets2 (834 meshes, 140 materials, 403 Texture2D, 39
  shaders there). Physics for the player and pieces is Box3D: `Box3DStaticBoxCollider` (4) and `Box3DStaticMeshCollider`
  (9) components in level2, plus Unity `BoxCollider`s on machines and cranes (F-192); which of those the player collides
  with was not read.
- Scrap pieces: `SpawnableDefinition` (142 in sharedassets2, 2 in resources) = `Template` (a `BodyTemplate`, the collision
  shape, F-199), `_visualMesh`, `_visualMeshVariants`, `_material`, `_colliderPrototype`, `Tint`, surface and structure
  material, HP, scrap yield, `_breaksInto`. Records in `BakedWorldAsset` reference the definition directly. Pieces are
  drawn by the game's GPU-driven renderer (`SimulationController._gpuDrivenFeatures`, `_impostors` 2:8683); far pieces
  use impostors keyed by (mesh, material) (`GPUDrivenImpostorSet.m_Entries`), baked into `GPUDrivenImpostorAsset`
  entries.
- Texture pixel data of sharedassets2 is streamed from `sharedassets2.assets.resS` (1.5 GB), which the editor does not
  replace.
- What a new piece type needs: a new `SpawnableDefinition` (clone of an existing one) whose `_visualMesh` and
  `_material` point at new `Mesh` and `Material` objects, the material using one of the shaders already in the build
  (the piece shader of the existing materials; a new shader cannot be added, and shader variants stripped at build time
  cannot be used), a texture with its pixels written inline in the asset (or appended to a resS the editor would then
  have to ship), and a `BodyTemplate` (an existing one can be shared). The editor's `tools/clone_object.py` already adds
  objects with new path ids to a serialized file and remaps references; the same method applies to single assets in
  sharedassets2.
- Likely limits: no impostor entry for a new (mesh, material) pair (far rendering may drop or pop), GPU-driven buffers
  sized at start (`SimulationController` constants such as `CAPACITY_SPARE` 1024), shader keywords, and the editor's
  install set (level2 and sharedassets2 only).
- A re-skin without new assets is grade 1: point a template's `_visualMesh` or `_material` at another existing one, or
  a scene renderer's `m_Materials` at another material.

### A7. Other data that shapes play (leads)

- Player (`Actor_Player`, sharedassets2 8668): motor (`WalkSpeed` 4, `BoostSpeed` 8, `MaxGroundAngle` 45), stamina,
  oxygen/Battery (`SecondsPerBar` 7, `RewardFloorBars` 1, `TowerReach` 3), interact range 4, capacities, hard landing.
- Presses: recipe counts, outputs, cook seconds (A3); press relic `_press` reference.
- Crane (`Actor_Crane` `_config`, F-101, F-102).
- Robots: speeds, battery seconds, damage (A2).
- `LevelScrap`: structure material integrities (Timber 60, SheetMetal 50, SteelFrame 100, Container 100, Compacted 100),
  lightning (`StrikeDamage` 9999, `ExplosionDamage` 600, radii), wind (`Radius` 40, `MaxMass` 5), thaw and float sweep,
  autosave, upkeep.
- Piece templates: HP (`OverrideHp`/`Integrity`: 60, 120, 600...), scrap yield (`_scrapCount` 0 to 10), friction,
  density, restitution (F-200).
- Weather: `WeatherProfile` x12 and clips in sharedassets2, `WeatherTimeline` and `WeatherStorm` in level2.
- Physics step: `SimulationController` `_fixedDeltaTime` 1/60, `_subSteps` 2, `_maxLinearSpeed` 80.
- Environment interaction (`EnvironmentInteractions` 8674): swing and pound reach and burst.
- Tutorial text: quest chapters (A4) and hint strings on components.

## B. Verdicts on the owner's seven questions

1. Inject a second competitor base: grade 4 for a competitor, grade 2 for an outpost. There is no notion of a second
   side; the five pieces that make a base a base (tower, robot dock, skill PC, uplink, player start and home zone) are
   single by code. What can be added is more of the parts that are lists: presses (with their recharge zones), cranes,
   puzzles, relics. To work: `_unlockIndex` 0 on the clone, a fresh place clear of the house, ground under it (the
   editor's foundation rules). Most likely to break: save entries keyed by (kind, unlock index); tower cubes flying
   from a remote Power Press; robots' parking.
2. Robots tied to the second base: grade 4 for a home of their own (static dock, single home zone, parking fitted into
   it). Grade 2 by side effect for robots that work at an outpost: haulers choose among all presses and robots follow
   the player. Needs the outpost to exist first (T6). Most likely to break: robots walking the whole way home to charge.
3. Vary rewards: grade 1. Puzzle per terminal (type and count), safe per template (two kinds for free), relic per
   spawn point (retarget `_fsm` to any of the 18 definitions) and per definition (amounts and texts), press outputs.
   Per-safe variety beyond two kinds and new relic kinds are grade 3. Most likely to break: a puzzle "RAM" slot set to a
   pickup the inventory caps (the drop may spill on the ground, which is fine); relic text no longer matching.
4. New models and textures: grade 1 for re-skins with what is in the files; grade 3 for new meshes and textures;
   shaders are fixed. Confidence medium-low: the GPU-driven renderer and impostors are the unknowns. Most likely to
   break: invisible far pieces, a black or pink material, a crash if a buffer is sized from the shipped set.
5. Change level unlock levels: grade 1. Gates, crane prices and machine unlock indexes are in level2 (written today);
   the PC-level caps, prices and prerequisites are in resources.assets, which the installer would have to learn to back
   up and replace (a third file of 51 MB). Most likely to break: a save made with other gates (`signalDownloads` is an
   index into the array) and a PC table whose caps exceed the `Levels` arrays.
6. New unlock rules such as X cranes active: grade 4. Closest data-only substitutes: make a crane cost RAM that only
   puzzles pay (crane prices per crane), gate the auto-crane upgrade behind other upgrades (`Requires`) or a PC version
   (`Unlocks`), or move the uplink gates.
7. Relics that downgrade upgrades: grade 1. Set a negative amount on a definition of class Speed (walk and boost),
   Damage (needs a new definition, grade 3), or the floored whole-number classes (Battery, Stamina, robot counts,
   press batch): these lower what upgrades gave but never below 0 extra. Cooldown, punch and carry-scale relics cannot
   go negative. Most likely to break: a walk speed at or below 0 (use a moderate value), and relic text that still
   promises a bonus.

## C. Test plan (cheapest and most decisive first)

All on a fresh game. The project's rule: a cleared map, one scenario per compass point close to the base, nothing else.
None of the round 1 changes adds objects; they change values of objects the level already has, all same-size edits.

Proposed level "mechanics-1" (built by the editor from a cleared map, base not moved; the editor moves puzzles, relics
and safes already):

| Point | 25 m from the base centre | Change in the files |
|---|---|---|
| N | the Speed relic (`Level/Relic/ActorRelic_Speed`, volume 19306 -> definition 2:8715) | T1 |
| E | the SimonSays terminal (MonoBehaviour 21581) | T2 |
| S | one Small safe record (template 8770) | T3 |
| SW | one Large safe record (template 8769), unchanged | control for T3 |
| SE, 15 m | a heap of about 300 loose pieces (3,000 scrap, about 300 tower cubes) | feeds T4 |
| everywhere | `SkillTreeManager` 21367 `_signalGates` | T4 |

T1, relic sign (normal game). Change sharedassets2 object 8715 (`ActorRelicSpeed`): `_deltaWalkSpeed` 0.5 -> -2.0,
`_deltaBoostSpeed` 1.0 -> -4.0; optionally `_bonus` text "Moves slower" (a string change is not same-size, leave it for
round 2). Look for: after picking up the relic and bringing it home, walking and boosting are clearly slower (shipped
walk 4, boost 8). Proves: relic amounts are signed data and a relic can downgrade. If nothing changes: the bonus is
applied elsewhere or recomputed without relics. If speed goes to zero: the bonus is a multiplier, not an add. Risk: a
slow but playable player; worst case unplayable, so fresh game only.
Variant T1b (all-upgrades game, same level later): Battery relic 8707 `_deltaBars` 1 -> -2; expect two fewer Battery
bars. In a normal game the same relic should change nothing (floored at 0): that pair proves the clamp too.

T2, puzzle pays power cells (normal game). level2 object 21581 (`SimonSaysPuzzle`): `_ram` 2:8671 -> 2:8669
(`Actor_PowerCell`), `_ramCount` 2 -> 20, `_floppyCount` 2 -> 0. Look for: on solving, 20 power cells and no floppies.
Proves: per-terminal reward type and amount are data. Risk: the inventory counts them as RAM or caps them; either is
informative.

T3, safe pays RAM (normal game). sharedassets2 object 8770 (`SD_DiskSafe_Small`): `_breaksInto.PackPickup` 0:8667 ->
0:8671 (`Actor_Ram`), `PackCap` 4 -> 8. Look for: the small safe at S bursts into RAM (count it), the large one at SW
into floppies (count it: this also settles the open question of floppies per safe). Proves: safe rewards are per
template data; the count shows how `PackCap` maps to drops. Risk: the pack pieces are still floppy-disk meshes that
turn into RAM on pickup (fine), or the burst ignores a non-floppy pickup.

T4, uplink gates (normal game). level2 object 21367: `_signalGates` [80, 700, 2000] -> [5, 10, 15, 20] (an array of a
different length, so not same-size: the editor's level2 is re-saved by UnityPy already, as for cranes). Look for: the
first uplink prompt at 5 tower cubes, Warp to Top then, and a fourth uplink at 20. Proves: gate values and count are
level data. Risk: the HUD or stats screen shows three slots only; a save from another gate list misbehaves.

Round 2 (adds objects, so after round 1):

T5, press economy (normal game). sharedassets2 8670 `_config.RequiredCount` 3 -> 1. Expect one power cell and one tower
cube per trash cube. Proves the press recipe is data. Combine with T4 only if the tower count is read with that in mind.

T6, outpost (normal game, then all-upgrades). Clone `Level/Base/Machine_ScrapPress` (root with its `OxygenZone` and
`RobotObstacleVolume` children) to W at 60 m with `tools/clone_object.py`'s `clone_subtree` (as `crane_place.py` does),
`_unlockIndex` 0, ground from the editor's foundation pad. Look for: the press works there; the Battery recharges inside
its ring; in the all-upgrades game, haulers carry scrap to it. Then a second clone of `Machine_PowerPress` beside it:
do tower cubes fly to the base tower? Proves the outpost idea and robots serving it. Risk: a crash on a duplicate
machine save entry (fresh game, then save and reload to check), odd cube flights.

T7, relic retarget and duplicate (normal game). Point the volume of another relic (for example ActorRelic_Cleave 19257)
at 2:8715, or clone a relic volume. Look for: two Speed relics; whether the second spawns, whether both apply, what a
reload does (the save marks by definition saveId). Proves per-spawn choice of relic and the stacking rule.

T8, unlock table (normal game, a third file). resources.assets `StatUpgradeConfig` 2873: `_pcLevels[0].Unlocks`
damage 2 -> 5, or `_unlockEverything` 0 -> 1. Needs a manual backup of resources.assets and the game's file check
(Steam "verify") to restore it. Look for: damage buyable to 5 at SCRAP OS 1.0; with the flag, the mega tab open (READ)
and whatever else it opens. Proves the unlock levels are data. Do last: it is the only test outside the two files the
editor owns.

T9, re-skin (normal game). sharedassets2 8770 `_visualMesh` -> the mesh of another template (for example a barrel's).
Look for: small safes look like barrels, still break into the pack. Proves visuals are separable from logic; the step
before new meshes.

How a builder could make round 1 (sketch only, not written into the repo; it edits a COPY of a built level folder):

    # copy the built level folder first; never point this at the game folder or levels/
    env = gamefiles.environment(paths.game_data_dir(), copy_dir, ("level2", "sharedassets2.assets", ...))
    for file, pid, change in EDITS:                 # e.g. ("sharedassets2.assets", 8715, {"_deltaWalkSpeed": -2.0, ...})
        obj = sf[file].objects[pid]
        node = clone_object.typetree_node(obj)
        tree = obj.read_typetree(nodes=node)
        apply(tree, change)                         # nested keys for _breaksInto.PackPickup / PackCap
        raw = clone_object.write_tree(obj, tree, node)
        assert len(raw) == obj.byte_size            # same-size edit
        patch_at(copy_dir / file, obj.byte_start, raw)   # in place, like the editor's indexed writes
    # level2 edits with a changed length (T4) go through sf.save() as crane_place.add_cranes does
    # read back every edited object and compare the fields; print a table of before and after

## D. Proposed register rows and open questions

Ids are placeholders. Commands assume the repository root, `SCRAPEDIT_CONFIG` set, the repo's `.venv` for UnityPy
scripts and a scratch venv with Capstone for disassembly. Scripts named `scripts/...` are in this folder.

| Id | Proposed fact | Kind | Evidence and command |
|---|---|---|---|
| F-new-1 | Each relic class applies its amount to the shared upgrade totals by adding it: Speed (`WalkBonus`, `BoostBonus`) and Damage (`DamageBonus`) with no clamp; Oxygen, Stamina, Carry, the four robot-count classes, PressBatch, PressSpeed: the total floored at 0; AutoCollect, Jump, ScrapRange, RobotBattery: floored at 0; Cooldown and the two punch-per-upgrade classes ignore a negative amount; the three carry-scale classes use max(1, scale); ChargeLink only raises; `ActorRelicHopperBacklog.Apply` is empty. | READ | GameAssembly, `ActorRelic<Class>.Apply` and field offsets of `PlayerSkillStats`, `RobotSkillStats`, `MachineSkillStats`. `evidence/yard_disasm.py ActorRelicSpeed.Apply ActorRelicDamage.Apply ...` (every class listed in A3) and `scripts/dump_types.py` for offsets. |
| F-new-2 | The 18 relic definitions use 17 classes; the definition named ActorRelic_HopperBacklog (8706) is of class `ActorRelicRobotBattery` (`_seconds` 120); no shipped definition uses Damage, Jump, Carry, AutoCollect, ScrapRange, PressSpeed or HopperBacklog, though all have MonoScripts. | READ | sharedassets2 8700 to 8717 script classes: `scripts/asset_logic.py`; MonoScripts in globalgamemanagers.assets: `scripts/mb_inventory.py`. |
| F-new-3 | A relic spawn point is skipped when the save holds its definition's `_saveId`; collecting runs `RelicStore.ApplyGrant` -> `SkillGrant.ApplyRelic`; a load reapplies saved relics through `GameSave.GrantSavedRelics`. | READ | Callee lists: `evidence/yard_disasm.py RelicRegister.TrySpawnFromVolume SkillGrant.ApplyRelic SkillGrant.ApplySavedRelics`; callers: `scripts/callers.py . RelicStore.ApplyGrant SkillGrant.ApplyRelic`. |
| F-new-4 | A puzzle's reward is two pickup references with counts per terminal (`_ram`, `_ramCount`, `_floppy`, `_floppyCount`); `SpawnDrop` spawns the referenced pickups through `ScrapSpawn.Request`; `RamFor` uses max(0, `_ramCount`) and splits it for co-op (First the rounded-up half, Rest the remainder). | READ | level2 values: `scripts/scene_logic.py . CableMatchPuzzle SimonSaysPuzzle`; code: `evidence/yard_disasm.py Puzzle.SpawnDrop Puzzle.RamFor`. |
| F-new-5 | Pickups are `ActorScrap` assets with `_kind`: Actor_Scrap 0, Actor_TrashCube 1, Actor_TowerCube 1, Actor_PowerCell 2, Actor_Ram 3, Actor_Floppy 4 (enum `PickupKind`). | READ | `scripts/asset_logic.py . ActorScrap`; enum in `scripts/dump_types.py`. |
| F-new-6 | The safe templates' reward is `_breaksInto.Pack` [SD_FloppyDisk 8771], `PackCap` 4, `PackPickup` Actor_Floppy 8667; `TrashBurstSystem.QueuePack` reads `Pack`, `PackCap` and `PackPickup`. No other of the 142 templates uses `Pack` or `PackPickup`, and none uses `Replace`, `Launch`, `BonusPickup` or `DropOwnScrap`. | READ, MEASURED | `scripts/breaks_into.py .`; `evidence/yard_disasm.py TrashBurstSystem.QueuePack` (reads at +0x60, +0x80, +0xa0 of the outcomes). |
| F-new-7 | The uplink gates are the array `_signalGates`; the number of gates is its length and each gate is used as at least 1. | READ | `evidence/yard_disasm.py SkillTreeManager.TryGetNextSignalGate SkillTreeManager.get_SignalGateCount`; value: `scripts/scene_logic.py . SkillTreeManager`. |
| F-new-8 | `StatUpgradeConfig` holds per stat `Requires` (ids of other stats), price lists and `NoRebootLevel`, and per PC version (7) a list of (stat, highest level); flags `_unlockEverything` 0 and `_useRequirements` 1. | READ | `scripts/stat_upgrades.py backup-27323992` (resources.assets path 2873). |
| F-new-9 | The mega upgrades open when `_unlockEverything` is set, or when the upgrade levels owned (each capped at its maximum) reach `_megaUnlockShare` (0..1) times the sum of the non-mega stats' maximum levels at the top PC version, less 0.001. | READ | `evidence/yard_disasm.py StatUpgrades.MegaUnlocked` (reads +0x2c, +0x28 of the config, calls `MaxLevelAt`, `LevelOf`). Answers the open question on `_megaUnlockShare`. |
| F-new-10 | The base has 3 Scrap Press views (`_unlockIndex` 0, 1, 2), one Power Press view (0) and a magnet (1); a machine with `_unlockIndex` 0 or less is always live, otherwise only a scrap-input machine is, when its index is at most `ScrapPressExtra` and the combined-press upgrade is not owned. | READ | `scripts/scene_logic.py .`; `evidence/yard_disasm.py MachineRegister.ShouldBeLive`. |
| F-new-11 | level2 has 7 oxygen zones: `Level/Base/OxygenZone` (the `SimulationController._oxygenZone`), the house, and one on each of the five base machines; `PlayerOxygenSystem.TickOxygen` calls `OxygenZoneElement.AnyContains`. | READ | `scripts/scene_logic.py .`; callee list `evidence/yard_disasm.py PlayerOxygenSystem.TickOxygen`. Meaning of "any zone recharges": open. |
| F-new-12 | Single by code: `RobotDock._sActive` (static, set in `OnEnable`), `SkillTreeManager._sActive`, `SatelliteUplink._sCurrent`, `SimulationController._playerSpawn` and `_oxygenZone`; `TrashTowerRegister.RegisterActive` creates the tower entity only when none exists. | READ | `scripts/dump_types.py` (statics), `evidence/yard_disasm.py RobotDock.OnEnable TrashTowerRegister.RegisterActive`. |
| F-new-13 | No class, field or enum of the game's assemblies is named for a team, faction, enemy, rival or opponent, apart from co-op terms and `PUZZLES.Elementals.EnemyEntity`. | MEASURED | `scripts/dump_types.py . > types.txt`, then the grep in A1. |
| F-new-14 | Quest objectives are data (`QuestObjective`: label, hint, `ProgressStat`, key, skill, target, count-from); `ProgressStat` has 17 values, none about cranes; `QuestLine_Main` lists 6 chapters and 3 side lines (11 chapter assets in all). | READ | `scripts/asset_logic.py . QuestLine QuestChapter QuestSideLine`; enum in `scripts/dump_types.py`. |
| F-new-15 | `Actor_Player` starts the player with 3 of 15 Battery (oxygen) bars, 1 of 8 stamina bars, walk 4, boost 8, scrap capacity 10, cube capacity 1. | READ | `scripts/asset_logic.py . ActorPlayer`. |
| F-new-16 | A save keys machines by (kind, unlock index), and cranes, puzzles and relics by `_saveId` strings. | READ | `GameSaveData`, `GameSaveMachineEntry` in `scripts/dump_types.py`. |

Open questions:

- Does a negative Speed relic slow the player (is `WalkBonus` an add to `WalkSpeed`)? T1.
- Is recharge "inside any active zone", and is a machine's zone active only while the machine is live?
- What `RobotDock.HomeShift` does with a lot that cannot be fitted into the home zone.
- Whether `BonusPickup`, `DropOwnScrap`, `Replace` and `Launch` work (no shipped template uses them).
- How many floppies a safe drops for `PackCap` 4 (T3 counts it).
- What `_unlockEverything` and `_useRequirements` switch besides the mega tab.
- Whether Warp to Top unlocks with an empty `_signalGates`, and what a save made with another gate list does.
- Whether `GameSave.EnsureRelicMap` reads the scene's spawn volumes (so a new definition must have a spawn point to be
  restored).
- Whether a new `SpawnableDefinition` with a new mesh renders near and far, and whether GPU-driven buffers accept it.
- Whether the installer can safely add resources.assets to its set (backup, hash list, restore).
- What `StreamingAssets/EntityScenes/scene_info.bin` holds.
- Whether two machines with the same kind and unlock index break saving.

## Scripts in this folder

All read only; each takes the editor checkout (for example `out/mechanics`) as its first argument and finds the game
through `SCRAPEDIT_CONFIG=<repo>/editor/config.json`.

- `scripts/dump_types.py`: every type of the game's own assemblies with fields, enum values, statics and method
  addresses. `<venv>/bin/python -I scripts/dump_types.py out/mechanics > types.txt` (about 30 s; numpy needed).
- `scripts/callers.py`: direct callers of named methods. `<venv>/bin/python -I scripts/callers.py out/mechanics Class.Method ...`
- `scripts/mb_inventory.py`: MonoBehaviours per script class in level2, sharedassets2, resources and
  globalgamemanagers.assets, and the MonoScript list. `.venv/bin/python -I scripts/mb_inventory.py out/mechanics`
- `scripts/scene_logic.py`: level2 logic components with path, world position and fields; optional class names.
  `.venv/bin/python -I scripts/scene_logic.py out/mechanics [Class ...]`
- `scripts/asset_logic.py`: logic assets in sharedassets2 and resources; optional class names.
  `.venv/bin/python -I scripts/asset_logic.py out/mechanics [Class ...]`
- `scripts/breaks_into.py`: which templates use which reward hooks. `.venv/bin/python -I scripts/breaks_into.py out/mechanics`
- Disassembly: the repository's `evidence/yard_disasm.py Class.Method ...` with a venv that has `capstone` and `numpy`
  (made here in the session scratch folder).

## Addendum, 2026-12-21: could a game mode be added or changed?

Asked by the owner after the report: "could we introduce or change a game mode? i.e. change what overcharged
includes or the parameters of no reboot?" Answered from section A5 and A4 above; nothing new was read. Status:
documented only, by the owner's decision. No test level has been built and nothing is in the repo or the register.

- A new mode: no (grade 4). The three modes (normal, New Game Plus which players call overcharged, No Reboot) are
  chosen in the main menu from player preferences, in code. Level data cannot add one or define what one means.
- No Reboot parameters: likely yes (grade 1). `LevelScrap._noRebootUpkeep` (12 stages, Solo/Duo/Trio prices) is in
  `level2`, the file the editor already writes. Each stat's `NoRebootLevel` is in `StatUpgradeConfig`
  (`resources.assets`, which the editor does not install).
- What overcharged includes: likely can be thinned, not extended (grade 1). `NewGamePlus.CollectSkills` and
  `CollectRelics` gather every skill and relic; `Skill._excludeFromDebugUnlock` is a per-skill flag (set only on the
  `_x10` robot skills) in shared files, not in `level2`.
- Co-op and general: `_duoTrashBonusHp`, `_trioTrashBonusHp`, `CoopTuning`, `_autosaveSeconds`, `_cleanup`, the
  ending's timings: data.
- Not known: what a No Reboot stage does besides its price, and whether the code follows the table's length;
  whether the exclude flag is honoured for every skill; what `_unlockEverything` switches besides the mega tab.
- Sharing wrinkle: the upkeep table travels with a level; the skill flags and upgrade settings are in files shared
  by the whole game, so a level changing them changes every level while installed. Needs a decision before the
  editor offers it.
- Cheapest test when wanted: halve the first No Reboot upkeep price in a small level and start a No Reboot run.
