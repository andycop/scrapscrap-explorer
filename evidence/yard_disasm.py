"""Print an annotated disassembly of methods of the game's code, for reading what a method does.

Backs: the parts of the proposed rows F-new-11 to F-new-14 in evidence/yard_settle_proposed_rows.md that are about the
order and conditions inside a method (when a piece is frozen, where a drop starts, how a piece is laid, which shape
branch is taken). Those were read by a person from this listing; the listing is what can be rerun, the reading is not
automatic.
Read only. Reads `global-metadata.dat` and the game's code file (GameAssembly) from the game folder the editor's
settings name (`paths.game_data_dir()`). Nothing is written and nothing of the game is run: the code is decoded as
data.

Needs the Capstone disassembler, which is not one of the editor's requirements. Install it into a virtual environment
of your own (`pip install capstone numpy`) and run this script with that environment's Python:
  <venv>/bin/python -I evidence/yard_disasm.py YardSettleFront.Check YardSettle.Drop [...]
A name is Class.Method as evidence/yard_callers.py prints them (nested classes as Outer.Inner.Method).

Each line is one instruction. Added after ";":
  -> Name       the method a call or jump goes to
  [addr] f32=   for an instruction that reads a constant from the code file: the address and the value read as a
                float (and as four floats where 16 bytes are read)
Field offsets in the listing are the ones evidence/yard_classes.py prints (an object's fields from +0x10).
"""
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor"), str(Path(__file__).resolve().parent)]
import paths  # noqa: E402
import il2cpp_read  # noqa: E402

try:
    import capstone
except ImportError:
    raise SystemExit("this script needs the Capstone disassembler: pip install capstone (in a virtual environment of your own)")


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    md = il2cpp_read.load(paths.game_data_dir())
    img = md.image
    calls = il2cpp_read.Calls(md)
    by_name = {n: a for a, names in calls.sharing.items() for n in names}
    cs = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    cs.detail = True
    import bisect
    for name in sys.argv[1:]:
        if name not in by_name:
            print(f"== {name}: no method of that name with code")
            continue
        a = by_name[name]
        i = bisect.bisect_right(calls.starts, a)
        end = calls.starts[i] if i < len(calls.starts) else a + 4096
        print(f"== {name} at {a:#x} ({end - a} bytes)")
        for ins in cs.disasm(img.bytes_at(a, end - a), a):
            note = ""
            if ins.mnemonic in ("call", "jmp") and ins.op_str.startswith("0x"):
                t = int(ins.op_str, 16)
                if t in calls.sharing:
                    note = " ; -> " + " = ".join(calls.sharing[t][:2])
            for op in ins.operands:
                if op.type == capstone.x86.X86_OP_MEM and op.mem.base == capstone.x86.X86_REG_RIP:
                    t = ins.address + ins.size + op.mem.disp
                    if img.has(t, 16):
                        note += f" ; [{t:#x}] f32={img.f32(t):.6g}"
                        if "xmmword" in ins.op_str:
                            note += " f4=" + str(tuple(round(v, 6) for v in struct.unpack("<4f", img.bytes_at(t, 16))))
            print(f"{ins.address:#x}: {ins.mnemonic} {ins.op_str}{note}")


if __name__ == "__main__":
    main()
