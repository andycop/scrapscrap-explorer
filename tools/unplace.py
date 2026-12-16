# SPDX-License-Identifier: GPL-3.0-or-later
"""Objects a level leaves out of the game (level.json objects[id].unplaced, the clean map).

  deactivate      a scene GameObject (puzzle, relic, shipped crane with its pad as a child) switched off in level2:
                  its m_IsActive byte, the last byte of the GameObject record, set to 0. Same size, nothing else changes.
  remove_pieces   baked pieces (loose scrap, building structure, safes) taken out of the BakedWorldAsset in
                  sharedassets2: each layer rewritten without them, its links re-indexed (links between kept pieces
                  stay, links to a removed piece go), counts updated. The object gets smaller; it is written in place,
                  the bytes after it up to its old size are zero, and its byte_size in the file's object table is
                  updated (apply_removal). The file keeps its size and every other object its offset.
  park            the alternative for buildings and safes: the pieces stay, 150 m down (PARK_DEPTH).

Nothing here decides what is unplaced; tools/build_level.py does. With nothing to remove or switch off, the bytes are
returned unchanged.
"""
import struct

import numpy as np

from baked_layers import BakedLayers, LINK
from scrap import REC

PARK_DEPTH = 150.0          # m: parked pieces are moved this far down (below the deepest ground of the map)


# ---------------------------------------------------------------- scene objects (level2)

def gameobject_active_at(raw, go_obj):
    """(offset of the m_IsActive byte, name) of a GameObject record (layout: components array of 12-byte entries,
    m_Layer, m_Name aligned, m_Tag u16, m_IsActive u8: the last byte of the record)."""
    at = go_obj.byte_start
    n = struct.unpack_from("<i", raw, at)[0]
    at += 4 + 12 * n + 4
    ln = struct.unpack_from("<i", raw, at)[0]
    name = bytes(raw[at + 4:at + 4 + ln]).decode("utf-8", "replace")
    at += 4 + ((ln + 3) & ~3) + 2
    if at != go_obj.byte_start + go_obj.byte_size - 1 or raw[at] not in (0, 1):
        raise ValueError(f"GameObject {name!r} (object {go_obj.path_id}): m_IsActive is not where expected")
    return at, name


def deactivate(raw, sf, go_path_id, name=None):
    """Switch off the GameObject go_path_id of SerializedFile sf in raw (its bytes, a bytearray). name: the name it
    must have (a check). Returns the name."""
    go = sf.objects[go_path_id]
    at, got = gameobject_active_at(raw, go)
    if name is not None and got != name:
        raise ValueError(f"object {go_path_id} is {got!r}, not {name!r}")
    raw[at] = 0
    return got


# ---------------------------------------------------------------- baked pieces (sharedassets2)

def layer_drop(bl, drop_global):
    """Per layer, the local indices to drop, from a boolean mask over all pieces in layer order."""
    out, k = {}, 0
    drop_global = np.asarray(drop_global, bool)
    for li, L in enumerate(bl.layers):
        d = np.flatnonzero(drop_global[k:k + L.count])
        if len(d):
            out[li] = d
        k += L.count
    if k != len(drop_global):
        raise ValueError(f"drop mask has {len(drop_global)} entries for {k} pieces")
    return out


def remove_pieces(buf, bl, drop, add=None):
    """The BakedWorldAsset object bytes without the pieces drop {layer index: local indices}, with the piece records
    add (REC array, or None) appended to layer 0, and per layer (kept, removed, links before, links after, added).
    buf: the bytes holding the object at bl.start (as parsed by bl). Added pieces come after every kept piece, so the
    kept pieces keep their order; they have no links; their keys must be new (from the layer's NextKey on), and
    NextKey is moved past the largest one."""
    start = bl.start
    parts = [bytes(buf[start:bl.layers[0].header_at])]
    info = []
    add = np.zeros(0, REC) if add is None else np.asarray(add, REC)
    if len(add):
        L0 = bl.layers[0]
        if len(np.unique(add["key"])) != len(add) or int(add["key"].min()) < L0.next_key:
            raise ValueError("added pieces need unique keys from the layer's NextKey on")
    for li, L in enumerate(bl.layers):
        keep = np.ones(L.count, bool)
        keep[np.asarray(drop.get(li, []), int)] = False
        rows = L.link_rows
        L.link_pairs()                                   # sets links_are_keys (links name pieces by key or by index)
        if L.links_are_keys:
            known = np.isin(rows["a"], L.rec["key"]) & np.isin(rows["b"], L.rec["key"])
            gone = L.rec["key"][~keep]
            ok = ~np.isin(rows["a"], gone) & ~np.isin(rows["b"], gone)
            new_rows = rows[ok]
        else:
            known = (rows["a"] >= 0) & (rows["a"] < L.count) & (rows["b"] >= 0) & (rows["b"] < L.count)
            ok = known & keep[np.clip(rows["a"], 0, L.count - 1)] & keep[np.clip(rows["b"], 0, L.count - 1)]
            new_index = np.cumsum(keep) - 1
            new_rows = rows[ok].copy()
            new_rows["a"] = new_index[new_rows["a"]]
            new_rows["b"] = new_index[new_rows["b"]]
        if not known.all():
            raise ValueError(f"layer {L.name}: {int((~known).sum())} links name no piece; not changed")
        links_at = L.rec_at + L.count * REC.itemsize
        tail_at = links_at + 4 + len(rows) * LINK.itemsize
        tail = bytearray(buf[tail_at:L.end])            # LayerId, Name, Owner, Source, NextKey u32, Overrides count i32
        if struct.unpack_from("<Ii", tail, len(tail) - 8) != (L.next_key, 0):
            raise ValueError(f"layer {L.name}: NextKey is not where expected")
        a_ = add if li == 0 else add[:0]
        if len(a_):
            struct.pack_into("<I", tail, len(tail) - 8, max(L.next_key, int(a_["key"].max()) + 1))
        recs = L.rec[keep].tobytes() + a_.tobytes()
        parts += [bytes(buf[L.header_at:L.header_at + 32]), struct.pack("<i", int(keep.sum()) + len(a_)), recs,
                  struct.pack("<i", len(new_rows)), new_rows.astype(LINK).tobytes(), bytes(tail)]
        info.append((int(keep.sum()), int((~keep).sum()), len(rows), len(new_rows), len(a_)))
    parts.append(bytes(buf[bl.layers[-1].end:start + bl.size]))
    return b"".join(parts), info


def object_table_entry(raw, sf, obj):
    """Offset of obj's byte_size field in the file's object table (format 22 and later: path_id i64, byte_start i64,
    byte_size u32), found by its exact entry; exactly one match or ValueError."""
    rel = obj.byte_start - sf.header.data_offset
    pat = struct.pack("<qqI", obj.path_id, rel, obj.byte_size)
    hits, i = [], raw.find(pat, 0, sf.header.data_offset)
    while i >= 0:
        hits.append(i)
        i = raw.find(pat, i + 1, sf.header.data_offset)
    if len(hits) != 1:
        raise ValueError(f"object table entry of object {obj.path_id}: {len(hits)} matches")
    return hits[0] + 16


def apply_removal(raw, sf, obj, drop, add=None, defer=False):
    """Remove the pieces drop {layer: local indices} from the BakedWorldAsset obj in raw (the whole file's bytes, a
    bytearray) and append the records add to layer 0. Returns (file bytes, new object size, per-layer info, how it
    was stored): with nothing to change, raw itself, unchanged; if the object got no bigger, raw changed in place
    (store_object); if it grew, a new bytearray (raw is left as it was), or with defer=True a gamefile_index.Grown
    that describes the same bytes without assembling them."""
    if not any(len(v) for v in drop.values()) and (add is None or not len(add)):
        return raw, obj.byte_size, None, None
    bl = BakedLayers(type("G", (), {"raw": {"sharedassets2.assets": raw}})(), obj)
    new, info = remove_pieces(raw, bl, drop, add)
    del bl                                               # its views into raw are not used after this
    out, how = store_object(raw, sf, obj, new, defer=defer)
    return out, len(new), info, how


def a16(n):
    return (n + 15) & ~15


def object_table(raw, sf):
    """{path_id: offset of its object table entry} for a format 22+ file (path_id i64, byte_start i64 relative to the
    data offset, byte_size u32, type id i32: 24 bytes, in object order). Every entry is checked against sf."""
    h = sf.header
    ids = list(sf.objects.keys())
    o0 = sf.objects[ids[0]]
    first = raw.find(struct.pack("<qqI", o0.path_id, o0.byte_start - h.data_offset, o0.byte_size), 0, h.data_offset)
    if first < 0 or struct.unpack_from("<i", raw, first - 4)[0] != len(ids):
        raise ValueError("object table not where expected")
    out = {}
    for n, pid in enumerate(ids):
        o = sf.objects[pid]
        at = first + 24 * n
        if struct.unpack_from("<qqI", raw, at) != (pid, o.byte_start - h.data_offset, o.byte_size):
            raise ValueError(f"object table entry {n} (object {pid}) is not as expected")
        out[pid] = at
    return out


def store_object(raw, sf, obj, new, defer=False):
    """Put new (an object's new bytes) in place of obj in the serialized file raw (a bytearray). No bigger than before:
    written in place, the rest of its old bytes zeroed, its size in the object table updated; the file keeps its size
    and every other object its offset (returns raw, "in place"). Bigger: a new file in which every object after it
    moves by the same multiple of 16 bytes (their bytes unchanged, their offsets in the object table updated) and the
    header's file size is updated (returns the new bytearray, "grown"; with defer=True a gamefile_index.Grown that
    streams the same bytes when written). Format 22 and later, little-endian objects."""
    h = sf.header
    if h.version < 22:
        raise ValueError(f"serialized file format {h.version} is not supported (22 or later)")
    if len(new) % 4:
        raise ValueError(f"object rewritten to {len(new)} bytes, not a multiple of 4")
    if len(new) <= obj.byte_size:
        size_at = object_table_entry(raw, sf, obj)
        raw[obj.byte_start:obj.byte_start + len(new)] = new
        raw[obj.byte_start + len(new):obj.byte_start + obj.byte_size] = bytes(obj.byte_size - len(new))
        struct.pack_into("<I", raw, size_at, len(new))
        return raw, "in place"
    table = object_table(raw, sf)
    later = sorted((o for o in sf.objects.values() if o.byte_start > obj.byte_start), key=lambda o: o.byte_start)
    slot_end = later[0].byte_start if later else len(raw)
    if any(raw[obj.byte_start + obj.byte_size:slot_end]):
        raise ValueError("the bytes after the object are not padding")
    if struct.unpack_from(">IQQ", raw, 20) != (h.metadata_size, len(raw), h.data_offset):
        raise ValueError("file header not as expected")
    new_end = obj.byte_start + a16(len(new)) if later else obj.byte_start + len(new)
    delta = new_end - slot_end
    if later and (delta % 16 or (later[0].byte_start - h.data_offset) % 16 != (new_end - h.data_offset) % 16):
        raise ValueError("later objects would lose their alignment")
    if defer:                                            # the same file, streamed when written (tools/gamefile_index.py)
        from gamefile_index import Grown
        patches = [(table[obj.path_id] + 16, "<I", len(new))]
        patches += [(table[o.path_id] + 8, "<q", o.byte_start + delta - h.data_offset) for o in later]
        patches.append((24, ">Q", len(raw) + delta))
        return Grown(raw, h.data_offset, obj.byte_start, new, new_end, slot_end, patches), "grown"
    out = bytearray(len(raw) + delta)
    out[:obj.byte_start] = raw[:obj.byte_start]
    out[obj.byte_start:obj.byte_start + len(new)] = new
    out[new_end:] = raw[slot_end:]
    struct.pack_into("<I", out, table[obj.path_id] + 16, len(new))
    for o in later:
        struct.pack_into("<q", out, table[o.path_id] + 8, o.byte_start + delta - h.data_offset)
    struct.pack_into(">Q", out, 24, len(out))
    return out, "grown"


def check_layers(buf, start, size):
    """Parse a BakedWorldAsset from bytes (the object alone or a file) and check it is consistent: every layer parses
    to the end, links point at existing pieces (by index or by key). Returns the BakedLayers."""
    class _O:
        byte_start, byte_size = start, size
    bl = BakedLayers(type("G", (), {"raw": {"sharedassets2.assets": buf}})(), _O())
    for L in bl.layers:
        rows = L.link_rows
        if L.count == 0:
            if len(rows):
                raise ValueError(f"layer {L.name}: links but no pieces")
            continue
        L.link_pairs()
        if L.links_are_keys:
            bad = ~np.isin(rows["a"], L.rec["key"]) | ~np.isin(rows["b"], L.rec["key"])
        else:
            bad = (rows["a"] < 0) | (rows["a"] >= L.count) | (rows["b"] < 0) | (rows["b"] >= L.count)
        if bad.any():
            raise ValueError(f"layer {L.name}: {int(bad.sum())} links point at no piece")
    return bl


def typetree_pieces(assets_path, data_dir, path_id, stream=False):
    """Read the BakedWorldAsset path_id of a sharedassets2 file back with the game's own class layouts (the typetree
    generated from the game's code). Returns (pieces per layer, links per layer, byte size). stream=True: the file is
    read from disk as UnityPy needs it (its header, object table and this object) instead of whole into memory."""
    import UnityPy
    from pathlib import Path
    import crane_place
    import paths
    env = UnityPy.Environment()
    ggm = Path(data_dir) / "globalgamemanagers.assets"   # holds the script list the object points into; loaded here
    env.load_file(ggm.read_bytes(), name=str(ggm))       # so the read never depends on what lies in the working folder
    fh = open(assets_path, "rb") if stream else None
    try:
        return _typetree_pieces(env, fh if stream else Path(assets_path).read_bytes(), assets_path, data_dir, path_id,
                                crane_place, paths)
    finally:
        if fh is not None:
            fh.close()                                   # closed here: Windows cannot move an open file


def _typetree_pieces(env, source, assets_path, data_dir, path_id, crane_place, paths):
    from pathlib import Path
    env.load_file(source, name=str(assets_path))
    sf = next(f for n, f in env.files.items() if n == str(assets_path))
    asm = paths.game_binary(data_dir)
    if asm is None:
        raise FileNotFoundError(f"the game's code (GameAssembly) was not found beside {data_dir}")
    env.typetree_generator = crane_place._generator(str(asm), str(Path(data_dir) / "il2cpp_data" / "Metadata" / "global-metadata.dat"),
                                                    sf.unity_version)
    o = sf.objects[path_id]
    tt = o.read_typetree()
    ent = tt.get("_entries") or []
    out = ([len(e["Pieces"]) for e in ent], [len(e["Links"]) for e in ent], int(o.byte_size))
    del tt, ent, o, sf, env
    import gc
    gc.collect()
    return out
