import unittest

from cfg.parser import parse


class ParserTest(unittest.TestCase):
    def test_pairs(self):
        self.assertEqual(parse("a = 1\nb=2"), [("a", "1"), ("b", "2")])

    def test_comments_and_blanks(self):
        self.assertEqual(parse("# note\n\n  \nx = y\n  # more"), [("x", "y")])

    def test_value_may_contain_equals(self):
        self.assertEqual(parse("url = http://h/?a=b"), [("url", "http://h/?a=b")])

    def test_missing_equals(self):
        with self.assertRaises(ValueError):
            parse("just words")

    def test_empty_key(self):
        with self.assertRaises(ValueError):
            parse("= 3")


if __name__ == "__main__":
    unittest.main()
