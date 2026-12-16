"""The Box3D physics library the game ships: where it lies, its size and SHA-256, the functions it exports, and the
version and precision it reports.

Backs: F-186.
Read only. Loads each library this system can load (an ELF library on Linux, a PE one on Windows, a Mach-O one on a
Mac, for this system's processor) into this process and calls two of its functions through ctypes, b3GetVersion and
b3IsDoublePrecision. That runs the library's own start-up code; nothing is written.

Run (from the repository root):
  .venv/bin/python -I evidence/box3d_library.py [<game folder> ...]
A game folder is the SCRAPSCRAP folder Steam installed the game in, or the scrapscrap_Data folder inside it. With no
argument the game the editor is configured with is looked at (`paths.game_data_dir()`). Pass the folders of two
builds (Linux and Windows, say) to compare their libraries.

Prints, per game folder, every file in its plugin folders whose name holds "box3d": the kind of library and its
processor, its size in bytes and SHA-256, the number of functions it exports whose names start with b3 (read from
the file's own export table, so on any system; not for Mach-O), and, for a library this system can load, the version
b3GetVersion gives and what b3IsDoublePrecision answers. Then the library the editor's physics takes on this system
(`tools/box3d.py` find), when that file is there. Last, when more than one library was listed, the export names in
which they differ.
"""
import ctypes
import hashlib
import platform
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "editor"), str(REPO / "tools")]
import paths  # noqa: E402

try:
    import box3d  # noqa: E402  (the editor's own lookup; this script measures without it)
except ImportError:
    box3d = None

ELF_CPU = {0x3E: "x86-64", 0xB7: "ARM64", 0x03: "x86"}
PE_CPU = {0x8664: "x86-64", 0xAA64: "ARM64", 0x14C: "x86"}
MACHO_CPU = {0x01000007: "x86-64", 0x0100000C: "ARM64"}
THIS_KIND = {"linux": "ELF", "win32": "PE", "darwin": "Mach-O"}.get(
    "linux" if sys.platform.startswith("linux") else sys.platform)
THIS_CPU = {"x86_64": "x86-64", "amd64": "x86-64", "aarch64": "ARM64", "arm64": "ARM64"}.get(platform.machine().lower())


class Version(ctypes.Structure):                         # b3Version: three C ints
    _fields_ = [("major", ctypes.c_int), ("minor", ctypes.c_int), ("revision", ctypes.c_int)]


def data_dir(folder):
    """The game's data folder for a folder given: SCRAPSCRAP (or scrapscrap.app on a Mac) or the data folder itself."""
    f = Path(folder)
    for sub in (("scrapscrap_Data",), ("scrapscrap.app", "Contents", "Resources", "Data"),
                ("Contents", "Resources", "Data")):
        if f.joinpath(*sub).is_dir():
            return f.joinpath(*sub)
    return f


def plugin_dirs(data):
    """The folders the game's native libraries are in: Plugins in the data folder, and on a Mac the app's PlugIns."""
    out = [data / "Plugins"]
    if (data.name, data.parent.name, data.parent.parent.name) == ("Data", "Resources", "Contents"):
        out.append(data.parent.parent / "PlugIns")
    return [d for d in out if d.is_dir()]


def kind(b):
    """(kind of library, processor) by the file's header: ELF, PE or Mach-O; (None, None) for anything else."""
    if b[:4] == b"\x7fELF" and len(b) > 20:
        return "ELF", ELF_CPU.get(struct.unpack_from("<H" if b[5] == 1 else ">H", b, 18)[0], "other")
    if b[:2] == b"MZ" and len(b) >= 0x40:
        pe = struct.unpack_from("<I", b, 0x3C)[0]
        if b[pe:pe + 4] == b"PE\0\0":
            return "PE", PE_CPU.get(struct.unpack_from("<H", b, pe + 4)[0], "other")
    if b[:4] == b"\xcf\xfa\xed\xfe":
        return "Mach-O", MACHO_CPU.get(struct.unpack_from("<I", b, 4)[0], "other")
    if b[:4] == b"\xca\xfe\xba\xbe":
        return "Mach-O", "universal"
    return None, None


def elf_exports(b):
    """The functions an ELF library exports (defined global or weak functions of its dynamic symbol table), or None for
    a layout this reader does not take (it reads 64-bit little-endian files with section headers)."""
    if b[4] != 2 or b[5] != 1:
        return None
    shoff = struct.unpack_from("<Q", b, 0x28)[0]
    shentsize, shnum = struct.unpack_from("<HH", b, 0x3A)
    secs = [struct.unpack_from("<IIQQQQIIQQ", b, shoff + i * shentsize) for i in range(shnum)] if shoff else []
    for _, typ, _, _, off, size, link, _, _, entsize in secs:
        if typ != 11:                                    # SHT_DYNSYM
            continue
        strs, names = secs[link][4], set()
        for k in range(size // (entsize or 24)):
            st_name, st_info, st_other, st_shndx = struct.unpack_from("<IBBH", b, off + k * (entsize or 24))
            if st_shndx and st_info & 0xF == 2 and st_info >> 4 in (1, 2) and st_other & 3 in (0, 3):
                names.add(b[strs + st_name:b.index(b"\0", strs + st_name)].decode("ascii", "replace"))
        return names
    return None


def pe_exports(b):
    """The functions a PE (Windows) library exports by name: names whose address is code, not a forwarder or data."""
    coff = struct.unpack_from("<I", b, 0x3C)[0] + 4
    nsec, optsize = struct.unpack_from("<H", b, coff + 2)[0], struct.unpack_from("<H", b, coff + 16)[0]
    opt = coff + 20
    exp_rva, exp_size = struct.unpack_from("<II", b, opt + (112 if struct.unpack_from("<H", b, opt)[0] == 0x20B else 96))
    secs = []
    for i in range(nsec):
        vsize, va, rawsize, raw = struct.unpack_from("<IIII", b, opt + optsize + 40 * i + 8)
        secs.append((va, max(vsize, rawsize), raw, struct.unpack_from("<I", b, opt + optsize + 40 * i + 36)[0]))

    def at(rva):                                         # file offset of an address
        return next(raw + rva - va for va, size, raw, _ in secs if va <= rva < va + size)

    def code(rva):
        return any(va <= rva < va + size and chars & 0x20000000 for va, size, _, chars in secs)   # executable section
    if not exp_rva:
        return set()
    nfun, nnames, afun, anames, aords = struct.unpack_from("<IIIII", b, at(exp_rva) + 20)
    funcs = struct.unpack_from(f"<{nfun}I", b, at(afun)) if nfun else ()
    names = set()
    for i in range(nnames):
        f = funcs[struct.unpack_from("<H", b, at(aords) + 2 * i)[0]]
        if exp_rva <= f < exp_rva + exp_size or not code(f):
            continue
        p = at(struct.unpack_from("<I", b, at(anames) + 4 * i)[0])
        names.add(b[p:b.index(b"\0", p)].decode("ascii", "replace"))
    return names


def ask(path):
    """What the library at path reports through ctypes: (version, precision) as text."""
    lib = ctypes.CDLL(str(path))
    get = getattr(lib, "b3GetVersion", None)
    if get is None:
        version = "no b3GetVersion"
    else:
        get.restype, get.argtypes = Version, []
        v = get()
        version = f"{v.major}.{v.minor}.{v.revision}"
    dp = getattr(lib, "b3IsDoublePrecision", None)
    if dp is None:
        return version, "no b3IsDoublePrecision"
    dp.restype, dp.argtypes = ctypes.c_bool, []
    return version, "true (double precision)" if dp() else "false (single precision)"


def rel(p, data):
    return p.relative_to(data).as_posix() if p.is_relative_to(data) else str(p)


print(f"this system: {platform.system()} {platform.machine()} (loads {THIS_KIND or 'no kind this script knows'} "
      f"libraries for {THIS_CPU or platform.machine()})")
listed = []                                              # (label, exported b3 names) of every library listed
for n, folder in enumerate([Path(a) for a in sys.argv[1:]] or [paths.game_data_dir()], 1):
    data = data_dir(folder)
    print(f"\n[{n}] {data}")
    if not data.is_dir():
        print("  no such folder")
        continue
    libs = sorted(p for d in plugin_dirs(data) for p in d.rglob("*") if p.is_file() and "box3d" in p.name.lower())
    if not libs:
        print("  no file named like box3d in its plugin folders")
    for p in libs:
        b = p.read_bytes()
        k, cpu = kind(b)
        print(f"  {rel(p, data)}: {k or 'not a library'}{f' {cpu}' if cpu else ''}, {len(b):,} B, "
              f"SHA-256 {hashlib.sha256(b).hexdigest()}")
        if k is None:
            continue
        try:
            names = elf_exports(b) if k == "ELF" else pe_exports(b) if k == "PE" else None
        except (struct.error, ValueError, IndexError, StopIteration) as e:
            names, why = None, f"its export table could not be read ({type(e).__name__})"
        else:
            why = "not counted for this kind of library"
        if names is None:
            print(f"    exports: {why}")
        else:
            b3 = {x for x in names if x.startswith("b3")}
            print(f"    exports {len(b3)} functions named b3... ({sum(x.startswith('b3u_') for x in b3)} of them "
                  f"b3u_...) and {len(names) - len(b3)} others")
            listed.append((f"[{n}] {rel(p, data)}", b3))
        if k != THIS_KIND or cpu not in (THIS_CPU, "universal"):
            print(f"    not loaded: this system loads {THIS_KIND} libraries for {THIS_CPU}")
            continue
        try:
            version, precision = ask(p)
        except OSError as e:
            print(f"    would not load: {str(e).splitlines()[0] if str(e) else type(e).__name__}")
            continue
        print(f"    loaded: b3GetVersion {version}, b3IsDoublePrecision {precision}")
    if box3d is not None:
        p = box3d.find(data)
        print(f"  the editor's physics takes on this system: {rel(p, data) if p else 'none'} (tools/box3d.py find)")
if len(listed) > 1:
    first, ref = listed[0]
    print(f"\nexported b3 names against {first}:")
    for label, names in listed[1:]:
        if names == ref:
            print(f"  {label}: the same {len(names)} names")
        else:
            print(f"  {label}: only there {sorted(names - ref)[:10]}, only in {first} {sorted(ref - names)[:10]}")
