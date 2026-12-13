"""Where a puzzle terminal's collider and mesh bottoms sit against the ground under them.

Backs: F-076 (a puzzle placed by its lowest collider sank about 0.5 m into the ground).
Read only. Reads level2 and the terrain of one or more game folders: the pristine files (always) and any built level
folders given as arguments (a built level is a folder with level2 and sharedassets2.assets, for example the `build`
folder inside a level made by the editor). Game type information comes from `paths.game_data_dir()`.

Run (from the repository root):
  .venv/bin/python -I evidence/puzzle_sink.py [-v] [label=<build folder> ...]

Prints, for Puzzle_FlowConnect and Puzzle_SimonSays (and the ActorRelic_ScrapBot relic, which has no collider or mesh
this script reads), the "ALL collider" and "ALL mesh" lines: the lowest point of all colliders (or all mesh bounds)
and that height minus the ground at the terminal's centre and under its footprint (min/mean/max). With -v every
collider and mesh is listed too. F-076 is the "ALL mesh ... minus ground@centre" figure of Puzzle_SimonSays in a
built level whose terminal was put with its lowest collider on the ground (the "ALL collider" figure is about 0):
a negative mesh figure means the model's bottom is that far below the ground. Run it on the pristine files to see
the shipped terminals and on a built level folder to compare.
"""
import sys
from pathlib import Path
import numpy as np
REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor"), str(REPO / "tools")]
import paths, foundation as FD
from ss import Game
GDIR = paths.game_data_dir()
SG8 = FD.SG8
def corners(c, R, h): return c + (SG8 * h) @ R.T
VERBOSE = "-v" in sys.argv
sys.argv = [a for a in sys.argv if a != "-v"]


def run(label, src):
    g = Game(str(GDIR), str(src))
    H = g.core().world_heights().astype(np.float64)
    c = g.core(); geo = (float(c.origin[0]), float(c.origin[2]), float(c.scale[0]))
    bil = lambda x, z: float(FD.bilinear(H, geo[0], geo[1], geo[2], np.atleast_1d(x), np.atleast_1d(z))[0])
    items = [(n, it) for grp in ("Level/Puzzle", "Level/Relic") for it in g.children(grp) for n in [it[1].m_GameObject.read().m_Name] if n in ("Puzzle_FlowConnect", "Puzzle_SimonSays", "ActorRelic_ScrapBot")]
    print("==", label)
    for n, item in items:
        w = g.world_pos(item[1]); cols = []; meshes = []; notes = set()
        def walk(it):
            o, t = it
            go = t.m_GameObject.read(); mtx = g.world_matrix(t)
            sc = np.linalg.norm(mtx[:3, :3], axis=0); R = mtx[:3, :3] / sc
            mf = None
            for cp in go.m_Component:
                try:
                    comp = cp.component.read(); tn = cp.component.type.name
                except Exception as e:
                    notes.add("unread comp"); continue
                if tn == "BoxCollider":
                    ctr = mtx[:3, :3] @ np.array([comp.m_Center.x, comp.m_Center.y, comp.m_Center.z]) + mtx[:3, 3]
                    cols.append((go.m_Name, "Box", "trig" if comp.m_IsTrigger else "solid", corners(ctr, R, np.array([comp.m_Size.x, comp.m_Size.y, comp.m_Size.z]) / 2 * sc)))
                elif tn in ("MeshCollider", "SphereCollider", "CapsuleCollider"):
                    notes.add(tn + " " + go.m_Name)
                elif tn == "MeshFilter":
                    mf = comp
            if mf is not None:
                try:
                    m = mf.m_Mesh.read(); bb = m.m_LocalAABB
                    ctr = np.array([bb.m_Center.x, bb.m_Center.y, bb.m_Center.z]); ext = np.array([bb.m_Extent.x, bb.m_Extent.y, bb.m_Extent.z])
                    meshes.append((go.m_Name, m.m_Name, corners(mtx[:3, :3] @ ctr + mtx[:3, 3], R, ext * sc)))
                except Exception as e:
                    notes.add(f"mesh {go.m_Name}: {type(e).__name__} {e}")
            for ch in t.m_Children:
                if ch.path_id in g.transforms: walk(g.transforms[ch.path_id])
        walk(item)
        a = np.arctan2  # footprint
        allp = np.concatenate([c[3] for c in cols]) if cols else None
        print(f"-- {n}: centre {np.round(w,3).tolist()} ground@centre {bil(w[0],w[2]):.3f} (centre y - ground {w[1]-bil(w[0],w[2]):+.3f})")
        if notes: print("   notes:", sorted(notes))
        def foot(P):
            xs = np.linspace(P[:,0].min(), P[:,0].max(), 9); zs = np.linspace(P[:,2].min(), P[:,2].max(), 9)
            gg = [bil(x, z) for x in xs for z in zs]; return min(gg), max(gg), float(np.mean(gg))
        for kind, lst in (("collider", cols), ("mesh", meshes)):
            for e in (lst if VERBOSE else []):
                P = e[-1]; lo, hi = P[:,1].min(), P[:,1].max(); fl, fh, fm = foot(P)
                print(f"   {kind:8s} {e[0]:22s} {e[1] if kind=='mesh' else e[1]+' '+e[2]:14s} bottom {lo:8.3f} top {hi:8.3f} | ground under footprint min {fl:.3f} mean {fm:.3f} max {fh:.3f} | bottom-ground@centre {lo-bil(w[0],w[2]):+.3f} bottom-max {lo-fh:+.3f}")
        for kind, lst in (("collider", cols), ("mesh", meshes)):
            if lst:
                P = np.concatenate([e[-1] for e in lst]); lo = P[:,1].min(); fl, fh, fm = foot(P)
                print(f"   ALL {kind}: lowest {lo:.3f}; minus ground@centre {lo-bil(w[0],w[2]):+.3f}; minus footprint min/mean/max ground {lo-fl:+.3f}/{lo-fm:+.3f}/{lo-fh:+.3f}")
    g.close()
for a in sys.argv[1:]:
    label, d = a.split("=", 1)
    run(label, d)
run("PRISTINE", paths.pristine_dir())
