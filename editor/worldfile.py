# SPDX-License-Identifier: GPL-3.0-or-later
"""World files (.scrapworld): share a level as SOURCE only. Each player rebuilds it on their own machine.

The format itself (members, caps, the world.json and level document schema, the grid and preview checks, the content
hash) lives in the scrapworld package (scrapworld/ at the repository root), which needs no game data and is shared with
the level sharing website. This module re-exports it and adds what needs the editor's base data: the map's object ids,
its extent and origin and where the base may stand (MapData, given to the package's check_level), the shipped scrap
grid a pour_delta.f64 member is a difference from, the counts, the preview render, export and import.

No build output, no base data, no shipped heightmap: original terrain is referenced by mode, not embedded.

Import treats the file as untrusted: exact member names only, bounded reads (zip bombs), strict schema with
bounds on every number and length limits on every string, exact grid shapes, finite values, known object ids or
well formed added cranes, nothing evaluated, names from the file never used as paths.
"""
import io, json, math, re, sys, zipfile
from pathlib import Path

import numpy as np

_PKG = Path(__file__).resolve().parents[1] / "scrapworld" / "src"     # the format package, next to editor/
if _PKG.is_dir() and str(_PKG) not in sys.path:
    sys.path.insert(0, str(_PKG))

import scrapworld.core as F                                            # noqa: E402
from scrapworld.container import read_members                          # noqa: E402,F401
from scrapworld.contenthash import canonical_level, content_hash, content_hash_members, file_sha256  # noqa: E402,F401
from scrapworld.core import (                                          # noqa: E402,F401
    ADDED_RE, CAPS, CRANE_COST_MAX, CTRL_RE, EXACT_SIZE, EXT, FORMAT, FORMATS, FOUNDATIONS, GAME_FILES, HEIGHT_HI,
    HEIGHT_LO, HEX32_RE, HEX64_RE, ID_RE, KIND, LEVEL_FORMAT, LEVEL_GAME_KEYS, MAX_ADDED_CRANES, MAX_FILE,
    MAX_ROAD_LENGTH, MAX_ROAD_POINTS, MAX_ROADS, MAX_STROKES, MEMBER_SETS, MEMBERS, MEMBERS_ABS, MEMBERS_TEXT, N,
    NAME_RE, PHYSICS_AREA_BYTES, POUR_MAX, PREVIEW_MAX_PX, STAMP_RE, STROKE_MODES, TERRAIN_MODES, TEXT_MAX, WorldError, _dict, _json,
    _list, _no_constants, _num, _stamp, check_grids, check_stated_pieces, check_world, clean_text, free_name, physics_area_mask,
    physics_area_text, safe_name, utc_now, valid_name)
from scrapworld.preview import check_preview                           # noqa: E402,F401

import compose  # noqa: E402
import paths  # noqa: E402
import thumbnail  # noqa: E402
from release import RELEASE  # noqa: E402

EDITOR_RELEASE = RELEASE
# Written into world.json "editor_version". Every editor since the first checks this field only as text of at most 40
# characters, so older editors read files that carry the release, and this one reads theirs ("scrapedit 1.0").
EDITOR_VERSION = f"scrapedit {RELEASE}"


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


# ---------------------------------------------------------------- schema: the parts that need the base data

class Extent:
    """Allowed world xz range: the editor grid plus a margin."""
    def __init__(self, base, margin=100.0):
        self.x = (base.x0 - margin, base.x0 + N + margin)
        self.z = (base.z0 - margin, base.z0 + N + margin)

    def xz(self, x, z, what):
        return _num(x, *self.x, f"{what} x"), _num(z, *self.z, f"{what} z")


class MapData(F.FormatOnly):
    """The package's check_level answered from the editor's base data: the map's extent, origin, objects and base."""

    def __init__(self, base):
        self.map = base
        self.ext = Extent(base)

    def xz(self, x, z, what):
        return self.ext.xz(x, z, what)

    def grid_origin(self, x0, z0):
        if abs(x0 - self.map.x0) > 1e-3 or abs(z0 - self.map.z0) > 1e-3:
            raise WorldError("grid origin does not match this map")

    def base(self, bd, world_format):
        msg = compose.base_problem({"base": bd}, self.map)
        if msg:
            raise WorldError(msg)
        return compose.base_place({"base": bd}, self.map).doc()

    def object_kind(self, oid):
        bo = self.map.objects.get(oid)
        return None if bo is None else bo["kind"]

    def crane_source(self, source):
        src = self.map.objects.get(source) if isinstance(source, str) else None
        return bool(src) and src["kind"] == "crane"


def base_changed(doc, base):
    """True when a level document moves or lifts the base or gives it a feather of its own (a base that is not numbers
    counts as changed: the check then says why it is refused)."""
    if not isinstance(doc, dict) or doc.get("base") is None:
        return False
    try:
        return compose.base_place(doc, base).stored
    except ValueError:
        return True


def needs_format(doc, base=None, area=None):
    """The world file format a level needs: 3 if it has a painted physics area (area: the level's, level_area; None
    when nothing is painted), else 2 if it leaves objects out of the game, places a building without its rider scrap
    or lays its rider scrap at a pose (riders_at), sinks every cliff, keeps the old relief under generated terrain or
    moves or lifts the base (base: the base data, needed to tell), else 1."""
    if area is not None and np.asarray(area).any():
        return 3
    objs = (doc or {}).get("objects") or {}
    if (any(compose.unplaced(p) or compose.riders_released(p) or "riders_at" in p for p in objs.values())
            or compose.sink_all_cliffs(doc) or ((doc or {}).get("terrain") or {}).get("old_relief") == "keep"
            or compose.pour_pieces(doc) != ("local", 1)
            or (base is not None and base_changed(doc, base))):
        return 2
    return 1


def level_area(level_dir):
    """The level's painted physics area (compose.physics_area: a 600 x 600 bool grid, None when nothing is painted),
    for export_world. A damaged physics.f32 raises WorldError."""
    try:
        return compose.physics_area(level_dir)
    except ValueError as e:
        raise WorldError(str(e)) from None


LOCAL_SETTINGS = ("physics",)                          # build choices of this computer (tools/build_level.py): not shared


def without_local_settings(doc):
    """The level document without the settings that are this computer's build choices (LOCAL_SETTINGS)."""
    st = doc.get("settings") if isinstance(doc, dict) else None
    if not isinstance(st, dict) or not any(k in st for k in LOCAL_SETTINGS):
        return doc
    return dict(doc, settings={k: v for k, v in st.items() if k not in LOCAL_SETTINGS})


def check_level(doc, base, world_format=max(FORMATS)):
    """Validate an untrusted level document against the map (base). Returns a new document built only from known,
    checked fields (machine-specific fields are not part of the schema). world_format: the format of the world file it
    came in (format 1 cannot hold unplaced objects or sink_all_cliffs). Raises WorldError. The checks are the
    package's (scrapworld.core.check_level), with the map's answers from base. A foundation the package does not
    know is refused in plain words, with the stored value as the detail when it is a plain word."""
    try:
        return F.check_level(doc, world_format, MapData(base))
    except WorldError as e:
        if str(e) != "unknown foundation mode":
            raise
        v = (doc.get("settings") or {}).get("foundation") if isinstance(doc, dict) and isinstance(doc.get("settings"), dict) else None
        stored = f', stored as "{v}"' if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,24}", v) else ""
        raise WorldError("the level uses a foundation this version of the editor does not know; a newer version may open it "
                         f"(unknown foundation mode{stored})") from None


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
    """Top-down picture of the level from its source: the composed terrain shaded (thumbnail.ground, shared with the
    build's picture), scrap density, roads and object markers. Our own drawing only."""
    from PIL import Image, ImageDraw
    H = compose.compose_heightmap(doc, sculpt=sculpt, base=base).astype(np.float64)
    bp = compose.base_place(doc, base)
    col = thumbnail.ground(H, 1.0, base.x0 + 0.5, base.z0 + 0.5, (bp.x, bp.z), (62, 66, 70), (214, 210, 196))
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
        x, y = px(sp["x"] + bp.dx, sp["z"] + bp.dz)
        d.ellipse([x - 6, y - 6, x + 6, y + 6], outline=(0, 0, 0), fill=(120, 255, 140), width=2)
    buf = io.BytesIO()
    img.quantize(colors=192, method=Image.Quantize.MEDIANCUT).save(buf, "PNG", optimize=True)
    return buf.getvalue()


# ---------------------------------------------------------------- export

# What an exported file leaves out or fixes, so that it holds no marks of the computer, clock or working habits it was
# made with, and on the same install the same saved level always gives the same bytes (the editor's choice for every
# export: Export world, Share and the shipped examples; another zlib build can compress the same contents differently).
# The saved level keeps all of it; only the exported copy changes.
ZIP_DATE = (1980, 1, 1, 0, 0, 0)        # every zip entry's date: the earliest a zip can hold
ZIP_SYSTEM = 3                          # every zip entry's "made on" system: 3 (Unix) on every computer
GAME_KEYS_SHARED = ("steam_build", "migrated_from")   # level.json game: not the platform
GRID_KEYS = ("nx", "nz", "cell", "x0", "z0")    # level.json grid: the numbers only, not the descriptive text


def shared_build(game_build):
    """The game build marks an exported file carries (world.json game_build): the two hashes when they are the shipped
    files of a game version the editor knows (paths.identify; an original_sha256 set in the settings does not count),
    else none. Unknown hashes would only mark the computer's own game files."""
    gb = {f: str(v).lower() for f, v in (game_build or {}).items() if f in GAME_FILES and isinstance(v, str)}
    if len(gb) != len(GAME_FILES) or not all(HEX64_RE.match(v) for v in gb.values()):
        return {}
    key = paths.identify(gb)
    if key is None or key not in paths.KNOWN_BUILDS:
        return {}
    return {f: gb[f] for f in GAME_FILES}


def shared_doc(clean, base):
    """The level document as an exported file holds it, from a checked one (check_level): only changed objects
    (sparse_objects), sorted by id, and without what marks the computer or the way the level was made:
      - created and modified are left out
      - game keeps steam_build and migrated_from (Steam build numbers), not platform (no reader uses it)
      - road ids (made from the time a road was started) become road-1, road-2 ... in order; nothing refers to a
        road by its id (the page and the build go by its place in the list)
      - grid keeps its numbers, not the descriptive text (order, cell_centre, sidecars): no reader needs it
      - pour strokes (the brush log, read only by the brush tool's counter) is an empty list
      - an unplaced building, puzzle, relic or safe loses the x, z and yaw it had before it was put away: the build
        leaves it out and never reads them, and imported it waits in the Unplaced list at the game's own spot. An
        unplaced crane keeps them: the build still reads a switched-off crane's pose for what rests on it.
    Returns a new document."""
    out = {k: v for k, v in clean.items() if k not in ("created", "modified")}
    if isinstance(out.get("game"), dict):
        out["game"] = {k: v for k, v in out["game"].items() if k in GAME_KEYS_SHARED}
    if isinstance(out.get("grid"), dict):
        out["grid"] = {k: v for k, v in out["grid"].items() if k in GRID_KEYS}
    roads = []
    for n, r in enumerate(out.get("roads") or []):
        r = dict(r)
        if "id" in r:
            r["id"] = f"road-{n + 1}"
        roads.append(r)
    out["roads"] = roads
    objs = {}
    for oid, p in sorted(sparse_objects(clean["objects"], base).items()):
        bo = base.objects.get(oid)
        if bo is not None and bo["kind"] != "crane" and not p.get("added") and compose.unplaced(p):
            p = {k: v for k, v in p.items() if k not in ("x", "z", "yaw")}
        objs[oid] = p
    out["objects"] = objs
    if isinstance(out.get("pour"), dict) and "strokes" in out["pour"]:
        out["pour"] = dict(out["pour"], strokes=[])
    return out


def export_world(doc, sculpt, pour, base, author="", game_build=None, area=None):
    """The bytes of a world file for a level (document, sculpt and pour grids as saved, and area, its painted physics
    area as level_area gives it: None when nothing is painted). A painted area goes into level.json physics_area and
    makes the file format 3; without one the file is written as before. The same arguments give the same bytes at
    any time on the same install; another zlib build can compress them differently (see shared_doc, shared_build,
    ZIP_DATE and ZIP_SYSTEM)."""
    sculpt = np.asarray(sculpt if sculpt is not None else np.zeros((N, N)), "<f4").reshape(N, N)
    pour = np.asarray(pour, "<f4").reshape(N, N)
    area = None if area is None or not np.asarray(area).any() else np.asarray(area).astype(bool).reshape(N, N)
    fmt = needs_format(doc, base, area)
    shared = without_local_settings(doc)                    # this computer's build choices are not shared
    shared = {k: v for k, v in shared.items() if k != "physics_area"} if isinstance(shared, dict) else shared
    if area is not None:                                    # the painted area, kept in the folder as physics.f32
        shared = dict(shared, physics_area={"cells": physics_area_text(area)})
    clean = shared_doc(check_level(shared, base, fmt), base)     # the game's own positions are not shared
    check_grids(sculpt, pour)
    absolute = fmt >= 2 and compose.sink_all_cliffs(doc)   # a cleared level: store the grid itself, not a difference
    if absolute:
        grid_name, grid = "pour.f64", pour.astype(np.float64)                 # exact: float32 in float64
    else:
        base_scrap = base.grid("scrap.f32").astype("<f4")
        grid_name, grid = "pour_delta.f64", pour.astype(np.float64) - base_scrap.astype(np.float64)  # exact: both float32
        if not np.array_equal((base_scrap.astype(np.float64) + grid).astype("<f4").view("<u4"), pour.view("<u4")):
            raise WorldError("scrap grid difference is not exact")         # cannot happen for finite float32
    world = {                                                 # no created or exported time (every reader takes none)
        "format": fmt, "kind": KIND,
        "name": clean_text(clean.get("name") or "world", TEXT_MAX["name"], "name"),
        "author": clean_text((author or "").strip(), TEXT_MAX["author"], "author"),
        "notes": clean["settings"].get("notes", ""),
        "editor_version": EDITOR_VERSION,
        "game_build": shared_build(game_build),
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
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in (MEMBERS_ABS if absolute else MEMBERS):
            zi = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            zi.create_system = ZIP_SYSTEM                     # Python writes 0 on Windows, 3 elsewhere
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, members[name])
    return buf.getvalue()


# ---------------------------------------------------------------- import

def keeps_shipped_map(level, base):
    """Whether a (checked) level keeps any of the shipped map: one of the map's objects left in (as shipped, moved or
    turned), or the map's cliffs (kept unless the level sinks every cliff; such a level also stores its scrap as a
    difference from the shipped scrap). A level that leaves every map object out and sinks every cliff (the blank
    map, and levels made from it) keeps nothing of it: everything else in it is its own, made over the installed
    game's ground and base by each build. A map object the file does not mention is in the game as shipped, so a
    game build with an object the level's own build did not have counts as kept."""
    if not compose.sink_all_cliffs(level):
        return True
    objs = level.get("objects") or {}
    return any(not compose.unplaced(objs.get(oid)) for oid in base.objects)


def read_world(data, base, local_build=None):
    """Validate an untrusted world file (bytes). Returns a dict with world (display info), level (checked
    document), sculpt and pour (float32 grids), preview (re-encoded PNG bytes), counts and warnings.
    Raises WorldError with a message for the user."""
    raw = read_members(data)                            # the container (scrapworld.container)
    w = check_world(raw)                                # world.json (scrapworld.core)
    fmt, world, gb = w["format"], w["world"], w["game_build"]

    level = check_level(_json(raw["level.json"], "level.json"), base, fmt)
    level["objects"] = full_objects(level["objects"], base)      # the file holds only changed objects
    area = level.pop("physics_area", None)              # the painted physics area (format 3): physics.f32 on import
    physics = physics_area_mask(area["cells"]).astype("<f4") if area is not None else None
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
    check_stated_pieces(raw, w["counts"])               # a cleared level's stated pieces must be its grid's total
    preview = check_preview(raw["preview.png"])

    warnings = []
    local = dict(local_build or {})
    if keeps_shipped_map(level, base):                  # else the game build makes no difference to it (issue 18)
        if not gb:
            warnings.append("The world file does not say which game build it was made for.")
        elif local and not paths.same_game(gb, local):  # the same Steam build on another platform is the same level
            warnings.append("This world was made for a different build of the game than the one installed here. "
                            "It imports, but objects, scrap or terrain may need adjusting before it builds cleanly.")
        if not local:
            warnings.append("The local game build is unknown (no pristine backup yet), so it cannot be compared.")
    c = counts(level, pour, base, fmt, with_base=True)
    if physics is not None:
        c["physics_m2"] = int(physics.sum())            # the import window's Physics area row (one cell is 1 m2)
    return {"world": world, "level": level, "sculpt": sculpt, "pour": pour, "physics": physics, "preview": preview,
            "counts": c, "format": fmt, "warnings": warnings}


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
    files = [("sculpt.f32", result["sculpt"].astype("<f4").tobytes()),
             ("pour.f32", result["pour"].astype("<f4").tobytes())]
    if result.get("physics") is not None:               # the painted physics area: 1 painted, 0 not, as the brush saves it
        files.append((compose.PHYSICS_AREA_FILE, result["physics"].astype("<f4").tobytes()))
    files.append(("level.json", json.dumps(doc, indent=1).encode("utf-8")))
    for fname, b in files:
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
