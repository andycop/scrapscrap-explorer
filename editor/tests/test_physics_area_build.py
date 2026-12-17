# SPDX-License-Identifier: GPL-3.0-or-later
"""The physics area (the Physics brush, GitHub issue 61) in builds of the four-piles example, with the physics on:

  1. nothing painted, and a physics.f32 with nothing painted: the same game files to the byte (the physics takes every
     moved piece, as before the brush)
  2. an area in a corner, away from the scrap: no moved piece is in it, so nothing comes to rest as a solid body and
     the game files are those of a build with Physics off; the stats and the log say so
  3. an area over every pile: every moved piece is in it, and the game files are those of a build with nothing painted
  4. an area over one pile: the physics takes the moved pieces in it only; every piece outside it is where a build
     with Physics off puts it (position and rotation), and the pile's pieces came to rest
  5. Clear map takes the area away and keeps it for Undo clear, which puts it back; a level that had none has none
     after Undo clear, also when one was painted after the clear

Reads the game files from the pristine backup (read only) and levels/examples/four-piles.scrapworld; writes only to a
temporary folder. Needs a physics engine (the game's Box3D or MuJoCo); skips without one. About four minutes.

Run: python -I editor/tests/test_physics_area_build.py
"""
import hashlib
import json
import os
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name} {detail}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


require("test_physics_area_build", base=True, pristine=True, examples=("four-piles.scrapworld",))
ROOT = needs.temp_root("scrapedit-physics-area-build-")
REAL = needs.config_file()
real = json.loads(REAL.read_text(encoding="utf-8-sig")) if REAL.exists() else {}


def absol(p):
    p = Path(p).expanduser()
    return str(p if p.is_absolute() else (REAL.parent / p).resolve())


CFG = ROOT / "config.json"                               # the real game and base data; levels in the temporary folder
CFG.write_text(json.dumps({
    "game_data_dir": absol(real.get("game_data_dir", "")) if real.get("game_data_dir") else str(ROOT / "no-game"),
    "pristine_dir": absol(real.get("pristine_dir", "../backup")),
    "levels_dir": str(ROOT / "levels"),
    "base_cache_dir": absol(real.get("base_cache_dir", "data/base-{build}")),
    "tools_dir": absol(real.get("tools_dir", "../tools")),
    "builds_file": absol(real.get("builds_file", "data/builds.json")),
    "build_dirs_extra": [], "install_log": str(ROOT / "install_log.json"),
}), encoding="utf-8")
os.environ["SCRAPEDIT_CONFIG"] = str(CFG)
sys.path.insert(0, str(EDITOR))
sys.path.insert(0, str(REPO / "tools"))
import box3d as B3  # noqa: E402
import build_level as BL  # noqa: E402
import compose as C  # noqa: E402
import paths  # noqa: E402
import physics as PH  # noqa: E402
import worldfile  # noqa: E402
if not PH.available(B3.usable(needs.game_dir())[0]):
    print("SKIP  test_physics_area_build: no physics engine (the game's Box3D, or pip install mujoco-core)")
    print("\nSKIPPED: test_physics_area_build did not run (nothing was tested)")
    sys.exit(0)
from baked_layers import BakedLayers  # noqa: E402
from ss import Game, ASSETS  # noqa: E402

N = C.N
b = C.load_base()
ex = needs.on_current_game(worldfile.read_world((REPO / "levels" / "examples" / "four-piles.scrapworld").read_bytes(), b, {}))
LV = paths.levels_dir() / "lv"
worldfile.write_level(LV, ex, "lv")
AREA = LV / C.PHYSICS_AREA_FILE
POUR = np.fromfile(LV / "pour.f32", "<f4").reshape(N, N)


def paint(rect=None, mask=None):
    """Save a physics area: the cells [j0:j1, i0:i1] of rect, or mask; neither: a file with nothing painted."""
    a = np.zeros((N, N), "<f4")
    if rect:
        j0, j1, i0, i1 = rect
        a[j0:j1, i0:i1] = 1.0
    if mask is not None:
        a[mask] = 1.0
    a.tofile(AREA)


def built(name, physics=True):
    lines = []
    r = BL.build(LV, ROOT / name, log=lambda *a: lines.append(" ".join(map(str, a))), images=False, physics=physics)
    files = {f: hashlib.sha256((ROOT / name / f).read_bytes()).hexdigest() for f in ("level2", "sharedassets2.assets")}
    return r, r["stats"], files, lines


def pieces(name):
    """Positions and rotations of every piece of the baked world in a build (the files closed again)."""
    g = Game(str(paths.game_data_dir()), str(ROOT / name))
    try:
        nm = "BakedWorld_ScrapCanyon_250k_Safes"; key = struct.pack("<i", len(nm)) + nm.encode()
        buf = g.raw[ASSETS]
        bw = [o for o in g.files[ASSETS].objects.values() if o.type.name == "MonoBehaviour"
              and bytes(buf[o.byte_start + 28:o.byte_start + 32 + len(nm)]) == key]
        rec = np.concatenate([L.rec for L in BakedLayers(g, bw[0]).layers])
        return rec["pos"].astype(np.float64), rec["rot"].astype(np.float64)
    finally:
        g.close()


print("1. nothing painted")
r_all, st_all, f_all, _ = built("all")
ph_all, moved = st_all.get("physics") or {}, (st_all.get("settle") or {}).get("moved_pieces", 0)
check("the build passes its checks, and the physics takes every moved piece", r_all["ok"] and ph_all.get("pieces") == moved > 0,
      (r_all["fails"][:2], ph_all.get("pieces"), moved))
check("  no physics area in the stats", "physics_area" not in st_all)
paint()
r0, st0, f0, _ = built("zeros")
check("a physics.f32 with nothing painted: the same game files to the byte", f0 == f_all and "physics_area" not in st0)

print("2. an area away from the scrap")
r_off, st_off, f_off, _ = built("off", physics=False)
paint(rect=(10, 40, 10, 40))
r_c, st_c, f_c, log_c = built("corner")
pa = st_c.get("physics_area") or {}
check("no moved piece is in it", pa == {"painted_m2": 900, "moved_pieces": moved, "moved_pieces_in_area": 0}, pa)
check("  so nothing comes to rest as a solid body, and the game files are those of Physics off",
      r_c["ok"] and "physics" not in st_c and f_c == f_off and f_off != f_all, (r_c["fails"][:2], st_c.get("physics")))
check("  and the build log says so", any("none of the" in x and "painted physics area" in x for x in log_c),
      [x for x in log_c if x.startswith("physics")][:2])

print("3. an area over every pile")
from scipy.ndimage import binary_dilation  # noqa: E402
paint(mask=binary_dilation(POUR > 0, iterations=4))
r_p, st_p, f_p, log_p = built("piles")
pa = st_p.get("physics_area") or {}
check("every moved piece is in it", pa.get("moved_pieces_in_area") == pa.get("moved_pieces") == moved
      and (st_p.get("physics") or {}).get("pieces") == moved, pa)
check("  and the game files are those of a build with nothing painted", r_p["ok"] and f_p == f_all)
check("  the stats keep the area with the physics' numbers", (st_p.get("physics") or {}).get("area") == pa)

print("4. an area over one pile")
from scipy import ndimage  # noqa: E402
lab, n = ndimage.label(POUR > 0)
j, i = np.nonzero(lab == 2)
RECT = (j.min() - 4, j.max() + 5, i.min() - 4, i.max() + 5)
paint(rect=RECT)
r_1, st_1, f_1, log_1 = built("one")
pa, ph_1 = st_1.get("physics_area") or {}, st_1.get("physics") or {}
check("the physics takes the moved pieces in it, and only those", r_1["ok"] and 0 < pa.get("moved_pieces_in_area", 0) < moved
      and ph_1.get("pieces") == pa["moved_pieces_in_area"] and pa.get("painted_m2") == (RECT[1] - RECT[0]) * (RECT[3] - RECT[2]),
      (pa, ph_1.get("pieces")))
check("  and the build log says how many of the moved pieces", any(
      f"physics: {pa.get('moved_pieces_in_area')} of the {moved} moved pieces, those in the painted physics area, come to rest" in x
      for x in log_1), [x for x in log_1 if x.startswith("physics")][:1])
P_off, R_off = pieces("off")
P_1, R_1 = pieces("one")
x0, z0 = b.x0, b.z0
cx, cz = P_off[:, 0] - x0, P_off[:, 2] - z0             # (in cells of the area grid)
out = (cz < RECT[0] - 2) | (cz > RECT[1] + 2) | (cx < RECT[2] - 2) | (cx > RECT[3] + 2)
inside = (cz > RECT[0] + 2) & (cz < RECT[1] - 2) & (cx > RECT[2] + 2) & (cx < RECT[3] - 2)
same = (P_1 == P_off).all(1) & (R_1 == R_off).all(1)
check("every piece outside the area is where a build with Physics off puts it", len(P_1) == len(P_off) and same[out].all(),
      f"({int((~same[out]).sum())} of {int(out.sum())} differ)")
check("  and the pile's pieces came to rest as solid bodies", inside.any() and (~same[inside]).sum() > inside.sum() // 2,
      f"({int((~same[inside]).sum())} of {int(inside.sum())} moved by the physics)")

print("5. Clear map and Undo clear")
import server  # noqa: E402
import localclient  # noqa: E402
client = localclient.client(server.app)
paint(rect=RECT)
kept = AREA.read_bytes()
r = client.post("/api/levels/lv/clear", json={})
check("Clear map takes the area away", r.status_code == 200 and not AREA.exists(), r.status_code)
check("  and keeps it for Undo clear", (LV / server.UNDO_CLEAR / C.PHYSICS_AREA_FILE).read_bytes() == kept)
r = client.post("/api/levels/lv/clear/undo", json={})
check("Undo clear puts it back", r.status_code == 200 and AREA.exists() and AREA.read_bytes() == kept, r.status_code)
AREA.unlink()
r = client.post("/api/levels/lv/clear", json={})
paint(rect=(10, 20, 10, 20))                             # painted after the clear
r = client.post("/api/levels/lv/clear/undo", json={})
check("a level that had none has none after Undo clear, also when one was painted after the clear",
      r.status_code == 200 and not AREA.exists(), r.status_code)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
