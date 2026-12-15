# SPDX-License-Identifier: GPL-3.0-or-later
"""The light check: every check of a world file that needs no game data, in one call that never raises on bad input.

    result = light_check(path_or_bytes, Limits(max_file_bytes=4 << 20))
    if result["ok"]: ... result["content_hash"], result["world"]["name"], result["preview_png"] ...
    else: show result["messages"]

What it cannot check (it has no map): object ids the game build lacks, positions off this map's ground, where the base
may stand, the scrap grid of a pour_delta.f64 file (only that it is finite), the stated counts, and whether the
preview shows the level. The editor checks all of these on import.
"""
import dataclasses
import os

import numpy as np

from .container import read_members
from .contenthash import content_hash_members, file_sha256
from .core import (CAPS, CTRL_RE, MAX_FILE, N, PREVIEW_MAX_PX, WorldError, _json, check_level, check_sculpt,
                   check_stated_pieces, check_world, scrap_full, scrap_grid, scrap_member, size_text)
from .preview import check_preview

MAX_JSON_DEPTH = 256


@dataclasses.dataclass(frozen=True)
class Limits:
    """Caps for one light check. Each is clamped to the format's own cap (a limit can only be lowered).

    max_file_bytes   the whole file (default: the editor's 32 MB; the site passes its upload cap)
    member_bytes     {member name: bytes}, uncompressed, for the members named (others keep core.CAPS); the grids
                     must still be exactly 600 x 600, so lowering a grid's cap refuses every file
    preview_max_px   width and height of the preview picture
    max_json_depth   nesting of world.json and level.json (a real level nests 4 deep)
    strict_preview   refuse PNG chunks other than the picture and fixed-size colour notes (preview.PNG_CHUNKS)
    """
    max_file_bytes: int = MAX_FILE
    member_bytes: dict = dataclasses.field(default_factory=dict)
    preview_max_px: int = PREVIEW_MAX_PX
    max_json_depth: int = 16
    strict_preview: bool = True

    def caps(self):
        out = dict(CAPS)
        for k, v in (self.member_bytes or {}).items():
            if k not in CAPS:
                raise ValueError(f"unknown member: {k}")
            out[k] = min(CAPS[k], _whole(v, f"member_bytes[{k}]"))
        return out

    def clamped(self):
        return dataclasses.replace(
            self, max_file_bytes=min(MAX_FILE, _whole(self.max_file_bytes, "max_file_bytes")),
            preview_max_px=min(PREVIEW_MAX_PX, _whole(self.preview_max_px, "preview_max_px")),
            max_json_depth=min(MAX_JSON_DEPTH, _whole(self.max_json_depth, "max_json_depth")))


def _whole(v, what):
    if isinstance(v, bool) or not isinstance(v, int) or v < 1:
        raise ValueError(f"{what} must be a whole number of at least 1")
    return v


def _limits(limits):
    if limits is None:
        return Limits()
    if isinstance(limits, Limits):
        return limits.clamped()
    if isinstance(limits, dict):
        return Limits(**limits).clamped()
    raise TypeError("limits must be a Limits, a dict or None")


def _load(source, max_file):
    """The file's bytes, reading at most max_file + 1 from a path."""
    if isinstance(source, (bytes, bytearray, memoryview)):
        if memoryview(source).nbytes > max_file:
            raise WorldError(f"file is larger than {size_text(max_file)}")
        return bytes(source)
    if isinstance(source, (str, os.PathLike)):
        try:
            with open(source, "rb") as f:
                data = f.read(max_file + 1)
        except OSError:
            raise WorldError("the file cannot be read")
        if len(data) > max_file:
            raise WorldError(f"file is larger than {size_text(max_file)}")
        return data
    raise WorldError("not a world file")


def light_check(source, limits=None):
    """Check a world file (bytes, or a path) without game data. Never raises on bad input: returns a dict with

    ok            True when the file passed
    messages      the reasons it was refused (empty when ok): plain sentences, the editor's own wording, control and
                  direction characters removed; a message can quote up to 80 characters of the file (an object id,
                  a field name), so show it as text, escaped
    file_bytes, file_sha256         when the file could be read
    format, scrap_member, world, stated_counts, level_name, steam_build, content_hash, preview_png   when ok:
                  world is {name, author, notes, created, exported, editor_version, game_build} as cleaned text;
                  stated_counts are the counts world.json states (unverified) or None; steam_build is level.json
                  game.steam_build or None; preview_png is the picture re-encoded (bytes)
    error         the exception's type name, when the check itself failed (a bug or no memory), for logs only

    limits: a Limits, a dict of its fields, or None (the defaults). Bad limits raise ValueError or TypeError."""
    lim = _limits(limits)
    caps = lim.caps()
    res = {"ok": False, "messages": [], "file_bytes": None, "file_sha256": None}
    try:
        data = _load(source, lim.max_file_bytes)
        res["file_bytes"], res["file_sha256"] = len(data), file_sha256(data)
        raw = read_members(data, lim.max_file_bytes, caps)
        wj = check_world(raw, lim.max_json_depth)
        fmt = wj["format"]
        level = check_level(_json(raw["level.json"], "level.json", lim.max_json_depth), fmt)
        scrap = scrap_grid(raw)
        if scrap_member(raw) == "pour.f64":                 # the grid itself: its range can be checked
            scrap_full(scrap)
            check_stated_pieces(raw, wj["counts"])
        check_sculpt(np.frombuffer(raw["sculpt.f32"], "<f4").reshape(N, N))
        preview = check_preview(raw["preview.png"], lim.preview_max_px, lim.strict_preview)
        chash = content_hash_members(raw)
    except WorldError as e:                                  # may quote up to 80 characters of the file's own text
        res["messages"] = [CTRL_RE.sub("", str(e))]
        return res
    except MemoryError:
        res.update(messages=["the file needs more memory to check than the site allows"], error="MemoryError")
        return res
    except RecursionError:
        res.update(messages=["the file is nested too deeply to check"], error="RecursionError")
        return res
    except Exception as e:                                   # a bug in the check: refuse, never pass
        res.update(messages=["the file could not be checked"], error=type(e).__name__)
        return res
    res.update(ok=True, format=fmt, scrap_member=scrap_member(raw), world=wj["world"], stated_counts=wj["counts"],
               level_name=level.get("name"), steam_build=(level.get("game") or {}).get("steam_build"),
               content_hash=chash, preview_png=preview)
    return res
