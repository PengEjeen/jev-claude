import unittest

from ledger.money import format_cents, parse_amount


class MoneyTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_amount("12.50"), 1250)
        self.assertEqual(parse_amount("-3.5"), -350)
        self.assertEqual(parse_amount("7"), 700)
        self.assertEqual(parse_amount(" 0.05 "), 5)

    def test_parse_rejects_junk(self):
        for bad in ("", "1.234", "abc", "1,5", "--1"):
            with self.assertRaises(ValueError):
                parse_amount(bad)

    def test_format(self):
        self.assertEqual(format_cents(1250), "12.50")
        self.assertEqual(format_cents(-5), "-0.05")
        self.assertEqual(format_cents(0), "0.00")


if __name__ == "__main__":
    unittest.main()
