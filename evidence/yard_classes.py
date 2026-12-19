"""The classes of the game's scrap pour-and-settle code, as the game's own type information lists them.

Backs: F-194 (the classes exist, with these fields, methods and enum values) and the field lists quoted in F-195,
F-196, F-199 and F-200 of docs/game-facts.md.
Read only. Reads `il2cpp_data/Metadata/global-metadata.dat` and the game's code file (GameAssembly) from the game
folder the editor's settings name (`paths.game_data_dir()`); a different game data folder can be given as the one
argument (for example the Windows build, to compare). Nothing is written and nothing of the game is run.

Run (from the repository root, about 5 seconds):
  .venv/bin/python -I evidence/yard_classes.py [game data folder]

Prints, for every class, struct and enum whose name starts with Yard and for the named classes around them (the baked
world, the piece templates, the body factory) and, last, for the physics binding's `Box3D.WorldDef`: its assembly,
namespace, base class, size in memory, then
  F  each field: offset in memory (for a class: from the object's start, 16-byte header included; for a struct held
     inside something else subtract 16), type, name, and the value of constants (enum members, const fields)
  M  each method: static or not, return type, name, parameters
and the types nested in it. A const's value is in the metadata; a field's start value set in a constructor is not (see
evidence/yard_settings.py for those).
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor"), str(Path(__file__).resolve().parent)]
import paths  # noqa: E402
import il2cpp_read  # noqa: E402

NAMED = ("IYardSettle", "LevelYardCut", "BodyPrimitive", "BodyTemplate", "BodyTemplatePart", "BodyTemplateShapeBuilder",
         "Box3DBodyFactory", "SpawnableDefinition", "BakedWorldAsset", "BakedWorldEntry", "BakedHeapPiece",
         "BakedHeapAsset", "BakedWorldLink", "BakedWorldLinkKind", "BakedWorldLinks", "BakedLayerOwner",
         "BakedPieceOverride", "BakedOverrideAction", "BakedWorldPieces", "NetVersion")


def show(t, indent=""):
    kind = "enum" if t.is_enum else "struct" if t.is_value_type else "class"
    print(f"\n{indent}{kind} {t.full_name}  (assembly {t.image}, base {t.parent}, size {t.size()})")
    for f in t.fields:
        off = "const" if f.static and f.has_const else "static" if f.static else f"+{f.offset:#x}"
        print(f"{indent}  F {off:7s} {f.type} {f.name}" + (f" = {f.const!r}" if f.has_const else ""))
    for m in t.methods:
        print(f"{indent}  M {m.signature()}")
    for n in t.nested:
        show(n, indent + "    ")


def main():
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else paths.game_data_dir()
    md = il2cpp_read.load(data_dir)
    print(f"metadata version {md.version}, {len(md.typedefs)} types, code file {md.image.path.name}")
    tops = [t for t in md.all_types() if int(t.row["declaring"]) < 0]
    yard = [t for t in tops if t.name.startswith("Yard")]
    print(f"{len(yard)} top-level types named Yard...: " + ", ".join(t.full_name for t in yard))
    for t in yard + [t for t in tops if t.name in NAMED and (t.namespace or "").startswith("BAP")]:
        show(t)
    for t in tops:   # the physics binding's world definition, whose fields the settle code's constructor fills (F-208)
        if t.name == "WorldDef" and t.namespace == "Box3D":
            show(t)


if __name__ == "__main__":
    main()
