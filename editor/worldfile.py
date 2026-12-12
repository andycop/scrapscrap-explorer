# SPDX-License-Identifier: GPL-3.0-or-later
"""World files (.scrapworld): share a level as SOURCE only. Each player rebuilds it on their own machine.

A world file is a zip (deflate) holding exactly these members and nothing else:
  world.json       format, name, author, notes, timestamps (UTC), editor version, the game build the level was
                   authored against (sha256 of the two pristine files) and summary counts for display
  level.json       the level document (schema below, anything machine-specific left out)
  sculpt.f32       the sculpt delta grid, 600 x 600 float32 little endian (already a difference from the terrain)
  pour_delta.f64   the scrap grid as a difference from the shipped scrap grid, 600 x 600 float64 little endian.
                   Both grids are float32, so their difference is exact in float64 and float32(base + delta)
                   reproduces the level's pour grid bit for bit. Untouched cells store 0.
  pour.f64         instead of pour_delta.f64, for a cleared level (settings.sink_all_cliffs, set by Clear the map and
                   the blank map; world file format 2 only): the scrap grid itself, 600 x 600 float64 little endian,
                   so the file holds no grid taken from the game. A file holds exactly one of the two.
  preview.png      a top-down render made by this module (hillshade, scrap, roads, object markers), no game art

No build output, no base data, no shipped heightmap: original terrain is referenced by mode, not embedded.

Import treats the file as untrusted: exact member names only, bounded reads (zip bombs), strict schema with
bounds on every number and length limits on every string, exact grid shapes, finite values, known object ids or
well formed added cranes, nothing evaluated, names from the file never used as paths.
"""
import datetime, io, json, math, re, struct, zipfile
from pathlib import Path

import numpy as np

import compose
import paths

N = compose.N
FORMAT = 1                                             # level.json "format", and the world file format of most levels
LEVEL_FORMAT = FORMAT
FORMATS = (1, 2)                                       # world file formats this editor reads (and writes)
# Format 2 is written only when a level uses what format 1 cannot hold: objects left out of the game
# (objects[id].unplaced, the clean map), a building's rider scrap released or laid at a pose (objects[id].riders,
# riders_at), settings.sink_all_cliffs, terrain old_relief "keep" or a base moved or lifted (level "base"). Everything
# else is written as format 1, so older editors keep reading it; they refuse a format 2 file ("unsupported world file
# format"; editor 1.0.1 reads format 2 but refuses a level with a base: "level has unknown fields: base").
KIND = "scrapworld"
EXT = ".scrapworld"
EDITOR_VERSION = "scrapedit 1.0"
GAME_FILES = ("level2", "sharedassets2.assets")

MAX_FILE = 32 << 20                                    # compressed world file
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
PREVIEW_MAX_PX = 1024

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
ADDED_RE = re.compile(r"^crane:added:([0-9a-f]{32})$")
STAMP_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.+Z-]{0,24}$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
CTRL_RE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f​-‏‪-‮⁦-⁩﻿]")

FOUNDATIONS = ("original", "surface", "conform")
TERRAIN_MODES = ("original", "generated")
STROKE_MODES = ("pour", "erase", "move")
MAX_ADDED_CRANES = 32
CRANE_COST_MAX = {"power": 9999, "ram": 99}       # tools/crane_cost.CAPS
# level.json "game": the game version a level was made for (editor/migrate.py). Missing: made before levels recorded it
# (Steam build 27212244). steam_build and migrated_from are Steam build numbers, platform "linux" or "windows".
LEVEL_GAME_KEYS = ("steam_build", "platform", "migrated_from")
MAX_ROADS, MAX_ROAD_POINTS, MAX_ROAD_LENGTH = 64, 256, 20000.0
MAX_STROKES = 50000
HEIGHT_LO, HEIGHT_HI = -140.0, 559.0
# Sculpting: any finite value (the ground is clamped to what the game's height field stores, base meta
# height_storable, -140.6 to 559.4 m: int16 0 to 32766 over 700 m). Scrap per cell: up to the piece keys a level can
# hold (2^31), the same limit the builder has.
POUR_MAX = float(2 ** 31 - 1)                          # pieces per cell
TEXT_MAX = {"name": 64, "author": 80, "notes": 4000, "object_name": 64, "road_name": 64, "grid_text": 200}


class WorldError(ValueError):
    """The world file is not acceptable. The message is safe to show to the user."""


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def clean_text(s, limit, what):
    """Plain text: control and direction override characters removed, length limited (rejected if longer)."""
    if s is None:
        return ""
    if not isinstance(s, str):
        raise WorldError(f"{what} must be text")
    if len(s) > limit:
        raise WorldError(f"{what} is longer than {limit} characters")
    return CTRL_RE.sub("", s.replace("\r\n", "\n").replace("\r", "\n"))


def safe_name(s):
    """A level name built from untrusted text: only letters, digits, - and _ survive (never a path)."""
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", s if isinstance(s, str) else "")
    s = re.sub(r"-{2,}", "-", s).strip("-_")[:56]
    return s if NAME_RE.match(s) else "imported-world"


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


def pristine_hashes(pristine_dir, fallback=None):
    """{file: sha256} of the pristine game files, from SHA256SUMS in the pristine folder (else the fallback)."""
    out = {}
    p = Path(pristine_dir) / "SHA256SUMS" if pristine_dir else None
    if p and p.is_file():
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) == 2 and HEX64_RE.match(parts[0].lower()) and parts[1].lstrip("*") in GAME_FILES:
                out[parts[1].lstrip("*")] = parts[0].lower()
    for f in GAME_FILES:
        if f not in out and fallback and isinstance(fallback.get(f), str) and HEX64_RE.match(fallback[f]):
            out[f] = fallback[f]
    return out


# ---------------------------------------------------------------- schema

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


class Extent:
    """Allowed world xz range: the editor grid plus a margin."""
    def __init__(self, base, margin=100.0):
        self.x = (base.x0 - margin, base.x0 + N + margin)
        self.z = (base.z0 - margin, base.z0 + N + margin)

    def xz(self, x, z, what):
        return _num(x, *self.x, f"{what} x"), _num(z, *self.z, f"{what} z")


def base_changed(doc, base):
    """True when a level document moves or lifts the base (a base that is not numbers counts as changed: the check
    then says why it is refused)."""
    if not isinstance(doc, dict) or doc.get("base") is None:
        return False
    try:
        return compose.base_place(doc, base).changed
    except ValueError:
        return True


def needs_format(doc, base=None):
    """The world file format a level needs: 2 if it leaves objects out of the game, places a building without its
    rider scrap or lays its rider scrap at a pose (riders_at), sinks every cliff, keeps the old relief under
    generated terrain or moves or lifts the base (base: the base data, needed to tell), else 1."""
    objs = (doc or {}).get("objects") or {}
    if (any(compose.unplaced(p) or compose.riders_released(p) or "riders_at" in p for p in objs.values())
            or compose.sink_all_cliffs(doc) or ((doc or {}).get("terrain") or {}).get("old_relief") == "keep"
            or compose.pour_pieces(doc) != ("local", 1)
            or (base is not None and base_changed(doc, base))):
        return 2
    return 1


def check_level(doc, base, world_format=max(FORMATS)):
    """Validate an untrusted level document. Returns a new document built only from known, checked fields
    (machine-specific fields are not part of the schema). world_format: the format of the world file it came in
    (format 1 cannot hold unplaced objects or sink_all_cliffs). Raises WorldError."""
    ext = Extent(base)
    d = _dict(doc, "level", ("format", "name", "created", "modified", "grid", "settings", "terrain", "sculpt", "roads",
                             "objects", "pour", "game", "base"),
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
        bd = _dict(d["base"], "level base", ("x", "z", "lift"), ("x", "z"))
        for k in bd:
            _num(bd[k], -1e6, 1e6, f"level base {k}")
        msg = compose.base_problem({"base": bd}, base)
        if msg:
            raise WorldError(msg)
        bv = compose.base_place({"base": bd}, base).doc()
        if bv is not None:
            if not v2:
                raise WorldError("a moved or lifted base needs world file format 2")
            out["base"] = bv

    if "grid" in d:
        g = _dict(d["grid"], "grid", ("nx", "nz", "cell", "x0", "z0", "order", "cell_centre", "sidecars"),
                  ("nx", "nz", "cell", "x0", "z0"))
        if g["nx"] != N or g["nz"] != N or g["cell"] != 1 or isinstance(g["cell"], bool):
            raise WorldError("grid must be 600 x 600 cells of 1 m")
        gx, gz = _num(g["x0"], -1e6, 1e6, "grid x0"), _num(g["z0"], -1e6, 1e6, "grid z0")
        if abs(gx - base.x0) > 1e-3 or abs(gz - base.z0) > 1e-3:
            raise WorldError("grid origin does not match this map")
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

    t = _dict(d["terrain"], "terrain", tuple(compose.TERRAIN_DEFAULTS) + ("old_relief",))
    to = {}
    for k, v in t.items():
        if k == "old_relief":                          # absent means "smooth"; format 1 files leave the default out
            if v not in compose.OLD_RELIEF:
                raise WorldError("terrain old_relief must be one of: " + ", ".join(compose.OLD_RELIEF))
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
            pts.append(list(ext.xz(p[0], p[1], f"{w} point")))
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
        bo = base.objects.get(oid)
        if bo is None and not m:
            raise WorldError(f"unknown object id: {oid[:80]}")
        w = f"object {oid[:80]}"
        kind = "crane" if m else bo["kind"]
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
            po["x"], po["z"] = ext.xz(p["x"], p["z"], w)
        if "yaw" in p:
            po["yaw"] = _num(p["yaw"], -3600, 3600, f"{w} yaw")
        if "pad" in p and p["pad"] is not None:
            if kind == "building":
                pd = _dict(p["pad"], f"{w} pad", tuple(compose.PAD_DEFAULTS))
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
                px, pz = ext.xz(pd["x"], pd["z"], f"{w} pad")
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
            rx, rz = ext.xz(ra["x"], ra["z"], f"{w} riders_at")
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
            src = base.objects.get(p["source"]) if isinstance(p["source"], str) else None
            if not src or src["kind"] != "crane":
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
        if pr["pieces"] not in compose.POUR_PIECES:
            raise WorldError("pour pieces must be one of: " + ", ".join(compose.POUR_PIECES))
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
    return out


def check_grids(sculpt, pour):
    if sculpt.shape != (N, N) or pour.shape != (N, N):
        raise WorldError("grids must be 600 x 600")
    if not np.isfinite(sculpt).all():
        raise WorldError("sculpt grid has values that are not finite")
    if not np.isfinite(pour).all():
        raise WorldError("scrap grid has values that are not finite")
    if pour.min() < 0 or pour.max() > POUR_MAX:
        raise WorldError("scrap grid is out of range")


def sparse_objects(objs, base):
    """Only what the author changed: x, z or yaw exactly equal to the game's value, a building pad at the
    defaults and an empty entry are left out (every reader takes a missing value as "where it was").
    Added cranes and crane pads are kept whole."""
    out = {}
    for oid, p in objs.items():
        bo = base.objects.get(oid)
        if bo is None or p.get("added"):
            out[oid] = p
            continue
        q = {k: v for k, v in p.items() if not (k in ("x", "z", "yaw") and v == bo[k])}
        if "x" in q or "z" in q:                       # x and z go together
            q["x"], q["z"] = p["x"], p["z"]
        pad = q.get("pad", "keep")
        if pad is None or (bo["kind"] == "building" and isinstance(pad, dict)
                           and all(v == compose.PAD_DEFAULTS[k] for k, v in pad.items())):
            del q["pad"]
        if q:
            out[oid] = q
    return out


def full_objects(objs, base):
    """Every map object with its x, z and yaw (the game's when the level leaves them out), as the editor keeps them."""
    out = {}
    for oid, bo in base.objects.items():
        p = dict(objs.get(oid) or {})
        for k in ("x", "z", "yaw"):
            p.setdefault(k, bo[k])
        out[oid] = p
    out.update((oid, p) for oid, p in objs.items() if oid not in base.objects)
    return out


def base_count(doc, base):
    """Where a (checked) level puts the base, for the import window: None when as shipped, else moved, lifted, the
    offset dx, dz and its length distance_m (metres, 0.1 m), and lift (metres)."""
    bp = compose.base_place(doc, base)
    if not bp.changed:
        return None
    return {"moved": bp.moved, "lifted": bp.lifted, "dx": round(bp.dx, 2), "dz": round(bp.dz, 2),
            "distance_m": round(math.hypot(bp.dx, bp.dz), 1), "lift": round(bp.lift, 2)}


def counts(doc, pour, base, world_format=1, with_base=False):
    """Summary counts. with_base (the import window; never written to world.json, so older editors read the file's
    own counts as before): also "base", base_count (None when the base is as shipped)."""
    objs = doc.get("objects") or {}
    moved = sum(1 for oid, p in objs.items() if oid in base.objects and p and
                any(k in p and abs(float(p[k]) - float(base.objects[oid][k])) > 1e-6 for k in ("x", "z", "yaw")))
    out = {"pieces": int(round(float(pour.astype(np.float64).sum()))),
           "added_cranes": sum(1 for oid in objs if ADDED_RE.match(oid)),
           "moved_objects": moved,
           "roads": len(doc.get("roads") or [])}
    if world_format >= 2:
        out["unplaced_objects"] = sum(1 for oid, p in objs.items() if oid in base.objects and compose.unplaced(p))
    if with_base:
        out["base"] = base_count(doc, base)
    return out


# ---------------------------------------------------------------- preview

KIND_COLOUR = {"building": (255, 225, 80), "puzzle": (90, 200, 255), "relic": (255, 170, 40),
               "crane": (255, 110, 60), "safe": (210, 210, 220)}


def render_preview(doc, sculpt, pour, base, size=480):
    """Top-down picture of the level from its source: hillshaded composed terrain, scrap density, roads and
    object markers. Our own drawing only."""
    from PIL import Image, ImageDraw
    H = compose.compose_heightmap(doc, sculpt=sculpt, base=base).astype(np.float64)
    gz, gx = np.gradient(H)
    nrm = np.stack([-gx, np.ones_like(H), -gz], -1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    light = np.array([-0.5, 0.7, 0.5]); light /= np.linalg.norm(light)
    lit = np.clip(nrm @ light, 0, 1)[..., None]
    lo, hi = np.percentile(H, 1), np.percentile(H, 99)
    t = np.clip((H - lo) / max(hi - lo, 1e-6), 0, 1)[..., None]
    col = np.array([62, 66, 70.]) + (np.array([214, 210, 196.]) - np.array([62, 66, 70.])) * t
    col = col * (0.35 + 0.75 * lit)
    a = np.clip(np.asarray(pour, np.float64) / 12.0, 0, 1)[..., None] * 0.6
    col = col * (1 - a) + np.array([205, 92, 48.]) * a
    img = Image.fromarray(np.clip(col, 0, 255).astype(np.uint8)[::-1]).resize((size, size), Image.BILINEAR)
    k = size / N
    def px(x, z):
        return (x - base.x0) * k, size - (z - base.z0) * k
    d = ImageDraw.Draw(img)
    for r in doc.get("roads") or []:
        pts = r.get("points") or []
        if len(pts) >= 2:
            line = [px(x, z) for x, z in compose.road_samples(pts)]
            d.line(line, fill=(40, 40, 40), width=max(2, int(float(r.get("width", 6)) * k) + 2))
            d.line(line, fill=(235, 190, 90), width=max(1, int(float(r.get("width", 6)) * k)))
    objs = doc.get("objects") or {}
    places = [(oid, bo["kind"], objs.get(oid) or {}, bo) for oid, bo in base.objects.items()]
    places += [(oid, "crane", p, base.objects[p["source"]]) for oid, p in objs.items() if ADDED_RE.match(oid)]
    places = [x for x in places if not compose.unplaced(x[2])]
    for oid, kind, p, bo in places:
        x, y = px(p.get("x", bo["x"]), p.get("z", bo["z"]))
        r = 4 if kind == "building" else 3
        if kind == "building":
            d.rectangle([x - r, y - r, x + r, y + r], outline=(0, 0, 0), fill=KIND_COLOUR[kind])
        else:
            d.ellipse([x - r, y - r, x + r, y + r], outline=(0, 0, 0), fill=KIND_COLOUR[kind])
        if p.get("added"):
            d.ellipse([x - r - 3, y - r - 3, x + r + 3, y + r + 3], outline=(255, 255, 255), width=2)
    sp = base.meta.get("spawn") or {}
    if "x" in sp:                                       # the player's start, with the level's base
        bp = compose.base_place(doc, base)
        x, y = px(sp["x"] + bp.dx, sp["z"] + bp.dz)
        d.ellipse([x - 6, y - 6, x + 6, y + 6], outline=(0, 0, 0), fill=(120, 255, 140), width=2)
    buf = io.BytesIO()
    img.quantize(colors=192, method=Image.Quantize.MEDIANCUT).save(buf, "PNG", optimize=True)
    return buf.getvalue()


def check_preview(data):
    """Decode an untrusted PNG with bounded size and return a freshly encoded copy (nothing from the original
    file is passed on except pixels)."""
    from PIL import Image
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise WorldError("preview is not a PNG")
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format != "PNG":
                raise WorldError("preview is not a PNG")
            w, h = im.size
            if not (1 <= w <= PREVIEW_MAX_PX and 1 <= h <= PREVIEW_MAX_PX):
                raise WorldError("preview picture is too large")
            im.load()
            rgb = im.convert("RGB")
    except WorldError:
        raise
    except Exception:
        raise WorldError("preview picture cannot be read")
    buf = io.BytesIO()
    rgb.save(buf, "PNG")
    return buf.getvalue()


# ---------------------------------------------------------------- export

def export_world(doc, sculpt, pour, base, author="", game_build=None, exported=None):
    """The bytes of a world file for a level (document, sculpt and pour grids as saved)."""
    sculpt = np.asarray(sculpt if sculpt is not None else np.zeros((N, N)), "<f4").reshape(N, N)
    pour = np.asarray(pour, "<f4").reshape(N, N)
    fmt = needs_format(doc, base)
    clean = check_level(doc, base, fmt)
    clean["objects"] = sparse_objects(clean["objects"], base)     # the game's own positions are not shared
    check_grids(sculpt, pour)
    absolute = fmt >= 2 and compose.sink_all_cliffs(doc)   # a cleared level: store the grid itself, not a difference
    if absolute:
        grid_name, grid = "pour.f64", pour.astype(np.float64)                 # exact: float32 in float64
    else:
        base_scrap = base.grid("scrap.f32").astype("<f4")
        grid_name, grid = "pour_delta.f64", pour.astype(np.float64) - base_scrap.astype(np.float64)  # exact: both float32
        if not np.array_equal((base_scrap.astype(np.float64) + grid).astype("<f4").view("<u4"), pour.view("<u4")):
            raise WorldError("scrap grid difference is not exact")         # cannot happen for finite float32
    exported = exported or utc_now()
    world = {
        "format": fmt, "kind": KIND,
        "name": clean_text(clean.get("name") or "world", TEXT_MAX["name"], "name"),
        "author": clean_text((author or "").strip(), TEXT_MAX["author"], "author"),
        "notes": clean["settings"].get("notes", ""),
        "created": clean.get("created"), "exported": exported,
        "editor_version": EDITOR_VERSION,
        "game_build": dict(game_build or {}),
        "counts": counts(clean, pour, base, fmt),
    }
    members = {
        "world.json": json.dumps(world, indent=1, ensure_ascii=False).encode("utf-8"),
        "level.json": json.dumps(clean, indent=1, ensure_ascii=False).encode("utf-8"),
        "sculpt.f32": sculpt.astype("<f4").tobytes(),
        grid_name: grid.astype("<f8").tobytes(),
        "preview.png": render_preview(clean, sculpt, pour, base),
    }
    buf = io.BytesIO()
    stamp = datetime.datetime.now(datetime.timezone.utc).timetuple()[:6]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in (MEMBERS_ABS if absolute else MEMBERS):
            zi = zipfile.ZipInfo(name, date_time=stamp)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, members[name])
    return buf.getvalue()


# ---------------------------------------------------------------- import

def _no_constants(c):
    raise WorldError(f"{c} is not allowed in a world file")


def _json(data, what):
    try:
        v = json.loads(data.decode("utf-8"), parse_constant=_no_constants)
    except WorldError:
        raise
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise WorldError(f"{what} is not valid JSON")
    return v


def _eocd_entries(data):
    """Entry count from the end of central directory record, read before zipfile parses the directory."""
    i = data.rfind(b"PK\x05\x06", max(0, len(data) - 65557))
    if i < 0 or i + 22 > len(data):
        raise WorldError("not a world file (not a zip)")
    return struct.unpack_from("<H", data, i + 10)[0]


def read_world(data, base, local_build=None):
    """Validate an untrusted world file (bytes). Returns a dict with world (display info), level (checked
    document), sculpt and pour (float32 grids), preview (re-encoded PNG bytes), counts and warnings.
    Raises WorldError with a message for the user."""
    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        raise WorldError("empty file")
    if len(data) > MAX_FILE:
        raise WorldError(f"file is larger than {MAX_FILE >> 20} MB")
    data = bytes(data)
    if _eocd_entries(data) != len(MEMBERS):
        raise WorldError("world file must contain exactly: " + MEMBERS_TEXT)
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        infos = zf.infolist()
    except WorldError:
        raise
    except Exception:
        raise WorldError("not a world file (zip cannot be read)")
    names = [i.filename for i in infos]
    if len(infos) != len(MEMBERS) or not any(sorted(names) == sorted(m) for m in MEMBER_SETS):
        raise WorldError("world file must contain exactly: " + MEMBERS_TEXT)
    raw = {}
    for info in infos:
        if info.flag_bits & 0x1:
            raise WorldError("encrypted world files are not supported")
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise WorldError("unsupported compression in world file")
        if info.is_dir() or (info.external_attr >> 16) & 0o170000 not in (0, 0o100000):
            raise WorldError("world file members must be plain files")
        cap = CAPS[info.filename]
        if info.file_size > cap:
            raise WorldError(f"{info.filename} is too large")
        try:
            with zf.open(info) as f:
                b = f.read(cap + 1)
        except Exception:
            raise WorldError(f"{info.filename} cannot be read (damaged file)")
        if len(b) > cap:
            raise WorldError(f"{info.filename} is too large")
        if len(b) != info.file_size:
            raise WorldError(f"{info.filename} has the wrong size")
        if info.filename in EXACT_SIZE and len(b) != EXACT_SIZE[info.filename]:
            raise WorldError(f"{info.filename} must be a 600 x 600 grid")
        raw[info.filename] = b

    w = _dict(_json(raw["world.json"], "world.json"), "world.json",
              ("format", "kind", "name", "author", "notes", "created", "exported", "editor_version", "game_build", "counts"),
              ("format", "kind", "name"))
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
    if "counts" in w:
        c = _dict(w["counts"], "counts", ("pieces", "added_cranes", "moved_objects", "roads") + (("unplaced_objects",) if fmt >= 2 else ()))
        for k, v in c.items():
            _num(v, 0, 10 ** 8, f"counts {k}", integer=True)

    level = check_level(_json(raw["level.json"], "level.json"), base, fmt)
    level["objects"] = full_objects(level["objects"], base)      # the file holds only changed objects
    sculpt = np.frombuffer(raw["sculpt.f32"], "<f4").reshape(N, N).copy()
    if "pour.f64" in raw:                               # the grid itself (a cleared level)
        delta = np.frombuffer(raw["pour.f64"], "<f8").reshape(N, N)
        if not np.isfinite(delta).all():
            raise WorldError("scrap grid has values that are not finite")
        full = delta.copy()
    else:
        delta = np.frombuffer(raw["pour_delta.f64"], "<f8").reshape(N, N)
        if not np.isfinite(delta).all():
            raise WorldError("scrap grid has values that are not finite")
        full = base.grid("scrap.f32").astype(np.float64) + delta
    if not np.isfinite(full).all() or full.min() < 0 or full.max() > POUR_MAX:
        raise WorldError("scrap grid is out of range")
    pour = full.astype("<f4")
    if not np.array_equal(pour.astype(np.float64), full):
        raise WorldError("scrap grid difference is not exact (damaged file)")
    check_grids(sculpt, pour)
    preview = check_preview(raw["preview.png"])

    warnings = []
    local = dict(local_build or {})
    if not gb:
        warnings.append("The world file does not say which game build it was made for.")
    elif local and not paths.same_game(gb, local):      # the same Steam build on another platform is the same level
        warnings.append("This world was made for a different build of the game than the one installed here. "
                        "It imports, but objects, scrap or terrain may need adjusting before it builds cleanly.")
    if not local:
        warnings.append("The local game build is unknown (no pristine backup yet), so it cannot be compared.")
    return {"world": world, "level": level, "sculpt": sculpt, "pour": pour, "preview": preview,
            "counts": counts(level, pour, base, fmt, with_base=True), "format": fmt, "warnings": warnings}


def write_level(level_dir, result, name, stamp=None):
    """Write an imported world as a new level folder (which must not hold a level yet)."""
    level_dir = Path(level_dir)
    if (level_dir / "level.json").exists():
        raise WorldError(f"level {name} already exists")
    level_dir.mkdir(parents=True, exist_ok=True)
    doc = dict(result["level"])
    doc["name"] = name
    doc.setdefault("created", stamp)
    doc["modified"] = doc.get("modified") or stamp
    doc.setdefault("sculpt", {"file": "sculpt.f32"})
    for fname, b in (("sculpt.f32", result["sculpt"].astype("<f4").tobytes()),
                     ("pour.f32", result["pour"].astype("<f4").tobytes()),
                     ("level.json", json.dumps(doc, indent=1).encode("utf-8"))):
        tmp = level_dir / (fname + ".tmp")
        tmp.write_bytes(b)
        paths.replace_retry(tmp, level_dir / fname)
    return doc


# ---------------------------------------------------------------- game versions (editor/migrate.py)

def level_build(doc):
    """The Steam build a level document was made for ("27212244" when it does not record one)."""
    import migrate
    return migrate.doc_build(doc)


def migration_report(doc, from_build, to_build):
    """What moving a level made for from_build to to_build does: {ok, clean, items: [{level, what, why, todo}]}. ok False:
    not even a copy can be made (no base data for to_build); clean: nothing is lost, the level can continue as it is."""
    import migrate
    return migrate.items(migrate.report_doc(doc, from_build, to_build))


def migrate(doc, sculpt, pour, from_build, to_build):
    """(doc, sculpt, pour) for to_build: objects missing there are dropped, grids kept, the new version recorded."""
    import migrate as M
    return M.migrate_doc(doc, sculpt, pour, from_build, to_build)
