import unittest

from stats import top_words
from tokenizer import tokenize


class TokenizeTest(unittest.TestCase):
    def test_lowercase_and_punctuation(self):
        self.assertEqual(tokenize("Hello, World! Hello."), ["hello", "world", "hello"])

    def test_apostrophes_and_digits(self):
        self.assertEqual(tokenize("Don't stop 42"), ["don't", "stop", "42"])

    def test_non_ascii_letters_separate_words(self):
        self.assertEqual(tokenize("Café au lait"), ["caf", "au", "lait"])

    def test_rule_applies_to_original_characters(self):
        # U+0130 lowercases to "i" plus a combining dot; U+212A (Kelvin sign) to "k".
        # Both are non-ASCII in the input, so both are separators.
        self.assertEqual(tokenize("K \u0130"), ["k"])
        self.assertEqual(tokenize("\u212a"), [])
        self.assertEqual(tokenize("a\u212ab"), ["a", "b"])

    def test_empty(self):
        self.assertEqual(tokenize(""), [])


class TopWordsTest(unittest.TestCase):
    def test_order_and_limit(self):
        self.assertEqual(top_words("b a b c c c", 2), [("c", 3), ("b", 2)])

    def test_ties_alphabetical(self):
        self.assertEqual(top_words("z y x", 3), [("x", 1), ("y", 1), ("z", 1)])

    def test_n_larger_than_vocabulary(self):
        self.assertEqual(top_words("a a", 5), [("a", 2)])


if __name__ == "__main__":
    unittest.main()
