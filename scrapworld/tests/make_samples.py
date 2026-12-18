# SPDX-License-Identifier: GPL-3.0-or-later
"""Write the sample world files in samples/: a few valid ones and many deliberately broken ones, with samples.json
saying what the light check and the editor's import must say about each.

Run: python -I scrapworld/tests/make_samples.py    (needs numpy and Pillow; rewrites samples/)

Every sample is made here from nothing: no game file, base data or example level is read. A sample holds only what a
share file normally holds and, of that, nothing taken from the game: no object of the map is named (objects is empty,
or names ids no map has), no road or position depends on the map's place in the world, no game build hashes, and the
scrap grid of the delta samples is all zero. The Steam build number in level.json game is a public number.

samples.json lists, for each file: ok (the light check passes), expect (text its refusal message must contain, written
by hand), message (the exact message when the samples were made, so a change of wording shows in review), and editor:
"same" (the editor's import refuses it with exactly this message), "refused" (the editor refuses it with its own
message, because it knows the map or nests deeper before refusing) or "accepted" (the editor imports it: the light
check is stricter, see note).
"""
import io
import json
import struct
import sys
import warnings
import zipfile
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
import scrapworld as S  # noqa: E402

OUT = HERE / "samples"
warnings.filterwarnings("ignore", "Duplicate name")
N = S.N
STAMP = (2026, 12, 13, 0, 0, 0)


def png(w=120, h=120, extra_chunks=()):
    """A small picture made here (a gradient), optionally with extra raw chunks before IEND."""
    from PIL import Image
    y, x = np.mgrid[0:h, 0:w]
    rgb = np.stack([x * 255 // max(w - 1, 1), y * 255 // max(h - 1, 1), np.full_like(x, 90)], -1).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, "PNG")
    b = buf.getvalue()
    if extra_chunks:
        iend = b.rindex(b"IEND") - 4
        b = b[:iend] + b"".join(chunk(t, d) for t, d in extra_chunks) + b[iend:]
    return b


def chunk(ctype, data):
    return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)


def zbytes(members, compress=zipfile.ZIP_DEFLATED, attrs=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in members:
            zi = zipfile.ZipInfo(name, date_time=STAMP)
            zi.compress_type = (compress or {}).get(name, zipfile.ZIP_DEFLATED) if isinstance(compress, dict) else compress
            zi.external_attr = (attrs or {}).get(name, 0o644 << 16)
            z.writestr(zi, data)
    return buf.getvalue()


def jdump(v):
    return json.dumps(v, indent=1, ensure_ascii=False).encode("utf-8")


# ---------------------------------------------------------------- the valid samples

def cleared_level():
    """A cleared map (format 2, the scrap grid itself): four piles of 50 pieces and one sculpted bump."""
    pour = np.zeros((N, N), np.float64)
    for (r, c) in ((150, 150), (150, 450), (450, 150), (450, 450)):
        pour[r - 2:r + 3, c - 2:c + 3] = 2.0                          # 25 cells of 2 pieces = 50
    y, x = np.mgrid[0:N, 0:N]
    r2 = (x - 300.0) ** 2 + (y - 300.0) ** 2                         # a round hill of 8 m, 1/64 m steps
    sculpt = np.where(r2 < 90.0 ** 2, np.round(8.0 * np.exp(-r2 / (2 * 30.0 ** 2)) * 64) / 64, 0.0).astype("<f4")
    level = {"format": 1, "name": "sample-piles", "created": "2026-12-13T00:00:00Z", "modified": "2026-12-13T00:00:00Z",
             "game": {"steam_build": "27323992", "platform": "linux"},
             "settings": {"notes": "A generated sample, not a real level. Markup stays text: <b>bold</b>. Ünïcode ✓",
                          "sink_all_cliffs": True},
             "terrain": {"mode": "original"},
             "sculpt": {"file": "sculpt.f32"},
             "roads": [],
             "objects": {},
             "pour": {"file": "pour.f32", "pieces": "mix", "seed": 3}}
    world = {"format": 2, "kind": "scrapworld", "name": "sample-piles", "author": "sample maker",
             "notes": level["settings"]["notes"], "created": level["created"], "exported": "2026-12-13T00:00:00Z",
             "editor_version": "scrapedit 1.1.0", "game_build": {},
             "counts": {"pieces": 200, "added_cranes": 0, "moved_objects": 0, "roads": 0, "unplaced_objects": 0}}
    return [("world.json", jdump(world)), ("level.json", jdump(level)), ("sculpt.f32", sculpt.tobytes()),
            ("pour.f64", pour.astype("<f8").tobytes()), ("preview.png", png())]


def delta_level():
    """A format 1 level: generated terrain, the shipped scrap unchanged (a zero difference)."""
    level = {"format": 1, "name": "sample-generated", "settings": {"notes": "Generated terrain, scrap as shipped."},
             "terrain": {"mode": "generated", "seed": 7, "mean": -20.0, "ridge": 2.5},
             "roads": [], "objects": {}, "pour": {"file": "pour.f32", "height_cap": 40}}
    world = {"format": 1, "kind": "scrapworld", "name": "sample-generated", "author": "", "notes": "",
             "created": None, "exported": "2026-12-13T00:00:00Z", "editor_version": "scrapedit 1.0", "game_build": {},
             "counts": {"pieces": 0, "added_cranes": 0, "moved_objects": 0, "roads": 0}}
    return [("world.json", jdump(world)), ("level.json", jdump(level)),
            ("sculpt.f32", np.zeros((N, N), "<f4").tobytes()),
            ("pour_delta.f64", np.zeros((N, N), "<f8").tobytes()), ("preview.png", png(64, 48))]


def minimal_level():
    """Only the required fields, world.json with only format, kind and name (the small members stored, not deflated)."""
    level = {"format": 1, "settings": {}, "terrain": {}, "roads": [], "objects": {}, "pour": {}}
    world = {"format": 1, "kind": "scrapworld", "name": "m"}
    return [("world.json", jdump(world)), ("level.json", jdump(level)),
            ("sculpt.f32", np.zeros((N, N), "<f4").tobytes()),
            ("pour_delta.f64", np.zeros((N, N), "<f8").tobytes()), ("preview.png", png(1, 1))]


# ---------------------------------------------------------------- edits

def with_member(mem, name, data):
    return [(n, data if n == name else b) for n, b in mem]


def edit_json(mem, name, fn):
    d = json.loads(dict(mem)[name])
    fn(d)
    return with_member(mem, name, jdump(d))


def grid_with(mem, name, idx, value):
    dt = "<f4" if name.endswith(".f32") else "<f8"
    a = np.frombuffer(dict(mem)[name], dt).copy()
    a[idx] = value
    return with_member(mem, name, a.tobytes())


def zip_bomb(mem):
    """pour.f64 expanding to 64 MB of zeros (its cap is 2.88 MB)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, b in mem:
            zi = zipfile.ZipInfo(n, date_time=STAMP); zi.compress_type = zipfile.ZIP_DEFLATED; zi.external_attr = 0o644 << 16
            if n != "pour.f64":
                z.writestr(zi, b)
                continue
            with z.open(zi, "w", force_zip64=True) as f:
                for _ in range(64):
                    f.write(bytes(1 << 20))
    return buf.getvalue()


def lying_size(mem, name="level.json"):
    """The zip says level.json is 10 bytes long; its data is longer (and its CRC is of the whole)."""
    data = bytearray(zbytes(mem))
    nb = name.encode()
    pos = 0
    while True:
        pos = data.index(b"PK\x03\x04", pos)
        nlen = struct.unpack_from("<H", data, pos + 26)[0]
        if data[pos + 30:pos + 30 + nlen] == nb:
            struct.pack_into("<I", data, pos + 22, 10)
            break
        pos += 4
    cen = data.index(b"PK\x01\x02")
    while True:
        nlen = struct.unpack_from("<H", data, cen + 28)[0]
        if data[cen + 46:cen + 46 + nlen] == nb:
            struct.pack_into("<I", data, cen + 24, 10)
            break
        cen = data.index(b"PK\x01\x02", cen + 4)
    return bytes(data)


def encrypted(b):
    b = bytearray(b)
    b[6] |= 1                                            # first local header
    c = b.index(b"PK\x01\x02"); b[c + 8] |= 1           # its central directory entry
    return bytes(b)


def added_cranes(k):
    return {f"crane:added:{i:032x}": {"x": 0, "z": 0, "added": True, "source": "crane:sample", "save_id": f"{i:032x}"}
            for i in range(k)}


def nul_named(mem, name, tail="\0x"):
    """A zip whose member `name` is stored as name + NUL + tail (zipfile cuts such a name at the NUL when reading)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, data in mem:
            zi = zipfile.ZipInfo(n, date_time=STAMP)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            if n == name:
                zi.filename = n + tail
            z.writestr(zi, data)
    return buf.getvalue()


def eocd_at(b):
    return b.rindex(b"PK\x05\x06")


def with_zip64_records(b):
    """The file with a zip64 end record and locator before the end record, which still says five entries."""
    i = eocd_at(b)
    dsize, doff = struct.unpack_from("<LL", b, i + 12)
    rec = struct.pack("<4sQHHLLQQQQ", b"PK\x06\x06", 44, 45, 45, 0, 0, 5, 5, dsize, doff)
    loc = struct.pack("<4sLQL", b"PK\x06\x07", 0, i, 1)
    return b[:i] + rec + loc + b[i:]


def with_big_directory(mem, extra=2000):
    """Five members, each with an unknown extra field of `extra` bytes: a central directory of about 10 KB."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in mem:
            zi = zipfile.ZipInfo(name, date_time=STAMP)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zi.extra = struct.pack("<HH", 0xCAFE, extra - 4) + bytes(extra - 4)
            z.writestr(zi, data)
    return buf.getvalue()


def with_gap_before_end(b, gap=10):
    """Bytes between the central directory and the end record."""
    i = eocd_at(b)
    return b[:i] + bytes(gap) + b[i:]


def with_signature_in_end_fields(b):
    """The end record's two disk number fields hold the end record signature (PK 5 6), so a search for the last
    signature lands inside the record zipfile uses, four bytes from the end of the file's room for one."""
    i = eocd_at(b)
    return b[:i + 4] + b"PK\x05\x06" + b[i + 8:]


def physics_area():
    """level.json physics_area for a painted 40 x 30 m block (scrapworld physics_area_text)."""
    m = np.zeros((N, N), bool)
    m[280:310, 280:320] = True
    return {"cells": S.physics_area_text(m)}


def samples():
    """[(file name, bytes, ok, expect, editor)]"""
    C, D, M = cleared_level(), delta_level(), minimal_level()
    global PHYSICS_AREA
    PHYSICS_AREA = physics_area()
    c = zbytes(C)
    out = [
        ("valid-cleared-format2", c, True, "", "accepted"),
        ("valid-delta-format1", zbytes(D), True, "", "accepted"),
        ("valid-physics-area-format3", zbytes(edit_json(edit_json(C, "world.json", lambda w: w.update(format=3)), "level.json",
                                                         lambda d: d.update(physics_area=PHYSICS_AREA))), True, "", "accepted"),
        ("valid-minimal-stored", zbytes(M, compress={n: zipfile.ZIP_STORED for n in ("world.json", "level.json", "preview.png")}),
         True, "", "accepted"),
        ("valid-text-is-cleaned", zbytes(edit_json(C, "world.json", lambda w: w.update(
            notes="<script>alert(1)</script>‮\x00 kept as text", author="a​b"))), True, "", "accepted"),
        # the container
        ("broken-not-a-zip", b"hello world " * 100, False, "not a world file", "same"),
        ("broken-empty", b"", False, "empty file", "same"),
        ("broken-truncated", c[: len(c) // 2], False, "not a world file", "same"),
        ("broken-path-traversal", zbytes([("../world.json" if n == "world.json" else n, b) for n, b in C]), False, "must contain exactly", "same"),
        ("broken-absolute-path", zbytes([("/etc/level.json" if n == "level.json" else n, b) for n, b in C]), False, "must contain exactly", "same"),
        ("broken-nested-name", zbytes([("x/preview.png" if n == "preview.png" else n, b) for n, b in C]), False, "must contain exactly", "same"),
        ("broken-extra-member", zbytes(C + [("evil.sh", b"rm -rf /")]), False, "must contain exactly", "same"),
        ("broken-missing-member", zbytes(C[:-1]), False, "must contain exactly", "same"),
        ("broken-duplicate-member", zbytes(C[:-1] + [C[0]]), False, "must contain exactly", "same"),
        ("broken-both-scrap-grids", zbytes(C + [("pour_delta.f64", bytes(N * N * 8))]), False, "must contain exactly", "same"),
        ("broken-symlink-member", zbytes(C, attrs={"preview.png": 0o120777 << 16}), False, "plain files", "same"),
        ("broken-encrypted", encrypted(c), False, "encrypted", "same"),
        ("broken-bzip2", zbytes(C, compress={"level.json": zipfile.ZIP_BZIP2}), False, "unsupported compression", "same"),
        ("broken-zip-bomb", zip_bomb(C), False, "pour.f64 is too large", "same"),
        ("broken-lying-size", lying_size(C), False, "damaged", "same"),
        ("broken-level-too-large", zbytes(with_member(C, "level.json", dict(C)["level.json"] + b" " * (5 << 20))), False, "level.json is too large", "same"),
        ("broken-world-too-large", zbytes(with_member(C, "world.json", dict(C)["world.json"] + b" " * (100 << 10))), False, "world.json is too large", "same"),
        ("broken-sculpt-size", zbytes(with_member(C, "sculpt.f32", bytes(599 * 600 * 4))), False, "600 x 600", "same"),
        # world.json
        ("broken-world-not-object", zbytes(with_member(C, "world.json", b"[]")), False, "world.json must be an object", "same"),
        ("broken-world-format-4", zbytes(edit_json(C, "world.json", lambda w: w.update(format=4))), False, "unsupported world file format", "same"),
        ("broken-world-kind", zbytes(edit_json(C, "world.json", lambda w: w.update(kind="zip"))), False, "unsupported world file format", "same"),
        ("broken-pour-f64-in-format-1", zbytes(edit_json(C, "world.json", lambda w: w.update(format=1))), False, "pour.f64 needs world file format 2", "same"),
        ("broken-world-game-build", zbytes(edit_json(C, "world.json", lambda w: w.update(game_build={"level2": "zz"}))), False, "sha256", "same"),
        ("broken-world-author-long", zbytes(edit_json(C, "world.json", lambda w: w.update(author="B" * 5000))), False, "longer than 80", "same"),
        ("broken-world-counts", zbytes(edit_json(C, "world.json", lambda w: w["counts"].update(pieces=-1))), False, "counts pieces is out of range", "same"),
        ("broken-world-nan", zbytes(with_member(C, "world.json", dict(C)["world.json"].replace(b'"format": 2', b'"format": NaN'))), False, "NaN is not allowed", "same"),
        # level.json
        ("broken-level-not-utf8", zbytes(with_member(C, "level.json", b"\xff\xfe{}")), False, "level.json is not valid JSON", "same"),
        ("broken-level-nan-literal", zbytes(with_member(C, "level.json", dict(C)["level.json"].replace(b'"seed": 3', b'"seed": NaN'))), False, "NaN is not allowed", "same"),
        ("broken-level-infinity", zbytes(with_member(C, "level.json", dict(C)["level.json"].replace(b'"seed": 3', b'"seed": -Infinity'))), False, "-Infinity is not allowed", "same"),
        ("broken-level-1e999", zbytes(with_member(C, "level.json", dict(C)["level.json"].replace(b'"seed": 3', b'"seed": 1e999'))), False, "must be finite", "same"),
        ("broken-level-huge-integer", zbytes(with_member(C, "level.json", dict(C)["level.json"].replace(b'"seed": 3', b'"seed": ' + b"9" * 5000))), False, "level.json is not valid JSON", "same"),
        ("broken-level-deep-nesting", zbytes(with_member(C, "level.json", b"[" * 100000 + b"]" * 100000)), False, "level.json is nested too deeply", "refused"),
        ("broken-level-nesting-40", zbytes(edit_json(C, "level.json", lambda d: d["settings"].update(notes=json.loads("[" * 40 + "]" * 40)))), False, "level.json is nested too deeply", "refused"),
        ("broken-level-unknown-field", zbytes(edit_json(C, "level.json", lambda d: d.update(build_dir="/tmp/x"))), False, "level has unknown fields: build_dir", "same"),
        ("broken-physics-area-in-format-2", zbytes(edit_json(C, "level.json", lambda d: d.update(physics_area=PHYSICS_AREA))),
         False, "physics_area needs world file format 3", "same"),
        ("broken-physics-area-short", zbytes(edit_json(edit_json(C, "world.json", lambda w: w.update(format=3)), "level.json",
                                                       lambda d: d.update(physics_area={"cells": PHYSICS_AREA["cells"][:-4]}))),
         False, "physics_area must be a 600 x 600 grid", "same"),
        ("broken-level-format", zbytes(edit_json(C, "level.json", lambda d: d.update(format=2))), False, "unsupported level format", "same"),
        ("broken-level-notes-long", zbytes(edit_json(C, "level.json", lambda d: d["settings"].update(notes="A" * 4001))), False, "notes is longer than 4000", "same"),
        ("broken-level-number-as-text", zbytes(edit_json(C, "level.json", lambda d: d["settings"].update(cover_min="1"))), False, "must be a number", "same"),
        ("broken-level-sculpt-path", zbytes(edit_json(C, "level.json", lambda d: d.update(sculpt={"file": "../../x.f32"}))), False, "sculpt file name must be sculpt.f32", "same"),
        ("broken-level-pour-path", zbytes(edit_json(C, "level.json", lambda d: d["pour"].update(file="/etc/passwd"))), False, "pour file name must be pour.f32", "same"),
        ("broken-level-too-many-strokes", zbytes(edit_json(C, "level.json", lambda d: d["pour"].update(strokes=[{}] * 50001))), False, "more than 50000 entries", "same"),
        ("broken-level-too-many-added-cranes", zbytes(edit_json(C, "level.json", lambda d: d.update(objects=added_cranes(33)))), False, "more than 32 added cranes", "same"),
        ("broken-level-unknown-object-kind", zbytes(edit_json(C, "level.json", lambda d: d.update(objects={"tower:1": {}}))), False, "unknown object id: tower:1", "same"),
        ("broken-level-script-object-id", zbytes(edit_json(C, "level.json", lambda d: d.update(objects={"<script>alert(1)</script>": {}}))), False, "unknown object id", "same"),
        ("broken-level-road-id-markup", zbytes(edit_json(C, "level.json", lambda d: d.update(roads=[{"id": "<img src=x>", "points": []}]))), False, "road 1 id is not valid", "same"),
        ("broken-level-format-2-feature", zbytes(edit_json(edit_json(D, "level.json", lambda d: d["settings"].update(sink_all_cliffs=True)),
                                                           "world.json", lambda w: w.update(format=1))), False, "sink_all_cliffs needs world file format 2", "same"),
        ("broken-level-lift-in-format-1", zbytes(edit_json(D, "level.json", lambda d: d.update(base={"x": 0, "z": 0, "lift": 5}))), False, "needs world file format 2", "refused"),
        ("broken-level-steam-build", zbytes(edit_json(C, "level.json", lambda d: d["game"].update(steam_build="27323992; drop"))), False, "Steam build number", "same"),
        # grids
        ("broken-sculpt-nan", zbytes(grid_with(C, "sculpt.f32", 1000, np.nan)), False, "sculpt grid has values that are not finite", "same"),
        ("broken-scrap-infinity", zbytes(grid_with(C, "pour.f64", 5, np.inf)), False, "scrap grid has values that are not finite", "same"),
        ("broken-scrap-negative", zbytes(grid_with(C, "pour.f64", 5, -1.0)), False, "scrap grid is out of range", "same"),
        ("broken-scrap-not-float32", zbytes(grid_with(C, "pour.f64", 5, 0.1)), False, "not exact", "same"),
        ("broken-delta-nan", zbytes(grid_with(D, "pour_delta.f64", 7, np.nan)), False, "scrap grid has values that are not finite", "same"),
        # preview
        ("broken-preview-not-png", zbytes(with_member(C, "preview.png", b"<svg onload=alert(1)>")), False, "preview is not a PNG", "same"),
        ("broken-preview-huge", zbytes(with_member(C, "preview.png", huge_png())), False, "preview picture is too large", "same"),
        ("broken-preview-truncated", zbytes(with_member(C, "preview.png", png()[:60])), False, "preview picture cannot be read", "same"),
        ("broken-preview-ztxt-bomb", zbytes(with_member(C, "preview.png", png(extra_chunks=[
            (b"zTXt", b"Comment\x00\x00" + zlib.compress(bytes(1 << 19), 9))] * 3))), False, "not allowed", "accepted"),
        # a stranger's zip and counts (added with the site link work)
        ("broken-zip-member-name-nul", nul_named(C, "world.json"), False, "member names must be plain", "same"),
        ("broken-zip64-records", with_zip64_records(c), False, "zip64", "same"),
        ("broken-zip-directory-large", with_big_directory(C), False, "larger than 8 KB", "same"),
        ("broken-zip-directory-gap", with_gap_before_end(c), False, "zip directory is not one the editor writes", "same"),
        ("broken-zip-end-signature-in-fields", with_signature_in_end_fields(with_big_directory(C)), False,
         "zip directory is not one the editor writes", "same"),
        ("broken-world-counts-pieces-mismatch", zbytes(edit_json(C, "world.json", lambda w: w["counts"].update(pieces=201))),
         False, "counts pieces does not match", "same"),
    ]
    return out


def huge_png():
    from PIL import Image
    b = io.BytesIO()
    Image.new("L", (5000, 5000)).save(b, "PNG")
    return b.getvalue()


def main():
    OUT.mkdir(exist_ok=True)
    for f in OUT.glob("*.scrapworld"):
        f.unlink()
    manifest = []
    for name, data, ok, expect, editor in samples():
        (OUT / f"{name}.scrapworld").write_bytes(data)
        r = S.light_check(data, S.Limits(max_file_bytes=4 << 20))
        if r["ok"] != ok or (not ok and expect not in r["messages"][0]):
            raise SystemExit(f"{name}: the light check says {r['ok']} {r['messages']}, expected {ok} {expect!r}")
        e = {"file": f"{name}.scrapworld", "ok": ok, "editor": editor, "bytes": len(data)}
        if ok:
            e.update(content_hash=r["content_hash"], format=r["format"], scrap_member=r["scrap_member"])
        else:
            e.update(expect=expect, message=r["messages"][0])
        manifest.append(e)
    note = ("Made by make_samples.py from nothing (no game data). ok: the light check (Limits(max_file_bytes=4 MB)) "
            "passes; expect: text its message must contain; message: the exact message when made; editor: same (the "
            "editor's import refuses with exactly this message), refused (with its own message), accepted (the editor "
            "imports it: the light check is stricter there). content_hash: per the site contract.")
    (OUT / "samples.json").write_text(json.dumps({"note": note, "samples": manifest}, indent=1, ensure_ascii=False) + "\n",
                                      encoding="utf-8")
    total = sum(e["bytes"] for e in manifest)
    print(f"{len(manifest)} samples, {total:,} bytes in {OUT}")


if __name__ == "__main__":
    main()
