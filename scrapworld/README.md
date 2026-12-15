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

## Tests

```
python -m unittest discover -s scrapworld/tests
SCRAPWORLD_CONTRACT_TOOLS=/path/to/site/contract/tools python -m unittest discover -s scrapworld/tests
```

The second form also compares the content hash with the contract's reference tool on every example and sample.
`python scrapworld/tests/make_samples.py` rewrites the samples; review the change of `samples.json`.
