# SPDX-License-Identifier: GPL-3.0-or-later
"""Extract everything the level editor needs from the pristine game files into the base cache folder.

Reads the pristine level2 and sharedassets2.assets (config pristine_dir) plus read-only files from the game data
folder (config game_data_dir). Writes only into the base cache folder (config base_cache_dir, default editor/data/base).

Outputs (all grids are 600 x 600 float32, little endian, row-major [z][x], cell (j, i) centred at
x = X0 + i + 0.5, z = Z0 + j + 0.5, with X0, Z0 the gameplay tile origin):
  height.f32     original ground height of the gameplay tile, world metres
  scrap.f32      original loose scrap, pieces per 1 m cell (pieces per m2)
  pileh.f32      original measured pile height above ground per cell (max piece top minus ground), metres
  shapes.npz     the collision box of each piece template, for the build's geometry (tools/shapes.py)
  meta.json      grid, base, placeable objects, piles, economy and calibration numbers

Usage: python -I editor/export_base.py [--data <game data folder>] [--src <pristine folder>] [--out <folder>]
"""
import argparse
import collections, json, struct, sys, time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402
import gamefiles  # noqa: E402
import cliffs  # noqa: E402

paths.tools_on_path()
from ss import Game, ASSETS  # noqa: E402
from scrap import BakedWorld, rot_rows  # noqa: E402
import shapes as SH  # noqa: E402
import foundation as FD  # noqa: E402

N = 600
BASE_PROTECT_R = 20.0      # the base house reaches about 18 m from the base origin: nothing may be placed inside
BASE_PLATEAU_OUTER = 44.0  # plateau feathers into the surroundings out to here
WORLD_NAME = "BakedWorld_ScrapCanyon_250k_Safes"
BASE_FORMAT = paths.BASE_FORMAT
FOOTPRINT_R = {"puzzle": 3.0, "relic": 1.5, "crane": 6.0, "safe": 0.8}


def yaw_of_matrix(m):
    """Heading in degrees: the local +z axis projected on the ground, Unity convention (0 = +z, 90 = +x)."""
    return float(np.degrees(np.arctan2(m[0, 2], m[2, 2])))


def min_area_rect(pts):
    """Minimum-area oriented rectangle around 2D points. Returns centre (x, z), half extents (along local x, z), yaw.

    yaw follows the same convention as yaw_xz in tools/ss.py: local (lx, lz) maps to world
    (cx + cos*lx + sin*lz, cz - sin*lx + cos*lz)."""
    from scipy.spatial import ConvexHull
    try:
        hull = pts[ConvexHull(pts).vertices]
    except Exception:
        hull = pts
    best = None
    for k in range(len(hull)):
        e = hull[(k + 1) % len(hull)] - hull[k]
        if np.hypot(*e) < 1e-6:
            continue
        a = np.arctan2(e[1], e[0])           # edge direction angle in the x-z plane
        c, s = np.cos(a), np.sin(a)
        u = hull @ np.array([c, s]); v = hull @ np.array([-s, c])
        area = (u.max() - u.min()) * (v.max() - v.min())
        if best is None or area < best[0]:
            best = (area, a, u.min(), u.max(), v.min(), v.max())
    _, a, u0, u1, v0, v1 = best
    c, s = np.cos(a), np.sin(a)
    uc, vc = (u0 + u1) / 2, (v0 + v1) / 2
    cx, cz = uc * c - vc * s, uc * s + vc * c
    hx, hz = (u1 - u0) / 2, (v1 - v0) / 2
    # local x axis is (c, s) in world (x, z); with yaw_xz, local x maps to (cos(yaw), -sin(yaw)), so yaw = -a
    yaw = -np.degrees(a)
    yaw = (yaw + 90) % 180 - 90                # a rectangle is symmetric under 180 degrees
    return (float(cx), float(cz)), (float(hx), float(hz)), float(yaw)


def to_local(px, pz, cx, cz, yaw):
    c, s = np.cos(np.radians(yaw)), np.sin(np.radians(yaw))
    dx, dz = px - cx, pz - cz
    return c * dx - s * dz, s * dx + c * dz


def building_type(names):
    joined = " ".join(names)
    if "LargeContainer" in joined: return "Container"
    if "WatchingPost" in joined: return "Watching post"
    if "Slum" in joined: return "Slum hut"
    return "Structure"


def read_typed(data_dir, src):
    """Script-level data needing the game's own field names: every spawnable definition (name, scrap yield), its body
    template (the collision shape fields, for tools/shapes.py; None when it cannot be read) and the baked layers after
    the first (the 'Structures' layer, which tools/scrap.py does not read)."""
    env = gamefiles.environment(data_dir, src)
    defs, extra, counts, templates = {}, [], None, {}
    for f in env.files.values():
        for o in getattr(f, "objects", {}).values():
            if o.type.name != "MonoBehaviour": continue
            cls = gamefiles.script_class(o)
            if cls == "SpawnableDefinition":
                t = o.read_typetree()
                defs[o.path_id] = (t["m_Name"], int(t["_scrapCount"]))
                bt = None
                try:                                    # the template is in the same file (file id 0)
                    ref = t["Template"]
                    if int(ref["m_FileID"]) == 0 and int(ref["m_PathID"]) in f.objects:
                        bt = f.objects[int(ref["m_PathID"])].read_typetree()
                except Exception:
                    bt = None                           # the table then keeps the record box for this template
                templates[o.path_id] = (t["m_Name"], bt)
            elif cls == "BakedWorldAsset":
                t = o.read_typetree()
                if t["m_Name"] != WORLD_NAME: continue
                layers = t["_entries"]
                counts = [len(l["Pieces"]) for l in layers]
                for L in layers[1:]:
                    P = L["Pieces"]
                    sp = L["SpawnPosition"]
                    assert abs(sp["x"]) + abs(sp["y"]) + abs(sp["z"]) < 1e-6, "layer has a spawn offset"
                    extra.append(dict(
                        tmpl=np.array([p["Definition"]["m_PathID"] for p in P], np.int64),
                        pos=np.array([[p["LocalPosition"][k] for k in "xyz"] for p in P], np.float64),
                        rot=np.array([[p["LocalRotation"][k] for k in "xyzw"] for p in P], np.float64),
                        half=np.array([[p["Extents"][k] for k in "xyz"] for p in P], np.float64),
                        key=np.array([p["Key"] for p in P], np.int64),
                        links=np.array([[l["A"], l["B"]] for l in L["Links"]], np.int64).reshape(-1, 2),
                        name=L["Name"], layer_id=L["LayerId"]))
    if counts is None:
        raise RuntimeError("baked world not found")
    return counts, extra, defs, templates


def union_groups(n, pairs):
    parent = np.arange(n)
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for a, b in pairs:
        ra, rb = find(int(a)), find(int(b))
        if ra != rb: parent[rb] = ra
    roots = np.array([find(i) for i in range(n)])
    return np.unique(roots, return_inverse=True)[1]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(paths.game_data_dir()), help="the game's data folder (scrapscrap_Data, on macOS scrapscrap.app/Contents/Resources/Data)")
    ap.add_argument("--src", default=str(paths.pristine_dir()), help="folder with pristine level2 and sharedassets2.assets")
    ap.add_argument("--out", default=str(paths.base_dir()), help="base cache folder to write")
    args = ap.parse_args(argv)
    data, src, out = Path(args.data), Path(args.src), Path(args.out)
    import gamefiles
    built_from = gamefiles.check_platform(data, src)
    t0 = time.time()
    out.mkdir(parents=True, exist_ok=True)
    g = Game(data.as_posix(), src.as_posix())     # forward slashes: tools/ss.py keys files by the text after the last /
    core = g.core()
    X0, Z0 = float(core.origin[0]), float(core.origin[2])
    Hc = core.world_heights().astype(np.float64)
    cs = core.scale[0]

    # ---- original height at 1 m cell centres (bilinear from the 1025 samples)
    f = (np.arange(N) + 0.5) / cs
    i0 = np.clip(np.floor(f).astype(int), 0, core.res - 2); u = f - i0
    Hx = Hc[:, i0] * (1 - u) + Hc[:, i0 + 1] * u
    H = Hx[i0, :] * (1 - u)[:, None] + Hx[i0 + 1, :] * u[:, None]
    H = H.astype(np.float32)

    def bil(A, x, z):
        fx = np.clip(np.asarray(x) - X0 - 0.5, 0, N - 1.001); fz = np.clip(np.asarray(z) - Z0 - 0.5, 0, N - 1.001)
        i, j = np.floor(fx).astype(int), np.floor(fz).astype(int); a, b = fx - i, fz - j
        return A[j, i]*(1-a)*(1-b) + A[j, i+1]*a*(1-b) + A[j+1, i]*(1-a)*b + A[j+1, i+1]*a*b

    # check against the game's own 1 m height grid (TerrainHeightmap asset) for the cell convention
    abuf = g.raw[ASSETS]
    def find_asset(name):
        key = struct.pack("<i", len(name)) + name.encode()
        hits = [o for o in g.files[ASSETS].objects.values() if o.type.name == "MonoBehaviour"
                and bytes(abuf[o.byte_start + 28:o.byte_start + 32 + len(name)]) == key]
        assert len(hits) == 1, f"{name}: {len(hits)} matches"
        return hits[0]
    ha = find_asset("TerrainHeightmap")
    hcs, hox, hoz, hnx, hnz, _, _, hn = struct.unpack_from("<3f2i2fi", abuf, ha.byte_start + 48)
    game_grid = np.frombuffer(bytes(abuf[ha.byte_start + 80:ha.byte_start + 80 + hn * 4]), "<f4").reshape(hnz, hnx)
    grid_check = dict(cell=hcs, x0=hox, z0=hoz, nx=hnx, nz=hnz,
                      median_abs_diff_vs_ours=float(np.median(np.abs(game_grid - H))) if game_grid.shape == H.shape else None,
                      note="the game's own grid also contains cliff meshes, so it differs from the bare terrain there")

    base_w = g.world_pos(g.find("Level/Base")[1])
    base = dict(x=float(base_w[0]), z=float(base_w[2]), y=float(base_w[1]), radius=BASE_PROTECT_R,
                plateau_inner=26.0, plateau_outer=BASE_PLATEAU_OUTER)
    # where the player appears in a new game and the way they face (heading 0 = +z), confirmed in game
    spawn = dict(x=-12.91, z=-13.56, heading=0.0)

    objects = []
    for path, kind in (("Level/Puzzle", "puzzle"), ("Level/Relic", "relic"), ("Level/Cranes", "crane")):
        for o, t in g.children(path):
            m = g.world_matrix(t)
            name = t.m_GameObject.read().m_Name
            short = name.replace("Puzzle_", "").replace("ActorRelic_", "").replace("Machine_", "")
            y = float(m[1, 3])
            objects.append(dict(id=f"{kind}:{name}", kind=kind, name=short, scene_path=f"{path}/{name}", path_id=int(o.path_id),
                                x=float(m[0, 3]), z=float(m[2, 3]), yaw=round(yaw_of_matrix(m), 3),
                                y=y, lift=round(y - float(bil(H, m[0, 3], m[2, 3])), 3), radius=FOOTPRINT_R[kind]))
            if kind == "crane":
                # the game takes per crane only the root transform, the DumpPad child's local offset (drop-off pad) and
                # the HomeFacing child (rest direction); see tools/crane_rules.py
                for child, key in (("DumpPad", "pad"), ("HomeFacing", "home")):
                    co, ct = g.child((o, t), child)              # exactly one such child, else the export stops
                    cw, lp = g.world_matrix(ct)[:3, 3], ct.m_LocalPosition
                    objects[-1][key] = dict(x=float(cw[0]), z=float(cw[2]), y=float(cw[1]), path_id=int(co.path_id),
                                            local=[round(float(lp.x), 4), round(float(lp.y), 4), round(float(lp.z), 4)],
                                            ground=round(float(bil(H, cw[0], cw[2])), 3))

    # ---- baked scrap
    world = BakedWorld(g, find_asset(WORLD_NAME))
    layer_counts, extra, defs, templates = read_typed(data, src)
    defs_src = "SpawnableDefinition._scrapCount"
    rec = world.rec
    names1 = np.array([defs[int(t)][0] for t in rec["tmpl"]])
    yield1 = np.array([defs[int(t)][1] for t in rec["tmpl"]])
    pos1 = rec["pos"].astype(np.float64); rot1 = rec["rot"].astype(np.float64); half1 = rec["half"].astype(np.float64)
    gid1, _ = world.groups()
    size1 = np.bincount(gid1)
    in_group1 = size1[gid1] > 1
    is_safe = np.char.startswith(names1, "SD_DiskSafe")
    loose = ~in_group1 & ~is_safe

    total_pieces = int(sum(layer_counts))

    # piece footprints in x-z: world-space half extents of each piece as it lies
    def ext(rot, half):
        return np.einsum("nij,nj->ni", np.abs(rot_rows(rot)), half)
    # the shape table (tools/shapes.py) from the templates and every baked record (all layers), saved as shapes.npz
    all_tmpl = np.concatenate([rec["tmpl"].astype(np.int64)] + [L["tmpl"] for L in extra])
    all_half = np.concatenate([half1] + [L["half"] for L in extra])
    def ground(x, z):                                           # the game's terrain samples, bilinear
        return FD.bilinear(Hc, X0, Z0, cs, x, z)
    def low(centre, R, half):                                   # lowest box corner minus the terrain under it
        return FD.corner_gaps(centre, R, half, Hc, X0, Z0, cs)[0]
    table = SH.build_table(templates, all_tmpl, all_half, resting=dict(
        tmpl=rec["tmpl"][loose].astype(np.int64), piv=pos1[loose], R=rot_rows(rot1[loose]), half=half1[loose],
        ground=ground, low=low))
    # the geometry box of each piece (tools/shapes.py, with its EXPORT templates switched on: the same as builds use):
    # pile tops and the mean piece box from it. Counting per cell, safe positions and building outlines stay on the
    # record (pos1, half1). A change to EXPORT changes pileh.f32 and the calibration: bump BASE_FORMAT with it.
    c1, h1, _ = SH.current(table, SH.EXPORT).box(rec["tmpl"], pos1, rot_rows(rot1), half1)
    e1 = ext(rot1, h1)

    buildings = []
    def add_building(pos, rot, half, names, yields, layer, keyhint):
        e = ext(rot, half)
        corners = np.concatenate([np.stack([pos[:, 0] + sx * e[:, 0], pos[:, 2] + sz * e[:, 2]], 1)
                                  for sx in (-1, 1) for sz in (-1, 1)])
        (cx, cz), (hx, hz), yaw = min_area_rect(corners)
        lx, lz = to_local(pos[:, 0], pos[:, 2], cx, cz, yaw)
        R = rot_rows(rot)
        # piece outline in the building frame: centre, half size in its own heading frame, angle. The heading is the
        # horizontal direction of whichever local axis (z or x) lies flatter.
        az, ax_ = np.hypot(R[:, 0, 2], R[:, 2, 2]), np.hypot(R[:, 0, 0], R[:, 2, 0])
        hd = np.where((az >= ax_)[:, None], R[:, [0, 2], 2], R[:, [0, 2], 0])
        th = np.arctan2(hd[:, 0], hd[:, 1])
        fwd = np.stack([np.sin(th), np.cos(th)], 1); right = np.stack([np.cos(th), -np.sin(th)], 1)
        proj = lambda d: (np.abs(R[:, 0, :] * d[:, :1] + R[:, 2, :] * d[:, 1:]) * half).sum(1)
        hxz = np.stack([proj(right), proj(fwd)], 1)
        pyaw = np.degrees(th) - yaw
        pieces = [[round(float(a), 2), round(float(b), 2), round(float(max(c, 0.08)), 2), round(float(max(d, 0.08)), 2),
                   round(float(p), 1)] for a, b, c, d, p in zip(lx, lz, hxz[:, 0], hxz[:, 1], pyaw)]
        ground = bil(H, pos[:, 0], pos[:, 2])
        cnt = collections.Counter(names)
        btype = building_type(list(cnt))
        buildings.append(dict(kind="building", layer=layer, type=btype, x=cx, z=cz, yaw=round(yaw, 3), hx=hx, hz=hz,
                              pieces=len(pos), scrap=int(yields.sum()),
                              top=round(float((pos[:, 1] + e[:, 1]).max() - bil(H, cx, cz)), 2),
                              founded=round(float(np.median(pos[:, 1] - e[:, 1] - ground)), 2),
                              templates=[[k, v] for k, v in cnt.most_common(6)], outline=pieces, key=keyhint))

    for gi in np.flatnonzero(size1 > 1):
        m = gid1 == gi
        add_building(pos1[m], rot1[m], half1[m], names1[m], yield1[m], 1, int(rec["key"][m].min()))
    layer2_pieces = 0
    layer2_scrap = 0
    for L in extra:
        n = len(L["key"])
        layer2_pieces += n
        # links may reference piece indices or piece keys; take whichever joins nearer pieces (as scrap.py does)
        k2i = {int(k): i for i, k in enumerate(L["key"])}
        by_key = np.array([[k2i.get(int(a), -1), k2i.get(int(b), -1)] for a, b in L["links"]]).reshape(-1, 2)
        def med(pr):
            ok = (pr >= 0).all(1) & (pr < n).all(1)
            return (np.median(np.linalg.norm(L["pos"][pr[ok, 0]] - L["pos"][pr[ok, 1]], axis=1)) if ok.any() else np.inf), pr[ok]
        (dk, pk), (di, pi) = med(by_key), med(L["links"])
        gid = union_groups(n, pi if di <= dk else pk)
        nm = np.array([defs.get(int(t), ("?", 1))[0] for t in L["tmpl"]])
        yl = np.array([defs.get(int(t), ("?", 1))[1] for t in L["tmpl"]])
        layer2_scrap += int(yl.sum())
        for gi in range(int(gid.max()) + 1):
            m = gid == gi
            add_building(L["pos"][m], L["rot"][m], L["half"][m], nm[m], yl[m], int(L["layer_id"]), int(L["key"][m].min()))

    buildings.sort(key=lambda b: (b["layer"], -b["pieces"]))
    per_type = collections.Counter()
    for b in buildings:
        per_type[b["type"]] += 1
        b["name"] = f"{b['type']} {per_type[b['type']]}"
        b["id"] = f"building:L{b['layer']}:{b['key']}"
        b["x"] = round(b["x"], 3); b["z"] = round(b["z"], 3); b["hx"] = round(b["hx"], 3); b["hz"] = round(b["hz"], 3)
    objects += buildings

    R1 = rot_rows(rot1)
    for k, i in enumerate(np.flatnonzero(is_safe)):
        yaw = float(np.degrees(np.arctan2(R1[i, 0, 2], R1[i, 2, 2])))
        size = "Large" if "Large" in names1[i] else "Small"
        objects.append(dict(id=f"safe:{int(rec['key'][i])}", kind="safe", name=f"Safe {size} {k + 1}",
                            x=float(pos1[i, 0]), z=float(pos1[i, 2]), yaw=round(yaw, 3), radius=FOOTPRINT_R["safe"],
                            scrap=int(yield1[i]), template=str(names1[i]), key=int(rec["key"][i])))

    # ---- loose scrap density and measured pile height
    lp = pos1[loose]
    ix = np.floor(lp[:, 0] - X0).astype(int); iz = np.floor(lp[:, 2] - Z0).astype(int)
    inside = (ix >= 0) & (ix < N) & (iz >= 0) & (iz < N)
    dens = np.zeros((N, N), np.float64)
    np.add.at(dens, (iz[inside], ix[inside]), 1.0)
    top = c1[loose, 1] + e1[loose, 1]
    pile_top = np.full((N, N), -np.inf)
    np.maximum.at(pile_top, (iz[inside], ix[inside]), top[inside])
    pileh = np.where(np.isfinite(pile_top), np.maximum(pile_top - H, 0), 0).astype(np.float32)

    # bulk volume per piece: calibrated so that a pile's height matches count * volume over its area, using the
    # piled cells smoothed over 2 m (single cells are too noisy)
    from scipy.ndimage import uniform_filter, label, gaussian_filter
    d5 = uniform_filter(dens, 5, mode="constant"); h5 = uniform_filter(pileh.astype(np.float64), 5, mode="constant")
    ok = d5 > 1.0
    vol_per_piece = float(np.median(h5[ok] / d5[ok])) if ok.any() else 0.4
    box_vol = float(np.mean(8 * h1[loose].prod(1)))

    # piles: connected areas of the 2 m smoothed density above a threshold
    sm = gaussian_filter(dens, 2.0)
    lab, nlab = label(sm > 0.25)
    piles = []
    if nlab:
        idx = np.arange(1, nlab + 1)
        from scipy.ndimage import sum as nsum, center_of_mass
        cnt = nsum(dens, lab, idx); area = nsum(np.ones_like(dens), lab, idx)
        com = center_of_mass(dens, lab, idx)
        for c, a, (cj, ci) in zip(cnt, area, com):
            if c < 20: continue
            piles.append(dict(x=round(X0 + ci + 0.5, 1), z=round(Z0 + cj + 0.5, 1),
                              r=round(float(np.sqrt(a / np.pi)), 1), count=int(round(c))))
        piles.sort(key=lambda p: -p["count"])

    # cover of puzzles and relics in the original map (measured from actual pile tops)
    for o in objects:
        if o["kind"] in ("puzzle", "relic"):
            j = int(np.clip(o["z"] - Z0, 0, N - 1)); i = int(np.clip(o["x"] - X0, 0, N - 1))
            win = pileh[max(j - 3, 0):j + 4, max(i - 3, 0):i + 4]
            o["orig_cover"] = round(float(win.max()), 2)

    # every object id must name exactly one thing: ids are made from scene names (puzzles, relics, cranes) and baked
    # keys (safes, buildings), and levels refer to objects by id. A repeated name would merge two objects silently.
    seen = collections.Counter(o["id"] for o in objects)
    dup = sorted(k for k, n in seen.items() if n > 1)
    if dup:
        raise ValueError(f"the game files hold several objects with the same id: {', '.join(dup[:8])}. The editor "
                         "cannot tell them apart; this game build is not supported yet.")

    d_base = np.hypot(lp[:, 0] - base["x"], lp[:, 2] - base["z"])
    meta = dict(
        format=BASE_FORMAT, exported=time.strftime("%Y-%m-%dT%H:%M:%S"), source=paths.display(src), game_build=built_from,
        grid=dict(nx=N, nz=N, cell=1.0, x0=X0, z0=Z0, order="row-major [z][x], float32 little endian",
                  cell_centre="x = x0 + (i + 0.5) * cell, z = z0 + (j + 0.5) * cell"),
        height_range=[float(H.min()), float(H.max())],
        height_storable=[float(core.origin[1]), float(core.origin[1] + core.scale[1])],
        game_height_grid=grid_check,
        base=base, spawn=spawn, objects=objects, piles=piles,
        cliffs=cliffs.outlines(g, H, X0, Z0),       # plan outlines of the 44 cliffs (editor/cliffs.py)
        economy=dict(total_pieces=total_pieces, layer_pieces=layer_counts,
                     total_scrap=int(yield1.sum()) + layer2_scrap,
                     loose_pieces=int(loose.sum()), loose_scrap=int(yield1[loose].sum()),
                     loose_in_grid=int(inside.sum()),
                     building_pieces=int(in_group1.sum()) + layer2_pieces,
                     building_scrap=int(yield1[in_group1].sum()) + layer2_scrap,
                     safe_pieces=int(is_safe.sum()), safe_scrap=int(yield1[is_safe].sum()),
                     scrap_per_cube=10, cubes_per_cell=3, skill_tree_cells=4965, skill_tree_ram=21,
                     yields_from=defs_src),
        calibration=dict(pile_volume_per_piece_m3=round(vol_per_piece, 4), mean_piece_box_m3=round(box_vol, 4),
                         loose_inside_base_radius=int((d_base < BASE_PROTECT_R).sum())),
        counts=dict(collections.Counter(o["kind"] for o in objects)),
    )
    H.astype("<f4").tofile(out / "height.f32")
    dens.astype("<f4").tofile(out / "scrap.f32")
    pileh.astype("<f4").tofile(out / "pileh.f32")
    table.save(out)
    tmp = out / "meta.json.tmp"
    tmp.write_text(json.dumps(meta, separators=(",", ":")), encoding="utf-8")
    paths.replace_retry(tmp, out / "meta.json")
    e = meta["economy"]
    lines = []
    def say(text):                                              # printed, and kept in the log for the server
        lines.append(text); print(text)
    def note(text):                                             # figures for developers: in the log, printed only
        lines.append(text)                                      # when this file is run by itself
        if DETAILS:
            print(text)
    say(f"Read the game files in {time.time() - t0:.0f} s; the editor's base data is in {paths.display(out)}")
    say(f"The map: {object_counts(meta['counts'])}, {len(meta['cliffs'])} cliffs")
    say(f"Scrap: {e['total_pieces']:,} pieces ({e['loose_pieces']:,} loose, {e['building_pieces']:,} in buildings, "
        f"{e['safe_pieces']:,} in safes), {e['total_scrap']:,} scrap in all")
    note(f"layers {e['layer_pieces']}, loose on the tile {e['loose_in_grid']}")
    note(f"height {meta['height_range'][0]:.1f}..{meta['height_range'][1]:.1f} m; game 1 m grid median diff {grid_check['median_abs_diff_vs_ours']}")
    note(f"pile volume per piece {vol_per_piece:.3f} m3 (piece box mean {box_vol:.3f}); piles {len(piles)}; "
         f"loose inside base radius {meta['calibration']['loose_inside_base_radius']}")
    for line in table.report(all_tmpl, all_half):
        note(line)
    note("original cover (m): " + ", ".join(f"{o['name']} {o['orig_cover']}" for o in objects if "orig_cover" in o))
    return "\n".join(lines)


DETAILS = False                                                 # True when run by itself: print the developer figures
KIND_ORDER = ("building", "safe", "relic", "puzzle", "crane")


def object_counts(counts):
    """{"building": 83, "safe": 20, ...} as "83 buildings, 20 safes, ..." (plural s; one: no s)."""
    kinds = [k for k in KIND_ORDER if k in counts] + sorted(k for k in counts if k not in KIND_ORDER)
    return ", ".join(f"{counts[k]} {k}{'' if counts[k] == 1 else 's'}" for k in kinds)


if __name__ == "__main__":
    DETAILS = True
    main()
