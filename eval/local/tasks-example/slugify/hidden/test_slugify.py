import unittest

from slugify import slugify


class SlugifyTest(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(slugify("Hello, World!"), "hello-world")

    def test_runs_collapse(self):
        self.assertEqual(slugify("a   b---c"), "a-b-c")

    def test_edges_stripped(self):
        self.assertEqual(slugify("  --Trim me--  "), "trim-me")

    def test_digits_kept(self):
        self.assertEqual(slugify("Python 3.9"), "python-3-9")

    def test_non_ascii_is_a_separator(self):
        self.assertEqual(slugify("Café"), "caf")
        self.assertEqual(slugify("naïve idea"), "na-ve-idea")

    def test_rule_applies_to_original_characters(self):
        # U+0130 lowercases to "i" plus a combining dot; U+212A (Kelvin sign) to "k".
        # Both are non-ASCII in the input, so both are separators.
        self.assertEqual(slugify("K \u0130"), "k")
        self.assertEqual(slugify("\u212a"), "")
        self.assertEqual(slugify("a\u212ab"), "a-b")

    def test_empty(self):
        self.assertEqual(slugify("!!!"), "")


if __name__ == "__main__":
    unittest.main()
