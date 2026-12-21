"""Over every SpawnableDefinition (piece template) in pristine sharedassets2.assets and resources.assets: which ones
use each part of `_breaksInto` (Replace, Launch, Pack, PackPickup, BonusPickup, DropOwnScrap) and `_unbreakable`,
`_overrideScrapCount`/`_scrapCount`, `OverrideHp`/`Integrity`. Shows which reward hooks the shipped data uses.

Read only. Run from an editor checkout (release/1.5):
  SCRAPEDIT_CONFIG=<editor>/editor/config.json <editor>/.venv/bin/python -I breaks_into.py <editor checkout>
"""
import collections
import sys
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(REPO / "editor"), str(REPO / "tools")]
import paths  # noqa: E402
import gamefiles  # noqa: E402
from crane_rules import cls_of  # noqa: E402

env = gamefiles.environment(paths.game_data_dir(), paths.pristine_dir(), ("sharedassets2.assets", "resources.assets",
                                                                           "globalgamemanagers.assets"))
for fname in ("sharedassets2.assets", "resources.assets"):
    f = next(fl for n, fl in env.files.items() if n.endswith(fname))
    n = 0
    use = collections.defaultdict(list)
    yields = collections.Counter()
    for pid, o in f.objects.items():
        if o.type.name != "MonoBehaviour" or cls_of(o) != "SpawnableDefinition":
            continue
        t = o.read_typetree()
        n += 1
        b, name = t["_breaksInto"], t["m_Name"]
        for k in ("Replace", "Launch", "PackPickup", "BonusPickup"):
            if b[k]["m_PathID"]:
                use[k].append(f"{name}->{b[k]['m_FileID']}:{b[k]['m_PathID']}")
        if b["Pack"]:
            use["Pack"].append(f"{name} ({len(b['Pack'])} defs, cap {b['PackCap']})")
        if b["DropOwnScrap"]:
            use["DropOwnScrap"].append(name)
        if t["_unbreakable"]:
            use["_unbreakable"].append(name)
        if t["OverrideHp"]:
            use["OverrideHp"].append(f"{name} {t['Integrity']:g}")
        yields[(t["_overrideScrapCount"], t["_scrapCount"])] += 1
    print(f"== {fname}: {n} SpawnableDefinition")
    for k, v in use.items():
        print(f"   {k}: {len(v)}: " + ", ".join(v[:40]))
    print("   (_overrideScrapCount, _scrapCount): " + ", ".join(f"{k} x{v}" for k, v in sorted(yields.items())))
