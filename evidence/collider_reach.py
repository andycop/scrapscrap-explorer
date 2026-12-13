"""Horizontal reach of the colliders under each puzzle and relic root in the pristine scene (level2).

Backs: F-074 (puzzle terminal collider reach) and F-079 (relic roots hold no colliders).
Read only. Reads the pristine level2 (`paths.pristine_dir()`), and the game's data folder for type information.

Run (from the repository root):
  .venv/bin/python -I evidence/collider_reach.py

Prints, per kind (puzzle, relic), how many roots carry the name prefix (Puzzle_ and ActorRelic_; the Puzzle_ prefix
also matches helper objects such as lights and switches), how many have a collider, and the largest horizontal
distance (m) from the root origin to any non-trigger collider corner or rim point under it. Puzzle roots reaching
0.5 m or more are the 14 terminals; every relic root is listed with its point count (0 means no collider).
A crane filter was tried once and found no crane roots; cranes are not measured here.
"""
import collections
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor"), str(REPO / "tools")]
import numpy as np  # noqa: E402
import UnityPy  # noqa: E402
import paths  # noqa: E402
import crane_place  # noqa: E402
from ss import SCENE  # noqa: E402

GDIR, PDIR = paths.game_data_dir(), paths.pristine_dir()
raw = (PDIR / SCENE).read_bytes()
env = UnityPy.Environment()
env.load_file((GDIR / "globalgamemanagers.assets").read_bytes(), name=str(GDIR / "globalgamemanagers.assets"))
env.load_file(raw, name="level2")
sf = next(f for n, f in env.files.items() if n.endswith("level2"))
env.typetree_generator = crane_place._generator(str(paths.game_binary(GDIR)), str(GDIR / "il2cpp_data" / "Metadata" / "global-metadata.dat"), sf.unity_version)
TF, GO, COLS = {}, {}, collections.defaultdict(list)
for pid, o in sf.objects.items():
    t = o.type.name
    try:
        if t in ("Transform", "RectTransform"):
            TF[pid] = o.read_typetree()
        elif t == "GameObject":
            GO[pid] = o.read_typetree()
        elif t in ("BoxCollider", "SphereCollider", "CapsuleCollider"):
            d = o.read_typetree()
            COLS[d["m_GameObject"]["m_PathID"]].append((t, d))
    except Exception:  # noqa: BLE001
        pass
go_tf = {}
for pid, gobj in GO.items():
    for c in gobj["m_Component"]:
        cp = c["component"]["m_PathID"]
        if cp in TF:
            go_tf[pid] = cp


def q2m(q):
    x, y, z, w = q["x"], q["y"], q["z"], q["w"]
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])


def local(tf):
    d = TF[tf]
    return np.array([d["m_LocalPosition"][k] for k in "xyz"]), q2m(d["m_LocalRotation"]), np.array([d["m_LocalScale"][k] for k in "xyz"])


def world(tf):
    p, R, s = local(tf)
    f = TF[tf]["m_Father"]["m_PathID"]
    if not f:
        return p, R, s
    pp, PR, ps = world(f)
    return pp + PR @ (ps * p), PR @ R, ps * s


def kids(tf):
    out = []
    for c in TF[tf].get("m_Children", []):
        if c["m_PathID"] in TF:
            out.append(c["m_PathID"])
            out += kids(c["m_PathID"])
    return out


def reach(root_go):
    rt = go_tf[root_go]
    P0, _, _ = world(rt)
    r, n = 0.0, 0
    for tf in [rt] + kids(rt):
        for t, d in COLS.get(TF[tf]["m_GameObject"]["m_PathID"], []):
            if d.get("m_IsTrigger"):
                continue
            P, R, S = world(tf)
            c = np.array([d["m_Center"][k] for k in "xyz"]) if "m_Center" in d else np.zeros(3)
            if t == "BoxCollider":
                h = np.array([d["m_Size"][k] for k in "xyz"]) / 2
                pts = [R @ (S * (c + h * np.array(sg))) + P for sg in np.array([[a, b, e] for a in (-1, 1) for b in (-1, 1) for e in (-1, 1)])]
            else:
                rad = d["m_Radius"] * max(abs(S))
                pts = [P + R @ (S * c) + np.array([rad * np.cos(a), 0, rad * np.sin(a)]) for a in np.linspace(0, 6.28, 16)]
            for p in pts:
                r = max(r, float(np.hypot(*(p - P0)[[0, 2]])))
                n += 1
    return r, n


res = collections.defaultdict(list)
for pid, gobj in GO.items():
    nm = gobj["m_Name"]
    kind = "puzzle" if nm.startswith("Puzzle_") else "relic" if nm.startswith("ActorRelic_") else None
    if kind and pid in go_tf:
        r, n = reach(pid)
        res[kind].append((nm, round(r, 2), n))
for k, v in res.items():
    with_cols = [x for x in v if x[2] > 0]
    print(f"{k}: {len(v)} roots named for this kind, {len(with_cols)} with at least one collider point")
    if with_cols:
        print(f"   reach of those, min {min(x[1] for x in with_cols)} max {max(x[1] for x in with_cols)} m")
    for x in sorted(v):
        if k == "relic" or x[1] >= 0.5:
            print("  ", x)
