# SPDX-License-Identifier: GPL-3.0-or-later
"""The light check on the sample files and on hostile input made here. Needs only numpy and Pillow.

Run: python -m unittest discover -s scrapworld/tests     (from the repository root; or install the package first)
"""
import ast
import io
import json
import random
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
import scrapworld as S  # noqa: E402
from scrapworld import core  # noqa: E402

SAMPLES = HERE / "samples"
MANIFEST = json.loads((SAMPLES / "samples.json").read_text(encoding="utf-8"))["samples"]
SITE = S.Limits(max_file_bytes=4 << 20)


def sample(name):
    return (SAMPLES / name).read_bytes()


def members(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    return [(i.filename, z.read(i)) for i in z.infolist()]


def zbytes(mem):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in mem:
            z.writestr(n, b)
    return buf.getvalue()


VALID = sample("valid-cleared-format2.scrapworld")


class Samples(unittest.TestCase):
    def test_every_sample(self):
        for e in MANIFEST:
            with self.subTest(e["file"]):
                r = S.light_check(SAMPLES / e["file"], SITE)
                self.assertEqual(r["ok"], e["ok"], r["messages"])
                if e["ok"]:
                    self.assertEqual(r["messages"], [])
                    self.assertEqual(r["content_hash"], e["content_hash"])
                    self.assertEqual(r["format"], e["format"])
                    self.assertEqual(r["scrap_member"], e["scrap_member"])
                    self.assertTrue(r["preview_png"].startswith(b"\x89PNG"))
                else:
                    self.assertEqual(len(r["messages"]), 1)
                    self.assertIn(e["expect"], r["messages"][0])
                    self.assertEqual(r["messages"][0], e["message"])
                    self.assertNotIn("error", r)

    def test_bytes_path_and_memoryview_agree(self):
        p = SAMPLES / "valid-cleared-format2.scrapworld"
        a, b, c = S.light_check(p), S.light_check(str(p)), S.light_check(memoryview(VALID))
        self.assertTrue(a["ok"] and b["ok"] and c["ok"])
        self.assertEqual(a["content_hash"], b["content_hash"])
        self.assertEqual(a["content_hash"], c["content_hash"])

    def test_metadata(self):
        r = S.light_check(VALID, SITE)
        self.assertEqual(r["world"]["name"], "sample-piles")
        self.assertEqual(r["world"]["editor_version"], "scrapedit 1.1.0")
        self.assertEqual(r["stated_counts"]["pieces"], 200)
        self.assertEqual(r["steam_build"], "27323992")
        self.assertEqual(r["level_name"], "sample-piles")
        self.assertEqual(r["file_bytes"], len(VALID))
        r = S.light_check(SAMPLES / "valid-minimal-stored.scrapworld", SITE)
        self.assertIsNone(r["stated_counts"])
        self.assertIsNone(r["steam_build"])

    def test_text_is_cleaned_not_escaped(self):
        r = S.light_check(SAMPLES / "valid-text-is-cleaned.scrapworld", SITE)
        self.assertTrue(r["ok"])
        self.assertTrue(r["world"]["notes"].startswith("<script>"))
        self.assertNotIn("‮", r["world"]["notes"])
        self.assertNotIn("\x00", r["world"]["notes"])
        self.assertEqual(r["world"]["author"], "ab")


class Limits(unittest.TestCase):
    def test_file_cap_bytes_and_path(self):
        big = VALID + bytes(5 << 20)
        self.assertEqual(S.light_check(big, SITE)["messages"], ["file is larger than 4 MB"])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "big.scrapworld"
            p.write_bytes(big)
            self.assertEqual(S.light_check(p, SITE)["messages"], ["file is larger than 4 MB"])
            self.assertEqual(S.light_check(Path(d) / "missing", SITE)["messages"], ["the file cannot be read"])
        self.assertEqual(S.light_check(VALID, {"max_file_bytes": 1000})["messages"], ["file is larger than 1,000 bytes"])

    def test_member_caps_and_clamping(self):
        r = S.light_check(VALID, {"member_bytes": {"level.json": 100}})
        self.assertEqual(r["messages"], ["level.json is too large"])
        r = S.light_check(VALID, {"member_bytes": {"level.json": 10 ** 12}, "max_file_bytes": 10 ** 12})
        self.assertTrue(r["ok"])                          # raised limits are clamped to the format's caps
        lim = S.Limits(max_file_bytes=10 ** 12, preview_max_px=10 ** 6, max_json_depth=10 ** 6).clamped()
        self.assertEqual((lim.max_file_bytes, lim.preview_max_px), (core.MAX_FILE, core.PREVIEW_MAX_PX))
        self.assertLessEqual(lim.max_json_depth, 256)

    def test_preview_size_limit(self):
        r = S.light_check(VALID, {"preview_max_px": 100})   # the sample preview is 120 x 120
        self.assertEqual(r["messages"], ["preview picture is too large"])

    def test_bad_limits_raise(self):
        for bad in ({"max_file_bytes": 0}, {"max_file_bytes": "4"}, {"member_bytes": {"evil": 1}}, {"nope": 1}):
            with self.subTest(bad), self.assertRaises((ValueError, TypeError)):
                S.light_check(VALID, bad)
        with self.assertRaises(TypeError):
            S.light_check(VALID, 4 << 20)

    def test_strict_preview_off(self):
        data = sample("broken-preview-ztxt-bomb.scrapworld")
        self.assertFalse(S.light_check(data)["ok"])
        self.assertTrue(S.light_check(data, {"strict_preview": False})["ok"])


class StrangersZip(unittest.TestCase):
    """The rules for a file from a stranger: zip64, the directory's bounds, NUL in a name, a cleared level's count."""

    def say(self, data):
        r = S.light_check(data, SITE)
        self.assertFalse(r["ok"])
        return r["messages"][0]

    def test_nul_name_reads_as_a_valid_name_to_zipfile(self):
        data = sample("broken-zip-member-name-nul.scrapworld")
        z = zipfile.ZipFile(io.BytesIO(data))
        self.assertIn("world.json", [i.filename for i in z.infolist()])      # why the check must look at the raw name
        self.assertEqual(self.say(data), "world file member names must be plain names")

    def test_zip64(self):
        self.assertIn("zip64", self.say(sample("broken-zip64-records.scrapworld")))
        i = VALID.rindex(b"PK\x05\x06")                       # a bare locator in front of a five entry end record
        self.assertIn("zip64", self.say(VALID[:i] + b"PK\x06\x07" + bytes(16) + VALID[i:]))

    def test_directory_bounds(self):
        self.assertEqual(self.say(sample("broken-zip-directory-large.scrapworld")),
                         "world file's zip directory is larger than 8 KB, the editor's limit")
        self.assertEqual(core.DIRECTORY_MAX, 8192)
        i = VALID.rindex(b"PK\x05\x06")
        size = int.from_bytes(VALID[i + 12:i + 16], "little")
        self.assertLess(size, core.DIRECTORY_MAX // 10)            # a real directory is far below the limit
        gap = "world file's zip directory is not one the editor writes"
        self.assertEqual(self.say(sample("broken-zip-directory-gap.scrapworld")), gap)
        for at, value in ((4, 1), (6, 1), (8, 4)):                 # disk numbers, entries on this disk
            b = bytearray(VALID)
            b[i + at:i + at + 2] = value.to_bytes(2, "little")
            self.assertEqual(self.say(bytes(b)), gap)
        b = bytearray(VALID)                                       # the end record's offset moved
        b[i + 16:i + 20] = (int.from_bytes(VALID[i + 16:i + 20], "little") + 1).to_bytes(4, "little")
        self.assertEqual(self.say(bytes(b)), gap)

    def test_entry_count_is_exactly_five(self):
        self.assertIn("must contain exactly", self.say(sample("broken-extra-member.scrapworld")))
        self.assertIn("must contain exactly", self.say(sample("broken-missing-member.scrapworld")))

    def test_cleared_count_against_the_grid(self):
        self.assertEqual(self.say(sample("broken-world-counts-pieces-mismatch.scrapworld")),
                         "counts pieces does not match the scrap grid's total")
        mem = members(VALID)
        for fn, ok in ((lambda w: w["counts"].pop("pieces"), False), (lambda w: w.pop("counts"), True),
                       (lambda w: w["counts"].update(pieces=200), True), (lambda w: w["counts"].update(pieces=0), False)):
            w = json.loads(dict(mem)["world.json"])
            fn(w)
            data = zbytes([(n, json.dumps(w).encode() if n == "world.json" else b) for n, b in mem])
            self.assertEqual(S.light_check(data, SITE)["ok"], ok, w.get("counts"))

    def test_check_stated_pieces_alone(self):
        """The function the editor's import calls: the grid's total rounded to a whole piece, no counts left alone."""
        import numpy as np
        g = np.zeros(core.N * core.N, "<f8")
        g[0], g[1] = 120.25, 79.5                          # 199.75 rounds to 200
        raw = {"pour.f64": g.tobytes()}
        S.check_stated_pieces(raw, {"pieces": 200})
        S.check_stated_pieces(raw, None)
        S.check_stated_pieces({"pour_delta.f64": g.tobytes()}, {"pieces": 1})
        for stated in ({"pieces": 199}, {"pieces": 201}, {}):
            with self.assertRaises(S.WorldError, msg=stated):
                S.check_stated_pieces(raw, stated)

    def test_delta_grid_count_is_not_checked(self):
        data = sample("valid-delta-format1.scrapworld")
        mem = members(data)
        w = json.loads(dict(mem)["world.json"])
        w["counts"]["pieces"] = 12345                      # the grid is a difference: the map is needed to know the total
        data = zbytes([(n, json.dumps(w).encode() if n == "world.json" else b) for n, b in mem])
        self.assertTrue(S.light_check(data, SITE)["ok"])


class Hostile(unittest.TestCase):
    def test_not_bytes_or_path(self):
        for v in (None, 12, 1.5, object(), ["a"]):
            r = S.light_check(v)
            self.assertFalse(r["ok"])
            self.assertEqual(r["messages"], ["not a world file"])

    def test_random_damage_never_raises(self):
        rng = random.Random(7)
        corpus = [sample(e["file"]) for e in MANIFEST if e["bytes"] < 200_000]
        t0 = time.time()
        for _ in range(400):
            b = bytearray(rng.choice(corpus))
            for _k in range(rng.randint(1, 8)):
                if not b:
                    break
                i = rng.randrange(len(b))
                op = rng.random()
                if op < 0.6:
                    b[i] = rng.randrange(256)
                elif op < 0.8:
                    del b[i:i + rng.randint(1, 64)]
                else:
                    b[i:i] = bytes(rng.randrange(256) for _ in range(rng.randint(1, 16)))
            r = S.light_check(bytes(b), SITE)
            self.assertIsInstance(r["ok"], bool)
            self.assertNotIn("error", r, r)
            if not r["ok"]:
                self.assertTrue(r["messages"] and all(isinstance(m, str) and m for m in r["messages"]))
        self.assertLess(time.time() - t0, 120)

    def test_random_bytes(self):
        rng = random.Random(3)
        for n in (1, 21, 22, 100, 70000):
            r = S.light_check(bytes(rng.randrange(256) for _ in range(n)))
            self.assertFalse(r["ok"])
            self.assertNotIn("error", r)

    def test_messages_quote_file_text_without_control_characters(self):
        m = members(VALID)
        lv = json.loads(dict(m)["level.json"])
        lv["objects"] = {"tower:‮<b>x</b>\x07": {}}
        data = zbytes([(n, json.dumps(lv).encode() if n == "level.json" else b) for n, b in m])
        self.assertEqual(S.light_check(data)["messages"], ["unknown object id: tower:<b>x</b>"])

    def test_json_depth_scan(self):
        self.assertEqual(core.json_depth(b'{"a": [1, {"b": "[[[{{{"}]}'), 3)
        self.assertEqual(core.json_depth(b'"\\"[[["'), 0)
        self.assertEqual(core.json_depth(b""), 0)
        self.assertEqual(core.json_depth(b"[" * 50 + b"]" * 50), 50)

    def test_world_json_nesting(self):
        m = members(VALID)
        w = json.loads(dict(m)["world.json"])
        w["notes"] = json.loads("[" * 30 + "]" * 30)
        data = zbytes([(n, json.dumps(w).encode() if n == "world.json" else b) for n, b in m])
        self.assertEqual(S.light_check(data)["messages"], ["world.json is nested too deeply"])

    def test_every_sample_is_quick(self):
        for e in MANIFEST:
            t = time.time()
            S.light_check(SAMPLES / e["file"], SITE)
            self.assertLess(time.time() - t, 10, e["file"])


class FormatOnlyLevel(unittest.TestCase):
    """check_level without the map: never stricter than the editor's map-aware check where the map decides."""

    LEVEL = {"format": 1, "settings": {}, "terrain": {}, "roads": [], "objects": {}, "pour": {}}

    def level(self, **kw):
        d = json.loads(json.dumps(self.LEVEL))
        d.update(kw)
        return d

    def test_objects_by_kind(self):
        ok = {"building:L1:5": {"x": 1, "z": 2, "pad": {"enabled": True}, "riders": "released", "unplaced": False},
              "crane:Any": {"pad": {"x": 0, "z": 0}, "cost": {"power": 1, "ram": 1}},
              "safe:x": {"yaw": 3}, "relic:r": {}, "puzzle:p": {"unplaced": True},
              "crane:added:" + "ab" * 16: {"x": 0, "z": 0, "added": True, "source": "crane:Any", "save_id": "ab" * 16}}
        out = S.check_level(self.level(objects=ok), 2)
        self.assertEqual(set(out["objects"]), set(ok))
        for oid, p, msg in (("tower:1", {}, "unknown object id"), ("building", {}, "unknown object id"),
                            ("crane:added:XYZ", {}, "unknown object id"),
                            ("safe:x", {"pad": {"x": 0, "z": 0}}, "unknown fields: pad"),
                            ("crane:added:" + "ab" * 16, {"x": 0, "z": 0, "added": True, "source": "safe:1",
                                                         "save_id": "ab" * 16}, "source must be one of"),
                            ("crane:added:" + "ab" * 16, {"x": 0, "z": 0, "added": True,
                                                         "source": "crane:added:" + "cd" * 16, "save_id": "ab" * 16},
                             "source must be one of"),
                            ("puzzle:p", {"unplaced": True}, "needs world file format 2")):
            with self.subTest(oid=oid, p=p), self.assertRaises(S.WorldError) as cm:
                S.check_level(self.level(objects={oid: p}), 1)
            self.assertIn(msg, str(cm.exception))

    def test_positions_widened(self):
        S.check_level(self.level(roads=[{"points": [[-5000.0, 9000.0], [-5001.0, 9000.0]]}]), 1)
        with self.assertRaises(S.WorldError):
            S.check_level(self.level(roads=[{"points": [[2e6, 0], [0, 0]]}]), 1)

    def test_base_field(self):
        self.assertNotIn("base", S.check_level(self.level(base={"x": 10, "z": 10}), 1))
        self.assertIn("base", S.check_level(self.level(base={"x": 10, "z": 10, "lift": 2}), 2))
        with self.assertRaises(S.WorldError) as cm:
            S.check_level(self.level(base={"x": 10, "z": 10, "lift": 2}), 1)
        self.assertIn("format 2", str(cm.exception))
        with self.assertRaises(S.WorldError):
            S.check_level(self.level(base={"x": "a", "z": 10}), 2)

    def test_grid_field(self):
        g = {"nx": 600, "nz": 600, "cell": 1, "x0": -123.5, "z0": 77.0}
        self.assertEqual(S.check_level(self.level(grid=g), 1)["grid"], g)

    def test_physics_area_field(self):
        import base64
        import numpy as np
        m = np.zeros((core.N, core.N), bool)
        m[10, 20:30] = True
        m[599, 599] = True
        text = S.physics_area_text(m)
        self.assertEqual(len(text), 60000)
        self.assertTrue(np.array_equal(S.physics_area_mask(text), m))
        out = S.check_level(self.level(physics_area={"cells": text}), 3)
        self.assertEqual(out["physics_area"], {"cells": text})
        self.assertNotIn("physics_area", S.check_level(self.level(), 3))
        with self.assertRaises(S.WorldError) as cm:
            S.check_level(self.level(physics_area={"cells": text}), 2)
        self.assertIn("needs world file format 3", str(cm.exception))
        empty = base64.b64encode(bytes(S.PHYSICS_AREA_BYTES)).decode()
        for v, msg in (({"cells": text[:-4]}, "600 x 600"), ({"cells": text + "AAAA"}, "600 x 600"),
                       ({"cells": "!" + text[1:]}, "base64"), ({"cells": text[:-2] + "=="}, "600 x 600"),
                       ({"cells": empty}, "paints no cell"), ({"cells": 5}, "600 x 600"), ("x", "must be an object"),
                       ({"cells": text, "x": 1}, "unknown fields"), ({}, "missing")):
            with self.subTest(v=str(v)[:40]), self.assertRaises(S.WorldError) as cm:
                S.check_level(self.level(physics_area=v), 3)
            self.assertIn(msg, str(cm.exception))
        with self.assertRaises(S.WorldError):
            S.physics_area_text(np.zeros((core.N, core.N)))

    def test_physics_area_file(self):
        """A format 3 file with a painted area passes the light check; the area is part of the content hash."""
        import numpy as np
        mem = members(VALID)
        m = np.zeros((core.N, core.N), bool)
        m[100:110, 200:210] = True
        lv = json.loads(dict(mem)["level.json"])
        lv["physics_area"] = {"cells": S.physics_area_text(m)}
        def build(fmt, level):
            return zbytes([(n, json.dumps(dict(json.loads(b), format=fmt)).encode() if n == "world.json"
                            else json.dumps(level).encode() if n == "level.json" else b) for n, b in mem])
        r = S.light_check(build(3, lv), SITE)
        self.assertTrue(r["ok"], r["messages"])
        self.assertEqual(r["format"], 3)
        self.assertNotEqual(r["content_hash"], S.light_check(VALID, SITE)["content_hash"])
        m[0, 0] = True
        lv2 = dict(lv, physics_area={"cells": S.physics_area_text(m)})
        self.assertNotEqual(r["content_hash"], S.light_check(build(3, lv2), SITE)["content_hash"])
        self.assertFalse(S.light_check(build(2, lv), SITE)["ok"])
        self.assertFalse(S.light_check(build(4, lv), SITE)["ok"])


class Standalone(unittest.TestCase):
    ALLOWED = {"numpy", "PIL"}

    def test_imports_only_stdlib_numpy_pillow(self):
        stdlib = set(sys.stdlib_module_names)
        for f in sorted((SRC / "scrapworld").glob("*.py")):
            tree = ast.parse(f.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    names = [node.module]
                for n in names:
                    top = n.split(".")[0]
                    with self.subTest(file=f.name, module=n):
                        self.assertTrue(top in stdlib or top in self.ALLOWED, n)

    def test_no_editor_modules_loaded(self):
        for m in ("compose", "paths", "worldfile", "migrate", "server"):
            self.assertNotIn(m, sys.modules)


if __name__ == "__main__":
    unittest.main()
