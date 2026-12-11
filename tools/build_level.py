# SPDX-License-Identifier: GPL-3.0-or-later
"""Level builder: game files (level2, sharedassets2.assets) from an editor level folder (levels/<name>/).

Usage: build_level.py <level_dir> <out_dir> [--data=<scrapscrap_Data>] [--pristine=<dir with level2, sharedassets2.assets>]
Game and pristine folders default to editor/config.json (via editor/paths.py). As a library: build(level_dir, out_dir).

What it does
  terrain    the editor's composed heightmap is the source of truth: compose.compose_heightmap, mapped onto the game
             tile as a change (compose.to_tile_heights), then each building's foundation, LOD tables and the
             TerrainHeightmap asset. Nothing terrain-related is written when the level leaves the ground as it was.
  buildings  every building (both baked layers) is a rigid stamp moved to its own x, z, yaw from the level. A building
             that is not moved and whose ground did not change is left exactly as it is. Others get a foundation,
             level setting "foundation" (default "original", untested in game):
               original  the building's own ground relief comes with it (clipped to 2.5 m, feathered), set-in pieces
                         stay in the ground: the contact with the ground is as in the original map
               surface   flat pad, lowest corner just into it, nothing buried
               conform   ground follows the building's underside (tools/foundation.py)
             Loose scrap resting on or inside a building (riders) moves with it.
  objects    puzzles, relics, cranes and safes go to their own x, z, yaw. Height above ground as in the original;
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
             uniform, and is sunk out of sight otherwise.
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
import foundations as FN                                                 # noqa: E402
from foundations import Place                                            # noqa: E402
import paths as EP                                                       # noqa: E402

# The pour, structure and check settings every build uses (tuned on the first pour experiments).
POUR_DEFAULTS = {
    "pour": {"cell": 0.25, "piles": 300, "candidates": 8, "candidate_radius": 0.8, "slope_penalty": 0.5,
             "jitter": 0.1, "nest": 0.0, "thickness": 1.0, "support_quantile": 0.4, "max_climb": 1.5, "rider_ground_tol": 1.0, "keepout_radius": 26.0, "region_margin": 2.0, "poi_pad": 0.15,
             "relic_half": [0.4, 0.4, 0.4], "obstacle_fold": 0.3},
    "structures": {"foundation": "original", "pad_margin": 1.5, "pad_feather": 6.0, "surface_sink": 0.08,
                   "conform_max_slope_deg": 40.0, "conform_clear": 0.03},
    "checks": {"float_gap": 0.3, "under_terrain_fail": 0.10, "obstacle_fail": 0.25, "burial_radius": 1.5},
}

FOUNDATIONS = ("original", "surface", "conform")
DEFAULT_FOUNDATION = "original"
SG8 = FD.SG8
TERRAIN_TOL = 0.02          # m: ground change below this counts as unchanged (1 m grid)
PARITY_WARN, PARITY_FAIL = 0.05, 0.25  # m: editor terrain vs the heights written (terrain_parity)
CHANGE_DILATE = 2.0         # m: scrap within this distance of a change is re-poured
CLIFF_KEEP = 0.25           # m: cliffs stay put when the ground near them changed less than this
ADDED_ROOT_LIFT, ADDED_PAD_LIFT = -0.34, -0.04   # added cranes: tower foot and pad height to the ground (editor schema)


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


def build(level_dir, out_dir, data_dir=None, pristine_dir=None, log=print, images=True, finish=None):
    """Build game files for an editor level, atomically. Returns dict(ok, fails, warnings, stats, out[, crashed,
    error, traceback]).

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
    try:
        r = _build(level_dir, work, data_dir=data_dir, pristine_dir=pristine_dir, log=log, images=images)
        r["out"] = str(out_dir)
        if finish:
            finish(work, r)
    except Exception as e:                              # noqa: BLE001 (returned to the caller, never half written)
        tb = traceback.format_exc()
        log(tb)
        shutil.rmtree(work, ignore_errors=True)
        return {"ok": False, "crashed": True, "fails": [f"the builder stopped with an error ({type(e).__name__}: {e}); "
                                                         "nothing was written and the previous build is unchanged"],
                "warnings": [], "stats": {}, "out": str(out_dir), "error": f"{type(e).__name__}: {e}", "traceback": tb}
    import gc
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


def _build(level_dir, out_dir, data_dir=None, pristine_dir=None, log=print, images=True):
    """The build itself (see build()). Writes into out_dir:
    level2, sharedassets2.assets, stats.json, level_used.json and (images=True) preview.png."""
    t_start = time.time()
    level_dir, out_dir = Path(level_dir), Path(out_dir)
    data_dir = Path(data_dir) if data_dir else EP.game_data_dir()
    src = Path(pristine_dir) if pristine_dir else EP.pristine_dir()
    fails, warns = [], []
    stats = {"level": level_dir.name}

    def done(ok):
        stats["fails"], stats["warnings"] = fails, warns
        stats["seconds"] = round(time.time() - t_start, 1)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "stats.json").write_text(json.dumps(stats, indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)), encoding="utf-8")
        return {"ok": ok and not fails, "fails": fails, "warnings": warns, "stats": stats, "out": str(out_dir)}

    import gamefiles
    try:
        stats["game_build"] = gamefiles.check_platform(data_dir, src)    # originals and game must be one platform
    except ValueError as e:
        fails.append(str(e))
        return done(False)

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
    if sculpt is not None:                               # files saved by older editors may hold runaway sculpting
        import worldfile as W_
        sc_ = np.asarray(sculpt, dtype=np.float64)
        worst_ = float(np.abs(np.nan_to_num(sc_, nan=np.inf)).max()) if sc_.size else 0.0
        if worst_ > W_.SCULPT_ABS:
            fails.append(f"the sculpting changes the ground by up to {worst_:.0f} m, more than the {W_.SCULPT_LIMIT:.0f} m the editor "
                         "allows; open the level in the editor (it limits the sculpting), use Reset sculpting in Validation, save, "
                         "and build again")
            return done(False)
    settings = doc.get("settings") or {}
    foundation = settings.get("foundation") or DEFAULT_FOUNDATION
    if foundation not in FOUNDATIONS:
        fails.append(f"unknown foundation mode {foundation!r} (use one of {', '.join(FOUNDATIONS)})")
        return done(False)
    PP, SP, CK = POUR_DEFAULTS["pour"], POUR_DEFAULTS["structures"], POUR_DEFAULTS["checks"]
    stats["foundation"] = foundation
    rng = np.random.default_rng([int(doc.get("terrain", {}).get("seed", 1) or 1), 7])
    composed = C.compose_heightmap(doc, sculpt=sculpt, base=base, level_dir=level_dir, foundations=False).astype(np.float64)
    D = composed - base.H0
    composed = np.where(np.abs(D) < 1e-3, base.H0, composed)       # float noise is not a change
    scrap0 = base.grid("scrap.f32").astype(np.float64)
    pg = scrap0.copy() if pourg is None else np.clip(np.nan_to_num(pourg.astype(np.float64)), 0, None)
    econ = base.meta["economy"]

    log(f"loading game files from {EP.display(src)}")
    g = Game(str(data_dir), str(src))
    core = g.core()
    res, tcell = core.res, float(core.scale[0])
    ox, oz = float(core.origin[0]), float(core.origin[2])
    H0 = core.world_heights().astype(np.float64)
    xs = ox + np.arange(res) * tcell; zs = oz + np.arange(res) * tcell
    X, Z = np.meshgrid(xs, zs)
    basepos = g.world_pos(g.find("Level/Base")[1])
    pivot = basepos[[0, 2]]

    def bil(A, x, z):
        return FD.bilinear(A, ox, oz, tcell, x, z)

    def ext(R, h):
        return np.einsum("nij,nj->ni", np.abs(R), h)

    Hc = C.to_tile_heights(composed, base, H0, (ox, oz), tcell)
    H = Hc.copy()

    # ---------------------------------------------------------------- baked layers, buildings, riders, safes
    bd = FN.building_bodies(g, H0, ox, oz, tcell)
    bl, lay, idx, keys, pos0, rot0, half, R0 = (bd[k] for k in ("bl", "lay", "idx", "keys", "pos0", "rot0", "half", "R0"))
    struct_body, bodies = bd["struct_body"], bd["bodies"]
    abuf, find_asset, bw_obj, sup = bd["abuf"], bd["find_asset"], bd["bw_obj"], bd["sup"]
    n_all = len(pos0)
    nb = len(bodies)
    missing = [b for b in bodies if b not in base.objects]
    assert not missing, f"buildings not in the editor base data: {missing[:5]}"
    in_struct = struct_body >= 0
    safe_ids = {int(o["key"]): o["id"] for o in base.meta["objects"] if o["kind"] == "safe"}
    is_safe = (lay == 0) & np.isin(keys, list(safe_ids))
    budget_mask = (lay == 0) & ~in_struct & ~is_safe
    n_budget = int(budget_mask.sum())
    assert n_budget == econ["loose_pieces"], f"loose pieces {n_budget} != editor base {econ['loose_pieces']}"

    e0, bottom0, top0, g0 = bd["e0"], bd["bottom0"], bd["top0"], bd["g0"]
    FN.add_riders(bd, budget_mask)
    riders, body = bd["riders"], bd["body"]

    objs = doc.get("objects") or {}
    place = {oid: Place(bo, objs.get(oid, bo)) for oid, bo in base.objects.items()}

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
                          "moved": int(sum(place[bodies[b]].moved for b in range(nb))), "untouched": int((~active).sum())}
    c_old = B.c_old
    assert np.array_equal(B.tile, H0) and B.tile_geo == (ox, oz, tcell)
    H = est["tile"].copy()
    conform_shift = getattr(fplan, "conform_shift", None)
    conform_shift = np.zeros(nb) if conform_shift is None else conform_shift
    if getattr(fplan, "stats", None):
        stats["conform"] = fplan.stats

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
    pmsg = f"the editor's terrain and the build's differ by up to {parity['max_m']:.2f} m (at x {parity['at'][0]:.0f}, z {parity['at'][1]:.0f})"
    if parity["max_m"] > PARITY_FAIL:
        fails.append(f"{pmsg}; limit {PARITY_FAIL} m")
    elif parity["max_m"] > PARITY_WARN:
        warns.append(pmsg)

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
    crane_boxes = []
    for ci, item in enumerate(cranes):
        crane_boxes += [(c, R, h, ci) for c, R, h in collider_boxes(item)]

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
                                   as_shipped=not (pl.moved or pad_moved))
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
        """New y for a point that stood on a body, or None if it is no longer over that body."""
        if tag[0] == "struct":
            b = tag[1]
            return float(body_tf(b, w)[1]) if inside_building(b, pl.nx, pl.nz) else None
        cw = crane_tf[tag[1]][1]
        return float(crane_map(tag[1], w)[1]) if np.hypot(pl.nx - cw[0], pl.nz - cw[2]) <= 6.0 else None

    def host_changed(tag):
        return (tag[0] == "struct" and active[tag[1]]) or (tag[0] == "crane" and crane_tf[tag[1]][2].moved)

    rh = np.array(PP["relic_half"], float)
    pz_boxes, rl_boxes = [], []
    pending_relics = []                                  # loose relics that may need pouring: (item, oid, w, pl)
    for kind, group in (("puzzle", puzzles), ("relic", relics)):
        for item in group:
            oid = f"{kind}:{gname(item)}"; pl = place[oid]
            w = g.world_pos(item[1])
            tag = attach(w)
            if kind == "relic" and tag is None:
                pending_relics.append((item, oid, w, pl)); continue
            if tag is not None:
                y = place_on_host(tag, w, pl)
                how = f"on {tag[0]} {bodies[tag[1]] if tag[0] == 'struct' else gname(cranes[tag[1]])}"
                if y is None:                            # off its building: on the ground
                    if kind == "puzzle":
                        bx = collider_boxes(item)
                        lowest = min((c + (SG8 * h) @ R.T)[:, 1].min() for c, R, h in bx) if bx else w[1]
                        y = float(bil(H, pl.nx, pl.nz)) + (w[1] - lowest)
                    else:
                        y = float(bil(H, pl.nx, pl.nz)) + rh[1]
                    how = "ground (left its building)"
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
    for s in np.flatnonzero(is_safe):
        oid = safe_ids[int(keys[s])]; pl = place[oid]
        tag = attach(pos0[s])
        if tag is not None:
            y = place_on_host(tag, pos0[s], pl)
            if y is not None:
                if pl.moved or host_changed(tag):
                    new_pos[s] = [pl.nx, y, pl.nz]; new_rot[s] = pl.q(rot0[s])
                    changed_spots += [(pos0[s, 0], pos0[s, 2], 0.8), (pl.nx, pl.nz, 0.8)]
                    obj_rows.append((oid, f"on {tag[0]}"))
                continue
        pending_safes.append((s, oid, pl))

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

    # scrap that stays: loose pieces (and riders of untouched buildings) away from every change, and whose support
    # chain stays too
    pour_m = np.zeros(n_all, bool)
    jj, ii = cell_of(pos0[:, 0], pos0[:, 2])
    pour_m[budget_mask & ~riders] = chg_d[jj, ii][budget_mask & ~riders]
    pour_m |= demote
    moved_support = act_piece | pour_m
    for _ in range(200):
        add = budget_mask & ~pour_m & ~travel & (sup >= 0) & moved_support[np.maximum(sup, 0)]
        if not add.any(): break
        pour_m |= add; moved_support |= add
    kept = budget_mask & ~pour_m & ~travel

    # target counts per cell, as integers with the exact total
    total = float(pg.sum())
    if int(round(total)) != n_budget:
        fails.append(f"the pour grid holds {total:,.1f} pieces but the map has {n_budget:,} loose pieces "
                     f"({'remove' if total > n_budget else 'pour'} {abs(round(total) - n_budget):,} more in the editor until it shows 0 remaining); nothing was written")
        return done(False)
    Tn = np.zeros((N, N), np.int64)
    Tn[~grid_changed] = np.round(scrap0[~grid_changed]).astype(np.int64)
    v = pg[grid_changed]; fl = np.floor(v).astype(np.int64); fr = v - fl
    k = n_budget - int(Tn.sum()) - int(fl.sum())
    if k > 0:
        add = np.argsort(-fr, kind="stable")[:k]; fl[add] += 1
        k -= len(add)
        while k > 0:                                     # (only if fractions ran out) largest cells take the rest
            add = np.argsort(-v, kind="stable")[:k]; fl[add] += 1; k -= len(add)
    elif k < 0:
        cand_ = np.flatnonzero(fl > 0); take = cand_[np.argsort(fr[cand_], kind="stable")][:-k]; fl[take] -= 1
    Tn[grid_changed] = fl
    assert Tn.sum() == n_budget and (Tn >= 0).all()
    Kc = np.zeros((N, N), np.int64)
    np.add.at(Kc, (jj[kept], ii[kept]), 1)
    tj, ti = cell_of(new_pos[travel, 0], new_pos[travel, 2])
    np.add.at(Kc, (tj, ti), 1)
    cnt = (Tn - Kc).ravel()
    deficit = int(-cnt[cnt < 0].sum())
    if deficit:                                          # travelling riders landed where the grid has less scrap
        cells_xy = np.stack(np.unravel_index(np.arange(N * N), (N, N)), 1).astype(float)
        for c_ in np.flatnonzero(cnt < 0):
            need = -cnt[c_]; cnt[c_] = 0; kq = 16
            while need > 0:
                posc = np.flatnonzero(cnt > 0)
                _, nn = cKDTree(cells_xy[posc]).query(cells_xy[c_], k=min(kq, len(posc)))
                for q_ in np.atleast_1d(posc[nn]):
                    t_ = min(need, cnt[q_]); cnt[q_] -= t_; need -= t_
                    if need == 0: break
                kq *= 4
    Q = np.flatnonzero(pour_m)
    assert cnt.sum() == len(Q), f"pour slots {cnt.sum()} != pieces to pour {len(Q)}"

    # assign: own cell first, then recursive bisection for the rest
    cq = jj[Q] * N + ii[Q]
    o_ = np.argsort(cq, kind="stable"); cs = cq[o_]
    first = np.r_[0, np.flatnonzero(np.diff(cs)) + 1]
    rank = np.arange(len(cs)) - np.repeat(first, np.diff(np.r_[first, len(cs)]))
    ident = np.zeros(len(Q), bool); ident[o_] = rank < cnt[cs]
    rem = cnt.copy(); np.subtract.at(rem, cq[ident], 1)
    tgt = pos0[Q][:, [0, 2]].copy()
    rest = np.flatnonzero(~ident)
    if len(rest):
        slots = np.repeat(np.arange(N * N), rem)
        sxz = np.stack([gx0 + slots % N + 0.5, gz0 + slots // N + 0.5], 1)
        perm = match_bisect(pos0[Q[rest]][:, [0, 2]], sxz)
        tgt[rest] = sxz[perm] + rng.uniform(-0.45, 0.45, (len(rest), 2))
    stats["scrap"] = {"loose_pieces": n_budget, "kept_in_place": int(kept.sum()), "riders_travelling": int(travel.sum()),
                      "poured": int(len(Q)), "poured_in_own_cell": int(ident.sum()), "poured_matched_to_new_cells": int(len(rest)),
                      "rider_deficit_moved_to_nearby_cells": deficit, "changed_area_m2": int(chg_d.sum()),
                      "mode": "partial (unchanged regions kept)" if kept.any() else "full re-pour"}

    any_change = terrain_changed or active.any() or bool(obj_rows) or len(Q) or pour_relics or pour_safes or add_specs
    if not any_change:
        out_dir.mkdir(parents=True, exist_ok=True)
        g.write(str(out_dir))
        same = {n: file_sha(out_dir / n) == file_sha(src / n) for n in (SCENE, ASSETS)}
        stats["unchanged"] = True; stats["identical_to_pristine"] = same
        if not all(same.values()):
            fails.append("unchanged level, but the written files differ from the pristine ones")
        log("level is unchanged: files are copies of the pristine ones")
        (out_dir / "level_used.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
        return done(True)
    stats["unchanged"] = False

    # ---------------------------------------------------------------- pour surfaces and the pour
    cell = float(PP["cell"])
    gn = int(round(core.size / cell))
    T = np.full((gn, gn), -P.BIG)
    for a in (0, 0.5, 1):
        for b_ in (0, 0.5, 1):
            sx, sz = np.meshgrid(ox + (np.arange(gn) + a) * cell, oz + (np.arange(gn) + b_) * cell)
            T = np.maximum(T, bil(H, sx, sz))
    T_ground = T.copy()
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
    rigid_now = (body >= 0) & ~demote
    pour_safe_idx = np.array([s for s, _, _ in pour_safes], int)
    kept_safes = is_safe.copy(); kept_safes[pour_safe_idx] = False
    R_new = rot_rows(new_rot)
    ob = [(new_pos[rigid_now], R_new[rigid_now], half[rigid_now])]
    ob.append((new_pos[kept_safes], R_new[kept_safes], half[kept_safes]))
    cbx = [(crane_map(ci, c), crane_tf[ci][2].R @ R, h) for c, R, h, ci in crane_boxes] + added_boxes
    for grp in (cbx, pz_boxes, rl_boxes):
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
    S = np.maximum(T_ground, S_kept)

    # pour list: scrap, then loose relics and safes forced to their own spot
    K = int(PP["candidates"]); n_q = len(Q)
    jit = np.clip(rng.normal(0, float(PP["jitter"]), (n_q, 2)), -2 * float(PP["jitter"]), 2 * float(PP["jitter"]))
    kk = np.arange(1, K); rad = float(PP["candidate_radius"]) * np.sqrt(kk / max(K - 1, 1))
    th = kk * 2.39996323 + rng.uniform(0, 2 * np.pi, (n_q, 1))
    cand_q = np.concatenate([jit[:, None, :], jit[:, None, :] + np.stack([rad * np.cos(th), rad * np.sin(th)], -1)], 1)
    nr, ns = len(pour_relics), len(pour_safes)
    f_R = [pl.R for _, _, _, pl in pour_relics] + [rot_rows(pl.q(rot0[s])[None])[0] for s, _, pl in pour_safes]
    f_H = [rh] * nr + [half[s] for s, _, _ in pour_safes]
    f_T = [(pl.nx, pl.nz) for _, _, _, pl in pour_relics] + [(pl.nx, pl.nz) for _, _, pl in pour_safes]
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
    placed = np.zeros((n_tot, 3)); chosen = np.zeros(n_tot, np.int64)
    t_pour = 0.0
    if n_tot:
        ox_, oy_, oz_ = np.zeros(n_tot), np.zeros(n_tot), np.zeros(n_tot); ok_ = np.zeros(n_tot, np.int64)
        t0 = time.time()
        log(f"pouring {n_q:,} pieces, {nr} relics, {ns} safes")
        P.pour(np.ascontiguousarray(allR[order]), np.ascontiguousarray(allH[order]), allT[order, 0].copy(), allT[order, 1].copy(),
               np.ascontiguousarray(allC[order]), allN[order], allNest[order], allThick[order], allQuant[order], allKeep[order], T_ground, TS, S, OLO, OHI,
               ox, oz, cell, float(pivot[0]), float(pivot[1]), keep_r, float(PP["slope_penalty"]), float(PP["max_climb"]), region.astype(np.uint8), ox_, oy_, oz_, ok_)
        t_pour = time.time() - t0
        placed[order] = np.stack([ox_, oy_, oz_], 1); chosen[order] = ok_
        stats["pour_corrections"] = settle_corrections(placed, allR, allH, chosen, order, H, ox, oz, tcell, ob_C, ob_R, ob_H, float(core.size))
    new_pos[Q] = placed[:n_q]; new_rot[Q] = rot0[Q]
    for k_, (item, oid, w, pl) in enumerate(pour_relics):
        p = placed[n_q + k_]
        g.set_world_pos(item, p)
        if abs(pl.dyaw) > 1e-6: turn(g, item, pl.dyaw)
        marks.append(("Relic", gname(item), p)); obj_rows.append((oid, "poured with the scrap"))
    for k_, (s, oid, pl) in enumerate(pour_safes):
        new_pos[s] = placed[n_q + nr + k_]; new_rot[s] = pl.q(rot0[s]); obj_rows.append((oid, "poured with the scrap"))
    stats["pour"] = {"seconds": round(t_pour, 2), "escaped": int((chosen >= 100).sum()), "fallback": int((chosen == -1).sum()),
                     "no_free_spot_rest_on_obstacle_top": int((chosen == -2).sum()), "relics_poured": nr, "safes_poured": ns}
    stats["objects"] = {"changed": len(obj_rows), "rows": [{"id": a, "placed": b} for a, b in obj_rows]}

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
    cliffs = {"kept": 0, "moved_with_ground": 0, "sunk": 0}
    cliff_rows = []                                       # per cliff: name, where it is (its spline), what was done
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
        except Exception:                                # no mesh data: judge by its position, 40 m around
            c0 = g.world_pos(t); gx_, gz_ = np.meshgrid(np.linspace(-40, 40, 17), np.linspace(-40, 40, 17))
            vw = np.stack([c0[0] + gx_.ravel(), np.zeros(gx_.size), c0[2] + gz_.ravel()], 1)
        vi = np.clip(np.round((vw[:, 0] - ox) / tcell).astype(int), 0, res - 1); vj = np.clip(np.round((vw[:, 2] - oz) / tcell).astype(int), 0, res - 1)
        hi_, lo_ = dH_hi[vj, vi], dH_lo[vj, vi]
        c0_, cn_ = g.world_pos(t), gname(item)
        if max(hi_.max(), -lo_.min()) <= CLIFF_KEEP:
            cliffs["kept"] += 1; act_, dy_ = "kept", 0.0
        elif hi_.max() - lo_.min() <= 2 * CLIFF_KEEP:
            dy_ = float(np.median((hi_ + lo_) / 2))
            g.set_world_pos(item, g.world_pos(t) + np.array([0, dy_, 0])); cliffs["moved_with_ground"] += 1; act_ = "moved_with_ground"
        else:
            g.set_world_pos(item, g.world_pos(t) + np.array([0, -150.0, 0])); cliffs["sunk"] += 1; act_, dy_ = "sunk", -150.0
        sp_ = cliff_at.get(cn_)
        cliff_rows.append({"name": cn_, "action": act_, "dy": round(dy_, 3),
                           "centre": [round(float(sp_[:, 0].mean()), 2), round(float(sp_[:, 2].mean()), 2)] if sp_ is not None else None,
                           "judged_at": [round(float(np.median(vw[:, 0])), 2), round(float(np.median(vw[:, 2])), 2)],
                           "ground_change": [round(float(lo_.min()), 3), round(float(hi_.max()), 3)]})
    stats["stay_put"] = {"draped": draped, "cliffs": cliffs}
    stats["cliffs"] = cliff_rows

    # ---------------------------------------------------------------- write
    for li, L in enumerate(bl.layers):
        m = lay == li
        L.rec["pos"][idx[m]] = new_pos[m].astype("<f4")
        L.rec["rot"][idx[m]] = new_rot[m].astype("<f4")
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
    log(f"wrote {EP.display(out_dir)}; checking")

    # ---------------------------------------------------------------- checks, on the files read back
    for n_ in (SCENE, ASSETS):                           # level2 grows when cranes are added (re-saved by UnityPy)
        if (src / n_).stat().st_size != (out_dir / n_).stat().st_size and not (n_ == SCENE and add_specs):
            fails.append(f"{n_} changed size")
    if crane_changed or add_specs:                       # crane geometry, read back from the written level2
        _, S2 = crane_place.scene_env(data_dir, out_dir)
        stats["cranes"] = crane_place.geometry_rows(S2, ground)
        for line in crane_place.format_rows(stats["cranes"]):
            log(line)
        for r_ in stats["cranes"]:                       # every price the level sets, read back from the written file
            if r_["name"] in want_price and (r_["power_cost"], r_["ram_cost"]) != tuple(want_price[r_["name"]]):
                fails.append(f"crane {r_['name']}: price reads back as {r_['power_cost']} power, {r_['ram_cost']} RAM, "
                             f"not the {want_price[r_['name']][0]} power, {want_price[r_['name']][1]} RAM the level sets")
        stats["crane_prices"] = {"set": len(want_price), "read_back_ok": all(
            (r_["power_cost"], r_["ram_cost"]) == tuple(want_price[r_["name"]]) for r_ in stats["cranes"] if r_["name"] in want_price)}
        del S2

    class _Raw:
        def __init__(self, path):
            with open(path, "rb") as f:
                f.seek(bw_obj.byte_start); self.raw = {ASSETS: bytearray(f.read(bw_obj.byte_size))}

    class _Obj:
        byte_start, byte_size = 0, bw_obj.byte_size
    back = BakedLayers(_Raw(out_dir / ASSETS), _Obj())
    pristine = BakedLayers(_Raw(src / ASSETS), _Obj())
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
    bpos = np.concatenate([L.rec["pos"] for L in back.layers]).astype(np.float64)
    brot = np.concatenate([L.rec["rot"] for L in back.layers]).astype(np.float64)
    bR = rot_rows(brot); be = ext(bR, half)
    moved_pieces = int((np.abs(bpos - pos0).max(1) > 1e-5).sum())
    stats["pieces"] = {"total": n_all, "moved": moved_pieces, "unchanged": n_all - moved_pieces,
                       "bytes_outside_pos_rot_changed": other}

    # scrap where the grid asked for it
    fj, fi = cell_of(bpos[budget_mask, 0], bpos[budget_mask, 2])
    got = np.zeros((N, N), np.int64); np.add.at(got, (fj, fi), 1)
    blk = lambda A: A.reshape(N // 5, 5, N // 5, 5).sum((1, 3))
    diff1, diff5 = np.abs(got - Tn), np.abs(blk(got) - blk(Tn))
    stats["grid_fidelity"] = {"pieces_in_grid": int(got.sum()), "target": n_budget,
                              "misplaced_share_1m": float(diff1.sum() / 2 / n_budget), "misplaced_share_5m": float(diff5.sum() / 2 / n_budget)}
    if int(got.sum()) != n_budget:
        fails.append(f"scrap count on the tile is {int(got.sum())}, expected {n_budget}")

    pq = np.concatenate([Q, pour_safe_idx]).astype(int)
    if len(pq):
        lp, lR, lh, le = bpos[pq], bR[pq], half[pq], be[pq]
        corners = lp[:, None, :] + np.einsum("nij,nkj->nki", lR, SG8[None] * lh[:, None, :])
        depth = (bil(H, corners[..., 0].ravel(), corners[..., 2].ravel()).reshape(-1, 8) - corners[..., 1]).max(1)
        stats["under_terrain"] = {"below_0.10": int((depth > 0.10).sum()), "max": float(depth.max())}
        ch_pq = np.concatenate([chosen[:n_q], chosen[n_q + nr:]])
        worst = np.argsort(-depth)[:5]
        gzz, gxx = np.gradient(H, tcell)
        stats["under_terrain"]["worst"] = [{"piece": int(pq[k]), "key": int(keys[pq[k]]), "depth": round(float(depth[k]), 3), "pour_code": int(ch_pq[k]),
                                            "pos": np.round(lp[k], 2).tolist(), "half": np.round(lh[k], 2).tolist(),
                                            "ground_slope_deg": round(float(np.degrees(np.arctan(np.hypot(bil(gxx, lp[k, 0], lp[k, 2]), bil(gzz, lp[k, 0], lp[k, 2]))))), 1)}
                                           for k in worst]
        if (depth > CK["under_terrain_fail"]).any():
            fails.append(f"under terrain: {int((depth > CK['under_terrain_fail']).sum())} poured pieces have a corner more than {CK['under_terrain_fail']} m below ground")
        d_new = np.hypot(lp[:, 0] - pivot[0], lp[:, 2] - pivot[1])
        kbad = int(((d_new < keep_r) & ~np.concatenate([allKeep[:n_q], allKeep[n_q + nr:]])).sum())
        stats["keepout_violations"] = kbad
        if kbad: fails.append(f"keepout: {kbad} poured pieces inside the base radius")
        outside = ~region[np.clip((lp[:, 2] - oz).astype(int), 0, region.shape[0] - 1), np.clip((lp[:, 0] - ox).astype(int), 0, region.shape[1] - 1)]
        stats["outside_region"] = int(outside.sum())
        if outside.any(): fails.append(f"region: {int(outside.sum())} poured pieces outside the painted scrap area")
        allP = np.concatenate([bpos[Q], placed[n_q:n_q + nr], bpos[pour_safe_idx]])
        allRR = np.concatenate([bR[Q], allR[n_q:n_q + nr], bR[pour_safe_idx]])
        gap, gapT = P.replay_gaps(np.ascontiguousarray(allP[order]), np.ascontiguousarray(allRR[order]), np.ascontiguousarray(allH[order]),
                                  allThick[order], np.maximum(T, S_kept), OLO, OHI, ox, oz, cell)
        fl_ = (gap > CK["float_gap"]) & (gapT > CK["float_gap"])
        stats["floating_replay"] = int(fl_.sum())
        if fl_.any(): fails.append(f"floating: {int(fl_.sum())} poured pieces rest more than {CK['float_gap']} m above the replayed surface")
        nbg = int(core.size / 2.0) + 1
        pen = P.obb_penetration(np.ascontiguousarray(lp), np.ascontiguousarray(lR), np.ascontiguousarray(lh),
                                np.ascontiguousarray(ob_C), np.ascontiguousarray(ob_R), np.ascontiguousarray(ob_H), ox, oz, 2.0, nbg, nbg)
        stats["obstacle_overlap_max_m"] = float(pen.max()) if len(pen) else 0.0
        if (pen > CK["obstacle_fail"]).any():
            fails.append(f"obstacles: {int((pen > CK['obstacle_fail']).sum())} poured pieces overlap a building or object by more than {CK['obstacle_fail']} m")
        stats["poured_top_above_ground_p50_p99_max"] = np.percentile(lp[:, 1] + le[:, 1] - bil(H, lp[:, 0], lp[:, 2]), [50, 99, 100]).round(2).tolist()

    sp_ = np.flatnonzero(in_struct)
    def contact(P_, R_, Hg, sel):
        lo_, hi_ = FD.corner_gaps(P_[sel], R_[sel], half[sel], Hg, ox, oz, tcell)
        touch = (lo_ <= 0.1) & (hi_ > 0)
        per = np.bincount(struct_body[sel][touch], minlength=nb)
        act_ = active[np.unique(struct_body[sel])]
        return {"touch_or_cross": int(touch.sum()), "fully_buried": int((hi_ <= 0).sum()), "deepest_corner_m": round(float(lo_.min()), 3),
                "buildings_with_no_contact": int((per[np.unique(struct_body[sel])] == 0).sum()), "buildings": int(len(act_))}, lo_
    if active.any():
        sel = sp_[active[struct_body[sp_]]]
        c0, _ = contact(pos0, R0, H0, sel); c1, lo1 = contact(bpos, bR, H, sel)
        stats["ground_contact_placed_buildings"] = {"original": c0, "build": c1}
        fsel = placed_b[struct_body[sel]]                # buildings that got a foundation (follow ones keep their depth)
        if foundation in ("surface", "conform") and fsel.any() and lo1[fsel].min() < -(float(SP["surface_sink"]) + 0.15):
            fails.append(f"{foundation} foundation: a building piece reaches {-lo1[fsel].min():.2f} m into the ground")
        if c1["buildings_with_no_contact"]:
            warns.append(f"{c1['buildings_with_no_contact']} placed buildings have no piece touching the ground")
    # untouched buildings whose ground a neighbour's foundation changed
    touched = 0
    for b in np.flatnonzero(~active):
        m = struct_body == b
        if np.abs(bil(H, pos0[m, 0], pos0[m, 2]) - g0[m]).max() > 0.05: touched += 1
    if touched:
        warns.append(f"{touched} untouched buildings had their ground changed by a neighbour's foundation")
    stats["buildings"]["untouched_with_ground_changed"] = touched
    if stats["pour"]["no_free_spot_rest_on_obstacle_top"]:
        warns.append(f"{stats['pour']['no_free_spot_rest_on_obstacle_top']} poured pieces found no free spot near their target and rest on top of a building or object")

    if images:
        try:
            preview(out_dir / "preview.png", H, ox, oz, float(core.size), tcell, bpos, new_pos, struct_body, nb, active, marks, basepos, level_dir.name)
        except Exception as ex:                          # an image must never fail a build
            warns.append(f"preview image not written: {ex}")
    log(f"done in {time.time() - t_start:.0f} s, {'all checks passed' if not fails else str(len(fails)) + ' checks failed'}")
    return done(True)


CHECK_PTS = np.concatenate([FD.GUARD_PTS, np.vstack([np.eye(3), -np.eye(3)])])   # corners, edge and face centres


def settle_corrections(placed, R, half, chosen, order, H, ox, oz, tcell, ob_C, ob_R, ob_H, size):
    """Make every poured position valid, in place: the pour's floor is sampled on 0.25 m cells, so on very steep
    ground a turned box's corner can reach a cell it did not test and end up below the terrain. Here:
      1. any piece with a corner, edge or face centre below the bilinear ground is lifted clear (+5 mm)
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
    from scipy.spatial import cKDTree
    tree = cKDTree(placed[:, [0, 2]]); rmax = float(np.hypot(e[:, 0], e[:, 2]).max())
    carried = 0
    front = np.flatnonzero(lift > 0)
    for _ in range(100):                                  # carry lifts up through the pieces resting on them
        nxt = []
        for q in front:
            for p in tree.query_ball_point(placed[q, [0, 2]], float(np.hypot(e[q, 0], e[q, 2])) + rmax):
                if rank[p] <= rank[q] or abs(placed[p, 0] - placed[q, 0]) > e[p, 0] + e[q, 0] or abs(placed[p, 2] - placed[q, 2]) > e[p, 2] + e[q, 2]:
                    continue
                if top[q] - 0.3 <= bot[p] + lift[p] < top[q] + lift[q] and lift[p] < lift[q]:
                    if lift[p] == 0: carried += 1
                    lift[p] = lift[q]; nxt.append(p)
        if not nxt:
            break
        front = np.unique(nxt)
    placed[:, 1] += lift
    return {"lifted_off_ground": n_ground, "lifted_off_obstacles": n_obst, "lifted_with_support": carried, "max_lift_m": round(float(lift.max()), 3)}


def preview(path, H, ox, oz, size, tcell, bpos, new_pos, struct_body, nb, active, marks, basepos, name):
    from PIL import Image, ImageDraw
    gz_, gx_ = np.gradient(H, tcell)
    nrm = np.stack([-gx_, np.ones_like(H), -gz_], -1); nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    light = np.array([-0.5, 0.7, 0.5]); light /= np.linalg.norm(light)
    lit = np.clip(nrm @ light, 0, 1)
    lo, hi = np.percentile(H, 1), np.percentile(H, 99)
    t = np.clip((H - lo) / (hi - lo), 0, 1)[..., None]
    col = np.array([70, 62, 58.]) + (np.array([232, 206, 160.]) - np.array([70, 62, 58.])) * t
    img = Image.fromarray(np.clip(col * (0.35 + 0.75 * lit[..., None]), 0, 255).astype(np.uint8)[::-1]).resize((1200, 1200), Image.LANCZOS).convert("RGBA")
    k = img.width / size
    dens, _, _ = np.histogram2d(bpos[:, 2], bpos[:, 0], bins=300, range=[[oz, oz + size], [ox, ox + size]])
    ov = np.zeros((300, 300, 4), np.uint8); ov[..., 0], ov[..., 1], ov[..., 2] = 200, 90, 50
    ov[..., 3] = (np.clip(dens / 12.0, 0, 1) * 150).astype(np.uint8)[::-1]
    img = Image.alpha_composite(img, Image.fromarray(ov).resize(img.size, Image.BILINEAR)).convert("RGB")
    d = ImageDraw.Draw(img)
    for b in range(nb):
        m = struct_body == b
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
    r = build(args[0], args[1], data_dir=opts.get("data"), pristine_dir=opts.get("pristine"))
    st = r["stats"]
    for k in ("foundation", "terrain", "buildings", "scrap", "pour", "pour_corrections", "added_cranes", "grid_fidelity", "pieces", "under_terrain", "floating_replay",
              "obstacle_overlap_max_m", "keepout_violations", "outside_region", "ground_contact_placed_buildings", "stay_put", "unchanged", "identical_to_pristine"):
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
