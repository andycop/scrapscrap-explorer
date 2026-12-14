"""How built pieces and safes sit on the built ground, by the template's own collision shape; and the safe records.

Backs the figures of issue #46 (the compass-test level, before and after the seating change) and the README's
"Round pieces can show a little air under them". Prints READ values for the safe records' stored half extents
against their template.
Read only. Reads sharedassets2.assets of each built level folder given (baked records, terrain, templates), with
type information from `paths.game_data_dir()`; with --safes also the original file from `paths.pristine_dir()`.
Nothing is written.

Run (from the repository root; about half a minute per folder):
  .venv/bin/python -I evidence/seat_clearance.py label=<built level folder> [label=<folder> ...] [--at=x,z,r ...] [--safes]

  --at=x,z,r   only pieces whose record position lies within r m of (x, z) (several allowed); default all pieces
               the build changed are too many to list, so give at least one --at for a large level
  --safes      also print, for the 20 safe records of the original map, their stored half extents and their
               template's box half extents and shape offset (READ)

Method (as evidence/shape_resting.py). A piece's collision shape is its template's own (box, cylinder, or compound of
boxes and cylinders), placed at the template's local offset in the piece's frame (record position and rotation). Its
sample points are the box corners and 16 points round each cylinder rim. Per piece:
  lowest   clearance of the lowest sample point (its height minus the terrain under it, bilinear on the built ground)
  min      the smallest clearance of any sample point: below 0 the shape reaches into the ground that deep (deepest
           embedding); above 0 the whole shape is clear of the ground by that much (it hangs)
  air      single boxes only: the largest clearance of the four lowest corners, the air under the highest part of the
           underside (0 or below: no air under it)
"""
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor"), str(REPO / "tools"), str(REPO / "evidence")]
import UnityPy  # noqa: E402
import paths  # noqa: E402
import crane_place  # noqa: E402
from crane_rules import cls_of  # noqa: E402
from ss import Game, ASSETS  # noqa: E402
from baked_layers import BakedLayers  # noqa: E402

SG8 = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)], float)
_ang = np.linspace(0, 2 * np.pi, 16, endpoint=False)
CYL = np.concatenate([np.stack([np.cos(_ang), np.full(16, s), np.sin(_ang)], 1) for s in (-1, 1)])


def v3(x):
    return np.array([x["x"], x["y"], x["z"]], float)


def euler_R(e):
    """x first, then y, then z (R = Rz Ry Rx), as evidence/shape_resting.py."""
    x, y, z = np.radians(e)
    Rx = np.array([[1, 0, 0], [0, np.cos(x), -np.sin(x)], [0, np.sin(x), np.cos(x)]])
    Ry = np.array([[np.cos(y), 0, np.sin(y)], [0, 1, 0], [-np.sin(y), 0, np.cos(y)]])
    Rz = np.array([[np.cos(z), -np.sin(z), 0], [np.sin(z), np.cos(z), 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def quat_R(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def open_folder(folder):
    gd = paths.game_data_dir()
    env = UnityPy.Environment()
    env.load_file((gd / "globalgamemanagers.assets").read_bytes(), name=str(gd / "globalgamemanagers.assets"))
    env.load_file((Path(folder) / ASSETS).read_bytes(), name=ASSETS)
    sf = next(f for n, f in env.files.items() if n.endswith(ASSETS))
    env.typetree_generator = crane_place._generator(str(paths.game_binary(gd)), str(gd / "il2cpp_data" / "Metadata" / "global-metadata.dat"),
                                                    sf.unity_version)
    g = Game(str(gd), str(folder))
    core = g.core()
    H = core.world_heights().astype(np.float64)
    geo = float(core.origin[0]), float(core.origin[2]), float(core.scale[0])
    ba = next(o for o in g.files[ASSETS].objects.values() if o.type.name == "MonoBehaviour" and cls_of(o) == "BakedWorldAsset")
    rec = np.concatenate([L.rec for L in BakedLayers(g, ba).layers])
    g.close()
    return sf, rec, H, geo


def shape_of(sf, t, cache):
    if t not in cache:
        sd = sf.objects[t].read_typetree()
        bt = sf.objects[sd["Template"]["m_PathID"]].read_typetree()
        parts = []
        if bt["parts"]:
            for q in bt["parts"]:
                d = v3(q["BoxHalfExtents"]) if q["Primitive"] == 0 else np.array([q["CylinderRadius"], q["CylinderHeight"] / 2, q["CylinderRadius"]])
                parts.append(v3(q["LocalPosition"]) + ((SG8 if q["Primitive"] == 0 else CYL) * d) @ euler_R(v3(q["LocalEulerAngles"])).T)
        else:
            p = bt["primitive"]
            d = v3(bt["boxHalfExtents"]) if p == 0 else np.array([bt["cylinderRadius"], bt["cylinderHeight"] / 2, bt["cylinderRadius"]])
            parts.append(v3(bt["shapeLocalOffset"]) + ((SG8 if p == 0 else CYL) * d) @ euler_R(v3(bt["shapeLocalEuler"])).T)
        kind = "compound" if bt["parts"] else {0: "box", 3: "cylinder"}.get(bt["primitive"], str(bt["primitive"]))
        cache[t] = (sd["m_Name"], np.concatenate(parts), kind, bt)
    return cache[t]


def main(argv):
    folders = [a.split("=", 1) for a in argv if not a.startswith("--")]
    at = [tuple(float(v) for v in a[5:].split(",")) for a in argv if a.startswith("--at=")]
    for label, folder in folders:
        sf, rec, H, (ox, oz, cs) = open_folder(folder)
        n = H.shape[0]

        def ground(x, z):
            fx = np.clip((np.asarray(x) - ox) / cs, 0, n - 1.001); fz = np.clip((np.asarray(z) - oz) / cs, 0, n - 1.001)
            i, j = np.floor(fx).astype(int), np.floor(fz).astype(int); u, v = fx - i, fz - j
            return H[j, i] * (1 - u) * (1 - v) + H[j, i + 1] * u * (1 - v) + H[j + 1, i] * (1 - u) * v + H[j + 1, i + 1] * u * v
        sel = np.ones(len(rec), bool) if not at else np.zeros(len(rec), bool)
        for x, z, r in at:
            sel |= np.hypot(rec["pos"][:, 0] - x, rec["pos"][:, 2] - z) <= r
        print(f"{label}: {folder}, {int(sel.sum())} pieces")
        print(f"{'key':>8s} {'template':28s} {'shape':8s} {'x':>8s} {'z':>8s} {'lowest':>8s} {'min':>8s} {'air':>8s}")
        cache = {}
        for r in rec[sel]:
            name, P, kind, _ = shape_of(sf, int(r["tmpl"]), cache)
            W = r["pos"].astype(float) + P @ quat_R(r["rot"].astype(float)).T
            clr = W[:, 1] - ground(W[:, 0], W[:, 2])
            air = f"{clr[np.argsort(W[:, 1])[:4]].max():+8.3f}" if kind == "box" else f"{'':>8s}"
            print(f"{int(r['key']):8d} {name[:28]:28s} {kind:8s} {r['pos'][0]:8.2f} {r['pos'][2]:8.2f} {clr[np.argmin(W[:, 1])]:+8.3f} {clr.min():+8.3f} {air}")
    if "--safes" in argv:
        sf, rec, _, _ = open_folder(paths.pristine_dir())
        cache = {}
        print("READ safe records of the original map: stored half extents (record Extents) against the template")
        for r in rec:
            name, _, _, bt = shape_of(sf, int(r["tmpl"]), cache)
            if not name.startswith("SD_DiskSafe"):
                continue
            bh, off = v3(bt["boxHalfExtents"]), v3(bt["shapeLocalOffset"])
            hr = r["half"].astype(float)
            form = ("template boxHalfExtents" if np.allclose(hr, bh, atol=0.01) else
                    "boxHalfExtents + |shapeLocalOffset|" if np.allclose(hr, bh + np.abs(off), atol=0.01) else "neither")
            print(f"  key {int(r['key'])} {name}: record half {np.round(hr, 4).tolist()}; template boxHalfExtents {np.round(bh, 4).tolist()}, "
                  f"shapeLocalOffset {np.round(off, 4).tolist()}: {form}")


if __name__ == "__main__":
    main(sys.argv[1:])
