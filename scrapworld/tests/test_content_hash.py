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
# contract.md section 10, MEASURED 2026-12-13 with contract/tools/content_hash.py on the examples of editor 1.1.0;
# seven-cranes (which replaced the six-cranes example of 1.1.0) MEASURED 2026-12-14 with the same tool on its corrected version
# compass-test MEASURED 2026-12-14 with the same tool
VECTORS = {
    "blank-map.scrapworld": ("de209981c8a57c14c12119f56accaed8864e0d5732de46226ba35c658a24dd55",
                             "64c04cfbf6b87d695015e0077377383764f1286b59b515398699dab125c7a9d9"),
    "four-piles.scrapworld": ("31ec973b513fe02f25667915aa73573b034eb36c697617e8833e9053ce67af3e",
                              "cfa12fc5dd1d553141333972d335a1fa5f5aa2f04e54c886c051d6fd062e3623"),
    "seven-cranes.scrapworld": ("6973fb01700c09bfa343880f0ab24627be7dce97b55cd2fcd1aef9fd45963ac0",
                                "84ebb4438dee017b97acba21417a76ca9f0cde72bb775a6ef53bc1aaa084b918"),
    "compass-test.scrapworld": ("c5e8258bca6bc8c9aaad1affdbfc014370e38e6ce4686e88aef34d3e20bc964e",
                                "6f857d1a97826790211f23bf781b8912ae8df66f5dda2dd1e310c698cc3a2f65"),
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
