"""The foot of each shipped crane: its colliders and visible model near the ground, in the crane's own frame.

Backs: F-192 (the crane's base plate and control desk: size, depth below the root, no part reaching deeper).
Read only. Reads the pristine game files (the folder `paths.pristine_dir()` resolves to) and the game's data folder
(`paths.game_data_dir()`, for the type information of the scripts).

Run (from the repository root):
  .venv/bin/python -I evidence/crane_base.py

Prints, per shipped crane under `Level/Cranes`, in the frame of the crane's root Transform (x right, y up, z forward,
metres from the root):
  - how many colliders of each kind the crane's subtree holds (so a collider kind this script does not read shows)
  - every box collider that is not a trigger and reaches below FOOT_TOP (3 m) above the root: its x, y and z range
  - every visible mesh whose bounding box reaches below FOOT_TOP: the same (a bounding box of the whole mesh: the
    tower's box takes in the whole mast, so its y range is the mast's)
  - the foot's outline: the x and z range over those colliders and meshes, its centre and half sizes; the lowest y
    over them; the DumpPad child is listed apart (its mesh renderer is stored switched off)
  - the root's height against the shipped ground under it, and the shipped ground's lowest and highest height under
    the outline (tile samples inside it), which gives how far the plate's underside and top stand from that ground
"""
import collections
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "editor")]
import numpy as np  # noqa: E402
import paths  # noqa: E402
import foundation as FD  # noqa: E402
from ss import Game  # noqa: E402

FOOT_TOP = 3.0
SG = np.array([[a, b, e] for a in (-1, 1) for b in (-1, 1) for e in (-1, 1)])
D, P = paths.game_data_dir(), paths.pristine_dir()
g = Game(str(D), str(P))
core = g.core()
H = core.world_heights().astype(float)
ox, oz, tc = float(core.origin[0]), float(core.origin[2]), float(core.scale[0])


def v3(a):
    return np.array([a.x, a.y, a.z], float)


def rng(pts):
    return "x %+.2f..%+.2f  y %+.2f..%+.2f  z %+.2f..%+.2f" % (pts[:, 0].min(), pts[:, 0].max(), pts[:, 1].min(), pts[:, 1].max(),
                                                              pts[:, 2].min(), pts[:, 2].max())


for item in g.children("Level/Cranes"):
    root = g.world_matrix(item[1]); inv = np.linalg.inv(root)
    name = item[1].m_GameObject.read().m_Name
    kinds, foot, pad = collections.Counter(), [], []

    def walk(it, active, path):
        o, t = it
        go = t.m_GameObject.read(); m = inv @ g.world_matrix(t)
        active = active and bool(go.m_IsActive)
        mf = mr = None
        here = path + "/" + go.m_Name if path else go.m_Name

        def corners(ctr, ext):
            return (m[:3, :3] @ (ctr + SG * ext).T).T + m[:3, 3]
        for c in go.m_Component:
            tn = c.component.type.name
            if tn.endswith("Collider"):
                kinds[tn] += 1
            if tn not in ("BoxCollider", "MeshFilter", "MeshRenderer"):
                continue
            cc = c.component.read()
            if tn == "BoxCollider":
                if active and cc.m_Enabled and not cc.m_IsTrigger:
                    pts = corners(v3(cc.m_Center), v3(cc.m_Size) / 2)
                    if pts[:, 1].min() < FOOT_TOP:
                        foot.append(("collider", here, pts))
            elif tn == "MeshFilter":
                mf = cc
            else:
                mr = cc
        if mf is not None and mr is not None and mf.m_Mesh.path_id:
            a = mf.m_Mesh.read().m_LocalAABB
            pts = corners(v3(a.m_Center), v3(a.m_Extent))
            if go.m_Name == "DumpPad":
                pad.append((here, pts, bool(mr.m_Enabled)))
            elif active and mr.m_Enabled and pts[:, 1].min() < FOOT_TOP:
                foot.append(("mesh", here, pts))
        for ch in t.m_Children:
            if ch.path_id in g.transforms:
                walk(g.transforms[ch.path_id], active, here)
    walk(item, True, "")
    w = root[:3, 3]
    print(f"{name}: root at {np.round(w, 2).tolist()}; colliders in its subtree: {dict(kinds)}")
    for kind, here, pts in foot:
        print(f"   {kind:8s} {rng(pts)}   {here}")
    allp = np.concatenate([p for _, _, p in foot])
    lo, hi = allp.min(0), allp.max(0)
    print(f"   foot outline: x {lo[0]:+.2f}..{hi[0]:+.2f}, z {lo[2]:+.2f}..{hi[2]:+.2f}; centre x {(lo[0] + hi[0]) / 2:+.3f}, z {(lo[2] + hi[2]) / 2:+.3f}; "
          f"half sizes {(hi[0] - lo[0]) / 2:.3f} x {(hi[2] - lo[2]) / 2:.3f}; lowest y {lo[1]:+.2f}")
    plate = min((p for k, _, p in foot if k == "collider"), key=lambda p: p[:, 1].max())
    for here, pts, on in pad:
        print(f"   DumpPad mesh (renderer {'on' if on else 'off'}): {rng(pts)}")
    # the shipped ground under the outline: tile samples inside it
    xs = ox + np.arange(H.shape[1]) * tc; zs = oz + np.arange(H.shape[0]) * tc
    i0, i1 = np.searchsorted(xs, [w[0] - 8, w[0] + 8]); j0, j1 = np.searchsorted(zs, [w[2] - 8, w[2] + 8])
    X, Z = np.meshgrid(xs[i0:i1], zs[j0:j1])
    loc = (inv[:3, :3] @ np.stack([X.ravel(), np.full(X.size, w[1]), Z.ravel()])).T + inv[:3, 3]
    inside = ((loc[:, 0] >= lo[0]) & (loc[:, 0] <= hi[0]) & (loc[:, 2] >= lo[2]) & (loc[:, 2] <= hi[2])).reshape(X.shape)
    gr = H[j0:j1, i0:i1][inside]
    g0 = float(FD.bilinear(H, ox, oz, tc, np.array([w[0]]), np.array([w[2]]))[0])
    print(f"   shipped ground: under the root {g0:.2f} (root {w[1] - g0:+.2f}); under the outline {gr.min():.2f}..{gr.max():.2f} "
          f"({inside.sum()} tile samples, {tc:.3f} m apart)")
    pb, pt = w[1] + plate[:, 1].min(), w[1] + plate[:, 1].max()
    print(f"   base plate collider: underside {pb:.2f}, top {pt:.2f}; against that ground: underside {pb - gr.max():+.2f}..{pb - gr.min():+.2f}, "
          f"top {pt - gr.max():+.2f}..{pt - gr.min():+.2f} (+ above the ground)")
g.close()
