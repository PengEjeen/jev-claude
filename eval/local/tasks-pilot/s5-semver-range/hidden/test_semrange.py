import unittest

from semrange import compare_versions, parse_version, satisfies


class ParseTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_version("1.2.3"), (1, 2, 3, ()))
        self.assertEqual(parse_version("1.2.3-beta.2+build.5"), (1, 2, 3, ("beta", "2")))
        self.assertEqual(parse_version("0.0.0+x"), (0, 0, 0, ()))
        self.assertEqual(parse_version("1.0.0-x-y"), (1, 0, 0, ("x-y",)))

    def test_invalid(self):
        for bad in ("1.2.3\n", "1.2.3-beta\n", "1.2.3+b\n", "\n1.2.3", "1.2.3 ", "", "1", "1.2", "1.2.3.4", "01.2.3", "1.02.3", "1.2.-3", "v1.2.3",
                    "1.2.3-", "1.2.3-a..b", "1.2.3+", "a.b.c", " 1.2.3"):
            with self.subTest(bad):
                with self.assertRaises(ValueError):
                    parse_version(bad)


class CompareTest(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(compare_versions("1.2.3", "1.2.3"), 0)
        self.assertEqual(compare_versions("1.10.0", "1.9.9"), 1)
        self.assertEqual(compare_versions("0.9.9", "1.0.0"), -1)
        self.assertEqual(compare_versions("2.0.0", "10.0.0"), -1)

    def test_prerelease_ladder(self):
        ladder = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta",
                  "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0"]
        for i, lo in enumerate(ladder):
            for hi in ladder[i + 1:]:
                self.assertEqual(compare_versions(lo, hi), -1, (lo, hi))
                self.assertEqual(compare_versions(hi, lo), 1, (hi, lo))

    def test_build_ignored(self):
        self.assertEqual(compare_versions("1.0.0+a", "1.0.0+b"), 0)
        self.assertEqual(compare_versions("1.0.0-rc.1+x", "1.0.0-rc.1"), 0)

    def test_prerelease_of_higher_number_is_higher(self):
        self.assertEqual(compare_versions("1.0.1-alpha", "1.0.0"), 1)


class RangeTest(unittest.TestCase):
    def test_operators(self):
        self.assertTrue(satisfies("1.2.3", "1.2.3"))
        self.assertTrue(satisfies("1.2.3", "=1.2.3"))
        self.assertFalse(satisfies("1.2.4", "=1.2.3"))
        self.assertTrue(satisfies("1.2.4", ">1.2.3"))
        self.assertFalse(satisfies("1.2.3", ">1.2.3"))
        self.assertTrue(satisfies("1.2.3", ">=1.2.3"))
        self.assertTrue(satisfies("1.2.3", "<=1.2.3"))
        self.assertFalse(satisfies("1.2.3", "<1.2.3"))

    def test_and_or(self):
        self.assertTrue(satisfies("1.5.0", ">=1.2.0 <2.0.0"))
        self.assertFalse(satisfies("2.0.0", ">=1.2.0 <2.0.0"))
        self.assertTrue(satisfies("3.1.0", ">=1.2.0 <2.0.0 || >=3.0.0"))
        self.assertFalse(satisfies("2.5.0", ">=1.2.0 <2.0.0 || >=3.0.0"))
        self.assertTrue(satisfies("0.1.0", "<0.5.0||>9.0.0"))
        self.assertTrue(satisfies("1.0.0", "  >=1.0.0   <1.0.1  "))

    def test_spaces_around_alternatives_are_ignored(self):
        self.assertTrue(satisfies("3.0.0", " >=1.0.0 <2.0.0   ||   >=3.0.0 "))
        self.assertTrue(satisfies("1.5.0", ">=1.0.0  <2.0.0||  =9.9.9"))
        self.assertFalse(satisfies("2.5.0", "  <2.0.0 ||>=3.0.0  "))

    def test_star(self):
        self.assertTrue(satisfies("9.9.9", "*"))
        self.assertFalse(satisfies("1.0.0-rc.1", "*"))
        self.assertTrue(satisfies("0.0.1", "<0.0.1 || *"))

    def test_caret(self):
        self.assertTrue(satisfies("1.9.9", "^1.2.3"))
        self.assertFalse(satisfies("2.0.0", "^1.2.3"))
        self.assertFalse(satisfies("1.2.2", "^1.2.3"))
        self.assertTrue(satisfies("0.2.9", "^0.2.3"))
        self.assertFalse(satisfies("0.3.0", "^0.2.3"))
        self.assertTrue(satisfies("0.0.3", "^0.0.3"))
        self.assertFalse(satisfies("0.0.4", "^0.0.3"))
        self.assertTrue(satisfies("0.0.0", "^0.0.0"))
        self.assertFalse(satisfies("0.0.1", "^0.0.0"))

    def test_tilde(self):
        self.assertTrue(satisfies("1.2.9", "~1.2.3"))
        self.assertFalse(satisfies("1.3.0", "~1.2.3"))
        self.assertFalse(satisfies("1.2.2", "~1.2.3"))
        self.assertTrue(satisfies("0.0.5", "~0.0.1"))
        self.assertFalse(satisfies("0.1.0", "~0.0.1"))

    def test_prerelease_rule(self):
        self.assertFalse(satisfies("1.2.4-beta", ">=1.2.3"))
        self.assertTrue(satisfies("1.2.3-beta.2", ">=1.2.3-beta.1 <2.0.0"))
        self.assertFalse(satisfies("1.2.3-beta.0", ">=1.2.3-beta.1 <2.0.0"))
        self.assertFalse(satisfies("1.3.0-beta.1", ">=1.2.3-beta.1 <2.0.0"))
        self.assertTrue(satisfies("1.2.3-rc.1", "^1.2.3-beta.1"))
        self.assertFalse(satisfies("2.0.0-alpha", "^1.2.3-beta.1"))
        self.assertFalse(satisfies("2.0.0-alpha", ">=1.0.0 <2.0.0"))
        self.assertTrue(satisfies("1.0.0-rc.1", "1.0.0-rc.1"))
        self.assertTrue(satisfies("1.0.0-rc.1", "<1.0.0-rc.2 || >5.0.0"))
        self.assertFalse(satisfies("1.0.0-rc.1", "~1.0.0"))

    def test_prerelease_rule_is_per_alternative(self):
        self.assertFalse(satisfies("1.2.3-beta.2", ">=1.2.3-beta.1 <1.2.3-beta.2 || >=1.0.0"))
        self.assertTrue(satisfies("1.2.3-beta.2", ">=1.0.0 || >=1.2.3-beta.1"))

    def test_build_metadata_ignored(self):
        self.assertTrue(satisfies("1.2.3+meta", "=1.2.3"))
        self.assertTrue(satisfies("1.2.3", ">=1.2.3+other"))

    def test_malformed(self):
        for rng in ("", "   ", "||", ">=1.0.0 ||", "|| >=1.0.0", ">= 1.0.0", ">>1.0.0", "!1.0.0",
                    ">=1.0", "^x", "1.0.0 - 2.0.0", "=<1.0.0", "^", "~1.2"):
            with self.subTest(rng):
                with self.assertRaises(ValueError):
                    satisfies("1.0.0", rng)

    def test_malformed_even_after_match(self):
        with self.assertRaises(ValueError):
            satisfies("1.0.0", ">=1.0.0 || bogus")

    def test_trailing_newline_version_is_invalid_everywhere(self):
        with self.assertRaises(ValueError):
            compare_versions("1.2.3\n", "1.2.3")
        with self.assertRaises(ValueError):
            satisfies("1.2.3\n", "*")

    def test_invalid_version_argument(self):
        with self.assertRaises(ValueError):
            satisfies("1.0", "*")


if __name__ == "__main__":
    unittest.main()
