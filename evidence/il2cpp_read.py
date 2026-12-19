"""A small reader of the game's script type information, shared by the evidence scripts that name classes and fields.

Not an evidence script itself. It reads two of the game's files and writes nothing:
  - `il2cpp_data/Metadata/global-metadata.dat` in the game's data folder: the names of every class, field, method and
    parameter, and the values of constants (enum members);
  - the game's code beside it (`GameAssembly.so` on Linux, `GameAssembly.dll` on Windows): the type of each field and
    parameter, the offset of each field in memory, and the address of each method's code.

Only metadata version 31 and the two file formats above are handled (ELF and PE, x86-64); anything else stops with a
message. Nothing of the game's code is run: the code file is read as bytes.

Use:
    import il2cpp_read
    md = il2cpp_read.load(paths.game_data_dir())       # or load(data_dir, binary=path)
    t = md.find("YardSettleSettings")                  # a TypeDef, or None
    for f in t.fields: print(f.offset, f.type, f.name, f.static, f.const)
    for m in t.methods: print(hex(m.address or 0), m.signature())
"""
import struct
from pathlib import Path

import numpy as np

SANITY, VERSION = 0xFAB11BAF, 31
SECTIONS = ("stringLiteral", "stringLiteralData", "string", "events", "properties", "methods",
            "parameterDefaultValues", "fieldDefaultValues", "defaultValueData", "fieldMarshaledSizes", "parameters",
            "fields", "genericParameters", "genericParameterConstraints", "genericContainers", "nestedTypes",
            "interfaces", "vtableMethods", "interfaceOffsets", "typeDefinitions", "images", "assemblies", "fieldRefs",
            "referencedAssemblies", "attributeData", "attributeDataRange", "unresolvedCallParameterTypes",
            "unresolvedCallParameterRanges", "windowsRuntimeTypeNames", "windowsRuntimeStrings",
            "exportedTypeDefinitions")
TYPEDEF = np.dtype([("name", "<u4"), ("ns", "<u4"), ("byval", "<i4"), ("declaring", "<i4"), ("parent", "<i4"),
                    ("element", "<i4"), ("gcontainer", "<i4"), ("flags", "<u4"), ("fieldStart", "<i4"),
                    ("methodStart", "<i4"), ("eventStart", "<i4"), ("propertyStart", "<i4"), ("nestedStart", "<i4"),
                    ("interfacesStart", "<i4"), ("vtableStart", "<i4"), ("interfaceOffsetsStart", "<i4"),
                    ("methodCount", "<u2"), ("propertyCount", "<u2"), ("fieldCount", "<u2"), ("eventCount", "<u2"),
                    ("nestedCount", "<u2"), ("vtableCount", "<u2"), ("interfacesCount", "<u2"),
                    ("interfaceOffsetsCount", "<u2"), ("bitfield", "<u4"), ("token", "<u4")])
METHOD = np.dtype([("name", "<u4"), ("declaring", "<i4"), ("ret", "<i4"), ("retToken", "<u4"), ("paramStart", "<i4"),
                   ("gcontainer", "<i4"), ("token", "<u4"), ("flags", "<u2"), ("iflags", "<u2"), ("slot", "<u2"),
                   ("paramCount", "<u2")])
FIELD = np.dtype([("name", "<u4"), ("type", "<i4"), ("token", "<u4")])
PARAM = np.dtype([("name", "<u4"), ("token", "<u4"), ("type", "<i4")])
FIELDDEFAULT = np.dtype([("field", "<i4"), ("type", "<i4"), ("data", "<i4")])
IMAGE = np.dtype([("name", "<u4"), ("assembly", "<i4"), ("typeStart", "<i4"), ("typeCount", "<u4"),
                  ("exportedStart", "<i4"), ("exportedCount", "<u4"), ("entryPoint", "<i4"), ("token", "<u4"),
                  ("attrStart", "<i4"), ("attrCount", "<u4")])
GPARAM = np.dtype([("owner", "<i4"), ("name", "<u4"), ("constraintsStart", "<i2"), ("constraintsCount", "<i2"),
                   ("num", "<u2"), ("flags", "<u2")])
assert TYPEDEF.itemsize == 88 and METHOD.itemsize == 36 and IMAGE.itemsize == 40 and GPARAM.itemsize == 16
BASIC = {0x01: "void", 0x02: "bool", 0x03: "char", 0x04: "sbyte", 0x05: "byte", 0x06: "short", 0x07: "ushort",
         0x08: "int", 0x09: "uint", 0x0A: "long", 0x0B: "ulong", 0x0C: "float", 0x0D: "double", 0x0E: "string",
         0x16: "TypedReference", 0x18: "IntPtr", 0x19: "UIntPtr", 0x1C: "object"}
CONST_FMT = {0x02: "<?", 0x04: "<b", 0x05: "<B", 0x06: "<h", 0x07: "<H", 0x0A: "<q", 0x0B: "<Q", 0x0C: "<f",
             0x0D: "<d", 0x03: "<H"}


class Image:
    """The game's code file laid out by address: `mem` holds its loadable parts, a pointer p read from it is at
    mem[p - base]."""

    def __init__(self, path):
        raw = Path(path).read_bytes()
        self.path = Path(path)
        if raw[:4] == b"\x7fELF":
            self._elf(raw)
        elif raw[:2] == b"MZ":
            self._pe(raw)
        else:
            raise SystemExit(f"{self.path.name}: not an ELF or PE file (macOS is not handled by this reader)")

    def _elf(self, raw):
        if raw[4] != 2 or struct.unpack_from("<H", raw, 18)[0] != 62:
            raise SystemExit(f"{self.path.name}: only x86-64 ELF is handled")
        phoff, = struct.unpack_from("<Q", raw, 32)
        phentsize, phnum = struct.unpack_from("<HH", raw, 54)
        loads, dyn = [], None
        for i in range(phnum):
            ptype, _flags, off, vaddr, _pa, filesz, memsz, _al = struct.unpack_from("<IIQQQQQQ", raw, phoff + i * phentsize)
            if ptype == 1:
                loads.append((vaddr, off, filesz, memsz, _flags))
            elif ptype == 2:
                dyn = (off, filesz)
        self.base = 0
        mem = bytearray((max(v + m for v, _o, _f, m, _x in loads) + 7) & ~7)
        for v, o, f, _m, _x in loads:
            mem[v:v + f] = raw[o:o + f]
        self.exec_ranges = [(v, v + f) for v, _o, f, _m, x in loads if x & 1]
        self.data_ranges = [(v, v + f) for v, _o, f, _m, x in loads if not x & 1]
        tags = {}
        for at in range(dyn[0], dyn[0] + dyn[1], 16):
            tag, val = struct.unpack_from("<qQ", raw, at)
            tags[tag] = val
        if 36 in tags:                                                           # DT_RELR: packed relocations
            raise SystemExit(f"{self.path.name}: packed relocations (DT_RELR) are not handled")
        symtab = tags.get(6)
        reldt = np.dtype([("off", "<u8"), ("info", "<u8"), ("add", "<i8")])
        for start, size in ((tags.get(7), tags.get(8, 0)), (tags.get(23), tags.get(2, 0))):   # RELA, JMPREL
            if not start:
                continue
            rel = np.frombuffer(mem, dtype=reldt, count=size // 24, offset=start).copy()
            kind = rel["info"] & 0xffffffff
            relative = rel[kind == 8]                                             # R_X86_64_RELATIVE: the addend
            if len(mem) % 8 == 0 and not (relative["off"] % 8).any():
                words = np.frombuffer(mem, dtype="<i8")
                words[relative["off"] // 8] = relative["add"]
                del words
            else:
                for off, add in zip(relative["off"].tolist(), relative["add"].tolist()):
                    struct.pack_into("<q", mem, off, add)
            for k in (1, 6, 7):                                                   # 64, GLOB_DAT, JUMP_SLOT: a symbol
                for r in rel[kind == k]:
                    val, = struct.unpack_from("<Q", mem, symtab + (int(r["info"]) >> 32) * 24 + 8)
                    if val:
                        struct.pack_into("<Q", mem, int(r["off"]), (val + (int(r["add"]) if k == 1 else 0)) & (2**64 - 1))
        self.mem = bytes(mem)

    def _pe(self, raw):
        pe, = struct.unpack_from("<I", raw, 0x3c)
        if raw[pe:pe + 4] != b"PE\0\0" or struct.unpack_from("<H", raw, pe + 4)[0] != 0x8664:
            raise SystemExit(f"{self.path.name}: only x86-64 PE is handled")
        nsec, = struct.unpack_from("<H", raw, pe + 6)
        optsize, = struct.unpack_from("<H", raw, pe + 20)
        opt = pe + 24
        self.base, = struct.unpack_from("<Q", raw, opt + 24)
        size_image, = struct.unpack_from("<I", raw, opt + 56)
        mem = bytearray(size_image)
        self.exec_ranges, self.data_ranges = [], []
        for i in range(nsec):
            at = opt + optsize + i * 40
            vsize, va, rsize, rptr = struct.unpack_from("<IIII", raw, at + 8)
            chars, = struct.unpack_from("<I", raw, at + 36)
            n = min(vsize or rsize, rsize)
            mem[va:va + n] = raw[rptr:rptr + n]
            (self.exec_ranges if chars & 0x20000000 else self.data_ranges).append((self.base + va, self.base + va + n))
        self.mem = bytes(mem)

    def has(self, p, n=1):
        return self.base <= p and p - self.base + n <= len(self.mem)

    def u64(self, p):
        return struct.unpack_from("<Q", self.mem, p - self.base)[0]

    def i32(self, p):
        return struct.unpack_from("<i", self.mem, p - self.base)[0]

    def u32(self, p):
        return struct.unpack_from("<I", self.mem, p - self.base)[0]

    def f32(self, p):
        return struct.unpack_from("<f", self.mem, p - self.base)[0]

    def cstr(self, p):
        a = p - self.base
        return self.mem[a:self.mem.index(b"\0", a)].decode("utf-8", "replace")

    def bytes_at(self, p, n):
        return self.mem[p - self.base:p - self.base + n]

    def is_code(self, p):
        return any(a <= p < b for a, b in self.exec_ranges)


class Field:
    def __init__(self, name, type_name, offset, static, const, has_const, type_code):
        self.name, self.type, self.offset, self.static = name, type_name, offset, static
        self.const, self.has_const, self.type_code = const, has_const, type_code

    def __repr__(self):
        return f"Field({self.offset} {self.type} {self.name})"


class Method:
    def __init__(self, name, ret, params, static, address, token, owner):
        self.name, self.ret, self.params, self.static = name, ret, params, static
        self.address, self.token, self.owner = address, token, owner

    def signature(self):
        return f"{'static ' if self.static else ''}{self.ret} {self.name}({', '.join(f'{t} {n}' for t, n in self.params)})"


class TypeDef:
    def __init__(self, md, index):
        self.md, self.index = md, index
        r = md.typedefs[index]
        self.name, self.namespace = md.string(r["name"]), md.string(r["ns"])
        self.row = r

    @property
    def full_name(self):
        d = int(self.row["declaring"])
        if d >= 0:
            return self.md.declaring_name(self) + "." + self.name
        return (self.namespace + "." if self.namespace else "") + self.name

    @property
    def image(self):
        return self.md.image_of(self.index)

    @property
    def parent(self):
        p = int(self.row["parent"])
        return self.md.type_name(p) if p >= 0 else None

    @property
    def is_value_type(self):
        return bool(self.row["bitfield"] & 1)

    @property
    def is_enum(self):
        return bool(self.row["bitfield"] & 2)

    @property
    def nested(self):
        s, n = int(self.row["nestedStart"]), int(self.row["nestedCount"])
        return [TypeDef(self.md, int(i)) for i in self.md.nested[s:s + n]]

    @property
    def fields(self):
        md, out = self.md, []
        s, n = int(self.row["fieldStart"]), int(self.row["fieldCount"])
        offs = md.field_offsets(self.index, n)
        for k in range(n):
            f = md.fields[s + k]
            attrs, code = md.type_attrs(int(f["type"]))
            has, const = md.constant(s + k)
            out.append(Field(md.string(f["name"]), md.type_name(int(f["type"])), offs[k] if offs else None,
                             bool(attrs & 0x10), const, has, code))
        return out

    @property
    def methods(self):
        md, out = self.md, []
        s, n = int(self.row["methodStart"]), int(self.row["methodCount"])
        for k in range(s, s + n):
            m = md.methods[k]
            ps = [(md.type_name(int(p["type"])), md.string(p["name"]))
                  for p in md.params[int(m["paramStart"]):int(m["paramStart"]) + int(m["paramCount"])]]
            out.append(Method(md.string(m["name"]), md.type_name(int(m["ret"])), ps, bool(m["flags"] & 0x10),
                              md.method_address(self.index, int(m["token"])), int(m["token"]), self))
        return out

    def enum_values(self):
        """{member name: value} of an enum."""
        return {f.name: f.const for f in self.fields if f.static and f.has_const}

    def size(self):
        """Instance size in bytes as the game's code registers it (for a class: with its 16-byte object header)."""
        return self.md.instance_size(self.index)


class Metadata:
    def __init__(self, meta_path, binary_path):
        self.raw = raw = Path(meta_path).read_bytes()
        sanity, version = struct.unpack_from("<Ii", raw, 0)
        if sanity != SANITY:
            raise SystemExit(f"{meta_path}: not a global-metadata.dat file")
        if version != VERSION:
            raise SystemExit(f"{meta_path}: metadata version {version}; this reader handles version {VERSION} only")
        self.version = version
        self.sec = {n: struct.unpack_from("<II", raw, 8 + 8 * i) for i, n in enumerate(SECTIONS)}

        def table(name, dtype):
            off, size = self.sec[name]
            return np.frombuffer(raw, dtype=dtype, count=size // dtype.itemsize, offset=off)
        self.typedefs = table("typeDefinitions", TYPEDEF)
        self.methods = table("methods", METHOD)
        self.fields = table("fields", FIELD)
        self.params = table("parameters", PARAM)
        self.images = table("images", IMAGE)
        self.nested = table("nestedTypes", np.dtype("<i4"))
        self.gparams = table("genericParameters", GPARAM)
        fd = table("fieldDefaultValues", FIELDDEFAULT)
        self._default = {int(r["field"]): (int(r["type"]), int(r["data"])) for r in fd}
        self._by_name = None
        self.image = img = Image(binary_path)
        self._locate()
        del img

    # ---- global-metadata.dat
    def string(self, index):
        a = self.sec["string"][0] + int(index)
        return self.raw[a:self.raw.index(b"\0", a)].decode("utf-8", "replace")

    def image_of(self, type_index):
        for r in self.images:
            if int(r["typeStart"]) <= type_index < int(r["typeStart"]) + int(r["typeCount"]):
                return self.string(r["name"])
        return None

    def image_index_of(self, type_index):
        for i, r in enumerate(self.images):
            if int(r["typeStart"]) <= type_index < int(r["typeStart"]) + int(r["typeCount"]):
                return i
        return None

    def all_types(self):
        return (TypeDef(self, i) for i in range(len(self.typedefs)))

    def find(self, name, namespace=None):
        """The class or struct with this name (and namespace, if given); nested types by their own name."""
        if self._by_name is None:
            self._by_name = {}
            for i, r in enumerate(self.typedefs):
                self._by_name.setdefault(self.string(r["name"]), []).append(i)
        hits = [TypeDef(self, i) for i in self._by_name.get(name, [])]
        if namespace is not None:
            hits = [t for t in hits if t.namespace == namespace]
        return hits[0] if hits else None

    def find_all(self, name):
        self.find(name)
        return [TypeDef(self, i) for i in self._by_name.get(name, [])]

    def declaring_name(self, t):
        d = int(t.row["declaring"])
        return self.type_name(d) if d >= 0 else ""

    def _compressed_u32(self, at):
        b = self.raw[at]
        if b < 0x80:
            return b, at + 1
        if b & 0xC0 == 0x80:
            return ((b & 0x3F) << 8) | self.raw[at + 1], at + 2
        if b & 0xE0 == 0xC0:
            return ((b & 0x1F) << 24) | (self.raw[at + 1] << 16) | (self.raw[at + 2] << 8) | self.raw[at + 3], at + 4
        if b == 0xF0:
            return struct.unpack_from("<I", self.raw, at + 1)[0], at + 5
        if b == 0xFE:
            return 0xFFFFFFFE, at + 1
        return 0xFFFFFFFF, at + 1

    def constant(self, field_index):
        """(has a constant, its value) for a field: the members of enums and other literals."""
        if field_index not in self._default:
            return False, None
        tindex, data = self._default[field_index]
        if data < 0:
            return True, None
        at = self.sec["defaultValueData"][0] + data
        _attrs, code = self.type_attrs(tindex)
        if code == 0x09:
            return True, self._compressed_u32(at)[0]
        if code == 0x08:
            v, _ = self._compressed_u32(at)
            if v == 0xFFFFFFFF:
                return True, -2**31
            return True, (-(v >> 1) - 1) if v & 1 else v >> 1
        if code == 0x0E:
            n, at2 = self._compressed_u32(at)
            n = n if n != 0xFFFFFFFF else 0
            return True, self.raw[at2:at2 + n].decode("utf-8", "replace")
        if code in CONST_FMT:
            return True, struct.unpack_from(CONST_FMT[code], self.raw, at)[0]
        return True, None

    # ---- the code file: where the type and method tables are
    def _locate(self):
        img, n_types = self.image, len(self.typedefs)
        found = None
        for a, b in img.data_ranges:
            a8 = (a + 7) & ~7
            arr = np.frombuffer(img.mem, dtype="<u8", count=(b - a8) // 8, offset=a8 - img.base)
            hits = np.nonzero((arr[:-2] == n_types) & (arr[2:] == n_types))[0]
            for h in hits.tolist():
                at = a8 + 8 * h - 80                     # fieldOffsetsCount is the 11th word of the registration
                if at < a:
                    continue
                w = [img.u64(at + 8 * k) for k in range(16)]
                if all(img.has(w[k], 8) for k in (1, 3, 5, 7, 9, 11, 13)) and 0 < w[6] < 10**7:
                    found = w
                    break
            if found:
                break
        if not found:
            raise SystemExit(f"{img.path.name}: the type registration was not found (a game version this reader does not know?)")
        self._n_types_reg, self._types_ptr = found[6], found[7]
        self._field_offsets_ptr, self._sizes_ptr = found[11], found[13]
        self._modules = {}

    def _module(self, i):
        """(method count, address of the method address table) of the code module of image i, found through the
        module's name text; None if it has none."""
        if i in self._modules:
            return self._modules[i]
        img, mem = self.image, self.image.mem
        name = self.string(self.images[i]["name"]).encode() + b"\0"
        self._modules[i] = None
        pos = -1
        while self._modules[i] is None:
            pos = mem.find(b"\0" + name, pos + 1)
            if pos < 0:
                break
            target = struct.pack("<Q", pos + 1 + img.base)
            for a, b in img.data_ranges:
                p = a - img.base - 1
                while True:
                    p = mem.find(target, p + 1, b - img.base)
                    if p < 0:
                        break
                    if p % 8:
                        continue
                    count, ptrs = struct.unpack_from("<QQ", mem, p + 8)
                    if 0 < count < 10**6 and img.has(ptrs, 8 * count) and (img.u64(ptrs) == 0 or img.is_code(img.u64(ptrs))):
                        self._modules[i] = (count, ptrs)
                        break
                if self._modules[i]:
                    break
        return self._modules[i]

    def _type_raw(self, type_index):
        p = self.image.u64(self._types_ptr + 8 * type_index)
        data = self.image.u64(p)
        bits = self.image.u32(p + 8)
        return data, bits & 0xFFFF, (bits >> 16) & 0xFF, bool((bits >> 29) & 1), p

    def type_attrs(self, type_index):
        _d, attrs, code, _b, _p = self._type_raw(type_index)
        return attrs, code

    def _name_at(self, p):
        img = self.image
        data, bits = img.u64(p), img.u32(p + 8)
        code, byref = (bits >> 16) & 0xFF, bool((bits >> 29) & 1)
        if code in BASIC:
            s = BASIC[code]
        elif code in (0x11, 0x12):
            t = TypeDef(self, data & 0xFFFFFFFF)
            s = (self.type_name(int(t.row["declaring"])) + "." if int(t.row["declaring"]) >= 0 else "") + t.name
        elif code == 0x1D:
            s = self._name_at(data) + "[]"
        elif code == 0x0F:
            s = self._name_at(data) + "*"
        elif code == 0x14:
            s = self._name_at(img.u64(data)) + "[" + "," * (img.bytes_at(data + 8, 1)[0] - 1) + "]"
        elif code == 0x15:
            inst = img.u64(data + 8)
            argc, argv = img.u32(inst), img.u64(inst + 8)
            s = self._name_at(img.u64(data)).split("`")[0] + "<" + ", ".join(self._name_at(img.u64(argv + 8 * k)) for k in range(argc)) + ">"
        elif code in (0x13, 0x1E):
            s = self.string(self.gparams[data & 0xFFFFFFFF]["name"])
        else:
            s = f"type{code:#x}"
        return s + ("&" if byref else "")

    def _name_of_def(self, typedef_index):
        return self.type_name(int(self.typedefs[typedef_index]["byval"]))

    def type_name(self, type_index):
        """C#-like name of the type with this index in the game's type table."""
        return self._name_at(self.image.u64(self._types_ptr + 8 * type_index))

    def field_offsets(self, typedef_index, n):
        p = self.image.u64(self._field_offsets_ptr + 8 * typedef_index)
        if not p or not n:
            return None
        return [self.image.i32(p + 4 * k) for k in range(n)]

    def instance_size(self, typedef_index):
        p = self.image.u64(self._sizes_ptr + 8 * typedef_index)
        return self.image.u32(p) if p else None

    def method_address(self, typedef_index, token):
        """Address of the method's code in the code file (as the file states addresses), or None (abstract, generic)."""
        ii = self.image_index_of(typedef_index)
        mod = self._module(ii) if ii is not None else None
        rid = token & 0xFFFFFF
        if not mod or not 0 < rid <= mod[0]:
            return None
        return self.image.u64(mod[1] + 8 * (rid - 1)) or None

    def methods_by_address(self, image_name="Assembly-CSharp.dll"):
        """Sorted [(address, 'Class.Method')] of every method of one assembly that has code: to name a call target and
        to know where a method's code ends (at the next method's start)."""
        out = []
        for i, r in enumerate(self.images):
            if self.string(r["name"]) != image_name:
                continue
            for ti in range(int(r["typeStart"]), int(r["typeStart"]) + int(r["typeCount"])):
                t = TypeDef(self, ti)
                tn = self._name_of_def(ti)
                s, n = int(t.row["methodStart"]), int(t.row["methodCount"])
                for k in range(s, s + n):
                    a = self.method_address(ti, int(self.methods[k]["token"]))
                    if a:
                        out.append((a, tn + "." + self.string(self.methods[k]["name"])))
        return sorted(out)


class Calls:
    """Every direct call and direct jump (the x86-64 forms E8 and E9 with a 32-bit distance) in the code file, by
    target address. A byte scan, not a disassembly: a chance byte pattern that happens to point exactly at a method's
    first byte would be counted, which for a given target is very unlikely. Calls through a table (interface and
    virtual calls, delegates) and methods the compiler copied into their caller are not seen at all."""

    def __init__(self, md, image_names=None):
        self.md, img = md, md.image
        sites, targets = [], []
        for a, b in img.exec_ranges:
            buf = np.frombuffer(img.mem, dtype=np.uint8, count=b - a, offset=a - img.base)
            pos = np.nonzero((buf[:-5] == 0xE8) | (buf[:-5] == 0xE9))[0]
            rel = (buf[pos + 1].astype(np.int64) | (buf[pos + 2].astype(np.int64) << 8)
                   | (buf[pos + 3].astype(np.int64) << 16) | (buf[pos + 4].astype(np.int8).astype(np.int64) << 24))
            sites.append(a + pos)
            targets.append(a + pos + 5 + rel)
        sites, targets = np.concatenate(sites), np.concatenate(targets)
        order = np.argsort(targets, kind="stable")
        self.sites, self.targets = sites[order], targets[order]
        table = []
        for r in md.images:
            name = md.string(r["name"])
            if image_names is None or name in image_names:
                table += md.methods_by_address(name)
        table.sort()
        self.starts = [a for a, _n in table]
        self.names = [n for _a, n in table]
        self.sharing = {}
        for a, n in table:
            self.sharing.setdefault(a, []).append(n)

    def to(self, address):
        """Addresses of the calls and jumps to this address."""
        i, j = np.searchsorted(self.targets, address), np.searchsorted(self.targets, address, side="right")
        return sorted(self.sites[i:j].tolist())

    def made_by(self, start):
        """Names of the methods the method starting at `start` calls or jumps to directly, in code order (targets
        that are no method's start, such as the runtime's helpers and jumps inside the method, are left out)."""
        import bisect
        if not hasattr(self, "_by_site"):
            order = np.argsort(self.sites, kind="stable")
            self._by_site = (self.sites[order], self.targets[order])
        i = bisect.bisect_right(self.starts, start)
        end = self.starts[i] if i < len(self.starts) else start + 4096
        a, b = np.searchsorted(self._by_site[0], start), np.searchsorted(self._by_site[0], end)
        out = []
        for t in self._by_site[1][a:b].tolist():
            if t in self.sharing and not start < t < end:
                out.append(self.sharing[t][0] if len(self.sharing[t]) == 1 else None)
        return [n for n in out if n]

    def owner(self, address):
        """(start address, name) of the method whose code holds this address: the last method starting at or before
        it. Where several methods share one start address (the compiler merged identical code) all names are given."""
        import bisect
        i = bisect.bisect_right(self.starts, address) - 1
        if i < 0:
            return None, "?"
        a = self.starts[i]
        return a, " = ".join(self.sharing[a][:3]) + (" ..." if len(self.sharing[a]) > 3 else "")


def load(data_dir, binary=None):
    """Metadata for a game data folder (its code file is found beside it, or given)."""
    data_dir = Path(data_dir)
    if binary is None:
        import paths
        binary = paths.game_binary(data_dir)
        if binary is None:
            raise SystemExit(f"the game's code (GameAssembly) was not found beside {data_dir}")
    return Metadata(data_dir / "il2cpp_data" / "Metadata" / "global-metadata.dat", binary)
