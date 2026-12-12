# SPDX-License-Identifier: GPL-3.0-or-later
"""Crane placement for the level builder: where the tower and its DumpPad go, adding cranes by cloning, and checks.

Placement rules (tools/crane_rules.py has the game's own crane maths):
  * the tower foot (crane root Transform) sits at the source crane's own depth below the ground (about 0.3 m),
    yaw-only rotation from the level
  * the DumpPad child sits on the ground at the level's pad x, z, at the source pad's own depth (about 0.04 m);
    its local offset (all three axes, relative to the turned tower) is what the game reads
  * original cranes keep their own measured tower and pad depth; added cranes use -0.34 and -0.04 (editor schema)
  * pad height relative to the tower foot must not be above crane_rules.pad_height_window()'s upper end (+7 m) or
    drops are released below the pad surface: a build check failure. A pad any depth below the tower is fine: the
    head stops at its lowest, the cargo is released there and falls (release height and fall are reported in the
    crane table, information only). A pad more than 44 m out (or closer than 3.2 m) is a warning
Added cranes are clones of a source crane (tools/clone_object.py) with a new name, the level's save id
(CraneView._saveId), the parent Level/Cranes getting the new child; the scene file is then re-saved by UnityPy (proven to
load and play in game). verify_added() re-reads both files and checks that nothing else changed.
"""
import collections, functools, struct
from pathlib import Path
import numpy as np
import UnityPy
from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator
from clone_object import clone_subtree, find_transform, subtree_ids, iter_pptrs, byte_remap, transforms_by_path
import crane_rules

CRANES = "Level/Cranes"
REACH_WARN = 44.0           # m: beyond this a pad distance is warned about (same as the editor, cranes.js PAD_FAR)
REACH_OUT = 50.0            # m: beyond this the pad is out of reach (cranes.js PAD_OUT)


@functools.lru_cache(maxsize=2)
def _generator(asm_path, meta_path, version):
    import paths                                         # editor/paths.py: one processor's copy of a macOS binary
    gen = TypeTreeGenerator(version)
    gen.load_il2cpp(paths.game_code(asm_path), Path(meta_path).read_bytes())
    raw_get = gen.get_nodes
    gen.get_nodes = lambda assembly, fullname: raw_get(assembly.removesuffix(".dll"), fullname)
    return gen


def scene_env(data_dir, level2_dir):
    """UnityPy environment with the game's globalgamemanagers and the level2 in level2_dir, with generated typetrees
    for the game's script classes (needed to edit CraneView._saveId). Returns (env, level2 SerializedFile)."""
    data_dir = Path(data_dir)
    env = UnityPy.Environment()
    for f in (data_dir / "globalgamemanagers.assets", Path(level2_dir) / "level2"):
        env.load_file(f.read_bytes(), name=str(f))      # as bytes: a file left open could not be renamed on Windows
    sf = next(f for n, f in env.files.items() if n.endswith("level2"))
    import paths
    asm = paths.game_binary(data_dir)
    if asm is None:
        raise FileNotFoundError(f"the game's code (GameAssembly) was not found beside {data_dir}")
    env.typetree_generator = _generator(str(asm), str(data_dir / "il2cpp_data" / "Metadata" / "global-metadata.dat"), sf.unity_version)
    return env, sf


cls_of = crane_rules.cls_of


def placement(root_xz, yaw, pad_xz, ground, root_lift, pad_lift, cfg=crane_rules.DEFAULT_CONFIG, as_shipped=False,
              shipped_dist=None):
    """World root, pad and the pad's local offset for a crane at root_xz turned to yaw (deg, 0 = +z) with its pad at
    pad_xz. as_shipped: tower and pad where the game ships them (only the ground changed): no distance warnings.
    shipped_dist: the pad's distance as the game ships this crane; no "past the usual range" warning up to it.
    Returns dict(root, pad, pad_local, pad_dist, fails, warns)."""
    rx, rz = root_xz; px, pz = pad_xz
    root = np.array([rx, ground(rx, rz) + root_lift, rz])
    pad = np.array([px, ground(px, pz) + pad_lift, pz])
    lx, lz = crane_rules.yaw_rotate((px - rx, pz - rz), -yaw)
    pad_local = np.array([lx, pad[1] - root[1], lz])
    dist = float(np.hypot(lx, lz))
    hi = crane_rules.pad_height_window(cfg)[1]
    L = crane_rules.limits(cfg)
    fails, warns = [], []
    if pad_local[1] > hi:                               # too high: released below the pad surface. Low is fine (falls)
        fails.append(f"pad is {pad_local[1]:+.1f} m above the tower foot; at most {hi:+.1f} m (drops would be released below the pad surface)")
    # distance warnings in the editor's words (static/js/cranes.js craneIssues); shipped Machine_Crane (1) works 44.1 m out
    if as_shipped:
        pass
    elif dist < L["reach_min"]:
        warns.append(f"pad is inside the minimum reach ({dist:.1f} m, minimum {L['reach_min']:.1f} m)")
    elif dist > REACH_OUT:
        warns.append(f"pad is {dist:.0f} m from the tower, beyond the crane's reach (shipped pads sit 31 to 44 m out); "
                     "the tower was probably moved away from it (editor: Validation, Plan pad)")
    elif dist > max(REACH_WARN, (shipped_dist or 0.0) + 0.05):
        warns.append(f"pad is {dist:.1f} m from the tower, a little past the usual range (shipped pads sit 31 to 44 m out and work)")
    return dict(root=root, pad=pad, pad_local=pad_local, pad_dist=dist, fails=fails, warns=warns)


def crane_view_of(sf, root_tf):
    """The one CraneView component in the crane subtree under Transform root_tf (KeyError unless exactly one)."""
    hits = [sf.objects[pid] for pid, role in subtree_ids(sf, root_tf)
            if role == "component" and sf.objects[pid].type.name == "MonoBehaviour" and cls_of(sf.objects[pid]) == "CraneView"]
    if len(hits) != 1:
        raise KeyError(f"crane at transform {root_tf}: {len(hits)} CraneView components")
    return hits[0]


def read_prices(level2_dir, data_dir, paths):
    """{crane scene path: (power, ram)} as stored in the level2 in level2_dir."""
    import crane_cost
    env, sf = scene_env(data_dir, level2_dir)
    by_path = transforms_by_path(sf)
    out = {}
    for path in paths:
        roots = by_path.get(path, [])
        if len(roots) != 1:
            raise KeyError(f"{path}: {len(roots)} matches")
        out[path] = tuple(crane_cost.read_costs(crane_view_of(sf, roots[0])))
    return out


def priced_bytes(level2_dir, data_dir, prices):
    """New bytes of the CraneViews of shipped cranes with a new unlock price. prices: {crane scene path: (power, ram)}.
    Returns {CraneView path id: new object bytes (same length, only the two cost fields changed, read back checked)}
    for patching into the file in place (object-relative)."""
    import crane_cost
    if not prices:
        return {}
    env, sf = scene_env(data_dir, level2_dir)
    by_path = transforms_by_path(sf)
    out = {}
    for path, (power, ram) in prices.items():
        roots = by_path.get(path, [])
        if len(roots) != 1:
            raise KeyError(f"{path}: {len(roots)} matches")
        view = crane_view_of(sf, roots[0])
        out[view.path_id] = crane_cost.patched_bytes(view, power, ram)
    return out


def add_cranes(level2_dir, data_dir, specs):
    """Clone cranes into the level2 in level2_dir. specs: [dict(source=scene path, name, save_id, root=xyz, quat=xyzw,
    pad_local=xyz[, cost=(power, ram)])]; without cost a clone keeps its source's price. Returns (new level2 bytes,
    [clone results])."""
    env, sf = scene_env(data_dir, level2_dir)
    by_path = transforms_by_path(sf)                    # read once, before any clone exists
    names = {p.rsplit("/", 1)[-1] for p in by_path if p.startswith(CRANES + "/") and p.count("/") == 2}
    ids = {o.read_typetree()["_saveId"] for o in sf.objects.values() if o.type.name == "MonoBehaviour" and cls_of(o) == "CraneView"}
    # Every source is resolved to path ids here, before cloning: a clone starts as a copy of its source (same name
    # until renamed, and UnityPy may still answer reads of a clone with the source's parsed object), so a source must
    # never be looked up by its path once cloning has begun. Several clones of one source share its resolution.
    sources = {}
    for sp in specs:
        path = sp["source"]
        if path in sources:
            continue
        roots, pads = by_path.get(path, []), by_path.get(path + "/DumpPad", [])
        if not (path.startswith(CRANES + "/") and path.count("/") == 2) or len(roots) != 1 or len(pads) != 1:
            raise ValueError(f"source crane {path}: {len(roots)} cranes and {len(pads)} pads with that path in the "
                             "original level (expected exactly one shipped crane)")
        sources[path] = (roots[0], pads[0], sf.objects[roots[0]].read().m_GameObject.m_PathID)
    new_names, new_ids = [sp["name"] for sp in specs], [sp["save_id"] for sp in specs]
    if len(set(new_names)) != len(new_names) or len(set(new_ids)) != len(new_ids):
        raise ValueError("added cranes must have different names and save ids")
    results = []
    for sp in specs:
        assert sp["name"] not in names, f"crane name {sp['name']} is taken"
        assert len(sp["save_id"]) == 32 and all(c in "0123456789abcdef" for c in sp["save_id"]), f"save id {sp['save_id']!r} is not 32 hex digits"
        assert sp["save_id"] not in ids, f"save id {sp['save_id']} is already used"
        src_root, pad_src, root_go = sources[sp["source"]]
        done = collections.Counter()

        def edit(pid, role, tname, tree, sp=sp, src_root=src_root, pad_src=pad_src, root_go=root_go, done=done):
            if pid == src_root:
                p, r = tree["m_LocalPosition"], tree["m_LocalRotation"]
                p["x"], p["y"], p["z"] = map(float, sp["root"])
                r["x"], r["y"], r["z"], r["w"] = map(float, sp["quat"])
                done["root transform"] += 1
            elif pid == root_go:
                tree["m_Name"] = sp["name"]; done["root name"] += 1
            elif pid == pad_src:
                lp = tree["m_LocalPosition"]
                lp["x"], lp["y"], lp["z"] = map(float, sp["pad_local"]); done["pad position"] += 1
            elif tname == "MonoBehaviour" and "_saveId" in tree:
                tree["_saveId"] = sp["save_id"]; done["saveId"] += 1
                if sp.get("cost") is not None:          # unlock price (CraneView._powerCost, _ramCost)
                    import crane_cost
                    tree["_powerCost"] = crane_cost.check_value("_powerCost", int(sp["cost"][0]))
                    tree["_ramCost"] = crane_cost.check_value("_ramCost", int(sp["cost"][1]))

        r = clone_subtree(sf, src_root, edit=edit)
        assert done == {"root transform": 1, "root name": 1, "pad position": 1, "saveId": 1}, dict(done)
        r.update(spec=sp, source_root=src_root, source_pad=pad_src, source_go=root_go)
        results.append(r); names.add(sp["name"]); ids.add(sp["save_id"])
    return sf.save(), results


def world(S, pid):
    from ss import Game
    m = np.eye(4)
    while pid:
        t = S.objects[pid].read(); m = Game.local_matrix(t) @ m
        pid = t.m_Father.m_PathID if t.m_Father else 0
    return m


def verify_added(before_dir, after_dir, data_dir, results):
    """Re-read level2 before and after cloning. Returns (fails, notes)."""
    fails, notes = [], []
    def check(ok, msg):
        (notes if ok else fails).append(msg)
    _, A = scene_env(data_dir, before_dir)
    _, B = scene_env(data_dir, after_dir)
    new_ids = [v for r in results for v in r["mapping"].values()]     # several clones may share one source
    parent = {r["parent"] for r in results}
    check(len(new_ids) == len(set(new_ids)) and len(B.objects) == len(A.objects) + len(new_ids),
          f"object count {len(B.objects)} = {len(A.objects)} + {len(new_ids)} cloned")
    check(set(A.objects) <= set(B.objects) and set(B.objects) - set(A.objects) == set(new_ids),
          "every original path ID kept; the only new IDs are the clones'")
    changed = sorted(pid for pid in A.objects if A.objects[pid].get_raw_data() != B.objects[pid].get_raw_data())
    check(set(changed) == parent, f"original objects changed: {changed} (expected only Level/Cranes {sorted(parent)})")
    for p in parent:
        ka = [c.m_PathID for c in A.objects[p].read().m_Children]; kb = [c.m_PathID for c in B.objects[p].read().m_Children]
        check(kb == ka + [r["new_root"] for r in results], f"Level/Cranes children {len(ka)} -> {len(kb)}")
    check(B.header.version == A.header.version and B.unity_version == A.unity_version and
          [e.path for e in B.externals] == [e.path for e in A.externals] and len(B.types) == len(A.types),
          "header, types and externals unchanged")
    tf = {pid: o.read() for pid, o in B.objects.items() if o.type.name in ("Transform", "RectTransform")}
    bad = []
    for pid, t in tf.items():
        for ch in t.m_Children:
            if ch.m_PathID not in tf or tf[ch.m_PathID].m_Father.m_PathID != pid: bad.append(("child", pid, ch.m_PathID))
        f = t.m_Father.m_PathID if t.m_Father else 0
        if f and [c.m_PathID for c in tf[f].m_Children].count(pid) != 1: bad.append(("father", pid, f))
    check(not bad, f"Transform parent/child links consistent over {len(tf)} transforms {bad[:3]}")
    bad = []
    for pid, o in B.objects.items():
        if o.type.name != "GameObject": continue
        for c in o.read().m_Component:
            cid = c.component.m_PathID
            if cid not in B.objects: bad.append(("missing", pid, cid)); continue
            if struct.unpack_from("<iq", B.objects[cid].get_raw_data(), 0)[1] != pid: bad.append(("owner", pid, cid))
    check(not bad, f"GameObject and component links consistent {bad[:3]}")
    for r in results:
        inv = {v: k for k, v in r["mapping"].items()}
        wrong, n_pp = [], 0
        for new, src in inv.items():
            oa, ob = A.objects[src], B.objects[new]
            if oa.type.name != ob.type.name or oa.type_id != ob.type_id: wrong.append(("type", src))
            if oa.type.name == "MonoBehaviour" and cls_of(oa) != cls_of(ob): wrong.append(("script", src))
            pa, pb = list(iter_pptrs(oa.read_typetree())), list(iter_pptrs(ob.read_typetree()))
            if [p for p, _ in pa] != [p for p, _ in pb]: wrong.append(("shape", src)); continue
            for (path, x), (_, y) in zip(pa, pb):
                if path == ".m_Script": continue
                n_pp += 1
                want = dict(x)
                if x["m_FileID"] == 0 and x["m_PathID"] in r["mapping"]: want["m_PathID"] = r["mapping"][x["m_PathID"]]
                if y != want: wrong.append((src, path))
                if y["m_FileID"] == 0 and y["m_PathID"] and y["m_PathID"] not in B.objects: wrong.append(("dangling", new, path))
        diff = {src for new, src in inv.items() if B.objects[new].get_raw_data() != byte_remap(A.objects[src].get_raw_data(), r["mapping"])[0]}
        crane_mb = {src for src in diff if A.objects[src].type.name == "MonoBehaviour" and cls_of(A.objects[src]) == "CraneView"}
        nm = r["spec"]["name"]
        check(not wrong, f"{nm}: {n_pp} PPtrs match the source, remapped inside the clone, none dangling {wrong[:3]}")
        check(diff == {r["source_root"], r["source_go"], r["source_pad"]} | crane_mb and len(crane_mb) == 1,
              f"{nm}: clone = source with PPtrs remapped, except root transform, name, pad and save id")
        paths = transforms_by_path(B)
        check(paths.get(f"{CRANES}/{nm}") == [r["new_root"]], f"{nm}: scene path unique")
        rw = world(B, r["new_root"])[:3, 3]
        pw = world(B, r["mapping"][r["source_pad"]])[:3, 3]
        sp = r["spec"]
        check(np.allclose(rw, sp["root"], atol=1e-3) and np.allclose(pw, sp["pad_world"], atol=1e-2),
              f"{nm}: read back tower {np.round(rw, 2).tolist()}, pad {np.round(pw, 2).tolist()}")
        import crane_cost                               # price: the level's, else the source crane's
        want = tuple(int(v) for v in sp["cost"]) if sp.get("cost") is not None else tuple(crane_cost.read_costs(crane_view_of(A, r["source_root"])))
        got = tuple(crane_cost.read_costs(crane_view_of(B, r["new_root"])))
        check(got == want, f"{nm}: price read back {got[0]} power, {got[1]} RAM (want {want[0]}, {want[1]})")
    raw = (Path(after_dir) / "level2").read_bytes()
    sids = [o.read_typetree()["_saveId"] for o in B.objects.values() if o.type.name == "MonoBehaviour" and cls_of(o) == "CraneView"]
    check(len(set(sids)) == len(sids) and all(raw.count(s.encode()) == 1 for s in sids), f"{len(sids)} crane save ids, all unique")
    return fails, notes


def geometry_rows(S, ground, cfg=crane_rules.DEFAULT_CONFIG):
    """Per crane in a level2 SerializedFile: tower, yaw, pad, pad height and distance relative to the tower, head
    range and release height (crane_rules)."""
    L = crane_rules.limits(cfg)
    rows = []
    for pid in [c.m_PathID for c in S.objects[find_transform(S, CRANES)].read().m_Children]:
        t = S.objects[pid].read(); m = world(S, pid); r = m[:3, 3]
        kids = {S.objects[c.m_PathID].read().m_GameObject.read().m_Name: c.m_PathID for c in t.m_Children}
        pw = world(S, kids["DumpPad"])[:3, 3]
        pl = np.linalg.inv(m) @ np.array([*pw, 1.0])
        f = m[:3, 2]
        rel = crane_rules.release(float(pl[1]), cfg)    # information only: a low pad means a longer fall
        try:
            import crane_cost
            price = crane_cost.read_costs(crane_view_of(S, pid))
        except Exception:                               # noqa: BLE001 (no typetree for this object: price unknown)
            price = (None, None)
        rows.append(dict(name=t.m_GameObject.read().m_Name, tower=np.round(r, 2).tolist(), yaw=round(float(np.degrees(np.arctan2(f[0], f[2]))), 1),
                         tower_to_ground=round(float(r[1] - ground(r[0], r[2])), 2), pad=np.round(pw, 2).tolist(),
                         pad_to_ground=round(float(pw[1] - ground(pw[0], pw[2])), 2), pad_rel_height=round(float(pl[1]), 2),
                         pad_distance=round(float(np.hypot(pl[0], pl[2])), 1),
                         head_range=[round(float(r[1] + L["head_min"]), 2), round(float(r[1] + L["head_max"]), 2)],
                         release_head=round(float(r[1] + crane_rules.drop_head_height(pl[1], cfg)), 2),
                         release_fall=round(rel["fall"], 2), release_clamped=rel["clamped_low"],
                         power_cost=price[0], ram_cost=price[1]))
    return rows


def format_rows(rows):
    hi = crane_rules.pad_height_window()[1]
    out = [f"{'crane':20s} {'tower x,y,z':>24s} {'yaw':>6s} {'to gnd':>6s} | {'pad x,y,z':>24s} {'to gnd':>6s} {'pad rel':>7s} {'dist':>5s} | {'head range':>16s} {'release':>7s} {'fall':>6s} {'price':>9s}  (pad rel at most {hi:+.0f}; lower is fine, the load falls)"]
    for r in rows:
        out.append(f"{r['name']:20s} {str(r['tower']):>24s} {r['yaw']:6.1f} {r['tower_to_ground']:+6.2f} | {str(r['pad']):>24s} {r['pad_to_ground']:+6.2f} "
                   f"{r['pad_rel_height']:+7.2f} {r['pad_distance']:5.1f} | {r['head_range'][0]:7.2f}..{r['head_range'][1]:7.2f} {r['release_head']:7.2f} {r['release_fall']:6.2f} {str(r.get('power_cost')) + '/' + str(r.get('ram_cost')):>9s}")
    return out
