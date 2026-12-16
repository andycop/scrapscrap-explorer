# SPDX-License-Identifier: GPL-3.0-or-later
"""The visual mesh of every spawnable definition the baked world uses, for the settle and the physics (tools/settle.py,
tools/physics.py). The boxes the rest of the build works on come from tools/shapes.py; this module does not change them.

A piece record (scrap.REC) holds pos, rot and half. The editor's model, not a fact in docs/game-facts.md: pos is where
the piece's visual mesh is anchored (its pivot), and the mesh stands at pos + R (s * v) for each of its vertices v. s
is 1, except for definitions whose visual is marked to scale with the body (SpawnableVisualScaling.ScaleWithBody,
read from the definition: building parts, beams): there the editor takes s as the record half over the body's
unscaled half (BodyTemplate: the shape's half size, or the pivot-centred box around a compound's parts). On the
shipped map that scale puts 99 % of those pieces against their neighbours by the settle's own check
(tools/settle.py), where an unscaled mesh leaves 44 % in the air.

Per definition (rec["tmpl"], a SpawnableDefinition in sharedassets2.assets, read from its bytes): its visual mesh, the
mesh's bounds about the pivot (bc, be) and whether it scales with the body.
"""
import struct
import numpy as np
from ss import ASSETS
from shapes import euler_R                              # the part angle order measured there

# byte offsets after m_Name (IL2CPP typetree-less layout, game build 27323992; checked when read)
SD_TEMPLATE, SD_MESH, SD_SCALING = 0, 40, 84           # BodyTemplate PPtr, _visualMesh PPtr, _visualScaling (u8)
BT_PRIM, BT_BOX, BT_SPHERE, BT_CAPSULE, BT_CYL, BT_PARTS = 0, 4, 32, 44, 52, 84
PART_SIZE = 60                                         # BodyTemplatePart: prim, pos, euler, box, sphere, capsule r+hh, cylinder r+h
SCALE_WITH_BODY = 2


def _after_name(buf, o):
    n = struct.unpack_from("<i", buf, o.byte_start + 28)[0]
    return bytes(buf[o.byte_start + 32:o.byte_start + 32 + n]).decode("utf-8", "replace"), o.byte_start + 32 + ((n + 3) & ~3)


def _prim_half(prim, box, sphere, cap_r, cap_hh, cyl_r, cyl_h):
    """Half size of one primitive about its own centre (capsules and cylinders stand along y)."""
    if prim == 0: return np.asarray(box, float)
    if prim == 1: return np.full(3, sphere)
    if prim == 2: return np.array([cap_r, cap_hh + cap_r, cap_r])
    return np.array([cyl_r, 0.5 * cyl_h, cyl_r])


def _body_half(buf, o):
    """The unscaled half that a piece record of this body would hold (see the module notes)."""
    at = _after_name(buf, o)[1]
    f = lambda k: struct.unpack_from("<f", buf, at + k)[0]
    v = lambda k: np.array(struct.unpack_from("<3f", buf, at + k), float)
    prim = buf[at + BT_PRIM]
    if prim > 4:
        raise ValueError(f"body template primitive {prim}")
    if prim < 4:
        return _prim_half(prim, v(BT_BOX), f(BT_SPHERE), f(BT_CAPSULE), f(BT_CAPSULE + 4), f(BT_CYL), f(BT_CYL + 4))
    n = struct.unpack_from("<i", buf, at + BT_PARTS)[0]
    if not 0 < n < 256:
        raise ValueError(f"compound body with {n} parts")
    reach = np.zeros(3)
    for k in range(n):
        p = at + BT_PARTS + 4 + k * PART_SIZE
        pf = lambda j: struct.unpack_from("<f", buf, p + j)[0]
        pv = lambda j: np.array(struct.unpack_from("<3f", buf, p + j), float)
        h = np.abs(euler_R(pv(16))) @ _prim_half(buf[p], pv(28), pf(40), pf(44), pf(48), pf(52), pf(56))
        reach = np.maximum(reach, np.abs(pv(4)) + h)
    return reach


class Meshes:
    """Every spawnable definition the baked world uses (ids: the records' tmpl path ids, sorted)."""

    def __init__(self, game, tmpl_ids):
        F, buf = game.files[ASSETS], game.raw[ASSETS]
        self.ids = np.unique(np.asarray(tmpl_ids, np.int64))
        n = len(self.ids)
        self.names, self.mesh_pid = [], np.zeros(n, np.int64)
        self.bc, self.be, self.ref = np.zeros((n, 3)), np.zeros((n, 3)), np.ones((n, 3))
        self.scales = np.zeros(n, bool)
        for k, t in enumerate(self.ids):
            o = F.objects[int(t)]
            name, at = _after_name(buf, o)
            fb, pb = struct.unpack_from("<iq", buf, at + SD_TEMPLATE)
            fm, pm = struct.unpack_from("<iq", buf, at + SD_MESH)
            mo = F.objects.get(pm) if fm == 0 else None
            bo = F.objects.get(pb) if fb == 0 else None
            if mo is None or mo.type.name != "Mesh" or bo is None or bo.type.name != "MonoBehaviour":
                raise ValueError(f"{name}: spawnable definition layout is not what was expected")
            aabb = mo.read().m_LocalAABB
            self.names.append(name); self.mesh_pid[k] = pm
            self.bc[k] = (aabb.m_Center.x, aabb.m_Center.y, aabb.m_Center.z)
            self.be[k] = (aabb.m_Extent.x, aabb.m_Extent.y, aabb.m_Extent.z)
            sv = buf[at + SD_SCALING]                   # the shipped map's definitions hold 0 or 2 (SCALE_WITH_BODY):
            if sv not in (0, SCALE_WITH_BODY):          # any other value is a layout or a scaling this model doesn't know
                raise ValueError(f"{name}: visual scaling {sv} is not what was expected")
            self.scales[k] = sv == SCALE_WITH_BODY
            if self.scales[k]:
                self.ref[k] = np.maximum(_body_half(buf, bo), 1e-4)

    def index(self, tmpl):
        k = np.searchsorted(self.ids, np.asarray(tmpl, np.int64))
        if not np.array_equal(self.ids[np.minimum(k, len(self.ids) - 1)], tmpl):
            raise KeyError("a piece's definition is not in the table")
        return k

    def scale(self, tmpl, half):
        """Per piece scale of its mesh (1 unless its visual scales with the body)."""
        k = self.index(tmpl)
        return np.where(self.scales[k][:, None], np.asarray(half, float) / self.ref[k], 1.0)

    def meshes(self, game):
        """Visual meshes of every definition: (V, T, v_off, t_off), vertices about the pivot, unscaled."""
        from UnityPy.helpers.MeshHelper import MeshHandler
        F = game.files[ASSETS]
        Vs, Ts = [], []
        for pm in self.mesh_pid:
            mh = MeshHandler(F.objects[int(pm)].read()); mh.process()
            Vs.append(np.asarray(mh.m_Vertices, np.float64).reshape(-1, 3))
            Ts.append(np.concatenate([np.asarray(s, np.int64).reshape(-1, 3) for s in mh.get_triangles()]))
        vo = np.zeros(len(Vs) + 1, np.int64); vo[1:] = np.cumsum([len(v) for v in Vs])
        to = np.zeros(len(Ts) + 1, np.int64); to[1:] = np.cumsum([len(t) for t in Ts])
        return np.concatenate(Vs), np.concatenate(Ts), vo, to
