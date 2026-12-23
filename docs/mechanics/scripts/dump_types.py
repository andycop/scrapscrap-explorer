"""Dump every type of the game's script assemblies (BAP.* and Assembly-CSharp) with fields, enum values and methods.

Read only. Uses the editor's evidence/il2cpp_read.py. Run from a checkout of the editor (release/1.5):
  SCRAPEDIT_CONFIG=<editor>/editor/config.json <venv>/bin/python -I dump_types.py <editor checkout> > types.txt
"""
import sys
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(REPO / "editor"), str(REPO / "evidence")]
import paths  # noqa: E402
import il2cpp_read  # noqa: E402

md = il2cpp_read.load(paths.game_data_dir())
SKIP = ("System", "Unity", "Mono", "mscorlib", "netstandard", "Newtonsoft", "TMPro", "Steamworks", "com.", "Cinemachine",
        "FMOD", "DOTween", "Sirenix", "Rewired", "Microsoft")


def show(t, indent=""):
    kind = "enum" if t.is_enum else "struct" if t.is_value_type else "class"
    print(f"\n{indent}{kind} {t.full_name}  [{t.image}] : {t.parent}")
    for f in t.fields:
        off = "const" if f.static and f.has_const else "static" if f.static else f"+{f.offset:#x}"
        print(f"{indent}  F {off:7s} {f.type} {f.name}" + (f" = {f.const!r}" if f.has_const else ""))
    for m in t.methods:
        print(f"{indent}  M {m.signature()}" + (f"  @{m.address:#x}" if m.address else ""))
    for n in t.nested:
        show(n, indent + "    ")


for t in md.all_types():
    if int(t.row["declaring"]) >= 0:
        continue
    img = t.image or ""
    if img.startswith(SKIP) or (t.namespace or "").startswith(("System", "Unity", "TMPro")):
        continue
    show(t)
