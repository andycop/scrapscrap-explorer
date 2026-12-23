# SPDX-License-Identifier: GPL-3.0-or-later
"""Level builder: game files (level2, sharedassets2.assets) from an editor level folder (levels/<name>/).

Usage: build_level.py <level_dir> <out_dir> [--data=<game data folder>] [--pristine=<dir with level2, sharedassets2.assets>]
                      [--physics=on|off] [--physics-cache=on|off]
Game and pristine folders default to editor/config.json (via editor/paths.py). As a library: build(level_dir, out_dir).
--physics overrides the level setting "physics" (default on). --physics-cache=off: the physics neither takes saved
results nor saves any (by default it keeps each area's result in <level_dir>/physics-cache and reuses the areas whose
inputs have not changed since the last build, tools/physics.py). With a painted physics area (<level_dir>/physics.f32,
the Physics brush) the physics takes only the moved pieces in it.

What it does
  terrain    the editor's composed heightmap is the source of truth: compose.compose_heightmap, mapped onto the game
             tile as a change (compose.to_tile_heights), then each building's foundation, LOD tables and the
             TerrainHeightmap asset. Nothing terrain-related is written when the level leaves the ground as it was.
  buildings  every building (both baked layers) is a rigid stamp moved to its own x, z, yaw from the level. A building
             that is not moved and whose ground did not change is left exactly as it is. Others get a foundation,
             level setting "foundation" (a new level is given "rest"; a level that stores none is built as "original"):
               original  the building's own ground relief comes with it (clipped to 2.5 m, feathered), set-in pieces
                         stay in the ground: the contact with the ground is as in the original map
               surface   flat pad, lowest corner just into it, nothing buried
               conform   ground follows the building's underside (tools/foundation.py)
               rest      the level's own ground (with its pads), the building set on it with
                         no lift (editor/foundations.py rest_seat)
             Loose scrap resting on or inside a building (riders) moves with it.
  objects    puzzles, relics, cranes and safes go to their own x, z, yaw. Height above ground as in the original
             (with the foundation "rest" a crane's ground is the pad compose makes under its foot; the build
             measures how level every pad is in the ground it writes and warns about one that is not);
             something that stood on a building (or crane) keeps its height on it if it is still within that
             building's footprint after both are placed, otherwise it is put on the ground. Loose relics and safes
             that move, or whose scrap is re-poured, are poured with the scrap in their original depth order.
  scrap      the level's pour grid (pieces per 1 m cell) is the target. Regions where nothing changed (terrain, grid,
             objects) keep their scrap untouched, piece for piece. Everything else is re-poured: pieces stay in
             their own cell where the grid allows, the rest are matched to cells by recursive bisection so original
             neighbours stay neighbours (themed piles), then poured with tools/pour.py. The grid total must equal
             the loose piece count exactly; otherwise nothing is written.
  rest       deco, probes and god rays follow the ground change under them; a cliff mesh stays where the ground
             within 5 m of its mesh did not change (0.25 m), moves with the ground where the change there is
             uniform, and is removed from level2 otherwise (tools/cliffdel.py; every cliff of a blank map too).
  settle     every piece the build placed or moved comes to rest by its visual mesh (tools/meshes.py): first as a
             rigid body (tools/physics.py: on Box3D, the physics library the game ships, else on MuJoCo; level
             setting "physics", default on; only the pieces in the painted physics area when one is painted,
             compose.physics_area), so piles slump, stacks topple
             and pieces on slopes tip or slide, then lowered onto whatever is under it (tools/settle.py), after the
             physics also lifted out of the ground where it reaches into it. Loose pieces left in place within 2 m
             of where a piece was moved, poured or came to rest are lowered as well where their mesh has air under
             it, and a loose piece left in place anywhere comes down with what it rested on. Puzzle terminals hold
             scrap up at their colliders' top, relics hold nothing up (rest_boxes). Without either engine only the
             lowering.
  base       the level's base (level.json "base": x, z, lift, feather; compose.base_place): its plateau is composed there,
             its structure is the pour's obstacle there, and last of all the base and the three objects placed at
             it are moved in level2 by the same offset and read back (tools/basemove.py).
An unchanged level gives files byte-identical to the pristine ones.
"""
import json, struct, sys, time, hashlib, shutil
from scipy.spatial import cKDTree
from pathlib import Path
import numpy as np

TOOLS = Path(__file__).resolve().parent
EDITOR = TOOLS.parent / "editor"
for p_ in (str(TOOLS), str(EDITOR)):
    if p_ not in sys.path:
        sys.path.insert(0, p_)
from ss import Game, ASSETS, SCENE, yaw_quat, quat_mul, yaw_xz, turn   # noqa: E402
from scrap import rot_rows, supporters, REC                              # noqa: E402
from baked_layers import BakedLayers                                     # noqa: E402
import pour as P                                                         # noqa: E402
import foundation as FD                                                  # noqa: E402
import crane_place                                                       # noqa: E402
import compose as C                                                      # noqa: E402
import thumbnail as TH                                                   # noqa: E402
import foundations as FN                                                 # noqa: E402
from foundations import Place                                            # noqa: E402
import paths as EP                                                       # noqa: E402
import unplace as U                                                      # noqa: E402
import cliffdel as CD                                                    # noqa: E402
import economy as ECO                                                    # noqa: E402
import basemove as BM                                                    # noqa: E402
import shapes as SH                                                      # noqa: E402
import meshes as MS                                                      # noqa: E402
import settle as ST                                                      # noqa: E402
import physics as PH                                                     # noqa: E402
import box3d as B3                                                       # noqa: E402
import physics_check as PC                                               # noqa: E402
import gamefile_index as GI                                              # noqa: E402

SETTLE_TOL = 0.02          # a moved piece more than this above whatever is under it (by its mesh) is lowered onto it
PHYSICS_CACHE = "physics-cache"   # the level's folder of the physics' saved results (tools/physics.py settle cache_dir)
FLOAT_MESH = 0.05          # and one still more than this above it after settling is reported as floating
SETTLE_R = 0.03            # line spacing of the settle (m): parts thinner than this can fall between its lines
KEPT_REACH = 2             # loose pieces left in place within this many 1 m cells of where a moved piece was, was poured
                           # or came to rest are settled too (what held them up may have moved); resting ones stay
RELIC_REACH = 8.0          # a poured relic is lowered onto the pieces whose pivot is within this of its box (m)

# The pour, structure and check settings every build uses (tuned on the first pour experiments).
# keepout_radius: a circle around the base centre that poured pieces aimed outside it may not spill into (0: none).
# It was 26 m until 2026-12-11; scrap belongs on the base as anywhere (it lands there in play all the time), and the
# base's own structures are obstacles in the pour (base_structure_boxes), so pieces rest against them, not inside.
# support_quantile 0.4 lets poured pieces settle into the surface below them: poured piles interlock more than the
# shipped ones (median box overlap 0.49 m against 0.33 m in the shipped deepest pile, measured 2026-12-11; 0.6 gives
# 0.37 m, 0.8 gives 0.25 m, all passing the checks). Kept at 0.4: piles look normal in game, and the editor's pile
# height preview (pile_volume_per_piece) is calibrated on piles poured this way (see tools/shapes.py, LOOSE); a
# change needs a new check of the preview against built piles.
POUR_DEFAULTS = {
    "pour": {"cell": 0.25, "piles": 300, "candidates": 8, "candidate_radius": 0.8, "slope_penalty": 0.5,
             "jitter": 0.1, "nest": 0.0, "thickness": 1.0, "support_quantile": 0.4, "max_climb": 1.5, "rider_ground_tol": 1.0, "keepout_radius": 0.0, "region_margin": 2.0, "poi_pad": 0.15,
             "relic_half": [0.4, 0.4, 0.4], "obstacle_fold": 0.3},
    "structures": {"foundation": "original", "pad_margin": 1.5, "pad_feather": 6.0, "surface_sink": 0.08,
                   "conform_max_slope_deg": 40.0, "conform_clear": 0.03},
    "checks": {"float_gap": 0.3, "under_terrain_fail": 0.10, "obstacle_fail": 0.25, "burial_radius": 1.5},
}

FOUNDATIONS = FN.FOUNDATIONS
DEFAULT_FOUNDATION = FN.UNSET                                        # a level that stores none ("original")
SG8 = FD.SG8
TERRAIN_TOL = 0.02          # m: ground change below this counts as unchanged (1 m grid)
PARITY_WARN, PARITY_FAIL = 0.05, 0.25  # m: editor terrain vs the heights written (terrain_parity)
# Test only: set to a dict and _build fills it with per-piece arrays of the last build (piv0, pos0, cl, true_box,
# kept, Q, cq, tgt, chg_d, Kc, Tn, ...). None in normal use.
TRACE = None

CHANGE_DILATE = 2.0         # m: scrap within this distance of a change is re-poured
CLIFF_KEEP = 0.25           # m: cliffs stay put when the ground near them changed less than this
ADDED_ROOT_LIFT, ADDED_PAD_LIFT = -0.34, -0.04   # added cranes: tower foot and pad height to the ground (editor schema)
# Unplaced objects (level.json objects[id].unplaced, the clean map). Puzzles, relics and shipped cranes are switched
# off in level2. Buildings (their structure) and safes are baked pieces: "remove" takes them out of the baked world,
# "park" keeps them 150 m down (tools/unplace.py). Loose scrap the pour grid does not ask for is always removed.
UNPLACED_PIECES = "remove"          # "remove" or "park"
# The loose scrap riding on an unplaced building: "release" makes it ordinary loose scrap that follows the pour grid
# (it is part of the loose budget and of the shipped scrap grid); "remove" takes it out with the building (the
# level then has that many fewer loose pieces to pour).
UNPLACED_RIDERS = "release"         # "release" or "remove"


def sstep(a, b, v):
    t = np.clip((v - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def angdiff(a, b):
    return ((a - b + 540.0) % 360.0) - 180.0


def match_bisect(A, B):
    """Pair points A[i] with slots B[perm[i]] (same count) by recursive bisection along the slots' longer axis, so
    that points close together get slots close together. Returns perm."""
    n = len(A)
    out = np.empty(n, np.int64)
    stack = [(np.arange(n), np.arange(n))]
    while stack:
        ia, ib = stack.pop()
        if len(ia) <= 1:
            out[ia] = ib
            continue
        ax = int(np.argmax(np.ptp(B[ib], axis=0)))
        k = len(ia) // 2
        sa = ia[np.argpartition(A[ia, ax], k - 1)] if k < len(ia) else ia
        sb = ib[np.argpartition(B[ib, ax], k - 1)] if k < len(ib) else ib
        stack.append((sa[:k], sb[:k])); stack.append((sa[k:], sb[k:]))
    return out


def terrain_parity(base, H, ox, oz, tcell, E):
    """Compare the editor's terrain E (compose.compose_heightmap: the same tile shaped by the same code, read at the
    1 m cell centres) with the heights the build wrote (H, game tile, after the round trip through the file's height
    format), at the cell centres."""
    X, Z = np.meshgrid(base.xc, base.zc)
    d = np.abs(FD.bilinear(H, ox, oz, tcell, X, Z) - np.asarray(E, np.float64))
    k = int(np.argmax(d)); j, i = divmod(k, d.shape[1])
    return {"max_m": float(d.max()), "p99_m": float(np.percentile(d, 99)), "mean_m": float(d.mean()),
            "at": [float(base.xc[i]), float(base.zc[j])], "warn_m": PARITY_WARN, "fail_m": PARITY_FAIL}


def sync_bodies_cache(B, log):
    """Keep the editor's copy of the building bodies (base cache foundations.npz) equal to the build's own."""
    p = EP.base_dir() / FN.CACHE
    try:
        cur = FN.Bodies.load(p) if p.exists() else None
    except Exception:
        cur = None
    same = cur is not None and cur.ids == B.ids and all(np.array_equal(getattr(cur, k), getattr(B, k)) for k in
                                                        ("piece_body", "piece_struct", "pos", "rot", "half", "bottom_row", "c_old", "h0c"))
    if not same:
        B.save(p)
        log(f"foundations: updated the editor's building bodies ({p.name})")


def file_sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 24), b""):
            h.update(chunk)
    return h.hexdigest()


BURIED_PIECES = 3        # a placed building with this many structure pieces fully under the ground is named in a warning
BURIED_DEPTH = 0.5       # m: or with any structure piece whose top is this far under the ground
CONTACT_GAP = 0.1        # m: a structure piece touches the ground when its lowest corner is at most this far above it


def buried_buildings(sel, hi0, hi1, struct_body, bpos, bodies, base, in_struct):
    """Placed buildings whose structure ends up under the ground (pieces that were above the shipped ground and are
    fully under the built one): BURIED_PIECES or more such pieces, or one deeper than BURIED_DEPTH. Per building:
    id, name, x, z, buried, pieces, deepest_m, neighbour (the nearest other building, usually the one whose foundation
    covers it) and the warning text."""
    newly = (hi1 <= 0) & (hi0 > 0)
    out = []
    sb = struct_body[sel]
    for b in np.unique(sb[newly]):
        m = sb == b
        k = newly & m
        n, deep = int(k.sum()), float(-hi1[k].min())
        if n < BURIED_PIECES and deep <= BURIED_DEPTH:
            continue
        bid = bodies[b]; o = base.objects[bid]
        pts = bpos[sel[k]][:, [0, 2]]
        others = np.flatnonzero(in_struct & (struct_body != b))
        d = np.hypot(bpos[others, 0][:, None] - pts[None, :, 0], bpos[others, 2][:, None] - pts[None, :, 1]).min(1)
        near = others[np.argmin(d)] if len(others) else None
        nb_id = bodies[struct_body[near]] if near is not None and d.min() <= 12 else None
        ctr = bpos[sel[m]][:, [0, 2]].mean(0)
        text = (f"{o['name']}: {n} of its {int(m.sum())} pieces {'ends' if n == 1 else 'end'} up under the ground (up to {deep:.1f} m)"
                + (f", next to {base.objects[nb_id]['name']}" if nb_id else ""))
        out.append(dict(id=bid, name=o["name"], x=round(float(ctr[0]), 2), z=round(float(ctr[1]), 2), buried=n,
                        pieces=int(m.sum()), deepest_m=round(deep, 2), neighbour=nb_id,
                        neighbour_name=base.objects[nb_id]["name"] if nb_id else None, text=text))
    return sorted(out, key=lambda e: (-e["buried"], -e["deepest_m"]))


def no_contact_buildings(sel, per0, per1, lo1, hi1, struct_body, bpos, bodies, base, cause=None):
    """Placed buildings with no structure piece touching the built ground (contact: a piece's lowest corner at most
    CONTACT_GAP above it and its top above it; per0, per1: pieces in contact per body on the shipped and the built
    ground). A building whose pieces are all under the ground is left to buried_buildings. Per building, highest first:
    id, name, x, z, gap_m (how far the lowest of its pieces is above the ground), pieces, on_map (False: it had no
    piece touching the ground on the game's own map either), neighbour (when on_map: the building cause(body, xz of
    its pieces) gives, the one whose foundation holds its ground; None for none) and the warning text."""
    out = []
    sb = struct_body[sel]
    for b in np.unique(sb):
        m = sb == b
        up = m & (hi1 > 0)
        if per1[b] or not up.any():
            continue
        gap = float(lo1[up].min())
        bid = bodies[b]; o = base.objects[bid]
        on_map = bool(per0[b])
        k = cause(int(b), bpos[sel[m]][:, [0, 2]]) if on_map and cause else None
        nb_id = bodies[k] if k is not None else None
        ctr = bpos[sel[m]][:, [0, 2]].mean(0)
        text = (f"{o['name']}: no piece touches the ground (the lowest is {gap:.2f} m above it)"
                + (", as on the game's own map" if not on_map else f", next to {base.objects[nb_id]['name']}" if nb_id else ""))
        out.append(dict(id=bid, name=o["name"], x=round(float(ctr[0]), 2), z=round(float(ctr[1]), 2), gap_m=round(gap, 2),
                        pieces=int(m.sum()), on_map=on_map, neighbour=nb_id,
                        neighbour_name=base.objects[nb_id]["name"] if nb_id else None, text=text))
    return sorted(out, key=lambda e: -e["gap_m"])


def rest_boxes(cranes, puzzles, base, pad, relics):
    """The fixed boxes the physics and the settle work with, as (hold, relics): lists of (centre, rotation, half).
    hold holds the moved pieces up and keeps them out: the cranes' and the base's own colliders as they are, and each
    puzzle terminal's box with its top brought down by pad. The pour's box of a terminal is its colliders' bounds padded
    by pad (poi_pad) on every side, to keep the pour off it; the build rests scrap on the colliders' bounds instead,
    whose top the editor finds within 3 cm of the terminal's visible top (on the padded box a piece hung 13 to 15 cm
    over the terminal). relics only keep the pieces out, in the physics: a relic has no collider (F-079), so the editor
    lets nothing rest on it. The settle after the physics does not count them, so a piece the physics left on top of
    a relic's box is lowered onto what is under it, which can bring it into that box."""
    lower = np.array([0.0, pad / 2, 0.0])
    return list(cranes) + [(c - R[:, 1] * (pad / 2), R, h - lower) for c, R, h in puzzles] + list(base), list(relics)


def box_arrays(boxes):
    """A list of (centre, rotation, half) boxes as the arrays tools/settle.py and tools/physics.py take (None: none)."""
    if not boxes:
        return None
    return (np.array([c for c, _, _ in boxes], float), np.array([R for _, R, _ in boxes], float),
            np.array([h for _, _, h in boxes], float))


class Cancelled(BaseException):
    """A build stopped by its cancel (build's cancel answered yes), raised where the builder next asks. A BaseException,
    as KeyboardInterrupt is, so the handlers that let a build carry on past a fault (except Exception) let it through;
    build catches it."""


def build(level_dir, out_dir, data_dir=None, pristine_dir=None, log=print, images=True, finish=None, details=False, physics=None,
          settle=True, progress=None, indexed=None, physics_cache=True, cancel=None):
    """Build game files for an editor level, atomically. Returns dict(ok, fails, warnings, stats, out[, crashed,
    cancelled, error, traceback, unexpected]). unexpected: a crash on an exception the builder has no plain words for
    (not running out of memory or disk space). settle=False leaves every piece where the pour put it (no physics, no vertical
    settle), for tests of the pour itself. progress, optional, is told how far the build is, for a display (the
    editor's Build window): progress("stage", name) when a stage of stats.json "timings" ends, progress("moved",
    pieces) once it knows how many pieces the physics and the settle take, and progress("physics", tiles done, tiles,
    moved pieces, moved pieces of the tiles done (their own), of those the ones of tiles reused, tiles reused) from the
    physics (tools/physics.py settle). It can never stop the build. indexed: read and write
    sharedassets2 through its index (tools/gamefile_index.py); None takes the setting (gamefile_index.enabled, on by
    default). If an indexed build raises, or its streamed comparison with the original finds a problem, its work folder
    is thrown away and the level is built again without the index; the result then has a warning that says why and
    stats["indexed"]["fallback"]. A file that failed the comparison is never kept. physics_cache: keep the physics'
    results per area in <level_dir>/physics-cache and reuse those whose inputs have not changed (tools/physics.py
    settle cache_dir); False: neither.
    cancel, optional: a function that answers whether the build has been cancelled (the editor's Cancel). The builder
    asks it at the end of every stage, between the steps of the longer ones (the physics' set-up and the ends of its
    passes, the settle's, the checks') and, while the physics' areas run, every quarter of a second (tools/physics.py
    settle stop): a few seconds apart at most, also on a level of the whole map.
    Once it answers yes the build stops: the physics' worker processes end at once, the work folder is removed, out_dir
    is left exactly as it was, and the result has cancelled=True. If the work folder cannot be removed (remove_work
    tries a few times), the result is still cancelled=True and has leftover, the folder's path; the log says so. The
    physics' results saved before it stay (each tile is saved whole), so the next build takes them.

    Everything is written into a sibling work folder (<out_dir>.partial); only when the whole build has finished
    (checks, stats, preview, then finish(work_dir, result) for the caller's own records) is it swapped into out_dir.
    A build that finishes with failed checks is swapped in too (its files, stats and record agree; it is not
    installable). If anything raises, out_dir is left exactly as it was and the result has crashed=True and a plain
    message in fails; the work folder is removed."""
    import os
    import traceback
    out_dir = Path(out_dir)
    work = out_dir.with_name(out_dir.name + ".partial")
    old = out_dir.with_name(out_dir.name + ".old")
    shutil.rmtree(work, ignore_errors=True)
    import gc
    stop, cancelled = None, False
    if cancel is not None:
        def stop():                                     # asked by the builder and the physics: raises once cancelled
            if cancel():
                raise Cancelled
    try:
        kw = dict(data_dir=data_dir, pristine_dir=pristine_dir, log=log, images=images, details=details, physics=physics,
                  settle=settle, progress=progress, physics_cache=physics_cache, stop=stop)
        r, why = None, None
        if GI.enabled(indexed):
            try:
                r = _build(level_dir, work, indexed=True, **kw)
                why = index_trouble(r)
            except Exception as e:                       # noqa: BLE001 (built again without the index below)
                log(traceback.format_exc())
                why = f"{type(e).__name__}: {e}"
            if why:
                first = (r or {}).get("stats", {}).get("indexed")
                r = None
                gc.collect()                             # let go of the first try's files before removing them
                shutil.rmtree(work, ignore_errors=True)
                log(f"the build through the game file index did not finish cleanly ({why}); building again without it")
        if r is None:
            r = _build(level_dir, work, indexed=False, **kw)
            if why:
                r["warnings"].append(f"This build did not use the game file index ({why[:300]}). It was built again the "
                                     "way earlier versions build, which needs more memory; its files are checked as "
                                     "usual.")
                r["stats"]["indexed"] = {"on": False, "fallback": why, "first_try": first}
                write_stats(work, r["stats"])
        r["out"] = str(out_dir)
        if finish:
            finish(work, r)
    except Cancelled:                                   # (not an Exception: neither the retry above nor the handler
        cancelled = True                                # below takes it)
    except Exception as e:                              # noqa: BLE001 (returned to the caller, never half written)
        tb = traceback.format_exc()
        log(tb)
        shutil.rmtree(work, ignore_errors=True)
        import errno
        unexpected = False
        if isinstance(e, MemoryError):                   # the machine, not the level: say so plainly
            why = "the computer ran out of memory during the build (close other programs, or make the level smaller)"
        elif isinstance(e, OSError) and e.errno == errno.ENOSPC:
            why = "the disk is full (a build needs about 1 GB free in the level folder)"
        else:                                            # unexpected: the editor shows its own line (server.py BUILD_FAULT)
            why, unexpected = f"the builder stopped with an error ({type(e).__name__}: {e})", True
        return {"ok": False, "crashed": True, "fails": [f"{why}; nothing was written and the previous build is unchanged"],
                "warnings": [], "stats": {}, "out": str(out_dir), "error": f"{type(e).__name__}: {e}", "traceback": tb,
                "unexpected": unexpected}
    if cancelled:                                       # out of the handler, the build's frames and the files they
        gc.collect()                                    # held open can go before the folder is removed (Windows)
        r = {"ok": False, "cancelled": True, "fails": [], "warnings": [], "stats": {}, "out": str(out_dir)}
        if remove_work(work):
            log("the build was cancelled: nothing was written, and the previous build is unchanged")
        else:                                           # still a cancelled build, not an error: said, with where
            r["leftover"] = str(work)
            log(f"the build was cancelled and the previous build is unchanged, but the work folder could not be "
                f"removed and is still there: {work} (the next build of this level removes it first)")
        return r
    gc.collect()                                        # free the build's file readers: Windows cannot rename open files
    shutil.rmtree(old, ignore_errors=True)
    try:                                                # swap in; on failure put the previous build back
        if out_dir.exists():
            EP.replace_retry(out_dir, old)
        EP.replace_retry(work, out_dir)
    except OSError as e:
        if old.exists() and not out_dir.exists():
            os.replace(old, out_dir)
        shutil.rmtree(work, ignore_errors=True)
        log(f"could not move the finished build into place: {e}")
        return {"ok": False, "crashed": True, "fails": [f"the finished build could not be moved into place ({type(e).__name__}: "
                                                         f"{e}); another program may hold one of its files open. The previous "
                                                         "build is unchanged; build again."],
                "warnings": [], "stats": {}, "out": str(out_dir), "error": f"{type(e).__name__}: {e}"}
    shutil.rmtree(old, ignore_errors=True)
    return r


WORK_TRIES, WORK_WAIT = 6, 0.25                         # the editor's choice: about a second and a half in all


def remove_work(work, tries=None, wait=None):
    """Remove a build's work folder after a cancel. Tried a few times a moment apart (WORK_TRIES, WORK_WAIT), since
    another program, or a process that is still ending, can hold one of its files for a moment. Returns whether the
    folder is gone; it never raises."""
    work = Path(work)
    tries, wait = WORK_TRIES if tries is None else tries, WORK_WAIT if wait is None else wait
    for i in range(max(tries, 1)):
        shutil.rmtree(work, ignore_errors=True)
        try:
            if not work.exists() and not work.is_symlink():
                return True
        except OSError:                                 # (cannot be looked at: taken as still there)
            pass
        if i + 1 < tries:
            time.sleep(wait)
    return False


def write_stats(out_dir, stats):
    (Path(out_dir) / "stats.json").write_text(json.dumps(stats, indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)),
                                              encoding="utf-8")


def index_trouble(r):
    """Why an indexed build's result cannot be kept (its streamed comparison or the terrain read back found a
    problem), as text; None when there is nothing."""
    ix = (r.get("stats") or {}).get("indexed") or {}
    probs = []
    for k in ("compare", "terrain_read_back"):
        v = ix.get(k)
        if v is not None and v != "ok":
            probs.append("; ".join(map(str, v)) if isinstance(v, list) else str(v))
    return "; ".join(probs) or None


def _build(level_dir, out_dir, data_dir=None, pristine_dir=None, log=print, images=True, details=False, physics=None,
           settle=True, progress=None, indexed=None, physics_cache=True, stop=None):
    """The build itself (see build()). Writes into out_dir:
    level2, sharedassets2.assets, stats.json, level_used.json and (images=True) preview.png. stop, optional: called
    where the build may stop (build's cancel), which it does by raising Cancelled."""
    t_start = time.time()
    level_dir, out_dir = Path(level_dir), Path(out_dir)
    data_dir = Path(data_dir) if data_dir else EP.game_data_dir()
    src = Path(pristine_dir) if pristine_dir else EP.pristine_dir()
    fails, warns = [], []
    stats = {"level": level_dir.name}
    timings, t_lap = {}, [time.perf_counter()]

    def check():
        """A point where the build may stop: it does when it has been cancelled (build's cancel: Cancelled)."""
        if stop is not None:
            stop()

    def lap(stage):
        """Add the time since the last lap to a stage (stats.json "timings", seconds), tell progress it ended, and stop
        here if the build has been cancelled."""
        t = time.perf_counter()
        timings[stage] = timings.get(stage, 0.0) + t - t_lap[0]
        t_lap[0] = t
        if progress is not None:
            try:
                progress("stage", stage)
            except Exception:                            # noqa: BLE001 (a display never stops the build)
                pass
        check()

    def done(ok):
        stats["fails"], stats["warnings"] = fails, warns
        stats["seconds"] = round(time.time() - t_start, 1)
        lap("the_rest")
        log_warnings(warns, log)
        stats["timings"] = {k: round(v, 2) for k, v in timings.items()}
        stats["timings"]["total"] = round(sum(timings.values()), 2)
        log("timings: " + ", ".join(f"{k.replace('_', ' ')} {v:.1f} s" for k, v in stats["timings"].items()))
        out_dir.mkdir(parents=True, exist_ok=True)
        write_stats(out_dir, stats)
        return {"ok": ok and not fails, "fails": fails, "warnings": warns, "stats": stats, "out": str(out_dir)}

    import gamefiles
    try:
        stats["game_build"] = gamefiles.check_platform(data_dir, src)    # originals and game must be one platform
    except ValueError as e:
        fails.append(str(e))
        return done(False)

    lap("reading_originals")
    # ---------------------------------------------------------------- level, settings, composed ground
    base = C.load_base()
    made_for = base.meta.get("game_build")               # build stamp of the base data (older exports have none)
    if made_for and stats.get("game_build") and made_for != stats["game_build"]:
        fails.append(f"the editor's base data does not match these game files (it was made for "
                     f"{EP.build_label(made_for)}, the original files are {EP.build_label(stats['game_build'])}). "
                     "Re-export the base data (Settings, Base data, Re-export base data) and build again")
        return done(False)
    try:
        doc, sculpt, pourg = C.load_level(level_dir)
    except (OSError, ValueError) as e:                   # missing, cut short or not JSON: say so, do not crash
        fails.append(f"the level's files cannot be read ({type(e).__name__}: {e}); open and save the level in the editor, "
                     "then build again")
        return done(False)
    now_sb = EP.KNOWN_BUILDS.get(stats.get("game_build"), {}).get("steam_build")
    if now_sb:                                           # a level made for another game version must be moved over first
        import migrate as MG
        lab = (doc.get("game") or {}).get("steam_build") if isinstance(doc.get("game"), dict) else None
        made = str(lab) if lab else MG.BEFORE_RECORDS
        if made != now_sb:
            clean = False
            if not lab:                                  # unlabelled: builds as before when nothing would be lost
                try:
                    clean = MG.items(MG.report_doc(doc, made, now_sb))["clean"]
                except Exception:                        # noqa: BLE001 (no report: treat as not clean)
                    clean = False
            if lab or not clean:
                fails.append(f"this level was made for Steam build {made}; the game is now build {now_sb}. Open it in the "
                             f"editor to continue with it on build {now_sb} or make a copy for build {now_sb}, then build again")
                return done(False)
    if sculpt is not None and not np.isfinite(np.asarray(sculpt, dtype=np.float64)).all():
        fails.append("the sculpting holds values that are not numbers (a damaged sculpt.f32); open the level in the editor, "
                     "use Reset sculpting in Validation, save, and build again")
        return done(False)                               # any finite sculpting builds: the ground is clamped to what the
                                                         # game's height field stores (base meta height_storable)
    bmsg = C.base_problem(doc, base)                     # the level's base: on the height map, liftable that far
    if bmsg:
        fails.append(bmsg)
        return done(False)
    bp = C.base_place(doc, base)
    bdelta = np.array(bp.delta(), np.float64)            # world offset of the base and everything that moves with it
    settings = doc.get("settings") or {}
    if physics is None:                                  # level setting "physics" (default on): see tools/physics.py
        physics = settings.get("physics") is not False
    parea = None                                         # the painted physics area (the Physics brush; None: the
    if physics:                                          # physics takes every moved piece)
        try:
            parea = C.physics_area(level_dir)
        except (OSError, ValueError) as e:
            fails.append(f"{e}; open the level in the editor, choose Clear area in the Physics brush, paint the area "
                         "again, save, and build again")
            return done(False)
    foundation = settings.get("foundation") or DEFAULT_FOUNDATION
    if foundation not in FOUNDATIONS:
        fails.append(f"unknown foundation mode {foundation!r} (use one of {', '.join(FOUNDATIONS)})")
        return done(False)
    PP, SP, CK = POUR_DEFAULTS["pour"], POUR_DEFAULTS["structures"], POUR_DEFAULTS["checks"]
    stats["foundation"] = foundation
    stats["footing_rule"] = FN.FOOTING_RULE
    stats["terrain_rule"] = C.TERRAIN_RULE
    stats["terrain_generated"] = C.terrain_params(doc)["mode"] == "generated"
    stats["terrain_old_relief"] = C.terrain_params(doc)["old_relief"]
    rng = np.random.default_rng([int(doc.get("terrain", {}).get("seed", 1) or 1), 7])
    composed = C.compose_heightmap(doc, sculpt=sculpt, base=base, level_dir=level_dir, foundations=False).astype(np.float64)
    D = composed - base.H0
    composed = np.where(np.abs(D) < 1e-3, base.H0, composed)       # float noise is not a change
    scrap0 = base.grid("scrap.f32").astype(np.float64)
    pg = scrap0.copy() if pourg is None else np.clip(np.nan_to_num(pourg.astype(np.float64)), 0, None)
    econ = base.meta["economy"]

    lap("terrain_and_foundations")
    log(f"loading game files from {EP.display(src)}")
    indexed = GI.enabled(indexed)
    g = Game(str(data_dir), str(src), indexed=indexed, index_dir=EP.base_dir() if indexed else None, log=log)
    stats["indexed"] = {"on": True, "index": g.index_how} if indexed else {"on": False}
    core = g.core()
    res, tcell = core.res, float(core.scale[0])
    ox, oz = float(core.origin[0]), float(core.origin[2])
    H0 = core.world_heights().astype(np.float64)
    xs = ox + np.arange(res) * tcell; zs = oz + np.arange(res) * tcell
    X, Z = np.meshgrid(xs, zs)
    basepos = g.world_pos(g.find("Level/Base")[1])       # the shipped base
    start0 = g.world_pos(g.find(BM.START)[1])            # the shipped start (a child of the base)
    basepos_new = basepos + bdelta                       # where the level puts it
    pivot = basepos_new[[0, 2]]

    def bil(A, x, z):
        return FD.bilinear(A, ox, oz, tcell, x, z)

    def ext(R, h):
        return np.einsum("nij,nj->ni", np.abs(R), h)

    lap("reading_originals")
    Hc = C.to_tile_heights(composed, base, H0, (ox, oz), tcell, C.replace_weight(doc, base), carry=bp, flat=C.pad_hold(doc, base))
    lap("terrain_and_foundations")
    H = Hc.copy()

    # ---------------------------------------------------------------- baked layers, buildings, riders, safes
    # Two positions per piece (tools/shapes.py): piv0, the record pos, for bookkeeping (which 1 m cell owns a piece,
    # as scrap.f32 counts them) and for writing back; pos0, the centre of the box the geometry uses, with half.
    bd = FN.building_bodies(g, H0, ox, oz, tcell)
    bl, lay, idx, keys, rot0, R0 = (bd[k] for k in ("bl", "lay", "idx", "keys", "rot0", "R0"))
    piv0, half_rec, tmpl = bd["piv0"], bd["half_rec"], bd["tmpl"]
    struct_body, bodies = bd["struct_body"], bd["bodies"]
    abuf, find_asset, bw_obj, sup = bd["abuf"], bd["find_asset"], bd["bw_obj"], bd["sup"]
    n_all = len(piv0)
    nb = len(bodies)
    missing = [b for b in bodies if b not in base.objects]
    assert not missing, f"buildings not in the editor base data: {missing[:5]}"
    in_struct = struct_body >= 0
    safe_ids = {int(o["key"]): o["id"] for o in base.meta["objects"] if o["kind"] == "safe"}
    is_safe = (lay == 0) & np.isin(keys, list(safe_ids))
    budget_mask = (lay == 0) & ~in_struct & ~is_safe
    n_budget = int(budget_mask.sum())
    assert n_budget == econ["loose_pieces"], f"loose pieces {n_budget} != editor base {econ['loose_pieces']}"

    FN.add_riders(bd, budget_mask)                       # on the record boxes
    riders, body = bd["riders"], bd["body"]
    # the geometry box: structures and riders keep their record box (cl 0); every other piece takes the table
    shapes = SH.current(base.shapes)                     # only tools/shapes.py ACTIVE templates (safes, passing loose)
    if base.shapes is None:
        log("the editor's base data has no shape table (older format): every piece keeps its record box")
    true_box = ~in_struct & ~riders
    FN.apply_shapes(bd, shapes, true_box, H0, ox, oz, tcell)
    pos0, half, cl, sup_geo = bd["pos0"], bd["half"], bd["cl"], bd["sup_geo"]
    e0, bottom0, top0, g0 = bd["e0"], bd["bottom0"], bd["top0"], bd["g0"]
    lap("reading_originals")

    objs = doc.get("objects") or {}
    place = {oid: Place(bo, objs.get(oid, bo)) for oid, bo in base.objects.items()}
    unpl = {oid for oid, p in objs.items() if oid in base.objects and C.unplaced(p)}       # left out of the game
    stats["unplaced"] = {k: sum(1 for oid in unpl if base.objects[oid]["kind"] == k) for k in ("building", "puzzle", "relic", "safe", "crane")}
    stats["unplaced"]["mode"] = {"pieces": UNPLACED_PIECES, "riders": UNPLACED_RIDERS}
    unpl_b = np.array([bodies[b] in unpl for b in range(nb)], bool)
    safe_gone = is_safe & np.isin(keys, [k for k, oid in safe_ids.items() if oid in unpl])

    # ---------------------------------------------------------------- which buildings get a foundation, and the foundations
    # (editor/foundations.py: the same plan and the same shaping as the editor's composed terrain, on the game tile)
    B = FN.Bodies.from_build(bd, H0, ox, oz, tcell)
    sync_bodies_cache(B, log)
    assert SP["surface_sink"] == FN.SURFACE_SINK and SP["conform_clear"] == FN.CONFORM_CLEAR and SP["conform_max_slope_deg"] == FN.CONFORM_MAX_SLOPE
    E_editor, est = C.compose_heightmap(doc, sculpt=sculpt, base=base, stages=True, bodies=B)    # the editor's terrain
    assert np.array_equal(est["pre"], composed), "compose: ground before foundations differs"
    fplan = est["plan"]                                  # foundations shaped on the tile by compose (same code, same grid)
    placed_b, follow, follow_dy, footing = fplan.placed, fplan.follow, fplan.follow_dy, fplan.footing
    active = placed_b | follow
    stats["buildings"] = {"total": nb, "placed_with_foundation": int(placed_b.sum()), "followed_ground": int(follow.sum()),
                          "moved": int(sum(place[bodies[b]].moved for b in range(nb))), "untouched": int((~active).sum()),
                          "shared_footings": [[base.objects[bodies[b]]["name"] for b in g] for g in getattr(fplan, "groups", [])]}
    c_old = B.c_old
    assert np.array_equal(B.tile, H0) and B.tile_geo == (ox, oz, tcell)
    H = est["tile"].copy()
    conform_shift = getattr(fplan, "conform_shift", None)
    conform_shift = np.zeros(nb) if conform_shift is None else conform_shift
    if getattr(fplan, "stats", None):
        stats["conform"] = fplan.stats
    if foundation == FN.REST:                            # how far each placed building's pad cuts and fills the level's ground
        stats["rest"] = {"buildings": [dict(id=bodies[b], name=base.objects[bodies[b]]["name"], footing=float(footing[b]),
                                            pad=est["pad_fit"].get(bodies[b]) or None) for b in np.flatnonzero(placed_b)]}
        # and each placed crane's pad under its foot (compose.apply_crane_pads): the crane is set on the ground there
        stats["rest"]["cranes"] = [dict(id=oid, name=(base.objects.get(oid) or objs.get(oid) or {}).get("name") or oid, x=x, z=z, yaw=yaw,
                                        pad=est["crane_pad_fit"].get(oid) or None) for oid, x, z, yaw in C.crane_places(doc, base)]
    if (est.get("shaped") or {}).get("step_limit"):      # the editor's step limit on held ground (foundations.limit_steps)
        stats["step_limit"] = est["shaped"]["step_limit"]

    terrain_changed = bool((np.abs(H - H0) > 1e-6).any())
    if terrain_changed:
        raw_before = core.raw_heights.copy()
        core.set_world_heights(H)
        same_h = np.abs(H - H0) <= 1e-6
        rt = int((core.raw_heights[same_h] != raw_before[same_h]).sum())
        if rt:
            fails.append(f"terrain: {rt} unchanged samples did not survive the height round trip")
        core.write_lod_tables()
        H = core.world_heights().astype(np.float64)
    dH = H - H0
    stats["terrain"] = {"changed": terrain_changed, "max_change_m": float(np.abs(dH).max()),
                        "changed_area_m2": float((np.abs(dH) > TERRAIN_TOL).sum() * tcell * tcell)}
    stats["parity"] = parity = terrain_parity(base, H, ox, oz, tcell, E_editor)
    if foundation == FN.REST:
        # how level each pad is in the ground the build writes (compose.pad_checks, on the game tile as read back):
        # the figures go with each pad in stats "rest", and a pad that is not level is a warning that says what to do
        checks = C.pad_checks(doc, base, {**est["pads"], **est["crane_pads"]}, H, ox, oz, tcell)
        by_id = {e["id"]: e for e in checks}
        for row in stats["rest"]["buildings"] + stats["rest"]["cranes"]:
            e = by_id.get(row["id"])
            if e is not None and row.get("pad"):
                row["pad"].update({k: e[k] for k in ("final_min", "final_max", "final_range_m", "level", "base_m", "over")})
        stats["rest"]["pad_level_tolerance_m"] = C.PAD_LEVEL_TOL
        stats["rest"]["pads_not_level"] = [e["id"] for e in checks if not e["level"]]
        warns.extend(C.pad_warning(e) for e in checks if not e["level"])
    pmsg = f"the editor's terrain and the build's differ by up to {parity['max_m']:.2f} m (at x {parity['at'][0]:.0f}, z {parity['at'][1]:.0f})"
    if parity["max_m"] > PARITY_FAIL:
        fails.append(f"{pmsg}; limit {PARITY_FAIL} m")
    elif parity["max_m"] > PARITY_WARN:
        warns.append(pmsg)

    # unplaced buildings: no foundation (the plan leaves them out); their structure pieces are removed or parked, their
    # riders released to the pour (or removed with them, UNPLACED_RIDERS). B above keeps the shipped bodies (the cache).
    # A placed building may also stand bare (objects[id].riders == "released"): its riders are loose scrap like any other.
    struct_gone = in_struct & unpl_b[np.maximum(struct_body, 0)]
    bare_b = np.array([C.riders_released(objs.get(bodies[b])) and not unpl_b[b] for b in range(nb)], bool)
    rider_of_unpl = riders & unpl_b[np.maximum(body, 0)]
    rider_bare = riders & bare_b[np.maximum(body, 0)]
    stats["riders"] = {"of_unplaced_buildings": int(rider_of_unpl.sum()), "of_bare_buildings": int(rider_bare.sum()),
                       "bare_buildings": int(bare_b.sum())}
    rider_gone = rider_of_unpl if UNPLACED_RIDERS == "remove" else np.zeros(n_all, bool)
    freed = rider_bare | (rider_of_unpl & ~rider_gone)
    riders, body = riders & ~freed, np.where(freed, -1, body)
    gone = struct_gone | safe_gone | rider_gone         # pieces of unplaced objects: removed or parked
    n_avail = n_budget - int((rider_gone & budget_mask).sum())
    if freed.any():                                      # set loose: they take their true box like other loose scrap
        true_box = true_box | freed                      # (as a rider each kept its record box, above)
        c_, h_, cl_ = shapes.box(tmpl[freed], piv0[freed], R0[freed], half_rec[freed])
        pos0[freed], half[freed], cl[freed] = c_, h_, cl_
        e0[freed] = ext(R0[freed], h_)
        bottom0[freed], top0[freed] = c_[:, 1] - e0[freed, 1], c_[:, 1] + e0[freed, 1]
        g0[freed] = bil(H0, c_[:, 0], c_[:, 2])

    lap("terrain_and_foundations")
    # ---------------------------------------------------------------- rigid moves of placed buildings and riders
    anchor_old = np.stack([c_old[:, 0], bil(H0, c_old[:, 0], c_old[:, 2]), c_old[:, 2]], 1)
    anchor_new = anchor_old.copy()
    for b in np.flatnonzero(placed_b):
        cnx, cnz = place[bodies[b]].xz(c_old[b, 0], c_old[b, 2])
        anchor_new[b] = [cnx, footing[b], cnz]
    new_pos = pos0.copy(); new_rot = rot0.copy()
    act_piece = (body >= 0) & active[np.maximum(body, 0)]
    for b in np.flatnonzero(active):
        m = body == b; pl = place[bodies[b]]
        new_pos[m] = anchor_new[b] + (pos0[m] - anchor_old[b]) @ pl.R.T
        new_rot[m] = pl.q(rot0[m])
    R_new = rot_rows(new_rot); e_new = ext(R_new, half)
    shift = np.zeros(nb)
    if foundation == "original":
        clear = new_pos[:, 1] - e_new[:, 1] - bil(H, new_pos[:, 0], new_pos[:, 2])
        was_set_in = in_struct & (bottom0 - g0 < 0) & (top0 - g0 > 0)
        for b in np.flatnonzero(placed_b):
            a = (struct_body == b) & was_set_in
            if a.any():
                shift[b] = -min(max(clear[a].max() + 0.1, 0.0), 2.5)
            else:
                m = struct_body == b
                shift[b] = float(np.clip(-(clear[m].min() - (bottom0[m] - g0[m]).min()), -5, 5))
    elif foundation == "surface":
        for b in np.flatnonzero(placed_b):
            m = np.flatnonzero(struct_body == b)
            gmin, _ = FD.corner_gaps(new_pos[m], R_new[m], half[m], H, ox, oz, tcell)
            shift[b] = -(gmin.min() + float(SP["surface_sink"]))
    elif foundation == FN.REST:                          # no lift: the ground reference goes to the footing (shift 0)
        for b in np.flatnonzero(placed_b):
            m = np.flatnonzero(struct_body == b)
            want, _ = FN.rest_seat(fplan, B, b)
            # B holds the same pieces in the same order (Bodies.from_build), on their record positions
            off = float(np.abs((new_pos[m] - pos0[m] @ place[bodies[b]].R.T) - (want - piv0[m] @ place[bodies[b]].R.T)).max()) if len(want) == len(m) else np.inf
            if off > 1e-6:
                fails.append(f"rest foundation: {base.objects[bodies[b]]['name']} is not seated as foundations.rest_seat puts it ({off:.4f} m)")
    else:
        shift = conform_shift.copy()
    shift[follow] = follow_dy[follow]
    new_pos[act_piece, 1] += shift[body[act_piece]]

    def body_tf(b, p):
        if not active[b]:
            return np.asarray(p, float).copy()
        return anchor_new[b] + (np.asarray(p, float) - anchor_old[b]) @ place[bodies[b]].R.T + np.array([0, shift[b], 0])

    # grounded riders that would now hang or sink by more than the tolerance are poured instead
    u_old = bottom0 - g0
    u_new = new_pos[:, 1] - ext(rot_rows(new_rot), half)[:, 1] - bil(H, new_pos[:, 0], new_pos[:, 2])
    demote = riders & act_piece & (u_old < 0.5) & (np.abs(u_new - u_old) > float(PP["rider_ground_tol"]))
    new_pos[demote] = pos0[demote]; new_rot[demote] = rot0[demote]
    travel = riders & act_piece & ~demote
    stats["buildings"].update({"riders_travelling": int(travel.sum()), "riders_demoted_to_pour": int(demote.sum()),
                               "shift_m": [float(shift[active].min()), float(shift[active].max())] if active.any() else [0, 0]})

    lap("buildings")
    # ---------------------------------------------------------------- scene objects
    def collider_boxes(item):
        outb = []
        def walk(it):
            o, t = it
            go = t.m_GameObject.read(); mtx = g.world_matrix(t)
            for c in go.m_Component:
                try:
                    if c.component.type.name != "BoxCollider": continue
                    cc = c.component.read()
                except Exception:
                    continue
                if cc.m_IsTrigger: continue
                sc = np.linalg.norm(mtx[:3, :3], axis=0)
                ctr = mtx[:3, :3] @ np.array([cc.m_Center.x, cc.m_Center.y, cc.m_Center.z]) + mtx[:3, 3]
                outb.append((ctr, mtx[:3, :3] / sc, np.array([cc.m_Size.x, cc.m_Size.y, cc.m_Size.z]) / 2 * sc))
            for ch in t.m_Children:
                if ch.path_id in g.transforms:
                    walk(g.transforms[ch.path_id])
        walk(item)
        return outb

    def visible_boxes(item):
        """Bounds of the visible model of an object, as world space boxes (centre, rotation, half size) at its place
        in the original files, and the names of renderers whose bounds could not be read. Visible: a MeshRenderer
        (with its MeshFilter's mesh bounds, m_LocalAABB) or a SkinnedMeshRenderer (its stored bounds, m_AABB, in its
        root bone's space, as Unity's renderer bounds), enabled, on a GameObject that is active with all its parents
        in the subtree. Inactive parts are left out: a puzzle robot's gib pieces are stored inactive (read from the
        files) and reach about 0.13 m below the robot's body (measured on Puzzle_SimonSays and Puzzle_FlowConnect).
        Limits: these are bounding boxes of whole meshes, not exact vertices (a mesh's lowest vertex can be above its
        box's bottom, not below it); the skinned bounds are the ones stored in the file, so an animated pose can
        reach outside them."""
        outb, unread = [], []
        def box(mtx, ctr, ext):
            sc = np.linalg.norm(mtx[:3, :3], axis=0)
            return (mtx[:3, :3] @ ctr + mtx[:3, 3], mtx[:3, :3] / sc, ext * sc)
        def v3(a):
            return np.array([a.x, a.y, a.z], float)
        def walk(it):
            o, t = it
            go = t.m_GameObject.read()
            if not go.m_IsActive:
                return
            mesh_r, mesh_f = None, None
            for c in go.m_Component:
                try:
                    tn = c.component.type.name
                    if tn not in ("MeshRenderer", "MeshFilter", "SkinnedMeshRenderer"):
                        continue
                    cc = c.component.read()
                except Exception:
                    unread.append(go.m_Name); continue
                if tn == "MeshFilter":
                    mesh_f = cc
                elif tn == "MeshRenderer":
                    mesh_r = cc
                elif cc.m_Enabled:
                    try:
                        bone = cc.m_RootBone.read() if cc.m_RootBone else t
                        outb.append(box(g.world_matrix(bone), v3(cc.m_AABB.m_Center), v3(cc.m_AABB.m_Extent)))
                    except Exception:
                        unread.append(go.m_Name)
            if mesh_r is not None and mesh_r.m_Enabled and not (mesh_f is not None and mesh_f.m_Mesh.path_id == 0):
                try:                                     # (no mesh: nothing drawn; a mesh in resources.assets or
                                                         # Unity's default resources is read through the files that
                                                         # Game loads with the scene, tools/ss.py; one it cannot load
                                                         # is listed in unread)
                    bb = mesh_f.m_Mesh.read().m_LocalAABB
                    outb.append(box(g.world_matrix(t), v3(bb.m_Center), v3(bb.m_Extent)))
                except Exception:
                    unread.append(go.m_Name)
            for ch in t.m_Children:
                if ch.path_id in g.transforms:
                    walk(g.transforms[ch.path_id])
        walk(item)
        return outb, unread

    def ground_range(A, xz):
        """(lowest, highest) ground of the bilinear heightmap A under the outline (convex hull) of the points xz:
        samples on an even grid over their x, z extent, at most a quarter tile cell apart (at least 8 a side), kept
        where they fall inside the outline, plus the outline's corners and points along its edges."""
        from scipy.spatial import ConvexHull, Delaunay
        x0, z0 = xz.min(0); x1, z1 = xz.max(0)
        nx_ = max(8, int(np.ceil((x1 - x0) / (tcell / 4)))) + 1; nz_ = max(8, int(np.ceil((z1 - z0) / (tcell / 4)))) + 1
        SX, SZ = np.meshgrid(np.linspace(x0, x1, nx_), np.linspace(z0, z1, nz_))
        S_ = np.stack([SX.ravel(), SZ.ravel()], 1)
        try:
            hull = ConvexHull(xz)
            S_ = S_[Delaunay(xz[hull.vertices]).find_simplex(S_) >= 0]
            V = xz[hull.vertices]
            E = [V[k] + (V[(k + 1) % len(V)] - V[k]) * t for k in range(len(V)) for t in np.linspace(0, 1, 17)]
            S_ = np.concatenate([S_, np.array(E)])
        except Exception:                                # a degenerate outline (a line): its grid as it is
            pass
        gr = bil(A, S_[:, 0], S_[:, 1])
        return float(gr.min()), float(gr.max())

    puzzles, relics, cranes = g.children("Level/Puzzle"), g.children("Level/Relic"), g.children("Level/Cranes")
    gname = lambda it: it[1].m_GameObject.read().m_Name
    # Objects are named by id in the level and the base data; check that every id names exactly the object the base
    # data was read from (its path id in the pristine file), and that every pad is that crane's one DumpPad.
    mismatch = []
    for kind, items in (("puzzle", puzzles), ("relic", relics), ("crane", cranes)):
        names = [gname(it) for it in items]
        mismatch += [f"{kind} name {n!r} is used {names.count(n)} times" for n in sorted(set(names)) if names.count(n) > 1]
        for it in items:
            bo = base.objects.get(f"{kind}:{gname(it)}")
            if bo is None:
                mismatch.append(f"{kind} {gname(it)!r} is not in the base data")
            elif bo.get("path_id", it[0].path_id) != it[0].path_id:
                mismatch.append(f"{kind} {gname(it)!r} is object {it[0].path_id} in the game files but {bo['path_id']} in the base data")
            elif kind == "crane" and (bo.get("pad") or {}).get("path_id", None) not in (None, g.child(it, "DumpPad")[0].path_id):
                mismatch.append(f"crane {gname(it)!r}: its DumpPad is a different object than in the base data")
    known = {f"{k}:{gname(it)}" for k, items in (("puzzle", puzzles), ("relic", relics), ("crane", cranes)) for it in items}
    mismatch += [f"{o['id']} from the base data is not in the game files" for o in base.meta["objects"]
                 if o["kind"] in ("puzzle", "relic", "crane") and o["id"] not in known]
    if mismatch:
        fails.append("the editor's base data does not match these game files (" + "; ".join(mismatch[:4]) +
                     "). Re-export the base data (Settings, Base data, Re-export base data) and build again")
        return done(False)
    crane_unpl = [f"crane:{gname(it)}" in unpl for it in cranes]
    crane_boxes = []
    for ci, item in enumerate(cranes):
        if not crane_unpl[ci]:                           # a switched-off crane holds nothing up and is no obstacle
            crane_boxes += [(c, R, h, ci) for c, R, h in collider_boxes(item)]
    deact = []                                           # (GameObject path id, name) switched off in level2

    def switch_off(item, oid, what):
        go = item[1].m_GameObject
        deact.append((go.path_id, go.read().m_Name))
        obj_rows.append((oid, what))
        changed_spots.append((*g.world_pos(item[1])[[0, 2]], 6.0 if oid.startswith("crane:") else 3.0))

    def attach(w):
        """Body a point stands on or in: ("struct", b), ("crane", ci) or None."""
        best, bt = None, -P.BIG
        sel = np.flatnonzero((body >= 0) & (np.abs(pos0[:, 0] - w[0]) < 9) & (np.abs(pos0[:, 2] - w[2]) < 9))
        boxes = [(pos0[i], R0[i], half[i], ("struct", int(body[i])), 2.0 if in_struct[i] else 0.5, 2.5 if in_struct[i] else 1.5) for i in sel]
        boxes += [(c, R, h, ("crane", ci), 0.3, 1.5) for c, R, h, ci in crane_boxes]
        for c, R, h, tag, side, up in boxes:
            lo, hi = P.column(np.ascontiguousarray(R), float(h[0]), float(h[1]), float(h[2]), float(w[0] - c[0]), float(w[2] - c[2]), side)
            if lo > hi: continue
            dy = w[1] - c[1]
            if lo - 0.5 <= dy <= hi + up and c[1] + hi > bt:
                best, bt = tag, c[1] + hi
        return best

    def inside_building(b, x, z, margin=0.5):
        bo = base.objects[bodies[b]]; pl = place[bodies[b]]
        lx, lz = yaw_xz(x - pl.nx, z - pl.nz, -pl.yaw, (0.0, 0.0))
        return abs(lx) <= bo["hx"] + margin and abs(lz) <= bo["hz"] + margin

    crane_tf = []                                        # (old world, new world, Place)
    marks = []
    obj_rows = []                                        # id, how it was placed
    changed_spots = []                                   # (x, z, radius): old and new spots of objects that changed
    ground = lambda x, z: float(bil(H, x, z))
    crane_changed, add_specs, added_boxes = [], [], []

    def crane_source(item):
        """Root world position, exact yaw, DumpPad item, its world and local position, root and pad depth."""
        o, t = item
        w = g.world_pos(t); m_ = g.world_matrix(t)
        pad_item = g.child(item, "DumpPad")              # exactly one, else KeyError (never the first of several)
        pw = g.world_pos(pad_item[1]); lp = pad_item[1].m_LocalPosition
        return dict(w=w, yaw=float(np.degrees(np.arctan2(m_[0, 2], m_[2, 2]))), pad_item=pad_item, pad_w=pw,
                    pad_local=np.array([lp.x, lp.y, lp.z]), root_lift=w[1] - float(bil(H0, w[0], w[2])),
                    pad_lift=pw[1] - float(bil(H0, pw[0], pw[2])))

    def set_local_pos(item, local):
        o, t = item
        at = o.byte_start + g.POS_OFFSET
        old = struct.unpack_from("<3f", g.raw[SCENE], at)
        assert np.allclose(old, (t.m_LocalPosition.x, t.m_LocalPosition.y, t.m_LocalPosition.z), atol=1e-4), "DumpPad position offset mismatch"
        struct.pack_into("<3f", g.raw[SCENE], at, *map(float, local))

    def crane_price(oid, spec):
        """The level's unlock price for a crane as (power, ram), None if not set; a bad value is a failed check."""
        c = (spec or {}).get("cost") if isinstance(spec, dict) else None
        if c is None:
            return None
        try:
            import crane_cost
            return (crane_cost.check_value("_powerCost", c["power"]), crane_cost.check_value("_ramCost", c["ram"]))
        except (KeyError, TypeError, ValueError) as e:
            fails.append(f"crane {oid}: price is not valid ({e}); power 0 to 9999 and RAM 0 to 99, whole numbers")
            return None

    prices, want_price = {}, {}                          # shipped cranes given a new price; name -> price expected
    for ci, item in enumerate(cranes):
        oid = f"crane:{gname(item)}"; pl = place[oid]
        if crane_unpl[ci]:                               # left out: switched off with its pad (a child), stays where it is
            w = g.world_pos(item[1])
            crane_tf.append((w, w, pl)); crane_changed.append(gname(item))
            switch_off(item, oid, "left out (switched off with its pad)")
            continue
        price = crane_price(oid, objs.get(oid))
        if price is not None:
            prices[base.objects[oid]["scene_path"]] = price; want_price[gname(item)] = price
            if gname(item) not in crane_changed:
                crane_changed.append(gname(item))
            obj_rows.append((oid, f"price {price[0]} power, {price[1]} RAM"))
        cs_ = crane_source(item); w = cs_["w"]
        pad_spec = (objs.get(oid) or {}).get("pad")      # level schema: pad = DumpPad world x, z; absent = where it was
        pad_xz = (float(pad_spec["x"]), float(pad_spec["z"])) if pad_spec else (float(cs_["pad_w"][0]), float(cs_["pad_w"][2]))
        pad_moved = np.hypot(pad_xz[0] - cs_["pad_w"][0], pad_xz[1] - cs_["pad_w"][2]) > 1e-3
        ground_moved = max(abs(bil(H, w[0], w[2]) - bil(H0, w[0], w[2])), abs(bil(H, *pad_xz) - bil(H0, *pad_xz))) > 1e-4
        if not (pl.moved or pad_moved or ground_moved):
            crane_tf.append((w, w, pl)); marks.append(("Cranes", gname(item), w)); continue
        pc = crane_place.placement((pl.nx, pl.nz), cs_["yaw"] + pl.dyaw, pad_xz, ground, cs_["root_lift"], cs_["pad_lift"],
                                   as_shipped=not (pl.moved or pad_moved),
                                   shipped_dist=float(np.hypot(cs_["pad_w"][0] - w[0], cs_["pad_w"][2] - w[2])))
        g.set_world_pos(item, pc["root"])
        if abs(pl.dyaw) > 1e-6: turn(g, item, pl.dyaw)
        set_local_pos(cs_["pad_item"], pc["pad_local"])
        fails.extend(f"crane {gname(item)}: {m}" for m in pc["fails"]); warns.extend(f"crane {gname(item)}: {m}" for m in pc["warns"])
        crane_tf.append((w, pc["root"], pl)); crane_changed.append(gname(item))
        changed_spots += [(w[0], w[2], 6.0), (pc["root"][0], pc["root"][2], 6.0), (cs_["pad_w"][0], cs_["pad_w"][2], 2.0), (pad_xz[0], pad_xz[1], 2.0)]
        obj_rows.append((oid, "tower and pad placed" if pad_moved or pl.moved else "on the changed ground"))
        marks.append(("Cranes", gname(item), pc["root"]))

    # added cranes: clones of a source crane, written after the in-place edits (see below)
    taken = {gname(it) for it in cranes}
    for oid, spec in objs.items():
        if not (isinstance(spec, dict) and spec.get("added")):
            continue
        if C.unplaced(spec):                             # an added crane is removed from the level, not unplaced
            obj_rows.append((oid, "not added (marked unplaced)")); continue
        src_id = spec.get("source") or "crane:Machine_Crane"
        if src_id not in base.objects or base.objects[src_id]["kind"] != "crane":
            fails.append(f"added crane {oid}: unknown source crane {src_id!r}"); continue
        sid = str(spec.get("save_id") or "").lower()
        if len(sid) != 32 or any(c not in "0123456789abcdef" for c in sid):
            fails.append(f"added crane {oid}: the level has no valid save_id (32 hex digits); not added"); continue
        src_path = base.objects[src_id]["scene_path"]
        src_item = g.find(src_path); cs_ = crane_source(src_item)
        yaw = float(spec.get("yaw", cs_["yaw"])); rx, rz = float(spec["x"]), float(spec["z"])
        if spec.get("pad"):
            pad_xz = (float(spec["pad"]["x"]), float(spec["pad"]["z"]))
        else:                                            # the source's pad offset, turned with the new crane
            d_ = crane_place.crane_rules.yaw_rotate((cs_["pad_local"][0], cs_["pad_local"][2]), yaw)
            pad_xz = (rx + float(d_[0]), rz + float(d_[1]))
        name = next(f"Machine_Crane ({k})" for k in range(3, 1000) if f"Machine_Crane ({k})" not in taken)   # game-style name;
        taken.add(name)                                  # the editor's "name" is a display name only
        pc = crane_place.placement((rx, rz), yaw, pad_xz, ground, ADDED_ROOT_LIFT, ADDED_PAD_LIFT)
        fails.extend(f"crane {name}: {m}" for m in pc["fails"]); warns.extend(f"crane {name}: {m}" for m in pc["warns"])
        price = crane_price(oid, spec)
        if price is not None:
            want_price[name] = price
        add_specs.append(dict(id=oid, source=src_path, name=name, save_id=sid, root=pc["root"], quat=yaw_quat(yaw), pad_local=pc["pad_local"],
                              pad_world=pc["pad"], cost=price))
        Radd = rot_rows(yaw_quat(yaw - cs_["yaw"])[None])[0]
        added_boxes += [(pc["root"] + Radd @ (c - cs_["w"]), Radd @ R, h) for c, R, h in collider_boxes(src_item)]
        changed_spots += [(rx, rz, 6.0), (pad_xz[0], pad_xz[1], 2.0)]
        obj_rows.append((oid, f"added as {name}" + (f" ({spec['name']})" if spec.get("name") else ""))); marks.append(("Cranes", name, pc["root"]))
    crane_map = lambda ci, p: crane_tf[ci][1] + crane_tf[ci][2].R @ (np.asarray(p) - crane_tf[ci][0])

    def place_on_host(tag, w, pl):
        """New y for a point that stood on a body, or None if it is no longer over that body (or the body is unplaced)."""
        if tag[0] == "struct":
            b = tag[1]
            if unpl_b[b]:
                return None
            return float(body_tf(b, w)[1]) if inside_building(b, pl.nx, pl.nz) else None
        cw = crane_tf[tag[1]][1]
        return float(crane_map(tag[1], w)[1]) if np.hypot(pl.nx - cw[0], pl.nz - cw[2]) <= 6.0 else None

    def host_changed(tag):
        return (tag[0] == "struct" and (active[tag[1]] or unpl_b[tag[1]])) or (tag[0] == "crane" and crane_tf[tag[1]][2].moved)

    rh = np.array(PP["relic_half"], float)
    pz_boxes, rl_boxes = [], []
    seated_rows = []                                     # objects seated into the ground (stats "seated")
    pending_relics = []                                  # loose relics that may need pouring: (item, oid, w, pl)
    for kind, group in (("puzzle", puzzles), ("relic", relics)):
        for item in group:
            oid = f"{kind}:{gname(item)}"; pl = place[oid]
            w = g.world_pos(item[1])
            if oid in unpl:
                switch_off(item, oid, "left out (switched off)")
                continue
            tag = attach(w)
            if kind == "relic" and tag is None:
                pending_relics.append((item, oid, w, pl)); continue
            if tag is not None:
                y = place_on_host(tag, w, pl)
                how = f"on {tag[0]} {bodies[tag[1]] if tag[0] == 'struct' else gname(cranes[tag[1]])}"
                if y is None:                            # off its building: on the ground
                    how = "ground (left its building)"
                    if kind == "puzzle":
                        # seated by its visible model: the lowest point of its visible bounds goes down to the
                        # lowest ground under their footprint (the outline of their corners at the new place and
                        # yaw), so no part of its underside is above the ground: on a slope the downhill edge
                        # touches and the uphill side is set into the ground (the project owner's rule,
                        # 2026-12-14: embedded but mostly visible, never hanging; it replaces the mean ground of
                        # 2026-12-13). No deeper than SEAT_EMBED_MAX of its height (the editor's limit): there it
                        # stops, and the build warns. The lowest solid collider is not used: on the puzzle robots
                        # it is about 0.4 m above the bottom of the robot's body (measured on Puzzle_SimonSays).
                        vb, unread = visible_boxes(item)
                        if vb:
                            pts = np.concatenate([c + (SG8 * h) @ R.T for c, R, h in vb])
                            lowest = float(pts[:, 1].min())
                            q = (pts - w) @ pl.R.T + [pl.nx, 0.0, pl.nz]     # the bounds' corners at the new place
                            g_lo, g_hi = ground_range(H, q[:, [0, 2]])
                            ht = float(pts[:, 1].max()) - lowest
                            at_lim = g_hi - g_lo > SEAT_EMBED_MAX * ht
                            base_y = g_hi - SEAT_EMBED_MAX * ht if at_lim else g_lo
                            y = base_y + (w[1] - lowest)
                            d_ = g_hi - base_y
                            seated_rows.append(dict(id=oid, x=round(float(pl.nx), 2), z=round(float(pl.nz), 2), depth_m=round(d_, 3),
                                                    height_m=round(ht, 3), at_limit=bool(at_lim)))
                            if at_lim:
                                warns.append(seat_warning(oid, d_, ht, pl.nx, pl.nz))
                            how += ", seated by its visible model" + (f", {d_:.2f} m into the ground at its deepest" if d_ > 0.005 else "") \
                                + (" (the editor's limit)" if at_lim else "")
                            if unread:
                                how += f" ({len(unread)} part(s) without readable bounds not counted)"
                        else:                            # no visible bounds read: its lowest solid collider corner
                            bx = collider_boxes(item)
                            lowest = min((c + (SG8 * h) @ R.T)[:, 1].min() for c, R, h in bx) if bx else w[1]
                            y = float(bil(H, pl.nx, pl.nz)) + (w[1] - lowest)
                            how += ", seated by its colliders (visible model bounds not read)"
                    else:
                        y = float(bil(H, pl.nx, pl.nz)) + rh[1]
                changed = pl.moved or host_changed(tag)
            else:
                y = float(bil(H, pl.nx, pl.nz)) + (w[1] - float(bil(H0, w[0], w[2])))
                how = "ground"
                changed = pl.moved or abs(y - w[1]) > 1e-4
            new_w = np.array([pl.nx, y, pl.nz])
            if changed:
                g.set_world_pos(item, new_w)
                if abs(pl.dyaw) > 1e-6: turn(g, item, pl.dyaw)
                changed_spots += [(w[0], w[2], 3.0), (new_w[0], new_w[2], 3.0)]
                obj_rows.append((oid, how))
            else:
                new_w = w
            marks.append(("Puzzle" if kind == "puzzle" else "Relic", gname(item), new_w))
            if kind == "puzzle":
                bx = collider_boxes(item)
                if bx:
                    corners = np.concatenate([c + (SG8 * h) @ R.T for c, R, h in bx])
                    lo, hi = corners.min(0), corners.max(0)
                    pz_boxes.append((new_w + pl.R @ ((lo + hi) / 2 - w), pl.R, (hi - lo) / 2 + float(PP["poi_pad"])))
            else:
                rl_boxes.append((new_w, pl.R, rh))

    # safes: baked pieces, placed like objects
    pending_safes = []                                   # safe pieces that may need pouring: (piece, oid, pl)
    for s in np.flatnonzero(is_safe & ~safe_gone):
        oid = safe_ids[int(keys[s])]; pl = place[oid]
        tag = attach(pos0[s])
        if tag is not None:
            y = place_on_host(tag, pos0[s], pl)
            if y is not None:
                if pl.moved or host_changed(tag):
                    new_rot[s] = pl.q(rot0[s])
                    cx_, _, cz_ = SH.to_centre([[pl.nx, 0.0, pl.nz]], rot_rows(new_rot[s][None]), cl[s][None])[0]
                    new_pos[s] = [cx_, y, cz_]               # (pl.nx, pl.nz) is the pivot's place; y from the box centre
                    changed_spots += [(pos0[s, 0], pos0[s, 2], 0.8), (pl.nx, pl.nz, 0.8)]
                    obj_rows.append((oid, f"on {tag[0]}"))
                continue
        pending_safes.append((s, oid, pl))
    how_gone = "removed" if UNPLACED_PIECES == "remove" else f"parked {U.PARK_DEPTH:.0f} m down"
    for oid in sorted(unpl):
        if base.objects[oid]["kind"] in ("building", "safe"):
            obj_rows.append((oid, f"left out ({how_gone})"))

    if bp.changed:                                       # scrap where the base was and where it goes is re-poured
        RB = C.base_limits(base)["footprint_r"]
        changed_spots += [(float(basepos[0]), float(basepos[2]), RB), (float(basepos_new[0]), float(basepos_new[2]), RB)]

    lap("objects")
    # ---------------------------------------------------------------- what changed, on the 1 m grid
    N = C.N
    gx0, gz0 = base.x0, base.z0
    Xc, Zc = np.meshgrid(base.xc, base.zc)
    chg = np.abs(bil(H, Xc, Zc) - bil(H0, Xc, Zc)) > TERRAIN_TOL
    grid_changed = np.abs(pg - scrap0) > 1e-3
    chg |= grid_changed
    for b in np.flatnonzero(active):                     # old and new ground of placed buildings and their riders
        m = body == b
        for pp_, RR in ((pos0[m], R0[m]), (new_pos[m], rot_rows(new_rot[m]))):
            LO = np.full((N, N), P.BIG); HI = np.full((N, N), -P.BIG)
            P.rasterise_boxes(np.ascontiguousarray(pp_), np.ascontiguousarray(RR), np.ascontiguousarray(half[m]), gx0, gz0, 1.0, LO, HI, 0.5)
            chg |= HI > -P.BIG
    for x_, z_, r_ in changed_spots:
        chg |= np.hypot(Xc - x_, Zc - z_) <= r_
    um = gone | rider_of_unpl                            # where unplaced buildings and safes stood: scrap there is re-poured
    if um.any():
        LO = np.full((N, N), P.BIG); HI = np.full((N, N), -P.BIG)
        P.rasterise_boxes(np.ascontiguousarray(pos0[um]), np.ascontiguousarray(R0[um]), np.ascontiguousarray(half[um]), gx0, gz0, 1.0, LO, HI, 0.5)
        chg |= HI > -P.BIG
    from scipy.ndimage import binary_dilation
    rr = int(np.ceil(CHANGE_DILATE)); yy, xx = np.mgrid[-rr:rr + 1, -rr:rr + 1]
    chg_d = binary_dilation(chg, structure=(xx ** 2 + yy ** 2 <= CHANGE_DILATE ** 2)) if chg.any() else chg

    def cell_of(x, z):
        return (np.clip(np.floor(np.asarray(z) - gz0).astype(int), 0, N - 1), np.clip(np.floor(np.asarray(x) - gx0).astype(int), 0, N - 1))

    # a loose relic or safe stays where it is if it did not move and nothing around it changed
    pour_relics = [r for r in pending_relics if r[3].moved or chg_d[cell_of(r[2][0], r[2][2])]]
    for item, oid, w, pl in pending_relics:
        if not any(r[1] == oid for r in pour_relics):
            marks.append(("Relic", gname(item), w))
    pour_safes = [r for r in pending_safes if r[2].moved or chg_d[cell_of(pos0[r[0], 0], pos0[r[0], 2])]]

    # how many loose pieces the grid asks for (rounded). Fewer than the level has: the rest are left out of the build.
    # More: the difference is made by cloning shipped loose pieces (new pieces in the baked world, poured like any
    # other). Neither is a failure: the numbers go in the report.
    total = float(pg.sum())
    n_target = int(round(total))
    n_orig = n_all
    n_clone = max(0, n_target - n_avail)
    clone_src = np.zeros(0, int)
    if n_clone:
        # sources: loose shipped pieces (site 0, not part of a building or safe), sampled evenly so the mix of piece
        # kinds stays the shipped map's; the same level gives the same clones. They start where their source lies and
        # are always poured.
        site = np.concatenate([L.rec["z"] for L in bl.layers])
        pool = np.flatnonzero(budget_mask & ~gone & (lay == 0) & (site == 0))
        crng = np.random.default_rng([int(doc.get("terrain", {}).get("seed", 1) or 1), 11])
        clone_src = np.sort(crng.choice(pool, n_clone, replace=n_clone > len(pool)))
        next0 = int(bl.layers[0].next_key)
        if next0 + n_clone >= 2 ** 31:
            fails.append(f"{n_clone:,} added pieces would need piece keys beyond what the game files can hold; nothing was written")
            return done(False)
        clone_rec = np.concatenate([L.rec for L in bl.layers])[clone_src].copy()
        clone_rec["key"] = np.arange(n_clone, dtype=np.int64) + next0

        def grow(a, fill=None):
            if fill is None:
                return np.concatenate([a, a[clone_src]])
            return np.concatenate([a, np.full((n_clone,) + a.shape[1:], fill, a.dtype)])
        # a clone carries its source's record (tmpl, half_rec, piv0) and its source's box (cl, half, pos0), so its
        # pivot conversion at write-back is the source's
        pos0, rot0, half, R0, e0, bottom0, top0, g0 = (grow(a) for a in (pos0, rot0, half, R0, e0, bottom0, top0, g0))
        piv0, half_rec, tmpl, cl, true_box = (grow(a) for a in (piv0, half_rec, tmpl, cl, true_box))
        new_pos, new_rot, u_old = grow(new_pos), grow(new_rot), grow(u_old)
        lay, idx, keys = grow(lay, 0), grow(idx, -1), np.concatenate([keys, clone_rec["key"].astype(keys.dtype)])
        struct_body, sup, sup_geo, body = grow(struct_body, -1), grow(sup, -1), grow(sup_geo, -1), grow(body, -1)
        budget_mask = grow(budget_mask, True)
        (in_struct, is_safe, riders, safe_gone, struct_gone, rider_of_unpl, rider_bare, rider_gone, freed, gone,
         act_piece, demote, travel) = (grow(a, False) for a in (in_struct, is_safe, riders, safe_gone, struct_gone, rider_of_unpl,
                                                                rider_bare, rider_gone, freed, gone, act_piece, demote, travel))
        n_all = n_orig + n_clone
        log(f"adding {n_clone:,} pieces (clones of shipped loose pieces)")
    is_clone = np.arange(n_all) >= n_orig

    # scrap that stays: loose pieces (and riders of untouched buildings) away from every change, and whose support
    # chain stays too (on the geometry boxes, sup_geo: the boxes the support check after the build uses)
    pour_m = np.zeros(n_all, bool)
    jc, ic = cell_of(pos0[:, 0], pos0[:, 2])             # centre cell: is the piece in the changed area (geometry)
    jj, ii = cell_of(piv0[:, 0], piv0[:, 2])             # pivot cell: which cell counts the piece (as scrap.f32)
    # poured if either cell is in the changed area: a kept piece then lies outside it by its box and is not counted
    # in a changed cell, whatever its offset (the same cells with the identity table)
    pour_m[budget_mask & ~riders] = (chg_d[jc, ic] | chg_d[jj, ii])[budget_mask & ~riders]
    pour_m |= demote | is_clone
    pour_m &= ~gone
    moved_support = act_piece | pour_m | gone
    for _ in range(200):
        add = budget_mask & ~pour_m & ~travel & ~gone & (sup_geo >= 0) & moved_support[np.maximum(sup_geo, 0)]
        if not add.any(): break
        pour_m |= add; moved_support |= add
    kept = budget_mask & ~pour_m & ~travel & ~gone

    # target counts per cell, as integers with the grid's total
    Tn = np.zeros((N, N), np.int64)
    Tn[~grid_changed] = np.round(scrap0[~grid_changed]).astype(np.int64)
    v = pg[grid_changed]; fl = np.floor(v).astype(np.int64); fr = v - fl
    k = n_target - int(Tn.sum()) - int(fl.sum())
    if k > 0:
        add = np.argsort(-fr, kind="stable")[:k]; fl[add] += 1
        k -= len(add)
        while k > 0:                                     # (only if fractions ran out) largest cells take the rest
            add = np.argsort(-v, kind="stable")[:k]; fl[add] += 1; k -= len(add)
    elif k < 0:
        cand_ = np.flatnonzero(fl > 0); take = cand_[np.argsort(fr[cand_], kind="stable")][:-k]; fl[take] -= 1
    Tn[grid_changed] = fl
    assert Tn.sum() == n_target and (Tn >= 0).all()
    Kc = np.zeros((N, N), np.int64)
    np.add.at(Kc, (jj[kept], ii[kept]), 1)
    tpiv = SH.to_pivot(new_pos[travel], rot_rows(new_rot[travel]), cl[travel])
    tj, ti = cell_of(tpiv[:, 0], tpiv[:, 2])
    np.add.at(Kc, (tj, ti), 1)
    cnt = (Tn - Kc).ravel()
    deficit = int(-cnt[cnt < 0].sum())
    over = 0                                             # kept and travelling scrap the grid has no room for anywhere
    if deficit:                                          # travelling riders landed where the grid has less scrap
        cells_xy = np.stack(np.unravel_index(np.arange(N * N), (N, N)), 1).astype(float)
        for c_ in np.flatnonzero(cnt < 0):
            need = -cnt[c_]; cnt[c_] = 0; kq = 16
            while need > 0:
                posc = np.flatnonzero(cnt > 0)
                if not len(posc):
                    over += int(need); break
                _, nn = cKDTree(cells_xy[posc]).query(cells_xy[c_], k=min(kq, len(posc)))
                for q_ in np.atleast_1d(posc[nn]):
                    t_ = min(need, cnt[q_]); cnt[q_] -= t_; need -= t_
                    if need == 0: break
                kq *= 4
    Q = np.flatnonzero(pour_m)
    Kk = np.zeros((N, N), np.int64)                      # kept pieces per cell (for the grid match below)
    np.add.at(Kk, (jj[kept], ii[kept]), 1)
    grid_target = cnt.reshape(N, N) + Kk                 # what the grid asks of the pieces it places (not the riders
                                                         # travelling on a building: where they land is the building's)
    assert cnt.sum() <= len(Q), f"pour slots {cnt.sum()} > pieces to pour {len(Q)}"

    # assign: own cell first, then recursive bisection for the rest; pieces with no slot left are left out
    cq = jj[Q] * N + ii[Q]
    o_ = np.argsort(cq, kind="stable"); cs = cq[o_]
    first = np.r_[0, np.flatnonzero(np.diff(cs)) + 1]
    rank = np.arange(len(cs)) - np.repeat(first, np.diff(np.r_[first, len(cs)]))
    ident = np.zeros(len(Q), bool); ident[o_] = rank < cnt[cs]
    pieces_mode, pieces_seed = C.pour_pieces(doc)
    prng = np.random.default_rng([pieces_seed, 13]) if pieces_mode == "mix" else rng
    if pieces_mode == "mix":                             # no piece keeps its own cell: every slot draws evenly
        ident[:] = False
    rem = cnt.copy(); np.subtract.at(rem, cq[ident], 1)
    left_out = np.zeros(n_all, bool)                     # loose scrap the grid does not ask for: removed from the build
    excess = int((~ident).sum() - rem.sum())
    if excess > 0:                                       # any of them, evenly: the grid decides where scrap is, not this
        cand_ = np.flatnonzero(~ident)                   # (added pieces first: never add a piece and leave one out)
        cl_ = cand_[is_clone[Q[cand_]]]; orig_ = cand_[~is_clone[Q[cand_]]]
        drop_q = np.r_[cl_[:excess], prng.choice(orig_, max(0, excess - len(cl_)), replace=False)].astype(int)
        left_out[Q[drop_q]] = True
        keep_q = np.ones(len(Q), bool); keep_q[drop_q] = False
        Q, ident, cq = Q[keep_q], ident[keep_q], cq[keep_q]
    # targets are where each piece's pivot should land (its own place, or a slot in a cell); the pour places box
    # centres, so each target is shifted by the piece's own R c_local (it is poured with rot0)
    tgt = piv0[Q][:, [0, 2]].copy()
    rest = np.flatnonzero(~ident)
    if len(rest):
        slots = np.repeat(np.arange(N * N), rem)
        sxz = np.stack([gx0 + slots % N + 0.5, gz0 + slots // N + 0.5], 1)
        perm = match_bisect(piv0[Q[rest]][:, [0, 2]], sxz) if pieces_mode == "local" else prng.permutation(len(rest))
        tgt[rest] = sxz[perm] + rng.uniform(-0.45, 0.45, (len(rest), 2))
    tgt = SH.to_centre(np.stack([tgt[:, 0], np.zeros(len(Q)), tgt[:, 1]], 1), R0[Q], cl[Q])[:, [0, 2]]
    if TRACE is not None:
        TRACE.clear()
        TRACE.update(piv0=piv0.copy(), pos0=pos0.copy(), cl=cl.copy(), true_box=true_box.copy(), tmpl=tmpl.copy(),
                     kept=kept.copy(), travel=travel.copy(), Q=Q.copy(), cq=cq.copy(), ident=ident.copy(), tgt=tgt.copy(),
                     chg_d=chg_d.copy(), Kc=Kc.copy(), Kk=Kk.copy(), Tn=Tn.copy(), cell_piv=(jj.copy(), ii.copy()),
                     cell_centre=(jc.copy(), ic.copy()), is_clone=is_clone.copy(), budget_mask=budget_mask.copy(),
                     riders=riders.copy(), sup=sup.copy(), sup_geo=sup_geo.copy(), act_piece=act_piece.copy(), gone=gone.copy(),
                     demote=demote.copy())
    stats["scrap"] = {"pieces": pieces_mode, "pieces_seed": pieces_seed if pieces_mode == "mix" else None, "loose_pieces": n_budget, "kept_in_place": int(kept.sum()), "riders_travelling": int(travel.sum()),
                      "poured": int(len(Q)), "poured_in_own_cell": int(ident.sum()), "poured_matched_to_new_cells": int(len(rest)),
                      "rider_deficit_moved_to_nearby_cells": deficit, "changed_area_m2": int(chg_d.sum()),
                      "mode": "partial (unchanged regions kept)" if kept.any() else "full re-pour",
                      "grid_total": n_target, "available": n_avail,
                      "placed": int(kept.sum() + travel.sum() + len(Q)), "left_out": int(left_out.sum()),
                      "beyond_grid": over, "riders_removed_with_buildings": int((rider_gone & budget_mask).sum()),
                      "shipped_loose": n_budget, "added": int((is_clone & ~left_out).sum())}
    in_level = stats["scrap"]["placed"]
    stats["scrap"]["in_level"] = in_level
    stats["scrap"]["difference_from_shipped"] = in_level - n_budget
    if in_level > n_budget:
        warns.append(f"{in_level:,} loose scrap pieces, {in_level - n_budget:,} more than the game's {n_budget:,}: more than the game "
                     f"was made with; how it plays and runs is for the level maker to find out. Big heaps slow the game while they "
                     f"are being disturbed, more so on slower computers.")
    stats["level_contents"] = ECO.level_contents(doc, base, stats["scrap"]["placed"])
    # what leaves the build: left-out scrap always removed; unplaced buildings and safes removed or parked
    removed = left_out | (gone if UNPLACED_PIECES == "remove" else np.zeros(n_all, bool))
    parked = gone if UNPLACED_PIECES == "park" else np.zeros(n_all, bool)
    present = ~removed & ~parked
    sink_all = C.sink_all_cliffs(doc)

    any_change = (terrain_changed or active.any() or bool(obj_rows) or len(Q) or pour_relics or pour_safes or add_specs
                  or removed.any() or parked.any() or bool(deact) or sink_all or bp.changed)
    if not any_change:
        lap("scrap_matching")
        out_dir.mkdir(parents=True, exist_ok=True)
        g.write(str(out_dir))
        same = {n: file_sha(out_dir / n) == file_sha(src / n) for n in (SCENE, ASSETS)}
        stats["unchanged"] = True; stats["identical_to_pristine"] = same
        if indexed:
            stats["indexed"]["compare"] = "ok" if same[ASSETS] else [f"{ASSETS} differs from the original"]
        if not all(same.values()):
            fails.append("unchanged level, but the written files differ from the pristine ones")
        lap("writing_files")
        log("level is unchanged: files are copies of the pristine ones")
        stats["base"] = base_report(bp, base, basepos, start0, H, H0, bil, None, [], {}, fails, warns)
        (out_dir / "level_used.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
        return done(True)
    stats["unchanged"] = False

    lap("scrap_matching")
    # ---------------------------------------------------------------- pour surfaces and the pour
    cell = float(PP["cell"])
    gn = int(round(core.size / cell))
    T = np.full((gn, gn), -P.BIG)
    for a in (0, 0.5, 1):
        for b_ in (0, 0.5, 1):
            sx, sz = np.meshgrid(ox + (np.arange(gn) + a) * cell, oz + (np.arange(gn) + b_) * cell)
            T = np.maximum(T, bil(H, sx, sz))
    OLO = np.full((gn, gn), P.BIG); OHI = np.full((gn, gn), -P.BIG); TS = np.full((gn, gn), -P.BIG)
    fold = float(PP["obstacle_fold"])

    def add_obstacles(Cc, R, Hh):
        LO = np.full((gn, gn), P.BIG); HI = np.full((gn, gn), -P.BIG)
        P.rasterise_boxes(np.ascontiguousarray(Cc), np.ascontiguousarray(R), np.ascontiguousarray(Hh), ox, oz, cell, LO, HI, cell / 2)
        hit = HI > -P.BIG
        solid = hit & (LO <= T + fold)
        T[solid] = np.maximum(T[solid], HI[solid]); TS[solid] = np.maximum(TS[solid], HI[solid])
        sus = hit & ~solid
        OLO[sus] = np.minimum(OLO[sus], LO[sus]); OHI[sus] = np.maximum(OHI[sus], HI[sus])
    rigid_now = (body >= 0) & ~demote & ~gone
    pour_safe_idx = np.array([s for s, _, _ in pour_safes], int)
    kept_safes = is_safe & ~safe_gone; kept_safes[pour_safe_idx] = False
    R_new = rot_rows(new_rot)
    ob = [(new_pos[rigid_now], R_new[rigid_now], half[rigid_now])]
    ob.append((new_pos[kept_safes], R_new[kept_safes], half[kept_safes]))
    cbx = [(crane_map(ci, c), crane_tf[ci][2].R @ R, h) for c, R, h, ci in crane_boxes] + added_boxes
    base_boxes0 = base_structure_boxes(g)                # where the game ships them
    base_boxes = [(c + bdelta, R, h) for c, R, h in base_boxes0] if bp.changed else base_boxes0
    stats["base_structure_obstacles"] = len(base_boxes)
    for grp in (cbx, pz_boxes, rl_boxes, base_boxes):
        if grp:
            ob.append((np.array([c for c, _, _ in grp]), np.array([R for _, R, _ in grp]), np.array([h for _, _, h in grp])))
    for Cc, R, Hh in ob:
        if len(Cc): add_obstacles(Cc, R, Hh)
    OLO[OHI <= -P.BIG] = P.BIG
    ob_C, ob_R, ob_H = (np.concatenate([o[k] for o in ob]) for k in range(3))
    S_kept = np.full((gn, gn), -P.BIG)                   # kept scrap is part of the scrap surface
    km = np.flatnonzero(kept)
    if len(km):
        LOk = np.full((gn, gn), P.BIG)
        P.rasterise_boxes(np.ascontiguousarray(pos0[km]), np.ascontiguousarray(R0[km]), np.ascontiguousarray(half[km]), ox, oz, cell, LOk, S_kept, 0.0)
    sx, sz = np.meshgrid(ox + (np.arange(gn) + 0.5) * cell, oz + (np.arange(gn) + 0.5) * cell)
    Gc = bil(H, sx, sz)                                  # the ground at the pour cells' centres: S starts from it
    S = np.maximum(Gc, S_kept)

    # pour list: scrap, then loose relics and safes forced to their own spot
    K = int(PP["candidates"]); n_q = len(Q)
    jit = np.clip(rng.normal(0, float(PP["jitter"]), (n_q, 2)), -2 * float(PP["jitter"]), 2 * float(PP["jitter"]))
    kk = np.arange(1, K); rad = float(PP["candidate_radius"]) * np.sqrt(kk / max(K - 1, 1))
    th = kk * 2.39996323 + rng.uniform(0, 2 * np.pi, (n_q, 1))
    cand_q = np.concatenate([jit[:, None, :], jit[:, None, :] + np.stack([rad * np.cos(th), rad * np.sin(th)], -1)], 1)
    nr, ns = len(pour_relics), len(pour_safes)
    f_R = [pl.R for _, _, _, pl in pour_relics] + [rot_rows(pl.q(rot0[s])[None])[0] for s, _, pl in pour_safes]
    f_H = [rh] * nr + [half[s] for s, _, _ in pour_safes]
    f_T = [(pl.nx, pl.nz) for _, _, _, pl in pour_relics] + [  # a safe's (pl.nx, pl.nz) is its pivot's place
        tuple(SH.to_centre([[pl.nx, 0.0, pl.nz]], Rs[None], cl[s][None])[0, [0, 2]]) for (s, _, pl), Rs in zip(pour_safes, f_R[nr:])]
    f_key = [w[1] - rh[1] - float(bil(H0, w[0], w[2])) for _, _, w, _ in pour_relics] + [float(bottom0[s] - g0[s]) for s, _, _ in pour_safes]
    nf = nr + ns
    allR = np.concatenate([R0[Q], np.array(f_R).reshape(nf, 3, 3)])
    allH = np.concatenate([half[Q], np.array(f_H).reshape(nf, 3)])
    allT = np.concatenate([tgt, np.array(f_T).reshape(nf, 2)])
    allC = np.concatenate([cand_q, np.zeros((nf, K, 2))])
    allN = np.concatenate([np.full(n_q, K), np.ones(nf, int)]).astype(np.int64)
    allNest = np.concatenate([np.full(n_q, float(PP["nest"])), np.zeros(nf)])
    allThick = np.concatenate([np.full(n_q, float(PP["thickness"])), np.ones(nf)])
    allQuant = np.concatenate([np.full(n_q, float(PP["support_quantile"])), np.ones(nf)])
    allSeat = np.concatenate([np.zeros(n_q, np.uint8), np.ones(nf, np.uint8)])     # relics and safes are seated
    keep_r = float(PP["keepout_radius"])
    allKeep = np.hypot(allT[:, 0] - pivot[0], allT[:, 1] - pivot[1]) < keep_r + 1.0
    allKey = np.concatenate([bottom0[Q] - g0[Q], np.array(f_key, float)])
    order = np.argsort(allKey, kind="stable")
    region = np.zeros((int(core.size), int(core.size)), bool)
    rj = np.clip((allT[:, 1] - oz).astype(int), 0, region.shape[0] - 1); ri = np.clip((allT[:, 0] - ox).astype(int), 0, region.shape[1] - 1)
    region[rj, ri] = True
    mr = int(np.ceil(PP["region_margin"])); yy, xx = np.mgrid[-mr:mr + 1, -mr:mr + 1]
    region = binary_dilation(region, structure=(xx ** 2 + yy ** 2 <= PP["region_margin"] ** 2)) if region.any() else region
    n_tot = len(order)
    placed = np.zeros((n_tot, 3)); chosen = np.zeros(n_tot, np.int64); single = np.zeros(n_tot, bool)
    seat_depth = np.zeros(n_tot); seat_lim = np.zeros(n_tot, np.int64)
    t_pour = 0.0
    if n_tot:
        ox_, oy_, oz_ = np.zeros(n_tot), np.zeros(n_tot), np.zeros(n_tot); ok_ = np.zeros(n_tot, np.int64)
        od_, ol_ = np.zeros(n_tot), np.zeros(n_tot, np.int64)
        check()
        t0 = time.time()
        log(f"pouring {n_q:,} pieces, {nr} relics, {ns} safes")
        P.pour(np.ascontiguousarray(allR[order]), np.ascontiguousarray(allH[order]), allT[order, 0].copy(), allT[order, 1].copy(),
               np.ascontiguousarray(allC[order]), allN[order], allNest[order], allThick[order], allQuant[order], allKeep[order],
               allSeat[order], SINK_MAX, np.ascontiguousarray(H), ox, oz, tcell, Gc, TS, S, OLO, OHI,
               ox, oz, cell, float(pivot[0]), float(pivot[1]), keep_r, float(PP["slope_penalty"]), float(PP["max_climb"]), region.astype(np.uint8),
               ox_, oy_, oz_, ok_, od_, ol_)
        t_pour = time.time() - t0
        check()
        placed[order] = np.stack([ox_, oy_, oz_], 1); chosen[order] = ok_; seat_depth[order] = od_; seat_lim[order] = ol_
        stats["pour_corrections"] = settle_corrections(placed, allR, allH, chosen, order, H, ox, oz, tcell, ob_C, ob_R, ob_H, float(core.size),
                                                       seated=allSeat.astype(bool))
        # single loose pieces on bare ground sink until no air is under them, within the editor's limit (above)
        cand_s = np.zeros(n_tot, bool); cand_s[:n_q] = True
        others = list(ob) + [(placed, allR, allH)] + ([(pos0[km], R0[km], half[km])] if len(km) else []) \
            + ([(new_pos[travel], rot_rows(new_rot[travel]), half[travel])] if travel.any() else [])
        single = single_pieces(placed, allR, allH, cand_s, others, lambda x, z: bil(H, x, z))
        s_depth, s_air, s_cap = sink_single(placed, allR, allH, single, np.ascontiguousarray(H), ox, oz, tcell)
        if TRACE is not None:
            TRACE["single_q"] = single[:n_q].copy()
        stats["single_pieces"] = {"sunk": int(single.sum()), "at_limit": int((single & s_cap).sum()),
                                  "depth_m_p50_max": [round(float(np.median(s_depth[single])), 3), round(float(s_depth[single].max()), 3)] if single.any() else [0, 0],
                                  "air_left_m_max": round(float(s_air[single].max()), 3) if single.any() else 0.0}
    new_pos[Q] = placed[:n_q]; new_rot[Q] = rot0[Q]
    seat_notes = {}                                      # oid: the seat warnings of where the pour put it (restate)
    def seated(oid, k_):
        """The object row for a relic or safe placed by the pour, and its entry in stats["seated"]."""
        p_, R_, h_ = placed[k_], allR[k_], allH[k_]
        ht = 2.0 * float(np.abs(R_[1]) @ h_)
        d_, at_lim = float(seat_depth[k_]), bool(seat_lim[k_])
        seated_rows.append(dict(id=oid, x=round(float(p_[0]), 2), z=round(float(p_[2]), 2), depth_m=round(d_, 3),
                                height_m=round(ht, 3), at_limit=at_lim))
        if at_lim:
            warns.append(seat_warning(oid, d_, ht, p_[0], p_[2])); seat_notes.setdefault(oid, []).append(warns[-1])
        pts_ = p_ + (CHECK_PTS * h_) @ R_.T               # any part, its sides too, deeper than the limit (steep ground
        d_all = float((bil(H, pts_[:, 0], pts_[:, 2]) - pts_[:, 1]).max())     # beside it): named as well
        if d_all > SINK_MAX * ht + 0.02:
            warns.append(seat_deep_warning(oid, d_all, ht, p_[0], p_[2])); seat_notes.setdefault(oid, []).append(warns[-1])
        if d_ <= 0.005:
            return "poured with the scrap, on the ground or on scrap"
        return f"poured with the scrap, seated {d_:.2f} m into the ground at its deepest" + (" (the editor's limit)" if at_lim else "")
    for k_, (item, oid, w, pl) in enumerate(pour_relics):            # written where the settle leaves them (below)
        p = placed[n_q + k_]
        if abs(pl.dyaw) > 1e-6: turn(g, item, pl.dyaw)
        marks.append(("Relic", gname(item), p)); obj_rows.append((oid, seated(oid, n_q + k_)))
    for k_, (s, oid, pl) in enumerate(pour_safes):
        new_pos[s] = placed[n_q + nr + k_]; new_rot[s] = pl.q(rot0[s]); obj_rows.append((oid, seated(oid, n_q + nr + k_)))
    stats["pour"] = {"seconds": round(t_pour, 2), "escaped": int((chosen >= 100).sum()), "fallback": int((chosen == -1).sum()),
                     "no_free_spot_rest_on_obstacle_top": int((chosen == -2).sum()), "relics_poured": nr, "safes_poured": ns}
    spawn_ = base.meta.get("spawn") or {}

    def near_spawn_of(P_):                               # poured scrap pieces within SPAWN_CLEAR_M of the player's start
        return int((np.hypot(P_[:, 0] - spawn_.get("x", 0.0) - bp.dx, P_[:, 2] - spawn_.get("z", 0.0) - bp.dz) < SPAWN_CLEAR_M).sum()) \
            if len(P_) and spawn_ else 0
    stats["pour"]["near_spawn"] = near_spawn_of(placed[:n_q])     # (again below, where they came to rest)
    stats["objects"] = {"changed": len(obj_rows), "rows": [{"id": a, "placed": b} for a, b in obj_rows]}

    def restate(oid, text):
        """An object the physics or the settle moved after the pour: its row says so, and the seat row and warnings of
        where the pour put it are dropped, as they no longer describe it."""
        for w_ in seat_notes.pop(oid, []):
            if w_ in warns:
                warns.remove(w_)
        seated_rows[:] = [x for x in seated_rows if x["id"] != oid]
        for x in stats["objects"]["rows"]:
            if x["id"] == oid:
                x["placed"] = text

    if parked.any():                                     # unplaced buildings and safes kept, out of sight below the map
        new_pos[parked] = pos0[parked] - np.array([0.0, U.PARK_DEPTH, 0.0]); new_rot[parked] = rot0[parked]

    lap("scrap_pour")
    # ---------------------------------------------------------------- deco, probes, god rays, cliffs
    draped = 0
    stay = [g.children("Level/Deco"), g.children("LevelRendering/Lighting/Raymarch Probe Manager"),
            [c for c in g.children("LevelRendering/Lighting") if gname(c).startswith("God Ray Zone")]]
    for grp in stay:
        for item in grp:
            w = g.world_pos(item[1])
            if not (xs[0] <= w[0] <= xs[-1] and zs[0] <= w[2] <= zs[-1]): continue
            delta = float(bil(H, w[0], w[2]) - bil(H0, w[0], w[2]))
            if abs(delta) > 0.05:
                g.set_world_pos(item, w + np.array([0, delta, 0])); draped += 1
    cliffs = {"kept": 0, "moved_with_ground": 0, "removed": 0}
    cliff_remove = []                                     # (Transform path id, name) of cliffs taken out of level2
    try:                                                  # removal needs level2 laid out as cliffdel expects
        _, sf_c = CD.load(g.raw[SCENE])
        CD.cliff_root(sf_c); CD.object_table(bytes(g.raw[SCENE]), sf_c)
        can_remove = True
        del sf_c
    except Exception as e:                                # noqa: BLE001 (then such cliffs are sunk, as before)
        can_remove = False
        warns.append(f"cliffs cannot be removed from these game files ({type(e).__name__}: {e}); "
                     "cliffs the level gets rid of are sunk 150 m out of sight instead")
    cliff_rows = []                                       # per cliff: name, where it is (its spline), what was done
    cliff_meshes = []                                     # (world vertices, triangles) of cliffs that stay, for the settle
    try:
        import cliffs as CL                               # editor/cliffs.py: the spline is the cliff's real place
        cliff_at = {}
        for nm, _, w_, _ in CL.read(g):
            cliff_at.setdefault(nm, []).append(w_)
        cliff_at = {nm: np.concatenate(ws) for nm, ws in cliff_at.items()}
    except Exception as e:                                # noqa: BLE001 (stats only; the build does not depend on it)
        cliff_at = {}
        warns.append(f"cliff outlines could not be read for the build report ({type(e).__name__}: {e})")
    from scipy.ndimage import maximum_filter, minimum_filter
    nw_ = 2 * int(np.ceil(5.0 / tcell)) + 1              # ground change within 5 m of a cliff vertex
    dH_hi, dH_lo = maximum_filter(dH, size=nw_), minimum_filter(dH, size=nw_)
    for item in g.children("Cliff Curves"):
        o, t = item
        mtx = g.world_matrix(t)
        try:
            from UnityPy.helpers.MeshHelper import MeshHandler
            mf = next(c.component for c in t.m_GameObject.read().m_Component if c.component.type.name == "MeshFilter")
            mh = MeshHandler(mf.read().m_Mesh.read()); mh.process()
            vw = np.asarray(mh.m_Vertices, float).reshape(-1, 3) @ mtx[:3, :3].T + mtx[:3, 3]
            tw = np.concatenate([np.asarray(sub, np.int64).reshape(-1, 3) for sub in mh.get_triangles()])
        except Exception:                                # no mesh data: judge by its position, 40 m around
            tw = None
            c0 = g.world_pos(t); gx_, gz_ = np.meshgrid(np.linspace(-40, 40, 17), np.linspace(-40, 40, 17))
            vw = np.stack([c0[0] + gx_.ravel(), np.zeros(gx_.size), c0[2] + gz_.ravel()], 1)
        vi = np.clip(np.round((vw[:, 0] - ox) / tcell).astype(int), 0, res - 1); vj = np.clip(np.round((vw[:, 2] - oz) / tcell).astype(int), 0, res - 1)
        hi_, lo_ = dH_hi[vj, vi], dH_lo[vj, vi]
        c0_, cn_ = g.world_pos(t), gname(item)
        if sink_all:                                     # the level asks for every cliff to go (a blank map)
            act_, dy_ = "removed", 0.0
        elif max(hi_.max(), -lo_.min()) <= CLIFF_KEEP:
            cliffs["kept"] += 1; act_, dy_ = "kept", 0.0
        elif hi_.max() - lo_.min() <= 2 * CLIFF_KEEP:
            dy_ = float(np.median((hi_ + lo_) / 2))
            g.set_world_pos(item, g.world_pos(t) + np.array([0, dy_, 0])); cliffs["moved_with_ground"] += 1; act_ = "moved_with_ground"
        else:                                            # the ground changed under it: it goes
            act_, dy_ = "removed", 0.0
        if act_ == "removed":
            if can_remove:
                cliff_remove.append((o.path_id, cn_)); cliffs["removed"] += 1
            else:
                g.set_world_pos(item, g.world_pos(t) + np.array([0, -150.0, 0])); act_, dy_ = "sunk", -150.0
                cliffs["sunk"] = cliffs.get("sunk", 0) + 1
        if act_ in ("kept", "moved_with_ground") and tw is not None:
            cliff_meshes.append((vw + np.array([0.0, dy_, 0.0]), tw))
        sp_ = cliff_at.get(cn_)
        cliff_rows.append({"name": cn_, "action": act_, "dy": round(dy_, 3),
                           "centre": [round(float(sp_[:, 0].mean()), 2), round(float(sp_[:, 2].mean()), 2)] if sp_ is not None else None,
                           "judged_at": [round(float(np.median(vw[:, 0])), 2), round(float(np.median(vw[:, 2])), 2)],
                           "ground_change": [round(float(lo_.min()), 3), round(float(hi_.max()), 3)]})
    stats["stay_put"] = {"draped": draped, "cliffs": cliffs}
    stats["cliffs"] = cliff_rows

    lap("the_rest")
    # ---------------------------------------------------------------- settle: nothing the build moved may hang
    # Every piece the build placed or moved (poured, riders, safes, added pieces) comes to rest by its visual mesh
    # (tools/meshes.py): first as a rigid body (tools/physics.py, level setting "physics"), then lowered onto what is
    # under it (tools/settle.py). The pour works on boxes and a 0.25 m grid, and riders and objects keep heights from
    # their old place. Buildings' own pieces, cranes, puzzle terminals, the base and cliffs that stay hold them up; a
    # relic only keeps them out in the physics (rest_boxes). new_pos holds box centres (tools/shapes.py); the physics
    # and the settle work on pivots.
    t_settle = time.time()
    R_new = rot_rows(new_rot)
    piv_new = SH.to_pivot(new_pos, R_new, cl)
    moved_now = (np.abs(new_pos - pos0).max(1) > 1e-6) | (np.abs(new_rot - rot0).max(1) > 1e-7) | is_clone
    movable = present & ~in_struct & moved_now
    # The physics takes the moved pieces whose middle is in the painted physics area (the Physics brush), or every
    # moved piece when nothing is painted; the others are only lowered onto what is under them, as with physics off.
    in_area = movable
    if parea is not None:
        ci, cj = np.floor(new_pos[:, 0] - gx0).astype(np.int64), np.floor(new_pos[:, 2] - gz0).astype(np.int64)
        on_grid = (ci >= 0) & (ci < N) & (cj >= 0) & (cj < N)
        in_area = movable & on_grid & parea[np.clip(cj, 0, N - 1), np.clip(ci, 0, N - 1)]
        stats["physics_area"] = {"painted_m2": int(parea.sum()), "moved_pieces": int(movable.sum()),
                                 "moved_pieces_in_area": int(in_area.sum())}
    if progress is not None:                             # the Build window plans the physics and settle for these
        try:
            progress("moved", int(movable.sum()), int(in_area.sum()) if physics else 0)
        except Exception:                                # noqa: BLE001 (a display never stops the build)
            pass
    items = np.flatnonzero(present)
    at_item = np.full(n_all, -1); at_item[items] = np.arange(len(items))
    st_ = {"moved_pieces": int(movable.sum()), "lowered": 0, "max_drop_m": 0.0, "hanging_after": 0, "hanging_groups_after": 0}
    if not settle:                                       # build(settle=False): the pour as it is (tests of the pour)
        st_["skipped"] = True
    mesh_gap = np.full(n_all, np.nan); mesh_below = np.full(n_all, np.nan)    # per moved piece, by its mesh (checks below)
    settle_drop = np.zeros(n_all)                                              # how far the settle lowered each piece
    pos_poured, rot_poured = new_pos.copy(), new_rot.copy()                    # where the pour put them (checks below)
    mesh_ = None
    if settle and movable.any():
        try:                                             # the visual meshes (tools/meshes.py)
            MSH = MS.Meshes(g, tmpl)
            sc0, mi0, mesh_ = MSH.scale(tmpl, half_rec), MSH.index(tmpl), MSH.meshes(g)
        except Exception as e:                           # noqa: BLE001 (definitions it cannot read: no settle)
            warns.append(f"settle: the pieces' meshes cannot be read ({type(e).__name__}: {e}), so the moved pieces stay "
                         f"where the pour put them")
    if mesh_ is not None:
        hold_boxes, relic_boxes = rest_boxes(cbx, pz_boxes, base_boxes, float(PP["poi_pad"]), rl_boxes
                                             + [(placed[n_q + k_], pl.R, rh) for k_, (_, _, _, pl) in enumerate(pour_relics)])
        mv = at_item[np.flatnonzero(movable)]
        mvp = at_item[np.flatnonzero(in_area)]          # those the physics takes (the painted area's, or all)
        phys = None
        # which engine, or why none (tools/physics_check.py: the same answer the editor's pages get)
        can = PC.check(data_dir) if physics else None
        b3_path, b3_version, b3_note = (can["box3d_path"], can["box3d_version"], can["box3d_note"]) if can else (None, None, "")
        if physics and parea is not None and not len(mvp):
            log(f"physics: none of the {len(mv):,} moved pieces is in the painted physics area, so they are only lowered "
                f"onto what is under them")
        elif physics and can["available"] and PH.available(b3_path):   # first they come to rest as rigid bodies (tools/physics.py)
            lap("settle")
            log(f"physics: {len(mvp):,} " + (f"of the {len(mv):,} moved pieces, those in the painted physics area, "
                                              if parea is not None else "moved pieces ")
                + f"come to rest as rigid bodies ({engine_line(b3_path, b3_version, b3_note)})")
            try:
                out_dir.mkdir(parents=True, exist_ok=True)
                phys = PH.settle(piv_new[items], R_new[items], sc0[items], mi0[items], mesh_, H, (ox, oz, tcell), mvp,
                                 boxes=box_arrays(hold_boxes + relic_boxes), extra=cliff_meshes, log=log, progress=progress,
                                 tmp_dir=out_dir,        # (a build cut off leaves it in the work folder, removed later)
                                 box3d=b3_path, engine_note=b3_note, stop=stop,
                                 cache_dir=str(Path(level_dir) / PHYSICS_CACHE) if physics_cache else None)
                if phys[2].get("tiles_reused"):
                    log(f"physics: {phys[2]['tiles_reused']:,} of {phys[2]['tiles']:,} areas reused from the last build, "
                        f"about {phys[2]['seconds_saved']:,.0f} s of processor time saved")
            except Exception as e:                       # (a mesh the engine can't take): the pieces are only lowered
                warns.append(physics_failed_warning(e, log))
                stats["physics_not_run"] = {"cause": "failed", "detail": warns[-1]}
            lap("physics")
            t_settle = time.time()                       # the settle's own time from here
        elif physics:                                    # no engine: said with its cause's code (PC.CAUSES)
            if can["available"]:                         # (the check found one the physics module does not have)
                can = dict(can, cause="check-failed", detail=f"{can['detail'] or can['engine']}; the physics module has no engine")
            warns.append(physics_not_run_warning(can, log))
            stats["physics_not_run"] = {"cause": can["cause"], "detail": can["detail"]}
        if phys is not None:
            Pp, Rp, stats["physics"] = phys
            if parea is not None:
                stats["physics"]["area"] = dict(stats["physics_area"])
            sel = items[mvp]
            new_rot[sel] = PH.quat_from_rows(Rp[mvp]).astype(new_rot.dtype)
            R_new[sel] = rot_rows(new_rot[sel])
            piv_new[sel] = Pp[mvp]
            new_pos[sel] = SH.to_centre(Pp[mvp], R_new[sel], cl[sel])
            for s_, oid_, _ in pour_safes:              # a poured safe came to rest with the scrap
                if in_area[s_]:
                    restate(oid_, "poured with the scrap, then came to rest with it (Physics)")
            if "single_pieces" in stats:                 # sunk where the pour put them, then moved by the physics
                stats["single_pieces"]["before_physics"] = True
            into = stats["physics"]["into_fixed_boxes_m"]
            if into["max"] > CK["obstacle_fail"]:
                warns.append(f"obstacles: a moved piece reaches {into['max']} m into the base's structure, a crane, a puzzle "
                             f"or a relic after the physics")
        # loose pieces the build left in place next to where a moved piece was, was poured or came to rest: where what
        # held them up moved away (re-poured, or slid in the physics) they come down too. One that still rests on
        # something is not moved, and keeps its shipped bytes.
        near = np.zeros((N, N), bool)
        for P_ in (piv0[movable & ~is_clone], SH.to_pivot(pos_poured[movable], rot_rows(rot_poured[movable]), cl[movable]),
                   piv_new[movable]):
            near[cell_of(P_[:, 0], P_[:, 2])] = True
        near = binary_dilation(near, iterations=KEPT_REACH)
        kept_near = present & budget_mask & ~moved_now & near[cell_of(piv0[:, 0], piv0[:, 2])]
        kc = at_item[np.flatnonzero(kept_near)]
        kf = at_item[np.flatnonzero(present & (lay == 0) & ~in_struct & ~moved_now & ~kept_near)]   # the other kept ones
        check()
        lines = ST.Lines(piv_new[items], R_new[items], sc0[items], mi0[items], mesh_, H, (ox, oz, tcell),
                         boxes=box_arrays(hold_boxes), extra=cliff_meshes, r=SETTLE_R)
        check()
        if phys is not None:                             # what the physics left in the ground comes out onto it
            up_ = lines.lift_out(mvp, tol=SETTLE_TOL)
            check()
            lifted = items[up_[:len(items)] > 0]
            new_pos[lifted, 1] += up_[at_item[lifted]]; piv_new[lifted, 1] += up_[at_item[lifted]]
            st_["lifted_out_of_ground"] = {"pieces": int(len(lifted)), "max_m": round(float(up_.max()), 3)}
        dropped = lines.settle(np.r_[mv, kc], tol=SETTLE_TOL, follow=kf, stop=check)    # (and what rested on what came down)
        check()
        lowered = items[dropped[:len(items)] > 0]
        settle_drop[lowered] = dropped[at_item[lowered]]
        new_pos[lowered, 1] -= settle_drop[lowered]; piv_new[lowered, 1] -= settle_drop[lowered]
        # then the poured relics come down onto what the settle left under them (what they were poured onto may have
        # slumped), each with the pieces around it: a relic holds nothing up, so nothing above has to follow it
        st_["relics_lowered_m"] = []
        for k_ in range(len(pour_relics)):
            check()
            c_, R_, h_ = relic_boxes[len(rl_boxes) + k_]
            reach = float(np.hypot(*(np.abs(R_) @ h_)[[0, 2]])) + RELIC_REACH
            near_ = items[np.hypot(piv_new[items, 0] - c_[0], piv_new[items, 2] - c_[2]) < reach]
            cl_near = [(v, t) for v, t in cliff_meshes if v[:, 0].min() < c_[0] + reach and v[:, 0].max() > c_[0] - reach
                       and v[:, 2].min() < c_[2] + reach and v[:, 2].max() > c_[2] - reach]
            lr = ST.Lines(piv_new[near_], R_new[near_], sc0[near_], mi0[near_], mesh_, H, (ox, oz, tcell),
                          boxes=box_arrays(hold_boxes + [(c_, R_, h_)]), extra=cl_near, r=SETTLE_R)
            k_box = len(near_) + len(hold_boxes)
            d_ = float(lr.settle(np.array([k_box]), tol=SETTLE_TOL)[k_box])
            placed[n_q + k_, 1] -= d_
            st_["relics_lowered_m"].append(round(d_, 3))
            if d_ > 0.005:                               # it rests on what is under it now, not set into the ground
                restate(pour_relics[k_][1], f"poured with the scrap, then lowered {d_:.2f} m onto what is under it")
        followed = kf[dropped[kf] > 0]                   # kept further away, came down with what they rested on
        kk = np.r_[kc, followed]
        check()
        gap_, _ = lines.check(mv)
        check()
        gk_, _ = lines.check(kk)
        check()
        groups_ = lines.hanging_groups(np.r_[mv, kk], tol=SETTLE_TOL)
        check()
        mesh_gap[items[mv]] = gap_; mesh_below[items[mv]] = lines.below_ground(mv)
        kl = lowered[kept_near[lowered]]
        hang_ = set(mv[gap_ > FLOAT_MESH].tolist()) | set(kk[gk_ > FLOAT_MESH].tolist())
        in_groups = {int(p) for x in groups_ for p in x}
        st_.update({"lowered": int(len(lowered)), "max_drop_m": round(float(dropped.max()), 3), "passes": len(lines.passes),
                    "hanging_after": int((gap_ > FLOAT_MESH).sum()), "hanging_groups_after": len(groups_),
                    "pieces_in_hanging_groups": len(in_groups), "lines_m": round(lines.off[-1] / 1e6, 1),
                    "only_holding_each_other_up": len(in_groups - hang_),
                    "kept_nearby": {"pieces": int(len(kc)), "lowered": int(len(kl)),
                                    "max_drop_m": round(float(settle_drop[kl].max()), 3) if len(kl) else 0.0,
                                    "followed": int(len(followed)),
                                    "hanging_after": int((gk_ > FLOAT_MESH).sum())}})
        if hang_ or in_groups:                           # each piece counted once: hanging, or only held up by others
            warns.append(floating_warning(len(hang_), st_["only_holding_each_other_up"]))
        del lines
    for k_, (item, _, _, _) in enumerate(pour_relics):
        g.set_world_pos(item, placed[n_q + k_])
    st_["seconds"] = round(time.time() - t_settle, 1)
    stats["settle"] = st_
    near_spawn = near_spawn_of(new_pos[Q])                # where the poured scrap came to rest
    stats["pour"]["near_spawn"] = near_spawn
    if near_spawn:                                       # a note: the maker may want it there
        warns.append(f"{near_spawn:,} poured scrap pieces lie within {SPAWN_CLEAR_M:g} m of the player's start; "
                     "the player may start inside scrap")
    log(f"settled {st_['lowered']:,} of {st_['moved_pieces']:,} moved pieces and the loose pieces next to them "
        f"(largest drop {st_['max_drop_m']} m)")
    lap("settle")

    # ---------------------------------------------------------------- write
    # back to record pos (pivot); only changed pieces are written, the others keep their shipped bytes
    changed = (new_pos != pos0).any(1) | (new_rot != rot0).any(1)
    piv_out = np.where(changed[:, None], SH.to_pivot(new_pos, rot_rows(new_rot), cl), piv0)
    for li, L in enumerate(bl.layers):
        m = (lay == li) & ~is_clone & changed
        L.rec["pos"][idx[m]] = piv_out[m].astype("<f4")
        L.rec["rot"][idx[m]] = new_rot[m].astype("<f4")
    if TRACE is not None:
        TRACE.update(changed=changed.copy(), piv_out=piv_out.copy(), new_pos=new_pos.copy(), new_rot=new_rot.copy(),
                     rot0=rot0.copy(), half=half.copy(), half_rec=half_rec.copy(), lay=lay.copy(), keys=keys.copy(),
                     body=body.copy(), struct_body=struct_body.copy(), in_struct=in_struct.copy(), removed=removed.copy(),
                     present=present.copy(), left_out=left_out.copy(), gone=gone.copy(), demote=demote.copy(),
                     act_piece=act_piece.copy(), is_safe=is_safe.copy(), placed_b=placed_b.copy(), active=active.copy())
    if terrain_changed:
        ha = find_asset("TerrainHeightmap")
        cs, hox, hoz, hnx, hnz, _, _, nh = struct.unpack_from("<3f2i2fi", abuf, ha.byte_start + 48)
        assert (hnx, hnz, nh) == (600, 600, 360000)
        hgx, hgz = np.meshgrid(hox + (np.arange(hnx) + 0.5) * cs, hoz + (np.arange(hnz) + 0.5) * cs)
        grid = bil(H, hgx.ravel(), hgz.ravel()).astype("<f4")
        struct.pack_into("<2f", abuf, ha.byte_start + 68, float(grid.min()), float(grid.max()))
        abuf[ha.byte_start + 80:ha.byte_start + 80 + grid.nbytes] = grid.tobytes()
    pin = sorted({sp["source"] for sp in add_specs if sp["cost"] is None} & set(prices))
    if pin:                                              # an unpriced clone keeps its source's shipped price, not the new one
        shipped = crane_place.read_prices(src, data_dir, pin)
        for sp in add_specs:
            if sp["cost"] is None and sp["source"] in shipped:
                sp["cost"] = shipped[sp["source"]]
    if prices:                                           # shipped cranes' unlock price, patched in place (object-relative)
        for pid_, pbytes in crane_place.priced_bytes(src, data_dir, prices).items():    # (not "nb": that is the body count)
            o_ = g.scene.objects[pid_]
            if o_.byte_size != len(pbytes):
                raise RuntimeError(f"CraneView {pid_}: priced bytes changed size")
            g.raw[SCENE][o_.byte_start:o_.byte_start + len(pbytes)] = pbytes
    drop = U.layer_drop(bl, removed[:n_orig])
    added = np.flatnonzero(is_clone & ~removed)          # added pieces that made it in: appended to layer 0
    add_rec = None
    if len(added):
        add_rec = clone_rec[added - n_orig].copy()
        add_rec["pos"] = piv_out[added].astype("<f4"); add_rec["rot"] = new_rot[added].astype("<f4")
    bw_size, removal_info, stored = bw_obj.byte_size, None, None
    if removed[:n_orig].any() or len(added):             # the baked world rewritten (tools/unplace.py)
        try:
            out_raw, bw_size, removal_info, stored = U.apply_removal(g.raw[ASSETS], g.files[ASSETS], bw_obj, drop, add_rec,
                                                                    defer=indexed)
        except MemoryError:
            fails.append("not enough memory to write the larger baked world (the scrap); close other programs or pour fewer "
                         "pieces; nothing was written")
            return done(False)
        g.raw[ASSETS] = out_raw
        log(f"baked world: {int(removed[:n_orig].sum()):,} pieces left out, {len(added):,} added ({stored})")
    stats["removed_pieces"] = {"total": int(removed[:n_orig].sum()), "loose_left_out": int(left_out[:n_orig].sum()),
                               "added": int(len(added)), "stored": stored,
                               "buildings": int((removed & struct_gone).sum()), "safes": int((removed & safe_gone).sum()),
                               "riders": int((removed & rider_gone).sum()), "parked": int(parked.sum()),
                               "baked_world_bytes": [bw_obj.byte_size, bw_size],
                               "layers": [dict(zip(("kept", "removed", "links_before", "links_after", "added"), x)) for x in removal_info] if removal_info else None}
    out_dir.mkdir(parents=True, exist_ok=True)
    g.write(str(out_dir))
    (out_dir / "level_used.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    if add_specs:                                        # clone the added cranes; level2 is re-saved by UnityPy
        pre = out_dir / "_before_cranes"
        pre.mkdir(exist_ok=True)
        try:
            (pre / SCENE).write_bytes(bytes(g.raw[SCENE]))
            log(f"adding {len(add_specs)} cranes")
            data, results = crane_place.add_cranes(pre, data_dir, add_specs)
            (out_dir / SCENE).write_bytes(data)
            vf, vn = crane_place.verify_added(pre, out_dir, data_dir, results)
            fails.extend(f"added cranes: {m}" for m in vf)
            stats["added_cranes"] = {"cranes": [sp["name"] for sp in add_specs], "objects_cloned": sum(len(r["mapping"]) for r in results),
                                     "level2_size": [(src / SCENE).stat().st_size, len(data)], "checks_passed": vn, "checks_failed": vf}
        finally:
            shutil.rmtree(pre, ignore_errors=True)
    if deact:                                            # switched off last: added cranes are cloned from active sources
        import UnityPy
        raw2 = bytearray((out_dir / SCENE).read_bytes())
        env2 = UnityPy.Environment(); env2.load_file(bytes(raw2), name=SCENE)
        sf2 = next(iter(env2.files.values()))
        for gid, gnm in deact:
            U.deactivate(raw2, sf2, gid, gnm)
        (out_dir / SCENE).write_bytes(raw2)
        del env2, sf2, raw2
    scene_size = None
    if cliff_remove:                                     # removed last, from the finished level2
        before_ = (out_dir / SCENE).read_bytes()
        try:
            _, sfc = CD.load(before_)
            after_, cinfo = CD.remove_cliffs(before_, sfc, [pid for pid, _ in cliff_remove])
            del sfc
            probs = CD.verify(before_, after_, cinfo)
            (out_dir / SCENE).write_bytes(after_)
            scene_size = len(after_)
            stats["cliffs_removed"] = {"cliffs": cinfo["cliffs"], "objects": cinfo["objects"], "bytes": cinfo["bytes"],
                                       "read_back": "ok" if not probs else probs}
            fails.extend(f"removing cliffs: {m}" for m in probs)
        except CD.CliffLayoutError as e:
            fails.append(f"cliffs could not be removed from level2 ({e})")
        del before_
    base_rows, base_facts = [], {}
    if bp.changed:                                       # the base moved last, in the finished level2, and read back
        before_ = (out_dir / SCENE).read_bytes()
        try:
            after_, base_rows = BM.move(before_, bdelta)
            probs, base_facts = BM.verify(before_, after_, base_rows, bdelta)
            fails.extend(f"moving the base: {m}" for m in probs)
            (out_dir / SCENE).write_bytes(after_)
            base_facts["read_back"] = "ok" if not probs else probs
        except BM.BaseMoveError as e:
            fails.append(f"moving the base: {e}")
        del before_
    log(f"wrote {EP.display(out_dir)}; checking")

    lap("writing_files")
    # ---------------------------------------------------------------- checks, on the files read back
    if indexed:                                          # sharedassets2 against the original, streamed (gamefile_index.verify)
        grown_ = g.raw[ASSETS] if stored == "grown" else None
        bw_ = None if removal_info is None else (bw_obj.path_id, bw_size, grown_.delta if grown_ is not None else 0)
        slot_ = grown_.slot_end if grown_ is not None else bw_obj.byte_start + bw_obj.byte_size
        vprobs = GI.verify(g.index, src / ASSETS, out_dir / ASSETS, g.files[ASSETS], bw_, slot_)
        stats["indexed"]["compare"] = "ok" if not vprobs else vprobs
        fails.extend(f"sharedassets2 against the original: {m}" for m in vprobs)
        if terrain_changed:                              # the changed terrain object parsed on its own from the written file
            try:
                stats["indexed"]["terrain_read_back"] = terrain_read_back(out_dir / ASSETS, core)
            except Exception as e:                       # noqa: BLE001 (a failed read-back is a failed check)
                stats["indexed"]["terrain_read_back"] = f"{type(e).__name__}: {e}"
            if stats["indexed"]["terrain_read_back"] != "ok":
                fails.append(f"terrain read back from sharedassets2: {stats['indexed']['terrain_read_back']}")
    check()                                              # (between the checks: they take seconds on a whole map)
    for n_ in (SCENE, ASSETS):                           # level2 grows when cranes are added (re-saved by UnityPy);
        want_size = (src / n_).stat().st_size              # sharedassets2 by exactly what the grown baked world needs
        if n_ == ASSETS and stored == "grown":
            want_size = len(g.raw[ASSETS])
        if n_ == SCENE and scene_size is not None and not add_specs:
            want_size = scene_size                         # smaller by the removed cliffs' table entries (the base
                                                           # move keeps the size; verify checks that)
        if want_size != (out_dir / n_).stat().st_size and not (n_ == SCENE and add_specs):
            fails.append(f"{n_} changed size")
    if crane_changed or add_specs:                       # crane geometry, read back from the written level2
        _, S2 = crane_place.scene_env(data_dir, out_dir)
        stats["cranes"] = crane_place.geometry_rows(S2, ground)
        for r_ in stats["cranes"]:
            if f"crane:{r_['name']}" in unpl:
                r_["unplaced"] = True                    # switched off: its numbers are the shipped ones, unused
        if details:                                      # the table is in stats.json (cranes); printed when run by itself
            for line in crane_place.format_rows(stats["cranes"]):
                log(line)
        for r_ in stats["cranes"]:                       # every price the level sets, read back from the written file
            if r_["name"] in want_price and (r_["power_cost"], r_["ram_cost"]) != tuple(want_price[r_["name"]]):
                fails.append(f"crane {r_['name']}: price reads back as {r_['power_cost']} power, {r_['ram_cost']} RAM, "
                             f"not the {want_price[r_['name']][0]} power, {want_price[r_['name']][1]} RAM the level sets")
        stats["crane_prices"] = {"set": len(want_price), "read_back_ok": all(
            (r_["power_cost"], r_["ram_cost"]) == tuple(want_price[r_["name"]]) for r_ in stats["cranes"] if r_["name"] in want_price)}
        del S2
    check()

    class _Raw:
        def __init__(self, path, size):
            with open(path, "rb") as f:
                f.seek(bw_obj.byte_start); self.raw = {ASSETS: bytearray(f.read(size))}

    class _Obj:
        byte_start, byte_size = 0, bw_obj.byte_size

    class _ObjNew:
        byte_start, byte_size = 0, bw_size
    back = BakedLayers(_Raw(out_dir / ASSETS, bw_size), _ObjNew())
    pristine = BakedLayers(_Raw(src / ASSETS, bw_obj.byte_size), _Obj())
    if removal_info is not None:                         # what the pristine world is with the same pieces removed and added
        exp_bytes, _ = U.remove_pieces(pristine.buf, pristine, drop, None if add_rec is None else clone_rec[added - n_orig])
        pristine = U.check_layers(bytearray(exp_bytes), 0, len(exp_bytes))
        try:
            U.check_layers(back.buf, 0, bw_size)
        except ValueError as e:
            fails.append(f"baked world after removing or adding pieces: {e}")
        for L in back.layers:                            # every piece its own key, NextKey past them all
            if len(np.unique(L.rec["key"])) != L.count or (L.count and int(L.rec["key"].max()) >= L.next_key):
                fails.append(f"baked world layer {L.name}: piece keys are not unique, or NextKey is not past them")
        if stored == "in place":
            with open(out_dir / ASSETS, "rb") as f_:
                f_.seek(bw_obj.byte_start + bw_size)
                tail = f_.read(bw_obj.byte_size - bw_size)
            if tail.strip(b"\0"):
                fails.append("baked world: the bytes after its new end are not zero")
        elif indexed:                                    # grown: the streamed comparison above, and the typetree read below
            stats["removed_pieces"]["file_read_back"] = {"compared": "streamed", "bytes": int((out_dir / ASSETS).stat().st_size)}
        else:                                            # grown: the whole file loads, every other object kept its size
            try:
                import UnityPy
                e_ = UnityPy.Environment(); rb_ = (out_dir / ASSETS).read_bytes(); e_.load_file(rb_, name=ASSETS)
                sf_ = next(iter(e_.files.values()))
                sf0_ = g.files[ASSETS]
                bad_ = [pid_ for pid_, o_ in sf0_.objects.items() if pid_ != bw_obj.path_id and
                        (pid_ not in sf_.objects or sf_.objects[pid_].byte_size != o_.byte_size or sf_.objects[pid_].type.name != o_.type.name)]
                stats["removed_pieces"]["file_read_back"] = {"objects": len(sf_.objects), "file_size": int(sf_.header.file_size), "bytes": len(rb_)}
                if bad_ or len(sf_.objects) != len(sf0_.objects) or sf_.header.file_size != len(rb_) \
                        or sf_.objects[bw_obj.path_id].byte_size != bw_size or sf_.objects[bw_obj.path_id].byte_start != bw_obj.byte_start:
                    fails.append(f"sharedassets2 after growing the baked world: {len(bad_)} objects changed size or type, or the header disagrees")
                del e_, sf_, rb_
            except Exception as e:                       # noqa: BLE001
                fails.append(f"sharedassets2 could not be read back after growing the baked world ({type(e).__name__}: {e})")
        check()
        try:                                             # the game's own class layouts read the new object back
            tt_pieces, tt_links, tt_size = U.typetree_pieces(out_dir / ASSETS, data_dir, bw_obj.path_id, stream=indexed)
            want_ = ([L.count for L in pristine.layers], [len(L.link_rows) for L in pristine.layers], bw_size)
            stats["removed_pieces"]["typetree_read_back"] = {"pieces": tt_pieces, "links": tt_links, "byte_size": tt_size}
            if (tt_pieces, tt_links, tt_size) != want_:
                fails.append(f"baked world read back with the game's layouts: pieces {tt_pieces}, links {tt_links}, size {tt_size}; "
                             f"expected {want_[0]}, {want_[1]}, {want_[2]}")
        except Exception as e:                           # noqa: BLE001 (a failed read-back is a failed check)
            fails.append(f"baked world could not be read back with the game's layouts ({type(e).__name__}: {e})")
    check()
    if deact:                                            # switched-off objects read back as inactive, every other one as shipped
        import UnityPy
        envs = {}
        for nm_, d_ in (("src", src), ("out", out_dir)):
            e_ = UnityPy.Environment(); rb_ = (Path(d_) / SCENE).read_bytes(); e_.load_file(rb_, name=SCENE)
            envs[nm_] = (next(iter(e_.files.values())), rb_)
        (sf0, rb0), (sf1, rb1) = envs["src"], envs["out"]
        off = {gid for gid, _ in deact}
        bad_ = []
        for pid_, o0 in sf0.objects.items():
            if o0.type.name != "GameObject" or pid_ not in sf1.objects:
                continue
            a0 = rb0[U.gameobject_active_at(rb0, o0)[0]]; a1 = rb1[U.gameobject_active_at(rb1, sf1.objects[pid_])[0]]
            if (a1 != 0) if pid_ in off else (a1 != a0):
                bad_.append(U.gameobject_active_at(rb1, sf1.objects[pid_])[1])
        stats["switched_off"] = sorted(n for _, n in deact)
        if bad_:
            fails.append(f"level2: objects not switched as the level asks: {', '.join(bad_[:5])}")
        del envs, sf0, sf1
    keep_fields = [f for f in REC.names if f not in ("pos", "rot")]
    for L0, L1 in zip(pristine.layers, back.layers):
        same = L0.count == L1.count and all(np.array_equal(L0.rec[f], L1.rec[f]) for f in keep_fields) and np.array_equal(L0.link_rows, L1.link_rows)
        if not same:
            fails.append(f"layer {L0.name}: records other than pos/rot, or links, changed")
    b0 = np.frombuffer(bytes(pristine.buf), np.uint8); b1 = np.frombuffer(bytes(back.buf), np.uint8)
    mask = np.ones(len(b0), bool)
    for L in back.layers:
        for f in ("pos", "rot"):
            o_ = REC.fields[f][1]; w_ = REC.fields[f][0].itemsize
            mask[(L.rec_at + np.arange(L.count)[:, None] * REC.itemsize + o_ + np.arange(w_)[None]).ravel()] = False
    other = int((b0[mask] != b1[mask]).sum())
    if other:
        fails.append(f"{other} baked-world bytes outside pos/rot changed")
    bpiv = piv_out.astype(np.float64).copy(); brot = new_rot.astype(np.float64).copy()     # removed pieces: not in the file
    # the file's piece order: per layer, its kept shipped pieces in order, then (layer 0) the added pieces
    in_file = np.concatenate([np.flatnonzero((lay == li) & ~is_clone & ~removed) for li in range(len(bl.layers))[:1]]
                             + [np.flatnonzero(is_clone & ~removed)]
                             + [np.flatnonzero((lay == li) & ~is_clone & ~removed) for li in range(1, len(bl.layers))])
    bpiv[in_file] = np.concatenate([L.rec["pos"] for L in back.layers]).astype(np.float64)
    brot[in_file] = np.concatenate([L.rec["rot"] for L in back.layers]).astype(np.float64)
    bR = rot_rows(brot); be = ext(bR, half)
    bpos = SH.to_centre(bpiv, bR, cl)                    # read-back geometry (and the comparisons with pos0) on centres
    moved_pieces = int((np.abs(bpos - pos0).max(1) > 1e-5)[~removed & ~is_clone].sum())
    stats["pieces"] = {"total": n_orig, "in_build": int((~removed).sum()), "added": int((is_clone & ~removed).sum()),
                       "moved": moved_pieces, "unchanged": int((~removed & ~is_clone).sum()) - moved_pieces,
                       "bytes_outside_pos_rot_changed": other}

    check()
    # scrap where the grid asked for it: the loose pieces the grid placed (kept and poured; not the riders travelling
    # on a moved or re-placed building, which go where their building goes), against what it asked of them
    lm = budget_mask & present                           # counted per pivot cell, as the grid
    fj, fi = cell_of(bpiv[lm, 0], bpiv[lm, 2])
    got_all = np.zeros((N, N), np.int64); np.add.at(got_all, (fj, fi), 1)
    gm = lm & ~travel
    fj, fi = cell_of(bpiv[gm, 0], bpiv[gm, 2])
    got = np.zeros((N, N), np.int64); np.add.at(got, (fj, fi), 1)
    blk = lambda A: A.reshape(N // 5, 5, N // 5, 5).sum((1, 3))
    diff1, diff5 = np.abs(got - grid_target), np.abs(blk(got) - blk(grid_target))
    den = max(int(grid_target.sum()), int(got.sum()), 1)
    stats["grid_fidelity"] = {"pieces_in_grid": int(got_all.sum()), "target": n_target, "measured": int(got.sum()),
                              "riders_travelling_not_measured": int((lm & travel).sum()),
                              "misplaced_share_1m": float(diff1.sum() / 2 / den), "misplaced_share_5m": float(diff5.sum() / 2 / den)}
    got = got_all
    if int(got.sum()) != stats["scrap"]["placed"]:       # a guard against lost pieces, not a shortage
        fails.append(f"scrap count on the tile is {int(got.sum())}, but the build placed {stats['scrap']['placed']}")

    # pieces that stayed where they were, in and around the changed area, with nothing under them any more (left
    # resting on a piece that was removed or moved), against the shipped map in the same area. Poured pieces have
    # their own check (floating, above). The game leaves baked pieces where they are until something disturbs them,
    # so these would hang in the air until then: a warning, not a failure.
    check()
    if chg_d.any():
        stayed = present & (np.abs(bpos - pos0).max(1) <= 1e-5)
        sp_ = unsupported(bpos, bR, half, H, in_struct, present, chg_d, cell_of, bil, count=stayed)
        sp0 = unsupported(pos0, R0, half, H0, in_struct, ~is_clone, chg_d, cell_of, bil, count=stayed)
        stats["unsupported_in_changed_area"] = {"build": sp_, "shipped": sp0}
        if sp_ > sp0 + max(5, sp0 // 50):
            warns.append(f"{sp_ - sp0:,} loose pieces in the changed area have nothing under them (the shipped map has {sp0:,} "
                         f"there); they hang until something disturbs them in the game")

    stats["seated"] = seated_rows
    pq = np.concatenate([Q, pour_safe_idx]).astype(int)
    if len(pq):
        lp, lR, lh, le = bpos[pq], bR[pq], half[pq], be[pq]
        corners = lp[:, None, :] + np.einsum("nij,nkj->nki", lR, SG8[None] * lh[:, None, :])
        depth = (bil(H, corners[..., 0].ravel(), corners[..., 2].ravel()).reshape(-1, 8) - corners[..., 1]).max(1)
        depth = np.where(np.isnan(mesh_below[pq]), depth, mesh_below[pq])     # the mesh, not its box, where known
        depth[len(Q):] = 0.0                             # safes are seated into the ground on purpose (stats "seated")
        depth[:len(Q)][single[:n_q]] = 0.0               # and single pieces sunk on purpose (stats "single_pieces")
        stats["under_terrain"] = {"below_0.10": int((depth > 0.10).sum()), "max": float(depth.max())}
        ch_pq = np.concatenate([chosen[:n_q], chosen[n_q + nr:]])
        worst = np.argsort(-depth)[:5]
        gzz, gxx = np.gradient(H, tcell)
        stats["under_terrain"]["worst"] = [{"piece": int(pq[k]), "key": int(keys[pq[k]]), "depth": round(float(depth[k]), 3), "pour_code": int(ch_pq[k]),
                                            "pos": np.round(lp[k], 2).tolist(), "half": np.round(lh[k], 2).tolist(),
                                            "ground_slope_deg": round(float(np.degrees(np.arctan(np.hypot(bil(gxx, lp[k, 0], lp[k, 2]), bil(gzz, lp[k, 0], lp[k, 2]))))), 1)}
                                           for k in worst]
        if (depth > CK["under_terrain_fail"]).any():
            warns.append(f"under terrain: {int((depth > CK['under_terrain_fail']).sum())} poured pieces reach more than {CK['under_terrain_fail']} m below ground")
        d_new = np.hypot(lp[:, 0] - pivot[0], lp[:, 2] - pivot[1])
        kbad = int(((d_new < keep_r) & ~np.concatenate([allKeep[:n_q], allKeep[n_q + nr:]])).sum())
        stats["keepout_violations"] = kbad
        if kbad: warns.append(f"keepout: {kbad} poured pieces inside the base radius")
        pp_ = pos_poured[pq]                             # where the pour put them: room in the painted area (the physics
        outside = ~region[np.clip((pp_[:, 2] - oz).astype(int), 0, region.shape[0] - 1),   # then moves pieces on)
                          np.clip((pp_[:, 0] - ox).astype(int), 0, region.shape[1] - 1)]
        stats["outside_region"] = int(outside.sum())
        if outside.any(): warns.append(f"region: {int(outside.sum())} poured pieces outside the painted scrap area")
        check()
        allP = np.concatenate([bpos[Q], placed[n_q:n_q + nr], bpos[pour_safe_idx]])
        allRR = np.concatenate([bR[Q], allR[n_q:n_q + nr], bR[pour_safe_idx]])
        gap, gapT = P.replay_gaps(np.ascontiguousarray(allP[order]), np.ascontiguousarray(allRR[order]), np.ascontiguousarray(allH[order]),
                                  allThick[order], np.maximum(T, S_kept), OLO, OHI, ox, oz, cell)
        fl_ = (gap > CK["float_gap"]) & (gapT > CK["float_gap"])
        who_ = np.concatenate([Q, np.full(nr, -1), pour_safe_idx]).astype(int)[order]    # piece per replayed entry
        fl_ &= (who_ < 0) | ~(mesh_gap[np.maximum(who_, 0)] <= FLOAT_MESH)               # resting by its mesh: not floating
        stats["floating_replay"] = int(fl_.sum())
        if fl_.any(): warns.append(f"floating: {int(fl_.sum())} poured pieces rest more than {CK['float_gap']} m above the replayed surface")
        nbg = int(core.size / 2.0) + 1
        # where the pour put them: the physics and the settle then move pieces by their meshes, which can take a piece
        # into a part's box where the mesh is open (a porch floor under the roof), not into the part itself, or lean it
        # on a wall with its box's corners in the wall. How far the physics took pieces into the boxes it holds solid
        # (the base's structure, cranes, puzzles, relics): stats["physics"]["into_fixed_boxes_m"]
        check()
        pen = P.obb_penetration(np.ascontiguousarray(pos_poured[pq]), np.ascontiguousarray(rot_rows(rot_poured[pq])), np.ascontiguousarray(lh),
                                np.ascontiguousarray(ob_C), np.ascontiguousarray(ob_R), np.ascontiguousarray(ob_H), ox, oz, 2.0, nbg, nbg)
        stats["obstacle_overlap_max_m"] = float(pen.max()) if len(pen) else 0.0
        if (pen > CK["obstacle_fail"]).any():
            warns.append(f"obstacles: {int((pen > CK['obstacle_fail']).sum())} poured pieces overlap a building or object by more than {CK['obstacle_fail']} m")
        stats["poured_top_above_ground_p50_p99_max"] = np.percentile(lp[:, 1] + le[:, 1] - bil(H, lp[:, 0], lp[:, 2]), [50, 99, 100]).round(2).tolist()

    sp_ = np.flatnonzero(in_struct)
    def contact(P_, R_, Hg, sel):
        lo_, hi_ = FD.corner_gaps(P_[sel], R_[sel], half[sel], Hg, ox, oz, tcell)
        touch = (lo_ <= CONTACT_GAP) & (hi_ > 0)
        per = np.bincount(struct_body[sel][touch], minlength=nb)
        act_ = active[np.unique(struct_body[sel])]
        return {"touch_or_cross": int(touch.sum()), "fully_buried": int((hi_ <= 0).sum()), "deepest_corner_m": round(float(lo_.min()), 3),
                "buildings_with_no_contact": int((per[np.unique(struct_body[sel])] == 0).sum()), "buildings": int(len(act_))}, lo_, hi_, per
    if active.any():
        sel = sp_[active[struct_body[sp_]]]
        c0, _, hi0, per0 = contact(pos0, R0, H0, sel); c1, lo1, hi1, per1 = contact(bpos, bR, H, sel)
        stats["ground_contact_placed_buildings"] = {"original": c0, "build": c1}
        stats["buried_buildings"] = buried_buildings(sel, hi0, hi1, struct_body, bpos, bodies, base, in_struct)
        for e in stats["buried_buildings"]:
            warns.append(e["text"])
        fsel = placed_b[struct_body[sel]]                # buildings that got a foundation (follow ones keep their depth)
        if foundation in ("surface", "conform") and fsel.any() and lo1[fsel].min() < -(float(SP["surface_sink"]) + 0.15):
            warns.append(f"{foundation} foundation: a building piece reaches {-lo1[fsel].min():.2f} m into the ground")
        def shaped_over(b, pts):                         # the neighbour whose foundation holds a building's ground
            hits = FN.shaped_over(B.tile, ox, oz, tcell, fplan, B, b, pts[:, 0], pts[:, 1]) if fplan is not None else []
            return hits[0][0] if hits else None
        stats["no_contact_buildings"] = no_contact_buildings(sel, per0, per1, lo1, hi1, struct_body, bpos, bodies, base, shaped_over)
        for e in stats["no_contact_buildings"]:
            warns.append(e["text"])
    # untouched buildings whose ground a neighbour's foundation changed
    touched = 0
    for b in np.flatnonzero(~active & ~unpl_b):
        m = struct_body == b
        if np.abs(bil(H, pos0[m, 0], pos0[m, 2]) - g0[m]).max() > 0.05: touched += 1
    if touched:
        warns.append(f"{touched} untouched buildings had their ground changed by a neighbour's foundation")
    stats["buildings"]["untouched_with_ground_changed"] = touched
    if stats["pour"]["no_free_spot_rest_on_obstacle_top"]:
        warns.append(f"{stats['pour']['no_free_spot_rest_on_obstacle_top']} poured pieces found no free spot near their target and rest on top of a building or object")

    stats["base"] = base_report(bp, base, basepos, start0, H, H0, bil, base_boxes0, base_rows, base_facts, fails, warns)

    lap("read_back_and_checks")
    if images:
        try:
            preview(out_dir / "preview.png", H, ox, oz, float(core.size), tcell, bpos[present], new_pos, np.where(unpl_b[np.maximum(struct_body, 0)], -1, struct_body),
                    nb, active, marks, basepos_new, level_dir.name)
        except Exception as ex:                          # an image must never fail a build
            warns.append(f"preview image not written: {ex}")
    lap("preview_image")
    log(f"done in {time.time() - t_start:.0f} s, {'all checks passed' if not fails else str(len(fails)) + ' checks failed'}"
        + (f", {len(warns)} warning{'' if len(warns) == 1 else 's'} (listed next)" if warns else ""))
    return done(True)


CHECK_PTS = np.concatenate([FD.GUARD_PTS, np.vstack([np.eye(3), -np.eye(3)])])   # corners, edge and face centres


# Objects placed on the ground (safes and relics through the pour, puzzle terminals that left their building) are
# seated into it: where they cannot sit flush, no part of their underside is left above the ground under them, so on a
# slope the downhill edge touches and the uphill side is set into the ground (issue #46; the project owner's rule,
# 2026-12-14: "embedded in the landscape but still mostly visible"). How deep is the editor's own limit, the deepest
# point at most this share of the object's height below the ground: SEAT_EMBED_MAX for a puzzle terminal (the owner,
# 2026-12-14: two thirds of a puzzle box above the ground), SINK_MAX for a safe or relic, which the owner asked to be
# treated like scrap (some of it above the ground). At the limit the object stops there, its downhill side then stands
# clear of the ground, and the build warns (seat_warning).
SEAT_EMBED_MAX = 1.0 / 3.0


def terrain_read_back(path, core):
    """"ok", or what is wrong with the core terrain's TerrainData read back on its own from the written sharedassets2
    (UnityPy reads the file's header and table and that one object from disk): its heights must be the ones written."""
    import UnityPy
    with open(path, "rb") as fh:
        env = UnityPy.Environment()
        sf = env.load_file(fh, name=str(path))
        o = sf.objects.get(core.obj.path_id)
        if o is None or o.type.name != "TerrainData":
            return "the terrain object is missing"
        hm = o.read().m_Heightmap
        got = np.asarray(hm.m_Heights, dtype=np.int16).reshape(hm.m_Resolution, hm.m_Resolution)
        ok = np.array_equal(got, core.raw_heights)
        del env, sf, o, hm
    return "ok" if ok else "its heights are not the ones written"


def engine_line(b3_path, b3_version, b3_note):
    """Which engine the physics runs on, for the build log: the game's Box3D, another one (SCRAPSCRAP_BOX3D), or
    MuJoCo and why not Box3D."""
    if b3_path is not None:
        return f"{B3.name(b3_version)}, " + (f"from {B3.ENV}" if B3.overridden() else "the game's own library")
    return f"{PH.mujoco_name()}; not Box3D: {b3_note}" if b3_note else PH.mujoco_name()


def log_warnings(warns, log):
    """Every warning of a build goes to its log (the packaged app's app.log, a terminal), not only into the build's
    answer and stats.json: what a build warned about can then be found later."""
    for w in warns:
        log(f"warning: {w}")


def physics_failed_warning(e, log):
    """The build warning when the physics step stopped with the error e, after writing the error and where it came
    from to the build log (log), so the failure can be found there later and not only in the build's answer.
    The editor reads the warning back by its start, "physics: failed" (tools/physics_check.py cause_of)."""
    import traceback
    why = f"{type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}"
    for part in traceback.format_exception(type(e), e, e.__traceback__):
        for line in part.rstrip().splitlines():
            log(f"physics error: {line}")
    log(f"physics FAILED ({why}): the moved pieces are only lowered straight down onto what is under them")
    return f"physics: failed ({why}), so the moved pieces were only lowered straight down onto what is under them"


def physics_not_run_warning(can, log=None):
    """The build warning when the physics cannot run: no engine can be used (can: tools/physics_check.py check's
    answer). It starts with the cause's stable code, "physics: not run [code]", which the editor reads back
    (physics_check.cause_of) to say what to do; the build log gets the same line."""
    if log is not None:
        log(f"physics NOT RUN [{can['cause']}] ({can['detail']}): the moved pieces are only lowered straight down onto "
            f"what is under them")
    return PC.not_run_warning(can)


def floating_warning(hang, more):
    """The build warning for pieces that still hang after the settle: hang of them more than FLOAT_MESH, and more
    that only hold each other up. editor/static/js/problems.js reads it back: keep the two in step."""
    return f"floating: {hang} pieces still hang more than {FLOAT_MESH:g} m and {more} more only hold each other up, after settling"


def seat_deep_warning(oid, depth, height, x, z):
    """The build warning for a seated object some part of which (a side on steep ground) lies deeper in the ground
    than the editor's limit. editor/static/js/problems.js reads it back: keep the two in step."""
    return (f"{oid} reaches deeper into the ground than the editor's embedding limit: {depth:.2f} m of its {height:.2f} m "
            f"height at x {float(x):.1f}, z {float(z):.1f}; the ground beside it is steeper than its underside")


def seat_warning(oid, depth, height, x, z):
    """The build warning for an object stopped at the embedding limit. editor/static/js/problems.js reads the id and
    the position back from this text: keep the two in step."""
    return (f"{oid} is seated at the editor's embedding limit: {depth:.2f} m of its {height:.2f} m height into the "
            f"ground at x {float(x):.1f}, z {float(z):.1f}; its downhill side stands clear of the ground there")


# A single loose piece on bare ground (no other piece, building or object next to it or on it, resting on the ground)
# that lies tipped touches the ground with one corner or edge, and the rest of its underside stands clear. The build
# sinks such a piece further, until no part of its underside is above the ground, but no deeper than PIECE_SINK_MAX
# of its height as it lies (its extent along world up): the editor's own limit, so that at least half of the piece
# stays above the ground (the project owner asked for more of the piece visible after nine tenths, 2026-12-14; a
# little air under the high end of a tipped piece is the price). Pieces in heaps, against buildings or objects are
# left as poured.
PIECE_SINK_MAX = 0.5
SINK_MAX = 0.9              # safes and relics: some of them above the ground (the owner, 2026-12-14)
SINGLE_MARGIN = 0.05        # m: a piece counts as single when no other box comes this close to its own, sideways
SINGLE_ON_GROUND = 0.02     # m: ... and its lowest point is this close to the ground


def single_pieces(C, R, half, cand, others, ground):
    """Which of the boxes (C, R, half) marked in cand are single pieces on bare ground: no box of `others` (a list of
    (centres, R, half), the box itself included is fine) overlaps its world-axis box grown by SINGLE_MARGIN sideways
    and upwards (so a piece resting on it counts), and its lowest corner, edge or face point is within
    SINGLE_ON_GROUND of ground(x, z). Whole arrays and a compiled grid search (pour.alone_boxes): a build has
    about 240,000 pieces."""
    e = np.einsum("nij,nj->ni", np.abs(R), half)
    oc = np.concatenate([np.asarray(o[0], float).reshape(-1, 3) for o in others])
    oe = np.concatenate([np.einsum("nij,nj->ni", np.abs(np.asarray(o[1], float).reshape(-1, 3, 3)), np.asarray(o[2], float).reshape(-1, 3))
                         for o in others])
    out = np.zeros(len(C), bool)
    idx = np.flatnonzero(cand)
    if not len(oc) or not len(idx):
        return out
    pts = C[idx, None, :] + np.matmul(CHECK_PTS[None] * half[idx, None, :], np.transpose(R[idx], (0, 2, 1)))
    low = (pts[..., 1] - ground(pts[..., 0], pts[..., 2])).min(1) <= SINGLE_ON_GROUND
    idx = idx[low]
    if not len(idx):
        return out
    out[idx] = P.alone_boxes(np.ascontiguousarray(C[idx]), np.ascontiguousarray(e[idx]), np.ascontiguousarray(oc),
                      np.ascontiguousarray(oe), SINGLE_MARGIN)
    return out


def sink_single(C, R, half, single, H, ox, oz, tcell):
    """Lower the single pieces in place (C[:, 1]) until no part of their underside is above the ground, at most
    PIECE_SINK_MAX of their height into it (pour.seat_floor, the same underside as a seated object's). Returns per
    piece the depth of its deepest point below the ground, the air left under its underside, and whether the limit
    stopped it."""
    depth, air, cap = np.zeros(len(C)), np.zeros(len(C)), np.zeros(len(C), bool)
    for p in np.flatnonzero(single):
        yt, ys, ht = P.seat_floor(np.ascontiguousarray(R[p]), np.ascontiguousarray(half[p]), float(C[p, 0]), float(C[p, 2]),
                                  H, ox, oz, tcell, P.SEAT_STEP)
        yl = yt - PIECE_SINK_MAX * ht
        y = min(float(C[p, 1]), max(ys, yl))
        C[p, 1] = y
        depth[p], air[p], cap[p] = max(yt - y, 0.0), max(y - ys, 0.0), yl > ys
    return depth, air, cap



def settle_corrections(placed, R, half, chosen, order, H, ox, oz, tcell, ob_C, ob_R, ob_H, size, seated=None):
    """Make every poured position valid, in place: the pour's floor is sampled at a piece's corners and on 0.25 m
    cells, so on uneven ground an edge or face of a box can reach below the terrain between samples. Here:
      1. any piece with a corner, edge or face centre below the bilinear ground is lifted clear (+5 mm); not the
         seated objects (seated True), which are set into the ground on purpose (pour.seat_floor)
      2. pieces that found no free spot (fallback) are lifted out of any building or object box they overlap
      3. pieces poured later that rest on a lifted piece are lifted with it
    Returns counts and the largest lift."""
    n = len(placed)
    if not n:
        return {"lifted_off_ground": 0, "lifted_off_obstacles": 0, "lifted_with_support": 0, "max_lift_m": 0.0}
    pts = placed[:, None, :] + np.einsum("nij,nkj->nki", R, CHECK_PTS[None] * half[:, None, :])
    gr = FD.bilinear(H, ox, oz, tcell, pts[..., 0].ravel(), pts[..., 2].ravel()).reshape(pts.shape[:2])
    under = (gr - pts[..., 1]).max(1)
    lift = np.where(under > 0, under + 0.005, 0.0)
    if seated is not None:
        lift[seated] = 0.0
    n_ground = int((lift > 0).sum())
    fb = np.flatnonzero(chosen < 0); n_obst = 0
    nbg = int(size / 2.0) + 1
    for _ in range(8):
        if not len(fb) or not len(ob_C):
            break
        pp = placed[fb] + np.stack([np.zeros(len(fb)), lift[fb], np.zeros(len(fb))], 1)
        pen = P.obb_penetration(np.ascontiguousarray(pp), np.ascontiguousarray(R[fb]), np.ascontiguousarray(half[fb]),
                                np.ascontiguousarray(ob_C), np.ascontiguousarray(ob_R), np.ascontiguousarray(ob_H), ox, oz, 2.0, nbg, nbg)
        bad = pen > 0.05
        if not bad.any():
            break
        n_obst += int(bad.sum()); lift[fb[bad]] += pen[bad] + 0.005
    e = np.einsum("nij,nj->ni", np.abs(R), half)
    bot, top = placed[:, 1] - e[:, 1], placed[:, 1] + e[:, 1]
    rank = np.empty(n, np.int64); rank[order] = np.arange(n)
    rmax = float(np.hypot(e[:, 0], e[:, 2]).max())
    carried = P.carry_lifts(np.ascontiguousarray(placed[:, 0]), np.ascontiguousarray(placed[:, 2]), np.ascontiguousarray(e),
                            rank, bot, top, lift, np.flatnonzero(lift > 0).astype(np.int64), rmax, 100)
    placed[:, 1] += lift
    return {"lifted_off_ground": n_ground, "lifted_off_obstacles": n_obst, "lifted_with_support": carried, "max_lift_m": round(float(lift.max()), 3)}


SPAWN_CLEAR_M = 3.0          # poured scrap this close to the player's start (horizontally) is noted, never refused
START_TOL_M = 0.05           # a moved base: the player's start stands this close to its shipped height above the ground
BASE_GROUND_WARN_M = 0.10    # a moved base: its structure's ground may differ this much from the shipped ground (+ lift)


def base_report(bp, base, basepos, start0, H, H0, bil, boxes0, rows, facts, fails, warns):
    """stats "base": where the level put the base and the player's start, read back from the written level2 when the
    base moved (tools/basemove.py), against where the game ships them, with the start's height above the ground.
    Fails the build when the start does not stand on the ground as in the shipped map (START_TOL_M); warns when the
    ground under the base's structure differs from the shipped (BASE_GROUND_WARN_M), or the structure reaches beyond
    the part of the base that must stay on the map (compose.base_limits footprint_r)."""
    R = C.base_limits(base)["footprint_r"]
    d = np.array(bp.delta(), np.float64)
    built = np.asarray(facts.get("base_after", basepos + d), np.float64) if bp.changed else np.asarray(basepos, np.float64)
    start = np.asarray(facts.get("start_after", start0 + d), np.float64) if bp.changed else np.asarray(start0, np.float64)
    xyz = lambda p: {"x": round(float(p[0]), 4), "y": round(float(p[1]), 4), "z": round(float(p[2]), 4)}
    h0 = float(start0[1] - bil(H0, start0[0], start0[2]))
    h1 = float(start[1] - bil(H, start[0], start[2]))
    out = {"moved": bp.moved, "lifted": bp.lifted, "changed": bp.changed, "shipped": xyz(basepos), "built": xyz(built),
           "delta": [bp.dx, bp.lift, bp.dz], "start": dict(xyz(start), height_above_ground=round(h1, 3)),
           "start_shipped": dict(xyz(start0), height_above_ground=round(h0, 3)), "footprint_r": R,
           "outside_objects": [r["object"] for r in rows[1:]], "transforms_moved": int(facts.get("transforms_moved", 0)),
           "read_back": facts.get("read_back", "not moved") if bp.changed else "not moved"}
    if boxes0:
        corners = np.concatenate([c + (SG8 * h) @ Rm.T for c, Rm, h in boxes0])
        reach = float(np.hypot(corners[:, 0] - basepos[0], corners[:, 2] - basepos[2]).max())
        out["structure_reach_m"] = round(reach, 2)
        if bp.changed:
            cen = np.array([c for c, _, _ in boxes0])
            dev = np.abs(bil(H, cen[:, 0] + bp.dx, cen[:, 2] + bp.dz) - (bil(H0, cen[:, 0], cen[:, 2]) + bp.lift))
            out["ground_under_structure_m"] = round(float(dev.max()), 3)
            if dev.max() > BASE_GROUND_WARN_M:
                warns.append(f"the ground under the moved base differs from the shipped base's ground by up to {dev.max():.2f} m "
                             "(a building's foundation may reach into the base plateau)")
            if reach > R:
                warns.append(f"the base's structure reaches {reach:.1f} m from its centre, beyond the {R:g} m the editor keeps on the map")
    if bp.changed and abs(h1 - h0) > START_TOL_M:
        fails.append(f"moving the base: the player's start is {h1:.2f} m above the ground, {h0:.2f} m in the shipped map")
    return out


def base_structure_boxes(g):
    """The base's own solid structure (the Level/Base subtree: house, presses, magnet, power press, floor plates) as
    world boxes (centre, rotation, half extents) for the pour's obstacles: every enabled, non-trigger collider on an
    active object. Box, sphere and capsule colliders as they are; mesh colliders by their mesh's own bounds (a
    hollow mesh such as the house counts as solid, so no scrap is poured inside it)."""
    try:
        root = g.find("Level/Base")
    except KeyError:
        return []
    out = []

    def walk(t, active):
        go = t.m_GameObject.read()
        active = active and bool(go.m_IsActive)
        if active:
            mtx = g.world_matrix(t)
            for c in go.m_Component:
                try:
                    tn = c.component.type.name
                    if tn not in ("BoxCollider", "MeshCollider", "SphereCollider", "CapsuleCollider"):
                        continue
                    d = c.component.read()
                    if getattr(d, "m_IsTrigger", False) or not getattr(d, "m_Enabled", True):
                        continue
                    if tn == "BoxCollider":
                        ctr = np.array([d.m_Center.x, d.m_Center.y, d.m_Center.z]); h = np.array([d.m_Size.x, d.m_Size.y, d.m_Size.z]) / 2
                    elif tn == "MeshCollider":
                        mesh = d.m_Mesh.read() if d.m_Mesh else None
                        if mesh is None:
                            continue
                        a = mesh.m_LocalAABB
                        ctr = np.array([a.m_Center.x, a.m_Center.y, a.m_Center.z]); h = np.array([a.m_Extent.x, a.m_Extent.y, a.m_Extent.z])
                    elif tn == "SphereCollider":
                        ctr = np.array([d.m_Center.x, d.m_Center.y, d.m_Center.z]); h = np.full(3, float(d.m_Radius))
                    else:
                        ctr = np.array([d.m_Center.x, d.m_Center.y, d.m_Center.z]); h = np.full(3, float(d.m_Radius))
                        h[int(d.m_Direction)] = max(float(d.m_Height) / 2, float(d.m_Radius))
                except Exception:
                    continue
                sc = np.linalg.norm(mtx[:3, :3], axis=0)
                if not np.all(sc > 1e-9):
                    continue
                out.append((mtx[:3, :3] @ ctr + mtx[:3, 3], mtx[:3, :3] / sc, np.abs(h) * sc))
        for ch in t.m_Children:
            if ch.path_id in g.transforms:
                walk(g.transforms[ch.path_id][1], active)

    walk(root[1], True)
    return out


def unsupported(pos, R, half, H, in_struct, present, region, cell_of, bil, margin=4, ids=False, count=None):
    """Loose pieces (not part of a structure; of count, if given) within margin cells of region (a boolean grid of
    1 m cells) that are off the ground and rest on no present piece (tools/scrap.py supporters, with the pieces near
    the region as candidates)."""
    from scipy.ndimage import binary_dilation
    j, i = cell_of(pos[:, 0], pos[:, 2])
    near = present & binary_dilation(region, iterations=margin + 4)[j, i]     # candidate supporters
    within = binary_dilation(region, iterations=margin)[j, i]                 # pieces counted
    idx = np.flatnonzero(near)
    if not len(idx):
        return 0
    e = np.einsum("nij,nj->ni", np.abs(R[idx]), half[idx])
    bottom, top = pos[idx, 1] - e[:, 1], pos[idx, 1] + e[:, 1]
    on_ground = (bottom - bil(H, pos[idx, 0], pos[idx, 2])) < 0.5
    st_ = in_struct[idx]
    sup = supporters(pos[idx], bottom, top, np.hypot(e[:, 0], e[:, 2]), stop=on_ground | st_)
    bad = within[idx] & ~on_ground & ~st_ & (sup < 0) & (True if count is None else count[idx])
    return idx[bad] if ids else int(bad.sum())


def preview(path, H, ox, oz, size, tcell, bpos, new_pos, struct_body, nb, active, marks, basepos, name):
    from PIL import Image, ImageDraw
    # the ground's shading is the same arithmetic as the world file's picture (editor/thumbnail.py)
    col = TH.ground(H, tcell, ox, oz, (basepos[0], basepos[2]), (70, 62, 58), (232, 206, 160))
    img = Image.fromarray(np.clip(col, 0, 255).astype(np.uint8)[::-1]).resize((1200, 1200), Image.LANCZOS).convert("RGBA")
    k = img.width / size
    dens, _, _ = np.histogram2d(bpos[:, 2], bpos[:, 0], bins=300, range=[[oz, oz + size], [ox, ox + size]])
    ov = np.zeros((300, 300, 4), np.uint8); ov[..., 0], ov[..., 1], ov[..., 2] = 200, 90, 50
    ov[..., 3] = (np.clip(dens / 12.0, 0, 1) * 150).astype(np.uint8)[::-1]
    img = Image.alpha_composite(img, Image.fromarray(ov).resize(img.size, Image.BILINEAR)).convert("RGB")
    d = ImageDraw.Draw(img)
    for b in range(nb):
        m = struct_body == b
        if not m.any():                                  # unplaced: not drawn
            continue
        x_, y_ = (new_pos[m, 0].mean() - ox) * k, img.height - (new_pos[m, 2].mean() - oz) * k
        d.rectangle([x_ - 4, y_ - 4, x_ + 4, y_ + 4], outline=(255, 255, 0) if active[b] else (255, 255, 255), width=2)
    colors = {"Puzzle": (90, 200, 255), "Relic": (255, 215, 70), "Cranes": (255, 120, 60), "Base": (120, 255, 140)}
    for kind, nm, p in marks + [("Base", "Base", basepos)]:
        x_, y_ = (p[0] - ox) * k, img.height - (p[2] - oz) * k
        r = 10 if kind == "Base" else 6
        d.ellipse([x_ - r, y_ - r, x_ + r, y_ + r], fill=colors[kind], outline=(0, 0, 0), width=2)
    d.text((10, 10), f"{name}: scrap density (red), buildings (yellow = placed, white = untouched)", fill=(255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0))
    img.save(path)


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    opts = dict(a[2:].split("=", 1) for a in argv if a.startswith("--") and "=" in a)
    if len(args) != 2:
        raise SystemExit(__doc__.split("\n\n")[1])
    if opts.get("physics") not in (None, "on", "off"):
        raise SystemExit("--physics takes on or off")
    if opts.get("physics-cache") not in (None, "on", "off"):
        raise SystemExit("--physics-cache takes on or off")
    r = build(args[0], args[1], data_dir=opts.get("data"), pristine_dir=opts.get("pristine"), details=True,
              physics={"on": True, "off": False}.get(opts.get("physics")), physics_cache=opts.get("physics-cache") != "off")
    st = r["stats"]
    for k in ("foundation", "rest", "terrain", "buildings", "scrap", "pour", "pour_corrections", "physics", "settle", "added_cranes", "grid_fidelity", "pieces", "under_terrain", "floating_replay",
              "obstacle_overlap_max_m", "keepout_violations", "outside_region", "ground_contact_placed_buildings", "buried_buildings", "no_contact_buildings", "stay_put",
              "unchanged", "identical_to_pristine"):
        if k in st:
            print(f"{k}: {json.dumps(st[k], default=str)}")
    for w in r["warnings"]:
        print(f"WARNING: {w}")
    if r["fails"]:
        print("FAILED CHECKS:\n  " + "\n  ".join(r["fails"]))
        return 1
    print("all hard checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
