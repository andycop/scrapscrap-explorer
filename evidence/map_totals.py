"""Piece, scrap, building, safe, puzzle and relic figures of the shipped map, from the editor's exported base data.

Backs: F-006, F-007, F-008, F-075, F-080, F-084.
Read only. The base data is the editor's own export of the game's baked records (editor/export_base.py), found with
`paths.base_dir()`; if it does not exist yet, start the editor once so it is made, or run editor/export_base.py.

Run (from the repository root):
  .venv/bin/python -I evidence/map_totals.py

Prints: piece totals (loose, building, safe) and their sum; scrap totals; the building count by type and the number of
buildings and pieces counted as riders; the pile height above ground (`orig_cover`) per puzzle and relic; and for
each safe the buildings whose oriented footprint box holds its centre (the boxes are coarse).
The 83 buildings, their grouping and the 7 m window of orig_cover are the editor's rules; the counts are measured with them.
"""
import collections
import json
import math
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor")]
import paths  # noqa: E402

meta = json.loads((paths.base_dir() / "meta.json").read_text(encoding="utf-8"))
e = meta["economy"]
print("build", meta.get("game_build"))
print("pieces: loose", e["loose_pieces"], "+ building", e["building_pieces"], "+ safe", e["safe_pieces"], "=",
      e["loose_pieces"] + e["building_pieces"] + e["safe_pieces"], "; total", e["total_pieces"])
print("scrap: loose", e["loose_scrap"], "+ building", e["building_scrap"], "+ safe", e["safe_scrap"], "=",
      e["loose_scrap"] + e["building_scrap"] + e["safe_scrap"], "; total", e["total_scrap"])
objs = meta["objects"]
B = [o for o in objs if o["kind"] == "building"]
S = [o for o in objs if o["kind"] == "safe"]
print("buildings", len(B), dict(collections.Counter(b["type"] for b in B)), "pieces in buildings", sum(b["pieces"] for b in B))
try:
    import numpy as np
    z = np.load(paths.base_dir() / "foundations.npz")
    rider = ~z["piece_struct"]
    print("riders (loose pieces resting on a building):", int(rider.sum()), "pieces on", len(set(z["piece_body"][rider].tolist())), "of", len(z["ids"]), "buildings")
except Exception as ex:  # noqa: BLE001
    print("riders: foundations.npz not readable:", type(ex).__name__)
for kind in ("puzzle", "relic"):
    rows = sorted(((o["orig_cover"], o["name"]) for o in objs if o["kind"] == kind and "orig_cover" in o))
    print(kind, len(rows), "pile height above ground in the window (m), low to high:", [(n, c) for c, n in rows][:3], "...", [(n, c) for c, n in rows][-2:])
print("safes inside a building footprint box (oriented, half sizes hx, hz):")
inside = 0
for s in S:
    hits = []
    for b in B:
        dx, dz = s["x"] - b["x"], s["z"] - b["z"]
        a = math.radians(b["yaw"])
        for ang in (a, -a):
            c, si = math.cos(ang), math.sin(ang)
            if abs(dx * c - dz * si) <= b["hx"] and abs(dx * si + dz * c) <= b["hz"]:
                hits.append((b["name"], round(math.hypot(dx, dz), 1)))
                break
    inside += bool(hits)
    print("  ", s["name"], s["template"], hits)
print("safes in some box:", inside, "of", len(S))
