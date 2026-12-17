# SPDX-License-Identifier: GPL-3.0-or-later
"""The indexed way a build writes and checks sharedassets2 (tools/gamefile_index.py), on a made-up serialized file.

The file has the format 22 header fields and object table layout that tools/unplace.py store_object works on, a
"baked world" object in the middle and objects after it. Checks: a grown object streamed (store_object defer=True,
then write_file) gives exactly the bytes store_object assembles in memory, from a bytearray and from a copy-on-write
mapping of the file; an in-place change written from the mapping equals the same change in a bytearray, and the
file on disk is untouched; the streamed comparison (verify) passes both and finds a changed byte outside the change
ranges, a wrong table entry and non-zero padding; the switch (enabled) and the SHA256SUMS reader.

Needs nothing from the game. Run: python -I editor/tests/test_gamefile_index.py
"""
import hashlib
import os
import struct
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

EDITOR = Path(__file__).resolve().parents[1]
TOOLS = EDITOR.parent / "tools"
for p_ in (str(EDITOR), str(TOOLS)):
    sys.path.insert(0, p_)
import gamefile_index as GI  # noqa: E402
import unplace as U  # noqa: E402

failures, passed = [], 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  ok    {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name} {detail}")


def made_up_file():
    """(bytes, sf, index) of a small format 22 serialized file: 6 objects, object 3 the one that changes size, object
    2 holding a "terrain" range and object 5 a "height map" range (the build's other change ranges)."""
    sizes = {1: 40, 2: 200, 3: 1000, 4: 96, 5: 300, 6: 52}
    n = len(sizes)
    table_at = 48 + 4                                    # header, then the object count, then the entries
    data_offset = 512
    starts, at = {}, data_offset
    for pid, sz in sizes.items():
        starts[pid] = at
        at = data_offset + GI_a16(at - data_offset + sz)
    end = starts[6] + sizes[6]
    raw = bytearray(end)
    struct.pack_into(">IQQ", raw, 20, data_offset - 20, end, data_offset)   # metadata size: anything, checked as read
    struct.pack_into("<i", raw, 48, n)
    for k, (pid, sz) in enumerate(sizes.items()):
        struct.pack_into("<qqIi", raw, table_at + 24 * k, pid, starts[pid] - data_offset, sz, 114)
    for pid, sz in sizes.items():                      # every object byte is non-zero and its own
        raw[starts[pid]:starts[pid] + sz] = bytes(((pid * 37 + i) % 251) + 1 for i in range(sz))
    objects = {pid: SimpleNamespace(path_id=pid, byte_start=starts[pid], byte_size=sz, type=SimpleNamespace(name="MonoBehaviour"))
               for pid, sz in sizes.items()}
    sf = SimpleNamespace(header=SimpleNamespace(version=22, metadata_size=data_offset - 20, data_offset=data_offset,
                                                file_size=end), objects=objects)
    t = starts[2]
    ix = dict(format=GI.FORMAT, size=end, data_offset=data_offset, table_at=table_at, objects=n,
              named={"BakedWorld_ScrapCanyon_250k_Safes": [3, starts[3], sizes[3]],
                     "TerrainHeightmap": [5, starts[5], sizes[5]]},
              terrain=dict(path_id=2, start=t, size=sizes[2], heights=[t + 8, 20], minmax=[t + 60, 8], error=[t + 100, 8]))
    return bytes(raw), sf, ix


def GI_a16(n):
    return (n + 15) & ~15


tmp = Path(tempfile.mkdtemp(prefix="gamefile-index-"))
orig, sf, ix = made_up_file()
src = tmp / "original.assets"
src.write_bytes(orig)
bw = sf.objects[3]
sha = lambda b: hashlib.sha256(b).hexdigest()

print("a grown object, streamed")
new = bytes(range(1, 256)) * 6 + b"\x07" * 2      # 1532 bytes, a multiple of 4, larger than the slot
whole, how = U.store_object(bytearray(orig), sf, bw, new)
check("store_object grows it in memory", how == "grown" and len(whole) > len(orig), how)
grown, how_d = U.store_object(bytearray(orig), sf, bw, new, defer=True)
check("defer=True describes it instead", how_d == "grown" and isinstance(grown, GI.Grown) and len(grown) == len(whole))
GI.write_file(tmp / "a", grown)
check("streamed from a bytearray: the same bytes", (tmp / "a").read_bytes() == bytes(whole))
mm = GI.open_copy(src)
grown_m, _ = U.store_object(mm, sf, bw, new, defer=True)
GI.write_file(tmp / "b", grown_m, keep=[(0, ix["data_offset"])])
check("streamed from a copy-on-write mapping: the same bytes", sha((tmp / "b").read_bytes()) == sha(bytes(whole)))
check("the original file is untouched", src.read_bytes() == orig)
probs = GI.verify(ix, src, tmp / "b", sf, (3, len(new), grown_m.delta), grown_m.slot_end)
check("the streamed comparison passes it", probs == [], probs)
mm.close()

print("an in-place change, from the mapping")
small = new[:600]
mm = GI.open_copy(src)
ba = bytearray(orig)
for buf in (mm, ba):
    U.store_object(buf, sf, bw, small)
    t = ix["terrain"]["heights"][0]
    buf[t:t + 4] = b"\x01\x02\x03\x04"                 # inside the terrain range
    hm = ix["named"]["TerrainHeightmap"][1]
    struct.pack_into("<2f", buf, hm + 68, 1.5, 2.5)      # the height map's min and max
GI.write_file(tmp / "c", mm, keep=[(0, ix["data_offset"])] + GI.windows(ix) + [(bw.byte_start, bw.byte_start + bw.byte_size)])
check("written from the mapping: the same bytes as the bytearray", (tmp / "c").read_bytes() == bytes(ba))
check("the original file is untouched", src.read_bytes() == orig)
probs = GI.verify(ix, src, tmp / "c", sf, (3, len(small), 0), bw.byte_start + bw.byte_size)
check("the streamed comparison passes it", probs == [], probs)
mm.close()

print("where mapped pages cannot be let go (macOS, Windows): the unchanged bytes come from the original file")
was = GI.RELEASES
GI.RELEASES = False
for label, change in (("grown", True), ("in place", False)):
    mm = GI.open_copy(src)
    if change:
        out_m, _ = U.store_object(mm, sf, bw, new, defer=True)
        want_b = bytes(whole)
    else:
        U.store_object(mm, sf, bw, small)
        t = ix["terrain"]["heights"][0]
        mm[t:t + 4] = b"\x01\x02\x03\x04"
        hm = ix["named"]["TerrainHeightmap"][1]
        struct.pack_into("<2f", mm, hm + 68, 1.5, 2.5)
        out_m, want_b = mm, bytes(ba)
    keep = [(0, ix["data_offset"])] + GI.windows(ix) + [(bw.byte_start, bw.byte_start + bw.byte_size)]
    GI.write_file(tmp / "e", out_m, keep=keep, src_path=src)
    check(f"{label}: the same bytes, written from the file and the mapping", (tmp / "e").read_bytes() == want_b)
    mm.close()
check("the pieces of a range split at the keep edges", GI._pieces(0, 100, [(10, 20), (50, 60)]) ==
      [(0, 10, False), (10, 20, True), (20, 50, False), (50, 60, True), (60, 100, False)])
GI.RELEASES = was

print("what the streamed comparison finds")
bad = bytearray(ba)
bad[sf.objects[4].byte_start + 5] ^= 0xFF              # outside every change range
(tmp / "d").write_bytes(bad)
probs = GI.verify(ix, src, tmp / "d", sf, (3, len(small), 0), bw.byte_start + bw.byte_size)
check("a changed byte in another object", len(probs) == 1 and "changed or moved" in probs[0], probs)
bad = bytearray(ba)
struct.pack_into("<I", bad, ix["table_at"] + 24 * 3 + 16, 97)    # object 4's size in the table
(tmp / "d").write_bytes(bad)
probs = GI.verify(ix, src, tmp / "d", sf, (3, len(small), 0), bw.byte_start + bw.byte_size)
check("a wrong object table entry", any("object table" in p for p in probs), probs)
bad = bytearray(ba)
bad[bw.byte_start + len(small) + 3] = 9                # in the zeroed rest of the shrunk object
(tmp / "d").write_bytes(bad)
probs = GI.verify(ix, src, tmp / "d", sf, (3, len(small), 0), bw.byte_start + bw.byte_size)
check("non-zero bytes after the object's new end", any("not zero" in p for p in probs), probs)
gb = bytearray(whole)
gb[grown.slot_end + grown.delta + 7] ^= 1              # in an object after the grown one, at its shifted place
(tmp / "d").write_bytes(gb)
probs = GI.verify(ix, src, tmp / "d", sf, (3, len(new), grown.delta), grown.slot_end)
check("a changed byte after the grown object (shifted offsets)", len(probs) == 1 and "changed or moved" in probs[0], probs)
probs = GI.verify(ix, src, tmp / "a", sf, (3, len(new), 0), grown.slot_end)
check("a grown file checked as if nothing moved", probs != [], probs)
probs = GI.verify(ix, src, src, sf)
check("the original against itself", probs == [], probs)
moved = bytearray(orig)
moved[bw.byte_start + 100:bw.byte_start + 104] = b"\x09\x09\x09\x09"   # a piece moved in place, nothing removed
(tmp / "d").write_bytes(moved)
probs = GI.verify(ix, src, tmp / "d", sf)
check("a baked world patched in place without a rewrite (bw None)", probs == [], probs)
moved[sf.objects[1].byte_start] ^= 1
(tmp / "d").write_bytes(moved)
probs = GI.verify(ix, src, tmp / "d", sf)
check("  but a change in another object is still found", len(probs) == 1, probs)

print("the switch and the fingerprint")
os.environ.pop("SCRAPEDIT_INDEXED_BUILD", None)
check("an argument decides", GI.enabled(True) is True and GI.enabled(False) is False)
os.environ["SCRAPEDIT_INDEXED_BUILD"] = "1"
check("the environment variable turns it on", GI.enabled() is True)
os.environ["SCRAPEDIT_INDEXED_BUILD"] = "0"
check("and off", GI.enabled() is False)
os.environ.pop("SCRAPEDIT_INDEXED_BUILD", None)
import paths  # noqa: E402
saved = (paths.CONFIG_FILE, paths._cfg)
paths.CONFIG_FILE, paths._cfg = tmp / "fresh" / "config.json", None
paths.config()                                       # a missing config.json is written with the defaults
written = __import__("json").loads(paths.CONFIG_FILE.read_text(encoding="utf-8"))
check("a new config.json holds no switch for the index", not any(k.startswith("indexed_build") for k in written), sorted(written))
check("  and builds use the index", GI.enabled() is True)
paths._cfg = dict(paths.DEFAULTS, indexed_build=False)
check("the 1.4.1 key indexed_build false (written there by default) is ignored: on", GI.enabled() is True)
paths._cfg = dict(paths.DEFAULTS, indexed_build_off=True)
check("indexed_build_off true turns it off", GI.enabled() is False)
paths._cfg = dict(paths.DEFAULTS, indexed_build_off=False)
check("indexed_build_off false leaves it on", GI.enabled() is True)
os.environ["SCRAPEDIT_INDEXED_BUILD"] = "1"
paths._cfg = dict(paths.DEFAULTS, indexed_build_off=True)
check("the environment variable wins over the config", GI.enabled() is True)
os.environ.pop("SCRAPEDIT_INDEXED_BUILD", None)
check("an argument wins over the config", GI.enabled(True) is True)
paths.CONFIG_FILE.unlink(); paths.CONFIG_FILE.parent.rmdir()
paths.CONFIG_FILE, paths._cfg = saved
(tmp / "SHA256SUMS").write_text("ab" * 32 + "  level2\n" + "CD" * 32 + " *sharedassets2.assets\n", encoding="utf-8")
check("SHA256SUMS entry read", GI.sums_entry(tmp) == "cd" * 32, GI.sums_entry(tmp))
check("no SHA256SUMS: no fingerprint", GI.sums_entry(tmp / "nowhere") is None)
check("the index file is named by the fingerprint", GI.index_file(tmp, "cd" * 32).name == "gamefile-index-cdcdcdcdcdcdcdcd.json")

for f in tmp.iterdir():
    f.unlink()
tmp.rmdir()
print(f"\n{passed} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
