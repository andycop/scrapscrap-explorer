"""List the direct callers of named methods of the game's code (Class.Method as evidence/yard_callers.py names them).

Read only. Uses the editor's evidence/il2cpp_read.py (byte scan of direct calls and jumps; calls through interfaces,
virtual methods and delegates are not seen; a trivial getter is usually inlined, so 0 callers of
a getter does not mean the value is unused). About half a minute.
  SCRAPEDIT_CONFIG=<editor>/editor/config.json <venv>/bin/python -I callers.py <editor checkout> Class.Method [...]
"""
import sys
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(REPO / "editor"), str(REPO / "evidence")]
import paths  # noqa: E402
import il2cpp_read  # noqa: E402

md = il2cpp_read.load(paths.game_data_dir())
calls = il2cpp_read.Calls(md)
by_name = {n: a for a, names in calls.sharing.items() for n in names}
for name in sys.argv[2:]:
    a = by_name.get(name)
    if a is None:
        print(f"== {name}: no method of that name with code")
        continue
    sites = calls.to(a)
    owners = sorted({calls.owner(s)[1] for s in sites})
    shared = calls.sharing.get(a, [])
    note = f" (shares its address with {len(shared) - 1} other)" if len(shared) > 1 else ""
    print(f"== {name} at {a:#x}{note}: {len(sites)} call sites from {len(owners)} methods")
    for o in owners:
        print("   ", o)
