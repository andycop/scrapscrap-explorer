# SPDX-License-Identifier: GPL-3.0-or-later
"""Move the player's base in a built level2, as one piece.

Everything of the base hangs under one transform, Level/Base: the house, the machines, the robot dock, the tower's
marker, the oxygen zone and the player's start (Level/Base/PlayerSpawn). Three objects outside it are placed at the
base by copied positions, not by reference, and move with it: the ending's tower top
(EndSequenceController/Holder/TowerTopPoint, with the ending camera and the tower's collapse), the house's interior
lighting volume (Raymarch Radiance Volume (Hut), its baked data is relative to its own transform) and a switched-off
probe placement box (Raymarch Probe Placement Area (Hub)). The references into the base (the start point, the oxygen
zone, the compass's base marker) are object ids and follow by themselves.

Each move is a same-size patch of one transform's m_LocalPosition (12 bytes). Every parent of a patched transform
must be unrotated and unscaled, so a world offset is the same local offset; anything else stops the move.

  move(raw, delta)                    -> (new bytes, rows): delta is the world offset (dx, dy, dz) in metres
  verify(before, after, rows, delta)  -> (problems, facts): read back from the bytes (see verify)
"""
import struct

import numpy as np

ROOT = "Level/Base"
OUTSIDE = ("EndSequenceController/Holder/TowerTopPoint", "Raymarch Radiance Volume (Hut)",
           "Raymarch Probe Placement Area (Hub)")
START = "Level/Base/PlayerSpawn"
POS = 12 + 16                       # Transform: m_GameObject PPtr (12 bytes), m_LocalRotation (16), m_LocalPosition
TF_TYPES = ("Transform", "RectTransform")
TOL_M = 1e-3                        # a moved transform's world offset may differ from the delta by this (float32)
STILL_M = 1e-4                      # a transform that moves by more than this has moved


class BaseMoveError(ValueError):
    """The base cannot be moved in these game files. The message is plain words."""


def load(raw):
    import UnityPy
    env = UnityPy.Environment()
    env.load_file(bytes(raw), name="level2")
    return env, next(iter(env.files.values()))


class Scene:
    """The transforms of a level2 (Transform and RectTransform): parsed objects, paths and world matrices."""

    def __init__(self, raw):
        self.env, self.sf = load(raw)
        self.T = {pid: o.read() for pid, o in self.sf.objects.items() if o.type.name in TF_TYPES}
        self.parent = {pid: (t.m_Father.path_id if t.m_Father and t.m_Father.path_id in self.T else 0) for pid, t in self.T.items()}
        self._name, self._path, self._world = {}, {}, {}
        self.by_path = {}
        for pid in self.T:
            self.by_path.setdefault(self.path(pid), []).append(pid)

    def name(self, pid):
        if pid not in self._name:
            self._name[pid] = self.T[pid].m_GameObject.read().m_Name
        return self._name[pid]

    def path(self, pid):
        if pid not in self._path:
            f = self.parent[pid]
            self._path[pid] = (self.path(f) + "/" if f else "") + self.name(pid)
        return self._path[pid]

    def one(self, path):
        ids = self.by_path.get(path, [])
        if len(ids) != 1:
            raise BaseMoveError(f"level2 has {len(ids)} objects called {path} (the base move needs exactly one)")
        return ids[0]

    @staticmethod
    def local(t):
        p, q, s = t.m_LocalPosition, t.m_LocalRotation, t.m_LocalScale
        x, y, z, w = q.x, q.y, q.z, q.w
        r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                      [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                      [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        m = np.eye(4)
        m[:3, :3] = r * np.array([s.x, s.y, s.z])
        m[:3, 3] = [p.x, p.y, p.z]
        return m

    def world(self, pid):
        if pid not in self._world:
            f = self.parent[pid]
            m = self.local(self.T[pid])
            self._world[pid] = self.world(f) @ m if f else m
        return self._world[pid]

    def world_pos(self, pid):
        return self.world(pid)[:3, 3].copy()

    def subtree(self, pid):
        kids = {}
        for c, f in self.parent.items():
            kids.setdefault(f, []).append(c)
        out, stack = set(), [pid]
        while stack:
            p = stack.pop()
            out.add(p)
            stack.extend(kids.get(p, []))
        return out


def move(raw, delta):
    """Patch Level/Base and the three outside objects by the world offset delta (dx, dy, dz). Returns (new bytes,
    rows): per object its name, transform path id, file offset and old and new local position."""
    delta = np.asarray(delta, np.float64)
    sc = Scene(raw)
    out = bytearray(raw)
    rows = []
    for name in (ROOT,) + OUTSIDE:
        pid = sc.one(name)
        f = sc.parent[pid]
        while f:                                         # a world offset is the same local offset
            m = sc.local(sc.T[f])[:3, :3]
            if not np.allclose(m, np.eye(3), atol=1e-6):
                raise BaseMoveError(f"{sc.path(f)} (a parent of {name}) is turned or scaled in level2; the base cannot be moved")
            f = sc.parent[f]
        o, t = sc.sf.objects[pid], sc.T[pid]
        at = o.byte_start + POS
        old = struct.unpack_from("<3f", out, at)
        if old != tuple(float(np.float32(v)) for v in (t.m_LocalPosition.x, t.m_LocalPosition.y, t.m_LocalPosition.z)):
            raise BaseMoveError(f"{name}: its position is not where the base move expects it in level2")
        new = tuple(float(np.float32(np.float64(old[k]) + delta[k])) for k in range(3))
        struct.pack_into("<3f", out, at, *new)
        rows.append(dict(object=name, path_id=int(pid), offset=int(at), old=[float(v) for v in old], new=list(new)))
    del sc
    return bytes(out), rows


def verify(before, after, rows, delta):
    """Read the moved level2 back against the one before the move. Problems (plain words, empty when all is well):
      - same size, same objects; the only bytes that differ are the 12 position bytes of the patched transforms,
        holding the new positions (so no reference, name or other field changed and nothing was added or lost)
      - every transform under Level/Base and under the three outside objects moved by exactly delta (TOL_M), and
        no other transform in the scene moved
    facts: counts, the base's and the start's world positions before and after."""
    delta = np.asarray(delta, np.float64)
    probs = []
    if len(before) != len(after):
        probs.append(f"level2 changed size ({len(before)} to {len(after)} bytes)")
        return probs, {}
    a, b = np.frombuffer(before, np.uint8), np.frombuffer(after, np.uint8)
    allowed = np.zeros(len(a), bool)
    for r in rows:
        allowed[r["offset"]:r["offset"] + 12] = True
    stray = np.flatnonzero((a != b) & ~allowed)
    if len(stray):
        probs.append(f"{len(stray)} bytes of level2 outside the moved positions changed")
    for r in rows:
        if struct.unpack_from("<3f", after, r["offset"]) != tuple(r["new"]):
            probs.append(f"{r['object']}: the new position does not read back")
    s0, s1 = Scene(before), Scene(after)
    if set(s0.sf.objects) != set(s1.sf.objects) or set(s0.T) != set(s1.T):
        probs.append(f"level2 objects changed ({len(s0.sf.objects)} before, {len(s1.sf.objects)} after)")
        return probs, {}
    expect = set()
    for r in rows:
        expect |= s0.subtree(r["path_id"])
    moved, off = set(), []
    for pid in s0.T:
        d = s1.world_pos(pid) - s0.world_pos(pid)
        if np.abs(d).max() > STILL_M:
            moved.add(pid)
        if pid in expect:
            off.append(float(np.abs(d - delta).max()))
    worst = max(off) if off else 0.0
    if moved != expect:
        extra, missing = sorted(moved - expect), sorted(expect - moved)
        if extra:
            probs.append(f"{len(extra)} objects outside the base moved (first: {s1.path(extra[0])})")
        if missing:
            probs.append(f"{len(missing)} objects of the base did not move (first: {s1.path(missing[0])})")
    if worst > TOL_M:
        probs.append(f"objects of the base moved by up to {worst:.4f} m more or less than the base")
    sp = s0.one(START)
    facts = dict(objects=len(s1.sf.objects), transforms=len(s1.T), transforms_moved=len(moved), transforms_expected=len(expect),
                 largest_error_m=worst, base_before=s0.world_pos(rows[0]["path_id"]).tolist(),
                 base_after=s1.world_pos(rows[0]["path_id"]).tolist(), start_before=s0.world_pos(sp).tolist(),
                 start_after=s1.world_pos(sp).tolist())
    del s0, s1
    return probs, facts
