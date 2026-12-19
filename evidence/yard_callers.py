"""Who calls the game's scrap pour-and-settle code, and with which shape flag the game makes a piece's physics body.

Backs: F-197 (no code outside the Yard classes calls into them) and F-201 (the level build makes bodies with
`authoredShapes` false, the settle code with true) in docs/game-facts.md; part 3 lists the calls behind F-204 to F-208.
Read only. Reads `global-metadata.dat` and the game's code file (GameAssembly) from the game folder the editor's
settings name (`paths.game_data_dir()`), or from the game data folder given as the one argument. Nothing is written
and nothing of the game is run. About a minute (it names every method of every assembly).

Run (from the repository root):
  .venv/bin/python -I evidence/yard_callers.py [game data folder]

Part 1, calls into the Yard classes. The address of every method comes from the metadata; every direct call and
direct jump in the code file is collected by a byte scan (il2cpp_read.Calls). For each method of a class named Yard...
(and its nested classes) the calls to its address are listed by the method they come from, split into "from the Yard
classes" and "from outside". A constructor is always called directly, so "no call to a class's constructor" means no
code in the file makes an object of that class (reflection aside). What a direct-call scan cannot see: calls through
an interface, a virtual method or a delegate, and methods the compiler merged with identical ones (marked "shares its
address", where a call cannot be told apart from a call to the twin). A check on the method follows: the same scan
must find the known callers of `BakedWorldPieces..ctor` (its own two factory methods).

Part 2, the shape flag. `Box3DBodyFactory.TryCreateDynamic` has the parameters `frozen` and `authoredShapes`. On the
Linux build (System V calling convention) they are the 9th and 10th stack arguments, written by the caller to
[rsp+0x40] and [rsp+0x48] before the call. For each call site the script looks back from the call, inside the calling
method, for the last store to each slot: a constant (shown) or a register (shown as "variable"). This part is a
pattern search on the Linux build's code; on another build it prints that it cannot read the flag.

Part 3, what the settle methods call. For each of the settle code's main methods, the methods it calls directly, by
name: which engine calls make the world, cast the ray of a drop, step the world, read speeds and contacts, and change
a body's type. The order of the calls and the conditions between them are not shown by this list; they were read from
a disassembly (evidence/yard_disasm.py prints one).
"""
import collections
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor"), str(Path(__file__).resolve().parent)]
import paths  # noqa: E402
import il2cpp_read  # noqa: E402


def family(md):
    out = []

    def walk(t, prefix):
        name = prefix + t.name
        for m in t.methods:
            if m.address:
                out.append((name + "." + m.name, m.address))
        for n in t.nested:
            walk(n, name + ".")
    for t in md.all_types():
        if int(t.row["declaring"]) < 0 and t.name.startswith("Yard") and t.namespace == "BAP.SCRAP":
            walk(t, "")
    return out


def last_store(img, start, site, slot):
    """The last write to [rsp+slot] between start and site: ('const', n), ('variable', None) or None."""
    code = img.bytes_at(start, site - start)
    best = None
    for pat, kind in ((bytes([0xC7, 0x44, 0x24, slot]), "const"), (bytes([0x24, slot]), "reg")):
        at = code.rfind(pat)
        while at >= 0:
            if kind == "const" and at + 8 <= len(code):
                cand = (at, ("const", int.from_bytes(code[at + 4:at + 8], "little")))
            elif kind == "reg" and at >= 2 and code[at - 2] in (0x89, 0x88) and code[at - 1] & 0xC7 == 0x44:
                cand = (at, ("variable", None))
            else:
                at = code.rfind(pat, 0, at)
                continue
            if best is None or cand[0] > best[0]:
                best = cand
            break
    return best[1] if best else None


def main():
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else paths.game_data_dir()
    md = il2cpp_read.load(data_dir)
    calls = il2cpp_read.Calls(md)
    print(f"{md.image.path.name}: {len(calls.sites)} direct calls and jumps, {len(calls.starts)} methods with code")

    fam = family(md)
    fam_addr = {a for _n, a in fam}
    print(f"\nPart 1. {len(fam)} methods with code in the Yard classes")
    outside_total, quiet = 0, []
    for name, addr in fam:
        twins = [n for n in calls.sharing.get(addr, []) if not n.split(".")[0].startswith("Yard") and ".Yard" not in n]
        inside, outside = collections.Counter(), collections.Counter()
        for site in calls.to(addr):
            start, owner = calls.owner(site)
            (inside if start in fam_addr else outside)[owner] += 1
        if twins:
            print(f"  {name}: shares its address with {len(twins)} other method(s), e.g. {twins[0]}: calls cannot be attributed"
                  f" ({sum(outside.values())} from outside the Yard classes)")
            continue
        thunk = outside.pop("?", 0)       # a jump from before the first method: a compiler-made thunk, not a caller
        if thunk:
            print(f"  {name}: {thunk} jump(s) from code outside any method (a compiler-made thunk for a struct's virtual method)")
        outside_total += sum(outside.values())
        if not inside and not outside:
            quiet.append(name)
        for owner, n in outside.items():
            print(f"  {name}: {n} call(s) FROM OUTSIDE, in {owner}")
    print(f"  calls from outside the Yard classes to a Yard method with its own address: {outside_total}")
    print(f"  methods with no direct call at all ({len(quiet)}): the entry points and the methods only reached through a table:")
    print("    " + ", ".join(quiet))
    ctors = [n for n in quiet if n.endswith("..ctor")]
    print(f"  constructors among them (no object of the class is made by any code in the file): {', '.join(ctors)}")

    by_name = {n: a for a, names in calls.sharing.items() for n in names}
    print("\n  check of the method on a class that is used: calls to BakedWorldPieces..ctor and BakedWorldPieces.ForLevel")
    for target in ("BakedWorldPieces..ctor", "BakedWorldPieces.ForLevel"):
        c = collections.Counter(calls.owner(s)[1] for s in calls.to(by_name[target]))
        print(f"    {target}: " + (", ".join(f"{k} ({v})" for k, v in c.items()) or "none"))

    print("\nPart 2. Calls to Box3DBodyFactory.TryCreateDynamic and the flags passed (frozen, authoredShapes)")
    target = by_name["Box3DBodyFactory.TryCreateDynamic"]
    elf = md.image.mem[:4] == b"\x7fELF"
    for site in calls.to(target):
        start, owner = calls.owner(site)
        if elf:
            fr, au = last_store(md.image, start, site, 0x40), last_store(md.image, start, site, 0x48)
            text = lambda v: "not found" if v is None else str(bool(v[1])).lower() if v[0] == "const" else "variable"  # noqa: E731
            print(f"  {owner}: frozen {text(fr)}, authoredShapes {text(au)}")
        else:
            print(f"  {owner}: flags not read on this build (the pattern is the Linux build's)")
    for name in ("BodyTemplateShapeBuilder.Attach", "BodyTemplateShapeBuilder.AttachSingleBox",
                 "BodyTemplateShapeBuilder.AttachCompound", "BodyTemplateShapeBuilder.AttachCylinder"):
        c = collections.Counter(calls.owner(s)[1] for s in calls.to(by_name[name]))
        print(f"  {name} is called from: " + (", ".join(f"{k} ({v})" for k, v in c.items()) or "none"))

    print("\nPart 3. What the settle methods call directly (methods with an address of their own, in code order, repeats dropped)")
    for name in ("YardSettle..ctor", "YardSettle.AddGround", "YardSettle.AddFixed", "YardSettle.AddLoose", "YardSettle.Drop",
                 "YardSettle.DropFrom", "YardSettle.Settle", "YardSettle.Wake", "YardSettle.Destroy", "YardSettle.<.ctor>b__12_0",
                 "YardSettle.<.ctor>b__12_1", "YardSettleFront.Add", "YardSettleFront.Settle", "YardSettleFront.Check",
                 "YardSettleFront.Supports", "YardShapeProxies.Land", "YardShapeProxies.SweepDown", "YardPour.Run",
                 "Box3DBodyFactory.TryCreateDynamic", "BodyTemplateShapeBuilder.AttachPrimitive",
                 "BodyTemplateShapeBuilder.AttachCylinder", "LevelScrapBuildBehaviour.TrySpawnPiece"):
        made = list(dict.fromkeys(calls.made_by(by_name[name])))
        print(f"  {name}: " + (", ".join(made) or "nothing with a name"))


if __name__ == "__main__":
    main()
