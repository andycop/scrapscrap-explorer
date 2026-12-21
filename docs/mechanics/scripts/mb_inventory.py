"""Count the MonoBehaviour objects per script class in level2, sharedassets2.assets (pristine) and resources.assets
(installed game), and list which script classes have a MonoScript object at all (so could be used by a new object).

Read only. Run from an editor checkout (release/1.5):
  SCRAPEDIT_CONFIG=<editor>/editor/config.json <editor>/.venv/bin/python -I mb_inventory.py <editor checkout> > mb.txt
"""
import collections
import struct
import sys
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(REPO / "editor"), str(REPO / "tools")]
import paths  # noqa: E402
import gamefiles  # noqa: E402
from crane_rules import cls_of  # noqa: E402

env = gamefiles.environment(paths.game_data_dir(), paths.pristine_dir(),
                            ("level2", "sharedassets2.assets", "resources.assets", "globalgamemanagers.assets"))
scripts = collections.Counter()
for name, f in env.files.items():
    if not hasattr(f, "objects"):
        continue
    short = name.split("/")[-1]
    per = collections.Counter()
    types = collections.Counter()
    for o in f.objects.values():
        types[o.type.name] += 1
        if o.type.name == "MonoBehaviour":
            per[cls_of(o) or "?"] += 1
        elif o.type.name == "MonoScript":
            try:
                s = o.read_typetree()
                scripts[(s.get("m_Namespace"), s.get("m_ClassName"), s.get("m_AssemblyName"), short)] += 1
            except Exception as e:
                scripts[("unreadable", type(e).__name__, "", short)] += 1
    print(f"== {short}: {sum(types.values())} objects")
    print("   types: " + ", ".join(f"{k} {v}" for k, v in types.most_common()))
    for k, v in sorted(per.items()):
        print(f"   MB {v:6d} {k}")
print("== MonoScript objects (namespace, class, assembly, file)")
for k in sorted(scripts):
    print("  ", *k)
