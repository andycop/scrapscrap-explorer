# SPDX-License-Identifier: GPL-3.0-or-later
"""json_depth: a linear scan (no quadratic regular expression on a stranger's text), exact on well formed JSON.

Run: python -m unittest discover -s scrapworld/tests     (from the repository root)
"""
import json
import random
import sys
import time
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
from scrapworld import core  # noqa: E402


def depth_by_parsing(data):
    """The reference for well formed JSON: parse it and measure the nesting of what comes out."""
    def depth(v):
        if isinstance(v, list):
            return 1 + max((depth(x) for x in v), default=0)
        if isinstance(v, dict):
            return 1 + max((depth(x) for x in v.values()), default=0)
        return 0
    return depth(json.loads(data.decode("utf-8"))) if data.strip() else 0


def depth_by_walking(data):
    """The reference for any bytes: one byte at a time, a backslash in a string escapes the next byte, an
    unterminated string runs to the end."""
    level = deepest = 0
    in_string = escaped = False
    for c in bytes(data):
        if in_string:
            if escaped:
                escaped = False
            elif c == 0x5C:
                escaped = True
            elif c == 0x22:
                in_string = False
        elif c == 0x22:
            in_string = True
        elif c in (0x5B, 0x7B):
            level += 1
            deepest = max(deepest, level)
        elif c in (0x5D, 0x7D):
            level -= 1
    return deepest


WELL_FORMED = [
    b"",
    b"   ",
    b"1",
    b'"text"',
    b"[]",
    b"{}",
    b"[" * 300 + b"]" * 300,
    b'{"a": ' * 40 + b"1" + b"}" * 40,
    b'{"a": [1, {"b": "[[[{{{"}]}',
    b'"\\"[[["',
    b'["\\"", ["\\\\"], "[\\"]"]',
    b'{"k\\\\": ["\\\\\\\\", {"x": "\\\\\\"{"}]}',
    b'["\\\\"] ',
    b'[["\\\\\\\\\\\\"]]',
    b'{"\\u005b": "\\u005d", "q": ["\\"[", "]\\""]}',
    json.dumps({"ünï": ["✓", {"日本": "[{"}], "e": "\\"}, ensure_ascii=False).encode("utf-8"),
    json.dumps([[["a\\" * 5, "]]]"], {}], "\"{"]).encode(),
]


def random_value(rng, depth=0):
    r = rng.random()
    if depth > 6 or r < 0.35:
        return rng.choice([None, True, False, rng.randint(-10 ** 6, 10 ** 6), rng.random() * 1e3,
                           random_text(rng)])
    if r < 0.7:
        return [random_value(rng, depth + 1) for _ in range(rng.randint(0, 4))]
    return {random_text(rng): random_value(rng, depth + 1) for _ in range(rng.randint(0, 4))}


def random_text(rng):
    return "".join(rng.choice('ab"\\[]{}\n\t é✓\x01/') for _ in range(rng.randint(0, 12)))


class JsonDepth(unittest.TestCase):
    def test_pathological_input_is_quick(self):
        for unit in (b'"\\', b'\\"', b'"\\"', b'"' + b"\\" * 3, b'["\\'):
            data = unit * ((256 << 10) // len(unit) + 1)
            t = time.perf_counter()
            got = core.json_depth(data)
            self.assertLess(time.perf_counter() - t, 1.0, unit)
            self.assertEqual(got, depth_by_walking(data), unit)

    def test_large_document_is_quick(self):
        doc = json.dumps({f"k{i}": ["a \\\"[x]\\\" b", {"n": [i, [i]]}] for i in range(100000)}).encode()
        self.assertGreater(len(doc), 4 << 20)
        t = time.perf_counter()
        self.assertEqual(core.json_depth(doc), 5)                  # { [ { [ [
        self.assertLess(time.perf_counter() - t, 1.0)

    def test_well_formed(self):
        for data in WELL_FORMED:
            with self.subTest(data[:60]):
                self.assertEqual(core.json_depth(data), depth_by_parsing(data))
                self.assertEqual(core.json_depth(data), depth_by_walking(data))

    def test_random_well_formed(self):
        rng = random.Random(20261215)
        for k in range(400):
            v = random_value(rng)
            data = json.dumps(v, ensure_ascii=rng.random() < 0.5, indent=rng.choice([None, 1])).encode("utf-8")
            with self.subTest(k):
                self.assertEqual(core.json_depth(data), depth_by_parsing(data))

    def test_malformed_matches_the_walk(self):
        """Not part of the contract (only well formed text is). Without backslashes the scan and the walk agree on any
        text; a backslash outside a string (never in well formed JSON) can make them differ."""
        rng = random.Random(5)
        for k in range(300):
            data = bytes(rng.choice(b'"[]{}a ') for _ in range(rng.randint(0, 40)))
            with self.subTest(data):
                self.assertEqual(core.json_depth(data), depth_by_walking(data))
        self.assertEqual(core.json_depth(b'[["[[[['), 2)             # an unterminated string runs to the end
        self.assertEqual(core.json_depth(b"]]]"), 0)
        self.assertEqual(core.json_depth(bytearray(b"[[]]")), 2)
        self.assertEqual(core.json_depth(memoryview(b"[{}]")), 2)


if __name__ == "__main__":
    unittest.main()
