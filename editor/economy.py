# SPDX-License-Identifier: GPL-3.0-or-later
"""What a level holds, in numbers: objects per kind (placed and unplaced) and the resources they supply, against the
shipped map and against what buying everything costs. The same rules as economy() in static/js/state.js (constants
checked by editor/tests/test_cleanmap.py). Numbers only: a level with less than the game ships is a design choice,
nothing here judges it.

RAM and floppies come from the puzzle terminals (2 RAM and 2 floppies each) and the safes (4 floppies each); power
cells from the scrap (scrap_per_cube scrap make a cube, settings.cubes_per_cell cubes a cell); relics are counted.
"""
import compose

# Buying everything, before crane prices: 6,405 power cells (4,000 of them the four mega unlocks), 23 RAM and 109
# floppies (docs/game-facts.md F-126 and F-123, read from the game's StatUpgradeConfig).
ECON = {"upgradeCells": 6405, "megaCells": 4000, "upgradeRam": 23, "upgradeFloppies": 109, "ramSupply": 28,
        "floppySupply": 108}
CRANE_COST = {"power": 7, "ram": 1}
PUZZLE_RAM, PUZZLE_FLOPPIES, SAFE_FLOPPIES = 2, 2, 4
KINDS = ("building", "puzzle", "relic", "safe", "crane")


def level_contents(doc, base, poured, riders=None):
    """doc: a level document; base: compose.load_base(); poured: the pour grid's total (pieces); riders: {building
    id: rider count} (server.rider_counts), for the per-building rider numbers. Returns a dict of plain numbers (see
    the clean map contract)."""
    e = base.meta["economy"]
    objs = doc.get("objects") or {}
    kinds = {k: {"shipped": 0, "placed": 0, "unplaced": 0} for k in KINDS}
    building_scrap = safe_scrap = building_pieces = safe_pieces = 0
    crane_power = crane_ram = 0
    for bo in base.meta["objects"]:
        k = bo["kind"]
        p = objs.get(bo["id"])
        kinds[k]["shipped"] += 1
        if compose.unplaced(p):
            kinds[k]["unplaced"] += 1
            continue
        kinds[k]["placed"] += 1
        if k == "building":
            building_scrap += bo["scrap"]; building_pieces += bo["pieces"]
        elif k == "safe":
            safe_scrap += bo["scrap"]; safe_pieces += 1
        elif k == "crane":
            c = (p or {}).get("cost") or {}
            crane_power += c.get("power", CRANE_COST["power"]); crane_ram += c.get("ram", CRANE_COST["ram"])
    added = [p for oid, p in objs.items() if oid.startswith("crane:added:") and isinstance(p, dict) and not compose.unplaced(p)]
    for p in added:
        c = p.get("cost") or {}
        crane_power += c.get("power", CRANE_COST["power"]); crane_ram += c.get("ram", CRANE_COST["ram"])
    kinds["crane"]["added"] = len(added)

    per_loose = e["loose_scrap"] / e["loose_pieces"]
    cpc = max(0.1, float((doc.get("settings") or {}).get("cubes_per_cell") or 3))
    scrap = poured * per_loose + building_scrap + safe_scrap
    shipped_scrap = e["loose_scrap"] + e["building_scrap"] + e["safe_scrap"]
    cells = scrap / e["scrap_per_cube"] / cpc
    shipped_cells = shipped_scrap / e["scrap_per_cube"] / e["cubes_per_cell"]
    p_, s_ = kinds["puzzle"], kinds["safe"]
    budget = (doc.get("pour") or {}).get("budget", e["loose_pieces"])
    out_b = {}
    if riders is not None:                               # where each building's rider scrap is
        for bo in base.meta["objects"]:
            if bo["kind"] == "building":
                p = objs.get(bo["id"])
                state = "unplaced" if compose.unplaced(p) else "released" if compose.riders_released(p) else "with"
                out_b[bo["id"]] = {"riders": int(riders.get(bo["id"], 0)), "state": state}
    return {
        "buildings": out_b,
        "riders": {"with_buildings": sum(v["riders"] for v in out_b.values() if v["state"] == "with"),
                   "released": sum(v["riders"] for v in out_b.values() if v["state"] != "with")},
        "objects": kinds,
        "scrap": {"pieces": int(round(poured)) + building_pieces + safe_pieces, "shipped_pieces": e["total_pieces"],
                  "loose_placed": int(round(poured)), "loose_budget": int(budget), "loose_remaining": int(round(budget - poured)),
                  "scrap": round(scrap, 1), "shipped_scrap": shipped_scrap},
        "resources": {
            "power_cells": {"present": round(cells, 1), "shipped": round(shipped_cells, 1),
                            "buy_everything": ECON["upgradeCells"] + crane_power, "cubes_per_cell": cpc},
            "ram": {"present": PUZZLE_RAM * p_["placed"], "shipped": ECON["ramSupply"], "buy_everything": ECON["upgradeRam"] + crane_ram},
            "floppies": {"present": PUZZLE_FLOPPIES * p_["placed"] + SAFE_FLOPPIES * s_["placed"], "shipped": ECON["floppySupply"],
                         "buy_everything": ECON["upgradeFloppies"]},
            "relics": {"present": kinds["relic"]["placed"], "shipped": kinds["relic"]["shipped"], "buy_everything": None},
        },
        "cranes_unlock": {"power_cells": crane_power, "ram": crane_ram},
    }
