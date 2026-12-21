import unittest
from datetime import date

from common import fmt


class FmtTest(unittest.TestCase):
    def test_money(self):
        self.assertEqual(fmt.money(123450, "EUR"), "EUR 1'234.50")
        self.assertEqual(fmt.money(-5, "USD"), "-USD 0.05")

    def test_date(self):
        self.assertEqual(fmt.date(date(2024, 3, 5)), "05.03.2024")

    def test_text_empty(self):
        self.assertEqual(fmt.text(None), "-")

    def test_text_quotes_delimiter(self):
        self.assertEqual(fmt.text("a;b"), '"a;b"')

    def test_ordered(self):
        self.assertEqual(fmt.ordered(["zeta", "id", "alpha"]), ["id", "alpha", "zeta"])


if __name__ == "__main__":
    unittest.main()
