# SPDX-License-Identifier: GPL-3.0-or-later
"""The indexed way a build reads and writes sharedassets2.assets (the large original file). On by default; turned off
by "indexed_build_off": true in config.json, SCRAPEDIT_INDEXED_BUILD=0, or tools/build_level.py build(indexed=False)
(see enabled). If an indexed build raises or its comparison finds a problem, build() builds again without it.

Without it a build holds the whole file as a bytearray, may assemble a second whole copy when the baked world grows,
and reads the written file back whole (twice) for its checks. With it:

  reading   the original is mapped copy-on-write (open_copy): the build reads and patches it at the same absolute
            offsets as before, but only the pages it touches are read, and only the pages it changes take memory.
  index     what the build looks up in the file is kept in a small JSON file per original file (make, load_or_make):
            the header fields, where the object table is and how big its entries are, the named objects the build
            uses (BakedWorld_ScrapCanyon_250k_Safes, TerrainHeightmap), the byte ranges of the core terrain's
            heights and level-of-detail tables, and a hash of the file's metadata. It is keyed by the file's SHA-256
            in the backup's SHA256SUMS, made the slow way the first time that fingerprint is seen, and checked
            against the file on every use (size, metadata hash, every named object's place and size).
  writing   write_file streams the mapped file to disk in chunks (where the system cannot let go of mapped pages,
            the ranges the build does not change are read from the original file instead, see RELEASES). A baked world that grows is not assembled as a new
            whole file: Grown describes it (the original up to the object, the new object, zero padding, the rest of
            the original shifted, and the object table and header fields to rewrite), and write_file streams that.
  checking  verify compares the written file with the original in chunks: the metadata must equal the original with
            exactly the expected object-table and header changes, and every data byte outside the regions the build
            may change (the baked world's slot, the terrain heights and tables, the height map grid) must equal the
            original at its own or its shifted offset. The changed objects are then parsed on their own by the caller.

Same output bytes as the bytearray path is the requirement (editor/tests/test_gamefile_index.py, and the comparison
builds described there).
"""
import hashlib
import json
import mmap
import os
import struct
import sys
from pathlib import Path

FORMAT = 1                                   # of the index file; a different number is made again
NAMES = ("BakedWorld_ScrapCanyon_250k_Safes", "TerrainHeightmap")
ENTRY = 24                                   # object table entry, format 22 and later: path_id i64, start i64, size u32, type i32
CHUNK = 8 << 20
ASSETS = "sharedassets2.assets"


def enabled(indexed=None):
    """Whether a build uses the indexed path: the argument if given, else SCRAPEDIT_INDEXED_BUILD (1 or 0), else on
    unless config.json holds "indexed_build_off": true. The key "indexed_build" (1.4.1) is ignored: that release
    wrote it as false into every config.json it made, so it does not record a choice."""
    if indexed is not None:
        return bool(indexed)
    env = os.environ.get("SCRAPEDIT_INDEXED_BUILD")
    if env in ("0", "1"):
        return env == "1"
    try:
        import paths
        return paths.config().get("indexed_build_off") is not True
    except Exception:                            # noqa: BLE001 (settings unreadable: the default)
        return True


def sums_entry(src, name=ASSETS):
    """The SHA-256 SHA256SUMS in folder src records for name, or None."""
    try:
        text = (Path(src) / "SHA256SUMS").read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name and len(parts[0]) == 64:
            return parts[0].lower()
    return None


def open_copy(path):
    """The file mapped copy-on-write: reads come from the file as pages are touched, writes stay in this process."""
    with open(path, "rb") as f:
        return mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_COPY)


def scan_named(buf, sf, name):
    """The one MonoBehaviour whose m_Name is name, by looking at every MonoBehaviour (the slow way); None if not
    exactly one (the bytes after the 28-byte MonoBehaviour header are the name's length and text)."""
    key = struct.pack("<i", len(name)) + name.encode()
    hits = [o for o in sf.objects.values() if o.type.name == "MonoBehaviour"
            and bytes(buf[o.byte_start + 28:o.byte_start + 32 + len(name)]) == key]
    return hits[0] if len(hits) == 1 else None


def _metadata_sha(buf, sf):
    return hashlib.sha256(bytes(buf[:sf.header.data_offset])).hexdigest()


def _table_at(buf, sf):
    """Offset of the first object table entry, checked entry by entry against sf."""
    import unplace
    table = unplace.object_table(buf, sf)
    first = min(table.values())
    ids = list(sf.objects.keys())
    if table[ids[0]] != first or any(table[p] != first + ENTRY * n for n, p in enumerate(ids)):
        raise ValueError("object table entries are not in object order")
    return first


def make(buf, sf, tile, sha=None):
    """The index of the file buf (its bytes or mapping), parsed by UnityPy as sf, with tile the core terrain tile read
    from it (ss.Tile). sha: the file's fingerprint, or None (the index is then not saved)."""
    h = sf.header
    if h.version < 22:
        raise ValueError(f"serialized file format {h.version} is not supported (22 or later)")
    if struct.unpack_from(">IQQ", buf, 20) != (h.metadata_size, len(buf), h.data_offset):
        raise ValueError("file header not as expected")
    named = {}
    for n in NAMES:
        o = scan_named(buf, sf, n)
        named[n] = None if o is None else [int(o.path_id), int(o.byte_start), int(o.byte_size)]
    t = tile
    mm_at, mm_n = t._locate_floats(t.td.m_Heightmap.m_MinMaxPatchHeights)
    err_at, err_n = t._locate_floats(t.td.m_Heightmap.m_PrecomputedError)
    terrain = dict(path_id=int(t.obj.path_id), start=int(t.obj.byte_start), size=int(t.obj.byte_size),
                   heights=[int(t.heights_at), int(t.res * t.res)], minmax=[int(mm_at), int(mm_n)],
                   error=[int(err_at), int(err_n)])
    return dict(format=FORMAT, file=ASSETS, sha256=sha, size=len(buf), version=int(h.version),
                metadata_size=int(h.metadata_size), data_offset=int(h.data_offset), objects=len(sf.objects),
                table_at=_table_at(buf, sf), entry=ENTRY, metadata_sha256=_metadata_sha(buf, sf), named=named,
                terrain=terrain)


def problems(ix, buf, sf, sha=None):
    """Why the index ix does not describe the file buf (parsed as sf), as a list; empty when it does."""
    h, out = sf.header, []
    if ix.get("format") != FORMAT:
        out.append("index format")
    if sha is not None and ix.get("sha256") != sha:
        out.append("fingerprint")
    if ix.get("size") != len(buf) or ix.get("objects") != len(sf.objects) or ix.get("data_offset") != h.data_offset \
            or ix.get("metadata_size") != h.metadata_size or ix.get("version") != h.version:
        out.append("size, object count or header")
        return out
    if ix.get("metadata_sha256") != _metadata_sha(buf, sf):
        out.append("metadata hash")
    for n, e in (ix.get("named") or {}).items():
        if e is not None:
            o = sf.objects.get(e[0])
            if o is None or (int(o.byte_start), int(o.byte_size)) != (e[1], e[2]):
                out.append(f"object {n}")
    t = ix.get("terrain") or {}
    o = sf.objects.get(t.get("path_id"))
    if o is None or (int(o.byte_start), int(o.byte_size)) != (t.get("start"), t.get("size")):
        out.append("terrain object")
    else:
        for k in ("heights", "minmax", "error"):
            at, n = t[k]
            if not o.byte_start + 4 <= at <= o.byte_start + o.byte_size or struct.unpack_from("<i", buf, at - 4)[0] != n:
                out.append(f"terrain {k}")
    return out


def index_file(index_dir, sha):
    return Path(index_dir) / f"gamefile-index-{sha[:16]}.json"


def load_or_make(game, src, index_dir=None, log=None):
    """The checked index of the original sharedassets2 of game (ss.Game, indexed): read from index_dir when one for
    its fingerprint is there and still describes the file, else made (and saved when the fingerprint and index_dir
    are known). Returns (index, how): how is "read", "made" or "made, not saved"."""
    buf, sf = game.raw[ASSETS], game.files[ASSETS]
    sha = sums_entry(src)
    f = index_file(index_dir, sha) if (index_dir and sha) else None
    if f is not None and f.is_file():
        try:
            ix = json.loads(f.read_text(encoding="utf-8"))
            if not problems(ix, buf, sf, sha):
                return ix, "read"
        except (OSError, ValueError, TypeError, KeyError, struct.error):
            pass
    ix = make(buf, sf, game.core(), sha)
    bad = problems(ix, buf, sf, sha)
    if bad:
        raise ValueError(f"the index of {ASSETS} does not check against the file it was made from: {', '.join(bad)}")
    if f is None:
        return ix, "made, not saved"
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(ix, indent=1), encoding="utf-8")
        os.replace(tmp, f)
    except OSError as e:
        if log:
            log(f"the game file index could not be saved ({e}); it is made again next time")
        return ix, "made, not saved"
    return ix, "made"


def windows(ix, heightmap=True):
    """Byte ranges [lo, hi) of the original's data the build may change in place, besides the baked world: the core
    terrain's heights and level-of-detail tables, and the TerrainHeightmap's min/max and grid."""
    t, out = ix["terrain"], []
    out.append((t["heights"][0], t["heights"][0] + 2 * t["heights"][1]))
    out.append((t["minmax"][0], t["minmax"][0] + 4 * t["minmax"][1]))
    out.append((t["error"][0], t["error"][0] + 4 * t["error"][1]))
    hm = ix["named"].get("TerrainHeightmap") if heightmap else None
    if hm is not None:
        out.append((hm[1] + 68, hm[1] + 76))        # min and max (the build's terrain write)
        out.append((hm[1] + 80, hm[1] + hm[2]))     # the grid, to the end of the object
    return sorted(out)


class Grown:
    """A file whose object obj grew: the original raw up to the object, new, zero padding to new_end, then the
    original from slot_end on; patches [(offset, struct format, value)] all in the metadata (object table and
    header). The same bytes as unplace.store_object assembles in memory, never held whole."""

    def __init__(self, raw, data_offset, start, new, new_end, slot_end, patches):
        if any(at + struct.calcsize(fmt) > data_offset for at, fmt, _ in patches):
            raise ValueError("a table or header change lies outside the metadata")
        self.raw, self.data_offset, self.start, self.new = raw, data_offset, start, bytes(new)
        self.new_end, self.slot_end, self.patches = new_end, slot_end, patches
        self.delta = new_end - slot_end

    def __len__(self):
        return len(self.raw) + self.delta

    def metadata(self):
        m = bytearray(self.raw[:self.data_offset])
        for at, fmt, v in self.patches:
            struct.pack_into(fmt, m, at, v)
        return bytes(m)


def _drop(buf, lo, hi, keep):
    """Let the process forget pages [lo, hi) of a copy-on-write mapping that lie outside every range in keep (they
    hold the original's bytes again when read next). Only where the platform offers it."""
    adv = getattr(mmap, "MADV_DONTNEED", None)
    if adv is None or not isinstance(buf, mmap.mmap):
        return
    page = mmap.PAGESIZE
    lo, hi = (lo + page - 1) // page * page, hi // page * page
    if hi <= lo or any(a < hi and lo < b for a, b in keep):
        return
    try:
        buf.madvise(adv, lo, hi - lo)
    except (OSError, ValueError):
        pass


# Linux lets go of a written page of the mapping when told to (MADV_DONTNEED); macOS keeps it resident (measured: a
# streamed full-size write grew the process by about the whole file there), and Windows has no such call.
RELEASES = sys.platform.startswith("linux") and hasattr(mmap, "MADV_DONTNEED")


def _pieces(lo, hi, keep):
    """[lo, hi) split at the edges of the keep ranges: (start, end, inside a keep range)."""
    cuts = sorted({lo, hi} | {x for a, b in keep for x in (a, b) if lo < x < hi})
    return [(a, b, any(k0 <= a and b <= k1 for k0, k1 in keep)) for a, b in zip(cuts, cuts[1:])]


def _copy(out, buf, lo, hi, keep, src=None):
    """Bytes [lo, hi) of buf to out. With src (the original file, open) on a platform that cannot let go of mapped
    pages, the bytes outside keep come from src: there the build has changed nothing, so they are the same bytes."""
    for a, b, inside in _pieces(lo, hi, keep):
        from_file = src is not None and not inside and not RELEASES and isinstance(buf, mmap.mmap)
        if from_file:
            src.seek(a)
        while a < b:
            n = min(CHUNK, b - a)
            if from_file:
                chunk = src.read(n)
                if len(chunk) != n:
                    raise OSError("the original file is shorter than its mapping")
                out.write(chunk)
            else:
                out.write(buf[a:a + n])
                if not inside:
                    _drop(buf, a, a + n, keep)
            a += n


def write_file(path, raw, keep=(), src_path=None):
    """Write raw (a bytearray, a copy-on-write mapping or a Grown) to path in chunks. keep: byte ranges of the
    mapping the build may have changed (they are written from the mapping). Elsewhere the mapping holds the
    original's bytes: on Linux they are written from the mapping and its pages let go after; on other systems, given
    src_path (the original file), they are read from the file so the mapping does not grow. On Linux a change outside
    keep reaches the written file (and verify reports it); on the others it would be left out, so keep must name
    every range the build changes."""
    keep = sorted(keep)
    src = open(src_path, "rb") if src_path is not None else None
    try:
        with open(path, "wb") as out:
            if isinstance(raw, Grown):
                out.write(raw.metadata())
                _copy(out, raw.raw, raw.data_offset, raw.start, keep, src)
                out.write(raw.new)
                out.write(bytes(raw.new_end - raw.start - len(raw.new)))
                _copy(out, raw.raw, raw.slot_end, len(raw.raw), keep, src)
            else:
                _copy(out, raw, 0, len(raw), keep, src)
    finally:
        if src is not None:
            src.close()


def expected_metadata(ix, src_meta, sf, bw=None):
    """The original metadata src_meta with the object table and header as they must be after the build: bw =
    (path_id, new size, delta) for a baked world written in place (delta 0) or grown, None if it is unchanged. Worked
    out from the index's table layout, not from the code that wrote the file."""
    m = bytearray(src_meta)
    if bw is None:
        return bytes(m)
    pid, size, delta = bw
    ids = list(sf.objects.keys())
    at = {p: ix["table_at"] + ENTRY * n for n, p in enumerate(ids)}
    struct.pack_into("<I", m, at[pid] + 16, size)
    if delta:
        start = sf.objects[pid].byte_start
        for p, o in sf.objects.items():
            if o.byte_start > start:
                struct.pack_into("<q", m, at[p] + 8, o.byte_start + delta - sf.header.data_offset)
        struct.pack_into(">Q", m, 24, ix["size"] + delta)
    return bytes(m)


def _same(fa, a, fb, b, n):
    """Whether n bytes at a in file fa equal n bytes at b in fb (read in chunks); (equal, first differing offset in fa)."""
    while n > 0:
        k = min(CHUNK, n)
        fa.seek(a); fb.seek(b)
        x, y = fa.read(k), fb.read(k)
        if x != y:
            if len(x) != len(y):
                return False, a + min(len(x), len(y))
            i = next(i for i in range(k) if x[i] != y[i])
            return False, a + i
        a += k; b += k; n -= k
    return True, None


def verify(ix, src_path, out_path, sf, bw=None, slot_end=None):
    """Problems (a list, empty when none) of the written sharedassets2 out_path against the original src_path, both
    read in chunks. bw: (path_id, new size, delta) when the baked world was rewritten (see expected_metadata), with
    slot_end the original offset where the next object starts. Checks: the file size; the metadata equals the
    original with exactly the expected table and header changes; every data byte outside the build's change ranges
    (windows, and the baked world: its slot, or with bw None its object, where moved pieces are patched in place)
    equals the original at its own offset, or shifted by delta after the slot;
    the new slot's bytes after the object are zero. The changed objects themselves are for the caller to parse."""
    probs = []
    delta = bw[2] if bw else 0
    with open(src_path, "rb") as fs, open(out_path, "rb") as fo:
        n_src = os.fstat(fs.fileno()).st_size
        n_out = os.fstat(fo.fileno()).st_size
        if n_src != ix["size"]:
            return ["the original is not the file the index describes"]
        if n_out != n_src + delta:
            probs.append(f"size {n_out}, expected {n_src + delta}")
            return probs
        d0 = ix["data_offset"]
        meta = expected_metadata(ix, fs.read(d0), sf, bw)
        fo.seek(0)
        if fo.read(d0) != meta:
            probs.append("the object table or header differs from the expected one")
        skip = list(windows(ix))
        if bw:
            o = sf.objects[bw[0]]
            skip.append((o.byte_start, slot_end if delta else o.byte_start + o.byte_size))
        else:                                    # moved pieces are patched in place (their records' pos and rot):
            e = ix["named"].get("BakedWorld_ScrapCanyon_250k_Safes")     # compared record by record by the builder
            if e is not None:
                skip.append((e[1], e[1] + e[2]))
        skip.sort()
        lo = d0
        for a, b in skip + [(n_src, n_src)]:
            if a > lo:
                shift = delta if (bw and lo >= slot_end) else 0
                ok, at = _same(fs, lo, fo, lo + shift, a - lo)
                if not ok:
                    probs.append(f"byte {at} of the original changed or moved")
                    break
            lo = max(lo, b)
        if bw:
            o = sf.objects[bw[0]]
            end = (slot_end + delta) if delta else o.byte_start + o.byte_size
            fo.seek(o.byte_start + bw[1])
            pad = fo.read(end - o.byte_start - bw[1])
            if pad.strip(b"\0"):
                probs.append("the bytes after the baked world's new end are not zero")
    return probs
