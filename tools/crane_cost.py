# SPDX-License-Identifier: GPL-3.0-or-later
"""Read and set a crane's unlock price: CraneView._powerCost (power cells) and CraneView._ramCost (RAM).

How the game uses them (GameAssembly, BAP.SCRAP):
- CraneView.get_UnlockPowerCost / get_UnlockRamCost return max(0, _powerCost) / max(0, _ramCost).
- CraneRegister.PatchFromView copies both into the crane entity's CraneUnlock component
  {PowerCost, RamCost, Unlocked = GameSave.HasCrane(_saveId)}.
- CraneView.CanPayUnlock / TryPayUnlock read that component and withdraw exactly PowerCost items of kind 2 (power
  cell) and RamCost items of kind 3 (RAM) from the player's inventory, then mark it unlocked and record the save id.
  There is no co-op scaling and no global price table, so every crane (original or clone) has its own price.
- CraneAutoSystem skips a crane whose CraneUnlock is not unlocked while any cost is above 0, so a crane priced 0/0
  counts as unlocked for the Auto Crane skill.

The fields sit after two variable-length lists (_scanRenderers, _interactColliders), so their byte offsets differ per
crane and per build. Everything here goes through the object's typetree (the generator-built node from the build's
GameAssembly), never a fixed offset, and works on objects whose bytes were replaced with set_raw_data (clones).
"""
import copy

from UnityPy.helpers import TypeTreeHelper
from UnityPy.streams import EndianBinaryReader, EndianBinaryWriter

FIELDS = ("_powerCost", "_ramCost")
CAPS = {"_powerCost": 9999, "_ramCost": 99}     # sane upper bounds: a full shipped run yields ~8.8k cells and 28 RAM


def _cls_of(obj):
    from crane_rules import cls_of                 # tools/ on sys.path, as for the other tools
    return cls_of(obj)


def is_crane_view(obj):
    return obj.type.name == "MonoBehaviour" and _cls_of(obj) == "CraneView"


def crane_views(sf):
    """Every CraneView object in a SerializedFile, by path id."""
    return {pid: o for pid, o in sorted(sf.objects.items()) if is_crane_view(o)}


def raw_of(obj):
    """The object's current bytes: the replacement set with set_raw_data if any, else the bytes in the file."""
    return obj.data if obj.data is not None else obj.get_raw_data()


def _node(obj):
    return obj._get_typetree_node()


def _parse(obj, raw, node=None):
    reader = EndianBinaryReader(raw, endian=obj.reader.endian)
    return TypeTreeHelper.read_typetree(node or _node(obj), reader, as_dict=True, byte_size=len(raw),
                                        check_read=True, assetsfile=obj.assets_file)


def _write(obj, tree, node=None):
    w = EndianBinaryWriter(endian=obj.reader.endian)
    TypeTreeHelper.write_typetree(tree, node or _node(obj), w, obj.assets_file)
    return w.bytes


def read_costs(obj, raw=None):
    """(power, ram) as stored on the CraneView."""
    t = _parse(obj, raw_of(obj) if raw is None else raw)
    return t["_powerCost"], t["_ramCost"]


def cost_offsets(obj, raw=None):
    """{field: byte offset} of _powerCost and _ramCost in the object's raw data, found through the typetree: the
    tree is written back once unchanged (must reproduce the bytes exactly) and once per field with that field's value
    flipped; the only bytes that change are that field's 4 bytes."""
    raw = raw_of(obj) if raw is None else raw
    node = _node(obj)
    tree = _parse(obj, raw, node)
    if _write(obj, tree, node) != raw:
        raise RuntimeError("typetree round trip is not byte exact; refusing to locate fields")
    out = {}
    for f in FIELDS:
        t = copy.deepcopy(tree)
        t[f] = tree[f] ^ 0x5A5A5A5A
        b = _write(obj, t, node)
        diff = [i for i in range(len(raw)) if b[i] != raw[i]] if len(b) == len(raw) else None
        if not diff or diff[0] // 4 != diff[-1] // 4:      # all changed bytes inside one aligned int32
            raise RuntimeError(f"{f}: changing it did not change exactly one int32 ({diff})")
        out[f] = diff[0] - (diff[0] % 4)
    if out["_ramCost"] != out["_powerCost"] + 4:
        raise RuntimeError(f"unexpected layout {out}")
    return out


def check_value(field, value):
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field} must be an int, got {value!r}")
    if not 0 <= value <= CAPS[field]:
        raise ValueError(f"{field} must be within 0..{CAPS[field]}, got {value}")
    return value


def patched_bytes(obj, power=None, ram=None, raw=None):
    """New raw bytes for the CraneView with the given price (None keeps a value). Self-checked: same length, only the
    two cost fields' bytes may differ, and the new bytes read back to exactly the requested values with every other
    field unchanged."""
    if not is_crane_view(obj):
        raise TypeError(f"path id {obj.path_id} is not a CraneView")
    raw = raw_of(obj) if raw is None else raw
    node = _node(obj)
    tree = _parse(obj, raw, node)
    want = {"_powerCost": tree["_powerCost"] if power is None else check_value("_powerCost", power),
            "_ramCost": tree["_ramCost"] if ram is None else check_value("_ramCost", ram)}
    offs = cost_offsets(obj, raw)
    new_tree = copy.deepcopy(tree)
    new_tree.update(want)
    new = _write(obj, new_tree, node)
    # self-check 1: only the cost bytes changed
    allowed = {offs[f] + k for f in FIELDS for k in range(4)}
    if len(new) != len(raw):
        raise RuntimeError("patched object changed size")
    stray = [i for i in range(len(raw)) if new[i] != raw[i] and i not in allowed]
    if stray:
        raise RuntimeError(f"bytes outside the cost fields changed at {stray[:8]}")
    # self-check 2: read back
    back = _parse(obj, new, node)
    if (back["_powerCost"], back["_ramCost"]) != (want["_powerCost"], want["_ramCost"]):
        raise RuntimeError(f"read back {back['_powerCost']}, {back['_ramCost']} != {want}")
    if {k: v for k, v in back.items() if k not in FIELDS} != {k: v for k, v in tree.items() if k not in FIELDS}:
        raise RuntimeError("other fields changed on read back")
    return new


def set_costs(obj, power=None, ram=None):
    """Patch the CraneView in place (set_raw_data); returns (old, new) as ((power, ram), (power, ram))."""
    old = read_costs(obj)
    new = patched_bytes(obj, power, ram)
    obj.set_raw_data(new)
    return old, read_costs(obj)
