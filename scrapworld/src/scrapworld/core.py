# SPDX-License-Identifier: GPL-3.0-or-later
"""The .scrapworld format without game data: constants, the error type, text and name helpers, the schema
primitives, the world.json check, the level document check and the grid checks.

A world file is a zip (deflate) holding exactly these members and nothing else:
  world.json       format, name, author, notes, timestamps (UTC), editor version, the game build the level was
                   authored against (sha256 of the two pristine files) and summary counts for display
  level.json       the level document (schema below, anything machine-specific left out). In world file format 3
                   it also holds physics_area: the area painted with the editor's Physics brush (physics_area_text)
  sculpt.f32       the sculpt delta grid, 600 x 600 float32 little endian (already a difference from the terrain)
  pour_delta.f64   the scrap grid as a difference from the shipped scrap grid, 600 x 600 float64 little endian.
                   Both grids are float32, so their difference is exact in float64 and float32(base + delta)
                   reproduces the level's pour grid bit for bit. Untouched cells store 0.
  pour.f64         instead of pour_delta.f64, for a cleared level (settings.sink_all_cliffs, set by Clear the map and
                   the blank map; world file format 2 only): the scrap grid itself, 600 x 600 float64 little endian,
                   so the file holds no grid taken from the game. A file holds exactly one of the two.
  preview.png      a top-down render made by the editor (hillshade, scrap, roads, object markers), no game art

Some checks need the editor's base data (the map's object ids, its origin, where the base stands). check_level takes
them from a GameData object; without one it runs the format-only checks (FormatOnly), which the website's light check
uses. The two share every other line, so their messages and their order are the same.
"""
import base64
import binascii
import datetime
import json
import math
import re

import numpy as np

N = 600                                                # grid cells per side (1 m cells)
FORMAT = 1                                             # level.json "format", and the world file format of most levels
LEVEL_FORMAT = FORMAT
FORMATS = (1, 2, 3)                                    # world file formats this package reads
# Format 2 is written only when a level uses what format 1 cannot hold: objects left out of the game
# (objects[id].unplaced, the clean map), a building's rider scrap released or laid at a pose (objects[id].riders,
# riders_at), settings.sink_all_cliffs, terrain old_relief "keep", pour pieces "mix" or a seed, or a base moved or
# lifted or with a blend width of its own (level "base"). Everything else is written as format 1, so older editors keep reading it.
# Format 3 is written only when a level has a painted physics area (level.json "physics_area"), so a level with nothing
# painted stays readable by editors that read format 2. The area travels inside level.json, not as a member of its
# own: a reader of formats 1 and 2 refuses a file with a sixth member before it reads world.json ("must contain
# exactly ..."), and refuses a format it does not know with "unsupported world file format (made by a newer editor?)".
KIND = "scrapworld"
EXT = ".scrapworld"
GAME_FILES = ("level2", "sharedassets2.assets")        # world.json game_build keys

MAX_FILE = 32 << 20                                    # compressed world file (the editor's cap)
CAPS = {                                               # uncompressed size of each member (bytes)
    "world.json": 64 << 10,
    "level.json": 4 << 20,
    "sculpt.f32": N * N * 4,
    "pour_delta.f64": N * N * 8,
    "pour.f64": N * N * 8,                             # the scrap grid itself (a cleared level, format 2)
    "preview.png": 4 << 20,
}
MEMBERS = ("world.json", "level.json", "sculpt.f32", "pour_delta.f64", "preview.png")    # scrap grid as a difference
MEMBERS_ABS = ("world.json", "level.json", "sculpt.f32", "pour.f64", "preview.png")      # scrap grid absolute
MEMBER_SETS = (MEMBERS, MEMBERS_ABS)
MEMBERS_TEXT = "world.json, level.json, sculpt.f32, pour_delta.f64 or pour.f64, preview.png"
EXACT_SIZE = {"sculpt.f32": N * N * 4, "pour_delta.f64": N * N * 8, "pour.f64": N * N * 8}
SCRAP_MEMBERS = ("pour_delta.f64", "pour.f64")
DIRECTORY_MAX = 8 << 10                                # the zip's central directory (the editor's choice: five entries
                                                       # as the editor writes them take about 300 bytes)
PREVIEW_MAX_PX = 1024

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")   # \Z, not $: $ also matches before a final line break
# The names Windows keeps for devices, with or without an extension and in any case. The editor's own rule: no level
# is given one on any system, so that a level folder made on one system can be made on another.
DEVICE_NAMES = frozenset(["CON", "PRN", "AUX", "NUL"] + [f"{d}{i}" for d in ("COM", "LPT") for i in range(10)])
HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
ADDED_RE = re.compile(r"^crane:added:([0-9a-f]{32})$")
STAMP_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.+Z-]{0,24}$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
CTRL_RE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f​-‏‪-‮⁦-⁩﻿]")

# The editor's own vocabulary (editor/compose.py; editor/tests/test_format_split.py checks they agree).
FOUNDATIONS = ("original", "surface", "conform", "rest")
TERRAIN_MODES = ("original", "generated")
TERRAIN_KEYS = ("mode", "seed", "mean", "broad", "rolling", "detail", "micro", "ridge", "edge_keep", "edge_blend")
OLD_RELIEF = ("smooth", "keep")
POUR_PIECES = ("local", "mix")
PAD_KEYS = ("enabled", "margin", "feather", "height")  # a building's pad
BASE_SAME_M = 1e-6                                     # a base within this of where it ships is not moved
BASE_FEATHER_RANGE = (2.0, 40.0)                       # level base "feather" in metres (the editor's own limits)
STROKE_MODES = ("pour", "erase", "move")
# Object ids: the editor names every map object "<kind>:<name>" (editor/export_base.py); added cranes "crane:added:<hex>".
OBJECT_KINDS = ("building", "puzzle", "relic", "crane", "safe")
MAX_ADDED_CRANES = 32
CRANE_COST_MAX = {"power": 9999, "ram": 99}            # tools/crane_cost.CAPS
# level.json "game": the game version a level was made for (editor/migrate.py). Missing: made before levels recorded it.
# steam_build and migrated_from are Steam build numbers, platform "linux" or "windows".
LEVEL_GAME_KEYS = ("steam_build", "platform", "migrated_from")
MAX_ROADS, MAX_ROAD_POINTS, MAX_ROAD_LENGTH = 64, 256, 20000.0
MAX_STROKES = 50000
HEIGHT_LO, HEIGHT_HI = -140.0, 559.0
XZ_MAX = 1e6                                           # world x, z bound when the map's extent is not known
# Scrap per cell: up to the piece keys a level can hold (2^31), the same limit the builder has.
POUR_MAX = float(2 ** 31 - 1)                          # pieces per cell
TEXT_MAX = {"name": 64, "author": 80, "notes": 4000, "object_name": 64, "road_name": 64, "grid_text": 200}
WORLD_KEYS = ("format", "kind", "name", "author", "notes", "created", "exported", "editor_version", "game_build", "counts")
COUNT_KEYS = ("pieces", "added_cranes", "moved_objects", "roads")
# level.json "physics_area" (format 3): {"cells": text}, text the base64 (standard alphabet, no line breaks) of the
# painted cells as a bit mask of the 600 x 600 grid in the order of the level's grid files (sculpt.f32), one bit a
# cell, 8 cells a byte, the first cell in the byte's highest bit (numpy packbits). At least one cell is painted.
PHYSICS_AREA_BYTES = N * N // 8
PHYSICS_AREA_CHARS = PHYSICS_AREA_BYTES * 4 // 3       # 60,000: 45,000 is a multiple of 3, so no padding


class WorldError(ValueError):
    """The world file is not acceptable. The message is safe to show to the user."""


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def size_text(n):
    """A byte limit in words: whole megabytes as "N MB", else bytes."""
    return f"{n >> 20} MB" if n >= 1 << 20 and n % (1 << 20) == 0 else f"{n:,} bytes"


def clean_text(s, limit, what):
    """Plain text: control and direction override characters removed, length limited (rejected if longer)."""
    if s is None:
        return ""
    if not isinstance(s, str):
        raise WorldError(f"{what} must be text")
    if len(s) > limit:
        raise WorldError(f"{what} is longer than {limit} characters")
    return CTRL_RE.sub("", s.replace("\r\n", "\n").replace("\r", "\n"))


def device_name(name):
    """True if name is one of DEVICE_NAMES once what Windows ignores is taken off: the case, anything from the first
    dot on, and spaces at the end."""
    return isinstance(name, str) and name.split(".", 1)[0].rstrip(" ").upper() in DEVICE_NAMES


def valid_name(name, existing=False):
    """The one rule for level names (the editor's own): text of 1 to 64 letters, digits, - and _ that starts with a
    letter or digit (the whole text: no line break at the end, no dot, no space, no folder), and not a device name
    (DEVICE_NAMES). existing=True leaves the device names in, for naming a level that is already there under one;
    a new level never gets one."""
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        return False
    return existing or not device_name(name)


def safe_name(s):
    """A level name built from untrusted text: only letters, digits, - and _ survive (never a path)."""
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", s if isinstance(s, str) else "")
    s = re.sub(r"-{2,}", "-", s).strip("-_")[:56]
    return s if valid_name(s) else "imported-world"


def free_name(name, exists):
    """name, or name-2, name-3 ... whichever does not exist yet. exists(name) -> bool."""
    name = safe_name(name)
    if not exists(name):
        return name
    for k in range(2, 10000):
        cand = f"{name}-{k}"
        if not exists(cand):
            return cand
    raise WorldError("too many levels with this name")


# ---------------------------------------------------------------- schema primitives

def _num(v, lo, hi, what, integer=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise WorldError(f"{what} must be a number")
    if isinstance(v, float) and not math.isfinite(v):
        raise WorldError(f"{what} must be finite")
    if integer and not (isinstance(v, int) or float(v).is_integer()):
        raise WorldError(f"{what} must be a whole number")
    if not (lo <= v <= hi):
        raise WorldError(f"{what} is out of range ({lo} to {hi})")
    return int(v) if integer else v


def _dict(v, what, allowed, required=()):
    if not isinstance(v, dict):
        raise WorldError(f"{what} must be an object")
    extra = sorted(k for k in v if k not in allowed)
    if extra:
        raise WorldError(f"{what} has unknown fields: {', '.join(str(k)[:40] for k in extra[:5])}")
    missing = [k for k in required if k not in v]
    if missing:
        raise WorldError(f"{what} is missing: {', '.join(missing)}")
    return v


def _list(v, what, limit):
    if not isinstance(v, list):
        raise WorldError(f"{what} must be a list")
    if len(v) > limit:
        raise WorldError(f"{what} has more than {limit} entries")
    return v


def _stamp(v, what):
    if v is None:
        return None
    if not isinstance(v, str) or len(v) > 40 or not STAMP_RE.match(v):
        raise WorldError(f"{what} is not a date and time")
    return v


def _no_constants(c):
    raise WorldError(f"{c} is not allowed in a world file")


def json_depth(data):
    """How deeply arrays and objects nest in JSON bytes, counted without parsing, in one linear pass (no regular
    expression: the text may come from a stranger). Brackets inside strings are not counted. A quote opens or closes
    a string unless an odd number of backslashes stands right before it. An unterminated string runs to the end of
    the text, so brackets after its opening quote are not counted (json.loads refuses such text anyway). For a well
    formed document the answer is exact, so never too low; for malformed text it may be too high or too low, and
    json.loads refuses that text whatever the answer."""
    a = np.frombuffer(bytes(data), np.uint8)
    if a.size == 0:
        return 0
    # backslash runs: [starts, ends); the byte right after a run of odd length is escaped
    edges = np.diff((a == 0x5C).view(np.int8), prepend=np.int8(0), append=np.int8(0))
    starts, ends = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)
    quote = a == 0x22
    escaped = ends[((ends - starts) & 1).astype(bool) & (ends < a.size)]
    quote[escaped] = False
    inside = np.logical_xor.accumulate(quote)            # True from an opening quote up to (not with) its closing one
    opens = (a == 0x5B) | (a == 0x7B)
    at = np.flatnonzero((opens | (a == 0x5D) | (a == 0x7D)) & ~inside)
    if at.size == 0:
        return 0
    step = np.where(opens[at], np.int32(1), np.int32(-1))
    return int(max(0, np.cumsum(step).max()))


def _json(data, what, max_depth=None):
    """Parse untrusted JSON bytes: UTF-8, NaN and Infinity refused. max_depth (None: no limit beyond Python's own):
    refuse deeper nesting before parsing."""
    if max_depth is not None and json_depth(data) > max_depth:
        raise WorldError(f"{what} is nested too deeply")
    try:
        v = json.loads(data.decode("utf-8"), parse_constant=_no_constants)
    except WorldError:
        raise
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise WorldError(f"{what} is not valid JSON")
    return v


# ---------------------------------------------------------------- world.json

def check_world(raw, max_depth=None):
    """Check world.json of a world file whose members (raw: {name: bytes}) passed read_members. Returns
    {format, world (display info: name, author, notes, created, exported, editor_version, game_build), game_build,
    counts (the counts the file states, unverified, or None)}. Raises WorldError."""
    w = _dict(_json(raw["world.json"], "world.json", max_depth), "world.json", WORLD_KEYS, ("format", "kind", "name"))
    if isinstance(w["format"], bool) or w["format"] not in FORMATS or w["kind"] != KIND:
        raise WorldError("unsupported world file format (made by a newer editor?)")
    fmt = int(w["format"])
    if "pour.f64" in raw and fmt < 2:                   # the grid itself (a cleared level) is format 2 only
        raise WorldError("pour.f64 needs world file format 2")
    world = {"name": clean_text(w["name"], TEXT_MAX["name"], "world name"),
             "author": clean_text(w.get("author"), TEXT_MAX["author"], "author"),
             "notes": clean_text(w.get("notes"), TEXT_MAX["notes"], "notes"),
             "created": _stamp(w.get("created"), "created"),
             "exported": _stamp(w.get("exported"), "exported"),
             "editor_version": clean_text(w.get("editor_version"), 40, "editor version")}
    gb = _dict(w.get("game_build") or {}, "game build", GAME_FILES)
    for f, h in gb.items():
        if not isinstance(h, str) or not HEX64_RE.match(h):
            raise WorldError("game build hashes must be sha256 hex")
    world["game_build"] = dict(gb)
    stated = None
    if "counts" in w:
        c = _dict(w["counts"], "counts", COUNT_KEYS + (("unplaced_objects",) if fmt >= 2 else ()))
        stated = {k: _num(v, 0, 10 ** 8, f"counts {k}", integer=True) for k, v in c.items()}
    return {"format": fmt, "world": world, "game_build": dict(gb), "counts": stated}


# ---------------------------------------------------------------- level.json

class FormatOnly:
    """The answers check_level needs from the map, given without the map: every bound that needs the map is widened
    to what the format allows, so a file the editor accepts is never refused here. The editor's base data subclass
    (editor/worldfile.py) answers from the map instead."""

    def xz(self, x, z, what):
        """(x, z) of a world position, refused when out of range."""
        return _num(x, -XZ_MAX, XZ_MAX, f"{what} x"), _num(z, -XZ_MAX, XZ_MAX, f"{what} z")

    def grid_origin(self, x0, z0):
        """Raise WorldError when the grid origin is not the map's."""

    def base(self, bd, world_format):
        """The level.json "base" value to keep (None: the base is where the game ships it, or cannot be told) for a
        "base" field of numbers. Raise WorldError when the base cannot be built there."""
        lift = bd.get("lift", 0)
        lifted = abs(lift) > BASE_SAME_M
        feather = bd.get("feather")
        if world_format < 2 and not lifted and feather is None:      # moved or not needs the map: the editor decides
            return None
        out = {"x": float(bd["x"]), "z": float(bd["z"]), "lift": float(lift) if lifted else 0.0}
        if feather is not None:                          # (whether it is the map's own width needs the map as well)
            out["feather"] = float(feather)
        return out

    def object_kind(self, oid):
        """The kind of the map object with this id, or None when the map has no such object."""
        kind = oid.split(":", 1)[0]
        if kind not in OBJECT_KINDS or ":" not in oid or oid.startswith("crane:added:"):
            return None
        return kind

    def crane_source(self, source):
        """True when source names one of the map's cranes."""
        return (isinstance(source, str) and len(source) <= 128 and self.object_kind(source) == "crane")


FORMAT_ONLY = FormatOnly()


def check_level(doc, world_format=max(FORMATS), game=None):
    """Validate an untrusted level document. Returns a new document built only from known, checked fields
    (machine-specific fields are not part of the schema). world_format: the format of the world file it came in
    (format 1 cannot hold unplaced objects or sink_all_cliffs). game: the map's answers (a FormatOnly); None runs
    the format-only checks. Raises WorldError."""
    game = FORMAT_ONLY if game is None else game
    d = _dict(doc, "level", ("format", "name", "created", "modified", "grid", "settings", "terrain", "sculpt", "roads",
                             "objects", "pour", "game", "base", "physics_area"),
              ("format", "settings", "terrain", "roads", "objects", "pour"))
    if d["format"] != LEVEL_FORMAT or isinstance(d["format"], bool):
        raise WorldError("unsupported level format")
    v2 = world_format >= 2
    out = {"format": LEVEL_FORMAT}
    if "name" in d:
        out["name"] = clean_text(d["name"], TEXT_MAX["name"], "level name")
    for k in ("created", "modified"):
        if k in d:
            out[k] = _stamp(d[k], f"level {k}")
    if d.get("game") is not None:                       # the game version the level was made for
        gm = _dict(d["game"], "level game", LEVEL_GAME_KEYS, ("steam_build",))
        go = {}
        for k in ("steam_build", "migrated_from"):
            if k in gm:
                v = gm[k]
                if not isinstance(v, str) or not v.isdigit() or len(v) > 12:
                    raise WorldError(f"level game {k} must be a Steam build number")
                go[k] = v
        if "platform" in gm:
            if gm["platform"] not in ("linux", "windows"):
                raise WorldError("level game platform must be linux or windows")
            go["platform"] = gm["platform"]
        out["game"] = go

    if d.get("base") is not None:                       # where the level puts the base; left out when as shipped
        bd = _dict(d["base"], "level base", ("x", "z", "lift", "feather"), ("x", "z"))
        for k in bd:
            if k == "feather":
                if bd[k] is None:
                    continue
                _num(bd[k], BASE_FEATHER_RANGE[0], BASE_FEATHER_RANGE[1], "level base feather")
            else:
                _num(bd[k], -1e6, 1e6, f"level base {k}")
        bv = game.base(bd, world_format)
        if bv is not None:
            if not v2:
                if "feather" in bv and not bv["lift"]:
                    raise WorldError("a base with a feather of its own needs world file format 2")
                raise WorldError("a moved or lifted base needs world file format 2")
            out["base"] = bv

    if "grid" in d:
        g = _dict(d["grid"], "grid", ("nx", "nz", "cell", "x0", "z0", "order", "cell_centre", "sidecars"),
                  ("nx", "nz", "cell", "x0", "z0"))
        if g["nx"] != N or g["nz"] != N or g["cell"] != 1 or isinstance(g["cell"], bool):
            raise WorldError("grid must be 600 x 600 cells of 1 m")
        gx, gz = _num(g["x0"], -1e6, 1e6, "grid x0"), _num(g["z0"], -1e6, 1e6, "grid z0")
        game.grid_origin(gx, gz)
        out["grid"] = {k: g[k] for k in ("nx", "nz", "cell", "x0", "z0")}
        for k in ("order", "cell_centre", "sidecars"):
            if k in g:
                out["grid"][k] = clean_text(g[k], TEXT_MAX["grid_text"], f"grid {k}")

    s = _dict(d["settings"], "settings", ("notes", "foundation", "cubes_per_cell", "max_walk_slope", "cover_min",
                                          "pile_volume_per_piece", "pile_blur", "sink_all_cliffs"))
    so = {}
    if "notes" in s:
        so["notes"] = clean_text(s["notes"], TEXT_MAX["notes"], "notes")
    if "foundation" in s:
        if s["foundation"] not in FOUNDATIONS:
            raise WorldError("unknown foundation mode")
        so["foundation"] = s["foundation"]
    for k, lo, hi in (("cubes_per_cell", 0.01, 1000), ("max_walk_slope", 0, 90), ("cover_min", 0, 1000),
                      ("pile_volume_per_piece", 0.001, 1000), ("pile_blur", 0, 100)):
        if k in s:
            so[k] = _num(s[k], lo, hi, f"settings {k}")
    if "sink_all_cliffs" in s:
        if not isinstance(s["sink_all_cliffs"], bool):
            raise WorldError("settings sink_all_cliffs must be true or false")
        if s["sink_all_cliffs"]:
            if not v2:
                raise WorldError("settings sink_all_cliffs needs world file format 2")
            so["sink_all_cliffs"] = True
    out["settings"] = so

    t = _dict(d["terrain"], "terrain", TERRAIN_KEYS + ("old_relief",))
    to = {}
    for k, v in t.items():
        if k == "old_relief":                          # absent means "smooth"; format 1 files leave the default out
            if v not in OLD_RELIEF:
                raise WorldError("terrain old_relief must be one of: " + ", ".join(OLD_RELIEF))
            if v == "keep" and world_format < 2:
                raise WorldError("terrain old_relief keep needs world file format 2")
            if world_format >= 2:
                to[k] = v
        elif k == "mode":
            if v not in TERRAIN_MODES:
                raise WorldError("unknown terrain mode")
            to[k] = v
        elif k == "seed":
            to[k] = _num(v, 0, 2 ** 31 - 1, "terrain seed")
        else:
            to[k] = _num(v, -1000, 1000, f"terrain {k}")
    out["terrain"] = to

    if "sculpt" in d:
        sc = _dict(d["sculpt"], "sculpt", ("file",))
        if sc.get("file", "sculpt.f32") != "sculpt.f32":
            raise WorldError("sculpt file name must be sculpt.f32")
        out["sculpt"] = {"file": "sculpt.f32"}

    roads, total = [], 0.0
    for n, r in enumerate(_list(d["roads"], "roads", MAX_ROADS)):
        w = f"road {n + 1}"
        r = _dict(r, w, ("id", "name", "width", "falloff", "max_grade", "smooth", "points"), ("points",))
        ro = {}
        if "id" in r:
            if not isinstance(r["id"], str) or not ID_RE.match(r["id"]):
                raise WorldError(f"{w} id is not valid")
            ro["id"] = r["id"]
        if "name" in r:
            ro["name"] = clean_text(r["name"], TEXT_MAX["road_name"], f"{w} name")
        for k, lo, hi in (("width", 0.1, 100), ("falloff", 0, 200), ("max_grade", 0.1, 200), ("smooth", 0, 200)):
            if k in r:
                ro[k] = _num(r[k], lo, hi, f"{w} {k}")
        pts = []
        for p in _list(r["points"], f"{w} points", MAX_ROAD_POINTS):
            if not isinstance(p, list) or len(p) != 2:
                raise WorldError(f"{w} points must be [x, z] pairs")
            pts.append(list(game.xz(p[0], p[1], f"{w} point")))
        for a, b in zip(pts, pts[1:]):
            total += math.hypot(b[0] - a[0], b[1] - a[1])
        ro["points"] = pts
        roads.append(ro)
    if total > MAX_ROAD_LENGTH:
        raise WorldError("roads are longer than the map allows")
    out["roads"] = roads

    objs = d["objects"]
    if not isinstance(objs, dict):
        raise WorldError("objects must be an object")
    if sum(1 for oid in objs if isinstance(oid, str) and ADDED_RE.match(oid)) > MAX_ADDED_CRANES:
        raise WorldError(f"more than {MAX_ADDED_CRANES} added cranes")
    oo, added = {}, 0
    for oid, p in objs.items():
        if not isinstance(oid, str) or len(oid) > 128:
            raise WorldError("object id is not valid")
        m = ADDED_RE.match(oid)
        bkind = game.object_kind(oid)
        if bkind is None and not m:
            raise WorldError(f"unknown object id: {oid[:80]}")
        w = f"object {oid[:80]}"
        kind = "crane" if m else bkind
        keys = ["x", "z", "yaw"] + (["pad"] if kind in ("building", "crane") else []) + (["cost"] if kind == "crane" else [])
        if m:
            keys += ["added", "source", "save_id", "name"]
        else:
            keys += ["unplaced"] + (["riders", "riders_at"] if kind == "building" else [])
        p = _dict(p, w, keys, ("x", "z", "added", "source", "save_id") if m else ())
        po = {}
        if "x" in p or "z" in p:
            if "x" not in p or "z" not in p:
                raise WorldError(f"{w} needs both x and z")
            po["x"], po["z"] = game.xz(p["x"], p["z"], w)
        if "yaw" in p:
            po["yaw"] = _num(p["yaw"], -3600, 3600, f"{w} yaw")
        if "pad" in p and p["pad"] is not None:
            if kind == "building":
                pd = _dict(p["pad"], f"{w} pad", PAD_KEYS)
                pdo = {}
                if "enabled" in pd:
                    if not isinstance(pd["enabled"], bool):
                        raise WorldError(f"{w} pad enabled must be true or false")
                    pdo["enabled"] = pd["enabled"]
                if "margin" in pd:
                    pdo["margin"] = _num(pd["margin"], 0, 100, f"{w} pad margin")
                if "feather" in pd:
                    pdo["feather"] = _num(pd["feather"], 0, 200, f"{w} pad feather")
                if "height" in pd:
                    pdo["height"] = None if pd["height"] is None else _num(pd["height"], HEIGHT_LO, HEIGHT_HI, f"{w} pad height")
                po["pad"] = pdo
            else:
                pd = _dict(p["pad"], f"{w} pad", ("x", "z"), ("x", "z"))
                px, pz = game.xz(pd["x"], pd["z"], f"{w} pad")
                po["pad"] = {"x": px, "z": pz}
        elif "pad" in p:
            po["pad"] = None
        if "unplaced" in p:                             # left out of the game (the clean map); false is the same as absent
            if not isinstance(p["unplaced"], bool):
                raise WorldError(f"{w} unplaced must be true or false")
            if p["unplaced"]:
                if not v2:
                    raise WorldError(f"{w} unplaced needs world file format 2")
                po["unplaced"] = True
        if "riders" in p:                               # where its rider scrap is: "with" the building (absent) or "released"
            if p["riders"] not in ("with", "released"):
                raise WorldError(f'{w} riders must be "with" or "released"')
            if p["riders"] == "released":
                if not v2:
                    raise WorldError(f"{w} riders needs world file format 2")
                po["riders"] = "released"
        if "riders_at" in p:                            # the pose its rider counts sit at in the scrap grid (absent: shipped)
            if not v2:
                raise WorldError(f"{w} riders_at needs world file format 2")
            ra = _dict(p["riders_at"], f"{w} riders_at", ("x", "z", "yaw"), ("x", "z", "yaw"))
            rx, rz = game.xz(ra["x"], ra["z"], f"{w} riders_at")
            po["riders_at"] = {"x": rx, "z": rz, "yaw": _num(ra["yaw"], -3600, 3600, f"{w} riders_at yaw")}
        if "cost" in p:                                 # crane unlock price (tools/crane_cost.py): power cells, RAM
            c = _dict(p["cost"], f"{w} cost", ("power", "ram"), ("power", "ram"))
            po["cost"] = {"power": _num(c["power"], 0, CRANE_COST_MAX["power"], f"{w} power cost", integer=True),
                          "ram": _num(c["ram"], 0, CRANE_COST_MAX["ram"], f"{w} RAM cost", integer=True)}
        if m:
            added += 1
            if p["added"] is not True:
                raise WorldError(f"{w} must be marked added")
            if not isinstance(p["save_id"], str) or not HEX32_RE.match(p["save_id"]) or p["save_id"] != m.group(1):
                raise WorldError(f"{w} save id must be the 32 hex digits of its id")
            if not game.crane_source(p["source"]):
                raise WorldError(f"{w} source must be one of the map's cranes")
            po.update(added=True, source=p["source"], save_id=p["save_id"])
            if "name" in p:
                po["name"] = clean_text(p["name"], TEXT_MAX["object_name"], f"{w} name")
        oo[oid] = po
    if added > MAX_ADDED_CRANES:
        raise WorldError(f"more than {MAX_ADDED_CRANES} added cranes")
    out["objects"] = oo

    pr = _dict(d["pour"], "pour", ("file", "height_cap", "budget", "strokes", "pieces", "seed"))
    if pr.get("file", "pour.f32") != "pour.f32":
        raise WorldError("pour file name must be pour.f32")
    pro = {"file": "pour.f32"}
    if "height_cap" in pr:
        pro["height_cap"] = _num(pr["height_cap"], 0, 1000, "pour height cap")
    if "pieces" in pr:                                  # which pieces the pour draws; "local" (absent) is format 1
        if pr["pieces"] not in POUR_PIECES:
            raise WorldError("pour pieces must be one of: " + ", ".join(POUR_PIECES))
        if pr["pieces"] != "local":
            if world_format < 2:
                raise WorldError("pour pieces mix needs world file format 2")
            pro["pieces"] = pr["pieces"]
    if "seed" in pr:                                    # the mix's order; 1 (absent) is format 1
        sd = _num(pr["seed"], 0, 2 ** 31 - 1, "pour seed", integer=True)
        if sd != 1:
            if world_format < 2:
                raise WorldError("pour seed needs world file format 2")
            pro["seed"] = int(sd)
    if "budget" in pr:
        pro["budget"] = _num(pr["budget"], 0, 10 ** 8, "pour budget", integer=True)
    if "strokes" in pr:
        sto = []
        for n, st in enumerate(_list(pr["strokes"], "pour strokes", MAX_STROKES)):
            w = f"pour stroke {n + 1}"
            st = _dict(st, w, ("mode", "radius", "rate", "dabs", "pieces"))
            so2 = {}
            for k, v in st.items():
                if k == "mode":
                    if v not in STROKE_MODES:
                        raise WorldError(f"{w} mode is not valid")
                    so2[k] = v
                elif k in ("dabs", "pieces"):
                    so2[k] = _num(v, -10 ** 8, 10 ** 8, f"{w} {k}", integer=True)
                else:
                    so2[k] = _num(v, 0, 10 ** 7, f"{w} {k}")
            sto.append(so2)
        pro["strokes"] = sto
    out["pour"] = pro
    if "physics_area" in d:                             # the painted physics area (format 3)
        if world_format < 3:
            raise WorldError("physics_area needs world file format 3")
        pa = _dict(d["physics_area"], "physics_area", ("cells",), ("cells",))
        physics_area_mask(pa["cells"])
        out["physics_area"] = {"cells": pa["cells"]}
    return out


# ---------------------------------------------------------------- grids

def scrap_member(raw):
    """The name of the scrap grid member a world file holds: pour_delta.f64 or pour.f64."""
    return "pour.f64" if "pour.f64" in raw else "pour_delta.f64"


def scrap_grid(raw):
    """The scrap grid member as float64 (600 x 600, read only), refused when not finite."""
    g = np.frombuffer(raw[scrap_member(raw)], "<f8").reshape(N, N)
    if not np.isfinite(g).all():
        raise WorldError("scrap grid has values that are not finite")
    return g


def scrap_full(full):
    """The level's scrap grid (float64 values) as float32, refused when out of range or not float32 exact."""
    if not np.isfinite(full).all() or full.min() < 0 or full.max() > POUR_MAX:
        raise WorldError("scrap grid is out of range")
    pour = full.astype("<f4")
    if not np.array_equal(pour.astype(np.float64), full):
        raise WorldError("scrap grid difference is not exact (damaged file)")
    return pour


def check_stated_pieces(raw, counts):
    """A cleared level (pour.f64, the grid itself) that states a piece count must state the grid's total. A file with
    no stated counts, and a scrap grid given as a difference (pour_delta.f64), are not checked here: the grid then
    needs the map. Raises WorldError."""
    if counts is None or "pour.f64" not in raw:
        return
    total = int(round(float(np.frombuffer(raw["pour.f64"], "<f8").sum())))
    if total != counts.get("pieces"):
        raise WorldError("counts pieces does not match the scrap grid's total")


def physics_area_text(mask):
    """level.json physics_area "cells" for a painted area (a 600 x 600 grid, true or non-zero where painted; it must
    paint at least one cell)."""
    m = np.asarray(mask).astype(bool).reshape(N, N)
    if not m.any():
        raise WorldError("physics_area paints no cell")
    return base64.b64encode(np.packbits(m.ravel()).tobytes()).decode("ascii")


def physics_area_mask(text):
    """The painted cells (600 x 600 bool grid) of level.json physics_area "cells". Refuses anything physics_area_text
    does not write: another length, characters outside the base64 alphabet, or no cell painted. Raises WorldError."""
    if not isinstance(text, str) or len(text) != PHYSICS_AREA_CHARS:
        raise WorldError("physics_area must be a 600 x 600 grid")
    try:
        b = base64.b64decode(text.encode("ascii"), validate=True)
    except (UnicodeEncodeError, binascii.Error, ValueError):
        raise WorldError("physics_area is not valid base64")
    if len(b) != PHYSICS_AREA_BYTES or base64.b64encode(b).decode("ascii") != text:    # one spelling only
        raise WorldError("physics_area must be a 600 x 600 grid")
    m = np.unpackbits(np.frombuffer(b, np.uint8)).astype(bool).reshape(N, N)
    if not m.any():
        raise WorldError("physics_area paints no cell")
    return m


def check_sculpt(sculpt):
    if sculpt.shape != (N, N):
        raise WorldError("grids must be 600 x 600")
    if not np.isfinite(sculpt).all():
        raise WorldError("sculpt grid has values that are not finite")


def check_grids(sculpt, pour):
    if sculpt.shape != (N, N) or pour.shape != (N, N):
        raise WorldError("grids must be 600 x 600")
    if not np.isfinite(sculpt).all():
        raise WorldError("sculpt grid has values that are not finite")
    if not np.isfinite(pour).all():
        raise WorldError("scrap grid has values that are not finite")
    if pour.min() < 0 or pour.max() > POUR_MAX:
        raise WorldError("scrap grid is out of range")
