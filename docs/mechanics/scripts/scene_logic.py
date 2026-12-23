"""Print the scene objects of level2 (pristine) that carry game logic components, with their hierarchy path, world
position and serialized fields (script references shown as file:path_id).

Read only. Run from an editor checkout (release/1.5), about a minute:
  SCRAPEDIT_CONFIG=<editor>/editor/config.json <editor>/.venv/bin/python -I scene_logic.py <editor checkout> [Class ...]
Default classes: the base and progression components (see CLASSES).
"""
import sys
from pathlib import Path

import numpy as np

REPO = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(REPO / "editor"), str(REPO / "tools")]
import paths  # noqa: E402
import gamefiles  # noqa: E402
from crane_rules import cls_of  # noqa: E402

CLASSES = sys.argv[2:] or ["SimulationController", "GameController", "RobotDock", "OxygenZoneVolume",
                           "RobotObstacleVolume", "TrashTowerMarker", "SatelliteUplink", "SkillTreeManager",
                           "ScrapPressView", "PowerPressView", "MagnetMachineView", "CraneView", "RelicSpawnVolume",
                           "EndSequenceController", "TrashTowerBreakSequence", "SkillTreeMachineView"]
SKIP_KEYS = {"m_GameObject", "m_Enabled", "m_Script", "m_Name", "m_EditorHideFlags", "m_EditorClassIdentifier"}

env = gamefiles.environment(paths.game_data_dir(), paths.pristine_dir(), ("level2", "sharedassets2.assets",
                                                                           "resources.assets", "globalgamemanagers.assets"))
lv = next(f for n, f in env.files.items() if n.endswith("level2"))
objs = lv.objects
tf_of_go, go_name, parent = {}, {}, {}
local = {}
for pid, o in objs.items():
    if o.type.name in ("Transform", "RectTransform"):
        t = o.read()
        g = t.m_GameObject.path_id
        tf_of_go[g] = pid
        parent[pid] = t.m_Father.path_id
        p, r, s = t.m_LocalPosition, t.m_LocalRotation, t.m_LocalScale
        local[pid] = (np.array([p.x, p.y, p.z]), np.array([r.x, r.y, r.z, r.w]), np.array([s.x, s.y, s.z]))
    elif o.type.name == "GameObject":
        go_name[pid] = o.read().m_Name


def rot(q, v):
    x, y, z, w = q
    u = np.array([x, y, z])
    return v + 2 * np.cross(u, np.cross(u, v) + w * v)


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz])


def world(tpid):
    chain = []
    while tpid and tpid in local:
        chain.append(tpid)
        tpid = parent.get(tpid, 0)
    pos, q, sc = np.zeros(3), np.array([0, 0, 0, 1.0]), np.ones(3)
    for t in reversed(chain):
        lp, lq, ls = local[t]
        pos = pos + rot(q, sc * lp)
        q = qmul(q, lq)
        sc = sc * ls
    return pos


def path(tpid):
    names = []
    while tpid and tpid in local:
        g = next((g for g, t in tf_of_go.items() if t == tpid), None)
        names.append(go_name.get(g, "?"))
        tpid = parent.get(tpid, 0)
    return "/".join(reversed(names))


def short(v, depth=0):
    if isinstance(v, dict):
        if set(v) == {"m_FileID", "m_PathID"}:
            return f"{v['m_FileID']}:{v['m_PathID']}" if v["m_PathID"] else "null"
        return "{" + ", ".join(f"{k}: {short(x, depth + 1)}" for k, x in v.items() if k not in SKIP_KEYS) + "}"
    if isinstance(v, list):
        if len(v) > 12:
            return "[" + ", ".join(short(x, depth + 1) for x in v[:12]) + f", ... {len(v)} items]"
        return "[" + ", ".join(short(x, depth + 1) for x in v) + "]"
    if isinstance(v, float):
        return f"{v:.4g}"
    return repr(v)


for pid, o in objs.items():
    if o.type.name != "MonoBehaviour":
        continue
    c = cls_of(o)
    if c not in CLASSES:
        continue
    try:
        t = o.read_typetree()
    except Exception as e:
        print(f"\n## {c} id {pid}: cannot read ({e})")
        continue
    g = t["m_GameObject"]["m_PathID"]
    tp = tf_of_go.get(g)
    w = world(tp) if tp else None
    print(f"\n## {c} id {pid} on '{path(tp)}' world {np.round(w, 2).tolist() if w is not None else '?'}")
    for k, v in t.items():
        if k in SKIP_KEYS:
            continue
        s = short(v)
        if len(s) > 400:
            s = s[:400] + " ..."
        print(f"   {k} = {s}")
