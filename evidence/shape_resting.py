"""Do resting pieces of the shipped map sit on the ground when the collision shape is placed from the template?

Backs: F-003 (measured: median clearance of the lowest resting pieces with the template's shape and offset),
and prints the READ values behind F-004 and F-005 (safe box half extents and offsets; the range of template box
half extents).
Read only. Reads sharedassets2.assets (templates, baked records, terrain) from
`paths.pristine_dir()`, with type information from `paths.game_data_dir()`. Nothing is written.

Run (from the repository root; a few minutes, the asset file is large):
  .venv/bin/python -I evidence/shape_resting.py

Method. A piece record holds a position that is the template's pivot, a rotation and a half extent. The collision
shape is the template's own (box, cylinder or compound of boxes and cylinders), placed in the piece's frame at the
template's local offset, with the order Rz Ry Rx (x first, then y, then z) for the shape and part angles. The order matters for only a few
compound templates (for example SD_MetalFan01); with the other order (Ry Rx Rz) the overall median is the same,
the compound 5 cm share is 90 instead of 91 percent. Templates that scale per
instance (`scalableInstances`) are skipped because the scale is not recovered. For every other template with 20 or
more records in layer 0, the lowest 5 percent of its pieces by pivot height above the terrain are taken (the
resting ones). Per piece, clearance = the lowest sample point of the shape minus the terrain under that point
(bilinear on the game's height grid).

Output: per primitive type and for all, the median clearance of those pieces with the true shape ("TRUE") and with a
plain box centred on the record position ("EDITOR", the model used up to editor 1.1.0), then the safe templates'
read values and the template box half extent range. F-003 is the overall TRUE median.
"""
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor"), str(REPO / "tools")]
import UnityPy  # noqa: E402
import paths  # noqa: E402
import crane_place  # noqa: E402
from crane_rules import cls_of  # noqa: E402
from ss import Game, ASSETS  # noqa: E402
from baked_layers import BakedLayers  # noqa: E402

SG8 = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)], float)
NRIM = 16
_ang = np.linspace(0, 2 * np.pi, NRIM, endpoint=False)
CYL = np.concatenate([np.stack([np.cos(_ang), np.full(NRIM, s), np.sin(_ang)], 1) for s in (-1, 1)])


def v3(x):
    return np.array([x["x"], x["y"], x["z"]], float)


def euler_R(e):
    """Template Euler angles (degrees) to a rotation matrix: x first, then y, then z (R = Rz Ry Rx), the order that fits
    the shipped records and that the editor's shape table uses."""
    x, y, z = np.radians(e)
    Rx = np.array([[1, 0, 0], [0, np.cos(x), -np.sin(x)], [0, np.sin(x), np.cos(x)]])
    Ry = np.array([[np.cos(y), 0, np.sin(y)], [0, 1, 0], [-np.sin(y), 0, np.cos(y)]])
    Rz = np.array([[np.cos(z), -np.sin(z), 0], [np.sin(z), np.cos(z), 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def quat_R(q):
    x, y, z, w = np.asarray(q, np.float64).T
    return np.stack([np.stack([1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], 1),
                     np.stack([2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], 1),
                     np.stack([2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)], 1)], 1)


def part_points(ptype, centre, Rl, dims):
    if ptype == 0:
        return centre + (SG8 * dims) @ Rl.T
    r, hh = dims
    return centre + (CYL * [r, hh, r]) @ Rl.T


def bilinear(A, ox, oz, c, x, z):
    n = A.shape[0]
    fx = np.clip((np.asarray(x, np.float64) - ox) / c, 0, n - 1.001)
    fz = np.clip((np.asarray(z, np.float64) - oz) / c, 0, n - 1.001)
    i, j = np.floor(fx).astype(int), np.floor(fz).astype(int)
    u, v = fx - i, fz - j
    return A[j, i]*(1-u)*(1-v) + A[j, i+1]*u*(1-v) + A[j+1, i]*(1-u)*v + A[j+1, i+1]*u*v


def clearance(pts, ground):
    sh = pts.shape[:2]
    x, y, z = pts[..., 0].ravel(), pts[..., 1].ravel(), pts[..., 2].ravel()
    ok = ~np.isnan(x)
    g = np.full(x.shape, np.nan)
    g[ok] = ground(x[ok], z[ok])
    return np.nanmin((y - g).reshape(sh), 1)


GDIR, PD = paths.game_data_dir(), paths.pristine_dir()
env = UnityPy.Environment()
env.load_file((GDIR / "globalgamemanagers.assets").read_bytes(), name=str(GDIR / "globalgamemanagers.assets"))
env.load_file((PD / ASSETS).read_bytes(), name=ASSETS)
sf = next(f for n, f in env.files.items() if n.endswith(ASSETS))
env.typetree_generator = crane_place._generator(str(paths.game_binary(GDIR)), str(GDIR / "il2cpp_data" / "Metadata" / "global-metadata.dat"), sf.unity_version)
g = Game(str(GDIR), str(PD))
core = g.core()
H = core.world_heights().astype(np.float64)
ox, oz, cs = float(core.origin[0]), float(core.origin[2]), float(core.scale[0])
ground = lambda x, z: bilinear(H, ox, oz, cs, x, z)  # noqa: E731
ba = next(o for o in g.files[ASSETS].objects.values() if o.type.name == "MonoBehaviour" and cls_of(o) == "BakedWorldAsset")
bl = BakedLayers(g, ba)
rec = np.concatenate([L.rec for L in bl.layers])
lay = np.concatenate([np.full(len(L.rec), i) for i, L in enumerate(bl.layers)])
print(len(rec), "records in", len(bl.layers), "layers")

name, scal, prim, local = {}, {}, {}, {}
box_halves = []
for t in np.unique(rec["tmpl"]):
    t = int(t)
    sd = sf.objects[t].read_typetree()
    bt = sf.objects[sd["Template"]["m_PathID"]].read_typetree()
    name[t], scal[t], prim[t] = sd["m_Name"], bool(bt["scalableInstances"]), bt["primitive"]
    parts = []
    if bt["parts"]:
        for q in bt["parts"]:
            dims = v3(q["BoxHalfExtents"]) if q["Primitive"] == 0 else (q["CylinderRadius"], q["CylinderHeight"] / 2)
            parts.append(part_points(q["Primitive"], v3(q["LocalPosition"]), euler_R(v3(q["LocalEulerAngles"])), dims))
    else:
        p = bt["primitive"]
        dims = v3(bt["boxHalfExtents"]) if p == 0 else (bt["cylinderRadius"], bt["cylinderHeight"] / 2)
        parts.append(part_points(p, v3(bt["shapeLocalOffset"]), euler_R(v3(bt["shapeLocalEuler"])), dims))
        if p == 0:
            box_halves.append(v3(bt["boxHalfExtents"]))
        if name[t].startswith("SD_DiskSafe"):
            print(f"READ {name[t]} (id {t}): boxHalfExtents {np.round(v3(bt['boxHalfExtents']), 4).tolist()}, shapeLocalOffset {np.round(v3(bt['shapeLocalOffset']), 4).tolist()}")
    local[t] = np.concatenate(parts)
if box_halves:
    bh = np.array(box_halves)
    print(f"READ box half extents over {len(bh)} single-box templates: smallest {bh.min():.3f}, largest {bh.max():.3f} m")
g.close()

K = max(len(p) for p in local.values())
pos = rec["pos"].astype(np.float64)
R = quat_R(rec["rot"])
tmpl = rec["tmpl"].astype(np.int64)
piv = pos[:, 1] - ground(pos[:, 0], pos[:, 2])
sel = np.zeros(len(rec), bool)
for t in np.unique(tmpl):
    m = np.flatnonzero((tmpl == t) & (lay == 0))
    if scal[int(t)] or len(m) < 20:
        continue
    sel[m[np.argsort(piv[m], kind="stable")[:max(1, len(m) // 20)]]] = True

true_c = np.full(len(rec), np.nan)
edit_c = np.full(len(rec), np.nan)
for t in np.unique(tmpl[sel]):
    m = np.flatnonzero(sel & (tmpl == t))
    L = local[int(t)]
    pts = pos[m, None] + np.einsum("nij,kj->nki", R[m], L)
    true_c[m] = clearance(pts, ground)
    E = pos[m, None] + np.einsum("nij,nkj->nki", R[m], SG8[None] * rec["half"][m].astype(np.float64)[:, None, :])
    edit_c[m] = clearance(E, ground)
names = {0: "box", 3: "cylinder", 4: "compound"}
pr = np.array([prim[int(t)] for t in tmpl])


def q(a):
    return f"n {len(a):6d}  median {np.median(a):+.4f}  p5 {np.percentile(a, 5):+.3f}  p95 {np.percentile(a, 95):+.3f}  |x|<5cm {np.mean(np.abs(a) < 0.05):.0%}"


print("lowest 5 percent of each template's layer 0 pieces by pivot height (templates with 20+ records, not scalable)")
for p in (0, 3, 4):
    m = sel & (pr == p)
    if m.any():
        print(f"  {names[p]:9s} TRUE   {q(true_c[m])}\n  {names[p]:9s} EDITOR {q(edit_c[m])}")
print(f"  {'all':9s} TRUE   {q(true_c[sel])}\n  {'all':9s} EDITOR {q(edit_c[sel])}")
