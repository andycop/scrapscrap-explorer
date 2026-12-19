"""The start values of the game's scrap settle and pour settings, read from the constructors in the game's code.

Backs: the proposed rows F-new-2 (`YardSettleSettings` start values), F-new-3 (`YardPour.Settings` start values) and
the "no stored settings" part of F-new-5 in evidence/yard_settle_proposed_rows.md.
Read only. Reads `global-metadata.dat` and the game's code file (GameAssembly) from the game folder the editor's
settings name (`paths.game_data_dir()`), or from the game data folder given as the one argument. Nothing is written
and nothing of the game is run: the constructor's bytes are read as data.

Run (from the repository root, about 5 seconds):
  .venv/bin/python -I evidence/yard_settings.py [game data folder]

Method. A C# field's start value (`float StepSeconds = 1f / 60f;`) is not in the metadata: the compiler turns it into
instructions in the class's constructor that store a constant at the field's offset. This script finds the
constructor's address through the metadata, then follows its few instructions with a decoder that knows only the forms
these two constructors use on the Linux and the Windows build: a 32-bit constant stored to memory, a 64-bit constant
stored to memory (two neighbouring 4-byte fields at once), 16 bytes copied from the code file's constants (four
neighbouring floats at once), a register stored to memory (a value worked out at run time), and the handful of
register moves, tests and one call around them. Any other instruction stops the script with a message, so a game
update that changes the code's shape cannot produce silently wrong values. Each stored value is then matched to the
field at that offset (offsets from the game's type information) and shown in the field's type.

How sure: the constants and offsets are read exactly. That they are the fields' start values rests on the code being
the class's parameterless constructor (it is, by the metadata) and on the two builds agreeing: run it on both.
`Workers` is not a constant: the constructor stores a register there after one call (the script prints the call's
target name; it is the engine's processor count) with 1 subtracted and a floor of 1.

Also prints whether any class of the game has a field of type YardSettleSettings, YardPour or YardPour.Settings (a
field of a scene object or asset would be where tuned values could be stored in the game's files).
"""
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor"), str(Path(__file__).resolve().parent)]
import paths  # noqa: E402
import il2cpp_read  # noqa: E402

BASE = {0x41: "rcx", 0x43: "rbx", 0x47: "rdi"}          # [reg + 8-bit offset] forms of the object pointer
SKIP = [bytes.fromhex(h) for h in (
    "53", "4053", "5b", "4889fb", "488bd9", "4889df", "488bcb", "31ff", "33c9", "31f6", "33d2", "83c0ff", "85c0",
    "0f4fc8", "0f4dc2", "8d50ff", "3bd0")]               # push/pop rbx, register moves, xor, add -1, test, cmov, lea, cmp
SKIP_N = {bytes.fromhex("4883ec"): 4, bytes.fromhex("4883c4"): 4, b"\xb9": 5, b"\xb8": 5}   # sub/add rsp, mov ecx/eax imm32


def constructor_stores(img, address, limit=200):
    """{offset: ("const", 4 bytes) | ("runtime", None)} and the list of call targets, from the constructor's code."""
    out, calls, rax, xmm0, p = {}, [], None, None, address
    while p < address + limit:
        b = img.bytes_at(p, 12)
        if b[0] == 0xC7 and b[1] in BASE:                                  # mov dword [reg+off], imm32
            out[b[2]] = ("const", b[3:7]); p += 7
        elif b[:2] == b"\x48\xb8":                                         # movabs rax, imm64
            rax = b[2:10]; p += 10
        elif b[:2] == b"\x48\x89" and b[2] in BASE and rax is not None:    # mov qword [reg+off], rax
            out[b[3]], out[b[3] + 4] = ("const", rax[:4]), ("const", rax[4:]); p += 4
        elif b[:3] == b"\x0f\x28\x05":                                     # movaps xmm0, [rip+rel]
            xmm0 = img.bytes_at(p + 7 + struct.unpack_from("<i", b, 3)[0], 16); p += 7
        elif b[:2] == b"\x0f\x11" and b[2] in BASE and xmm0 is not None:   # movups [reg+off], xmm0
            for k in range(4):
                out[b[3] + 4 * k] = ("const", xmm0[4 * k:4 * k + 4])
            p += 4
        elif b[0] == 0x89 and b[1] & 0xC0 == 0x40 and b[1] & 7 in (1, 3, 7):   # mov [reg+off], a 32-bit register
            out[b[2]] = ("runtime", None); p += 3
        elif b[0] == 0xE8:                                                 # call
            calls.append(p + 5 + struct.unpack_from("<i", b, 1)[0]); p += 5
        elif b[0] in (0xE9, 0xC3):                                         # jmp (to the base constructor) or ret: the end
            return out, calls
        else:
            n = next((len(s) for s in SKIP if b.startswith(s)), None) or next((n for s, n in SKIP_N.items() if b.startswith(s)), None)
            if n is None:
                raise SystemExit(f"constructor at {address:#x}: an instruction this script does not know at {p:#x} "
                                 f"({b[:8].hex()}); the code's shape changed, read it with a disassembler")
            p += n
    raise SystemExit(f"constructor at {address:#x}: no end found in {limit} bytes")


def show(md, calls_names, t):
    ctor = next(m for m in t.methods if m.name == ".ctor" and not m.params)
    stores, calls = constructor_stores(md.image, ctor.address)
    print(f"\n{t.full_name}: constructor at {ctor.address:#x} in {md.image.path.name}")
    for f in t.fields:
        if f.static:
            continue
        kind, raw = stores.get(f.offset, (None, None))
        if kind == "const":
            v = struct.unpack("<f" if f.type == "float" else "<i", raw)[0]
            text = (f"{v:.9g}" if f.type == "float" else str(v)) + f"   (bytes {raw.hex()})"
        elif kind == "runtime":
            text = "worked out at run time (not a constant)"
        else:
            text = "not set by the constructor (stays zero / null)"
        print(f"  +{f.offset:#x} {f.type:18s} {f.name:14s} {text}")
    for c in calls:
        print(f"  calls {c:#x}: {calls_names(c)}")


def main():
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else paths.game_data_dir()
    md = il2cpp_read.load(data_dir)
    engine = dict(md.methods_by_address("UnityEngine.CoreModule.dll"))
    show(md, lambda a: engine.get(a, "not a method of UnityEngine.CoreModule"), md.find("YardSettleSettings", "BAP.SCRAP"))
    pour = md.find("YardPour", "BAP.SCRAP")
    show(md, lambda a: engine.get(a, "?"), next(n for n in pour.nested if n.name == "Settings"))
    print("\nfields of these types in any class of the game (where stored, tuned values could live):")
    wanted, hits = ("YardSettleSettings", "YardPour", "YardPour.Settings", "YardSettle", "IYardSettle"), 0
    for t in md.all_types():
        if not (t.image or "").startswith(("BAP", "Assembly-CSharp")):
            continue
        for f in t.fields:
            if f.type.rstrip("[]") in wanted and not f.static:
                inside = t.full_name.split(".")[-1].startswith("Yard") or "Yard" in t.full_name
                print(f"  {t.full_name}.{f.name}: {f.type}" + ("  (inside the Yard classes themselves)" if inside else ""))
                hits += not inside
    print(f"  outside the Yard classes: {hits}")


if __name__ == "__main__":
    main()
