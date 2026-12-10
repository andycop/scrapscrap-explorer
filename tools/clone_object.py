# SPDX-License-Identifier: GPL-3.0-or-later
"""Clone a GameObject subtree inside a Unity SerializedFile (a scene such as level2) with UnityPy.

The clone gets fresh path IDs (max existing + 1, ...), the same type and serialized type entries as its source, and
every PPtr that points inside the subtree is remapped to the clone. PPtrs that point outside the subtree (parent
Transform, other scene objects, other files) are kept as they are. The clone's root Transform is appended to its
parent's m_Children (or left as a scene root when the source has no parent).

PPtrs are found twice, independently, and the two must agree before anything is written:
  1. by structure: read_typetree() (MonoBehaviours need the generated typetree, editor/gamefiles.py), remap every
     {m_FileID: 0, m_PathID: <subtree id>} node, write it back with the same typetree;
  2. by bytes: every 4-byte-aligned (int32 0, int64 <subtree id>) pattern in the raw data.
The typetree path is only trusted for an object when writing its unmodified tree back reproduces its raw bytes.

Usage as a library:
    from clone_object import clone_subtree
    result = clone_subtree(sf, "Level/Cranes/Machine_Crane", edit=callback)
"""
import struct
import attrs
from UnityPy.helpers import TypeTreeHelper
from UnityPy.streams import EndianBinaryWriter


def transforms_by_path(sf):
    """Map scene path -> [Transform path IDs] for a SerializedFile."""
    tf = {pid: o for pid, o in sf.objects.items() if o.type.name in ("Transform", "RectTransform")}
    parsed = {pid: o.read() for pid, o in tf.items()}
    names = {pid: t.m_GameObject.read().m_Name for pid, t in parsed.items()}
    out = {}
    for pid, t in parsed.items():
        parts, cur = [], pid
        while cur:
            parts.append(names[cur])
            cur = parsed[cur].m_Father.m_PathID if parsed[cur].m_Father else 0
        out.setdefault("/".join(reversed(parts)), []).append(pid)
    return out


def find_transform(sf, path, index=None):
    ids = transforms_by_path(sf).get(path, [])
    if index is None and len(ids) != 1:
        raise KeyError(f"{path}: {len(ids)} matches")
    return ids[index or 0]


def subtree_ids(sf, root_tf):
    """Every object in the subtree under Transform root_tf, depth first: Transform, GameObject, its other
    components, then the children. Returns [(path_id, role)] where role is 'Transform', 'GameObject' or 'component'."""
    out = []
    def walk(pid):
        t = sf.objects[pid].read()
        out.append((pid, "Transform"))
        go_id = t.m_GameObject.m_PathID
        out.append((go_id, "GameObject"))
        for c in sf.objects[go_id].read().m_Component:
            cid = c.component.m_PathID
            if cid != pid:
                out.append((cid, "component"))
        for ch in t.m_Children:
            walk(ch.m_PathID)
    walk(root_tf)
    ids = [p for p, _ in out]
    assert len(ids) == len(set(ids)), "an object appears twice in the subtree"
    return out


def iter_pptrs(node, path=""):
    """Yield (path, dict) for every PPtr-shaped dict in a parsed typetree."""
    if isinstance(node, dict):
        if set(node) == {"m_FileID", "m_PathID"}:
            yield path, node
            return
        for k, v in node.items():
            yield from iter_pptrs(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from iter_pptrs(v, f"{path}[{i}]")


def typetree_node(obj):
    return obj._get_typetree_node()


def write_tree(obj, tree, node=None):
    node = node or typetree_node(obj)
    w = EndianBinaryWriter(endian=obj.reader.endian)
    TypeTreeHelper.write_typetree(tree, node, w, obj.assets_file)
    return w.bytes


def byte_remap(raw, mapping):
    """Replace every 4-aligned (int32 0, int64 old) with (0, new). Returns (bytes, [(offset, old, new)])."""
    b = bytearray(raw)
    hits = []
    for old, new in mapping.items():
        key = struct.pack("<iq", 0, old)
        i = b.find(key)
        while i >= 0:
            if i % 4 == 0:
                hits.append((i, old, new))
            i = b.find(key, i + 1)
    for i, old, new in hits:
        struct.pack_into("<iq", b, i, 0, new)
    return bytes(b), sorted(hits)


def clone_subtree(sf, root, edit=None, first_id=None, attach=True):
    """Clone the subtree whose root Transform is `root` (a path ID or a unique scene path).

    edit(src_pid, role, type_name, tree) may change the clone's parsed tree in place (positions, names, ids); it is
    called after PPtr remapping. Objects whose typetree does not round-trip fall back to byte remapping and cannot
    be edited (edit must then return without changes for them; this is checked).

    Returns a dict with the id mapping, the parent that was changed, and a per-object report.
    """
    root_tf = find_transform(sf, root) if isinstance(root, str) else root
    members = subtree_ids(sf, root_tf)
    start = first_id or (max(sf.objects) + 1)
    mapping = {pid: start + i for i, (pid, _) in enumerate(members)}
    assert not (set(mapping.values()) & set(sf.objects)), "new path IDs collide with existing objects"

    report, new_objs = [], {}
    for pid, role in members:
        src = sf.objects[pid]
        raw = src.get_raw_data()
        by_bytes, hits = byte_remap(raw, mapping)
        entry = {"src": pid, "new": mapping[pid], "type": src.type.name, "role": role, "size": len(raw),
                 "byte_hits": len(hits), "method": None, "pptrs_internal": 0, "pptrs_other": 0}
        tree = None
        try:
            node = typetree_node(src)
            tree = src.read_typetree(nodes=node)
            if write_tree(src, tree, node) != raw:
                entry["note"] = "typetree does not round-trip"
                tree = None
        except Exception as e:
            entry["note"] = f"typetree unreadable: {type(e).__name__}: {e}"
            tree = None
        if tree is not None:
            n_int = n_oth = 0
            for _, p in iter_pptrs(tree):
                if p["m_FileID"] == 0 and p["m_PathID"] in mapping:
                    p["m_PathID"] = mapping[p["m_PathID"]]; n_int += 1
                elif p["m_PathID"] != 0:
                    n_oth += 1
            remapped = write_tree(src, tree, node)
            if remapped != by_bytes:
                raise RuntimeError(f"object {pid} ({src.type.name}): typetree remap and byte remap disagree")
            entry.update(method="typetree", pptrs_internal=n_int, pptrs_other=n_oth)
            if edit:
                edit(pid, role, src.type.name, tree)
                data = write_tree(src, tree, node)
            else:
                data = remapped
        else:
            entry["method"] = "bytes"
            if edit:
                probe = {}
                edit(pid, role, src.type.name, probe)
                assert not probe, f"object {pid}: cannot apply edits without a typetree"
            data = by_bytes
        clone = attrs.evolve(src, path_id=mapping[pid])
        clone.data = None
        clone.set_raw_data(data)
        new_objs[mapping[pid]] = clone
        report.append(entry)

    sf.objects.update(new_objs)

    parent = None
    if attach:
        t = sf.objects[root_tf].read()
        if t.m_Father and t.m_Father.m_PathID:
            parent = t.m_Father.m_PathID
            assert t.m_Father.m_FileID == 0
            po = sf.objects[parent]
            node = typetree_node(po)
            # UnityPy reads an object from the file's original bytes, not from set_raw_data, so a parent already
            # edited by an earlier clone must be continued from the tree kept here, not re-read (else the earlier
            # clones' children are lost).
            edited = sf.__dict__.setdefault("_clone_edited_parents", {})
            ptree = edited.get(parent)
            if ptree is None:
                ptree = po.read_typetree(nodes=node)
                assert write_tree(po, ptree, node) == po.get_raw_data(), "parent Transform typetree does not round-trip"
                edited[parent] = ptree
            ptree["m_Children"].append({"m_FileID": 0, "m_PathID": mapping[root_tf]})
            po.set_raw_data(write_tree(po, ptree, node))
    return {"mapping": mapping, "root": root_tf, "new_root": mapping[root_tf], "parent": parent, "report": report}
