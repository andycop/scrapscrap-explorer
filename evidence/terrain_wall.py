"""The core terrain tile's extent and height range, and the world wall colliders of the pristine scene.

Backs: F-145 (read: wall boxes), F-146 (tile extent against the wall, measured), F-147 (height range, measured).
Read only. Reads the pristine level2 and sharedassets2.assets (`paths.pristine_dir()`).

Run (from the repository root):
  .venv/bin/python -I evidence/terrain_wall.py

Prints the core tile origin, scale, resolution and x and z ranges, the lowest and highest height in the game's
terrain data and the raw int16 range, and the Box3DStaticBoxCollider components of the scene with their fields
(look at `_playerBlocker` and the box centre and size on `Level/WorldCollider`).
"""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor"), str(REPO / "tools")]
import paths  # noqa: E402
import gamefiles  # noqa: E402
import basemove  # noqa: E402
from ss import Game  # noqa: E402

g = Game(str(paths.game_data_dir()), str(paths.pristine_dir()))
c = g.core()
H = c.world_heights()
print("origin", c.origin, "scale", c.scale, "res", c.res, "size", c.size)
print("height min", float(H.min()), "max", float(H.max()))
print("raw min/max", c.raw_heights.min(), c.raw_heights.max())
ox, oz = c.origin[0], c.origin[2]
print("x range", ox, ox + c.size, "z range", oz, oz + c.size)
g.close()

env = gamefiles.environment(paths.game_data_dir(), paths.pristine_dir(), files=("level2", "globalgamemanagers.assets"))
sf = next(f for n, f in env.files.items() if n.endswith("level2"))
sc = basemove.Scene((paths.pristine_dir() / "level2").read_bytes())
go2t = {sc.T[p].m_GameObject.path_id: p for p in sc.T}
wall = sc.one("Level/WorldCollider")
wsub = sc.subtree(wall)
for o in sf.objects.values():
    if o.type.name == "BoxCollider":
        d = o.read_typetree()
        t = go2t.get(d["m_GameObject"]["m_PathID"])
        if t in wsub:
            print("WorldCollider box", sc.path(t), "world pos", [round(float(v), 1) for v in sc.world_pos(t)], "centre", d["m_Center"], "size", d["m_Size"])
for o in sf.objects.values():
    if o.type.name == "MonoBehaviour" and gamefiles.script_class(o) == "Box3DStaticBoxCollider":
        d = o.read_typetree()
        gid = d["m_GameObject"]["m_PathID"]
        print(sc.path(go2t[gid]) if gid in go2t else gid, json.dumps({k: v for k, v in d.items() if k not in ("m_Script", "m_GameObject")}, default=str)[:400])
