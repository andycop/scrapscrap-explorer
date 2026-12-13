"""Shipped crane geometry: tower and pad height against the ground, and pad distance; plus the shared crane config.

Backs: F-009, F-103 (geometry, measured) and F-100, F-101, F-102 (read: costs and `ActorCrane._config`).
Read only. Reads the pristine game files (the folder `paths.pristine_dir()` resolves to) and the game's data folder
(`paths.game_data_dir()`, for the type information of the scripts).

Run (from the repository root):
  .venv/bin/python -I evidence/crane_geometry.py

Prints one row per shipped crane (tower_to_ground, pad_to_ground in m, pad_distance in m horizontal in the tower's
frame, power_cost, ram_cost), then the `_config` of the Actor_Crane asset.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "editor")]
import numpy as np  # noqa: E402
import UnityPy  # noqa: E402
import paths  # noqa: E402
import crane_place  # noqa: E402
import crane_rules  # noqa: E402
import foundation as FD  # noqa: E402
from ss import Game  # noqa: E402

D, P = paths.game_data_dir(), paths.pristine_dir()
env, sf = crane_place.scene_env(D, P)
g = Game(str(D), str(P))
core = g.core()
H = core.world_heights().astype(float)
ox, oz, tc = float(core.origin[0]), float(core.origin[2]), float(core.scale[0])


def ground(x, z):
    return float(FD.bilinear(H, ox, oz, tc, np.array([x]), np.array([z]))[0])


print("shipped cranes:")
for r in crane_place.geometry_rows(sf, ground):
    print("  ", {k: r[k] for k in ("name", "tower_to_ground", "pad_to_ground", "pad_rel_height", "pad_distance", "yaw", "power_cost", "ram_cost")})
g.close()

env2 = UnityPy.Environment()
env2.load_file((D / "globalgamemanagers.assets").read_bytes(), name=str(D / "globalgamemanagers.assets"))
env2.load_file((P / "sharedassets2.assets").read_bytes(), name="sharedassets2.assets")
sf2 = next(f for n, f in env2.files.items() if n.endswith("sharedassets2.assets"))
env2.typetree_generator = crane_place._generator(str(paths.game_binary(D)), str(D / "il2cpp_data" / "Metadata" / "global-metadata.dat"), sf2.unity_version)
for o in sf2.objects.values():
    if o.type.name == "MonoBehaviour" and crane_rules.cls_of(o) == "ActorCrane":
        print("ActorCrane _config:", o.read_typetree()["_config"])
