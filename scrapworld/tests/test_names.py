# SPDX-License-Identifier: GPL-3.0-or-later
"""The level name rule (core.valid_name) and the names made from untrusted text (safe_name, free_name)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from scrapworld import core, free_name, safe_name, valid_name  # noqa: E402

DEVICES = ["CON", "PRN", "AUX", "NUL"] + [f"{d}{i}" for d in ("COM", "LPT") for i in range(10)]


class Names(unittest.TestCase):
    def test_level_names(self):
        for n in ("a", "A1", "seven-cranes", "a_b", "0", "a" * 64, "CONSOLE", "COM10", "nul-2", "LPT", "aux_1"):
            self.assertTrue(valid_name(n), n)
            self.assertTrue(valid_name(n, existing=True), n)

    def test_not_level_names(self):
        for n in ("", "a\n", "a\r", "a\r\n", "\n", "a\0", "a b", "a.", " a", "a ", "-a", "_a", ".a", "..", ".", "a/b", "a\\b",
                  "C:", "a" * 65, "\u00e9", "a\u2028", "\uff11", 5, 0, None, True, b"a", ["a"], {"a": 1}, ("a",)):
            self.assertFalse(valid_name(n), repr(n))
            self.assertFalse(valid_name(n, existing=True), repr(n))

    def test_the_pattern_takes_no_final_line_break_however_it_is_used(self):
        for n in ("a\n", "a\r\n"):
            self.assertIsNone(core.NAME_RE.match(n))
            self.assertIsNone(core.NAME_RE.fullmatch(n))

    def test_device_names(self):
        for n in DEVICES + [d.lower() for d in DEVICES] + ["Con", "nUL", "Lpt3"]:
            self.assertFalse(valid_name(n), n)
            self.assertTrue(valid_name(n, existing=True), n)       # one already there may still be named
            self.assertTrue(core.device_name(n), n)
        for n in ("CON.txt", "nul.", "aux ", "COM1.tar.gz", "prn .txt"):
            self.assertTrue(core.device_name(n), n)
            self.assertFalse(valid_name(n, existing=True), n)       # (the dot or space is refused anyway)
        for n in ("CONSOLE", "COM10", "COM", "NULL", "A-CON", "CON-2", 5, None):
            self.assertFalse(core.device_name(n), repr(n))

    def test_made_names_are_level_names(self):
        for n in DEVICES + ["con", "nul.txt", "../x", "a\nb", "a\n", "C:\\x", "\\\\host\\share", "", None, 5, "-", "a" * 200]:
            self.assertTrue(valid_name(safe_name(n)), repr(n))
            self.assertTrue(valid_name(free_name(n, lambda x: False)), repr(n))
        self.assertEqual(safe_name("CON"), "imported-world")
        self.assertEqual(safe_name("nul.txt"), "nul-txt")
        self.assertEqual(safe_name("a\n"), "a")
        taken = {"AUX", "imported-world"}
        self.assertEqual(free_name("AUX", taken.__contains__), "imported-world-2")


if __name__ == "__main__":
    unittest.main()
