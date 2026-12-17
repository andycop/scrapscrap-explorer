# SPDX-License-Identifier: GPL-3.0-or-later
"""A puzzle taken off its building is seated by its visible model into the ground under its footprint
(tools/build_level.py, issue #46): its lowest visible point goes down to the lowest ground under the footprint, so no
part of its underside is above the ground, no deeper than the editor's limit (SEAT_EMBED_MAX of its height). The blank map example (flat generated ground, every building left out) with two puzzles
switched on, moved and turned, so both have left their building: Puzzle_SimonSays on open flat ground and
Puzzle_IceSlide on a sculpted ramp (slope 0.15). Read back from the built level2, with the lowest point of each one's
visible model (enabled renderers on active GameObjects, mesh and skinned bounds, as the builder reads them):
  flat   its lowest visible bound is on the ground (1 cm; the ground there is flat, checked)
  slope  its lowest visible bound is on the lowest ground under its footprint (1 cm): the downhill edge touches, the
         uphill side is set into the ground by the relief under it, less than a third of its height
and the build's object rows say how they were seated, and its stats list both with the depth measured here.
Until issue #46 (2026-12-14) the rule was the mean ground (downhill gap and uphill sink equal); the project owner's
rule now is "embedded in the landscape but still mostly visible", never hanging.
Reads the base data, the pristine backup and the game folder (read only); writes only to a temporary folder (a
config override, SCRAPEDIT_CONFIG). Never installs. One build, under a minute.
Run: python -I editor/tests/test_puzzle_seat.py
"""
import json
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402

require("test_puzzle_seat", base=True, pristine=True, examples=("blank-map.scrapworld",))
if not (needs.game_dir() / "il2cpp_data").exists():
    print(f"SKIP  test_puzzle_seat: needs the game folder ({needs.game_dir()}) to build.")
    print("\nSKIPPED: test_puzzle_seat did not run (nothing was tested)")
    sys.exit(0)

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
ROOT = needs.temp_root("scrapedit-puzzle-seat-test-")
LEVELS = ROOT / "levels"
LEVELS.mkdir()
REAL = needs.config_file()
real = json.loads(REAL.read_text(encoding="utf-8-sig")) if REAL.exists() else {}


def absol(p):
    p = Path(p).expanduser()
    return str(p if p.is_absolute() else (REAL.parent / p).resolve())


CFG = ROOT / "config.json"
CFG.write_text(json.dumps({
    "game_data_dir": str(needs.game_dir()),
    "pristine_dir": absol(real.get("pristine_dir", "../backup")),
    "levels_dir": str(LEVELS),
    "base_cache_dir": absol(real.get("base_cache_dir", "data/base-{build}")),
    "tools_dir": absol(real.get("tools_dir", "../tools")),
    "builds_file": absol(real.get("builds_file", "data/builds.json")),
    "build_dirs_extra": [], "install_log": str(ROOT / "install_log.json"),
}), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(EDITOR))
sys.path.insert(0, str(REPO / "tools"))
import compose as C  # noqa: E402
import paths  # noqa: E402
import worldfile as W  # noqa: E402
import build_level as BL  # noqa: E402
import foundation as FD  # noqa: E402
from ss import Game  # noqa: E402
needs.ignore_real_game()

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name} {detail}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


FLAT = ("puzzle:Puzzle_SimonSays", (60.0, -120.0))    # open flat ground of the blank map, away from the base and edges
SLOPE = ("puzzle:Puzzle_IceSlide", (100.0, -120.0))    # on a sculpted ramp (below)
TURN = 30.0                         # degrees added to each one's shipped yaw
RAMP = 0.15                         # the ramp's slope (rise per metre in x), planar within 6 m of SLOPE's place

base = C.load_base()
world = needs.on_current_game(W.read_world((REPO / "levels" / "examples" / "blank-map.scrapworld").read_bytes(), base, {}))
W.write_level(LEVELS / "seat", world, "seat")
doc = json.loads((LEVELS / "seat" / "level.json").read_text(encoding="utf-8"))
for pid, at in (FLAT, SLOPE):
    doc["objects"][pid] = {"x": at[0], "z": at[1], "yaw": float(doc["objects"][pid]["yaw"]) + TURN}
(LEVELS / "seat" / "level.json").write_text(json.dumps(doc), encoding="utf-8")
gd = doc["grid"]
cx = gd["x0"] + (np.arange(gd["nx"]) + 0.5) * gd["cell"]; cz = gd["z0"] + (np.arange(gd["nz"]) + 0.5) * gd["cell"]
DX, DZ = np.meshgrid(cx - SLOPE[1][0], cz - SLOPE[1][1])
fade = np.clip((12.0 - np.maximum(np.abs(DX), np.abs(DZ))) / 6.0, 0.0, 1.0)     # 1 within 6 m, 0 beyond 12 m
sculpt = np.fromfile(LEVELS / "seat" / "sculpt.f32", dtype="<f4").reshape(gd["nz"], gd["nx"]).astype(np.float64)
(sculpt + RAMP * DX * fade).astype("<f4").tofile(LEVELS / "seat" / "sculpt.f32")

out = ROOT / "seat-out"
# no physics: test_physics and test_floating test it
r = BL.build(LEVELS / "seat", out, log=lambda *a: None, images=False, physics=False)
check("builds and passes its checks", r["ok"] and not r["fails"], r["fails"][:3])
rows = {row["id"]: row["placed"] for row in r["stats"]["objects"]["rows"]}
for pid, _ in (FLAT, SLOPE):
    check(f"{pid}: its row says left its building, seated by its visible model", "left its building" in rows.get(pid, "")
          and "seated by its visible model" in rows.get(pid, ""), rows.get(pid))

SG8 = FD.SG8
g = Game(str(paths.game_data_dir()), str(out))
try:
    core = g.core()
    Hb = core.world_heights().astype(np.float64)
    geo = (float(core.origin[0]), float(core.origin[2]), float(core.scale[0]))
    ground = lambda x, z: FD.bilinear(Hb, *geo, x, z)

    def corners(mtx, c, e):
        sc = np.linalg.norm(mtx[:3, :3], axis=0)
        return (mtx[:3, :3] @ np.array([c.x, c.y, c.z]) + mtx[:3, 3]) + (SG8 * np.array([e.x, e.y, e.z]) * sc) @ (mtx[:3, :3] / sc).T

    def visible(name):
        """Corners of the visible bounds of one puzzle in the built level2 and its position."""
        item = next(it for it in g.children("Level/Puzzle") if it[1].m_GameObject.read().m_Name == name)
        pts = []

        def walk(t):
            go = t.m_GameObject.read()
            if not go.m_IsActive:
                return
            comps = {c.component.type.name: c.component for c in go.m_Component}
            if "MeshRenderer" in comps and comps["MeshRenderer"].read().m_Enabled:
                try:                        # meshes in resources.assets are read too (Game loads it, tools/ss.py)
                    bb = comps["MeshFilter"].read().m_Mesh.read().m_LocalAABB
                    pts.append(corners(g.world_matrix(t), bb.m_Center, bb.m_Extent))
                except Exception:
                    pass
            if "SkinnedMeshRenderer" in comps:
                sr = comps["SkinnedMeshRenderer"].read()
                if sr.m_Enabled:
                    pts.append(corners(g.world_matrix(sr.m_RootBone.read() if sr.m_RootBone else t), sr.m_AABB.m_Center, sr.m_AABB.m_Extent))
            for ch in t.m_Children:
                if ch.path_id in g.transforms:
                    walk(g.transforms[ch.path_id][1])

        walk(item[1])
        return np.concatenate(pts), np.array(g.world_pos(item[1]), float)

    seen = {pid: visible(pid.split(":")[1]) for pid, _ in (FLAT, SLOPE)}
finally:
    core = visible = None                       # nothing read from the files may stay alive: UnityPy keeps them open
    g.close()


def under(P):
    """Lowest visible bound and the ground under the footprint (the outline of the bounds' corners in x, z), sampled on
    a fine grid kept inside the outline."""
    from scipy.spatial import ConvexHull, Delaunay
    xz = P[:, [0, 2]]
    xs = np.linspace(xz[:, 0].min(), xz[:, 0].max(), 81); zs = np.linspace(xz[:, 1].min(), xz[:, 1].max(), 81)
    GX, GZ = np.meshgrid(xs, zs)
    pts = np.stack([GX.ravel(), GZ.ravel()], 1)
    pts = np.concatenate([pts[Delaunay(xz[ConvexHull(xz).vertices]).find_simplex(pts) >= 0], xz])
    return float(P[:, 1].min()), ground(pts[:, 0], pts[:, 1]), float(P[:, 1].max() - P[:, 1].min())


for pid, at in (FLAT, SLOPE):
    w = seen[pid][1]
    check(f"{pid}: it stands where the level puts it", abs(w[0] - at[0]) < 1e-3 and abs(w[2] - at[1]) < 1e-3, np.round(w, 3).tolist())

seat = {e["id"]: e for e in r["stats"].get("seated", [])}
lowest, gr, ht = under(seen[FLAT[0]][0])
check("flat: the ground under its footprint is flat (precondition)", float(gr.max() - gr.min()) < 0.02, f"(relief {gr.max() - gr.min():.3f} m)")
check("flat: its lowest visible bound is on the ground (1 cm)", abs(lowest - float(gr.min())) <= 0.01, f"({lowest - gr.min():+.3f} m)")

lowest, gr, ht = under(seen[SLOPE[0]][0])
gap, sink = lowest - float(gr.min()), float(gr.max()) - lowest
check("slope: the ground under its footprint slopes (precondition)", float(gr.max() - gr.min()) > 0.1, f"(relief {gr.max() - gr.min():.3f} m)")
check("slope: no air under it, the downhill edge touches (its lowest visible bound on the lowest ground under it, 1 cm)",
      abs(gap) <= 0.01, f"({gap:+.3f} m)")
check("slope: the uphill side is set in by the relief, less than a third of its height", sink < ht / 3,
      f"(sink {sink:.3f} m, height {ht:.3f} m)")
check("slope: the build's stats list it, with that depth (1 cm) and not at the limit",
      SLOPE[0] in seat and abs(seat[SLOPE[0]]["depth_m"] - sink) <= 0.01 and not seat[SLOPE[0]]["at_limit"], seat.get(SLOPE[0]))
check("flat: the build's stats list it, about 0 m deep", FLAT[0] in seat and seat[FLAT[0]]["depth_m"] <= 0.02, seat.get(FLAT[0]))

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
