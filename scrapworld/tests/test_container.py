# SPDX-License-Identifier: GPL-3.0-or-later
"""The zip end record the container checks is the one zipfile uses, so its bounds hold for what zipfile then reads.

Run: python -m unittest discover -s scrapworld/tests     (from the repository root)
"""
import io
import json
import random
import sys
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
import scrapworld as S  # noqa: E402
from scrapworld import container  # noqa: E402

SAMPLES = HERE / "samples"
MANIFEST = json.loads((SAMPLES / "samples.json").read_text(encoding="utf-8"))["samples"]
SIG = b"PK\x05\x06"


def many_entries(count):
    """A zip of `count` empty stored members: a central directory far over the limit."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for k in range(count):
            z.writestr(zipfile.ZipInfo(f"{k:x}", date_time=(2026, 12, 15, 0, 0, 0)), b"")
    return buf.getvalue()


def signature_in_end_fields(data, at=4):
    """The end record with the end record signature written over its fields from offset `at` (4: the two disk
    number fields, which zipfile ignores)."""
    i = len(data) - 22
    return data[:i + at] + SIG + data[i + at + 4:]


def zipfile_end(data):
    """Where zipfile's own search puts the end record, or None."""
    rec = zipfile._EndRecData(io.BytesIO(data))
    return None if rec is None else rec[zipfile._ECD_LOCATION]


class EndRecord(unittest.TestCase):
    def test_signature_in_the_disk_fields(self):
        """The reported bypass: the last signature in the file sits inside the real end record, so a search for it
        finds no whole record, while zipfile uses the real one and reads every entry it names."""
        data = signature_in_end_fields(many_entries(3000))
        self.assertEqual(data.rfind(SIG), len(data) - 18)                       # what a plain search finds
        self.assertEqual(len(zipfile.ZipFile(io.BytesIO(data)).infolist()), 3000)  # what zipfile reads
        self.assertEqual(container.end_record_offset(data), len(data) - 22)
        with self.assertRaises(S.WorldError) as e:
            container._check_end(data)
        self.assertEqual(str(e.exception), "world file's zip directory is not one the editor writes")
        self.assertFalse(S.light_check(data)["ok"])

    def test_bounds_apply_to_the_record_zipfile_uses(self):
        big = many_entries(3000)
        with self.assertRaises(S.WorldError) as e:
            container._check_end(big)
        self.assertIn("larger than 8 KB", str(e.exception))
        small = many_entries(6)
        with self.assertRaises(S.WorldError) as e:
            container._check_end(small)
        self.assertIn("must contain exactly", str(e.exception))
        self.assertEqual(container._check_end(many_entries(5)), 5)

    def test_sample(self):
        data = (SAMPLES / "broken-zip-end-signature-in-fields.scrapworld").read_bytes()
        self.assertEqual(data.rfind(SIG), len(data) - 18)
        self.assertEqual(container.end_record_offset(data), zipfile_end(data))

    def test_same_record_as_zipfile(self):
        """On every sample and on damaged copies of the small ones: whenever zipfile finds an end record (and there is
        no zip64 locator, which the check refuses before using the record), the check uses that one."""
        rng = random.Random(11)
        files = [(SAMPLES / e["file"]).read_bytes() for e in MANIFEST]
        cases = list(files)
        base = many_entries(5)
        for _ in range(300):
            b = bytearray(rng.choice([base] + [f for f in files if 100 < len(f) < 60000]))
            for _k in range(rng.randint(1, 4)):
                i = rng.randrange(max(1, len(b) - 40), len(b))
                op = rng.random()
                if op < 0.4:
                    b[i:i + 4] = SIG
                elif op < 0.7:
                    b[i] = rng.randrange(256)
                else:
                    b += SIG + bytes(rng.randrange(256) for _ in range(rng.randint(0, 30)))
            cases.append(bytes(b))
        for at in range(1, 19):
            cases.append(signature_in_end_fields(base, at))
        for k, data in enumerate(cases):
            ours = container.end_record_offset(data)
            try:
                theirs = zipfile_end(data)
            except (zipfile.BadZipFile, OSError):
                continue                                       # zipfile refuses the file itself
            if ours is not None and ours >= 20 and data[ours - 20:ours - 16] == b"PK\x06\x07":
                continue                                       # zipfile then reports the zip64 record's place
            with self.subTest(k):
                self.assertEqual(ours, theirs)


if __name__ == "__main__":
    unittest.main()
