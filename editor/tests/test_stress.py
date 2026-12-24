# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress and fuzz the level builder with levels that touch many objects at once.

Every level below must either build (checks reported in its stats) or fail with plain, structured messages. None may
crash the builder (an exception inside tools/build_level.build comes back as crashed=True, which fails this test) or
leave a partial build folder behind, and in each the heights written must match the editor's terrain (stats "parity";
case a covers the foundation "original" on the whole map, d0 "surface"). Every generated level also passes the
editor's own level schema check (worldfile.check_level), so these are levels a user could make or import.

  a. everything moved and turned at once (every puzzle, relic, crane, safe and building) on generated terrain,
     every crane given a new unlock price
  b. the maximum of 32 added cranes, from all three source cranes, some priced (pads anywhere: refused for high pads)
  b2. 32 added cranes with pads chosen on level or lower ground: must build and verify all 32 clones
  c1. objects at the map edges and on the steepest ground
  c2. objects stacked on top of each other, and inside the base keep-out
  d. random levels from a seed: random moves and turns, building pads, added cranes, sculpt, roads and pour edits
     that keep the scrap budget, some cranes priced
  p. crane prices only: shipped cranes repriced (edge values 0/0 and 9999/99), priced and unpriced added cranes;
     must build, and an unpriced clone of a repriced crane must keep the shipped 7 power, 1 RAM
  p-bad. a price out of range: must be refused by the level schema

Quick mode (routine runs, about 10 minutes):   python -I editor/tests/test_stress.py
Full mode (20 random levels, about 40 minutes): python -I editor/tests/test_stress.py --full
Other options: --seeds=N (random levels in full mode, default 20), --keep (keep the temporary folder), --only=a,c1,d3
One job per case, side by side: python -I editor/tests/run.py -j 4 stress   (full mode: "stress[full]"). A case added
here is added to the list in run.py too (_STRESS); this file stops when the two differ.

Reads the base data, the pristine backup and the game's code (read only). Writes only to a temporary folder; never
touches the game install or the levels folder.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from needs import require  # noqa: E402
import needs  # noqa: E402
import run  # noqa: E402
require("test_stress", base=True, pristine=True)

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
sys.path[:0] = [str(EDITOR), str(REPO / "tools")]
import compose as C  # noqa: E402
import worldfile as W  # noqa: E402
import build_level as BL  # noqa: E402

FULL = "--full" in sys.argv
KEEP = "--keep" in sys.argv
OPT = dict(a[2:].split("=", 1) for a in sys.argv[1:] if a.startswith("--") and "=" in a)
N_SEEDS = int(OPT.get("seeds", 20)) if FULL else 2
ONLY = set(OPT["only"].split(",")) if "only" in OPT else None
ROOT = needs.temp_root("scrapedit-stress-test-", keep=KEEP)
base = C.load_base()
N = C.N
X0, Z0 = base.x0, base.z0
OBJ = base.meta["objects"]
CRANES = [o for o in OBJ if o["kind"] == "crane"]
BASE = base.meta["base"]

failures, passed, table = [], 0, []


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def new_doc(name, terrain_seed=None):
    doc = {"format": W.FORMAT, "name": name, "settings": {"foundation": "original"}, "terrain": dict(C.TERRAIN_DEFAULTS),
           "roads": [], "objects": {}, "pour": {"file": "pour.f32"}}
    if terrain_seed is not None:
        doc["terrain"].update(mode="generated", seed=int(terrain_seed))
    return doc


def clamp_xz(x, z, margin=0.5):
    return float(np.clip(x, X0 + margin, X0 + N - margin)), float(np.clip(z, Z0 + margin, Z0 + N - margin))


def added_crane(doc, rng, k, x, z, yaw=None, pad=None, source=None):
    sid = f"{rng.integers(0, 2 ** 63):016x}{k:016x}"
    src = source or CRANES[k % len(CRANES)]["id"]
    yaw = float(rng.uniform(-180, 180)) if yaw is None else yaw
    if pad is None:
        a = np.radians(rng.uniform(-180, 180)); d = rng.uniform(26, 42)
        pad = clamp_xz(x + d * np.sin(a), z + d * np.cos(a))
    doc["objects"][f"crane:added:{sid}"] = {"x": float(x), "z": float(z), "yaw": round(yaw, 3), "pad": {"x": pad[0], "z": pad[1]},
                                            "added": True, "source": src, "save_id": sid, "name": f"Crane {k + 3}"}


def move_all(doc, rng, lo=5.0, hi=30.0):
    for o in OBJ:
        a = rng.uniform(0, 2 * np.pi); d = rng.uniform(lo, hi)
        x, z = clamp_xz(o["x"] + d * np.sin(a), o["z"] + d * np.cos(a))
        p = {"x": x, "z": z, "yaw": round(float(o["yaw"] + rng.uniform(-180, 180)), 3)}
        if o["kind"] == "crane" and o.get("pad"):
            p["pad"] = {"x": float(o["pad"]["x"] + (x - o["x"])), "z": float(o["pad"]["z"] + (z - o["z"]))}
            p["pad"]["x"], p["pad"]["z"] = clamp_xz(p["pad"]["x"], p["pad"]["z"])
        doc["objects"][o["id"]] = p


def sculpt_bumps(rng, n=8, amp=12.0):
    sc = np.zeros((N, N), np.float32)
    jj, ii = np.mgrid[0:N, 0:N]
    for _ in range(n):
        ci, cj, r = rng.uniform(0, N), rng.uniform(0, N), rng.uniform(10, 60)
        sc += (rng.uniform(-amp, amp) * np.exp(-((ii - ci) ** 2 + (jj - cj) ** 2) / (2 * r * r))).astype(np.float32)
    return sc


def pour_edit(rng, moves=6):
    """The original scrap grid with pieces moved between areas: the total stays the same (the budget)."""
    pg = base.grid("scrap.f32").astype(np.float64)
    total = pg.sum()
    for _ in range(moves):
        i, j, r = int(rng.integers(30, N - 30)), int(rng.integers(30, N - 30)), int(rng.integers(5, 25))
        blk = pg[j - r:j + r, i - r:i + r]
        take = blk * rng.uniform(0.2, 0.9)
        blk -= take
        i2, j2 = int(rng.integers(30, N - 30)), int(rng.integers(30, N - 30))
        dst = pg[max(j2 - r, 0):j2 + r, max(i2 - r, 0):i2 + r]
        dst += take.sum() / dst.size
    pg *= total / pg.sum()
    return pg.astype(np.float32)


def roads(rng, n=2):
    out = []
    for k in range(n):
        pts = [list(clamp_xz(X0 + rng.uniform(20, N - 20), Z0 + rng.uniform(20, N - 20)))]
        for _ in range(int(rng.integers(2, 6))):
            a = rng.uniform(0, 2 * np.pi)
            pts.append(list(clamp_xz(pts[-1][0] + 40 * np.sin(a), pts[-1][1] + 40 * np.cos(a))))
        out.append({"id": f"r{k}", "width": float(rng.uniform(4, 10)), "points": pts})
    return out


# ---------------------------------------------------------------- the levels
def price_some(doc, seed, share=0.5):
    """Give some cranes (shipped and added) a new unlock price; own rng so the level's other draws do not change."""
    rng = np.random.default_rng(seed)
    for oid, p in doc["objects"].items():
        if oid.startswith("crane:") and rng.random() < share:
            p["cost"] = {"power": int(rng.choice([0, 1, int(rng.integers(2, 9999)), 9999])), "ram": int(rng.choice([0, int(rng.integers(1, 99)), 99]))}
    for c in CRANES:                                    # a shipped crane can be priced without being moved
        if c["id"] not in doc["objects"] and rng.random() < share:
            doc["objects"][c["id"]] = {"cost": {"power": int(rng.integers(0, 10000)), "ram": int(rng.integers(0, 100))}}


def level_a():
    rng = np.random.default_rng(101)
    doc = new_doc("stress-a", terrain_seed=4242)
    move_all(doc, rng)
    price_some(doc, 111, share=1.0)
    return doc, None, None


def level_p():
    """Prices only: every shipped crane priced in place (edge values), added cranes priced and unpriced, one of them
    cloned from a repriced crane (must keep the shipped price), all on safe ground near their sources."""
    rng = np.random.default_rng(505)
    doc = new_doc("stress-p")
    for c, cost in zip(CRANES, ({"power": 0, "ram": 0}, {"power": 9999, "ram": 99}, {"power": 123, "ram": 4})):
        doc["objects"][c["id"]] = {"cost": cost}
    for k, c in enumerate(CRANES[:2]):
        pad = (c["pad"]["x"] - c["x"], c["pad"]["z"] - c["z"]) if c.get("pad") else (30.0, 0.0)
        x, z = c["x"] + 6.0, c["z"] + 6.0
        added_crane(doc, rng, k, x, z, yaw=float(c["yaw"]), pad=(x + pad[0], z + pad[1]), source=c["id"])
    first = next(o for o in doc["objects"] if o.startswith("crane:added:"))
    doc["objects"][first]["cost"] = {"power": 50, "ram": 2}
    return doc, None, None


def level_p_bad():
    """A price out of range: the level file is refused before building."""
    doc = new_doc("stress-p-bad")
    doc["objects"][CRANES[0]["id"]] = {"cost": {"power": 10000, "ram": 1}}
    return doc, None, None


def level_b():
    rng = np.random.default_rng(202)
    doc = new_doc("stress-b")
    k = 0
    for gz in range(6):
        for gx in range(6):
            if k == 32:
                break
            x, z = X0 + 60 + gx * 96, Z0 + 60 + gz * 96
            if np.hypot(x - BASE["x"], z - BASE["z"]) < BASE["plateau_outer"] + 10:
                continue
            added_crane(doc, rng, k, x, z)
            k += 1
    assert k == 32, k
    price_some(doc, 222)
    return doc, None, None


def ground_at(x, z):
    i = int(np.clip(np.floor(x - X0), 0, N - 1)); j = int(np.clip(np.floor(z - Z0), 0, N - 1))
    return float(base.H0[j, i])


def level_b2():
    """32 added cranes that should all build: each pad on ground between 15 m below and 2 m above the tower's foot."""
    rng = np.random.default_rng(212)
    doc = new_doc("stress-b2")
    k = 0
    for gz in range(7):
        for gx in range(7):
            if k == 32:
                break
            x, z = X0 + 50 + gx * 85, Z0 + 50 + gz * 85
            if np.hypot(x - BASE["x"], z - BASE["z"]) < BASE["plateau_outer"] + 50:
                continue
            h = ground_at(x, z)
            spot = next(((px, pz) for a in np.linspace(0, 2 * np.pi, 24, endpoint=False) for d in (34.0, 30.0, 38.0)
                         for px, pz in [clamp_xz(x + d * np.sin(a), z + d * np.cos(a))]
                         if -15.0 <= ground_at(px, pz) - h <= 2.0 and np.hypot(px - x, pz - z) > 26), None)
            if spot is None:
                continue
            added_crane(doc, rng, k, x, z, pad=spot)
            k += 1
    assert k == 32, k
    price_some(doc, 232)
    return doc, None, None


def level_c1():
    """Map edges (both inside the tile and just outside it, as far as the schema allows) and the steepest ground."""
    rng = np.random.default_rng(303)
    doc = new_doc("stress-c1")
    gy, gx = np.gradient(base.H0)
    steep = np.argsort(-np.hypot(gx, gy).ravel())
    spots = [(X0 + 0.5, Z0 + 0.5), (X0 + N - 0.5, Z0 + N - 0.5), (X0 + 0.5, Z0 + N - 0.5), (X0 + N - 0.5, Z0 + 0.5),
             (X0 - 50, Z0 + 300), (X0 + N + 50, Z0 + 300), (X0 + 300, Z0 - 99), (X0 + 300, Z0 + N + 99)]
    used = set()
    for c in steep:
        j, i = divmod(int(c), N)
        if all(abs(i - a) + abs(j - b) > 25 for a, b in used):
            used.add((i, j)); spots.append((X0 + i + 0.5, Z0 + j + 0.5))
        if len(spots) >= 40:
            break
    kinds = [o for o in OBJ if o["kind"] in ("puzzle", "relic", "crane", "safe")] + [o for o in OBJ if o["kind"] == "building"][:10]
    for n, o in enumerate(kinds):
        x, z = spots[n % len(spots)]
        doc["objects"][o["id"]] = {"x": float(x), "z": float(z), "yaw": float(rng.uniform(-180, 180))}
        if o["kind"] == "crane":
            doc["objects"][o["id"]]["pad"] = {"x": float(x + 30), "z": float(z)}
    added_crane(doc, rng, 0, X0 + 0.5, Z0 + 0.5, pad=(X0 - 30.0, Z0 - 30.0))
    added_crane(doc, rng, 1, *spots[8])
    return doc, None, None


def level_c2():
    """Objects stacked on one spot (on a building), and objects and an added crane inside the base keep-out."""
    rng = np.random.default_rng(404)
    doc = new_doc("stress-c2")
    b = next(o for o in OBJ if o["kind"] == "building")
    for o in [o for o in OBJ if o["kind"] in ("puzzle", "relic", "safe")][:20] + [o for o in OBJ if o["kind"] == "building"][1:6]:
        doc["objects"][o["id"]] = {"x": float(b["x"]), "z": float(b["z"]), "yaw": float(rng.uniform(-180, 180))}
    for o in [o for o in OBJ if o["kind"] in ("puzzle", "relic", "safe")][20:30] + CRANES[:1]:
        doc["objects"][o["id"]] = {"x": float(BASE["x"] + rng.uniform(-5, 5)), "z": float(BASE["z"] + rng.uniform(-5, 5)), "yaw": 0.0}
    added_crane(doc, rng, 0, BASE["x"], BASE["z"], pad=(BASE["x"] + 3.0, BASE["z"]))
    added_crane(doc, rng, 1, b["x"], b["z"], pad=(b["x"], b["z"]))            # pad on its own tower
    doc["objects"][b["id"]] = {"x": float(b["x"]), "z": float(b["z"]), "yaw": float(b["yaw"]),
                               "pad": {"enabled": True, "margin": 100, "feather": 200, "height": 300.0}}
    return doc, None, None


def level_d(seed):
    rng = np.random.default_rng(1000 + seed)
    doc = new_doc(f"stress-d{seed}", terrain_seed=int(rng.integers(1, 2 ** 31 - 1)) if rng.random() < 0.6 else None)
    doc["settings"]["foundation"] = str(rng.choice(["original", "original", "surface", "conform"]))
    picks = [o for o in OBJ if rng.random() < rng.uniform(0.1, 0.9)]
    for o in picks:
        a = rng.uniform(0, 2 * np.pi); d = rng.uniform(0, 80)
        x, z = clamp_xz(o["x"] + d * np.sin(a), o["z"] + d * np.cos(a))
        p = {"x": x, "z": z, "yaw": round(float(o["yaw"] + rng.uniform(-180, 180)), 3)}
        if o["kind"] == "building" and rng.random() < 0.3:
            p["pad"] = {"enabled": True, "margin": float(rng.uniform(0, 6)), "feather": float(rng.uniform(0, 20)),
                        "height": None if rng.random() < 0.7 else float(rng.uniform(-40, 40))}
        if o["kind"] == "crane":
            a2 = rng.uniform(0, 2 * np.pi); d2 = rng.uniform(3, 60)
            p["pad"] = dict(zip(("x", "z"), clamp_xz(x + d2 * np.sin(a2), z + d2 * np.cos(a2))))
        doc["objects"][o["id"]] = p
    for k in range(int(rng.integers(0, 6))):
        added_crane(doc, rng, k, *clamp_xz(X0 + rng.uniform(0, N), Z0 + rng.uniform(0, N)))
    if rng.random() < 0.6:
        doc["roads"] = roads(rng, int(rng.integers(1, 4)))
    sculpt = sculpt_bumps(rng, int(rng.integers(0, 12))) if rng.random() < 0.7 else None
    pour = pour_edit(rng, int(rng.integers(1, 10))) if rng.random() < 0.7 else None
    price_some(doc, 2000 + seed, share=0.4)
    return doc, sculpt, pour


SCHEMA_REFUSES = {"p-bad": "power cost is out of range"}
MUST_BUILD = {"p", "b2"}
BUILD_REFUSES = {}
CASES = [("a", "everything moved and turned at once", level_a), ("b", "32 added cranes", level_b), ("b2", "32 added cranes on good pads", level_b2),
         ("c1", "map edges and steep ground", level_c1), ("c2", "stacked and inside the base keep-out", level_c2),
         ("p", "crane prices, shipped and added", level_p), ("p-bad", "a crane price out of range", level_p_bad)]
CASES += [(f"d{s}", f"random level, seed {s}", (lambda s=s: level_d(s))) for s in range(N_SEEDS)]
_jobs = {n.partition("[")[2].rstrip("]") for n in run.SPLIT["test_stress[full]" if FULL else "test_stress"]}
if "seeds" not in OPT and _jobs != {c[0] for c in CASES}:    # else a parallel run would leave a case out, or run none
    sys.exit("FAIL  the cases differ from run.py's list (_STRESS, _STRESS_FULL): "
             + ", ".join(sorted(_jobs ^ {c[0] for c in CASES})))


# ---------------------------------------------------------------- run
for key, label, make in CASES:
    if ONLY and key not in ONLY:
        continue
    print(f"{key}: {label}")
    doc, sculpt, pour = make()
    if key in SCHEMA_REFUSES:                           # a bad level: refused by the schema with a plain message
        try:
            W.check_level(doc, base)
            check(f"{key}: refused by the editor's level schema", False, "accepted")
        except W.WorldError as e:
            check(f"{key}: refused by the editor's level schema", SCHEMA_REFUSES[key] in str(e), str(e))
            table.append((key, "refused", 0, 1, 0, str(e)[:110]))
        continue
    try:
        doc = W.check_level(doc, base)                  # a level the editor would accept (import, save)
        check(f"{key}: passes the editor's level schema", True)
    except W.WorldError as e:
        check(f"{key}: passes the editor's level schema", False, str(e))
        continue
    lv = ROOT / key
    lv.mkdir()
    (lv / "level.json").write_text(json.dumps(doc), encoding="utf-8")
    (np.zeros((N, N), np.float32) if sculpt is None else sculpt).astype("<f4").tofile(lv / "sculpt.f32")
    (base.grid("scrap.f32") if pour is None else pour).astype("<f4").tofile(lv / "pour.f32")
    t = time.time()
    try:
        # no physics: test_physics and test_floating test it
        r = BL.build(lv, lv / "build", log=lambda *a: None, physics=False)
    except Exception as e:  # noqa: BLE001 (build() must never raise; this is the finding)
        r = {"ok": False, "crashed": True, "fails": [], "warnings": [], "stats": {}, "error": f"raised {type(e).__name__}: {e}"}
    dt = time.time() - t
    check(f"{key}: no crash", not r.get("crashed"), r.get("error"))
    if r.get("crashed") and r.get("traceback"):
        print("        " + r["traceback"].strip().splitlines()[-1])
        tb = [ln for ln in r["traceback"].splitlines() if ln.strip().startswith("File")][-3:]
        print("        " + "\n        ".join(tb))
    check(f"{key}: no partial build left", not (lv / "build.partial").exists() and not (lv / "build.old").exists())
    if not r.get("crashed"):
        st = json.loads((lv / "build" / "stats.json").read_text(encoding="utf-8"))
        check(f"{key}: stats written and match the result", st.get("fails") == r["fails"] and st.get("warnings") == r["warnings"])
        gap = (st.get("parity") or {}).get("max_m", 99)  # the builder's own comparison (terrain_parity)
        check(f"{key}: the written heights are within 0.05 m of the editor's terrain (max {gap:.4f} m)", gap <= 0.05)
        if r["ok"]:
            check(f"{key}: game files written", (lv / "build" / "level2").exists() and (lv / "build" / "sharedassets2.assets").exists())
        else:
            check(f"{key}: failed with plain messages", r["fails"] and all(isinstance(m, str) and m.strip() and "Traceback" not in m for m in r["fails"]), r["fails"][:3])
        ac = st.get("added_cranes") or {}
        n_add = sum(1 for o in doc["objects"].values() if o.get("added"))
        if r["ok"] and n_add:
            check(f"{key}: all {n_add} added cranes cloned and verified", len(ac.get("cranes", [])) == n_add and not ac.get("checks_failed"), ac.get("checks_failed"))
        n_priced = sum(1 for o in doc["objects"].values() if o.get("cost"))
        if r["ok"] and n_priced:
            cp = st.get("crane_prices") or {}
            rows = {c["name"]: (c.get("power_cost"), c.get("ram_cost")) for c in st.get("cranes", [])}
            check(f"{key}: {n_priced} crane prices written and read back", cp.get("set") == n_priced and cp.get("read_back_ok"), cp)
            check(f"{key}: every crane in the table has a price", rows and all(None not in v for v in rows.values()), rows)
        if key in BUILD_REFUSES:
            check(f"{key}: refused by the builder", not r["ok"] and r["fails"] and r["fails"][0].startswith(BUILD_REFUSES[key]), r["fails"][:2])
        if key in MUST_BUILD:
            check(f"{key}: builds", r["ok"], r["fails"][:3])
        if key == "p" and r["ok"]:                      # the exact prices, incl. an unpriced clone of a repriced crane
            rows = {c["name"]: (c.get("power_cost"), c.get("ram_cost")) for c in st.get("cranes", [])}
            want = {"Machine_Crane": (0, 0), "Machine_Crane (1)": (9999, 99), "Machine_Crane (2)": (123, 4),
                    "Machine_Crane (3)": (50, 2), "Machine_Crane (4)": (7, 1)}
            check(f"{key}: prices in the crane table are the level's, clones of repriced cranes keep 7/1", rows == want, rows)
    state = "CRASH" if r.get("crashed") else "built" if r["ok"] else "refused"
    table.append((key, state, round(dt), len(r["fails"]), len(r["warnings"]), (r["fails"] or [""])[0][:110]))
    if not KEEP:
        needs.remove(lv)

print("\ncase  result   time  fails  warnings  first fail")
for row in table:
    print(f"{row[0]:5s} {row[1]:8s} {row[2]:4d}s {row[3]:6d} {row[4]:9d}  {row[5]}")
print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
