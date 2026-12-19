# Evidence scripts

These scripts are the measurements behind the MEASURED facts (and a few READ facts) in
[../docs/game-facts.md](../docs/game-facts.md). Anyone with the game installed can rerun them and compare the printed
figures with the register. They contain only code: no game data, no machine paths. Nothing they do writes to the
game files, the editor's data or a player's save folder.

## How to run

From the repository root, with the repo's interpreter:

    .venv/bin/python -I evidence/<script>.py [arguments]

- Game files come from the editor's own settings: `paths.game_data_dir()` (the installed game's data folder, for the
  type information of the game's scripts) and `paths.pristine_dir()` (the original, unmodified `level2`,
  `sharedassets2.assets` and `resources.assets`). If the editor runs for you, these are already set.
- `map_totals.py` and `save_keys.py` also read the editor's exported base data (`paths.base_dir()`), which the
  editor makes at its first start for a game version.
- Things that are not in the editor's settings are command line arguments: save files (`save_keys.py`, `save_fields.py`), built level
  folders (`puzzle_sink.py`, `seat_clearance.py`) and folders to weigh (`folder_sizes.py`). `box3d_library.py` takes
  game folders (default: the editor's), for example the Linux and the Windows build to compare.
- `box3d_library.py` loads the game's Box3D library into its own process to ask it its version, which runs the
  library's own start-up code. Apart from `editor/config.json`, which the editor's settings code makes on a checkout
  that has none, it writes nothing.
- Several scripts read the 920 MB `sharedassets2.assets` and take 15 to 25 seconds; none needs the game to run.
- The figures in the register were taken on Steam build 27323992 (Linux). Other builds may differ.

## Scripts

| Script | Fact ids | What it prints |
|---|---|---|
| `shape_resting.py` | F-003 (measured); F-004, F-005 (read values shown) | Median clearance of the lowest resting pieces above the terrain with the template's true shape and offset ("TRUE", overall -0.0021 m, so 2 mm) against a box centred on the record position ("EDITOR"); the safe templates' box half extents and offsets; the range of template box half extents. |
| `map_totals.py` | F-006, F-007, F-008, F-084, F-177, F-178 | Piece counts (loose, building, safe) and scrap totals, buildings by type, riders and the buildings they rest on, pile height above ground per puzzle and relic, and which building footprint boxes hold each safe centre. Reads the editor's export of the baked records. |
| `crane_geometry.py` | F-009, F-103 (measured); F-100, F-101, F-102 (read) | Per shipped crane: tower and pad height against the ground, pad distance, power and RAM cost; then the `ActorCrane._config`. |
| `crane_base.py` | F-192 | Per shipped crane, in the frame of its root: the colliders and visible mesh bounds that reach below 3 m above the root (the base plate, the control desk, the mast), the outline over them and its lowest point, the `DumpPad` child's mesh, and the shipped ground under the root and under the outline with how far the base plate's underside and top stand from it. |
| `collider_reach.py` | F-074, F-079 | Largest horizontal collider reach of each `Puzzle_*` root (0.53 to 0.54 m for the 14 terminals) and of each `ActorRelic_*` root (no collider at all). |
| `puzzle_sink.py` | F-076 | Lowest collider and mesh bounds of two puzzle terminals against the ground, for the pristine scene and for any built level folder given as `label=folder`. |
| `base_extent.py` | F-141 (read), F-142 | Base origin, the box collider corners farthest from it (horizontal m), and the farthest object origin. |
| `terrain_wall.py` | F-145 (read), F-146, F-147 | Core terrain tile origin, scale, x and z range, height range (stored and shipped), and the world wall boxes with `_playerBlocker`. |
| `save_keys.py` | F-060, F-061, F-062, F-024 | Per save file: the number of destroyed keys, the decoded largest key, whether they are sorted and distinct, `towerNext`, `lostScrap`, and the check of cubes made against total scrap divided by 10. Read only; pass the save files as arguments. |
| `save_fields.py` | F-169 to F-176 | Per save or progression file: container, top-level and one-level-down fields with types and sizes, then play time, the new-game marker, start time, level identity (`bakeHash` across files), ending-like and checksum-like fields, and the cleanup milestone times from the log. Read only; pass the files as arguments. |
| `folder_sizes.py` | F-163 | Total byte size of each folder given (equals `du -sb`). |
| `seat_clearance.py` | issue #46 (README: round pieces) | Per piece of built levels given as `label=folder` (optionally only within `--at=x,z,r`): clearance of its template shape's lowest point, its smallest clearance (below 0: how deep it reaches into the ground) and, for boxes, the air under the highest part of the underside. With `--safes`: each of the 20 original safe records' stored half extents against its template's box half extents and shape offset (READ: three store the box half extents, 17 the half extents grown by the offset). |
| `box3d_library.py` | F-186 | Per game folder: every file named like box3d in its plugin folders, with its kind (ELF, PE, Mach-O) and processor, size, SHA-256 and the number of functions named b3... it exports (read from the file, on any system; not for Mach-O); for a library this system can load, what `b3GetVersion` and `b3IsDoublePrecision` answer through ctypes; the library `tools/box3d.py` takes on this system; and the export names in which the libraries listed differ. |
| `mesh_gaps.py` | issue #23 (README: the scrap the build moves) | Per level folder given as `label=folder` (built levels, or the pristine folder for the original map): the loose pieces with more than 5 cm, 25 cm and 1 m of air under them by their visual meshes on 4 cm columns, the pieces that rest only on each other and the groups they form, the pieces whose mesh reaches more than 10 cm into the ground, and the safes off the ground; with `--at=x,z,r` the same counts within r m of a point. |
| `held_ground_steps.py` | none (the editor's own ground: footing rule 4, `editor/foundations.py`) | Per level folder given: the ground the editor composes as up to footing rule 3 (distance to a building over the 16 nearest piece centres, no step limit), with the distance over every piece, and with the step limit as well (rule 4): the largest step between neighbouring tile samples on the ground the limit eases and how many are over the limit, 2 m and 5 m; single samples more than 5 m and 1 m off all eight neighbours; 1 m cells with more than 5 m within 3 x 3 on held ground; the height of one named sample and the largest step in a named box; that the samples kept for the pieces, the base's plateau and the ground no building holds are untouched by the limit; how much changed from rule 3; the buildings' vertical shifts and the riders poured as the build works them out; compose times. Reads the level and the editor's base data only: no build, no game. |

## Scripts for the game's scrap pour-and-settle code

These back F-194 to F-208. They read the game's type information (`il2cpp_data/Metadata/global-metadata.dat`) and its
code file as bytes, through `il2cpp_read.py` (a module the others share, not a script to run; metadata version 31,
Linux and Windows builds, not macOS). `yard_classes.py`, `yard_settings.py` and `yard_callers.py` take another game
data folder as their one argument, for example the Windows build.

| Script | Fact ids | What it prints |
|---|---|---|
| `yard_classes.py` | F-194 (read); field offsets used by F-195, F-196, F-199, F-200, F-204 to F-208 | The classes named Yard... and the classes around them, and the physics binding's `Box3D.WorldDef`: fields with offsets, methods, enum values, constants. |
| `yard_settings.py` | F-195, F-196, F-198 (read) | The start values of `YardSettleSettings` and `YardPour.Settings`, from their constructors; whether any class stores such settings. |
| `yard_callers.py` | F-197, F-201; part 3 for F-204 to F-208 | Direct calls into the Yard classes from the rest of the code; the flags at each call that makes a piece's physics body (Linux build); what the settle methods call. About half a minute. |
| `yard_shapes.py` | F-199, F-200, F-202 (read), F-198 (asset part), F-203, the save keys of F-208 | Collision shape kinds per template and per piece, material values, `shapeInset` against `scalableInstances`, the baked world's layers, `Site` and hash; with save files as arguments, their `bakeHash` against it and their `destroyedKeys` split into layer id and piece key. |
| `yard_disasm.py` | F-204 to F-208, `Workers` in F-195 (read from the listing) | An annotated disassembly of named methods. Needs the Capstone disassembler in a virtual environment of your own; it is not one of the editor's requirements. The facts were read from this listing: the listing can be rerun, the reading is not automatic. |

## Reproduction status (build 27323992, Linux, 2026-12-13)

| Fact | Result |
|---|---|
| F-003 | Reproduced: overall median -0.0021 m (12,037 pieces). With a box centred on the record position the median is -0.085 m. |
| F-006, F-007 | Reproduced exactly (246,106 = 241,737 + 4,349 + 20; scrap 256,829 = 252,440 + 4,349 + 40). |
| F-008 | Reproduced (83 buildings: 40, 31, 12; 24,522 riders on 79 buildings). |
| F-009, F-103 | Reproduced (tower and pad against ground -0.34/-0.04, -0.30/-0.31, -0.49/-1.05; pads 31.5, 44.1, 42.6 m). |
| F-024 | Reproduced: 25,632 + 422/10 = 25,674 cubes against 25,682.9, 0.03 percent apart. |
| F-060, F-061 | Reproduced (gzip JSON, `destroyedKeys` decoded sorted and distinct; 246,106 keys in the full-game save). |
| F-062 | Reproduced (400 keys, largest 351,970). |
| F-074, F-079 | Reproduced (0.53 to 0.54 m; relic roots 0 colliders). |
| F-177, F-178 | Reproduced as stored values from base data format 4 (2.73 to 16.95 m; Speed 0.85, CompactBot 1.39). See the limits below. F-075 and F-080 (format 3, record-centred boxes) no longer reproduce and are under Disproved. |
| F-076 | Reproduced on a built level: terminal with its lowest collider on the ground (-0.03 m), mesh bottom -0.53 m below ground. |
| F-084 | Reproduced (18 of 20 in a box; Safe Small 13 and Safe Large 20 in none). |
| F-142 | Reproduced (18.47 m corner, 18.93 m object origin). |
| F-146, F-147 | Reproduced (x -327.0 to 273.0, z -337.0 to 263.0; origin y -140.62, scale 700; ground -47.9 to 118.9). |
| F-169 to F-176 | Reproduced on three saves and their logs (see the facts for the figures). |
| F-163 | Partly: 929,947,017 and 924,723,652 bytes reproduce exactly; the built level is now 931,595,364 (the register says 931,595,238). |
| F-194 to F-203 | Reproduced 2026-12-19 on the Linux build, each row's figures against its script's output; `yard_classes.py` and `yard_settings.py` also on the Windows build of the same Steam build, with the same output apart from addresses and the type total. F-203 on three saves (246,106, 22 and 15,847 destroyed keys). |
| F-204 to F-208 | Read again 2026-12-19 from `yard_disasm.py` listings of the methods each row names (Linux build). The full-game save's keys fit F-208: 244,580 with high part 1 and 1,526 with high part 2, every low part a `Key` of that layer. |
| F-186 | Measured 2026-12-16 with the script's first run, on the Linux game and on the Windows build of the same Steam build: Box3D 0.1.0, single precision, 593 functions named b3... in `libbox3d.so`; the same names in `box3d.dll`; `box3d_d.dll` with `b3CreateWorldDoublePrecision` for `b3CreateWorld`. Run again by Windows CPython 3.12.10 under Wine on the Windows build: `box3d.dll` 0.1.0, single precision; `box3d_d.dll` 0.1.0, double precision. |

## Limits and open points

- F-177 and F-178 print the `orig_cover` values the editor exported (`editor/export_base.py`, a 7 m window maximum over the
  baked pile surface). The script shows the numbers, the measurement itself is that exporter.
- F-076 needs a built level folder to compare; the pristine scene alone shows the shipped terminals, not the sink.
  Without a built level, the figure cannot be rerun.
- `box3d_library.py` loads only libraries made for the system it runs on: on Linux it reads the Windows libraries'
  export tables but cannot ask them their version or precision. F-186 has those from a run by Windows Python under
  Wine (Proton) on Linux; a run on Windows itself has not been made.
- F-163 as worded says "the game folder"; `folder_sizes.py` shows the installed game's data folder is about 2.8 GB. The
  0.9 GB figures are the pristine backup folders and a built level.
- `save_keys.py` decodes with the rule that matches F-060 and F-062 on a short save: it drops the high 32 bits of the
  first value. In the full-game save the first raw value is 4,294,967,297 and its decoded maximum is 4,294,968,822. The
  high part is the layer's id (F-208); `yard_shapes.py <save>` decodes without dropping it and splits each key into layer
  id and piece key. The count (F-061) does not depend on it.
- The pour-and-settle rows (F-194 to F-208) describe code that nothing in the shipped game calls (F-197). They say what
  the code holds, not what the running game does, and F-204 to F-208 rest on reading a disassembly listing of the Linux
  build. `yard_callers.py` part 2 and `yard_disasm.py` read the Linux build only.

## MEASURED facts without a script here

None of the MEASURED rows is left without a script. Rows that depend on a person playing (SEEN) are not measurements
and are not covered. F-177 and F-178 are covered only through the editor's export, as stated above.
