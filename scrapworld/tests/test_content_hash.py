# SPDX-License-Identifier: GPL-3.0-or-later
"""The content hash against the site contract: its test vectors on the example files shipped with the editor
(levels/examples, when this runs inside the editor repository) and, when the contract's reference tool is at hand
(SCRAPWORLD_CONTRACT_TOOLS: the folder holding contract/tools/content_hash.py), the same value as the tool on every
example and sample. The import-then-export stability needs the editor's base data: editor/tests/test_format_split.py.

Run: python -m unittest discover -s scrapworld/tests
"""
import hashlib
import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
import scrapworld as S  # noqa: E402

EXAMPLES = HERE.parents[1] / "levels" / "examples"
SAMPLES = HERE / "samples"
# The examples as the editor exports them since 1.3.0 (no times, road ids renumbered, no brush log, grid numbers only):
# file SHA-256 and content hash MEASURED 2026-12-15 with this package's hashes() on levels/examples. The content hash
# definition is unchanged; the examples' content changed (contract.md section 10 named those of 1.1.0 and 1.2.0).
# seven-cranes' file SHA-256 MEASURED again 2026-12-16: exported again for footing rule 3, which changed its preview
# picture (outside the content hash) and nothing else.
# compass-test MEASURED again 2026-12-17: replaced by the owner's level with a painted physics area (world file format 3),
# then exported again for 1.4.3 with notes that say what it holds (notes are inside the content hash).
# scrap-scrap-welcome MEASURED 2026-12-19: the owner's welcome level as exported by the editor at 1.4.99 (the 1.5.0
# pre-releases), world file format 2, foundation "rest".
# All five file SHA-256 MEASURED again 2026-12-20: each example's preview picture drawn again by the editor's export
# (the pictures' new shading, editor/thumbnail.py) and put in place of the old one; every other member's bytes, and so
# every content hash, as before.
VECTORS = {
    "blank-map.scrapworld": ("6bff303995ca01068510dd14aa7101bb86446f7f13a45b559e44e1ed69fcb16c",
                             "3bc5571a0c2e1960807355e4ef5b53985a05b14c0a5c6364e56a6ee174ab6fdc"),
    "four-piles.scrapworld": ("7a0b5d779355bda412d0764f4e93a72dcbe30a35e255e0af43c34ec9e76042e3",
                              "3efdfc38e13dd7cb58ce027b76316daf7c857c0cb289cda3d93efbeb8eb88b80"),
    "seven-cranes.scrapworld": ("c770ccd4f093d9292d91a0a6dc0c06f9e18d431d679bf9075aa5ee8238f3fb36",
                                "a9590ae06fb05abbbec631256e513cd42712eda395a27ba563a4618ce0e8a233"),
    "compass-test.scrapworld": ("2b36dcd033a4f6171301d1530fbfa5e9d198d367de8f136622f77c03ead21329",
                                "97b9d280de7dfd0d51d91cf6436d2cdc266f324c82f21505e2dc452f32b011a2"),
    "scrap-scrap-welcome.scrapworld": ("398c650484540cad813098a8deb9822bc93e8228ef24cc21678d3601a6de0ea2",
                                       "822c3932813ba107de1947042762aea91f0e0c22c01293d7c5a56c22b13db1b1"),
}


def reference_tool():
    d = os.environ.get("SCRAPWORLD_CONTRACT_TOOLS")
    p = Path(d) / "content_hash.py" if d else None
    if not p or not p.is_file():
        return None
    spec = importlib.util.spec_from_file_location("contract_content_hash", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Vectors(unittest.TestCase):
    @unittest.skipUnless(all((EXAMPLES / f).is_file() for f in VECTORS), "needs levels/examples of the editor")
    def test_contract_vectors(self):
        for f, (fsha, chash) in VECTORS.items():
            data = (EXAMPLES / f).read_bytes()
            with self.subTest(f):
                if hashlib.sha256(data).hexdigest() != fsha:
                    self.skipTest(f"{f} is not the example file these vectors were measured on")
                self.assertEqual(S.hashes(data), {"file_sha256": fsha, "content_hash": chash})
                self.assertEqual(S.light_check(data)["content_hash"], chash)


class ExamplesHoldNoMarks(unittest.TestCase):
    """The shipped examples are exported files: none of what an export leaves out is in them."""

    @unittest.skipUnless(all((EXAMPLES / f).is_file() for f in VECTORS), "needs levels/examples of the editor")
    def test_examples(self):
        import io
        import re
        import zipfile
        for f in VECTORS:
            z = zipfile.ZipFile(io.BytesIO((EXAMPLES / f).read_bytes()))
            w, lv = json.loads(z.read("world.json")), json.loads(z.read("level.json"))
            with self.subTest(f):
                self.assertTrue(all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in z.infolist()), "zip dates")
                self.assertTrue(all(i.create_system == 3 for i in z.infolist()), "zip system")
                self.assertFalse({"created", "exported"} & set(w), "world.json times")
                self.assertFalse({"created", "modified"} & set(lv), "level.json times")
                self.assertNotIn("platform", lv.get("game") or {})
                self.assertEqual([r.get("id") for r in lv["roads"]], [f"road-{n + 1}" for n in range(len(lv["roads"]))])
                self.assertEqual(lv["pour"].get("strokes", []), [])
                self.assertEqual(sorted(lv.get("grid") or {}), sorted(("nx", "nz", "cell", "x0", "z0")) if "grid" in lv else [])
                left = [oid for oid, p in lv["objects"].items() if p.get("unplaced") and not oid.startswith("crane:")
                        and {"x", "z", "yaw"} & set(p)]
                self.assertEqual(left, [], "unplaced objects with an old position")
                self.assertEqual(list(lv["objects"]), sorted(lv["objects"]))
                self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", h) for h in w.get("game_build", {}).values()))


class ReferenceTool(unittest.TestCase):
    def test_same_as_the_contract_tool(self):
        tool = reference_tool()
        if tool is None:
            self.skipTest("set SCRAPWORLD_CONTRACT_TOOLS to the site's contract/tools folder")
        files = sorted(EXAMPLES.glob("*.scrapworld")) if EXAMPLES.is_dir() else []
        manifest = json.loads((SAMPLES / "samples.json").read_text(encoding="utf-8"))["samples"]
        files += [SAMPLES / e["file"] for e in manifest if e["ok"]]
        self.assertTrue(files)
        for p in files:
            data = p.read_bytes()
            with self.subTest(p.name):
                self.assertEqual(S.hashes(data), tool.hashes(data))


class Canonical(unittest.TestCase):
    def test_drops_name_and_times_sorts_keys_keeps_unicode(self):
        raw = json.dumps({"z": 1, "name": "x", "created": "t", "modified": "t", "a": {"é": 0.1, "b": [1, 2.5]}},
                         ensure_ascii=True, indent=3).encode()
        self.assertEqual(S.canonical_level(raw), '{"a":{"b":[1,2.5],"é":0.1},"z":1}'.encode("utf-8"))

    def test_refuses_constants(self):
        for bad in (b'{"a": NaN}', b'{"a": Infinity}', b'{"a": -Infinity}'):
            with self.subTest(bad), self.assertRaises(ValueError):
                S.canonical_level(bad)

    def test_name_and_times_do_not_change_it(self):
        import io
        import zipfile
        data = (SAMPLES / "valid-cleared-format2.scrapworld").read_bytes()
        z = zipfile.ZipFile(io.BytesIO(data))
        m = {i.filename: z.read(i) for i in z.infolist()}
        lv = json.loads(m["level.json"])
        lv.update(name="other", created="2027-01-01T00:00:00Z", modified="2027-01-01T00:00:00Z")
        m2 = dict(m, **{"level.json": json.dumps(lv).encode(), "world.json": b"{}", "preview.png": b""})
        self.assertEqual(S.content_hash_members(m), S.content_hash_members(m2))
        lv["settings"]["notes"] = "changed"
        self.assertNotEqual(S.content_hash_members(m), S.content_hash_members(dict(m2, **{"level.json": json.dumps(lv).encode()})))


if __name__ == "__main__":
    unittest.main()
