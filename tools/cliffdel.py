# SPDX-License-Identifier: GPL-3.0-or-later
"""Cliffs taken out of level2 for good (the builder's cliffs the level gets rid of: every cliff of a blank map, and a
cliff whose ground changed under it).

A cliff is a child of the scene root "Cliff Curves": its whole subtree (Transforms, GameObjects, components) goes.
Two objects refer to the cliffs and are rewritten without them: the "Cliff Curves" Transform (its m_Children list)
and its CliffWalls component (its _entries list: one entry per cliff, Curve PPtr, Key, Count, Closed, Holes). Both
get smaller and are written in place, the bytes after their new end zeroed, their byte_size in the object table
updated. The removed objects' bytes are zeroed and their entries taken out of the object table, so the metadata
shrinks by 24 bytes per object; the data block keeps its bytes and moves with the metadata end (data offset aligned
to 16, as the game's file has it), so every remaining object keeps its offset relative to the data block. Confirmed
in game 2026-12-11 (all 44 cliffs removed: the game loads, the ground is walkable to the map's edge, no invisible
wall).

  remove_cliffs(raw, sf, cliff_transforms)  the new level2 bytes and what was removed
  verify(before, after, info)               read-back: the file loads, the objects are the expected ones, every other
                                            object is byte-identical, no PPtr anywhere points at a removed object

Raises CliffLayoutError if the file is not laid out as expected (the builder then keeps those cliffs another way).
"""
import struct

import numpy as np


class CliffLayoutError(ValueError):
    pass


def _need(cond, what):
    if not cond:
        raise CliffLayoutError(what)


def load(raw):
    import UnityPy
    env = UnityPy.Environment()
    env.load_file(bytes(raw), name="level2")
    return env, next(iter(env.files.values()))


def cliff_root(sf):
    """(root Transform path id, CliffWalls path id, [cliff Transform path ids]) of the scene root "Cliff Curves"."""
    O = sf.objects
    roots = []
    for pid, o in O.items():
        if o.type.name != "Transform":
            continue
        t = o.read()
        if not t.m_Father and t.m_GameObject.read().m_Name == "Cliff Curves":
            roots.append(pid)
    _need(len(roots) == 1, f"{len(roots)} scene roots named Cliff Curves")
    rt = O[roots[0]].read()
    walls = [c.component.path_id for c in rt.m_GameObject.read().m_Component if O[c.component.path_id].type.name == "MonoBehaviour"]
    _need(len(walls) == 1, f"Cliff Curves has {len(walls)} script components")
    return roots[0], walls[0], [c.path_id for c in rt.m_Children]


def subtree(sf, tpid):
    """Every object under a Transform: Transforms, their GameObjects and components."""
    O, acc, stack = sf.objects, set(), [tpid]
    while stack:
        p = stack.pop()
        t = O[p].read()
        acc.add(p)
        go = t.m_GameObject.read()
        acc.add(t.m_GameObject.path_id)
        acc.update(c.component.path_id for c in go.m_Component)
        stack.extend(c.path_id for c in t.m_Children)
    return acc


def _a4(n):
    return (n + 3) & ~3


def transform_children(b):
    """(child path ids, offset of the m_Children count) of a Transform record (m_GameObject 12, rotation 16, position
    12, scale 12, then m_Children: count, 12 bytes each, then m_Father 12)."""
    at = 52
    n = struct.unpack_from("<i", b, at)[0]
    _need(0 <= n and len(b) == at + 4 + 12 * n + 12, "the Cliff Curves Transform is not laid out as expected")
    return [struct.unpack_from("<iq", b, at + 4 + 12 * i) for i in range(n)], at


def transform_without(b, drop):
    kids, at = transform_children(b)
    keep = [k for k in kids if not (k[0] == 0 and k[1] in drop)]
    return bytes(b[:at]) + struct.pack("<i", len(keep)) + b"".join(struct.pack("<iq", *k) for k in keep) + bytes(b[at + 4 + 12 * len(kids):])


def cliffwalls_entries(b):
    """(header bytes, [(curve path id, entry bytes)], tail bytes) of the CliffWalls record: m_GameObject 12,
    m_Enabled 4, m_Script 12, m_Name (string), friction 4, restitution 4, _mesh 12, _entries, _automatic 4."""
    at = 12 + 4 + 12
    at += 4 + _a4(struct.unpack_from("<i", b, at)[0])
    at += 4 + 4 + 12
    head = bytes(b[:at])
    n = struct.unpack_from("<i", b, at)[0]
    _need(0 <= n < 100000, "CliffWalls has an unexpected entry count")
    at += 4
    out = []
    for _ in range(n):
        s = at
        fid, pid = struct.unpack_from("<iq", b, at); at += 12
        at += 4 + _a4(struct.unpack_from("<i", b, at)[0])          # Key
        at += 4 + 4                                                   # Count, Closed (u8, aligned)
        holes = struct.unpack_from("<i", b, at)[0]; at += 4
        _need(holes == 0, "a cliff curve with holes (not supported: the cliffs are kept)")
        _need(fid == 0, "a cliff curve in another file")
        out.append((pid, bytes(b[s:at])))
    tail = bytes(b[at:])
    _need(len(tail) == 4 and tail[1:] == b"\0\0\0" and tail[0] in (0, 1), "CliffWalls does not end as expected")
    return head, out, tail


def cliffwalls_without(b, drop):
    head, entries, tail = cliffwalls_entries(b)
    keep = [e for pid, e in entries if pid not in drop]
    return head + struct.pack("<i", len(keep)) + b"".join(keep) + tail, len(entries) - len(keep)


def object_table(raw, sf):
    """(offset of the object count, offset of the first entry, path ids in table order) of a format 22 file: count
    i32, then per object path_id i64, byte_start i64 (relative to the data offset), byte_size u32, type index i32.
    Every entry is checked against what UnityPy read."""
    h = sf.header
    ids = list(sf.objects.keys())
    _need(len(ids) > 0, "no objects")
    o0 = sf.objects[ids[0]]
    t0 = raw.find(struct.pack("<qqI", ids[0], o0.byte_start - h.data_offset, o0.byte_size), 0, h.data_offset)
    _need(t0 > 0, "object table not found")
    cnt_at = next((t0 - k for k in range(4, 8) if struct.unpack_from("<i", raw, t0 - k)[0] == len(ids) and not any(raw[t0 - k + 4:t0])), None)
    _need(cnt_at is not None, "object count not found")
    for n, pid in enumerate(ids):
        o = sf.objects[pid]
        _need(struct.unpack_from("<qqI", raw, t0 + 24 * n) == (pid, o.byte_start - h.data_offset, o.byte_size), f"table entry {pid}")
    return cnt_at, t0, ids


def remove_cliffs(raw, sf, cliff_transforms):
    """level2 (bytes, and its SerializedFile sf) without the cliffs whose root Transforms are cliff_transforms.
    Returns (new bytes, info). Nothing to remove: the bytes unchanged."""
    cliff_transforms = list(cliff_transforms)
    if not cliff_transforms:
        return bytes(raw), {"cliffs": 0, "objects": 0}
    raw = bytes(raw)
    h = sf.header
    _need(h.version >= 22, f"serialized file version {h.version}")
    _need(raw[:8] == bytes(8) and raw[12:20] == bytes(8) and struct.unpack_from(">I", raw, 8)[0] == h.version,
          "header is not laid out as expected")
    _need(struct.unpack_from(">IQQ", raw, 20) == (h.metadata_size, len(raw), h.data_offset), "header sizes disagree with the file")
    _need(h.data_offset == (48 + h.metadata_size + 15) & ~15, "the data block is not where expected")
    rtf, walls, kids = cliff_root(sf)
    _need(set(cliff_transforms) <= set(kids), "a cliff to remove is not a child of Cliff Curves")
    O = sf.objects
    removed = set()
    for k in cliff_transforms:
        removed |= subtree(sf, k)
    _need(not (removed & {rtf, walls}), "a cliff's subtree holds Cliff Curves itself")
    tf_old = raw[O[rtf].byte_start:O[rtf].byte_start + O[rtf].byte_size]
    cw_old = raw[O[walls].byte_start:O[walls].byte_start + O[walls].byte_size]
    tf_new = transform_without(tf_old, set(cliff_transforms))
    cw_new, n_entries = cliffwalls_without(cw_old, removed)
    _need(n_entries == len(cliff_transforms), f"CliffWalls lists {n_entries} of the {len(cliff_transforms)} cliffs removed")
    cnt_at, t0, ids = object_table(raw, sf)
    entries = {pid: bytearray(raw[t0 + 24 * n:t0 + 24 * n + 24]) for n, pid in enumerate(ids)}
    struct.pack_into("<I", entries[rtf], 16, len(tf_new))
    struct.pack_into("<I", entries[walls], 16, len(cw_new))
    keep_ids = [p for p in ids if p not in removed]
    tab_end = t0 + 24 * len(ids)
    meta = bytearray(raw[48:t0]) + b"".join(entries[p] for p in keep_ids) + bytearray(raw[tab_end:48 + h.metadata_size])
    struct.pack_into("<i", meta, cnt_at - 48, len(keep_ids))
    md = len(meta)
    data_off = (48 + md + 15) & ~15
    data = bytearray(raw[h.data_offset:])
    for p in removed:                                     # removed objects: their bytes zeroed
        o = O[p]; s = o.byte_start - h.data_offset
        data[s:s + o.byte_size] = bytes(o.byte_size)
    for p, nb in ((rtf, tf_new), (walls, cw_new)):        # the two that listed the cliffs, smaller, in place
        o = O[p]; s = o.byte_start - h.data_offset
        data[s:s + o.byte_size] = nb + bytes(o.byte_size - len(nb))
    out = bytearray(raw[:48]) + meta + bytes(data_off - 48 - md) + data
    struct.pack_into(">IQQ", out, 20, md, len(out), data_off)
    return bytes(out), {"cliffs": len(cliff_transforms), "objects": len(removed), "removed_ids": sorted(removed),
                        "root_transform": rtf, "cliffwalls": walls, "patched": {rtf: tf_new, walls: cw_new},
                        "bytes": [len(raw), len(out)]}


def removed_pptr_hits(raw, sf, removed):
    """Places in the data block (4-aligned, as every PPtr is) holding a local PPtr (file id 0, path id) to a removed
    object."""
    if not removed:
        return []
    d = np.frombuffer(raw, np.uint8)[sf.header.data_offset:]
    d = d[:len(d) // 4 * 4]
    a = d.view("<i4")
    z = np.flatnonzero(a[:-2] == 0)
    val = a.view("<u4")[z + 1].astype(np.int64) | (a[z + 2].astype(np.int64) << 32)
    hit = np.isin(val, np.fromiter(removed, np.int64))
    return [(int(sf.header.data_offset + 4 * i), int(v)) for i, v in zip(z[hit], val[hit])]


def verify(before, after, info):
    """Problems found reading the new level2 back (an empty list: all good)."""
    probs = []
    try:
        _, s0 = load(before)
        _, s1 = load(after)
    except Exception as e:                                # noqa: BLE001
        return [f"level2 does not load after removing cliffs ({type(e).__name__}: {e})"]
    removed = set(info.get("removed_ids", ()))
    if s1.header.file_size != len(after):
        probs.append("level2 header file size disagrees with the file")
    if set(s1.objects) != set(s0.objects) - removed:
        probs.append(f"level2 holds {len(s1.objects)} objects, expected {len(s0.objects) - len(removed)}")
        return probs
    patched = info.get("patched", {})
    diff = []
    for pid, o1 in s1.objects.items():
        o0 = s0.objects[pid]
        b1 = after[o1.byte_start:o1.byte_start + o1.byte_size]
        if pid in patched:
            if bytes(b1) != patched[pid]:
                diff.append(pid)
        elif o1.type.name != o0.type.name or bytes(b1) != bytes(before[o0.byte_start:o0.byte_start + o0.byte_size]):
            diff.append(pid)
    if diff:
        probs.append(f"{len(diff)} remaining level2 objects changed (first: {diff[:3]})")
    hits = removed_pptr_hits(after, s1, removed)
    if hits:
        probs.append(f"{len(hits)} references to removed cliff objects remain in level2 (first at byte {hits[0][0]})")
    try:
        rt = s1.objects[info["root_transform"]].read()
        kids = {c.path_id for c in rt.m_Children}
        if kids & removed:
            probs.append("Cliff Curves still lists a removed cliff")
        _, ents, _ = cliffwalls_entries(after[s1.objects[info["cliffwalls"]].byte_start:
                                              s1.objects[info["cliffwalls"]].byte_start + s1.objects[info["cliffwalls"]].byte_size])
        if len(ents) != len(kids) or {p for p, _ in ents} & removed:
            probs.append(f"CliffWalls lists {len(ents)} curves for {len(kids)} cliffs, or a removed one")
    except Exception as e:                                # noqa: BLE001
        probs.append(f"Cliff Curves could not be read back ({type(e).__name__}: {e})")
    return probs
