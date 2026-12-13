"""How far the base house reaches from the base origin, in the pristine scene (level2).

Backs: F-141 (base origin, read) and F-142 (reach, measured).
Read only. Reads the pristine level2 (`paths.pristine_dir()`).

Run (from the repository root):
  .venv/bin/python -I evidence/base_extent.py

Prints the base origin, the 15 box collider corners farthest from it (horizontal distance in m, then the lowest and
highest corner offsets), and the farthest object origin. Only BoxColliders are measured; meshes are not.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor"), str(REPO / "tools")]
import numpy as np  # noqa: E402
import paths  # noqa: E402
import basemove  # noqa: E402

sc = basemove.Scene((paths.pristine_dir() / "level2").read_bytes())
root = sc.one("Level/Base")
R = sc.world_pos(root)
print("base origin", R)
sub = sc.subtree(root)
go2t = {sc.T[p].m_GameObject.path_id: p for p in sc.T}
rows = []
for o in sc.sf.objects.values():
    if o.type.name != "BoxCollider":
        continue
    d = o.read()
    t = go2t.get(d.m_GameObject.path_id)
    if t not in sub:
        continue
    M = sc.world(t)
    c = np.array([d.m_Center.x, d.m_Center.y, d.m_Center.z])
    h = np.array([d.m_Size.x, d.m_Size.y, d.m_Size.z]) / 2
    corners = np.array([[c[0] + sx * h[0], c[1] + sy * h[1], c[2] + sz * h[2], 1] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])
    w = (M @ corners.T).T[:, :3] - R
    rows.append((sc.path(t), round(float(np.hypot(w[:, 0], w[:, 2]).max()), 2), np.round(w.min(0), 1).tolist(), np.round(w.max(0), 1).tolist()))
rows.sort(key=lambda r: -r[1])
for r in rows[:15]:
    print(r)
print("box colliders under Level/Base:", len(rows), "; max horizontal corner reach (m):", rows[0][1])
far = max(sub, key=lambda p: float(np.hypot(*(sc.world_pos(p) - R)[[0, 2]])))
print("farthest object origin (m):", round(float(np.hypot(*(sc.world_pos(far) - R)[[0, 2]])), 2), sc.path(far))
