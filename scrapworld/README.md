# scrapworld

The `.scrapworld` share file format of the SCRAPSCRAP level editor, checked without game data. The editor
(`editor/worldfile.py`) and the level sharing website run this same code: the editor adds the checks that need its
base data (the map's object ids, extent and origin, where the base may stand, the shipped scrap grid), the website runs
the rest as its light check.

Needs Python 3.10 or newer, numpy and Pillow. It imports nothing from the editor.

## Layout

```
scrapworld/
  pyproject.toml
  src/scrapworld/
    core.py          constants, WorldError, text and name helpers, schema primitives, world.json, level.json, grids
    container.py     the zip: exact member names, plain files, stored or deflated, bounded reads
    preview.py       the preview PNG: size limit, optional chunk allow list, re-encoded
    contenthash.py   the site contract's content hash and file hash
    light.py         light_check and Limits
  tests/
    make_samples.py  writes samples/ (valid and deliberately broken files, made from nothing)
    samples/         the sample files and samples.json (what each must give)
    test_*.py        unittest, no other test tool needed
```

The `src` layout keeps the package importable only as `scrapworld`: the editor puts `scrapworld/src` on its path (no
install step for players), and an install from a git URL with `subdirectory=scrapworld` gets exactly this folder.

## Install (the website)

Pin a release tag of the editor repository (a tag that holds this folder: v1.1.0 and older do not):

```
pip install "scrapworld @ git+https://github.com/andycop/scrapscrap-explorer@v1.2.0#subdirectory=scrapworld"
```

In `requirements.txt` the same line, one per tag. Moving the site to a newer tag is a deliberate change: the light
check then accepts what that editor release writes.

## The light check

```python
from scrapworld import Limits, light_check

result = light_check(path_or_bytes, Limits(max_file_bytes=4 << 20))
if result["ok"]:
    result["format"], result["content_hash"], result["file_sha256"], result["world"]["name"]
    result["stated_counts"], result["steam_build"], result["preview_png"]
else:
    result["messages"]          # plain sentences, safe to show
```

It never raises on bad input; bad limits raise `ValueError` or `TypeError`. `Limits` holds `max_file_bytes`,
`member_bytes` (per member, uncompressed), `preview_max_px`, `max_json_depth` and `strict_preview`; each can only lower
the format's own caps. With the site's 4 MB cap the largest allocations are the members themselves (at most 4 MB of
JSON, two grids of 1.44 and 2.88 MB, a 4 MB preview decoded to at most 1024 x 1024 pixels).

What it cannot check without the map: object ids the game build lacks, positions off this map's ground, where the base
may stand, the scrap grid of a `pour_delta.f64` file beyond being finite, the stated counts (except a cleared level's
pieces, below), and whether the preview shows the level. The editor checks these on import.

Rules for files from strangers, applied by the light check and by the editor's import alike (they refuse only files
no editor writes):

- the zip has no zip64 records (a world file never needs them);
- the end record checked is the one Python's zipfile will use (`container.end_record_offset`, found the way zipfile
  finds it), so a signature hidden in its fields or in a comment cannot point the check at another record;
- its central directory is at most 8 KB (`DIRECTORY_MAX`, the editor's limit; five entries take about 300 bytes) and
  ends exactly where the end record starts, on one disk, with the same entry count on this disk as in all, and that
  count is five;
- no member name holds a NUL byte (zipfile cuts a name at the NUL, so `world.json<NUL>x` would read as `world.json`);
- a cleared level (`pour.f64`, the grid itself) that states counts states `pieces` equal to the grid's total, rounded
  to a whole piece (`check_stated_pieces`). A `pour_delta.f64` file's count needs the map and is left to the editor's
  own summary.

Where it is stricter than the editor's import (on files no editor writes): JSON nested deeper than `max_json_depth`,
and with `strict_preview` a preview holding PNG chunks other than the picture and fixed-size colour notes (text,
colour profiles, animation).

## Formats

`world.json` `format` says what a file may hold; a reader refuses a format it does not know with "unsupported world
file format (made by a newer editor?)". The editor writes the lowest format that holds the level:

- 1: the shipped map with changes (`pour_delta.f64`).
- 2: also objects left out of the game, rider scrap released or laid at a pose, every cliff sunk (a cleared level,
  `pour.f64`), the old relief kept under generated terrain, pour pieces mixed or seeded, a moved or lifted base.
- 3 (since the release after 1.4.2): also `level.json` `physics_area`, the area painted with the editor's Physics
  brush: `{"cells": text}`, text the base64 (standard alphabet, no line breaks, one spelling only) of a bit mask of
  the 600 x 600 grid in the order of the grid members, one bit a cell, the first cell in the highest bit of the first
  byte (numpy `packbits`), at least one cell painted (`physics_area_text`, `physics_area_mask`). Written only when an
  area is painted, so a level with nothing painted stays readable by every editor that reads its format.

The area is inside `level.json` rather than a sixth member on purpose: readers of formats 1 and 2 refuse any file
whose zip does not hold exactly the five members before they read `world.json`, with "world file must contain
exactly: ...", which would not tell the user that a newer editor made the file. With five members they read the
format number and say so. The content hash covers `level.json`, so it covers the area: two levels that differ only in
their painted area have different hashes. The area adds a few hundred bytes to a file as the editor packs it (a fully
painted map about 200 bytes, a random half of the cells about 45 KB at worst).

## What a file the editor writes holds

Since 1.3.0 the editor writes every world file (Export world, Share, the shipped examples) without marks of the
computer, clock or working habits it was made with, and on the same install (the same editor with the same Python and
libraries) the same saved level always gives the same bytes. Another install can compress the same contents
differently (the zlib build decides the deflate output), so identical files across computers are not promised: the
level, the grids and the content hash are what stay the same. The format is unchanged (format 1 and 2 as before;
every field below was already optional), so 1.2.0 reads these files.

- `world.json`: `format`, `kind`, `name`, `author`, `notes`, `editor_version`, `game_build`, `counts`. No `created`
  or `exported`. `game_build` holds the two hashes only when they are the shipped files of a game version the editor
  knows, else it is `{}` (the import then says the file does not say which build it was made for).
- `level.json`: no `created` or `modified`; `game` holds `steam_build` and `migrated_from` (Steam build numbers), no
  `platform`; `grid` holds `nx`, `nz`, `cell`, `x0` and `z0` only; road ids are `road-1` to `road-n` in list order;
  `pour.strokes` is an empty list; `objects` holds only changed objects, sorted by id, and an unplaced building,
  puzzle, relic or safe has no `x`, `z` or `yaw` (an unplaced crane keeps them: the build reads them).
- the zip: every entry dated 1980-01-01 00:00:00, system 3 (Unix), permissions 0644, deflated at level 9.

Files from older editors still carry times, a platform, the brush log and clock-made road ids; readers accept both.
Of these, the content hash covers what is in `level.json` other than `name`, `created` and `modified`: the platform,
the road ids, the brush log, the grid text and an unplaced object's old position. A level exported again by 1.3.0 has
a new content hash when its file held any of them (every file from an older editor holds the grid text).

## Tests

```
python -m unittest discover -s scrapworld/tests
SCRAPWORLD_CONTRACT_TOOLS=/path/to/site/contract/tools python -m unittest discover -s scrapworld/tests
```

The second form also compares the content hash with the contract's reference tool on every example and sample.
`python scrapworld/tests/make_samples.py` rewrites the samples; review the change of `samples.json`.
