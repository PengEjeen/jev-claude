import unittest

from ledger.entries import parse_lines
from ledger.report import render
from ledger.summary import balance, by_month

TEXT = "2024-01-05,Coffee,-3.50\n2024-01-20,Salary,1000\n2024-02-02,Books,-12.25"


class SummaryTest(unittest.TestCase):
    def test_balance(self):
        self.assertEqual(balance(parse_lines(TEXT)), 98425)
        self.assertEqual(balance([]), 0)

    def test_by_month(self):
        self.assertEqual(by_month(parse_lines(TEXT)), {"2024-01": 99650, "2024-02": -1225})
        self.assertEqual(list(by_month(reversed(parse_lines(TEXT)))), ["2024-01", "2024-02"])

    def test_render(self):
        self.assertEqual(render(parse_lines(TEXT)), "\n".join([
            "2024-01-05 Coffee           -3.50",
            "2024-01-20 Salary         1000.00",
            "2024-02-02 Books           -12.25",
            "Balance: 984.25",
        ]))

    def test_render_empty(self):
        self.assertEqual(render([]), "Balance: 0.00")


if __name__ == "__main__":
    unittest.main()
