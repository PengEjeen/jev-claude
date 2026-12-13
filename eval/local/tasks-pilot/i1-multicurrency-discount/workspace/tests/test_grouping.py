import unittest

from orders.grouping import group_by_currency
from orders.models import Line, Money


class GroupingTest(unittest.TestCase):
    def test_single_currency(self):
        a = Line("a", Money(100, "USD"), 1)
        b = Line("b", Money(200, "USD"), 2)
        self.assertEqual(group_by_currency([a, b]), {"USD": [a, b]})

    def test_empty(self):
        self.assertEqual(group_by_currency([]), {})


if __name__ == "__main__":
    unittest.main()
