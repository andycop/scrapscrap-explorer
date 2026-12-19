# SPDX-License-Identifier: GPL-3.0-or-later
"""Which pieces a pour draws (level pour.pieces, compose.pour_pieces):

  1. "local" (absent) is today's behaviour: a level without the field and one with "local" build the same bytes
  2. "mix" (a cleared map's default): a pile poured over a shipped heap of large pieces does not take that heap; it
     draws from the whole mix, like a pile anywhere else
  3. "mix" is set by pour.seed: another terrain seed gives the same pieces, another pour seed different ones
  4. world files carry it ("mix" and a seed other than 1 need format 2)

Builds blank levels from the game files into a temporary folder (about 1 GB each, one at a time). A few minutes.

Run: python -I editor/tests/test_pour_pieces.py
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
sys.path.insert(0, str(EDITOR))
sys.path.insert(0, str(REPO / "tools"))
failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name} {detail}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


require("test_pour_pieces", base=True, pristine=True)
import compose as C  # noqa: E402
import paths  # noqa: E402
import server  # noqa: E402
import worldfile as W  # noqa: E402
import build_level as BL  # noqa: E402
import UnityPy  # noqa: E402
from baked_layers import BakedLayers  # noqa: E402
from ss import ASSETS  # noqa: E402
needs.ignore_real_game()                         # the real game may be running on this machine
ROOT = needs.temp_root("scrapedit-pour-pieces-test-")
b = C.load_base()
N = C.N
X, Z = np.meshgrid(b.xc, b.zc)

# the shipped loose pieces (layer 0, not building structure, not safes): where they are and how big
from ss import Game  # noqa: E402
import foundations as FN  # noqa: E402
g = Game(str(paths.game_data_dir()), str(paths.pristine_dir()))
core = g.core()
bd = FN.building_bodies(g, core.world_heights().astype(np.float64), float(core.origin[0]), float(core.origin[2]), float(core.scale[0]))
bw = bd["bw_obj"]
safe_keys = [int(o["key"]) for o in b.meta["objects"] if o["kind"] == "safe"]
loose = (bd["lay"] == 0) & ~bd["in_struct"] & ~np.isin(bd["keys"], safe_keys)
vol0 = np.prod(2 * bd["half_rec"][loose], 1)       # record half, as vol() below reads from the built file
big = vol0 > np.percentile(vol0, 99)
P0 = bd["piv0"][loose]                               # record pos: the cell that counts the piece
# the 1 m cell (away from the base) with the most large pieces
ci = np.clip(np.floor(P0[:, 0] - b.x0).astype(int), 0, N - 1); cj = np.clip(np.floor(P0[:, 2] - b.z0).astype(int), 0, N - 1)
cnt_big = np.zeros((N, N)); np.add.at(cnt_big, (cj[big], ci[big]), 1)
bb = b.meta["base"]
cnt_big[np.hypot(X - bb["x"], Z - bb["z"]) < 60] = 0
hj, hi = np.unravel_index(np.argmax(cnt_big), cnt_big.shape)
hx, hz = b.xc[hi], b.zc[hj]
print(f"a shipped heap of large pieces at x {hx:.0f}, z {hz:.0f} ({int(cnt_big[hj, hi])} of the largest 1% in one cell)")


def pile(x, z, r, n):
    m = np.hypot(X - x, Z - z) <= r
    out = np.zeros((N, N), np.float32); out[m] = n / m.sum()
    return out


def build(name, doc, pour):
    for old_ in ROOT.glob("*-out"):
        shutil.rmtree(old_)
    lv = ROOT / name; lv.mkdir()
    (lv / "level.json").write_text(json.dumps(doc), encoding="utf-8")
    (lv / "sculpt.f32").write_bytes(np.zeros((N, N), "<f4").tobytes())
    (lv / "pour.f32").write_bytes(pour.astype("<f4").tobytes())
    # no physics: test_physics and test_floating test it
    r = BL.build(lv, ROOT / f"{name}-out", log=lambda *a: None, images=False, physics=False)
    raw = (ROOT / f"{name}-out" / ASSETS).read_bytes()
    e = UnityPy.Environment(); e.load_file(raw, name=ASSETS)
    sf = next(iter(e.files.values()))
    L = BakedLayers(type("G", (), {"raw": {ASSETS: bytearray(raw)}})(), sf.objects[bw.path_id]).layers[0]
    return r, L, hashlib.sha256(raw).hexdigest()


def doc_with(pieces=None, seed=None, terrain_seed=None):
    d = server.clear_document(server.shipped_document("p"), b)
    d["pour"].pop("pieces", None)
    if pieces:
        d["pour"]["pieces"] = pieces
    if seed is not None:
        d["pour"]["seed"] = seed
    if terrain_seed is not None:
        d["terrain"]["seed"] = terrain_seed
    return d


print("a cleared map pours a mix")
check("the clear route sets pieces mix", server.clear_document(server.shipped_document("c"), b)["pour"].get("pieces") == "mix")
check("absent means local, seed 1", C.pour_pieces({}) == ("local", 1))

pour = pile(hx, hz, 3.0, 200) + pile(bb["x"] + 60, bb["z"] + 60, 3.0, 200)
print("local (absent) and local (explicit): the same build")
r1, La, h1 = build("absent", doc_with(), pour)
r2, Lb, h2 = build("local", doc_with("local"), pour)
check("both build", r1["ok"] and r2["ok"], (r1["fails"][:2], r2["fails"][:2]))
check("the same bytes", h1 == h2)
near = lambda L: np.hypot(L.rec["pos"][:, 0] - hx, L.rec["pos"][:, 2] - hz) < 8
vol = lambda L: np.prod(2 * L.rec["half"].astype(np.float64), 1)
big_local = int((vol(La)[near(La)] > np.percentile(vol0, 99)).sum())
check("control: local, the pile on the heap takes the heap's large pieces", big_local >= 5, big_local)

print("mix")
r3, Lm, h3 = build("mix", doc_with("mix"), pour)
check("builds", r3["ok"], r3["fails"][:3])
check("stats say mix and its seed", r3["stats"]["scrap"].get("pieces") == "mix" and r3["stats"]["scrap"].get("pieces_seed") == 1)
big_mix = int((vol(Lm)[near(Lm)] > np.percentile(vol0, 99)).sum())
check("the pile on the heap gets the large pieces at about the shipped rate (1 in 100), not the heap",
      big_mix <= max(8, big_local // 2), (big_mix, big_local))
med_ship, med_pile = float(np.median(vol0)), float(np.median(vol(Lm)))
check("the pieces poured are the shipped mix (median size within 30%)", abs(med_pile / med_ship - 1) < 0.3, (med_ship, med_pile))
keys = lambda L: set(L.rec["key"].tolist())
r4, Lt, _ = build("mix-terrain-seed", doc_with("mix", terrain_seed=7), pour)
check("another terrain seed: the same pieces", r4["ok"] and keys(Lt) == keys(Lm), len(keys(Lt) ^ keys(Lm)))
r5, Ls, _ = build("mix-seed", doc_with("mix", seed=2), pour)
check("another pour seed: other pieces", r5["ok"] and keys(Ls) != keys(Lm), len(keys(Ls) ^ keys(Lm)))

print("world files")
d = server.shipped_document("w")
check("local: format 1", W.needs_format(d) == 1)
d["pour"]["pieces"] = "mix"
check("mix: format 2", W.needs_format(d) == 2)
d["pour"]["seed"] = 5
back = W.read_world(W.export_world(d, np.zeros((N, N), np.float32), b.grid("scrap.f32").astype(np.float32), b), b)
check("mix and seed read back", back["level"]["pour"].get("pieces") == "mix" and back["level"]["pour"].get("seed") == 5, back["level"]["pour"])
try:
    W.check_level(d, b, 1); x = ""
except W.WorldError as e:
    x = str(e)
check("mix in a format 1 file is refused", "format 2" in x, x)

print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
